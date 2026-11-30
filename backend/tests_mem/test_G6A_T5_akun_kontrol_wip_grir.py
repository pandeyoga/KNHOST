"""G6-A T5 (MK-1a; laporan 15 N9-03, usul §2.5-3) — WIP makloon 1-1350 dan GR/IR 2-1150 menjadi akun kontrol.

Dulu keduanya bukan akun kontrol (`gl_mapping_registry` tanpa `control=`), jadi jurnal manual, reklas suspense, dan
pembalikan manual boleh menyentuhnya → saldo buku besar bisa menyimpang dari buku pembantunya (roll di mitra + jasa
murni tertunda; GR/IR per PO/SPK) tanpa dokumen. Sekarang dua buku pembantu baru `wip_makloon` dan `gr_ir` (pola PK-36):
jurnal manual & reklas suspense ditolak 422 berkalimat; jurnal otomatis dokumen (kirim/terima makloon, faktur, kliring
GR/IR) tetap bebas (tidak lewat `assert_no_control_accounts`, 02 §1 P10). Pintu lama pengaturan
`gl.jurnal_manual_akun_kontrol = izinkan` tetap berlaku.
"""
from __future__ import annotations

import pytest

from services import gl_service as gl
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
KUNCI = "gl.jurnal_manual_akun_kontrol"
HARI_INI = tanggal_buku()
N = 100_000


def _jurnal(debit, kredit, ket="uji G6-A T5"):
    return {"date": HARI_INI, "description": ket, "lines": [
        {"account_code": debit, "debit": N, "credit": 0, "description": ket},
        {"account_code": kredit, "debit": 0, "credit": N, "description": ket}]}


async def test_G6A_T5_U5_peta_akun_kontrol_memuat_wip_dan_grir():
    from services import gl_mapping_service as glm
    kontrol = await glm.control_accounts(KSC)
    assert kontrol.get("1-1350") == "wip_makloon"
    assert kontrol.get("2-1150") == "gr_ir"


async def test_G6A_T5_U1_jurnal_manual_ditolak(klien, kepala_admin):
    for debit, kredit, label in (("1-1350", "6-4000", "WIP makloon"), ("6-4000", "2-1150", "GR/IR")):
        r = await klien.post("/api/gl/journal", headers=kepala_admin, json=_jurnal(debit, kredit))
        assert r.status_code == 422, r.text
        assert "akun kontrol" in r.json()["detail"] and label in r.json()["detail"], r.text


async def test_G6A_T5_U1b_reklas_suspense_ke_wip_ditolak(klien, kepala_admin):
    await gl._insert_entry(lines=[{"account_code": "1-1100", "debit": N, "credit": 0},
                                  {"account_code": "1-9999", "debit": 0, "credit": N}],
                           description="fixture G6-A T5", date=gl.now_iso(), source_type="uji", source_id="g6a_t5_sus",
                           entity_id=KSC, created_by="uji")
    r = await klien.post("/api/gl/suspense/reclass", headers=kepala_admin, json={
        "amount": N, "side": "credit", "note": "uji G6-A T5", "entity_id": KSC, "target_account": "1-1350"})
    assert r.status_code == 422, r.text
    assert "WIP makloon" in r.json()["detail"]


async def test_G6A_T5_U2_jurnal_otomatis_tetap_bebas():
    """Jalur sistem (`_insert_entry`, dipakai posting makloon & kliring GR/IR) tidak melewati penjaga akun kontrol."""
    je = await gl._insert_entry(lines=[{"account_code": "1-1350", "debit": N, "credit": 0},
                                       {"account_code": "2-1150", "debit": 0, "credit": N}],
                                description="Jasa makloon diterima (uji)", date=gl.now_iso(),
                                source_type="subcon_service", source_id="g6a_t5_jasa", entity_id=KSC, created_by="uji")
    assert je and je.get("status") == "posted"


async def test_G6A_T5_U4_pengaturan_izinkan_tetap_berlaku(klien, kepala_admin):
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": KUNCI, "value": "izinkan", "scope_type": "entity", "scope_id": KSC, "reason": "uji G6-A T5"}]})
    assert r.status_code == 200, r.text
    try:
        r = await klien.post("/api/gl/journal", headers=kepala_admin, json=_jurnal("1-1350", "6-4000"))
        assert r.status_code == 200, r.text
    finally:
        r = await klien.post("/api/config/values/clear", headers=kepala_admin,
                             json={"key": KUNCI, "scope_type": "entity", "scope_id": KSC, "reason": "pulihkan uji"})
        assert r.status_code == 200, r.text
