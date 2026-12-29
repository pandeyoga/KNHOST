"""2026-10 — mesin UBAH PESANAN. Yang belum disiapkan gudang bisa diubah, dinilai per barang dan per kiriman (PP-27, `ubah_sebagian`).

G6-B — mesin ini hanya MENERAPKAN perubahan yang sudah boleh berlaku. Pintunya satu: `permintaan_perubahan_service`
(siapa boleh mengajukan, apa yang menunggu persetujuan, dampak, nota otomatis, riwayat). Yang diterapkan: header (alamat ·
metode · tanggal · termin · cara bayar & rekening tujuan [PM-T2] · catatan) dan baris (jumlah · tambah · hapus · harga ·
diskon). Harga/diskon hanya bila datang bersama permintaan yang disetujui (`permintaan`).
Reservasi mengikuti mesin yang ada (lepas sebagian / alokasi FEFO + backorder).
"""
import json
import logging
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from fastapi import HTTPException

from db import db
from core_utils import now_iso, safe_doc
from services import atomic_claim as saga
from services import baris_pesanan, so_approvals, ubah_sebagian
from services.config_service import compute_order_pricing
from services.tax_config_service import potret_dokumen
from services import kota as _kota
from services import alokasi_pesanan as ap   # G1-D — pencadangan pesanan lewat satu pintu berkonteks
from services import hak_roll   # G5-B — roll yang dilepas lalu dipegang lagi selama perubahan yang sama
from services import pesanan_ganti_kota as ganti_kota   # G1-D — jadi ambil sendiri: roll kota lain dilepas
from services.doc_events import catat_tenggat, sedang_ditulis
from services.customer_identity import alamat_aktif, berpenerima, kekurangan_alamat
from services.pesanan_tuntas import kunci_pesanan
from services.rencana_kirim import nama_baris
from services.roll_service import (allocations_from_reserved_rolls, pending_cuts, record_reservation_movements,
                                   release_order_rolls_partial)
from services.so_status import stage_fields
from services.uom_service import faktor_pesanan
from services.book_date import tanggal_buku

EDITABLE_STATUSES = ("draft", "reserved", "waiting_approval", "approved", "waiting_stock", *ubah_sebagian.DI_GUDANG)
HEADER_LABEL = {"shipping_address_id": "Alamat kirim", "fulfillment_method": "Cara kirim",
                "delivery_date": "Tanggal kirim", "pickup_date": "Tanggal ambil",
                "fulfillment_site_id": "Tempat ambil",   # G1-D — satu lokasi di kota pesanan
                "payment_term_code": "Termin bayar", "payment_method_code": "Cara bayar",
                "receiving_account_id": "Rekening tujuan", "notes": "Catatan",
                "tax_override": "PPN"}   # PP-10 — "" memakai PPN menurut aturan PT saat pesanan dibuat · "non_ppn" tanpa PPN
LABEL_PPN = {"": "Memakai PPN", "non_ppn": "Tanpa PPN"}
#: Isian pendamping `tax_override`; yang mengajukan diisi server.
PAJAK_FIELDS = ("tax_override_reason", "tax_override_by")
LABEL_CARA = {"kirim": "Dikirim", "ambil": "Ambil sendiri"}
KIRIM_FIELDS = ("shipping_address_id", "fulfillment_method", "delivery_date", "pickup_date", "fulfillment_site_id")
#: PM-T2 — dua field yang diperiksa BERSAMA (`payment_code_service.resolve_destination`, langkah 2–4 spesifikasi).
BAYAR_FIELDS = ("payment_method_code", "receiving_account_id")
PRICE_FIELDS = ("price", "discount_percent")
#: PP-27 — isian baris yang dibeli per roll: roll yang dilepas, roll yang ditambah, dan sisa yang masih ditunggu ikut dihapus
ROLL_FIELDS = ("roll_lepas", "roll_tambah", "tanpa_tunggu")
EPS = 0.01
logger = logging.getLogger(__name__)


class OverrideError(Exception):
    pass


# ── PK-38 (FX-16, K-14) — ganti termin ke yang lebih longgar = izin setara pengecualian kirim-sebelum-bayar ──────────
PESAN_TERMIN_LONGGAR = ("Anda belum punya akses untuk melonggarkan termin bayar ({lama} → {baru}). Minta Finance atau "
                        "Manajer yang mengubahnya, atau minta Admin menambahkan akses 'Pesanan Penjualan'.")


def term_shape(code: str, row: Dict[str, Any] = None) -> Dict[str, Any]:
    """`{code, dp_percent, net_days}` — termin yang tidak ditemukan di master = 0 / 0."""
    r = row or {}
    return {"code": code or "", "dp_percent": float(r.get("dp_percent") or 0), "net_days": int(r.get("net_days") or 0)}


async def current_term(order: Dict[str, Any]) -> Dict[str, Any]:
    from services import entity_master_service as ems
    code = str(order.get("payment_term_code") or "")
    row = await ems.resolve_row("payment-terms", code, order.get("entity_id") or "", include_inactive=True) if code else None
    return term_shape(code, row)


def lebih_longgar(lama: Dict[str, Any], baru: Dict[str, Any]) -> bool:
    """ASUMSI unit: lebih longgar = persen wajib-bayar sebelum kirim turun, atau sama dan hari tempo bertambah."""
    if baru["dp_percent"] < lama["dp_percent"]:
        return True
    return baru["dp_percent"] == lama["dp_percent"] and baru["net_days"] > lama["net_days"]


async def lock_reason(order: Dict[str, Any]) -> str:
    """'' bila SO masih boleh diubah; selain itu kalimat alasan terkunci. G6-B (keputusan pemilik 6) — batasnya "barangnya
    belum disiapkan": uang muka atau faktur yang sudah terbit tidak lagi mengunci (selisihnya jadi nota otomatis). PP-27 — barang mana
    yang sudah disiapkan dinilai satu per satu saat dirancang (`permintaan_perubahan_service._periksa_siap`)."""
    from services import permintaan_perubahan_service as pps
    return (await pps.hambatan(order) or {}).get("message", "")


def _chg(name: str, field: str, label: str, old: Any, new: Any, pid: str = "") -> Dict[str, Any]:
    return {"product_id": pid, "product_name": name, "field": field, "label": label, "from": old, "to": new}


def _check_date(value: str, label: str) -> None:
    if not value:
        return
    try:
        d = datetime.fromisoformat(value).date()
    except ValueError as exc:
        raise OverrideError(f"Format {label.lower()} tidak valid (YYYY-MM-DD).") from exc
    if d.isoformat() < tanggal_buku():   # hari ini WIB (dulu tanggal UTC: pukul 00.00–07.00 WIB kemarin lolos)
        raise OverrideError(f"{label} tidak boleh di masa lalu.")


async def _pajak_baru(order: Dict[str, Any], new: str, header: Dict[str, Any]) -> Dict[str, Any]:
    """PP-10 (PG-1261) — pesanan diganti menjadi tanpa PPN atau kembali memakai PPN. Aturan pajaknya aturan PT SAAT PESANAN DIBUAT, bukan hari ini."""
    from datetime import datetime

    from input_rules import count_letters
    from services import tax_config_service as tcs
    from services.cara_bayar_toko import MIN_ALASAN_PPN
    if new not in LABEL_PPN:
        raise OverrideError("Pilihan pajak pesanan tidak dikenal.")
    alasan = str(header.get("tax_override_reason") or "").strip()
    oleh = {"tax_override_by": str(header.get("tax_override_by") or ""), "tax_source": "pesanan"}
    if new:
        if count_letters(alasan) < MIN_ALASAN_PPN:
            raise OverrideError(f"Alasan pesanan tanpa PPN wajib diisi (minimal {MIN_ALASAN_PPN} huruf).")
        return {**oleh, "tax_override_reason": alasan[:1000], "tax_mode": "non_ppn"}
    try:
        saat = datetime.fromisoformat(str(order.get("created_at") or ""))
    except ValueError:
        saat = None
    aturan = await tcs.tax_settings(order.get("entity_id") or "", saat)
    if not aturan["is_pkp"]:
        raise OverrideError("PT pesanan ini bukan PKP, jadi pesanannya memang tanpa PPN.")
    return {**oleh, "tax_override_reason": "", "tax_mode": "ppn", "tax_snapshot": tcs.potret(aturan)}


