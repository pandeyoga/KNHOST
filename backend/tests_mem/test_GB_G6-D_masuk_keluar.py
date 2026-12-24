"""G6-D — masuk/keluar kunjungan: jarak ke toko (peringatan, bukan larangan), foto, rencana ikut selesai, dan dokumen yang
terjadi selama kunjungan tertaut."""
import pytest

from pembantu_kunjungan import KSC, TOKO_LAT, TOKO_LNG, atur, hari, pesanan, prospek, saat, siapkan, toko

pytestmark = pytest.mark.anyio
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture(scope="module")
async def uji(akun, sesi, db, kepala_admin):
    return await siapkan(akun, sesi, db, kepala_admin)


async def _masuk(klien, h, **isi):
    r = await klien.post("/api/hr/visits/check-in", headers=h, json=isi)
    assert r.status_code == 200, r.text
    return r.json()


async def _keluar(klien, h, vid, **isi):
    return await klien.post(f"/api/hr/visits/{vid}/check-out", headers=h, json={"outcome": "other", **isi})


async def test_jarak_ke_toko_peringatan_bukan_larangan(klien, db, uji):
    a = await toko(db, uji["s1"], "Toko Berlokasi")
    dekat = await _masuk(klien, uji["h1"], customer_id=a["id"], lat=TOKO_LAT + 0.0005, lon=TOKO_LNG, accuracy=10)
    assert 40 < dekat["check_in"]["distance_m"] < 70 and dekat["check_in"]["far"] is False
    # keluar dari tempat yang jauh: tetap tersimpan, hanya ditandai
    r = await _keluar(klien, uji["h1"], dekat["id"], lat=TOKO_LAT + 0.02, lon=TOKO_LNG, accuracy=10)
    assert r.status_code == 200, r.text
    assert r.json()["check_out"]["far"] is True and 2100 < r.json()["check_out"]["distance_m"] < 2400
    jauh = await _masuk(klien, uji["h1"], customer_id=a["id"], lat=TOKO_LAT + 0.01, lon=TOKO_LNG, accuracy=10)
    assert jauh["check_in"]["far"] is True and jauh["check_in"]["limit_m"] == 300
    await _keluar(klien, uji["h1"], jauh["id"])
    await atur(klien, uji["adm"], "kunjungan.jarak_peringatan_m", 0)                     # 0 = tanpa peringatan
    try:
        v = await _masuk(klien, uji["h1"], customer_id=a["id"], lat=TOKO_LAT + 0.01, lon=TOKO_LNG)
        assert v["check_in"]["far"] is False and v["check_in"]["distance_m"] > 1000
        await _keluar(klien, uji["h1"], v["id"])
    finally:
        await atur(klien, uji["adm"], "kunjungan.jarak_peringatan_m", 300)


async def test_ketelitian_hp_yang_buruk_tidak_dianggap_jauh_dan_toko_tanpa_lokasi(klien, db, uji):
    a, b = await toko(db, uji["s1"], "Toko Sinyal Buruk"), await toko(db, uji["s1"], "Toko Tanpa Titik", lokasi=False)
    v = await _masuk(klien, uji["h1"], customer_id=a["id"], lat=TOKO_LAT + 0.01, lon=TOKO_LNG, accuracy=1500)
    assert v["check_in"]["far"] is False
    await _keluar(klien, uji["h1"], v["id"])
    v = await _masuk(klien, uji["h1"], customer_id=b["id"], lat=TOKO_LAT, lon=TOKO_LNG)
    assert v["check_in"]["distance_m"] is None and v["check_in"]["store_located"] is False
    await _keluar(klien, uji["h1"], v["id"])
    r = await klien.post("/api/hr/visits/check-in", headers=uji["h1"], json={"customer_id": a["id"], "lat": 999, "lon": 1})
    assert r.status_code == 400 and "Lokasi" in str(r.json()["detail"])
    assert not await db.hr_visits.find_one({"employee_id": f"emp_{uji['s1']['id']}", "status": "ongoing"})


