"""PP-05 (PG-912, PG-913) di MongoDB ASLI: opname per roll yang isinya disimpan satu dokumen per roll (`services/isi_opname.py`).

Yang hanya bisa dibuktikan di sini: indeks unik menahan roll yang dipindai dua orang pada saat yang sama; pindaian yang masuk tepat saat
opname disetujui selalu ikut diterapkan atau ditolak dengan terang (jeda -250 sampai +250 ms); proses yang mati di tengah penerapan
dilanjutkan tanpa menggandakan stok dan jurnal; dan 1.500 roll (di atas batas satu dokumen) memberi hasil yang sama dengan sesi kecil.

Fixture: gudang, roll, dan sesi `pp05o_*` di `DB_NAME` milik server uji, dihapus lagi. Tidak untuk database nyata.
Jalankan: REACT_APP_BACKEND_URL=<server uji> DB_NAME=<basis datanya> python -m pytest -n 0 tests/test_bp_PP05_opname_besar_mongo.py
"""
import asyncio
import copy
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
import requests

BELAKANG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BELAKANG)
from db import db  # noqa: E402
from services import isi_opname as isi_op  # noqa: E402

BASE = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/") + "/api"
WH, SESI = "pp05o_wh", f"{BASE}/cycle-count/sessions"
RAK = ["pp05o_b0", "pp05o_b1"]


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def _masuk(email):
    sandi = os.environ.get("KN_DEMO_PASS") or re.search(
        r"Login demo:.*?/\s*`([^`]+)`", open(os.path.join(os.path.dirname(BELAKANG), "AGENTS.md"), encoding="utf-8").read()).group(1)
    r = requests.post(f"{BASE}/auth/login", json={"email": email, "password": sandi}, timeout=60)
    assert r.status_code == 200, r.text
    return {"X-Entity-Id": "ent_ksc", "Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="module")
def orang():
    return _masuk("admin@kainnusantara.id"), _masuk("manager@kainnusantara.id")


async def _sapu():
    sesi = [s["id"] async for s in db.cycle_count_sessions.find({"warehouse_id": WH}, {"_id": 0, "id": 1})]
    await db.cycle_count_lines.delete_many({"session_id": {"$in": sesi}})
    await db.journal_entries.delete_many({"source_type": "cycle_count_variance", "source_id": {"$regex": "|".join(sesi) or "^$"}})
    await db.cycle_count_sessions.delete_many({"warehouse_id": WH})
    await db.notifications.delete_many({"type": "opname_gudang_hasil", "doc_id": {"$in": sesi}})
    for k in ("inventory_rolls", "inventory_movements", "inventory_balances"):
        await db[k].delete_many({"warehouse_id": WH})
    await db.warehouses.delete_many({"id": WH})


async def _gudang(n):
    asal = await db.inventory_rolls.find_one({"owner_entity_id": "ent_ksc", "status": "available", "unit_cost": {"$gt": 0}}, {"_id": 0})
    w = await db.warehouses.find_one({"zones.0": {"$exists": True}}, {"_id": 0})
    zona = [{"id": "pp05o_z", "name": "Zona A", "racks": [{"id": "pp05o_r", "name": "Rak 1", "levels": [{"id": "pp05o_l", "name": "L1", "bins": [
        {"id": b, "code": b.upper()} for b in RAK]}]}]}]
    await db.warehouses.insert_one({**w, "id": WH, "code": "PP05O", "name": "Gudang PP05", "zones": zona, "status": "active"})
    rolls = []
    for i in range(n):
        r = copy.deepcopy(asal)
        for k in ("rfid_tag_id", "rfid_epc", "hold", "reserved_ref", "active_movement", "count_op", "inspection", "lot_id"):
            r.pop(k, None)
        r.update(id=f"pp05o_r{i:05d}", roll_no=f"PP05O-{i:05d}", warehouse_id=WH, bin_id=RAK[0], bin_code=RAK[0].upper(), status="available",
                 length_initial=50.0, length_remaining=50.0, length_reserved=0, status_history=[], unit_cost=1000.0, base_unit_cost=1000.0)
        rolls.append(r)
    await db.inventory_rolls.insert_many(rolls)


@pytest.fixture(autouse=True)
def bersih():
    _run(_sapu())
    yield
    _run(_sapu())


def _buka(h, n):
    _run(_gudang(n))
    s = requests.post(SESI, json={"warehouse_id": WH, "name": "Opname PP05"}, headers=h, timeout=60).json()
    r = requests.post(f"{SESI}/{s['id']}/roll-scope", json={"node_id": ""}, headers=h, timeout=120)
    assert r.status_code == 200 and r.json()["expected_rolls"] == n, r.text[:300]
    return s["id"]


def _pindai(h, sid, i, ukur=None, rak=RAK[0]):
    return requests.post(f"{SESI}/{sid}/roll-scans", json={"code": f"PP05O-{i:05d}", "bin_id": rak, **({"measured_qty": ukur} if ukur else {})}, headers=h, timeout=120)


async def _isi_pindaian(sid, dari, sampai):
    """Pindaian banyak roll yang cocok, langsung ke tempat menyimpannya (memindai 1.500 roll lewat HTTP terlalu lama)."""
    s = await db.cycle_count_sessions.find_one({"id": sid}, {"_id": 0})
    for i in range(dari, sampai):
        assert await isi_op.tambah_pindai(s, {
            "id": f"ccs_pp05_{i}", "code": f"PP05O-{i:05d}", "roll_id": f"pp05o_r{i:05d}", "roll_no": f"PP05O-{i:05d}", "product_id": "", "owner_entity_id": "ent_ksc",
            "bin_id": RAK[0], "measured_qty": None, "tag": "ok", "note": "", "live_qty": 50.0, "live_bin_id": RAK[0], "live_warehouse_id": WH,
            "live_status": "available", "unit": "yard", "at": "2026-12-28T01:00:00+00:00", "by": "Uji", "by_id": "u"}, {"id": sid, "status": "open"})


async def _keadaan(sid):
    s = await db.cycle_count_sessions.find_one({"id": sid}, {"_id": 0})
    return s, await db.inventory_movements.count_documents({"warehouse_id": WH, "movement_type": {"$in": ["cycle_count_adjustment", "cycle_count_write_off"]}}), \
        await db.journal_entries.count_documents({"source_type": "cycle_count_variance", "source_id": {"$regex": f"^{sid}"}, "status": {"$ne": "void"}})


def test_gudang_besar_dari_potret_sampai_disetujui(orang):
    admin, manajer = orang
    sid = _buka(admin, 1500)
    s, _, _ = _run(_keadaan(sid))
    assert s["roll_count"]["n_harap"] == 1500 and "expected" not in s["roll_count"], "isinya tidak lagi menumpuk di satu dokumen"
    assert requests.post(f"{SESI}/{sid}/roll-scope", json={"node_id": "pp05o_z"}, headers=admin, timeout=60).json()["expected_rolls"] == 1500   # cakupan diganti
    assert _run(db.cycle_count_lines.count_documents({"session_id": sid})) == 1500, "potret lama dibuang"
    _run(_isi_pindaian(sid, 0, 1490))
    with ThreadPoolExecutor(2) as ex:   # dua orang memindai roll yang sama
        dua = list(ex.map(lambda _: _pindai(admin, sid, 1490).json(), range(2)))
    assert sorted(d["duplicate"] for d in dua) == [False, True]
    assert next(d for d in dua if not d["duplicate"])["scanned_rolls"] == 1491
    assert _pindai(admin, sid, 1491, ukur=48).json()["scan"]["kinds"] == ["qty_diff"]
    assert _pindai(admin, sid, 1492, rak=RAK[1]).json()["scan"]["kinds"] == ["wrong_address"]
    assert _pindai(admin, sid, 99999).json()["scan"]["kinds"] == ["unknown"]
    assert requests.post(f"{SESI}/{sid}/roll-scope", json={"node_id": ""}, headers=admin, timeout=60).status_code == 409   # sudah ada yang dipindai

    rek = requests.get(f"{SESI}/{sid}/roll-reconcile", headers=admin, timeout=60).json()
    assert (rek["scanned_rolls"], rek["counts"]["matched"], rek["counts"]["missing"]) == (1493, 1491, 7)
    assert rek["baris"] == {"total": 1501, "has_more": True} and len(rek["lines"]) + len(rek["missing"]) == 400
    assert rek["kelompok"] == {"selisih": 2, "hilang": 7, "catatan": 1, "cocok": 1491} and rek["belum_diisi"] == 1
    assert {ln["code"] for ln in rek["lines"][:1]} == {"PP05O-99999"} and len(rek["missing"]) == 7   # yang perlu ditindak ikut
    hal = lambda **p: requests.get(f"{SESI}/{sid}/roll-reconcile", params={"page": 1, "page_size": 50, **p}, headers=admin, timeout=60).json()  # noqa: E731
    assert hal(kelompok="hilang")["total"] == 7 and hal(keadaan="qty_diff")["items"][0]["roll_no"] == "PP05O-01491"
    assert hal(kelompok="cocok", page=30)["total"] == 1491 and hal(q="pp05o-00007")["total"] == 1
    assert requests.get(SESI, params={"limit": 500}, headers=admin, timeout=60).json()[0]["scan_count"] == 1494

    assert requests.post(f"{SESI}/{sid}/roll-missing-recount", json={"roll_id": "pp05o_r01493"}, headers=admin, timeout=60).status_code == 200
    assert requests.post(f"{SESI}/{sid}/submit", headers=admin, timeout=60).status_code == 200
    r = requests.post(f"{SESI}/{sid}/approve", json={"reason": "hasil hitung diperiksa"}, headers=manajer, timeout=280)
    assert r.status_code == 200, r.text[:400]
    s, mutasi, jurnal = _run(_keadaan(sid))
    assert s["status"] == "approved_with_exceptions" and "saga_lock" not in s and (mutasi, jurnal) == (2, 2)

    async def stok():
        r = {x["id"]: x async for x in db.inventory_rolls.find({"id": {"$in": ["pp05o_r01491", "pp05o_r01492", "pp05o_r01493", "pp05o_r01494"]}}, {"_id": 0})}
        anak = await db.cycle_count_sessions.find_one({"id": s["followup_session_id"]}, {"_id": 0})
        return r, anak
    r, anak = _run(stok())
    assert r["pp05o_r01491"]["length_remaining"] == 48.0 and r["pp05o_r01492"]["bin_id"] == RAK[1] and r["pp05o_r01493"]["status"] == "consumed"
    assert r["pp05o_r01494"]["status"] == "available" and len(anak["roll_count"]["expected"]) == 6   # yang belum dicari ulang → opname lanjutan
    # sesudah diputus, isinya tetap terbaca: layar dan kertasnya
    assert requests.get(f"{SESI}/{sid}", headers=admin, timeout=60).json()["tindak_lanjut"]["belum_ketemu"] == 6


@pytest.mark.parametrize("jeda", [-0.25, -0.1, -0.03, 0.0, 0.03, 0.1, 0.25])
def test_pindaian_yang_masuk_saat_disetujui_ikut_atau_ditolak(orang, jeda, monkeypatch):
    """Diterima petugasnya berarti diterapkan; tidak ada pindaian yang diterima lalu hilang."""
    admin, manajer = orang
    sid = _buka(admin, 1001)
    _run(_isi_pindaian(sid, 0, 5))
    hasil = {}

    def pindai():
        time.sleep(max(0, jeda))
        hasil["pindai"] = _pindai(admin, sid, 900, ukur=45)

    def putus():
        time.sleep(max(0, -jeda))
        hasil["putus"] = requests.post(f"{SESI}/{sid}/roll-finalize", json={"reason": "hasil hitung diperiksa"}, headers=manajer, timeout=280)
    ts = [threading.Thread(target=f) for f in (pindai, putus)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    p, f = hasil["pindai"], hasil["putus"]
    assert f.status_code in (200, 409) and p.status_code in (200, 400, 409), (p.text[:200], f.text[:200])
    diterima = p.status_code == 200 and not p.json()["duplicate"]

    async def lihat():
        baris = await db.cycle_count_lines.find_one({"session_id": sid, "jenis": "pindai", "kunci": "pp05o_r00900"}, {"_id": 0})
        s = await db.cycle_count_sessions.find_one({"id": sid}, {"_id": 0})
        return baris, s, (await db.inventory_rolls.find_one({"id": "pp05o_r00900"}, {"_id": 0}))["length_remaining"]
    baris, s, panjang = _run(lihat())
    assert bool(baris) == diterima, "yang ditolak tidak meninggalkan baris; yang diterima tersimpan"
    assert not s["roll_count"].get("masuk")
    if s["status"] != "open":   # opnamenya sudah diputus
        assert panjang == (45.0 if diterima else 50.0)
        assert not diterima or baris["isi"]["adjustment"]["status"] == "applied"


@pytest.mark.parametrize("mati_di", ["_cas_op", "_movement", "_done_op", "sesuaikan_pindai"])
def test_mati_di_tengah_penerapan_dilanjutkan_sekali(orang, monkeypatch, mati_di):
    from fastapi import HTTPException
    from routers import cycle_count as cc
    from services import atomic_claim as saga
    from services import stock_count_roll_service as rcs
    admin, _ = orang
    sid = _buka(admin, 1001)
    _run(_isi_pindaian(sid, 0, 3))
    for i, q in ((10, 49), (11, 47), (12, 60)):
        assert _pindai(admin, sid, i, ukur=q).status_code == 200
    asli, hitung = getattr(isi_op if mati_di == "sesuaikan_pindai" else rcs, mati_di), {"n": 0}

    async def putus(*a, **k):
        hitung["n"] += 1
        if hitung["n"] == 2:
            raise RuntimeError("proses mati")
        return await asli(*a, **k)
    monkeypatch.setattr(isi_op if mati_di == "sesuaikan_pindai" else rcs, mati_di, putus)

    async def jalan():
        niat = {"reason": "uji mati", "zero_cost_reason": "", "new_rolls": [], "pelaku": {"id": "user_admin_01", "name": "Uji", "role": "admin"}}
        for _ in range(2):   # percobaan pertama mati di tengah; yang kedua menuntaskan sisanya
            s = await db.cycle_count_sessions.find_one({"id": sid}, {"_id": 0})
            kunci = await saga.claim("cycle_count_sessions", sid, "cycle_count_roll_finalize", precondition={"status": "open", **await isi_op.syarat_kunci(s)}, niat=niat)
            try:
                await cc._jalankan_finalisasi(kunci)   # noqa: SLF001
            except HTTPException as exc:
                assert exc.status_code == 409 and "terhenti di tengah" in exc.detail
    _run(jalan())
    assert hitung["n"] >= 3

    async def stok():
        return [(await db.inventory_rolls.find_one({"id": f"pp05o_r000{i}"}, {"_id": 0}))["length_remaining"] for i in (10, 11, 12)]
    s, mutasi, jurnal = _run(_keadaan(sid))
    assert _run(stok()) == [49.0, 47.0, 60.0] and (mutasi, jurnal) == (3, 3), (mutasi, jurnal)
    assert s["status"] == "approved_with_exceptions" and "saga_lock" not in s
    assert _run(db.inventory_rolls.count_documents({"warehouse_id": WH, "count_op": {"$exists": True}})) == 0


def test_penerapan_yang_lama_diteruskan_di_belakang_layar(orang, monkeypatch):
    """Layarnya dijawab "sedang disesuaikan"; stoknya tetap tuntas walau permintaannya sudah selesai."""
    from routers import cycle_count as cc
    from services import atomic_claim as saga, pegangan
    admin, _ = orang
    sid = _buka(admin, 1001)
    assert _pindai(admin, sid, 10, ukur=49).status_code == 200
    monkeypatch.setattr(cc, "SABAR_FINALISASI", 0.001)

    async def jalan():
        niat = {"reason": "uji lama", "zero_cost_reason": "", "new_rolls": [], "pelaku": {"id": "user_admin_01", "name": "Uji", "role": "admin"}}
        with pegangan.lingkup():   # satu permintaan, seperti di server
            kunci = await saga.claim("cycle_count_sessions", sid, "cycle_count_roll_finalize", precondition={"status": "open"}, niat=niat)
            jawab = await cc._finalisasi_sabar(kunci, lambda: cc._jalankan_finalisasi(kunci))  # noqa: SLF001
        assert jawab["status"] == "diproses" and "belakang layar" in jawab["message"]
        await asyncio.gather(*list(cc._BERJALAN))  # noqa: SLF001
    _run(jalan())
    s, mutasi, jurnal = _run(_keadaan(sid))
    assert s["status"] == "approved_with_exceptions" and "saga_lock" not in s and (mutasi, jurnal) == (1, 1)


def test_tanda_pindaian_yang_mati_tidak_mengunci_opnamenya(orang):
    admin, manajer = orang
    sid = _buka(admin, 1001)
    _run(_isi_pindaian(sid, 0, 2))
    tanda = lambda at: _run(db.cycle_count_sessions.update_one({"id": sid}, {"$set": {"roll_count.masuk.ccs_mati": at}}))  # noqa: E731
    from core_utils import now_iso
    tanda(now_iso())   # sedang disimpan: ditolak sebentar
    putus = lambda: requests.post(f"{SESI}/{sid}/roll-finalize", json={"reason": "hasil hitung diperiksa"}, headers=manajer, timeout=280)  # noqa: E731
    assert putus().status_code == 409
    tanda("2020-01-01T00:00:00+00:00")   # prosesnya mati: dibuang, opnamenya tetap bisa diputus
    assert putus().status_code == 200


def test_sesi_lama_yang_isinya_di_satu_dokumen_tetap_berjalan(orang):
    """Sesi yang dibuka sebelum PP-05 berisi 1.200 roll di dalam dokumennya: dipindai, dilihat, dan disetujui seperti biasa."""
    admin, manajer = orang
    sid = _buka(admin, 1200)

    async def lamakan():
        s = await isi_op.muat(await db.cycle_count_sessions.find_one({"id": sid}, {"_id": 0}))
        rc = {k: v for k, v in s["roll_count"].items() if k not in ("potret", "n_harap", "pt", "ops", "missing_recounts", "missing_adjustments")}
        await db.cycle_count_sessions.update_one({"id": sid}, {"$set": {"roll_count": rc}})
        await db.cycle_count_lines.delete_many({"session_id": sid})
    _run(lamakan())
    assert _pindai(admin, sid, 5, ukur=40).json()["scanned_rolls"] == 1
    assert _pindai(admin, sid, 5).json()["duplicate"] is True
    rek = requests.get(f"{SESI}/{sid}/roll-reconcile", headers=admin, timeout=60).json()
    assert rek["baris"]["total"] == 1200 and rek["kelompok"]["hilang"] == 1199
    assert requests.post(f"{SESI}/{sid}/submit", headers=admin, timeout=60).status_code == 200
    assert requests.post(f"{SESI}/{sid}/approve", json={"reason": "hasil hitung diperiksa"}, headers=manajer, timeout=280).status_code == 200
    s, mutasi, jurnal = _run(_keadaan(sid))
    assert (mutasi, jurnal) == (1, 1) and s["roll_count"]["scans"][0]["adjustment"]["status"] == "applied"
    anak = _run(db.cycle_count_sessions.find_one({"id": s["followup_session_id"]}, {"_id": 0}))
    assert anak["roll_count"]["n_harap"] == 1199   # lanjutannya besar: isinya terpisah


def test_saringan_pt_menemukan_opname_besar(orang):
    """Daftar opname disaring satu PT (menu gudang): opname besar milik PT lain yang menghitung barang PT ini tetap tampil."""
    from services import opname_per_pt as opt
    sid = _buka(orang[0], 1001)

    async def jalan():
        await db.cycle_count_sessions.update_one({"id": sid}, {"$set": {"entity_id": "pp05o_lain"}, "$unset": {"gudang_bersama": ""}})
        cocok = lambda q: db.cycle_count_sessions.count_documents({"$and": [{"id": sid}, q]})  # noqa: E731
        assert await cocok(await opt.saring_pt("ent_ksc")) == 1
        assert await cocok(await opt.saring_pt("pp05o_tidak_ada")) == 0
    _run(jalan())


# ─── Penerapan yang diteruskan di latar: hasilnya selalu dikabarkan ────────────────────────────────────────────────
async def _aplikasi(fn, *surel):
    """Panggil rute lewat aplikasi di proses ini (bukan server uji), supaya langkahnya bisa disela."""
    import httpx
    import server
    h = [_masuk(e) for e in surel]
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app, raise_app_exceptions=False), base_url="http://uji", timeout=280) as c:
        return await fn(c, *h)


