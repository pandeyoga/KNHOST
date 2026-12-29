"""FASE C — LOT KELAS SATU (`inventory_lots`) · SSOT identitas batch & genealogi.

Rujukan: `docs/KN_23_PLAN_FASE_C_LOT.md` · KN_18 §5.1 & PS-10 · KN_15 §5.

Keputusan pemilik yang dieksekusi di sini:
  * **D-10** — format nomor `LOT-YYMM-####`, granularitas **per batch penerimaan/proses**
    (satu lot boleh menaungi banyak roll).
  * **D-26** — nomor lot **per entitas** (`KSC/LOT-2607-0001`), konsisten dengan SO/PO;
    memakai `next_doc_number` (sequence atomik per entitas+bulan, deletion-safe).
  * **D-27** — penegakan lot **bisa dikonfigurasi**: default `warn` (TIDAK memblokir
    operasi gudang, sesuai keputusan pemilik) dan dapat dinaikkan ke `block` tanpa deploy.

Prinsip (jangan dilanggar):
  1. SSOT fisik tetap `inventory_rolls`. Lot = identitas batch yang menaungi roll.
     Agregat lot (roll_count/qty) SELALU dihitung ulang dari roll — tidak pernah `$inc`.
  2. Genealogi dua arah (`parent_lot_ids` ⇄ `child_lot_ids`) dan WAJIB bebas siklus.
  3. Semua jalur pembuatan roll memakai `resolve_or_create()` sehingga tidak ada lot liar
     dan string lot lama tetap tersimpan di `legacy_lot_codes` (jejak migrasi).
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

import domain_registry as dr
from core_utils import (DEFAULT_ENTITY_ID, new_id, next_doc_number, now_iso,
                        parse_decimal, safe_doc)
from db import db
from input_rules import reason_problem
from pagination import urut_pasti
from services import atomic_claim
from services import status_history as sh
from services.book_date import hari_ini
from services.roll_state import TIDAK_DIPESAN

COLL = "inventory_lots"
ROLLS = "inventory_rolls"
SETTINGS_SCOPE = "lot"

# `KSC/LOT-2607-0001` (per entitas · D-26) atau `LOT-2607-0001` (legacy/global)
LOT_NUMBER_RE = re.compile(r"^(?:[A-Z0-9]+/)?LOT-\d{4}-\d{4,}$")

DEFAULT_SETTINGS: Dict[str, Any] = {
    "enforcement_mode": "warn",        # warn | block (D-27)
    "require_supplier_lot": True,      # wajib diisi di form GR/QC
    "require_dye_lot": True,
    "auto_create_on_receiving": True,  # 1 batch penerimaan = 1 lot (per dye lot)
    "status_on_receipt": "karantina",
    "number_format": "LOT-YYMM-####",
    "alias_mode": "manual",            # LN-014/KLX-01 — LOT KN selalu diisi user (tanpa pola/reset otomatis)
    "alias_unique_scope": "entity_supplier",  # entity_supplier | entity
}
# LN-014 — field identitas yang perubahannya wajib beralasan & tercatat (nomor lot internal TIDAK bisa diubah).
IDENTITY_FIELDS = ("supplier_lot", "dye_lot", "supplier_id", "supplier_name", "internal_alias")

# Sumber pembentukan lot (dipakai `inventory_lots.source`) — label untuk UI.
SOURCE_LABELS: Dict[str, str] = {s["value"]: s["label"] for s in dr.LOT_SOURCES}


class LotError(Exception):
    """Pelanggaran aturan lot (dipetakan ke HTTP 400 di router)."""


# ═══════════════════════════════════════════════════════════════════════════
# 1. PENGATURAN (D-27 — configurable tanpa deploy)
# ═══════════════════════════════════════════════════════════════════════════
async def get_settings(entity_id: str = "") -> Dict[str, Any]:
    """Kebijakan efektif (GN-15: resolver tunggal `config_resolver.policy_settings`)."""
    from services.config_resolver import policy_settings
    return await policy_settings(SETTINGS_SCOPE, DEFAULT_SETTINGS, entity_id)


async def ensure_defaults(actor: str = "bootstrap", dry_run: bool = False) -> bool:
    """Buat dokumen pengaturan lot bila belum ada (idempoten). True bila dibuat."""
    if await db.system_settings.find_one({"scope": SETTINGS_SCOPE}, {"_id": 0, "id": 1}):
        return False
    if dry_run:
        return True
    await db.system_settings.insert_one({
        "id": new_id("set"), "scope": SETTINGS_SCOPE, **DEFAULT_SETTINGS,
        "created_at": now_iso(), "updated_at": now_iso(), "updated_by": actor})
    return True


def capture_warnings(supplier_lot: str, dye_lot: str,
                     settings: Dict[str, Any]) -> List[str]:
    """Peringatan kelengkapan traceability (D-27 mode `warn`)."""
    out: List[str] = []
    if settings.get("require_supplier_lot") and not (supplier_lot or "").strip():
        out.append("Nomor lot pemasok belum diisi, jadi asal barangnya tidak bisa ditelusuri.")
    if settings.get("require_dye_lot") and not (dye_lot or "").strip():
        out.append("Lot celup belum diisi, jadi warna yang sama tidak bisa dijamin saat dikirim.")
    return out


def lot_pemasok_per_celup(rolls: Iterable[Tuple[str, str]], diketik: str = "", tebakan: str = "") -> Dict[str, str]:
    """BM-1 — `{dye lot: lot pemasoknya}` dari pasangan (dye lot, lot pemasok) tiap roll. Satu penerimaan sering berisi beberapa lot, jadi nomornya dibaca dari
    rollnya sendiri. Yang rollnya tidak menulis lot memakai nomor yang DIKETIK orang untuk seluruh penerimaan; tanpa itu `tebakan` (lot di surat jalan atau
    di tugasnya), kecuali tebakannya ternyata milik lot lain di penerimaan yang sama: dibiarkan kosong daripada salah."""
    out: Dict[str, str] = {}
    for celup, pemasok in rolls:
        out[celup] = out.get(celup) or (pemasok or "").strip()
    diketik, tebakan = (diketik or "").strip(), (tebakan or "").strip()
    return {k: v or diketik or ("" if tebakan in out.values() else tebakan) for k, v in out.items()}


def sebut_roll(rolls: Iterable[Dict[str, Any]], maks: int = 5) -> str:
    """"Roll nomor 2 (RL-00018, 40 yard)" untuk kalimat penolakan; nomornya = urutan di surat jalan bila ada."""
    def satu(r: Dict[str, Any]) -> str:
        isi = ", ".join(filter(None, [r.get("roll_no") or "", f"{float(r.get('length_initial') or 0):g} {r.get('unit') or ''}".strip()]))
        return f"Roll nomor {r['grn_expected_seq']} ({isi})" if r.get("grn_expected_seq") else f"Roll {isi}"
    semua = [satu(r) for r in rolls]
    return ", ".join(semua[:maks]) + (f", dan {len(semua) - maks} roll lagi" if len(semua) > maks else "")


async def guard_capture(supplier_lot: str, dye_lot: str,
                        settings: Optional[Dict[str, Any]] = None) -> List[str]:
    """Kembalikan peringatan; MENOLAK hanya bila mode penegakan = `block`. Pemanggil menambahkan roll mana dan harus menekan apa."""
    st = settings or await get_settings()
    warns = capture_warnings(supplier_lot, dye_lot, st)
    if warns and st.get("enforcement_mode") == "block":
        raise LotError(" ".join(warns) + " PT ini mewajibkannya.")
    return warns


# ═══════════════════════════════════════════════════════════════════════════
# 2. PENOMORAN (D-10 + D-26)
# ═══════════════════════════════════════════════════════════════════════════
async def next_lot_number(entity_id: str = "") -> str:
    """`{KODE}/LOT-YYMM-####` — sequence atomik per (entitas, bulan)."""
    ym = hari_ini().strftime("%y%m")   # bulan berjalan di WIB
    return await next_doc_number(COLL, "lot_number", f"LOT-{ym}-", width=4,
                                entity_id=entity_id or DEFAULT_ENTITY_ID)


def is_valid_lot_number(value: Any) -> bool:
    return bool(LOT_NUMBER_RE.match(str(value or "").strip()))


# ═══════════════════════════════════════════════════════════════════════════
# 3. PEMBUATAN & PENCARIAN LOT
# ═══════════════════════════════════════════════════════════════════════════
async def _product(product_id: str) -> Dict[str, Any]:
    prod = await db.products.find_one({"id": product_id}, {"_id": 0})
    if not prod:
        raise LotError(f"Produk '{product_id}' tidak ditemukan — lot wajib menunjuk produk master.")
    return prod


async def get_lot(lot_id: str) -> Dict[str, Any]:
    lot = await db[COLL].find_one({"id": lot_id}, {"_id": 0})
    if not lot:
        lot = await db[COLL].find_one({"lot_number": lot_id}, {"_id": 0})
    if not lot:
        raise LotError(f"Lot '{lot_id}' tidak ditemukan.")
    return safe_doc(lot)


async def find_by_number(lot_number: str) -> Optional[Dict[str, Any]]:
    if not (lot_number or "").strip():
        return None
    return await db[COLL].find_one({"lot_number": lot_number.strip()}, {"_id": 0})


async def create_lot(*, product_id: str, owner_entity_id: str = "", warehouse_id: str = "",
                     source: str = "manual", source_ref: Optional[Dict[str, Any]] = None,
                     supplier_lot: str = "", dye_lot: str = "", shade_ref: str = "",
                     supplier_id: str = "", supplier_name: str = "",
                     process: Optional[Dict[str, Any]] = None,
                     parent_lot_ids: Optional[List[str]] = None,
                     status: str = "", note: str = "", legacy_code: str = "",
                     lot_number: str = "", actor: str = "System", lot_id: str = "") -> Dict[str, Any]:
    """Buat 1 dokumen lot + tautkan genealogi (bebas siklus). `lot_id` (PP-06) = id tetap: diulang sesudah server mati meneruskan lot yang sama."""
    if lot_id and await db[COLL].find_one({"id": lot_id}, {"_id": 1}):
        for pid in parent_lot_ids or []:
            await link_parent(lot_id, pid)
        return await get_lot(lot_id)
    prod = await _product(product_id)
    owner = owner_entity_id or DEFAULT_ENTITY_ID
    src = (source or "manual").strip()
    if not dr.is_valid("lot_source", src):
        raise LotError(f"Sumber lot '{src}' tidak dikenal. Pilihan: "
                       f"{', '.join(dr.values_of('lot_source'))}")
    st = (status or "released").strip()
    if not dr.is_valid("lot_status", st):
        raise LotError(f"Status lot '{st}' tidak dikenal. Pilihan: "
                       f"{', '.join(dr.values_of('lot_status'))}")
    number = (lot_number or "").strip() or await next_lot_number(owner)
    if await find_by_number(number):
        raise LotError(f"Nomor lot '{number}' sudah dipakai.")
    snap = dr.roll_domain_snapshot(prod)
    doc: Dict[str, Any] = {
        "id": lot_id or new_id("lot"),
        "lot_number": number,
        "entity_id": owner,               # dipakai sequence nomor (scope_field)
        "owner_entity_id": owner,         # kepemilikan (selaras roll · KN_15)
        "product_id": product_id,
        "sku": prod.get("sku", ""),
        "product_name": prod.get("name", ""),
        "warehouse_id": warehouse_id or "",
        "unit": prod.get("base_unit", "meter"),
        "stage": snap["stage"],
        "fabric_type": snap["fabric_type"],
        "source": src,
        "source_ref": source_ref or {"type": "", "id": "", "number": ""},
        "supplier_lot": (supplier_lot or "").strip(),
        "dye_lot": (dye_lot or "").strip(),
        "shade_ref": (shade_ref or "").strip(),
        "supplier_id": supplier_id or "",
        "supplier_name": supplier_name or "",
        "process": process or {"process_type": "", "partner_id": "", "partner_name": ""},
        "parent_lot_ids": [],
        "child_lot_ids": [],
        "lot_status": st,
        "status_history": [sh.entry(st, user=actor, reason="Lot dibentuk")],
        "roll_count": 0, "active_roll_count": 0,
        "qty_initial": 0.0, "qty_remaining": 0.0, "qty_available": 0.0,
        "status_breakdown": {},
        "legacy_lot_codes": [legacy_code.strip()] if (legacy_code or "").strip() else [],
        "note": note or "",
        "created_at": now_iso(), "updated_at": now_iso(),
        "created_by": actor, "created_by_name": actor,
    }
    await db[COLL].insert_one(dict(doc))
    for pid in parent_lot_ids or []:
        await link_parent(doc["id"], pid)
    return await get_lot(doc["id"])


async def cari_lot(*, product_id: str, owner_entity_id: str = "", lot_code: str = "") -> Optional[Dict[str, Any]]:
    """Langkah 1–2 `resolve_or_create` TANPA membuat (sumber bukan penerimaan): lot ber-nomor `lot_code` milik
    produk+owner, atau lot dengan kode lama `legacy_lot_codes` yang sama. None = `resolve_or_create` akan membuat lot
    baru. Dipakai PERIKSA sebelum tulis (ADAPTASI P4: aturan bin `single_lot` saat Ubah data lot + rak)."""
    owner = owner_entity_id or DEFAULT_ENTITY_ID
    code = (lot_code or "").strip()
    if not code:
        return None
    exist = await find_by_number(code)
    if exist and exist.get("product_id") == product_id and exist.get("owner_entity_id") == owner:
        return safe_doc(exist)
    legacy = await db[COLL].find_one({"legacy_lot_codes": code, "product_id": product_id, "owner_entity_id": owner},
                                     {"_id": 0})
    return safe_doc(legacy) if legacy else None


async def resolve_or_create(*, product_id: str, owner_entity_id: str = "",
                            warehouse_id: str = "", lot_code: str = "",
                            source: str = "manual",
                            source_ref: Optional[Dict[str, Any]] = None,
                            supplier_lot: str = "", dye_lot: str = "",
                            supplier_id: str = "", supplier_name: str = "",
                            status: str = "", actor: str = "System",
                            process: Optional[Dict[str, Any]] = None,
                            parent_lot_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """IDEMPOTEN — kembalikan lot untuk sebuah roll/batch.

    Urutan resolusi:
      1. `lot_code` == nomor lot yang ada & produk+owner cocok → pakai lot itu.
      2. `lot_code` string lama (mis. `LOT-PO-00007`) → lot dengan `legacy_lot_codes`
         yang sama untuk (produk, owner) → pakai; belum ada → buat lot baru dan
         simpan string lama sebagai jejak.
      3. `lot_code` kosong → lot baru (nomor per entitas).
    """
    owner = owner_entity_id or DEFAULT_ENTITY_ID
    code = (lot_code or "").strip()
    # KLX-01 — penerimaan: LOT KN baru per SJ/penerimaan; lot dari penerimaan lain TIDAK dipakai ulang
    # walau nomor/LOT pabriknya sama.
    def _other_receipt(doc: Dict[str, Any]) -> bool:
        return source == "receiving" and bool(source_ref and source_ref.get("id")) and \
            (doc.get("source_ref") or {}).get("id") != source_ref["id"]
    if code:
        exist = await find_by_number(code)
        if exist and exist.get("product_id") == product_id and \
                exist.get("owner_entity_id") == owner and not _other_receipt(exist):
            return safe_doc(exist)
        legacy = await db[COLL].find_one(
            {"legacy_lot_codes": code, "product_id": product_id,
             "owner_entity_id": owner}, {"_id": 0})
        if legacy and not _other_receipt(legacy):
            return safe_doc(legacy)
        if exist or legacy:
            code = ""
    if source_ref and source_ref.get("id"):
        # 1 batch dokumen + 1 dye lot = 1 lot (granularitas D-10)
        q = {"source_ref.id": source_ref["id"], "product_id": product_id,
             "owner_entity_id": owner, "dye_lot": (dye_lot or "").strip()}
        same = await db[COLL].find_one(q, {"_id": 0})
        if same:
            if code and code not in (same.get("legacy_lot_codes") or []):
                await db[COLL].update_one({"id": same["id"]},
                                          {"$addToSet": {"legacy_lot_codes": code}})
                return await get_lot(same["id"])
            return safe_doc(same)
    return await create_lot(
        product_id=product_id, owner_entity_id=owner, warehouse_id=warehouse_id,
        source=source, source_ref=source_ref, supplier_lot=supplier_lot,
        dye_lot=dye_lot, supplier_id=supplier_id, supplier_name=supplier_name,
        status=status, legacy_code=code if not is_valid_lot_number(code) else "",
        actor=actor, process=process, parent_lot_ids=parent_lot_ids)


# ═══════════════════════════════════════════════════════════════════════════
# 4. AGREGAT (selalu turunan dari roll — tidak pernah $inc)
# ═══════════════════════════════════════════════════════════════════════════
DEAD_STATUSES = {"sold", "scrapped"}


async def recompute(lot_id: str) -> Dict[str, Any]:
    lot = await db[COLL].find_one({"id": lot_id}, {"_id": 0})
    if not lot:
        raise LotError(f"Lot '{lot_id}' tidak ditemukan.")
    rolls = await db[ROLLS].find({"lot_id": lot_id},
                                {"_id": 0, "id": 1, "status": 1, "length_initial": 1,
                                 "length_remaining": 1}).to_list(20000)
    breakdown: Dict[str, float] = {}
    qty_init = qty_rem = qty_avail = 0.0
    active = 0
    for r in rolls:
        st = r.get("status") or "unknown"
        rem = float(r.get("length_remaining") or 0)
        qty_init += float(r.get("length_initial") or 0)
        qty_rem += rem
        breakdown[st] = round(breakdown.get(st, 0.0) + rem, 3)
        if st == "available":
            qty_avail += rem
        if st not in DEAD_STATUSES:
            active += 1
    patch = {"roll_count": len(rolls), "active_roll_count": active,
             "qty_initial": round(qty_init, 3), "qty_remaining": round(qty_rem, 3),
             "qty_available": round(qty_avail, 3), "status_breakdown": breakdown,
             "updated_at": now_iso()}
    await db[COLL].update_one({"id": lot_id}, {"$set": patch})
    # Ledger append-only: lengkapi `lot_id` pada movement roll lot ini yang belum
    # berjejak (mis. dibuat jalur lama) — hanya MENAMBAH field jejak, angka tak diubah.
    roll_ids = [r["id"] for r in rolls]
    if roll_ids:
        await db.inventory_movements.update_many(
            {"roll_id": {"$in": roll_ids},
             "$or": [{"lot_id": {"$exists": False}}, {"lot_id": None}, {"lot_id": ""}]},
            {"$set": {"lot_id": lot_id}})
    return await get_lot(lot_id)


async def lot_tidak_cocok(hanya: Optional[List[str]] = None) -> List[str]:
    """Id lot yang angka tersimpannya berbeda dari jumlah roll-nya (rumus yang sama dengan `recompute`). `hanya` = di antara lot ini saja."""
    pilih = {"$in": hanya} if hanya is not None else None
    hitung: Dict[str, Dict[str, Any]] = {}
    async for g in db[ROLLS].aggregate([
            {"$match": {"lot_id": pilih or {"$gt": ""}}},
            {"$group": {"_id": {"lot": "$lot_id", "status": {"$ifNull": ["$status", ""]}}, "n": {"$sum": 1},
                        "awal": {"$sum": {"$ifNull": ["$length_initial", 0]}},
                        "sisa": {"$sum": {"$ifNull": ["$length_remaining", 0]}}}}], allowDiskUse=True):
        st = g["_id"]["status"] or "unknown"
        h = hitung.setdefault(g["_id"]["lot"], {"n": 0, "aktif": 0, "awal": 0.0, "sisa": 0.0, "bebas": 0.0, "per": {}})
        h["n"] += g["n"]
        h["aktif"] += 0 if st in DEAD_STATUSES else g["n"]
        h["awal"] += float(g["awal"] or 0)
        h["sisa"] += float(g["sisa"] or 0)
        h["bebas"] += float(g["sisa"] or 0) if st == "available" else 0.0
        h["per"][st] = h["per"].get(st, 0.0) + float(g["sisa"] or 0)
    kosong = {"n": 0, "aktif": 0, "awal": 0.0, "sisa": 0.0, "bebas": 0.0, "per": {}}
    beda = lambda a, b: abs(float(a or 0) - float(b or 0)) > 0.01  # noqa: E731
    out: List[str] = []
    async for l in db[COLL].find({"id": pilih} if pilih else {}, {"_id": 0, "id": 1, "roll_count": 1, "active_roll_count": 1, "qty_initial": 1,
                                      "qty_remaining": 1, "qty_available": 1, "status_breakdown": 1}):
        h, per = hitung.get(l["id"], kosong), l.get("status_breakdown") or {}
        if (l.get("roll_count") != h["n"] or l.get("active_roll_count") != h["aktif"] or beda(l.get("qty_initial"), h["awal"])
                or beda(l.get("qty_remaining"), h["sisa"]) or beda(l.get("qty_available"), h["bebas"])
                or set(per) != set(h["per"]) or any(beda(per[k], v) for k, v in h["per"].items())):
            out.append(l["id"])
    return out


async def recompute_many(lot_ids: List[str]) -> int:
    done = 0
    for lid in {l for l in lot_ids if l}:
        try:
            await recompute(lid)
            done += 1
        except LotError:
            continue
    return done


async def attach_rolls(lot_id: str, roll_ids: List[str], *,
                       set_lot_string: bool = True,
                       actor: str = "System") -> Dict[str, Any]:
    """Tautkan roll ke lot (memindahkan dari lot lama bila ada) + hitung agregat."""
    lot = await get_lot(lot_id)
    rolls = await db[ROLLS].find({"id": {"$in": list(roll_ids)}}, {"_id": 0}).to_list(20000)
    if len(rolls) != len(set(roll_ids)):
        missing = set(roll_ids) - {r["id"] for r in rolls}
        raise LotError(f"Roll tidak ditemukan: {', '.join(sorted(missing))}")
    bad = [r["id"] for r in rolls
           if r.get("product_id") != lot["product_id"]
           or (r.get("owner_entity_id") or DEFAULT_ENTITY_ID) != lot["owner_entity_id"]]
    if bad:
        raise LotError("Lot tidak boleh lintas produk/pemilik. Roll bermasalah: "
                       f"{', '.join(bad[:5])}")
    previous = {r.get("lot_id") for r in rolls if r.get("lot_id")}
    patch: Dict[str, Any] = {"lot_id": lot["id"], "updated_at": now_iso()}
    if set_lot_string:
        patch["lot"] = lot["lot_number"]
        if lot.get("dye_lot"):
            patch["dye_lot"] = lot["dye_lot"]
    await db[ROLLS].update_many({"id": {"$in": [r["id"] for r in rolls]}}, {"$set": patch})
    await db.inventory_movements.update_many(
        {"roll_id": {"$in": [r["id"] for r in rolls]}, "lot_id": {"$in": [None, ""]}},
        {"$set": {"lot_id": lot["id"]}})
    await recompute_many([lot["id"], *previous])
    return await get_lot(lot["id"])


# ═══════════════════════════════════════════════════════════════════════════
# 5. GENEALOGI (parent ⇄ child, bebas siklus)
# ═══════════════════════════════════════════════════════════════════════════
async def _ids_upstream(lot_id: str, limit: int = 200) -> set:
    seen, queue = set(), [lot_id]
    while queue and len(seen) < limit:
        cur = queue.pop()
        if cur in seen:
            continue
        seen.add(cur)
        doc = await db[COLL].find_one({"id": cur}, {"_id": 0, "parent_lot_ids": 1}) or {}
        queue.extend(doc.get("parent_lot_ids") or [])
    return seen


async def _ids_downstream(lot_id: str, limit: int = 200) -> set:
    seen, queue = set(), [lot_id]
    while queue and len(seen) < limit:
        cur = queue.pop()
        if cur in seen:
            continue
        seen.add(cur)
        doc = await db[COLL].find_one({"id": cur}, {"_id": 0, "child_lot_ids": 1}) or {}
        queue.extend(doc.get("child_lot_ids") or [])
    return seen


async def link_parent(child_id: str, parent_id: str) -> None:
    """Tautkan parent→child dua arah; menolak siklus & tautan ke diri sendiri."""
    if child_id == parent_id:
        raise LotError("Lot tidak boleh menjadi induk dirinya sendiri.")
    child = await get_lot(child_id)
    parent = await get_lot(parent_id)
    if parent["id"] in await _ids_downstream(child["id"]):
        raise LotError(f"Menolak siklus genealogi: lot {parent['lot_number']} sudah berada "
                       f"di bawah {child['lot_number']}.")
    await db[COLL].update_one({"id": child["id"]},
                             {"$addToSet": {"parent_lot_ids": parent["id"]},
                              "$set": {"updated_at": now_iso()}})
    await db[COLL].update_one({"id": parent["id"]},
                             {"$addToSet": {"child_lot_ids": child["id"]},
                              "$set": {"updated_at": now_iso()}})


# ═══════════════════════════════════════════════════════════════════════════
# 6. AKSI GENEALOGI: SPLIT · MERGE
# ═══════════════════════════════════════════════════════════════════════════
#: Roll yang sudah keluar tetap di lotnya semula: riwayat pengirimannya tidak ikut berganti lot.
TIDAK_IKUT = ("delivered", "consumed", "returned_supplier", "in_transit_sales")


async def _boleh_dipindah(roll_ids: List[str], reason: str) -> List[Dict[str, Any]]:
    """Syarat pindah lot. Diperiksa juga sebelum lot barunya lahir, supaya tidak ada lot kosong yang tertinggal. → rollnya"""
    from services import pemegang_roll, registration_freeze as rfz
    if masalah := reason_problem(reason):
        raise LotError(masalah)
    ids = list(dict.fromkeys(roll_ids))
    rolls = await db[ROLLS].find({"id": {"$in": ids}}, {"_id": 0}).to_list(None)
    if len(rolls) != len(ids):
        raise LotError(f"Roll tidak ditemukan: {', '.join(sorted(set(ids) - {r['id'] for r in rolls}))}")
    if keluar := [r.get("roll_no") or r["id"] for r in rolls if r.get("status") in TIDAK_IKUT]:
        raise LotError(f"Roll {', '.join(keluar[:5])} sudah keluar dari gudang, jadi lotnya tidak diubah lagi.")
    if sebab := await pemegang_roll.alasan(rolls, abaikan=("tahanan", "qc_datang", "sisihan")):
        raise LotError(sebab)
    await rfz.assert_rolls_movable(rolls, "memindahkan roll ke lot lain")
    return rolls


async def pindahkan_rolls(lot_id: str, roll_ids: List[str], *, reason: str, actor: str = "System", set_lot_string: bool = True) -> Dict[str, Any]:
    """PP-06 — roll dipindah ke lot lain dari layar Lot, dengan syarat yang sama dengan Ubah data roll: alasan wajib, roll yang dipegang
    dokumen lain ditolak, gudang yang sedang didaftarkan beku, perubahan orang lain tidak tertimpa, dan pindahnya tercatat di mutasi."""
    rolls = await _boleh_dipindah(roll_ids, reason)
    return await _pindah(lot_id, rolls, reason=reason, actor=actor, set_lot_string=set_lot_string)


async def _pindah(kunci_di: str, rolls: List[Dict[str, Any]], *, reason: str, actor: str, set_lot_string: bool = True,
                  lahir: Optional[Dict[str, Any]] = None, digabung: Iterable[str] = ()) -> Dict[str, Any]:
    """Semua pindah lot lewat sini, di bawah kunci satu lot (`kunci_di`) yang menyimpan niatnya: server yang mati di tengah diteruskan. `lahir` = isian lot
    baru yang menampungnya; kosong = lot yang dikunci itu sendiri. `digabung` = lot asal yang isinya habis. → lot penampungnya"""
    from services import niat as _niat
    lot = await get_lot(kunci_di)
    if bad := [r.get("roll_no") or r["id"] for r in rolls
               if r.get("product_id") != lot["product_id"] or (r.get("owner_entity_id") or DEFAULT_ENTITY_ID) != lot["owner_entity_id"]]:
        raise LotError(f"Lot tidak boleh lintas produk/pemilik. Roll bermasalah: {', '.join(bad[:5])}")
    asal = [{k: r.get(k) for k in ("id", "roll_no", "status", "lot", "lot_id", "dye_lot", "length_remaining", "unit", "product_id", "warehouse_id", "owner_entity_id")} for r in rolls]
    kunci = await atomic_claim.claim(COLL, kunci_di, "lot_pindah_roll", actor=actor, niat={
        "id": new_id("plt"), "asal": asal, "reason": reason, "actor": actor, "set_lot_string": set_lot_string, "lahir": lahir, "digabung": list(digabung)})
    hasil = await _niat.jalankan(COLL, kunci, _tuntaskan_pindah)
    if hasil["berubah"]:
        raise LotError(f"Roll {', '.join(hasil['berubah'][:5])} baru saja diubah orang lain dan tidak ikut pindah. Muat ulang, lalu ulangi untuk roll itu.")
    return await get_lot(hasil["lot_id"])


async def lanjutkan_pindah(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Any:
    from services import niat as _niat
    return await _niat.teruskan(COLL, doc, "lot_pindah_roll", _tuntaskan_pindah)


async def _tuntaskan_pindah(doc: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    """Aman diulang: lotnya ber-id tetap, rollnya ditulis bersyarat, mutasinya ber-id tetap."""
    from services import hak_roll
    from services.movement_service import record_movement
    lot = await create_lot(**n["lahir"]) if n.get("lahir") else await get_lot(doc["id"])
    patch: Dict[str, Any] = {"lot_id": lot["id"], **({"lot": lot["lot_number"], **({"dye_lot": lot["dye_lot"]} if lot.get("dye_lot") else {})} if n["set_lot_string"] else {})}
    berubah: List[str] = []
    for r in n["asal"]:
        if r["lot_id"] == lot["id"]:
            continue
        if not (await db[ROLLS].update_one({"id": r["id"], "status": r["status"], "lot_id": r["lot_id"], "length_remaining": r["length_remaining"], **TIDAK_DIPESAN},
                                           {"$set": {**patch, "pindah_lot": n["id"], "updated_at": now_iso()}})).matched_count \
                and not await db[ROLLS].find_one({"id": r["id"], "pindah_lot": n["id"]}, {"_id": 1}):
            berubah.append(r["roll_no"] or r["id"])
            continue
        kode = patch.get("lot") or r["lot"] or ""
        await record_movement(
            movement_type="roll_correction", quantity=0.0, unit=r["unit"] or "", product_id=r["product_id"], warehouse_id=r["warehouse_id"] or "",
            owner_entity_id=r["owner_entity_id"] or "", roll_id=r["id"], lot=kode, lot_id=lot["id"], source_document=lot["lot_number"], source_doc_type="lot",
            source_doc_id=lot["id"], from_lot=r["lot"] or "", to_lot=lot["lot_number"], reason=n["reason"], actor={"name": n["actor"]}, qty_rolls=0,
            movement_id=f"mov_{n['id']}_{r['id']}",
            extra={"lot_move_qty": round(float(r["length_remaining"] or 0), 4), "from_lot_code": r["lot"] or "", "to_lot_code": kode, "from_lot_id": r["lot_id"] or "",
                   "to_lot_id": lot["id"]})
    if n["digabung"]:
        await db[COLL].update_many({"id": {"$in": n["digabung"]}}, {"$set": {"merged_into": lot["id"], "updated_at": now_iso()}})
    await recompute_many([lot["id"], *(r["lot_id"] for r in n["asal"] if r["lot_id"])])
    await hak_roll.sesudah_fakta(n["asal"])   # G5-B — lot menentukan roll mana yang cocok bagi toko "satu lot"
    return {"lot_id": lot["id"], "berubah": berubah}


async def split_lot(lot_id: str, *, roll_ids: List[str], reason: str = "",
                    dye_lot: str = "", warehouse_id: str = "",
                    actor: str = "System") -> Dict[str, Any]:
    """Pecah sebagian roll dari sebuah lot menjadi lot anak (split)."""
    lot = await get_lot(lot_id)
    all_rolls = await db[ROLLS].find({"lot_id": lot["id"]}, {"_id": 0, "id": 1}).to_list(20000)
    all_ids = {r["id"] for r in all_rolls}
    picked = [r for r in dict.fromkeys(roll_ids or []) if r]
    if not picked:
        raise LotError("Pilih minimal 1 roll untuk dipecah.")
    outside = [r for r in picked if r not in all_ids]
    if outside:
        raise LotError(f"Roll bukan milik lot ini: {', '.join(outside[:5])}")
    if len(picked) >= len(all_ids):
        raise LotError("Split harus menyisakan minimal 1 roll di lot asal — untuk memindah "
                       "seluruh roll gunakan Gabungkan.")
    child = await _pindah(lot["id"], await _boleh_dipindah(picked, reason), reason=reason, actor=actor, lahir=dict(
        lot_id=new_id("lot"), product_id=lot["product_id"], owner_entity_id=lot["owner_entity_id"],
        warehouse_id=warehouse_id or lot.get("warehouse_id", ""), source="split",
        source_ref={"type": "lot", "id": lot["id"], "number": lot["lot_number"]},
        supplier_lot=lot.get("supplier_lot", ""),
        dye_lot=(dye_lot or lot.get("dye_lot", "")), shade_ref=lot.get("shade_ref", ""),
        supplier_id=lot.get("supplier_id", ""), supplier_name=lot.get("supplier_name", ""),
        status=lot.get("lot_status", "released"), note=reason, parent_lot_ids=[lot["id"]], actor=actor))
    return {"parent": await get_lot(lot["id"]), "child": child, "moved_rolls": len(picked)}


async def merge_lots(lot_ids: List[str], *, reason: str = "", dye_lot: str = "",
                     warehouse_id: str = "", actor: str = "System") -> Dict[str, Any]:
    """Gabung ≥2 lot (produk & pemilik sama) menjadi satu lot baru (merge)."""
    uniq = [l for l in dict.fromkeys(lot_ids or []) if l]
    if len(uniq) < 2:
        raise LotError("Merge memerlukan minimal 2 lot.")
    lots = [await get_lot(l) for l in uniq]
    if len({l["product_id"] for l in lots}) > 1:
        raise LotError("Merge hanya boleh untuk lot dengan produk yang sama.")
    if len({l["owner_entity_id"] for l in lots}) > 1:
        raise LotError("Merge hanya boleh untuk lot dengan pemilik (entitas) yang sama.")
    base = lots[0]
    isi = [r["id"] async for r in db[ROLLS].find({"lot_id": {"$in": uniq}, "status": {"$nin": list(TIDAK_IKUT)}}, {"_id": 0, "id": 1})]
    merged = await _pindah(base["id"], await _boleh_dipindah(isi, reason), reason=reason, actor=actor, digabung=uniq, lahir=dict(
        lot_id=new_id("lot"), product_id=base["product_id"], owner_entity_id=base["owner_entity_id"],
        warehouse_id=warehouse_id or base.get("warehouse_id", ""), source="merge",
        source_ref={"type": "lot", "id": base["id"], "number": ", ".join(l["lot_number"] for l in lots)},
        supplier_lot=next((l.get("supplier_lot") for l in lots if l.get("supplier_lot")), ""),
        dye_lot=dye_lot or next((l.get("dye_lot") for l in lots if l.get("dye_lot")), ""),
        supplier_id=base.get("supplier_id", ""), supplier_name=base.get("supplier_name", ""),
        status="hold_shade" if len({l.get("dye_lot", "") for l in lots}) > 1 else base.get("lot_status", "released"),
        note=reason, parent_lot_ids=[l["id"] for l in lots], actor=actor))
    return {"lot": merged, "sources": [l["lot_number"] for l in lots], "moved_rolls": len(isi)}


async def set_status(lot_id: str, status: str, reason: str = "",
                     actor: str = "System", *, ulang: int = 0, dari: str = "") -> Dict[str, Any]:
    """Putusan status lot: dari status yang tadi dibaca (`dari` = yang terlihat di layar), yang kalah mendapat 409.
    `ulang` = dibaca dan dicoba lagi sekian kali, untuk langkah akhir proses yang sudah berjalan (rework: roll-nya sudah pindah, jadi
    statusnya harus tercatat)."""
    lot = await get_lot(lot_id)
    st = (status or "").strip()
    if not dr.is_valid("lot_status", st):
        raise LotError(f"Status lot '{st}' tidak dikenal. Pilihan: "
                       f"{', '.join(dr.values_of('lot_status'))}")
    if dari and dari != lot.get("lot_status"):
        await atomic_claim.tolak_kalah(COLL, lot["id"], field="lot_status")
    entry = sh.entry(st, user=actor, status_before=lot.get("lot_status", ""),
                     reason=reason or "")
    res = await db[COLL].update_one({"id": lot["id"], "lot_status": lot.get("lot_status")},
                                    {"$set": {"lot_status": st, "updated_at": now_iso()},
                                     "$push": {"status_history": entry}})
    if not res.matched_count:
        if ulang > 0:
            return await set_status(lot_id, st, reason, actor, ulang=ulang - 1)
        await atomic_claim.tolak_kalah(COLL, lot["id"], field="lot_status")
    return await get_lot(lot["id"])


async def patch_lot(lot_id: str, payload: Dict[str, Any],
                    actor: str = "System") -> Dict[str, Any]:
    """Ubah METADATA lot. Nomor lot internal (identitas kanonik) tidak pernah diubah;
    perubahan identitas supplier/alias pada lot yang sudah menaungi roll wajib beralasan
    dan tercatat di `identity_history` (LN-014)."""
    lot = await get_lot(lot_id)
    payload = dict(payload or {})
    reason = (payload.pop("reason", "") or "").strip()
    allowed = ("supplier_lot", "dye_lot", "shade_ref", "note", "warehouse_id",
               "supplier_id", "supplier_name", "internal_alias")
    patch = {k: (str(v).strip() if isinstance(v, str) else v)
             for k, v in payload.items() if k in allowed and v is not None}
    patch = {k: v for k, v in patch.items() if v != (lot.get(k) or "")}
    if not patch:
        return lot   # dipanggil juga oleh inspeksi/penerimaan dengan nilai sama → no-op
    changes = [{"field": k, "before": lot.get(k) or "", "after": v} for k, v in patch.items() if k in IDENTITY_FIELDS]
    if "internal_alias" in patch:
        await _check_alias(lot, patch["internal_alias"])
    if changes and int(lot.get("roll_count") or 0) > 0 and len(reason) < 5:
        raise LotError("Lot ini sudah menaungi roll — perubahan identitas supplier/alias wajib diberi alasan (min. 5 huruf).")
    patch["updated_at"] = now_iso()
    patch["updated_by"] = actor
    upd: Dict[str, Any] = {"$set": patch}
    if changes:
        upd["$push"] = {"identity_history": {"$each": [{**c, "reason": reason, "by": actor, "at": now_iso()}
                                                       for c in changes]}}
    await db[COLL].update_one({"id": lot["id"]}, upd)
    roll_set = {k: patch[k] for k in ("dye_lot", "supplier_lot") if patch.get(k)}
    if roll_set:
        await db[ROLLS].update_many({"lot_id": lot["id"]}, {"$set": {**roll_set, "updated_at": now_iso()}})
        if patch.get("dye_lot") and lot.get("product_id"):   # G5-B — lot menentukan roll mana yang cocok bagi toko "satu lot"
            from services import hak_roll
            await hak_roll.sesudah_fakta({"product_id": lot["product_id"], "owner_entity_id": pt} for pt in await db[ROLLS].distinct(
                "owner_entity_id", {"lot_id": lot["id"], "status": "available"}))
    return await get_lot(lot["id"])


async def _check_alias(lot: Dict[str, Any], alias: str) -> None:
    """KLX-01 (owner 2026-10-19) — LOT KN = input bebas user; pola penamaan & reset tidak diatur sistem."""
    return None


# ═══════════════════════════════════════════════════════════════════════════
# 7. DAFTAR & STATISTIK
# ═══════════════════════════════════════════════════════════════════════════
async def list_lots(query: Dict[str, Any], *, q: str = "", limit: int = 200,
                    skip: int = 0, sort: str = "-created_at") -> List[Dict[str, Any]]:
    flt = dict(query or {})
    if q:
        from services.cari_dokumen import saring_cari
        flt = await saring_cari(COLL, flt, q, ("lot_number", "supplier_lot", "dye_lot", "sku", "product_name", "legacy_lot_codes",
                                               "note", "internal_alias"))
    field = sort.lstrip("-") or "created_at"
    direction = -1 if sort.startswith("-") else 1
    rows = await db[COLL].find(flt, {"_id": 0}).sort(urut_pasti(field, direction)).skip(
        max(0, int(skip))).to_list(max(1, min(int(limit), 1000)))
    return [safe_doc(r) for r in rows]


async def count_lots(query: Dict[str, Any]) -> int:
    return await db[COLL].count_documents(dict(query or {}))


async def stats(query: Dict[str, Any]) -> Dict[str, Any]:
    """Ringkasan untuk kartu KPI + hitungan roll tanpa lot (bukti keputusan 2 = warn)."""
    lots = await db[COLL].find(dict(query or {}),
                              {"_id": 0, "lot_status": 1, "source": 1, "qty_remaining": 1,
                               "roll_count": 1, "supplier_lot": 1, "dye_lot": 1, "unit": 1}).to_list(20000)
    by_status: Dict[str, int] = {}
    by_source: Dict[str, int] = {}
    qty = rolls = incomplete = 0.0
    by_unit: Dict[str, float] = {}   # audit UI tahap 2 (G3-33) — yard & kg tidak dijumlah jadi satu angka
    for l in lots:
        u = l.get("unit") or "meter"
        by_unit[u] = by_unit.get(u, 0.0) + float(l.get("qty_remaining") or 0)
        by_status[l.get("lot_status", "?")] = by_status.get(l.get("lot_status", "?"), 0) + 1
        by_source[l.get("source", "?")] = by_source.get(l.get("source", "?"), 0) + 1
        qty += float(l.get("qty_remaining") or 0)
        rolls += int(l.get("roll_count") or 0)
        if not (l.get("supplier_lot") or "").strip() or not (l.get("dye_lot") or "").strip():
            incomplete += 1
    owner = (query or {}).get("owner_entity_id")
    roll_q: Dict[str, Any] = {"lot_id": {"$in": [None, ""]}}
    if owner:
        roll_q["owner_entity_id"] = owner
    rolls_without_lot = await db[ROLLS].count_documents(roll_q)
    return {"total": len(lots), "by_status": by_status, "by_source": by_source,
            "qty_remaining": round(qty, 3), "rolls_in_lots": int(rolls),
            "qty_remaining_by_unit": {u: round(q, 3) for u, q in by_unit.items()},
            "incomplete_capture": int(incomplete),
            "rolls_without_lot": rolls_without_lot,
            "settings": await get_settings()}


async def rolls_of(lot_id: str, limit: int = 500) -> List[Dict[str, Any]]:
    rows = await db[ROLLS].find(
        {"lot_id": lot_id},
        {"_id": 0, "id": 1, "roll_no": 1, "status": 1, "grade": 1, "length_initial": 1,
         "length_remaining": 1, "unit": 1, "warehouse_id": 1, "bin_id": 1, "dye_lot": 1,
         "stage": 1, "reserved_ref": 1, "earmarked_for": 1, "weight_kg": 1,
         "created_at": 1}).sort("roll_no", 1).to_list(limit)
    return [safe_doc(r) for r in rows]
