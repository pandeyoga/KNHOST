"""G1-B (pemilik 23 Des) — cetak ulang yang berhasil: roll tanpa tag tidak ditolak, satu dari banyak, dan tag lama tidak
pernah mati sebelum label barunya terkonfirmasi tercetak.

    python -m pytest -q -p no:cacheprovider -n0 backend/tests_mem/test_GB_G1B_cetak_ulang.py
"""
from __future__ import annotations

import pytest

from pembantu_prn import cetak, gudang, larik_tapis, nyalakan, printer, printer_siap, roll, tag_aktif, uid

KSC = "ent_ksc"
ULANG = "/api/rfid/print-jobs/ulang"


@pytest.fixture(autouse=True)
def _larik():
    with larik_tapis():
        yield


@pytest.fixture(autouse=True, scope="module")
def _indeks_per_modul():
    from services import rfid_print_service as rps
    rps._IDX_DONE = False
    yield
    rps._IDX_DONE = False


async def _tag(db, tid):
    return await db.rfid_tags.find_one({"id": tid}, {"_id": 0}) or {}


async def _r(db, r):
    return await db.inventory_rolls.find_one({"id": r["id"]}, {"_id": 0})


async def _job(db, jid):
    return await db.rfid_print_jobs.find_one({"id": jid}, {"_id": 0})


async def _hidup(db, r):
    return sorted([t["id"] async for t in db.rfid_tags.find(
        {"roll_id": r["id"], "status": {"$in": ["active", "pending_print"]}}, {"_id": 0, "id": 1})])


