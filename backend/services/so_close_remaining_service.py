"""services/so_close_remaining_service.py — tutup sisa pesanan yang dikirim sebagian (BTP-4).

Rancangan `docs/superpowers/specs/2026-11-25-batal-tutup-sisa-pesanan-design.md` §5.6 "Tutup sisa" langkah 1–8 dan §5.2
(keputusan pemilik A1-1…A1-5, 25 Nov 2026). Dulu pesanan `partially_shipped` yang sisanya tidak diinginkan pelanggan
menggantung selamanya: roll tetap dipesan, plafon kredit tetap terpakai, gerbang CBD menagih nilai penuh, dan komisi
dihitung dari jumlah yang dipesan. Sekarang sisanya ditutup:

1. Penolak (versi pertama, §7 butir 9): status bukan `partially_shipped`; Faktur Pajak aktif yang bukan per Surat Jalan;
   tagihan tambahan yang bukan nota koreksi; pendapatan berjurnal per pesanan (jalur lama); Surat Jalan yang belum berjurnal;
   rencana cicilan buatan orang yang aktif (jadwalnya tidak ikut nilai baru); produk sama di dua baris; baris terkirim
   melebihi pesanan; baris Pesanan Khusus yang belum terkirim sama sekali atau barangnya masih dikerjakan order makloon /
   produksi / PO (G1-H, `special_order_tutup_sisa`). → 409 berpesan, tanpa satu tulisan pun.
2. Jumlah terkirim per produk = Σ `shipped_qty` tugas outbound pesanan (tugas `cancelled` diabaikan) — sumber yang sama
   dengan `fulfillment_status.recompute_so_status`.
3. Tugas gudang terbuka: belum mengirim apa pun → `cancelled`; sudah mengirim sebagian → ditutup ke qty terkirimnya
   (`dispatched`). Roll sisa dilepas (`release_order_rolls`; yang sudah diambil → antrean Penempatan Rak). Backorder
   terbuka ditutup (A1-5).
4. Baris turun ke jumlah terkirim (`quantity_ordered_original` / `base_quantity_ordered_original` disimpan
   sekali); baris terkirim 0 keluar dari `items` ke `closed_lines[]`.
5. NILAI BARU = YANG SUDAH DIBUKUKAN per Surat Jalan (`gl_service.order_revenue_recognized`): `grand_total`,
   `ppn_amount`, `approval_amount` dipaksa sama dengan pendapatan + PPN jurnal Surat Jalan, sehingga piutang buku = sisa
   tagihan pesanan dan TIDAK ADA JURNAL BARU (A1-3). Mesin harga (`compute_order_pricing`, potret pajak pesanan) hanya
   untuk rincian baris; DPP/subtotal mengikuti `grand_total − PPN`; selisih pembulatan ke baris terakhir. Selisih hitung
   ulang vs dibukukan di atas toleransi pembulatan → ditolak (jangan menebak).
   G6-B putaran 5 — harganya pernah dikoreksi lewat nota: bagian koreksi untuk barang yang tidak jadi dikirim ditarik dulu lewat
   nota susulan (id tetap), lalu yang dipaksakan ke pesanan = yang dibukukan dikurangi nilai notanya. Nota tetap berdiri di luar
   `grand_total`, jadi koreksi dan retur berikutnya membaca pesanan ini seperti pesanan bernota lain.
6. Kelebihan uang = `min(uang muka belum diakui, terbayar − nilai baru)` → titipan pelanggan lewat inti yang sama
   dengan pesanan batal (`ar_receipt_service.pindah_uang_muka_ke_titipan`, tanpa jurnal: uang muka & titipan sama-sama
   2-1400) + Finance diberi tahu (A1-2).
7. Status → `shipped` (aturan `recompute_so_status`; `done` tetap manual); `closed_short` (+ dasar komisi asli untuk
   koreksi komisi di bulan penutupan, Tugas 5).
8. Audit + linimasa + notifikasi sales pemilik.

Eksekusi bersaga (INV-ATOMIC-01): klaim pesanan → klaim setiap tugas terbuka (pengiriman yang sedang berjalan menang,
tutup sisa 409) → rencana dihitung ulang dari keadaan terkunci → tulisan. Galat di tengah tulisan → kunci ditandai gagal
(terlihat di Kunci Saga).
G7-T2 — niatnya (alasan, pelaku, permintaan) disimpan di kunci pesanan: servernya mati di mana pun, `lanjutkan` meneruskan
dari penyapu, tombol Lanjutkan, atau pintu berikutnya yang membaca nilai pesanan ini (`pesanan_tuntas.NIAT`). Kuncinya
tidak bisa dilepas sesudah nota penarikan koreksinya terbit (`alasan_jangan_lepas`).
"""
import logging
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import now_iso, rupiah, safe_doc
from db import db
from services.rencana_kirim import kunci_baris

logger = logging.getLogger(__name__)

STATUS_BOLEH = "partially_shipped"
TASK_TERMINAL = ("dispatched", "cancelled", "completed")
SAGA_ACTION = "order_close_remaining"
EPS = 0.01
#: Batas TEKNIS pembulatan (bukan aturan bisnis): selisih hitung ulang mesin harga vs nilai yang dibukukan per Surat
#: Jalan yang masih dianggap pembulatan, per baris pesanan (rancangan §5.6 langkah 5; keputusan implementer §7 butir 8).
TOLERANSI_PER_BARIS = 1.0
#: Presisi jumlah satuan jual baris sesudah ditutup: harga × jumlah harus = nilai yang dibukukan dalam toleransi
#: di atas.
#: Konversi yard/meter jarang bulat; dua desimal (0,005 yard × Rp 100.000) bisa menggeser nilai ratusan rupiah.
PRESISI_JUMLAH_JUAL = 6
SUMBER_TITIPAN = "tutup_sisa_titipan"
#: Isian baris yang masih dibutuhkan sesudah pesanannya tertutup (catatan pesanan khususnya), disimpan di langkah kuncinya.
KOLOM_BARIS = ("product_id", "product_name", "base_unit", "unit", "special_order_item_id", "special_order_price")
#: Label status yang tidak ada di `so_tracker_service.STATUS_LABEL` (pesanan tertutup), untuk pesan penolakan.
STATUS_MATI_LABEL = {"done": "Selesai", "cancelled": "Dibatalkan", "expired": "Kedaluwarsa"}
KATA_TITIPAN = "sisa ditutup"

PESAN_STATUS = "Tutup sisa hanya untuk pesanan yang sudah dikirim sebagian (status pesanan ini: {status})."
PESAN_TANPA_KIRIM = "Belum ada barang pesanan ini yang terkirim — pakai Batalkan, bukan Tutup sisa."
PESAN_FAKTUR = ("Pesanan ini punya Faktur Pajak per pesanan yang masih aktif ({nomor}). Batalkan atau ganti Faktur "
                "Pajak itu dulu (menu Faktur Pajak, alasan wajib), lalu tutup sisa.")
