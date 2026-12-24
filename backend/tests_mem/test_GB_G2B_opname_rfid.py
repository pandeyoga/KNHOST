"""G2-B putaran 2 — opname RFID selesai sampai akhir, dari layar maupun alat genggam, dan setiap pemanggil pintu status
memakai nama koleksi yang dikenal.

    python -m pytest backend/tests_mem/test_GB_G2B_opname_rfid.py -n 0 -q
"""
import ast
import importlib.util
import pathlib
import re
import uuid

import pytest

import doc_status_registry as kamus
from core_utils import now_iso
from services import pintu_status

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
AKAR = pathlib.Path(__file__).resolve().parents[2]


def _id(awal: str) -> str:
    return f"{awal}_g2br{uuid.uuid4().hex[:8]}"


@pytest.fixture
async def gudang(db):
    """Satu gudang dengan dua roll ber-tag."""
    wid = _id("wh")
    await db.warehouses.insert_one({"id": wid, "code": wid[-6:].upper(), "name": f"Gudang {wid[-4:]}", "active": True,
                                    "sharing_mode": "shared"})
    epc = []
    for i in range(2):
        rid, tid, e = _id("roll"), _id("tag"), f"E2B0{uuid.uuid4().hex[:20]}".upper()
        await db.inventory_rolls.insert_one({"id": rid, "roll_no": f"R-{rid[-6:]}", "warehouse_id": wid, "status": "available",
                                             "owner_entity_id": KSC, "length_remaining": 50, "rfid_tag_id": tid})
        await db.rfid_tags.insert_one({"id": tid, "epc": e, "roll_id": rid, "status": "active", "sku": "KN-UJI",
                                       "product_name": "Kain uji"})
        epc.append(e)
    return {"id": wid, "epc": epc}


@pytest.fixture
async def alat(klien, kepala_admin, akun, sesi, gudang):
    r = await klien.post("/api/handheld/devices", headers=kepala_admin, json={
        "name": "C5 uji opname", "warehouse_id": gudang["id"], "code": _id("C5"), "scope_level": "warehouse"})
    assert r.status_code == 200, r.text
    operator = await akun("warehouse", entitas=(KSC,))
    return {"Authorization": (await sesi(operator))["Authorization"], "X-Device-Key": r.json()["api_key"]}


async def _mulai(klien, h, gudang) -> dict:
    r = await klien.post("/api/rfid/cycle-count/start", headers=h, json={"warehouse_id": gudang["id"]})
    assert r.status_code == 200, r.text
    return r.json()


async def _pindai(klien, h, sid: str, epcs) -> None:
    r = await klien.post(f"/api/rfid/verify-sessions/{sid}/scan", headers=h, json={"epcs": list(epcs)})
    assert r.status_code == 200, r.text


async def _selesai(klien, h, sid: str):
    return await klien.post(f"/api/rfid/cycle-count/{sid}/complete", headers=h)


async def _sesi(db, sid: str) -> dict:
    return await db.rfid_verify_sessions.find_one({"id": sid}, {"_id": 0})


# ── Lewat HTTP: mulai → selesai → dikirim ulang ─────────────────────────────────────────────────────────────────────
async def test_opname_rfid_mulai_selesai_dikirim_ulang(klien, kepala_admin, db, gudang):
    s = await _mulai(klien, kepala_admin, gudang)
    await _pindai(klien, kepala_admin, s["id"], gudang["epc"][:1])
    r = await _selesai(klien, kepala_admin, s["id"])
    assert r.status_code == 200, r.text
    cc = r.json()
    assert (cc["expected_count"], cc["found_count"], cc["missing_count"]) == (2, 1, 1)
    d = await _sesi(db, s["id"])
    assert d["status"] == "completed" and "saga_lock" not in d and d["cycle_count_id"] == cc["id"]
    assert [h["status"] for h in d["status_history"]] == ["open", "completed"]
    lagi = await _selesai(klien, kepala_admin, s["id"])
    assert lagi.status_code == 400, lagi.text
    assert await db.rfid_cycle_counts.count_documents({"session_id": s["id"]}) == 1
    r = await klien.get(f"/api/rfid/cycle-counts/{cc['id']}", headers=kepala_admin)
    assert r.status_code == 200 and r.json()["cc_number"] == cc["cc_number"], r.text
    assert (await _mulai(klien, kepala_admin, gudang))["id"] != s["id"], "gudangnya bisa dihitung lagi"


