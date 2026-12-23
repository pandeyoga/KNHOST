"""DS-T16 — sinyal kejadian RFID (spec §13) dan perbaikan klasifikasi topik.

Kejadian: lintasan V2 dibuka, transaksi gerbang selesai diproses (termasuk sapuan ulang), kasus "roll kurang" baru, insiden
gerbang lama baru, putusan lintasan lama berubah, perangkat kembali online (detak pertama sesudah basi), transisi kesehatan
reader, klaim job cetak baru. Tidak pernah per bacaan, per batch event, per detak, per poll printer kosong, per perpanjang.

`terbit` mencatat argumen tiap `bus.publish` (pola DS3) lalu meneruskannya; catatan disaring per `kind`. Hub adalah
singleton proses: pelanggan uji dilepas di akhir tiap uji.

    python -m pytest backend/tests_mem/test_DS6_sinyal_rfid.py -n 0 -q
"""
import asyncio
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest

from core_utils import new_id, now_iso
from services import gate_review_service, gate_txn_service, rfid_incident_service, rfid_ingest_service
from services import rfid_printer_protocol, rfid_v2_core, rfid_v2_health, rfid_v2_service
from services.live_bus import bus
from services.live_topics import excluded, topics_for

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
GUDANG = "wh_uji_ds6"


def _id(awal: str) -> str:
    return f"{awal}_ds6{uuid.uuid4().hex[:8]}"


