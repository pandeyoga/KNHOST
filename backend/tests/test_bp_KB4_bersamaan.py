"""Kas & Bank 4 (C7 batas PD terbuka per pemegang + C8 pindah saldo uang muka pemasok) — di MongoDB ASLI.

Uji tiruan (mongomock) sudah hijau; uji ini membuktikan klaim yang sama di MongoDB asli, lewat API (backend uji sendiri,
mis. `:8034`, atas database uji `MONGO_URL`/`DB_NAME`). Pola: `test_bp_KB3_bersamaan.py`. Tidak untuk data nyata.

Pelaku: Finance = pembuat PD / penyiap pindah saldo; Manager = penyetuju jenjang pertama PD; Admin & Manager = penyetuju
pindah saldo (orang kedua; keduanya bukan penyiap).

Kasus:
1. DUA `submit` bersamaan atas dua PD draf berbeda dengan pemegang karyawan SAMA (`kas.pd_terbuka_maks` bawaan 1), 3×
   pemegang segar → tepat satu terajukan (200, status keluar dari draf), satunya 409 berkalimat batas; tepat satu PD
   terbuka per pemegang.
2. `cancel` (pembuat) dan `approve` (penyetuju jenjang pertama) BERSAMAAN atas satu PD terajukan, 5× → tidak pernah
   keduanya menang: batal menang (approve 409, status `cancelled`, tanpa jejak persetujuan) atau approve menang (cancel
   409, status bukan `cancelled`, tepat satu persetujuan). Pemenang tiap putaran dicetak.
3. DUA `setujui` bersamaan atas satu usulan pindah saldo uang muka pemasok (disiapkan Finance), 2× PT segar (belum pindah,
   tanpa penahan) → tepat satu 200, lainnya 409; usulan `disetujui`; penanda PT menyala (`system_settings`
   `__uang_muka_pemasok_per_pt__`). PT uji tidak punya uang muka pemasok → total 0 → tanpa jurnal (nol jurnal reklas).
   Penanda PT tidak bisa dimatikan (sekali per PT): uji ini hanya untuk salinan database uji, bukan database kerja.

Pembersihan: PD uji dibatalkan lewat API (pembuat, alasan bertanda TAG).
"""
import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pymongo
import pytest
import requests

BASE = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/") + "/api"
DB = pymongo.MongoClient(os.environ["MONGO_URL"])[os.environ.get("DB_NAME", "test_database")]
TAG = uuid.uuid4().hex[:8]
ENT = "ent_ksc"
SCOPE_PENANDA = "__uang_muka_pemasok_per_pt__"
SOURCE_REKLAS = "pindah_uang_muka_pemasok"


def _login(email, ent=ENT):
    r = requests.post(f"{BASE}/auth/login", json={"email": email, "password": "demo12345"}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}", "X-Entity-Id": ent}


@pytest.fixture(scope="module")
def admin():
    return _login("admin@kainnusantara.id")


@pytest.fixture(scope="module")
def finance():
    return _login("finance@kainnusantara.id")


@pytest.fixture(scope="module")
def manager():
    return _login("manager@kainnusantara.id")


def _idem(h):
    return {**h, "Idempotency-Key": f"kb4-{TAG}-{uuid.uuid4().hex}"}


def _serentak(*fns):
    gerbang = threading.Barrier(len(fns))

    def jalan(fn):
        gerbang.wait(timeout=30)
        return fn()
    with ThreadPoolExecutor(len(fns)) as ex:
        return [f.result() for f in [ex.submit(jalan, fn) for fn in fns]]


def _karyawan_bebas(finance, n):
    """`n` karyawan HR aktif KSC yang belum memegang PD terbuka apa pun (pemegang segar untuk tiap putaran)."""
    r = requests.get(f"{BASE}/cash-advances/karyawan", headers=finance, timeout=30)
    assert r.status_code == 200, r.text
    bebas = [e for e in r.json()
             if not DB.cash_advances.count_documents({"pemegang.id": e["id"], "status": {"$nin": ["cancelled", "rejected", "draft"]}})]
    assert len(bebas) >= n, f"butuh {n} karyawan tanpa PD terbuka, ada {len(bebas)}"
    return bebas[:n]


