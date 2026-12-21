"""Paket RFID A–B (20 Des 2026) — cetak label RFID cepat + konfirmasi, dan dari dokumen (sisi ERP).

Rancangan disetujui pemilik: `docs/superpowers/specs/2026-12-20-paket-rfid-abcd-design.md` (Paket A & B); temuan rinci:
`.superpowers/sdd/2026-12-18-kesiapan-printer-reader/audit-ux-cetak.md` (B1–B7). Klaim/lease/hasil per label di MongoDB
asli: `backend/tests/test_prep_f_printer.py`; connector: `middleware/printer-connector/tests/test_paket_a_cepat.py`.

    python -m pytest -q -p no:cacheprovider -n0 backend/tests_mem/test_RFID_AB_cetak.py
"""
from __future__ import annotations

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
    """`rfid_print_service._IDX_DONE` = penanda proses: tiap modul tests_mem mulai dari DB kosong, jadi penanda dilepas
    di awal & akhir modul ini (modul berikutnya — mis. PRN M10 yang memeriksa indeks — membuat indeksnya sendiri)."""
    from services import rfid_print_service as rps
    rps._IDX_DONE = False
    yield
    rps._IDX_DONE = False


def _jam(detik_lalu: int = 0) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=detik_lalu)).isoformat()


def _epc() -> str:
    return ("E2" + uuid.uuid4().hex[:22]).upper()


async def _tag(db, r, status="active", **extra):
    tid = uid("rtag")
    epc = _epc()
    # meniru `encode_tag` (review I-3): `label_pending` = EPC sistem (bukan ketikan) atau `pending_print`
    extra.setdefault("label_pending", extra.get("epc_source") != "manual" or status == "pending_print")
    await db.rfid_tags.insert_one({"id": tid, "epc": epc, "status": status, "roll_id": r["id"], "owner_entity_id": KSC,
                                   "warehouse_id": r["warehouse_id"], "encoded_at": _jam(60), **extra})
    await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"rfid_tag_id": tid, "rfid_epc": epc,
                                                                  "tracking_mode": "rfid"}})
    return {"id": tid, "epc": epc}


async def _printer_aktif(db, wh, state="ready", **extra):
    return await printer(db, wh, last_heartbeat=_jam(5), printer_health={"at": _jam(5), "state": state}, **extra)


async def _hitung(db):
    return (await db.rfid_tags.count_documents({}), await db.rfid_print_jobs.count_documents({}))


# ═══ A — urutan permintaan, satu job N label ═════════════════════════════════════════════════════════════════════
async def test_A_job_menyimpan_urutan_permintaan_dan_seq(db):
    """B1 — label keluar menurut URUTAN permintaan (bukan id roll): item & tampilan klaim connector sama urutannya,
    `seq` 1…N, satu permintaan = satu job berisi N label. Job Label QR juga."""
    from services import rfid_print_service as rps
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    rolls = [await roll(db, wh, KSC) for _ in range(5)]
    want = sorted(r["id"] for r in rolls)[::-1]          # sengaja terbalik terhadap urutan id
    job = await rps.create_print_job(want, [KSC], "Uji AB")
    j = await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0})
    assert [i["roll_id"] for i in j["items"]] == want and [i["seq"] for i in j["items"]] == [1, 2, 3, 4, 5]
    assert j["item_count"] == 5 and await db.rfid_print_jobs.count_documents({"warehouse_id": wh}) == 1
    dev = await printer(db, wh)
    view = (await prn.claim_jobs(await db.rfid_devices.find_one({"id": dev["id"]}, {"_id": 0}), 1, None,
                                 contract=True))["jobs"][0]
    assert [i["roll_id"] for i in view["items"]] == want                  # connector mencetak urutan array ini
    qr = await rps.create_qr_label_job(want[::-1], [KSC], "Uji AB")
    assert [i["roll_id"] for i in qr["items"]] == want[::-1] and [i["seq"] for i in qr["items"]] == [1, 2, 3, 4, 5]