def _z(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


@pytest.fixture
def terbit(aplikasi, monkeypatch):
    catatan: list = []
    asli = bus.publish

    def _spy(topics, **kw):
        catatan.append({"topics": list(topics), **kw})
        return asli(topics, **kw)
    monkeypatch.setattr(bus, "publish", _spy)
    return catatan


def _jenis(catatan, kind):
    return [c for c in catatan if c.get("kind") == kind]


@contextmanager
def _langganan(user_id: str, entitas):
    sub = bus.subscribe(user_id, entitas)
    try:
        yield sub
    finally:
        bus.unsubscribe(sub)


def _ambil(sub, kind=None):
    hasil = []
    while True:
        try:
            ev = sub.queue.get_nowait()
        except asyncio.QueueEmpty:
            return hasil
        if ev is not None and (kind is None or ev.get("kind") == kind):
            hasil.append(ev)


async def _selesai():
    """Tunggu tugas latar sinyal (PT dokumen dibaca di luar pekerja transaksi) lalu bagikan sinyal tertunda."""
    from services import rfid_live
    await rfid_live.tunggu()
    await bus.flush()


def _umum(c, topics=("rfid",)):
    """Sinyal umum data per gudang: tanpa PT, tanpa ids, aturan 4."""
    return (c["topics"] == list(topics) and c.get("exact") is False and not c.get("entity_ids") and not c.get("ids")
            and c.get("rule") == 4)


# ── Lintasan V2 dibuka ──────────────────────────────────────────────────────
async def test_lintasan_v2_baru_satu_sinyal_walau_batch_berulang(db, terbit):
    dev = {"id": _id("dev"), "warehouse_id": GUDANG}
    cfg = {"warehouse_id": GUDANG, "config_version": "ds6-v1", "logical_gates": [{"logical_gate_id": "g1", "enabled": True}]}
    await bus.flush()
    with _langganan("uji-ds6", [KSC]) as sub:
        _ambil(sub)
        for _ in range(6):   # batch pertama membuka lintasan; 5 batch berikutnya mengisi lintasan yang sama
            p = await rfid_v2_core.passage(dev, cfg, "g1", "lp-ds6-1", "live")
        await bus.flush()
        evs = _ambil(sub, "rfid_passage_open")
    assert p["state"] == "OPEN"
    [c] = _jenis(terbit, "rfid_passage_open")
    assert _umum(c), c
    assert len(evs) == 1 and evs[0]["exact"] is False and evs[0]["ids"] == []
    await rfid_v2_core.passage(dev, cfg, "g1", "lp-ds6-2", "live")   # lintasan lain = kejadian lain
    assert len(_jenis(terbit, "rfid_passage_open")) == 2


# ── Transaksi gerbang selesai diproses ──────────────────────────────────────
def _lintasan(pid: str, dev_id: str, sources, verdict: str = "GREEN"):
    return {"_id": pid, "device_id": dev_id, "warehouse_id": GUDANG, "gate_id": "g1", "local_passage_id": f"lp-{pid}",
            "decision": {"verdict": verdict, "reasons": [], "sources": [s["source_ref"] for s in sources],
                         "decision_id": f"dec-{pid}", "counts": {}, "latch_id": None},
            "gate_txn_input": {"direction": "in", "verdict": verdict, "claimable": bool(sources), "mode": "evidence",
                               "frozen": {}, "sources": sources, "device_id": dev_id, "warehouse_id": GUDANG,
                               "local_passage_id": f"lp-{pid}"},
            "gate_txn_attempts": 1}


async def test_transaksi_gerbang_putaway_membawa_id_dan_pt_dokumen(db, terbit):
    pa, dev_id, pid = _id("pa"), _id("dev"), _id("rp")
    await db.putaway_orders.insert_one({"id": pa, "pa_number": "PA-DS6", "owner_entity_id": KANDA, "status": "in_transit",
                                        "to_warehouse_id": GUDANG, "items": [{"roll_id": "r_ds6_1", "roll_no": "R1"}]})
    ref = {"source_type": "putaway", "source_id": pa, "display_ref": "PA-DS6"}
    row = _lintasan(pid, dev_id, [{"source_ref": ref, "roll_ids": ["r_ds6_1"]}])
    await bus.flush()
    with _langganan("uji-ds6-kanda", [KANDA]) as kanda, _langganan("uji-ds6-ksc", [KSC]) as ksc:
        _ambil(kanda), _ambil(ksc)
        hasil = await gate_txn_service._process(row, {"id": dev_id, "name": "Gate DS6"})
        await _selesai()
        ev_kanda, ev_ksc = _ambil(kanda, "rfid_gate_txn"), _ambil(ksc, "rfid_gate_txn")
    assert [h["state"] for h in hasil] == ["evidence"]
    [c] = _jenis(terbit, "rfid_gate_txn")
    assert {"rfid", "wms", "inventory", "putaway-orders"} <= set(c["topics"]), c
    assert c["ids"] == [pa] and c["entity_ids"] == [KANDA] and c["exact"] is True and c["rule"] == 1
    [ev] = ev_kanda                       # layar pindai C5 yang membuka PA ini mencocokkan `ids`
    assert ev["ids"] == [pa] and ev["entity_ids"] == [KANDA]
    assert ev_ksc == []                   # PT lain tidak menerima sinyal dokumen PT KANDA


async def test_transaksi_gerbang_tanpa_dokumen_sinyal_umum(db, terbit):
    dev_id, pid = _id("dev"), _id("rp")
    hasil = await gate_txn_service._process(_lintasan(pid, dev_id, [], verdict="RED"), {"id": dev_id, "name": "Gate DS6"})
    await _selesai()
    assert hasil == []
    [c] = _jenis(terbit, "rfid_gate_txn")
    assert _umum(c, ("rfid", "wms", "inventory")), c
    assert await db.rfid_v2_reviews.find_one({"passage": pid})   # kasus periksa merah dibuat di pekerja yang sama


async def test_sapuan_ulang_transfer_juga_bersinyal(db, terbit):
    trf, dev_id, pid = _id("trf"), _id("dev"), _id("rp")
    await db.warehouse_transfers.insert_one({"id": trf, "code": "TRF-DS6", "status": "dispatched", "entity_id": KSC,
                                             "source_entity_id": KSC, "dest_entity_id": KSC,
                                             "dest_warehouse_id": GUDANG, "items": []})
    ref = {"source_type": "wh_transfer", "source_id": trf, "display_ref": "TRF-DS6"}
    row = {**_lintasan(pid, dev_id, [{"source_ref": ref, "roll_ids": ["r_ds6_2"]}]), "gate_txn_state": "pending",
           "gate_txn_attempts": 0, "created_at": now_iso()}
    await db.rfid_v2_passages.insert_one(row)
    res = await gate_txn_service.sweep()   # jalur ulang (job 2 mnt / sapuan start)
    await _selesai()
    assert res["processed"] >= 1
    assert (await db.rfid_v2_passages.find_one({"_id": pid}))["gate_txn_state"] == "done"
    [c] = [x for x in _jenis(terbit, "rfid_gate_txn") if trf in (x.get("ids") or [])]
    assert {"rfid", "wms", "inventory", "transfers"} <= set(c["topics"]) and c["entity_ids"] == [KSC]


# ── Kasus "roll kurang" & insiden gerbang lama ──────────────────────────────
async def test_kasus_roll_kurang_baru_bersinyal_sekali(db, terbit):
    ref = {"source_type": "putaway", "source_id": _id("pa"), "display_ref": "PA-DS6-K"}
    state = {"source_ref": ref, "direction": "in", "warehouse_id": GUDANG,
             "close": {"missing": [{"roll_id": "r_ds6_9", "roll_no": "R9"}], "missing_count": 1}}
    case = await gate_review_service.open_rolls_missing(state, gate_mode=True)
    assert case["kind"] == "rolls_missing"
    [c] = _jenis(terbit, "rfid_review_case")
    assert _umum(c), c
    ulang = await gate_review_service.open_rolls_missing(state, gate_mode=True)   # penutupan idempoten: kasus sama
    assert ulang["_id"] == case["_id"] and len(_jenis(terbit, "rfid_review_case")) == 1


async def test_insiden_baru_bersinyal_duplikat_tidak(db, terbit, monkeypatch):
    monkeypatch.setattr(rfid_incident_service, "_DEDUPE_INDEX_READY", True)   # tiruan: tanpa indeks unik parsial
    dev_id = _id("dev")
    read = {"id": _id("rread"), "epc": "E2801170000002DS6AAAA001", "device_id": dev_id, "device_name": "Gate Lama",
            "read_type": "gate_out", "warehouse_id": GUDANG, "owner_entity_id": KSC, "reason": "uji DS6", "result": "red"}
    await rfid_incident_service.create_from_read(read)
    await rfid_incident_service.create_from_read(read)   # dedupe: hits bertambah, bukan insiden baru
    [c] = _jenis(terbit, "rfid_incident")
    assert _umum(c), c
    inc = await db.rfid_incidents.find_one({"device_id": dev_id})
    assert inc["hits"] == 2


async def test_ingest_lama_putusan_berubah_dan_online_hanya_saat_transisi(db, terbit, monkeypatch):
    monkeypatch.setattr(rfid_incident_service, "_DEDUPE_INDEX_READY", True)
    dev = {"id": _id("dev"), "type": "gate", "direction": "out", "warehouse_id": GUDANG, "name": "Gate Lama DS6",
           "status": "offline", "enabled": True}
    await db.rfid_devices.insert_one(dict(dev))
    epc = "E28011700000" + uuid.uuid4().hex[:12].upper()
    out = await rfid_ingest_service.ingest(dev, epcs=[epc])          # EPC tak dikenal → merah; lintasan info → merah
    assert out["passage"]["verdict"] == "red"
    assert len(_jenis(terbit, "rfid_passage_verdict")) == 1
    assert len(_jenis(terbit, "rfid_device_online")) == 1             # offline → online
    assert len(_jenis(terbit, "rfid_incident")) == 1
    assert all(_umum(c) for c in terbit if c.get("kind", "").startswith("rfid_")), terbit
    out = await rfid_ingest_service.ingest(dev, epcs=[epc])          # batch berikut, lintasan sama, putusan tetap
    assert out["passage"]["verdict"] == "red"
    assert len(_jenis(terbit, "rfid_passage_verdict")) == 1
    assert len(_jenis(terbit, "rfid_device_online")) == 1
    assert len(_jenis(terbit, "rfid_incident")) == 1


# ── Perangkat kembali online ────────────────────────────────────────────────
def _hb(umur_s: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=umur_s)).isoformat()