async def _header(order: Dict[str, Any], header: Dict[str, Any], *,
                  can_loosen_term: bool = True) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    patch: Dict[str, Any] = {}
    diff: List[Dict[str, Any]] = []
    loosened = False
    from services import rencana_kirim as _rk
    if _rk.dipecah(order) and any(header.get(f) is not None and str(header[f]).strip() != str(order.get(f) or "")
                                  for f in KIRIM_FIELDS):   # G4-A — tiap kiriman punya alamat dan tanggalnya sendiri
        raise OverrideError("Pesanan ini dibagi menjadi beberapa kiriman. Ubah alamat, cara, atau tanggalnya di bagian Kiriman.")
    for f, label in HEADER_LABEL.items():
        if header.get(f) is None or f in BAYAR_FIELDS:
            continue
        new, old = str(header[f]).strip(), str(order.get(f) or "")
        # G2-A — alamat yang sama boleh dipilih ulang bila potretnya di pesanan masih kurang (baru dilengkapi).
        if new == old and not (f == "shipping_address_id" and new and kekurangan_alamat(order.get("shipping_address"))):
            continue
        shown_old, shown_new = old or "—", new or "—"
        if f == "shipping_address_id":
            cust = await db.customers.find_one({"id": order.get("customer_id")}, {
                "_id": 0, "addresses": 1, "pic_name": 1, "phone": 1, "contacts": 1}) or {}
            addr = next((a for a in alamat_aktif(cust) if a.get("id") == new), None)
            if not addr:
                raise OverrideError("Alamat tidak ditemukan pada pelanggan ini.")
            kurang = kekurangan_alamat(addr, cust)
            if kurang:
                raise OverrideError(f"Alamat {addr.get('label') or 'kirim'} belum lengkap. Isi dulu: {', '.join(kurang)}.")
            patch["shipping_address"] = berpenerima(addr, cust)
            shown_old = (order.get("shipping_address") or {}).get("label") or old
            shown_new = addr.get("label") or new
        elif f == "fulfillment_method":
            if new not in LABEL_CARA:
                raise OverrideError("Pilih dikirim atau ambil sendiri.")
            shown_old, shown_new = LABEL_CARA.get(old or "kirim", old), LABEL_CARA[new]
        elif f == "fulfillment_site_id":
            nama = {s["id"]: s["name"] for k in (await _kota.daftar_kota()).values() for s in k["sites"]}
            shown_old, shown_new = nama.get(old, ""), nama.get(new, "")
        elif f in ("delivery_date", "pickup_date"):
            _check_date(new, label)
        elif f == "tax_override":
            shown_old, shown_new = LABEL_PPN.get(old, old), LABEL_PPN.get(new, new)
            patch.update(await _pajak_baru(order, new, header))
        elif f == "payment_term_code":
            from services import entity_master_service as ems
            term = await ems.resolve_row("payment-terms", new, order.get("entity_id") or "")
            if not term:
                raise OverrideError("Termin bayar tidak dikenal.")
            patch["payment_term_name"] = term.get("name", new)
            patch["payment_term_days"] = ems.hari_termin_dari(term)   # G1-F (SSOT-10) — potret hari ikut termin baru
            # PK-38 — termin lebih longgar dari yang sekarang butuh izin `order.release_unpaid` (403 sebelum apa pun).
            loosened = lebih_longgar(await current_term(order), term_shape(new, term))
            if loosened and not can_loosen_term:
                from fastapi import HTTPException
                raise HTTPException(status_code=403, detail=PESAN_TERMIN_LONGGAR.format(lama=old or "—", baru=new))
            # CR-T3 — termin di luar daftar pelanggan ditolak SEBELUM apa pun disimpan (titik `pesanan_diubah` menyala)
            from services import credit_gate as _cg
            await _cg.term_change_allowed(order, new)
        patch[f] = new
        diff.append(_chg("Pesanan", f, label, shown_old, shown_new))
        if f == "payment_term_code" and loosened:
            diff[-1]["loosened"] = True   # PK-38 — baris amandemen menandai pelonggaran termin
    method = patch.get("fulfillment_method", order.get("fulfillment_method") or "kirim")
    if method == "ambil" and not patch.get("pickup_date", order.get("pickup_date")):
        raise OverrideError("Pesanan yang diambil sendiri butuh tanggal ambil.")
    if patch.get("fulfillment_method") or "fulfillment_site_id" in patch:   # G1-D — ambil sendiri butuh satu lokasi
        try:
            tempat = await _kota.tempat_pesanan(   # G6-B — tempat ambil yang dipilih menentukan kotanya
                await _kota.kota_dari_lokasi(patch.get("fulfillment_site_id") or "") or order.get("fulfillment_city")
                or await _kota.kota_dari_lokasi(order.get("fulfillment_site_id") or ""),
                patch.get("fulfillment_site_id", order.get("fulfillment_site_id") or ""), ambil=method == "ambil")
        except ValueError as exc:
            raise OverrideError(str(exc))
        patch["fulfillment_site_id"], patch["fulfillment_city"] = tempat["site_id"], tempat["city"]
    # G2-A — pesanan ambil sendiri boleh lahir tanpa alamat; begitu diganti dikirim, alamatnya wajib ada.
    if patch.get("fulfillment_method") == "kirim" and \
            kekurangan_alamat(patch.get("shipping_address") or order.get("shipping_address")):
        raise OverrideError("Pesanan yang dikirim butuh alamat kirim. Pilih atau tambah alamatnya dulu.")
    if any(header.get(f) is not None for f in BAYAR_FIELDS):
        await _tujuan_bayar(order, header, patch, diff)
    return patch, diff


async def _tujuan_bayar(order: Dict[str, Any], header: Dict[str, Any], patch: Dict[str, Any],
                        diff: List[Dict[str, Any]]) -> None:
    """PM-T2 — cara bayar & rekening tujuan diperiksa sama dengan `create_order` (daftar induk PM-T1; rekening milik PT
    pesanan, aktif, untuk penerimaan pelanggan, melayani cara bayar itu). Cara bayar diganti tanpa memilih rekening →
    rekening bawaan cara bayar baru. Perubahan = baris amandemen (nama, bukan kode/id)."""
    from fastapi import HTTPException
    from services import payment_code_service as pcs
    from services import payment_method_service as pms
    eid = order.get("entity_id") or ""
    old_m, old_a = str(order.get("payment_method_code") or ""), str(order.get("receiving_account_id") or "")
    new_m = str(header["payment_method_code"]).strip() if header.get("payment_method_code") is not None else old_m
    try:
        kanon = pms.normalize(new_m) if new_m else ""
    except ValueError:
        kanon = new_m   # pesan berkalimat dari resolve_destination
    if header.get("receiving_account_id") is not None:
        new_a = str(header["receiving_account_id"]).strip()
    else:
        new_a = old_a if kanon == old_m else ""
    try:
        hasil = await pcs.resolve_destination(eid, new_m, new_a)
    except HTTPException as exc:
        raise OverrideError(str(exc.detail)) from exc
    if hasil["payment_method_code"] != old_m:
        patch["payment_method_code"] = hasil["payment_method_code"]
        diff.append(_chg("Pesanan", "payment_method_code", HEADER_LABEL["payment_method_code"],
                         (await pms.nama(eid, old_m)) if old_m else "—",
                         (await pms.nama(eid, hasil["payment_method_code"])) if hasil["payment_method_code"] else "—"))
    if hasil["receiving_account_id"] != old_a:
        patch["receiving_account_id"] = hasil["receiving_account_id"]
        patch["receiving_account"] = hasil["receiving_account"]
        diff.append(_chg("Pesanan", "receiving_account_id", HEADER_LABEL["receiving_account_id"],
                         pcs.teks_rekening(order.get("receiving_account")) if old_a else "—",
                         pcs.teks_rekening(hasil["receiving_account"]) if hasil["receiving_account_id"] else "—"))


