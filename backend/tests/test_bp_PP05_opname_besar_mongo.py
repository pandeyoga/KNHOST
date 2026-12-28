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
