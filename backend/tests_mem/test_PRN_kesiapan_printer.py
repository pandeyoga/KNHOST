"""PRN-ERP (18 Des 2026) — kesiapan printer label RFID CP30EN sebelum dicolok pertama kali (sisi ERP).

Temuan: `.superpowers/sdd/2026-12-18-kesiapan-printer-reader/audit-printer.md`; kontrak bersama connector ↔ ERP:
`kontrak-perbaikan-printer.md` (K-A … K-E). Database tiruan: `array_filters` lewat `pembantu_prn.larik_tapis()`;
klaim atomik / balapan sungguhan diuji di `backend/tests/test_prep_f_printer.py` (MongoDB asli).

    python -m pytest -q -p no:cacheprovider -n0 backend/tests_mem/test_PRN_kesiapan_printer.py
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from pembantu import AKTOR_UJI
from pembantu_prn import gudang, item, job_rfid, larik_tapis, printer, roll, uid

KSC = "ent_ksc"
LEWAT = "2000-01-01T00:00:00+00:00"


@pytest.fixture(autouse=True)
def _larik():
    with larik_tapis():
        yield


def _jam(detik_lalu: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=detik_lalu)).isoformat()


async def _dev(db, dev):
    return await db.rfid_devices.find_one({"id": dev["id"]}, {"_id": 0})


async def _klaim(db, dev, inst=None, contract=True):
    from services import rfid_printer_protocol as prn
    return await prn.claim_jobs(await _dev(db, dev), 5, inst, contract=contract)


async def _tag(db, tid):
    return await db.rfid_tags.find_one({"id": tid}, {"_id": 0}) or {}


# ═══ Label — judul tidak kehilangan ujung (permintaan pemilik) ═══════════════════════════════════════════════════════
NAMA = ["CHARITY EMBRO PRINT 18398 / ST 04 BIRU A", "CHARITY EMBRO PRINT 18398 / ST 04 KHAKI A",
        "CHARITY EMBRO PRINT 18398 / ST 04 CREAM A", "CHARITY EMBRO PRINT 18398 / ST 04 PINK A"]


@pytest.mark.parametrize("dpi", [203, 300])
def test_PRN_label_judul_menyusut_lalu_potong_tengah(dpi):
    """Dulu keempat produk tercetak "CHARITY EMBRO PRINT 18398 / S" (29 huruf @ w22). Kolom teks 405 dot @203 dpi
    (596 @300): w16 → 405 // (16 × 0,62) = 40 huruf. BIRU A & PINK A (40 huruf) muat utuh di huruf terkecil; KHAKI A &
    CREAM A (41) dipotong TENGAH: ekor varian "ST 04 KHAKI A" (13) utuh, kepala 40 − 2 − 13 = 25 huruf."""
    from services import rfid_label_template as tpl
    prof = tpl.normalize_profile({"dpi": dpi})
    teks, ukuran = [], []
    for n in NAMA:
        lay = tpl.layout({**tpl.sample_snapshot(), "product_name": n}, prof)
        t = next(e for e in lay["elements"] if e.get("role") == "title")
        teks.append(t["text"])
        ukuran.append((t["h"], t["w"]))
        assert len(t["text"]) * t["w"] * 0.62 <= t["width"] + 1, t       # muat di kolom teks
        z = tpl.render_zpl({**tpl.sample_snapshot(), "product_name": n}, prof)
        assert f"^A0N,{t['h']},{t['w']}^FH_^FD{t['text']}^FS" in z           # ZPL = tata letak = pratinjau
    min_h, min_w = (20, 16) if dpi == 203 else (30, 24)                     # h20/w16 × 300/203 → 30/24
    assert ukuran == [(min_h, min_w)] * 4
    assert teks == ["CHARITY EMBRO PRINT 18398 / ST 04 BIRU A", "CHARITY EMBRO PRINT 18398..ST 04 KHAKI A",
                    "CHARITY EMBRO PRINT 18398..ST 04 CREAM A", "CHARITY EMBRO PRINT 18398 / ST 04 PINK A"]
    assert len(set(teks)) == 4 and all(x.isascii() for x in teks)
    lay = tpl.layout({**tpl.sample_snapshot(), "product_name": NAMA[1]}, prof)
    assert "title" in lay["truncated"] and any("tengah" in w for w in lay["warnings"])
    biasa = tpl.layout(tpl.sample_snapshot(), prof)                          # nama pendek: ukuran PREP-F, tanpa tanda
    t0 = next(e for e in biasa["elements"] if e.get("role") == "title")
    assert (t0["h"], t0["w"]) == ((26, 22) if dpi == 203 else (38, 33)) and not biasa["truncated"] and not biasa["warnings"]


def test_PRN_label_potong_tengah_tanpa_varian_dan_angka_koma():
    from services import rfid_label_template as tpl
    t, cut = tpl.cut_middle("Kain Batik Tulis Mega Mendung Premium Super Panjang Sekali Warna Biru Laut", 40)
    assert cut and len(t) == 40 and t.startswith("Kain Batik Tulis Me") and t.endswith("Warna Biru Laut") and ".." in t
    assert tpl.cut_middle("pendek", 40) == ("pendek", False)
    assert [tpl.format_qty_id(q) for q in (52.5, 50, 1234.5, 0.25, 0)] == ["52,5", "50", "1.234,5", "0,25", "0"]
    snap = {**tpl.sample_snapshot(), "qty": 52.5, "unit": "yard"}
    z = tpl.render_zpl(snap, tpl.normalize_profile(None))
    assert "| 52,5 yard^FS" in z and "52.5" not in z
    # lot panjang: jumlah (ekor) tetap tercetak
    lay = tpl.layout({**snap, "lot": "LOT-SUPPLIER-SANGAT-PANJANG-2026-12-0001"}, tpl.normalize_profile(None))
    lq = next(e for e in lay["elements"] if e.get("role") == "lot_qty")
    assert lq["text"].endswith("52,5 yard") and lq["cut"]


def test_PRN_label_qr_58x40_menyusut_dan_ekor_tetap():
    """58 × 40: kolom teks x 200..448 = 248 dot. Dulu nomor roll @34 (≈21 dot/huruf → 11 huruf) & nama (18 huruf @22)
    meluber melewati tepi label → ujung hilang."""
    from services import rfid_print_service as rps
    r = {"roll_no": "RL-2612-000123", "length_remaining": 52.5, "unit": "yard", "grade": "A", "lot": "LOT-2612-0042"}
    lines = {ln["role"]: ln for ln in rps.qr_label_lines(r, NAMA[1])}
    for ln in lines.values():
        assert len(ln["text"]) * ln["w"] * 0.62 <= 248 + 1, ln
    assert lines["roll_no"]["text"] == "RL-2612-000123" and lines["roll_no"]["h"] < 34      # utuh, huruf diperkecil
    assert lines["name"]["text"].endswith("KHAKI A") and ".." in lines["name"]["text"]
    assert lines["qty"]["text"] == "52,5 yard Grade A"
    z = rps.generate_qr_zpl(r, NAMA[1])
    assert "^PW464" in z and "^FDQA,RL-2612-000123^FS" in z and "52,5 yard Grade A" in z and "^RFW" not in z


# ═══ K5 orientasi · P9 "anggap chip tertulis" ═══════════════════════════════════════════════════════════════════════
def test_PRN_K5_orientasi_dan_P9_anggap_tertulis_butuh_mode_P_E():
    from services import rfid_label_template as tpl
    from services import rfid_printer_protocol as prn
    snap = tpl.sample_snapshot()
    assert "^PO" not in tpl.render_zpl(snap, tpl.normalize_profile(None))            # bawaan: setelan printer
    assert "^POI" in tpl.render_zpl(snap, tpl.normalize_profile({"orientation": "i"}))
    with pytest.raises(ValueError):
        tpl.normalize_profile({"orientation": "R"})
    with pytest.raises(ValueError, match="mode galat RFID P"):
        tpl.normalize_profile({"confirm_without_readback": True, "encode_report": "none"})   # bawaan N
    for mode in ("P", "E"):
        assert tpl.normalize_profile({"confirm_without_readback": True, "rfid_error_mode": mode})["confirm_without_readback"]
    # profil lama tersimpan dengan kombinasi berbahaya: opsi dimatikan, sisa profil (300 dpi) TETAP — bukan bawaan 203
    p = prn.device_profile({"printer_profile": {"dpi": 300, "confirm_without_readback": True, "rfid_error_mode": "N"}})
    assert (p["dpi"], p["confirm_without_readback"]) == (300, False)


async def test_PRN_P9_profil_ditolak_lewat_layar(db, klien, kepala_admin):
    wh = await gudang(db)
    dev = await printer(db, wh)
    url = f"/api/rfid/printers/{dev['id']}/profile"
    r = await klien.put(url, headers=kepala_admin, json={"profile": {"confirm_without_readback": True}})
    assert r.status_code == 400 and "mode galat" in r.text
    r = await klien.put(url, headers=kepala_admin, json={"profile": {"confirm_without_readback": True,
                                                                     "rfid_error_mode": "E", "orientation": "I"}})
    assert r.status_code == 200 and r.json()["profile"]["orientation"] == "I"


# ═══ P6 — ZPL yang keluar ke layar/unduhan tanpa blok chip ═══════════════════════════════════════════════════════════
async def test_PRN_P6_unduh_dan_contoh_tanpa_blok_chip(db, klien, kepala_admin):
    wh = await gudang(db)
    job = await job_rfid(db, wh, KSC, 2)
    it = await item(db, job["id"])
    assert f"^RFW,H^FD{it['epc']}^FS" in it["zpl"]                       # yang dikirim connector tetap menulis chip
    r = await klien.get(f"/api/rfid/print-jobs/{job['id']}/zpl", headers=kepala_admin)
    assert r.status_code == 200, r.text
    z = r.text
    for cmd in ("^RS", "^RFW", "^RFR", "^HV", "^RVE"):
        assert cmd not in z, cmd
    assert z.count("^XA") == 2 and z.count("^FXTANPA CHIP") == 2 and it["roll_no"] in z
    assert r.headers["x-kn-zpl-chip"] == "removed" and "tanpa-chip" in r.headers["content-disposition"]
    pv = await klien.post("/api/rfid/printers/label-preview", headers=kepala_admin, json={})
    assert pv.status_code == 200 and pv.json()["layout"]["rfid"] is True
    assert "^RFW" not in pv.json()["zpl"] and "E20000000000000012345678" not in pv.json()["zpl"]
    assert "tanpa blok chip" in pv.json()["zpl_note"]
    pj = await klien.post("/api/rfid/printers/label-preview", headers=kepala_admin,
                          json={"job_id": job["id"], "item_id": it["item_id"]})
    assert pj.status_code == 200 and "^RFW" not in pj.json()["zpl"] and it["roll_no"] in pj.json()["zpl"]


# ═══ B1 — kemampuan bawaan ["rfid"], migrasi, pilihan di profil ═════════════════════════════════════════════════════
async def test_PRN_B1_printer_baru_hanya_rfid_dan_tidak_klaim_qr(db, klien, kepala_admin):
    from services import rfid_print_service as rps
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    r = await klien.post("/api/rfid/devices", headers=kepala_admin,
                         json={"name": "CP30EN baru", "type": "printer", "warehouse_id": wh})
    assert r.status_code == 200 and r.json()["capabilities"] == ["rfid"], r.text
    assert prn._caps({}) == ["rfid"]
    qr = await rps.create_qr_label_job([(await roll(db, wh, KSC))["id"]], [KSC], "Uji PRN")
    tag = await job_rfid(db, wh, KSC, 1)
    dev = await printer(db, wh)                                          # perangkat lama tanpa field capabilities
    out = await _klaim(db, dev, "inst-a")
    assert [j["id"] for j in out["jobs"]] == [tag["id"]]                 # QR 58 × 40 (lebih tua) TIDAK diklaim
    assert (await db.rfid_print_jobs.find_one({"id": qr["id"]})).get("lease") is None


async def test_PRN_B1_migrasi_kemampuan_sekali_dan_nilai_eksplisit_tetap(db):
    from services import rfid_printer_protocol as prn
    await db.migrations.delete_many({"id": prn.CAPS_MIGRATION})
    wh = await gudang(db)
    lama = await printer(db, wh)
    dua = await printer(db, wh, capabilities=["rfid", "qr"])
    gate = {"id": uid("rdev"), "type": "gate", "warehouse_id": wh}
    await db.rfid_devices.insert_one(dict(gate))
    res = await prn.migrate_printer_capabilities()
    assert lama["id"] in res["devices"] and dua["id"] not in res["devices"]
    assert (await _dev(db, lama))["capabilities"] == ["rfid"]
    assert (await _dev(db, dua))["capabilities"] == ["rfid", "qr"]
    assert "capabilities" not in (await db.rfid_devices.find_one({"id": gate["id"]}, {"_id": 0}))
    assert (await prn.migrate_printer_capabilities()) == {"skipped": True}
    assert await db.migrations.count_documents({"id": prn.CAPS_MIGRATION}) == 1


async def test_PRN_B1_profil_menyimpan_kemampuan_dan_audit(db, klien, kepala_admin):
    wh = await gudang(db)
    dev = await printer(db, wh)
    url = f"/api/rfid/printers/{dev['id']}/profile"
    g = await klien.get(url, headers=kepala_admin)
    assert g.json()["capabilities"] == ["rfid"]
    assert (await klien.put(url, headers=kepala_admin, json={"profile": {}, "capabilities": []})).status_code == 400
    r = await klien.put(url, headers=kepala_admin, json={"profile": {}, "capabilities": ["rfid", "qr", "x"]})
    assert r.status_code == 200 and r.json()["capabilities"] == ["rfid", "qr"]
    a = await db.audit_logs.find_one({"action": "rfid_printer_profile_updated", "entity_id": dev["id"]}, {"_id": 0})
    assert a and a["after"]["capabilities"] == ["rfid", "qr"] and a["before"]["capabilities"] == ["rfid"]


# ═══ K-A — pembatalan item/job pending ══════════════════════════════════════════════════════════════════════════════
async def test_PRN_KA_batal_label_menunggu_lewat_layar(db, klien, kepala_admin, akun, sesi, peran_tanpa_acuan):
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    dev = await printer(db, wh)
    job = await job_rfid(db, wh, KSC, 3)
    jd = (await _klaim(db, dev, "inst-a"))["jobs"][0]
    att, rev0 = jd["lease"]["attempt_id"], jd["revision"]
    items = (await db.rfid_print_jobs.find_one({"id": job["id"]}))["items"]
    s = await prn.start_items(await _dev(db, dev), job["id"], att, [items[0]["item_id"]], rev0, "inst-a")
    assert [a["item_id"] for a in s["accepted"]] == [items[0]["item_id"]]
    url = f"/api/rfid/print-jobs/{job['id']}/cancel"
    staf = await sesi(await akun(await peran_tanpa_acuan({"wms": ["view", "scan", "print"]})))
    assert (await klien.post(url, headers=staf, json={"reason": "salah pilih roll"})).status_code == 403
    assert (await klien.post(url, headers=kepala_admin, json={"reason": "x"})).status_code == 422
    r = await klien.post(url, headers=kepala_admin, json={"reason": "salah pilih roll uji"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert sorted(body["cancelled"]) == sorted(i["item_id"] for i in items[1:])        # yang sudah mulai: tidak
    assert sorted(body["retired_epcs"]) == sorted(i["epc"] for i in items[1:])
    j = await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0})
    assert [i["status"] for i in j["items"]] == ["started", "cancelled", "cancelled"]
    assert j["revision"] == rev0 + 1 and j["items"][1]["resolution"]["action"] == "cancel"
    assert j["items"][1]["resolution"]["note"] == "salah pilih roll uji" and j["items"][1]["resolution"]["by"]
    assert j["status"] == "printing" and j["counts"]["cancelled"] == 2
    for it in items[1:]:
        t = await _tag(db, it["tag_id"])
        assert (t["status"], t["retire_reason"]) == ("retired", "print_cancelled")
        assert (await db.inventory_rolls.find_one({"id": it["roll_id"]}))["rfid_tag_id"] is None
        ev = {e["event"] async for e in db.rfid_tag_events.find({"tag_id": it["tag_id"]})}
        assert {"encoded", "retired", "print_cancelled"} <= ev
    assert await db.audit_logs.find_one({"action": "rfid_print_items_cancelled", "entity_id": job["id"]})
    st = await prn.attempt_state(await _dev(db, dev), job["id"], att)                  # K-A: status per item + revisi
    assert [i["status"] for i in st["items"]] == ["started", "cancelled", "cancelled"] and st["revision"] == rev0 + 1
    s2 = await prn.start_items(await _dev(db, dev), job["id"], att, [items[1]["item_id"]], None, "inst-a")
    assert s2["rejected"][0]["code"] == "ITEM_NOT_PENDING" and not s2["accepted"]
    v = (await _klaim(db, dev, "inst-a"))["jobs"][0]
    assert [i["printable"] for i in v["items"]] == [False, False, False]
    again = await klien.post(url, headers=kepala_admin, json={"reason": "batal lagi saja"})
    assert again.status_code == 409


async def test_PRN_KA_semua_batal_job_cancelled_dan_tag_lama_tetap(db):
    from services import rfid_print_service as rps
    wh = await gudang(db)
    r_lama = await roll(db, wh, KSC)
    tid = uid("rtag")                                                    # roll sudah punya tag aktif → dipakai ulang
    await db.rfid_tags.insert_one({"id": tid, "epc": "E2" + uid("x")[-10:].upper().replace("_", "0").rjust(22, "A"),
                                   "status": "active", "roll_id": r_lama["id"], "owner_entity_id": KSC})
    await db.inventory_rolls.update_one({"id": r_lama["id"]}, {"$set": {"rfid_tag_id": tid, "tracking_mode": "rfid"}})
    job = await job_rfid(db, wh, KSC, rolls=[r_lama, await roll(db, wh, KSC)])
    items = (await db.rfid_print_jobs.find_one({"id": job["id"]}))["items"]
    assert [i["tag_born"] for i in items] == [False, True]
    res = await rps.cancel_items(job["id"], actor="Uji", note="job uji lama dibersihkan", scope_ids=[KSC])
    assert res["job_status"] == "cancelled" and len(res["cancelled"]) == 2 and res["retired_epcs"] == [items[1]["epc"]]
    assert (await _tag(db, tid))["status"] == "active"                    # chip lama mungkin sudah tertempel
    ev = await db.rfid_tag_events.find_one({"tag_id": tid, "event": "print_cancelled"}, {"_id": 0})
    assert ev and ev["tag_kept"] is True and ev["epc_retired"] is False
    j = await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0})
    assert j["status"] == "cancelled" and "lease" not in j and j["review_open"] == 0
    dev = await printer(db, wh)
    assert job["id"] not in [x["id"] for x in (await _klaim(db, dev))["jobs"]]


# ═══ K-B — keputusan atas item bukan pending tidak menaikkan revisi ═════════════════════════════════════════════════
async def test_PRN_KB_putusan_item_tidak_pasti_tanpa_version_conflict(db):
    from services import rfid_print_service as rps
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    dev = await printer(db, wh)
    job = await job_rfid(db, wh, KSC, 2)
    jd = (await _klaim(db, dev))["jobs"][0]
    att, rev = jd["lease"]["attempt_id"], jd["revision"]
    i0, i1 = jd["items"]
    d = await _dev(db, dev)
    await prn.start_items(d, job["id"], att, [i0["item_id"]], rev)
    await prn.report_results(d, job["id"], att, [{"result_event_id": uid("res"), "item_id": i0["item_id"],
                                                  "print_status": "unknown", "encode_status": "unknown",
                                                  "evidence": {"source": "uji"}}])
    await rps.resolve_item(job["id"], i0["item_id"], [KSC], "Admin Uji", "confirm_failed", "label VOID dimusnahkan")
    assert (await db.rfid_print_jobs.find_one({"id": job["id"]}))["revision"] == rev
    s = await prn.start_items(d, job["id"], att, [i1["item_id"]], rev)   # dulu: 409 VERSION_CONFLICT → klaim panas
    assert [a["item_id"] for a in s["accepted"]] == [i1["item_id"]]


# ═══ K10 — render ulang per item ════════════════════════════════════════════════════════════════════════════════════
async def test_PRN_K10_render_per_item_tidak_menimpa_item_lain(db):
    wh = await gudang(db)
    dev = await printer(db, wh, printer_profile={"dpi": 300})
    job = await job_rfid(db, wh, KSC, 2)
    keputusan = {"action": "confirm_failed", "by": "Operator lain", "note": "diputus bersamaan"}
    await db.rfid_print_jobs.update_one({"id": job["id"]}, {"$set": {"items.1.status": "failed",
                                                                     "items.1.resolution": keputusan}})
    jd = (await _klaim(db, dev))["jobs"][0]
    j = await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0})
    assert "^PW827" in j["items"][0]["zpl"] and "^PW559" in j["items"][1]["zpl"]    # hanya item pending dirender
    assert j["items"][1]["resolution"] == keputusan and j["items"][1]["status"] == "failed"
    assert j["revision"] == 2 and jd["revision"] == 2 and jd["items"][0]["zpl"] == j["items"][0]["zpl"]


# ═══ K-C — 404 JOB_NOT_FOUND untuk job/attempt di luar gudang printer ═══════════════════════════════════════════════
async def test_PRN_KC_job_gudang_lain_dan_attempt_asing_404(db):
    from services import rfid_printer_protocol as prn
    wh, wh2 = await gudang(db), await gudang(db)
    dev, lain = await printer(db, wh), await printer(db, wh2)
    job = await job_rfid(db, wh, KSC, 1)
    att = (await _klaim(db, dev))["jobs"][0]["lease"]["attempt_id"]
    it = await item(db, job["id"])
    dl = await _dev(db, lain)
    calls = [prn.attempt_state(dl, job["id"], att), prn.renew_lease(dl, job["id"], att),
             prn.start_items(dl, job["id"], att, [it["item_id"]]),
             prn.report_results(dl, job["id"], att, [{"result_event_id": "r1", "item_id": it["item_id"],
                                                      "print_status": "confirmed", "encode_status": "confirmed"}]),
             prn.attempt_state(await _dev(db, dev), job["id"], "patt_tidak_pernah_ada"),
             prn.start_items(await _dev(db, dev), "rpj_tidak_ada", att, [it["item_id"]])]
    for c in calls:
        with pytest.raises(HTTPException) as e:
            await c
        assert e.value.status_code == 404 and e.value.detail["code"] == "JOB_NOT_FOUND", e.value.detail
        assert e.value.detail["retryable"] is False
    with pytest.raises(HTTPException) as e:                              # kontrak lama (ACK job) tidak berubah
        await prn.legacy_ack(dl, job["id"], att)
    assert e.value.status_code == 403


# ═══ K-D — satu instance connector per printer ══════════════════════════════════════════════════════════════════════
async def test_PRN_KD_instance_kedua_tidak_diberi_job_dan_konflik_hilang(db):
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    dev = await printer(db, wh)
    j1, j2 = await job_rfid(db, wh, KSC, 1), await job_rfid(db, wh, KSC, 1)
    a = await _klaim(db, dev, "inst-A")
    assert [j["id"] for j in a["jobs"]] == [j1["id"], j2["id"]] and not a["instance_blocked"]
    b = await _klaim(db, dev, "inst-B")
    assert b["jobs"] == [] and b["instance_blocked"] is True
    blk = next(c for c in b["conflicts"] if c["code"] == "INSTANCE_BLOCKED")
    assert blk["instance_id"] == "inst-A" and "Instance lain" in blk["message"]
    assert (await _dev(db, dev))["connector_conflict"]["instance_id"] == "inst-B"
    assert [j["redelivered"] for j in (await _klaim(db, dev, "inst-A"))["jobs"]] == [True, True]   # redelivery A tetap
    # A selesai (tanpa lease) tetapi masih hidup (< 120 dtk) → B tetap ditolak; telemetri B = konflik
    await db.rfid_print_jobs.update_many({"id": {"$in": [j1["id"], j2["id"]]}}, {"$unset": {"lease": ""}})
    j3 = await job_rfid(db, wh, KSC, 1)
    assert (await _klaim(db, dev, "inst-B"))["instance_blocked"] is True
    t = await prn.telemetry(await _dev(db, dev), {"instance_id": "inst-B", "connector": {}, "printer": {"state": "ready"}})
    assert t["conflict"] and t["instance_blocked"]
    # A berhenti (terakhir terlihat > 120 dtk) → B mengambil alih
    await db.rfid_devices.update_one({"id": dev["id"]}, {"$set": {"connector_owner.seen_at": _jam(300)}})
    b2 = await _klaim(db, dev, "inst-B")
    assert not b2["instance_blocked"] and j3["id"] in [j["id"] for j in b2["jobs"]]
    assert (await _dev(db, dev))["connector_owner"]["instance_id"] == "inst-B"
    # tanda konflik hilang sendiri sesudah 10 menit tanpa konflik baru (hanya satu instance terlihat)
    await db.rfid_devices.update_one({"id": dev["id"]}, {"$set": {"connector_conflict.at": _jam(601)}})
    t2 = await prn.telemetry(await _dev(db, dev), {"instance_id": "inst-B", "connector": {}, "printer": {"state": "ready"}})
    assert not t2["conflict"] and "connector_conflict" not in (await _dev(db, dev))


# ═══ P7 — bukti chip hanya dari perangkat ═══════════════════════════════════════════════════════════════════════════
async def test_PRN_P7_epc_ketik_atau_simulasi_bukan_bukti(db):
    from services import rfid_print_service as rps
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    dev = await printer(db, wh)
    job = await job_rfid(db, wh, KSC, 1)
    jd = (await _klaim(db, dev))["jobs"][0]
    it, att, d = jd["items"][0], jd["lease"]["attempt_id"], await _dev(db, dev)
    await prn.start_items(d, job["id"], att, [it["item_id"]])
    await prn.report_results(d, job["id"], att, [{"result_event_id": uid("r"), "item_id": it["item_id"],
                                                  "print_status": "confirmed", "encode_status": "unknown"}])
    sid = uid("rvs")
    await db.rfid_verify_sessions.insert_one({"id": sid, "kind": "print_verify", "status": "open",
                                              "scanned_epcs": [it["epc"]], "manual_epcs": [it["epc"]],
                                              "scan_sources": ["manual"], "updated_at": _jam(0)})
    await db.rfid_reads.insert_one({"id": uid("rr"), "epc": it["epc"], "timestamp": _jam(0), "simulated": True})

    async def sukses():
        return await rps.resolve_item(job["id"], it["item_id"], [KSC], "Admin Uji", "confirm_success",
                                      "C5 membaca EPC", "c72_scan")
    with pytest.raises(HTTPException) as e:
        await sukses()
    assert e.value.status_code == 400 and "tidak dihitung sebagai bukti chip" in e.value.detail
    fu = {r["item_id"]: r for r in await rps.follow_up_items([KSC], wh)}
    assert fu[it["item_id"]]["device_read"] is None
    await db.rfid_verify_sessions.update_one({"id": sid}, {"$addToSet": {"proof_epcs": it["epc"],
                                                                         "scan_sources": "device"}})
    fu = {r["item_id"]: r for r in await rps.follow_up_items([KSC], wh)}
    assert fu[it["item_id"]]["device_read"]["ref"] == sid
    out = await sukses()
    assert out["status"] == "confirmed" and (await _tag(db, it["tag_id"]))["status"] == "active"


# ═══ B3 / K9 / K-E — C5 "Verifikasi cetak" memuat job bermasalah; label tindak lanjut = "periksa" ═══════════════════
async def test_PRN_KE_daftar_c5_dan_sesi_periksa(db):
    from services import handheld_tasks as ht
    from services import rfid_print_service as rps
    from services import rfid_printer_protocol as prn
    from services.handheld_core import HandheldCtx
    wh = await gudang(db)
    dev = await printer(db, wh)
    d = await _dev(db, dev)

    async def cetak(n, hasil):   # hasil per label: (print, encode) atau None = biarkan started
        job = await job_rfid(db, wh, KSC, n)
        jd = next(j for j in (await _klaim(db, dev))["jobs"] if j["id"] == job["id"])
        att = jd["lease"]["attempt_id"]
        await prn.start_items(d, job["id"], att, [i["item_id"] for i in jd["items"]])
        rows = [{"result_event_id": uid("r"), "item_id": i["item_id"], "print_status": h[0], "encode_status": h[1]}
                for i, h in zip(jd["items"], hasil) if h]
        if rows:
            await prn.report_results(d, job["id"], att, rows)
        return job, jd["items"]
    ok, gagal, ragu = ("confirmed", "confirmed"), ("confirmed", "failed"), ("unknown", "unknown")
    partial, pt_items = await cetak(2, [ok, gagal])
    review, rv_items = await cetak(2, [ragu, ragu])
    campur, _ = await cetak(2, [ok, ragu])
    macet, mc_items = await cetak(1, [None])
    await db.rfid_print_jobs.update_one({"id": macet["id"]}, {"$set": {"lease.expires_at": LEWAT}})
    jalan, _ = await cetak(1, [None])                                   # lease masih hidup → bukan tugas
    teks = await rps.create_text_reprint_job(pt_items[0]["roll_id"], [KSC], "Uji", "text_damaged", "teks pudar kena air")
    await db.rfid_print_jobs.update_one({"id": teks["id"]}, {"$set": {"status": "printed", "items.0.status": "confirmed"}})
    status = {j["id"]: (await db.rfid_print_jobs.find_one({"id": j["id"]}))["status"]
              for j in (partial, review, campur, macet, jalan)}
    assert status == {partial["id"]: "partial", review["id"]: "needs_review", campur["id"]: "needs_review",
                      macet["id"]: "printing", jalan["id"]: "printing"}
    ctx = HandheldCtx(device={"id": dev["id"]}, user={"id": "u_prn", "name": "Operator Uji"}, entity_ids=[KSC],
                      warehouses=[{"id": wh, "name": "Gudang PRN"}], user_warehouse_ids=None)
    tugas = {t["doc_id"]: t for t in await ht._list_print(ctx, "print_verify", 50)}
    assert set(tugas) == {partial["id"], review["id"], campur["id"], macet["id"]}   # K9: cetak ulang teks tidak; lease hidup tidak
    assert tugas[review["id"]]["check_count"] == 2 and "perlu diperiksa" in tugas[review["id"]]["subtitle"]
    assert tugas[review["id"]]["status_label"] == "Perlu diperiksa"
    # sesi periksa saja (semua label tidak pasti): baris "periksa", selesai = bacaan PERANGKAT saja
    snap = await ht.expected(ctx, "print_verify", review["id"], start=True)
    assert len(snap["rows"]) == 2 and all(r["check"] and r["product_name"].startswith("Periksa") for r in snap["rows"])
    sid = snap["session_id"]
    await rps.scan_session(sid, [rv_items[1]["epc"]], [KSC], ["print_verify"], "manual", "Admin")     # ketik ≠ bukti
    await rps.scan_session(sid, [rv_items[0]["epc"]], [KSC], ["print_verify"], "device", "Operator", dev["id"])
    rows = {r["epc"]: r["state"] for r in (await ht.expected(ctx, "print_verify", review["id"]))["rows"]}
    assert rows == {rv_items[0]["epc"]: "done", rv_items[1]["epc"]: "pending"}
    prog = await rps._verify_progress(sid)
    assert (prog["expected_count"], prog["check_count"], prog["check_read"], prog["missing"], prog["extra"]) == (
        0, 2, [rv_items[0]["epc"]], [], [])
    done = await rps.complete_verify(sid, [KSC])
    assert done["result"] == "checked"
    j = await db.rfid_print_jobs.find_one({"id": review["id"]}, {"_id": 0})
    assert j["status"] == "needs_review" and not j.get("last_verify") and not j.get("verify_covered_items")
    assert j["items"][0]["check_read"]["session_id"] == sid and "check_read" not in j["items"][1]
    assert j["items"][0]["status"] == "unknown"                         # bukti untuk operator, BUKAN sukses otomatis
    out = await rps.resolve_item(review["id"], rv_items[0]["item_id"], [KSC], "Admin", "confirm_success",
                                 "C5 membaca EPC di sesi periksa", "c72_scan")
    assert out["status"] == "confirmed"
    with pytest.raises(HTTPException):                                  # label kedua hanya diketik → tidak ada bukti
        await rps.resolve_item(review["id"], rv_items[1]["item_id"], [KSC], "Admin", "confirm_success",
                               "dicoba tanpa bacaan perangkat", "c72_scan")
    # job "printer berhenti" (started, lease habis) bisa diperiksa dari web juga
    s2 = await rps.start_verify(macet["id"], [KSC], "Admin")
    assert [e.get("check_reason") for e in s2["expected"]] == ["stale_started"]
    # sesi campuran: label terkonfirmasi menentukan hasil; label periksa yang belum terbaca tidak membuat "bermasalah"
    s3 = await rps.start_verify(campur["id"], [KSC], "Admin")
    main = [e["epc"] for e in s3["expected"] if not e.get("check")]
    assert len(main) == 1 and s3["check_count"] == 1
    await rps.scan_session(s3["id"], main, [KSC], ["print_verify"], "manual", "Admin")
    assert (await rps.complete_verify(s3["id"], [KSC]))["result"] == "clean"
    assert (await db.rfid_print_jobs.find_one({"id": campur["id"]}))["status"] == "needs_review"   # label ragu tetap


# ═══ P8 — roll keluar dari stok fisik: tag hidup pensiun, item cetak antre batal ════════════════════════════════════
async def test_PRN_P8_jadi_karung_memensiunkan_pending_print_dan_membatalkan_label(db):
    from pembantu_bsk import HARI, produk, roll as roll_bsk
    from services import bs_regrade
    jenis = await produk(db, "BS Kiloan PRN", base_unit="kg", grade="BS", bs_kiloan=True)
    a = await roll_bsk(db, KSC, "A", 60, 10_000.0)
    job = await job_rfid(db, a["warehouse_id"], KSC, rolls=[a])
    it = await item(db, job["id"])
    assert (await _tag(db, it["tag_id"]))["status"] == "pending_print"
    await bs_regrade.turunkan_ke_bs(roll_ids=[a["id"]], hasil="karung", alasan="Belang parah di tengah roll",
                                    actor=AKTOR_UJI, kunci=uid("k"), karung=[{"berat_kg": 20, "product_id": jenis}],
                                    hari_ini=HARI)
    t = await _tag(db, it["tag_id"])
    assert (t["status"], t["retire_reason"]) == ("retired", "bs_jadi_kiloan")
    assert (await db.inventory_rolls.find_one({"id": a["id"]}))["rfid_tag_id"] is None
    j = await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0})
    assert j["items"][0]["status"] == "cancelled" and j["items"][0]["resolution"]["reason"] == "roll_retired"
    assert j["status"] == "cancelled"
    assert await db.rfid_tag_events.find_one({"tag_id": it["tag_id"], "event": "retired"})


async def test_PRN_P8_penghapusan_bs_memensiunkan_tag_hidup(db):
    from pembantu_bsk import HARI, roll as roll_bsk
    from services import bs_penghapusan
    x = await roll_bsk(db, KSC, "BS", 10, 10_000.0)
    job = await job_rfid(db, x["warehouse_id"], KSC, rolls=[x])
    it = await item(db, job["id"])
    doc = await bs_penghapusan.ajukan(entity_id=KSC, roll_ids=[x["id"]], alasan="Karung BS lapuk tidak laku dijual",
                                      actor=AKTOR_UJI, kunci=uid("k"), hari_ini=HARI)
    hasil = await bs_penghapusan.putuskan(doc["id"], setuju=True, alasan="", actor=AKTOR_UJI, hari_ini=HARI)
    assert hasil["status"] == "selesai"
    t = await _tag(db, it["tag_id"])
    assert (t["status"], t["retire_reason"]) == ("retired", "bs_dihapus")
    assert (await item(db, job["id"]))["status"] == "cancelled"
    assert (await db.inventory_rolls.find_one({"id": x["id"]}))["rfid_tag_id"] is None


async def test_PRN_P8_start_menolak_roll_bukan_stok_dan_tag_pensiun_tidak_hidup_lagi(db):
    from services import rfid_print_service as rps
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    dev = await printer(db, wh)
    job = await job_rfid(db, wh, KSC, 2)
    jd = (await _klaim(db, dev))["jobs"][0]
    att, rev, (i0, i1) = jd["lease"]["attempt_id"], jd["revision"], jd["items"]
    d = await _dev(db, dev)
    await prn.start_items(d, job["id"], att, [i0["item_id"]], rev)          # label 1 sedang dicetak
    await db.inventory_rolls.update_one({"id": i1["roll_id"]}, {"$set": {"status": "consumed", "length_remaining": 0}})
    s = await prn.start_items(d, job["id"], att, [i1["item_id"]], rev)
    assert s["rejected"][0]["code"] == "ROLL_NOT_PHYSICAL" and not s["accepted"]
    j = await db.rfid_print_jobs.find_one({"id": job["id"]}, {"_id": 0})
    assert j["items"][1]["status"] == "cancelled" and j["items"][1]["resolution"]["reason"] == "roll_not_physical"
    assert j["revision"] == rev                                          # printer tahu dari jawaban start
    assert (await _tag(db, i1["tag_id"]))["status"] == "retired"
    # roll label 1 jadi karung SELAGI dicetak: tag pensiun; hasil "terkonfirmasi" tidak menghidupkannya lagi
    await rps.retire_roll_identity(i0["roll_id"], "bs_jadi_kiloan", "Uji", note="roll jadi karung saat dicetak")
    await prn.report_results(d, job["id"], att, [{"result_event_id": uid("r"), "item_id": i0["item_id"],
                                                  "print_status": "confirmed", "encode_status": "confirmed"}])
    assert (await _tag(db, i0["tag_id"]))["status"] == "retired"
    assert await db.rfid_tag_events.find_one({"tag_id": i0["tag_id"], "event": "printed_after_retire"})
    assert not await db.rfid_tag_events.find_one({"tag_id": i0["tag_id"], "event": "activated"})


# ═══ K7 — cetak ulang divalidasi sebelum keputusan ditulis ══════════════════════════════════════════════════════════
async def test_PRN_K7_cetak_ulang_roll_bukan_stok_ditolak_tanpa_menulis_keputusan(db):
    from services import rfid_print_service as rps
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    dev = await printer(db, wh)
    job = await job_rfid(db, wh, KSC, 1)
    jd = (await _klaim(db, dev))["jobs"][0]
    it, att, d = jd["items"][0], jd["lease"]["attempt_id"], await _dev(db, dev)
    await prn.start_items(d, job["id"], att, [it["item_id"]])
    await prn.report_results(d, job["id"], att, [{"result_event_id": uid("r"), "item_id": it["item_id"],
                                                  "print_status": "confirmed", "encode_status": "failed"}])
    await db.inventory_rolls.update_one({"id": it["roll_id"]}, {"$set": {"status": "consumed", "length_remaining": 0}})
    with pytest.raises(HTTPException) as e:
        await rps.resolve_item(job["id"], it["item_id"], [KSC], "Admin", "reprint", "label VOID, cetak ulang")
    assert e.value.status_code == 400 and "tidak lagi stok fisik" in e.value.detail
    x = await item(db, job["id"])
    assert x["status"] == "failed" and not x.get("resolution")            # keputusan belum ditulis
    assert (await _tag(db, it["tag_id"]))["status"] == "pending_print"     # tag belum dipensiunkan
    ok = await rps.resolve_item(job["id"], it["item_id"], [KSC], "Admin", "close", "roll sudah habis terpakai")
    assert ok["status"] == "failed" and (await _tag(db, it["tag_id"]))["status"] == "retired"


# ═══ K11 — ACK tingkat job dari printer kontrak kn-printer-1 bukan bukti chip ═══════════════════════════════════════
async def test_PRN_K11_ack_lama_printer_kontrak_baru_tanpa_bukti_chip(db):
    from services import rfid_printer_protocol as prn
    wh = await gudang(db)
    baru, lama = await printer(db, wh), await printer(db, wh)
    await prn.agent_config(await _dev(db, baru))                         # connector kn-printer-1 memuat config
    assert (await _dev(db, baru))["printer_contract"] == prn.CONTRACT
    for dev, harap_enc, harap_tag in ((baru, "unverified", "pending_print"), (lama, "confirmed", "active")):
        await db.rfid_print_jobs.update_many({"warehouse_id": wh, "status": "queued"}, {"$set": {"status": "failed"},
                                                                                      "$unset": {"lease": ""}})
        job = await job_rfid(db, wh, KSC, 1)
        att = (await _klaim(db, dev, contract=False))["jobs"][0]["lease"]["attempt_id"]   # GET /pending lama
        assert (await prn.legacy_ack(await _dev(db, dev), job["id"], att))["status"] == "printed"
        it = await item(db, job["id"])
        assert (it["status"], it["encode_status"]) == ("confirmed", harap_enc)
        assert (await _tag(db, it["tag_id"]))["status"] == harap_tag
