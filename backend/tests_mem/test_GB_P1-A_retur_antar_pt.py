"""P1-A (IC1) — retur antar-PT: rollnya ditahan sejak disetujui, bisa diganti, dan returnya bisa dibatalkan selama barangnya
belum berangkat.

Dulu "Setujui" menerbitkan jurnal di dua buku tanpa menahan roll apa pun. Roll yang diretur tetap bisa dijual, lalu returnya
buntu: tugas gudang ditolak ("roll tidak tersedia"), batal ditolak ("jurnalnya sudah hidup"), dan hutang antar-PT terlanjur turun.
Hitung tangan: transaksi 100 m × Rp 50.000 = 5.000.000, retur 100 m (dua roll 60 + 40).
Versi proses mati + MongoDB asli: `scripts/uji_mati/antar_pt.py retur|retur_ganti|retur_batal` dan `balapan_retur.py`.
"""
from __future__ import annotations

import asyncio

import pytest

from core_utils import now_iso
from pembantu import AKTOR_UJI, saldo_akun
from test_GB_G1F_antar_pt import KANDA, KSC, _pasangan, _retur
from test_GB_G7T_titik_mati import Mati, _tuakan, mesin_mati  # noqa: F401

pytestmark = pytest.mark.anyio

JT = 1_000_000
GUDANG = "wh_p1a"


def _roll(rid, qty, pid="prd_g1f", **k):
    return {"id": rid, "roll_no": rid.upper(), "product_id": pid, "owner_entity_id": KANDA, "warehouse_id": GUDANG, "status": "available",
            "length_initial": qty, "length_remaining": qty, "length_reserved": 0, "unit": "meter", "lot": "L1", "lot_id": "",
            "unit_cost": 50_000, "base_unit_cost": 50_000, "grade": "A", "stage": "finished", "reserved_ref": None,
            "cost_basis": {"previous_unit_cost": 30_000}, "created_at": now_iso(), **k}


async def _siap(db, p, *, pilih=True, status="invoiced", draf=1):
    """Transaksi antar-PT 100 m yang barangnya sudah berpindah dan berjurnal, dua roll di PT pembeli, dan draf returnya."""
    from services import interco_service as ics
    if not await db.warehouses.find_one({"id": GUDANG}):
        await db.warehouses.insert_one({"id": GUDANG, "name": "Gudang P1A", "code": "GP1A", "is_active": True, "scope": "shared"})
        await db.products.insert_one({"id": "prd_g1f", "sku": "KAIN-G1F", "name": "Kain G1F", "base_uom": "meter", "status": "active"})
    await db.interco_transactions.insert_many(_pasangan(p, status=status))
    if status == "invoiced":
        await db.interco_transactions.update_many({"pair_id": p}, {"$set": {"invoiced_at": now_iso()}})
    await ics.repost_gl(p, "uji")
    await db.warehouse_transfers.insert_one({"id": f"trn_{p}", "code": f"TRF-{p}", "interco_pair_id": p, "status": "completed", "items": []})
    await db.inventory_rolls.insert_many([_roll(f"{p}_r1", 60), _roll(f"{p}_r2", 40)])
    for i in range(1, draf + 1):
        rows = _retur(f"{p}_{i}", p)
        for d in rows:
            if pilih:
                d["items"][0].update(roll_ids=[f"{p}_r1", f"{p}_r2"], roll_qtys={f"{p}_r1": 60, f"{p}_r2": 40})
        await db.interco_returns.insert_many(rows)
    return f"{p}_1"


def _pengirim(h):
    """Barang retur dikirim PT pembeli: keputusan tugas gudangnya di PT itu."""
    return {**h, "X-Entity-Id": KANDA}


async def _ret(db, rp, peran="ret"):
    return await db.interco_returns.find_one({"id": f"{rp}_{peran}"}, {"_id": 0})


async def _rolls(db, p):
    return {r["id"]: (r["status"], (r.get("reserved_ref") or {}).get("id")) async for r in db.inventory_rolls.find({"id": {"$regex": f"^{p}_r"}})}


async def _asal(db, p):
    return await db.interco_transactions.find_one({"id": f"{p}_s"}, {"_id": 0})


