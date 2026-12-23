"""DS-T20 — radio C5 per mode (spec §14, K-RFID-12/13/14): profil bawaan & batas, batch berpreset, roll asing lemah =
"roll di sekitar" (tidak dihitung asing), bacaan merah dikeluarkan dengan alasan, dan field baru di GET cek muat.

    python -m pytest backend/tests_mem/test_HH_radio_mode.py -n 0 -q
"""
import uuid

import pytest

from services import handheld_core as core

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
GUDANG = "wh_uji_hhr"
# Spec §14 (diubah pemilik 9 Des, d11e45b2): bawaan per mode — muat = Dekat, opname = Jauh, lainnya = Normal.
_MUAT = {"near": 8, "normal": 10, "far": 14, "default_preset": "near", "strong_rssi_dbm": -60}
RANGE_BAWAAN = {"default": {"near": 14, "normal": 20, "far": 30, "default_preset": "normal"},
                "outbound_so": _MUAT, "outbound_sample": _MUAT,
                "cycle_count": {"near": 14, "normal": 20, "far": 30, "default_preset": "far"},
                "outbound_makloon": _MUAT}   # GRG-T5 — cek muat daftar kirim makloon = baris muat (disengaja)
KUNCI_HASIL_LAMA = {"kind", "doc_id", "snapshot_stale", "current_version", "status", "items", "summary", "session_id", "doc",
                    "client_request_id", "server_time", "replay"}
RADIO = ("scan_ranges", "excluded_reads", "nearby_reads")


def _id(awal: str) -> str:
    return f"{awal}_hhr{uuid.uuid4().hex[:8]}"


def _epc() -> str:
    return f"E2A0{uuid.uuid4().hex[:20]}".upper()


async def _perangkat(klien, kepala_admin, kode: str) -> dict:
    r = await klien.post("/api/handheld/devices", headers=kepala_admin,
                         json={"name": f"C5 Uji {kode}", "warehouse_id": GUDANG, "code": kode, "scope_level": "warehouse"})
    assert r.status_code == 200, r.text
    return {"id": r.json()["device"]["id"], "key": r.json()["api_key"]}


@pytest.fixture(scope="module")
async def hh(klien, kepala_admin, akun, sesi, db):
    """Perangkat C5 di GUDANG + operator gudang PT KSC."""
    await db.warehouses.insert_one({"id": GUDANG, "code": "HHR", "name": "Gudang Uji Radio", "sharing_mode": "shared",
                                    "active": True})
    dev = await _perangkat(klien, kepala_admin, "C5-HHR")
    operator = await akun("warehouse", entitas=(KSC,))
    kepala = {"Authorization": (await sesi(operator))["Authorization"], "X-Device-Key": dev["key"]}
    return {"kepala": kepala, "operator": operator, **dev}


async def _cek_muat(db, *own: str) -> dict:
    """SO KSC + sesi cek muat terbuka di GUDANG dengan EPC milik dokumen `own`."""
    so, sid = _id("so"), _id("rvs")
    await db.sales_orders.insert_one({"id": so, "number": f"SO-{so[-8:]}", "entity_id": KSC})
    await db.rfid_verify_sessions.insert_one({
        "id": sid, "kind": "loading_check", "order_id": so, "so_number": f"SO-{so[-8:]}", "print_job_id": None,
        "owner_entity_id": KSC, "warehouse_id": GUDANG, "status": "open", "scanned_epcs": [], "missing": [], "extra": [],
        "expected": [{"epc": e, "roll_id": f"roll_{i}", "roll_no": f"R-{i}"} for i, e in enumerate(own)]})
    return {"so": so, "sid": sid, "doc": f"{so}~{GUDANG}"}


def _badan(cm: dict, reads=(), **kw) -> dict:
    return {"client_batch_id": f"hhr-{uuid.uuid4()}", "kind": "outbound_so", "doc_id": cm["doc"], "session_id": cm["sid"],
            "reads": [{"epc": e, **({"rssi": r} if r is not None else {})} for e, r in reads], **kw}


async def _kirim(klien, hh, badan: dict):
    r = await klien.post("/api/handheld/batches", headers=hh["kepala"], json=badan)
    assert r.status_code == 200, r.text
    return r.json()


async def _sesi(db, sid: str) -> dict:
    return await db.rfid_verify_sessions.find_one({"id": sid}, {"_id": 0})


def _hasil(out: dict) -> dict:
    return {i["ref"]: i["result"] for i in out["items"]}


# ── Profil bawaan & batas ───────────────────────────────────────────────────
async def test_profil_bawaan_memuat_jangkauan_per_mode(klien, hh):
    rf = core.DEFAULT_PROFILE["rfid"]
    assert rf["range"] == RANGE_BAWAAN
    assert rf["locate_power_dbm"] == 30 and rf["locate_hold_ms"] == 3000
    r = await klien.get("/api/handheld/device/config", headers={"X-Device-Key": hh["key"]})
    assert r.status_code == 200, r.text
    prof = r.json()["profile"]["rfid"]
    assert prof["range"] == RANGE_BAWAAN and prof["locate_power_dbm"] == 30 and prof["locate_hold_ms"] == 3000


async def test_penimpa_parsial_digabung_per_kunci():
    p = core.profile_of({"handheld_profile": {"rfid": {"power_dbm": 18, "range": {"outbound_so": {"near": 6}}}}})
    assert p["rfid"]["range"]["outbound_so"] == {**RANGE_BAWAAN["outbound_so"], "near": 6}
    assert p["rfid"]["range"]["default"] == RANGE_BAWAAN["default"]
    assert p["rfid"]["power_dbm"] == 18 and p["rfid"]["locate_power_dbm"] == 30
    assert core.DEFAULT_PROFILE["rfid"]["range"] == RANGE_BAWAAN, "profil bawaan tidak ikut berubah"


