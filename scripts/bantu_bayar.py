"""Pembantu skrip `probe_*`: mencatat pembayaran pesanan lewat pintu resminya, Uang Masuk (`POST /ar-receipts`).

Dulu skrip memakai `/sales-orders/{id}/simulate-payment`, yang sudah ditutup (PK-19, PP-02). `kunci` = `Idempotency-Key` yang juga
dikirim layarnya: dua kiriman berkunci sama = satu simpanan yang ditekan dua kali."""
import uuid


async def bayar(klien, db, so, jumlah, kunci=""):
    kas = db.bank_accounts.find_one({"entity_id": so["entity_id"], "is_active": True, "account_type": "cash"}, {"_id": 0, "id": 1})
    return await klien.post("/ar-receipts", headers={"Idempotency-Key": kunci or f"probe-{uuid.uuid4().hex}"}, json={
        "customer_id": so["customer_id"], "amount": jumlah, "method": "tunai", "entity_id": so["entity_id"], "account_id": (kas or {}).get("id") or "",
        "allocations": [{"order_id": so["id"], "amount": jumlah}]})


def kwitansi(db, so):
    """Jumlah kwitansi yang membayar pesanan ini."""
    return db.ar_receipts.count_documents({"allocations.order_id": so["id"]})