def _buat_pd(h, emp_id, ket):
    r = requests.post(f"{BASE}/cash-advances", headers=_idem(h), timeout=60,
                      json={"entity_id": ENT, "kegiatan": f"uji KB4 {TAG} {ket}", "pemegang": {"jenis": "karyawan", "id": emp_id},
                            "lines": [{"description": "uji", "qty": 1, "unit_price": 100_000}]})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _bersih_pd(finance, ids):
    for i in ids:
        st = (DB.cash_advances.find_one({"id": i}) or {}).get("status")
        if st and st != "cancelled":
            requests.post(f"{BASE}/cash-advances/{i}/cancel", headers=_idem(finance), timeout=60, json={"alasan": f"bersih uji KB4 {TAG}"})


# ── 1. dua submit bersamaan, pemegang sama ──────────────────────────────────────────────────────────────────────────
def test_KB4_dua_ajukan_pd_pemegang_sama_satu_lolos(finance):
    dibuat, ringkas = [], []
    try:
        for n, emp in enumerate(_karyawan_bebas(finance, 3)):
            a, b = _buat_pd(finance, emp["id"], f"A{n}"), _buat_pd(finance, emp["id"], f"B{n}")
            dibuat += [a, b]
            r1, r2 = _serentak(lambda: requests.post(f"{BASE}/cash-advances/{a}/submit", headers=_idem(finance), timeout=120),
                               lambda: requests.post(f"{BASE}/cash-advances/{b}/submit", headers=_idem(finance), timeout=120))
            kode = sorted([r1.status_code, r2.status_code])
            sts = [(DB.cash_advances.find_one({"id": i}) or {}).get("status") for i in (a, b)]
            terbuka = DB.cash_advances.count_documents({"pemegang.id": emp["id"], "status": {"$nin": ["draft", "cancelled", "rejected"]}})
            ringkas.append((n, kode, sts, terbuka))
            assert kode == [200, 409], (r1.text[:300], r2.text[:300])
            kalah = r1 if r1.status_code == 409 else r2
            assert "masih memegang uang muka" in kalah.json()["detail"] and "sebelum mengajukan uang muka baru" in kalah.json()["detail"], kalah.text
            assert sorted(s == "draft" for s in sts) == [False, True], sts
            assert terbuka == 1, terbuka
        print("\nKB4 dua ajukan PD pemegang sama (n, kode, status PD, PD terbuka):", ringkas)
    finally:
        _bersih_pd(finance, dibuat)


# ── 2. batal vs setujui bersamaan ───────────────────────────────────────────────────────────────────────────────────
def test_KB4_batal_vs_setujui_pd_tidak_pernah_keduanya(finance, manager):
    dibuat, ringkas = [], []
    try:
        for n, emp in enumerate(_karyawan_bebas(finance, 5)):
            pd = _buat_pd(finance, emp["id"], f"C{n}")
            dibuat.append(pd)
            r = requests.post(f"{BASE}/cash-advances/{pd}/submit", headers=_idem(finance), timeout=60)
            assert r.status_code == 200, r.text
            batal, setuju = _serentak(
                lambda: requests.post(f"{BASE}/cash-advances/{pd}/cancel", headers=_idem(finance), timeout=120,
                                      json={"alasan": f"uji KB4 batal vs setujui {TAG}"}),
                lambda: requests.post(f"{BASE}/cash-advances/{pd}/approve", headers=_idem(manager), timeout=120, json={"note": "uji"}))
            doc = DB.cash_advances.find_one({"id": pd})
            pemenang = "batal" if batal.status_code == 200 else ("setujui" if setuju.status_code == 200 else "tak ada")
            ringkas.append((n, pemenang, batal.status_code, setuju.status_code, doc["status"], len(doc.get("approvals") or [])))
            assert not (batal.status_code == 200 and setuju.status_code == 200), (batal.text[:300], setuju.text[:300], doc["status"])
            if batal.status_code == 200:
                assert setuju.status_code == 409 and doc["status"] == "cancelled" and not (doc.get("approvals") or []), (setuju.text[:300], doc)
            else:
                assert batal.status_code == 409 and setuju.status_code == 200, (batal.text[:300], setuju.text[:300])
                assert doc["status"] != "cancelled" and len(doc.get("approvals") or []) == 1, doc
        print("\nKB4 batal vs setujui (n, pemenang, kode batal, kode setujui, status akhir, jumlah persetujuan):", ringkas)
    finally:
        _bersih_pd(finance, dibuat)


