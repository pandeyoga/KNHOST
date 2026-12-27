"""G6-D — rencana kunjungan mingguan: pilih toko, urutan, tujuan, target per sales, usulan toko, dan cakupan tim."""
import pytest

from pembantu_kunjungan import KSC, atur, hari, pesanan, saat, senin, siapkan, toko

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def uji(akun, sesi, db, kepala_admin):
    return await siapkan(akun, sesi, db, kepala_admin)


async def _tambah(klien, h, tgl, *ids, **kw):
    return await klien.post("/api/visit-plans", headers=h, json={"date": tgl, "items": [{"customer_id": i} for i in ids], **kw})


async def _minggu(klien, h, tgl, **kw):
    r = await klien.get("/api/visit-plans", headers=h, params={"week": tgl, **kw})
    assert r.status_code == 200, r.text
    return r.json()


async def test_susun_rencana_urut_pindah_dan_batal(klien, db, uji):
    a, b, c = [await toko(db, uji["s1"], n) for n in ("Toko Aman", "Toko Baru", "Toko Cinta")]
    tgl = hari(1)
    r = await _tambah(klien, uji["h1"], tgl, a["id"], b["id"], c["id"], purpose="tawar", note="koleksi baru")
    assert r.status_code == 200, r.text
    w = await _minggu(klien, uji["h1"], tgl)
    assert w["week"] == senin(tgl) and len(w["days"]) == 7
    baris = [x for x in w["rows"] if x["date"] == tgl]
    assert [(x["customer_name"], x["urutan"], x["purpose"], x["status"]) for x in baris] == [
        ("Toko Aman", 1, "tawar", "rencana"), ("Toko Baru", 2, "tawar", "rencana"), ("Toko Cinta", 3, "tawar", "rencana")]
    # toko yang sama di hari yang sama tidak menjadi dua baris (klik ganda / kirim ulang)
    await _tambah(klien, uji["h1"], tgl, a["id"])
    assert len((await _minggu(klien, uji["h1"], tgl))["rows"]) == 3
    # urutan
    ids = [x["id"] for x in baris]
    r = await klien.post("/api/visit-plans/order", headers=uji["h1"], json={"date": tgl, "ids": [ids[2], ids[0], ids[1]]})
    assert r.status_code == 200, r.text
    assert [x["customer_name"] for x in (await _minggu(klien, uji["h1"], tgl))["rows"]] == ["Toko Cinta", "Toko Aman", "Toko Baru"]
    # pindah hari → masuk paling bawah hari tujuan; hari asal rapat kembali
    r = await klien.patch(f"/api/visit-plans/{ids[2]}", headers=uji["h1"], json={"date": hari(2), "purpose": "tagih", "note": "bawa nota"})
    assert r.status_code == 200 and (r.json()["date"], r.json()["purpose"], r.json()["note"]) == (hari(2), "tagih", "bawa nota")
    # batal, lalu direncanakan lagi
    assert (await klien.delete(f"/api/visit-plans/{ids[0]}", headers=uji["h1"])).status_code == 200
    assert ids[0] not in [x["id"] for x in (await _minggu(klien, uji["h1"], tgl))["rows"]]
    await _tambah(klien, uji["h1"], tgl, a["id"], purpose="hubungan")
    hidup = [x for x in (await _minggu(klien, uji["h1"], tgl))["rows"] if x["customer_id"] == a["id"]]
    assert [x["purpose"] for x in hidup] == ["hubungan"]


async def test_rencana_menolak_isian_salah(klien, db, uji):
    a = await toko(db, uji["s1"], "Toko Salah")
    for isi, kata in (({"date": "besok", "items": [{"customer_id": a["id"]}]}, "Tanggal"),
                      ({"date": hari(-1), "items": [{"customer_id": a["id"]}]}, "sudah lewat"),
                      ({"date": hari(1), "items": []}, "Pilih"),
                      ({"date": hari(1), "purpose": "jalan2", "items": [{"customer_id": a["id"]}]}, "Tujuan"),
                      ({"date": hari(1), "items": [{"customer_id": "cus_tidak_ada"}]}, "tidak ditemukan")):
        r = await klien.post("/api/visit-plans", headers=uji["h1"], json=isi)
        assert r.status_code in (400, 404) and kata in str(r.json()["detail"]), (isi, r.text)


