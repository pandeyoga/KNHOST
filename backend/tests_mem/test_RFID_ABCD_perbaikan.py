"""Putaran perbaikan review A–D (20 Des 2026) — `.superpowers/sdd/2026-12-18-kesiapan-printer-reader/review-abcd.md`
I-1 … I-3, M-1 … M-4, M-9 … M-12 (sisi ERP cetak label & handheld). Database tiruan; balapan sungguhan memakai
`asyncio.gather` atas layanan asli.

    python -m pytest -q -p no:cacheprovider -n0 backend/tests_mem/test_RFID_ABCD_perbaikan.py
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from pembantu_prn import gudang, larik_tapis, printer, roll, uid

KSC = "ent_ksc"


@pytest.fixture(autouse=True)
def _larik():
    with larik_tapis():
        yield


@pytest.fixture(autouse=True, scope="module")
def _indeks_per_modul():
    from services import rfid_print_service as rps
    rps._IDX_DONE = False
    rps._SWEEP["after"] = ""
    yield
    rps._IDX_DONE = False
    rps._SWEEP["after"] = ""


def _jam(detik_lalu: int = 0) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=detik_lalu)).isoformat()


def _epc() -> str:
    return ("E2" + uuid.uuid4().hex[:22]).upper()


async def _tag(db, r, status="active", **extra):
    """Tag langsung di DB, meniru `encode_tag`: `label_pending` = EPC sistem (bukan ketikan) atau `pending_print`."""
    tid, epc = uid("rtag"), _epc()
    extra.setdefault("label_pending", extra.get("epc_source") != "manual" or status == "pending_print")
    await db.rfid_tags.insert_one({"id": tid, "epc": epc, "status": status, "roll_id": r["id"], "owner_entity_id": KSC,
                                   "warehouse_id": r["warehouse_id"], "encoded_at": _jam(60), **extra})
    await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"rfid_tag_id": tid, "rfid_epc": epc,
                                                                  "tracking_mode": "rfid"}})
    return {"id": tid, "epc": epc}


async def _jobs_with_tag(db, tag_id):
    return [j["id"] async for j in db.rfid_print_jobs.find(
        {"items": {"$elemMatch": {"tag_id": tag_id, "status": {"$in": ["pending", "started", "unknown"]}}}}, {"id": 1})]


# ═══ I-1 — reservasi atom tag: dua permintaan bersamaan → tepat satu job memuat tag itu ════════════════════════════
async def test_I1_dua_create_paralel_roll_bertag_satu_job(db, monkeypatch):
    """Database tiruan tidak pernah menangguhkan coroutine, jadi `gather` berjalan berurutan. `label_context` (di antara
    cek antrean dan sisip job) diberi `sleep(0)` supaya kedua permintaan sama-sama lolos cek sebelum salah satunya
    menyisipkan job — balapan nyata I-1."""
    from services import rfid_print_service as rps
    asli = rps.label_context

    async def _sela(*a, **k):
        await asyncio.sleep(0)
        return await asli(*a, **k)
    asli_cek = rps._job_items_with_tag

    async def _cek_lalu_sela(*a, **k):      # celah baca → tulis yang sama dengan MongoDB asli (await = titik ganti)
        out = await asli_cek(*a, **k)
        await asyncio.sleep(0)
        return out
    monkeypatch.setattr(rps, "label_context", _sela)
    monkeypatch.setattr(rps, "_job_items_with_tag", _cek_lalu_sela)
    wh = await gudang(db)
    rolls = [await roll(db, wh, KSC) for _ in range(4)]
    tags = [await _tag(db, r) for r in rolls]                      # tag otomatis penerimaan (EPC sistem, belum dicetak)
    ids = [r["id"] for r in rolls]
    res = await asyncio.gather(rps.create_print_job(ids, [KSC], "Petugas A"), rps.create_print_job(ids, [KSC], "Petugas B"),
                               return_exceptions=True)
    ok = [x for x in res if isinstance(x, dict)]
    for t in tags:
        assert len(await _jobs_with_tag(db, t["id"])) == 1, t      # chip kedua ber-EPC sama tidak pernah diantrekan
    assert len(ok) >= 1 and sum(x["item_count"] for x in ok) == 4
    gagal = [x for x in res if not isinstance(x, dict)]
    assert all(isinstance(x, HTTPException) and x.status_code == 409 for x in gagal), gagal
    t0 = await db.rfid_tags.find_one({"id": tags[0]["id"]})
    assert t0["print_job_id"] in {x["id"] for x in ok}             # reservasi tersimpan di tag
    with pytest.raises(HTTPException) as e:
        await rps.create_print_job([ids[0]], [KSC], "Petugas C")
    assert e.value.status_code == 409


async def test_I1_reservasi_dilepas_saat_batal_terkonfirmasi_dan_create_gagal(db, monkeypatch):
    from services import rfid_print_service as rps
    wh = await gudang(db)
    r1, r2 = await roll(db, wh, KSC), await roll(db, wh, KSC)
    t1, t2 = await _tag(db, r1), await _tag(db, r2)
    job = await rps.create_print_job([r1["id"], r2["id"]], [KSC], "Uji")
    it = (await db.rfid_print_jobs.find_one({"id": job["id"]}))["items"]
    await rps.cancel_items(job["id"], actor="Uji", note="salah pilih roll", item_ids=[it[0]["item_id"]], scope_ids=[KSC])
    assert not (await db.rfid_tags.find_one({"id": t1["id"]})).get("print_job_id")      # batal → dilepas
    assert (await db.rfid_tags.find_one({"id": t2["id"]}))["print_job_id"] == job["id"]  # masih menunggu → tetap
    await rps.mark_printed(job["id"], [KSC], "Uji")                                     # terkonfirmasi → dilepas
    assert not (await db.rfid_tags.find_one({"id": t2["id"]})).get("print_job_id")
    again = await rps.create_print_job([r1["id"]], [KSC], "Uji")                        # roll batal bisa dicetak lagi
    assert again["items"][0]["tag_id"] == t1["id"]
    await rps.cancel_items(again["id"], actor="Uji", note="uji gagal di tengah", scope_ids=[KSC])
    r3 = await roll(db, wh, KSC)

    async def _rusak(*a, **k):
        raise RuntimeError("DB putus saat menyisipkan job")
    monkeypatch.setattr(rps, "_new_job", _rusak)
    with pytest.raises(RuntimeError):
        await rps.create_print_job([r1["id"], r3["id"]], [KSC], "Uji")
    assert not (await db.rfid_tags.find_one({"id": t1["id"]})).get("print_job_id")       # gagal di tengah → dilepas
    assert (await db.inventory_rolls.find_one({"id": r3["id"]})).get("rfid_tag_id") is None   # tag baru dicabut


# ═══ I-2 — dokumen > 500 roll: kandidat disaring di kueri sebelum batas; total/truncated ═════════════════════════
async def _po_rolls(db, wh, po_id, n, start=0, **extra):
    rows = [{"id": uid("roll"), "roll_no": f"RL-PO-{start + i:05d}", "warehouse_id": wh, "status": "available",
             "owner_entity_id": KSC, "product_id": "prod_uji", "length_remaining": 20.0, "length_initial": 20.0,
             "unit": "yard", "lot": "LOT-PO", "grade": "A", "po_id": po_id, "created_at": _jam(1000 - i), **extra}
            for i in range(n)]
    await db.inventory_rolls.insert_many([dict(r) for r in rows])
    return rows


async def test_I2_dokumen_lebih_500_roll_sisa_tetap_terjangkau(db):
    from services import rfid_print_plan as plan
    wh = await gudang(db)
    po = uid("po")
    await db.purchase_orders.insert_one({"id": po, "po_number": "PO-UJI-BESAR", "entity_id": KSC})
    sudah = await _po_rolls(db, wh, po, 510)                       # nomor roll kecil: chip sudah terbukti
    await db.rfid_tags.insert_many([{"id": f"rtag_{r['id']}", "epc": _epc(), "status": "active", "roll_id": r["id"],
                                     "owner_entity_id": KSC, "warehouse_id": wh, "written_via": "handheld_c72"}
                                    for r in sudah])
    for r in sudah:
        await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"rfid_tag_id": f"rtag_{r['id']}"}})
    sisa = await _po_rolls(db, wh, po, 10, start=900)              # nomor roll besar, belum bertag
    p = await plan.preview([], f"po:{po}", [KSC])
    assert p["print_count"] == 10 and [r["roll_id"] for r in p["rows"] if r["action"] != "skip"] == [r["id"] for r in sisa]
    assert p["total"] == 10 and p["truncated"] is False
    po2 = uid("po")
    await _po_rolls(db, wh, po2, 505, start=2000)
    p2 = await plan.preview([], f"po:{po2}", [KSC])
    assert p2["truncated"] is True and p2["total"] == 505 and p2["requested"] == 500 and p2["print_count"] == 500
    assert p2["rows"][0]["roll_no"] == "RL-PO-02000"


async def test_I2_sesi_pendaftaran_urut_baris_dan_tag_belum_ditulis_terjangkau(db):
    from services import rfid_print_plan as plan
    wh = await gudang(db)
    sid = uid("ses")
    baca = []
    for i in range(520):                                           # EPC lama hasil baca (chip ada) — tidak dicetak
        r = {"id": uid("roll"), "roll_no": f"RL-REG-{i:05d}", "warehouse_id": wh, "status": "available",
             "owner_entity_id": KSC, "product_id": "prod_uji", "length_remaining": 10.0, "unit": "yard",
             "registration": {"session_id": sid, "line_id": f"ln_baca_{i}"}, "rfid_tag_id": f"rtag_baca_{sid}_{i}"}
        baca.append(r)
    await db.inventory_rolls.insert_many([dict(r) for r in baca])
    await db.rfid_tags.insert_many([{"id": r["rfid_tag_id"], "epc": _epc(), "status": "active", "roll_id": r["id"],
                                     "owner_entity_id": KSC, "warehouse_id": wh} for r in baca])
    await db.initial_registration_lines.insert_many([{"id": f"ln_baca_{i}", "session_id": sid, "tag_state": "read",
                                                      "created_at": _jam(5000 - i),
                                                      "result": {"tag_id": baca[i]["rfid_tag_id"]}} for i in range(520)])
    tulis = []
    for i, no in enumerate(("RL-REG-99003", "RL-REG-99001", "RL-REG-99002")):   # urutan baris ≠ nomor roll
        r = await roll(db, wh, KSC, roll_no=no, registration={"session_id": sid, "line_id": f"ln_tulis_{i}"})
        t = await _tag(db, r, "pending_print")
        await db.initial_registration_lines.insert_one({"id": f"ln_tulis_{i}", "session_id": sid,
                                                        "tag_state": "pending_write", "created_at": _jam(10 - i),
                                                        "result": {"tag_id": t["id"]}})
        tulis.append(r)
    p = await plan.preview([], f"reg:{sid}", [KSC])
    assert [r["roll_id"] for r in p["rows"] if r["action"] == "write_epc"] == [r["id"] for r in tulis]
    assert p["print_count"] == 3 and p["truncated"] is False


# ═══ I-3 — indeks jalur cetak dibuat saat start (idempoten) ═════════════════════════════════════════════════════
async def test_I3_indeks_jalur_cetak_dibuat_idempoten(db):
    import indexes
    for coll in ("rfid_print_jobs", "initial_registration_lines", "inventory_rolls", "rfid_tags"):
        await db[coll].insert_one({"id": uid("tmp")})
    await indexes.ensure_performance_indexes()
    await indexes.ensure_performance_indexes()                     # kedua kali tanpa galat
    jobs = await db.rfid_print_jobs.index_information()
    assert {"ix_rfidab_items_tag", "ix_rfidab_items_roll"} <= set(jobs)
    assert "ix_rfidab_reg_tag" in await db.initial_registration_lines.index_information()
    rolls = await db.inventory_rolls.index_information()
    assert {"ix_rfidab_po", "ix_rfidab_grn_task", "ix_rfidab_reg_session", "ix_rfidab_parent_roll"} <= set(rolls)


async def test_I3_bukti_bacaan_tanpa_membaca_semua_bacaan(db, monkeypatch):
    from services import rfid_print_plan as plan
    wh = await gudang(db)
    r = await roll(db, wh, KSC)
    t = await _tag(db, r)
    await db.rfid_reads.insert_many([{"id": uid("rr"), "epc": t["epc"], "source": "device", "timestamp": _jam(i),
                                      "device_name": "GATE-IN"} for i in range(300)])
    dibaca = {"n": 0}
    asli = type(db.rfid_reads).find

    def _hitung(self, *a, **k):
        if self.name == "rfid_reads":
            dibaca["n"] += 1
        return asli(self, *a, **k)
    monkeypatch.setattr(type(db.rfid_reads), "find", _hitung)
    rows = await plan.classify([await db.inventory_rolls.find_one({"id": r["id"]}, {"_id": 0})])
    assert rows[0]["code"] == "chip_terbukti"
    assert dibaca["n"] == 0                                        # bacaan dicek lewat distinct/find_one ber-indeks


# ═══ M-1 — job lama tanpa status item = bukti chip / masih antre ═══════════════════════════════════════════════════
async def test_M1_job_lama_tanpa_status_item(db):
    from services import rfid_print_plan as plan
    wh = await gudang(db)
    r1, r2 = await roll(db, wh, KSC), await roll(db, wh, KSC)
    t1, t2 = await _tag(db, r1), await _tag(db, r2)
    await db.rfid_print_jobs.insert_one({"id": uid("rpj"), "kind": "rfid_tag", "status": "verified", "warehouse_id": wh,
                                         "owner_entity_id": KSC, "items": [{"roll_id": r1["id"], "tag_id": t1["id"],
                                                                            "epc": t1["epc"]}]})
    await db.rfid_print_jobs.insert_one({"id": uid("rpj"), "kind": "rfid_tag", "status": "queued", "warehouse_id": wh,
                                         "owner_entity_id": KSC, "job_number": "PJ-LAMA",
                                         "items": [{"roll_id": r2["id"], "tag_id": t2["id"], "epc": t2["epc"]}]})
    rows = await plan.classify([await db.inventory_rolls.find_one({"id": x["id"]}, {"_id": 0}) for x in (r1, r2)])
    assert [r["code"] for r in rows] == ["chip_terbukti", "di_antrean"]


# ═══ M-2 / M-3 — cakupan: pratinjau tidak membocorkan data; pembuatan job ikut lokasi tugas ════════════════════════
async def test_M2_M3_cakupan_pratinjau_dan_lokasi_tugas(db, klien, akun, sesi, monkeypatch):
    from services import location_scope

    async def _nyala():                       # pagar lokasi kerja aktif (pola test_G1fix_Z_cetak_izin)
        return True
    monkeypatch.setattr(location_scope, "enforced", _nyala)
    wh_a, wh_b = await gudang(db), await gudang(db)
    r_b = await roll(db, wh_b, KSC)
    t_b = await _tag(db, r_b)
    luar_pt = await roll(db, wh_a, "ent_kanda")
    t_luar = await _tag(db, luar_pt)
    petugas = await akun("warehouse")
    await db.users.update_one({"id": petugas["id"]}, {"$set": {"location_warehouse_ids": [wh_a]}})
    h = await sesi(await db.users.find_one({"id": petugas["id"]}, {"_id": 0}))
    # G3-A (keputusan pemilik: petugas gudang bekerja per gudang, bukan per PT) — roll PT lain di gudangnya kini boleh
    # dicetak petugas gudang; dulu ditolak. Larangan PT lain diperiksa dengan peran gudang yang disetel per PT.
    p = (await klien.post("/api/rfid/print-jobs/preview", headers=h, json={"roll_ids": [luar_pt["id"]]})).json()
    assert p["can_create"] is True and p["print_roll_ids"] == [luar_pt["id"]], p
    peran = await klien.post("/api/access/roles", headers=await sesi("admin@kainnusantara.id"), json={
        "label": "Gudang Satu PT", "base_role": "warehouse", "description": "peran uji", "traits": {"lingkup_kerja": "pt"}})
    assert peran.status_code == 200, peran.text
    satu_pt = await akun((peran.json().get("role") or peran.json())["id"], entitas=(KSC,))
    await db.users.update_one({"id": satu_pt["id"]}, {"$set": {"location_warehouse_ids": [wh_a]}})
    h_pt = await sesi(await db.users.find_one({"id": satu_pt["id"]}, {"_id": 0}))
    p = (await klien.post("/api/rfid/print-jobs/preview", headers=h_pt, json={"roll_ids": [luar_pt["id"]]})).json()
    assert p["can_create"] is False and "di luar entitas" in p["blocked"], p
    assert not p.get("rows") and not p.get("label_preview") and not p.get("print_roll_ids")
    assert t_luar["epc"] not in str(p) and luar_pt["roll_no"] not in str(p)
    p = (await klien.post("/api/rfid/print-jobs/preview", headers=h, json={"roll_ids": [r_b["id"]]})).json()
    assert p["can_create"] is False and "lokasi tugas" in p["blocked"], p
    assert not p.get("rows") and not p.get("label_preview")
    assert t_b["epc"] not in str(p) and r_b["roll_no"] not in str(p)
    r = await klien.post("/api/rfid/print-jobs", headers=h, json={"roll_ids": [r_b["id"]], "kind": "rfid_tag"})
    assert r.status_code == 403 and "lokasi tugas" in r.text, r.text
    r = await klien.post("/api/rfid/print-jobs", headers=h, json={"roll_ids": [r_b["id"]], "kind": "qr_label"})
    assert r.status_code == 403
    assert await db.rfid_print_jobs.count_documents({"warehouse_id": wh_b}) == 0


# ═══ M-4 — tautan basi dilepas; Ganti tag memakai cek antrean yang sama, sebelum tag dipensiunkan ═══════════════════
async def test_M4_tautan_basi_dan_ganti_tag(db):
    from services import rfid_print_plan as plan
    from services import rfid_print_service as rps
    wh = await gudang(db)
    r = await roll(db, wh, KSC)
    await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"rfid_tag_id": "rtag_hilang", "rfid_epc": "X"}})
    rows = await plan.classify([await db.inventory_rolls.find_one({"id": r["id"]}, {"_id": 0})])
    assert rows[0]["action"] == "new_epc" and rows[0]["code"] == "tautan_basi"
    assert (await db.inventory_rolls.find_one({"id": r["id"]}))["rfid_tag_id"] == "rtag_hilang"   # pratinjau tanpa efek
    job = await rps.create_print_job([r["id"]], [KSC], "Uji")
    assert job["items"][0]["tag_born"] is True
    assert (await db.inventory_rolls.find_one({"id": r["id"]}))["rfid_tag_id"] == job["items"][0]["tag_id"]
    r2 = await roll(db, wh, KSC)
    await db.inventory_rolls.update_one({"id": r2["id"]}, {"$set": {"rfid_tag_id": "rtag_hilang2"}})
    res = await rps.replace_tag(r2["id"], [KSC], "Uji", "lost", "label hilang di rak")       # Ganti tag tanpa tag hidup
    assert res["old_tag"] is None and res["new_tag"]["id"]
    r3 = await roll(db, wh, KSC)
    t3 = await _tag(db, r3, written_via="handheld_c72")
    await db.inventory_rolls.update_one({"id": r3["id"]}, {"$set": {"journey.verified_tag_id": t3["id"]}})
    await db.rfid_print_jobs.insert_one({"id": uid("rpj"), "kind": "rfid_tag", "status": "failed", "job_number": "PJ-GGL",
                                         "warehouse_id": wh, "owner_entity_id": KSC,
                                         "items": [{"item_id": uid("rpi"), "roll_id": r3["id"], "tag_id": t3["id"],
                                                    "status": "failed", "epc": t3["epc"]}]})
    with pytest.raises(HTTPException) as e:
        await rps.replace_tag(r3["id"], [KSC], "Uji", "damaged", "tag rusak kena air")
    assert e.value.status_code == 409 and "PJ-GGL" in str(e.value.detail)
    t = await db.rfid_tags.find_one({"id": t3["id"]})
    assert t["status"] == "active"                                                          # tidak dipensiunkan dulu
    assert (await db.inventory_rolls.find_one({"id": r3["id"]}))["journey"]["verified_tag_id"] == t3["id"]


# ═══ M-9 — baris pendaftaran ditandai tertulis saat label terkonfirmasi ═══════════════════════════════════════════
async def test_M9_baris_pendaftaran_tertulis_saat_item_terkonfirmasi(db):
    from services import rfid_print_service as rps
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    dev = await printer(db, wh)
    r = await roll(db, wh, KSC)
    t = await _tag(db, r, "pending_print")
    ln = uid("ln")
    await db.initial_registration_lines.insert_one({"id": ln, "session_id": uid("ses"), "tag_state": "pending_write",
                                                    "result": {"tag_id": t["id"]}})
    job = await rps.create_print_job([r["id"]], [KSC], "Uji")
    d = await db.rfid_devices.find_one({"id": dev["id"]}, {"_id": 0})
    v = (await prn.claim_jobs(d, 1, None, contract=True))["jobs"][0]
    att, iid = v["lease"]["attempt_id"], v["items"][0]["item_id"]
    await prn.start_items(d, job["id"], att, [iid], v["revision"], None)
    await prn.report_results(d, job["id"], att, [{"result_event_id": uid("res"), "item_id": iid,
                                                  "print_status": "confirmed", "encode_status": "confirmed",
                                                  "evidence": {"source": "printer_readback", "readback_epc": t["epc"]}}])
    line = await db.initial_registration_lines.find_one({"id": ln})
    assert line["tag_state"] == "written" and line.get("tag_written_job") == job["id"]


# ═══ M-10 — `cut:<induk>` = roll anak saja ═══════════════════════════════════════════════════════════════════════
async def test_M10_sumber_potong_hanya_anak(db):
    from services import rfid_print_plan as plan
    wh = await gudang(db)
    induk = await roll(db, wh, KSC)
    anak = [await roll(db, wh, KSC, parent_roll_id=induk["id"], created_at=_jam(9 - i)) for i in range(2)]
    got = [r["id"] for r in await plan.document_rolls(f"cut:{induk['id']}", [KSC])]
    assert got == [a["id"] for a in anak]
    assert await plan.source_label(f"cut:{induk['id']}") == f"Potong {induk['roll_no']}"


# ═══ M-11 — tag simulasi tidak pernah dicetak ke chip nyata; kandidat berbatas ═══════════════════════════════════
async def test_M11_tag_simulasi_disaring(db):
    from services import rfid_print_plan as plan
    wh = await gudang(db)
    r_sim, r_ok = await roll(db, wh, KSC), await roll(db, wh, KSC)
    await _tag(db, r_sim, simulated=True)
    await _tag(db, r_ok)
    rows = await plan.classify([await db.inventory_rolls.find_one({"id": x["id"]}, {"_id": 0}) for x in (r_sim, r_ok)])
    assert [r["code"] for r in rows] == ["epc_simulasi", "tag_belum_chip"]
    c = await plan.tagged_candidates([KSC], wh, 500)
    assert [x["id"] for x in c["rolls"]] == [r_ok["id"]] and c["truncated"] is False
    c1 = await plan.tagged_candidates([KSC], wh, 1)
    assert c1["count"] == 1 and "truncated" in c1


# ═══ M-12 — kinerja kecil: kesiapan printer sekali per rincian job; daftar handheld tanpa kueri per perangkat ══════
async def test_M12_kesiapan_sekali_dan_daftar_handheld_berkelompok(db, monkeypatch):
    from services import handheld_devices as hd
    from services import rfid_print_plan as plan
    from services import rfid_print_service as rps
    wh = await gudang(db)
    job = await rps.create_print_job([(await roll(db, wh, KSC))["id"]], [KSC], "Uji")
    n = {"pr": 0}
    asli = plan.printer_readiness

    async def _pr(*a, **k):
        n["pr"] += 1
        return await asli(*a, **k)
    monkeypatch.setattr(plan, "printer_readiness", _pr)
    ctx = await plan.job_context(await rps.get_print_job(job["id"], [KSC]))
    assert n["pr"] == 1 and ctx["manual_mark"]["allowed"] is True
    for i in range(3):
        await db.rfid_devices.insert_one({"id": uid("hh"), "code": f"C5-AB-{i}", "name": f"C5 {i}", "type": "handheld",
                                          "warehouse_id": wh, "enabled": True})
    ops = {"n": 0}
    asli_fo = type(db[hd.OPS]).find_one

    ops.update(op=0, batch=0)

    def _fo(self, *a, **k):
        if self.name == hd.OPS:
            ops["op"] += 1
        elif self.name == "handheld_requests":
            ops["batch"] += 1
        return asli_fo(self, *a, **k)
    monkeypatch.setattr(type(db[hd.OPS]), "find_one", _fo)
    rows = await hd.list_devices(wh)
    assert len(rows) == 3 and ops["op"] == 0                      # operator lewat satu kueri $in
    assert ops["batch"] == 3                                      # review N-4: batch terakhir = find_one ber-indeks/perangkat


# ═══ Review ulang (review-abcd-perbaikan.md) — N-1 … N-7, I-3 sisa ════════════════════════════════════════════════
async def _konfirmasi_lewat_printer(db, wh, job_id, epc):
    from services import rfid_printer_protocol as prn
    dev = await printer(db, wh)
    d = await db.rfid_devices.find_one({"id": dev["id"]}, {"_id": 0})
    v = next(j for j in (await prn.claim_jobs(d, 1, None, contract=True))["jobs"] if j["id"] == job_id)
    att, iid = v["lease"]["attempt_id"], v["items"][0]["item_id"]
    await prn.start_items(d, job_id, att, [iid], v["revision"], None)
    await prn.report_results(d, job_id, att, [{"result_event_id": uid("res"), "item_id": iid, "print_status": "confirmed",
                                               "encode_status": "confirmed",
                                               "evidence": {"source": "printer_readback", "readback_epc": epc}}])


async def test_N1_tag_terbukti_di_sela_pembuatan_job_besar_dilewati(db, monkeypatch):
    """Job A untuk R-2 dibuat, dicetak & dikonfirmasi printer DI SELA pembuatan job B (sebelum B memesan tag R-2):
    B tidak memuat tag itu (`chip_terbukti`) — tidak ada chip kedua ber-EPC sama."""
    from services import rfid_print_service as rps
    wh = await gudang(db)
    r1, r2 = await roll(db, wh, KSC), await roll(db, wh, KSC)
    t1, t2 = await _tag(db, r1), await _tag(db, r2)
    asli = rps.reserve_tag
    sela = {"jalan": False}

    async def _reserve(tag_id, job_id):
        if tag_id == t2["id"] and not sela["jalan"]:
            sela["jalan"] = True
            a = await rps.create_print_job([r2["id"]], [KSC], "Petugas Y")
            await _konfirmasi_lewat_printer(db, wh, a["id"], t2["epc"])
        return await asli(tag_id, job_id)
    monkeypatch.setattr(rps, "reserve_tag", _reserve)
    b = await rps.create_print_job([r1["id"], r2["id"]], [KSC], "Petugas X")
    assert sela["jalan"] and [i["roll_id"] for i in b["items"]] == [r1["id"]]
    assert [(s["roll_id"], s["code"]) for s in b["skipped"]] == [(r2["id"], "chip_terbukti")]
    n = await db.rfid_print_jobs.count_documents({"items": {"$elemMatch": {"tag_id": t2["id"],
                                                                         "status": {"$in": ["pending", "confirmed"]}}}})
    assert n == 1


async def test_N1_item_terkonfirmasi_tanpa_penanda_efek_gagal_tetap_dilewati(db, monkeypatch):
    """Varian: A ditandai tercetak tetapi efeknya gagal (tanpa `label_printed_at`), pesanan tetap dilepas `refresh_job` —
    cek ulang item `confirmed` sesudah menang reservasi tetap menolak tag itu."""
    from services import rfid_print_service as rps
    wh = await gudang(db)
    r1, r2 = await roll(db, wh, KSC), await roll(db, wh, KSC)
    await _tag(db, r1)
    t2 = await _tag(db, r2)
    asli, asli_eff = rps.reserve_tag, rps._item_effects
    sela = {"jalan": False}

    async def _efek_gagal(*a, **k):
        raise RuntimeError("efek gagal (simulasi)")

    async def _reserve(tag_id, job_id):
        if tag_id == t2["id"] and not sela["jalan"]:
            sela["jalan"] = True
            a = await rps.create_print_job([r2["id"]], [KSC], "Petugas Y")
            monkeypatch.setattr(rps, "_item_effects", _efek_gagal)
            await rps.mark_printed(a["id"], [KSC], "Petugas Y")
            monkeypatch.setattr(rps, "_item_effects", asli_eff)
            t = await db.rfid_tags.find_one({"id": t2["id"]})
            assert not t.get("label_printed_at") and not t.get("print_job_id")
        return await asli(tag_id, job_id)
    monkeypatch.setattr(rps, "reserve_tag", _reserve)
    b = await rps.create_print_job([r1["id"], r2["id"]], [KSC], "Petugas X")
    assert [i["roll_id"] for i in b["items"]] == [r1["id"]] and b["skipped"][0]["code"] == "chip_terbukti"


async def test_N2_pesanan_yatim_dan_basi_tidak_menyembunyikan_roll(db):
    from services import rfid_print_plan as plan
    from services import rfid_print_service as rps
    wh = await gudang(db)
    po = uid("po")
    rolls = [await roll(db, wh, KSC, po_id=po) for _ in range(4)]
    t_yatim = await _tag(db, rolls[0], print_job_id="rpj_hilang", print_reserved_at=_jam(3600))   # job tak pernah ada
    t_basi = await _tag(db, rolls[1])
    tutup = await rps.create_print_job([rolls[1]["id"]], [KSC], "Uji")
    await rps.cancel_items(tutup["id"], actor="Uji", note="dibatalkan uji", scope_ids=[KSC])
    await db.rfid_tags.update_one({"id": t_basi["id"]}, {"$set": {"print_job_id": tutup["id"],     # tertinggal (galat);
                                                                  "print_reserved_at": _jam(3600)}})  # N2-3: sapuan > 600 dtk
    await _tag(db, rolls[2], print_job_id="rpj_sedang_dibuat", print_reserved_at=_jam(5))          # baru: dihormati
    pegang = await rps.create_print_job([rolls[3]["id"]], [KSC], "Uji")                             # dipegang job hidup
    doc = await plan.document_candidates(f"po:{po}", [KSC])
    ids = [r["id"] for r in doc["rolls"]]
    assert rolls[0]["id"] in ids and rolls[1]["id"] in ids
    assert rolls[2]["id"] not in ids and rolls[3]["id"] not in ids and doc["in_queue"] == 2
    cand = await plan.tagged_candidates([KSC], wh, 500)
    assert {x["id"] for x in cand["rolls"]} >= {rolls[0]["id"]}
    rps._SWEEP["after"] = ""
    n = await rps.release_stale_reservations()
    assert n >= 2
    assert not (await db.rfid_tags.find_one({"id": t_yatim["id"]})).get("print_job_id")
    assert not (await db.rfid_tags.find_one({"id": t_basi["id"]})).get("print_job_id")
    t_pegang = await db.rfid_tags.find_one({"roll_id": rolls[3]["id"]})
    assert t_pegang["print_job_id"] == pegang["id"]                                                 # milik job hidup tetap


async def test_N3_pesanan_tag_baru_bersyarat(db, monkeypatch):
    """Permintaan lain memesan tag yang baru lahir di sela `encode_tag` → reservasi tag baru (CAS) kalah: roll dilewati,
    tag milik permintaan lain tidak ditimpa atau dicabut."""
    from services import rfid_print_service as rps
    from services import rfid_service
    wh = await gudang(db)
    r = await roll(db, wh, KSC)
    asli = rfid_service.encode_tag

    async def _encode(*a, **k):
        t = await asli(*a, **k)
        await db.rfid_tags.update_one({"id": t["id"]}, {"$set": {"print_job_id": "rpj_lain", "print_reserved_at": _jam(1)}})
        return t
    monkeypatch.setattr(rfid_service, "encode_tag", _encode)
    with pytest.raises(HTTPException) as e:
        await rps.create_print_job([r["id"]], [KSC], "Uji")
    assert e.value.status_code == 409
    t = await db.rfid_tags.find_one({"roll_id": r["id"]})
    assert t and t["print_job_id"] == "rpj_lain"                                                    # tidak ditimpa/dicabut


async def test_I3_sisa_penanda_label_pending_dan_kandidat_berindeks(db):
    from services import rfid_print_plan as plan
    from services import rfid_print_service as rps
    from services import rfid_service
    import indexes
    wh = await gudang(db)
    r_sys, r_man, r_lama = await roll(db, wh, KSC), await roll(db, wh, KSC), await roll(db, wh, KSC)
    t_sys = await rfid_service.encode_tag(r_sys["id"], [KSC], actor_name="Uji")                   # EPC sistem
    t_man = await rfid_service.encode_tag(r_man["id"], [KSC], epc=_epc(), actor_name="Uji")       # EPC ketikan
    assert (await db.rfid_tags.find_one({"id": t_sys["id"]}))["label_pending"] is True
    assert (await db.rfid_tags.find_one({"id": t_man["id"]}))["label_pending"] is False
    await db.rfid_tags.insert_one({"id": uid("rtag"), "epc": _epc(), "status": "active", "roll_id": r_lama["id"],
                                   "owner_entity_id": KSC, "warehouse_id": wh, "encoded_at": _jam(99)})   # tag lama
    await db.inventory_rolls.update_one({"id": r_lama["id"]}, {"$set": {"rfid_tag_id": (await db.rfid_tags.find_one(
        {"roll_id": r_lama["id"]}))["id"]}})
    await db.migrations.delete_many({"id": plan.LABEL_PENDING_MIGRATION})
    await plan.migrate_label_pending()
    assert (await db.rfid_tags.find_one({"roll_id": r_lama["id"]}))["label_pending"] is True
    cand = await plan.tagged_candidates([KSC], wh, 500)
    assert {x["id"] for x in cand["rolls"]} == {r_sys["id"], r_lama["id"]}
    job = await rps.create_print_job([r_sys["id"]], [KSC], "Uji")
    await rps.mark_printed(job["id"], [KSC], "Uji")
    assert not (await db.rfid_tags.find_one({"id": t_sys["id"]})).get("label_pending")             # tercetak → padam
    for coll in ("rfid_tags", "handheld_requests"):
        await db[coll].insert_one({"id": uid("tmp")})
    await indexes.ensure_performance_indexes()
    assert "ix_rfidab_label_pending" in await db.rfid_tags.index_information()
    assert "ix_rfidab_print_job" in await db.rfid_tags.index_information()
    assert "ix_rfidab_hh_batch" in await db.handheld_requests.index_information()


async def test_N6_dokumen_melewati_batas_pindai_ditandai(db, monkeypatch):
    from services import rfid_print_plan as plan
    wh = await gudang(db)
    po = uid("po")
    await _po_rolls(db, wh, po, 7, start=70000)
    monkeypatch.setattr(plan, "DOC_SCAN_CAP", 5)
    p = await plan.preview([], f"po:{po}", [KSC])
    assert p["scan_capped"] is True and p["scan_cap"] == 5


def test_N7_profil_lab_alasan_cek_antena_hanya_untuk_peringatan_antena(monkeypatch):
    import importlib.util
    from pathlib import Path
    import mongomock
    path = Path(__file__).resolve().parents[2] / "scripts" / "uji_seketika" / "rfid_data_uji.py"
    spec = importlib.util.spec_from_file_location("rfid_data_uji_n7", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "DB", mongomock.MongoClient()["lab_n7"])
    antena = {"warnings": [{"code": "ANTENNA_CHECK_WARN"}], "needs_reason": True, "errors": []}
    daya = {"warnings": [{"code": "ANTENNA_CHECK_WARN"}, {"code": "POWER_ABOVE_SAFE"}], "needs_reason": True, "errors": []}
    assert m.pilih_alasan(antena, None, "antena dummy terpasang") == "antena dummy terpasang"
    with pytest.raises(SystemExit) as e:
        m.pilih_alasan(daya, None, "antena dummy terpasang")
    assert "--alasan" in str(e.value) and "POWER_ABOVE_SAFE" in str(e.value)
    assert m.pilih_alasan(daya, "uji jangkauan 22 dBm di meja", "antena dummy") == "uji jangkauan 22 dBm di meja"


# ═══ Review ulang ke-2 (review-abcd-perbaikan2.md) — N2-1 … N2-7 ═════════════════════════════════════════════════
async def _baris_tulis(db, wh):
    """Baris sesi pendaftaran `pending_write` + tag `pending_print` (mode EPC sistem)."""
    r = await roll(db, wh, KSC)
    t = await _tag(db, r, "pending_print")
    sid, ln = uid("ses"), uid("ln")
    await db.initial_registration_lines.insert_one({"id": ln, "session_id": sid, "tag_state": "pending_write",
                                                    "status": "applied", "created_at": _jam(9),
                                                    "result": {"tag_id": t["id"], "roll_id": r["id"]}})
    return r, t, sid, ln


async def test_N2_1a_tag_sudah_ditulis_ditolak_selama_label_di_antrean(db):
    from services import initial_registration_lines as irl
    from services import rfid_print_service as rps
    wh = await gudang(db)
    r, t, sid, ln = await _baris_tulis(db, wh)
    job = await rps.create_print_job([r["id"]], [KSC], "Uji")
    with pytest.raises(HTTPException) as e:
        await irl.mark_written({"id": sid}, [ln], {"name": "Petugas HP"})
    assert e.value.status_code == 409 and job["job_number"] in str(e.value.detail)
    assert "batalkan" in str(e.value.detail).lower()
    assert (await db.initial_registration_lines.find_one({"id": ln}))["tag_state"] == "pending_write"
    assert (await db.rfid_tags.find_one({"id": t["id"]}))["status"] == "pending_print"
    await rps.cancel_items(job["id"], actor="Uji", note="chip ditulis di luar printer", scope_ids=[KSC])
    res = await irl.mark_written({"id": sid}, [ln], {"name": "Petugas HP"})          # sesudah dibatalkan → boleh
    assert res["written"] == 1 and (await db.rfid_tags.find_one({"id": t["id"]}))["status"] == "active"


async def test_N2_1b_item_yang_chipnya_terbukti_di_luar_job_tidak_dikirim_printer(db):
    from services import rfid_print_service as rps
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    dev = await printer(db, wh)
    r1, r2 = await roll(db, wh, KSC), await roll(db, wh, KSC)
    t1, t2 = await _tag(db, r1, "pending_print"), await _tag(db, r2, "pending_print")
    job = await rps.create_print_job([r1["id"], r2["id"]], [KSC], "Uji")
    # bukti chip lahir SESUDAH job antre, di luar printer (mis. "Tag sudah ditulis" lama / C5 menulis / gate membaca)
    await db.rfid_tags.update_one({"id": t1["id"]}, {"$set": {"status": "active", "activated_at": _jam(1),
                                                              "activated_by": "Petugas HP"}})
    await db.rfid_tags.update_one({"id": t2["id"]}, {"$set": {"written_via": "handheld_c72"}})
    d = await db.rfid_devices.find_one({"id": dev["id"]}, {"_id": 0})
    v = (await prn.claim_jobs(d, 1, None, contract=True))["jobs"][0]
    att = v["lease"]["attempt_id"]
    ids = [i["item_id"] for i in v["items"]]
    res = await prn.start_items(d, job["id"], att, ids, v["revision"], None)
    assert not res["accepted"] and {x["code"] for x in res["rejected"]} == {"CHIP_PROVEN"}   # tidak dikirim ke printer
    j = await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0})
    assert [i["status"] for i in j["items"]] == ["cancelled", "cancelled"]
    assert all(i["resolution"]["reason"] == "chip_proven" and "chip" in i["resolution"]["reason_label"].lower()
               for i in j["items"])
    assert (await db.rfid_tags.find_one({"id": t1["id"]}))["status"] == "active"           # tag terbukti TIDAK dipensiunkan


async def test_N2_2_daftar_kandidat_pesanan_hidup_tidak_memakan_jendela(db):
    from services import rfid_print_plan as plan
    from services import rfid_print_service as rps
    wh = await gudang(db)
    antre = [await roll(db, wh, KSC) for _ in range(3)]
    for r in antre:
        await _tag(db, r)
    await rps.create_print_job([r["id"] for r in antre], [KSC], "Uji")                # 3 tag tertua dipesan job hidup
    bebas = await roll(db, wh, KSC)
    await _tag(db, bebas, encoded_at=_jam(5))
    c = await plan.tagged_candidates([KSC], wh, 1)                                  # jendela pindai 2 tag
    assert [x["id"] for x in c["rolls"]] == [bebas["id"]]                            # dulu: 2 tag tertua (dipegang) saja
    yatim = await roll(db, wh, KSC)
    await _tag(db, yatim, encoded_at=_jam(4), print_job_id="rpj_hilang2", print_reserved_at=_jam(3600))
    c2 = await plan.tagged_candidates([KSC], wh, 500)
    assert {x["id"] for x in c2["rolls"]} == {bebas["id"], yatim["id"]}               # yatim lewat kueri kedua


async def test_N2_3_pesanan_diperiksa_sebelum_sisip_dan_sapuan_berkursor(db, monkeypatch):
    from services import rfid_print_service as rps
    wh = await gudang(db)
    r1, r2 = await roll(db, wh, KSC), await roll(db, wh, KSC)
    t1, t2 = await _tag(db, r1), await _tag(db, r2)
    seen = {"n": 0}   # pesanan t1 diambil job lain tepat sebelum sisip (sapuan/ambil alih) → t1 dilewati
    asli_cek = rps._job_items_with_tag

    async def _cek(tag_id, statuses):
        out = await asli_cek(tag_id, statuses)
        if tag_id == t2["id"] and statuses == ["confirmed"] and not seen["n"]:
            seen["n"] = 1
            await db.rfid_tags.update_one({"id": t1["id"]}, {"$set": {"print_job_id": "rpj_pencuri"}})
        return out
    monkeypatch.setattr(rps, "_job_items_with_tag", _cek)
    job = await rps.create_print_job([r1["id"], r2["id"]], [KSC], "Uji")
    assert [i["roll_id"] for i in job["items"]] == [r2["id"]]
    assert [(s["roll_id"], s["code"]) for s in job["skipped"]] == [(r1["id"], "di_antrean")]
    monkeypatch.setattr(rps, "_job_items_with_tag", asli_cek)
    # sapuan berkursor: pesanan sah tertua tidak membuat pesanan yatim yang lebih baru kelaparan
    sah = []
    for _ in range(3):
        r = await roll(db, wh, KSC)
        await _tag(db, r)
        sah.append((await rps.create_print_job([r["id"]], [KSC], "Uji"))["id"])
    await db.rfid_tags.update_many({"print_job_id": {"$in": sah}}, {"$set": {"print_reserved_at": _jam(7200)}})
    ry = await roll(db, wh, KSC)
    ty = await _tag(db, ry, print_job_id="rpj_yatim3", print_reserved_at=_jam(3000))
    rps._SWEEP["after"] = ""
    for _ in range(4):
        await rps.release_stale_reservations(limit=2)
    assert not (await db.rfid_tags.find_one({"id": ty["id"]})).get("print_job_id")
    assert [bool(await db.rfid_tags.find_one({"print_job_id": j})) for j in sah] == [True] * 3   # pesanan sah tetap


async def test_N2_4_migrasi_dan_pensiun_memadamkan_label_pending(db):
    from services import rfid_print_plan as plan
    from services import rfid_print_service as rps
    wh = await gudang(db)
    rolls = [await roll(db, wh, KSC) for _ in range(4)]
    ids = []
    for r in rolls:
        tid = uid("rtag")
        await db.rfid_tags.insert_one({"id": tid, "epc": _epc(), "status": "active", "roll_id": r["id"],
                                       "owner_entity_id": KSC, "warehouse_id": wh, "encoded_at": _jam(99)})
        await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"rfid_tag_id": tid}})
        ids.append(tid)
    await db.rfid_print_jobs.insert_one({"id": uid("rpj"), "kind": "rfid_tag", "status": "printed", "warehouse_id": wh,
                                         "owner_entity_id": KSC, "items": [{"item_id": uid("rpi"), "tag_id": ids[0],
                                                                            "roll_id": rolls[0]["id"], "status": "confirmed"}]})
    await db.initial_registration_lines.insert_one({"id": uid("ln"), "session_id": uid("ses"), "tag_state": "read",
                                                    "result": {"tag_id": ids[1]}})
    await db.audit_logs.insert_one({"id": uid("aud"), "action": "rfid_tag_encoded", "entity_id": ids[2]})
    await db.migrations.delete_many({"id": plan.LABEL_PENDING_MIGRATION})
    await plan.migrate_label_pending()
    got = [(await db.rfid_tags.find_one({"id": t}))["label_pending"] for t in ids]
    assert got == [False, False, False, True]                      # hanya tag yang memang bisa dicetak
    r_born = await roll(db, wh, KSC)
    job = await rps.create_print_job([r_born["id"]], [KSC], "Uji")
    await rps.cancel_items(job["id"], actor="Uji", note="batal uji pensiun", scope_ids=[KSC])
    born = await db.rfid_tags.find_one({"id": job["items"][0]["tag_id"]})
    assert born["status"] == "retired" and born["label_pending"] is False


async def test_N2_5_encode_tag_kalah_roll_dilewati_bukan_job_gagal(db, monkeypatch):
    from services import rfid_print_service as rps
    from services import rfid_service
    wh = await gudang(db)
    r1, r2 = await roll(db, wh, KSC), await roll(db, wh, KSC)
    asli = rfid_service.encode_tag

    async def _encode(roll_id, *a, **k):
        if roll_id == r1["id"]:
            raise HTTPException(status_code=400, detail="Roll sudah memiliki tag RFID")
        return await asli(roll_id, *a, **k)
    monkeypatch.setattr(rfid_service, "encode_tag", _encode)
    job = await rps.create_print_job([r1["id"], r2["id"]], [KSC], "Uji")
    assert [i["roll_id"] for i in job["items"]] == [r2["id"]] and job["skipped"][0]["roll_id"] == r1["id"]


async def test_N2_6_sebab_lewati_dari_reservasi_dan_tag_pensiun_jadi_tautan_basi(db, monkeypatch):
    from services import rfid_print_service as rps
    wh = await gudang(db)
    r1, r2 = await roll(db, wh, KSC), await roll(db, wh, KSC)
    t1, t2 = await _tag(db, r1), await _tag(db, r2)
    asli = rps.reserve_tag

    async def _reserve(tag_id, job_id):
        if tag_id == t1["id"]:
            await db.rfid_tags.update_one({"id": t1["id"]}, {"$set": {"last_seen_at": _jam(1),
                                                                      "last_seen_device_name": "GATE-OUT"}})
        if tag_id == t2["id"]:
            await rps._retire_live_tag(t2["id"], "uji", "Uji")
        return await asli(tag_id, job_id)
    monkeypatch.setattr(rps, "reserve_tag", _reserve)
    job = await rps.create_print_job([r1["id"], r2["id"]], [KSC], "Uji")
    sk = {s["roll_id"]: s for s in job["skipped"]}
    assert sk[r1["id"]]["code"] == "chip_terbukti" and "GATE-OUT" in sk[r1["id"]]["reason"]
    assert [i["roll_id"] for i in job["items"]] == [r2["id"]] and job["items"][0]["tag_born"] is True
    assert job["items"][0]["tag_id"] != t2["id"]                                       # EPC baru, bukan tag pensiun


def test_N2_7_profil_lab_galat_region_dulu_baru_alasan(monkeypatch):
    import importlib.util
    from pathlib import Path
    import mongomock
    path = Path(__file__).resolve().parents[2] / "scripts" / "uji_seketika" / "rfid_data_uji.py"
    spec = importlib.util.spec_from_file_location("rfid_data_uji_n27", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "DB", mongomock.MongoClient()["lab_n27"])
    rev = {"errors": [{"code": "REGION_UNKNOWN", "field": "region", "message": "region tidak dikenal"}],
           "warnings": [{"code": "POWER_ABOVE_SAFE"}], "needs_reason": True}
    with pytest.raises(HTTPException) as e:
        m.alasan_terbit(rev, None, None)
    assert "REGION_UNKNOWN" in str(e.value.detail)