async def test_detak_lama_hanya_transisi_basi_ke_online(db, terbit):
    basi = rfid_incident_service.HEARTBEAT_STALE_SECONDS
    dev = {"id": _id("dev"), "type": "gate", "status": "online", "last_heartbeat": _hb(basi + 100)}
    await db.rfid_devices.insert_one(dict(dev))
    await rfid_ingest_service.heartbeat(dev)    # detak pertama sesudah basi → 1 sinyal
    await rfid_ingest_service.heartbeat(dev)    # detak kedua berturut-turut (masih online) → tanpa sinyal
    [c] = _jenis(terbit, "rfid_device_online")
    assert _umum(c), c
    segar = {"id": _id("dev"), "type": "gate", "status": "online", "last_heartbeat": _hb(basi - 60)}
    await db.rfid_devices.insert_one(dict(segar))
    await rfid_ingest_service.heartbeat(segar)  # belum melewati ambang layar kesehatan → tanpa sinyal
    mati = {"id": _id("dev"), "type": "gate", "status": "offline", "enabled": False}
    await db.rfid_devices.insert_one(dict(mati))
    await rfid_ingest_service.heartbeat(mati)   # dinonaktifkan: tidak ditulis, tidak bersinyal
    assert len(_jenis(terbit, "rfid_device_online")) == 1