BURUK = [
    ({"range": {"outbound_so": {"near": 4}}}, "near"),
    ({"range": {"outbound_so": {"far": 31}}}, "far"),
    ({"range": {"default": {"normal": "20"}}}, "normal"),
    ({"range": {"default": {"normal": True}}}, "normal"),
    ({"range": {"outbound_so": {"sangat_jauh": 30}}}, "sangat_jauh"),
    ({"range": {"outbound_so": {"default_preset": "sedang"}}}, "default_preset"),
    ({"range": {"outbound_so": {"strong_rssi_dbm": -95}}}, "strong_rssi_dbm"),
    ({"range": {"outbound_so": {"strong_rssi_dbm": -20}}}, "strong_rssi_dbm"),
    ({"range": {"outbound_so": {"strong_rssi_dbm": "-60"}}}, "strong_rssi_dbm"),
    ({"range": {"gudang_x": {"near": 8, "normal": 10, "far": 14}}}, "gudang_x"),
    ({"range": {"putaway_in": {"near": 8}}}, "putaway_in"),
    ({"range": ["near"]}, "rfid.range"),
    ({"range": None}, "rfid.range"),
    ({"range": {"outbound_so": 10}}, "outbound_so"),
    ({"locate_power_dbm": 31}, "locate_power_dbm"),
    ({"locate_hold_ms": 499}, "locate_hold_ms"),
    ({"locate_hold_ms": 10001}, "locate_hold_ms"),
]


@pytest.mark.parametrize("rfid,petunjuk", BURUK, ids=[f"buruk{i}" for i in range(len(BURUK))])
async def test_set_profile_menolak_di_luar_batas(klien, kepala_admin, hh, db, rfid, petunjuk):
    r = await klien.put(f"/api/handheld/devices/{hh['id']}/profile", headers=kepala_admin, json={"profile": {"rfid": rfid}})
    assert r.status_code == 400, r.text
    det = r.json()["detail"]
    assert det["code"] == "PROFILE_INVALID" and petunjuk in det["message"], det
    d = await db.rfid_devices.find_one({"id": hh["id"]}, {"_id": 0, "handheld_profile": 1})
    assert "range" not in ((d.get("handheld_profile") or {}).get("rfid") or {}), "profil tidak berubah"


async def test_set_profile_menerima_radio_lengkap_dan_batas_tepi(klien, kepala_admin):
    dev = await _perangkat(klien, kepala_admin, "C5-HHR-P")
    rfid = {"locate_power_dbm": 30, "locate_hold_ms": 500,
            "range": {"outbound_so": {"near": 5, "normal": 9, "far": 30, "default_preset": "near", "strong_rssi_dbm": -90},
                      "outbound_sample": {"near": 6, "normal": 8, "far": 12, "strong_rssi_dbm": -30},
                      "cycle_count": {"near": 20, "normal": 24, "far": 30, "default_preset": "far"}}}
    r = await klien.put(f"/api/handheld/devices/{dev['id']}/profile", headers=kepala_admin, json={"profile": {"rfid": rfid}})
    assert r.status_code == 200, r.text
    rng = r.json()["profile"]["rfid"]["range"]
    assert rng["outbound_so"] == {"near": 5, "normal": 9, "far": 30, "default_preset": "near", "strong_rssi_dbm": -90}
    assert rng["default"] == RANGE_BAWAAN["default"], "baris yang tidak diubah tetap bawaan"
    assert rng["cycle_count"]["default_preset"] == "far"
    r = await klien.put(f"/api/handheld/devices/{dev['id']}/profile", headers=kepala_admin,
                        json={"profile": {"rfid": {"locate_hold_ms": 10000}}})
    assert r.status_code == 200, r.text
    conf = (await klien.get("/api/handheld/device/config", headers={"X-Device-Key": dev["key"]})).json()
    assert conf["profile"]["rfid"]["locate_hold_ms"] == 10000 and conf["profile"]["rfid"]["range"] == RANGE_BAWAAN


@pytest.mark.parametrize("nilai", [-60.5, -60.0], ids=["desimal", "desimal_nol"])
async def test_ambang_kuat_wajib_bilangan_bulat(klien, kepala_admin, hh, db, nilai):
    """T20-5 / T22-1 — C5 membaca ambang sebagai bilangan bulat (`optInt` memotong desimal): server menolak desimal."""
    r = await klien.put(f"/api/handheld/devices/{hh['id']}/profile", headers=kepala_admin,
                        json={"profile": {"rfid": {"range": {"outbound_so": {"strong_rssi_dbm": nilai}}}}})
    assert r.status_code == 400, r.text
    det = r.json()["detail"]
    assert det["code"] == "PROFILE_INVALID" and "strong_rssi_dbm" in det["message"] and "bilangan bulat" in det["message"], det
    d = await db.rfid_devices.find_one({"id": hh["id"]}, {"_id": 0, "handheld_profile": 1})
    assert "range" not in ((d.get("handheld_profile") or {}).get("rfid") or {}), "profil tidak berubah"


async def test_ambang_kuat_dari_profil_alat():
    from services import handheld_range as rng

    def dev(rfid):
        return {"handheld_profile": {"rfid": rfid}}
    assert rng.strong_threshold({}, "outbound_so") == -60
    assert rng.strong_threshold({}, "outbound_sample") == -60, "cek muat sampel punya baris sendiri (bawaan −60)"
    assert rng.strong_threshold(dev({"range": {"outbound_sample": {"strong_rssi_dbm": -70}}}), "outbound_sample") == -70
    assert rng.strong_threshold(dev({"range": {"outbound_sample": {"strong_rssi_dbm": None},
                                               "outbound_so": {"strong_rssi_dbm": -64}}}), "outbound_sample") is None, \
        "baris sampel tanpa ambang → `default` (tanpa ambang), BUKAN ambang cek muat SO — sama dengan C5"
    assert rng.strong_threshold(dev({"range": {"outbound_sample": {"strong_rssi_dbm": None},
                                               "default": {"strong_rssi_dbm": -66}}}), "outbound_sample") == -66
    assert rng.strong_threshold(dev({"range": {"outbound_so": {"strong_rssi_dbm": None},
                                               "default": {"strong_rssi_dbm": -66}}}), "outbound_so") == -66
    assert rng.strong_threshold(dev({"range": {"outbound_so": {"strong_rssi_dbm": None}}}), "outbound_so") is None


