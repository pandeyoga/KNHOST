"""PINDAH-1 — pindah gudang yang servernya mati di tengah, dikirim dua kali, atau rollnya lepas dari pesanannya: tidak ada roll yang tertahan tanpa
pindahan, tidak ada pindahan kembar, dan "Selesai" berarti barangnya memang pindah.

Tiap titik mati, dua orang, dan pesanan batal di tiap tahap diuji di MongoDB asli: `scripts/uji_mati/pindah_gudang.py`."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from core_utils import now_iso
from test_GB_G1D_lot import _kain, _masuk

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


class Mati(BaseException):
    """Bukan `Exception`: tidak tertangkap penangan galat mana pun, sama dengan proses yang mati."""


@pytest.fixture
async def s(klien, db, sesi):
    h = await sesi("admin@kainnusantara.id")
    pid = await _kain(db)
    rol = [await _masuk(db, pid, "A", 30) for _ in range(3)]
    tujuan = f"wh_tuju_{uuid.uuid4().hex[:6]}"
    await db.warehouses.insert_one({"id": tujuan, "code": tujuan[-6:], "name": "Gudang Tujuan", "active": True, "is_active": True, "zones": [], "roles": ["storage"],
                                    "sharing_mode": "shared", "entity_ids": [], "created_at": now_iso()})
    asal, ids = rol[0]["warehouse_id"], [r["id"] for r in rol]

    async def buat(kunci="", roll=None, **lain):
        return await klien.post("/api/transfers", headers={**h, **({"Idempotency-Key": kunci} if kunci else {})}, json={
            "source_warehouse_id": asal, "dest_warehouse_id": tujuan, "items": [{"product_id": pid, "qty": 0, "roll_ids": roll or ids[:2]}], "owner_entity_id": KSC, **lain})

    async def status(t, *ke):
        r = None
        for x in ke:
            r = await klien.post(f"/api/transfers/{t}/approve", headers=h, json={"approved_by": "u"}) if x == "approved" else await klien.post(
                f"/api/transfers/{t}/status", headers=h, json={"status": x, "updated_by": "u"})
            if r.status_code != 200:
                return r
        return r

    async def roll():
        return sorted([(ids.index(r["id"]), r["status"], (r.get("reserved_ref") or {}).get("type") or "", bool(r.get("transfer_ref")), "tujuan" if r["warehouse_id"] == tujuan else "asal")
                       async for r in db.inventory_rolls.find({"id": {"$in": ids}})])

    async def saldo():
        return round(sum([float(b.get("available_qty") or 0) async for b in db.inventory_balances.find({"product_id": pid, "warehouse_id": asal})]), 2)

    async def pesanan(*pegang, status_so="confirmed"):
        so = f"so_{uuid.uuid4().hex[:8]}"
        await db.sales_orders.insert_one({"id": so, "number": f"SO/{so[-4:]}", "entity_id": KSC, "customer_name": "Toko", "status": status_so, "items": [], "allocations": [], "backorders": []})
        await db.inventory_rolls.update_many({"id": {"$in": [ids[i] for i in pegang]}}, {"$set": {"status": "committed", "reserved_ref": {"type": "sales_order", "id": so}}})
        return so
    return {"h": h, "pid": pid, "ids": ids, "buat": buat, "status": status, "roll": roll, "saldo": saldo, "pesanan": pesanan, "asal": asal, "tujuan": tujuan}


async def _matikan(monkeypatch, sasaran, nama, kerja, sesudah=False):
    asli = getattr(sasaran, nama)

    async def mati(*a, **kw):
        if sesudah:
            await asli(*a, **kw)
        raise Mati()
    with monkeypatch.context() as m:
        m.setattr(sasaran, nama, mati)
        with pytest.raises(BaseException):
            await kerja()


async def _nyala(db, menit=11):
    lalu = (datetime.now(timezone.utc) - timedelta(minutes=menit)).isoformat()
    await db.niat_transaksi.update_many({"gl_status": "pending"}, {"$set": {"created_at": lalu, "updated_at": lalu}})
    await db.warehouse_transfers.update_many({"saga_lock": {"$exists": True}}, {"$set": {"saga_lock.started_at": lalu}})
    await db.idempotency_keys.update_many({"status": "in_progress"}, {"$set": {"expires_at": datetime.now(timezone.utc)}})


def _titik():
    from services import dual_qty_service, roll_service
    return {"roll ditahan": (roll_service, "reserve_rolls_for_wh_transfer", True), "sebelum dokumennya": (dual_qty_service, "stamp", False)}


@pytest.mark.parametrize("titik", ["roll ditahan", "sebelum dokumennya"])
@pytest.mark.parametrize("cara", ["penyapu", "kunci_sama"])
async def test_mati_saat_dibuat_menghasilkan_satu_pindahan(db, s, monkeypatch, titik, cara):
    from services import niat
    sasaran, nama, sesudah = _titik()[titik]
    kunci = f"trf-{s['pid']}"
    await _matikan(monkeypatch, sasaran, nama, lambda: s["buat"](kunci), sesudah)
    assert (await s["roll"]())[0][1:3] == ("reserved", "wh_transfer") and not await db.warehouse_transfers.count_documents({"items.product_id": s["pid"]})
    await _nyala(db)
    if cara == "penyapu":
        await niat.sapu()
    for _ in range(2):                    # pertama: "terputus, periksa dulu"; kedua: dijawab dengan pindahan yang sama
        r = await s["buat"](kunci)
    assert r.status_code == 200, r.text
    [t] = await db.warehouse_transfers.find({"items.product_id": s["pid"]}, {"_id": 0}).to_list(None)
    assert r.json()["id"] == t["id"] and [x["roll_id"] for x in t["items"][0]["rolls"]] == s["ids"][:2]
    assert {(r_.get("reserved_ref") or {}).get("id") async for r_ in db.inventory_rolls.find({"id": {"$in": s["ids"][:2]}})} == {t["id"]} and await s["saldo"]() == 30


async def test_barang_yang_sama_dua_baris_tidak_ditahan_berlebih(db, s, monkeypatch):
    from services import niat, roll_service
    asli, n = roll_service.reserve_rolls_for_wh_transfer, {"n": 0}

    async def mati_sesudah_dua(*a, **kw):
        out = await asli(*a, **kw)
        n["n"] += 1
        if n["n"] == 2:
            raise Mati()
        return out
    with monkeypatch.context() as m:
        m.setattr(roll_service, "reserve_rolls_for_wh_transfer", mati_sesudah_dua)
        with pytest.raises(BaseException):
            await s["buat"](items=[{"product_id": s["pid"], "qty": 30}, {"product_id": s["pid"], "qty": 30}])
    await _nyala(db)
    await niat.sapu()
    [t] = await db.warehouse_transfers.find({"items.product_id": s["pid"]}, {"_id": 0}).to_list(None)
    assert [len(i["rolls"]) for i in t["items"]] == [1, 1] and len({x["roll_id"] for i in t["items"] for x in i["rolls"]}) == 2
    assert [x[1] for x in await s["roll"]()].count("reserved") == 2 and await s["saldo"]() == 30


async def test_rollnya_keburu_dipakai_semuanya_dilepas(db, s, monkeypatch):
    """Diteruskan tetapi sudah tidak mungkin: tidak ada pindahan setengah jadi, tidak ada roll tertahan, dan penyapu tidak menyebutnya sisa."""
    from services import niat, roll_state
    asli, n = roll_state.transition, {"n": 0}

    async def mati_sesudah_satu(*a, **kw):
        n["n"] += 1
        if n["n"] == 2:
            raise Mati()
        return await asli(*a, **kw)
    with monkeypatch.context() as m:
        m.setattr(roll_state, "transition", mati_sesudah_satu)
        with pytest.raises(BaseException):
            await s["buat"]()
    satu = [i for i, st, *_ in await s["roll"]() if st == "reserved"]
    lain = next(i for i in (0, 1) if i not in satu)
    await s["pesanan"](lain)
    await _nyala(db)
    assert not [x for x in (await niat.sapu())["sisa"] if x["jenis"] == "niat_transaksi"]
    assert [x[1] for x in await s["roll"]() if x[0] in satu] == ["available"] and not await db.warehouse_transfers.count_documents({"items.product_id": s["pid"]})
    assert not await db.niat_transaksi.count_documents({"jenis": "buat_pindah", "gl_status": {"$in": ["pending", "failed"]}})


async def test_dikirim_dua_kali_satu_pindahan_dan_yang_baru_tetap_baru(db, s):
    a, b = await s["buat"]("k1"), await s["buat"]("k1")
    assert a.status_code == b.status_code == 200 and a.json()["id"] == b.json()["id"]
    c = await s["buat"]("k2", roll=s["ids"][2:])
    assert c.status_code == 200 and c.json()["id"] != a.json()["id"]
    assert await db.warehouse_transfers.count_documents({"items.product_id": s["pid"]}) == 2


async def test_pesanan_batal_sebelum_dikirim_tidak_selesai_kosong(klien, db, s):
    so = await s["pesanan"](0, 1)
    t = (await s["buat"](sales_order_id=so)).json()
    assert [x[3] for x in await s["roll"]()] == [True, True, False]
    await s["status"](t["id"], "approved", "picking")
    await db.sales_orders.update_one({"id": so}, {"$set": {"status": "cancelled"}})
    await db.inventory_rolls.update_many({"reserved_ref.id": so}, {"$set": {"status": "available", "reserved_ref": None}})
    r = await s["status"](t["id"], "staging")
    assert r.status_code == 409 and "dibatalkan" in r.json()["detail"]["message"] and "Batalkan pindahannya" in r.text, r.text
    r = await klien.delete(f"/api/transfers/{t['id']}", headers=s["h"], params={"reason": "pesanannya batal"})
    assert r.status_code == 200 and [x[1:4] for x in await s["roll"]()] == [("available", "", False)] * 3


async def test_yang_lepas_keluar_dari_dokumen_saat_dikirim(db, s):
    so = await s["pesanan"](0)
    t = (await s["buat"](sales_order_id=so, roll=s["ids"][:2])).json()
    await s["status"](t["id"], "approved", "picking", "staging")
    await db.sales_orders.update_one({"id": so}, {"$set": {"status": "cancelled"}})
    await db.inventory_rolls.update_many({"reserved_ref.id": so}, {"$set": {"status": "available", "reserved_ref": None}})
    r = await s["status"](t["id"], "dispatched")
    assert r.status_code == 200, r.text
    d = r.json()
    assert [x["roll_id"] for i in d["items"] for x in i["rolls"]] == [s["ids"][1]] == d["items"][0]["roll_ids"] and d["items"][0]["qty"] == 30
    assert d["roll_lepas"][0]["roll_id"] == s["ids"][0] and "dibatalkan" in d["roll_lepas"][0]["sebab"]
    assert [x[1] for x in await s["roll"]()] == ["available", "in_transit_transfer", "available"]


async def test_batal_pindah_roll_pesanan_tidak_meninggalkan_tanda(klien, db, s):
    so = await s["pesanan"](0, 1)
    t = (await s["buat"](sales_order_id=so)).json()
    await klien.delete(f"/api/transfers/{t['id']}", headers=s["h"], params={"reason": "salah gudang"})
    assert (await s["roll"]())[:2] == [(0, "committed", "sales_order", False, "asal"), (1, "committed", "sales_order", False, "asal")], "cadangan pesanannya tetap"


async def test_roll_yang_tidak_tiba_dikembalikan_lalu_server_mati(klien, db, s, monkeypatch):
    from services import niat, transfer_receipt_service as trs
    so = await s["pesanan"](0, 1)
    t = (await s["buat"](sales_order_id=so)).json()
    await s["status"](t["id"], "approved", "picking", "staging", "dispatched")
    lapor = lambda: klien.post(f"/api/transfers/{t['id']}/exceptions", headers=s["h"], json={"kind": "missing", "roll_id": s["ids"][0], "reason": "tidak ada di truk"})    # noqa: E731
    e = (await lapor()).json()["exception"]["id"]
    alamat = f"/api/transfers/{t['id']}/exceptions/{e}/resolve"
    await _matikan(monkeypatch, trs, "_mutasi", lambda: klien.post(alamat, headers=s["h"], json={"action": "return_to_source", "reason": "ketemu di rak asal"}))
    await _nyala(db)
    await niat.sapu()
    d = await db.warehouse_transfers.find_one({"id": t["id"]}, {"_id": 0})
    assert "saga_lock" not in d and d["exceptions"][0]["status"] == "resolved"
    assert (await s["roll"]())[0] == (0, "committed", "sales_order", False, "asal"), "roll pesanan yang sudah dilepas ke gudang tidak turun menjadi reserved"
    assert await db.inventory_movements.count_documents({"roll_id": s["ids"][0], "movement_type": "transfer_cancelled"}) == 1


async def test_daftar_roll_tertahan_hanya_yang_tanpa_pindahan(db, s):
    """Dipakai skrip cek data: roll yang pindahannya hidup, atau yang baru saja ditahan, tidak disebut."""
    from services import pindah_gudang
    lama = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()
    t = (await s["buat"](roll=s["ids"][:1])).json()
    await db.inventory_rolls.update_many({"id": {"$in": s["ids"][:1]}}, {"$set": {"updated_at": lama}})
    for r, kapan in ((s["ids"][1], lama), (s["ids"][2], now_iso())):
        await db.inventory_rolls.update_one({"id": r}, {"$set": {"status": "reserved", "reserved_ref": {"type": "wh_transfer", "id": "trn_tidak_ada"}, "updated_at": kapan}})
    sebut = lambda rows: [(r["id"], r["menahan"], r["di_jalan"]) for r in rows if r["id"] in s["ids"]]    # noqa: E731
    assert sebut(await pindah_gudang.cari_tertahan()) == [(s["ids"][1], True, False)]
    await db.warehouse_transfers.update_one({"id": t["id"]}, {"$set": {"status": "cancelled"}})
    assert sorted(x[0] for x in sebut(await pindah_gudang.cari_tertahan())) == sorted(s["ids"][:2])
    assert not sebut(await pindah_gudang.cari_tertahan(pt=["ent_cst"]))


async def test_kunci_sedang_dipakai_tetap_menunggu(db, monkeypatch):
    """Sisa tinjauan PEMENUHAN-1: melanjutkan atau membatalkan yang terbentur kunci orang lain bukan kegagalan."""
    from fastapi import HTTPException
    from services import niat
    for apa in ("lanjutkan", "batalkan"):
        n = await niat.mulai("rencana_pemenuhan", f"so_{apa}", entity_id=KSC, isi={}, actor={"id": "u"})
        lama = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()

        async def terkunci(*_a, **_k):
            raise HTTPException(status_code=409, detail={"code": "SAGA_IN_PROGRESS", "message": "sedang dipakai"})

        async def ditolak(*_a, **_k):
            raise HTTPException(status_code=409, detail="ditolak aturan")
        for galat, harap in ((terkunci, "pending"), (ditolak, "failed")):
            await db.niat_transaksi.update_one({"id": n["id"]}, {"$set": {"updated_at": lama, "gl_status": "pending"}})
            with monkeypatch.context() as m:
                m.setattr(niat, "_fungsi", lambda _alamat, g=galat: g)
                with pytest.raises(HTTPException):
                    await (niat.lanjutkan(n["id"], {"id": "u"}) if apa == "lanjutkan" else niat.batalkan(n["id"], {"id": "u"}))
            assert (await db.niat_transaksi.find_one({"id": n["id"]}))["gl_status"] == harap, (apa, harap)


async def test_batal_yang_terbentur_kunci_tetap_batal(db, monkeypatch):
    """Orangnya menekan Batalkan selagi dokumennya dipakai: penyapu berikutnya membatalkan, bukan menjalankannya."""
    from fastapi import HTTPException
    from services import niat
    n = await niat.mulai("rencana_pemenuhan", "so_minta_batal", entity_id=KSC, isi={}, actor={"id": "u"})
    lama = {"$set": {"updated_at": (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()}}
    dipanggil = []

    async def terkunci(*_a, **_k):
        raise HTTPException(status_code=409, detail={"code": "SAGA_IN_PROGRESS", "message": "sedang dipakai"})

    def fungsi(alamat):
        async def f(_n, aktor):
            dipanggil.append((alamat.split(":")[1], aktor["id"]))
        return f
    await db.niat_transaksi.update_one({"id": n["id"]}, lama)
    with monkeypatch.context() as m:
        m.setattr(niat, "_fungsi", lambda _a: terkunci)
        with pytest.raises(HTTPException):
            await niat.batalkan(n["id"], {"id": "orang", "name": "Dewi"})
    await db.niat_transaksi.update_one({"id": n["id"]}, lama)
    monkeypatch.setattr(niat, "_fungsi", fungsi)
    await niat.lanjutkan(n["id"], niat.SISTEM)
    await db.niat_transaksi.update_one({"id": n["id"]}, lama)
    await niat.lanjutkan(n["id"], {"id": "orang"})           # orangnya sendiri menekan Lanjutkan: itu keputusan yang lebih baru
    assert dipanggil == [("batalkan", "orang"), ("lanjutkan", "orang")]
    assert "minta_batal" not in await db.niat_transaksi.find_one({"id": n["id"]})


# ── tinjauan: pembuatan yang terhenti sesudah pindahannya dipakai orang ─────────────────────────────────────────────
@pytest.fixture
async def dua_pt(db, s, monkeypatch):
    """Pembuatan dua PT yang mati sesudah pindahan PT pertama lahir; roll PT kedua sesudahnya tidak tersedia."""
    from services import pindah_gudang
    await db.inventory_rolls.update_one({"id": s["ids"][2]}, {"$set": {"owner_entity_id": "ent_cst"}})
    asli, lahir = pindah_gudang._lahirkan, []

    async def mati_di_kedua(*a, **k):
        if lahir:
            raise Mati()
        lahir.append(await asli(*a, **k))
        return lahir[0]
    kepala = {"asal": s["asal"], "tujuan": s["tujuan"], "catatan": "", "diminta_oleh": "u", "pesanan": "", "pt_aktif": KSC, "boleh": [KSC, "ent_cst"]}
    bagian = [{"pt": pt, "items": [{"product_id": s["pid"], "qty": 0, "roll_ids": r}]} for pt, r in ((KSC, s["ids"][:2]), ("ent_cst", s["ids"][2:]))]
    pembuat = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0, "id": 1, "name": 1, "role": 1})
    with monkeypatch.context() as m:
        m.setattr(pindah_gudang, "_lahirkan", mati_di_kedua)
        with pytest.raises(Mati):
            await pindah_gudang.buat(kepala, bagian, pembuat)
    await db.inventory_rolls.update_one({"id": s["ids"][2]}, {"$set": {"status": "quarantine"}})
    t = await db.warehouse_transfers.find_one({"items.product_id": s["pid"]}, {"_id": 0})
    n = await db.niat_transaksi.find_one({"jenis": "buat_pindah", "doc_id": t["id"]}, {"_id": 0})
    return t["id"], n["id"]


@pytest.mark.parametrize("ke, status, roll", [
    ((), "cancelled", "available"), (("approved",), "approved", "reserved"), (("approved", "picking", "staging", "dispatched"), "dispatched", "in_transit_transfer")])
async def test_penyapu_tidak_melepas_roll_pindahan_yang_sudah_dipakai(db, s, dua_pt, ke, status, roll):
    from services import niat
    t, n = dua_pt
    await s["status"](t, *ke)
    await _nyala(db)
    await niat.sapu()
    d = await db.warehouse_transfers.find_one({"id": t}, {"_id": 0})
    assert (d["status"], [x[1] for x in await s["roll"]()][:2]) == (status, [roll] * 2)
    x = await db.niat_transaksi.find_one({"id": n}, {"_id": 0})
    assert x["gl_status"] == ("posted" if ke else "not_required"), "tidak menggantung"
    kabar = await db.notifications.find({"type": "pindah_sebagian", "doc_id": t}, {"_id": 0}).to_list(None)
    assert len(kabar) == bool(ke) and all("Ajukan lagi sisanya" in k["body"] and d["code"] in k["title"] for k in kabar)
    assert not await db.inventory_movements.count_documents({"movement_type": "transfer_cancelled", "product_id": s["pid"]})


@pytest.mark.parametrize("cara", ["penyapu", "ditekan orang"])
async def test_batalkan_proses_ditolak_bila_pindahannya_sudah_dipakai(klien, db, s, dua_pt, cara):
    from services import niat
    t, n = dua_pt
    await s["status"](t, "approved")
    await _nyala(db)
    r = await klien.post(f"/api/finance/posting-failures/niat_transaksi/{n}/batalkan", headers=s["h"], json={})
    assert r.status_code == 409 and "sudah disetujui atau berjalan" in r.text and "Lanjutkan" in r.text, r.text
    x = await db.niat_transaksi.find_one({"id": n}, {"_id": 0})
    assert x["gl_status"] == "pending" and "minta_batal" not in x, "tetap menunggu"
    if cara == "penyapu":
        await niat.sapu()
    else:
        r = await klien.post(f"/api/finance/posting-failures/niat_transaksi/{n}/retry", headers=s["h"], json={})
        assert "tetap berjalan" in r.text
    assert (await db.niat_transaksi.find_one({"id": n}))["gl_status"] == "posted", "tidak menunggu sampai ditekan orang"
    assert (await db.warehouse_transfers.find_one({"id": t}))["status"] == "approved" and [x[1] for x in await s["roll"]()][:2] == ["reserved"] * 2
    assert (await db.warehouse_transfers.find_one({"id": t}))["status"] == "approved"


async def test_mati_selagi_diurungkan_diteruskan_pengurungannya(db, s, dua_pt, monkeypatch):
    from services import niat, roll_service
    t, n = dua_pt
    await _nyala(db)
    await _matikan(monkeypatch, roll_service, "release_wh_transfer_rolls", niat.sapu)
    assert (await db.warehouse_transfers.find_one({"id": t}))["status"] == "cancelled" and [x[1] for x in await s["roll"]()][:2] == ["reserved"] * 2
    await _nyala(db)
    await niat.sapu()
    assert [x[1:3] for x in await s["roll"]()][:2] == [("available", "")] * 2 and (await db.niat_transaksi.find_one({"id": n}))["gl_status"] == "not_required"


async def test_dilaporkan_tidak_tiba_lalu_diterima(klien, db, s, monkeypatch):
    """Laporannya ditutup sebagai diterima, dan "kembali ke gudang asal" yang terhenti tidak menulis roll itu kembali padahal ia di gudang tujuan."""
    from services import niat, roll_state
    t = (await s["buat"]()).json()
    await s["status"](t["id"], "approved", "picking", "staging", "dispatched")
    exc = []
    for r in s["ids"][:2]:
        exc.append((await klien.post(f"/api/transfers/{t['id']}/exceptions", headers=s["h"], json={"kind": "missing", "roll_id": r, "reason": "tidak ada di truk"})).json()["exception"]["id"])
    kembali = lambda: klien.post(f"/api/transfers/{t['id']}/exceptions/{exc[0]}/resolve", headers=s["h"], json={"action": "return_to_source", "reason": "ketemu di asal"})    # noqa: E731
    await _matikan(monkeypatch, roll_state, "transition", kembali)
    await db.order_work_locks.delete_many({})
    r = await klien.post(f"/api/transfers/{t['id']}/receive", headers=s["h"], json={"lines": [{"roll_id": x, "outcome": "received"} for x in s["ids"][:2]]})
    assert [x["result"] for x in r.json()["results"]] == ["received"] * 2, r.text
    await _nyala(db)
    await niat.sapu()
    d = await db.warehouse_transfers.find_one({"id": t["id"]}, {"_id": 0})
    assert [(e["status"], e["resolution"]) for e in d["exceptions"]] == [("resolved", "received")] * 2 and "saga_lock" not in d and d["status"] == "completed"
    assert (await kembali()).status_code == 404, "sudah ditutup"


async def test_menunggu_kunci_tetap_tampil_dan_batasnya_tidak_mundur(klien, db, s):
    """Dokumen yang ditunggu: dipakai orang → menunggu, tampil beserta sebabnya, waktunya tetap; terkunci proses yang gagal → tercatat gagal."""
    from fastapi import HTTPException
    from services import atomic_claim, niat
    from services.posting_registry import sesudah
    lama = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
    for gagal in (False, True):
        did = f"trn_kunci_{gagal}"
        await db.warehouse_transfers.insert_one({"id": did, "code": did, "status": "waiting_approval", "items": [], "saga_lock": {
            "token": "x", "action": "uji", "by": "Budi", "started_at": now_iso(), **({"failed_at": now_iso(), "error": "bulannya sudah ditutup"} if gagal else {})}})
        with pytest.raises(HTTPException) as e:
            await atomic_claim.claim("warehouse_transfers", did, "lain")
        n = await niat.mulai("buat_pindah", did, entity_id=KSC, isi={"bagian": [], "pesanan": ""}, actor={"id": "u"}, number=did)
        await db.niat_transaksi.update_one({"id": n["id"]}, {"$set": {"updated_at": lama, "created_at": lama}})
        n = await niat._ambil(n["id"])
        await niat.belum_jadi(n, e.value)
        x = await db.niat_transaksi.find_one({"id": n["id"]}, {"_id": 0})
        assert x["gl_status"] == ("failed" if gagal else "pending") and ("bulannya sudah ditutup" if gagal else "sedang diproses") in x["gl_error"]
        [baris] = [b for b in (await klien.get("/api/finance/posting-failures", headers={**s["h"], "X-Entity-Id": "all"})).json()["items"] if b["id"] == n["id"]]
        assert baris["error"] == x["gl_error"]
        if not gagal:
            assert x["updated_at"] == lama and not await db.niat_transaksi.find_one({"$and": [{"id": n["id"]}, sesudah("niat_transaksi", niat.batas_basi(7 * 24 * 60))]})


# ── dua cacat lama: pesanannya diubah selagi rollnya di jalan ───────────────────────────────────────────────────────
async def test_lepas_reservasi_selagi_di_jalan(klien, db, s):
    """Pesanannya tetap hidup sebagai Pending (PP-28, A15; dulu kembali ke draf): roll yang di jalan bukan miliknya lagi, dan tiba sebagai
    stok bebas yang dibagikan lewat antrean."""
    so = await s["pesanan"](0, 1, status_so="approved")
    t = (await s["buat"](sales_order_id=so)).json()
    await s["status"](t["id"], "approved", "picking", "staging", "dispatched")
    r = await klien.post(f"/api/sales-orders/{so}/items/semua/release-rolls", headers=s["h"], json={"roll_ids": [], "reason": "toko menunda"})
    assert r.status_code == 200 and r.json()["status"] == "approved" and not r.json()["allocations"], r.text
    assert [x[1:4] for x in await s["roll"]()][:2] == [("in_transit_transfer", "wh_transfer", False)] * 2
    r = await klien.post(f"/api/transfers/{t['id']}/receive", headers=s["h"], json={"lines": [{"roll_id": x, "outcome": "received"} for x in s["ids"][:2]]})
    assert r.json()["transfer_status"] == "completed" and [x[1:] for x in await s["roll"]()][:2] == [("available", "", False, "tujuan")] * 2


async def test_ganti_roll_ditolak_selagi_ada_yang_di_jalan(klien, db, s):
    so = await s["pesanan"](0, 1, status_so="approved")
    await db.sales_orders.update_one({"id": so}, {"$set": {"items": [{"product_id": s["pid"], "quantity": 60}]}})
    t = (await s["buat"](sales_order_id=so)).json()
    await s["status"](t["id"], "approved", "picking", "staging", "dispatched")
    await klien.post(f"/api/transfers/{t['id']}/receive", headers=s["h"], json={"lines": [{"roll_id": s["ids"][0], "outcome": "received"}]})
    r = await klien.post(f"/api/sales-orders/{so}/items/{s['pid']}/reallocate", headers=s["h"], json={
        "roll_lines": [{"roll_id": s["ids"][0], "take_qty": 30}, {"roll_id": s["ids"][2], "take_qty": 30}]})
    assert r.status_code == 409 and "masih di jalan" in r.text, r.text
    assert (await s["roll"]())[2][1] == "available"


async def test_kirim_bersamaan_dengan_lepas_reservasi_tidak_berangkat_kosong(klien, db, s, monkeypatch):
    """Rollnya lepas sesudah pemeriksaan dan sebelum dikirim: pindahannya tidak jadi "Dalam Perjalanan" tanpa isi."""
    from services import pindah_gudang
    so = await s["pesanan"](0, 1, status_so="approved")
    t = (await s["buat"](sales_order_id=so)).json()
    await s["status"](t["id"], "approved", "picking", "staging")
    asli, n = pindah_gudang.pastikan_berisi, []

    async def lalu_lepas(d):
        await asli(d)
        n.append(1)
        if len(n) == 2:              # pemeriksaan terakhir, di bawah kunci pindahannya
            await db.inventory_rolls.update_many({"reserved_ref.id": so}, {"$set": {"status": "available", "reserved_ref": None}})
    monkeypatch.setattr(pindah_gudang, "pastikan_berisi", lalu_lepas)
    r = await s["status"](t["id"], "dispatched")
    d = await db.warehouse_transfers.find_one({"id": t["id"]}, {"_id": 0})
    assert r.status_code == 409 and "Batalkan pindahannya" in r.text and d["status"] == "staging" and "saga_lock" not in d, r.text


async def test_kelanjutan_yang_menunggu_pesanan_menyimpan_sebabnya(db, s):
    """Batal kwitansi, lepas reservasi, dan pelanjut lain yang meminta kunci pesanan sebelum mengambil alih dokumennya."""
    from datetime import datetime as dt
    from fastapi import HTTPException
    from services import niat
    from services.kunci_pesanan import KOLEKSI
    so = await s["pesanan"](0, status_so="approved")
    lama = (dt.now(timezone.utc) - timedelta(minutes=11)).isoformat()
    await db.sales_orders.update_one({"id": so}, {"$set": {"saga_lock": {"token": "x", "action": "release_reservation", "by": "Budi", "started_at": lama, "niat": {
        "perbuatan": "lpr_x", "dari": "approved", "pelaku": {"id": "u", "name": "Budi"}}}}})
    await db[KOLEKSI].insert_one({"_id": so, "token": "orang-lain", "aksi": "mengubah pesanan", "sejak": now_iso(), "sampai": (dt.now(timezone.utc) + timedelta(minutes=5)).isoformat()})
    with pytest.raises(HTTPException):
        await niat.lanjutkan_kunci("sales_orders", so)
    k = (await db.sales_orders.find_one({"id": so}))["saga_lock"]
    assert k["error"] and not k.get("failed_at") and k["started_at"] == lama, "tetap menunggu, sebabnya terbaca"
    await db[KOLEKSI].delete_many({"_id": so})
    await niat.sapu()
    d = await db.sales_orders.find_one({"id": so})
    assert d["status"] == "approved" and not d.get("allocations") and "saga_lock" not in d, "PP-28: disetujui tetap disetujui, rollnya lepas"