def _telemetri(radio: str = "ready") -> dict:
    return {"event_id": uuid.uuid4().hex, "captured_at": _z(datetime.now(timezone.utc)), "config_version": "ds6-v1",
            "app_build": "uji", "sdk_version": "20251103", "radio_state": radio, "printer_state": "not_applicable",
            "erp_transport": "online", "pending_event_count": 0, "pending_bytes": 0, "oldest_pending_at": None,
            "free_storage_bytes": 1, "uptime_seconds": 1, "time_quality": "synced", "last_error": None}


async def test_telemetri_v2_hanya_transisi_basi_ke_online(db, terbit):
    dev = {"id": _id("dev"), "type": "fixed_reader", "warehouse_id": GUDANG, "protocol": "v2",
           "v2_config_version": "ds6-v1", "status": "offline"}
    await db.rfid_devices.insert_one(dict(dev))
    await rfid_v2_service.telemetry(dev, _telemetri())
    await rfid_v2_service.telemetry(dev, _telemetri())
    [c] = _jenis(terbit, "rfid_device_online")
    assert _umum(c), c
    assert _jenis(terbit, "rfid_health") == []   # radio siap, laporan segar: tidak ada aturan yang berubah


async def test_telemetri_printer_hanya_transisi_basi_ke_online(db, terbit):
    basi = rfid_incident_service.HEARTBEAT_STALE_SECONDS
    prn = {"id": _id("prn"), "type": "printer", "warehouse_id": GUDANG, "status": "online",
           "last_heartbeat": _hb(basi + 100)}
    await db.rfid_devices.insert_one(dict(prn))
    body = {"instance_id": "inst-ds6", "connector": {"version": "1"}, "printer": {"state": "ready", "reachable": True}}
    await rfid_printer_protocol.telemetry(prn, body)
    await rfid_printer_protocol.telemetry(prn, body)
    [c] = _jenis(terbit, "rfid_device_online")
    assert _umum(c), c


async def test_telemetri_printer_status_berubah_sekali_per_perubahan(db, terbit):
    # Ulasan akhir RFID M6 — kertas/pita habis, kepala terbuka: sinyal saat `printer_health.state` BERUBAH, bukan per
    # telemetri. Printer sudah online (detak segar) → tanpa sinyal "kembali online".
    prn = {"id": _id("prn"), "type": "printer", "warehouse_id": GUDANG, "status": "online", "last_heartbeat": _hb(10),
           "printer_health": {"state": "ready"}}
    await db.rfid_devices.insert_one(dict(prn))
    siap = {"instance_id": "inst-ds6-m6", "connector": {"version": "1"}, "printer": {"state": "ready", "reachable": True}}
    await rfid_printer_protocol.telemetry(prn, siap)
    await rfid_printer_protocol.telemetry(prn, siap)                      # telemetri sama 2× → 0 sinyal
    assert _jenis(terbit, "rfid_printer_state") == []
    habis = {**siap, "printer": {"state": "paper_out", "reachable": True}}
    await rfid_printer_protocol.telemetry(prn, habis)                     # siap → kertas habis: 1
    await rfid_printer_protocol.telemetry(prn, habis)                     # tetap kertas habis: 0
    [c] = _jenis(terbit, "rfid_printer_state")
    assert _umum(c), c
    await rfid_printer_protocol.telemetry(prn, siap)                      # pulih → 1 lagi
    assert len(_jenis(terbit, "rfid_printer_state")) == 2
    assert _jenis(terbit, "rfid_device_online") == []
    mati = {**prn, "id": _id("prn"), "enabled": False, "printer_health": {"state": "ready"}}
    await db.rfid_devices.insert_one(dict(mati))
    await rfid_printer_protocol.telemetry(mati, habis)                    # dinonaktifkan: tidak ditulis, tidak bersinyal
    assert len(_jenis(terbit, "rfid_printer_state")) == 2


# ── Kesehatan reader V2 ─────────────────────────────────────────────────────
async def test_kesehatan_reader_aktif_dan_sembuh_hanya_saat_transisi(db, terbit):
    dev = {"id": _id("dev"), "warehouse_id": GUDANG, "name": "U300 DS6", "v2_telemetry_at": _z(datetime.now(timezone.utc)),
           "v2_telemetry": {"radio_state": "stopped"}}
    await rfid_v2_health.check_device(dev)           # READER_STOPPED baru aktif → 1
    await rfid_v2_health.check_device(dev)           # masih aktif → 0
    sehat = {**dev, "v2_telemetry": {"radio_state": "ready"}}
    await rfid_v2_health.check_device(sehat)         # sembuh → 1
    await rfid_v2_health.check_device(sehat)         # tetap sehat → 0
    cs = _jenis(terbit, "rfid_health")
    assert len(cs) == 2 and all(_umum(c) for c in cs), cs