# ── Batch cek muat ──────────────────────────────────────────────────────────
async def test_asing_lemah_jadi_roll_di_sekitar_dan_preset_tercatat(klien, hh, db):
    own, asing = _epc(), _epc()
    cm = await _cek_muat(db, own)
    out = await _kirim(klien, hh, _badan(cm, [(own, -75), (asing, -72), (asing, -74)], range_preset="normal", power_dbm=10))
    assert out["status"] == "accepted", out
    assert _hasil(out) == {own: "matched"}, "milik dokumen tetap cocok walau lemah; asing lemah bukan 'extra'"
    assert out["doc"]["extra"] == 0 and out["summary"]["total"] == 1, out
    assert out["radio"]["nearby"] == [asing] and out["radio"]["strong_rssi_dbm"] == -60, out["radio"]
    s = await _sesi(db, cm["sid"])
    assert s["scanned_epcs"] == [own], "roll di sekitar tidak masuk bacaan sesi"
    assert [(n["epc"], n["rssi"]) for n in s["nearby_reads"]] == [(asing, -72)] and s["nearby_reads"][0]["at"]
    assert [(x["preset"], x["power_dbm"], x["by"]) for x in s["scan_ranges"]] == [("normal", 10, hh["operator"]["name"])]
    assert s["scan_ranges"][0]["at"]


async def test_asing_kuat_tetap_merah(klien, hh, db):
    own, kuat, tepat = _epc(), _epc(), _epc()
    cm = await _cek_muat(db, own)
    out = await _kirim(klien, hh, _badan(cm, [(own, -50), (kuat, -50), (tepat, -60)], range_preset="far", power_dbm=14))
    assert _hasil(out) == {own: "matched", kuat: "extra", tepat: "extra"}, "RSSI ≥ ambang = asing (merah)"
    assert out["doc"]["extra"] == 2 and out["radio"]["nearby"] == []
    s = await _sesi(db, cm["sid"])
    assert sorted(s["scanned_epcs"]) == sorted([own, kuat, tepat]) and not s.get("nearby_reads")


async def test_bacaan_tanpa_rssi_dianggap_kuat(klien, hh, db):
    tanpa, campur = _epc(), _epc()
    cm = await _cek_muat(db, _epc())
    out = await _kirim(klien, hh, _badan(cm, [(tanpa, None), (campur, -85), (campur, None)], range_preset="near",
                                         power_dbm=8))
    assert _hasil(out) == {tanpa: "extra", campur: "extra"}, "tanpa RSSI = kuat (aman)"
    assert not (await _sesi(db, cm["sid"])).get("nearby_reads")


async def test_bacaan_dikeluarkan_tersimpan_beralasan_dan_tidak_dihitung_asing(klien, hh, db):
    own, own2, dikenal, asing = _epc(), _epc(), _epc(), _epc()
    roll = _id("roll")
    await db.inventory_rolls.insert_one({"id": roll, "roll_no": "R-77", "warehouse_id": GUDANG})
    await db.rfid_tags.insert_one({"id": _id("tag"), "epc": dikenal, "status": "active", "roll_id": roll})
    cm = await _cek_muat(db, own, own2)
    out = await _kirim(klien, hh, _badan(cm, [(own, -50), (dikenal, -52)], excluded_reads=[
        {"epc": dikenal, "rssi": -52, "reason": "nearby"},
        {"epc": asing.lower(), "rssi": -48, "reason": "other", "note": "Tag rusak di palet sebelah"},
        {"epc": own2, "rssi": -50, "reason": "removed"}]))
    assert _hasil(out) == {own: "matched"}, "bacaan yang dikeluarkan bukan bacaan sesi"
    assert out["doc"]["extra"] == 0 and sorted(out["radio"]["excluded"]) == sorted([dikenal, asing])
    s = await _sesi(db, cm["sid"])
    assert s["scanned_epcs"] == [own]
    ex = {x["epc"]: x for x in s["excluded_reads"]}
    assert set(ex) == {dikenal, asing}, "EPC milik dokumen tidak pernah dikeluarkan"
    assert {k: ex[dikenal][k] for k in ("roll_no", "rssi", "reason", "note", "by")} == {
        "roll_no": "R-77", "rssi": -52, "reason": "nearby", "note": "", "by": hh["operator"]["name"]}
    assert ex[asing]["roll_no"] == "" and ex[asing]["reason"] == "other" and ex[asing]["note"] == "Tag rusak di palet sebelah"
    assert ex[dikenal]["at"] and not s.get("scan_ranges"), "tanpa preset/daya → tidak ada catatan jangkauan"


BUKTI_SALAH = [({"reason": "misread"}, "alasan"), ({"reason": "other"}, "catatan"), ({"reason": "other", "note": "   "}, "catatan"),
               ({"reason": "other", "note": "\u00a0\u00a0"}, "catatan"), ({"reason": "nearby", "note": "x" * 201}, "200"),
               ({"reason": "removed", "rssi": "kuat"}, "rssi")]


@pytest.mark.parametrize("butir,petunjuk", BUKTI_SALAH, ids=[
    "misread_lama", "lainnya_tanpa_catatan", "lainnya_catatan_kosong", "lainnya_catatan_nbsp", "catatan_terlalu_panjang",
    "rssi_bukan_angka"])