PESAN_TAGIHAN_TAMBAHAN = ("Pesanan ini punya tagihan tambahan dari nota debit. Tutup sisa belum bisa dipakai untuk "
                          "pesanan bertagihan tambahan — hubungi Finance.")
PESAN_JURNAL_PESANAN = ("Pendapatan pesanan ini dibukukan per pesanan (jurnal lama), bukan per Surat Jalan. Tutup sisa "
                        "belum bisa dipakai untuk pesanan seperti ini — hubungi Finance.")
PESAN_SJ_BELUM_JURNAL = ("Surat Jalan {nomor} belum berjurnal pendapatan. Selesaikan posting gagalnya dulu, lalu tutup "
                         "sisa.")
PESAN_RENCANA_CICILAN = ("Pesanan ini punya rencana cicilan aktif ({nomor}). Sesuaikan atau batalkan rencana cicilan "
                         "dulu (Finance), lalu tutup sisa.")
PESAN_LEBIH_KIRIM = ("Produk {produk} terkirim {kirim:g} {satuan}, lebih banyak dari yang dipesan ({pesan:g} "
                     "{satuan}). Samakan dulu catatannya: ajukan retur untuk kelebihannya, atau hubungi Finance bila toko memang menerimanya.")
PESAN_SELISIH = ("Nilai baru hasil hitung ulang ({hitung}) berbeda dari nilai yang sudah dibukukan per Surat Jalan "
                 "({buku}) lebih dari toleransi pembulatan. Tutup sisa tidak dijalankan — hubungi Finance untuk "
                 "memeriksa pesanan ini.")
PESAN_TUGAS_SIBUK = ("Tugas gudang pesanan ini sedang diproses (mis. sedang dikirim). Tunggu sebentar, muat ulang, "
                     "lalu coba lagi.")
PESAN_TITIPAN_GAGAL = "Kelebihan uang pesanan ini belum terpindah ke titipan pelanggan — hubungi Finance."


# ── Pembaca ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def _base(it: Dict[str, Any]) -> float:
    return round(float(it.get("base_quantity", it.get("quantity", 0)) or 0), 2)


def _nama(it: Dict[str, Any]) -> str:
    return str(it.get("product_name") or it.get("sku") or it.get("product_id") or "-")


def _satuan_dasar(it: Dict[str, Any]) -> str:
    return str(it.get("base_unit") or it.get("unit") or "")


def _gagal(blockers: List[str]) -> HTTPException:
    return HTTPException(status_code=409, detail=" ".join(blockers))


async def _load(order_id: str) -> Dict[str, Any]:
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    return order


async def _tasks(order_id: str) -> List[Dict[str, Any]]:
    return await db.wms_tasks.find({"order_id": order_id, "flow_type": "outbound"}, {"_id": 0}).to_list(1000)