# ═══ roll tanpa tag RFID hidup ═══════════════════════════════════════════════════════════════════════════════════════
async def test_roll_tanpa_tag_printer_rfid_dapat_tag_baru(db, klien, kepala_admin):
    wh = await gudang(db)
    dev = await printer_siap(db, wh)
    tanpa, basi = await roll(db, wh, KSC), await roll(db, wh, KSC, rfid_tag_id="rtag_sudah_mati")
    r = await klien.post(ULANG, headers=kepala_admin, json={"roll_ids": [tanpa["id"], basi["id"]], "reason_code": "lost",
                                                            "printer_id": dev["id"]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["jumlah"], len(out["jobs"]), out["dilewati"]) == (2, 1, [])
    job = await _job(db, out["jobs"][0]["id"])
    assert (job["kind"], job["reason_code"], job["target_device_id"], job["warehouse_id"]) == ("rfid_tag", "lost", dev["id"], wh)
    assert "zpl" not in out["jobs"][0]["items"][0]                       # isi tulis chip tidak ke layar
    assert await cetak(db, dev) == [job["id"]]
    for r_, it in zip((tanpa, basi), job["items"]):
        cur = await _r(db, r_)
        assert (cur["rfid_tag_id"], cur["rfid_epc"]) == (it["tag_id"], it["epc"])
        assert (await _tag(db, it["tag_id"]))["status"] == "active"
    au = await db.audit_logs.find_one({"action": "rfid_labels_reprinted", "entity_id": job["id"]}, {"_id": 0})
    assert au["after"]["reason_code"] == "lost" and au["reason"] == "Label hilang"


async def test_roll_tanpa_tag_printer_qr_label_qr(db, klien, kepala_admin):
    """Printer yang hanya mencetak label QR → label QR; tidak ada tag RFID yang lahir atau mati."""
    wh = await gudang(db)
    dev = await printer_siap(db, wh)
    await db.rfid_devices.update_one({"id": dev["id"]}, {"$set": {"capabilities": ["qr"]}})
    tanpa, ber = await roll(db, wh, KSC), await roll(db, wh, KSC)
    t = await tag_aktif(db, ber)
    r = await klien.post(ULANG, headers=kepala_admin, json={"roll_ids": [tanpa["id"], ber["id"]], "reason_code": "damaged",
                                                            "printer_id": dev["id"]})
    assert r.status_code == 200, r.text
    job = r.json()["jobs"][0]
    assert job["kind"] == "qr_label" and [i["tag_id"] for i in job["items"]] == [None, None]
    assert await cetak(db, dev) == [job["id"]]
    assert await _hidup(db, tanpa) == [] and await _hidup(db, ber) == [t["id"]]


async def test_pintu_cetak_ulang_lama_tidak_menolak_roll_tanpa_tag(db, klien, kepala_admin):
    """Bukti masalah: `reprint-label` (juga dipakai alat pindai) dulu 400 untuk roll tanpa tag RFID hidup."""
    wh = await gudang(db)
    r_ = await roll(db, wh, KSC)
    r = await klien.post(f"/api/rfid/rolls/{r_['id']}/reprint-label", headers=kepala_admin,
                         json={"reason_code": "text_lost", "note": "label hilang di rak"})
    assert r.status_code == 200, r.text
    assert r.json()["item_count"] == 1 and r.json()["items"][0]["roll_id"] == r_["id"]


# ═══ tag lama tidak mati sebelum label baru terkonfirmasi ═════════════════════════════════════════════════════════════
async def test_tag_lama_berlaku_sampai_label_baru_tercetak(db, klien, kepala_admin):
    wh = await gudang(db)
    dev = await printer(db, wh, capabilities=["rfid"])                    # printer mati
    r_ = await roll(db, wh, KSC)
    t = await tag_aktif(db, r_)
    await db.inventory_rolls.update_one({"id": r_["id"]}, {"$set": {"journey.verified_tag_id": t["id"]}})
    r = await klien.post(ULANG, headers=kepala_admin, json={"roll_ids": [r_["id"]], "reason_code": "damaged",
                                                            "printer_id": dev["id"]})
    assert r.status_code == 200, r.text                                   # dulu 409 PRINTER_TIDAK_SIAP
    out = r.json()
    assert "Menunggu printer" in out["printer_warning"] and "menyala" in out["printer_warning"]
    it = out["jobs"][0]["items"][0]
    cur = await _r(db, r_)
    assert (cur["rfid_tag_id"], cur["rfid_epc"], cur["journey"]["verified_tag_id"]) == (t["id"], t["epc"], t["id"])
    assert (await _tag(db, t["id"]))["status"] == "active" and it["epc"] != t["epc"]
    # printer menyala → label keluar → baru saat itu tag ditukar
    await nyalakan(db, dev)
    assert await cetak(db, dev) == [out["jobs"][0]["id"]]
    cur, lama, baru = await _r(db, r_), await _tag(db, t["id"]), await _tag(db, it["tag_id"])
    assert (cur["rfid_tag_id"], cur["rfid_epc"]) == (it["tag_id"], it["epc"]) and "verified_tag_id" not in cur["journey"]
    assert (baru["status"], lama["status"], lama["retire_reason"]) == ("active", "retired", "replaced:damaged")
    assert lama["replaced_by_tag_id"] == baru["id"] and not lama.get("replacement_tag_id")
    assert await _hidup(db, r_) == [baru["id"]]


async def test_gagal_di_tengah_tidak_mematikan_tag_lama(db):
    for hasil in ("failed", "unknown"):
        await _gagal_di_tengah(db, hasil)


async def _gagal_di_tengah(db, hasil):
    from services import rfid_print_service as rps
    from services.rfid_print_ulang import cetak_ulang
    wh = await gudang(db)
    dev = await printer_siap(db, wh)
    r_ = await roll(db, wh, KSC)
    t = await tag_aktif(db, r_)
    out = await cetak_ulang([r_["id"]], [KSC], "Uji G1B", reason_code="damaged", printer_id=dev["id"])
    jid, it = out["jobs"][0]["id"], out["jobs"][0]["items"][0]
    await cetak(db, dev, hasil)
    assert (await _tag(db, t["id"]))["status"] == "active" and (await _r(db, r_))["rfid_tag_id"] == t["id"]
    # diputus "cetak ulang" → label baru lagi ber-EPC LAIN ke printer yang sama; tag lama tetap berlaku sampai tercetak
    res = await rps.resolve_item(jid, it["item_id"], [KSC], "Uji G1B", "reprint", "label keluar kusut")
    baru = await _job(db, res["reprint_job"]["id"])
    epc2 = baru["items"][0]["epc"]
    assert len({t["epc"], it["epc"], epc2}) == 3 and baru["target_device_id"] == dev["id"]
    assert (await _tag(db, it["tag_id"]))["status"] == "retired" and (await _tag(db, t["id"]))["status"] == "active"
    await cetak(db, dev)
    assert (await _r(db, r_))["rfid_epc"] == epc2 and (await _tag(db, t["id"]))["status"] == "retired"
    assert await _hidup(db, r_) == [baru["items"][0]["tag_id"]]


async def test_putusan_gagal_dan_batal_tag_lama_utuh(db):
    from services import rfid_print_service as rps
    from services.rfid_print_ulang import cetak_ulang
    wh = await gudang(db)
    dev = await printer_siap(db, wh)
    a, b = await roll(db, wh, KSC), await roll(db, wh, KSC)
    ta, tb = await tag_aktif(db, a), await tag_aktif(db, b)
    ja = (await cetak_ulang([a["id"]], [KSC], "Uji G1B", reason_code="damaged", printer_id=dev["id"]))["jobs"][0]
    await cetak(db, dev, "failed")
    await rps.resolve_item(ja["id"], ja["items"][0]["item_id"], [KSC], "Uji G1B", "confirm_failed", "label rusak, dibuang")
    jb = (await cetak_ulang([b["id"]], [KSC], "Uji G1B", reason_code="lost", printer_id=dev["id"]))["jobs"][0]
    out = await rps.cancel_items(jb["id"], actor="Uji G1B", note="label lama ketemu", scope_ids=[KSC])
    assert out["kept_epcs"] == [tb["epc"]] and out["retired_epcs"] == [jb["items"][0]["epc"]]
    for r_, t in ((a, ta), (b, tb)):
        assert await _hidup(db, r_) == [t["id"]] and (await _r(db, r_))["rfid_tag_id"] == t["id"]
        assert not (await _tag(db, t["id"])).get("replacement_tag_id")
        # dan bisa dicetak ulang lagi
        ulang = await cetak_ulang([r_["id"]], [KSC], "Uji G1B", reason_code="damaged", printer_id=dev["id"])
        assert ulang["jumlah"] == 1


async def test_proses_mati_di_tengah_pembuatan_job_tidak_mengunci_roll(db, monkeypatch):
    """Galat saat job disimpan → tidak ada tag yang berubah; klaim yatim (proses mati) dilepas sesudah selangnya."""
    from services import rfid_print_service as rps
    from services import rfid_service
    from services.rfid_print_ulang import cetak_ulang
    wh = await gudang(db)
    r_ = await roll(db, wh, KSC)
    t = await tag_aktif(db, r_)

    async def _gagal(*_a, **_k):
        raise RuntimeError("uji: basis data putus")
    asli = rps._new_job
    monkeypatch.setattr(rps, "_new_job", _gagal)
    with pytest.raises(RuntimeError):
        await cetak_ulang([r_["id"]], [KSC], "Uji G1B", reason_code="damaged")
    monkeypatch.setattr(rps, "_new_job", asli)
    assert await _hidup(db, r_) == [t["id"]] and not (await _tag(db, t["id"])).get("replacement_tag_id")
    # proses mati total sesudah calon tag lahir: tidak ada job-nya
    calon = await rfid_service.encode_tag(r_["id"], [KSC], epc=await rps.allocate_epc(), actor_name="mati",
                                          status="pending_print", pengganti_dari=await _tag(db, t["id"]),
                                          extra={"print_job_id": "rpj_tidak_ada"})
    with pytest.raises(rps.HTTPException) as e:
        await cetak_ulang([r_["id"]], [KSC], "Uji G1B", reason_code="damaged")
    assert e.value.status_code == 409
    await db.rfid_tags.update_one({"id": calon["id"]}, {"$set": {"encoded_at": "2026-01-01T00:00:00+00:00"}})
    out = await cetak_ulang([r_["id"]], [KSC], "Uji G1B", reason_code="damaged")
    assert out["jumlah"] == 1 and (await _tag(db, calon["id"]))["status"] == "retired"
    assert (await _tag(db, t["id"]))["status"] == "active"


async def test_label_pengganti_basi_tidak_dicetak(db):
    """Selagi label pengganti menunggu, roll berangkat atau tagnya diganti alat pindai → label itu batal saat akan dicetak."""
    from services import rfid_print_service as rps
    from services import rfid_service
    from services.rfid_print_ulang import cetak_ulang
    wh = await gudang(db)
    dev = await printer_siap(db, wh)
    jalan, ganti = await roll(db, wh, KSC), await roll(db, wh, KSC)
    tj, tg = await tag_aktif(db, jalan), await tag_aktif(db, ganti)
    job = (await cetak_ulang([jalan["id"], ganti["id"]], [KSC], "Uji G1B", reason_code="damaged",
                             printer_id=dev["id"]))["jobs"][0]
    await db.inventory_rolls.update_one({"id": jalan["id"]}, {"$set": {"active_movement": {"id": "mv", "number": "TRF-9"}}})
    await rfid_service.retire_tag(tg["id"], [KSC])
    c72 = await rfid_service.encode_tag(ganti["id"], [KSC], epc=await rps.allocate_epc(), actor_name="C72")
    await cetak(db, dev)
    items = {i["roll_id"]: i for i in (await _job(db, job["id"]))["items"]}
    assert [items[x["id"]]["status"] for x in (jalan, ganti)] == ["cancelled", "cancelled"]
    assert items[jalan["id"]]["resolution"]["reason"] == "roll_bergerak"
    assert items[ganti["id"]]["resolution"]["reason"] == "tag_berubah"
    assert await _hidup(db, jalan) == [tj["id"]] and await _hidup(db, ganti) == [c72["id"]]


async def test_tandai_manual_tag_lama_berlaku_sampai_chip_terbaca(db):
    from services import rfid_print_service as rps
    from services.rfid_print_ulang import cetak_ulang
    wh = await gudang(db)
    await db.rfid_devices.update_many({"type": "printer"}, {"$set": {"enabled": False}})   # tidak ada printer sama sekali
    r_ = await roll(db, wh, KSC)
    t = await tag_aktif(db, r_)
    job = (await cetak_ulang([r_["id"]], [KSC], "Uji G1B", reason_code="damaged"))["jobs"][0]
    await rps.mark_printed(job["id"], [KSC], "Uji G1B")
    it = (await _job(db, job["id"]))["items"][0]
    assert (await _r(db, r_))["rfid_tag_id"] == t["id"] and (await _tag(db, t["id"]))["status"] == "active"
    s = await rps.start_verify(job["id"], [KSC], "Uji G1B")
    await rps.scan_session(s["id"], [it["epc"]], [KSC], ["print_verify"], "device", "Uji", "dev_c5")
    assert (await rps.complete_verify(s["id"], [KSC]))["result"] == "clean"
    cur = await _r(db, r_)
    assert cur["rfid_tag_id"] == it["tag_id"] and cur["journey"]["verified_tag_id"] == it["tag_id"]
    assert await _hidup(db, r_) == [it["tag_id"]] and (await _tag(db, t["id"]))["status"] == "retired"


# ═══ satu dari banyak · job ganda · EPC tidak pernah dua kali ══════════════════════════════════════════════════════════
async def test_satu_dari_banyak_roll_dokumen(db, klien, kepala_admin):
    wh = await gudang(db)
    dev = await printer_siap(db, wh)
    rolls = [await roll(db, wh, KSC) for _ in range(5)]
    tags = [await tag_aktif(db, x) for x in rolls]
    r = await klien.post(ULANG, headers=kepala_admin, json={"roll_ids": [rolls[3]["id"]], "reason_code": "wrong_roll",
                                                            "printer_id": dev["id"]})
    assert r.status_code == 200 and r.json()["jumlah"] == 1, r.text
    await cetak(db, dev)
    st = [(await _tag(db, t["id"]))["status"] for t in tags]
    assert st == ["active", "active", "active", "retired", "active"]


async def test_klik_dobel_satu_job(db, klien, kepala_admin):
    wh = await gudang(db)
    dev = await printer_siap(db, wh)
    qr = await printer_siap(db, wh)
    await db.rfid_devices.update_one({"id": qr["id"]}, {"$set": {"capabilities": ["qr"]}})
    ber, tanpa, lbl = await roll(db, wh, KSC), await roll(db, wh, KSC), await roll(db, wh, KSC)
    await tag_aktif(db, ber)
    n = await db.rfid_print_jobs.count_documents({})
    for r_, d in ((ber, dev), (tanpa, dev), (lbl, qr)):
        isi = {"roll_ids": [r_["id"]], "reason_code": "damaged", "printer_id": d["id"]}
        a = await klien.post(ULANG, headers=kepala_admin, json=isi)
        b = await klien.post(ULANG, headers=kepala_admin, json=isi)
        assert (a.status_code, b.status_code) == (200, 409), b.text
        assert a.json()["jobs"][0]["job_number"] in b.text                 # menyebut antrean yang masih menunggu
        assert await db.rfid_print_jobs.count_documents({"items.roll_id": r_["id"]}) == 1
    assert await db.rfid_print_jobs.count_documents({}) == n + 3
    # permintaan ganda dari jaringan (kunci sama) → jawaban yang sama, tanpa job baru
    r4 = await roll(db, wh, KSC)
    h = {**kepala_admin, "Idempotency-Key": uid("k")}
    isi = {"roll_ids": [r4["id"]], "reason_code": "damaged", "printer_id": dev["id"]}
    a, b = await klien.post(ULANG, headers=h, json=isi), await klien.post(ULANG, headers=h, json=isi)
    assert a.status_code == b.status_code == 200 and a.json()["jobs"][0]["id"] == b.json()["jobs"][0]["id"]
    # label QR yang sudah keluar boleh dicetak ulang lagi
    await cetak(db, qr)
    c = await klien.post(ULANG, headers=kepala_admin, json={"roll_ids": [lbl["id"]], "reason_code": "lost",
                                                            "printer_id": qr["id"]})
    assert c.status_code == 200, c.text


async def test_epc_tidak_pernah_dicetak_dua_kali(db):
    from services.rfid_print_ulang import cetak_ulang
    wh = await gudang(db)
    dev = await printer_siap(db, wh)
    r_ = await roll(db, wh, KSC)
    for _ in range(4):
        await cetak_ulang([r_["id"]], [KSC], "Uji G1B", reason_code="damaged", printer_id=dev["id"])
        await cetak(db, dev)
    epc = [i["epc"] async for j in db.rfid_print_jobs.find({"items.roll_id": r_["id"]}) for i in j["items"]]
    assert len(epc) == len(set(epc)) == 4 and len(await _hidup(db, r_)) == 1


async def test_tag_yang_belum_pernah_tercetak_memakai_epc_nya_sendiri(db):
    from services import rfid_print_service as rps
    from services import rfid_service
    from services.rfid_print_ulang import cetak_ulang, pratinjau
    wh = await gudang(db)
    dev = await printer_siap(db, wh)
    r_ = await roll(db, wh, KSC)
    tag = await rfid_service.encode_tag(r_["id"], [KSC], epc=await rps.allocate_epc(), actor_name="Uji", status="pending_print")
    await db.rfid_tags.update_one({"id": tag["id"]}, {"$set": {"epc_source": "system"}})
    pv = await pratinjau([r_["id"]], [KSC], printer_id=dev["id"])
    assert [x["aksi"] for x in pv["rows"]] == ["tag_ada"]
    out = await cetak_ulang([r_["id"]], [KSC], "Uji G1B", reason_code="lost", printer_id=dev["id"])
    assert out["jobs"][0]["items"][0]["epc"] == tag["epc"]


# ═══ alasan · campuran · izin ═══════════════════════════════════════════════════════════════════════════════════════
async def test_alasan_singkat_catatan_hanya_untuk_lainnya(db, klien, kepala_admin):
    wh = await gudang(db)
    r_ = await roll(db, wh, KSC)
    pv = await klien.post(ULANG + "/preview", headers=kepala_admin, json={"roll_ids": [r_["id"]]})
    assert [a["label"] for a in pv.json()["alasan"]] == ["Label rusak", "Label hilang", "Salah tempel", "Lainnya"]
    r = await klien.post(ULANG, headers=kepala_admin, json={"roll_ids": [r_["id"]], "reason_code": "other"})
    assert r.status_code == 400 and "Lainnya" in r.text
    r = await klien.post(ULANG, headers=kepala_admin, json={"roll_ids": [r_["id"]], "reason_code": "ngawur"})
    assert r.status_code == 400
    r = await klien.post(ULANG, headers=kepala_admin, json={"roll_ids": [r_["id"]], "reason_code": "other",
                                                            "note": "warna label pudar"})
    assert r.status_code == 200, r.text


async def test_campuran_dilewati_beralasan_per_gudang_satu_job(db, klien, kepala_admin):
    wh1, wh2 = await gudang(db), await gudang(db)
    dev = await printer_siap(db, wh1)
    a, b, gerak, jual = (await roll(db, wh1, KSC), await roll(db, wh2, KSC), await roll(db, wh1, KSC),
                         await roll(db, wh1, KSC, status="sold", qty=0))
    await db.inventory_rolls.update_one({"id": gerak["id"]}, {"$set": {"active_movement": {"id": "m", "number": "TRF-7"}}})
    ids = [a["id"], gerak["id"], b["id"], jual["id"]]
    n_tag, n_job = await db.rfid_tags.count_documents({}), await db.rfid_print_jobs.count_documents({})
    pv = (await klien.post(ULANG + "/preview", headers=kepala_admin, json={"roll_ids": ids, "printer_id": dev["id"]})).json()
    assert [x["aksi"] for x in pv["rows"]] == ["tag_baru", "lewati", "tag_baru", "lewati"] and pv["jumlah"] == 2
    assert (await db.rfid_tags.count_documents({}), await db.rfid_print_jobs.count_documents({})) == (n_tag, n_job)
    r = await klien.post(ULANG, headers=kepala_admin, json={"roll_ids": ids, "reason_code": "damaged", "printer_id": dev["id"]})
    out = r.json()
    assert r.status_code == 200 and len(out["jobs"]) == 2 and out["jumlah"] == 2, r.text
    assert {j["warehouse_id"] for j in out["jobs"]} == {wh1, wh2}
    assert [(d["roll_id"], d["code"]) for d in out["dilewati"]] == [(gerak["id"], "bergerak"), (jual["id"], "bukan_stok")]
    assert len(await cetak(db, dev)) == 2                                 # dua gudang, satu printer


async def test_izin_cetak_cukup_tanpa_persetujuan(db, klien, akun, sesi, peran_tanpa_acuan):
    wh = await gudang(db)
    r_ = await roll(db, wh, KSC)
    await tag_aktif(db, r_)
    lihat = await sesi(await akun(await peran_tanpa_acuan({"wms": ["view"]}, label="Lihat G1B")))
    cetaknya = await sesi(await akun(await peran_tanpa_acuan({"wms": ["view", "print"]}, label="Cetak G1B")))
    isi = {"roll_ids": [r_["id"]], "reason_code": "damaged"}
    assert (await klien.post(ULANG, headers=lihat, json=isi)).status_code == 403
    assert (await klien.post(ULANG + "/preview", headers=lihat, json={"roll_ids": [r_["id"]]})).status_code == 403
    r = await klien.post(ULANG, headers=cetaknya, json=isi)
    assert r.status_code == 200, r.text


async def test_daftar_label_satu_dokumen(db, klien, kepala_admin, akun, sesi, peran_tanpa_acuan):
    """Penerimaan / potong / opname: daftar roll dokumen untuk dicentang; roll di luar cakupan & yang sudah keluar tidak ikut."""
    wh = await gudang(db)
    tugas, sesi_opname = uid("tsk"), uid("cc")
    a = await roll(db, wh, KSC, grn_task_id=tugas, created_at="2026-12-20T01:00:00+00:00")
    b = await roll(db, wh, KSC, grn_task_id=tugas, dye_lot="KJ3", created_at="2026-12-20T02:00:00+00:00")
    await roll(db, wh, KSC, grn_task_id=tugas, status="sold", qty=0)
    pt_lain = await roll(db, wh, "ent_kanda", grn_task_id=tugas, created_at="2026-12-20T03:00:00+00:00")
    anak = await roll(db, wh, KSC, parent_roll_id=a["id"])
    op = await roll(db, wh, KSC, registration={"session_id": sesi_opname, "line_id": "ln1"})
    t = await tag_aktif(db, a)
    url = "/api/rfid/label-dokumen"
    h = await sesi(await akun("warehouse"))
    r = await klien.get(url, headers=h, params={"source": f"grn:{tugas}"})
    assert r.status_code == 200, r.text
    rows = r.json()["rolls"]
    # G3-A — orang gudang bekerja per gudang: roll PT lain di gudangnya ikut tampil
    assert [x["id"] for x in rows] == [a["id"], b["id"], pt_lain["id"]] and r.json()["terpotong"] is False
    assert (rows[0]["roll_no"], rows[0]["epc_tail"], rows[1]["epc_tail"]) == (a["roll_no"], t["epc"][-6:], "")
    assert rows[0]["warehouse_id"] == wh and rows[0]["product_name"]
    assert [x["lot"] for x in rows] == ["LOT-PRN", "KJ3", "LOT-PRN"]      # sama dengan rincian roll, bukan "LOT-000000" di label
    for src, x in ((f"cut:{a['id']}", anak), (f"reg:{sesi_opname}", op)):
        r = await klien.get(url, headers=h, params={"source": src})
        assert [y["id"] for y in r.json()["rolls"]] == [x["id"]], src
    lihat = await sesi(await akun(await peran_tanpa_acuan({"wms": ["view"]}, label="Lihat label G1B")))
    assert (await klien.get(url, headers=lihat, params={"source": f"grn:{tugas}"})).status_code == 403
    assert (await klien.get(url, headers=kepala_admin, params={"source": "ngawur"})).status_code == 400
