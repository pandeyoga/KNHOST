"""G5-C (KK-1) Tugas 2 — pengeluaran kas kecil di atas batas LOKASI → orang kedua (O7-2, O0-1, M7 a).

`kontrol.pengeluaran_kas_kecil.{min_orang,batas_nominal}` (bawaan "1" + Rp 1.000.000, batas berlapis grup → PT → lokasi
rekening kas kecil). Di atas batas: pengajuan `menunggu_persetujuan` tanpa kas, potret keputusan dibekukan; orang kedua
(`petty_expense.approve`) menyetujui → kas + jurnal atas nama pengaju. PT uji `ent_uji_g5c2`.

Hitungan tangan (U2): lokasi A memakai batas PT Rp 1.000.000 → belanja Rp 800.000 langsung dicatat, Rp 1.200.000
diajukan; lokasi B diatur Rp 300.000 → belanja Rp 400.000 diajukan.
"""
import itertools

import pytest

import config_registry as registry
from services import config_resolver as resolver
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
BASE = "/api/kas-kecil/pengeluaran"
KK_A, KK_B = "ba_g5c2_a", "ba_g5c2_b"
HARI = tanggal_buku()
_n = itertools.count(1)


@pytest.fixture(scope="module", autouse=True)
def _unggahan_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("unggahan_kas_kecil_t2"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    from pembantu import pt_uji
    eid = await pt_uji("G5C2")
    for rid, loc in ((KK_A, "loc_g5c2_a"), (KK_B, "loc_g5c2_b")):
        await db.bank_accounts.insert_one({"id": rid, "name": f"Kas Kecil {loc}", "account_type": "cash",
                                           "cash_type": "kas_kecil", "entity_id": eid, "location_id": loc,
                                           "is_active": True, "status": "active", "opening_balance": 50_000_000})
    await resolver.set_value("kontrol.pengeluaran_kas_kecil.batas_nominal", 300_000, scope_type="location",
                             scope_id=resolver.lokasi_scope_id(eid, "loc_g5c2_b"), actor="uji", reason="uji G5-C T2")
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


@pytest.fixture(scope="module")
async def dua_orang(pt, akun, sesi, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"petty_expense": ["view", "create", "approve"]}, label="Kasir Kecil T2")
    u1 = await akun(rid, entitas=(pt["id"],))
    u2 = await akun(rid, entitas=(pt["id"],))
    return {"u1": u1, "u2": u2, "h1": await sesi(u1, entitas=pt["id"]), "h2": await sesi(u2, entitas=pt["id"])}


def _isi(**kw):
    return {"tanggal": HARI, "account_id": KK_A, "category": "transportasi", "uraian": "Sewa mobil antar kain",
            "amount": 800_000, **kw}


async def _draf(klien, h, **kw):
    r = await klien.post(BASE, headers={**h, "Idempotency-Key": f"g5c2-{next(_n)}"}, json=_isi(**kw))
    assert r.status_code == 200, r.text
    return r.json()


async def _catat(klien, h, doc_id):
    return await klien.post(f"{BASE}/{doc_id}/catat", headers=h)


async def _kas(db, doc_id):
    return await db.cash_transactions.find({"ref_type": "petty_expense", "ref_id": doc_id,
                                            "status": {"$ne": "void"}}, {"_id": 0}).to_list(10)