async def test_opname_rfid_dari_alat_genggam(klien, alat, db, gudang):
    r = await klien.get(f"/api/handheld/tasks/cycle_count/{gudang['id']}/expected", headers=alat, params={"start": True})
    assert r.status_code == 200, r.text
    sid = r.json()["session_id"]
    assert sid, r.json()
    r = await klien.post("/api/handheld/batches", headers=alat, json={
        "client_batch_id": _id("b"), "kind": "cycle_count", "doc_id": gudang["id"], "session_id": sid,
        "reads": [{"epc": e} for e in gudang["epc"]]})
    assert r.status_code == 200, r.text
    minta = {"client_request_id": _id("req"), "session_id": sid}
    jalan = f"/api/handheld/tasks/cycle_count/{gudang['id']}/complete"
    r = await klien.post(jalan, headers=alat, json=minta)
    assert r.status_code == 200 and r.json()["status"] == "accepted", r.text
    assert r.json()["cycle_count"]["found_count"] == 2
    ulang = await klien.post(jalan, headers=alat, json=minta)                       # permintaan yang sama
    assert ulang.status_code == 200 and ulang.json()["cycle_count"]["cc_number"] == r.json()["cycle_count"]["cc_number"]
    baru = await klien.post(jalan, headers=alat, json={**minta, "client_request_id": _id("req")})
    assert baru.status_code == 200 and baru.json()["already_completed"] is True, baru.text
    d = await _sesi(db, sid)
    assert d["status"] == "completed" and d["result"] == "clean" and "saga_lock" not in d


# ── Sesi yang tertinggal terkunci: hasilnya sudah ada, sesinya belum ditutup ───────────────────────────────────────
async def _terkunci(klien, h, db, gudang, *, hasil: bool = True, dikunci: str = "") -> dict:
    s = await _mulai(klien, h, gudang)
    await _pindai(klien, h, s["id"], gudang["epc"][:1])
    await db.rfid_verify_sessions.update_one({"id": s["id"]}, {"$set": {"saga_lock": {
        "action": "cycle_count_complete", "by": "Uji", "started_at": dikunci or now_iso(), "token": "lk_uji"}}})
    if hasil:
        await db.rfid_cycle_counts.insert_one({
            "id": f"rcc_{s['id']}", "cc_number": f"CC-{s['id'][-6:]}", "session_id": s["id"], "warehouse_id": gudang["id"],
            "scope_entity_ids": s["scope_entity_ids"], "expected_count": 2, "found_count": 1, "missing_count": 1,
            "extra_count": 0, "accuracy_pct": 50.0, "simulated": False, "created_at": "2026-12-23T03:00:00+00:00"})
    return s


async def test_sesi_terkunci_bisa_diteruskan(klien, kepala_admin, db, gudang):
    s = await _terkunci(klien, kepala_admin, db, gudang)
    r = await _selesai(klien, kepala_admin, s["id"])
    assert r.status_code == 200 and r.json()["id"] == f"rcc_{s['id']}", r.text
    d = await _sesi(db, s["id"])
    assert d["status"] == "completed" and "saga_lock" not in d and d["cycle_count_id"] == f"rcc_{s['id']}"
    assert d["result"] == "with_issues" and d["missing"] == [gudang["epc"][1]], "isinya sama dengan sesi yang selesai biasa"
    assert d["completed_at"] == "2026-12-23T03:00:00+00:00"
    assert await db.rfid_cycle_counts.count_documents({"session_id": s["id"]}) == 1


async def test_sesi_terkunci_diteruskan_dari_alat_genggam(klien, kepala_admin, alat, db, gudang):
    r = await klien.get(f"/api/handheld/tasks/cycle_count/{gudang['id']}/expected", headers=alat, params={"start": True})
    sid = r.json()["session_id"]
    await db.rfid_verify_sessions.update_one({"id": sid}, {"$set": {"saga_lock": {
        "action": "cycle_count_complete", "by": "Uji", "started_at": now_iso(), "token": "lk_uji"}}})
    minta = {"client_request_id": _id("req"), "session_id": sid}
    jalan = f"/api/handheld/tasks/cycle_count/{gudang['id']}/complete"
    assert (await klien.post(jalan, headers=alat, json=minta)).status_code == 409, "terkunci tanpa hasil: tetap ditahan"
    await db.rfid_cycle_counts.insert_one({"id": f"rcc_{sid}", "cc_number": "CC-HH", "session_id": sid,
                                           "warehouse_id": gudang["id"], "scope_entity_ids": [KSC], "expected_count": 2,
                                           "found_count": 0, "accuracy_pct": 0.0, "created_at": now_iso()})
    r = await klien.post(jalan, headers=alat, json=minta)   # alat mengirim ulang permintaan yang sama
    assert r.status_code == 200 and r.json()["cycle_count"]["cc_number"] == "CC-HH", r.text
    assert (await _sesi(db, sid))["status"] == "completed"


