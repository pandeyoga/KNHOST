"""PP-12 — penyusun tagihan barang dari PO (`POST /api/vendor-bills`). Isinya diperiksa `services/isi_tagihan.py`.

Yang disepakati di PO ikut ke tagihannya: diskon barang, diskon pesanan, harga yang sudah termasuk PPN, dan termin. PT tagihan = PT PO-nya.
Satu faktur boleh memuat baris dari beberapa PO pemasok yang sama (PG-1117) dan dua harga untuk barang yang sama (PG-1352). Satuan di
faktur boleh beda dari PO: nilainya tetap menurut faktur, jumlah pembandingnya diubah ke satuan PO.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional, Tuple

from core_utils import now_iso, rupiah, timeline_entry
from db import db
from services import isi_tagihan as isi
from services.vendor_bill_service import ensure_line_ids, next_bill_number, po_line_id

logger = logging.getLogger(__name__)
BELUM_BISA = ("waiting_approval", "rejected", "cancelled")
#: Label Riwayat (A2, pelatihan 18 Nov).
LABEL_COCOK = {"matched": "cocok bersih", "warning": "ada selisih (perlu persetujuan)", "blocked": "belum bisa menjadi hutang"}


@asynccontextmanager
async def kunci_po(po_ids: List[str], aksi: str, actor: Dict[str, Any], kirim: str = ""):
    """FN-02 — hitung sisa → simpan/kirim diserialkan per PO. Beberapa PO dikunci berurutan supaya dua faktur tidak saling menunggu.
    `kirim` = id tagihan yang dibuat lalu langsung dikirim: tersimpan di kunci PO pertama, jadi yang mati di tengah diteruskan penyapu."""
    from services import atomic_claim as saga
    from services.niat import pelaku
    dipegang: List[str] = []
    try:
        for i, pid in enumerate(sorted(po_ids)):
            if kirim and i == 0:
                await saga.claim("purchase_orders", pid, "vendor_bill_buat_kirim", actor=actor.get("name", ""),
                                 niat={"bill_id": kirim, "pelaku": pelaku(actor)})
            else:
                await saga.claim("purchase_orders", pid, aksi, actor=actor.get("name", ""))
            dipegang.append(pid)
        yield
    finally:
        for pid in dipegang:
            await saga.release("purchase_orders", pid)


def _tolak_status_po(po: Dict[str, Any]) -> None:
    if po.get("status") not in BELUM_BISA:
        return
    from services.grir_service import po_status_label
    from services.po_penolakan import ada_diterima
    langkah = ("Barangnya sudah diterima: buka PO itu lalu tekan \"Lanjutkan PO ini\", sesudah itu bisa ditagih."
               if po["status"] == "rejected" and ada_diterima(po) else "Yang bisa ditagih hanya PO yang sudah disetujui dan diterima.")
    raise isi.tolak(f"PO {po.get('po_number') or ''} {po_status_label(po['status'])}, belum bisa ditagih. {langkah}")


async def periksa_po(pos: List[Dict[str, Any]], entity_id: str) -> str:
    """PO-nya boleh ditagih dalam SATU faktur? → PT tagihannya (PT PO-nya)."""
    utama = pos[0]
    mode = await mode_harga(utama)
    for po in pos:
        _tolak_status_po(po)
        nomor = po.get("po_number") or ""
        if po is not utama and not _pemasok_sama(po, utama):
            raise isi.tolak(f"PO {nomor} dari pemasok lain, atau pemasoknya belum jelas. Satu tagihan hanya untuk satu pemasok.")
        if (po.get("entity_id") or "") != (utama.get("entity_id") or ""):
            raise isi.tolak(f"PO {nomor} milik PT lain. Satu tagihan hanya untuk satu PT.")
        if (mode_ini := await mode_harga(po)) != mode:
            raise isi.tolak(f"Harga di PO {nomor} {'sudah' if mode_ini == 'included' else 'belum'} termasuk PPN, tidak sama dengan PO yang lain. "
                            "Catat sebagai tagihan terpisah.")
        if (po.get("tax_mode") == "non_ppn") != (utama.get("tax_mode") == "non_ppn"):
            raise isi.tolak(f"PO {nomor} dan PO yang lain tidak sama-sama ber-PPN. Catat sebagai tagihan terpisah.")
    pt = utama.get("entity_id") or entity_id
    if entity_id and entity_id != pt:
        raise isi.tolak("PT tagihan mengikuti PO-nya. Pindah ke PT pemilik PO itu, lalu buat tagihannya.")
    return pt


def _pemasok_sama(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Dibandingkan id-nya. Tanpa id (PO lama), namanya; yang kosong tidak pernah sama dengan apa pun."""
    if a.get("supplier_id") or b.get("supplier_id"):
        return a.get("supplier_id") == b.get("supplier_id")
    nama = isi.kunci_nama(a.get("supplier_name"))
    return bool(nama) and nama == isi.kunci_nama(b.get("supplier_name"))