async def _tuntas(cc):
    while cc._BERJALAN:   # noqa: SLF001
        await asyncio.gather(*list(cc._BERJALAN), return_exceptions=True)   # noqa: SLF001


def _kabar(sid):
    async def baca():
        return [n async for n in db.notifications.find({"type": "opname_gudang_hasil", "doc_id": sid}, {"_id": 0}).sort("created_at", 1)]
    return _run(baca())


ALASAN = {"reason": "hasil hitung diperiksa"}
URL = "/api/cycle-count/sessions"


@pytest.mark.parametrize("rusak", ["roll", "lanjutan", "berubah"])
def test_hasil_di_latar_dikabarkan_apa_pun_itu(orang, monkeypatch, caplog, rusak):
    """Galat di roll ke-3, galat sesudah semua roll diterapkan, dan satu roll berubah sesudah dihitung: penyetujunya dikabari, kuncinya lepas,
    galatnya ada di catatan server, dan menekan lagi menuntaskannya tanpa menyesuaikan stok dua kali."""
    from routers import cycle_count as cc
    from services import stock_count_roll_service as rcs
    admin, _ = orang
    sid = _buka(admin, 1001)
    for i in range(6):
        assert _pindai(admin, sid, i, ukur=45).status_code == 200
    assert requests.post(f"{SESI}/{sid}/submit", headers=admin, timeout=60).status_code == 200
    if rusak == "berubah":
        _run(db.inventory_rolls.update_one({"id": "pp05o_r00004"}, {"$set": {"length_remaining": 44.0}}))
    nama, ke = {"roll": ("apply_scan", 3), "lanjutan": ("create_followup_session", 1)}.get(rusak, ("apply_scan", 0))
    asli, n = getattr(rcs, nama), {"n": 0}

    async def sela(*a, **k):
        n["n"] += 1
        await asyncio.sleep(0.01)
        if n["n"] == ke:
            raise RuntimeError("galat uji PP-05")
        return await asli(*a, **k)
    monkeypatch.setattr(rcs, nama, sela)
    monkeypatch.setattr(cc, "SABAR_FINALISASI", 0.02)

    async def setujui(c, m):
        r = await c.post(f"{URL}/{sid}/approve", json=ALASAN, headers=m)
        await _tuntas(cc)
        return r
    r = _run(_aplikasi(setujui, "manager@kainnusantara.id"))
    assert r.status_code == 200 and r.json()["status"] == "diproses", r.text[:300]
    assert "lonceng" in r.json()["message"] and "Disetujui" not in r.json()["message"]
    s, mutasi, _ = _run(_keadaan(sid))
    [k] = _kabar(sid)
    assert k["recipient_user"] and k["doc_type"] == "cycle_count" and "saga_lock" not in s
    lihat = requests.get(f"{SESI}/{sid}", headers=admin, timeout=60).json()
    if rusak == "berubah":
        assert s["status"] == "open" and s["hitung_ulang"]["jumlah"] == 1 and s["hitung_ulang"]["roll"][0]["roll_no"] == "PP05O-00004"
        assert "1 roll harus dihitung lagi" in k["title"] and "PP05O-00004" in k["body"] and mutasi == 5
        assert (lihat["hitung_ulang"]["jumlah"], lihat["hitung_ulang"]["roll"]) == (1, ["PP05O-00004"])
        assert _pindai(admin, sid, 4, ukur=43).json()["duplicate"] is False   # dihitung lagi: catatannya hilang sendiri
        assert requests.get(f"{SESI}/{sid}", headers=admin, timeout=60).json()["hitung_ulang"] is None
        assert requests.post(f"{SESI}/{sid}/submit", headers=admin, timeout=60).status_code == 200
    else:
        assert s["status"] == "submitted" and s["terhenti"]["sebab"] and "belum selesai" in k["title"] and "terhenti" in lihat
        assert any("galat uji PP-05" in str(x.exc_info) or "galat uji PP-05" in x.getMessage() or (x.exc_text and "galat uji PP-05" in x.exc_text) for x in caplog.records)
    r = _run(_aplikasi(setujui, "manager@kainnusantara.id"))   # ditekan lagi
    assert r.status_code == 200, r.text[:300]
    s, mutasi, jurnal = _run(_keadaan(sid))
    assert s["status"] == "approved_with_exceptions" and (mutasi, jurnal) == (6, 6) and not {"terhenti", "hitung_ulang", "saga_lock"} & set(s)
    assert "selesai disesuaikan" in _kabar(sid)[-1]["title"] or r.json()["status"] != "diproses"