async def test_bukti_salah_dibuang_per_butir_bacaan_tetap_diproses(klien, hh, db, butir, petunjuk):
    """Ulasan akhir I3b / T20-2 — butir bukti tidak sah (enum spec §14 butir 3: removed | nearby | other; 'Lainnya' wajib
    bercatatan; catatan ≤ 200) dibuang PER BUTIR & dilaporkan di `evidence_rejected` (pesan Indonesia). Batch TIDAK ditolak
    seluruhnya: bacaan nyata & bukti lain yang sah tetap diproses; penolakan tercatat di jejak permintaan & audit batch."""
    own, salah, sah, sekitar = _epc(), _epc(), _epc(), _epc()
    cm = await _cek_muat(db, own)
    badan = _badan(cm, [(own, -50)], range_preset="near", power_dbm=8,
                   excluded_reads=[{"epc": salah, "rssi": -50, **butir}, {"epc": sah, "rssi": -49, "reason": "removed"}],
                   nearby_reads=[{"epc": sekitar, "rssi": -80}, {"rssi": -70}])
    out = await _kirim(klien, hh, badan)
    assert out["status"] == "accepted" and _hasil(out) == {own: "matched"}, out
    tolak = out["evidence_rejected"]
    assert [(t["field"], t["index"], t["epc"]) for t in tolak] == [("excluded_reads", 0, salah), ("nearby_reads", 1, "")], tolak
    assert petunjuk in tolak[0]["message"].lower() and "epc" in tolak[1]["message"].lower(), tolak
    s = await _sesi(db, cm["sid"])
    assert s["scanned_epcs"] == [own], "bacaan nyata tetap diterima sesi"
    assert [x["epc"] for x in s["excluded_reads"]] == [sah] and [x["epc"] for x in s["nearby_reads"]] == [sekitar]
    req = await db.handheld_requests.find_one({"key": badan["client_batch_id"]}, {"_id": 0})
    assert req["excluded_count"] == 1 and req["nearby_count"] == 1 and len(req["evidence_rejected"]) == 2, req
    a = await db.audit_logs.find_one({"action": "handheld_batch", "entity_id": badan["client_batch_id"]}, {"_id": 0})
    assert a["after"]["evidence_rejected"] == 2, a["after"]


async def test_bukti_berlebih_atau_bukan_daftar_tidak_menolak_batch(klien, hh, db):
    own = _epc()
    cm = await _cek_muat(db, own)
    lebih = [{"epc": _epc(), "reason": "removed"} for _ in range(52)]
    out = await _kirim(klien, hh, _badan(cm, [(own, -50)], excluded_reads=lebih, nearby_reads="bukan daftar"))
    assert _hasil(out) == {own: "matched"}, out
    assert [(t["field"], t["index"]) for t in out["evidence_rejected"]] == [
        ("excluded_reads", 50), ("excluded_reads", 51), ("nearby_reads", None)], out["evidence_rejected"]
    assert "50" in out["evidence_rejected"][0]["message"]
    assert len((await _sesi(db, cm["sid"]))["excluded_reads"]) == 50


async def test_batch_tanpa_field_baru_perilaku_lama_persis(klien, hh, db):
    own, asing = _epc(), _epc()
    cm = await _cek_muat(db, own)
    badan = _badan(cm, [(own, None), (asing, -40)])
    out = await _kirim(klien, hh, badan)
    assert set(out) == KUNCI_HASIL_LAMA, set(out) ^ KUNCI_HASIL_LAMA
    assert _hasil(out) == {own: "matched", asing: "extra"} and out["doc"]["extra"] == 1
    s = await _sesi(db, cm["sid"])
    assert not (set(RADIO) | {"rejected_exclusions"}) & set(s), "sesi tidak mendapat field baru"
    req = await db.handheld_requests.find_one({"key": badan["client_batch_id"]}, {"_id": 0})
    assert not {"range_preset", "power_dbm", "excluded_count", "nearby_count"} & set(req)


async def test_kirim_ulang_tidak_menggandakan_catatan(klien, hh, db):
    own, lemah, sekitar, merah = _epc(), _epc(), _epc(), _epc()
    cm = await _cek_muat(db, own)
    badan = _badan(cm, [(own, -50), (lemah, -75)], range_preset="near", power_dbm=8,
                   nearby_reads=[{"epc": sekitar, "rssi": -80}], excluded_reads=[{"epc": merah, "rssi": -50, "reason": "nearby"}])

    async def hitung():
        s = await _sesi(db, cm["sid"])
        return tuple(len(s.get(k) or []) for k in RADIO)

    o1 = await _kirim(klien, hh, badan)
    assert not o1["replay"] and await hitung() == (1, 1, 2)
    assert sorted(o1["radio"]["nearby"]) == sorted([lemah, sekitar])
    o2 = await _kirim(klien, hh, badan)
    assert o2["replay"] and await hitung() == (1, 1, 2)
    beda = {**badan, "nearby_reads": [{"epc": _epc(), "rssi": -81}]}
    o3 = await _kirim(klien, hh, beda)
    assert o3["replay"], "nearby/excluded bukan bagian digest — tidak IDEMPOTENCY_CONFLICT"
    # Proses mati di tengah → batch diproses ulang: catatan tetap tidak berganda.
    await db.handheld_requests.update_one({"key": badan["client_batch_id"]}, {"$set": {"status": "processing", "started_ts": 0}})
    o4 = await _kirim(klien, hh, badan)
    assert not o4["replay"] and await hitung() == (1, 1, 2)
    # Batch lain: EPC sekitar yang sama tetap satu; alasan lain untuk EPC yang sama = catatan baru.
    lain = _badan(cm, [(lemah, -79)], range_preset="normal", power_dbm=10, nearby_reads=[{"epc": sekitar, "rssi": -70}],
                  excluded_reads=[{"epc": merah, "reason": "nearby"}, {"epc": merah, "reason": "removed"}])
    await _kirim(klien, hh, lain)
    assert await hitung() == (2, 2, 2)