async def _jurnal(db, rp):
    return sorted([j["source_id"].split(":", 1)[1] async for j in db.journal_entries.find(
        {"source_type": "interco_return", "source_id": {"$regex": f"^{rp}:"}, "status": {"$ne": "void"}})])


async def _tanpa_kunci(db):
    for c in ("interco_returns", "interco_transactions", "warehouse_transfers"):
        assert not await db[c].count_documents({"saga_lock": {"$exists": True}}), c


# ── setuju menahan roll ──────────────────────────────────────────────────────────────────────────
async def test_setuju_menahan_roll_yang_diretur(aplikasi, db, klien, kepala_admin):
    from fastapi import HTTPException

    from services import roll_service as rs
    rp = await _siap(db, "ta")
    r = await klien.post(f"/api/interco/returns/{rp}_ret/approve", headers=kepala_admin, json={"note": ""})
    assert r.status_code == 200, r.text
    d = await _ret(db, rp)
    assert d["status"] == "approved" and d["tahanan_transfer_id"]
    assert await _rolls(db, "ta") == {f"ta_r{i}": ("reserved", d["tahanan_transfer_id"]) for i in (1, 2)}
    assert (await _ret(db, rp, "rcv"))["tahanan_transfer_id"] == d["tahanan_transfer_id"]
    with pytest.raises(HTTPException):   # tidak bisa diambil pesanan atau pindahan lain
        await rs.allocate_and_reserve_rolls("prd_g1f", 10, "Jakarta", KANDA, "so_lain")
    with pytest.raises(HTTPException):
        await rs.reserve_rolls_for_transfer("prd_g1f", KANDA, 60, "trn_lain", roll_ids=["ta_r1"])


async def test_setuju_tanpa_roll_pilihan_menahan_dan_mencatat_rollnya(aplikasi, db):
    from services import interco_return_service as icret
    rp = await _siap(db, "tb", pilih=False)
    await db.inventory_rolls.update_many({"id": {"$not": {"$regex": "^tb_"}}}, {"$set": {"status": "sold"}})
    await icret.approve(f"{rp}_ret", AKTOR_UJI)
    it = (await _ret(db, rp))["items"][0]
    assert sorted(it["roll_ids"]) == ["tb_r1", "tb_r2"] and it["roll_qtys"] == {"tb_r1": 60, "tb_r2": 40}


async def test_setuju_ditolak_bila_roll_sudah_dipakai(aplikasi, db, klien, kepala_admin):
    rp = await _siap(db, "tc")
    await db.inventory_rolls.update_one({"id": "tc_r2"}, {"$set": {"status": "delivered"}})
    r = await klien.post(f"/api/interco/returns/{rp}_ret/approve", headers=kepala_admin, json={"note": ""})
    assert r.status_code == 409 and "TC_R2" in r.text and "anti roll" in r.text, r.text
    assert (await _ret(db, rp))["status"] == "draft" and await _jurnal(db, rp) == []
    assert (await _rolls(db, "tc"))["tc_r1"] == ("available", None)   # yang sempat ditahan dilepas lagi
    assert not (await _asal(db, "tc")).get("returned_amount")
    await _tanpa_kunci(db)


async def test_tugas_gudang_memakai_roll_yang_ditahan_sampai_tiba(aplikasi, db, klien, kepala_admin):
    from services import interco_return_service as icret
    rp = await _siap(db, "td")
    await icret.approve(f"{rp}_ret", AKTOR_UJI)
    tahan = (await _ret(db, rp))["tahanan_transfer_id"]
    r = await klien.post(f"/api/interco/returns/{rp}_ret/warehouse-task", headers=kepala_admin, json={"note": ""})
    assert r.status_code == 200 and r.json()["id"] == tahan, r.text
    assert sorted(x["roll_id"] for x in r.json()["items"][0]["rolls"]) == ["td_r1", "td_r2"]
    r = await klien.post(f"/api/transfers/{tahan}/approve", headers=_pengirim(kepala_admin),
                         json={"approved_by": "u", "rule_exception_reason": "uji retur antar-PT"})
    assert r.status_code == 200, r.text
    assert (await _ret(db, rp))["status"] == "completed"
    assert {x["owner_entity_id"] async for x in db.inventory_rolls.find({"id": {"$regex": "^td_r"}})} == {KSC}
    r = await klien.post(f"/api/interco/returns/{rp}_ret/cancel", headers=kepala_admin, json={"reason": "terlambat batal"})
    assert r.status_code == 400 and "sudah kembali" in r.text, r.text


