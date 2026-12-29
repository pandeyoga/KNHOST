"""PP-27 — pembantu uji: pesanan dari API, tugas gudang, pindai, kirim, dan kiriman yang dipecah."""
from __future__ import annotations

import importlib

import pytest

g6b = importlib.import_module("tests_mem.test_GB_G6-B_permintaan")
barang, dunia, pesan, ajukan, pratinjau, putus, so_kini, dipegang = (
    g6b.barang, g6b.dunia, g6b.pesan, g6b.ajukan, g6b.pratinjau, g6b.putus, g6b.so_kini, g6b.dipegang)


@pytest.fixture
async def kain(db, dunia):  # noqa: F811
    return {"merah": await barang(db, dunia, "Katun Merah", 10000), "biru": await barang(db, dunia, "Katun Biru", 10000),
            "linen": await barang(db, dunia, "Linen Polos", 15000)}


async def tugas(db, oid: str, pid: str = "") -> list:
    return await db.wms_tasks.find({"order_id": oid, "flow_type": "outbound", "status": {"$ne": "cancelled"}, **({"product_id": pid} if pid else {})},
                                   {"_id": 0}).sort("created_at", 1).to_list(None)


async def ambil(klien, db, dunia, t: dict, semua: bool = False) -> str:  # noqa: F811
    """Pindai satu roll tugas itu (atau semuanya) → id roll terakhir."""
    alok = next(a for a in (await so_kini(db, t["order_id"]))["allocations"] if a["id"] == t["allocation_id"])
    sudah = {e.get("roll_id") for e in t.get("scan_log") or []}
    rolls = [r for r in alok["rolls"] if r["roll_id"] not in sudah]
    for r in rolls if semua else rolls[:1]:
        q = {"roll_id": r["roll_id"]}
        if r.get("pending_cut"):   # dipotong dulu, lalu anaknya yang dipindai
            x = await klien.post(f"/api/inventory/rolls/{r['roll_id']}/reservations/{r['reservation_id']}/cut", headers=dunia["adm"], json={"actual_length": r["length"]})
            assert x.status_code == 200, x.text
            q = {"roll_id": x.json()["child"]["id"]}
            from services.roll_service import verify_cut_identity_by_label
            await verify_cut_identity_by_label(q["roll_id"], x.json()["child"]["roll_no"], "Uji")
        x = await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick", headers=dunia["adm"], params=q)
        assert x.status_code == 200, x.text
    return (rolls or [{"roll_id": ""}])[-1 if semua else 0]["roll_id"]


async def kirim(klien, db, dunia, oid: str, pid: str) -> None:  # noqa: F811
    from services.shipment_service import dispatch_task
    for t in await tugas(db, oid, pid):
        if t["status"] == "dispatched":
            continue
        await ambil(klien, db, dunia, t, semua=True)
        x = await klien.post(f"/api/outbound/so/{oid}/loading-check/override", headers=dunia["h_man"], json={"reason": "uji tanpa alat baca"})
        assert x.status_code in (200, 400, 409), x.text
        t = await db.wms_tasks.find_one({"id": t["id"]}, {"_id": 0})
        await dispatch_task(t, None, "Gudang")


async def setuju(klien, db, dunia, oid: str, body: dict) -> dict:  # noqa: F811
    r = await ajukan(klien, dunia["h_sales"], oid, body)
    assert r.status_code == 200, r.text
    if r.json()["status"] == "pending_approval":
        r = await putus(klien, dunia["h_man"], r.json()["id"])
        assert r.status_code == 200, r.text
    assert r.json()["status"] in ("applied", "auto_applied"), r.text
    return await so_kini(db, oid)


async def roll_pesanan(db, oid: str) -> list:
    return sorted([r["id"] async for r in db.inventory_rolls.find({"reserved_ref.id": oid}, {"_id": 0, "id": 1})])