HELD_STATUSES = ("reserved", "committed", "picked", "packed", "in_transit_transfer")
"""PP-27 — roll pesanan yang sedang di jalan antar gudang tetap dipegang (dulu tidak terhitung, jadi mengubah jumlahnya memegang terlalu banyak);
ia tidak dilepas sampai diterima (`ubah_sebagian.Siap.jalan`).
FIX-3b (STM-OUT-3) — roll yang DIPEGANG pesanan = semua status pra-kirim. Dulu hanya `reserved`: pada SO
`approved/confirmed` roll `committed` tak terlihat → override memesan roll LAGI (reservasi ganda) dan roll lama yatim
(masih `reserved_ref` SO tetapi hilang dari `allocations`)."""


async def _held(order_id: str, pid: str) -> List[Dict[str, Any]]:
    rolls = await db.inventory_rolls.find(
        {"reserved_ref.id": order_id, "product_id": pid, "status": {"$in": list(HELD_STATUSES)}},
        {"_id": 0}).to_list(1000)
    rolls += [{"id": p["roll_id"], "roll_no": p["roll_no"], "warehouse_id": p["warehouse_id"],
               "owner_entity_id": p["owner_entity_id"], "length_remaining": p["qty"], "lot": p.get("lot"),
               "pending_cut": True, "reservation_id": p["reservation_id"]}
              for p in await pending_cuts(order_id) if p["product_id"] == pid]
    return rolls


def _qty(rolls: List[Dict[str, Any]]) -> float:
    return round(sum(float(r.get("length_remaining") or 0) for r in rolls), 2)


async def _release(order: Dict[str, Any], pid: str, qty: float, siap: "ubah_sebagian.Siap", dulu: Iterable[str] = (),
                   hanya: Optional[Set[str]] = None) -> None:
    """Lepas `qty` roll barang ini menurut giliran `ubah_sebagian.giliran_lepas`; roll yang sudah diambil gudang tidak pernah ikut. `dulu` =
    kiriman yang dikurangi. `hanya` = roll yang ditunjuk orangnya."""
    held = await _held(order["id"], pid)
    semua, left = {ubah_sebagian.kunci_roll(r) for r in held}, round(qty, 2)
    for rolls, batas in ubah_sebagian.giliran_lepas(order, siap, pid, held, dulu):
        rolls = [r for r in rolls if hanya is None or ubah_sebagian.kunci_roll(r) in hanya]
        batas = min(batas, left)
        by_wh: Dict[str, float] = {}
        for r in rolls:
            by_wh[r["warehouse_id"]] = by_wh.get(r["warehouse_id"], 0.0) + float(r.get("length_remaining") or 0)
        lain = [*siap.tetap, *(semua - {ubah_sebagian.kunci_roll(r) for r in rolls})]
        for wid, q in sorted(by_wh.items(), key=lambda kv: kv[1]):
            if batas <= EPS:
                break
            lepas = await release_order_rolls_partial(order["id"], pid, wid, round(min(q, batas), 2), exclude_roll_ids=lain)
            batas, left = round(batas - lepas, 2), round(left - lepas, 2)
        if left <= EPS:
            return


async def _reserve(ctx: "ap.KonteksPesanan", order: Dict[str, Any], pid: str, qty: float) -> None:
    """Tambah cadangan menurut aturan lot toko (G1-D); yang tidak boleh diambil jadi kekurangan bertanda `lot_hold`."""
    await ap.cadangkan(ctx, pid, qty, sebagian=True, tunggu=ap.tunggu_dari(ap.penanda_lama(order, pid)))