async def test_G5C_T2_U1_kunci_kontrol_berlapis_lokasi(klien, kepala_admin, pt):
    k = registry.require("kontrol.pengeluaran_kas_kecil.batas_nominal")
    assert k["default"] == 1_000_000 and "location" in k["scopes"]
    assert registry.require("kontrol.pengeluaran_kas_kecil.min_orang")["default"] == "1"
    r = await klien.get("/api/kontrol/aturan", headers=kepala_admin, params={"entity_id": pt["id"]})
    baris = {x["aksi"]: x for x in r.json()["rows"]}
    assert baris["pengeluaran_kas_kecil"]["batas_nominal"] == 1_000_000
    from config_catalog_kontrol import izin_putus
    assert izin_putus("pengeluaran_kas_kecil") == (("petty_expense", "approve"),)
    from permissions_config import DEFAULT_PERMISSIONS
    assert "pengeluaran_kas_kecil" in DEFAULT_PERMISSIONS["admin"]["putus_sendiri"]
    assert "approve" in DEFAULT_PERMISSIONS["finance"]["petty_expense"]
    from services import petty_expense_service as pes
    assert await pes.batas_lokasi(pt["id"], "loc_g5c2_a") == 1_000_000
    assert await pes.batas_lokasi(pt["id"], "loc_g5c2_b") == 300_000
    assert await pes.batas_lokasi("ent_ksc", "loc_g5c2_b") == 1_000_000   # PT lain tidak ikut
    r = await klien.get(f"{BASE}/aturan", headers=pt["h"], params={"account_id": KK_B})
    assert r.json()["batas_orang_kedua"] == 300_000 and r.json()["min_orang"] == "1"


async def test_G5C_T2_U2_di_bawah_langsung_di_atas_diajukan_per_lokasi(klien, db, pt, dua_orang):
    a = await _draf(klien, dua_orang["h1"])
    r = await _catat(klien, dua_orang["h1"], a["id"])
    assert r.status_code == 200 and r.json()["status"] == "dicatat", r.text
    b = await _draf(klien, dua_orang["h1"], amount=1_200_000)
    r = await _catat(klien, dua_orang["h1"], b["id"])
    assert r.status_code == 200 and r.json()["status"] == "menunggu_persetujuan", r.text
    p = r.json()["kontrol_potret"]
    assert p["dua_orang"] is True and p["batas_nominal"] == 1_000_000 and p["sebab"] == "batas_nominal"
    assert p["location_id"] == "loc_g5c2_a"
    assert await _kas(db, b["id"]) == []
    c = await _draf(klien, dua_orang["h1"], account_id=KK_B, amount=400_000)
    r = await _catat(klien, dua_orang["h1"], c["id"])
    assert r.json()["status"] == "menunggu_persetujuan" and r.json()["kontrol_potret"]["batas_nominal"] == 300_000
    # kirim ulang catat = pengajuan yang sama
    r = await _catat(klien, dua_orang["h1"], c["id"])
    assert r.status_code == 200 and r.json()["status"] == "menunggu_persetujuan"
    # antrean Pusat Persetujuan menghitungnya
    from services import approval_backlog_service as abs_
    q = next(x for x in abs_.QUEUES if x[0] == "petty_expense")
    assert await db[q[3]].count_documents({**q[4], "entity_id": pt["id"]}) >= 2


async def test_G5C_T2_U3_pengaju_tidak_menyetujui_sendiri_orang_lain_boleh(klien, db, pt, dua_orang):
    d = await _draf(klien, dua_orang["h1"], amount=1_500_000)
    assert (await _catat(klien, dua_orang["h1"], d["id"])).json()["status"] == "menunggu_persetujuan"
    r = await klien.post(f"{BASE}/{d['id']}/approve", headers=dua_orang["h1"])
    assert r.status_code == 403 and "orang lain" in r.json()["detail"], r.text
    assert await _kas(db, d["id"]) == []
    r = await klien.post(f"{BASE}/{d['id']}/approve", headers=dua_orang["h2"])
    assert r.status_code == 200 and r.json()["status"] == "dicatat", r.text
    kas = await _kas(db, d["id"])
    assert len(kas) == 1 and kas[0]["created_by"] == dua_orang["u1"]["name"]
    assert kas[0]["disetujui_oleh"] == dua_orang["u2"]["name"] and kas[0]["gl_status"] == "posted"
    j = r.json()
    assert j["disetujui_oleh"] == dua_orang["u2"]["name"] and j["kas"]["number"] == kas[0]["number"]
    # setujui ulang = keadaan yang sama, tanpa kas kedua
    assert (await klien.post(f"{BASE}/{d['id']}/approve", headers=dua_orang["h2"])).status_code == 200
    assert len(await _kas(db, d["id"])) == 1