async def mode_harga(po: Dict[str, Any], tanggal: str = "") -> str:
    """Harga di PO ini sudah (`included`) atau belum (`excluded`) termasuk PPN. Ikut harganya (`harga_beli.dasar_ppn`, PP-07); PO yang tidak
    mencatatnya ikut pengaturan PT-nya pada tanggal tagihannya."""
    from services import tax_config_service as tcs
    from services.config_resolver import saat_tanggal
    from services.harga_beli import dasar_ppn
    from services.supplier_service import ppn_mode_of
    tercatat = ppn_mode_of(dasar_ppn(po))
    return tercatat or tcs.potret(await tcs.tax_settings(po.get("entity_id") or "", saat_tanggal(tanggal) if tanggal else None))["ppn_mode"]


def _cari_baris(po: Dict[str, Any], line: Any) -> Tuple[int, Dict[str, Any]]:
    """FN-02 — tiap baris tagihan menunjuk SATU baris PO; barang yang ada di beberapa baris PO wajib memilih barisnya."""
    cands = [(i, it) for i, it in enumerate(po.get("items", [])) if it.get("product_id") == line.product_id]
    if line.po_line_id:
        cands = [c for c in cands if po_line_id(c[1], c[0]) == line.po_line_id]
    elif line.po_line_code and len(cands) > 1:
        satu = [c for c in cands if c[1].get("line_code") == line.po_line_code]
        cands = satu if len(satu) == 1 else cands
    if not cands:
        raise isi.tolak(f"Barang {line.product_id} tidak ada di PO {po.get('po_number')}" + (f" pada baris {line.po_line_id}." if line.po_line_id else "."))
    if len(cands) > 1:
        raise isi.tolak(f"Barang {cands[0][1].get('product_name') or line.product_id} ada di {len(cands)} baris PO. Pilih baris PO yang ditagih.")
    return cands[0]


#: Satuan yang lazim di faktur kain dan benang; hanya yang bisa diubah ke satuan PO-nya yang ditawarkan.
SATUAN_FAKTUR = ("yard", "meter", "kg")


async def konteks(po: Dict[str, Any]) -> Dict[str, Any]:
    """Isian form tagihan untuk satu PO. Batas selisih, aturan PPN, dan harga pembandingnya sama dengan yang dipakai server saat disimpan,
    jadi perkiraan di layar tidak berbeda dari hasilnya (S2, pelatihan 18 Nov)."""
    from services import uom_service as u
    from services.vendor_bill_service import build_billing_context
    ctx = await build_billing_context(po)
    ent = po.get("entity_id") or ""
    a, p = await isi.ambang(ent), await isi.pihak(po.get("supplier_id") or "")
    ctx["tolerances"] = {"qty_pct": a["jumlah_pct"], "price_pct": a["harga_pct"], "value_rp": a["abaikan_rp"], "max_rp": a["paling_besar_rp"]}
    ctx["ppn"] = await isi.aturan_ppn_layar(ent, p, po.get("tax_mode") or "", await mode_harga(po))
    from services.harga_beli import dasar_ppn
    if dasar_ppn(po) is None and ctx["ppn"]["mode"] == "included":   # sama dengan `isi_tagihan.faktor_po`
        for it in ctx["items"]:
            it["po_net_price"] = round(it["po_net_price"] / (1 + ctx["ppn"]["efektif"] / 100), 4)
    ctx["supplier_npwp"] = p.get("npwp") or ctx["supplier_npwp"]
    ctx["wajib_lampiran"] = await isi.wajib_lampiran(ent)
    ctx["selisih_sebelumnya"] = await isi.selisih_sebelumnya(po)
    tetap = await u.load_fixed_factors()
    barang = {x["id"]: x async for x in db.products.find({"id": {"$in": [i.get("product_id") for i in ctx["items"]]}}, {"_id": 0})}
    for it in ctx["items"]:
        it["satuan"] = [{"unit": it["unit"], "faktor": 1.0}]
        prod = barang.get(it["product_id"]) or {}   # isi satuannya menurut barisnya, sama dengan yang dihitung saat disimpan (`_ke_satuan_po`)
        baris = next((x for x in po.get("items") or [] if x.get("product_id") == it["product_id"] and x.get("unit") == it["unit"]), {})
        prod = u.menurut_baris(prod, await u.berpatokan(baris, prod, po["id"]))
        for s in SATUAN_FAKTUR:
            f = u.resolve_factor(prod, s, it["unit"], tetap)
            if f and u._norm(s) != u._norm(it["unit"]):   # noqa: SLF001
                it["satuan"].append({"unit": s, "faktor": float(f["factor"])})
    return ctx