async def _new_item(order: Dict[str, Any], add: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    pid = add["product_id"]
    if any(i.get("product_id") == pid for i in order.get("items") or []):
        raise OverrideError("Barang ini sudah ada di pesanan. Ubah jumlah di barisnya.")
    prod = await db.products.find_one({"id": pid}, {"_id": 0})
    if not prod or prod.get("status") == "inactive":
        raise OverrideError("Produk tidak ditemukan atau nonaktif.")
    from services import costing_service, customer_price_service
    rp = (await customer_price_service.untuk_pesanan(order["entity_id"], order.get("customer_id"), {pid: float(add["quantity"] or 0)},
                                                     {pid: prod})).get(pid) or {}   # PG-036 — sama dengan checkout
    try:
        cost = float((await costing_service.wac_for_product(pid, entity_id=order["entity_id"], product=prod)).get("wac") or 0)
    except Exception:  # noqa: BLE001 — sama dengan pembuatan SO
        cost = 0.0
    unit = prod.get("base_unit", "meter")
    qty = round(float(add["quantity"]), 2)
    if qty <= 0:
        raise OverrideError(f"{prod.get('name') or pid}: jumlah harus lebih dari nol.")
    # G6-B — barang dari permintaan perubahan memakai harga, diskon, satuan, dan grade yang DISETUJUI, bukan harga daftar
    # pada hari persetujuan.
    beku = add.get("beku") or {}
    harga = round(float(beku.get("price", rp.get("price", prod.get("price", 0))) or 0), 2)
    if order.get("order_type") != "sample":   # G1-I (X1-18) — sama dengan membuat pesanan
        from services import harga_pesanan
        alasan = await harga_pesanan.alasan_tolak([{"product_name": prod.get("name"), "price": harga, "quantity": qty,
                                                    "discount_percent": beku.get("discount_percent")}], order["entity_id"])
        if alasan:
            raise OverrideError(alasan)
    return {"product_id": pid, "sku": prod.get("sku", ""), "product_name": prod.get("name", ""),
            "quantity": qty, "unit": unit, "price": harga,
            "discount_percent": 0, "qty_rolls": None, "price_source": rp.get("source", "global"),
            "price_record_id": rp.get("record_id") or "", "base_unit": unit, "base_quantity": qty,
            **({"price_approval_id": rp["price_approval_id"], "special_price": True,
                "normal_price": round(customer_price_service.harga_biasa(rp), 2)} if rp.get("price_approval_id") else {}),
            "category": prod.get("category", ""), "line_code": str(prod.get("line_code") or "").strip().lower(),
            "unit_cost": round(cost or float(prod.get("harga_pokok") or 0), 2),
            "added_by_override": actor.get("name", ""), **beku}


async def _sync_line(order: Dict[str, Any], item: Dict[str, Any], warehouses: Dict[str, Any], actor_name: str,
                     siap: "ubah_sebagian.Siap", semula: Optional[Dict[str, float]] = None) -> List[Dict[str, Any]]:
    jalan, held = ubah_sebagian.alokasi_jalan(order, siap, item["product_id"], await _held(order["id"], item["product_id"]), semula)
    reserved = round(_qty(held) + sum(float(a.get("quantity") or 0) for a in jalan), 2)   # yang sudah dikirim ikut di alokasinya
    bo = round(float(item["base_quantity"]) - reserved - float(item.get("intercompany_pending_qty") or 0), 2)
    item["reserved_qty"] = reserved
    item["backorder_qty"] = bo if bo >= EPS else 0.0
    allocs = allocations_from_reserved_rolls(item["product_id"], held, warehouses, status="allocated")
    for a in allocs:
        a["allocation_explanation"] = f"Disesuaikan karena pesanan diubah oleh {actor_name}."
    return jalan + allocs


def _plan_lines(order: Dict[str, Any], lines: List[Dict[str, Any]]):
    by_pid = {i["product_id"]: i for i in order.get("items") or []}
    kembar = {p: iter([i for i in order["items"] if i["product_id"] == p]) for p in by_pid if baris_pesanan.kembar(order, p)}
    qty_plan: Dict[str, Any] = {}
    price_changes: List[Dict[str, Any]] = []
    diff: List[Dict[str, Any]] = []
    for ln in lines:
        pid = ln.get("product_id")
        it = by_pid.get(pid)
        if not it:
            raise OverrideError(f"Baris {pid} tidak ada di pesanan.")
        name = nama_baris(it) or it.get("sku") or pid
        if pid in kembar:   # P1-G — baris ke-n = baris pesanan ke-n; dulu yang berubah selalu baris terakhir
            it = next(kembar[pid], it)
            if ln.get("remove") or any(ln.get(f) is not None and abs(float(ln[f]) - float(it.get(f) or 0)) > 0.0001 for f in ("quantity", *PRICE_FIELDS)):
                raise OverrideError(f"{name} ada di dua baris pesanan ini, jadi tidak bisa diubah di sini. Buat pesanan baru.")
            continue
        if ln.get("remove"):
            qty_plan[pid] = None
            diff.append(_chg(name, "remove", "Hapus baris", float(it.get("quantity") or 0), 0, pid))
            continue
        q = ln.get("quantity")
        if q is not None and abs(float(q) - float(it.get("quantity") or 0)) > 0.0001:
            if float(q) <= 0:
                raise OverrideError(f"{name}: jumlah harus lebih dari nol. Pakai Hapus bila barangnya tidak jadi.")
            if it.get("purchase_mode") == "roll" and not any(ln.get(f) for f in ROLL_FIELDS):
                raise OverrideError(f"{name} dibeli per roll, jadi jumlahnya mengikuti rollnya. Pilih roll yang dilepas atau ditambah.")
            qty_plan[pid] = float(q)
            diff.append(_chg(name, "quantity", "Jumlah", float(it.get("quantity") or 0), float(q), pid))
        if ln.get("roll_lepas") or ln.get("roll_tambah"):   # PP-27 — rollnya ikut disebut; jumlahnya sudah dihitung dari rollnya
            qty_plan.setdefault(pid, float(it.get("quantity") or 0))
            n = int(it.get("qty_rolls") or 0)
            diff.append(_chg(name, "rolls", "Roll", f"{n} roll", f"{n - len(ln.get('roll_lepas') or []) + len(ln.get('roll_tambah') or [])} roll", pid))
        for f in PRICE_FIELDS:
            if ln.get(f) is not None and abs(float(ln[f]) - float(it.get(f) or 0)) > 0.0001:
                price_changes.append({"product_id": pid, "field": f, "to": float(ln[f])})
    return by_pid, qty_plan, price_changes, diff


async def _regen_tasks(order_id: str, actor_name: str, sebab: str = "Barang tidak lagi dipesan (pesanan diubah)") -> None:
    """Pesanan yang sudah di gudang → tugas gudang DISESUAIKAN dengan alokasi baru, lalu status pesanannya dihitung lagi.

    FIX-3b (STM-OUT-3) — dulu semua tugas DIHAPUS lalu dibuat ulang (id tugas berganti di tengah kerja gudang, jejak
    doc_refs putus). Kini: tugas reguler per produk×gudang yang belum mulai diperbarui qty & alokasinya; alokasi baru
    mendapat tugas baru; tugas yang alokasinya hilang → `cancelled` (berjejak), tidak dihapus. Tugas potong sample
    tidak disentuh (override tidak berlaku untuk pesanan sample).

    C5 — jumlah yang bertambah lewat tugas yang sudah ada dinilai syarat bayarnya seperti tugas baru: belum terpenuhi → tugasnya tetap
    sebanyak semula dan kelebihannya menunggu (`syarat_kirim.tugas_tertahan`)."""
    from services.fulfillment_status import cabut_tanda_basi, create_outbound_tasks_for_order
    from services import outbound_task_state as _ots
    from services import rencana_tugas as _rt   # G4-A — alokasi dibagi per kiriman lebih dulu
    await _rt.bagi(order_id)
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "allocations": 1})
    mulai = await _rt.alokasi_mulai(order_id)   # kiriman lain pesanan ini yang sudah dikerjakan gudang tetap
    allocs: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for a in (order or {}).get("allocations") or []:
        if a.get("source") != "sample_cut" and a.get("id") not in mulai:
            allocs.setdefault((a["product_id"], a["warehouse_id"]), []).append(a)
    tasks = await db.wms_tasks.find({"order_id": order_id, "flow_type": "outbound",
                                     "task_subtype": {"$ne": "sample_cut"},
                                     "status": {"$in": ["created", "scheduled"]}}, {"_id": 0}).to_list(500)
    tasks = [t for t in tasks if t.get("allocation_id") not in mulai]
    masih = {a.get("id") for bucket in allocs.values() for a in bucket}
    pasang: List[Tuple[Dict[str, Any], Optional[Dict[str, Any]]]] = []
    for t in sorted(tasks, key=lambda x: x.get("allocation_id") not in masih):   # yang alokasinya masih ada dilayani dulu
        bucket = allocs.get((t.get("product_id"), t.get("warehouse_id"))) or []
        a = next((x for x in bucket if x.get("id") == t.get("allocation_id")), None) or (bucket[0] if bucket else None)
        if a:
            bucket.remove(a)
        pasang.append((t, a))
    jumlah, menunggu = await _jumlah_yang_boleh(order_id, pasang, actor_name)
    for t, a in pasang:
        if a and jumlah[a["id"]] > EPS:
            await db.wms_tasks.update_one(
                {"id": t["id"], "status": t["status"], "picked_qty": {"$in": [0, 0.0, None]}},
                {"$set": {"quantity": jumlah[a["id"]], "allocation_id": a.get("id"),
                          "updated_at": now_iso()},
                 "$push": {"status_history": _ots.history_entry(t["status"], actor_name, "override_qty",
                                                                "jumlah disesuaikan karena pesanan diubah", t["status"])}})
        else:
            await _ots.transition(t["id"], "cancel", "cancelled", actor_name=actor_name,
                                  set_fields={"cancel_reason": "Menunggu syarat bayar" if a else sebab,
                                              "cancelled_by": actor_name},
                                  from_status=("created", "scheduled"), note="pesanan diubah", prev_status=t["status"])
    new_ids = {a.get("id") for bucket in allocs.values() for a in bucket if a.get("id")} | menunggu
    if new_ids:
        await create_outbound_tasks_for_order(order_id, actor_name, only_alloc_ids=new_ids)
    await _rt.selaraskan_tugas(order_id, actor_name)
    await ubah_sebagian.sesuaikan_tugas(order_id, actor_name)   # PP-27 — tugas yang sedang berjalan ikut turun
    await cabut_tanda_basi(order_id)
    from services.fulfillment_status import recompute_so_status
    await recompute_so_status(order_id)