async def test_ambang_mengikuti_profil_alat_pengirim(klien, kepala_admin, hh, db):
    asing = _epc()
    cm = await _cek_muat(db, _epc())
    r = await klien.put(f"/api/handheld/devices/{hh['id']}/profile", headers=kepala_admin,
                        json={"profile": {"rfid": {"range": {"outbound_so": {"strong_rssi_dbm": -80}}}}})
    assert r.status_code == 200, r.text
    try:
        out = await _kirim(klien, hh, _badan(cm, [(asing, -72)]))
        assert _hasil(out) == {asing: "extra"}, "−72 ≥ ambang −80 alat ini → asing kuat"
    finally:
        r = await klien.put(f"/api/handheld/devices/{hh['id']}/profile", headers=kepala_admin, json={"profile": {}})
        assert r.status_code == 200, r.text


# ── GET cek muat (web) ──────────────────────────────────────────────────────
async def test_get_cek_muat_mengembalikan_field_radio(klien, kepala_admin, hh, db):
    own, lemah, merah = _epc(), _epc(), _epc()
    cm = await _cek_muat(db, own)
    await _kirim(klien, hh, _badan(cm, [(own, -50), (lemah, -75)], range_preset="normal", power_dbm=10,
                                   excluded_reads=[{"epc": merah, "rssi": -55, "reason": "removed"}]))
    url = f"/api/outbound/so/{cm['so']}/loading-check?warehouse_id={GUDANG}"
    r = await klien.get(url, headers=kepala_admin)
    assert r.status_code == 200, r.text
    buka = r.json()["open_session"]
    assert [x["preset"] for x in buka["scan_ranges"]] == ["normal"] and [x["epc"] for x in buka["nearby_reads"]] == [lemah]
    assert [(x["epc"], x["reason"]) for x in buka["excluded_reads"]] == [(merah, "removed")]
    # Sesi selesai → hasil terakhir membawa bukti radio sesi itu.
    await db.rfid_verify_sessions.update_one({"id": cm["sid"]}, {"$set": {"status": "completed"}})
    await db.sales_orders.update_one({"id": cm["so"]}, {"$set": {f"loading_checks.{GUDANG}": {
        "session_id": cm["sid"], "result": "clean", "warehouse_id": GUDANG, "matched": 1, "expected": 1, "missing": [],
        "extra": []}}})
    last = (await klien.get(url, headers=kepala_admin)).json()["last_result"]
    assert [x["power_dbm"] for x in last["scan_ranges"]] == [10] and [x["epc"] for x in last["nearby_reads"]] == [lemah]
    assert [x["reason"] for x in last["excluded_reads"]] == ["removed"] and last["result"] == "clean"
    # Sesi lama tanpa field baru → daftar kosong (bentuk tetap).
    lama = await _cek_muat(db, _epc())
    r = await klien.get(f"/api/outbound/so/{lama['so']}/loading-check?warehouse_id={GUDANG}", headers=kepala_admin)
    assert all(r.json()["open_session"][k] == [] for k in RADIO), r.json()["open_session"]


# ── Ulasan akhir I2: pengecualian terlihat di tempat hasil "bersih" dipakai ──
ALAT = "C5 Uji C5-HHR"


async def test_pengecualian_tercatat_di_audit_dengan_alat(klien, hh, db):
    """Setiap pengecualian: baris sesi membawa alat; satu baris audit per pengecualian (roll, alasan, catatan, operator,
    alat) — tidak berganda saat kirim ulang / proses ulang. Audit batch membawa jumlah dikeluarkan & di sekitar."""
    own, dikenal, asing = _epc(), _epc(), _epc()
    roll = _id("roll")
    await db.inventory_rolls.insert_one({"id": roll, "roll_no": "R-88", "warehouse_id": GUDANG})
    await db.rfid_tags.insert_one({"id": _id("tag"), "epc": dikenal, "status": "active", "roll_id": roll})
    cm = await _cek_muat(db, own)
    badan = _badan(cm, [(own, -50)], range_preset="near", power_dbm=8, nearby_reads=[{"epc": _epc(), "rssi": -80}],
                   excluded_reads=[{"epc": dikenal, "rssi": -52, "reason": "nearby"},
                                   {"epc": asing, "rssi": -48, "reason": "other", "note": "Tag rusak"}])
    await _kirim(klien, hh, badan)
    s = await _sesi(db, cm["sid"])
    assert [x["device_name"] for x in s["excluded_reads"]] == [ALAT, ALAT]

    async def audit_rows():
        return await db.audit_logs.find({"action": "loading_check_read_excluded", "entity_id": cm["so"]}, {"_id": 0}).to_list(20)
    rows = await audit_rows()
    assert sorted((r["after"]["roll_no"], r["after"]["reason"], r["after"]["note"]) for r in rows) == [
        ("", "other", "Tag rusak"), ("R-88", "nearby", "")], rows
    assert all(r["actor"] == hh["operator"]["name"] and r["after"]["device"] == ALAT and r["after"]["check_id"] == cm["sid"]
               and r["after"]["epc"] in (dikenal, asing) for r in rows), rows
    assert sorted(r["reason"] for r in rows) == ["Bacaan nyasar — roll di sekitar, tidak dimuat", "Lainnya: Tag rusak"]
    batch = await db.audit_logs.find_one({"action": "handheld_batch", "entity_id": badan["client_batch_id"]}, {"_id": 0})
    assert batch["after"]["excluded"] == 2 and batch["after"]["nearby"] == 1, batch["after"]
    assert (await _kirim(klien, hh, badan))["replay"]
    await db.handheld_requests.update_one({"key": badan["client_batch_id"]}, {"$set": {"status": "processing", "started_ts": 0}})
    assert not (await _kirim(klien, hh, badan))["replay"]
    assert len(await audit_rows()) == 2, "kirim ulang / proses ulang tidak menggandakan audit pengecualian"