async def test_kain_bs_yang_kembali_tetap_bernilai_turun(aplikasi, db, klien, kepala_admin):
    """PP-17 (PG-824) — roll 60 m sudah diturunkan menjadi BS di PT pembeli. Kembali ke penjual: masuk 60 × 30.000 lalu turun lagi 1.800.000 di
    pembukuan penjual; roll 40 m yang bagus kembali 30.000 per meter. Dulu yang BS bernilai penuh lagi dan bertanda sudah turun."""
    from services import interco_return_service as icret
    from services.bs_nilai import saringan_bs_bernilai
    rp = await _siap(db, "bs")
    await db.inventory_rolls.update_one({"id": "bs_r1"}, {"$set": {"grade": "BS", "unit_cost": 0, "base_unit_cost": 0, "bs_nilai": {"alasan": "turun_mutu", "doc_id": "bspn_pembeli"}}})
    await icret.approve(f"{rp}_ret", AKTOR_UJI)
    tugas = (await _ret(db, rp))["tahanan_transfer_id"]
    assert (await klien.post(f"/api/interco/returns/{rp}_ret/warehouse-task", headers=kepala_admin, json={"note": ""})).status_code == 200
    r = await klien.post(f"/api/transfers/{tugas}/approve", headers=_pengirim(kepala_admin), json={"approved_by": "u", "rule_exception_reason": "uji BS kembali"})
    assert r.status_code == 200, r.text
    x = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": ["bs_r1", "bs_r2"]}}, {"_id": 0})}
    assert [(x[i]["owner_entity_id"], x[i]["unit_cost"]) for i in ("bs_r1", "bs_r2")] == [(KSC, 0), (KSC, 30_000)]
    turun, = [t async for t in db.bs_penurunan_nilai.find({"roll_id": "bs_r1"}, {"_id": 0})]
    assert (turun["entity_id"], turun["selisih"], turun["gl_status"], x["bs_r1"]["bs_nilai"]["doc_id"]) == (KSC, 1_800_000, "posted", turun["id"])
    assert not await db.inventory_rolls.count_documents({**saringan_bs_bernilai([KSC]), "id": "bs_r1"})


async def test_tugas_gudang_ditolak_rollnya_ditahan_lagi(aplikasi, db, klien, kepala_admin):
    from services import interco_return_service as icret
    rp = await _siap(db, "te")
    await icret.approve(f"{rp}_ret", AKTOR_UJI)
    t1 = (await icret.create_warehouse_task(f"{rp}_ret", "Finance"))["id"]
    r = await klien.post(f"/api/transfers/{t1}/reject", headers=_pengirim(kepala_admin), json={"rejected_by": "u", "reason": "tempatnya penuh"})
    assert r.status_code == 200, r.text
    d = await _ret(db, rp)
    assert d["warehouse_transfer_status"] == "rejected" and d["tahanan_transfer_id"] not in ("", t1)
    assert set((await _rolls(db, "te")).values()) == {("reserved", d["tahanan_transfer_id"])}
    t2 = await icret.create_warehouse_task(f"{rp}_ret", "Finance")   # dulu tombolnya hilang dan rollnya bebas dijual
    assert t2["id"] == d["tahanan_transfer_id"] and len(t2["items"][0]["rolls"]) == 2


async def test_server_mati_sesudah_tugas_ditolak_rollnya_tetap_ditahan_lagi(aplikasi, db):
    """Tugasnya sudah tercatat ditolak dan rollnya lepas, tetapi servernya mati sebelum menahan lagi: penyapu yang menahannya, sekali."""
    from datetime import datetime, timedelta, timezone

    from services import interco_return_service as icret
    from services import niat
    from services.roll_service import release_transfer_rolls
    rp = await _siap(db, "tm")
    await icret.approve(f"{rp}_ret", AKTOR_UJI)
    t1 = (await icret.create_warehouse_task(f"{rp}_ret", "Finance"))["id"]
    await release_transfer_rolls(t1)
    lalu = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()
    await db.warehouse_transfers.update_one({"id": t1}, {"$set": {"status": "rejected", "updated_at": lalu}})
    assert (await niat.sapu())["retur_antar_pt_ditahan_lagi"] == 1
    d = await _ret(db, rp)
    assert d["warehouse_transfer_status"] == "rejected" and d["tahanan_transfer_id"] not in ("", t1)
    assert set((await _rolls(db, "tm")).values()) == {("reserved", d["tahanan_transfer_id"])}
    assert (await niat.sapu())["retur_antar_pt_ditahan_lagi"] == 0      # putaran berikutnya tidak menahan ulang