async def _jumlah_yang_boleh(order_id: str, pasang: List[Tuple[Dict[str, Any], Optional[Dict[str, Any]]]],
                             actor_name: str) -> Tuple[Dict[str, float], Set[str]]:
    """C5 — ({id alokasi: jumlah tugasnya}, alokasi yang harus menunggu). Jatah tiap barang = jumlah tugasnya yang sudah ada; yang melebihinya
    dinilai syarat bayarnya sekali, dan bila belum terpenuhi alokasinya disisihkan (`rencana_tugas.sisihkan`)."""
    from services import rencana_tugas as _rt
    from services import syarat_kirim
    jumlah = {a["id"]: round(float(a.get("quantity") or 0), 2) for _, a in pasang if a}
    jatah: Dict[str, float] = {}
    for t, _ in pasang:
        jatah[t["product_id"]] = jatah.get(t["product_id"], 0.0) + float(t.get("quantity") or 0)
    batas: Dict[str, float] = {}
    for _, a in pasang:
        if a:
            boleh = round(min(jumlah[a["id"]], jatah[a["product_id"]]), 2)
            jatah[a["product_id"]] -= boleh
            if jumlah[a["id"]] > boleh + EPS:
                batas[a["id"]] = boleh
    if not batas:
        return jumlah, set()
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not await syarat_kirim.belum_boleh(order, actor_name):
        return jumlah, set()
    lebih = await _rt.sisihkan(order_id, batas)
    return {**jumlah, **{a: tetap for a, (_, tetap) in lebih.items()}}, {baru for baru, _ in lebih.values()}


async def _barang_baru(order: Dict[str, Any], qty_plan: Dict[str, Any], adds: List[Dict[str, Any]],
                       actor: Dict[str, Any]) -> List[Dict[str, Any]]:
    """G1-I — susun dan periksa SEMUA barang tambahan (ada, tidak kembar, jumlah, harga) serta harga pesanan sesudah
    koreksi, sebelum klaim dan sebelum stok disentuh. Dulu diperiksa satu per satu sesudah stok dilepas/dipesan: barang
    berharga nol membuat koreksi ditolak tetapi stok pesanan sudah terlepas atau terpesan tanpa baris pesanan."""
    if not (qty_plan or adds):
        return []
    items = [{**i, **({"quantity": qty_plan[i["product_id"]]} if qty_plan.get(i["product_id"]) else {})}
             for i in order.get("items") or [] if qty_plan.get(i["product_id"], 1) is not None]
    baru: List[Dict[str, Any]] = []
    for add in adds:
        baru.append(await _new_item({**order, "items": items + baru}, add, actor))
    await _hitung_harga(order, [dict(i) for i in items + baru])
    return baru


async def _hitung_harga(order: Dict[str, Any], items: List[Dict[str, Any]]) -> Dict[str, Any]:
    # TX-T1 — hitung ulang DARI potret pajak pesanan (aturan saat pesanan dibuat), bukan aturan hari ini.
    return await compute_order_pricing(items, entity_id=order.get("entity_id") or "",
                                       order_discount_percent=float(order.get("order_discount_percent") or 0),
                                       tax_override=(order.get("tax_override") or None), snapshot=potret_dokumen(order))


def _per_roll(rolls: List[Dict[str, Any]]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for r in rolls:
        out[r["id"]] = round(out.get(r["id"], 0.0) + float(r.get("length_remaining") or 0), 2)
    return out


async def _pulihkan_stok(order: Dict[str, Any], pegang: Dict[str, Dict[str, float]]) -> None:
    """G1-I — koreksi gagal di tengah: rollnya dikembalikan. Gagal memulihkan dicatat di log saja, supaya galat asalnya
    yang sampai ke pemakai."""
    try:
        await _kembalikan_roll(order, pegang, set())
    except Exception as exc:  # noqa: BLE001
        logger.error("[so_override] stok %s tidak pulih sesudah koreksi gagal: %s", order.get("number"), exc)


async def urungkan(order_id: str, amendment_id: str) -> None:
    """G7-T — penerapan `amendment_id` mati sebelum pesanannya tersimpan: pesanan memegang lagi roll semula (dicatat di
    kuncinya sebelum stok disentuh), saldo dihitung ulang, lalu kuncinya dilepas. Tidak ada peninggalan = tidak ada yang
    dikerjakan; aman diulang."""
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0})) or {}
    kunci = order.get(saga.LOCK) or {}
    if (kunci.get("niat") or {}).get("amendment_id") != amendment_id:
        return
    await _ke_semula(order, json.loads((kunci.get("langkah") or {}).get("pegang") or "{}"))


async def pegangan(order_id: str, pid: str) -> str:
    """Roll barang itu yang kini dipegang pesanan, untuk niat pekerjaan yang akan menukarnya."""
    return json.dumps({pid: _per_roll(await _held(order_id, pid))})


