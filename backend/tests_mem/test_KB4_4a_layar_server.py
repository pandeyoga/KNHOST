"""Kas & Bank 4 Tugas 4a — bagian server layar Form PD (C7): butir tutup buku **"Uang muka cocok"** (`uang_muka_cocok`,
Tugas 3) juga menghitung **PD lewat tenggat LPJ** memakai pembaca tenggat Tugas 2 (`cash_advance_service.jatuh_tempo_lpj`
— tenggat dipotret saat cair; LPJ diajukan = terpenuhi). Jumlahnya ditulis di rincian butir; butir tetap peringatan
(tidak pernah menahan tutup buku). Gelombang akhir (tinjauan akhir M9): `value` = jumlah masalah (akun berselisih + PD
lewat tenggat; rinciannya `rincian.masalah`), jadi butir yang memperingatkan karena PD lewat tenggat tidak bernilai 0.

Rancangan: `docs/superpowers/specs/2026-11-28-kas-bank-4-uang-muka-design.md` §5.5 ("selisih akun vs daftar per PT, dan
jumlah PD lewat tenggat"), §5.2.

Persiapan (FIXTURE, pola `test_KB4_3_pindah_uang_muka_pemasok`): PT uji + rekening kas kecil; PD dicairkan lewat pembuat kas
(Dr 1-1400 / Cr kas kecil) sehingga saldo 1-1400 = daftar PD terbuka (tanpa selisih); `lpj_jatuh_tempo` PD digeser langsung;
LPJ diajukan disisipkan langsung.

Hitung tangan: PD 1 (500.000) jatuh tempo hari ini − 3 → lewat 3 hari; PD 2 (200.000) jatuh tempo hari ini + 2 → aman;
1-1400 = 700.000 = daftar 700.000 → 0 akun berselisih, 1 PD lewat → `value` 1. PD lewat di PT lain tidak dihitung.
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from core_utils import now_iso
from pembantu import jurnal
from services.book_date import tanggal_buku
from test_KB4_3_pindah_uang_muka_pemasok import _pd_cair, _pt

pytestmark = pytest.mark.anyio

HARI_INI = tanggal_buku()


def _tgl(n: int) -> str:
    return (date.fromisoformat(HARI_INI) + timedelta(days=n)).isoformat()


async def _butir(eid: str) -> dict:
    from services import closing_checklist as ceklis
    c = await ceklis.build("month", HARI_INI[:7], eid)
    it = next(x for x in c["items"] if x["key"] == "uang_muka_cocok")
    assert it["status"] != "blocking", it
    return it


async def test_KB4_4a_U1_butir_tutup_buku_menghitung_pd_lewat_tenggat(db):
    a = await _pt(db, "KB44A")
    b = await _pt(db, "KB44B")
    await _pd_cair(db, a, "ca_kb44a_1", 500_000)
    await _pd_cair(db, a, "ca_kb44a_2", 200_000)
    await _pd_cair(db, b, "ca_kb44b_1", 100_000)
    # Semua PD masih dalam tenggat (tanpa potret, fitur aktif hari ini → hari ini + N): cocok & tanpa PD lewat → ok.
    it = await _butir(a)
    assert (it["status"], it["value"]) == ("ok", 0), it
    assert it["rincian"]["pd_lewat_tenggat"] == {"jumlah": 0, "nomor": []}, it
    assert "Tidak ada PD yang lewat tenggat LPJ." in it["detail"], it

    # PD 1 lewat 3 hari, PD 2 aman; PD PT lain juga lewat (tidak ikut PT A).
    await db.cash_advances.update_one({"id": "ca_kb44a_1"}, {"$set": {"lpj_jatuh_tempo": _tgl(-3)}})
    await db.cash_advances.update_one({"id": "ca_kb44a_2"}, {"$set": {"lpj_jatuh_tempo": _tgl(2)}})
    await db.cash_advances.update_one({"id": "ca_kb44b_1"}, {"$set": {"lpj_jatuh_tempo": _tgl(-1)}})
    it = await _butir(a)
    assert (it["status"], it["value"]) == ("warning", 1), it   # value = jumlah masalah (0 akun + 1 PD lewat)
    assert it["rincian"]["pd_lewat_tenggat"] == {"jumlah": 1, "nomor": ["CA-KB44A-1"]}, it
    assert it["rincian"]["masalah"] == {"akun_berselisih": 0, "pd_lewat_tenggat": 1}, it
    assert it["detail"].startswith("Perlu dilihat: 1 PD lewat tenggat LPJ."), it   # bukan "0 akun berselisih"
    assert "1 PD lewat tenggat LPJ: CA-KB44A-1" in it["detail"], it
    assert "selisih Rp 0" in it["detail"], it                   # baris akun Tugas 3 tetap tertulis
    assert (await _butir(b))["rincian"]["pd_lewat_tenggat"] == {"jumlah": 1, "nomor": ["CA-KB44B-1"]}

    # LPJ PD 1 diajukan → tenggat terpenuhi → kembali ok.
    await db.cash_advance_settlements.insert_one({
        "id": "stl_kb44a_1", "number": "LPJ-KB44A-1", "cash_advance_id": "ca_kb44a_1", "entity_id": a,
        "status": "submitted", "total_pengeluaran": 450_000.0, "created_at": now_iso()})
    it = await _butir(a)
    assert (it["status"], it["value"]) == ("ok", 0), it
    assert it["rincian"]["pd_lewat_tenggat"]["jumlah"] == 0, it

    # Selisih akun DAN PD lewat: keduanya tertulis; value = 2 masalah (1 akun berselisih + 1 PD lewat).
    await db.cash_advances.update_one({"id": "ca_kb44a_2"}, {"$set": {"lpj_jatuh_tempo": _tgl(-5)}})
    await jurnal(a, HARI_INI, [("1-1400", 60_000, 0), ("1-1100", 0, 60_000)], "sewa dibayar dimuka", "kb44a_prepaid")
    it = await _butir(a)
    assert (it["status"], it["value"]) == ("warning", 2), it
    assert it["rincian"]["masalah"] == {"akun_berselisih": 1, "pd_lewat_tenggat": 1}, it
    assert it["detail"].startswith("Perlu dilihat: 1 akun berselisih dan 1 PD lewat tenggat LPJ."), it
    assert "selisih Rp 60.000" in it["detail"] and "1 PD lewat tenggat LPJ: CA-KB44A-2" in it["detail"], it


async def test_KB4_4a_U2_daftar_pd_lewat_diringkas(db):
    """Lebih dari lima PD lewat: kalimat menyebut lima nomor tertua + "…", jumlah & nomor lengkap di `rincian`."""
    c = await _pt(db, "KB44C")
    for i in range(1, 8):
        await _pd_cair(db, c, f"ca_kb44c_{i}", 10_000)
        await db.cash_advances.update_one({"id": f"ca_kb44c_{i}"}, {"$set": {"lpj_jatuh_tempo": _tgl(-10 + i)}})
    it = await _butir(c)
    assert it["status"] == "warning" and it["rincian"]["pd_lewat_tenggat"]["jumlah"] == 7, it
    assert it["rincian"]["pd_lewat_tenggat"]["nomor"] == [f"CA-KB44C-{i}" for i in range(1, 8)], it
    assert "7 PD lewat tenggat LPJ: CA-KB44C-1, CA-KB44C-2, CA-KB44C-3, CA-KB44C-4, CA-KB44C-5 …" in it["detail"], it