async def _ke_satuan_po(it: Dict[str, Any], qty: float, satuan: str, po_id: str) -> Tuple[float, str]:
    """(jumlah dalam satuan PO, satuan di faktur). Satuan yang tidak bisa diubah ke satuan PO ditolak dengan sebabnya."""
    from services import uom_service as u
    po_unit = it.get("unit") or "meter"
    if not satuan or u._norm(satuan) == u._norm(po_unit):   # noqa: SLF001 — penyama ejaan satuan yang sama dengan pencocok retur
        return qty, po_unit
    prod = await db.products.find_one({"id": it.get("product_id")}, {"_id": 0}) or {}
    try:
        return float(u.convert(u.menurut_baris(prod, await u.berpatokan(it, prod, po_id)), qty, satuan, po_unit, await u.load_fixed_factors(), precision=4)), satuan
    except Exception as exc:  # noqa: BLE001 — satuan tak dikenal / faktor barangnya belum diisi
        raise isi.tolak(f"{it.get('product_name') or 'Barang'}: jumlah dalam {satuan} tidak bisa diubah ke {po_unit} (satuan PO-nya). "
                        "Tulis jumlahnya dalam satuan PO, atau lengkapi ukuran barangnya di Barang.") from exc


async def _baris(payload: Any, pos: Dict[str, Dict[str, Any]], utama: str) -> List[Dict[str, Any]]:
    satu_diskon = len({float(p.get("order_discount_percent") or 0) for p in pos.values()}) == 1
    out: List[Dict[str, Any]] = []
    for line in payload.items:
        po = pos[line.po_id or utama]
        idx, it = _cari_baris(po, line)
        qty = float(line.billed_qty or 0)
        if qty <= 0:
            continue
        ditagih, satuan = await _ke_satuan_po(it, qty, line.unit, po["id"])
        # Harga dan diskon yang tidak dikirim = yang disepakati di PO.
        harga = float(line.price) if line.price and line.price > 0 else round(float(it.get("price") or 0) * ditagih / qty, 2)
        diskon = float(it.get("discount_percent") or 0) if line.discount_percent is None else float(line.discount_percent)
        if not satu_diskon and payload.order_discount_percent is None:   # diskon pesanan tiap PO berbeda: masuk ke barisnya
            diskon = round((1 - (1 - diskon / 100) * (1 - float(po.get("order_discount_percent") or 0) / 100)) * 100, 6)
        kunci = po_line_id(it, idx)
        out.append({"po_id": po["id"], "po_number": po.get("po_number", ""), "product_id": line.product_id, "sku": it.get("sku", ""),
                    "product_name": it.get("product_name", ""), "quantity": qty, "billed_qty": ditagih, "unit": satuan,
                    "po_unit": it.get("unit") or "meter", "price": harga, "discount_percent": diskon, "po_line_id": kunci,
                    "po_line_code": it.get("line_code") or ""})
    if not out:
        raise isi.tolak("Isi jumlah yang ditagih minimal di satu baris.")
    return out


async def _hitung(raw: List[Dict[str, Any]], entity_id: str, tgl: str, diskon: float, *, tax_mode: str, mode: str, ppn: Any,
                  pemasok: Dict[str, Any]) -> Dict[str, Any]:
    """Diskon dan jumlahnya dihitung pembuat harga pesanan; PPN-nya diperiksa `isi_tagihan.pajak`. Sakelar "Izinkan diskon" hanya mengatur
    pemesanan: diskon yang sudah disepakati di PO tetap ikut ditagih."""
    from services.config_resolver import saat_tanggal
    from services.config_service import compute_order_pricing
    from services.po_pricing import DISKON_DISEPAKATI
    h = await compute_order_pricing(raw, entity_id, diskon, settings=DISKON_DISEPAKATI,
                                    cfg_section="purchasing", tax_override=tax_mode, ppn_mode_override=mode, at=saat_tanggal(tgl))
    per_baris = (h.get("tax_snapshot") or {}).get("pembulatan_tingkat") == "baris" and h["ppn_amount"] > 0
    p = await isi.pajak(entity_id, tgl, isi.sen(h["net_subtotal"]), ppn=ppn, tax_mode=tax_mode, mode_harga=mode, pemasok=pemasok,
                        hitungan=h if per_baris else None)
    if per_baris and not p["ppn_amount"]:
        for it in h["items"]:
            it.pop("ppn_amount", None)
    return {**h, **p}


