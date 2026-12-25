"""P1-F — dasar kasus "Jadikan uang muka supplier": sejak P1-F kasusnya hanya diterima bila ada tagihan yang pembayarannya melebihi
nilainya. Uji lama yang memakai kasus itu untuk menyiapkan uang muka menyisipkan tagihannya dulu di sini."""
from __future__ import annotations

from core_utils import new_id, now_iso


async def lebih_bayar(db, supplier_id: str, entity_id: str, nominal: float) -> str:
    i = new_id("vbl")
    await db.vendor_bills.insert_one({
        "id": i, "bill_number": i.upper(), "entity_id": entity_id, "status": "paid", "supplier_id": supplier_id, "supplier_name": supplier_id,
        "grand_total": 1_000.0, "amount_paid": 1_000.0 + float(nominal), "payments": [], "po_id": "", "items": [], "bill_type": "",
        "supplier_invoice_no": i, "bill_date": now_iso()[:10], "created_at": now_iso()})
    return i