def _shipped_by_product(tasks: List[Dict[str, Any]]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for t in tasks:
        if t.get("status") == "cancelled":
            continue
        pid = t.get("product_id") or ""
        out[pid] = round(out.get(pid, 0.0) + float(t.get("shipped_qty") or 0), 2)
    return out


def _roll_terkirim(tasks: List[Dict[str, Any]]) -> Dict[str, int]:
    """{barang: jumlah roll yang benar-benar berangkat}, dari pindaian kirim tugasnya."""
    out: Dict[str, set] = {}
    for t in tasks:
        if t.get("status") != "cancelled":
            out.setdefault(t.get("product_id") or "", set()).update(
                r for e in t.get("scan_log") or [] if e.get("scan_type") == "dispatch" for r in e.get("rolls") or [])
    return {k: len(v) for k, v in out.items() if v}


async def _per_baris(order: Dict[str, Any], shipped: Dict[str, float]) -> Dict[str, float]:
    """PP-27 (PG-007) — {id baris: jumlah terkirim}. Barang yang ada di beberapa baris dibagi menurut surat jalannya, sama dengan tagihan dan
    returnya (`baris_pesanan.kiriman_ke_baris`)."""
    from services import baris_pesanan
    from services import gl_service as gl
    semua = kunci_baris(order.get("items") or [])
    kirim: Dict[int, float] = {}
    if baris_pesanan.ada_kembar(order):
        for isi in baris_pesanan.kiriman_ke_baris(order, await gl._order_shipments(order["id"])).values():
            for it, q in isi:
                kirim[id(it)] = round(kirim.get(id(it), 0.0) + q, 4)
    return {lid: round(kirim.get(id(it), 0.0), 2) if baris_pesanan.kembar(order, it.get("product_id")) else shipped.get(it.get("product_id") or "", 0.0)
            for lid, it in semua}


def _kurang(order: Dict[str, Any], per_baris: Dict[str, float]) -> Dict[str, float]:
    """{barang: jumlah dasar yang tidak jadi dikirim}, dijumlahkan bila barangnya ada di beberapa baris."""
    out: Dict[str, float] = {}
    for lid, it in kunci_baris(order.get("items") or []):
        pid = it.get("product_id") or ""
        out[pid] = round(out.get(pid, 0.0) + max(_base(it) - per_baris.get(lid, 0.0), 0.0), 2)
    return {p: q for p, q in out.items() if q > EPS}


async def _blockers(order: Dict[str, Any], shipped: Dict[str, float]) -> List[str]:
    """Penolak §5.6 langkah 1 + §7 butir 9 (dibaca tanpa tulisan)."""
    st = order.get("status") or ""
    if st != STATUS_BOLEH:
        from services.so_tracker_service import STATUS_LABEL
        label = STATUS_MATI_LABEL.get(st) or STATUS_LABEL.get(st, st)
        from services.so_cancel_service import sj_gagal
        if st == "shipped" and (gagal := await sj_gagal(order["id"])):
            return [gagal]
        return [PESAN_STATUS.format(status=label or "-")]
    from services.tax_invoice_service import STATUS_TERBIT
    oid, out = order["id"], []
    async for f in db.tax_invoices.find({"order_id": oid, "status": {"$in": list(STATUS_TERBIT)},
                                         "doc_kind": {"$ne": "retur"}, "trigger": {"$ne": "ongkir"}}, {"_id": 0, "number": 1, "items": 1}):
        baris = [b for b in f.get("items") or [] if isinstance(b, dict)]
        if not (baris and all(b.get("shipment_id") for b in baris)):   # faktur per Surat Jalan: semua baris ber-SJ
            out.append(PESAN_FAKTUR.format(nomor=f.get("number") or "-"))
            break
    # G4-A — ongkir tetap ditagih; G6-B putaran 5 — nota koreksi harga ikut dihitung (`_nota_koreksi`)
    koreksi = {n["id"] async for n in db.credit_notes.find({"order_id": oid, "source": "amendment", "kind": "debit_note"}, {"_id": 0, "id": 1})}
    if any(isinstance(x, dict) and x.get("jenis") != "ongkir" and x.get("debit_note_id") not in koreksi
           for x in order.get("extra_billing_lines") or []):
        out.append(PESAN_TAGIHAN_TAMBAHAN)
    if await db.journal_entries.find_one({"source_type": "sales_order", "source_id": oid, "status": {"$ne": "void"}},
                                         {"_id": 0, "id": 1}):
        out.append(PESAN_JURNAL_PESANAN)
    async for sh in db.shipments.find({"order_id": oid, "status": {"$nin": ["cancelled", "void"]}},
                                      {"_id": 0, "id": 1, "shipment_no": 1, "gl_status": 1}):
        if sh.get("gl_status") == "not_required":
            continue
        if not await db.journal_entries.find_one(
                {"source_type": "shipment_revenue", "source_id": sh.get("id"), "status": {"$ne": "void"}},
                {"_id": 0, "id": 1}):
            out.append(PESAN_SJ_BELUM_JURNAL.format(nomor=sh.get("shipment_no") or sh.get("id")))
            break
    # Keputusan implementer (fix BTP-4 R10): jadwal termin mesin ikut nilai baru (`billing_schedule_service`), tetapi
    # rencana cicilan buatan orang sengaja tidak disentuh mesin — menutup sisa diam-diam akan tetap menagih cicilan atas
    # barang yang tidak dikirim.
    from services import payment_plan_service as _plans
    rencana = await _plans.get_manual("sales_order", oid)
    if rencana:
        out.append(PESAN_RENCANA_CICILAN.format(nomor=rencana.get("number") or rencana.get("id") or "-"))
    items = order.get("items") or []
    from services import special_order_tutup_sisa as _odk
    kurang_od, dipesan = [], {}
    for it in items:
        dipesan.setdefault(it.get("product_id") or "", []).append(it)
    for pid, baris in dipesan.items():   # barang di beberapa baris dinilai jumlah semuanya; pembagiannya di `_per_baris`
        b, s = round(sum(_base(it) for it in baris), 2), shipped.get(pid, 0.0)
        if s > b + EPS:
            out.append(PESAN_LEBIH_KIRIM.format(produk=_nama(baris[0]), kirim=s, pesan=b, satuan=_satuan_dasar(baris[0])))
        elif s + EPS < b:
            kurang_od += [it for it in baris if _odk.baris_pesanan_khusus(it)][:1]
    out += await _odk.penghalang(order, kurang_od, shipped)
    for pid, s in shipped.items():
        if s > EPS and pid not in dipesan:
            out.append(PESAN_LEBIH_KIRIM.format(produk=pid or "-", kirim=s, pesan=0, satuan=""))
    if not out and not any(s > EPS for s in shipped.values()):
        out.append(PESAN_TANPA_KIRIM)
    return out


# ── Rencana (murni, tanpa tulisan) ───────────────────────────────────────────────────────────────────────────────────
def _baris_baru(items: List[Dict[str, Any]], per_baris: Dict[str, float],
                roll: Optional[Dict[str, int]] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(baris yang tetap — jumlah dan rollnya turun ke terkirim, baris terkirim 0 yang keluar)."""
    tetap, keluar = [], []
    satu = {p for p in {i.get("product_id") for i in items} if sum(1 for i in items if i.get("product_id") == p) == 1}
    for lid, it in kunci_baris(items):
        b, s = _base(it), round(per_baris.get(lid, 0.0), 2)
        if s <= EPS:
            keluar.append(it)
            continue
        n = dict(it)
        n.setdefault("quantity_ordered_original", it.get("quantity"))   # sekali, tidak pernah ditimpa
        n.setdefault("base_quantity_ordered_original", b)
        jual_per_dasar = float(it.get("quantity") or 0) / b if b > 0 else 1.0   # pola outbound_picking (sell_per_base)
        n["base_quantity"] = s
        n["quantity"] = round(s * jual_per_dasar, PRESISI_JUMLAH_JUAL)
        if n.get("qty_rolls") not in (None, "") and it.get("product_id") in satu and (roll or {}).get(it["product_id"]):   # PP-03 (PG-744)
            n.setdefault("qty_rolls_ordered_original", it["qty_rolls"])
            n["qty_rolls"] = roll[it["product_id"]]
        if "reserved_qty" in n:   # invarian L4-BO: base_qty == reserved + backorder + interco
            n["reserved_qty"] = s
        for k in ("backorder_qty", "intercompany_pending_qty"):
            if k in n:
                n[k] = 0.0
        tetap.append(n)
    return tetap, keluar


def _paksa_dibukukan(priced: Dict[str, Any], booked: Dict[str, float]) -> Dict[str, Any]:
    """Angka pesanan = yang dibukukan per Surat Jalan: `grand_total` = pendapatan + PPN jurnal, `ppn_amount` = PPN
    jurnal. `net_subtotal` mengikuti (`grand − PPN`, atau `grand` bila harga termasuk PPN); selisih pembulatannya
    ditaruh di baris terakhir (`line_total` naik/turun, `discount_amount` menampung supaya `subtotal` = harga × jumlah
    tetap). DPP digeser sebanding selisih harga jual (DPP nilai lain ikut faktornya)."""
    grand = round(float(booked["revenue"]) + float(booked["ppn"]), 2)
    ppn = round(float(booked["ppn"]), 2)
    net = grand if priced.get("ppn_mode") == "included" else round(grand - ppn, 2)
    d_net = round(net - float(priced["net_subtotal"]), 2)
    d_ppn = round(ppn - float(priced["ppn_amount"]), 2)
    items = [dict(i) for i in priced["items"]]
    last = items[-1]
    if d_net:
        last["line_total"] = round(float(last.get("line_total") or 0) + d_net, 2)
        last["discount_amount"] = round(float(last.get("discount_amount") or 0) - d_net, 2)
    if d_ppn and "ppn_amount" in last:   # PPN dibulatkan per baris (TX-T1)
        last["ppn_amount"] = round(float(last["ppn_amount"]) + d_ppn, 2)
    jual_hitung = round(float(priced["grand_total"]) - float(priced["ppn_amount"]), 2)
    faktor = float(priced["dpp"]) / jual_hitung if jual_hitung > EPS else 1.0
    dpp = round(float(priced["dpp"]) + (round(grand - ppn, 2) - jual_hitung) * faktor, 2)
    return {"items": items, "total_amount": priced["total_amount"],
            "items_discount_total": round(float(priced["items_discount_total"]) - d_net, 2),
            "order_discount_amount": priced["order_discount_amount"],
            "discount_total": round(float(priced["discount_total"]) - d_net, 2),
            "net_subtotal": net, "dpp": dpp, "dpp_nilai_lain": priced.get("dpp_nilai_lain", False),
            "effective_rate": priced.get("effective_rate", priced.get("ppn_rate")),
            "ppn_amount": ppn, "grand_total": grand, "approval_amount": grand}


def id_susulan(order_id: str) -> str:
    """Id tetap nota penarikan koreksi untuk barang yang tidak jadi dikirim."""
    return f"cn_ts_{order_id}"


async def _nota_koreksi(order: Dict[str, Any], kurang: Dict[str, float]) -> Tuple[Dict[str, float], Optional[Dict[str, Any]]]:
    """G6-B putaran 5 → (nilai bertanda semua nota koreksi pesanan ini {revenue, ppn}, nota yang harus menyusul). Koreksi untuk
    barang yang tidak jadi dikirim ikut ditarik; nilainya sudah termasuk di yang pertama. Notanya ber-id tetap: sudah terbit
    sebelum prosesnya mati → tidak dihitung dua kali."""
    from services import gl_service as gl
    from services import koreksi_sesudah_retur as ksr
    eff = await gl.order_effective_totals(order)
    ppn = round(eff["ppn"] - float(order.get("ppn_amount") or 0), 2)
    nilai = {"revenue": round(eff["grand"] - float(order.get("grand_total") or 0) - ppn, 2), "ppn": ppn}
    susulan = await ksr.nilai_barang_kurang(order, kurang) if kurang else None
    if not susulan:
        return nilai, None
    susulan["id"] = id_susulan(order["id"])
    # nota debit baru terhitung di nilai pesanan sesudah menjadi baris tagihannya, bukan sejak notanya tersimpan (G7-T2)
    ada = await db.credit_notes.find_one({"id": susulan["id"]}, {"_id": 0, "kind": 1})
    if not ada or (ada["kind"] == "debit_note" and not any(
            x.get("debit_note_id") == susulan["id"] for x in order.get("extra_billing_lines") or [])):
        nilai = {"revenue": round(nilai["revenue"] + susulan["gross"] - susulan["ppn"], 2), "ppn": round(nilai["ppn"] + susulan["ppn"], 2)}
    return nilai, susulan


async def _rencana(order: Dict[str, Any]) -> Dict[str, Any]:
    """Semua angka tutup sisa dari dokumen saat ini — TANPA tulisan. `blockers` tidak kosong = tidak boleh jalan."""
    from services import credit_note_service as cns
    from services import gl_service as gl
    oid = order["id"]
    tasks = await _tasks(oid)
    shipped = _shipped_by_product(tasks)
    items = order.get("items") or []
    blockers = await _blockers(order, shipped)
    per_baris = await _per_baris(order, shipped)
    lines = []
    for lid, it in kunci_baris(items):
        b = _base(it)
        jual_per_dasar = float(it.get("quantity") or 0) / b if b > 0 else 1.0
        lines.append({"product_id": it.get("product_id") or "", "product_name": it.get("product_name") or "",
                      "unit": str(it.get("unit") or it.get("base_unit") or ""),
                      "qty_ordered": float(it.get("quantity") or 0),
                      "qty_shipped": round(per_baris[lid] * jual_per_dasar, PRESISI_JUMLAH_JUAL)})
    booked = await gl.order_revenue_recognized(oid)
    koreksi, susulan = await _nota_koreksi(order, _kurang(order, per_baris))
    before = (await gl.order_effective_totals(order))["grand"]   # sesudah nota koreksi; tanpa nota = `grand_total`
    after = round(float(booked["revenue"]) + float(booked["ppn"]), 2)
    from services.ar_allocation_service import uang_lama_belum_bertanda
    paid = cns._uang_pelanggan(order)
    ongkir = sum(float(x.get("gross") or 0) for x in order.get("extra_billing_lines") or [] if isinstance(x, dict) and x.get("jenis") == "ongkir")
    uang_muka = await gl.order_advance_unrecognized(order) + await uang_lama_belum_bertanda(order)
    excess = round(max(0.0, min(uang_muka, paid - after - ongkir)), 2)
    plan: Dict[str, Any] = {"blockers": blockers, "lines": lines, "tasks": tasks, "shipped": shipped, "per_baris": per_baris,
                            "booked": booked, "totals": None, "closed": [], "susulan": susulan, "ongkir": ongkir,
                            "grand_total_before": before, "grand_total_after": after,
                            "remaining_value": round(before - after, 2), "excess_to_deposit": excess, "paid": paid}
    if blockers:
        return plan
    tetap, keluar = _baris_baru(items, per_baris, _roll_terkirim(tasks))
    from services.config_service import compute_order_pricing
    from services.tax_config_service import potret_dokumen
    priced = await compute_order_pricing(
        tetap, order.get("entity_id"), float(order.get("order_discount_percent", 0) or 0),
        tax_override=(order.get("tax_override") or "").strip().lower() or None,
        snapshot=potret_dokumen(order))   # TX-T1 — aturan pajak saat pesanan dibuat
    batas = TOLERANSI_PER_BARIS * max(1, len(tetap)) + 1e-9
    pesanan = {k: round(float(booked[k]) - koreksi[k], 2) for k in ("revenue", "ppn")}   # yang dibukukan tanpa nota koreksinya
    if abs(pesanan["revenue"] + pesanan["ppn"] - float(priced["grand_total"])) > batas or \
            abs(pesanan["ppn"] - float(priced["ppn_amount"])) > batas:
        blockers.append(PESAN_SELISIH.format(
            hitung=rupiah(float(priced["grand_total"]) + koreksi["revenue"] + koreksi["ppn"]), buku=rupiah(after)))
        return plan
    plan.update({"totals": _paksa_dibukukan(priced, pesanan), "closed": keluar})
    return plan


def _ringkas(plan: Dict[str, Any]) -> Dict[str, Any]:
    return {"allowed": not plan["blockers"], "blockers": list(plan["blockers"]), "lines": plan["lines"],
            "grand_total_before": plan["grand_total_before"], "grand_total_after": plan["grand_total_after"],
            "remaining_value": plan["remaining_value"], "excess_to_deposit": plan["excess_to_deposit"]}


async def preview(order: Dict[str, Any]) -> Dict[str, Any]:
    """Ringkasan sebelum-sesudah untuk dialog: `{allowed, blockers, lines[{product_id, product_name, unit, qty_ordered,
    qty_shipped}], grand_total_before, grand_total_after, remaining_value, excess_to_deposit}`. Tanpa tulisan."""
    return _ringkas(await _rencana(order))


async def assess(order: Dict[str, Any]) -> Dict[str, Any]:
    """Penilai `so_cancel_service.ASSESSORS["close_remaining"]`: nominal kebijakan = nilai sisa (§5.2), kelebihan uang
    ke titipan, pratinjau. Tidak mungkin ditutup → 409 berpesan."""
    plan = await _rencana(order)
    if plan["blockers"]:
        raise _gagal(plan["blockers"])
    return {"amount": plan["remaining_value"], "excess": plan["excess_to_deposit"], "preview": _ringkas(plan)}


# ── Eksekusi ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _klaim_tugas(order_id: str, actor_name: str) -> Dict[str, str]:
    """Klaim setiap tugas outbound terbuka pesanan ini → {id tugas: token}. Pengiriman yang sedang berjalan memegang
    kunci tugasnya, dan eskalasi yang sedang diselesaikan (`resolving`) sedang menulis pesanan → 409 (semua klaim yang
    sudah didapat dilepas). Klaim tutup sisa yang prosesnya mati diambil alih: kunci pesanannya sudah di tangan."""
    from services import atomic_claim as _saga
    tokens: Dict[str, str] = {}
    async for t in db.wms_tasks.find({"order_id": order_id, "flow_type": "outbound",
                                      "status": {"$nin": list(TASK_TERMINAL)}}, {"_id": 0, "id": 1, "status": 1}):
        try:
            doc = await _saga.ambil_alih("wms_tasks", t["id"], SAGA_ACTION, paksa=True) or await _saga.claim(
                "wms_tasks", t["id"], SAGA_ACTION, actor=actor_name, niat={"order_id": order_id},
                precondition={"status": t["status"], "escalation.status": {"$ne": "resolving"}})
        except HTTPException as exc:
            await _lepas_tugas(tokens)
            raise HTTPException(status_code=409, detail=PESAN_TUGAS_SIBUK) from exc
        tokens[t["id"]] = doc[_saga.LOCK]["token"]
    return tokens


async def _lepas_tugas(tokens: Dict[str, str]) -> None:
    from services import atomic_claim as _saga
    for tid, tok in tokens.items():
        await _saga.release("wms_tasks", tid, tok)


def _ditutup(tasks: List[Dict[str, Any]], waktu: str) -> List[Dict[str, Any]]:
    """Tugas yang sudah ditutup oleh tutup sisa yang dimulai `waktu` (stempel niatnya)."""
    return [t for t in tasks if (t.get("close_remaining") or {}).get("at") == waktu]


async def _tutup_tugas(plan: Dict[str, Any], tokens: Dict[str, str], actor_name: str, reason: str, now: str) -> Dict[str, Any]:
    """Tugas terbuka: terkirim 0 → `cancelled`; terkirim sebagian → qty = terkirim, `dispatched`. Eskalasi yang menunggu
    ikut ditutup. → {cancelled, closed, picked_ids (roll sudah diambil tetapi belum berangkat)}, termasuk yang sudah
    ditutup sebelum prosesnya mati."""
    from services import atomic_claim as _saga
    from services import outbound_task_state as _ots
    why = f"Sisa pesanan ditutup: {reason}"
    out: Dict[str, Any] = {"cancelled": 0, "closed": 0, "picked_ids": []}
    selesai = {t["id"] for t in _ditutup(plan["tasks"], now)}
    for t in plan["tasks"]:
        tok = tokens.get(t["id"])
        if not tok and t["id"] not in selesai:
            continue
        out["picked_ids"] += [e.get("roll_id") for e in t.get("scan_log") or []
                              if e.get("scan_type") == "pick" and e.get("roll_id")]
        if t.get("task_subtype") == "sample_cut" and t.get("roll_id"):
            out["picked_ids"].append(t["roll_id"])
        if t["id"] in selesai:
            out["closed" if t.get("status") == "dispatched" else "cancelled"] += 1
            continue
        shipped = round(float(t.get("shipped_qty") or 0), 2)
        jejak = {"at": now, "by": actor_name, "reason": reason, "quantity_before": t.get("quantity"),
                 "shipped_qty": shipped}
        fields: Dict[str, Any] = {"close_remaining": jejak}
        if (t.get("escalation") or {}).get("status") in ("pending_review", "open"):
            fields.update({"escalation.status": "cancelled", "escalation.cancelled_at": now,
                           "escalation.resolution_notes": f"Eskalasi ditutup: {why}"})
        if shipped > EPS:
            fields["quantity"] = shipped
            to = "dispatched"
        else:
            fields.update({"cancel_reason": why, "cancelled_by": actor_name, "cancelled_at": now})
            to = "cancelled"
        got = await _ots.transition(t["id"], "close_remaining", to, actor_name=actor_name, set_fields=fields,
                                    extra_filter={f"{_saga.LOCK}.token": tok}, unset=[_saga.LOCK], note=why,
                                    prev_status=t.get("status"))
        if not got:
            raise RuntimeError(f"tugas {t['id']} berubah saat sisa pesanan ditutup")
        tokens.pop(t["id"], None)
        out["closed" if to == "dispatched" else "cancelled"] += 1
    return out


def _alokasi(order: Dict[str, Any], tasks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Alokasi bertugas → qty = terkirim tugasnya (0 → keluar). Yang tugasnya tidak pernah lahir (C5: menunggu syarat bayar) keluar juga,
    rollnya sudah dilepas; yang ditutup tugas lama tanpa tautan dibiarkan (data lama)."""
    from services.fulfillment_status import belum_bertugas
    belum = {a.get("id") for a in belum_bertugas({**order, "closed_short": None}, tasks)[0]}
    tertaut = {t.get("allocation_id") for t in tasks if t.get("allocation_id")}
    kirim: Dict[str, float] = {}
    for t in tasks:
        if t.get("allocation_id") and t.get("status") != "cancelled":
            kirim[t["allocation_id"]] = round(kirim.get(t["allocation_id"], 0.0) + float(t.get("shipped_qty") or 0), 2)
    out = []
    for a in order.get("allocations") or []:
        aid = a.get("id")
        if aid and aid in belum:
            continue
        if not aid or aid not in tertaut:
            out.append(a)
        elif kirim.get(aid, 0.0) > EPS:
            out.append({**a, "quantity": kirim[aid]})
    return out


def _backorder_ditutup(order: Dict[str, Any], now: str) -> List[Dict[str, Any]]:
    out = []
    for b in order.get("backorders") or []:
        qty = round(float(b.get("backorder_qty") or 0), 2)
        if b.get("status") != "fulfilled" and qty > EPS:
            # G5-B — janjinya ikut dilepas: barangnya langsung ditawarkan ke pesanan yang menunggu
            out.append({**{k: v for k, v in b.items() if k not in ("kedatangan", "lot_hold", "mutu_tahan", "lot_wait")},
                        "backorder_qty": 0.0, "status": "closed", "closed_qty": qty, "closed_at": now, "updated_at": now})
        else:
            out.append(b)
    return out


def _id_baris_baru(order: Dict[str, Any], plan: Dict[str, Any]) -> Dict[str, Any]:
    """Alokasi sesudah ditutup; barang kembar yang barisnya keluar: id baris yang tersisa disusun lagi."""
    from services import baris_pesanan
    alokasi = _alokasi(order, plan["tasks"])
    if not baris_pesanan.ada_kembar(order):
        return {"allocations": alokasi}
    isi = baris_pesanan.tanpa_baris({**order, "allocations": alokasi, "backorders": []}, [lid for lid, q in plan["per_baris"].items() if q <= EPS])
    return {k: v for k, v in isi.items() if k != "backorders"}


def _patch(order: Dict[str, Any], plan: Dict[str, Any], actor: Dict[str, Any], reason: str, request_id: str,
           now: str) -> Dict[str, Any]:
    from services.ar_allocation_service import payment_status
    name = str(actor.get("name") or "")
    totals = plan["totals"]
    keluar = [{**it, "closed_at": now, "closed_by": name, "closed_reason": reason, "request_id": request_id}
              for it in plan["closed"]]
    patch: Dict[str, Any] = {
        **totals,
        "payment_status": payment_status(plan["grand_total_after"] + plan["ongkir"], plan["paid"]),
        "closed_lines": [*(order.get("closed_lines") or []), *keluar],
        "backorders": _backorder_ditutup(order, now), "has_backorder": False,
        **_id_baris_baru(order, plan),
        "closed_short": {
            "at": now, "by": name, "by_id": str(actor.get("id") or ""), "reason": reason, "request_id": request_id,
            "grand_total_before": plan["grand_total_before"], "grand_total_after": plan["grand_total_after"],
            "document_total_before": order.get("grand_total"),   # tanpa nota koreksi; dibandingkan penjaga data (INV-AMD-03)
            "remaining_value": plan["remaining_value"], "excess_to_deposit": plan["excess_to_deposit"],
            # Tugas 5 — komisi bulan penutupan dikoreksi dari dasar ASLI pesanan (bukan hitungan ulang). Isian baris
            # yang dibaca `commission_rules.hitung_baris` (jumlah dasar tanpa pembulatan, jumlah jual, harga, diskon, nilai
            # baris) ikut disimpan supaya bulan yang sudah berakrual dihitung ulang PERSIS sama (batas margin & pita harga
            # membaca nilai baris).
            "commission_basis": (order.get("closed_short") or {}).get("commission_basis") or {"grand_total": plan["billed"],   # nilai tagihan, seperti komisi pesanan yang tidak ditutup
                                 "items": [{"product_id": it.get("product_id"),
                                            "base_quantity": float(it.get("base_quantity", it.get("quantity", 0)) or 0),
                                            "quantity": it.get("quantity"), "price": it.get("price"),
                                            "discount_percent": it.get("discount_percent", 0),
                                            "line_total": it.get("line_total")}
                                           for it in order.get("items") or []]}},
        "updated_at": now}
    if plan["excess_to_deposit"] > EPS and not order.get("advance_to_deposit"):
        # P1-F (R1-10) — bersama perubahan statusnya: proses yang putus sesudah ini masih tahu berapa yang harus dipindah
        from services.ar_receipt_service import penanda_titipan
        patch["advance_to_deposit"] = penanda_titipan(plan["excess_to_deposit"], reason, f"{SUMBER_TITIPAN}:{order['id']}",
                                                      KATA_TITIPAN, actor, now)
    if request_id:
        patch["cancel_request_id"] = request_id   # penanda eksekusi permintaan ini — dibaca `so_cancel_service`
    return patch


async def _pindah_kelebihan(order_id: str, actor: Dict[str, Any], reason: str) -> Dict[str, Any]:
    """Langkah 6 — kelebihan → titipan (inti pesanan batal). Nominalnya sudah tertulis bersama perubahan statusnya
    (`_patch`); tanpa penanda (pesanan yang tertutup sebelum P1-F) dihitung `ar_receipt_service.kelebihan_uang_muka`.

    Galat APA PUN di langkah ini tidak menggagalkan tutup sisa yang sudah terjadi: hasil membawa `advance_to_deposit_error`
    (layar menampilkannya), Finance diberi tahu tingkat `critical` (tinjauan akhir I3), dan pemindahannya diteruskan
    penyapu atau tombol Lanjutkan di Posting Gagal (`titipan_pesanan`). Galat di dalam inti sudah diberitahukan inti;
    pemberitahuan kembarnya disaring dedupe notifikasi (jenis & ref sama, belum dibaca)."""
    from services import ar_receipt_service as _ar
    fresh: Dict[str, Any] = {"id": order_id}
    kelebihan: Optional[float] = None   # None = belum terhitung saat galat
    try:
        fresh = await _load(order_id)
        tanda = fresh.get("advance_to_deposit") or {}
        if tanda:
            kelebihan = float(tanda.get("amount") or 0)
        else:
            fresh, kelebihan = await _ar.kelebihan_uang_muka(order_id)
        moved = await _ar.pindah_uang_muka_ke_titipan(fresh, actor, reason, kelebihan, f"{SUMBER_TITIPAN}:{order_id}", KATA_TITIPAN)
        # sudah pindah sebelum servernya mati: nominalnya tetap disebut
        return {"advance_to_deposit": moved or (float(tanda.get("amount") or 0) if tanda.get("deposit_done") else 0.0)}
    except Exception as exc:  # noqa: BLE001 — sisa sudah ditutup; pemindahan aman diulang (Finance diberi tahu)
        logger.error("Kelebihan uang pesanan %s (tutup sisa) gagal dipindah ke titipan: %s", order_id, exc)
        await _ar._beri_tahu_finance_titipan(fresh, kelebihan, reason, galat=str(exc) or type(exc).__name__,
                                             kata=KATA_TITIPAN)
        return {"advance_to_deposit": 0.0, "advance_to_deposit_error": PESAN_TITIPAN_GAGAL}


async def execute_close_remaining(order_id: str, actor: Dict[str, Any], reason: str,
                                  request_id: str = "") -> Dict[str, Any]:
    """Tutup sisa pesanan `partially_shipped` — §5.6 langkah 1–8 (lihat kepala modul). Izin, kepemilikan, dan alasan
    sudah diperiksa pemanggil; penolak diperiksa LAGI di sini (keadaan bisa berubah selama permintaan menunggu).
    → dokumen pesanan sesudahnya + ringkasan (`advance_to_deposit`, `closed_value`, `released_qty`, `tasks_*`).
    G6-B — berjalan sambil memegang kunci pesanan."""
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(order_id, "tutup sisa pesanan"):
        hasil = await _tutup_sisa(order_id, actor, reason, request_id)
        from services import permintaan_perubahan_service as pps   # tidak ada lagi yang bisa dikoreksi
        await pps.tutup_yang_mustahil(order_id)
        return hasil


async def _tutup_sisa(order_id: str, actor: Dict[str, Any], reason: str, request_id: str) -> Dict[str, Any]:
    from services import atomic_claim as _saga
    plan = await _rencana(await _load(order_id))
    if plan["blockers"]:
        raise _gagal(plan["blockers"])
    kunci = await _saga.claim("sales_orders", order_id, SAGA_ACTION, precondition={"status": STATUS_BOLEH},
                              actor=str(actor.get("name") or ""), niat={
                                  "reason": reason, "request_id": request_id, "waktu": now_iso(),
                                  "pelaku": {k: actor.get(k) for k in ("id", "name", "role")}})
    return await _jalankan(kunci, actor)


async def lanjutkan(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Pelanjut `niat.PELANJUT_KUNCI`. `doc` = pesanannya, atau tugas gudangnya (kuncinya mengikuti pesanannya)."""
    from services import atomic_claim as _saga
    from services import permintaan_perubahan_service as pps
    from services import so_cancel_service as scs
    from services.pesanan_tuntas import ambil_yang_mati, kunci_pesanan
    tugas = doc.get("flow_type") == "outbound"
    oid = (doc.get("order_id") or "") if tugas else doc["id"]
    async with kunci_pesanan(oid, "tutup sisa pesanan", kecuali=oid):
        if tugas and not await db.sales_orders.find_one({"id": oid, f"{_saga.LOCK}.action": SAGA_ACTION}, {"_id": 1}):
            await _saga.release("wms_tasks", doc["id"], doc[_saga.LOCK]["token"])   # pesanannya tidak sedang ditutup
            return {}
        kunci = await ambil_yang_mati("sales_orders", {"id": oid}, SAGA_ACTION, oid)
        n = kunci[_saga.LOCK]["niat"]
        pelaku = await db.users.find_one({"id": n["pelaku"].get("id") or "__none__"}, {"_id": 0, "password_hash": 0}) or {}
        actor = {**pelaku, **{k: v for k, v in n["pelaku"].items() if v}}
        hasil = await _jalankan(kunci, actor)
        await pps.tutup_yang_mustahil(oid)
        await scs.tutup_permintaan(oid, n["request_id"], actor, hasil)
        return hasil


async def alasan_jangan_lepas(doc: Dict[str, Any]) -> str:
    """Untuk Kunci Saga: nota penarikannya sudah terbit tetapi pesanannya belum tertutup. Kuncinya dilepas = barangnya masih bisa
    dikirim padahal tagihannya sudah dikurangi (G6-B), jadi hanya bisa diteruskan."""
    nota = await db.credit_notes.find_one({"id": id_susulan(doc["id"]), "status": {"$ne": "void"}}, {"_id": 0, "number": 1})
    if not nota or doc.get("status") != STATUS_BOLEH:
        return ""
    return (f"Tutup sisa ini sudah menerbitkan nota {nota.get('number') or ''} untuk barang yang tidak jadi dikirim. Bila kuncinya "
            "dilepas, barangnya masih bisa dikirim padahal tagihannya sudah dikurangi. Tekan Lanjutkan untuk menyelesaikannya.")


async def _jalankan(order: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Semua langkah tutup sisa di bawah kunci `order_close_remaining`; tiap langkah aman diulang."""
    from services import atomic_claim as _saga
    from services import special_order_tutup_sisa as _odk
    from services.fulfillment_status import recompute_so_status
    kunci, oid, name = order[_saga.LOCK], order["id"], str(actor.get("name") or "")
    n = kunci["niat"]
    reason = n["reason"]
    dilanjutkan = "sejak" in kunci
    if (order.get("closed_short") or {}).get("at") != n["waktu"]:
        released = await _tutup(order, actor, dilanjutkan)
    else:   # tertutup sebelum prosesnya mati: ekor tulisan pesanannya, lalu turunannya
        from services import alokasi_pesanan as ap
        await ap.rapikan(order)
        from services.roll_service import dilepas_dari
        released = await dilepas_dari(oid, n["waktu"])
    awal = kunci["langkah"]["awal"]
    tertutup = _ditutup(await _tasks(oid), n["waktu"])
    tugas = {"closed": sum(t.get("status") == "dispatched" for t in tertutup)}
    tugas["cancelled"] = len(tertutup) - tugas["closed"]
    try:
        await recompute_so_status(oid)   # `fulfillment` + status turunan (semua tugas kini terminal → shipped)
        from services import turunan_pesanan   # SKM-16
        await turunan_pesanan.tutup(oid, actor, f"Sisa pesanan ditutup: {reason}")
        try:   # G1-H — pesanan khusus asalnya ikut "Dikirim"/"Selesai" dengan keterangan "ditutup, kurang x"
            await _odk.catat_ditutup({**order, "items": awal["items"]}, dict(awal["kurang"]), name, reason, f"{SAGA_ACTION}:{oid}")
        except Exception as exc:  # noqa: BLE001 — sisa pesanan sudah tertutup
            logger.warning("Status pesanan khusus sesudah tutup sisa %s gagal: %s", oid, exc)
        hasil = await _pindah_kelebihan(oid, actor, reason)
        from services import ar_allocation_service as _aas   # status bayar dan sisa nota kredit terhadap nilai barunya
        await _aas._segarkan(oid)
        from services import faktur_koreksi
        await faktur_koreksi.segarkan_aman(oid)
        await _sesudah(order, awal, actor, reason, n["request_id"], released, tugas, hasil)
    except Exception as exc:   # sudah tertutup: sisanya diteruskan `lanjutkan`
        await _saga.mark_failed("sales_orders", oid, str(getattr(exc, "detail", None) or exc), kunci["token"])
        raise
    from services.so_delivery_service import complete_if_all_pod
    await complete_if_all_pod(oid, name)   # PP-27 (PG-743) — semua kirimannya sudah diterima sebelum sisanya ditutup: Selesai sekarang
    await _saga.release("sales_orders", oid, kunci["token"])
    out = await _load(oid)
    out.update(hasil)
    # 2026-10 — dokumen pemenuhan (transfer/PR) TIDAK ikut ditutup otomatis (A3, di luar cakupan): disebut di respons.
    refs = {p.get("ref_number") for d in (order.get("fulfillment_decisions") or [])
            for p in (d.get("parts") or []) if p.get("ref_number")}
    refs.update(await _odk.pr_terbuka({**order, "items": awal["items"]}))
    out.update({"closed_value": awal["remaining_value"], "released_qty": released,
                "tasks_cancelled": tugas["cancelled"], "tasks_closed": tugas["closed"],
                "open_fulfillment_refs": sorted(refs)})
    return out


async def _tutup(order: Dict[str, Any], actor: Dict[str, Any], dilanjutkan: bool) -> float:
    """Langkah 3–7 sampai pesanannya tertutup → panjang roll yang dilepas. Belum ada yang tertulis lalu ditolak → semua kunci
    dilepas; sudah ada → kuncinya tinggal beserta sebabnya dan diteruskan dari Kunci Saga."""
    from services import atomic_claim as _saga
    from services.gl_service import order_grand_total
    from services.roll_service import dilepas_dari, release_order_rolls
    from services.sales_order_helpers import so_transition
    kunci, oid, name = order[_saga.LOCK], order["id"], str(actor.get("name") or "")
    n = kunci["niat"]
    reason = n["reason"]
    tokens: Dict[str, str] = {}
    try:
        tokens = await _klaim_tugas(oid, name)
        from services import gl_service as gl
        from services.ar_allocation_service import tandai_uang_lama
        if await tandai_uang_lama(oid):   # P1-F — uang lama yang belum bertanda ikut pindah
            order = {**order, "payments": (await _load(oid)).get("payments")}
        await gl.seimbangkan_uang_muka(oid)   # G6-C — titipannya dihitung dari uang muka yang benar-benar belum terpakai
        plan = await _rencana(order)   # dari keadaan terkunci: pengiriman di antaranya ikut terhitung
        if plan["blockers"]:
            raise _gagal(plan["blockers"])
        awal = (kunci.get("langkah") or {}).get("awal")
        if not awal:   # dibaca sekali sebelum tulisan pertama: sesudah notanya terbit, nilai "sebelum"-nya sudah lain
            awal = {**{k: plan[k] for k in ("grand_total_before", "grand_total_after", "remaining_value", "excess_to_deposit", "paid")},
                    "billed": order_grand_total(order), "closed": [it.get("product_id") for it in plan["closed"]],
                    "kurang": [[lid, _base(it) - plan["per_baris"][lid]] for lid, it in kunci_baris(order.get("items") or [])],
                    "items": [{k: it.get(k) for k in KOLOM_BARIS if k in it}
                              for it in order.get("items") or []]}
            await _saga.catat("sales_orders", order, awal=awal)
        plan.update({k: awal[k] for k in ("grand_total_before", "grand_total_after", "remaining_value", "excess_to_deposit", "paid", "billed")})
    except Exception as exc:
        if dilanjutkan and await _sudah_menulis(oid, n["waktu"]):
            await _tandai_gagal(oid, kunci["token"], tokens, exc)
        else:
            await _lepas_tugas(tokens)
            await _saga.release("sales_orders", oid, kunci["token"])
        raise
    try:
        if plan["susulan"]:   # selagi pesanannya masih utuh: diulang sesudah mati tidak menarik koreksinya dua kali
            from services import koreksi_sesudah_retur as ksr
            await ksr.susulkan_barang_kurang(oid, plan["susulan"], plan["susulan"]["id"], "Sisa pesanan ditutup, barangnya tidak "
                                             "jadi dikirim", {**actor, "name": name})
        tugas = await _tutup_tugas(plan, tokens, name, reason, n["waktu"])
        released = await release_order_rolls(oid, return_to_rack_ids=tugas["picked_ids"],
                                             why=f"Sisa pesanan ditutup: {reason}", kunci=n["waktu"])
        if dilanjutkan:   # sebagian mungkin sudah lepas sebelum prosesnya mati
            released = await dilepas_dari(oid, n["waktu"])
        await so_transition(oid, [STATUS_BOLEH], "shipped", name, SAGA_ACTION,
                            _patch(order, plan, actor, reason, n["request_id"], n["waktu"]), lepas_kunci=False)
    except Exception as exc:
        await _tandai_gagal(oid, kunci["token"], tokens, exc)
        raise
    return released


async def _sudah_menulis(order_id: str, waktu: str) -> bool:
    """Nota penarikannya sudah terbit, atau ada tugas gudang yang sudah ditutup."""
    return bool(_ditutup(await _tasks(order_id), waktu)
                or await db.credit_notes.find_one({"id": id_susulan(order_id), "status": {"$ne": "void"}}, {"_id": 1}))


async def _tandai_gagal(order_id: str, token: str, tokens: Dict[str, str], exc: Exception) -> None:
    from services import atomic_claim as _saga
    sebab = str(getattr(exc, "detail", None) or exc)
    for tid, tok in tokens.items():   # tugas yang belum tertutup tetap terkunci: pesanan setengah tertutup tidak boleh dikirim
        await _saga.mark_failed("wms_tasks", tid, f"tutup sisa pesanan terhenti: {sebab}", tok)
    await _saga.mark_failed("sales_orders", order_id, f"tutup sisa terhenti sesudah tulisan pertama: {sebab}", token)


async def _sesudah(order: Dict[str, Any], awal: Dict[str, Any], actor: Dict[str, Any], reason: str, request_id: str,
                   released: float, tugas: Dict[str, Any], hasil: Dict[str, Any]) -> None:
    """Langkah 8 + turunan: jadwal tagihan & saldo pelanggan, linimasa, audit, notifikasi sales pemilik. Best-effort —
    sisa pesanan sudah tertutup."""
    from dependencies import audit
    from services import billing_schedule_service as _bss
    from services import customer_balance_service as _cbs
    from services.so_override_service import notify_sales
    oid, name = order["id"], str(actor.get("name") or "")
    await _bss.kait_aman("tutup sisa pesanan", _bss.on_order_changed, oid)
    await _cbs.refresh_safe(order.get("customer_id") or "", order.get("entity_id") or "")
    ringkas = (f"Nilai pesanan {rupiah(awal['grand_total_before'])} → {rupiah(awal['grand_total_after'])} "
               f"(sisa {rupiah(awal['remaining_value'])} ditutup).")
    titipan = float(hasil.get("advance_to_deposit") or 0)
    if titipan:
        ringkas += f" Kelebihan {rupiah(titipan)} jadi titipan pelanggan."
    # G7-T2 — sekali, juga bila diteruskan sesudah servernya mati
    if not await db.audit_logs.find_one({"action": "so_remaining_closed", "entity_id": oid}, {"_id": 1}):
        await audit(name, "so_remaining_closed", "sales_order", oid,
                    {"request_id": request_id, "grand_total_before": awal["grand_total_before"],
                     "grand_total_after": awal["grand_total_after"], "remaining_value": awal["remaining_value"],
                     "closed_lines": awal["closed"], "released_qty": released,
                     "tasks_cancelled": tugas["cancelled"], "tasks_closed": tugas["closed"],
                     "advance_to_deposit": titipan}, reason)
    try:
        baru = (await db.sales_orders.update_one({"id": oid, "timeline.event": {"$ne": "remaining_closed"}}, {"$push": {"timeline": {
            "event": "remaining_closed", "label": "Dikirim — sisa ditutup", "actor": name, "at": now_iso(),
            "note": f"{ringkas} Alasan: {reason}"}}})).modified_count
    except Exception as exc:  # noqa: BLE001
        baru = 1
        logger.warning("Linimasa tutup sisa pesanan %s gagal: %s", oid, exc)
    if not baru:
        return
    try:
        await notify_sales(order, actor, f"{order.get('number')} — sisa pesanan ditutup oleh {name}",
                           f"{ringkas} Alasan: {reason or '-'}")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Notifikasi sales tutup sisa pesanan %s gagal: %s", oid, exc)