# ── ganti roll ───────────────────────────────────────────────────────────────────────────────────
async def _ganti(klien, h, rp, ids):
    return await klien.post(f"/api/interco/returns/{rp}_ret/ganti-roll", headers=h, json={"items": [{"product_id": "prd_g1f", "roll_ids": ids}]})


async def test_ganti_roll_sesudah_disetujui(aplikasi, db, klien, kepala_admin):
    from services import interco_return_service as icret
    rp = await _siap(db, "ga")
    await db.inventory_rolls.insert_many([_roll("ga_r3", 45)])
    await icret.approve(f"{rp}_ret", AKTOR_UJI)
    t1 = (await icret.create_warehouse_task(f"{rp}_ret", "Finance"))["id"]
    r = await _ganti(klien, kepala_admin, rp, ["ga_r1", "ga_r3"])
    assert r.status_code == 200, r.text
    d = await _ret(db, rp)
    rl = await _rolls(db, "ga")
    assert rl["ga_r1"] == ("reserved", d["tahanan_transfer_id"]) and rl["ga_r2"] == ("available", None)
    assert sum(x["length"] for x in d["tahanan_rolls"]) == 100   # 60 + 40 potongan dari roll 45
    assert (await db.warehouse_transfers.find_one({"id": t1}))["status"] == "cancelled" and d["tahanan_transfer_id"] != t1
    assert await _jurnal(db, rp) == ["buyer", "seller"] and (await _asal(db, "ga"))["returned_amount"] == 5 * JT
    t2 = await icret.create_warehouse_task(f"{rp}_ret", "Finance")
    assert t2["id"] == d["tahanan_transfer_id"] and sum(x["length"] for x in t2["items"][0]["rolls"]) == 100
    await _tanpa_kunci(db)


async def test_ganti_roll_yang_gagal_tidak_mengubah_apa_pun(aplikasi, db, klien, kepala_admin):
    from services import interco_return_service as icret
    rp = await _siap(db, "gb")
    await db.inventory_rolls.insert_many([_roll("gb_r3", 45, status="delivered"), _roll("gb_r4", 10)])
    await icret.approve(f"{rp}_ret", AKTOR_UJI)
    t1 = (await icret.create_warehouse_task(f"{rp}_ret", "Finance"))["id"]
    sebelum = await _rolls(db, "gb")
    for ids, kata in ((["gb_r1", "gb_r3"], "GB_R3"), (["gb_r1", "gb_r4"], "70"), ([], "ilih"), (["gb_r1", "gb_r2", "gb_r4"], "sudah cukup")):
        r = await _ganti(klien, kepala_admin, rp, ids)
        assert r.status_code in (400, 409) and kata in r.text, (ids, r.text)
        assert await _rolls(db, "gb") == sebelum
        assert (await db.warehouse_transfers.find_one({"id": t1}))["status"] == "waiting_approval"
    await _tanpa_kunci(db)


async def _buntu(db, p):
    """Keadaan lama: disetujui tanpa menahan roll, lalu salah satu rollnya terjual."""
    from services import interco_return_service as icret
    rp = await _siap(db, p)
    await icret.approve(f"{rp}_ret", AKTOR_UJI)
    await db.inventory_rolls.update_many({"id": {"$regex": f"^{p}_r"}}, {"$set": {"status": "available", "reserved_ref": None}})
    await db.inventory_rolls.update_one({"id": f"{p}_r2"}, {"$set": {"status": "delivered"}})
    await db.interco_returns.update_many({"return_pair_id": rp}, {"$unset": {"tahanan_transfer_id": "", "tahanan_rolls": ""}})
    return rp


