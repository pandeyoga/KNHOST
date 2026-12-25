"""G6-C putaran 4 — uang retur berdampingan dengan ongkir retur (kunci pesanan yang sama), kabar barang retur, dan tahanan roll.

* ongkir, uang, dan penolakan satu retur bergiliran: tidak saling menunggu selamanya, tidak meninggalkan jurnal ongkir;
* langkah yang terputus lalu diteruskan tetap mengirim kabarnya, satu kali;
* roll yang masih ditahan tidak menjadi Tersedia karena retur atau pesanan pengganti, dan tetap ikut alur returnya."""
import asyncio

import pytest

from pembantu_g6c import KSC, pesanan
from pembantu_g6c_mati import _larik, dunia, h_sales, mesin  # noqa: F401  — fixture
from pembantu_g6c_mati import disapu, lihat, tiap_titik
from pembantu_rqc import ambil, buat_qc2, pindai, proses_uang, setujui, uid
from services import roll_hold_service as rh

pytestmark = pytest.mark.anyio
UJI = {"id": "usr_g6c_uji", "name": "Kepala Gudang Uji"}


@pytest.fixture
def retur(klien, h_sales, kepala_admin, db, dunia):      # noqa: F811
    async def siapkan(diterima=False, ongkir=0):
        so = await pesanan(db, dunia)
        [r] = await buat_qc2(klien, h_sales, dunia, [{"kode": k} for k in so["kode"]])
        await setujui(klien, kepala_admin, r["id"])
        if ongkir:
            o = await simpan_ongkir(klien, kepala_admin, r["id"], ongkir)
            assert o.status_code == 200, o.text
        if diterima:
            await ambil(klien, kepala_admin, r["id"], so["roll"])
            await pindai(klien, kepala_admin, r["id"], "received", so["roll"], dunia["rcm"])
        return {"id": r["id"], "roll": so["roll"], "so": so["id"], "nomor": r["number"]}
    return siapkan


async def simpan_ongkir(klien, h, rid, nominal):
    return await klien.put(f"/api/sales-returns/{rid}/logistics", headers=h, json={"costs": [
        {"type": "replacement_shipping", "mode": "third_party", "bearer": "company", "amount": nominal}]})


async def tolak(klien, h, rid):
    return await klien.post(f"/api/sales-returns/{rid}/reject", headers=h, json={"notes": "barang tidak jadi diretur"})


async def ongkir_berlaku(db, rid):
    return await db.journal_entries.count_documents({"source_type": "return_logistics", "ref.return_id": rid, "status": {"$ne": "void"},
                                                     "reversed_by_entry_id": {"$exists": False}})


async def kabar(db, nomor, kata):
    return [n["title"] async for n in db.notifications.find({"type": "posisi_retur", "title": {"$regex": f"{nomor}.*{kata}"}})]


# ═══ Kunci pesanan: ongkir, uang, penolakan ══════════════════════════════════════════════════════════════════════════
async def test_G6C4_ongkir_dan_uang_bersamaan_bergiliran(klien, kepala_admin, db, dunia, retur):      # noqa: F811
    c = await retur(ongkir=90_000)
    uang = proses_uang(klien, kepala_admin, c["id"], dict.fromkeys(c["roll"], "store_credit"))
    r = await asyncio.wait_for(asyncio.gather(uang, simpan_ongkir(klien, kepala_admin, c["id"], 120_000),
                                              simpan_ongkir(klien, kepala_admin, c["id"], 130_000)), 30)
    assert r[0].status_code == 200 and {x.status_code for x in r[1:]} <= {200, 400}, [x.text for x in r]
    d = await db.sales_returns.find_one({"id": c["id"]})
    assert "saga_lock" not in d and [e["status"] for e in d["settlements"]] == ["done"]
    assert await ongkir_berlaku(db, c["id"]) == 1
    assert not await db.order_work_locks.count_documents({"_id": c["so"]})


async def test_G6C4_tolak_dan_uang_bersamaan_satu_yang_jadi(klien, kepala_admin, db, dunia, retur):      # noqa: F811
    c = await retur(ongkir=90_000)
    t, u = await asyncio.wait_for(asyncio.gather(tolak(klien, kepala_admin, c["id"]), proses_uang(
        klien, kepala_admin, c["id"], dict.fromkeys(c["roll"], "store_credit"))), 30)
    d = await db.sales_returns.find_one({"id": c["id"]})
    assert sorted([t.status_code == 200, u.status_code == 200]) == [False, True], (t.text, u.text)
    assert (d["status"] == "rejected") == (t.status_code == 200) and "saga_lock" not in d
    assert await ongkir_berlaku(db, c["id"]) == (0 if t.status_code == 200 else 1)