# ── 3. dua setujui pindah saldo uang muka pemasok bersamaan ─────────────────────────────────────────────────────────
def _pt_segar(admin, n):
    """`n` PT yang belum pindah saldo, tanpa penahan, tanpa usulan hidup (PT uji segar)."""
    es = requests.get(f"{BASE}/entities", headers=admin, timeout=30).json()
    es = es if isinstance(es, list) else es.get("items", [])
    out = []
    for e in es:
        if e.get("status", "active") != "active":
            continue
        h = {**admin, "X-Entity-Id": e["id"]}
        p = requests.get(f"{BASE}/uang-muka-pemasok/pindah/{e['id']}/pratinjau", headers=h, timeout=60)
        if p.status_code == 200 and not p.json()["aktif"] and not p.json()["penahan"] \
                and not DB.supplier_advance_cutovers.count_documents({"entity_id": e["id"], "status": {"$in": ["menunggu", "memproses"]}}):
            out.append(e["id"])
    if len(out) < n:
        pytest.skip(f"butuh {n} PT segar (belum pindah saldo uang muka pemasok), ada {len(out)}")
    return out[:n]


def test_KB4_dua_setujui_pindah_saldo_uang_muka_satu_menang(admin, finance, manager):
    ringkas = []
    for n, pt in enumerate(_pt_segar(admin, 2)):
        fin, adm, mgr = ({**h, "X-Entity-Id": pt} for h in (finance, admin, manager))
        r = requests.post(f"{BASE}/uang-muka-pemasok/pindah/{pt}/siapkan", headers=_idem(fin), timeout=60)
        assert r.status_code == 200, r.text
        u = r.json()
        assert u["status"] == "menunggu" and u["total"] == 0, u
        body = {"sidik": u["sidik"]}
        a, b = _serentak(
            lambda: requests.post(f"{BASE}/uang-muka-pemasok/pindah/{u['id']}/setujui", headers=_idem(adm), json=body, timeout=120),
            lambda: requests.post(f"{BASE}/uang-muka-pemasok/pindah/{u['id']}/setujui", headers=_idem(mgr), json=body, timeout=120))
        kode = sorted([a.status_code, b.status_code])
        doc = DB.supplier_advance_cutovers.find_one({"id": u["id"]})
        jurnal = list(DB.journal_entries.find({"source_type": SOURCE_REKLAS, "source_id": {"$regex": f"^{u['id']}"}}))
        penanda = (DB.system_settings.find_one({"scope": SCOPE_PENANDA}) or {}).get(pt)
        ringkas.append((n, pt, kode, doc["status"], len(jurnal), bool(penanda)))
        assert kode == [200, 409], (a.text[:300], b.text[:300])
        assert doc["status"] == "disetujui", doc
        assert len(jurnal) == 0, [j["id"] for j in jurnal]    # total 0 → tanpa jurnal reklas
        assert penanda, "penanda PT tidak menyala"
        pr = requests.get(f"{BASE}/uang-muka-pemasok/pindah/{pt}/pratinjau", headers=adm, timeout=60).json()
        assert pr["aktif"] is True
    print("\nKB4 dua setujui pindah saldo (n, PT, kode, status, jurnal, penanda):", ringkas)
