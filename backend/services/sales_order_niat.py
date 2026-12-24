"""G7-T (UANG-08) — pesanan yang prosesnya mati di tengah pembuatan (`niat_transaksi` jenis `sales_order`).

Pesanan tersimpan SESUDAH roll dan izin kreditnya dipegang. Mati sebelum tersimpan = roll tercadang untuk pesanan yang
tidak pernah ada → dilepas lagi. Mati sesudah tersimpan = pesanannya sah; pengajuan harga khusus dan pembelian internal
sampelnya disusulkan."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Dict, Optional

from db import db


async def pesanan_dari_kiriman_sama(kunci: str) -> Optional[Dict[str, Any]]:
    """Permintaan ini kiriman ulang (kunci sama) dari yang terputus? Pesanannya sudah ada → pesanan itu; belum → pegangan
    lamanya dilepas dan None (pesanan dibuat seperti biasa)."""
    from services import niat
    n = await niat.kiriman_ulang("sales_order", kunci)
    if not n:
        return None
    if n["gl_status"] != "posted":
        await niat.lanjutkan(n["id"], paksa=True)
    return await db.sales_orders.find_one({"id": n["doc_id"]}, {"_id": 0})


async def lanjutkan_pesanan(n: Dict[str, Any], actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    from services import niat
    oid, isi = n["doc_id"], n["isi"]
    so = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
    if not so:
        from services import credit_gate
        from services.roll_service import lanjutkan_belah, release_order_rolls
        await lanjutkan_belah(oid)   # potongan yang belum sempat lahir ikut dilepas
        await release_order_rolls(oid)
        if isi.get("izin"):
            await credit_gate.release_use(isi["izin"], oid)
        await niat.tutup(n, batal=True)
        return None
    pembuat = {**actor, **(n.get("actor") or {})}   # pengajuannya atas nama pembuat pesanan, bukan penekan tombol
    if any(it.get("sample_cut_status") == "awaiting_internal" for it in so.get("items") or []) and not so.get("internal_supply") \
            and not await db.interco_transactions.find_one({"source_order_id": oid}, {"_id": 1}):
        from services import sample_sale_service
        await sample_sale_service.request_internal_supply(so, pembuat)
    diajukan = {p.get("product_id"): p async for p in db.price_approvals.find({"so_id": oid, "source": "checkout"}, {"_id": 0})}
    terpasang = {p.get("ref_id") for p in so.get("pending_approvals") or []}
    for ln in isi.get("harga_khusus") or []:
        pra = diajukan.get(ln["product_id"])
        if not pra:
            from services import so_special_price_service
            await so_special_price_service.attach_checkout_requests(oid, [SimpleNamespace(**ln)], pembuat)
        elif pra["id"] not in terpasang and pra.get("status") == "pending":
            from routers.so_approvals import attach_order_price
            await attach_order_price(oid, pra, pembuat)
    from services import customer_balance_service
    await customer_balance_service.refresh_safe(so["customer_id"], so["entity_id"])
    await niat.tutup(n)
    return await db.sales_orders.find_one({"id": oid}, {"_id": 0})
