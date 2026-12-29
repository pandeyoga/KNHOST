"""BSK-T10 — penghapusan barang BS: ajukan, persetujuan (izin + kontrol dua orang), tag RFID pensiun, beban bila masih
bernilai (spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §6.5, §9, §10, §11, §14; standar posting
`docs/blueprint/02_STANDAR.md` §1).

Barang fixture lewat `pembantu_bsk` (`karung` = karung stok lama bernilai 0; `roll` = roll ber-grade pilihan, nilai
buku = sisa × `unit_cost`). PT seed `ent_ksc`. "Hari ini" = `pembantu_bsk.HARI` (disuntik lewat `hari_ini` pada uji tingkat
layanan; uji HTTP membukukan pada `tanggal_buku()` dan tidak memeriksa tanggal jurnal). Angka harapan dihitung tangan di
komentar tiap uji.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException

from pembantu import AKTOR_UJI
from pembantu_bsk import HARI, PERIODE, karung, roll, tag_aktif, uid

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
URL = "/api/bs/penghapusan"
PANEL = "/api/finance/posting-failures"
ALASAN = "Karung BS sudah lapuk dan tidak laku dijual"
ROOT = Path(__file__).resolve().parents[2]


def _berubah(nomor: str) -> dict:
    return {"code": "BARANG_BERUBAH",
            "message": f"{nomor} sudah berubah (dijual, dipindah, atau diproses) — muat ulang."}


async def _ajukan(barang, *, actor=AKTOR_UJI, entity_id=KSC, kunci="", alasan=ALASAN):
    from services import bs_penghapusan
    return await bs_penghapusan.ajukan(entity_id=entity_id, roll_ids=[b["id"] for b in barang], alasan=alasan,
                                       actor=actor, kunci=kunci or uid("k"), hari_ini=HARI)


async def _putuskan(did: str, *, setuju: bool = True, alasan: str = "", actor=AKTOR_UJI):
    from services import bs_penghapusan
    return await bs_penghapusan.putuskan(did, setuju=setuju, alasan=alasan, actor=actor, hari_ini=HARI)


def _isi(barang, kunci: str = "", alasan: str = ALASAN) -> dict:
    return {"roll_ids": [b["id"] for b in barang], "alasan": alasan, "kunci": kunci or uid("k")}


async def _jurnal(db, did: str) -> list:
    return await db.journal_entries.find({"source_type": "bs_penghapusan", "source_id": did,
                                          "status": {"$ne": "void"}}, {"_id": 0}).to_list(10)


def _baris(je) -> set:
    return {(ln["account_code"], round(ln["debit"], 2), round(ln["credit"], 2)) for ln in je["lines"]}


async def _roll(db, rid: str) -> dict:
    return await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})


async def _dok(db, did: str) -> dict:
    return await db.bs_penghapusan.find_one({"id": did}, {"_id": 0})


async def _mutasi(db, did: str) -> list:
    return await db.inventory_movements.find({"ref_id": did}, {"_id": 0}).to_list(20)


# ═══ U1 — ajukan: dokumen menunggu, barang ditahan, hilang dari "Tersedia" ═══════════════════════════════════════════
async def test_BSK10_U1_ajukan(db, klien, kepala_admin):
    krg = await karung(db, KSC)   # 25,5 kg + 30 kg, karung stok lama selalu bernilai 0
    kunci = uid("k")
    r = await klien.post(URL, headers=kepala_admin, json=_isi(krg, kunci))
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["id"], j["status"], j["total_nilai"], j["jumlah_barang"], j["dua_orang"]) == (
        f"hbs_{kunci}", "menunggu", 0.0, 2, False)
    assert j["number"].startswith("KSC/HBS-") and j["alasan"] == ALASAN and j["pt"]
    assert [(i["roll_id"], i["status_sebelum"], i["qty"], i["unit"], i["bentuk"], i["nilai"]) for i in j["items"]] == [
        (krg[0]["id"], "available", 25.5, "kg", "karung", 0.0), (krg[1]["id"], "available", 30.0, "kg", "karung", 0.0)]
    doc = await _dok(db, j["id"])
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    assert doc["diajukan_oleh"]["id"] == adm["id"] and doc["diajukan_pada"] and doc["kunci"] == kunci
    pot = doc["kontrol_potret"]
    assert (pot["aksi"], pot["dua_orang"], pot["nominal"]) == ("hapus_bs", False, 0.0)
    for k in krg:
        rr = await _roll(db, k["id"])
        assert (rr["status"], rr["bs_hapus_id"], rr["length_remaining"]) == ("hold", j["id"], k["length_remaining"])
        akhir = rr["status_history"][-1]
        assert (akhir["status"], akhir["from"]) == ("hold", "available")
    # Stok BS: tidak lagi "Tersedia" (tidak bisa dijual), tampil "Menunggu hapus".
    for keadaan, ada in (("tersedia", False), ("menunggu_hapus", True)):
        s = await klien.get("/api/bs/stok", headers=kepala_admin,
                            params={"keadaan": keadaan, "bentuk": "karung", "q": krg[0]["roll_no"], "page_size": 200})
        assert s.status_code == 200, s.text
        assert (krg[0]["id"] in [x["id"] for x in s.json()["items"]]) is ada, keadaan
    d = await klien.get(f"{URL}/{j['id']}", headers=kepala_admin)
    assert d.status_code == 200, d.text
    assert [i["roll_id"] for i in d.json()["items"]] == [k["id"] for k in krg] and d.json()["items"][0]["produk"]
    lst = await klien.get(URL, headers=kepala_admin, params={"status": "menunggu", "page_size": 200})
    assert lst.status_code == 200, lst.text
    assert {"items", "total", "page", "page_size", "has_more"} <= set(lst.json())
    assert j["id"] in [x["id"] for x in lst.json()["items"]]
    assert all(x["status"] == "menunggu" for x in lst.json()["items"])


async def test_BSK10_U1b_periksa_ajukan_tanpa_tulisan(db):
    bs = await roll(db, KSC, "BS", 10, 0.0)
    a = await roll(db, KSC, "A", 10, 0.0)
    dipesan = await roll(db, KSC, "BS", 10, 0.0, status="reserved")
    sebagian = await roll(db, KSC, "BS", 10, 0.0, length_reserved=3)
    habis = await roll(db, KSC, "BS", 10, 0.0, status="consumed")
    lain = await roll(db, KANDA, "BS", 10, 0.0)
    pesan_pesan = "Roll {} sedang dipesan atau dipindah — lepas dulu sebelum diproses."
    kasus = [(a, 409, {"code": "BUKAN_BS", "message": f"{a['roll_no']} bukan barang BS — turunkan ke BS dulu."}),
             (dipesan, 409, {"code": "ROLL_DIPESAN", "message": pesan_pesan.format(dipesan["roll_no"])}),
             (sebagian, 409, {"code": "ROLL_DIPESAN", "message": pesan_pesan.format(sebagian["roll_no"])}),
             (habis, 409, _berubah(habis["roll_no"])),
             (lain, 404, {"code": "ROLL_TIDAK_DITEMUKAN", "message": "Roll tidak ditemukan."})]
    for x, kode_http, detail in kasus:
        kunci = uid("k")
        with pytest.raises(HTTPException) as e:
            await _ajukan([bs, x], kunci=kunci)
        assert (e.value.status_code, e.value.detail) == (kode_http, detail)
        assert await _dok(db, f"hbs_{kunci}") is None
        rr = await _roll(db, bs["id"])
        assert rr["status"] == "available" and "bs_hapus_id" not in rr and not rr.get("status_history")
    with pytest.raises(HTTPException) as e:
        await _ajukan([bs], alasan="ok")
    assert (e.value.status_code, e.value.detail["code"]) == (400, "ALASAN_WAJIB")
    # Barang yang sudah diajukan tidak bisa diajukan lagi; kunci yang sama untuk barang lain → KUNCI_BENTROK.
    kunci = uid("k")
    await _ajukan([bs], kunci=kunci)
    with pytest.raises(HTTPException) as e:
        await _ajukan([bs])
    assert (e.value.status_code, e.value.detail["code"]) == (409, "BARANG_BERUBAH") and "sedang diajukan untuk dihapus" in e.value.detail["message"]   # PP-06
    lagi = await roll(db, KSC, "BS", 5, 0.0)
    with pytest.raises(HTTPException) as e:
        await _ajukan([lagi], kunci=kunci)
    assert (e.value.status_code, e.value.detail["code"]) == (409, "KUNCI_BENTROK")
    assert (await _roll(db, lagi["id"]))["status"] == "available"


# ═══ U2 — setujui barang bernilai 0: habis, tag pensiun, tanpa jurnal ════════════════════════════════════════════════
async def test_BSK10_U2_setujui_nilai_nol(db, klien, kepala_admin, sesi):
    krg = await karung(db, KSC)
    tag = await tag_aktif(db, krg[0])   # karung kedua tanpa tag: persetujuan tidak boleh gagal karenanya
    r = await klien.post(URL, headers=kepala_admin, json=_isi(krg))
    assert r.status_code == 200, r.text
    did = r.json()["id"]
    mgr = await db.users.find_one({"email": "manager@kainnusantara.id"}, {"_id": 0})
    p = await klien.post(f"{URL}/{did}/putuskan", headers=await sesi(mgr["email"]), json={"setuju": True, "alasan": ""})
    assert p.status_code == 200, p.text
    j = p.json()
    assert (j["status"], j["gl_status"], j["diputus_oleh"]["id"]) == ("selesai", "not_required", mgr["id"])
    assert [i["hasil"] for i in j["items"]] == ["dihapus", "dihapus"]
    for k in krg:
        rr = await _roll(db, k["id"])
        assert (rr["status"], rr["length_remaining"], rr["bs_hapus_id"]) == ("consumed", 0, did)
        akhir = rr["status_history"][-1]
        assert (akhir["status"], akhir["from"], akhir["action"]) == ("consumed", "hold", "bs_dihapus")
    t = await db.rfid_tags.find_one({"id": tag}, {"_id": 0})
    assert (t["status"], t["retire_reason"]) == ("retired", "bs_dihapus")
    assert await _jurnal(db, did) == []
    mv = await _mutasi(db, did)
    # Satu mutasi keluar per karung sebesar beratnya (25,5 kg dan 30 kg).
    assert sorted((m["roll_id"], m["movement_type"], m["direction"], m["quantity"]) for m in mv) == sorted(
        [(k["id"], "bs_dihapus", "out", k["length_remaining"]) for k in krg])


# ═══ U3 — barang bernilai: satu jurnal beban penghapusan; diputus dua kali → 409 ═════════════════════════════════════
async def test_BSK10_U3_bernilai(db):
    x = await roll(db, KSC, "BS", 10, 10_000.0)   # 10 yd × Rp 10.000 = Rp 100.000
    doc = await _ajukan([x])
    assert (doc["total_nilai"], doc["items"][0]["nilai"], doc["kontrol_potret"]["nominal"]) == (
        100_000.0, 100_000.0, 100_000.0)
    hasil = await _putuskan(doc["id"])
    assert (hasil["status"], hasil["gl_status"], hasil["tanggal"]) == ("selesai", "posted", HARI)
    (je,) = await _jurnal(db, doc["id"])
    assert (je["date"], je["entity_id"]) == (HARI, KSC)
    assert _baris(je) == {("5-9500", 100_000.0, 0.0), ("1-1300", 0.0, 100_000.0)}
    assert hasil["journal_entry_id"] == je["id"] and hasil["journal_entry_ids"] == [je["id"]]
    assert hasil["nilai_dihapus"] == 100_000.0
    rr = await _roll(db, x["id"])
    assert (rr["status"], rr["length_remaining"]) == ("consumed", 0)
    for setuju, alasan in ((True, ""), (False, "Batal saja, masih bisa dijual")):
        with pytest.raises(HTTPException) as e:
            await _putuskan(doc["id"], setuju=setuju, alasan=alasan)
        assert (e.value.status_code, e.value.detail) == (409, {
            "code": "PENGHAPUSAN_SUDAH_DIPUTUS", "message": "Pengajuan ini sudah diputus oleh Budi Santoso. Muat ulang "
                                                           "daftar."})
    assert len(await _jurnal(db, doc["id"])) == 1 and len(await _mutasi(db, doc["id"])) == 1


# ═══ U4 — barang berubah di antara ajukan dan setujui → 409 tanpa tulisan sebagian ═══════════════════════════════════
async def test_BSK10_U4_barang_berubah(db):
    from services import roll_state
    a = await roll(db, KSC, "BS", 10, 10_000.0)
    b = await roll(db, KSC, "BS", 20, 5_000.0)
    doc = await _ajukan([a, b])
    await roll_state.transition(b["id"], "available", from_="hold", reason="uji BSK10: dilepas di luar penghapusan")
    with pytest.raises(HTTPException) as e:
        await _putuskan(doc["id"])
    assert (e.value.status_code, e.value.detail) == (409, _berubah(b["roll_no"]))
    d = await _dok(db, doc["id"])
    assert (d["status"], d["gl_status"], d["diputus_pada"]) == ("menunggu", "pending", "")
    ra = await _roll(db, a["id"])
    assert (ra["status"], ra["bs_hapus_id"], ra["length_remaining"]) == ("hold", doc["id"], 10)
    assert await _mutasi(db, doc["id"]) == [] and await _jurnal(db, doc["id"]) == []
    # Nilai barang yang ditahan berubah di sela (10 × 10.000 → 10 × 4.000) → juga BARANG_BERUBAH.
    c = await roll(db, KSC, "BS", 10, 10_000.0)
    doc2 = await _ajukan([c])
    await db.inventory_rolls.update_one({"id": c["id"]}, {"$set": {"unit_cost": 4_000.0, "base_unit_cost": 4_000.0}})
    with pytest.raises(HTTPException) as e:
        await _putuskan(doc2["id"])
    assert (e.value.status_code, e.value.detail) == (409, _berubah(c["roll_no"]))
    assert (await _dok(db, doc2["id"]))["status"] == "menunggu" and await _jurnal(db, doc2["id"]) == []
    # Tolak: barang yang masih ditahan kembali ke status asal; penanda pada barang yang sudah lepas dibersihkan.
    t = await _putuskan(doc["id"], setuju=False, alasan="Roll B sudah dipakai, ajukan ulang")
    assert t["status"] == "ditolak"
    for x in (a, b):
        rr = await _roll(db, x["id"])
        assert rr["status"] == "available" and "bs_hapus_id" not in rr


async def test_BSK10_U4b_berubah_sesudah_disetujui(db, monkeypatch):
    """Barang berubah di sela PERIKSA dan tulisannya (balapan sempit): yang sudah dikonsumsi tetap, barang yang kalah
    dicatat `berubah` dan dikembalikan, jurnal = nilai barang yang benar-benar keluar."""
    from services import roll_state
    a = await roll(db, KSC, "BS", 10, 10_000.0)   # 10 × 10.000 = 100.000
    b = await roll(db, KSC, "BS", 20, 5_000.0)    # 20 × 5.000 = 100.000
    doc = await _ajukan([a, b])
    asli = roll_state.transition

    async def _sela(rid, to, **kw):
        if to == "consumed" and rid == b["id"]:
            await asli(rid, "available", from_="hold", reason="uji BSK10: dijual di sela")
        return await asli(rid, to, **kw)
    monkeypatch.setattr(roll_state, "transition", _sela)
    hasil = await _putuskan(doc["id"])
    assert (hasil["status"], hasil["gl_status"]) == ("selesai", "posted")
    assert [i["hasil"] for i in hasil["items"]] == ["dihapus", "berubah"]
    (je,) = await _jurnal(db, doc["id"])
    assert _baris(je) == {("5-9500", 100_000.0, 0.0), ("1-1300", 0.0, 100_000.0)}   # hanya A
    assert hasil["nilai_dihapus"] == 100_000.0
    rb = await _roll(db, b["id"])
    assert (rb["status"], rb["length_remaining"]) == ("available", 20) and "bs_hapus_id" not in rb
    assert [m["roll_id"] for m in await _mutasi(db, doc["id"])] == [a["id"]]


# ═══ U5 — tolak: alasan wajib, barang kembali ke status asal ═════════════════════════════════════════════════════════
async def test_BSK10_U5_tolak(db, klien, kepala_admin):
    a = await roll(db, KSC, "BS", 10, 0.0)
    rusak = await roll(db, KSC, "BS", 8, 0.0, status="damaged")
    r = await klien.post(URL, headers=kepala_admin, json=_isi([a, rusak]))
    assert r.status_code == 200, r.text
    did = r.json()["id"]
    assert [i["status_sebelum"] for i in r.json()["items"]] == ["available", "damaged"]
    p = await klien.post(f"{URL}/{did}/putuskan", headers=kepala_admin, json={"setuju": False, "alasan": ""})
    assert p.status_code == 400 and p.json()["detail"]["code"] == "ALASAN_WAJIB", p.text
    assert (await _dok(db, did))["status"] == "menunggu"
    assert (await _roll(db, a["id"]))["status"] == "hold"
    p = await klien.post(f"{URL}/{did}/putuskan", headers=kepala_admin,
                         json={"setuju": False, "alasan": "Masih bisa dijual ke pengepul"})
    assert p.status_code == 200, p.text
    j = p.json()
    assert (j["status"], j["alasan_putusan"], j["gl_status"]) == ("ditolak", "Masih bisa dijual ke pengepul",
                                                                  "not_required")
    for x, asal in ((a, "available"), (rusak, "damaged")):
        rr = await _roll(db, x["id"])
        assert rr["status"] == asal and "bs_hapus_id" not in rr and rr["length_remaining"] == x["length_remaining"]
        akhir = rr["status_history"][-1]
        assert (akhir["status"], akhir["from"]) == (asal, "hold")
    assert await _mutasi(db, did) == [] and await _jurnal(db, did) == []
    p = await klien.post(f"{URL}/{did}/putuskan", headers=kepala_admin, json={"setuju": True})
    assert p.status_code == 409 and p.json()["detail"]["code"] == "PENGHAPUSAN_SUDAH_DIPUTUS", p.text


# ═══ U6 — kontrol dua orang `hapus_bs` ══════════════════════════════════════════════════════════════════════════════
async def test_BSK10_U6_dua_orang(db, klien, kepala_admin, akun, sesi):
    from services.dual_control import pesan_tolak
    kunci_cfg = "kontrol.hapus_bs.min_orang"
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": kunci_cfg, "value": "2", "scope_type": "entity", "scope_id": KSC, "reason": "uji BSK10 dua orang"}]})
    assert r.status_code == 200, r.text
    try:
        h1, h2 = await sesi(await akun("manager")), await sesi(await akun("manager"))
        x = await roll(db, KSC, "BS", 10, 10_000.0)
        a = await klien.post(URL, headers=h1, json=_isi([x]))
        assert a.status_code == 200, a.text
        did = a.json()["id"]
        assert a.json()["dua_orang"] is True
        p = await klien.post(f"{URL}/{did}/putuskan", headers=h1, json={"setuju": True})
        assert p.status_code == 403 and p.json()["detail"] == pesan_tolak("hapus_bs"), p.text
        assert (await _dok(db, did))["status"] == "menunggu" and (await _roll(db, x["id"]))["status"] == "hold"
        p = await klien.post(f"{URL}/{did}/putuskan", headers=h2, json={"setuju": True})
        assert p.status_code == 200, p.text
        assert p.json()["status"] == "selesai" and len(await _jurnal(db, did)) == 1
    finally:
        r = await klien.post("/api/config/values/clear", headers=kepala_admin, json={
            "key": kunci_cfg, "scope_type": "entity", "scope_id": KSC, "reason": "pulihkan uji BSK10"})
        assert r.status_code == 200, r.text


# ═══ U7 — antrean Pusat Persetujuan ═════════════════════════════════════════════════════════════════════════════════
async def test_BSK10_U7_antrean(db, klien, kepala_admin):
    from services import approval_backlog_service as abl
    x = await roll(db, KANDA, "BS", 10, 10_000.0)
    doc = await _ajukan([x], entity_id=KANDA)
    r = await klien.get("/api/approvals/backlog", headers=kepala_admin, params={"entity_id": KANDA})
    assert r.status_code == 200, r.text
    baris = next(b for b in r.json()["all_items"] if b["key"] == "bs_hapus")
    assert (baris["count"], baris["label"], baris["view"]) == (1, "Penghapusan BS menunggu persetujuan", "stock-bs")
    assert baris["preset"] == {"bagian": "penghapusan", "status": "menunggu"}
    tua = [o for o in await abl.oldest(KANDA, limit=1000) if o["key"] == "bs_hapus"]
    assert [(o["id"], o["number"], o["title"]) for o in tua] == [(doc["id"], doc["number"], ALASAN)]


def test_BSK10_U7b_penjaga_antrean():
    """INV-APPR-01 (`verify_approval_queues.py`, invarian tanpa basis data A/D/E/G): pintu Putuskan terklasifikasi ke
    antrean `bs_hapus`, antrean punya jenis `bs_penghapusan`, layar `stock-bs` dirender, koleksi disebut kode — tidak
    ada pelanggaran yang menyangkut Barang BS. (Penjaga utuhnya merah di garis dasar oleh 11 pintu lain — bukan topik ini;
    lihat laporan.) Juga INV-HOME-01 (`verify_home_kpi.EXPECT`) dan kelompok nominal papan (`PAPAN_SETUJU`)."""
    sys.path.insert(0, str(ROOT / "scripts" / "guardrails"))
    import verify_approval_queues as vaq
    import verify_home_kpi as vhk
    from nominal_registry import PAPAN_SETUJU
    pintu = "bs.py::/api/bs/penghapusan/{doc_id}/putuskan"
    assert pintu in vaq.doors_from_code() and vaq.DOOR_QUEUE[pintu] == "bs_hapus"
    queues = vaq.queues_from_backend()
    g = vaq.Guard("INV-APPR-01", "uji BSK10")
    vaq.check_doors(g, vaq.doors_from_code(), vaq.DOOR_QUEUE, vaq.DOOR_EXEMPT, {q[0] for q in queues},
                    vaq.DOOR_DESK_QUEUE, vaq.desk_queue_keys())
    vaq.check_kinds(g, {q[0] for q in queues}, vaq.kinds_from_backend())
    vaq.check_queue_rows(g, queues, vaq.views_in_router(), set(), vaq.backend_source())
    assert [v for v in g.violations if any(t in v for t in ("bs.py", "bs_hapus", "bs_penghapusan", "stock-bs"))] == []
    assert vhk.EXPECT["bs_hapus"] == ("bs_penghapusan", {"status": "menunggu"})
    assert PAPAN_SETUJU["bs_hapus"] == ("harga_pokok",)


# ═══ U8 — periode tertutup: barang bernilai → 409 tanpa tulisan; bernilai 0 tetap bisa ════════════════════════════════
async def test_BSK10_U8_periode_tertutup(db, paksa_jurnal_gagal):
    x = await roll(db, KSC, "BS", 10, 10_000.0)   # Rp 100.000
    krg = await karung(db, KSC)                   # Rp 0
    doc = await _ajukan([x])
    nol = await _ajukan(krg)
    async with paksa_jurnal_gagal("periode", entity_id=KSC, period_key=PERIODE):
        with pytest.raises(HTTPException) as e:
            await _putuskan(doc["id"])
        assert (e.value.status_code, e.value.detail["code"]) == (409, "PERIODE_ATAU_AKUN")
        assert "DITUTUP" in e.value.detail["message"]
        d = await _dok(db, doc["id"])
        assert (d["status"], d["gl_status"], d["diputus_pada"]) == ("menunggu", "pending", "")
        rr = await _roll(db, x["id"])
        assert (rr["status"], rr["bs_hapus_id"], rr["length_remaining"]) == ("hold", doc["id"], 10)
        assert await _mutasi(db, doc["id"]) == [] and await _jurnal(db, doc["id"]) == []
        # Tanpa nilai tidak ada yang dicatat di pembukuan → periode tidak diperiksa.
        h = await _putuskan(nol["id"])
        assert (h["status"], h["gl_status"]) == ("selesai", "not_required")
    hasil = await _putuskan(doc["id"])   # sesudah periode dibuka lagi
    assert (hasil["status"], hasil["gl_status"]) == ("selesai", "posted") and len(await _jurnal(db, doc["id"])) == 1


# ═══ U9 — kirim ulang & klik ganda ═══════════════════════════════════════════════════════════════════════════════════
async def test_BSK10_U9_kirim_ulang(db, klien, kepala_admin):
    x = await roll(db, KSC, "BS", 10, 10_000.0)
    kunci = uid("k")
    r1 = await klien.post(URL, headers=kepala_admin, json=_isi([x], kunci))
    r2 = await klien.post(URL, headers=kepala_admin, json=_isi([x], kunci))
    assert r1.status_code == r2.status_code == 200, (r1.text, r2.text)
    assert (r1.json()["id"], r1.json()["number"]) == (r2.json()["id"], r2.json()["number"])
    assert await db.bs_penghapusan.count_documents({"kunci": kunci}) == 1
    did = r1.json()["id"]
    assert [h["status"] for h in (await _roll(db, x["id"]))["status_history"]].count("hold") == 1
    hasil = await asyncio.gather(*(klien.post(f"{URL}/{did}/putuskan", headers=kepala_admin, json={"setuju": True})
                                   for _ in range(2)))
    assert sorted(h.status_code for h in hasil) == [200, 409], [h.text for h in hasil]
    kalah = next(h for h in hasil if h.status_code == 409)
    assert kalah.json()["detail"]["code"] == "PENGHAPUSAN_SUDAH_DIPUTUS"
    assert len(await _jurnal(db, did)) == 1 and len(await _mutasi(db, did)) == 1
    assert [h["status"] for h in (await _roll(db, x["id"]))["status_history"]].count("consumed") == 1


# ═══ U10 — izin ══════════════════════════════════════════════════════════════════════════════════════════════════════
async def test_BSK10_U10_izin(db, klien, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong):
    buat = await sesi(await akun(await peran_tanpa_acuan({"bs": ["view", "create"]})))
    kosong = await sesi(await akun(await peran_manajer_kosong()))
    x = await roll(db, KSC, "BS", 10, 10_000.0)
    isi = _isi([x])
    assert (await klien.post(URL, headers=kosong, json=isi)).status_code == 403
    assert (await klien.get(URL, headers=kosong)).status_code == 403
    assert (await _roll(db, x["id"]))["status"] == "available"
    r = await klien.post(URL, headers=buat, json=isi)
    assert r.status_code == 200, r.text
    did = r.json()["id"]
    # Tanpa `costing.view`: nilai buku tidak dikirim.
    assert r.json()["total_nilai"] is None and "nilai" not in r.json()["items"][0]
    for h in (buat, kosong):
        p = await klien.post(f"{URL}/{did}/putuskan", headers=h, json={"setuju": True})
        assert p.status_code == 403, p.text
    assert (await klien.get(f"{URL}/{did}", headers=kosong)).status_code == 403
    assert (await klien.get(f"{URL}/{did}", headers=buat)).status_code == 200
    assert (await _dok(db, did))["status"] == "menunggu" and (await _roll(db, x["id"]))["status"] == "hold"


# ═══ U11 — proses mati sesudah disetujui: diteruskan dari Posting Gagal tanpa konsumsi/jurnal ganda ═══════════════════
async def test_BSK10_U11_lanjut_sesudah_henti(db, klien, kepala_admin, monkeypatch):
    from services import roll_state
    a = await roll(db, KSC, "BS", 10, 10_000.0)   # 100.000
    b = await roll(db, KSC, "BS", 20, 5_000.0)    # 100.000
    doc = await _ajukan([a, b])
    asli = roll_state.transition

    async def _mati(rid, to, **kw):
        if to == "consumed" and rid == b["id"]:
            raise RuntimeError("uji BSK10: proses mati di tengah")
        return await asli(rid, to, **kw)
    monkeypatch.setattr(roll_state, "transition", _mati)
    with pytest.raises(RuntimeError):
        await _putuskan(doc["id"])
    monkeypatch.setattr(roll_state, "transition", asli)
    d = await _dok(db, doc["id"])
    assert (d["status"], d["gl_status"], [i["hasil"] for i in d["items"]]) == ("disetujui", "pending", ["dihapus", ""])
    assert (await _roll(db, a["id"]))["status"] == "consumed" and (await _roll(db, b["id"]))["status"] == "hold"
    assert await _jurnal(db, doc["id"]) == []
    with pytest.raises(HTTPException) as e:   # diputus ulang lewat layar tetap 409; penerusannya di Posting Gagal
        await _putuskan(doc["id"])
    assert e.value.detail["code"] == "PENGHAPUSAN_SUDAH_DIPUTUS"
    p = await klien.get(PANEL, headers=kepala_admin, params={"kind": "bs_penghapusan"})
    assert p.status_code == 200, p.text
    assert doc["id"] in [x["id"] for x in p.json()["items"]]
    u = await klien.post(f"{PANEL}/bs_penghapusan/{doc['id']}/retry", headers=kepala_admin)
    assert u.status_code == 200 and u.json()["gl_status"] == "posted", u.text
    d = await _dok(db, doc["id"])
    assert (d["status"], [i["hasil"] for i in d["items"]]) == ("selesai", ["dihapus", "dihapus"])
    for x in (a, b):
        rr = await _roll(db, x["id"])
        assert (rr["status"], rr["length_remaining"]) == ("consumed", 0)
        assert [h["status"] for h in rr["status_history"]].count("consumed") == 1
    (je,) = await _jurnal(db, doc["id"])   # 100.000 + 100.000
    assert _baris(je) == {("5-9500", 200_000.0, 0.0), ("1-1300", 0.0, 200_000.0)}
    assert sorted(m["roll_id"] for m in await _mutasi(db, doc["id"])) == sorted([a["id"], b["id"]])
    u = await klien.post(f"{PANEL}/bs_penghapusan/{doc['id']}/retry", headers=kepala_admin)
    assert u.status_code == 404, u.text


# ═══ U12 — jurnal gagal sesudah barang keluar: tampil di Posting Gagal, ulang = satu jurnal ═══════════════════════════
async def test_BSK10_U12_jurnal_gagal_lalu_ulang(db, klien, kepala_admin, paksa_jurnal_gagal):
    x = await roll(db, KSC, "BS", 10, 10_000.0)   # 100.000
    doc = await _ajukan([x])
    async with paksa_jurnal_gagal("sisip", source_type="bs_penghapusan"):
        hasil = await _putuskan(doc["id"])
    assert (hasil["status"], hasil["gl_status"]) == ("disetujui", "failed")
    assert "uji: jurnal dipaksa gagal" in hasil["gl_error"]
    assert (await _roll(db, x["id"]))["status"] == "consumed" and await _jurnal(db, doc["id"]) == []
    u = await klien.post(f"{PANEL}/bs_penghapusan/{doc['id']}/retry", headers=kepala_admin)
    assert u.status_code == 200 and u.json()["gl_status"] == "posted", u.text
    assert (await _dok(db, doc["id"]))["status"] == "selesai"
    (je,) = await _jurnal(db, doc["id"])
    assert _baris(je) == {("5-9500", 100_000.0, 0.0), ("1-1300", 0.0, 100_000.0)}
    assert len(await _mutasi(db, doc["id"])) == 1


# ═══ Putaran susulan (ketetapan pengendali) ═════════════════════════════════════════════════════════════════════════
async def test_BSK10_U13_macet_sesudah_jurnal(db, klien, kepala_admin, monkeypatch):
    """Proses mati SESUDAH jurnal terbit, sebelum dokumen `selesai`: dokumen `disetujui` + `posted` tetap tampil di
    Posting Gagal; ulang = `selesai` tanpa jurnal kedua."""
    from services import gl_service
    x = await roll(db, KSC, "BS", 10, 10_000.0)   # 100.000
    doc = await _ajukan([x])
    asli = gl_service.post_durable

    class ProsesMati(BaseException):
        """Proses berhenti (bukan galat yang ditangkap kode aplikasi)."""

    async def _mati_sesudah(*a, **kw):
        await asli(*a, **kw)
        raise ProsesMati("uji BSK10: proses mati sesudah jurnal")
    monkeypatch.setattr(gl_service, "post_durable", _mati_sesudah)
    with pytest.raises(ProsesMati):
        await _putuskan(doc["id"])
    monkeypatch.setattr(gl_service, "post_durable", asli)
    d = await _dok(db, doc["id"])
    assert (d["status"], d["gl_status"]) == ("disetujui", "posted") and "nilai_dihapus" not in d
    assert len(await _jurnal(db, doc["id"])) == 1
    p = await klien.get(PANEL, headers=kepala_admin, params={"kind": "bs_penghapusan"})
    assert p.status_code == 200 and doc["id"] in [r["id"] for r in p.json()["items"]], p.text
    u = await klien.post(f"{PANEL}/bs_penghapusan/{doc['id']}/retry", headers=kepala_admin)
    assert u.status_code == 200 and u.json()["gl_status"] == "posted", u.text
    d = await _dok(db, doc["id"])
    (je,) = await _jurnal(db, doc["id"])
    assert (d["status"], d["nilai_dihapus"], d["journal_entry_ids"]) == ("selesai", 100_000.0, [je["id"]])
    u = await klien.post(f"{PANEL}/bs_penghapusan/{doc['id']}/retry", headers=kepala_admin)
    assert u.status_code == 404, u.text


async def test_BSK10_U14_ulang_bersamaan_tidak_menandai_gagal(db, monkeypatch):
    """Ulang dari panel berjalan bersamaan dengan Setujui: putaran yang kalah sisip jurnal (`DuplicateKeyError`) tidak
    menandai gagal dokumen yang sudah `selesai`, dan tidak melempar."""
    from pymongo.errors import DuplicateKeyError
    from services import bs_penghapusan, gl_service
    x = await roll(db, KSC, "BS", 10, 10_000.0)
    doc = await _ajukan([x])
    await _putuskan(doc["id"])   # putaran A: selesai + satu jurnal
    # Putaran B mulai saat A belum menutup dokumen; A menutupnya di sela, B kalah sisip jurnal.
    await db.bs_penghapusan.update_one({"id": doc["id"]}, {"$set": {"status": "disetujui", "gl_status": "pending"}})

    async def _kalah(**kw):
        await db.bs_penghapusan.update_one({"id": doc["id"]}, {"$set": {"status": "selesai", "gl_status": "posted"}})
        raise DuplicateKeyError("E11000 uq_je_source_active (uji BSK10)")
    monkeypatch.setattr(gl_service, "post_bs_penghapusan", _kalah)
    hasil = await bs_penghapusan.lanjutkan(doc["id"], AKTOR_UJI)
    assert (hasil["status"], hasil["gl_status"], hasil["gl_error"]) == ("selesai", "posted", "")
    assert len(await _jurnal(db, doc["id"])) == 1
    # Dokumen masih `disetujui` saat kalah sisip (A belum menutupnya): diselesaikan sebagai `posted`, bukan `failed`.
    await db.bs_penghapusan.update_one({"id": doc["id"]}, {"$set": {"status": "disetujui", "gl_status": "pending"}})

    async def _kalah_saja(**kw):
        raise DuplicateKeyError("E11000 uq_je_source_active (uji BSK10)")
    monkeypatch.setattr(gl_service, "post_bs_penghapusan", _kalah_saja)
    hasil = await bs_penghapusan.lanjutkan(doc["id"], AKTOR_UJI)
    assert (hasil["status"], hasil["gl_status"], hasil["gl_error"]) == ("selesai", "posted", "")


async def test_BSK10_U15_kirim_ulang_tidak_menghapus(db):
    """Kirim ulang `kunci` yang sama sesudah satu barang lepas lewat jalur lain: 409, dokumen bernomor tetap ada, barang
    lain tetap ditahan; Tolak melepas semuanya."""
    from services import roll_state
    a = await roll(db, KSC, "BS", 10, 0.0)
    b = await roll(db, KSC, "BS", 12, 0.0)
    kunci = uid("k")
    doc = await _ajukan([a, b], kunci=kunci)
    await roll_state.transition(b["id"], "available", from_="hold", reason="uji BSK10: dilepas di luar penghapusan")
    with pytest.raises(HTTPException) as e:
        await _ajukan([a, b], kunci=kunci)
    assert (e.value.status_code, e.value.detail) == (409, _berubah(b["roll_no"]))
    d = await _dok(db, doc["id"])
    assert (d["status"], d["number"]) == ("menunggu", doc["number"])
    ra = await _roll(db, a["id"])
    assert (ra["status"], ra["bs_hapus_id"]) == ("hold", doc["id"])
    assert (await _roll(db, b["id"]))["status"] == "available"
    await _putuskan(doc["id"], setuju=False, alasan="Roll B sudah dipakai, ajukan ulang")
    for x in (a, b):
        rr = await _roll(db, x["id"])
        assert rr["status"] == "available" and "bs_hapus_id" not in rr


async def test_BSK10_U16_tahan_cek_dipesan_dan_dipindah(db, monkeypatch):
    """Barang dipesan / dipindah di sela PERIKSA dan tahan: CAS tahan kalah → 409, barang lain dilepas, niat (lahir di
    panggilan ini) dicabut."""
    from services import roll_state
    asli = roll_state.transition
    for sela in ({"length_reserved": 4.0}, {"active_movement": {"id": "mv_bsk10_u16", "type": "putaway"}}):
        a = await roll(db, KSC, "BS", 10, 0.0)
        b = await roll(db, KSC, "BS", 12, 0.0)

        async def _sela(rid, to, sela=sela, b=b, **kw):
            if to == "hold" and rid == b["id"]:
                await db.inventory_rolls.update_one({"id": rid}, {"$set": sela})
            return await asli(rid, to, **kw)
        monkeypatch.setattr(roll_state, "transition", _sela)
        kunci = uid("k")
        with pytest.raises(HTTPException) as e:
            await _ajukan([a, b], kunci=kunci)
        monkeypatch.setattr(roll_state, "transition", asli)
        # PP-06 — yang memegangnya disebut; tanpa pemegang yang dikenal tetap "sudah berubah"
        assert (e.value.status_code, e.value.detail["code"]) == (409, "BARANG_BERUBAH") and ("perpindahan" if "active_movement" in sela else b["roll_no"]) in e.value.detail["message"], sela
        assert await _dok(db, f"hbs_{kunci}") is None
        for x in (a, b):
            rr = await _roll(db, x["id"])
            assert rr["status"] == "available" and "bs_hapus_id" not in rr, (sela, rr)


async def test_BSK10_U17_turunkan_nilai_lewati_menunggu_hapus(db):
    """Barang yang menunggu persetujuan hapus tidak termasuk "Masih bernilai" dan tidak bisa diturunkan nilainya
    (409 `BARANG_BERUBAH`); sesudah ditolak kembali "Masih bernilai"."""
    from services import bs_nilai, bs_regrade, bs_stok
    x = await roll(db, KSC, "BS", 10, 10_000.0)   # 100.000, masih bernilai

    async def _bernilai() -> bool:
        return await db.inventory_rolls.count_documents({**bs_nilai.saringan_bs_bernilai([KSC]), "id": x["id"]}) == 1
    assert await _bernilai()
    doc = await _ajukan([x])
    assert not await _bernilai()
    s = await bs_stok.daftar([KSC], q=x["roll_no"], lihat_nilai=True, hari_ini=HARI)
    assert [(r["id"], r["keadaan"], r["bernilai"]) for r in s["items"]] == [(x["id"], "menunggu_hapus", False)]
    with pytest.raises(HTTPException) as e:
        await bs_regrade.turunkan_nilai_manual([x["id"]], alasan="BS lama belum diturunkan nilainya", actor=AKTOR_UJI,
                                               kunci=uid("k"), hari_ini=HARI)
    assert (e.value.status_code, e.value.detail) == (409, _berubah(x["roll_no"]))
    with pytest.raises(HTTPException) as e:
        await bs_nilai.turunkan_nilai([x["id"]], sumber="manual", ref={"type": "uji", "id": uid("ref")},
                                      actor=AKTOR_UJI, hari_ini=HARI)
    assert (e.value.status_code, e.value.detail) == (409, _berubah(x["roll_no"]))
    rr = await _roll(db, x["id"])
    assert (rr["unit_cost"], rr["base_unit_cost"]) == (10_000.0, 10_000.0) and "bs_nilai" not in rr
    assert await db.bs_penurunan_nilai.count_documents({"roll_id": x["id"]}) == 0
    await _putuskan(doc["id"], setuju=False, alasan="Masih bisa dijual ke pengepul")
    assert await _bernilai()