async def test_G6C4_tolak_terputus_ongkirnya_ikut_dibalik(klien, kepala_admin, db, mesin, retur):      # noqa: F811
    async def siapkan():
        return await retur(diterima=True, ongkir=90_000)

    async def lihat_tolak(db, rid):
        return {**await lihat(db, rid), "ongkir": await ongkir_berlaku(db, rid),
                "niat": await db.niat_transaksi.count_documents({"doc_id": rid, "gl_status": {"$in": ["pending", "failed"]}})}
    await tiap_titik(db, mesin, siapkan, lambda c: tolak(klien, kepala_admin, c["id"]), disapu, lihat=lihat_tolak)


async def test_G6C4_ditolak_tetapi_beres_rollnya_gagal_ongkirnya_tetap_diurus(klien, kepala_admin, db, monkeypatch, retur):      # noqa: F811
    """Penolakannya sudah tersimpan, lalu membereskan rollnya galat: ongkirnya tidak boleh dianggap "tidak jadi ditolak"."""
    from services import niat, return_intake_service
    c = await retur(diterima=True, ongkir=90_000)

    async def galat(*_a, **_k):
        raise ValueError("roll sedang dipakai")
    with monkeypatch.context() as m:
        m.setattr(return_intake_service, "reverse", galat)
        await tolak(klien, kepala_admin, c["id"])
    assert (await db.sales_returns.find_one({"id": c["id"]}))["status"] == "rejected"
    async for n in db.niat_transaksi.find({"doc_id": c["id"], "gl_status": {"$in": ["pending", "failed"]}}, {"_id": 0}):
        await niat.lanjutkan(n["id"], paksa=True)
    assert await ongkir_berlaku(db, c["id"]) == 0
    assert {r["status"] async for r in db.inventory_rolls.find({"id": {"$in": c["roll"]}})} == {"delivered"}
    assert not await db.niat_transaksi.count_documents({"doc_id": c["id"], "gl_status": {"$in": ["pending", "failed"]}})


async def test_G6C4_barang_retur_ditolak_yang_dititip_di_gudang_tidak_masuk_stok(klien, kepala_admin, db, dunia, mesin, retur):      # noqa: F811
    """Returnya ditolak di jalan, barangnya diterima dulu di gudang, servernya mati: diteruskan tanpa menjadikannya stok kita."""
    async def siapkan():
        c = await retur()
        await ambil(klien, kepala_admin, c["id"], c["roll"])
        assert (await tolak(klien, kepala_admin, c["id"])).status_code == 200
        return c

    async def aksi(c):
        return await klien.post(f"/api/sales-returns/{c['id']}/journey/scan", headers=kepala_admin, json={
            "stage": "received", "codes": c["roll"], "warehouse_id": dunia["gdj"]})

    async def lihat_titipan(db, rid):
        d = await db.sales_returns.find_one({"id": rid})
        rolls = await db.inventory_rolls.find({"$or": [{"id": {"$in": list(d["roll_locations"])}}, {"return_intake.return_id": rid}]}).to_list(9)
        return {"pindai": sum(e["stage"] == "received" for e in d["journey_events"]), "roll": sorted(r["status"] for r in rolls),
                "kabar": len(await kabar(db, d["number"], "tiba di")),
                "niat": await db.niat_transaksi.count_documents({"doc_id": rid, "gl_status": {"$in": ["pending", "failed"]}})}
    await tiap_titik(db, mesin, siapkan, aksi, disapu, lihat=lihat_titipan, minimal=3)


# ═══ Kabar ═══════════════════════════════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("tahap", ["received", "arrived"])
async def test_G6C4_pindai_yang_diteruskan_tetap_berkabar_satu_kali(klien, kepala_admin, db, dunia, mesin, retur, tahap):      # noqa: F811
    async def siapkan():
        c = await retur()
        await ambil(klien, kepala_admin, c["id"], c["roll"])
        if tahap == "arrived":
            await pindai(klien, kepala_admin, c["id"], "received", c["roll"], dunia["rcm"])
            await pindai(klien, kepala_admin, c["id"], "dispatched", c["roll"], dunia["rcm"], to_warehouse_id=dunia["gdj"])
        return c

    async def aksi(c):
        return await klien.post(f"/api/sales-returns/{c['id']}/journey/scan", headers=kepala_admin, json={
            "stage": tahap, "codes": c["roll"], "warehouse_id": dunia["gdj"]})

    async def lihat_kabar(db, rid):
        d = await db.sales_returns.find_one({"id": rid})
        gudang = (await db.warehouses.find_one({"id": dunia["gdj"]}))["name"]
        return {"pindai": sum(e["stage"] == tahap for e in d["journey_events"]), "kabar": len(await kabar(db, d["number"], f"tiba di {gudang}"))}
    await tiap_titik(db, mesin, siapkan, aksi, disapu, tiap=3, lihat=lihat_kabar)


