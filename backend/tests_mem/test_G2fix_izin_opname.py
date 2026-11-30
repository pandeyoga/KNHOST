"""G2-fix (tinjauan akhir G2, izin Important 3; keputusan pemilik M7 c) — selisih opname sampai toleransi PT DIBUKUKAN
SENDIRI oleh penghitung saat hitungan disimpan.

M7 (c): "Selisih sampai toleransi (mis. Rp5.000; angkanya per PT) dibukukan sendiri; di atas itu tetap orang kedua."
G2-C1 hanya melonggarkan pembanding "penghitung ≠ penyetuju": kasir showroom tetap butuh izin `cash.approve` dan aksi
kedua. Kini `POST /api/cash-counts` (izin `cash.create`) membukukan selisih yang |selisih| ≤ `kontrol.selisih_kas.
batas_nominal` (> 0) dengan `kontrol.selisih_kas.min_orang` = 1 sebagai selisih kas (akun `kas_bank.selisih_kas`, sama
dengan Setujui), lewat pintu kas tunggal; di atas toleransi / toleransi 0 → menunggu orang kedua seperti sebelumnya.
Kontrak posting `02_STANDAR` §1: PERIKSA gagal (periode tertutup, akun nonaktif) → tanpa kas & jurnal, opname tetap
menunggu orang kedua (alasan di `terbit_error`); jurnal gagal sesudah kas → kas tercatat, Posting Gagal.

Fixture: PT uji baru per kasus (bagan akun baku), rekening Kas Kasir saldo awal Rp1.000.000 (`bank_service`); peran
kasir Tanpa Acuan `cash.view` + `cash.create` (tanpa `cash.approve`).
Hitung tangan: fisik Rp997.000 → selisih −3.000, |3.000| ≤ 5.000 → kas KELUAR Rp3.000: Dr 6-9200 Selisih Kas 3.000 /
Cr kas 3.000; saldo rekening 1.000.000 − 3.000 = 997.000 = uang fisik. Fisik Rp1.007.000 → +7.000 > 5.000 → menunggu.
"""
from __future__ import annotations

import itertools

import pytest

from pembantu import AKTOR_UJI, pt_uji, tutup_periode
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
URL = "/api/cash-counts"
_urut = itertools.count(1)


async def _pt(akun, sesi, peran_tanpa_acuan):
    from schemas_finance import BankAccountCreate
    from services import bank_service
    from services.entity_lifecycle_service import invalidate_status_cache
    kode = f"G2FXOP{next(_urut)}"
    eid = await pt_uji(kode)
    invalidate_status_cache()
    acc = await bank_service.create_account(BankAccountCreate(name=f"Kas Kasir {kode}", account_type="cash",
                                                              cash_type="kas_kasir", entity_id=eid,
                                                              opening_balance=1_000_000), AKTOR_UJI)
    rid = await peran_tanpa_acuan({"cash": ["view", "create"]}, label=f"Kasir Showroom {kode}")
    kasir = await akun(rid, entitas=(eid,))
    return {"id": eid, "rek": acc["id"], "kasir": kasir, "h": await sesi(kasir, entitas=eid)}


async def _hitung(klien, pt, fisik):
    r = await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": fisik, "catatan": "uji"})
    assert r.status_code == 200, r.text
    return r.json()


async def _jurnal(db, kas):
    je = await db.journal_entries.find_one({"id": kas.get("journal_entry_id")}, {"_id": 0}) if kas else None
    return sorted((ln["account_code"], ln["debit"], ln["credit"]) for ln in (je or {}).get("lines") or [])