async def test_G5C_T2_U4_satu_pemegang_dan_izin_putus_sendiri(klien, db, pt, dua_orang, monkeypatch):
    # Admin memegang `putus_sendiri.pengeluaran_kas_kecil` (bawaan) → boleh menyetujui pengajuannya sendiri, tercatat
    d = await _draf(klien, pt["h"], amount=1_100_000)
    assert (await _catat(klien, pt["h"], d["id"])).json()["status"] == "menunggu_persetujuan"
    r = await klien.post(f"{BASE}/{d['id']}/approve", headers=pt["h"])
    assert r.status_code == 200 and r.json()["status"] == "dicatat", r.text
    jejak = await db.approval_matrix_log.find_one({"stage": "pengeluaran_kas_kecil", "doc_id": d["id"]}, {"_id": 0})
    assert jejak and "sendiri" in jejak["outcome"], jejak
    # satu-satunya pemegang izin memutus di PT ini (O0-1) → boleh sendiri
    from services import dual_control

    async def _nol(*a, **k):
        return 0
    monkeypatch.setattr(dual_control, "pemegang_lain", _nol)
    d2 = await _draf(klien, dua_orang["h1"], amount=1_300_000)
    assert (await _catat(klien, dua_orang["h1"], d2["id"])).json()["status"] == "menunggu_persetujuan"
    r = await klien.post(f"{BASE}/{d2['id']}/approve", headers=dua_orang["h1"])
    assert r.status_code == 200, r.text
    jejak = await db.approval_matrix_log.find_one({"stage": "pengeluaran_kas_kecil", "doc_id": d2["id"]}, {"_id": 0})
    assert jejak and "satu-satunya pemegang izin" in jejak["outcome"], jejak


async def test_G5C_T2_U5_potret_dibekukan_batas_diubah_sesudah_diajukan(klien, db, pt, dua_orang):
    d = await _draf(klien, dua_orang["h1"], amount=1_400_000)
    assert (await _catat(klien, dua_orang["h1"], d["id"])).json()["status"] == "menunggu_persetujuan"
    await resolver.set_value("kontrol.pengeluaran_kas_kecil.batas_nominal", 5_000_000, scope_type="entity",
                             scope_id=pt["id"], actor="uji", reason="uji G5-C T2")
    try:
        # batas naik sesudah diajukan: pengajuan tetap butuh orang kedua (potret), pengaju tetap tidak bisa sendiri
        r = await klien.post(f"{BASE}/{d['id']}/approve", headers=dua_orang["h1"])
        assert r.status_code == 403, r.text
        # pengeluaran baru sebesar itu kini langsung dicatat
        d2 = await _draf(klien, dua_orang["h1"], amount=1_400_000)
        assert (await _catat(klien, dua_orang["h1"], d2["id"])).json()["status"] == "dicatat"
    finally:
        await resolver.clear_layer("kontrol.pengeluaran_kas_kecil.batas_nominal", scope_type="entity",
                                   scope_id=pt["id"], actor="uji", reason="pulihkan")


async def test_G5C_T2_U6_tolak_dan_batal_pengajuan(klien, db, pt, dua_orang):
    d = await _draf(klien, dua_orang["h1"], amount=2_000_000)
    assert (await _catat(klien, dua_orang["h1"], d["id"])).json()["status"] == "menunggu_persetujuan"
    r = await klien.post(f"{BASE}/{d['id']}/reject", headers=dua_orang["h1"], json={"alasan": "salah input saya"})
    assert r.status_code == 403 and "Batal" in r.json()["detail"], r.text
    r = await klien.post(f"{BASE}/{d['id']}/reject", headers=dua_orang["h2"], json={"alasan": "x"})
    assert r.status_code == 400, r.text
    r = await klien.post(f"{BASE}/{d['id']}/reject", headers=dua_orang["h2"], json={"alasan": "nota tidak jelas"})
    assert r.status_code == 200 and r.json()["status"] == "ditolak", r.text
    assert (await klien.post(f"{BASE}/{d['id']}/approve", headers=dua_orang["h2"])).status_code == 409
    d2 = await _draf(klien, dua_orang["h1"], amount=2_000_000)
    assert (await _catat(klien, dua_orang["h1"], d2["id"])).json()["status"] == "menunggu_persetujuan"
    r = await klien.post(f"{BASE}/{d2['id']}/batal", headers=dua_orang["h1"], json={"alasan": "tidak jadi sewa"})
    assert r.status_code == 200 and r.json()["status"] == "dibatalkan", r.text
    assert await _kas(db, d["id"]) == [] and await _kas(db, d2["id"]) == []