def test_server_mati_selagi_di_latar_dilanjutkan_dan_tetap_dikabarkan(orang, monkeypatch):
    from routers import cycle_count as cc
    from services import niat, stock_count_roll_service as rcs
    admin, _ = orang
    sid = _buka(admin, 1001)
    for i in range(6):
        assert _pindai(admin, sid, i, ukur=45).status_code == 200
    assert requests.post(f"{SESI}/{sid}/submit", headers=admin, timeout=60).status_code == 200
    asli, n = rcs.apply_scan, {"n": 0}

    async def lambat(*a, **k):
        n["n"] += 1
        await asyncio.sleep(0.05 if n["n"] < 4 else 30)
        return await asli(*a, **k)
    monkeypatch.setattr(rcs, "apply_scan", lambat)
    monkeypatch.setattr(cc, "SABAR_FINALISASI", 0.05)

    async def mati(c, m):
        r = await c.post(f"{URL}/{sid}/approve", json=ALASAN, headers=m)
        while n["n"] < 4:
            await asyncio.sleep(0.02)
        for t in list(cc._BERJALAN):   # noqa: SLF001 — prosesnya hilang: tidak ada yang sempat membereskan
            t.cancel()
        await asyncio.sleep(0.1)
        return r
    assert _run(_aplikasi(mati, "manager@kainnusantara.id")).json()["status"] == "diproses"
    s, mutasi, _ = _run(_keadaan(sid))
    assert mutasi == 3 and s["saga_lock"]["niat"]["kabari"] and _kabar(sid) == []
    monkeypatch.setattr(rcs, "apply_scan", asli)
    _run(db.cycle_count_sessions.update_one({"id": sid}, {"$set": {"saga_lock.started_at": "2026-12-28T00:00:00+00:00"}}))
    _run(niat.lanjutkan_kunci("cycle_count_sessions", sid))   # penyapu
    s, mutasi, jurnal = _run(_keadaan(sid))
    assert s["status"] == "approved_with_exceptions" and (mutasi, jurnal) == (6, 6)
    assert ["selesai disesuaikan" in k["title"] for k in _kabar(sid)] == [True]