async def test_dokumen_lama_buntu_selesai_dengan_ganti_roll(aplikasi, db, klien, kepala_admin):
    rp = await _buntu(db, "gc")
    r = await klien.post(f"/api/interco/returns/{rp}_ret/warehouse-task", headers=kepala_admin, json={"note": ""})
    assert r.status_code in (400, 409) and "GC_R2" in r.text and "anti roll" in r.text, r.text
    await db.inventory_rolls.insert_one(_roll("gc_r3", 40))
    r = await _ganti(klien, kepala_admin, rp, ["gc_r1", "gc_r3"])
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/interco/returns/{rp}_ret/warehouse-task", headers=kepala_admin, json={"note": ""})
    assert r.status_code == 200, r.text


# ── batal sesudah disetujui ─────────────────────────────────────────────────────────────────────
async def _saldo():
    return [round(await saldo_akun(a, e), 2) for a, e in (("1-1250", KSC), ("4-1000", KSC), ("2-1250", KANDA), ("1-1310", KANDA))]


async def _batal(klien, h, rp, alasan="barangnya jadi dipakai"):
    return await klien.post(f"/api/interco/returns/{rp}_ret/cancel", headers=h, json={"reason": alasan})


async def test_batal_sesudah_disetujui_membalik_dua_buku_dan_melepas_roll(aplikasi, db, klien, kepala_admin):
    from services import interco_return_service as icret
    rp = await _siap(db, "ba")
    awal = await _saldo()
    await icret.approve(f"{rp}_ret", AKTOR_UJI)
    assert (await _asal(db, "ba"))["status"] == "returned" and await _saldo() != awal
    t = (await icret.create_warehouse_task(f"{rp}_ret", "Finance"))["id"]
    r = await _batal(klien, kepala_admin, rp)
    assert r.status_code == 200, r.text
    assert await _saldo() == awal
    assert await _jurnal(db, rp) == ["buyer", "buyer:reversal", "seller", "seller:reversal"]
    for peran in ("ret", "rcv"):
        d = await _ret(db, rp, peran)
        assert (d["status"], d["gl_status_batal"], d["warehouse_transfer_status"], d["cancel_reason"]) == (
            "cancelled", "posted", "cancelled", "barangnya jadi dipakai")
    assert (await db.warehouse_transfers.find_one({"id": t}))["status"] == "cancelled"
    assert set((await _rolls(db, "ba")).values()) == {("available", None)}
    o = await _asal(db, "ba")
    assert (o["status"], o["returned_amount"], o["returned_qty"]) == ("invoiced", 0, 0)
    await _tanpa_kunci(db)
    assert (await _batal(klien, kepala_admin, rp)).status_code == 400   # sekali saja


async def test_dokumen_lama_buntu_selesai_dengan_batal(aplikasi, db, klien, kepala_admin):
    rp = await _buntu(db, "bb")
    r = await _batal(klien, kepala_admin, rp)
    assert r.status_code == 200, r.text
    assert (await _rolls(db, "bb"))["bb_r2"][0] == "delivered" and (await _asal(db, "bb"))["returned_amount"] == 0


async def test_batal_ditolak_selagi_gudang_memproses(aplikasi, db, klien, kepala_admin):
    from services import interco_return_service as icret
    rp = await _siap(db, "bc")
    await icret.approve(f"{rp}_ret", AKTOR_UJI)
    t = (await icret.create_warehouse_task(f"{rp}_ret", "Finance"))["id"]
    await db.warehouse_transfers.update_one({"id": t}, {"$set": {"saga_lock": {"action": "transfer_approve", "token": "x", "started_at": now_iso()}}})
    r = await _batal(klien, kepala_admin, rp)
    assert r.status_code == 409 and "gudang" in r.text, r.text
    assert (await _ret(db, rp))["status"] == "approved" and await _jurnal(db, rp) == ["buyer", "seller"]
    await db.warehouse_transfers.update_one({"id": t}, {"$unset": {"saga_lock": ""}})


