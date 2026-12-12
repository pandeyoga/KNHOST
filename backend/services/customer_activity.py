"""PLG-T6 — SATU definisi "belanja" dan turunan aktivitas toko (belanja pertama/terakhir, kirim terakhir).

Definisi belanja (spec §5.4), persis: status ∉ `customer_service.DEAD_STATUSES` (`cancelled`, `draft`, `expired`,
`rejected`), `order_type != "sample"`, `replacement_for_return` kosong (pesanan pengganti retur bukan belanja baru), dan
pelanggannya bukan `shared_walk_in`. Tanggal belanja = `book_date.tanggal_buku(created_at)` (WIB).

* `saring_belanja` / `adalah_belanja` — kueri Mongo dan padanan Python-nya (satu definisi, dua bentuk).
* `hitung_aktivitas(customer_id, entity_id)` — murni dari dokumen, satu pasangan (pelanggan, PT); dipakai
  `customer_balance_service.compute` sehingga tersimpan di `customer_balances` dan dijaga INV-BAL-01.
* `aktivitas_toko(customer_ids)` — tingkat toko lintas PT, dari baris tersimpan (tanpa hitung ulang).
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from db import db
from services.book_date import tanggal_buku

#: Isi kosong aktivitas pasangan (pelanggan `shared_walk_in`, atau belum ada belanja).
KOSONG = {"first_order_at": "", "first_order_id": "", "last_order_at": "", "last_order_id": "",
          "last_order_number": "", "last_shipped_at": ""}


def _mati() -> List[str]:
    from services.customer_service import DEAD_STATUSES
    return sorted(DEAD_STATUSES)


def saring_belanja(extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Kueri Mongo pesanan yang dihitung belanja. `replacement_for_return: None` cocok untuk kolom kosong maupun tak ada
    (pengganti retur diberi tautan dict SESUDAH `create_order`, lihat `return_replacement_service.create`)."""
    return {"status": {"$nin": _mati()}, "order_type": {"$ne": "sample"}, "replacement_for_return": None,
            **(extra or {})}


def adalah_belanja(order: Dict[str, Any]) -> bool:
    """Padanan Python `saring_belanja` untuk satu dokumen pesanan."""
    return (order.get("status") not in set(_mati()) and order.get("order_type") != "sample"
            and not order.get("replacement_for_return"))


def tanggal_belanja(order: Dict[str, Any]) -> str:
    return tanggal_buku(order["created_at"])


async def hitung_aktivitas(customer_id: str, entity_id: str) -> Dict[str, str]:
    """Aktivitas satu pasangan (pelanggan, PT): tanggal `YYYY-MM-DD` WIB; kosong = `""`. `last_shipped_at` = tanggal buku
    surat jalan terakhir milik pesanan BELANJA pasangan itu (lewat `order_id`; surat jalan retur ber-`order_id` kosong)."""
    cus = await db.customers.find_one({"id": customer_id}, {"_id": 0, "shared_walk_in": 1}) or {}
    if cus.get("shared_walk_in"):
        return dict(KOSONG)
    baris = [o async for o in db.sales_orders.find(
        saring_belanja({"customer_id": customer_id, "entity_id": entity_id}),
        {"_id": 0, "id": 1, "number": 1, "created_at": 1}) if o.get("created_at")]
    if not baris:
        return dict(KOSONG)
    urut = sorted(baris, key=lambda o: (tanggal_belanja(o), str(o["created_at"]), o["id"]))
    awal, akhir = urut[0], urut[-1]
    from services import report_basis as rb
    ids = [o["id"] for o in baris]
    kirim = ""
    for i in range(0, len(ids), rb.KELOMPOK):
        async for s in db.shipments.find({"order_id": {"$in": ids[i:i + rb.KELOMPOK]}}, {"_id": 0, "created_at": 1}) \
                .sort("created_at", -1).limit(1):
            if s.get("created_at"):
                kirim = max(kirim, tanggal_buku(s["created_at"]))
    return {"first_order_at": tanggal_belanja(awal), "first_order_id": awal["id"],
            "last_order_at": tanggal_belanja(akhir), "last_order_id": akhir["id"],
            "last_order_number": akhir.get("number") or "", "last_shipped_at": kirim}


async def segarkan_pesanan(order_id: str) -> None:
    """Segarkan saldo/aktivitas pasangan pesanan itu (kait tambahan: tautan pengganti retur, surat jalan terbit).
    Tidak pernah melempar."""
    try:
        o = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "customer_id": 1, "entity_id": 1})
        if o and o.get("customer_id") and o.get("entity_id"):
            from services import customer_balance_service as _cbs
            await _cbs.refresh_safe(o["customer_id"], o["entity_id"])
    except Exception:  # noqa: BLE001
        pass


async def aktivitas_toko(customer_ids: Iterable[str]) -> Dict[str, Dict[str, str]]:
    """Aktivitas tingkat toko (lintas PT) dari baris `customer_balances` tersimpan, TANPA hitung ulang: belanja pertama =
    terkecil, terakhir dan kirim terakhir = terbesar. Pelanggan tanpa baris/aktivitas → semua `""`."""
    from services.customer_balance_service import COLL
    ids = [c for c in dict.fromkeys(customer_ids) if c]
    out: Dict[str, Dict[str, str]] = {c: {"first_order_at": "", "first_order_id": "", "first_entity_id": "",
                                          "last_order_at": "", "last_order_id": "", "last_order_number": "",
                                          "last_entity_id": "", "last_shipped_at": ""} for c in ids}
    if not ids:
        return out
    async for r in db[COLL].find({"customer_id": {"$in": ids}}, {"_id": 0}):
        o = out[r["customer_id"]]
        f, l = r.get("first_order_at") or "", r.get("last_order_at") or ""
        if f and (not o["first_order_at"] or f < o["first_order_at"]):
            o.update(first_order_at=f, first_order_id=r.get("first_order_id") or "", first_entity_id=r["entity_id"])
        if l and (not o["last_order_at"] or l > o["last_order_at"]):
            o.update(last_order_at=l, last_order_id=r.get("last_order_id") or "",
                     last_order_number=r.get("last_order_number") or "", last_entity_id=r["entity_id"])
        k = r.get("last_shipped_at") or ""
        if k > o["last_shipped_at"]:
            o["last_shipped_at"] = k
    return out