async def test_G2fix_Z_I3a_selisih_dalam_toleransi_dibukukan_kasir_sendiri(klien, db, akun, sesi, peran_tanpa_acuan):
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    d = await _hitung(klien, pt, 997_000)
    assert (d["status"], d["selisih"], d["perlakuan"], d.get("dibukukan_sendiri")) == (
        "disetujui", -3_000.0, "selisih_kas", True), d
    assert d["disetujui_oleh_id"] == pt["kasir"]["id"] and d["kas"]["amount"] == 3_000.0, d
    assert d["kas"]["direction"] == "out" and d["kas"]["gl_status"] == "posted", d["kas"]
    kas = await db.cash_transactions.find_one({"id": d["cash_id"]}, {"_id": 0})
    assert kas["ref_type"] == "cash_count" and kas["ref_id"] == d["id"]
    akun_kas = next(c for c, dr, cr in await _jurnal(db, kas) if cr == 3_000.0)
    assert await _jurnal(db, kas) == sorted([("6-9200", 3_000.0, 0.0), (akun_kas, 0.0, 3_000.0)])
    assert [j["aksi"] for j in d["jejak"]] == ["hitung", "bukukan_sendiri"], d["jejak"]
    assert "toleransi" in d["jejak"][-1]["catatan"]
    # tanpa pemberitahuan "menunggu persetujuan" ke pemegang cash.approve
    assert await db.notifications.count_documents({"ref": {"$regex": d["id"]}, "type": {"$regex": "menunggu"}}) == 0
    # Hitung ulang tanpa selisih → selesai (saldo buku kini = uang fisik)
    assert (await _hitung(klien, pt, 997_000))["status"] == "selesai"


async def test_G2fix_Z_I3b_di_atas_toleransi_tetap_orang_kedua(klien, db, akun, sesi, peran_tanpa_acuan):
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    d = await _hitung(klien, pt, 1_007_000)
    assert (d["status"], d.get("dibukukan_sendiri"), d["cash_id"]) == ("menunggu_persetujuan", None, ""), d
    r = await klien.post(f"{URL}/{d['id']}/approve", headers=pt["h"], json={"perlakuan": "selisih_kas"})
    assert r.status_code == 403, r.text   # kasir tanpa cash.approve


async def test_G2fix_Z_I3c_toleransi_per_pt_dan_nol_tidak_dipakai(klien, db, akun, sesi, peran_tanpa_acuan):
    a = await _pt(akun, sesi, peran_tanpa_acuan)
    b = await _pt(akun, sesi, peran_tanpa_acuan)
    await resolver.set_value("kontrol.selisih_kas.batas_nominal", 10_000, scope_type="entity", scope_id=a["id"],
                             reason="uji G2-fix toleransi PT", actor="uji")
    await resolver.set_value("kontrol.selisih_kas.batas_nominal", 0, scope_type="entity", scope_id=b["id"],
                             reason="uji G2-fix toleransi nol", actor="uji")
    assert (await _hitung(klien, a, 1_007_000))["status"] == "disetujui"           # 7.000 ≤ 10.000 di PT A
    assert (await _hitung(klien, b, 997_000))["status"] == "menunggu_persetujuan"  # 0 = tidak ada toleransi


async def test_G2fix_Z_I3d_dua_orang_untuk_semua_tidak_dibukukan_sendiri(klien, db, akun, sesi, peran_tanpa_acuan):
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    await resolver.set_value("kontrol.selisih_kas.min_orang", "2", scope_type="entity", scope_id=pt["id"],
                             reason="uji G2-fix dua orang", actor="uji")
    assert (await _hitung(klien, pt, 997_000))["status"] == "menunggu_persetujuan"


async def test_G2fix_Z_I3e_periode_tertutup_tanpa_kas_tetap_menunggu(klien, db, akun, sesi, peran_tanpa_acuan):
    from services.book_date import tanggal_buku
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    await tutup_periode(pt["id"], tanggal_buku()[:7])
    n_kas = await db.cash_transactions.count_documents({"entity_id": pt["id"], "ref_type": "cash_count"})
    d = await _hitung(klien, pt, 997_000)
    assert (d["status"], d["cash_id"]) == ("menunggu_persetujuan", ""), d
    assert "periode" in d["terbit_error"].lower() or "tutup" in d["terbit_error"].lower(), d["terbit_error"]
    assert await db.cash_transactions.count_documents({"entity_id": pt["id"], "ref_type": "cash_count"}) == n_kas


async def test_G2fix_Z_I3f_jurnal_gagal_kas_tetap_satu_dan_bisa_diulang(klien, db, akun, sesi, peran_tanpa_acuan,
                                                                         paksa_jurnal_gagal):
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"]):
        d = await _hitung(klien, pt, 997_000)
    assert d["status"] == "disetujui" and d["kas"]["gl_status"] == "failed", d
    assert await db.cash_transactions.count_documents({"ref_type": "cash_count", "ref_id": d["id"]}) == 1