async def lanjutkan_ganti_roll(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T — Ganti Roll yang mati di tengah belum mengubah pesanannya (kuncinya lepas pada tulisan yang sama): roll semula
    dipegang lagi, dan orangnya tinggal memilih roll sekali lagi."""
    from services import niat
    async with kunci_pesanan(doc["id"], "ganti roll"):
        order = safe_doc(await niat.ambil_kunci("sales_orders", doc, "so_line_reallocate"))
        await _ke_semula(order, json.loads(order[saga.LOCK]["niat"]["pegang"]))
    return {"id": doc["id"]}


async def _ke_semula(order: Dict[str, Any], pegang: Dict[str, Dict[str, float]]) -> None:
    """Pasangan `_kembalikan_roll` untuk proses yang mati: saldonya ikut dihitung ulang, lalu kunci pesanannya dilepas."""
    if pegang:
        await _kembalikan_roll(order, pegang, set(pegang))
        from services.roll_service import rebuild_balance
        for pid in pegang:
            for wid in await db.inventory_rolls.distinct("warehouse_id", {"product_id": pid, "owner_entity_id": order["entity_id"]}):
                await rebuild_balance(pid, wid, order["entity_id"])
    await saga.release("sales_orders", order["id"], order[saga.LOCK]["token"])


async def _kembalikan_roll(order: Dict[str, Any], pegang: Dict[str, Dict[str, float]], pulih: set) -> None:
    """Pesanan memegang lagi roll yang SAMA seperti semula (`pegang` = {barang: {roll: panjang}}); lotnya sudah dipegang
    sebelumnya, jadi aturan lot toko tidak ditanyakan ulang. Roll yang sudah diambil orang lain diganti menurut aturan lot,
    dan sisanya tercatat sebagai kekurangan. `pulih` = barang yang alokasinya disusun ulang walau rollnya sudah sama."""
    kurang_lagi = set()
    ctx = await ap.dari_pesanan(order)
    siap = await ubah_sebagian.baca(order)
    gudang = {w["id"]: w for w in await db.warehouses.find({}, {"_id": 0}).to_list(200)}
    for pid, semula in pegang.items():
        kini = _per_roll(await _held(order["id"], pid))
        if kini == semula:
            continue
        pulih.add(pid)
        if kini:
            await _release(order, pid, sum(kini.values()) + 1, siap)
        masih = _per_roll(await _held(order["id"], pid))   # PP-27 — yang tidak pernah dilepas (sudah diambil gudang)
        for rid, qty in semula.items():
            if rid in masih:
                continue
            try:
                rolls = await ap.cadangkan_roll(ctx, pid, [{"roll_id": rid, "take_qty": qty}], campur=True, kembali=True)
                await record_reservation_movements(pid, rolls, order["id"], gudang)
            except HTTPException as exc:
                logger.warning("[so_override] roll %s tidak bisa dipegang lagi oleh %s: %s", rid,
                               order.get("number"), exc.detail)
        kurang = round(sum(semula.values()) - _qty(await _held(order["id"], pid)), 2)
        if kurang > EPS:
            kurang_lagi.add(pid)
            await _reserve(ctx, order, pid, kurang)
    if not pulih:
        return
    if order["status"] in ("approved", *ubah_sebagian.DI_GUDANG):
        from services.roll_service import set_order_rolls_status
        await set_order_rolls_status(order["id"], "committed")
    items = [dict(i) for i in order.get("items") or []]
    await ap.simpan_pesanan({"id": order["id"]}, {"$set": {"items": items, **await _susun_alokasi(
        ctx, order, items, pulih, "sistem (koreksi dibatalkan)", kurang_lagi, siap=siap, semula=pegang)}})
    if order["status"] in ubah_sebagian.DI_GUDANG:
        await _regen_tasks(order["id"], "Sistem")


async def _susun_alokasi(ctx: "ap.KonteksPesanan", order: Dict[str, Any], items: List[Dict[str, Any]], touched: set,
                         nama: str, kekurangan: Optional[set] = None, siap: Optional["ubah_sebagian.Siap"] = None,
                         semula: Optional[Dict[str, Dict[str, float]]] = None) -> Dict[str, Any]:
    """Alokasi pesanan dari roll yang kini dipegang untuk barang `touched`, dan baris kekurangan untuk barang
    `kekurangan` (bawaan = `touched`; lainnya tetap). `reserved_qty`/`backorder_qty` baris `items` ikut diperbarui. PP-27 — alokasi yang
    tugasnya sudah berjalan tetap (`siap`); `semula` = roll yang dipegang sebelum diubah."""
    kekurangan = touched if kekurangan is None else kekurangan
    siap = await ubah_sebagian.baca(order) if siap is None else siap
    warehouses = {w["id"]: w for w in await db.warehouses.find({}, {"_id": 0}).to_list(200)}
    allocations = [a for a in order.get("allocations") or [] if a.get("product_id") not in touched]
    backorders = [b for b in order.get("backorders") or []
                  if b.get("product_id") not in kekurangan or b.get("status") == "fulfilled"]
    kembar = [p for p in dict.fromkeys(i["product_id"] for i in items) if p in touched and baris_pesanan.kembar({"items": items}, p)]
    for pid in kembar:   # P1-G — barang di beberapa baris: rollnya dibagi ke barisnya, bukan dihitung di tiap baris
        baru, tunggu = await baris_pesanan.susun(ctx, {**order, "items": items}, pid, await _held(order["id"], pid), warehouses,
                                                 f"Disesuaikan karena pesanan diubah oleh {nama}.")
        allocations += baru
        backorders += tunggu if pid in kekurangan else []
    for it in items:
        if it["product_id"] not in touched or it["product_id"] in kembar:
            continue
        allocations += await _sync_line(order, it, warehouses, nama, siap, (semula or {}).get(it["product_id"], {}))
        if it["product_id"] in kekurangan and it["backorder_qty"] > EPS:
            backorders.append(ap.baris_kekurangan(
                it, order.get("entity_id"), ap.kota_kirim(order), it["reserved_qty"], it["backorder_qty"],
                await ap.penanda_segar(ctx, order, it["product_id"], it["backorder_qty"])))
    return {"allocations": allocations, "backorders": backorders,
            "has_backorder": any(float(b.get("backorder_qty") or 0) > EPS for b in backorders),
            "is_split_warehouse": len({a["warehouse_id"] for a in allocations}) > 1,
            "has_mixed_lot": any(a.get("lot_mode") == "mixed" for a in allocations)}


async def _pegang_roll(ctx: "ap.KonteksPesanan", order: Dict[str, Any], pid: str, baris: List[Dict[str, Any]], tetap: Iterable[str] = ()) -> None:
    """Roll yang ditunjuk orangnya dipegang utuh; `tetap` = roll barang itu yang tidak dilepas (lot acuannya)."""
    if not baris:
        return
    gudang = {w["id"]: w for w in await db.warehouses.find({}, {"_id": 0}).to_list(200)}
    rolls = await ap.cadangkan_roll(ctx, pid, baris, acuan=await ap.kelompok_roll(ctx, tetap) if tetap else None)
    await record_reservation_movements(pid, rolls, order["id"], gudang)


async def _ubah_jumlah(ctx: "ap.KonteksPesanan", order: Dict[str, Any], it: Dict[str, Any], nb: float, siap: "ubah_sebagian.Siap",
                       ln: Dict[str, Any], turun: Iterable[str]) -> None:
    """Yang dipegang baris ini mengikuti jumlah barunya `nb` (satuan dasar). Yang sudah dikirim ikut dihitung sudah ada."""
    pid = it["product_id"]
    lepas, tambah = set(ln.get("roll_lepas") or []), list(ln.get("roll_tambah") or [])
    if lepas or tambah:
        held = await _held(order["id"], pid)
        buang = {ubah_sebagian.kunci_roll(r) for r in held if r["id"] in lepas}
        await _release(order, pid, _qty([r for r in held if r["id"] in lepas]), siap, hanya=buang)
        panjang = {r["id"]: round(float(r.get("length_remaining") or 0), 2) async for r in db.inventory_rolls.find(
            {"id": {"$in": tambah}}, {"_id": 0, "id": 1, "length_remaining": 1})}
        baris = [{"roll_id": x, "take_qty": panjang.get(x, 0.0)} for x in tambah]
        await _pegang_roll(ctx, order, pid, baris, [r["id"] for r in held if r["id"] not in lepas])
        it["qty_rolls"] = max(int(it.get("qty_rolls") or 0) - len(lepas) + len(tambah), 1)
        it["roll_lines"] = [x for x in it.get("roll_lines") or [] if x.get("roll_id") not in lepas] + baris
        return
    pend_ic = float(it.get("intercompany_pending_qty") or 0)
    ada = round(_qty(await _held(order["id"], pid)) + siap.keluar(pid), 2)
    if nb + EPS < ada:
        await _release(order, pid, ada - nb, siap, turun)
    elif nb > ada + pend_ic + EPS and it.get("purchase_mode") != "roll":
        await _reserve(ctx, order, pid, nb - ada - pend_ic)


async def _apply_lines(order, items, by_pid, qty_plan, baru, actor, diff, siap, semula, lines=(), turun=None, dampak=(), hitung_ulang=()) -> Dict[str, Any]:
    """`order` = pesanan dengan kepala BARU (cara kirim & tempat ambil yang sedang disimpan); `baru` = barang tambahan;
    `dampak` = roll kota lain yang dilepas (`pesanan_ganti_kota.rencana`); `turun` = {barang: kiriman yang dikurangi}."""
    # grade wajib barang pengganti ikut dibaca konteks pesanan (barangnya belum ada di baris tersimpan)
    ctx = await ap.dari_pesanan({**order, "items": [*items, *baru]})
    touched = set(hitung_ulang)
    faktor = await faktor_pesanan([by_pid[p] for p, q in qty_plan.items() if q is not None])
    baris = {ln.get("product_id"): ln for ln in lines}
    await ganti_kota.lepas(order["id"], dampak)
    for d in dampak:
        if d["product_id"] not in qty_plan and d["needed_qty"] > EPS:   # baris yang jumlahnya diubah ditangani di bawah
            await _reserve(ctx, order, d["product_id"], d["needed_qty"])
        touched.add(d["product_id"])
    for pid, q in qty_plan.items():
        it = by_pid[pid]
        if q is None:
            await _release(order, pid, _qty(await _held(order["id"], pid)) + 1, siap)
            items[:] = [i for i in items if i["product_id"] != pid]
        else:
            nb = round(q * faktor[pid], 2)
            await _ubah_jumlah(ctx, order, it, nb, siap, baris.get(pid) or {}, (turun or {}).get(pid) or ())
            it["quantity"], it["base_quantity"] = q, nb
        touched.add(pid)
    for it in baru:
        items.append(it)
        if it.get("purchase_mode") == "roll" and it.get("roll_lines"):
            await _pegang_roll(ctx, order, it["product_id"], [{k: x[k] for k in ("roll_id", "take_qty")} for x in it["roll_lines"]])
        else:
            await _reserve(ctx, order, it["product_id"], it["base_quantity"])
        touched.add(it["product_id"])
        diff.append(_chg(it["product_name"], "add", "Tambah baris", 0, it["quantity"], it["product_id"]))
    if touched and order["status"] in ("approved", *ubah_sebagian.DI_GUDANG):
        # FIX-3b (STM-OUT-3) — roll tambahan untuk SO yang sudah disetujui ikut `committed` (dulu tetap `reserved`).
        from services.roll_service import set_order_rolls_status
        await set_order_rolls_status(order["id"], "committed")
    susunan = await _susun_alokasi(ctx, order, items, touched, actor.get("name", ""), siap=siap, semula=semula)
    priced = await _hitung_harga(order, items)
    patch = {**{k: v for k, v in priced.items() if k != "settings"}, **susunan}
    if order["status"] in ("reserved", "waiting_stock"):
        total = sum(float(i.get("reserved_qty") or 0) for i in patch.get("items") or items)
        patch["status"] = "reserved" if total > EPS else "waiting_stock"
    return patch


async def apply(order_id: str, body: Dict[str, Any], actor: Dict[str, Any], *,
                can_loosen_term: bool = False, permintaan: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Terapkan perubahan ke pesanan → `{order, changes, city_impact}`. `permintaan` (G6-B, dari `permintaan_perubahan_service.terapkan`):
    `updated_at` pesanan yang dinilai (berubah = 409, tidak ada yang ditulis), `kunci_nilai` (nilai/termin ikut berubah),
    `order_discount_percent`, `lepas_kota` (kota tujuan kirim bila roll di luarnya dilepas), `header_tambahan`, `riwayat` (tulisan jejak yang ikut tersimpan bersama perubahan), dan tiga kait:
    `sesudah_klaim(dokumen_terkunci)` sesudah pesanan terkunci tetapi sebelum stok disentuh, `sebelum_simpan(perubahan, dampak_kota)`
    tepat sebelum pesanannya ditulis, `gagal()` bila sesudahnya tidak jadi tersimpan. `amendment_id` = niat di kunci
    pesanannya (G7-T): prosesnya mati sebelum tersimpan → `urungkan`, sesudahnya → `rampungkan`.

    Kunci bersama pesanan dipegang sampai tugas gudang dan semua turunannya selesai: pindai, kirim, faktur, dan uang masuk
    menunggu, jadi tidak ada yang bekerja dengan angka separuh jadi."""
    async with kunci_pesanan(order_id, "ubah pesanan"):
        return await _terapkan(order_id, body, actor, can_loosen_term=can_loosen_term, permintaan=permintaan)


async def _terapkan(order_id: str, body: Dict[str, Any], actor: Dict[str, Any], *, can_loosen_term: bool,
                    permintaan: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    minta = permintaan or {}
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise OverrideError("Pesanan tidak ditemukan.")
    why = await lock_reason(order)
    if why:
        raise OverrideError(why)
    note = (body.get("note") or "").strip()
    hdr_patch, diff = await _header(order, {**(body.get("header") or {})}, can_loosen_term=can_loosen_term)
    hdr_patch.update(minta.get("header_tambahan") or {})
    by_pid, qty_plan, price_changes, line_diff = _plan_lines(order, body.get("lines") or [])
    diff += line_diff
    adds = [a for a in body.get("add_items") or [] if float(a.get("quantity") or 0) > 0]
    price_changes = [c for c in price_changes if qty_plan.get(c["product_id"], 1) is not None]
    diskon = minta.get("order_discount_percent")
    if price_changes and permintaan is None:
        raise OverrideError("Harga dan diskon diubah lewat Permintaan perubahan yang disetujui.")
    if not (hdr_patch or qty_plan or adds or price_changes or diskon is not None):
        raise OverrideError("Belum ada perubahan.")
    if sum(1 for p in by_pid if qty_plan.get(p, 1) is not None) + len(adds) == 0:
        raise OverrideError("Pesanan minimal punya satu baris. Bila semuanya dihapus, batalkan pesanannya.")
    if minta.get("kunci_nilai", bool(qty_plan or adds or "payment_term_code" in hdr_patch)):
        # G2-A T3 (10-DP-05, M4) — jumlah, baris, harga, dan termin mengubah nominal instruksi bayar yang sudah dikirim
        from services import payment_code_service as _pcs
        kunci = await _pcs.alasan_kunci_ubah(order)
        if kunci:
            raise OverrideError(kunci)

    if hdr_patch.get("shipping_address"):
        # G2-A — `customer_city` = domisili, tidak ikut alamat kirim; kota kirim dipakai mencari roll terdekat
        # (`alokasi_pesanan.kota_kirim`).
        hdr_patch["shipping_city"] = hdr_patch["shipping_address"].get("city") or order.get("customer_city", "")
    kepala = {**order, **hdr_patch}   # G1-D — roll dicari menurut cara kirim & tempat ambil yang BARU
    if diskon is not None:
        kepala["order_discount_percent"] = float(diskon)
    dampak = await ganti_kota.rencana(order, kepala, qty_plan, minta.get("lepas_kota") or "")
    if any(d["blocked"] for d in dampak):
        raise OverrideError(" ".join(d["message"] for d in dampak if d["blocked"]))
    hitung_ulang = ganti_kota.tanda_lot_basi(order, kepala)
    line_touch = bool(qty_plan or adds or price_changes or dampak or hitung_ulang or diskon is not None or "tax_override" in hdr_patch)
    baru = await _barang_baru(kepala, qty_plan, adds, actor)
    dropped_sp: List[Dict[str, Any]] = []
    # G1-D — isi yang sudah diubah orang lain sejak dibaca di sini → 409 dan kunci dilepas; `sesudah_klaim` membandingkannya
    # lagi dengan isi yang dinilai pengusul.
    terkunci = await saga.claim_terbaca("sales_orders", order, "so_override", actor=actor.get("name", ""), precondition={
        "status": order["status"], **({"updated_at": minta["updated_at"]} if minta.get("updated_at") else {})},
        detail=minta.get("bila_berubah") or "", niat={"amendment_id": minta["amendment_id"]} if minta.get("amendment_id") else None)
    patch = dict(hdr_patch)
    pegang: Dict[str, Dict[str, float]] = {}
    try:
        if minta.get("sesudah_klaim"):
            await minta["sesudah_klaim"](terkunci)
        for pid in {*qty_plan, *(i["product_id"] for i in baru), *(d["product_id"] for d in dampak), *hitung_ulang}:
            pegang[pid] = _per_roll(await _held(order_id, pid))
        if pegang and minta.get("amendment_id"):   # sebelum stok disentuh; dibaca `urungkan`
            await saga.catat("sales_orders", terkunci, pegang=json.dumps(pegang))
        if line_touch:
            items = [dict(i) for i in order.get("items") or []]
            by_pid = {i["product_id"]: i for i in items}
            for c in price_changes:
                by_pid[c["product_id"]][c["field"]] = c["to"]
            async with hak_roll.boleh_dipegang_lagi(order_id):
                patch.update(await _apply_lines(kepala, items, by_pid, qty_plan, baru, actor, diff, await ubah_sebagian.baca(order), pegang,
                                                body.get("lines") or [], (minta.get("rencana") or {}).get("turun"), dampak, hitung_ulang))
            patch.update(ubah_sebagian.tulisan_rencana(order, minta.get("rencana"), actor.get("name", ""), minta.get("nomor") or ""))
            dampak = ganti_kota.hasil(dampak, items, patch["allocations"])
            diff += [_chg(d["product_name"], "city_release", "Roll di kota lain dilepas",
                          *ganti_kota.dari_menjadi(d), d["product_id"]) for d in dampak]
            if _uang_masuk(terkunci):   # baris uang muka jadwal tagihan ikut nilai baru (`billing_schedule_service._gabung`)
                patch["dp_ikut_nilai"] = True
            removed = [p for p, q in qty_plan.items() if q is None]
            dikoreksi = {c["product_id"] for c in price_changes}   # G6-B — pengajuan lama atas harga yang sudah dikoreksi
            if diskon is not None and float(diskon) != float(order.get("order_discount_percent") or 0):
                dikoreksi |= {i["product_id"] for i in order.get("items") or []}
            if removed or dikoreksi:   # keputusan owner 2026-10-21 — entri harga khusus produk yang dihapus ikut batal
                pa = [dict(p) for p in order.get("pending_approvals") or []]
                dropped_sp = so_approvals.cancel_for_removed_products(
                    pa, removed, f"Baris dihapus saat pesanan diubah: {note}", actor.get("name", ""))
                dropped_sp += so_approvals.cancel_for_removed_products(
                    pa, dikoreksi, so_approvals.SEBAB_HARGA_DIKOREKSI, actor.get("name", ""), statuses=("pending",))
                if dropped_sp:
                    patch["pending_approvals"] = pa
                    patch.update(so_approvals.approval_fields({**order, **patch}, require_validation=False))
                    for e in dropped_sp:
                        diff.append(_chg(e.get("product_name") or e.get("product_id"), "special_price_cancelled",
                                         "Pengajuan harga khusus dibatalkan "
                                         f"({'baris dihapus' if e.get('product_id') in removed else 'harga sudah dikoreksi'})",
                                         e.get("previous_status"), "cancelled", e.get("product_id", "")))
        if patch.get("items"):   # VP-3 — barang yang baru masuk ikut menyebut versi warnanya
            from services import versi_warna
            await versi_warna.tandai_baris(patch["items"], [*(order.get("versi_approvals") or []), *(minta.get("versi_setuju") or [])])
        now = now_iso()
        patch.update({"updated_at": now, "last_override_at": now, "last_override_by": actor.get("name", "")})
        patch.update(stage_fields({**order, **patch}))
        jejak = minta.get("riwayat") or {}
        ubah = saga.finish_set({**patch, **(jejak.get("$set") or {})})
        ubah.update({k: v for k, v in jejak.items() if k != "$set"})
        if minta.get("sebelum_simpan"):
            await minta["sebelum_simpan"](diff, dampak)
        with sedang_ditulis("sales_orders", {"id": order_id}):   # tanggal kirim yang berganti dan catatannya satu
            await ap.simpan_pesanan({"id": order_id, **saga.milik(terkunci)}, ubah, hanya_dari=terkunci.get("status"))
            await catat_tenggat("sales_orders", order, {**order, **patch}, actor, note)
    except Exception:
        # galat sesudah pesanan tersimpan (merapikan roll tahanan) = perubahannya sudah berlaku: stok dan notanya tetap
        cap = patch.get("last_override_at")
        try:
            if not (cap and await db.sales_orders.find_one({"id": order_id, "last_override_at": cap}, {"_id": 1})):
                await _pulihkan_stok(order, pegang)
                if minta.get("gagal"):
                    await minta["gagal"]()
        finally:
            await saga.release("sales_orders", order_id)
        raise
    if dropped_sp:
        await so_approvals.gugurkan_harga(db, order, dropped_sp, actor)
    if line_touch and order["status"] in ubah_sebagian.DI_GUDANG:
        await _regen_tasks(order_id, actor.get("name", ""))
    elif order["status"] in ubah_sebagian.DI_GUDANG and any(f in hdr_patch for f in KIRIM_FIELDS):
        from services import rencana_tugas as _rt   # G4-A — cara & tanggal ambil baru sampai ke tugas gudang
        await _rt.selaraskan_tugas(order_id, actor.get("name", ""))
    from services.customer_service import _order_grand_total
    await _sesudah_ubah(order_id, _order_grand_total(order), order.get("payment_term_code") or "", actor)
    return {"order": safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0})), "changes": diff,
            "city_impact": dampak}


