"""PP-07 — harga terakhir di Barang Pemasok dibaca ulang dari PO yang sah, dalam satuan pemasoknya, beserta diskon dan dasar PPN-nya. Dulu "Jadikan PO" menulis harga per
satuan permintaan ke kolom ini, jadi angkanya mengecil tiap putaran. Hanya melihat; tambah `--tulis` untuk menyimpan (salin basis data dulu).
Aman diulang. Jalankan: python scripts/backfill_harga_terakhir_pemasok.py [--tulis]"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(os.path.dirname(__file__), "..", "backend", ".env"))

from db import db  # noqa: E402
from services.supplier_item_service import isi_dari_po  # noqa: E402


async def main(tulis: bool) -> None:
    dilihat = beda = lengkap = 0
    async for r in db.supplier_items.find({"product_id": {"$nin": ["", None]}, "supplier_id": {"$nin": ["", None]}}, {"_id": 0}):
        dilihat += 1
        upd = {k: v for k, v in (await isi_dari_po(r)).items() if r.get(k) != v}
        if "last_price" in upd:
            beda += 1
            print(f"{r.get('supplier_name', '')} · {r.get('sku') or r['product_id']}: {r.get('last_price') or 0:,.2f} -> {upd['last_price']:,.2f} per {r.get('supplier_uom') or 'satuan dasar'}")
        elif {"last_price_discount_percent", "last_price_includes_ppn", "last_price_po_id"} & set(upd):
            lengkap += 1
        if tulis and upd:
            await db.supplier_items.update_one({"id": r["id"]}, {"$set": upd})
    print(f"{dilihat} barang pemasok dilihat, {beda} harga terakhirnya berbeda, {lengkap} dilengkapi asal, diskon, atau dasar PPN-nya" + (", sudah disimpan" if tulis else ", belum disimpan (--tulis)"))


if __name__ == "__main__":
    asyncio.run(main("--tulis" in sys.argv[1:]))