async def _cek_muat_nyata(db) -> dict:
    """Cek muat dengan roll SO bertag aktif (dipakai Selesaikan: daftar yang diharapkan dihitung ulang dari roll)."""
    so, sid, roll, tag, epc = _id("so"), _id("rvs"), _id("roll"), _id("tag"), _epc()
    await db.sales_orders.insert_one({"id": so, "number": f"SO-{so[-8:]}", "entity_id": KSC})
    await db.inventory_rolls.insert_one({"id": roll, "roll_no": f"R-{roll[-6:]}", "warehouse_id": GUDANG, "owner_entity_id": KSC,
                                         "status": "committed", "length_remaining": 25.0, "rfid_tag_id": tag,
                                         "reserved_ref": {"type": "sales_order", "id": so}, "updated_at": "2026-12-09T08:00:00+07:00"})
    await db.rfid_tags.insert_one({"id": tag, "epc": epc, "status": "active", "roll_id": roll})
    await db.rfid_verify_sessions.insert_one({
        "id": sid, "kind": "loading_check", "order_id": so, "so_number": f"SO-{so[-8:]}", "print_job_id": None,
        "owner_entity_id": KSC, "warehouse_id": GUDANG, "status": "open", "scanned_epcs": [], "missing": [], "extra": [],
        "expected": [{"epc": epc, "roll_id": roll, "roll_no": f"R-{roll[-6:]}"}], "untagged": [], "untagged_resolved": []})
    return {"so": so, "sid": sid, "doc": f"{so}~{GUDANG}", "roll": roll, "epc": epc}


async def test_bukti_saja_lalu_selesai_hasil_tersimpan_menyebut_pengecualian(klien, kepala_admin, hh, db):
    """T20-6 + I2 — alur C5 `complete()`: batch bukti saja (tanpa bacaan) lalu Selesaikan. Hasil tersimpan (penentu boleh
    kirim) membawa jumlah dikeluarkan / di sekitar + daftar ringkas (roll, alasan, siapa, kapan, alat); `by_warehouse` dan
    jejak roll menyebutnya ("BERSIH · 1 dikeluarkan operator")."""
    cm = await _cek_muat_nyata(db)
    await _kirim(klien, hh, _badan(cm, [(cm["epc"], -50)], range_preset="near", power_dbm=8))
    asing, sekitar = _epc(), _epc()
    out = await _kirim(klien, hh, _badan(cm, range_preset="near", power_dbm=8, nearby_reads=[{"epc": sekitar, "rssi": -78}],
                                         excluded_reads=[{"epc": asing, "rssi": -50, "reason": "removed"}]))
    assert out["status"] == "accepted" and out["items"] == [] and out["radio"]["excluded"] == [asing], out
    assert (await _sesi(db, cm["sid"]))["scanned_epcs"] == [cm["epc"]], "batch bukti saja tidak menambah bacaan"
    r = await klien.post(f"/api/handheld/tasks/outbound_so/{cm['doc']}/complete", headers=hh["kepala"],
                         json={"client_request_id": f"hhr-c-{uuid.uuid4()}", "session_id": cm["sid"]})
    assert r.status_code == 200 and r.json()["result"] == "clean", r.text
    lc = (await db.sales_orders.find_one({"id": cm["so"]}, {"_id": 0}))["loading_checks"][GUDANG]
    assert lc["result"] == "clean" and lc["excluded_count"] == 1 and lc["nearby_count"] == 1, lc
    assert [{k: x.get(k) for k in ("epc", "roll_no", "reason", "note", "by", "device_name")} for x in lc["excluded"]] == [
        {"epc": asing, "roll_no": "", "reason": "removed", "note": "", "by": hh["operator"]["name"], "device_name": ALAT}]
    assert lc["excluded"][0]["at"]
    g = (await klien.get(f"/api/outbound/so/{cm['so']}/loading-check?warehouse_id={GUDANG}", headers=kepala_admin)).json()
    assert g["last_result"]["excluded_count"] == 1 and g["last_result"]["nearby_count"] == 1, g["last_result"]
    assert [(w["warehouse_id"], w["excluded_count"], w["nearby_count"]) for w in g["by_warehouse"]] == [(GUDANG, 1, 1)]
    from services.roll_timeline_service import roll_info
    muat = [e["title"] for e in (await roll_info(cm["roll"], entity_ids=[KSC]))["events"] if e["kind"] == "loading"]
    assert muat and "BERSIH · 1 dikeluarkan operator" in muat[0], muat


async def test_selesai_tanpa_pengecualian_jumlah_nol(klien, hh, db):
    cm = await _cek_muat_nyata(db)
    await _kirim(klien, hh, _badan(cm, [(cm["epc"], -50)]))
    r = await klien.post(f"/api/handheld/tasks/outbound_so/{cm['doc']}/complete", headers=hh["kepala"],
                         json={"client_request_id": f"hhr-c-{uuid.uuid4()}", "session_id": cm["sid"]})
    assert r.status_code == 200 and r.json()["result"] == "clean", r.text
    lc = (await db.sales_orders.find_one({"id": cm["so"]}, {"_id": 0}))["loading_checks"][GUDANG]
    assert (lc["excluded_count"], lc["nearby_count"], lc["excluded"]) == (0, 0, [])
    assert (lc["rejected_exclusion_count"], lc["rejected_exclusions"]) == (0, []) and "rejected_exclusions_overflow" not in lc
    from services.roll_timeline_service import roll_info
    muat = [e["title"] for e in (await roll_info(cm["roll"], entity_ids=[KSC]))["events"] if e["kind"] == "loading"]
    assert muat and "dikeluarkan" not in muat[0] and "ditolak" not in muat[0] and "BERSIH" in muat[0], muat


