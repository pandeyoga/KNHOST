"""G6-D — prospek: riwayat tahap, alasan gagal, tindak lanjut berikut, tanda diam, dan konversi membawa semua catatan."""
import pytest

from pembantu_kunjungan import KSC, atur, hari, prospek, saat, siapkan, toko

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def uji(akun, sesi, db, kepala_admin):
    return await siapkan(akun, sesi, db, kepala_admin)


async def _rincian(klien, h, lid):
    r = await klien.get(f"/api/crm/leads/{lid}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


async def test_riwayat_tahap_dan_alasan_gagal(klien, db, uji):
    e = (await klien.get("/api/enums", headers=uji["h1"])).json()["enums"]
    alasan = [v["value"] for v in e["lead_lost_reason"]["values"]]
    assert {"harga", "stok", "pesaing", "tanpa_kabar", "belum_butuh", "lainnya"} <= set(alasan)
    r = await klien.post("/api/crm/leads", headers=uji["h1"], json={"name": "Pak Riwayat"})
    lid = r.json()["id"]
    url = f"/api/crm/leads/{lid}"
    assert (await klien.patch(url, headers=uji["h1"], json={"stage": "qualified"})).status_code == 200
    r = await klien.patch(url, headers=uji["h1"], json={"stage": "lost", "lost_reason": "kurang hoki"})
    assert r.status_code == 400 and "Alasan" in str(r.json()["detail"])
    r = await klien.patch(url, headers=uji["h1"], json={"stage": "lost", "lost_reason": "harga", "lost_note": "selisih 2.000 per yard"})
    assert r.status_code == 200 and (r.json()["lost_reason"], r.json()["lost_note"]) == ("harga", "selisih 2.000 per yard")
    j = await _rincian(klien, uji["h1"], lid)
    assert [(x["from"], x["to"], x["reason"]) for x in j["stage_history"]] == [
        ("", "new", ""), ("new", "qualified", ""), ("qualified", "lost", "harga")]
    assert j["stage_history"][2]["by"] == uji["s1"]["name"] and j["stage_history"][2]["note"] == "selisih 2.000 per yard"
    # dibuka kembali: alasan di prospek kosong lagi, riwayatnya tetap
    r = await klien.patch(url, headers=uji["h1"], json={"stage": "proposal"})
    assert not r.json().get("lost_reason") and not r.json().get("lost_note")
    assert len((await _rincian(klien, uji["h1"], lid))["stage_history"]) == 4
    # menyimpan tanpa mengubah tahap tidak menambah riwayat
    await klien.patch(url, headers=uji["h1"], json={"stage": "proposal", "notes": "x"})
    assert len((await _rincian(klien, uji["h1"], lid))["stage_history"]) == 4


async def test_prospek_lama_tanpa_riwayat_tetap_terbaca(klien, db, uji):
    lead = await prospek(db, uji["s1"], "Prospek Lama", stage="proposal", created_at=saat(-40), stage_changed_at=saat(-20))
    j = await _rincian(klien, uji["h1"], lead["id"])
    assert [x["to"] for x in j["stage_history"]] == ["", "proposal"] or [x["to"] for x in j["stage_history"]] == ["proposal"]
    assert (await klien.get(f"/api/crm/leads/{lead['id']}", headers=uji["h2"])).status_code == 403


async def test_tanda_diam_dan_tindak_lanjut_berikut(klien, db, uji):
    diam = await prospek(db, uji["s1"], "Prospek Diam", updated_at=saat(-20), created_at=saat(-30))
    menang = await prospek(db, uji["s1"], "Prospek Menang Lama", updated_at=saat(-50), stage="won")
    async def baris(**kw):
        r = await klien.get("/api/crm/leads", headers=uji["h1"], params=kw)
        return {x["id"]: x for x in (r.json() if isinstance(r.json(), list) else r.json()["items"])}
    b = await baris()
    assert b[diam["id"]]["silent"] is True and b[diam["id"]]["silent_days"] == 20
    assert b[menang["id"]]["silent"] is False
    assert set(await baris(silent="true")) == {diam["id"]}
    # tindak lanjut → muncul di prospek, dan prospek tidak diam lagi
    await klien.post("/api/follow-ups", headers=uji["h1"], json={"lead_id": diam["id"], "date": hari(3), "note": "telepon"})
    satu = (await baris())[diam["id"]]
    assert (satu["next_follow_up"]["date"], satu["next_follow_up"]["note"]) == (hari(3), "telepon") and satu["silent"] is False
    lama = await prospek(db, uji["s1"], "Prospek Enam Hari", updated_at=saat(-6))
    await atur(klien, uji["adm"], "prospek.hari_diam", 5)
    assert (await baris())[lama["id"]]["silent"] is True
    await atur(klien, uji["adm"], "prospek.hari_diam", 0)                               # 0 = tanpa tanda
    try:
        assert not any(x["silent"] for x in (await baris()).values())
    finally:
        await atur(klien, uji["adm"], "prospek.hari_diam", 14)


async def test_daftar_per_halaman_dengan_saringan(klien, db, uji):
    a = await prospek(db, uji["s2"], "Cari Aku", company="Kain Jaya", est_value=5_000_000, stage="proposal")
    await prospek(db, uji["s2"], "Yang Lain")
    r = await klien.get("/api/crm/leads", headers=uji["hm"], params={"page": 1, "page_size": 20, "q": "kain ja", "owner_id": uji["s2"]["id"], "stage": "proposal"})
    assert r.status_code == 200 and [x["id"] for x in r.json()["items"]] == [a["id"]] and r.json()["total"] == 1


async def test_pindah_pemilik_membawa_tindak_lanjut(klien, db, uji):
    lead = await prospek(db, uji["s1"], "Prospek Pindah")
    fid = (await klien.post("/api/follow-ups", headers=uji["h1"], json={"lead_id": lead["id"], "date": hari(1), "note": "lanjutkan"})).json()["id"]
    r = await klien.patch(f"/api/crm/leads/{lead['id']}", headers=uji["hm"], json={"owner_id": uji["s2"]["id"]})
    assert r.status_code == 200, r.text
    d = (await klien.get("/api/follow-ups", headers=uji["h2"])).json()["rows"]
    assert fid in [x["id"] for x in d]
    assert "lanjutkan" in str((await _rincian(klien, uji["h2"], lead["id"]))["interactions"])


async def test_konversi_membawa_catatan_dan_kunjungan(klien, db, uji):
    lead = await prospek(db, uji["s1"], "Bu Bawa", company="Toko Bawa", phone="081622999001", notes="suka katun polos")
    h = uji["h1"]
    v = (await klien.post("/api/hr/visits/check-in", headers=h, json={"lead_id": lead["id"]})).json()
    await klien.post(f"/api/hr/visits/{v['id']}/check-out", headers=h, json={"outcome": "followup", "follow_up_date": hari(4), "follow_up_note": "bawa contoh"})
    await klien.post("/api/visit-plans", headers=h, json={"date": hari(4), "items": [{"lead_id": lead["id"]}]})
    r = await klien.post(f"/api/crm/leads/{lead['id']}/convert", headers=h, json={"name": "Toko Bawa", "pic_name": "Rini Lestari", "city": "Bandung"})
    assert r.status_code == 200, r.text
    cid = r.json()["customer_id"]
    kunjungan = await db.hr_visits.find_one({"id": v["id"]})
    assert (kunjungan["customer_id"], kunjungan["customer_name"], kunjungan["lead_id"]) == (cid, "Toko Bawa", lead["id"])
    rencana = await db.visit_plans.find_one({"lead_id": lead["id"]})
    assert (rencana["customer_id"], rencana["customer_name"]) == (cid, "Toko Bawa")
    catatan = [x async for x in db.crm_interactions.find({"customer_id": cid})]
    assert "suka katun polos" in str(catatan) and "bawa contoh" in str(catatan)
    lanjut = (await klien.get("/api/follow-ups", headers=h)).json()["rows"]
    assert "Toko Bawa" in [x["customer_name"] for x in lanjut if x["visit_id"] == v["id"]]
    j = await _rincian(klien, h, lead["id"])
    assert j["stage_history"][-1]["to"] == "won" and [x["id"] for x in j["visits"]] == [v["id"]]


async def test_konversi_ke_pelanggan_yang_sudah_ada(klien, db, uji):
    a = await toko(db, uji["s1"], "Toko Sudah Ada")
    lead = await prospek(db, uji["s1"], "Pak Ada", notes="kenalan di pameran")
    r = await klien.post(f"/api/crm/leads/{lead['id']}/convert", headers=uji["h1"], json={"customer_id": a["id"]})
    assert r.status_code == 200, r.text
    assert "kenalan di pameran" in str([x async for x in db.crm_interactions.find({"customer_id": a["id"]})])


async def test_papan_tim_menghitung_prospek_diam_dan_tindak_lanjut_telat(klien, db, uji):
    await prospek(db, uji["s2"], "Diam Tim", updated_at=saat(-30), created_at=saat(-30))
    await db.crm_interactions.insert_one({"id": "intx_tim", "entity_id": KSC, "customer_id": None, "lead_id": None, "customer_name": "", "follow_up_date": hari(-2),
        "created_by_id": uji["s2"]["id"], "created_by": "x", "created_at": saat(-5), "occurred_at": saat(-5), "subject": "Telepon", "notes": ""})
    tim = (await klien.get("/api/visit-plans/team", headers=uji["hm"], params={"week": hari()})).json()
    dua = next(x for x in tim["rows"] if x["sales_id"] == uji["s2"]["id"])
    assert dua["follow_up_late"] >= 1 and dua["leads_silent"] >= 1


async def test_unduhan_sama_dengan_saringan_layar(klien, db, uji):
    diam = await prospek(db, uji["s2"], "Unduh Diam", updated_at=saat(-40), created_at=saat(-40))
    maju = await prospek(db, uji["s2"], "Unduh Maju", stage="proposal")

    async def unduh(kondisi=(), **p):
        filter_ = {"op": "and", "items": [{"field": f, "cmp": "eq", "value": v} for f, v in (("owner_id", uji["s2"]["id"]), *kondisi)]}
        return await klien.post("/api/export-center/preview", headers=uji["hm"], json={"dataset": "crm_leads", "columns": ["name"], "limit": 200, "filter": filter_, **p})
    ada = [r.text for r in (await unduh(screen_filter="prospek_diam"), await unduh([("stage", "proposal")]), await unduh())]
    assert [(diam["name"] in t, maju["name"] in t) for t in ada] == [(True, False), (False, True), (True, True)], ada
    assert (await unduh(screen_filter="prospek_diam:ngawur")).status_code in (400, 422)