async def test_G5C_T2_U7_bukti_wajib_bila_perlu_persetujuan(klien, db, pt, dua_orang):
    await resolver.set_value("kas.pengeluaran_lampiran", "di_atas_batas", scope_type="entity", scope_id=pt["id"],
                             actor="uji", reason="uji G5-C T2")
    try:
        kecil = await _draf(klien, dua_orang["h1"], amount=200_000)
        assert (await _catat(klien, dua_orang["h1"], kecil["id"])).json()["status"] == "dicatat"   # di bawah batas
        besar = await _draf(klien, dua_orang["h1"], amount=1_600_000)
        r = await _catat(klien, dua_orang["h1"], besar["id"])
        assert r.status_code == 400 and "sebelum pengeluaran ini diajukan" in r.json()["detail"], r.text
        png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
        r = await klien.post(f"{BASE}/{besar['id']}/lampiran", headers=dua_orang["h1"],
                             files={"file": ("nota.png", png, "image/png")})
        assert r.status_code == 200, r.text
        assert (await _catat(klien, dua_orang["h1"], besar["id"])).json()["status"] == "menunggu_persetujuan"
    finally:
        await resolver.clear_layer("kas.pengeluaran_lampiran", scope_type="entity", scope_id=pt["id"], actor="uji",
                                   reason="pulihkan")


async def test_G5C_T2_U8_setujui_memeriksa_ulang_periode(klien, db, pt, dua_orang):
    from pembantu import tutup_periode
    d = await _draf(klien, dua_orang["h1"], amount=1_700_000, tanggal="2026-07-20")
    assert (await _catat(klien, dua_orang["h1"], d["id"])).json()["status"] == "menunggu_persetujuan"
    c = await tutup_periode(pt["id"], "2026-07")
    try:
        r = await klien.post(f"{BASE}/{d['id']}/approve", headers=dua_orang["h2"])
        assert r.status_code == 409 and "tetap menunggu" in r.json()["detail"], r.text
        assert await _kas(db, d["id"]) == []
        assert (await db.petty_expenses.find_one({"id": d["id"]}))["status"] == "menunggu_persetujuan"
    finally:
        await db.period_closings.delete_one({"id": c["id"]})


async def test_G5C_T2_U9_tanpa_izin_setujui_403(klien, db, pt, akun, sesi, peran_tanpa_acuan, dua_orang):
    d = await _draf(klien, dua_orang["h1"], amount=1_800_000)
    assert (await _catat(klien, dua_orang["h1"], d["id"])).json()["status"] == "menunggu_persetujuan"
    rid = await peran_tanpa_acuan({"petty_expense": ["view", "create"]}, label="Pencatat Saja T2")
    u = await akun(rid, entitas=(pt["id"],))
    h = await sesi(u, entitas=pt["id"])
    assert (await klien.post(f"{BASE}/{d['id']}/approve", headers=h)).status_code == 403
    assert (await klien.post(f"{BASE}/{d['id']}/reject", headers=h, json={"alasan": "bukan wewenang"})).status_code == 403


async def test_G5C_T2_U10_migrasi_pemegang_cash_approve(klien, db, kepala_admin):
    from services.custom_role_service import G5C_MIGRATION_ID, migrate_g5c_kas_kecil_permission
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Penyetuju Kas G5C", "base_role": "", "permissions": {"cash": ["view", "approve"]},
        "description": "peran uji"})
    rid = (r.json().get("role") or r.json())["id"]
    await db.permission_settings.update_one({"id": "default"}, {"$pull": {"migrations_applied": G5C_MIGRATION_ID}})
    hasil = await migrate_g5c_kas_kecil_permission()
    assert rid in hasil["diberi"]
    rec = await db.permission_settings.find_one({"id": "default"})
    assert sorted(rec["matrix"][rid]["petty_expense"]) == ["approve", "view"]