# ── DS-FR4 (K-RFID-12): pengecualian yang ditolak ERP = gagal-tertutup ─────────
async def _selesai(klien, hh, cm) -> dict:
    r = await klien.post(f"/api/handheld/tasks/outbound_so/{cm['doc']}/complete", headers=hh["kepala"],
                         json={"client_request_id": f"hhr-c-{uuid.uuid4()}", "session_id": cm["sid"]})
    assert r.status_code == 200, r.text
    return r.json()


async def _hasil_muat(db, cm) -> dict:
    return (await db.sales_orders.find_one({"id": cm["so"]}, {"_id": 0}))["loading_checks"][GUDANG]


async def test_pengecualian_ditolak_lalu_selesai_tidak_bersih(klien, kepala_admin, hh, db):
    """Roll asing merah dikeluarkan dengan alasan yang ditolak ERP ('Lainnya' tanpa catatan) → alasannya TIDAK tercatat di
    ERP, jadi Selesaikan menghitungnya roll asing: hasil TIDAK BERSIH (`with_issues`), hasil tersimpan menyebut
    `rejected_exclusion_count` + daftar; sesi & audit mencatat penolakan (roll, alasan, catatan, galat, operator, alat).
    EPC milik dokumen tidak pernah dicatat sebagai roll asing; kirim ulang butir yang sama tidak menggandakan catatan/audit."""
    cm = await _cek_muat_nyata(db)
    asing, roll = _epc(), _id("roll")
    await db.inventory_rolls.insert_one({"id": roll, "roll_no": "R-55", "warehouse_id": GUDANG})
    await db.rfid_tags.insert_one({"id": _id("tag"), "epc": asing, "status": "active", "roll_id": roll})
    salah = [{"epc": asing, "rssi": -50, "reason": "other", "note": ""}, {"epc": cm["epc"], "reason": "misread"}]
    out = await _kirim(klien, hh, _badan(cm, [(cm["epc"], -50)], range_preset="near", power_dbm=8, excluded_reads=salah))
    assert [t["epc"] for t in out["evidence_rejected"]] == [asing, cm["epc"]], out
    assert (out["evidence_rejected"][0]["reason"], out["evidence_rejected"][0]["note"]) == ("other", "")
    s = await _sesi(db, cm["sid"])
    assert [{k: x[k] for k in ("epc", "roll_no", "reason", "note", "by", "device_name")} for x in s["rejected_exclusions"]] == [
        {"epc": asing, "roll_no": "R-55", "reason": "other", "note": "", "by": hh["operator"]["name"], "device_name": ALAT}]
    assert "catatan" in s["rejected_exclusions"][0]["error"].lower() and s["rejected_exclusions"][0]["at"]
    assert not s.get("excluded_reads") and s["scanned_epcs"] == [cm["epc"]], "bacaan dokumen tetap diterima"
    # Aplikasi lama mengirim ulang butir yang sama di batch bukti saja sebelum Selesaikan → tetap satu catatan & satu audit.
    await _kirim(klien, hh, _badan(cm, excluded_reads=salah[:1]))
    assert len((await _sesi(db, cm["sid"]))["rejected_exclusions"]) == 1
    rows = await db.audit_logs.find({"action": "loading_check_exclusion_rejected", "entity_id": cm["so"]}, {"_id": 0}).to_list(5)
    assert len(rows) == 1 and rows[0]["actor"] == hh["operator"]["name"], rows
    assert {k: rows[0]["after"][k] for k in ("check_id", "epc", "roll_no", "reason", "note", "device")} == {
        "check_id": cm["sid"], "epc": asing, "roll_no": "R-55", "reason": "other", "note": "", "device": ALAT}
    assert "ditolak ERP" in rows[0]["reason"] and "catatan" in rows[0]["after"]["error"].lower(), rows[0]
    res = await _selesai(klien, hh, cm)
    assert res["result"] == "with_issues", res
    lc = await _hasil_muat(db, cm)
    assert lc["result"] == "with_issues" and lc["extra"] == [asing] and lc["missing"] == [], lc
    assert lc["rejected_exclusion_count"] == 1 and lc["excluded_count"] == 0, lc
    assert [{k: x[k] for k in ("epc", "roll_no", "reason", "note", "by", "device_name")} for x in lc["rejected_exclusions"]] == [
        {"epc": asing, "roll_no": "R-55", "reason": "other", "note": "", "by": hh["operator"]["name"], "device_name": ALAT}]
    assert lc["rejected_exclusions"][0]["error"] and lc["rejected_exclusions"][0]["at"]
    g = (await klien.get(f"/api/outbound/so/{cm['so']}/loading-check?warehouse_id={GUDANG}", headers=kepala_admin)).json()
    assert g["last_result"]["rejected_exclusion_count"] == 1 and g["by_warehouse"][0]["rejected_exclusion_count"] == 1, g
    from services.roll_timeline_service import roll_info
    muat = [e["title"] for e in (await roll_info(cm["roll"], entity_ids=[KSC]))["events"] if e["kind"] == "loading"]
    assert muat and "ADA SELISIH · 1 pengecualian ditolak ERP" in muat[0], muat