async def test_toko_sales_lain_ditolak_saat_masuk(klien, db, uji):
    b = await toko(db, uji["s2"], "Toko Orang")
    r = await klien.post("/api/hr/visits/check-in", headers=uji["h1"], json={"customer_id": b["id"]})
    assert r.status_code == 403, r.text


async def test_rencana_hari_ini_ikut_selesai(klien, db, uji):
    a = await toko(db, uji["s1"], "Toko Rencana")
    await klien.post("/api/visit-plans", headers=uji["h1"], json={"date": hari(), "purpose": "tagih", "items": [{"customer_id": a["id"]}]})
    v = await _masuk(klien, uji["h1"], customer_id=a["id"])
    assert v["plan_id"] and v["purpose"] == "tagih"
    assert (await _keluar(klien, uji["h1"], v["id"])).status_code == 200
    p = await db.visit_plans.find_one({"id": v["plan_id"]})
    assert (p["status"], p["visit_id"]) == ("selesai", v["id"])
    v2 = await _masuk(klien, uji["h1"], customer_id=a["id"])                          # kunjungan kedua: tanpa rencana
    assert v2["plan_id"] == ""
    await _keluar(klien, uji["h1"], v2["id"])


async def test_foto_kunjungan(klien, db, uji):
    a = await toko(db, uji["s1"], "Toko Foto")
    v = await _masuk(klien, uji["h1"], customer_id=a["id"])
    url = f"/api/hr/visits/{v['id']}/photo"
    r = await klien.post(url, headers=uji["h1"], files={"file": ("a.png", PNG, "image/png")})
    assert r.status_code == 200, r.text
    foto = r.json()["photos"]
    assert len(foto) == 1 and "path" not in foto[0]
    lihat = f"{url}/{foto[0]['id']}"
    for h, kode in ((uji["h1"], 200), (uji["hm"], 200), (uji["h2"], 403)):
        assert (await klien.get(lihat, headers=h)).status_code == kode
    assert (await klien.post(url, headers=uji["h2"], files={"file": ("a.png", PNG, "image/png")})).status_code == 403
    r = await klien.post(url, headers=uji["h1"], files={"file": ("a.pdf", b"%PDF-1.4 " + b"0" * 40, "application/pdf")})
    assert r.status_code == 400 and "foto" in str(r.json()["detail"])
    await _keluar(klien, uji["h1"], v["id"])
    daftar = (await klien.get("/api/hr/visits/me", headers=uji["h1"])).json()["today"]
    assert "path" not in str(daftar)


async def test_dokumen_yang_terjadi_selama_kunjungan(klien, db, uji):
    a, lain = await toko(db, uji["s1"], "Toko Dokumen"), await toko(db, uji["s1"], "Toko Lain Dokumen")
    lama = await pesanan(db, uji["s1"], a, dibuat=saat(-3))
    v = await _masuk(klien, uji["h1"], customer_id=a["id"])
    so = await pesanan(db, uji["s1"], a)
    sos = await pesanan(db, uji["s1"], a, order_type="sample")
    beda = await pesanan(db, uji["s1"], lain)
    await db.payment_reports.insert_one({"id": "lb_g6d", "number": "LB/1", "entity_id": KSC, "customer_id": a["id"], "amount": 500000,
                                         "status": "menunggu", "created_by": uji["s1"]["id"], "created_at": saat()})
    r = await klien.get(f"/api/hr/visits/{v['id']}/linkable", headers=uji["h1"])
    assert r.status_code == 200, r.text
    dok = {x["id"]: x for x in r.json()["documents"]}
    assert set(dok) == {so["id"], sos["id"], "lb_g6d"}                                # bukan pesanan lama, bukan toko lain
    assert (dok[sos["id"]]["type"], dok["lb_g6d"]["type"]) == ("sample", "payment_report") and lama["id"] not in dok
    r = await _keluar(klien, uji["h1"], v["id"], links=[{"type": "sales_order", "id": beda["id"]}])
    assert r.status_code == 400 and "tidak ditemukan" in str(r.json()["detail"])
    r = await _keluar(klien, uji["h1"], v["id"], outcome="order",
                      links=[{"type": "sales_order", "id": so["id"]}, {"type": "payment_report", "id": "lb_g6d"}])
    assert r.status_code == 200, r.text
    j = r.json()
    assert [(x["type"], x["number"]) for x in j["links"]] == [("sales_order", so["number"]), ("payment_report", "LB/1")]
    assert (j["linked_so_id"], j["linked_so_number"]) == (so["id"], so["number"])


