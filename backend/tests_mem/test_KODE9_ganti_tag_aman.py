"""KODE perbaikan pasca-deploy (22 Des, tinjauan akhir I-1 + persiapan `--terapkan` i/ii) — GANTI TAG tidak pernah
meninggalkan roll tanpa identitas RFID hidup.

* (b) printer tujuan tidak siap (tidak ada / connector mati / jeda / kertas habis) → ganti tag DITOLAK 409
  `PRINTER_TIDAK_SIAP` SEBELUM tag lama dipensiunkan (semua pintu: `replace_tags`, cetak ulang label ERP & C5, kode
  berubah di Cetak & Verifikasi; pratinjau memberi tahu lebih dulu).
* (a) label pengganti yang BELUM dimulai printer dibatalkan operator / diputus gagal di Tinjau → tag lama dipulihkan
  (CAS: hanya bila roll tidak memegang tag hidup lain).
* (c) galat bukan-HTTP di tengah pensiun tag roll ke-k → roll ke-k ikut dipulihkan.
* (i) roll berlabel QR saja (tanpa tag RFID) yang kodenya berubah tampil di Cetak & Verifikasi (jalur label QR);
  (ii) daftar "kode berubah" disaring SEBELUM batas.

    python -m pytest -q -p no:cacheprovider -n0 backend/tests_mem/test_KODE9_ganti_tag_aman.py
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from core_utils import now_iso
from pembantu_prn import gudang, larik_tapis, printer, printer_siap, roll, uid

KSC = "ent_ksc"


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


async def _tag_aktif(db, r, **extra):
    from services import rfid_service
    tid, epc = uid("rtag"), rfid_service.generate_epc()
    await db.rfid_tags.insert_one({"id": tid, "epc": epc, "status": "active", "roll_id": r["id"], "owner_entity_id":
                                   r["owner_entity_id"], "warehouse_id": r["warehouse_id"], "epc_source": "system",
                                   "activated_at": now_iso(), "encoded_at": now_iso(), "label_pending": False, **extra})
    await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"rfid_tag_id": tid, "rfid_epc": epc,
                                                                  "tracking_mode": "rfid"}})
    return {"id": tid, "epc": epc}


async def _tag(db, tid):
    return await db.rfid_tags.find_one({"id": tid}, {"_id": 0})


async def _r(db, rid):
    return await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})


async def _hidup(db, rid):
    from services import rfid_service
    return sorted([t["id"] async for t in db.rfid_tags.find(
        {"roll_id": rid, "status": {"$in": list(rfid_service.LIVE_TAG_STATUSES)}}, {"_id": 0, "id": 1})])


def _lama(menit: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=menit)).isoformat()


# ═══ (b) printer tidak siap → ganti tag ditolak SEBELUM tag lama dipensiunkan ═══════════════════════════════════════════
async def test_printer_tidak_siap_ganti_tag_ditolak_tag_lama_tetap_hidup(db):
    from services import rfid_print_service as rps
    keadaan = {
        "tanpa_printer": lambda wh: None,
        "connector_mati": lambda wh: printer(db, wh, capabilities=["rfid"], last_heartbeat=_lama(30),
                                             printer_health={"at": _lama(30), "state": "ready"}),
        "kertas_habis": lambda wh: printer_siap(db, wh, state="paper_out"),
        "jeda": lambda wh: printer_siap(db, wh, state="paused"),
    }
    for nama, pasang in keadaan.items():
        wh = await gudang(db)
        dev = pasang(wh)
        if dev is not None:
            await dev
        r = await roll(db, wh, KSC)
        t = await _tag_aktif(db, r)
        n_job, n_tag = await db.rfid_print_jobs.count_documents({}), await db.rfid_tags.count_documents({})
        with pytest.raises(HTTPException) as e:
            await rps.replace_tags([r["id"]], [KSC], "Uji K9", "damaged", "label sobek kena forklift")
        d = e.value.detail
        assert e.value.status_code == 409 and d["code"] == "PRINTER_TIDAK_SIAP", (nama, d)
        assert "Tag lama TIDAK diganti" in d["message"] and "belum siap" in d["message"], (nama, d)
        assert d["retryable"] is False and d["details"]["printer_state"] != "ready"
        assert (await _tag(db, t["id"]))["status"] == "active", nama                 # tag lama tetap hidup
        cur = await _r(db, r["id"])
        assert (cur["rfid_tag_id"], cur["rfid_epc"], cur["tracking_mode"]) == (t["id"], t["epc"], "rfid"), nama
        assert await db.rfid_print_jobs.count_documents({}) == n_job, nama           # tanpa job
        assert await db.rfid_tags.count_documents({}) == n_tag, nama                 # tanpa EPC baru
    # printer siap → ganti tag berjalan seperti biasa
    wh = await gudang(db)
    await printer_siap(db, wh)
    r = await roll(db, wh, KSC)
    t = await _tag_aktif(db, r)
    res = await rps.replace_tags([r["id"]], [KSC], "Uji K9", "damaged", "label sobek kena forklift")
    assert res["job"]["item_count"] == 1 and (await _tag(db, t["id"]))["status"] == "retired"
    # roll TANPA tag hidup (tidak ada yang dipensiunkan) tidak butuh printer siap — label baru menunggu printer
    wh2 = await gudang(db)
    bare = await roll(db, wh2, KSC, rfid_tag_id="rtag_k9_mati")
    res = await rps.replace_tags([bare["id"]], [KSC], "Uji K9", "lost", "label hilang di rak")
    assert res["job"]["item_count"] == 1 and res["replaced"][0]["old_tag_id"] is None


async def test_pintu_lain_ganti_tag_juga_menolak_printer_tidak_siap(db, klien, kepala_admin):
    """Cetak ulang label ERP (`/reprint-label`), Ganti tag massal (`/rolls/replace-tag` + pratinjau), dan kode berubah di
    Cetak & Verifikasi (`/print-jobs` + pratinjau) — semuanya menolak sebelum tag lama dipensiunkan."""
    wh = await gudang(db)
    await printer_siap(db, wh, state="paper_out")
    kode_baru = (await db.products.find_one({}, {"_id": 0, "sku": 1}))["sku"]
    tanda = {"label_cetak_ulang": {"sebab": "kode_produk_diganti", "kode_lama": "OLD-K9-001", "kode_baru": kode_baru,
                                   "batch": "b_k9", "at": now_iso()}}
    a, b, kode, biasa = (await roll(db, wh, KSC), await roll(db, wh, KSC), await roll(db, wh, KSC, **tanda),
                         await roll(db, wh, KSC))
    ta, tb, tk = await _tag_aktif(db, a), await _tag_aktif(db, b), await _tag_aktif(db, kode)
    r = await klien.post(f"/api/rfid/rolls/{a['id']}/reprint-label", headers=kepala_admin,
                         json={"reason_code": "text_damaged", "note": "teks label pudar kena air"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PRINTER_TIDAK_SIAP", r.text
    assert "Kertas habis" in r.json()["detail"]["message"], r.text
    r = await klien.post("/api/rfid/rolls/replace-tag/preview", headers=kepala_admin, json={"roll_ids": [a["id"], b["id"]]})
    pv = r.json()
    assert pv["can_create"] is False and "Tag lama TIDAK diganti" in pv["blocked"], pv
    r = await klien.post("/api/rfid/rolls/replace-tag", headers=kepala_admin,
                         json={"roll_ids": [a["id"], b["id"]], "reason_code": "damaged", "note": "label rusak satu batch"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PRINTER_TIDAK_SIAP", r.text
    # kode berubah: pratinjau menandai baris itu dilewati (bukan ganti tag); hanya roll itu → 409 tanpa efek
    r = await klien.post("/api/rfid/print-jobs/preview", headers=kepala_admin, json={"roll_ids": [kode["id"], biasa["id"]]})
    pv = r.json()
    assert [(x["action"], x["code"]) for x in pv["rows"]] == [("skip", "printer_tidak_siap"), ("new_epc", "tanpa_tag")], pv
    assert pv["print_roll_ids"] == [biasa["id"]] and "Tag lama TIDAK diganti" in pv["rows"][0]["reason"]
    r = await klien.post("/api/rfid/print-jobs", headers=kepala_admin, json={"roll_ids": [kode["id"]]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PRINTER_TIDAK_SIAP", r.text
    # campuran: roll lain tetap jadi job (menunggu printer), roll kode berubah dilewati beralasan, tag lamanya hidup
    r = await klien.post("/api/rfid/print-jobs", headers=kepala_admin, json={"roll_ids": [kode["id"], biasa["id"]]})
    assert r.status_code == 200, r.text
    job = r.json()
    assert [i["roll_id"] for i in job["items"]] == [biasa["id"]] and "retag_job" not in job, job
    lewat = {s["roll_id"]: s for s in job["skipped"]}
    assert lewat[kode["id"]]["code"] == "printer_tidak_siap", job["skipped"]
    for t in (ta, tb, tk):
        assert (await _tag(db, t["id"]))["status"] == "active"
    assert await db.rfid_print_jobs.count_documents({"source": "retag", "warehouse_id": wh}) == 0


# ═══ (a) label pengganti dibatalkan sebelum dicetak → tag lama dipulihkan ═══════════════════════════════════════════════
async def test_batal_label_pengganti_memulihkan_tag_lama(db, klien, kepala_admin):
    from services import rfid_print_service as rps
    wh = await gudang(db)
    await printer_siap(db, wh)
    r1, r2, r3 = await roll(db, wh, KSC), await roll(db, wh, KSC), await roll(db, wh, KSC)
    t1, t2, t3 = await _tag_aktif(db, r1), await _tag_aktif(db, r2), await _tag_aktif(db, r3, label_pending=True)
    await db.inventory_rolls.update_one({"id": r1["id"]}, {"$set": {"journey.verified_tag_id": t1["id"]}})
    res = await rps.replace_tags([r1["id"], r2["id"], r3["id"]], [KSC], "Uji K9", "damaged", "label rusak satu batch")
    job = await db.rfid_print_jobs.find_one({"id": res["job"]["id"]}, {"_id": 0})
    lama = {x["roll_id"]: x for x in job["replaced_tags"]}
    assert (lama[r1["id"]]["status"], lama[r1["id"]]["verified"]) == ("active", True), lama
    assert lama[r3["id"]]["label_pending"] is True
    it = {i["roll_id"]: i for i in job["items"]}
    # operator membatalkan label roll 1 (belum dimulai printer)
    r = await klien.post(f"/api/rfid/print-jobs/{job['id']}/cancel", headers=kepala_admin,
                         json={"reason": "printer rusak, cetak besok", "item_ids": [it[r1["id"]]["item_id"]]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["retired_epcs"] == [it[r1["id"]]["epc"]] and out["restored_epcs"] == [t1["epc"]], out
    lama1 = await _tag(db, t1["id"])
    assert lama1["status"] == "active" and "retired_at" not in lama1 and "replaced_by_tag_id" not in lama1, lama1
    cur = await _r(db, r1["id"])
    assert (cur["rfid_tag_id"], cur["rfid_epc"], cur["tracking_mode"]) == (t1["id"], t1["epc"], "rfid")
    assert cur["journey"]["verified_tag_id"] == t1["id"]                             # bukti verifikasi ikut kembali
    assert await _hidup(db, r1["id"]) == [t1["id"]]                                   # tepat satu identitas hidup
    assert (await _tag(db, it[r1["id"]]["tag_id"]))["status"] == "retired"           # EPC pengganti tidak dipakai
    ev = await db.rfid_tag_events.find_one({"roll_id": r1["id"], "event": "retire_reverted"}, {"_id": 0})
    assert ev and ev["tag_id"] == t1["id"]
    au = await db.audit_logs.find_one({"action": "rfid_print_items_cancelled", "entity_id": job["id"]}, {"_id": 0})
    assert au["after"]["restored_epcs"] == [t1["epc"]]
    # batal sisa job: roll 2 & 3 juga kembali (status & penanda label belum dicetak tag lama ikut kembali)
    out = await rps.cancel_items(job["id"], actor="Uji K9", note="batal semua label job ini", scope_ids=[KSC])
    assert sorted(out["restored_epcs"]) == sorted([t2["epc"], t3["epc"]])
    assert (await _tag(db, t2["id"]))["status"] == "active" and await _hidup(db, r2["id"]) == [t2["id"]]
    t3_doc = await _tag(db, t3["id"])
    assert (t3_doc["status"], t3_doc["label_pending"]) == ("active", True)
    # roll bisa diganti tagnya lagi sesudahnya (tag lama dipensiunkan lagi saat job baru dibuat)
    res = await rps.replace_tags([r1["id"]], [KSC], "Uji K9", "damaged", "label rusak, ulang besok")
    assert (await _tag(db, t1["id"]))["status"] == "retired" and await _hidup(db, r1["id"]) == [res["job"]["items"][0]["tag_id"]]


async def test_roll_keluar_stok_tidak_memulihkan_tag_lama(db):
    """Pembatalan karena roll tidak lagi stok fisik (jadi karung / dihapus) TIDAK menghidupkan tag lama."""
    from services import rfid_print_service as rps
    wh = await gudang(db)
    await printer_siap(db, wh)
    r = await roll(db, wh, KSC)
    t = await _tag_aktif(db, r)
    await rps.replace_tags([r["id"]], [KSC], "Uji K9", "damaged", "label rusak satu batch")
    out = await rps.retire_roll_identity(r["id"], "roll_bs", "Uji K9", "roll jadi karung BS")
    assert out["cancelled_items"] and (await _tag(db, t["id"]))["status"] == "retired"
    assert await _hidup(db, r["id"]) == []


async def test_tinjau_item_belum_dimulai_gagal_memulihkan_tag_lama(db):
    """Item yang tidak pernah dimulai printer tetapi berstatus gagal (diputus lewat Tinjau: Gagal / Tutup) → tag lama
    dipulihkan. Item yang SUDAH dimulai printer (label mungkin keluar) tidak — perilaku lama."""
    from services import rfid_print_service as rps
    wh = await gudang(db)
    await printer_siap(db, wh)
    r1, r2 = await roll(db, wh, KSC), await roll(db, wh, KSC)
    t1, t2 = await _tag_aktif(db, r1), await _tag_aktif(db, r2)
    res = await rps.replace_tags([r1["id"], r2["id"]], [KSC], "Uji K9", "damaged", "label rusak satu batch")
    jid = res["job"]["id"]
    items = {i["roll_id"]: i for i in res["job"]["items"]}
    await db.rfid_print_jobs.update_one({"id": jid}, {"$set": {"items.0.status": "failed", "items.1.status": "failed",
                                                              "items.1.started_at": now_iso()}})
    out = await rps.resolve_item(jid, items[r1["id"]]["item_id"], [KSC], "Uji K9", "close",
                                 "label tidak pernah keluar printer")
    assert out["restored_epc"] == t1["epc"] and (await _tag(db, t1["id"]))["status"] == "active"
    assert await _hidup(db, r1["id"]) == [t1["id"]]
    out = await rps.resolve_item(jid, items[r2["id"]]["item_id"], [KSC], "Uji K9", "confirm_failed",
                                 "label keluar rusak, dimusnahkan")
    assert "restored_epc" not in out and (await _tag(db, t2["id"]))["status"] == "retired"


async def test_balapan_pemulihan_tidak_pernah_dua_tag_hidup(db, monkeypatch):
    """Roll yang sudah memegang tag lain di sela pembatalan (permintaan lain menang) → tag lama TETAP pensiun; dua batal
    serentak atas item yang sama → satu pemulihan saja."""
    from services import rfid_print_service as rps
    from services import rfid_service
    wh = await gudang(db)
    await printer_siap(db, wh)
    r = await roll(db, wh, KSC)
    t = await _tag_aktif(db, r)
    res = await rps.replace_tags([r["id"]], [KSC], "Uji K9", "damaged", "label rusak satu batch")
    asli = rps._retire_live_tag
    menang = {}

    async def _sela(tag_id, *a, **k):
        out = await asli(tag_id, *a, **k)
        if out and k.get("statuses") == ("pending_print",) and not menang:   # tag pengganti baru saja dipensiunkan
            menang["tag"] = await rfid_service.encode_tag(r["id"], [KSC], epc=await rps.allocate_epc(),
                                                          actor_name="Proses lain", status="pending_print")
        return out
    monkeypatch.setattr(rps, "_retire_live_tag", _sela)
    out = await rps.cancel_items(res["job"]["id"], actor="Uji K9", note="batal label pengganti", scope_ids=[KSC])
    assert out["restored_epcs"] == [] and (await _tag(db, t["id"]))["status"] == "retired"
    assert await _hidup(db, r["id"]) == [menang["tag"]["id"]]
    assert (await _r(db, r["id"]))["rfid_tag_id"] == menang["tag"]["id"]
    assert await db.rfid_tag_events.find_one({"roll_id": r["id"], "event": "retire_revert_skipped"}, {"_id": 1})
    monkeypatch.setattr(rps, "_retire_live_tag", asli)
    # dua pembatalan serentak atas item yang sama → satu yang membatalkan, satu pemulihan
    r2 = await roll(db, wh, KSC)
    t2 = await _tag_aktif(db, r2)
    res2 = await rps.replace_tags([r2["id"]], [KSC], "Uji K9", "damaged", "label rusak satu batch")
    hasil = await asyncio.gather(*(rps.cancel_items(res2["job"]["id"], actor="Uji K9", note="batal label pengganti",
                                                    scope_ids=[KSC]) for _ in range(2)), return_exceptions=True)
    ok = [h for h in hasil if isinstance(h, dict)]
    assert sum(len(h["restored_epcs"]) for h in ok) == 1, hasil
    assert await _hidup(db, r2["id"]) == [t2["id"]]


# ═══ (c) galat di tengah pensiun tag roll ke-k → roll ke-k ikut dipulihkan ══════════════════════════════════════════════
async def test_galat_tengah_pensiun_roll_ke_k_dikompensasi(db, monkeypatch):
    from services import rfid_print_service as rps
    wh = await gudang(db)
    await printer_siap(db, wh)
    rolls = [await roll(db, wh, KSC) for _ in range(3)]
    tags = [await _tag_aktif(db, x) for x in rolls]
    n_job, n_tag = await db.rfid_print_jobs.count_documents({}), await db.rfid_tags.count_documents({})
    asli = rps.tag_event
    hit = {"n": 0}

    async def _rusak(roll_id, tag_id, epc, event, **k):
        if event == "retired":
            hit["n"] += 1
            if hit["n"] == 2:                        # tag roll ke-2 SUDAH pensiun & roll dilepas, riwayat gagal ditulis
                raise RuntimeError("galat jaringan database")
        return await asli(roll_id, tag_id, epc, event, **k)
    monkeypatch.setattr(rps, "tag_event", _rusak)
    with pytest.raises(RuntimeError):
        await rps.replace_tags([x["id"] for x in rolls], [KSC], "Uji K9", "damaged", "label rusak satu batch")
    monkeypatch.setattr(rps, "tag_event", asli)
    for x, t in zip(rolls, tags):
        assert (await _tag(db, t["id"]))["status"] == "active", x["id"]
        cur = await _r(db, x["id"])
        assert (cur["rfid_tag_id"], cur["tracking_mode"]) == (t["id"], "rfid"), x["id"]
    assert (await db.rfid_print_jobs.count_documents({}), await db.rfid_tags.count_documents({})) == (n_job, n_tag)
    # galat SEBELUM tag roll ke-2 sempat dipensiunkan: roll itu tidak dilepas dari tag hidupnya oleh kompensasi
    asli_retire = rps._retire_live_tag
    hit["n"] = 0

    async def _gagal_awal(tag_id, *a, **k):
        hit["n"] += 1
        if hit["n"] == 2:
            raise RuntimeError("koneksi putus sebelum tulis")
        return await asli_retire(tag_id, *a, **k)
    monkeypatch.setattr(rps, "_retire_live_tag", _gagal_awal)
    with pytest.raises(RuntimeError):
        await rps.replace_tags([x["id"] for x in rolls], [KSC], "Uji K9", "damaged", "label rusak satu batch")
    for x, t in zip(rolls, tags):
        assert (await _tag(db, t["id"]))["status"] == "active", x["id"]
        assert (await _r(db, x["id"]))["rfid_tag_id"] == t["id"], x["id"]


# ═══ (i) roll berlabel QR saja tampil "kode berubah"; (ii) disaring sebelum batas ═════════════════════════════════════════
async def test_kode_berubah_label_qr_saja_tampil_dan_jalur_qr(db, klien, kepala_admin):
    from services import rfid_print_service as rps
    wh = await gudang(db)
    kode_baru = (await db.products.find_one({}, {"_id": 0, "sku": 1}))["sku"]
    tanda = {"label_cetak_ulang": {"sebab": "kode_produk_diganti", "kode_lama": "OLD-K9-QR", "kode_baru": kode_baru,
                                   "batch": "b_k9q", "at": now_iso()}}
    qr = await roll(db, wh, KSC, **tanda)
    await db.roll_label_prints.insert_one({"id": uid("rlp"), "roll_id": qr["id"], "kind": "qr_label", "qty": 25.5,
                                           "at": now_iso()})
    r = await klien.get("/api/rfid/print-candidates", headers=kepala_admin, params={"warehouse_id": wh})
    rows = {x["id"]: x for x in r.json()["rolls"]}
    assert qr["id"] in rows, r.json()
    row = rows[qr["id"]]
    assert (row["print_state"], row["label_jenis"], row["kode_lama"], row["sku"]) == \
        ("kode_berubah", "qr", "OLD-K9-QR", kode_baru), row
    # jalur label QR (tanpa chip): job antre → tidak ditawarkan lagi; terkonfirmasi → tanda padam
    r = await klien.post("/api/rfid/print-jobs", headers=kepala_admin, json={"roll_ids": [qr["id"]], "kind": "qr_label"})
    assert r.status_code == 200, r.text
    r2 = await klien.get("/api/rfid/print-candidates", headers=kepala_admin, params={"warehouse_id": wh})
    assert qr["id"] not in {x["id"] for x in r2.json()["rolls"]}
    await rps.mark_printed(r.json()["id"], [KSC], "Uji K9")
    assert "label_cetak_ulang" not in await _r(db, qr["id"])


async def test_kode_berubah_disaring_sebelum_batas(db):
    from services import rfid_print_plan as plan
    wh = await gudang(db)
    await printer_siap(db, wh)
    kode_baru = (await db.products.find_one({}, {"_id": 0, "sku": 1}))["sku"]
    tanda = {"label_cetak_ulang": {"sebab": "kode_produk_diganti", "kode_lama": "OLD-K9-B", "kode_baru": kode_baru,
                                   "batch": "b_k9b", "at": now_iso()}}
    gerak = []
    for i in range(3):                                                # nomor roll terkecil = tidak bisa sekarang
        x = await roll(db, wh, KSC, roll_no=f"RL-K9B-0{i}", **tanda)
        await _tag_aktif(db, x)
        await db.inventory_rolls.update_one({"id": x["id"]}, {"$set": {"active_movement": {"id": f"mv_{i}",
                                                                                           "number": f"TRF-{i}"}}})
        gerak.append(x["id"])
    layak = []
    for i in range(3, 6):
        x = await roll(db, wh, KSC, roll_no=f"RL-K9B-0{i}", **tanda)
        await _tag_aktif(db, x)
        layak.append(x["id"])
    res = await plan.tagged_candidates([KSC], wh, limit=2)
    assert [x["id"] for x in res["rolls"]] == layak[:2] and res["truncated"] is True, res
    res = await plan.tagged_candidates([KSC], wh, limit=10)
    assert [x["id"] for x in res["rolls"]] == layak and res["truncated"] is False, res