# ═══ B — pengaman EPC: roll yang chip-nya sudah terbukti TIDAK pernah dicetak ulang ber-EPC sama ══════════════════
async def test_B_pengaman_epc_saring_dengan_alasan(db):
    from services import rfid_print_plan as plan
    from services import rfid_print_service as rps
    wh = await gudang(db)
    R = {k: await roll(db, wh, KSC) for k in (
        "baru", "pending", "lama_sistem", "lama_audit", "manual", "opname", "terlihat", "terbaca", "terbaca_sim",
        "ditulis_c5", "aktif_bukti", "terkonfirmasi", "antre", "terjual")}
    T = {"pending": await _tag(db, R["pending"], "pending_print"),
         "lama_sistem": await _tag(db, R["lama_sistem"]),
         "lama_audit": await _tag(db, R["lama_audit"]),
         "manual": await _tag(db, R["manual"], epc_source="manual"),
         "opname": await _tag(db, R["opname"]),
         "terlihat": await _tag(db, R["terlihat"], last_seen_at=_jam(30), last_seen_device_name="Gate IN"),
         "terbaca": await _tag(db, R["terbaca"]),
         "terbaca_sim": await _tag(db, R["terbaca_sim"]),
         "ditulis_c5": await _tag(db, R["ditulis_c5"], written_via="handheld_c72"),
         "aktif_bukti": await _tag(db, R["aktif_bukti"], activated_at=_jam(90))}
    await db.audit_logs.insert_one({"id": uid("aud"), "action": "rfid_tag_encoded", "entity_id": T["lama_audit"]["id"]})
    await db.initial_registration_lines.insert_one({"id": uid("ln"), "session_id": uid("ses"), "tag_state": "read",
                                                    "result": {"tag_id": T["opname"]["id"]}, "created_at": _jam(99)})
    await db.rfid_reads.insert_one({"id": uid("rr"), "epc": T["terbaca"]["epc"], "source": "device", "timestamp": _jam(9),
                                    "device_name": "C5-01"})
    await db.rfid_reads.insert_one({"id": uid("rr"), "epc": T["terbaca_sim"]["epc"], "source": "simulated",
                                    "simulated": True, "timestamp": _jam(9)})
    lama = await rps.create_print_job([R["terkonfirmasi"]["id"]], [KSC], "Uji AB")      # label pernah tercetak (manual)
    await rps.mark_printed(lama["id"], [KSC], "Uji AB")
    await rps.create_print_job([R["antre"]["id"]], [KSC], "Uji AB")                       # masih di antrean
    await db.inventory_rolls.update_one({"id": R["terjual"]["id"]}, {"$set": {"status": "sold", "length_remaining": 0}})
    order = list(R)
    sebelum = await _hitung(db)
    rows = await plan.classify([await db.inventory_rolls.find_one({"id": R[k]["id"]}, {"_id": 0}) for k in order])
    assert await _hitung(db) == sebelum                                                  # klasifikasi tanpa efek
    got = {k: (r["action"], r["code"]) for k, r in zip(order, rows)}
    assert got == {
        "baru": ("new_epc", "tanpa_tag"), "pending": ("write_epc", "tag_belum_chip"),
        "lama_sistem": ("write_epc", "tag_belum_chip"), "lama_audit": ("skip", "asal_tidak_jelas"),
        "manual": ("skip", "epc_luar"), "opname": ("skip", "epc_luar"), "terlihat": ("skip", "chip_terbukti"),
        "terbaca": ("skip", "chip_terbukti"), "terbaca_sim": ("write_epc", "tag_belum_chip"),
        "ditulis_c5": ("skip", "chip_terbukti"), "aktif_bukti": ("skip", "chip_terbukti"),
        "terkonfirmasi": ("skip", "chip_terbukti"), "antre": ("skip", "di_antrean"), "terjual": ("skip", "bukan_stok")}
    assert "Ganti tag" in rows[order.index("terbaca")]["reason"] and "C5-01" in rows[order.index("terbaca")]["reason"]
    job = await rps.create_print_job([R[k]["id"] for k in order], [KSC], "Uji AB", source="rfid_screen")
    j = await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0})
    printed = ["baru", "pending", "lama_sistem", "terbaca_sim"]
    assert [i["roll_id"] for i in j["items"]] == [R[k]["id"] for k in printed] and [i["seq"] for i in j["items"]] == [1, 2, 3, 4]
    for k, it in zip(printed[1:], j["items"][1:]):          # EPC yang sudah ada ditulis — tidak ada tag/EPC baru
        assert it["epc"] == T[k]["epc"] and it["tag_born"] is False and it["tag_id"] == T[k]["id"]
    assert j["items"][0]["tag_born"] is True and j["items"][0]["epc"] not in {t["epc"] for t in T.values()}
    assert {s["code"] for s in j["skipped"]} == {"asal_tidak_jelas", "epc_luar", "chip_terbukti", "di_antrean", "bukan_stok"}
    assert len(j["skipped"]) == 10 and j["requested_count"] == 14 and job["skipped"] == j["skipped"]
    for k in ("manual", "opname", "terlihat", "terbaca", "ditulis_c5", "aktif_bukti", "lama_audit"):
        assert await db.rfid_tags.count_documents({"epc": T[k]["epc"]}) == 1            # EPC tetap satu chip
        assert not await db.rfid_print_jobs.find_one({"id": job["id"], "items.epc": T[k]["epc"]})


