"""Pembantu uji VP-3: satu warna yang datang dari dua pemasok (dua versi), stoknya, dan pesanan atasnya."""
from typing import Any, Dict, List

from pembantu_bsk import harga_pt, produk, roll, uid

KSC = "ent_ksc"
PEMASOK = ("PABRIK RAHASIA SATU", "PABRIK RAHASIA DUA", "PABRIK RAHASIA TIGA")
SETUJU = {"approved_by": "Bu Rina (pemilik toko)", "note": "Lewat telepon"}


async def warna(db, *, harga: float = 30_000, mutu: str = "A", nama: str = "", artikel: str = "", nomor: int = 1, umur: Any = None,
                **stok: Any) -> List[str]:
    """`v1=800, v2=[300, 150]` → id barang tiap versi, urut. Angka = panjang satu roll (yard)."""
    tid = artikel or uid("tpl")
    nama = nama or f"Kain Versi {tid[-5:]}"
    if not await db.product_templates.find_one({"id": tid}):
        await db.product_templates.insert_one({"id": tid, "name": nama, "status": "active", "axes": [], "pemasok": [
            {"identitas": f"sup_{i}", "supplier_id": f"sup_{i}", "nama": n, "nomor": i, "kode": "ABC"[i - 1] * 3} for i, n in enumerate(PEMASOK, 1)]})
    out = []
    for k in sorted(stok):
        n = int(k[1:])
        pid = await produk(db, nama, grade=mutu)
        await db.products.update_one({"id": pid}, {"$set": {
            "template_id": tid, "template_name": nama, "kelompok_jual": f"{tid}:{nomor:03d}", "versi_pemasok": n, "color": "MERAH CABAI",
            "nomor_warna": nomor, "variant_options": {"supplier": f"sup_{n}"}, "supplier": PEMASOK[n - 1], "supplier_id": f"sup_{n}",
            "variant_attrs": {"color": "MERAH CABAI"}, "price": harga}})
        await harga_pt(db, KSC, pid, harga)
        for panjang in (stok[k] if isinstance(stok[k], (list, tuple)) else [stok[k]]):
            if panjang:
                await masuk(db, pid, panjang, umur=(umur or {}).get(k, ""))
        out.append(pid)
    return out


async def masuk(db, pid: str, panjang: float, *, lot: str = "", umur: str = "") -> Dict[str, Any]:
    from services.roll_service import rebuild_balance
    p = await db.products.find_one({"id": pid}, {"_id": 0, "grade": 1}) or {}
    r = await roll(db, KSC, p.get("grade") or "A", panjang, product_id=pid, **({"lot": lot, "dye_lot": lot} if lot else {}),
                   **({"received_date": umur, "created_at": umur} if umur else {}))
    await rebuild_balance(pid, r["warehouse_id"], KSC)
    return r


async def toko(db, aturan: str = "allow_mixed", **kw: Any) -> Dict[str, Any]:
    from pembantu_plg import pelanggan
    cus = await pelanggan(db, nama=f"Toko Versi {uid('t')[-6:]}", ent=KSC)
    await db.customers.update_one({"id": cus["id"]}, {"$set": {"lot_policy": aturan, **kw}})
    return cus


def baris(pid: str, qty: float, **lain: Any) -> Dict[str, Any]:
    return {"product_id": pid, "quantity": qty, "unit": "yard", **lain}


async def pesan(klien, h, cus, *items: Dict[str, Any], **lain: Any):
    return await klien.post("/api/sales-orders", headers=h, json={
        "customer_id": cus["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": KSC, "items": list(items), **lain})


async def so(db, r) -> Dict[str, Any]:
    assert r.status_code == 200, r.text
    return await db.sales_orders.find_one({"id": r.json()["id"]}, {"_id": 0})


async def baca(db, sid: str) -> Dict[str, Any]:
    return await db.sales_orders.find_one({"id": sid}, {"_id": 0})


async def pegang(db, so_id: str) -> Dict[str, float]:
    """Panjang per barang yang dipegang pesanan (roll utuh + panjang yang dicadangkan)."""
    out: Dict[str, float] = {}
    async for r in db.inventory_rolls.find({"$or": [{"reserved_ref.id": so_id}, {"length_reservations.ref.id": so_id}]}):
        n = float(r["length_remaining"]) if (r.get("reserved_ref") or {}).get("id") == so_id else sum(
            float(x["qty"]) for x in r.get("length_reservations") or [] if x["ref"]["id"] == so_id)
        out[r["product_id"]] = round(out.get(r["product_id"], 0) + n, 2)
    return out


def isi(o: Dict[str, Any]) -> List[Any]:
    return [(i["product_id"], i["quantity"], i.get("reserved_qty"), i.get("backorder_qty")) for i in o["items"]]


async def warna_dunia(db, d, nama: str = "Katun Pelangi", harga: float = 10_000, **stok: Any) -> List[str]:
    """`warna` untuk dunia `pembantu_kirim` (roll bertag di gudang Kopo, satuan meter): pesanannya bisa diambil dan dikirim sungguhan."""
    from pembantu_kirim import barang
    tid = uid("tpl")
    out = []
    for k in sorted(stok):
        n = int(k[1:])
        rol = stok[k] if isinstance(stok[k], (list, tuple)) else [stok[k]]
        pid = await barang(db, d, nama, rol=[x for x in rol if x], harga=harga)
        await db.products.update_one({"id": pid}, {"$set": {
            "template_id": tid, "kelompok_jual": f"{tid}:001", "versi_pemasok": n, "color": "BIRU LAUT", "grade": "A", "nomor_warna": 1,
            "variant_options": {"supplier": f"sup_{n}"}, "supplier": PEMASOK[n - 1], "supplier_id": f"sup_{n}"}})
        out.append(pid)
    return out
