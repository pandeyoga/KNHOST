"""ADAPTASI P4 — SATU fungsi inti penyesuaian qty roll (spec `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md`
§5 butir 1, §6.5). Dipakai opname per roll (`stock_count_roll_service`: finalisasi baris qty beda & roll hilang) dan
koreksi data roll (`roll_correction_service`, ERP + C5) — rumus dan urutan langkahnya satu:

  1. CAS `length_remaining == expected_length` (+ syarat pemanggil). Gagal → `RollChanged` (roll terbaru terlampir).
     Qty baru ≤ 0 → roll keluar stok (`consumed`) lewat `roll_state.transition` (daftar-izin + jejak status).
  2. Mutasi selisih BERTANDA (`movement_type` pemanggil: `roll_correction` / `cycle_count_adjustment` / …).
  3. `post_gl` → jurnal akun yang SAMA dengan opname: `gl_service.post_cycle_count_variance` (kurang: Dr 5-9500 /
     Cr 1-1300; lebih: Dr 1-1300 / Cr 4-9000), nilai = selisih × HPP roll, idempoten per `source["ref"]`. Mode adaptasi
     PT aktif → pemanggil memberi `post_gl=False` (tanpa jurnal).
  4. `rebuild_balance` segmen roll.
  5. Roll habis → tag RFID aktif dipensiunkan.

Langkah tulis (`Langkah`) bisa diganti pemanggil tanpa mengubah rumus & urutan: opname per roll memakai catatan
operasi bertahap (AUD-WMS-01 — penanda token di roll, lanjut sesudah gangguan, mutasi sekali per ref) lewat subkelas
`stock_count_roll_service._LangkahOpname`; koreksi roll memakai langkah bawaan (penulis mutasi baku `record_movement`).
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, Optional

from core_utils import now_iso
from db import db
from services import harga_roll

EPS = 0.001


class RollChanged(Exception):
    """CAS kalah: roll sudah diubah transaksi/orang lain. `roll` = dokumen terbaru (None bila roll hilang)."""

    def __init__(self, roll: Optional[Dict[str, Any]]):
        super().__init__("Roll sudah berubah sejak dibaca")
        self.roll = roll


def rencana(roll: Dict[str, Any], new_length: Any, expected_length: Any) -> Dict[str, Any]:
    """SATU rumus: qty baru, selisih bertanda, roll habis?, nilai selisih (× HPP roll), isian roll."""
    new = round(float(new_length), 4)
    diff = round(float(new_length) - float(expected_length), 4)   # dari nilai mentah (persis rumus opname lama)
    cost = harga_roll.satuan(roll)
    upd: Dict[str, Any] = {"length_remaining": new}
    if new <= EPS:
        upd["status"] = "consumed"
    return {"new": new, "expected": float(expected_length), "diff": diff, "changed": abs(diff) > EPS,
            "consumed": new <= EPS, "cost": cost, "value": round(diff * cost, 2), "upd": upd}


async def retire_tags_of_roll(roll_id: str, reason: str) -> int:
    """Cabut tag RFID aktif milik roll yang keluar stok (FIX-3a OPN-04; dulu di `stock_count_roll_service`)."""
    res = await db.rfid_tags.update_many(
        {"roll_id": roll_id, "status": {"$in": ["active", "pending_print"]}},   # = LIVE_TAG pendaftaran/handheld
        {"$set": {"status": "retired", "retired_at": now_iso(), "retire_reason": reason[:200], "updated_at": now_iso()}})
    lama = {} if res.modified_count else await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "rfid_tag_id": 1}) or {}
    if res.modified_count or (lama.get("rfid_tag_id") and await db.rfid_tags.find_one(   # G7-T2 — server mati sebelum rollnya ditulis
            {"id": lama["rfid_tag_id"], "status": "retired"}, {"_id": 1})):   # sama dengan `rfid_service.retire_tag`: identitas tag & bukti verifikasinya gugur
        await db.inventory_rolls.update_one({"id": roll_id}, {"$set": {"rfid_tag_id": None, "tracking_mode": "barcode",
                                                                         "updated_at": now_iso()},
                                                                "$unset": {"journey.verified_tag_id": ""}})
    return res.modified_count


class Langkah:
    """Langkah tulis BAWAAN (koreksi roll). `source` = `{type, id, number, ref, label, adaptasi, action}`:
    `ref` = source_id jurnal & kunci idempoten mutasi; `number` = nomor tampil di mutasi."""

    def __init__(self, *, source: Dict[str, Any], reason: str, actor: Optional[Dict[str, Any]],
                 from_status: Iterable[str] = (), cas_extra: Optional[Dict[str, Any]] = None,
                 set_extra: Optional[Dict[str, Any]] = None, harga_ke: str = ""):
        self.source, self.reason, self.actor = dict(source or {}), reason, actor or {}
        self.from_status = tuple(from_status)
        self.cas_extra, self.set_extra = dict(cas_extra or {}), dict(set_extra or {})
        self.harga_ke = harga_ke   # GUDANG-1 — kolom tempat harga saat panjangnya berubah dititipkan (dipakai pelanjut)

    def _ref(self) -> str:
        return str(self.source.get("ref") or self.source.get("id") or "")

    async def cas(self, roll: Dict[str, Any], plan: Dict[str, Any]) -> bool:
        froms = self.from_status or (roll.get("status") or "",)
        tambah = {**self.set_extra, **({self.harga_ke: harga_roll.foto(roll)} if self.harga_ke else {})}
        flt = {"length_remaining": plan["expected"], **harga_roll.syarat(roll), **self.cas_extra}   # GUDANG-1 — nilai jurnalnya dihitung dari harga ini
        if plan["consumed"]:
            from services import roll_state
            sisih = (roll.get("earmarked_for") or {}).get("id")   # PP-06 — sisihan yang sudah dilihat pemanggilnya; yang datang sesudahnya menolak tulisan ini
            tambah.update({"earmarked_for": None} if sisih else {})
            n = await roll_state.transition(
                roll["id"], "consumed", from_=list(froms), reason=self.reason or "qty roll menjadi 0",
                actor=self.actor.get("name", ""), action=self.source.get("action") or "qty_adjust",
                ref={"type": self.source.get("type") or "", "id": self.source.get("id") or "",
                     "number": self.source.get("number") or ""},
                extra_filter=flt, extra_set={"length_remaining": plan["new"], **tambah}, rebuild=False, sisihan=[sisih])
            return n == 1
        res = await db.inventory_rolls.update_one(
            {"id": roll["id"], "status": {"$in": list(froms)}, **flt},
            {"$set": {"length_remaining": plan["new"], "updated_at": now_iso(), **tambah}})
        return res.modified_count == 1

    async def mutasi(self, roll: Dict[str, Any], plan: Dict[str, Any], movement_type: str) -> Optional[Dict[str, Any]]:
        from services.movement_service import record_movement
        ref = self._ref()
        return await record_movement(
            movement_type=movement_type, quantity=plan["diff"], unit=roll.get("unit") or "",
            product_id=roll["product_id"], warehouse_id=roll.get("warehouse_id") or "",
            owner_entity_id=roll.get("owner_entity_id") or "", roll_id=roll["id"], lot=roll.get("lot") or "",
            lot_id=roll.get("lot_id") or "", source_document=self.source.get("number") or ref,
            source_doc_type=self.source.get("type") or "", source_doc_id=self.source.get("id") or "",
            reason=self.reason, actor=self.actor, adaptasi=bool(self.source.get("adaptasi")),
            qty_rolls=-1 if plan["consumed"] else 0, extra={"unit_cost": plan["cost"]},
            movement_id=f"mov_{ref}_qty" if ref else "")

    async def jurnal(self, roll: Dict[str, Any], plan: Dict[str, Any]) -> Optional[str]:
        """Jurnal lewat pintu tahan-gagal `gl_service.post_durable` (INV-POST-01) pada dokumen sumber
        `source["collection"]`/`source["id"]` (koreksi roll: `roll_corrections`): gagal → `gl_status: failed` + galat di
        dokumen itu (stok sudah berubah dan tidak dibatalkan), rencana jurnal `gl_plan` tersimpan untuk diulang."""
        from services import gl_service as gl
        ref, coll, doc_id = self._ref(), self.source.get("collection") or "", self.source.get("id") or ""
        if not coll or not doc_id:
            raise ValueError("roll_adjust_service: jurnal butuh dokumen sumber (source.collection & source.id)")
        label = self.source.get("label") or self.source.get("number") or ref
        await db[coll].update_one({"id": doc_id}, {"$set": {"gl_plan": {
            "amount_signed": plan["value"], "label": label, "source_id": ref, "entity_id": roll.get("owner_entity_id") or ""}}})
        res = await gl.post_durable(
            coll, doc_id, lambda: gl.post_cycle_count_variance(source_id=ref, entity_id=roll.get("owner_entity_id") or "",
                                                               amount_signed=plan["value"], label=label),
            source_type="cycle_count_variance", source_id=ref)
        return res.get("journal_entry_id") or None

    async def bangun_ulang(self, roll: Dict[str, Any]) -> None:
        from services.roll_service import rebuild_balance
        await rebuild_balance(roll["product_id"], roll.get("warehouse_id") or "", roll.get("owner_entity_id") or "")

    async def pensiun_tag(self, roll: Dict[str, Any]) -> None:
        await retire_tags_of_roll(roll["id"], self.source.get("label") or self.reason or "qty roll menjadi 0")


async def adjust_roll_qty(roll: Dict[str, Any], new_length: float, *, reason: str, actor: Dict[str, Any],
                          movement_type: str, source: Dict[str, Any], post_gl: bool, expected_length: float,
                          langkah: Optional[Langkah] = None) -> Dict[str, Any]:
    """Ubah qty satu roll (lihat docstring modul) → `{roll, movement, journal_id, plan}`.

    `langkah` kosong = langkah bawaan (CAS status roll saat dibaca). Galat di langkah mana pun diteruskan apa adanya
    (pemanggil bercatatan operasi melanjutkannya); CAS kalah → `RollChanged`."""
    from services.movement_catalog import MOVEMENT_TYPES
    if movement_type not in MOVEMENT_TYPES:
        raise ValueError(f"Jenis mutasi '{movement_type}' belum terdaftar di services/movement_catalog.py")
    s = langkah or Langkah(source=source, reason=reason, actor=actor)
    berubah, roll = await harga_roll.dengan_harga_terbaru(roll, lambda r: s.cas(r, rencana(r, new_length, expected_length)))
    plan = rencana(roll, new_length, expected_length)
    if not berubah:
        raise RollChanged(await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0}))
    movement = await s.mutasi(roll, plan, movement_type) if plan["changed"] else None
    journal_id = await s.jurnal(roll, plan) if (post_gl and plan["changed"]) else None
    if plan["changed"]:
        await s.bangun_ulang(roll)
        from services import hak_roll
        await hak_roll.sesudah_fakta([roll])   # G5-B — rollnya mungkin sudah dijanjikan ke pesanan
    if plan["consumed"]:
        await s.pensiun_tag(roll)
    after = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
    return {"roll": after, "movement": movement, "journal_id": journal_id, "plan": plan}
