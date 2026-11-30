"""G4-C putaran perbaikan 2 — murah: pesan 403 izin per jenis hutang berbahasa Indonesia untuk SEMUA aksi pintu tagihan
(dulu `approve`/`reject` tertulis mentah: "Anda belum punya akses untuk approve tagihan biaya")."""
import pytest
from fastapi import HTTPException

KASUS = [("approve", "menyetujui"), ("reject", "menolak"), ("pay", "membayar"), ("update", "mengubah"),
         ("view", "melihat")]


async def test_G4C_R2_pesan_403_per_aksi():
    from services import vendor_kind as vk
    for aksi, kata in KASUS:
        with pytest.raises(HTTPException) as e:
            await vk.periksa_izin_tagihan({"id": "u", "role": "tanpa_peran_r2"}, {"bill_type": "expense"}, aksi)
        assert e.value.status_code == 403 and f"untuk {kata}" in e.value.detail, (aksi, e.value.detail)
        assert aksi not in e.value.detail.split(), (aksi, e.value.detail)
