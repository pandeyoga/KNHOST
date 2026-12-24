"""KODE Task 8 (pemilik 22 Des) — GANTI TAG MASSAL = satu job; cetak ulang karena kode produk berubah untuk roll ber-RFID =
ganti tag (ruling R-T8a); tugas C5 "Cek label cetak" yang semua tag-nya sudah diganti hilang sendiri.

* `replace_tags`: semua pemeriksaan per roll (bergerak, antrean/tinjauan, fisik, cakupan) dijalankan DULU; roll bermasalah
  `ditolak` beralasan, sisanya → SATU job (urutan pilihan). G1-B (pemilik 23 Des) — tag lama tidak lagi dipensiunkan
  saat job dibuat, melainkan sesudah label penggantinya terkonfirmasi tercetak, dan ganti tag tidak lagi menuntut
  printer siap; uji di sini mencetak labelnya dulu (`_cetak_job`) sebelum memeriksa penukaran.
* Jalur kode berubah (Task 4): roll ber-tag RFID hidup → job `rfid_tag` source `retag` (bukan `text_reprint`); roll tanpa
  tag RFID (label QR) tetap label teks/QR tanpa chip.
* `_list_print` / `verify_targets`: item yang tag-nya tidak hidup lagi tidak diharapkan; job yang SEMUA item-nya begitu tidak
  tampil (data job tidak dihapus).

    python -m pytest -q -p no:cacheprovider -n0 backend/tests_mem/test_KODE8_ganti_tag_massal.py
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from core_utils import now_iso
from pembantu_prn import cetak, gudang, job_rfid, larik_tapis, printer_siap, roll, uid

KSC, KANDA = "ent_ksc", "ent_kanda"


@pytest.fixture(autouse=True)
def _larik():
    with larik_tapis():
        yield


@pytest.fixture(autouse=True, scope="module")
def _indeks_per_modul():
    """`rfid_print_service._IDX_DONE` = penanda proses (pola `test_RFID_AB_cetak`): dilepas di awal & akhir modul."""
    from services import rfid_print_service as rps
    rps._IDX_DONE = False
    yield
    rps._IDX_DONE = False


async def _tag_aktif(db, r, **extra):
    """Tag AKTIF yang chip-nya sudah terbukti (label pernah tercetak & diaktifkan) — EPC tidak boleh ditulis ulang."""
    from services import rfid_service
    tid, epc = uid("rtag"), rfid_service.generate_epc()
    await db.rfid_tags.insert_one({"id": tid, "epc": epc, "status": "active", "roll_id": r["id"], "owner_entity_id":
                                   r["owner_entity_id"], "warehouse_id": r["warehouse_id"], "epc_source": "system",
                                   "activated_at": now_iso(), "encoded_at": now_iso(), "label_pending": False, **extra})
    await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"rfid_tag_id": tid, "rfid_epc": epc,
                                                                  "tracking_mode": "rfid"}})
    return {"id": tid, "epc": epc}


def _ctx(wh):
    from services.handheld_core import HandheldCtx
    return HandheldCtx(device={"id": "dev_c5_k8"}, user={"id": "u_k8", "name": "Operator K8"}, entity_ids=[KSC],
                       warehouses=[{"id": wh, "name": "Gudang K8"}], user_warehouse_ids=None)


async def _tugas_c5(wh, limit=100):
    from services import handheld_tasks as ht
    return {t["doc_id"]: t for t in await ht._list_print(_ctx(wh), "print_verify", limit)}


async def _job(db, jid):
    return await db.rfid_print_jobs.find_one({"id": jid}, {"_id": 0})


async def _cetak_job(db, jid):
    """G1-B — printer mencetak job ini sampai terkonfirmasi (tag lama baru ditukar pada saat itu)."""
    dev = await printer_siap(db, uid("wh_lain"))
    await db.rfid_print_jobs.update_one({"id": jid}, {"$set": {"target_device_id": dev["id"]}})
    assert await cetak(db, dev) == [jid]


# ═══ 1 — tiga roll → satu job tiga label EPC baru, tag lama pensiun, urutan = urutan pilihan ═══════════════════════════
async def test_tiga_roll_satu_job_urutan_pilihan_tag_lama_pensiun(db):
    from services import rfid_print_service as rps
    wh = await gudang(db)
    rolls = [await roll(db, wh, KSC) for _ in range(3)]
    lama = {r["id"]: await _tag_aktif(db, r) for r in rolls}
    pilih = [rolls[2]["id"], rolls[0]["id"], rolls[1]["id"]]
    jobs_sebelum = await db.rfid_print_jobs.count_documents({})
    res = await rps.replace_tags(pilih, [KSC], "Uji K8", "damaged", "label sobek kena forklift")
    assert res["ditolak"] == [] and await db.rfid_print_jobs.count_documents({}) == jobs_sebelum + 1
    j = await _job(db, res["job"]["id"])
    assert (j["kind"], j["source"], j["item_count"], j["reason_code"]) == ("rfid_tag", "retag", 3, "damaged")
    assert [i["roll_id"] for i in j["items"]] == pilih and [i["seq"] for i in j["items"]] == [1, 2, 3]
    assert [x["roll_id"] for x in res["replaced"]] == pilih
    for r in rolls:   # G1-B — selama label belum keluar, roll tetap memegang tag lamanya
        cur = await db.inventory_rolls.find_one({"id": r["id"]}, {"_id": 0})
        assert (cur["rfid_tag_id"], cur["rfid_epc"]) == (lama[r["id"]]["id"], lama[r["id"]]["epc"])
        assert (await db.rfid_tags.find_one({"id": lama[r["id"]]["id"]}))["status"] == "active"
    await _cetak_job(db, j["id"])
    for it, row in zip(j["items"], res["replaced"]):
        old = lama[it["roll_id"]]
        assert it["tag_born"] is True and it["epc"] != old["epc"]
        assert (row["old_epc"], row["new_epc"], row["new_tag_id"]) == (old["epc"], it["epc"], it["tag_id"])
        t_lama = await db.rfid_tags.find_one({"id": old["id"]}, {"_id": 0})
        t_baru = await db.rfid_tags.find_one({"id": it["tag_id"]}, {"_id": 0})
        assert (t_lama["status"], t_lama["retire_reason"], t_lama["replaced_by_tag_id"]) == \
            ("retired", "replaced:damaged", it["tag_id"])
        assert (t_baru["status"], t_baru["replaces_tag_id"]) == ("active", old["id"])
        r = await db.inventory_rolls.find_one({"id": it["roll_id"]}, {"_id": 0})
        assert (r["rfid_tag_id"], r["rfid_epc"]) == (it["tag_id"], it["epc"])
        assert await db.rfid_tags.count_documents({"epc": old["epc"]}) == 1            # EPC lama tidak terbit lagi
        ev = await db.rfid_tag_events.find_one({"roll_id": it["roll_id"], "event": "replacement_issued"}, {"_id": 0})
        assert ev["job_id"] == j["id"] and ev["old_epc"] == old["epc"]
    assert {x["epc"] for x in j["replaced_tags"]} == {t["epc"] for t in lama.values()}
    # satu roll lewat fungsi lama `replace_tag` = versi massal satu roll (jawaban lama tetap)
    r4 = await roll(db, wh, KSC)
    t4 = await _tag_aktif(db, r4)
    one = await rps.replace_tag(r4["id"], [KSC], "Uji K8", "lost", "label hilang di rak")
    assert one["old_tag"] == {"id": t4["id"], "epc": t4["epc"], "status": "active"}
    assert one["new_tag"]["status"] == "pending_print" and one["job"]["source"] == "retag"
    assert (await _job(db, one["job"]["id"]))["replaces_epc"] == t4["epc"]


# ═══ 2 — roll bermasalah DITOLAK beralasan (bukan membatalkan semua), sisanya tetap satu job ═══════════════════════════
async def test_roll_bermasalah_ditolak_beralasan_sisanya_satu_job(db):
    from services import rfid_print_service as rps
    wh = await gudang(db)
    wh_lain = await gudang(db)
    ok1, antre, ok2, gerak, terjual, pt_lain, lokasi = (
        await roll(db, wh, KSC), await roll(db, wh, KSC), await roll(db, wh, KSC), await roll(db, wh, KSC),
        await roll(db, wh, KSC), await roll(db, wh, KANDA), await roll(db, wh_lain, KSC))
    tags = {r["id"]: await _tag_aktif(db, r) for r in (ok1, ok2, gerak, terjual, pt_lain)}
    antrean = await job_rfid(db, wh, KSC, rolls=[antre])            # label antre (pending) → roll masih di antrean
    await db.inventory_rolls.update_one({"id": gerak["id"]}, {"$set": {"active_movement": {"id": "mv_k8",
                                                                                           "number": "TRF-K8"}}})
    await db.inventory_rolls.update_one({"id": terjual["id"]}, {"$set": {"status": "sold", "length_remaining": 0}})
    pilih = [ok1["id"], antre["id"], "roll_tidak_ada", gerak["id"], terjual["id"], pt_lain["id"], ok2["id"]]
    res = await rps.replace_tags(pilih, [KSC], "Uji K8", "damaged", "label rusak satu batch")
    j = await _job(db, res["job"]["id"])
    assert [i["roll_id"] for i in j["items"]] == [ok1["id"], ok2["id"]] and j["source"] == "retag"
    tolak = {d["roll_id"]: d for d in res["ditolak"]}
    assert [d["roll_id"] for d in res["ditolak"]] == [antre["id"], "roll_tidak_ada", gerak["id"], terjual["id"],
                                                      pt_lain["id"]]                       # urutan pilihan
    assert tolak[antre["id"]]["code"] == "di_antrean" and antrean["job_number"] in tolak[antre["id"]]["reason"]
    assert tolak["roll_tidak_ada"]["code"] == "tidak_ditemukan"
    assert tolak[gerak["id"]]["code"] == "bergerak" and "TRF-K8" in tolak[gerak["id"]]["reason"]
    assert tolak[terjual["id"]]["code"] == "bukan_stok"
    assert tolak[pt_lain["id"]]["code"] == "di_luar_cakupan" and tolak[pt_lain["id"]]["roll_no"] == ""   # tanpa isi roll
    for r in (gerak, terjual, pt_lain):                                  # tag roll yang ditolak TIDAK dipensiunkan
        assert (await db.rfid_tags.find_one({"id": tags[r["id"]]["id"]}))["status"] == "active"
    pending = (await _job(db, antrean["id"]))["items"][0]
    assert (await db.rfid_tags.find_one({"id": pending["tag_id"]}))["status"] == "pending_print"
    # pagar lokasi tugas: gudang di luar lokasi → ditolak (tanpa isi roll); semua ditolak → galat, tanpa job baru
    n_job = await db.rfid_print_jobs.count_documents({})
    with pytest.raises(HTTPException) as e:
        await rps.replace_tags([lokasi["id"], gerak["id"]], [KSC], "Uji K8", "damaged", "label rusak satu batch",
                               allowed_warehouses=[wh])
    assert e.value.status_code == 409 and "TRF-K8" in str(e.value.detail)
    assert await db.rfid_print_jobs.count_documents({}) == n_job
    # satu roll → galat lama persis (status & pesan) dari `replace_tag`
    with pytest.raises(HTTPException) as e:
        await rps.replace_tag(gerak["id"], [KSC], "Uji K8", "damaged", "tag rusak saat transfer")
    assert e.value.status_code == 409 and "TRF-K8" in str(e.value.detail)
    with pytest.raises(HTTPException) as e:
        await rps.replace_tag(pt_lain["id"], [KSC], "Uji K8", "damaged", "tag rusak saat transfer")
    assert e.value.status_code == 403
    # lintas gudang dalam satu permintaan = satu job satu gudang → 400 sebelum tag apa pun dipensiunkan
    x = await roll(db, wh_lain, KSC)
    tx = await _tag_aktif(db, x)
    y = await roll(db, wh, KSC)
    ty = await _tag_aktif(db, y)
    with pytest.raises(HTTPException) as e:
        await rps.replace_tags([x["id"], y["id"]], [KSC], "Uji K8", "damaged", "label rusak satu batch")
    assert e.value.status_code == 400 and "gudang" in str(e.value.detail)
    assert {(await db.rfid_tags.find_one({"id": t["id"]}))["status"] for t in (tx, ty)} == {"active"}
    # batas jumlah roll per permintaan (konstanta bernama)
    assert rps.RETAG_MAX_ROLLS == 500
    with pytest.raises(HTTPException) as e:
        await rps.replace_tags([uid("r") for _ in range(rps.RETAG_MAX_ROLLS + 1)], [KSC], "Uji K8", "damaged",
                               "label rusak satu batch")
    assert e.value.status_code == 400 and "500" in str(e.value.detail)


# ═══ 3 — job gagal dibuat → tag lama dipulihkan; roll dilewati saat job dibuat → tag lama roll itu dipulihkan ═══════════
async def test_job_gagal_dibuat_tag_lama_dipulihkan(db, monkeypatch):
    from services import rfid_print_service as rps
    wh = await gudang(db)
    a, b = await roll(db, wh, KSC), await roll(db, wh, KSC)
    ta, tb = await _tag_aktif(db, a), await _tag_aktif(db, b)
    await db.inventory_rolls.update_one({"id": a["id"]}, {"$set": {"journey.verified_tag_id": ta["id"]}})
    n_tag, n_job = await db.rfid_tags.count_documents({}), await db.rfid_print_jobs.count_documents({})

    async def _gagal(*a_, **k_):
        raise RuntimeError("uji: job gagal disimpan")
    monkeypatch.setattr(rps, "_new_job", _gagal)
    with pytest.raises(RuntimeError):
        await rps.replace_tags([a["id"], b["id"]], [KSC], "Uji K8", "damaged", "label rusak satu batch")
    monkeypatch.undo()
    assert (await db.rfid_tags.count_documents({}), await db.rfid_print_jobs.count_documents({})) == (n_tag, n_job)
    for r, t in ((a, ta), (b, tb)):
        tag = await db.rfid_tags.find_one({"id": t["id"]}, {"_id": 0})
        doc = await db.inventory_rolls.find_one({"id": r["id"]}, {"_id": 0})
        assert tag["status"] == "active" and "retire_reason" not in tag
        assert (doc["rfid_tag_id"], doc["rfid_epc"], doc["tracking_mode"]) == (t["id"], t["epc"], "rfid")
        assert not tag.get("replacement_tag_id")                          # G1-B — klaim calon pengganti dilepas
    assert (await db.inventory_rolls.find_one({"id": a["id"]}))["journey"]["verified_tag_id"] == ta["id"]


async def test_roll_dilewati_saat_job_dibuat_tag_lama_dipulihkan(db, monkeypatch):
    from fastapi import HTTPException as HE
    from services import rfid_print_service as rps
    from services import rfid_service
    wh = await gudang(db)
    a, b = await roll(db, wh, KSC), await roll(db, wh, KSC)
    ta, tb = await _tag_aktif(db, a), await _tag_aktif(db, b)
    asli = rfid_service.encode_tag

    async def _balapan(roll_id, *args, **kw):   # roll b baru saja diberi tag proses lain (409) → dilewati create_print_job
        if roll_id == b["id"]:
            raise HE(status_code=409, detail="STATE_CHANGED")
        return await asli(roll_id, *args, **kw)
    monkeypatch.setattr(rfid_service, "encode_tag", _balapan)
    res = await rps.replace_tags([a["id"], b["id"]], [KSC], "Uji K8", "damaged", "label rusak satu batch")
    monkeypatch.undo()
    assert [i["roll_id"] for i in res["job"]["items"]] == [a["id"]]
    assert [(d["roll_id"], d["code"]) for d in res["ditolak"]] == [(b["id"], "di_antrean")]
    assert (await db.rfid_tags.find_one({"id": tb["id"]}))["status"] == "active"        # identitas roll b kembali
    assert (await db.inventory_rolls.find_one({"id": b["id"]}))["rfid_tag_id"] == tb["id"]
    await _cetak_job(db, res["job"]["id"])
    assert (await db.rfid_tags.find_one({"id": ta["id"]}))["status"] == "retired"


# ═══ 4 — endpoint massal: izin wms.approve, audit satu per job + daftar roll, pratinjau tanpa efek ═══════════════════════
async def test_endpoint_izin_audit_dan_pratinjau(db, klien, kepala_admin, peran_tanpa_acuan, akun, sesi):
    wh = await gudang(db)
    rolls = [await roll(db, wh, KSC) for _ in range(3)]
    lama = [await _tag_aktif(db, r) for r in rolls]
    ids = [r["id"] for r in rolls]
    rid = await peran_tanpa_acuan({"wms": ["view", "scan", "print"]}, label="Gudang Tanpa Setuju K8")
    hdr = await sesi(await akun(rid))
    body = {"roll_ids": ids, "reason_code": "kode_berubah", "note": "kode produk diganti ke format baru"}
    r = await klien.post("/api/rfid/rolls/replace-tag/preview", headers=hdr, json={"roll_ids": ids})
    assert r.status_code == 403, r.text
    r = await klien.post("/api/rfid/rolls/replace-tag", headers=hdr, json=body)
    assert r.status_code == 403, r.text
    r = await klien.post("/api/rfid/rolls/replace-tag", headers=kepala_admin, json={**body, "note": "x"})
    assert r.status_code == 422
    r = await klien.post("/api/rfid/rolls/replace-tag", headers=kepala_admin, json={**body, "reason_code": "ngawur"})
    assert r.status_code == 400
    n_tag, n_job = await db.rfid_tags.count_documents({}), await db.rfid_print_jobs.count_documents({})
    r = await klien.post("/api/rfid/rolls/replace-tag/preview", headers=kepala_admin, json={"roll_ids": ids[::-1]})
    assert r.status_code == 200, r.text
    pv = r.json()
    assert (await db.rfid_tags.count_documents({}), await db.rfid_print_jobs.count_documents({})) == (n_tag, n_job)
    assert (pv["mode"], pv["can_create"], pv["print_count"], pv["retag"], pv["print_roll_ids"]) == \
        ("retag", True, 3, 3, ids[::-1]), pv
    assert [x["action"] for x in pv["rows"]] == ["retag"] * 3 and pv["rows"][0]["epc_tail"] == lama[2]["epc"][-8:]
    assert pv["label_preview"]["epc_pending"] is True and pv["label_preview"]["roll_no"] == rolls[2]["roll_no"]
    assert "tag lama tetap berlaku" in pv["note"] and pv["printer"]["state"] == "no_printer"
    r = await klien.post("/api/rfid/rolls/replace-tag", headers=kepala_admin, json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["job"]["item_count"] == 3 and all("zpl" not in i for i in out["job"]["items"])   # tanpa ZPL ber-^RFW
    au = [a async for a in db.audit_logs.find({"entity_id": out["job"]["id"]}, {"_id": 0})]
    assert [a["action"] for a in au] == ["rfid_tags_replaced"] and au[0]["entity_type"] == "rfid_print_job"
    assert [x["roll_id"] for x in au[0]["after"]["rolls"]] == ids
    assert [x["old_epc"] for x in au[0]["after"]["rolls"]] == [t["epc"] for t in lama]
    assert au[0]["after"]["reason_code"] == "kode_berubah" and au[0]["after"]["job_number"] == out["job"]["job_number"]


# ═══ 5 — jalur kode berubah (Task 4): roll ber-tag → GANTI TAG satu job `rfid_tag` source retag (bukan teks) ════════════
async def test_jalur_kode_berubah_bertag_ganti_tag_tanpa_tag_label_teks(db, klien, kepala_admin, peran_tanpa_acuan,
                                                                        akun, sesi):
    from services import rfid_print_service as rps
    wh = await gudang(db)
    kode_baru = (await db.products.find_one({}, {"_id": 0, "sku": 1}))["sku"]
    tanda = {"label_cetak_ulang": {"sebab": "kode_produk_diganti", "kode_lama": "OLD-K8-001", "kode_baru": kode_baru,
                                   "batch": "b_k8", "at": now_iso()}}
    ka, kb, kc = [await roll(db, wh, KSC, **tanda) for _ in range(3)]
    biasa = await roll(db, wh, KSC)                                       # roll tanpa tag, kode tidak berubah
    qr = await roll(db, wh, KSC, **tanda)                                 # roll tanpa tag RFID (label QR) berkode lama
    tags = {r["id"]: await _tag_aktif(db, r) for r in (ka, kb, kc)}
    # daftar Cetak & Verifikasi + pratinjau: "kode berubah" → Ganti tag (EPC baru), bukan cetak ulang teks
    r = await klien.get("/api/rfid/print-candidates", headers=kepala_admin, params={"warehouse_id": wh})
    rows = {x["id"]: x for x in r.json()["rolls"]}
    assert rows[ka["id"]]["print_state"] == "kode_berubah" and rows[ka["id"]]["label_jenis"] == "rfid"
    # KODE perbaikan (persiapan --terapkan i) — roll berlabel QR saja juga tampil "kode berubah" (jalur label QR)
    assert (rows[qr["id"]]["print_state"], rows[qr["id"]]["label_jenis"]) == ("kode_berubah", "qr"), rows[qr["id"]]
    r = await klien.post("/api/rfid/print-jobs/preview", headers=kepala_admin,
                         json={"roll_ids": [ka["id"], biasa["id"], kb["id"]]})
    pv = r.json()
    assert [(x["action"], x["code"]) for x in pv["rows"]] == [("retag", "kode_berubah"), ("new_epc", "tanpa_tag"),
                                                             ("retag", "kode_berubah")], pv
    assert (pv["retag"], pv["print_count"], pv["can_create"]) == (2, 3, True) and "text_reprint" not in pv
    assert pv["label_preview"]["epc_pending"] is True                     # label #1 = EPC BARU, bukan EPC lama
    # tanpa izin ganti tag (wms.approve) → baris kode berubah dilewati beralasan, tidak ada job
    rid = await peran_tanpa_acuan({"wms": ["view", "scan", "print"]}, label="Gudang Cetak K8")
    hdr = await sesi(await akun(rid))
    r = await klien.post("/api/rfid/print-jobs/preview", headers=hdr, json={"roll_ids": [ka["id"]]})
    assert (r.json()["can_create"], r.json()["rows"][0]["code"]) == (False, "butuh_izin_ganti_tag"), r.text
    r = await klien.post("/api/rfid/print-jobs", headers=hdr, json={"roll_ids": [ka["id"]]})
    assert r.status_code == 400 and "wms.approve" in r.text, r.text
    assert await db.rfid_print_jobs.count_documents({"items.roll_id": ka["id"]}) == 0
    # pemegang izin: roll kode berubah → SATU job ganti tag (urutan pilihan), roll lain → job tag biasa
    r = await klien.post("/api/rfid/print-jobs", headers=kepala_admin,
                         json={"roll_ids": [ka["id"], biasa["id"], kb["id"]], "source": "rfid_screen"})
    assert r.status_code == 200, r.text
    utama = r.json()
    assert [i["roll_id"] for i in utama["items"]] == [biasa["id"]] and utama["retag_job"]["item_count"] == 2
    ganti = await _job(db, utama["retag_job"]["id"])
    assert (ganti["kind"], ganti["source"], ganti["reason_code"]) == ("rfid_tag", "retag", "kode_berubah")
    assert [i["roll_id"] for i in ganti["items"]] == [ka["id"], kb["id"]]
    assert await db.rfid_print_jobs.count_documents({"kind": "text_reprint"}) == 0
    for it in ganti["items"]:
        old = tags[it["roll_id"]]
        assert it["epc"] != old["epc"] and it["label"]["sku"] == kode_baru
        assert (await db.rfid_tags.find_one({"id": old["id"]}))["status"] == "active"   # G1-B — sampai label keluar
    au = {a["entity_id"]: a async for a in db.audit_logs.find(
        {"action": {"$in": ["rfid_tags_replaced", "rfid_print_job_created"]}, "entity_id": {"$in": [utama["id"], ganti["id"]]}},
        {"_id": 0})}
    assert au[ganti["id"]]["action"] == "rfid_tags_replaced" and len(au[ganti["id"]]["after"]["rolls"]) == 2
    assert au[utama["id"]]["action"] == "rfid_print_job_created"
    # hanya roll kode berubah → jawaban = job ganti tag itu sendiri
    r = await klien.post("/api/rfid/print-jobs", headers=kepala_admin, json={"roll_ids": [kc["id"]]})
    assert r.status_code == 200, r.text
    assert (r.json()["source"], r.json()["kind"], r.json()["item_count"]) == ("retag", "rfid_tag", 1)
    assert r.json()["items"][0]["epc"] != tags[kc["id"]]["epc"]
    # label berkode baru terkonfirmasi tercetak → tanda "label mencetak kode lama" padam
    await _cetak_job(db, ganti["id"])
    for it in ganti["items"]:
        assert (await db.rfid_tags.find_one({"id": tags[it["roll_id"]]["id"]}))["retire_reason"] == "replaced:kode_berubah"
    for x in (ka, kb):
        assert "label_cetak_ulang" not in await db.inventory_rolls.find_one({"id": x["id"]}, {"_id": 0})
    # roll tanpa tag RFID (label QR): label teks/QR tanpa chip lewat jalur label QR — tidak ada tag yang lahir
    r = await klien.post("/api/rfid/print-jobs", headers=kepala_admin, json={"roll_ids": [qr["id"]], "kind": "qr_label"})
    assert r.status_code == 200, r.text
    jq = r.json()
    assert jq["kind"] == "qr_label" and jq["items"][0]["tag_id"] is None and jq["items"][0]["label"]["sku"] == kode_baru
    assert await db.rfid_tags.count_documents({"roll_id": qr["id"]}) == 0
    await rps.mark_printed(jq["id"], [KSC], "Uji K8")
    assert "label_cetak_ulang" not in await db.inventory_rolls.find_one({"id": qr["id"]}, {"_id": 0})


# ═══ 6 — daftar C5 & sesi verifikasi: tag yang sudah diganti tidak diharapkan; job semua-mati tidak tampil ═════════════
async def test_list_print_job_diganti_hilang_campuran_item_hidup(db):
    from services import rfid_print_service as rps
    wh = await gudang(db)
    satu = await job_rfid(db, wh, KSC, 1)
    tiga = await job_rfid(db, wh, KSC, 3)
    for j in (satu, tiga):
        await rps.mark_printed(j["id"], [KSC], "Uji K8")
    t = await _tugas_c5(wh)
    assert set(t) == {satu["id"], tiga["id"]} and t[tiga["id"]]["expected_count"] == 3
    it3 = (await _job(db, tiga["id"]))["items"]
    res = await rps.replace_tags([satu["items"][0]["roll_id"], it3[1]["roll_id"]], [KSC], "Uji K8", "damaged",
                                 "label lama dicabut, cetak ulang")
    assert res["job"]["id"] not in await _tugas_c5(wh)                     # masih antre → belum jadi tugas C5
    await _cetak_job(db, res["job"]["id"])
    assert (await _tugas_c5(wh)).pop(res["job"]["id"])["expected_count"] == 2
    t = await _tugas_c5(wh)
    del t[res["job"]["id"]]
    assert set(t) == {tiga["id"]}                                          # job 1 label yang tag-nya diganti hilang
    assert (t[tiga["id"]]["expected_count"], t[tiga["id"]]["subtitle"]) == (2, "2 label")
    assert await _job(db, satu["id"])                                      # data job TIDAK dihapus
    # sesi verifikasi hanya mengharapkan label yang tag-nya masih hidup; selesai bersih → job terverifikasi
    s = await rps.start_verify(tiga["id"], [KSC], "Admin")
    hidup = [it3[0]["epc"], it3[2]["epc"]]
    assert sorted(e["epc"] for e in s["expected"]) == sorted(hidup) and s["excluded_items"] == [it3[1]["item_id"]]
    await rps.scan_session(s["id"], hidup, [KSC], ["print_verify"], "device", "Operator", "dev_c5_k8")
    done = await rps.complete_verify(s["id"], [KSC])
    assert done["result"] == "clean"
    assert (await _job(db, tiga["id"]))["status"] == "verified"
    assert tiga["id"] not in await _tugas_c5(wh)
    # job ganti tag baru yang tercetak → satu tugas dengan 2 label
    t = await _tugas_c5(wh)
    assert set(t) == {res["job"]["id"]} and t[res["job"]["id"]]["expected_count"] == 2
    # job yang semua tag-nya mati tidak bisa dimulai verifikasinya
    with pytest.raises(HTTPException) as e:
        await rps.start_verify(satu["id"], [KSC], "Admin")
    assert e.value.status_code == 400


# ═══ 7 — LILYSA: 48 job @1 label → ganti tag massal 48 roll → daftar C5 memuat 1 tugas (job baru) saja ═══════════════
async def test_48_job_satu_label_ganti_tag_massal_satu_tugas_c5(db):
    from services import rfid_print_service as rps
    wh = await gudang(db)
    jobs = []
    for _ in range(48):
        j = await job_rfid(db, wh, KSC, 1)
        await rps.mark_printed(j["id"], [KSC], "Uji K8")
        jobs.append(j)
    assert set(await _tugas_c5(wh)) == {j["id"] for j in jobs}
    rolls = [j["items"][0]["roll_id"] for j in jobs]
    res = await rps.replace_tags(rolls, [KSC], "Uji K8", "print_issue", "LILYSA dicetak ulang per batch")
    assert res["job"]["item_count"] == 48 and [i["roll_id"] for i in res["job"]["items"]] == rolls
    await _cetak_job(db, res["job"]["id"])                                 # G1-B — tag lama pensiun saat label keluar
    t = await _tugas_c5(wh)
    assert list(t) == [res["job"]["id"]] and t[res["job"]["id"]]["expected_count"] == 48
    assert await db.rfid_print_jobs.count_documents({"warehouse_id": wh}) == 49   # job lama tetap tersimpan


async def test_job_mati_tidak_memakan_batas_daftar_c5(db):
    """Pola PRN-ERP M17: syarat daftar tidak boleh menghabiskan batas. Job yang semua tag-nya sudah diganti (lebih baru)
    tidak menyembunyikan tugas layak yang lebih tua walau batas daftar kecil."""
    from services import rfid_print_service as rps
    wh = await gudang(db)
    tua = await job_rfid(db, wh, KSC, 1)
    await rps.mark_printed(tua["id"], [KSC], "Uji K8")
    mati = []
    for _ in range(5):
        j = await job_rfid(db, wh, KSC, 1)
        await rps.mark_printed(j["id"], [KSC], "Uji K8")
        mati.append(j["items"][0]["roll_id"])
    res = await rps.replace_tags(mati, [KSC], "Uji K8", "damaged", "label rusak satu batch")
    await _cetak_job(db, res["job"]["id"])
    await db.rfid_print_jobs.update_one({"id": res["job"]["id"]}, {"$set": {"status": "verified"}})   # bukan yang diuji
    assert list(await _tugas_c5(wh, limit=1)) == [tua["id"]]


# ═══ 9 — pengendali 22 Des (kekhawatiran 4): cetak ulang TEKS roll ber-tag RFID hidup = ganti tag (R-T8a) ═══════════════
async def test_cetak_ulang_teks_roll_bertag_hidup_jadi_ganti_tag(db, klien, kepala_admin):
    from services import rfid_print_service as rps
    wh = await gudang(db)
    r = await roll(db, wh, KSC)
    t = await _tag_aktif(db, r)
    resp = await klien.post(f"/api/rfid/rolls/{r['id']}/reprint-label", headers=kepala_admin,
                            json={"reason_code": "text_damaged", "note": "teks label pudar kena air"})
    assert resp.status_code == 200, resp.text
    job = resp.json()
    assert (job["kind"], job["source"], job["reason_code"], job["item_count"]) == ("rfid_tag", "retag", "text_damaged", 1)
    it = job["items"][0]
    assert it["epc"] != t["epc"] and it["tag_born"] is True and "zpl" not in it          # EPC baru; tanpa ZPL ber-^RFW
    assert (await db.rfid_tags.find_one({"id": t["id"]}))["status"] == "active"           # G1-B — sampai label keluar
    assert await db.rfid_print_jobs.count_documents({"kind": "text_reprint", "items.roll_id": r["id"]}) == 0
    au = [a async for a in db.audit_logs.find({"entity_id": job["id"]}, {"_id": 0})]
    assert [a["action"] for a in au] == ["rfid_tags_replaced"] and au[0]["after"]["rolls"][0]["old_epc"] == t["epc"]
    # tag baru masih antre → cetak ulang lagi ditolak (pemeriksaan ganti tag), tidak ada job kedua
    again = await klien.post(f"/api/rfid/rolls/{r['id']}/reprint-label", headers=kepala_admin,
                             json={"reason_code": "text_damaged", "note": "teks label pudar kena air"})
    assert again.status_code == 409 and job["job_number"] in again.text, again.text
    await _cetak_job(db, job["id"])
    lama = await db.rfid_tags.find_one({"id": t["id"]}, {"_id": 0})
    assert (lama["status"], lama["retire_reason"], lama["replaced_by_tag_id"]) == \
        ("retired", "replaced:text_damaged", it["tag_id"])
    # G1-B (pemilik 23 Des) — roll tanpa tag RFID hidup tidak lagi ditolak: labelnya memuat tag baru
    bare = await roll(db, wh, KSC)
    resp = await klien.post(f"/api/rfid/rolls/{bare['id']}/reprint-label", headers=kepala_admin,
                            json={"reason_code": "text_lost", "note": "label hilang di rak"})
    assert resp.status_code == 200 and resp.json()["replaced"][0]["old_epc"] is None, resp.text
    # layanan langsung (pemanggil lain, mis. putusan "cetak ulang" item job teks lama): sama — ganti tag
    r2 = await roll(db, wh, KSC)
    t2 = await _tag_aktif(db, r2)
    out = await rps.create_text_reprint_job(r2["id"], [KSC], "Uji K8", "other", "cetak ulang label lama")
    assert out["kind"] == "rfid_tag" and out["replaced"][0]["old_epc"] == t2["epc"]


# ═══ 10 — pengendali 22 Des (kekhawatiran 3): daftar roll ber-tag hidup untuk ganti tag massal (cakupan PT & lokasi) ══════
async def test_retag_candidates_cakupan_saring_dan_lokasi(db, klien, kepala_admin, akun, sesi, monkeypatch):
    from services import location_scope
    wh_a, wh_b = await gudang(db), await gudang(db)
    nama = "LILYSA K8 " + uid("p")[-4:]
    pid = uid("prod")
    await db.products.insert_one({"id": pid, "sku": "LIL-K8-" + pid[-4:], "name": nama, "status": "active"})
    lil = [await roll(db, wh_a, KSC, product_id=pid, dye_lot=f"LOT-K8-{i}") for i in range(3)]   # lot di kain
    for x in lil:
        await _tag_aktif(db, x)
    lain = await roll(db, wh_a, KSC)                                      # produk lain (tidak cocok pencarian)
    await _tag_aktif(db, lain)
    tanpa = await roll(db, wh_a, KSC, product_id=pid)                     # tanpa tag → bukan calon
    basi = await roll(db, wh_a, KSC, product_id=pid, rfid_tag_id="rtag_k8_mati")   # tautan tag tidak hidup
    jual = await roll(db, wh_a, KSC, product_id=pid, status="sold", length_remaining=0)
    await _tag_aktif(db, jual)
    pt_lain = await roll(db, wh_a, KANDA, product_id=pid)
    await _tag_aktif(db, pt_lain)
    di_b = await roll(db, wh_b, KSC, product_id=pid)
    await _tag_aktif(db, di_b)
    await db.inventory_rolls.update_one({"id": lil[2]["id"]}, {"$set": {"active_movement": {"id": "mv_k8b",
                                                                                            "number": "TRF-K8B"}}})
    r = await klien.get("/api/rfid/retag-candidates", headers=kepala_admin, params={"q": nama[:-1].lower()})
    assert r.status_code == 200, r.text
    ids = {x["id"]: x for x in r.json()["rolls"]}
    assert set(ids) == {*(x["id"] for x in lil), di_b["id"]}, ids          # hidup, stok fisik, PT terpilih saja
    row = ids[lil[0]["id"]]
    assert (row["product_name"], row["lot"], row["tag_status"], row["blocked"]) == (nama, "LOT-K8-0", "active", None)
    assert len(row["epc_tail"]) == 8 and row["warehouse_name"]
    assert ids[lil[2]["id"]]["blocked"]["code"] == "bergerak"
    r = await klien.get("/api/rfid/retag-candidates", headers=kepala_admin, params={"q": nama, "warehouse_id": wh_b})
    assert [x["id"] for x in r.json()["rolls"]] == [di_b["id"]]
    r = await klien.get("/api/rfid/retag-candidates", headers=kepala_admin, params={"q": "LOT-K8-1"})
    assert [x["id"] for x in r.json()["rolls"]] == [lil[1]["id"]]
    for x in (tanpa, basi, jual, pt_lain, lain):
        assert x["id"] not in ids
    # izin: tanpa wms.approve → 403
    staf = await sesi(await akun("warehouse"))
    assert (await klien.get("/api/rfid/retag-candidates", headers=staf)).status_code == 403
    # lokasi tugas (petugas BERPAGAR — kategori kerja gudang — ber-izin approve): hanya gudang tugasnya; gudang lain → 403;
    # ganti tag massal roll gudang lain ditolak `di_luar_cakupan`

    async def _nyala():
        return True
    monkeypatch.setattr(location_scope, "enforced", _nyala)
    rr = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Petugas Gudang Setuju K8", "base_role": "warehouse", "description": "peran uji",
        "permissions": {"wms": ["view", "scan", "print", "approve"]}})
    assert rr.status_code == 200, rr.text
    adm = await akun((rr.json().get("role") or rr.json())["id"])
    await db.users.update_one({"id": adm["id"]}, {"$set": {"location_warehouse_ids": [wh_a]}})
    from role_registry import category_of
    assert category_of(adm["role"]) == location_scope.SCOPED_CATEGORY
    h = await sesi(await db.users.find_one({"id": adm["id"]}, {"_id": 0}))
    r = await klien.get("/api/rfid/retag-candidates", headers=h, params={"q": nama})
    # G3-A — orang gudang bekerja per gudang: roll PT lain di gudang tugasnya ikut tampil, gudang lain tetap tidak
    assert r.status_code == 200 and {x["id"] for x in r.json()["rolls"]} == {*(x["id"] for x in lil), pt_lain["id"]}, r.text
    assert (await klien.get("/api/rfid/retag-candidates", headers=h, params={"warehouse_id": wh_b})).status_code == 403
    r = await klien.post("/api/rfid/rolls/replace-tag", headers=h,
                         json={"roll_ids": [di_b["id"]], "reason_code": "print_issue", "note": "cetak ulang per batch"})
    assert r.status_code == 403 and "lokasi tugas" in r.text, r.text
    r = await klien.post("/api/rfid/rolls/replace-tag/preview", headers=h, json={"roll_ids": [di_b["id"]]})
    assert r.json()["can_create"] is False and di_b["roll_no"] not in r.text
    # satu permintaan dari daftar = SATU job untuk semua roll pilihan (yang bergerak ditolak beralasan)
    r = await klien.post("/api/rfid/rolls/replace-tag", headers=h,
                         json={"roll_ids": [x["id"] for x in lil], "reason_code": "print_issue",
                               "note": "LILYSA dicetak ulang per batch"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert [i["roll_id"] for i in out["job"]["items"]] == [lil[0]["id"], lil[1]["id"]]
    assert [(d["roll_id"], d["code"]) for d in out["ditolak"]] == [(lil[2]["id"], "bergerak")]


# ═══ 11 — tinjauan Task 8: kompensasi TIDAK menghidupkan tag lama bila roll sudah memegang tag lain (permintaan tumpang) ══
async def _tag_tumpang(db, roll_id, wh):
    """Permintaan lain (B) yang menang: roll diberi tag hidup baru di sela pembuatan job ganti tag (A)."""
    from services import rfid_service
    tid, epc = uid("rtagB"), rfid_service.generate_epc()
    await db.rfid_tags.insert_one({"id": tid, "epc": epc, "status": "pending_print", "roll_id": roll_id,
                                   "owner_entity_id": KSC, "warehouse_id": wh, "epc_source": "system"})
    await db.inventory_rolls.update_one({"id": roll_id}, {"$set": {"rfid_tag_id": tid, "rfid_epc": epc}})
    return tid


async def _hidup(db, roll_id):
    return sorted([t["id"] async for t in db.rfid_tags.find(
        {"roll_id": roll_id, "status": {"$in": ["active", "pending_print"]}}, {"_id": 0, "id": 1})])


async def test_label_pengganti_kalah_dari_tag_lain_yang_menang(db, monkeypatch):
    """G1-B — dulu: kompensasi tidak menghidupkan tag lama bila roll sudah memegang tag lain. Kini tag lama tidak pernah
    dipensiunkan di muka; yang dijaga: calon pengganti tidak pernah merebut roll yang sudah memegang tag lain."""
    from fastapi import HTTPException as HE
    from services import rfid_print_service as rps
    from services import rfid_service
    wh = await gudang(db)
    # (a) roll diberi tag lain (alat pindai) sesudah printer MEMULAI label pengganti → label dibuang, tag B tetap berlaku
    a = await roll(db, wh, KSC)
    ta = await _tag_aktif(db, a)
    job = (await rps.replace_tags([a["id"]], [KSC], "Uji K8", "damaged", "label rusak satu batch"))["job"]
    it = job["items"][0]
    await rfid_service.retire_tag(ta["id"], [KSC])
    b_id = await _tag_tumpang(db, a["id"], wh)
    await db.rfid_print_jobs.update_one({"id": job["id"]}, {"$set": {"items.0.status": "confirmed",
                                                                    "items.0.effects": "pending"}})
    await rps.apply_item_effects(job["id"])
    assert (await db.rfid_tags.find_one({"id": it["tag_id"]}))["retire_reason"] == "replacement_stale"
    assert (await db.inventory_rolls.find_one({"id": a["id"]}))["rfid_tag_id"] == b_id
    assert await _hidup(db, a["id"]) == [b_id]                            # satu identitas hidup
    # (b) roll dilewati saat job dibuat karena permintaan lain menang → roll lain tetap jadi job
    b, c = await roll(db, wh, KSC), await roll(db, wh, KSC)
    tb, tc = await _tag_aktif(db, b), await _tag_aktif(db, c)
    asli_enc = rfid_service.encode_tag

    async def _balapan(roll_id, *args, **kw):
        if roll_id == b["id"]:
            raise HE(status_code=409, detail="Tag lama roll ini baru saja berubah — muat ulang.")
        return await asli_enc(roll_id, *args, **kw)
    monkeypatch.setattr(rfid_service, "encode_tag", _balapan)
    res = await rps.replace_tags([b["id"], c["id"]], [KSC], "Uji K8", "damaged", "label rusak satu batch")
    monkeypatch.setattr(rfid_service, "encode_tag", asli_enc)
    assert [i["roll_id"] for i in res["job"]["items"]] == [c["id"]]
    assert [(d["roll_id"], d["code"]) for d in res["ditolak"]] == [(b["id"], "di_antrean")]
    await _cetak_job(db, res["job"]["id"])
    assert await _hidup(db, b["id"]) == [tb["id"]]
    assert (await db.rfid_tags.find_one({"id": tc["id"]}))["status"] == "retired"   # c diganti normal


async def test_galat_di_tengah_penukaran_dilanjutkan_sampai_tuntas(db, monkeypatch):
    """G1-B — galat saat tag lama roll ke-k dipensiunkan (label sudah terkonfirmasi): tidak ada roll tanpa identitas, dan
    sapuan berikutnya menuntaskan sisanya tanpa cetak ulang."""
    from services import rfid_print_service as rps
    wh = await gudang(db)
    rolls = [await roll(db, wh, KSC) for _ in range(3)]
    tags = [await _tag_aktif(db, r) for r in rolls]
    job = (await rps.replace_tags([r["id"] for r in rolls], [KSC], "Uji K8", "damaged", "label rusak satu batch"))["job"]
    await db.rfid_print_jobs.update_one({"id": job["id"]}, {"$set": {
        **{f"items.{i}.status": "confirmed" for i in range(3)}, **{f"items.{i}.effects": "pending" for i in range(3)}}})
    asli = rps._retire_live_tag
    hit = {"n": 0}

    async def _galat_kedua(*args, **kw):
        hit["n"] += 1
        if hit["n"] == 2:
            raise RuntimeError("uji: basis data putus di roll ke-2")
        return await asli(*args, **kw)
    monkeypatch.setattr(rps, "_retire_live_tag", _galat_kedua)
    with pytest.raises(RuntimeError):
        await rps.apply_item_effects(job["id"])
    monkeypatch.setattr(rps, "_retire_live_tag", asli)
    for r in rolls:                                                       # semua roll tetap beridentitas AKTIF
        cur = await db.inventory_rolls.find_one({"id": r["id"]})
        assert (await db.rfid_tags.find_one({"id": cur["rfid_tag_id"]}))["status"] == "active"
    await rps.recover_pending_effects(wh)
    baru = {i["roll_id"]: i["tag_id"] for i in job["items"]}
    for r, t in zip(rolls, tags):
        assert (await db.rfid_tags.find_one({"id": t["id"]}))["status"] == "retired"
        assert await _hidup(db, r["id"]) == [baru[r["id"]]]


async def test_job_teks_lama_terbuka_menghalangi_ganti_tag(db):
    from services import rfid_print_plan as plan
    from services import rfid_print_service as rps
    wh = await gudang(db)
    r = await roll(db, wh, KSC)
    t = await _tag_aktif(db, r)
    await db.rfid_print_jobs.insert_one({"id": uid("rpj"), "kind": "text_reprint", "status": "queued", "job_number": "PJ-TEKS-K8",
                                         "warehouse_id": wh, "owner_entity_id": KSC,
                                         "items": [{"item_id": uid("rpi"), "roll_id": r["id"], "tag_id": None,
                                                    "display_tag_id": t["id"], "epc": t["epc"], "status": "pending"}]})
    with pytest.raises(HTTPException) as e:
        await rps.replace_tags([r["id"]], [KSC], "Uji K8", "damaged", "label rusak satu batch")
    assert e.value.status_code == 409 and "PJ-TEKS-K8" in str(e.value.detail)
    assert (await db.rfid_tags.find_one({"id": t["id"]}))["status"] == "active"
    pv = await plan.preview_retag([r["id"]], [KSC])
    assert pv["can_create"] is False and pv["rows"][0]["code"] == "di_antrean"
    cand = await plan.retag_candidates([KSC], wh)
    row = next(x for x in cand["rolls"] if x["id"] == r["id"])
    assert row["blocked"]["code"] == "di_antrean" and "PJ-TEKS-K8" in row["blocked"]["reason"]


async def test_retag_candidates_truncated_sesudah_saring_tautan_basi(db):
    """Batas daftar dihitung SESUDAH tautan basi disaring: 2 roll bertag hidup + roll ber-tautan basi yang urut lebih
    dulu, batas 2 → keduanya tampil, tidak terpotong; roll ke-3 bertag hidup → terpotong."""
    from services import rfid_print_plan as plan
    wh = await gudang(db)
    basi = await roll(db, wh, KSC, roll_no="RL-K8T-001", rfid_tag_id="rtag_k8t_mati")
    x2, x3 = await roll(db, wh, KSC, roll_no="RL-K8T-002"), await roll(db, wh, KSC, roll_no="RL-K8T-003")
    for x in (x2, x3):
        await _tag_aktif(db, x)
    out = await plan.retag_candidates([KSC], wh, "RL-K8T", limit=2)
    assert [r["id"] for r in out["rolls"]] == [x2["id"], x3["id"]] and out["truncated"] is False, out
    assert basi["id"] not in {r["id"] for r in out["rolls"]}
    x4 = await roll(db, wh, KSC, roll_no="RL-K8T-004")
    await _tag_aktif(db, x4)
    out = await plan.retag_candidates([KSC], wh, "RL-K8T", limit=2)
    assert [r["id"] for r in out["rolls"]] == [x2["id"], x3["id"]] and out["truncated"] is True
