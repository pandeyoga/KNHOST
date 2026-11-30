"""G2-D T8 (4a; audit 05-A2-7) — batas "cocok sempurna" kwitansi otomatis dari mutasi = `bank.kwitansi_otomatis_selisih_rp`.

Dulu konstanta `SELISIH_COCOK = 1.0` di `bank_auto_receipt_service` (8 pemakaian). Kini per PT mutasi, bawaan Rp 1.
Kerangka & hitungan tangan dari `test_F1_2_penilai` (dipakai ulang): DP50 100 m × Rp 3.468,75 = Rp 346.875 → wajib 50 %
= Rp 173.437,5. Mutasi Rp 173.436 → selisih Rp 1,5:
  bawaan Rp 1 → 1,5 ≥ 1 → kartu "nominal_beda" (perilaku lama, angka sama);
  PT KSC Rp 2 → 1,5 < 2 → jalur C (kwitansi baru) dengan harapan Rp 173.437,5; PT lain tetap Rp 1.
Alur: pesanan lewat API, mutasi diimpor lewat layanan, pengaturan lewat `PUT /api/config/values`.
"""
from __future__ import annotations

import pytest

from test_F1_2_penilai import (_impor, _kartu, _kode, _nilai, _pesan_dp_pecahan, _setel,  # noqa: F401
                               _unggahan_sementara, siap)

pytestmark = pytest.mark.anyio
KUNCI = "bank.kwitansi_otomatis_selisih_rp"


async def test_T8_U1_bawaan_rp1_angka_sama(klien, db, siap):
    from services.bank_auto_receipt_service import selisih_cocok
    assert await selisih_cocok("ent_ksc") == 1.0
    so = await _pesan_dp_pecahan(klien, db, siap)
    kode = await _kode(db, so["id"])
    h = await _nilai(await _impor(db, siap["A"], 173_437, f"TRSF {kode} DP"))      # selisih 0,5 < 1 → cocok
    assert (h["keputusan"], h["harapan"]) == ("C", 173_437.5), h
    alasan = _kartu(await _nilai(await _impor(db, siap["A"], 173_436, f"TRSF {kode} DP")), "nominal_beda")
    assert alasan == "Nominal mutasi Rp 173.436 ≠ tagihan Rp 173.437,5 (kurang Rp 1,5)"


async def test_T8_U2_batas_pt_lebih_besar_meloloskan(klien, db, siap):
    from services.bank_auto_receipt_service import selisih_cocok
    so = await _pesan_dp_pecahan(klien, db, siap)
    kode = await _kode(db, so["id"])
    await _setel(klien, siap["h"], KUNCI, 2)
    try:
        assert await selisih_cocok("ent_ksc") == 2.0 and await selisih_cocok("ent_kanda") == 1.0
        h = await _nilai(await _impor(db, siap["A"], 173_436, f"TRSF {kode} DP"))   # selisih 1,5 < 2 → cocok
        assert (h["keputusan"], h["harapan"]) == ("C", 173_437.5), h
    finally:
        await _setel(klien, siap["h"], KUNCI, 1)
