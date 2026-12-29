"""ADAPTASI P4 — UBAH DATA ROLL (ERP `POST /inventory/rolls/{id}/correct` + C5 `POST /api/handheld/rolls/{id}/correct`;
spec `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §6.5, B-2/B-3/B-7, A-3).

Berlaku langsung bagi pemegang izin `inventory.correct_roll` (tanpa kontrol 2 orang, B-3), alasan wajib (≥ 5 huruf).
`expected` = data roll yang DILIHAT staf (compare-and-set): roll sudah diubah orang lain → 409 `ROLL_CHANGED` + data
terbaru, tidak ada perubahan yang hilang. Satu koreksi dikunci per roll (`correction_op`) supaya dua koreksi hampir
bersamaan (C5 + ERP) tidak saling menimpa; kunci basi (proses mati) kedaluwarsa sesudah `KUNCI_TTL` detik.

Per field — semua lewat jalur baku yang sudah ada (tidak ada penulis/rumus kedua):
  * qty (+unit)  `roll_adjust_service.adjust_roll_qty` (fungsi inti yang SAMA dengan opname per roll): mutasi
                 `roll_correction` ±, qty 0 → `consumed` + tag dipensiunkan; jurnal opname hanya bila mode adaptasi PT
                 MATI (`post_gl = not mode_aktif`).
  * lot          teks lot persis (B-2): `dye_lot` DAN lot ERP pindah ke kode yang sama (`lot_service.resolve_or_create`),
                 kedua lot dihitung ulang, mutasi `roll_correction` qty 0 `from_lot` → `to_lot` (teks lot) yang
                 menyimpan panjang yang pindah `lot_move_qty` + kode lot ERP `from_lot_code`/`to_lot_code` (B-8: laporan
                 tingkat lot membelahnya −L lot asal / +L lot tujuan; tingkat produk tetap 0). Qty & lot dalam satu
                 permintaan: lot DULU, lalu mutasi qty di lot BARU.
  * grade        `grade_service.set_roll_grade` (riwayat grade, sumber `roll_correction`); turun ke BS mengikuti aturan
                 nilai yang ada — kecuali mode adaptasi (tanpa jurnal). KODE Task 7 (P-13): produk yang kodenya membawa
                 grade → roll PINDAH ke varian grade itu (`grade_variant_service`; diperiksa sebelum tulisan pertama:
                 varian nonaktif / belum ada → 409); hasil `varian` + `message` menyebut kode baru & label cetak ulang.
  * bin_id       `location_service.place_roll` (aturan bin, kapasitas, zona beku) → mutasi `putaway` asal → tujuan (B-7).
  * note         catatan roll (`note`).
Produk/SKU tidak bisa diubah langsung (K-OPN-06) — hanya ikut grade (P-13, di atas). Ditolak: roll
dicadangkan/dialokasikan (pesan menyebut nomor dokumennya),
sedang dipindah, status bukan stok fisik di gudang, zona beku, periode buku tertutup.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import new_id, now_iso, parse_decimal, safe_doc
from db import db
from services import hak_roll
from services import roll_adjust_service as adj

logger = logging.getLogger(__name__)

UBAH = ("qty", "unit", "lot", "grade", "bin_id", "note")
STATUS_BOLEH = ("available", "quarantine", "hold", "blocked", "damaged")
KUNCI_EXPECTED = ("length_remaining", "lot", "grade", "bin_id")
KUNCI = "correction_op"
KOLEKSI = "roll_corrections"   # dokumen koreksi: jejak sebelum → sesudah, nomor KOR-…, status jurnal (`gl_status`)
STATUS_LABEL = {"processing": "Sedang diproses", "applied": "Tersimpan", "partial": "Sebagian tersimpan",
                "failed": "Gagal"}
KUNCI_TTL = 120   # detik
ALASAN_MIN = 5
PESAN_BERUBAH = "Data roll sudah berubah (oleh orang lain atau proses lain) — periksa data terbaru lalu ulangi."
PESAN_PUTUS = "Permintaan terputus di tengah proses."
#: Aturan layar Ubah data — dikirim server (info roll ERP & C5) supaya layar tidak menyalin aturannya sendiri.
ATURAN = {"alasan_min": ALASAN_MIN, "status_boleh": list(STATUS_BOLEH)}


def lot_tampil(roll: Dict[str, Any]) -> str:
    """"Lot" yang dilihat & diubah staf = teks lot persis di kain/Excel (`dye_lot`, B-2); data lama tanpa dye lot →
    nomor lot ERP."""
    return str(roll.get("dye_lot") or roll.get("lot") or "")


def harapan(roll: Dict[str, Any]) -> Dict[str, Any]:
    """Isi `expected` yang PERSIS dibandingkan `correct_roll` (info roll ERP & C5 mengirimkannya apa adanya): qty sisa,
    lot tampil (teks lot persis / dye lot — BUKAN nomor lot ERP `roll.lot`), grade, rak."""
    return {"length_remaining": roll.get("length_remaining"), "lot": lot_tampil(roll), "grade": roll.get("grade") or "",
            "bin_id": roll.get("bin_id") or None}


def bentuk(roll: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Data roll untuk layar Ubah data (ERP & C5) — juga isi `expected` permintaan berikutnya."""
    if not roll:
        return None
    from services import roll_state
    return {"id": roll["id"], "roll_no": roll.get("roll_no") or "", "length_remaining": roll.get("length_remaining"),
            "unit": roll.get("unit") or "", "lot": lot_tampil(roll), "grade": roll.get("grade") or "",
            "bin_id": roll.get("bin_id") or None, "bin_code": roll.get("bin_code") or "",
            "status": roll.get("status") or "", "status_label": roll_state.label(roll.get("status") or ""),
            "note": roll.get("note") or ""}


