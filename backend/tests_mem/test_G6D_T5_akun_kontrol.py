"""G6-D T5 (kartu pihak Bagian 4, E8; rancangan §6 "Akun kontrol PK-36 bertambah", §13 butir 16) — titipan pelanggan
(2-1400), saldo kredit pelanggan (2-1450), dan piutang denda (1-1270) menjadi AKUN KONTROL.

Akun kontrol hanya berubah lewat dokumennya: jurnal manual, reklasifikasi akun penampung, dan pembalikan manual jurnal
otomatis ditolak bila pengaturan PK-36 `gl.jurnal_manual_akun_kontrol` = tolak (bawaan). Pengaturan izinkan membuka pagar
kontrol (pihak tetap wajib — T6).

Persiapan: fixture jurnal lewat `gl_service._insert_entry` (dicatat sebagai fixture); jurnal manual & reklas lewat API.

    python -m pytest backend/tests_mem/test_G6D_T5_akun_kontrol.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import pytest

from services import gl_service as gl
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
HARI_INI = tanggal_buku()
N = 100_000
KUNCI = "gl.jurnal_manual_akun_kontrol"


def _jurnal(debit, kredit, n=N, ket="uji G6-D T5"):
    return {"date": HARI_INI, "description": ket, "lines": [
        {"account_code": debit, "debit": n, "credit": 0, "description": ket},
        {"account_code": kredit, "debit": 0, "credit": n, "description": ket}]}


async def test_G6D_T5_U1_jurnal_manual_ke_tiga_akun_baru_422(klien, kepala_admin):
    from services import gl_mapping_registry as reg
    for kode, buku, kata in (("2-1400", "titipan_pelanggan", "titipan pelanggan"),
                             ("2-1450", "saldo_kredit", "saldo kredit pelanggan"),
                             ("1-1270", "piutang_denda", "piutang denda")):
        assert reg.CONTROL_LEDGERS[buku]["label"] == kata
        debit, kredit = (kode, "4-9000") if kode.startswith("1") else ("6-4000", kode)
        r = await klien.post("/api/gl/journal", headers=kepala_admin, json=_jurnal(debit, kredit))
        assert r.status_code == 422, (kode, r.text)
        assert f"akun kontrol {kata}" in r.json()["detail"], r.json()
        assert reg.CONTROL_LEDGERS[buku]["dokumen"] in r.json()["detail"]
    assert "Kwitansi" in reg.CONTROL_LEDGERS["titipan_pelanggan"]["dokumen"]
    assert "Nota Denda" in reg.CONTROL_LEDGERS["piutang_denda"]["dokumen"]


async def test_G6D_T5_U2_reklas_suspense_ke_saldo_kredit_ditolak(klien, kepala_admin):
    await gl._insert_entry(lines=[{"account_code": "1-1100", "debit": N, "credit": 0},   # noqa: SLF001 — FIXTURE
                                  {"account_code": "1-9999", "debit": 0, "credit": N}],
                           description="fixture G6-D T5", date=gl.now_iso(), source_type="uji", source_id="g6d5_u2",
                           entity_id=KSC, created_by="uji")
    r = await klien.post("/api/gl/suspense/reclass", headers=kepala_admin, json={
        "amount": N, "side": "credit", "note": "uji G6-D T5", "entity_id": KSC, "target_account": "2-1450"})
    assert r.status_code == 422, r.text
    assert "akun kontrol saldo kredit pelanggan" in r.json()["detail"]


async def test_G6D_T5_U3_pembalikan_manual_jurnal_denda_ditolak(klien, kepala_admin):
    je = await gl._insert_entry(lines=[{"account_code": "1-1270", "debit": N, "credit": 0},   # noqa: SLF001 — FIXTURE
                                       {"account_code": "4-9300", "debit": 0, "credit": N}],
                                description="fixture denda", date=gl.now_iso(), source_type="penalty",
                                source_id="pen_g6d5_u3", entity_id=KSC, created_by="uji")
    r = await klien.post(f"/api/gl/journal/{je['id']}/reverse", headers=kepala_admin,
                         json={"date": HARI_INI, "reason": "uji balik G6-D T5"})
    assert r.status_code == 422, r.text
    assert "akun kontrol piutang denda" in r.json()["detail"] and "pembalikan manual ditolak" in r.json()["detail"]


async def test_G6D_T5_U4_daftar_akun_menandai_akun_kontrol(klien, kepala_admin):
    r = await klien.get("/api/gl/accounts", headers=kepala_admin, params={"entity_id": KSC})
    assert r.status_code == 200, r.text
    akun = {a["code"]: a for a in r.json()}
    for kode, buku in (("2-1400", "titipan_pelanggan"), ("2-1450", "saldo_kredit"), ("1-1270", "piutang_denda")):
        assert (akun[kode]["is_control"], akun[kode]["control_ledger"], akun[kode]["manual_allowed"]) == (
            True, buku, False), akun[kode]


async def test_G6D_T5_U5_izinkan_membuka_pagar_kontrol(klien, kepala_admin):
    from services import config_resolver as cfg
    await cfg.set_value(KUNCI, "izinkan", scope_type="entity", scope_id=KSC, reason="uji G6-D T5")
    try:
        await gl.assert_no_control_accounts(["2-1400", "2-1450", "1-1270"], KSC, aksi="jurnal_manual")   # tidak melempar
    finally:
        await cfg.clear_layer(KUNCI, scope_type="entity", scope_id=KSC, actor="uji", reason="pulihkan uji G6-D T5")
    with pytest.raises(gl.ControlAccountError):
        await gl.assert_no_control_accounts(["2-1400"], KSC, aksi="jurnal_manual")
