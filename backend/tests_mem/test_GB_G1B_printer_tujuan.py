"""G1-B (pemilik 23 Des) — printer tujuan bebas gudang: gudang tanpa printer, printer mati lalu menyala, pindah printer,
batal, dan printer lama yang sudah terpasang tetap bekerja.

    python -m pytest -q -p no:cacheprovider -n0 backend/tests_mem/test_GB_G1B_printer_tujuan.py
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from pembantu_prn import cetak, gudang, larik_tapis, nyalakan, printer, printer_siap, roll, tag_aktif, uid

KSC = "ent_ksc"
JOBS = "/api/rfid/print-jobs"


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


async def _dev(db, d):
    return await db.rfid_devices.find_one({"id": d["id"]}, {"_id": 0})


async def _job(db, jid):
    return await db.rfid_print_jobs.find_one({"id": jid}, {"_id": 0})


async def test_daftar_semua_printer_aktif_sendiri_dan_siap_di_atas(db, klien, akun, sesi):
    wh, lain = await gudang(db, "Sendiri"), await gudang(db, "Lain")
    s_mati = await printer(db, wh, name="A mati sendiri", capabilities=["rfid"])
    s_siap = await printer_siap(db, wh, name="Z siap sendiri", location="Meja depan")
    l_siap = await printer_siap(db, lain, name="B siap lain")
    l_mati = await printer(db, lain, name="C mati lain", capabilities=["qr"])
    l_kertas = await printer_siap(db, lain, state="paper_out", name="D kertas lain")
    await printer(db, lain, name="nonaktif", enabled=False)
    h = await sesi(await akun("warehouse"))
    r = await klien.get("/api/rfid/printers/tujuan", headers=h, params={"warehouse_id": wh})
    assert r.status_code == 200, r.text
    milik = {d["id"] for d in (s_mati, s_siap, l_siap, l_mati, l_kertas)}
    rows = [p for p in r.json()["printers"] if p["id"] in milik]
    assert [p["id"] for p in rows] == [s_siap["id"], l_siap["id"], s_mati["id"], l_mati["id"], l_kertas["id"]]
    assert "nonaktif" not in [p["nama"] for p in r.json()["printers"]]
    top = rows[0]
    assert (top["nama"], top["siap"], top["status_label"], top["gudang_sendiri"]) == ("Z siap sendiri", True, "Siap", True)
    assert "Meja depan" in top["lokasi"] and "Sendiri" in top["lokasi"] and "api_key" not in top
    assert rows[2]["status"] == "mati" and rows[4]["status_label"] == "Kertas habis"
    # hanya printer yang bisa mencetak jenis label itu
    r = await klien.get("/api/rfid/printers/tujuan", headers=h, params={"warehouse_id": wh, "kind": "qr_label"})
    assert {p["id"] for p in r.json()["printers"]} & milik == {l_mati["id"]}


async def test_gudang_tanpa_printer_memakai_printer_gudang_lain(db, klien, akun, sesi):
    wh, jauh = await gudang(db, "Tanpa"), await gudang(db, "Jauh")
    dev = await printer_siap(db, jauh)
    lama = await printer_siap(db, jauh)                                   # printer lain di gudang yang sama
    r_ = await roll(db, wh, KSC)
    u = await akun("warehouse")
    h = await sesi(u)
    r = await klien.post(JOBS, headers=h, json={"roll_ids": [r_["id"]], "printer_id": dev["id"]})
    assert r.status_code == 200, r.text
    job = await _job(db, r.json()["id"])
    assert (job["warehouse_id"], job["target_device_id"], job["target_warehouse_id"]) == (wh, dev["id"], jauh)
    assert job["warehouse_name"].endswith("Tanpa") and job["items"][0]["label"]["roll_no"] == r_["roll_no"]
    assert await cetak(db, lama) == []                                    # bukan printer tujuannya
    assert await cetak(db, dev) == [job["id"]]
    assert (await db.rfid_tags.find_one({"roll_id": r_["id"]}))["status"] == "active"
    # diingat per pengguna; pengguna lain tidak terpengaruh
    r = await klien.get("/api/rfid/printers/tujuan", headers=h, params={"warehouse_id": wh, "kind": "rfid_tag"})
    assert r.json()["dipilih"] == dev["id"]
    r = await klien.get("/api/rfid/printers/tujuan", headers=await sesi(await akun("warehouse")))
    assert r.json()["dipilih"] is None


async def test_tanpa_pilihan_perilaku_lama(db):
    """Job tanpa printer tujuan tetap hanya diambil printer di gudang roll."""
    from services import rfid_print_service as rps
    wh, jauh = await gudang(db), await gudang(db)
    dekat, luar = await printer_siap(db, wh), await printer_siap(db, jauh)
    r_ = await roll(db, wh, KSC)
    job = await rps.create_print_job([r_["id"]], [KSC], "Uji G1B")
    assert await cetak(db, luar) == [] and await cetak(db, dekat) == [job["id"]]


async def test_printer_mati_menunggu_lalu_menyala(db, klien, kepala_admin):
    wh, jauh = await gudang(db), await gudang(db)
    dev = await printer(db, jauh, capabilities=["rfid"], name="CP30 Jauh")
    r_ = await roll(db, wh, KSC)
    r = await klien.post(JOBS, headers=kepala_admin, json={"roll_ids": [r_["id"]], "printer_id": dev["id"]})
    assert r.status_code == 200, r.text
    jid = r.json()["id"]
    d = (await klien.get(f"{JOBS}/{jid}", headers=kepala_admin)).json()
    assert d["status"] == "queued" and d["bisa_pindah"] is True and d["printer"]["state"] == "offline"
    assert d["printer"]["warning"].startswith("Menunggu printer CP30 Jauh menyala")
    q = (await klien.get("/api/rfid/printers/queue", headers=kepala_admin, params={"warehouse_id": jauh})).json()
    assert [j["id"] for j in q["jobs"]] == [jid] and "Menunggu printer" in q["jobs"][0]["printer_warning"]
    st = (await klien.get("/api/rfid/printer-status", headers=kepala_admin, params={"warehouse_id": jauh})).json()
    assert st["warehouses"][0]["stuck"] is True and st["warehouses"][0]["queued_labels"] == 1
    await nyalakan(db, dev)
    assert await cetak(db, dev) == [jid]
    d = (await klien.get(f"{JOBS}/{jid}", headers=kepala_admin)).json()
    assert d["status"] == "printed" and d["bisa_pindah"] is False


async def test_pindah_printer_lepas_klaim_printer_lama(db, klien, akun, sesi):
    from services import rfid_printer_protocol as prn
    wh, jauh = await gudang(db), await gudang(db)
    lama, baru = await printer_siap(db, wh), await printer_siap(db, jauh)
    rolls = [await roll(db, wh, KSC) for _ in range(2)]
    h = await sesi(await akun("warehouse"))
    jid = (await klien.post(JOBS, headers=h, json={"roll_ids": [x["id"] for x in rolls], "printer_id": lama["id"]})).json()["id"]
    k = (await prn.claim_jobs(await _dev(db, lama), 1, None, contract=True))["jobs"][0]      # diambil, belum mulai
    r = await klien.post(f"{JOBS}/{jid}/pindah-printer", headers=h, json={"printer_id": baru["id"]})
    assert r.status_code == 200 and r.json()["target_device_name"] == baru["name"], r.text
    # printer lama tidak bisa lagi memulai label dari job itu
    with pytest.raises(HTTPException) as e:
        await prn.start_items(await _dev(db, lama), jid, k["lease"]["attempt_id"], [k["items"][0]["item_id"]], k["revision"])
    assert e.value.status_code in (404, 409)
    assert await cetak(db, lama) == [] and await cetak(db, baru) == [jid]
    assert {i["status"] for i in (await _job(db, jid))["items"]} == {"confirmed"}
    au = await db.audit_logs.find_one({"action": "rfid_print_job_moved", "entity_id": jid}, {"_id": 0})
    assert (au["after"]["dari"], au["after"]["ke"]) == (lama["name"], baru["name"])


async def test_dipindah_di_sela_klaim_printer_lama_tidak_menerima_labelnya(db, klien, monkeypatch):
    """Ditemukan di server MongoDB asli: label dipindah tepat sesudah printer lama menguncinya, sebelum datanya dibaca
    ulang. Dulu printer lama tetap menerima label itu dengan klaim kosong (atau klaim printer lain)."""
    import mongomock.collection as mc

    from services import rfid_print_ulang as ulang
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    lama, baru = await printer_siap(db, wh), await printer_siap(db, await gudang(db))
    r_ = await roll(db, wh, KSC)
    jid = (await ulang.cetak_ulang([r_["id"]], [KSC], "Uji G1B", reason_code="damaged",
                                   printer_id=lama["id"]))["jobs"][0]["id"]
    asli, sekali = mc.Collection.find_one_and_update, []

    def beradu(self, saring, ubah, *a, **k):
        hasil = asli(self, saring, ubah, *a, **k)
        if hasil and "lease" in ubah.get("$set", {}) and not sekali:
            sekali.append(1)
            self.update_one({"id": jid}, {"$unset": {"lease": ""}, "$inc": {"revision": 1}, "$set": {
                "target_device_id": baru["id"], "target_warehouse_id": baru["warehouse_id"]}})
        return hasil
    monkeypatch.setattr(mc.Collection, "find_one_and_update", beradu)
    got = await prn.claim_jobs(await _dev(db, lama), 1, None, contract=True)
    assert sekali and got["jobs"] == []
    monkeypatch.setattr(mc.Collection, "find_one_and_update", asli)
    assert await cetak(db, baru) == [jid]


async def test_label_sedang_dicetak_tidak_bisa_dipindah(db, klien, kepala_admin):
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    lama, baru, qr = await printer_siap(db, wh), await printer_siap(db, wh), await printer(db, wh, capabilities=["qr"])
    rolls = [await roll(db, wh, KSC) for _ in range(2)]
    jid = (await klien.post(JOBS, headers=kepala_admin, json={"roll_ids": [x["id"] for x in rolls],
                                                              "printer_id": lama["id"]})).json()["id"]
    url = f"{JOBS}/{jid}/pindah-printer"
    assert (await klien.post(url, headers=kepala_admin, json={"printer_id": lama["id"]})).status_code == 400
    r = await klien.post(url, headers=kepala_admin, json={"printer_id": qr["id"]})
    assert r.status_code == 400 and "Label QR" in r.text                  # printer yang tidak bisa mencetak jenisnya
    assert (await klien.post(url, headers=kepala_admin, json={"printer_id": "tidak_ada"})).status_code == 404
    d = await _dev(db, lama)
    k = (await prn.claim_jobs(d, 1, None, contract=True))["jobs"][0]
    att, i0, i1 = k["lease"]["attempt_id"], k["items"][0]["item_id"], k["items"][1]["item_id"]
    await prn.start_items(d, jid, att, [i0])
    r = await klien.post(url, headers=kepala_admin, json={"printer_id": baru["id"]})
    assert r.status_code == 409 and "sudah mulai mencetak" in r.text, r.text
    # label pertama selesai, sisanya belum mulai → sisanya boleh pindah; hasil label pertama tidak hilang
    await prn.report_results(d, jid, att, [{"result_event_id": uid("r"), "item_id": i0, "print_status": "confirmed",
                                            "encode_status": "confirmed"}])
    r = await klien.post(url, headers=kepala_admin, json={"printer_id": baru["id"]})
    assert r.status_code == 200, r.text
    ulang = await prn.report_results(await _dev(db, lama), jid, att, [
        {"result_event_id": uid("r"), "item_id": i0, "print_status": "confirmed", "encode_status": "confirmed"}])
    assert ulang                                                          # printer lama masih boleh melapor hasilnya
    assert await cetak(db, baru) == [jid]
    items = (await _job(db, jid))["items"]
    assert [i["status"] for i in items] == ["confirmed", "confirmed"] and items[1]["start_device_id"] == baru["id"]
    assert i1 == items[1]["item_id"]


async def test_batal_oleh_pembuat_atau_pemegang_persetujuan(db, klien, akun, sesi, kepala_admin):
    wh = await gudang(db)
    dev = await printer(db, wh, capabilities=["rfid"])
    pembuat, orang_lain = await sesi(await akun("warehouse")), await sesi(await akun("warehouse"))

    async def _buat():
        r_ = await roll(db, wh, KSC)
        t = await tag_aktif(db, r_)
        r = await klien.post(JOBS + "/ulang", headers=pembuat, json={"roll_ids": [r_["id"]], "reason_code": "damaged",
                                                                     "printer_id": dev["id"]})
        assert r.status_code == 200, r.text
        return r.json()["jobs"][0]["id"], t
    jid, t = await _buat()
    isi = {"reason": "salah pilih roll"}
    # layar menampilkan tombol Batalkan menurut jawaban server, sama dengan pagar endpoint-nya
    boleh = [(await klien.get(f"{JOBS}/{jid}", headers=h)).json().get("bisa_batal") for h in (pembuat, orang_lain, kepala_admin)]
    assert boleh == [True, False, True]
    assert (await klien.post(f"{JOBS}/{jid}/cancel", headers=orang_lain, json=isi)).status_code == 403
    r = await klien.post(f"{JOBS}/{jid}/cancel", headers=pembuat, json=isi)
    assert r.status_code == 200 and r.json()["job_status"] == "cancelled" and r.json()["kept_epcs"] == [t["epc"]], r.text
    assert (await db.rfid_tags.find_one({"id": t["id"]}))["status"] == "active"
    jid, _t = await _buat()
    assert (await klien.post(f"{JOBS}/{jid}/cancel", headers=kepala_admin, json=isi)).status_code == 200


async def test_printer_tujuan_tidak_sah_ditolak_jelas(db, klien, kepala_admin):
    wh = await gudang(db)
    qr = await printer(db, wh, capabilities=["qr"])
    off = await printer(db, wh, capabilities=["rfid"], enabled=False)
    r_ = await roll(db, wh, KSC)
    n = await db.rfid_print_jobs.count_documents({})
    for pid, kode in (("tidak_ada", 404), (qr["id"], 400), (off["id"], 400)):
        r = await klien.post(JOBS, headers=kepala_admin, json={"roll_ids": [r_["id"]], "printer_id": pid})
        assert r.status_code == kode, (pid, r.text)
    assert await db.rfid_print_jobs.count_documents({}) == n


async def test_petugas_berpagar_boleh_printer_gudang_lain(db, klien, akun, sesi, monkeypatch):
    """Pagar lokasi berlaku untuk ROLL, bukan untuk printer; petugas di tempat printer melihat label yang akan keluar."""
    from services import location_scope

    async def _nyala():
        return True
    monkeypatch.setattr(location_scope, "enforced", _nyala)
    wh, jauh = await gudang(db), await gudang(db)
    dev = await printer_siap(db, jauh)

    async def _petugas(gdg):
        u = await akun("warehouse")
        await db.users.update_one({"id": u["id"]}, {"$set": {"location_warehouse_ids": [gdg]}})
        return await sesi(await db.users.find_one({"id": u["id"]}, {"_id": 0}))
    sini, sana, luar = await _petugas(wh), await _petugas(jauh), await _petugas(await gudang(db))
    r_ = await roll(db, wh, KSC)
    r = await klien.get("/api/rfid/printers/tujuan", headers=sini, params={"warehouse_id": wh})
    assert dev["id"] in {p["id"] for p in r.json()["printers"]}
    r = await klien.post(JOBS + "/ulang", headers=sini, json={"roll_ids": [r_["id"]], "reason_code": "lost",
                                                              "printer_id": dev["id"]})
    assert r.status_code == 200, r.text
    jid = r.json()["jobs"][0]["id"]
    assert (await klien.get(f"{JOBS}/{jid}", headers=sana)).status_code == 200
    assert (await klien.get(f"{JOBS}/{jid}", headers=luar)).status_code == 403
    r = await klien.post(JOBS + "/ulang", headers=luar, json={"roll_ids": [r_["id"]], "reason_code": "lost"})
    assert r.status_code == 403                                           # roll di luar lokasi tugasnya


async def test_alat_pindai_gudang_tanpa_printer_tidak_ditolak(db):
    """Alat pindai genggam belum bisa memilih printer: gudang tanpa printer → printer yang siap di tempat lain."""
    from services import rfid_print_service as rps
    wh, jauh = await gudang(db), await gudang(db)
    await db.rfid_devices.update_many({"type": "printer"}, {"$set": {"enabled": False}})
    dev = await printer_siap(db, jauh)
    r_ = await roll(db, wh, KSC)
    await tag_aktif(db, r_)
    job = await rps.create_text_reprint_job(r_["id"], [KSC], "Uji C5", "data_changed", "data roll dikoreksi")
    assert job["target_device_id"] == dev["id"] and await cetak(db, dev) == [job["id"]]


async def test_pengawas_label_tertahan_menilai_printer_tujuan(db):
    from services import printer_stuck_watch
    wh, jauh = await gudang(db), await gudang(db)
    await printer_siap(db, wh)                                            # printer gudang roll hidup
    mati = await printer(db, jauh, capabilities=["rfid"], name="CP30 Mati")
    from services import rfid_print_service as rps
    from services import rfid_printer_tujuan as tujuan
    r_ = await roll(db, wh, KSC)
    job = await rps.create_print_job([r_["id"]], [KSC], "Uji G1B", tujuan=await tujuan.tujuan_pilihan(mati["id"], "rfid_tag"))
    await db.rfid_print_jobs.update_one({"id": job["id"]}, {"$set": {"created_at": "2026-01-01T00:00:00+00:00"}})
    res = await printer_stuck_watch.scan(30)
    assert [x["labels"] for x in res["stuck"] if x["warehouse_id"] == wh] == [1]
    n = await db.notifications.find_one({"ref": f"printer_stuck:{wh}:{mati['id']}"}, {"_id": 0})
    assert "CP30 Mati" in n["body"] and "pindahkan" in n["body"]
    await nyalakan(db, mati)
    assert not [x for x in (await printer_stuck_watch.scan(30))["stuck"] if x["warehouse_id"] == wh]


async def test_kalimat_printer_tidak_dobel_dan_gudang_tanpa_printer_menyebut_printer_lain(db):
    """Kalimat di layar: nama "Printer Woven" tidak menjadi "printer Printer Woven"; gudang tanpa printer diberi jalan."""
    from services.rfid_print_plan import printer_readiness, sebut_printer
    assert sebut_printer("CP30 Jauh") == "printer CP30 Jauh"
    assert sebut_printer("Printer Woven") == "Printer Woven"
    for kind in ("rfid_tag", "qr_label"):
        out = await printer_readiness("wh_tanpa_printer_sama_sekali", kind)
        assert out["state"] == "no_printer" and "pilih printer lain" in out["warning"], out["warning"]


async def test_status_di_job_sama_dengan_status_di_pemilih(db):
    """Printer hidup yang belum melapor siap: kalimat pada job memakai kata yang sama dengan pemilih printer."""
    from services.rfid_print_plan import printer_readiness
    from services.rfid_printer_tujuan import daftar_printer
    from core_utils import now_iso
    p = await printer(db, await gudang(db), last_heartbeat=now_iso(), printer_health={})
    baris = [x for x in (await daftar_printer())["printers"] if x["id"] == p["id"]][0]
    out = await printer_readiness(None, "rfid_tag", p["id"])
    assert baris["status"] == "periksa" and out["state"] == "not_ready"
    assert baris["status_label"].lower() in out["warning"].lower(), out["warning"]