def test_dua_penyetuju_bersamaan_satu_penerapan_satu_kabar(orang, monkeypatch):
    from routers import cycle_count as cc
    admin, _ = orang
    sid = _buka(admin, 1001)
    for i in range(6):
        assert _pindai(admin, sid, i, ukur=45).status_code == 200
    assert requests.post(f"{SESI}/{sid}/submit", headers=admin, timeout=60).status_code == 200
    monkeypatch.setattr(cc, "SABAR_FINALISASI", 0.001)

    async def bareng(c, m, d):
        rs = await asyncio.gather(*[c.post(f"{URL}/{sid}/approve", json=ALASAN, headers=h) for h in (m, d, m)])
        await _tuntas(cc)
        return rs
    rs = _run(_aplikasi(bareng, "manager@kainnusantara.id", "manager@kainnusantara.id"))
    assert sorted(r.status_code for r in rs) == [200, 409, 409], [r.text[:120] for r in rs]
    s, mutasi, jurnal = _run(_keadaan(sid))
    assert s["status"] == "approved_with_exceptions" and (mutasi, jurnal) == (6, 6) and len(_kabar(sid)) == 1


# ─── Pindaian yang tidak tersimpan tidak pernah dijawab "sudah dipindai" ───────────────────────────────────────────
def test_cakupan_diganti_di_antara_baca_dan_tulis_pindaian(orang, monkeypatch):
    admin, _ = orang
    sid = _buka(admin, 1001)
    asli, n = isi_op.muat_roll, {"n": 0}

    async def jalan(c, a):
        async def sela(*x, **k):
            hasil = await asli(*x, **k)
            n["n"] += 1
            if n["n"] == 1:
                assert (await c.post(f"{URL}/{sid}/roll-scope", json={"node_id": "pp05o_z"}, headers=a)).status_code == 200
            return hasil
        monkeypatch.setattr(isi_op, "muat_roll", sela)
        return await c.post(f"{URL}/{sid}/roll-scans", json={"code": "PP05O-00003", "bin_id": RAK[0], "measured_qty": 45}, headers=a)
    r = _run(_aplikasi(jalan, "admin@kainnusantara.id"))
    assert r.status_code == 200 and r.json()["duplicate"] is False and r.json()["scanned_rolls"] == 1
    assert _run(db.cycle_count_lines.count_documents({"session_id": sid, "jenis": "pindai"})) == 1
    assert _pindai(admin, sid, 3, ukur=45).json()["duplicate"] is True   # yang memang tersimpan