async def test_cakupan_sales_dan_manajer(klien, db, uji):
    a, b = await toko(db, uji["s1"], "Toko Milik Satu"), await toko(db, uji["s2"], "Toko Milik Dua")
    assert (await _tambah(klien, uji["h1"], hari(3), b["id"])).status_code in (403, 404)      # toko sales lain
    await _tambah(klien, uji["h1"], hari(3), a["id"])
    pid = [x["id"] for x in (await _minggu(klien, uji["h1"], hari(3)))["rows"] if x["customer_id"] == a["id"]][0]
    assert (await klien.patch(f"/api/visit-plans/{pid}", headers=uji["h2"], json={"note": "x"})).status_code in (403, 404)
    assert (await klien.get("/api/visit-plans", headers=uji["h2"], params={"week": hari(3), "sales_id": uji["s1"]["id"]})).status_code == 403
    # manajer melihat dan menyusun rencana sales
    w = await _minggu(klien, uji["hm"], hari(3), sales_id=uji["s1"]["id"])
    assert pid in [x["id"] for x in w["rows"]] and w["sales_name"] == uji["s1"]["name"]
    r = await _tambah(klien, uji["hm"], hari(3), b["id"], sales_id=uji["s2"]["id"])
    assert r.status_code == 200, r.text
    assert b["id"] in [x["customer_id"] for x in (await _minggu(klien, uji["h2"], hari(3)))["rows"]]
    r = await _tambah(klien, uji["hm"], hari(3), a["id"], sales_id=uji["s2"]["id"])            # toko sales lain: sebut nama salesnya
    assert r.status_code == 403 and uji["s2"]["name"] in str(r.json()["detail"])


async def test_target_mingguan_dan_papan_tim(klien, db, uji):
    tim = (await klien.get("/api/visit-plans/team", headers=uji["hm"], params={"week": hari()})).json()
    assert tim["target"] == 0 and all(x["percent"] is None for x in tim["rows"])      # 0 = tanpa target
    await atur(klien, uji["adm"], "kunjungan.target_per_minggu", 4)
    try:
        a = await toko(db, uji["s1"], "Toko Target")
        await db.hr_visits.insert_many([
            {"id": f"visit_t{i}", "employee_id": f"emp_{uji['s1']['id']}", "employee_name": uji["s1"]["name"],     # data lama: tanpa user_id
             "customer_id": a["id"], "customer_name": a["name"], "date": hari(), "status": "done", "outcome": "order" if i else "other",
             "linked_so_id": "", "duration_min": 20, "entity_id": KSC, "created_at": saat(), "check_in": {"ts": saat()}} for i in range(2)])
        w = await _minggu(klien, uji["h1"], hari())
        assert (w["target"], w["done"], w["percent"]) == (4, 2, 50)
        tim = (await klien.get("/api/visit-plans/team", headers=uji["hm"], params={"week": hari()})).json()
        satu = next(x for x in tim["rows"] if x["sales_id"] == uji["s1"]["id"])
        assert (satu["done"], satu["target"], satu["percent"], satu["with_order"]) == (2, 4, 50, 1)
        assert uji["s2"]["id"] in [x["sales_id"] for x in tim["rows"]]                 # belum berkunjung tetap terlihat
        sendiri = (await klien.get("/api/visit-plans/team", headers=uji["h1"], params={"week": hari()})).json()
        assert [x["sales_id"] for x in sendiri["rows"]] == [uji["s1"]["id"]]
    finally:
        await atur(klien, uji["adm"], "kunjungan.target_per_minggu", 0)