async def test_B_semua_dilewati_ditolak_tanpa_job(db):
    from services import rfid_print_service as rps
    wh = await gudang(db)
    r1, r2 = await roll(db, wh, KSC), await roll(db, wh, KSC)
    await _tag(db, r1, written_via="handheld_c72")
    await rps.create_print_job([r2["id"]], [KSC], "Uji AB")
    with pytest.raises(HTTPException) as e:
        await rps.create_print_job([r1["id"]], [KSC], "Uji AB")
    assert e.value.status_code == 400 and "Chip sudah terbukti" in e.value.detail
    with pytest.raises(HTTPException) as e:                                 # semua masih di antrean → 409 (seperti dulu)
        await rps.create_print_job([r2["id"]], [KSC], "Uji AB")
    assert e.value.status_code == 409 and "antrean" in e.value.detail
    assert await db.rfid_print_jobs.count_documents({"warehouse_id": wh}) == 1


# ═══ A — dialog konfirmasi (simulasi tanpa efek), printer & antrean ═════════════════════════════════════════════
async def test_A_preview_dokumen_tanpa_efek_printer_dan_pratinjau(db, klien, kepala_admin):
    wh = await gudang(db)
    po_id = uid("po")
    await db.purchase_orders.insert_one({"id": po_id, "po_number": "PO-UJI-0456", "entity_id": KSC})
    rolls = [await roll(db, wh, KSC, po_id=po_id, roll_no=f"RL-AB-{n:03d}") for n in (3, 1, 2)]
    t2 = await _tag(db, rolls[2])                                           # RL-AB-002 chip terbukti (terbaca reader)
    await db.rfid_reads.insert_one({"id": uid("rr"), "epc": t2["epc"], "source": "device", "timestamp": _jam(5),
                                    "device_name": "GATE-IN"})
    r_label = await roll(db, wh, KSC, po_id=po_id, roll_no="RL-AB-000")     # label RFID sudah tercetak (penanda tag)
    await _tag(db, r_label, label_printed_at=_jam(60))
    sebelum = await _hitung(db)
    r = await klien.post("/api/rfid/print-jobs/preview", headers=kepala_admin, json={"source": f"po:{po_id}"})
    assert r.status_code == 200, r.text
    p = r.json()
    assert await _hitung(db) == sebelum                                     # tidak ada tag / EPC / job dibuat
    assert p["source_label"] == "PO-UJI-0456" and p["requested"] == 3       # ADAPTASI P5 — awalan tidak digandakan
    assert (p["doc_rolls"], p["total"], p["truncated"]) == (4, 3, False)   # review I-2: RL-AB-000 disaring di kueri
    assert [x["roll_no"] for x in p["rows"]] == ["RL-AB-001", "RL-AB-002", "RL-AB-003"]   # urutan dokumen (nomor roll)
    assert p["print_count"] == 2 and p["new_epc"] == 2 and p["write_epc"] == 0 and p["can_create"] is True
    assert p["skip_groups"][0]["code"] == "chip_terbukti" and p["skip_groups"][0]["roll_nos"] == ["RL-AB-002"]
    assert p["printer"]["state"] == "no_printer" and "Belum ada printer RFID" in p["printer"]["warning"]
    assert p["queue"] == {"ahead_jobs": 0, "ahead_labels": 0} and "DITULIS ke chip" in p["note"]
    assert p["label_preview"]["roll_no"] == "RL-AB-001" and p["label_preview"]["layout"]["rfid"] is True
    assert p["label_preview"]["epc_pending"] is True and p["label_preview"]["dpi"] == 203
    dev = await _printer_aktif(db, wh, printer_profile={"dpi": 300})
    p2 = (await klien.post("/api/rfid/print-jobs/preview", headers=kepala_admin, json={"source": f"po:{po_id}"})).json()
    assert p2["printer"]["state"] == "ready" and p2["printer"]["warning"] == ""
    assert p2["label_preview"]["dpi"] == 300 and p2["label_preview"]["printer_name"] == dev["name"]   # profil printer
    c = await klien.post("/api/rfid/print-jobs", headers=kepala_admin,
                         json={"roll_ids": p2["print_roll_ids"], "kind": "rfid_tag", "source": f"po:{po_id}"})
    assert c.status_code == 200, c.text
    job = c.json()
    assert job["source"] == f"po:{po_id}" and job["source_label"] == "PO-UJI-0456" and job["item_count"] == 2
    lst = (await klien.get("/api/rfid/print-jobs", headers=kepala_admin,
                           params={"source": f"po:{po_id}", "kind": "rfid_tag"})).json()
    assert lst["total"] == 1 and lst["jobs"][0]["id"] == job["id"]
    p3 = (await klien.post("/api/rfid/print-jobs/preview", headers=kepala_admin, json={"source": f"po:{po_id}"})).json()
    assert p3["queue"] == {"ahead_jobs": 1, "ahead_labels": 2}               # posisi antrean
    assert p3["can_create"] is False and "antrean" in p3["blocked"]          # semua roll sudah di antrean
    campur = await roll(db, await gudang(db), KSC)
    p4 = (await klien.post("/api/rfid/print-jobs/preview", headers=kepala_admin,
                           json={"roll_ids": [rolls[0]["id"], campur["id"]]})).json()
    assert p4["can_create"] is False and "lebih dari satu gudang" in p4["blocked"]