async def stok_utuh(db, so: dict, kain: dict, semula: float = 200.0) -> None:  # noqa: F811
    """Tiap baris: dipegang + ditunggu = dipesan; alokasi = yang dipegang; tugas = alokasi; tidak ada roll yang hilang."""
    baris = {i["product_id"]: i for i in so["items"]}
    alok, tgs = {}, {}
    for a in so.get("allocations") or []:
        alok[a["product_id"]] = round(alok.get(a["product_id"], 0) + float(a["quantity"]), 2)
    for t in await tugas(db, so["id"]):
        tgs[t["product_id"]] = round(tgs.get(t["product_id"], 0) + float(t["quantity"]), 2)
    for nama, pid in kain.items():
        it, pegang = baris.get(pid) or {}, await dipegang(db, so["id"], pid)
        assert pegang == pytest.approx(float(it.get("reserved_qty") or 0)) == pytest.approx(alok.get(pid, 0)) == pytest.approx(tgs.get(pid, 0)), (nama, pegang, it, alok, tgs)
        assert float(it.get("reserved_qty") or 0) + float(it.get("backorder_qty") or 0) == pytest.approx(float(it.get("base_quantity") or 0)), (nama, it)
        ada = [r["length_remaining"] async for r in db.inventory_rolls.find({"product_id": pid}, {"_id": 0, "length_remaining": 1})]
        assert sum(ada) == pytest.approx(semula), nama


async def pecah(klien, db, dunia, oid: str, isi: dict) -> tuple:  # noqa: F811
    """Dua kiriman; `isi` = {barang: (jumlah pertama, jumlah kedua)} → id keduanya."""
    so = await so_kini(db, oid)
    r = await klien.put(f"/api/sales-orders/{oid}/rencana-kirim", headers=dunia["adm"], json={
        "versi": int(so.get("rencana_versi") or 0), "alasan": "dibagi dua truk", "rencana": [
            {"cara": "kirim", "address_id": dunia["adr"], "tanggal": g6b.besok(2 + n), "baris": [{"line_id": p, "qty": q[n]} for p, q in isi.items()]} for n in (0, 1)]})
    assert r.status_code == 200, r.text
    a, b = (await so_kini(db, oid))["rencana_kirim"]
    return a["id"], b["id"]


async def berangkatkan(klien, db, dunia, oid: str, roll_ids: list) -> str:  # noqa: F811
    """Roll pesanan ini dikirim ke gudang lain lewat Pindah Gudang → id pindahannya. Yang sudah dipindai: ditulis langsung ("" ), karena pintunya
    baru menerima roll seperti itu begitu alur Transit menyala."""
    if await db.wms_tasks.count_documents({"order_id": oid, "scan_log.roll_id": {"$in": roll_ids}}):
        await db.inventory_rolls.update_many({"id": {"$in": roll_ids}}, {"$set": {"status": "in_transit_transfer", "transfer_ref": {"type": "wh_transfer", "id": "trf_uji", "so_id": oid}}})
        return ""
    rolls = [r async for r in db.inventory_rolls.find({"id": {"$in": roll_ids}})]
    tujuan = f"wh_pp27_{oid[-6:]}"
    await db.warehouses.insert_one({"id": tujuan, "code": tujuan[-6:], "name": "Gudang Tujuan", "active": True, "is_active": True, "city": "Bandung", "zones": [],
                                    "roles": ["storage"], "sharing_mode": "shared", "entity_ids": []})
    r = await klien.post("/api/transfers", headers=dunia["adm"], json={
        "source_warehouse_id": rolls[0]["warehouse_id"], "dest_warehouse_id": tujuan, "owner_entity_id": g6b.KSC, "sales_order_id": oid,
        "items": [{"product_id": p, "qty": 0, "roll_ids": [x["id"] for x in rolls if x["product_id"] == p]} for p in dict.fromkeys(x["product_id"] for x in rolls)]})
    assert r.status_code == 200, r.text
    t = r.json()["id"]
    r = await klien.post(f"/api/transfers/{t}/approve", headers=dunia["adm"], json={"approved_by": "u"})
    for x in ("picking", "staging", "dispatched"):
        assert r.status_code == 200, r.text
        r = await klien.post(f"/api/transfers/{t}/status", headers=dunia["adm"], json={"status": x, "updated_by": "u"})
    assert r.status_code == 200 and {(await db.inventory_rolls.find_one({"id": x}))["status"] for x in roll_ids} == {"in_transit_transfer"}, r.text
    return t