async def test_usulan_toko(klien, db, uji):
    s = uji["s2"]
    lama = await toko(db, s, "Toko Lama Tak Dikunjungi")
    turun = await toko(db, s, "Toko Turun Beli")
    telat = await toko(db, s, "Toko Telat Bayar")
    segar = await toko(db, s, "Toko Baru Dikunjungi")
    await toko(db, uji["s1"], "Toko Sales Lain")
    kunjungan = {"employee_id": f"emp_{s['id']}", "employee_name": s["name"], "status": "done", "outcome": "other", "entity_id": KSC,
                 "created_at": saat(), "check_in": {"ts": saat()}}
    await db.hr_visits.insert_many([
        {**kunjungan, "id": "visit_u1", "customer_id": lama["id"], "customer_name": lama["name"], "date": hari(-45)},
        *[{**kunjungan, "id": f"visit_u{i}", "customer_id": t["id"], "customer_name": t["name"], "date": hari(-3)}
          for i, t in enumerate((turun, telat, segar), start=2)]])
    await pesanan(db, s, turun, nilai=10_000_000, dibuat=saat(-90))
    await pesanan(db, s, turun, nilai=2_000_000, dibuat=saat(-10))
    from services import kunjungan_usulan as usul

    async def tagihan(*_a, **_k):
        return [{"customer_id": telat["id"], "customer_name": telat["name"], "outstanding": 5_000_000.0, "overdue_amount": 3_000_000.0, "due_date": hari(-12),
                 "days_late": 12, "overdue": True, "peran_tagih": "penagih"}]
    asli, usul.collection_worklist = usul.collection_worklist, tagihan
    try:
        r = await klien.get("/api/visit-plans/suggestions", headers=uji["h2"], params={"week": hari()})
    finally:
        usul.collection_worklist = asli
    assert r.status_code == 200, r.text
    baris = {x["customer_id"]: x for x in r.json()["rows"]}
    jenis = {k: [y["jenis"] for y in v["alasan"]] for k, v in baris.items()}
    assert jenis[lama["id"]] == ["lama"] and "45 hari" in baris[lama["id"]]["alasan"][0]["teks"]
    assert jenis[turun["id"]] == ["turun"] and "80%" in baris[turun["id"]]["alasan"][0]["teks"]
    assert jenis[telat["id"]] == ["tagihan"] and "12 hari" in baris[telat["id"]]["alasan"][0]["teks"]
    assert segar["id"] not in baris
    assert "Toko Sales Lain" not in [x["customer_name"] for x in r.json()["rows"]]
    assert [x["customer_id"] for x in r.json()["rows"]][0] == telat["id"]              # yang menyangkut uang lebih dulu
    # yang sudah direncanakan minggu itu ditandai, tidak ditawarkan ulang
    await _tambah(klien, uji["h2"], hari(), telat["id"])
    usul.collection_worklist = tagihan
    try:
        r = await klien.get("/api/visit-plans/suggestions", headers=uji["h2"], params={"week": hari()})
    finally:
        usul.collection_worklist = asli
    assert telat["id"] not in [x["customer_id"] for x in r.json()["rows"]]


async def test_toko_belum_pernah_dikunjungi_ikut_diusulkan_dan_batasnya_pengaturan(klien, db, uji):
    baru = await toko(db, uji["s1"], "Toko Belum Pernah")
    async def ids():
        r = await klien.get("/api/visit-plans/suggestions", headers=uji["h1"], params={"week": hari()})
        return {x["customer_id"]: x for x in r.json()["rows"]}
    assert "Belum pernah" in (await ids())[baru["id"]]["alasan"][0]["teks"]
    await atur(klien, uji["adm"], "kunjungan.hari_tanpa_kunjungan", 0)                   # 0 = tidak mengusulkan karena lama
    try:
        assert baru["id"] not in await ids()
    finally:
        await atur(klien, uji["adm"], "kunjungan.hari_tanpa_kunjungan", 30)


async def test_usulan_jatuh_tempo_hanya_yang_dekat(monkeypatch):
    """Tagihan yang jatuh tempo masih jauh tidak membuat toko diusulkan; batasnya 7 hari atau akhir minggu yang direncanakan."""
    from services import kunjungan_usulan as ku, work_desk_service

    async def daftar(*_a, **_k):
        return [{"customer_id": "dekat", "outstanding": 10, "days_late": -6}, {"customer_id": "jauh", "outstanding": 10, "days_late": -20}]

    async def jendela(*_a, **_k):
        return 30
    monkeypatch.setattr(ku, "collection_worklist", daftar)
    monkeypatch.setattr(work_desk_service, "jendela_tagih", jendela)
    t = await ku._tagihan({"id": "s"}, [KSC], 7)
    assert t["dekat"]["segera"] == 10 and t["jauh"]["segera"] == 0