async def test_A_kesiapan_printer_dan_konteks_rincian_job(db, klien, kepala_admin):
    from services import rfid_print_plan as plan
    from services import rfid_print_service as rps
    wh = await gudang(db)
    assert (await plan.printer_readiness(wh))["state"] == "no_printer"
    dev = await printer(db, wh, last_heartbeat=_jam(3600))
    pr = await plan.printer_readiness(wh)
    assert pr["state"] == "offline" and "Connector printer tidak aktif" in pr["warning"]
    await db.rfid_devices.update_one({"id": dev["id"]}, {"$set": {"last_heartbeat": _jam(5),
                                                                   "printer_health": {"at": _jam(5), "state": "paper_out"}}})
    pr = await plan.printer_readiness(wh)
    assert pr["state"] == "not_ready" and "Kertas habis" in pr["warning"]
    job1 = await rps.create_print_job([(await roll(db, wh, KSC))["id"]], [KSC], "Uji AB")
    assert "Kertas habis" in job1["printer_warning"]                         # B5 — peringatan ikut jawaban job RFID
    job2 = await rps.create_print_job([(await roll(db, wh, KSC))["id"] for _ in range(2)], [KSC], "Uji AB")
    d = (await klien.get(f"/api/rfid/print-jobs/{job2['id']}", headers=kepala_admin)).json()
    assert d["printer"]["state"] == "not_ready" and "Kertas habis" in d["printer_warning"]
    assert (d["ahead_jobs"], d["ahead_labels"]) == (1, 1)                    # job1 diambil printer lebih dulu
    assert d["manual_mark"]["allowed"] is False and d["manual_mark"]["permission"] == "approve"
    assert all("zpl" not in i for i in d["items"])                           # PRN-ERP M9 tetap
    q = (await klien.get("/api/rfid/printers/queue", headers=kepala_admin, params={"warehouse_id": wh})).json()
    assert all("Kertas habis" in j["printer_warning"] for j in q["jobs"])
    qr = await rps.create_qr_label_job([(await roll(db, wh, KSC))["id"]], [KSC], "Uji AB")
    assert "Label QR 58 × 40" in qr["printer_warning"]                        # Paket B — printer RFID saja di gudang
    dq = (await klien.get(f"/api/rfid/print-jobs/{qr['id']}", headers=kepala_admin)).json()
    assert dq["printer"]["state"] == "no_printer" and "Label QR 58 × 40" in dq["printer_warning"]
    assert dq["manual_mark"] == {"allowed": True, "permission": "scan", "reason": ""}