async def test_sesi_yang_sedang_dihitung_tetap_ditahan(klien, kepala_admin, db, gudang):
    """Terkunci tanpa hasil = permintaan lain sedang menghitungnya; klik kedua tidak ikut menulis."""
    s = await _terkunci(klien, kepala_admin, db, gudang, hasil=False)
    r = await _selesai(klien, kepala_admin, s["id"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "SAGA_IN_PROGRESS", r.text
    assert (await _sesi(db, s["id"]))["status"] == "open"


# ── Pintu dan nama koleksinya ───────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("cara", ["tulis", "ambil", "tulis_banyak"])
async def test_pintu_tidak_menggagalkan_koleksi_di_luar_kamus(db, cara):
    """Koleksi yang tidak punya riwayat dokumen tetap ditulis: pencatat tidak boleh menggagalkan aksi utama."""
    x = _id("lain")
    await db.uji_g2b_lain.insert_one({"id": x, "status": "a"})
    r = await getattr(pintu_status, cara)("uji_g2b_lain", {"id": x, "status": "a"}, {"$set": {"status": "b"}})
    assert (r["status"] if cara == "ambil" else r.modified_count == 1 and "b") == "b"
    assert (await db.uji_g2b_lain.find_one({"id": x}))["status"] == "b"
    assert await db.doc_events.count_documents({"doc_id": x}) == 0


def _penjaga():
    spec = importlib.util.spec_from_file_location("verify_pintu_status",
                                                  AKAR / "scripts" / "guardrails" / "verify_pintu_status.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_semua_pemanggil_pintu_memakai_koleksi_yang_dikenal():
    """Sapuan statik: nama koleksi ditulis langsung, lewat konstanta, atau lewat parameter yang semua pengisinya terbaca."""
    p = _penjaga()
    panggilan, salah = p.koleksi_pintu()
    tertulis = sum(len(re.findall(r"\bpintu_status\.(?:tulis|ambil|tulis_banyak)\(", f.read_text(encoding="utf-8")))
                   for sub in ("routers", "services") for f in (AKAR / "backend" / sub).glob("*.py") if f.name != "pintu_status.py")
    assert len(panggilan) >= tertulis > 50, "setiap panggilan yang tertulis di kode ikut tersapu"
    assert not salah, "\n".join(salah)
    assert "rfid_verify_sessions" in {k for *_x, k in panggilan}, "nama yang datang lewat variabel ikut tersapu"
    assert {k for *_x, k in panggilan} <= set(kamus.KOLEKSI) | set(kamus.TANPA_KEJADIAN)


def test_penjaga_menangkap_nama_yang_tidak_dikenal():
    p = _penjaga()
    kasus = {
        "langsung": 'async def f():\n    await pintu_status.tulis("rfid_x", {}, {})',
        "bawaan parameter": 'async def f(kol="rfid_x"):\n    await pintu_status.ambil(kol, {}, {})',
        "diisi pemanggil": 'async def f(*, kol="sales_orders"):\n    await pintu_status.tulis(kol, {}, {})\n'
                           'async def g():\n    await f(kol="rfid_x")',
        "diisi pemanggil lewat posisi": 'async def f(kol):\n    await pintu_status.tulis(kol, {}, {})\n'
                                        'async def g():\n    await f("rfid_x")',
        "tidak terbaca": 'async def f(d):\n    await pintu_status.tulis(d["kol"], {}, {})',
    }
    for nama, src in kasus.items():
        ast.parse(src)
        assert p.koleksi_pintu({"services/uji.py": src})[1], nama
    baik = 'KOL = "visit_plans"\nasync def f(kol="sales_orders"):\n    await pintu_status.tulis(kol, {}, {})\n' \
           'async def g():\n    await f(kol=KOL)\n    await pintu_status.tulis(KOL, {}, {})'
    assert p.koleksi_pintu({"services/uji.py": baik})[1] == []
