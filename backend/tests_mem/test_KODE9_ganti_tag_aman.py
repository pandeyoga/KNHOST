"""KODE perbaikan pasca-deploy (22 Des, tinjauan akhir I-1 + persiapan `--terapkan` i/ii) — GANTI TAG tidak pernah
meninggalkan roll tanpa identitas RFID hidup.

G1-B (keputusan pemilik 23 Des) mengubah CARANYA, bukan tujuannya: dulu ganti tag ditolak 409 `PRINTER_TIDAK_SIAP` bila
printer belum siap, karena tag lama dipensiunkan saat job dibuat. Kini tag lama tetap berlaku sampai label barunya
terkonfirmasi tercetak, sehingga printer mati cukup membuat label menunggu. Maka uji (b) memeriksa "tidak ditolak dan tag
lama tetap hidup", dan uji (a)/(c) memeriksa bahwa batal/gagal/galat tidak menyentuh tag lama.

* (b) printer tidak ada / connector mati / jeda / kertas habis → label menunggu, tag lama hidup (semua pintu).
* (a) label pengganti dibatalkan / diputus gagal di Tinjau → tag lama tetap; job LAMA (tag lama sudah dipensiunkan saat
  dibuat, sebelum G1-B) tetap memulihkannya.
* (i) roll berlabel QR saja (tanpa tag RFID) yang kodenya berubah tampil di Cetak & Verifikasi (jalur label QR);
  (ii) daftar "kode berubah" disaring SEBELUM batas.

    python -m pytest -q -p no:cacheprovider -n0 backend/tests_mem/test_KODE9_ganti_tag_aman.py
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from core_utils import now_iso
from pembantu_prn import cetak, gudang, larik_tapis, printer, printer_siap, roll, uid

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


async def _job_lama(db, job):
    """Bentuk job Ganti tag SEBELUM G1-B: tag lama dipensiunkan dan roll memegang tag baru sejak job dibuat."""
    await db.rfid_print_jobs.update_one({"id": job["id"]}, {"$unset": {
        f"items.{i}.{k}": "" for i in range(len(job["items"])) for k in ("replaces_tag_id", "replaces_epc")}})
    for x in job["replaced_tags"]:
        it = next(i for i in job["items"] if i["roll_id"] == x["roll_id"])
        await db.rfid_tags.update_one({"id": x["tag_id"]}, {
            "$set": {"status": "retired", "retired_at": now_iso(), "retire_reason": "replaced:damaged", "retired_by": "Uji",
                     "label_pending": False, "replaced_by_tag_id": it["tag_id"]}, "$unset": {"replacement_tag_id": ""}})
        await db.inventory_rolls.update_one({"id": x["roll_id"]}, {"$set": {"rfid_tag_id": it["tag_id"], "rfid_epc": it["epc"]},
                                                                  "$unset": {"journey.verified_tag_id": ""}})


# ═══ (b) printer tidak siap → tidak ditolak: label menunggu, tag lama tetap hidup ═════════════════════════════════════
async def test_printer_tidak_siap_ganti_tag_menunggu_tag_lama_tetap_hidup(db):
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
        res = await rps.replace_tags([r["id"]], [KSC], "Uji K9", "damaged", "label sobek kena forklift")
        assert res["job"]["status"] == "queued" and res["job"]["printer_warning"], nama   # menunggu, dengan peringatan
        assert (await _tag(db, t["id"]))["status"] == "active", nama                 # tag lama tetap hidup
        cur = await _r(db, r["id"])
        assert (cur["rfid_tag_id"], cur["rfid_epc"], cur["tracking_mode"]) == (t["id"], t["epc"], "rfid"), nama
    # printer siap → label keluar, baru saat itu tag lama pensiun
    wh = await gudang(db)
    dev = await printer_siap(db, wh)
    r = await roll(db, wh, KSC)
    t = await _tag_aktif(db, r)
    res = await rps.replace_tags([r["id"]], [KSC], "Uji K9", "damaged", "label sobek kena forklift")
    assert res["job"]["item_count"] == 1 and (await _tag(db, t["id"]))["status"] == "active"
    await cetak(db, dev)
    assert (await _tag(db, t["id"]))["status"] == "retired" and await _hidup(db, r["id"]) == [res["replaced"][0]["new_tag_id"]]
    # roll TANPA tag hidup: label baru menunggu printer
    wh2 = await gudang(db)
    bare = await roll(db, wh2, KSC, rfid_tag_id="rtag_k9_mati")
    res = await rps.replace_tags([bare["id"]], [KSC], "Uji K9", "lost", "label hilang di rak")
    assert res["job"]["item_count"] == 1 and res["replaced"][0]["old_tag_id"] is None


async def test_pintu_lain_ganti_tag_juga_tidak_menolak(db, klien, kepala_admin):
    """Cetak ulang label ERP (`/reprint-label`), Ganti tag massal (`/rolls/replace-tag` + pratinjau), dan kode berubah di
    Cetak & Verifikasi (`/print-jobs` + pratinjau) — semuanya jadi antrean, tanpa menyentuh tag lama."""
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
    assert r.status_code == 200 and "Kertas habis" in r.json()["printer_warning"], r.text
    r = await klien.post("/api/rfid/rolls/replace-tag/preview", headers=kepala_admin, json={"roll_ids": [b["id"]]})
    pv = r.json()
    assert pv["can_create"] is True and not pv["blocked"] and "Kertas habis" in pv["printer"]["warning"], pv
    r = await klien.post("/api/rfid/rolls/replace-tag", headers=kepala_admin,
                         json={"roll_ids": [b["id"]], "reason_code": "damaged", "note": "label rusak satu batch"})
    assert r.status_code == 200, r.text
    # kode berubah: ikut jadi ganti tag, roll lain tetap label biasa
    r = await klien.post("/api/rfid/print-jobs/preview", headers=kepala_admin, json={"roll_ids": [kode["id"], biasa["id"]]})
    pv = r.json()
    assert [(x["action"], x["code"]) for x in pv["rows"]] == [("retag", "kode_berubah"), ("new_epc", "tanpa_tag")], pv
    r = await klien.post("/api/rfid/print-jobs", headers=kepala_admin, json={"roll_ids": [kode["id"], biasa["id"]]})
    assert r.status_code == 200 and r.json()["retag_job"]["item_count"] == 1, r.text
    assert [i["roll_id"] for i in r.json()["items"]] == [biasa["id"]]
    for x, t in ((a, ta), (b, tb), (kode, tk)):
        assert (await _tag(db, t["id"]))["status"] == "active" and (await _r(db, x["id"]))["rfid_tag_id"] == t["id"]


# ═══ (a) label pengganti dibatalkan sebelum dicetak → tag lama tetap / dipulihkan ═══════════════════════════════════════
async def test_batal_label_pengganti_tag_lama_utuh(db, klien, kepala_admin):
    from services import rfid_print_service as rps
    wh = await gudang(db)
    dev = await printer_siap(db, wh)
    r1, r2, r3 = await roll(db, wh, KSC), await roll(db, wh, KSC), await roll(db, wh, KSC)
    t1, t2, t3 = await _tag_aktif(db, r1), await _tag_aktif(db, r2), await _tag_aktif(db, r3, label_pending=True)
    await db.inventory_rolls.update_one({"id": r1["id"]}, {"$set": {"journey.verified_tag_id": t1["id"]}})
    res = await rps.replace_tags([r1["id"], r2["id"], r3["id"]], [KSC], "Uji K9", "damaged", "label rusak satu batch")
    job = await db.rfid_print_jobs.find_one({"id": res["job"]["id"]}, {"_id": 0})
    lama = {x["roll_id"]: x for x in job["replaced_tags"]}
    assert (lama[r1["id"]]["status"], lama[r1["id"]]["verified"]) == ("active", True), lama
    assert lama[r3["id"]]["label_pending"] is True
    it = {i["roll_id"]: i for i in job["items"]}
    r = await klien.post(f"/api/rfid/print-jobs/{job['id']}/cancel", headers=kepala_admin,
                         json={"reason": "printer rusak, cetak besok", "item_ids": [it[r1["id"]]["item_id"]]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["retired_epcs"] == [it[r1["id"]]["epc"]] and out["kept_epcs"] == [t1["epc"]], out
    lama1 = await _tag(db, t1["id"])
    assert lama1["status"] == "active" and "retired_at" not in lama1 and not lama1.get("replacement_tag_id"), lama1
    cur = await _r(db, r1["id"])
    assert (cur["rfid_tag_id"], cur["rfid_epc"], cur["tracking_mode"]) == (t1["id"], t1["epc"], "rfid")
    assert cur["journey"]["verified_tag_id"] == t1["id"]                             # bukti verifikasi tidak gugur
    assert await _hidup(db, r1["id"]) == [t1["id"]]                                   # tepat satu identitas hidup
    assert (await _tag(db, it[r1["id"]]["tag_id"]))["status"] == "retired"           # EPC pengganti tidak dipakai
    au = await db.audit_logs.find_one({"action": "rfid_print_items_cancelled", "entity_id": job["id"]}, {"_id": 0})
    assert au["after"]["kept_epcs"] == [t1["epc"]]
    out = await rps.cancel_items(job["id"], actor="Uji K9", note="batal semua label job ini", scope_ids=[KSC])
    assert sorted(out["kept_epcs"]) == sorted([t2["epc"], t3["epc"]]) and out["restored_epcs"] == []
    assert await _hidup(db, r2["id"]) == [t2["id"]]
    t3_doc = await _tag(db, t3["id"])
    assert (t3_doc["status"], t3_doc["label_pending"]) == ("active", True)
    # roll bisa diganti tagnya lagi sesudahnya
    res = await rps.replace_tags([r1["id"]], [KSC], "Uji K9", "damaged", "label rusak, ulang besok")
    await cetak(db, dev)
    assert (await _tag(db, t1["id"]))["status"] == "retired" and await _hidup(db, r1["id"]) == [res["job"]["items"][0]["tag_id"]]


async def test_job_lama_dibatalkan_tag_lama_dipulihkan(db):
    """Job Ganti tag yang dibuat SEBELUM G1-B dan masih antre saat pembaruan dipasang: batal → tag lama dipulihkan."""
    from services import rfid_print_service as rps
    wh = await gudang(db)
    r1, r2 = await roll(db, wh, KSC), await roll(db, wh, KSC)
    t1, t2 = await _tag_aktif(db, r1), await _tag_aktif(db, r2)
    await db.inventory_rolls.update_one({"id": r1["id"]}, {"$set": {"journey.verified_tag_id": t1["id"]}})
    job = (await rps.replace_tags([r1["id"], r2["id"]], [KSC], "Uji K9", "damaged", "label rusak satu batch"))["job"]
    await _job_lama(db, job)
    out = await rps.cancel_items(job["id"], actor="Uji K9", note="batal semua label job ini", scope_ids=[KSC])
    assert sorted(out["restored_epcs"]) == sorted([t1["epc"], t2["epc"]])
    lama1, cur = await _tag(db, t1["id"]), await _r(db, r1["id"])
    assert lama1["status"] == "active" and "retired_at" not in lama1 and "replaced_by_tag_id" not in lama1, lama1
    assert (cur["rfid_tag_id"], cur["rfid_epc"], cur["journey"]["verified_tag_id"]) == (t1["id"], t1["epc"], t1["id"])
    assert await _hidup(db, r1["id"]) == [t1["id"]]
    ev = await db.rfid_tag_events.find_one({"roll_id": r1["id"], "event": "retire_reverted"}, {"_id": 0})
    assert ev and ev["tag_id"] == t1["id"]


async def test_roll_keluar_stok_semua_tag_pensiun(db):
    """Roll tidak lagi stok fisik (jadi karung / dihapus): label pengganti batal, tag lama DAN calonnya pensiun."""
    from services import rfid_print_service as rps
    wh = await gudang(db)
    await printer_siap(db, wh)
    r = await roll(db, wh, KSC)
    t = await _tag_aktif(db, r)
    await rps.replace_tags([r["id"]], [KSC], "Uji K9", "damaged", "label rusak satu batch")
    out = await rps.retire_roll_identity(r["id"], "roll_bs", "Uji K9", "roll jadi karung BS")
    assert out["cancelled_items"] and (await _tag(db, t["id"]))["status"] == "retired"
    assert await _hidup(db, r["id"]) == []


async def test_tinjau_item_gagal_tag_lama_utuh(db):
    """Label pengganti diputus gagal lewat Tinjau (Gagal / Tutup) → tag lama tetap berlaku, sudah dimulai printer atau
    belum (sebelum G1-B label yang sudah dimulai membuat roll kehilangan identitas)."""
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
    await rps.resolve_item(jid, items[r1["id"]]["item_id"], [KSC], "Uji K9", "close", "label tidak pernah keluar printer")
    await rps.resolve_item(jid, items[r2["id"]]["item_id"], [KSC], "Uji K9", "confirm_failed", "label keluar rusak, dimusnahkan")
    for r, t in ((r1, t1), (r2, t2)):
        assert await _hidup(db, r["id"]) == [t["id"]] and (await _r(db, r["id"]))["rfid_tag_id"] == t["id"]


async def test_label_sempat_dianggap_tercetak_lalu_diputus_gagal(db):
    """Tag sudah ditukar (label terkonfirmasi), lalu hasil bertentangan dan operator memutuskan gagal → tag lama kembali."""
    from services import rfid_print_service as rps
    wh = await gudang(db)
    dev = await printer_siap(db, wh)
    r = await roll(db, wh, KSC)
    t = await _tag_aktif(db, r)
    job = (await rps.replace_tags([r["id"]], [KSC], "Uji K9", "damaged", "label rusak satu batch"))["job"]
    await cetak(db, dev)
    assert (await _tag(db, t["id"]))["status"] == "retired"
    await db.rfid_print_jobs.update_one({"id": job["id"]}, {"$set": {"items.0.conflict": True}})
    out = await rps.resolve_item(job["id"], job["items"][0]["item_id"], [KSC], "Uji K9", "confirm_failed", "label keluar kosong")
    assert out["restored_epc"] == t["epc"] and await _hidup(db, r["id"]) == [t["id"]]


async def test_balapan_pemulihan_tidak_pernah_dua_tag_hidup(db, monkeypatch):
    """Job lama (sebelum G1-B): roll yang sudah memegang tag lain di sela pembatalan → tag lama TETAP pensiun. Dua batal
    serentak atas item yang sama → satu saja yang membatalkan, satu identitas hidup."""
    from services import rfid_print_service as rps
    from services import rfid_service
    wh = await gudang(db)
    await printer_siap(db, wh)
    r = await roll(db, wh, KSC)
    t = await _tag_aktif(db, r)
    res = await rps.replace_tags([r["id"]], [KSC], "Uji K9", "damaged", "label rusak satu batch")
    await _job_lama(db, res["job"])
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
    r2 = await roll(db, wh, KSC)
    t2 = await _tag_aktif(db, r2)
    res2 = await rps.replace_tags([r2["id"]], [KSC], "Uji K9", "damaged", "label rusak satu batch")
    hasil = await asyncio.gather(*(rps.cancel_items(res2["job"]["id"], actor="Uji K9", note="batal label pengganti",
                                                    scope_ids=[KSC]) for _ in range(2)), return_exceptions=True)
    ok = [h for h in hasil if isinstance(h, dict)]
    assert sum(len(h["cancelled"]) for h in ok) == 1, hasil
    assert await _hidup(db, r2["id"]) == [t2["id"]]


# ═══ (c) galat di tengah pembuatan job → tidak ada yang berubah di roll mana pun ════════════════════════════════════════
async def test_galat_tengah_pembuatan_tidak_mengubah_apa_pun(db, monkeypatch):
    from services import rfid_print_service as rps
    from services import rfid_service
    wh = await gudang(db)
    await printer_siap(db, wh)
    rolls = [await roll(db, wh, KSC) for _ in range(3)]
    tags = [await _tag_aktif(db, x) for x in rolls]
    n_job, n_tag = await db.rfid_print_jobs.count_documents({}), await db.rfid_tags.count_documents({})
    asli = rfid_service.encode_tag
    hit = {"n": 0}

    async def _rusak(*a, **k):
        hit["n"] += 1
        if hit["n"] == 2:
            raise RuntimeError("galat jaringan database")
        return await asli(*a, **k)
    monkeypatch.setattr(rfid_service, "encode_tag", _rusak)
    with pytest.raises(RuntimeError):
        await rps.replace_tags([x["id"] for x in rolls], [KSC], "Uji K9", "damaged", "label rusak satu batch")
    monkeypatch.setattr(rfid_service, "encode_tag", asli)
    for x, t in zip(rolls, tags):
        doc = await _tag(db, t["id"])
        assert doc["status"] == "active" and not doc.get("replacement_tag_id"), x["id"]
        cur = await _r(db, x["id"])
        assert (cur["rfid_tag_id"], cur["tracking_mode"]) == (t["id"], "rfid"), x["id"]
    assert (await db.rfid_print_jobs.count_documents({}), await db.rfid_tags.count_documents({})) == (n_job, n_tag)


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