def _uang_masuk(order: Dict[str, Any]) -> bool:
    from services.customer_service import _order_paid
    return _order_paid(order) > EPS


async def rampungkan(order_id: str, awal: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """G7-T — perubahannya sudah tersimpan tetapi prosesnya mati: jalankan semua turunannya (tiap langkah aman diulang).
    `awal` = `amendment_service.keadaan_awal`."""
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    await ap.rapikan(order)
    gugur = [p for p in order.get("pending_approvals") or [] if p.get("type") == "special_price" and p.get("status") == "cancelled"]
    await so_approvals.gugurkan_harga(db, order, gugur, actor)
    if order["status"] in ubah_sebagian.DI_GUDANG:
        await _regen_tasks(order_id, actor.get("name", ""))
    await _sesudah_ubah(order_id, awal["nilai_awal"], awal["termin_awal"], actor)


async def _sesudah_ubah(order_id: str, nilai_lama: float, termin_lama: str, actor: Dict[str, Any]) -> None:
    """Turunan sesudah perubahan tersimpan; `nilai_lama`/`termin_lama` = sebelum diubah."""
    from services import ar_allocation_service as _aas
    await _aas._segarkan(order_id)   # status bayar selalu dihitung lagi dari pesanan tersimpan, bukan dari uang yang terbaca tadi
    from services import faktur_koreksi
    await faktur_koreksi.segarkan_aman(order_id)
    # CR-T3 — titik `pesanan_diubah` SESUDAH perubahan tersimpan, hanya bila nilai tagihan naik atau termin lebih
    # longgar: perubahan tetap berlaku; gagal diperiksa → "Tahan kredit".
    from services import credit_gate as _cg
    await _cg.after_order_changed(order_id, nilai_lama, termin_lama, actor)
    # G2-A T2 (10-CC-02) — jadwal tagihan + kode bayar ikut nilai/termin baru, tahan bayar disegarkan (tidak melempar)
    from services import so_release_service as _rel   # PP-27 (PG-1256) — persetujuan harga yang gugur mungkin yang terakhir ditunggu
    await _rel.lanjut_bila_tuntas(order_id, actor, "pesanan diubah")
    from services import billing_schedule_service as _bss
    from services import pay_hold_service as _phs
    await _bss.kait_aman("ubah pesanan", _bss.on_order_changed, order_id, actor)
    await _phs.segarkan_sesudah_ubah(order_id, actor, why="pesanan diubah")


async def kabari_kelebihan(order: Dict[str, Any], lebih: float, ref: str, sesudah: str = "") -> None:
    """G6-B — uang yang diterima sekarang lebih dari nilai pesanannya: kabar ke orang keuangan. Tidak pernah melempar."""
    if round(lebih, 2) <= EPS:
        return
    from services import notification_service as ns
    from core_utils import rupiah
    try:
        await ns.create_notification(
            notif_type="order_change_finance", title=f"Nilai {order.get('number')} berubah", severity="warning",
            body=f"Pembayaran {order.get('number')} sekarang lebih {rupiah(lebih)}{sesudah}. Pakai untuk tagihan lain lewat Kasus "
                 "Keuangan, pilih Pindahkan alokasi ke pesanan yang benar.",
            recipient_role="finance", entity_id=order.get("entity_id") or None, link="orders", ref=ref)
    except Exception as exc:  # noqa: BLE001 — pemberitahuan tidak membatalkan perubahan
        logger.warning("[G6-B] kabar kelebihan bayar %s gagal: %s", order.get("number"), exc)


async def notify_sales(order: Dict[str, Any], actor: Dict[str, Any], title: str, body: str, ref: str = "") -> None:
    """Pemberitahuan di aplikasi ke sales pemilik pesanan (tanpa email/WA)."""
    from services import notification_service as ns
    ids = {str(m.get("sales_id")) for m in order.get("sales_team") or [] if m.get("sales_id")}
    ids.update(str(order[k]) for k in ("sales_id", "created_by") if order.get(k))
    ids.discard(str(actor.get("id") or ""))
    for uid in ids:
        await ns.create_notification(notif_type="so_override", title=title, body=body[:400], severity="info",
                                     link="orders", entity_id=order.get("entity_id") or None,
                                     recipient_role="", recipient_user=uid, dedupe=False, ref=ref)