@pytest.mark.parametrize("n, jeda", [(1001, 0.0), (1001, 0.1), (1001, 0.25), (40, 0.0), (40, 0.05)])
def test_memindai_bersamaan_dengan_mengganti_cakupan(orang, n, jeda):
    """Lima orang memindai selagi orang lain mengganti bagiannya: jawaban "duplicate" hanya untuk roll yang tersimpan, yang tersimpan tepat satu."""
    admin, manajer = orang
    sid = _buka(admin, n)

    def ganti():
        time.sleep(jeda)
        return requests.post(f"{SESI}/{sid}/roll-scope", json={"node_id": "pp05o_z"}, headers=manajer, timeout=120).status_code
    with ThreadPoolExecutor(6) as ex:
        g = ex.submit(ganti)
        rs = list(ex.map(lambda i: (i // 2, _pindai(admin, sid, i // 2, ukur=45)), range(10)))
        assert g.result() in (200, 409)
    s = _run(isi_op.muat(_run(db.cycle_count_sessions.find_one({"id": sid}, {"_id": 0}))))
    ada = [x["roll_id"] for x in s["roll_count"]["scans"]]
    assert len(ada) == len(set(ada))
    for i, r in rs:
        if r.status_code == 200:
            assert f"pp05o_r{i:05d}" in ada, r.json()
        else:
            assert r.status_code == 409, r.text
    assert len(ada) == sum(1 for _, r in rs if r.status_code == 200 and not r.json()["duplicate"])
