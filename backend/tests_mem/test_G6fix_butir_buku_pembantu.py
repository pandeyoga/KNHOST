"""Tinjauan akhir G6 — kursi pihak I-3: butir tutup buku `buku_pembantu_cocok` (rancangan kartu pihak §6, E8; rencana
G6-D peta dampak #6 "dipasang G6-A/lead") dipasang di `closing_checklist.CHECKS`.

Titik sambungnya `subledger_check_service.butir_tutup_buku` (cek harian buku pembantu per HARI INI). Peringatan, tidak
menahan. `value` = status PT (hijau/kuning/merah); angka per buku di `rincian.buku` disamarkan lewat registri nominal
(jenis `tutup_buku` → butir ini memakai aturan jenis `cek_buku_pembantu`, kelompok `laporan_keuangan`).

Diangkat dari probe `probe-pihak/test_p2_butir_tutup_buku.py`: sisipan tanpa sumber di piutang denda (pola G6-D T7 U3)
→ cek harian MERAH → daftar periksa memuat butir ini berstatus peringatan.
"""
import re
import uuid

import pytest

from core_utils import now_iso
from pembantu import pt_uji

pytestmark = pytest.mark.anyio
CEKLIS = "/api/finance/closing/checklist"


def _butir(j: dict, key: str) -> dict:
    return next(x for x in j["items"] if x["key"] == key)


async def _ceklis(klien, kepala_admin, eid: str) -> dict:
    from services.book_date import tanggal_buku
    from services.entity_lifecycle_service import invalidate_status_cache
    invalidate_status_cache()   # PT uji baru dibaca ulang oleh penjaga entitas
    r = await klien.get(CEKLIS, headers={**kepala_admin, "X-Entity-Id": eid},
                        params={"period_type": "month", "period_key": tanggal_buku()[:7], "entity_id": eid})
    assert r.status_code == 200, r.text
    return r.json()


async def test_G6fix_I3_U1_pt_bersih_butir_beres(klien, kepala_admin):
    from services import closing_checklist as ck
    keys = [c[0] for c in ck.CHECKS]
    assert keys.index("buku_pembantu_cocok") == keys.index("hutang_cocok") + 1
    eid = await pt_uji("G6FXB1")
    it = _butir(await _ceklis(klien, kepala_admin, eid), "buku_pembantu_cocok")
    assert (it["status"], it["value"]) == ("ok", "hijau"), it
    assert "per hari ini" in it["detail"] and it["link"] == {"view": "posting-failures", "preset": None}
    assert it["label"] == "Buku pembantu per pihak sama dengan buku besar"
    assert it["rincian"]["buku"] == [] and it["rincian"]["dinilai_per"]


async def test_G6fix_I3_U2_denda_tanpa_sumber_peringatan_tidak_menahan(klien, kepala_admin):
    """Probe P2 — cek harian MERAH (piutang denda tanpa sumber 50.000) → butir peringatan berangka per buku."""
    from services import gl_service as gl
    from services import subledger_check_service as slc
    eid = await pt_uji("G6FXB2")
    await gl._insert_entry(lines=[{"account_code": "1-1270", "debit": 50_000, "credit": 0},   # noqa: SLF001 FIXTURE
                                  {"account_code": "4-9300", "debit": 0, "credit": 50_000}],
                           description="sisipan tanpa sumber", date=now_iso(), source_type="uji_tanpa_sumber",
                           source_id=f"x_{uuid.uuid4().hex[:6]}", entity_id=eid, created_by="uji")
    assert (await slc.periksa(eid, simpan=False))["status"] == "merah"
    j = await _ceklis(klien, kepala_admin, eid)
    it = _butir(j, "buku_pembantu_cocok")
    assert (it["status"], it["value"]) == ("warning", "merah"), it
    assert "Piutang denda (merah)" in it["detail"], it["detail"]
    d = next(b for b in it["rincian"]["buku"] if b["buku"] == "piutang_denda")
    assert (d["status"], d["saldo_akun"], d["saldo_pembantu"], d["selisih"], d["tak_terjelaskan"]) == \
        ("merah", 50_000, 0, 50_000, 50_000), d
    assert all(x["status"] != "blocking" for x in j["items"] if x["key"] == "buku_pembantu_cocok")


async def test_G6fix_I3_U3_angka_butir_disamarkan_lewat_registri():
    """Kelompok `laporan_keuangan` tersembunyi → angka per buku di rincian butir disamarkan (aturan `cek_buku_pembantu`);
    status, nama buku, dan kalimat tanpa rupiah tetap."""
    import nominal_registry as nr
    from services import nominal
    assert nr.JENIS["tutup_buku"]["butir"]["buku_pembantu_cocok"] == "cek_buku_pembantu"
    jawab = {"items": [{"key": "buku_pembantu_cocok", "status": "warning", "value": "merah",
                        "detail": "Belum cocok per hari ini (2026-11-30): Piutang denda (merah).",
                        "rincian": {"dinilai_per": "2026-11-30", "buku": [
                            {"buku": "piutang_denda", "label": "Piutang denda", "status": "merah",
                             "saldo_akun": 50_000.0, "saldo_pembantu": 0.0, "selisih": 50_000.0,
                             "tak_terjelaskan": 50_000.0}]}}]}
    out = nominal.samarkan(jawab, "tutup_buku", frozenset({"laporan_keuangan"}))
    it = out["items"][0]
    b = it["rincian"]["buku"][0]
    assert {b[k] for k in ("saldo_akun", "saldo_pembantu", "selisih", "tak_terjelaskan")} == {nr.MASK}, b
    assert (it["status"], it["value"], b["status"], b["label"]) == ("warning", "merah", "merah", "Piutang denda")
    assert not re.search(r"Rp\.?\s?-?\d", it["detail"])
