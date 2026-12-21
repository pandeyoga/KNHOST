"""ADAPTASI P0 (spec `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §5 butir 2, §6.1) —
SATU penulis baris mutasi stok (`inventory_movements`) untuk kode baru.

Setiap baris memuat field baku yang sama (laporan mutasi membacanya tanpa menebak): jenis (wajib terdaftar di
`movement_catalog`), qty bertanda dalam satuan dasar, segmen, roll, dokumen sumber (nomor manusia + jenis + id),
pelaku, asal → tujuan (gudang, rak, lot), alasan, penanda `adaptasi`, stempel waktu, dan tanggal buku WIB
(`book_date`, aturan PK-37 `services/book_date.tanggal_buku`). Penulis lama tidak wajib dipindah (B-7: hanya
`roll_service.create_inbound_roll` dan `location_service.place_roll`); laporan menormalkan field lamanya saat dibaca.

Modul ini hanya MENULIS mutasi: tidak mengubah roll dan tidak membangun ulang saldo — urutan baku pemanggil tetap
roll → `record_movement` → `roll_service.rebuild_balance`.
"""
from typing import Any, Dict, Optional

from core_utils import new_id, now_iso
from db import db
from services.book_date import tanggal_buku
from services.movement_catalog import MOVEMENT_TYPES

#: Field baku (selalu ditulis). `extra` tidak boleh menimpanya.
FIELD_BAKU = ("id", "movement_type", "quantity", "unit", "product_id", "warehouse_id", "owner_entity_id", "roll_id",
              "qty_rolls", "lot", "lot_id", "batch", "source_document", "source_doc_type", "source_doc_id",
              "actor_id", "actor_name", "from_warehouse_id", "to_warehouse_id", "from_bin_id", "to_bin_id",
              "from_bin_code", "to_bin_code", "from_lot", "to_lot", "reason", "adaptasi", "timestamp", "book_date")


async def record_movement(*, movement_type: str, quantity: float, unit: str, product_id: str, warehouse_id: str,
                          owner_entity_id: str, roll_id: str = "", lot: str = "", lot_id: str = "", batch: str = "",
                          source_document: str = "", source_doc_type: str = "", source_doc_id: str = "",
                          from_warehouse_id: str = "", to_warehouse_id: str = "", from_bin_id: str = "",
                          to_bin_id: str = "", from_bin_code: str = "", to_bin_code: str = "", from_lot: str = "",
                          to_lot: str = "", reason: str = "", actor: Optional[Dict[str, Any]] = None,
                          adaptasi: bool = False, tanggal: Any = None, extra: Optional[Dict[str, Any]] = None,
                          movement_id: str = "", qty_rolls: Optional[int] = None) -> Dict[str, Any]:
    """Tulis satu baris mutasi berfield baku; mengembalikan dokumennya (tanpa `_id`).

    `tanggal` — tanggal kejadian/dokumen (kosong = hari ini WIB) → `book_date`. `extra` — field tambahan khusus
    penulis (mis. `capacity_override`); kunci field baku ditolak. `movement_id` — id tetap untuk tulis ulang yang
    idempoten (percobaan ulang dengan id sama tidak menambah baris; dokumen yang sudah ada dikembalikan).
    `qty_rolls` — perubahan JUMLAH roll (ADAPTASI P4): kosong = bawaan lama (1 bila ber-roll); koreksi qty roll yang
    tetap ada = 0, roll habis = −1 (pola opname `cycle_count_adjustment`/`write_off`).
    Jenis yang tidak terdaftar di `movement_catalog.MOVEMENT_TYPES` → `ValueError` sebelum ada tulisan apa pun.
    Qty WAJIB bertanda menurut arah katalog: `masuk` ≥ 0, `keluar` ≤ 0 (selain itu `ValueError`); `pindah`, `non_fisik`,
    dan jenis dua arah (arah `None`, mis. `roll_correction` ±) bebas."""
    if movement_type not in MOVEMENT_TYPES:
        raise ValueError(f"Jenis mutasi '{movement_type}' belum terdaftar di services/movement_catalog.py")
    qty = float(quantity)
    arah = MOVEMENT_TYPES[movement_type]["arah"]
    if (arah == "masuk" and qty < 0) or (arah == "keluar" and qty > 0):
        raise ValueError(f"Mutasi '{movement_type}' ber-arah {arah}: qty harus "
                         f"{'≥ 0' if arah == 'masuk' else '≤ 0 (keluar ditulis negatif)'}, bukan {qty:g}")
    bentrok = sorted(set(extra or {}) & set(FIELD_BAKU))
    if bentrok:
        raise ValueError(f"extra tidak boleh menimpa field baku mutasi: {', '.join(bentrok)}")
    actor = actor or {}
    doc: Dict[str, Any] = {
        "id": movement_id or new_id("mov"), "movement_type": movement_type, "quantity": round(qty, 4),
        "unit": unit, "product_id": product_id, "warehouse_id": warehouse_id, "owner_entity_id": owner_entity_id,
        "roll_id": roll_id, "qty_rolls": qty_rolls if qty_rolls is not None else (1 if roll_id else None),
        "lot": lot, "lot_id": lot_id, "batch": batch,
        "source_document": source_document, "source_doc_type": source_doc_type, "source_doc_id": source_doc_id,
        "actor_id": actor.get("id", "") or "", "actor_name": actor.get("name", "") or "",
        "from_warehouse_id": from_warehouse_id, "to_warehouse_id": to_warehouse_id,
        "from_bin_id": from_bin_id, "to_bin_id": to_bin_id, "from_bin_code": from_bin_code, "to_bin_code": to_bin_code,
        "from_lot": from_lot, "to_lot": to_lot, "reason": reason, "adaptasi": bool(adaptasi),
        "timestamp": now_iso(), "book_date": tanggal_buku(tanggal),
        **(extra or {}),
    }
    res = await db.inventory_movements.update_one({"id": doc["id"]}, {"$setOnInsert": doc}, upsert=True)
    if res.upserted_id is None:   # id tetap yang sudah tertulis (percobaan ulang) — kembalikan yang tersimpan
        return await db.inventory_movements.find_one({"id": doc["id"]}, {"_id": 0}) or doc
    return doc