async def susun(payload: Any, pos: List[Dict[str, Any]], actor: Dict[str, Any], entity_id: str, bill_id: str) -> Dict[str, Any]:
    """Dokumen tagihan yang akan disimpan (belum bernomor), sudah lolos pemeriksaan isi. Dipanggil di bawah `kunci_po`."""
    utama = pos[0]
    per_id = {p["id"]: await ensure_line_ids(p) for p in pos}
    kepala = await isi.kepala(entity_id=entity_id, pihak_id=utama.get("supplier_id") or "", nomor=payload.supplier_invoice_no,
                              nama_pihak="" if utama.get("supplier_id") else utama.get("supplier_name") or "",
                              tanggal=payload.bill_date, jatuh_tempo_isian=payload.due_date,
                              termin=utama.get("payment_term") or utama.get("payment_term_code"))
    pemasok = kepala.pop("pihak")
    raw = await _baris(payload, per_id, utama["id"])
    sama = {float(p.get("order_discount_percent") or 0) for p in pos}
    diskon = payload.order_discount_percent if payload.order_discount_percent is not None else (sama.pop() if len(sama) == 1 else 0.0)
    tax_mode = payload.tax_mode or ("non_ppn" if utama.get("tax_mode") == "non_ppn" else "")
    h = await _hitung(raw, entity_id, kepala["bill_date"], diskon, tax_mode=tax_mode, mode=await mode_harga(utama, kepala["bill_date"]), ppn=payload.ppn_amount, pemasok=pemasok)
    nama = actor.get("name") or payload.created_by or "Admin"
    bill: Dict[str, Any] = {
        "id": bill_id, "po_id": utama["id"], "po_ids": [p["id"] for p in pos],
        "po_number": ", ".join(p.get("po_number") or "" for p in pos), "supplier_id": utama.get("supplier_id", ""),
        "supplier_name": utama.get("supplier_name", ""), "warehouse_id": utama.get("warehouse_id", ""),
        "warehouse_name": utama.get("warehouse_name", ""), "entity_id": entity_id, **kepala,
        "supplier_npwp": kepala["supplier_npwp"] or utama.get("supplier_npwp", ""), "match_mode": "received", "tax_mode": tax_mode,
        **{k: h[k] for k in ("items", "total_amount", "items_discount_total", "order_discount_percent", "order_discount_amount", "discount_total",
                             "net_subtotal", "dpp", "dpp_nilai_lain", "ppn_rate", "ppn_mode", "is_pkp", "ppn_amount", "ppn_hitungan",
                             "tax_snapshot", "grand_total")},
        "status": "draft", "approval_status": "not_required", "approved_by": "", "approved_at": "", "amount_paid": 0.0,
        "outstanding": round(h["grand_total"], 2), "payment_status": "unpaid", "payments": [], "attachments": [], "notes": payload.notes,
        "created_by": nama, "created_by_id": actor.get("id", ""), "created_at": now_iso(), "updated_at": now_iso()}
    bill.update(kolom_cocok(await isi.cocokkan_po(bill, sertakan_po=per_id)))
    bill["timeline"] = [timeline_entry("created", "Tagihan pemasok dibuat", nama,
                                       f"{len(bill['items'])} barang · {rupiah(bill['grand_total'])} · 3-way match: {LABEL_COCOK[bill['match_status']]}")]
    return bill


def kolom_cocok(m: Dict[str, Any]) -> Dict[str, Any]:
    """Hasil pencocokan → kolom dokumen (saat dibuat dan saat dikirim)."""
    perlu = m["match_status"] == "warning"
    return {"items": m["items"], "match_status": m["match_status"], "match_exceptions": m["exceptions"], "match_notes": m["notes"],
            "within_tolerance": m["within_tolerance"], "approval_required": perlu, "required_approval_role": "manager" if perlu else ""}