# ═══ Tahanan ═════════════════════════════════════════════════════════════════════════════════════════════════════════
async def test_G6C4_retur_yang_rollnya_ditahan_tetap_ikut_alurnya(klien, kepala_admin, db, dunia, retur):      # noqa: F811
    """Roll retur yang ditahan di gudang tetap karantina retur: ikut pindah gudang, dinilai saat uangnya diproses, dan tidak
    menjadi Tersedia."""
    c = await retur(diterima=True)
    await rh.pasang(c["roll"][0], rh.GUDANG, "Kemasan basah", UJI)
    await pindai(klien, kepala_admin, c["id"], "dispatched", c["roll"], dunia["rcm"], to_warehouse_id=dunia["gdj"])
    await pindai(klien, kepala_admin, c["id"], "arrived", c["roll"], dunia["gdj"])
    u = await proses_uang(klien, kepala_admin, c["id"], dict.fromkeys(c["roll"], "store_credit"))
    assert u.status_code == 200, u.text
    rolls = {r["id"]: r async for r in db.inventory_rolls.find({"$or": [{"id": {"$in": c["roll"]}}, {"return_intake.return_id": c["id"]}]})}
    assert len(rolls) == 2, [(r["roll_no"], r["status"]) for r in rolls.values()]
    a, b = (rolls[i] for i in c["roll"])
    assert (a["status"], b["status"]) == ("blocked", "quarantine")
    assert a["warehouse_id"] == b["warehouse_id"] == dunia["gdj"]
    assert a["return_intake"]["state"] == b["return_intake"]["state"] == "valued" and a["unit_cost"] == b["unit_cost"] > 0
    assert not await db.return_transit_values.count_documents({"return_id": c["id"], "status": "open"})
    await rh.lepas(a["id"], [rh.GUDANG], "sudah kering", UJI)
    assert (await db.inventory_rolls.find_one({"id": a["id"]}))["status"] == "quarantine"


async def test_G6C4_retur_ditolak_roll_ditahannya_ikut_kembali(klien, kepala_admin, db, retur):
    c = await retur(diterima=True)
    await rh.pasang(c["roll"][0], rh.GUDANG, "Kemasan basah", UJI)
    assert (await tolak(klien, kepala_admin, c["id"])).status_code == 200
    rolls = await db.inventory_rolls.find({"id": {"$in": c["roll"]}}).to_list(5)
    assert [r["status"] for r in rolls] == ["delivered"] * 2, [(r["roll_no"], r["status"]) for r in rolls]
    assert not [r for r in rolls if rh.aktif(r)]


async def test_G6C4_roll_pengganti_ditahan_tidak_kembali_tersedia(klien, h_sales, kepala_admin, db, dunia):      # noqa: F811
    """Roll pesanan pengganti ditahan gudang: rollnya mendarat di Ditahan dan pesanannya langsung memakai roll lain (aturan G3-C putaran 5;
    dulu tetap dipesan sampai penggantinya batal). Penggantinya dibatalkan: yang ditahan tetap Ditahan, pengganti berikutnya tidak memakainya."""
    from services.roll_service import rebuild_balance
    asal = await db.inventory_rolls.find_one({"id": dunia["rolls"]["RX"]["id"]}, {"_id": 0})
    await db.inventory_rolls.insert_many([{**asal, "id": uid("roll"), "roll_no": uid("STOK"), "status": "available", "length": 40.0, "length_initial": 40.0,
                                           "length_remaining": 40.0, "warehouse_id": dunia["gdj"]} for _ in range(2)])
    await rebuild_balance(dunia["produk"], dunia["gdj"], KSC)
    so = await pesanan(db, dunia, bayar=1, panjang=(40.0,))
    [r] = await buat_qc2(klien, h_sales, dunia, [{"kode": so["kode"][0]}])
    await setujui(klien, kepala_admin, r["id"])
    assert (await proses_uang(klien, kepala_admin, r["id"], {so["roll"][0]: "exchange"})).status_code == 200

    async def ganti():
        g = await klien.post(f"/api/sales-returns/{r['id']}/replacement-order", headers=kepala_admin,
                             json={"items": [{"product_id": dunia["produk"], "qty_yard": 40}]})
        assert g.status_code == 200, g.text
        sid = g.json()["order"]["id"]
        return sid, await db.inventory_rolls.find_one({"reserved_ref.id": sid}, {"_id": 0})
    sid, roll = await ganti()
    await rh.pasang(roll["id"], rh.GUDANG, "Label meragukan", UJI)
    assert (await db.inventory_rolls.find_one({"id": roll["id"]}))["status"] == "blocked"
    kini = await db.inventory_rolls.find({"reserved_ref.id": sid}, {"_id": 0}).to_list(5)
    assert len(kini) == 1 and kini[0]["id"] != roll["id"] and kini[0]["status"] == "reserved"
    b = await klien.post(f"/api/sales-orders/{sid}/cancel", headers=kepala_admin, json={"reason": "salah pilih"})
    assert b.status_code == 200, b.text
    assert (await db.inventory_rolls.find_one({"id": roll["id"]}))["status"] == "blocked"
    _, lain = await ganti()
    assert lain["id"] != roll["id"] and lain["status"] == "reserved"
