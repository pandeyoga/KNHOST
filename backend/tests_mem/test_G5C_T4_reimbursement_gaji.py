"""G5-C (KK-1, O7-5) Tugas 4 — reimbursement karyawan LEWAT SLIP GAJI (dipilih per klaim).

Disetujui = jurnal pengakuan (Dr beban / Cr hutang reimburse, Tugas 3) + SATU masukan gaji DISAHKAN ke komponen gaji PT
yang akunnya = hutang reimburse (komponen dibuat HR, tidak ditebak). Jurnal gaji untuk komponen berakun mendebit akun
itu (`gl_service.payroll_journal_lines`), jadi hutang reimburse lunas lewat gaji dan beban tidak tercatat dua kali.
PT uji `ent_uji_g5c4`.

Hitungan tangan (U4): klaim Rp 200.000 lewat slip → jurnal pengakuan Dr 6-4600 150.000 + Dr 6-4100 50.000 / Cr 2-1650
200.000; slip memuat REIMBURSE 200.000 berakun 2-1650 → jurnal gaji Dr 2-1650 200.000 / Cr 2-1600 hutang gaji 200.000
→ saldo 2-1650 klaim = 0, beban tetap 200.000 (satu kali).
"""
import itertools

import pytest

from services import config_resolver as resolver
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
BASE = "/api/kas-kecil/reimbursement"
HARI = tanggal_buku()
PERIODE = "2026-12"
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    from pembantu import pt_uji
    eid = await pt_uji("G5C4")
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


@pytest.fixture(scope="module")
async def orang(pt, db, akun, sesi, peran_tanpa_acuan):
    r_k = await peran_tanpa_acuan({"reimbursement": ["view", "create"]}, label="Karyawan Slip T4")
    r_f = await peran_tanpa_acuan({"reimbursement": ["view", "create", "approve", "pay", "void"]},
                                  label="Finance Slip T4")
    k = await akun(r_k, entitas=(pt["id"],))
    tanpa_hr = await akun(r_k, entitas=(pt["id"],))
    f = await akun(r_f, entitas=(pt["id"],))
    await db.hr_employees.insert_one({"id": "emp_g5c4_andi", "code": "EMP-G5C4", "name": k["name"],
                                      "entity_id": pt["id"], "status": "active", "user_id": k["id"],
                                      "base_salary": 5_000_000})
    return {"k": k, "hk": await sesi(k, entitas=pt["id"]), "htanpa": await sesi(tanpa_hr, entitas=pt["id"]),
            "f": f, "hf": await sesi(f, entitas=pt["id"])}


async def _komponen(pt, kode="REIMBURSE", **kw):
    from services import hr_pay_components as comps
    return await comps.create_component(pt["id"], {"code": kode, "name": "Reimbursement", "kind": "pendapatan",
                                                   "calc": "masukan", "bucket": "other_earnings", "taxable": False,
                                                   "account_code": "2-1650", **kw}, {"name": "uji"})


def _isi(**kw):
    return {"lines": [{"tanggal": HARI, "category": "transportasi", "uraian": "Bensin kunjungan", "amount": 150_000},
                      {"tanggal": HARI, "category": "atk", "uraian": "Materai", "amount": 50_000}],
            "cara_bayar": "slip_gaji", "periode_gaji": PERIODE, **kw}


async def _klaim(klien, h, **kw):
    r = await klien.post(BASE, headers={**h, "Idempotency-Key": f"g5c4-{next(_n)}"}, json=_isi(**kw))
    assert r.status_code == 200, r.text
    return r.json()


async def _masukan(db, cid):
    return await db.hr_pay_inputs.find({"source_key": f"reimbursement:{cid}"}, {"_id": 0}).to_list(5)


async def test_G5C_T4_U1_tanpa_komponen_ditolak_saat_diajukan(klien, db, pt, orang):
    c = await _klaim(klien, orang["hk"])
    r = await klien.post(f"{BASE}/{c['id']}/ajukan", headers=orang["hk"])
    assert r.status_code == 409 and "Komponen gaji untuk reimbursement belum ada" in r.json()["detail"], r.text
    assert "2-1650" in r.json()["detail"]
    assert (await db.reimbursement_claims.find_one({"id": c["id"]}))["status"] == "draf"


