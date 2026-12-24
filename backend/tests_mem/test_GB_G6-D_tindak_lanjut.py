"""G6-D — tindak lanjut bertanggal: lahir dari kunjungan, prospek, dan interaksi; satu daftar, selesai/ubah tanggal, pengingat."""
import pytest

from pembantu_kunjungan import KSC, hari, prospek, saat, siapkan, toko

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def uji(akun, sesi, db, kepala_admin):
    return await siapkan(akun, sesi, db, kepala_admin)


async def _daftar(klien, h, **kw):
    r = await klien.get("/api/follow-ups", headers=h, params=kw)
    assert r.status_code == 200, r.text
    return r.json()


async def _kunjungan(klien, h, cus, **isi):
    v = (await klien.post("/api/hr/visits/check-in", headers=h, json={"customer_id": cus["id"]})).json()
    r = await klien.post(f"/api/hr/visits/{v['id']}/check-out", headers=h, json={"outcome": "followup", **isi})
    return v, r


async def test_hasil_kunjungan_menjadi_tindak_lanjut_bertanggal(klien, db, uji):
    a = await toko(db, uji["s1"], "Toko Lanjut")
    v, r = await _kunjungan(klien, uji["h1"], a, follow_up_date="kapan-kapan")
    assert r.status_code == 400 and "Tanggal" in str(r.json()["detail"])
    r = await klien.post(f"/api/hr/visits/{v['id']}/check-out", headers=uji["h1"],
                         json={"outcome": "followup", "follow_up_date": hari(2), "follow_up_note": "kirim contoh warna"})
    assert r.status_code == 200 and r.json()["follow_up_date"] == hari(2), r.text
    d = await _daftar(klien, uji["h1"])
    satu = next(x for x in d["rows"] if x["visit_id"] == v["id"])
    assert (satu["date"], satu["note"], satu["customer_name"], satu["state"]) == (hari(2), "kirim contoh warna", "Toko Lanjut", "nanti")
    # kunjungan berikutnya menawarkan tindak lanjut itu dan bisa menutupnya
    v2 = (await klien.post("/api/hr/visits/check-in", headers=uji["h1"], json={"customer_id": a["id"]})).json()
    buka = (await klien.get(f"/api/hr/visits/{v2['id']}/linkable", headers=uji["h1"])).json()["follow_ups"]
    assert [x["id"] for x in buka] == [satu["id"]]
    r = await klien.post(f"/api/hr/visits/{v2['id']}/check-out", headers=uji["h1"], json={"outcome": "other", "done_follow_ups": [satu["id"]]})
    assert r.status_code == 200, r.text
    assert satu["id"] not in [x["id"] for x in (await _daftar(klien, uji["h1"]))["rows"]]


async def test_daftar_selesai_ubah_tanggal_dan_cakupan(klien, db, uji):
    a = await toko(db, uji["s1"], "Toko Janji")
    r = await klien.post("/api/follow-ups", headers=uji["h1"], json={"customer_id": a["id"], "date": hari(), "note": "telepon"})
    assert r.status_code == 200, r.text
    fid = r.json()["id"]
    assert r.json()["state"] == "hari_ini"
    # interaksi lama ber-jam (UTC) tetap terbaca sebagai tanggal WIB dan terlambat
    await db.crm_interactions.insert_one({"id": "intx_lama_g6d", "entity_id": KSC, "customer_id": a["id"], "customer_name": a["name"], "lead_id": None,
        "channel": "phone", "subject": "Telepon", "notes": "", "occurred_at": saat(-9), "follow_up_date": f"{hari(-3)}T18:00:00.000Z",
        "created_by": uji["s1"]["name"], "created_by_id": uji["s1"]["id"], "created_at": saat(-9)})
    d = await _daftar(klien, uji["h1"])
    lama = next(x for x in d["rows"] if x["id"] == "intx_lama_g6d")
    assert (lama["date"], lama["state"]) == (hari(-2), "terlambat")                      # 18.00 UTC = 01.00 WIB hari berikutnya
    assert d["counts"]["terlambat"] >= 1 and d["counts"]["hari_ini"] >= 1
    assert "intx_lama_g6d" not in [x["id"] for x in (await _daftar(klien, uji["h2"]))["rows"]]
    assert "intx_lama_g6d" in [x["id"] for x in (await _daftar(klien, uji["hm"], sales_id=uji["s1"]["id"]))["rows"]]
    assert (await klien.post(f"/api/follow-ups/{fid}/done", headers=uji["h2"], json={})).status_code in (403, 404)
    r = await klien.post(f"/api/follow-ups/{fid}/reschedule", headers=uji["h1"], json={"date": hari(5), "note": "minta minggu depan"})
    assert r.status_code == 200 and (r.json()["date"], r.json()["state"]) == (hari(5), "nanti")
    assert (await klien.post(f"/api/follow-ups/{fid}/reschedule", headers=uji["h1"], json={"date": hari(-1)})).status_code == 400
    r = await klien.post(f"/api/follow-ups/{fid}/done", headers=uji["h1"], json={"note": "sudah pesan"})
    assert r.status_code == 200 and r.json()["state"] == "selesai"
    assert (await klien.post(f"/api/follow-ups/{fid}/done", headers=uji["h1"], json={})).status_code == 409


async def test_pengingat_sekali_pada_harinya(klien, db, uji):
    from services.tindak_lanjut import job_pengingat
    a = await toko(db, uji["s1"], "Toko Ingat")
    lead = await prospek(db, uji["s1"], "Bu Ingat")
    ids = []
    for isi in ({"customer_id": a["id"], "date": hari()}, {"lead_id": lead["id"], "date": hari()}, {"customer_id": a["id"], "date": hari(1)}):
        ids.append((await klien.post("/api/follow-ups", headers=uji["h1"], json={**isi, "note": "ingatkan"})).json()["id"])
    await db.crm_interactions.insert_one({"id": "intx_basi", "entity_id": KSC, "customer_id": a["id"], "customer_name": a["name"], "follow_up_date": "2025-01-05",
        "created_by_id": uji["s1"]["id"], "created_by": "x", "created_at": saat(-300), "occurred_at": saat(-300), "subject": "", "notes": "lama"})
    async def pesan():
        return [n async for n in db.notifications.find({"type": "sales_followup_due", "recipient_user": uji["s1"]["id"]})]
    await job_pengingat()
    n1 = await pesan()
    refs = " ".join(str(n.get("ref")) for n in n1)
    assert ids[0] in refs and ids[1] in refs and ids[2] not in refs and "intx_basi" not in refs    # hanya hari ini; yang basi tidak membanjiri
    assert all(n["link"] == "hr-visits" for n in n1)
    await job_pengingat()
    assert len(await pesan()) == len(n1)
    # diundur ke hari ini lagi sesudah selesai → tidak ada; tanggal baru → pengingat baru pada harinya
    from services.scheduler_service import JOBS
    assert "sales_followup_reminder" in [j["id"] for j in JOBS]


async def test_hapus_interaksi_menghilangkan_tindak_lanjutnya(klien, db, uji):
    a = await toko(db, uji["s1"], "Toko Hapus")
    fid = (await klien.post("/api/follow-ups", headers=uji["h1"], json={"customer_id": a["id"], "date": hari(1), "note": "x"})).json()["id"]
    assert (await klien.delete(f"/api/crm/interactions/{fid}", headers=uji["h1"])).status_code == 200
    assert fid not in [x["id"] for x in (await _daftar(klien, uji["h1"]))["rows"]]