def galat_berubah(roll: Optional[Dict[str, Any]]) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": "ROLL_CHANGED", "message": PESAN_BERUBAH, "roll": bentuk(roll)})


def _galat(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _cocok(v: Any) -> Any:
    """Syarat kesamaan field; kosong = null / tidak ada / teks kosong."""
    return v if v not in (None, "") else {"$in": [None, ""]}


def _sama_expected(roll: Dict[str, Any], exp: Dict[str, Any]) -> bool:
    """`exp` = data yang dilihat staf, dibandingkan dengan `harapan(roll)` (normalisasi yang sama dengan info roll)."""
    kini = harapan(roll)
    try:
        sama_qty = abs(float(kini["length_remaining"] or 0) - float(exp["length_remaining"])) <= 1e-9
    except (TypeError, ValueError):
        return False
    return (sama_qty and kini["lot"] == str(exp.get("lot") or "") and kini["grade"] == str(exp.get("grade") or "")
            and kini["bin_id"] == (exp.get("bin_id") or None))


def _filter_expected(roll: Dict[str, Any], exp: Dict[str, Any]) -> Dict[str, Any]:
    """Syarat CAS = data yang dilihat staf (qty persis, lot tampil, grade, rak)."""
    lot_field = "dye_lot" if roll.get("dye_lot") else "lot"
    return {"length_remaining": roll.get("length_remaining"), lot_field: _cocok(roll.get(lot_field)),
            "grade": _cocok(roll.get("grade")), "bin_id": _cocok(roll.get("bin_id"))}


async def _nomor_pencadang(roll: Dict[str, Any]) -> str:
    """Nomor dokumen yang memegang roll (SO, TRF, BKM, …) — dari sumber nomor info roll (satu tempat)."""
    from services import roll_timeline_service as rts
    refs = [roll.get("reserved_ref")] + [x.get("ref") for x in roll.get("length_reservations") or [] if isinstance(x, dict)]
    owner = roll.get("owner_entity_id") or ""
    return ", ".join(await rts.nomor_dokumen(refs, [owner], pemilik=owner)) or "dokumen lain"


async def _periksa_roll(roll: Dict[str, Any]) -> None:
    from services import pemegang_roll, roll_state
    lain = await pemegang_roll.alasan([roll], abaikan=("tahanan", "qc_datang", "sisihan", "pesanan", "pindah", "keluar_manual", "makloon", "dokumen", "rak"))
    if lain:   # PP-06 — di bengkel, dipegang retur, atau diajukan hapus: datanya milik dokumen itu
        raise _galat(409, "ROLL_RESERVED", lain)
    held = roll.get("reserved_ref") or float(roll.get("length_reserved") or 0) > 0 or roll.get("length_reservations")
    if held:
        raise _galat(409, "ROLL_RESERVED", f"Roll {roll.get('roll_no')} sedang dipegang dokumen — lepas dulu dari "
                                           f"{await _nomor_pencadang(roll)}, baru ubah datanya.")
    if (roll.get("active_movement") or {}).get("id"):
        raise _galat(409, "ROLL_MOVING", f"Roll {roll.get('roll_no')} sedang dalam perpindahan — selesaikan dulu "
                                         "perpindahannya, baru ubah datanya.")
    if roll.get("status") not in STATUS_BOLEH:
        raise _galat(409, "ROLL_NOT_PHYSICAL", f"Roll {roll.get('roll_no')} berstatus "
                                               f"{roll_state.label(roll.get('status') or '')} — hanya roll yang ada "
                                               "di gudang (tidak dipesan) yang bisa diubah datanya.")


async def _rapikan(roll: Dict[str, Any], changes: Dict[str, Any]) -> Dict[str, Any]:
    """Nilai baru yang BENAR-BENAR berubah (sudah dinormalkan); galat isian → 400."""
    from services import grade_service
    from services.roll_service import to_base_qty
    out: Dict[str, Any] = {}
    if "unit" in changes and "qty" not in changes:
        raise _galat(400, "UNIT_WITHOUT_QTY", "Satuan hanya bisa diisi bersama qty.")
    if "qty" in changes:
        try:
            q = parse_decimal(changes["qty"], default=-1.0)
        except ValueError as exc:
            raise _galat(400, "QTY_INVALID", "Qty harus angka (koma desimal boleh, mis. 52,5).") from exc
        if q < 0:
            raise _galat(400, "QTY_INVALID", "Qty tidak boleh kosong atau negatif.")
        prod = await db.products.find_one({"id": roll.get("product_id")}, {"_id": 0}) or {}
        unit = str(changes.get("unit") or "").strip() or None
        base = round(float(await to_base_qty(prod, q, unit)), 4) if unit and unit != roll.get("unit") else round(q, 4)
        if abs(base - float(roll.get("length_remaining") or 0)) > adj.EPS:
            out["qty"] = base
    if "lot" in changes:
        lot = str(changes.get("lot") or "").strip()
        if not lot:
            raise _galat(400, "LOT_REQUIRED", "Lot tidak boleh kosong.")
        if lot != lot_tampil(roll):
            out["lot"] = lot[:80]
    if "grade" in changes:
        try:
            g = grade_service.normalize_or_raise(changes.get("grade"))
        except Exception as exc:  # noqa: BLE001 — DomainValidationError berpesan Indonesia
            raise _galat(400, "GRADE_INVALID", getattr(exc, "message", None) or str(exc)) from exc
        if g != (roll.get("grade") or ""):
            out["grade"] = g
    if "bin_id" in changes:
        b = str(changes.get("bin_id") or "").strip()
        if not b:
            raise _galat(400, "BIN_REQUIRED", "Pilih rak tujuan (roll tidak bisa dikeluarkan dari rak lewat Ubah data).")
        if b != (roll.get("bin_id") or ""):
            out["bin_id"] = b
    if "note" in changes:
        n = str(changes.get("note") or "").strip()[:500]
        if n != (roll.get("note") or ""):
            out["note"] = n
    if not out:
        raise _galat(400, "NO_CHANGE", "Tidak ada data yang berubah.")
    if out.get("qty", 1) <= adj.EPS and len(out) > 1:
        raise _galat(400, "QTY_ZERO_WITH_OTHERS", "Qty 0 menghabiskan roll — simpan qty 0 tersendiri, tanpa perubahan lain.")
    return out


async def _kunci(roll: Dict[str, Any], exp: Dict[str, Any], cor_id: str) -> Optional[Dict[str, Any]]:
    """Kunci koreksi (CAS terhadap data yang dilihat staf) + nomor urut koreksi roll. None = roll berubah / dikunci."""
    basi = (datetime.now(timezone.utc) - timedelta(seconds=KUNCI_TTL)).isoformat()
    from pymongo import ReturnDocument
    return await db.inventory_rolls.find_one_and_update(
        {"id": roll["id"], "status": roll.get("status"), "reserved_ref": {"$in": [None, {}]},
         "length_reserved": {"$not": {"$gt": 0}}, **_filter_expected(roll, exp),
         # G7-T (KB-15) — panjang yang sudah berubah tetapi belum dicatat (`qty`) dituntaskan `lanjutkan` dulu
         "$or": [{KUNCI: None}, {f"{KUNCI}.at": {"$lt": basi}, f"{KUNCI}.qty": {"$ne": True}}]},
        {"$set": {KUNCI: {"id": cor_id, "at": now_iso()}}, "$inc": {"correction_seq": 1}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)


def _cas(kunci: Dict[str, Any], cor_id: str) -> Dict[str, Any]:
    """Syarat CAS tiap tulisan koreksi (tinjauan akhir m1): kunci koreksi ini + status roll saat dikunci + roll belum
    dipegang dokumen/perpindahan (keadaan yang dibaca saat dikunci) — reservasi/perpindahan yang mendarat di tengah
    koreksi → tulisan berikutnya gagal → 409, tidak menimpa."""
    return {f"{KUNCI}.id": cor_id, "status": kunci.get("status"), "reserved_ref": {"$in": [None, {}]},
            "length_reserved": {"$not": {"$gt": 0}}, "active_movement.id": {"$in": [None, ""]}}


async def _lepas(roll_id: str, cor_id: str) -> None:
    await db.inventory_rolls.update_one({"id": roll_id, f"{KUNCI}.id": cor_id}, {"$unset": {KUNCI: ""}})


async def lanjutkan(cor: Dict[str, Any]) -> None:
    """G7-T (KB-15) — koreksi yang prosesnya mati. Panjang roll sudah berubah → mutasi, jurnal, saldo, dan tagnya
    dituntaskan dengan id yang sama (tidak pernah dua kali). Isian yang belum sempat berlaku TIDAK diteruskan: roll bisa
    sudah berubah, jadi koreksinya tercatat "sebagian"/"gagal" dan staf mengulangnya."""
    roll = await db.inventory_rolls.find_one({"id": cor["roll_id"]}, {"_id": 0}) or {}
    ubah, op = cor.get("changes") or {}, roll.get(KUNCI) or {}
    src = {"type": "roll_correction", "id": cor["id"], "ref": cor["id"], "adaptasi": cor.get("adaptasi"),
           "action": "roll_correction", "collection": KOLEKSI, "number": cor["number"],
           "label": f"Koreksi roll {cor.get('roll_no') or ''}".strip()}
    berlaku = {"lot": roll.get("dye_lot") == ubah.get("lot"), "grade": roll.get("grade") == ubah.get("grade"),
               "bin_id": roll.get("bin_id") == ubah.get("bin_id"), "note": roll.get("note") == ubah.get("note"),
               "qty": bool((op.get("id") == cor["id"] and op.get("qty")) or await db.inventory_movements.find_one(
                   {"id": f"mov_{cor['id']}_qty"}, {"_id": 1}))}
    if "qty" in ubah and berlaku["qty"]:
        asal = {**roll, **(op.get("harga") or {}), "product_id": cor["product_id"], "warehouse_id": cor["warehouse_id"], "owner_entity_id": cor["entity_id"]}
        plan = adj.rencana(asal, ubah["qty"], cor["before"]["length_remaining"])
        s = adj.Langkah(source=src, reason=cor.get("reason") or "", actor=cor.get("actor"))
        await s.mutasi(asal, plan, "roll_correction")
        if not cor.get("adaptasi"):
            await s.jurnal(asal, plan)
        await s.bangun_ulang(asal)
        if plan["consumed"]:
            await s.pensiun_tag(roll)
    applied = [k for k in ubah if berlaku.get(k)]
    status = "applied" if len(applied) == len(ubah) else "partial" if applied else "failed"
    akhir = await db.inventory_rolls.find_one({"id": cor["roll_id"]}, {"_id": 0}) or {}
    await db[KOLEKSI].update_one({"id": cor["id"], "status": "processing"}, {"$set": {
        "status": status, "applied": applied, "after": bentuk(akhir), "updated_at": now_iso(),
        **({} if status == "applied" else {"error": PESAN_PUTUS})}})
    await _lepas(cor["roll_id"], cor["id"])
    if applied:
        await hak_roll.sesudah_fakta([roll])


async def _ubah_lot(roll: Dict[str, Any], lot: str, src: Dict[str, Any], reason: str, actor: Dict[str, Any],
                   cas: Dict[str, Any]) -> str:
    from services import lot_service
    from services.movement_service import record_movement
    baru = await lot_service.resolve_or_create(
        product_id=roll["product_id"], owner_entity_id=roll.get("owner_entity_id") or "",
        warehouse_id=roll.get("warehouse_id") or "", lot_code=lot, source="adjustment",
        source_ref={"type": "roll_correction", "id": src["id"], "number": src["number"]}, dye_lot=lot,
        supplier_lot=roll.get("supplier_lot") or "", actor=actor.get("name") or "System")
    res = await db.inventory_rolls.update_one(
        {"id": roll["id"], "lot_id": roll.get("lot_id"), "length_remaining": roll.get("length_remaining"), **cas},
        {"$set": {"lot": baru["lot_number"], "lot_id": baru["id"], "dye_lot": lot, "updated_at": now_iso()}})
    if res.modified_count != 1:
        raise adj.RollChanged(await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0}))
    await lot_service.recompute_many([roll.get("lot_id") or "", baru["id"]])
    # B-8 — panjang yang pindah lot + kode lot ERP asal/tujuan: laporan tingkat lot membelah baris qty-0 ini
    pindah = round(float(roll.get("length_remaining") or 0), 4)
    mov = await record_movement(
        movement_type="roll_correction", quantity=0.0, unit=roll.get("unit") or "", product_id=roll["product_id"],
        warehouse_id=roll.get("warehouse_id") or "", owner_entity_id=roll.get("owner_entity_id") or "",
        roll_id=roll["id"], lot=baru["lot_number"], lot_id=baru["id"], source_document=src["number"],
        source_doc_type="roll_correction", source_doc_id=src["id"], from_lot=lot_tampil(roll), to_lot=lot,
        reason=reason, actor=actor, adaptasi=src["adaptasi"], qty_rolls=0, movement_id=f"mov_{src['id']}_lot",
        extra={"lot_move_qty": pindah, "from_lot_code": roll.get("lot") or "", "to_lot_code": baru["lot_number"],
               "from_lot_id": roll.get("lot_id") or "", "to_lot_id": baru["id"]})
    return mov["id"]