async def terkini(bill: Dict[str, Any]) -> Dict[str, Any]:
    """Tagihan PO yang belum menjadi hutang, dengan pencocokan menurut keadaan SEKARANG: selagi menunggu, barangnya bisa diretur, PO-nya
    diubah, atau faktur lain masuk. Dipakai semua pintu yang menampilkan atau memutusnya (A18); tidak menulis apa pun."""
    if bill.get("status") not in ("draft", "pending_approval") or not isi.po_tagihan(bill):
        return bill
    return {**bill, **kolom_cocok(await isi.cocokkan_po(bill, kecuali=bill["id"], dibukukan=bill["status"] == "pending_approval"))}


async def cocokkan_lagi(bill_id: str) -> Dict[str, Any]:
    """Saat disetujui, di bawah `kunci_po`, dari isi yang dibaca sesudah kuncinya dipegang. Melebihi barang yang ada → 400, SETIAP kali
    ditekan: hasil yang tersimpan dari tekanan sebelumnya bukan izin. Berubah dari yang terakhir dilihat → 409 supaya dilihat dulu."""
    bill = await db.vendor_bills.find_one({"id": bill_id, "status": "pending_approval"}, {"_id": 0})
    if not bill:
        raise isi.tolak("Tagihan ini tidak sedang menunggu persetujuan. Muat ulang untuk melihat keadaannya.", 409)
    baru = await terkini(bill)
    lama, kini = isi.teks_selisih(bill), isi.teks_selisih(baru)
    berubah = (lama, bill.get("match_status")) != (kini, baru["match_status"])
    if not berubah and baru["match_status"] != "blocked":
        return baru
    if berubah:
        await db.vendor_bills.update_one({"id": bill["id"], "status": "pending_approval"}, {"$set": {
            **{k: baru[k] for k in ("items", "match_status", "match_exceptions", "match_notes", "within_tolerance")}, "updated_at": now_iso()}})
    if baru["match_status"] == "blocked":
        raise isi.tolak(f"Tagihan ini tidak bisa disetujui: {kini}. Tolak tagihannya, lalu catat lagi "
                        + ("dari PO-nya." if _salah_pemasok(baru) else "sebesar barang yang masih ada."))
    raise isi.tolak(f"Isi tagihan ini berubah sejak diajukan: {kini or 'sekarang cocok dengan PO dan barang yang diterima'}. Periksa lagi, lalu "
                    "setujui sekali lagi.", 409)


async def periksa_ppn_tersimpan(bill: Dict[str, Any]) -> None:
    """Draf lama diperiksa lagi saat dikirim: PPN-nya masih sah menurut aturan PT dan status PKP pemasoknya."""
    if float(bill.get("ppn_amount") or 0) <= 0:
        return
    neto = bill.get("net_subtotal")
    if neto is None:
        neto = float(bill.get("grand_total") or 0) - (0 if bill.get("ppn_mode") == "included" else float(bill["ppn_amount"]))
    per_baris = sum(float(i.get("ppn_amount") or 0) for i in bill.get("items") or [])
    longgar = {"effective_rate": 0.0, "ppn_amount": per_baris, "dpp": bill.get("dpp") or 0, "dpp_nilai_lain": bool(bill.get("dpp_nilai_lain"))}
    await isi.pajak(bill.get("entity_id") or "", bill.get("bill_date"), isi.sen(neto), ppn=bill["ppn_amount"], tax_mode="ppn",
                    mode_harga=bill.get("ppn_mode") or "excluded", pemasok=await isi.pihak(bill.get("supplier_id") or ""),
                    hitungan=longgar if per_baris > 0 else None)


def _salah_pemasok(bill: Dict[str, Any]) -> str:
    return next((e["detail"] for e in bill.get("match_exceptions") or [] if e.get("type") == "supplier_mismatch"), "")