async def test_batal_ditolak_bila_dananya_sudah_dikembalikan(aplikasi, db, klien, kepala_admin):
    from services import interco_return_service as icret
    rp = await _siap(db, "bd")
    await db.interco_transactions.update_many({"pair_id": "bd"}, {"$set": {"settled_amount": 5 * JT, "status": "settled"}})
    await icret.approve(f"{rp}_ret", AKTOR_UJI)
    await db.interco_transactions.update_many({"pair_id": "bd"}, {"$set": {"refund_paid": 5 * JT}})
    r = await _batal(klien, kepala_admin, rp)
    assert r.status_code == 409 and "dikembalikan" in r.text, r.text
    await db.interco_transactions.update_many({"pair_id": "bd"}, {"$set": {"refund_paid": 0}})
    assert (await _batal(klien, kepala_admin, rp)).status_code == 200
    o = await _asal(db, "bd")
    assert (o["status"], o["refund_due"]) == ("settled", 0)


async def test_batal_ditolak_sebelum_apa_pun_bila_bulannya_ditutup(aplikasi, db, klien, kepala_admin, paksa_jurnal_gagal):
    from services import interco_return_service as icret
    rp = await _siap(db, "be")
    await icret.approve(f"{rp}_ret", AKTOR_UJI)
    async with paksa_jurnal_gagal("akun", entity_id=KANDA, kode_akun="1-1310"):
        r = await _batal(klien, kepala_admin, rp)
    assert r.status_code == 409, r.text
    assert (await _ret(db, rp))["status"] == "approved" and {s for s, _ in (await _rolls(db, "be")).values()} == {"reserved"}


async def test_batal_jurnal_pembalik_gagal_bisa_diulang(aplikasi, db, klien, kepala_admin, paksa_jurnal_gagal):
    from services import interco_return_service as icret
    rp = await _siap(db, "bf")
    awal = await _saldo()
    await icret.approve(f"{rp}_ret", AKTOR_UJI)
    async with paksa_jurnal_gagal("sisip", entity_id=KANDA, source_type="interco_return"):
        r = await _batal(klien, kepala_admin, rp)
    assert r.status_code == 200 and r.json()["warning"], r.text
    hk = {**kepala_admin, "X-Entity-Id": KANDA}
    panel = (await klien.get("/api/finance/posting-failures", headers=hk)).json()
    assert any(i["id"] == f"{rp}_ret" and i["kind"] == "interco_return_cancel" for i in panel["items"]), panel["items"]
    r = await klien.post(f"/api/finance/posting-failures/interco_return_cancel/{rp}_ret/retry", headers=hk)
    assert r.status_code == 200, r.text
    assert await _saldo() == awal and await _jurnal(db, rp) == ["buyer", "buyer:reversal", "seller", "seller:reversal"]


# ── dua orang bersamaan ─────────────────────────────────────────────────────────────────────────
async def test_batal_dan_kirim_bersamaan_satu_yang_lolos(aplikasi, db, klien, kepala_admin):
    from services import interco_return_service as icret
    rp = await _siap(db, "ka")
    await icret.approve(f"{rp}_ret", AKTOR_UJI)
    t = (await icret.create_warehouse_task(f"{rp}_ret", "Finance"))["id"]
    a, b = await asyncio.gather(_batal(klien, kepala_admin, rp), klien.post(
        f"/api/transfers/{t}/approve", headers=_pengirim(kepala_admin), json={"approved_by": "u", "rule_exception_reason": "uji balapan"}))
    assert sorted([a.status_code == 200, b.status_code == 200]) == [False, True], (a.text, b.text)
    d = await _ret(db, rp)
    pemilik = {x["owner_entity_id"] async for x in db.inventory_rolls.find({"id": {"$regex": "^ka_r"}})}
    assert (d["status"], pemilik) == (("cancelled", {KANDA}) if a.status_code == 200 else ("completed", {KSC}))


# ── proses mati ─────────────────────────────────────────────────────────────────────────────────
async def _potret(db, p, rp):
    d, o = await _ret(db, rp), await _asal(db, p)
    t = d.get("tahanan_transfer_id") or ""
    rl = await _rolls(db, p)
    tugas = sorted([x["status"] async for x in db.warehouse_transfers.find({"interco_return_pair_id": rp})])
    return (d["status"], d.get("gl_status"), d.get("gl_status_batal"), await _jurnal(db, rp), o["status"], o.get("returned_amount") or 0,
            sorted((k[len(p):], s, bool(ref) and ref == t) for k, (s, ref) in rl.items()), tugas, d.get("warehouse_transfer_status") or "")