@pytest.mark.parametrize("urutan", ["ditolak_lalu_sah", "sah_ditolak_sah_lagi"])
async def test_pengecualian_sah_sesudah_ditolak_menghapus_efek(klien, hh, db, urutan):
    """Pengecualian SAH untuk EPC yang sama yang dikirim SESUDAH penolakan menghapus efeknya → Selesaikan BERSIH (dengan
    pengecualian tercatat). Juga bila alasan sah itu sama dengan yang sudah tercatat sebelumnya (tidak ditulis ulang)."""
    cm = await _cek_muat_nyata(db)
    asing = _epc()
    sah = [{"epc": asing, "rssi": -50, "reason": "removed"}]
    if urutan == "sah_ditolak_sah_lagi":
        await _kirim(klien, hh, _badan(cm, excluded_reads=sah))
    out = await _kirim(klien, hh, _badan(cm, [(cm["epc"], -50)], excluded_reads=[{"epc": asing, "reason": "other", "note": " "}]))
    assert [t["epc"] for t in out["evidence_rejected"]] == [asing]
    assert [x["epc"] for x in (await _sesi(db, cm["sid"]))["rejected_exclusions"]] == [asing]
    await _kirim(klien, hh, _badan(cm, excluded_reads=sah))
    s = await _sesi(db, cm["sid"])
    assert s["rejected_exclusions"] == [] and [x["epc"] for x in s["excluded_reads"]] == [asing], s
    res = await _selesai(klien, hh, cm)
    assert res["result"] == "clean", res
    lc = await _hasil_muat(db, cm)
    assert (lc["result"], lc["extra"], lc["excluded_count"], lc["rejected_exclusion_count"]) == ("clean", [], 1, 0), lc


async def test_penolakan_melebihi_batas_tetap_tidak_bersih(klien, hh, db, monkeypatch):
    """Daftar penolakan penuh → penolakan berikutnya tidak hilang diam-diam: sesi ditandai, Selesaikan TIDAK BERSIH."""
    from services import handheld_range as radio
    monkeypatch.setattr(radio, "REJECTED_MAX", 1)
    cm = await _cek_muat_nyata(db)
    a, b = _epc(), _epc()
    await _kirim(klien, hh, _badan(cm, [(cm["epc"], -50)], excluded_reads=[{"epc": a, "reason": "x"}, {"epc": b, "reason": "x"}]))
    s = await _sesi(db, cm["sid"])
    assert [x["epc"] for x in s["rejected_exclusions"]] == [a] and s["rejected_exclusions_overflow"] is True, s
    await _kirim(klien, hh, _badan(cm, excluded_reads=[{"epc": a, "reason": "removed"}]))
    assert (await _sesi(db, cm["sid"]))["rejected_exclusions"] == []
    assert (await _selesai(klien, hh, cm))["result"] == "with_issues"
    lc = await _hasil_muat(db, cm)
    assert lc["rejected_exclusions_overflow"] is True and lc["rejected_exclusion_count"] == 0 and lc["extra"] == [], lc


# ── T20-6: jenis lain ───────────────────────────────────────────────────────
async def test_opname_tidak_dipilah_ambang(klien, kepala_admin, hh, db):
    """Opname (`cycle_count`): ambang sinyal kuat tidak berlaku — bacaan lemah tetap bacaan sesi, tanpa kunci `radio`, sesi
    tanpa bukti radio; preset & daya tetap tercatat di jejak permintaan. DS-FR4 (ulasan ulang M2): profil alat MEMBAWA ambang
    −60 di baris `cycle_count` dan `default`, jadi bacaan −89 hanya tetap bacaan karena opname memang tidak dipilah."""
    from services import handheld_range as radio
    own, lemah, sid = _epc(), _epc(), _id("rvs")
    r = await klien.put(f"/api/handheld/devices/{hh['id']}/profile", headers=kepala_admin, json={"profile": {"rfid": {"range": {
        "default": {"strong_rssi_dbm": -60}, "cycle_count": {"strong_rssi_dbm": -60}}}}})
    assert r.status_code == 200, r.text
    try:
        alat = await db.rfid_devices.find_one({"id": hh["id"]}, {"_id": 0})
        assert radio.strong_threshold(alat, "cycle_count") == -60, "ambang opname eksplisit di profil uji"
        await db.rfid_verify_sessions.insert_one({"id": sid, "kind": "cycle_count", "warehouse_id": GUDANG, "owner_entity_id": KSC,
                                                  "status": "open", "expected": [{"epc": own, "roll_id": "roll_cc", "roll_no": "R-CC"}],
                                                  "scanned_epcs": []})
        badan = {"client_batch_id": f"hhr-{uuid.uuid4()}", "kind": "cycle_count", "doc_id": GUDANG, "session_id": sid,
                 "reads": [{"epc": own, "rssi": -88}, {"epc": lemah, "rssi": -89}], "range_preset": "far", "power_dbm": 30,
                 "nearby_reads": [{"epc": _epc(), "rssi": -80}]}
        out = await _kirim(klien, hh, badan)
        assert _hasil(out) == {own: "matched", lemah: "extra"} and "radio" not in out, out
        s = await _sesi(db, sid)
        assert sorted(s["scanned_epcs"]) == sorted([own, lemah]) and not set(RADIO) & set(s)
        req = await db.handheld_requests.find_one({"key": badan["client_batch_id"]}, {"_id": 0})
        assert (req["range_preset"], req["power_dbm"]) == ("far", 30)
    finally:
        r = await klien.put(f"/api/handheld/devices/{hh['id']}/profile", headers=kepala_admin, json={"profile": {}})
        assert r.status_code == 200, r.text


async def test_cek_muat_sampel_memilah_asing_lemah(klien, hh, db):
    """Cek muat sampel (`outbound_sample`): ambang dari baris sampel (bawaan −60) — lemah = di sekitar, kuat = asing."""
    own, lemah, kuat = _epc(), _epc(), _epc()
    cm = await _cek_muat(db, own)
    out = await _kirim(klien, hh, {**_badan(cm, [(own, -70), (lemah, -75), (kuat, -55)], range_preset="near", power_dbm=8),
                                   "kind": "outbound_sample"})
    assert _hasil(out) == {own: "matched", kuat: "extra"}, out
    assert out["radio"]["nearby"] == [lemah] and out["radio"]["strong_rssi_dbm"] == -60, out["radio"]
    s = await _sesi(db, cm["sid"])
    assert sorted(s["scanned_epcs"]) == sorted([own, kuat]) and [n["epc"] for n in s["nearby_reads"]] == [lemah]
    assert [(x["preset"], x["power_dbm"]) for x in s["scan_ranges"]] == [("near", 8)]