# ── Klaim job cetak ─────────────────────────────────────────────────────────
async def test_klaim_job_cetak_baru_bersinyal_kosong_dan_perpanjang_tidak(db, terbit):
    gudang = _id("wh")
    prn = {"id": _id("prn"), "type": "printer", "warehouse_id": gudang, "name": "Printer DS6", "capabilities": ["qr"]}
    await db.rfid_devices.insert_one(dict(prn))
    job = {"id": _id("pj"), "job_number": "PJ-DS6", "kind": "qr_label", "status": "queued", "warehouse_id": gudang,
           "owner_entity_id": KANDA, "created_at": now_iso(),
           "items": [{"item_id": "it_ds6_1", "roll_id": "r_ds6_3", "status": "pending", "zpl": "^XA^XZ"}]}
    await db.rfid_print_jobs.insert_one(dict(job))
    out = await rfid_printer_protocol.claim_jobs(prn)
    assert [(j["id"], j["redelivered"]) for j in out["jobs"]] == [(job["id"], False)]
    [c] = _jenis(terbit, "rfid_print_claim")
    assert c["topics"] == ["rfid"] and c["ids"] == [job["id"]] and c["entity_ids"] == [KANDA]
    assert c["exact"] is True and c["rule"] == 1
    ulang = await rfid_printer_protocol.claim_jobs(prn)                  # tarik ulang pemilik lease = attempt sama
    assert [j["redelivered"] for j in ulang["jobs"]] == [True]
    await rfid_printer_protocol.renew_lease(prn, job["id"], out["jobs"][0]["lease"]["attempt_id"])
    lain = {**prn, "id": _id("prn")}
    await db.rfid_devices.insert_one(dict(lain))
    assert (await rfid_printer_protocol.claim_jobs(lain))["count"] == 0  # poll kosong (job masih di-lease)
    assert len(_jenis(terbit, "rfid_print_claim")) == 1


# ── Verifikasi cetak selesai (web) ──────────────────────────────────────────
async def test_verifikasi_cetak_selesai_sinyal_membawa_id_sesi_dan_job(klien, kepala_admin, db, terbit):
    # Ulasan akhir RFID M3 — `last_verify` job baru ditulis saat sesi selesai, jadi rincian job yang terbuka di layar lain
    # tidak mengenal id sesi baru: sinyal permintaan ini wajib membawa id job juga (id sesi tetap ada).
    job_id, sid = new_id("pj"), new_id("rvs")
    await db.rfid_print_jobs.insert_one({"id": job_id, "job_number": "PJ-DS6-V", "kind": "rfid_tag", "status": "printed",
                                         "warehouse_id": GUDANG, "owner_entity_id": KSC, "created_at": now_iso(),
                                         "items": []})
    await db.rfid_verify_sessions.insert_one({
        "id": sid, "kind": "print_verify", "print_job_id": job_id, "revision": 1, "warehouse_id": GUDANG,
        "owner_entity_id": KSC, "expected": [], "scanned_epcs": [], "missing": [], "extra": [],
        "scan_sources": ["simulated"], "status": "open", "created_at": now_iso()})
    await bus.flush()
    r = await klien.post(f"/api/rfid/verify-sessions/{sid}/complete", headers=kepala_admin)
    assert r.status_code == 200, r.text
    await bus.flush()
    cs = [c for c in terbit if "rfid" in c["topics"] and sid in (c.get("ids") or [])]
    assert len(cs) == 1 and cs[0]["ids"] == [sid, job_id] and cs[0]["exact"] is True, cs
    assert (await db.rfid_print_jobs.find_one({"id": job_id}))["last_verify"]["session_id"] == sid


# ── Klasifikasi topik ───────────────────────────────────────────────────────
def test_klasifikasi_topik_rfid():
    assert topics_for("/api/rfid/roll-scans") == ["roll-scans"]           # satu per pindai HP: topik sempit sendiri
    assert excluded("/api/rfid/printers/label-preview")                    # pratinjau baca-saja
    assert not excluded("/api/rfid/printers/pr_0123456789ab/profile")
    for p in ("/api/handheld/tag-writes", "/api/handheld/tag-writes/htw_0123456789ab/confirm",
              "/api/handheld/devices", "/api/handheld/devices/hhd_0123456789ab/revoke"):
        assert {"handheld", "rfid"} <= set(topics_for(p)), p
    assert "rfid" not in topics_for("/api/handheld/batches")
    assert {"rfid", "wms", "inventory"} <= set(topics_for("/api/rfid/print-jobs"))