async def _tiap_titik(db, mesin, awalan, siap, aksi):
    from services import niat
    p = f"{awalan}0"
    rp = await siap(p)
    kosong = await _potret(db, p, rp)
    mesin.update(aktif=True, n=0, k=0)
    await aksi(rp, p)
    mesin["aktif"] = False
    n, utuh = mesin["n"], await _potret(db, p, rp)
    assert utuh != kosong and n > 4
    for k in range(1, n + 1):
        p = f"{awalan}{k}"
        rp = await siap(p)
        mesin.update(aktif=True, n=0, k=k)
        try:
            await aksi(rp, p)
        except Mati:
            pass
        mesin.update(aktif=False, k=0)
        await _tuakan(db)
        await niat.sapu()
        hasil = await _potret(db, p, rp)
        assert hasil in (utuh, kosong), (k, hasil, utuh)
        await _tanpa_kunci(db)
        if hasil == kosong:   # orangnya menekan lagi
            await aksi(rp, p)
            assert await _potret(db, p, rp) == utuh, k


async def test_mati_di_tiap_titik_setuju(aplikasi, db, mesin_mati):  # noqa: F811
    from services import interco_return_service as icret
    await _tiap_titik(db, mesin_mati, "ma", lambda p: _siap(db, p), lambda rp, _p: icret.approve(f"{rp}_ret", AKTOR_UJI))


async def _bertugas(db, p):
    from services import interco_return_service as icret
    rp = await _siap(db, p)
    await db.inventory_rolls.insert_one(_roll(f"{p}_r3", 40))
    await icret.approve(f"{rp}_ret", AKTOR_UJI)
    await icret.create_warehouse_task(f"{rp}_ret", "Finance")
    return rp


async def test_mati_di_tiap_titik_batal(aplikasi, db, mesin_mati):  # noqa: F811
    from services import interco_return_service as icret
    await _tiap_titik(db, mesin_mati, "mb", lambda p: _bertugas(db, p), lambda rp, _p: icret.cancel(f"{rp}_ret", "Finance", "uji batal mati"))


async def test_mati_di_tiap_titik_ganti_roll(aplikasi, db, mesin_mati):  # noqa: F811
    """Tugas gudang yang sempat ditutup sebelum prosesnya mati tetap tertutup; rollnya tetap ditahan dan tugasnya tinggal dibuat lagi."""
    from services import interco_return_roll_service as irr
    from services import niat
    for k in range(0, 40):
        p = f"mc{k}"
        rp = await _bertugas(db, p)
        lama = set((await _rolls(db, p)).items())
        mesin_mati.update(aktif=True, n=0, k=k)
        selesai = True
        try:
            await irr.ganti_roll(f"{rp}_ret", [{"product_id": "prd_g1f", "roll_ids": [f"{p}_r1", f"{p}_r3"]}], AKTOR_UJI)
        except Mati:
            selesai = False
        mesin_mati.update(aktif=False, k=0)
        await _tuakan(db)
        await niat.sapu()
        await _tanpa_kunci(db)
        d, rl = await _ret(db, rp), await _rolls(db, p)
        t = d["tahanan_transfer_id"]
        ditahan = {i for i, x in rl.items() if x == ("reserved", t)}
        assert ditahan in ({f"{p}_r1", f"{p}_r3"}, {f"{p}_r1", f"{p}_r2"}), (k, rl, lama)
        assert ditahan == {x["roll_id"] for x in d["tahanan_rolls"]} and [s for s, _ in rl.values()].count("available") == 1, (k, rl)
        hidup = await db.warehouse_transfers.count_documents({"interco_return_pair_id": rp, "status": "waiting_approval"})
        assert (d["warehouse_transfer_status"] == "waiting_approval") == bool(hidup), k
        if not hidup:
            from services import interco_return_service as icret
            assert len((await icret.create_warehouse_task(f"{rp}_ret", "Finance"))["items"][0]["rolls"]) == 2
        if selesai and k:
            break
    assert selesai and k > 5