async def test_G5C_T4_U2_pengguna_tanpa_data_karyawan(klien, db, pt, orang):
    await _komponen(pt)
    c = await _klaim(klien, orang["htanpa"])
    r = await klien.post(f"{BASE}/{c['id']}/ajukan", headers=orang["htanpa"])
    assert r.status_code == 400 and "belum tercatat sebagai karyawan HR" in r.json()["detail"], r.text


async def test_G5C_T4_U3_disetujui_satu_masukan_gaji(klien, db, pt, orang):
    c = await _klaim(klien, orang["hk"])
    assert (await klien.post(f"{BASE}/{c['id']}/ajukan", headers=orang["hk"])).status_code == 200
    r = await klien.post(f"{BASE}/{c['id']}/approve", headers=orang["hf"])
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["gl_status"] == "posted" and j["hutang"]["status"] == "lewat_gaji"
    assert j["hutang"]["komponen_gaji"] == "REIMBURSE" and j["gaji"]["status"] == "approved"
    m = await _masukan(db, c["id"])
    assert len(m) == 1
    assert (m[0]["employee_id"], m[0]["pay_period"], m[0]["component_code"], m[0]["amount"], m[0]["status"],
            m[0]["source_type"]) == ("emp_g5c4_andi", PERIODE, "REIMBURSE", 200_000, "approved", "reimbursement")
    je = await db.journal_entries.find_one({"source_type": "reimbursement_claim", "source_id": c["id"]}, {"_id": 0})
    assert {(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]} == {
        ("6-4600", 150_000.0, 0.0), ("6-4100", 50_000.0, 0.0), ("2-1650", 0.0, 200_000.0)}
    assert (await klien.post(f"{BASE}/{c['id']}/approve", headers=orang["hf"])).status_code == 200
    assert len(await _masukan(db, c["id"])) == 1   # setujui ulang tidak menggandakan masukan
    # bayar Finance untuk klaim lewat slip → ditolak
    r = await klien.post(f"{BASE}/{c['id']}/bayar", headers=orang["hf"], json={"account_id": ""})
    assert r.status_code == 409 and "slip gaji" in r.json()["detail"], r.text


async def test_G5C_T4_U4_jurnal_gaji_mendebit_hutang_reimburse(klien, db, pt, orang):
    from services import gl_service as gl
    from services import hr_pay_components as comps
    komp = (await comps.components_for(pt["id"]))["REIMBURSE"]
    baris = comps.input_line(komp, {"amount": 200_000, "label": "Reimbursement RMB"})
    assert baris["account_code"] == "2-1650" and baris["kind"] == "pendapatan" and not baris.get("taxable")
    lines = gl.payroll_journal_lines([{"components": [baris], "net": 200_000.0}], entity_id=pt["id"])
    assert {(ln["account_code"], ln["debit"], ln["credit"]) for ln in lines} == {
        ("2-1650", 200_000.0, 0.0), (gl.ACC_HUTANG_GAJI, 0.0, 200_000.0)}


async def test_G5C_T4_U5_anulir_membatalkan_masukan_gaji(klien, db, pt, orang):
    c = await _klaim(klien, orang["hk"])
    assert (await klien.post(f"{BASE}/{c['id']}/ajukan", headers=orang["hk"])).status_code == 200
    assert (await klien.post(f"{BASE}/{c['id']}/approve", headers=orang["hf"])).status_code == 200
    r = await klien.post(f"{BASE}/{c['id']}/anulir", headers=orang["hf"], json={"alasan": "klaim dobel bulan lalu"})
    assert r.status_code == 200 and r.json()["status"] == "dianulir", r.text
    m = (await _masukan(db, c["id"]))[0]
    assert m["status"] == "cancelled" and "dianulir" in m["cancel_reason"]
    assert await db.journal_entries.count_documents({"source_type": "reimbursement_claim_reversal",
                                                     "source_id": c["id"]}) == 1