async def test_tanpa_pilihan_dokumen_tertaut_sendiri(klien, db, uji):
    a = await toko(db, uji["s1"], "Toko Otomatis")
    v = await _masuk(klien, uji["h1"], customer_id=a["id"])
    so = await pesanan(db, uji["s1"], a)
    j = (await _keluar(klien, uji["h1"], v["id"], outcome="no_order")).json()            # antrean HP lama tidak mengirim `links`
    assert [x["id"] for x in j["links"]] == [so["id"]]
    v = await _masuk(klien, uji["h1"], customer_id=a["id"])
    await pesanan(db, uji["s1"], a)
    j = (await _keluar(klien, uji["h1"], v["id"], links=[])).json()                      # sengaja dikosongkan
    assert j["links"] == []


async def test_daftar_kunjungan_menurut_cakupan(klien, db, uji):
    b = await toko(db, uji["s2"], "Toko Daftar Dua")
    v = await _masuk(klien, uji["h2"], customer_id=b["id"])
    await _keluar(klien, uji["h2"], v["id"])
    par = {"page": 1, "page_size": 50, "date_from": hari(), "date_to": hari()}
    async def ids(h, **kw):
        r = await klien.get("/api/sales-visits", headers=h, params={**par, **kw})
        assert r.status_code == 200, r.text
        return [x["id"] for x in r.json()["items"]]
    assert v["id"] in await ids(uji["h2"]) and v["id"] not in await ids(uji["h1"])
    assert v["id"] in await ids(uji["hm"]) and v["id"] in await ids(uji["hm"], sales_id=uji["s2"]["id"])
    assert v["id"] not in await ids(uji["hm"], sales_id=uji["s1"]["id"])
    assert (await klien.get(f"/api/sales-visits/{v['id']}", headers=uji["h1"])).status_code in (403, 404)
    r = await klien.get(f"/api/sales-visits/{v['id']}", headers=uji["hm"])
    assert r.status_code == 200 and r.json()["customer_name"] == "Toko Daftar Dua"
    # angka di atas daftar dihitung dari saringan yang sama
    j = (await klien.get("/api/sales-visits", headers=uji["h2"], params={**par, "customer_id": b["id"]})).json()
    assert (j["total"], j["summary"]["total"], j["summary"]["done"], j["summary"]["with_order"]) == (1, 1, 1, 0)


    # unduhan = baris yang sama dengan daftar di layar, termasuk pilihan sales
    async def unduh(h, **p):
        r = await klien.post("/api/export-center/preview", headers=h, json={"dataset": "sales_visits", "columns": ["customer_name", "check_in_at"], "limit": 200, **p})
        return r.status_code, "Toko Daftar Dua" in r.text
    assert await unduh(uji["h2"]) == (200, True) and await unduh(uji["h1"]) == (200, False)
    assert await unduh(uji["hm"], screen_filter=f"kunjungan_sales:{uji['s2']['id']}") == (200, True)
    assert await unduh(uji["hm"], screen_filter=f"kunjungan_sales:{uji['s1']['id']}") == (200, False)
    assert (await unduh(uji["h1"], screen_filter=f"kunjungan_sales:{uji['s2']['id']}"))[0] in (400, 422)


async def test_kunjungan_ke_prospek(klien, db, uji):
    lead = await prospek(db, uji["s1"], "Pak Dodi", company="Dodi Tekstil")
    v = await _masuk(klien, uji["h1"], lead_id=lead["id"], notes="kenalan")
    assert (v["lead_id"], v["customer_name"]) == (lead["id"], "Dodi Tekstil")
    assert (await _keluar(klien, uji["h1"], v["id"])).status_code == 200
    asing = await prospek(db, uji["s2"], "Bukan Punya")
    r = await klien.post("/api/hr/visits/check-in", headers=uji["h1"], json={"lead_id": asing["id"]})
    assert r.status_code == 403