async def _proyeksi_lot(roll: Dict[str, Any], baru: Dict[str, Any]) -> Dict[str, Any]:
    """Roll sesudah perubahan lot (tanpa menulis apa pun) — supaya PERIKSA rak memakai lot yang sama dengan yang nanti
    dinilai `place_roll`. Lot yang belum ada → nomor lot ERP baru (berbeda dari semua lot di bin)."""
    if "lot" not in baru:
        return roll
    from services import lot_service
    lot = await lot_service.cari_lot(product_id=roll["product_id"], owner_entity_id=roll.get("owner_entity_id") or "",
                                     lot_code=baru["lot"])
    return {**roll, "dye_lot": baru["lot"], "lot": (lot or {}).get("lot_number") or f"(lot baru) {baru['lot']}",
            "lot_id": (lot or {}).get("id") or ""}


async def _periksa_rak(roll: Dict[str, Any], bin_id: str, actor: Dict[str, Any]) -> tuple:
    """PERIKSA rak tujuan TANPA menulis (sebelum perubahan pertama): ada di gudang roll, lolos aturan bin & kapasitas
    (`placement_rules.evaluate` + `check_override` tanpa pengecualian) → (gudang, node). Galat → 400/409."""
    from services import placement_rules as pr
    wh = await db.warehouses.find_one({"id": roll.get("warehouse_id")}, {"_id": 0}) or {}
    node = pr.resolve_bin(wh, bin_id) if wh else None
    if not node:
        raise _galat(400, "BIN_INVALID", "Rak tujuan tidak ada di gudang roll ini.")
    prod = await db.products.find_one({"id": roll.get("product_id")}, {"_id": 0}) or {}
    await pr.check_override(actor, None, await pr.evaluate(wh, node, roll, prod))
    return wh, node