async def test_G5C_T4_U6_masukan_sudah_masuk_penggajian_tidak_bisa_dianulir(klien, db, pt, orang):
    c = await _klaim(klien, orang["hk"])
    assert (await klien.post(f"{BASE}/{c['id']}/ajukan", headers=orang["hk"])).status_code == 200
    assert (await klien.post(f"{BASE}/{c['id']}/approve", headers=orang["hf"])).status_code == 200
    m = (await _masukan(db, c["id"]))[0]
    await db.hr_payroll_runs.insert_one({"id": "run_g5c4", "number": "UJI/PAY-00001", "entity_id": pt["id"],
                                         "period": PERIODE, "run_type": "regular", "status": "posted"})
    await db.hr_pay_inputs.update_one({"id": m["id"]}, {"$set": {"status": "used", "used_run_id": "run_g5c4",
                                                                 "used_run_number": "UJI/PAY-00001"}})
    r = await klien.post(f"{BASE}/{c['id']}/anulir", headers=orang["hf"], json={"alasan": "terlambat sadar"})
    assert r.status_code == 409 and "UJI/PAY-00001" in r.json()["detail"], r.text
    assert (await db.reimbursement_claims.find_one({"id": c["id"]}))["status"] == "disetujui"
    assert not await db.journal_entries.count_documents({"source_type": "reimbursement_claim_reversal",
                                                         "source_id": c["id"]})
    # laporan hutang reimburse: hutang klaim ini sudah lunas lewat jurnal gaji yang diposting → tidak terhitung
    r = await klien.get("/api/cash-advance-settlements/reimburse-payables", headers=pt["h"])
    assert all(x["id"] != c["id"] for x in r.json()["items"])


async def test_G5C_T4_U7_laporan_memuat_klaim_slip_yang_belum_diproses(klien, db, pt, orang):
    c = await _klaim(klien, orang["hk"])
    assert (await klien.post(f"{BASE}/{c['id']}/ajukan", headers=orang["hk"])).status_code == 200
    assert (await klien.post(f"{BASE}/{c['id']}/approve", headers=orang["hf"])).status_code == 200
    r = await klien.get("/api/cash-advance-settlements/reimburse-payables", headers=pt["h"])
    baris = [x for x in r.json()["items"] if x["id"] == c["id"]]
    assert baris and baris[0]["sumber"] == "klaim_gaji" and baris[0]["amount"] == 200_000


async def test_G5C_T4_U8_komponen_kena_pajak_atau_ganda_ditolak(klien, db, pt, orang):
    from services import hr_pay_components as comps
    kedua = await _komponen(pt, kode="REIMBURSE_B")
    c = await _klaim(klien, orang["hk"])
    r = await klien.post(f"{BASE}/{c['id']}/ajukan", headers=orang["hk"])
    assert r.status_code == 409 and "lebih dari satu komponen" in r.json()["detail"], r.text
    await db.hr_pay_components.update_one({"id": kedua["id"]}, {"$set": {"is_active": False}})
    await db.hr_pay_components.update_one({"entity_id": pt["id"], "code": "REIMBURSE"}, {"$set": {"taxable": True}})
    try:
        r = await klien.post(f"{BASE}/{c['id']}/ajukan", headers=orang["hk"])
        assert r.status_code == 409 and "kena pajak" in r.json()["detail"], r.text
    finally:
        await db.hr_pay_components.update_one({"entity_id": pt["id"], "code": "REIMBURSE"},
                                              {"$set": {"taxable": False}})
    assert (await klien.post(f"{BASE}/{c['id']}/ajukan", headers=orang["hk"])).status_code == 200
    _ = comps


async def test_G5C_T4_U9_nominal_bersen_dan_pengaturan_hanya_slip(klien, db, pt, orang):
    c = await _klaim(klien, orang["hk"], lines=[{"tanggal": HARI, "category": "atk", "uraian": "Kertas",
                                                 "amount": 10_500.5}])
    r = await klien.post(f"{BASE}/{c['id']}/ajukan", headers=orang["hk"])
    assert r.status_code == 400 and "rupiah bulat" in r.json()["detail"], r.text
    await resolver.set_value("kas.reimbursement_cara_bayar", "slip_gaji", scope_type="entity", scope_id=pt["id"],
                             actor="uji", reason="uji G5-C T4")
    try:
        r = await klien.post(BASE, headers=orang["hk"], json=_isi(cara_bayar="finance"))
        assert r.status_code == 400 and "tidak dipakai" in r.json()["detail"], r.text
        r = await klien.post(BASE, headers=orang["hk"], json=_isi(periode_gaji="12-2026"))
        assert r.status_code == 400 and "periode" in r.json()["detail"].lower(), r.text
    finally:
        await resolver.clear_layer("kas.reimbursement_cara_bayar", scope_type="entity", scope_id=pt["id"],
                                   actor="uji", reason="pulihkan")