# ═══ A — "Tandai Tercetak": konfirmasi + izin persetujuan, tidak untuk job RFID ber-printer aktif ══════════════════
async def test_A_tandai_tercetak_izin_dan_printer_aktif(db, klien, kepala_admin, peran_tanpa_acuan, akun, sesi):
    from services import rfid_print_service as rps
    wh = await gudang(db)
    rid = await peran_tanpa_acuan({"wms": ["view", "scan"]}, label="Petugas cetak AB")
    petugas = await sesi(await akun(rid))
    job = await rps.create_print_job([(await roll(db, wh, KSC))["id"]], [KSC], "Uji AB")
    url = f"/api/rfid/print-jobs/{job['id']}/mark-printed"
    r = await klien.post(url, headers=petugas, json={"reason": "printer mati seharian"})
    assert r.status_code == 403, r.text                                     # job RFID: izin persetujuan
    dev = await _printer_aktif(db, wh)
    r = await klien.post(url, headers=kepala_admin, json={"reason": "dicoba saat printer aktif"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PRINTER_ACTIVE", r.text
    await db.rfid_devices.update_one({"id": dev["id"]}, {"$set": {"last_heartbeat": _jam(3600)}})
    r = await klien.post(url, headers=kepala_admin, json={"reason": "connector PC gudang mati"})
    assert r.status_code == 200, r.text
    assert (await db.rfid_print_jobs.find_one({"id": job["id"]}))["printed_manual_reason"] == "connector PC gudang mati"
    a = await db.audit_logs.find_one({"action": "rfid_print_job_printed", "entity_id": job["id"]}, {"_id": 0})
    assert a and a.get("reason") == "connector PC gudang mati"
    qr = await rps.create_qr_label_job([(await roll(db, wh, KSC))["id"]], [KSC], "Uji AB")
    r = await klien.post(f"/api/rfid/print-jobs/{qr['id']}/mark-printed", headers=petugas)
    assert r.status_code == 200, r.text                                     # job Label QR: izin pindai (tetap)


# ═══ A — asal dokumen terbaca manusia (Antrean Printer, rincian job, tugas C5) ══════════════════════════════════════
async def test_A_asal_dokumen_label_dan_judul_tugas_c5(db):
    from services import handheld_tasks as ht
    from services import rfid_print_plan as plan
    from services import rfid_print_service as rps
    from services.handheld_core import HandheldCtx
    wh = await gudang(db)
    sid = uid("ses")
    await db.cycle_count_sessions.insert_one({"id": sid, "number": "REG-UJI-0007", "warehouse_id": wh})
    task_id = uid("tsk")
    await db.wms_tasks.insert_one({"id": task_id, "po_number": "PO-UJI-9", "product_name": "LILYSA LOKAL"})
    assert await plan.source_label(f"reg:{sid}") == "Opname REG-UJI-0007"
    assert await plan.source_label(f"grn:{task_id}") == "Penerimaan PO-UJI-9 · LILYSA LOKAL"
    assert await plan.source_label("retag") == "Ganti tag" and await plan.source_label("") == ""
    job = await rps.create_print_job([(await roll(db, wh, KSC))["id"]], [KSC], "Uji AB", source=f"reg:{sid}")
    assert job["source_label"] == "Opname REG-UJI-0007"
    await rps.mark_printed(job["id"], [KSC], "Uji AB")
    ctx = HandheldCtx({"id": "rdev_c5"}, {"name": "Op C5"}, [KSC], [{"id": wh, "name": "Gudang AB"}], None)
    tasks = await ht._list_print(ctx, "print_verify", 20)
    assert [t["title"] for t in tasks if t["doc_id"] == job["id"]] == ["Opname REG-UJI-0007"]


# ═══ B — roll per dokumen dalam urutan dokumen + daftar "tag belum dicetak" ═══════════════════════════════════════
async def test_B_roll_dokumen_urutan_pindai_dan_baris_sesi(db):
    from services import rfid_print_plan as plan
    wh = await gudang(db)
    t = uid("tsk")
    g = [await roll(db, wh, KSC, grn_task_id=t, roll_no=f"RL-G-{n}", created_at=_jam(100 - i)) for i, n in
         enumerate(("9", "1", "5"))]
    assert [r["id"] for r in await plan.document_rolls(f"grn:{t}", [KSC])] == [r["id"] for r in g]   # urutan pindai
    sid = uid("ses")
    lines = [uid("ln") for _ in range(3)]
    for i, ln in enumerate(lines):
        await db.initial_registration_lines.insert_one({"id": ln, "session_id": sid, "created_at": _jam(50 - i),
                                                        "tag_state": "pending_write"})
    reg = [await roll(db, wh, KSC, roll_no=f"RL-R-{n}", registration={"session_id": sid, "line_id": lines[i]})
           for i, n in enumerate(("3", "2", "1"))]
    assert [r["id"] for r in await plan.document_rolls(f"reg:{sid}", [KSC])] == [r["id"] for r in reg]   # baris berkas
    assert await plan.document_rolls(f"grn:{t}", ["ent_lain"]) == []                                    # cakupan PT
    with pytest.raises(HTTPException):
        await plan.document_rolls("tidak_dikenal:1", [KSC])


async def test_B_daftar_cetak_memuat_tag_belum_dicetak(db, klien, kepala_admin):
    wh = await gudang(db)
    rolls = [await roll(db, wh, KSC) for _ in range(4)]
    await _tag(db, rolls[0], "pending_print")                               # opname EPC sistem belum ditulis
    await _tag(db, rolls[1])                                                # tag otomatis penerimaan (EPC sistem)
    await _tag(db, rolls[2], last_seen_at=_jam(10))                         # chip terbukti → tidak masuk daftar
    r = await klien.get("/api/rfid/print-candidates", headers=kepala_admin, params={"warehouse_id": wh})
    assert r.status_code == 200, r.text
    ids = [x["id"] for x in r.json()["rolls"]]
    assert set(ids) == {rolls[0]["id"], rolls[1]["id"]} and all(x["print_state"] == "tag_belum_chip" for x in r.json()["rolls"])
    u = (await klien.get("/api/rfid/untagged-rolls", headers=kepala_admin, params={"warehouse_id": wh})).json()
    assert [x["id"] for x in u["rolls"]] == [rolls[3]["id"]]                # daftar roll tanpa tag tidak berubah
