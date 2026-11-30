"""G6-D T6 (kartu pihak Bagian 4, E8; rancangan §6 "Jurnal manual") — jurnal manual ke akun pihak WAJIB memilih pihak
milik PT itu.

Bila pengaturan PK-36 `gl.jurnal_manual_akun_kontrol` = izinkan (akun pihak wajib semuanya akun kontrol sejak T5), baris
akun pihak wajib membawa `party_type` + `party_id`: pelanggan milik PT (pemilik data = PT itu, atau sudah bersaldo piutang di
PT itu), pemasok aktif bukan PT grup, atau mitra makloon. Baris dicap `party_src="pemanggil"`. Usulan jurnal dua orang
(KF-T6) menyimpan pihaknya. Pilihan pihak layar: `GET /api/gl/party-options` (`accounting.create`).

Persiapan: pelanggan/pemasok = FIXTURE; jurnal & pilihan pihak = ALUR API; pengaturan PK-36 izinkan per PT (resolver).

    python -m pytest backend/tests_mem/test_G6D_T6_jurnal_manual.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import pytest

from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
HARI_INI = tanggal_buku()
C_KSC, C_KANDA, S1, M1 = "cus_g6d6_ksc", "cus_g6d6_kanda", "sup_g6d6", "mkl_g6d6"
KUNCI = "gl.jurnal_manual_akun_kontrol"


def _jurnal(baris, ket="uji G6-D T6"):
    return {"date": HARI_INI, "description": ket, "lines": [
        {"account_code": a, "debit": d, "credit": k, "description": ket, **lain} for a, d, k, lain in baris]}


@pytest.fixture(scope="module")
async def siap(db):
    from services import config_resolver as cfg
    await db.customers.insert_many([{"id": C_KSC, "name": "Toko Satu G6D6", "code": "TS6", "entity_id": KSC,
                                     "status": "active"},
                                    {"id": C_KANDA, "name": "Toko Dua G6D6", "code": "TD6", "entity_id": KANDA,
                                     "status": "active"}])
    await db.suppliers.insert_one({"id": S1, "name": "Pemasok G6D6", "code": "PG6", "status": "active"})
    await db.makloons.insert_one({"id": M1, "name": "Mitra Celup G6D6", "status": "active"})
    await cfg.set_value(KUNCI, "izinkan", scope_type="entity", scope_id=KSC, reason="uji G6-D T6")
    yield True
    await cfg.clear_layer(KUNCI, scope_type="entity", scope_id=KSC, actor="uji", reason="pulihkan uji G6-D T6")


async def test_G6D_T6_U1_tanpa_pihak_400(klien, kepala_admin, siap):
    r = await klien.post("/api/gl/journal", headers=kepala_admin,
                         json=_jurnal([("6-4000", 50_000, 0, {}), ("2-1400", 0, 50_000, {})]))
    assert r.status_code == 400, r.text
    assert "2-1400" in r.json()["detail"] and "wajib memilih pelanggan" in r.json()["detail"]
    r = await klien.post("/api/gl/journal", headers=kepala_admin, json=_jurnal(
        [("6-4000", 50_000, 0, {}), ("2-1400", 0, 50_000, {"party_type": "pemasok", "party_id": S1})]))
    assert r.status_code == 400 and "wajib memilih pelanggan" in r.json()["detail"], r.text


async def test_G6D_T6_U2_pihak_PT_lain_atau_tak_terdaftar_400(klien, kepala_admin, siap):
    for pid in (C_KANDA, "cus_tidak_ada"):
        r = await klien.post("/api/gl/journal", headers=kepala_admin, json=_jurnal(
            [("6-4000", 50_000, 0, {}), ("2-1400", 0, 50_000, {"party_type": "pelanggan", "party_id": pid})]))
        assert r.status_code == 400, r.text
        assert "tidak terdaftar di PT ini" in r.json()["detail"], r.json()


async def test_G6D_T6_U3_berpihak_tercap_pemanggil(klien, db, kepala_admin, siap):
    r = await klien.post("/api/gl/journal", headers=kepala_admin, json=_jurnal(
        [("6-4000", 50_000, 0, {"party_type": "pelanggan", "party_id": C_KSC}),     # akun bukan pihak: dibuang
         ("2-1400", 0, 30_000, {"party_type": "pelanggan", "party_id": C_KSC}),
         ("2-1100", 0, 20_000, {"party_type": "pemasok", "party_id": M1})]))       # mitra makloon = pemasok
    assert r.status_code == 200, r.text
    je = await db.journal_entries.find_one({"id": r.json()["id"]}, {"_id": 0})
    b = {ln["account_code"]: ln for ln in je["lines"]}
    assert not any(k.startswith("party_") for k in b["6-4000"])
    assert (b["2-1400"]["party_type"], b["2-1400"]["party_id"], b["2-1400"]["party_src"], b["2-1400"]["party_status"]) \
        == ("pelanggan", C_KSC, "pemanggil", "ada")
    assert (b["2-1100"]["party_type"], b["2-1100"]["party_id"]) == ("pemasok", M1)
    akun = {a["code"]: a for a in (await klien.get("/api/gl/accounts", headers=kepala_admin,
                                                   params={"entity_id": KSC})).json()}
    assert (akun["2-1400"]["party_types"], akun["2-1400"]["party_required"]) == (["pelanggan"], True)
    assert (akun["1-1400"]["party_types"], akun["1-1400"]["party_required"]) == (["pemasok", "karyawan"], False)
    assert (akun["6-4000"]["party_types"], akun["6-4000"]["party_required"]) == ([], False)


async def test_G6D_T6_U4_usulan_dua_orang_membawa_pihak(db, siap):
    from schemas_finance import JournalEntryCreate
    from services import journal_proposal_service as jps
    pengusul = {"id": "usr_g6d6_a", "name": "Ani Pengusul", "role": "finance"}
    penyetuju = {"id": "usr_g6d6_b", "name": "Budi Penyetuju", "role": "finance"}
    prop = await jps.ajukan(JournalEntryCreate(**_jurnal(
        [("6-4000", 40_000, 0, {}), ("2-1450", 0, 40_000, {"party_type": "pelanggan", "party_id": C_KSC})])),
        pengusul, KSC, True)
    assert prop["payload"]["lines"][1]["party_id"] == C_KSC
    hasil = await jps.setujui(prop["id"], penyetuju, True)
    ln = next(x for x in hasil["journal"]["lines"] if x["account_code"] == "2-1450")
    assert (ln["party_id"], ln["party_src"]) == (C_KSC, "pemanggil")


async def test_G6D_T6_U5_pilihan_pihak_berizin_dan_milik_PT(klien, kepala_admin, sesi, akun, peran_tanpa_acuan,
                                                          peran_manajer_kosong, siap):
    r = await klien.get("/api/gl/party-options", headers=kepala_admin, params={"party_type": "pelanggan", "q": "G6D6"})
    assert r.status_code == 200, r.text
    assert [x["id"] for x in r.json()["items"]] == [C_KSC]                   # pelanggan PT lain tidak ditawarkan
    r = await klien.get("/api/gl/party-options", headers=kepala_admin, params={"party_type": "pemasok", "q": "G6D6"})
    assert {x["id"] for x in r.json()["items"]} == {S1, M1}
    r = await klien.get("/api/gl/party-options", headers=kepala_admin, params={"party_type": "lain"})
    assert r.status_code == 400
    ta = await peran_tanpa_acuan({"accounting": ["create"]})
    h = await sesi(await akun(ta))
    assert (await klien.get("/api/gl/party-options", headers=h, params={"party_type": "pelanggan"})).status_code == 200
    h = await sesi(await akun(await peran_manajer_kosong()))
    assert (await klien.get("/api/gl/party-options", headers=h, params={"party_type": "pelanggan"})).status_code == 403


async def test_G6D_T6_U6_karyawan_milik_PT_dan_aktif(klien, db, kepala_admin, siap):
    """Tinjauan T6 I1 (probe P2): pihak karyawan jurnal manual = karyawan PT itu (master `entity_id` atau penugasan sah
    `hr_employee_assignments` disahkan — aturan `reimbursement_service._karyawan_di_pt`) yang masih aktif; daftar pilihan
    disaring sama."""
    from services import gl_service as gl
    e_ksc, e_tugas, e_kanda, e_keluar = "emp_g6d6_ksc", "emp_g6d6_tugas", "emp_g6d6_kanda", "emp_g6d6_keluar"
    await db.hr_employees.insert_many([   # FIXTURE
        {"id": e_ksc, "name": "Karyawan KSC G6D6", "status": "active", "entity_id": KSC},
        {"id": e_tugas, "name": "Karyawan Tugas G6D6", "status": "active", "entity_id": KANDA},
        {"id": e_kanda, "name": "Karyawan Kanda G6D6", "status": "active", "entity_id": KANDA},
        {"id": e_keluar, "name": "Karyawan Keluar G6D6", "status": "resigned", "entity_id": KSC}])
    await db.hr_employee_assignments.insert_one({"id": "hasg_g6d6", "employee_id": e_tugas, "entity_id": KSC,
                                                 "status": "approved"})
    assert {e: bool(await gl.pihak_milik_pt("karyawan", e, KSC)) for e in (e_ksc, e_tugas, e_kanda, e_keluar)} == {
        e_ksc: True, e_tugas: True, e_kanda: False, e_keluar: False}
    opsi = {o["id"] for o in await gl.pilihan_pihak("karyawan", KSC, "G6D6")}
    assert opsi == {e_ksc, e_tugas}, opsi
    for e in (e_kanda, e_keluar):
        r = await klien.post("/api/gl/journal", headers=kepala_admin, json=_jurnal(
            [("1-1400", 20_000, 0, {"party_type": "karyawan", "party_id": e}), ("1-1100", 0, 20_000, {})]))
        assert r.status_code == 400 and "tidak terdaftar di PT ini" in r.json()["detail"], (e, r.text)
    r = await klien.post("/api/gl/journal", headers=kepala_admin, json=_jurnal(
        [("1-1400", 20_000, 0, {"party_type": "karyawan", "party_id": e_tugas}), ("1-1100", 0, 20_000, {})]))
    assert r.status_code == 200, r.text
    # pelanggan nonaktif: server menolak, sama dengan daftar pilihan yang tidak menawarkannya
    await db.customers.insert_one({"id": "cus_g6d6_off", "name": "Toko Tutup G6D6", "entity_id": KSC,
                                   "status": "inactive"})
    assert await gl.pihak_milik_pt("pelanggan", "cus_g6d6_off", KSC) is None
    assert "cus_g6d6_off" not in {o["id"] for o in await gl.pilihan_pihak("pelanggan", KSC, "G6D6")}