async def _ubah_rak(roll: Dict[str, Any], wh: Dict[str, Any], node: Dict[str, Any], src: Dict[str, Any], reason: str,
                    actor: Dict[str, Any]) -> str:
    from services.location_service import place_roll
    out = await place_roll(roll, wh, node, actor=actor, reason=reason,
                           cas={f"{KUNCI}.id": src["id"], "status": roll.get("status")},
                           meta={"source_doc_type": "roll_correction", "source_doc_id": src["id"],
                                 "adaptasi": src["adaptasi"], "qty_rolls": 0})
    return out.get("movement_id") or ""


@hak_roll.fakta_sekali()   # G5-B — janjinya dihitung ulang sesudah kunci koreksi lepas
async def correct_roll(roll_id: str, *, changes: Dict[str, Any], reason: str, expected: Dict[str, Any],
                       actor: Dict[str, Any], source: str) -> Dict[str, Any]:
    """Ubah data satu roll → `{roll, applied: [field], label_outdated, movement_ids, number, journal_id, adaptasi}`.
    Cakupan PT/gudang diperiksa pemanggil (router ERP / konteks handheld)."""
    from services import adaptasi_service, grade_service
    from services import grade_variant_service as gvs
    from services import registration_freeze as rfz
    from services import rfid_print_service as rps
    from services.book_date import periksa_periode_dokumen_409
    changes = dict(changes or {})
    asing = sorted(set(changes) - set(UBAH))
    if asing:
        sku = {"product_id", "sku", "product"} & set(asing)
        raise _galat(400, "FIELD_NOT_EDITABLE", ("Produk/SKU roll tidak bisa diubah (K-OPN-06). " if sku else "")
                     + f"Kolom tidak bisa diubah lewat Ubah data: {', '.join(asing)}.")
    reason = (reason or "").strip()
    if len(reason) < ALASAN_MIN:
        raise _galat(400, "REASON_REQUIRED", f"Alasan wajib diisi (minimal {ALASAN_MIN} huruf).")
    exp = dict(expected or {})
    kurang = [k for k in KUNCI_EXPECTED if k not in exp]
    if kurang:
        raise _galat(400, "EXPECTED_REQUIRED", f"Data roll yang dilihat wajib dikirim (expected: {', '.join(kurang)}).")
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})
    if not roll:
        raise _galat(404, "ROLL_NOT_FOUND", "Roll tidak ditemukan.")
    roll = await gvs.lanjutkan(roll)   # KODE Task 7 — pindah varian grade sebelumnya yang terhenti diteruskan dulu
    if not _sama_expected(roll, exp):
        raise galat_berubah(roll)
    await _periksa_roll(roll)
    if str(changes.get("bin_id") or "").strip():
        # C5 mengirim KODE rak, ERP mengirim id: resolusi SEKALI di awal supaya cek zona beku, cek rak, dan tulisan
        # memakai bin yang sama (semua cek sebelum tulisan pertama).
        from services import placement_rules as pr
        wh0 = await db.warehouses.find_one({"id": roll.get("warehouse_id")}, {"_id": 0}) or {}
        node0 = pr.resolve_bin(wh0, str(changes["bin_id"]).strip()) if wh0 else None
        if not node0:
            raise _galat(400, "BIN_INVALID", "Rak tujuan tidak ada di gudang roll ini.")
        changes["bin_id"] = node0["bin"]["id"]
    baru = await _rapikan(roll, changes)
    # PERIKSA semua isian sebelum tulisan pertama (tidak ada perubahan setengah karena aturan yang bisa diperiksa dulu)
    await rfz.assert_movable(action="ubah data roll", roll=roll, to_bin_id=baru.get("bin_id") or "")
    if "grade" in baru:   # KODE Task 7 (P-13) — grade memindah varian: varian nonaktif / belum ada → 409 di sini
        await gvs.periksa(roll, baru["grade"])
    rak = await _periksa_rak(await _proyeksi_lot(roll, baru), baru["bin_id"], actor) if "bin_id" in baru else None
    owner = roll.get("owner_entity_id") or ""
    await periksa_periode_dokumen_409(owner, None, jenis="koreksi roll")
    adaptasi = await adaptasi_service.penyesuaian_tanpa_jurnal(owner)   # tak terbaca → 503 (bukan diam-diam berjurnal)
    cor_id = new_id("rcor")
    kunci = await _kunci(roll, exp, cor_id)
    if not kunci:
        terbaru = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})
        if terbaru and (terbaru.get(KUNCI) or {}).get("id") and _sama_expected(terbaru, exp):
            raise HTTPException(status_code=409, detail={
                "code": "ROLL_BUSY", "message": "Roll ini sedang diubah staf lain — tunggu sebentar, muat ulang, lalu "
                                                "periksa datanya.", "roll": bentuk(terbaru)})
        raise galat_berubah(terbaru)
    src = {"type": "roll_correction", "id": cor_id, "ref": cor_id, "adaptasi": adaptasi, "action": "roll_correction",
           "collection": KOLEKSI, "number": f"KOR-{roll.get('roll_no') or roll_id}-{kunci.get('correction_seq') or 1}",
           "label": f"Koreksi roll {roll.get('roll_no') or ''}".strip()}
    try:
        await db[KOLEKSI].insert_one({
            "id": cor_id, "number": src["number"], "status": "processing", "lanjut": True, "roll_id": roll_id,
            "roll_no": roll.get("roll_no") or "", "entity_id": owner, "warehouse_id": roll.get("warehouse_id") or "",
            "product_id": roll.get("product_id") or "", "changes": baru, "reason": reason, "source": source,
            "actor": {"id": actor.get("id") or "", "name": actor.get("name") or ""}, "adaptasi": adaptasi,
            "before": bentuk(roll), "created_at": now_iso(), "updated_at": now_iso()})
    except BaseException:
        await _lepas(roll_id, cor_id)
        raise
    applied: List[str] = []
    movement_ids: List[str] = []
    journal_id = None
    varian: Optional[Dict[str, Any]] = None
    galat: Optional[BaseException] = None
    cas = _cas(kunci, cor_id)
    try:
        cur = kunci
        if "lot" in baru:   # B-8 — lot DULU: mutasi qty di bawah ditulis di lot BARU
            movement_ids.append(await _ubah_lot(cur, baru["lot"], src, reason, actor, cas))
            applied.append("lot")
            cur = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}) or cur
            await hak_roll.sesudah_fakta([cur])
        if "qty" in baru:
            hasil = await adj.adjust_roll_qty(
                cur, baru["qty"], reason=reason, actor=actor, movement_type="roll_correction", source=src,
                post_gl=not adaptasi, expected_length=float(cur.get("length_remaining") or 0),
                # status roll dicek Langkah lewat `from_status`/status saat dibaca (transisi consumed menolak status
                # di `extra_filter`) — syarat CAS lain sama dengan langkah lain
                langkah=adj.Langkah(source=src, reason=reason, actor=actor, from_status=(kunci.get("status"),),
                                    set_extra={f"{KUNCI}.qty": True},   # G7-T — tanda panjang sudah berubah (+ harganya saat itu, `Langkah.cas`)
                                    harga_ke=f"{KUNCI}.harga",
                                    cas_extra={k: v for k, v in cas.items() if k != "status"}))
            applied.append("qty")
            movement_ids += [hasil["movement"]["id"]] if hasil.get("movement") else []
            journal_id = hasil.get("journal_id")
            cur = hasil["roll"]
        if "grade" in baru:
            try:   # CAS: kunci koreksi + grade yang dilihat — tidak menimpa regrade QC yang terjadi bersamaan
                varian = (await grade_service.set_roll_grade(
                    roll_id, baru["grade"], source="roll_correction", reason=reason, actor=actor,
                    extra={"correction_id": cor_id, "number": src["number"]},
                    cas={**cas, "grade": _cocok(roll.get("grade"))})).get("varian")
            except grade_service.GradeChanged as exc:
                raise adj.RollChanged(await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})) from exc
            except HTTPException as exc:   # grade & varian tersimpan, langkah lanjutannya tertunda → tercatat berlaku
                if isinstance(exc.detail, dict) and exc.detail.get("code") == "VARIAN_GRADE_TERTUNDA":
                    applied.append("grade")
                raise
            applied.append("grade")
        if "bin_id" in baru:
            cur = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})
            movement_ids += [m for m in [await _ubah_rak(cur, rak[0], rak[1], src, reason, actor)] if m]
            applied.append("bin_id")
        if "note" in baru:
            res = await db.inventory_rolls.update_one({"id": roll_id, **cas},
                                                      {"$set": {"note": baru["note"], "updated_at": now_iso()}})
            if res.modified_count != 1:
                raise adj.RollChanged(await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}))
            applied.append("note")
    except asyncio.CancelledError as exc:   # permintaan diputus di tengah: catat apa yang SUDAH berlaku, lalu teruskan
        galat = exc
    except Exception as exc:   # noqa: BLE001 — dicatat lalu diteruskan
        galat = exc
    finally:
        await _lepas(roll_id, cor_id)
    akhir = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}) or {}
    status = "applied" if galat is None else ("partial" if applied else "failed")
    pesan = ""
    if galat is not None:
        d = getattr(galat, "detail", None)
        pesan = (PESAN_BERUBAH if isinstance(galat, adj.RollChanged)
                 else PESAN_PUTUS if isinstance(galat, asyncio.CancelledError)
                 else d.get("message") if isinstance(d, dict) else str(d or galat))[:300]
    hist = await rps.roll_print_history(akhir)
    dok = await db[KOLEKSI].find_one_and_update(
        {"id": cor_id}, {"$set": {"status": status, "applied": applied, "movement_ids": movement_ids,
                                  "after": bentuk(akhir), "label_outdated": bool(hist.get("label_outdated")),
                                  **({"varian": varian} if varian else {}),
                                  **({"error": pesan} if pesan else {}), "updated_at": now_iso()}},
        projection={"_id": 0, "gl_status": 1}, return_document=True) or {}
    from dependencies import audit   # jejak SELALU ditulis, juga bila sebagian gagal
    await audit(actor.get("name") or "system", "roll_corrected", "inventory_roll", roll_id,
                {"number": src["number"], "roll_no": roll.get("roll_no"), "status": status, "applied": applied,
                 "source": source, "error": pesan,
                 "before": {k: bentuk(roll).get(k) for k in ("length_remaining", "lot", "grade", "bin_code", "note")},
                 "after": {k: bentuk(akhir).get(k) for k in ("length_remaining", "lot", "grade", "bin_code", "note")},
                 "adaptasi": adaptasi, "journal_id": journal_id, "movement_ids": movement_ids,
                 **({"varian": varian} if varian else {})}, reason=reason)
    if galat is not None:
        jejak = {"correction_id": cor_id, "number": src["number"], "status": status, "applied": applied,
                 "label_outdated": bool(hist.get("label_outdated"))}
        if isinstance(galat, asyncio.CancelledError):
            raise galat
        if isinstance(galat, adj.RollChanged):
            ex = galat_berubah(galat.roll)
            ex.detail.update(jejak)
            raise ex from galat
        if isinstance(galat, HTTPException):
            d = galat.detail if isinstance(galat.detail, dict) else {"code": f"HTTP_{galat.status_code}",
                                                                      "message": str(galat.detail)}
            raise HTTPException(status_code=galat.status_code, detail={**d, **jejak, "roll": bentuk(akhir)}) from galat
        # galat sistem (bukan HTTP): tetap dengan jejak koreksi supaya layar tahu apa yang sudah berlaku
        logger.exception("[koreksi roll] %s %s terhenti: %s", roll_id, src["number"], galat, exc_info=galat)
        raise HTTPException(status_code=500, detail={
            "code": "CORRECTION_FAILED", "message": f"Ubah data roll terhenti karena galat sistem: {pesan}"[:300],
            **jejak, "roll": bentuk(akhir)}) from galat
    return {"roll": safe_doc(bentuk(akhir)), "applied": applied, "label_outdated": bool(hist.get("label_outdated")),
            "label_outdated_fields": hist.get("label_outdated_fields") or [], "movement_ids": movement_ids,
            "id": cor_id, "number": src["number"], "journal_id": journal_id, "gl_status": dok.get("gl_status") or "",
            "adaptasi": adaptasi, "varian": varian, "message": (varian or {}).get("pesan") or ""}