def pesan_melebihi(bill: Dict[str, Any], *, draf: bool = False) -> str:
    """Tagihan yang tidak bisa menjadi hutang: apa yang harus dilakukan. Draf boleh menunggu barangnya; uang di muka lewat Uang Muka Pemasok.
    Yang pemasoknya bukan pemasok PO-nya dicatat lagi dari PO-nya."""
    if beda := _salah_pemasok(bill):
        return f"Tagihan ini tidak bisa menjadi hutang: {beda}. Batalkan tagihan ini, lalu catat lagi dari PO-nya."
    lebih = [e for e in bill.get("match_exceptions") or [] if e.get("type") == "qty_over_billed"]
    rinci = "; ".join(f"{e.get('product_name') or e.get('sku') or ''}: {e.get('detail', '')}".strip(": ") for e in lebih)
    belum = bool(lebih) and all(e.get("belum_diterima") for e in lebih)
    simpan = "Kirim draf ini lagi sesudah barangnya diterima." if draf else "Simpan sebagai draf, lalu kirim sesudah barangnya diterima."
    if belum:
        return (f"Barangnya belum diterima gudang, jadi belum menjadi hutang ({rinci}). {simpan} Bila pemasok minta dibayar di muka, catat lewat "
                "Uang Muka Pemasok.")
    ubah = ("Bila jumlahnya memang salah, batalkan draf ini lalu buat tagihan baru." if draf else "Bila jumlahnya salah, betulkan lalu kirim lagi.")
    return f"Tagihan ini lebih tagih dari barang yang diterima ({rinci}). {ubah} Bila sisanya belum datang: {simpan[0].lower()}{simpan[1:]}"


async def simpan(bill: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Nomor → simpan → tautan ke tiap PO. Nomor faktur yang sama disimpan orang lain pada saat yang sama → 409 (indeks unik)."""
    from dependencies import audit
    from services import doc_refs_service as refs
    bill["bill_number"] = await next_bill_number(bill["entity_id"])   # KP-T5 — PT dokumen (N1)
    await isi.lahirkan(bill)
    # PP-12 — pemasok PO terkunci sejak tagihannya tersimpan (`po_amendment_service.alasan_pemasok_terkunci`). PO-nya ditandai sesudah itu, di
    # bawah kuncinya: pergantian pemasok yang dibaca sebelum tagihan ini ada menulis menurut `updated_at`, jadi kalah dan memeriksa lagi (tautan
    # di bawah juga menandainya, tetapi boleh gagal).
    await db.purchase_orders.update_many({"id": {"$in": bill["po_ids"]}}, {"$set": {"updated_at": now_iso()}})
    for pid in bill["po_ids"]:   # FASE G-4 — dua arah
        await refs.safe_link(("vendor_bill", bill["id"]), ("purchase_order", pid), "parent", note="tagihan atas PO")
    await audit(actor.get("name", ""), "vendor_bill_created", "vendor_bill", bill["id"],
                {"bill_number": bill["bill_number"], "po_number": bill["po_number"], "grand_total": bill["grand_total"],
                 "match_status": bill["match_status"]})
    return bill


async def muat_po(po_ids: List[str]) -> List[Dict[str, Any]]:
    """PO yang ditagih, segar dari database, urut seperti dipilih."""
    ada = {p["id"]: p async for p in db.purchase_orders.find({"id": {"$in": po_ids}}, {"_id": 0})}
    hilang = [i for i in po_ids if i not in ada]
    if hilang:
        raise isi.tolak("Pesanan Pembelian tidak ditemukan.", 404)
    return [ada[i] for i in po_ids]


async def sesudah_jadi_hutang(bill: Dict[str, Any]) -> None:
    """Yang ikut berubah begitu tagihan menjadi hutang, di setiap PO-nya: ringkasan "sudah ditagih", dan nomor faktur di roll asalnya (kartu
    asal barang, retur). Aman diulang: dijalankan lagi saat jurnalnya diteruskan. Tagihan tanpa PO tidak punya keduanya."""
    await segarkan_po(bill)
    try:
        for pid in isi.po_tagihan(bill):
            barang = [it.get("product_id") for it in isi.baris_po(bill, pid) if it.get("product_id")]
            await db.inventory_rolls.update_many(
                {"$and": [{"$or": [{"po_id": pid}, {"acquired.ref_id": pid}]}, {"product_id": {"$in": barang}},
                          {"$or": [{"vendor_bill_id": {"$in": ["", None]}}, {"vendor_bill_id": {"$exists": False}}]}]},
                {"$set": {"vendor_bill_id": bill["id"], "supplier_invoice_no": bill.get("supplier_invoice_no", ""), "updated_at": now_iso()}})
    except Exception as exc:  # noqa: BLE001 — penanda di roll tidak boleh menggagalkan hutangnya
        logger.warning("Gagal tautkan faktur ke roll (tagihan %s): %s", bill.get("id"), exc)


async def segarkan_po(bill: Optional[Dict[str, Any]]) -> None:
    """Ringkasan "sudah ditagih" di setiap PO yang ditagih dokumen ini."""
    from services.vendor_bill_service import sync_po_billing
    for pid in isi.po_tagihan(bill or {}):
        await sync_po_billing(pid)
