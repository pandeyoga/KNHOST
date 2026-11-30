"""G1-A T3 — 09-CC-02 (keputusan M22): hutang ongkir retur dan aset yang dibeli secara hutang tidak boleh dicatat langsung ke
akun kontrol (Hutang Usaha 2-1100, akun antar-PT, dan akun pemetaan kebutuhan ber-buku pembantu) tanpa tagihan pemasok.
Akun kontrol dikeluarkan dari pilihan akun bayar ongkir; sumber dana "Dibeli secara hutang" mati bila pemetaannya
menunjuk akun kontrol.

Rencana `docs/superpowers/plans/2026-11-29-g1-a-uang-cepat.md` Task 3. Sumber `09_gap_kas_bank_hutang.md` CC-02.

Persiapan: PT uji `G1A3` (bagan akun baku, FIXTURE). Akun kontrol PT itu = `gl_mapping_service.control_accounts`.
Kewajiban yang bukan akun kontrol: 2-1900 Kewajiban Lancar Lainnya.
"""
from __future__ import annotations

import uuid

import pytest

from pembantu import AKTOR_UJI, pt_uji
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio

URL_ASET = "/api/fixed-assets"


@pytest.fixture(scope="module")
async def pt(db):
    from services.entity_lifecycle_service import invalidate_status_cache
    eid = await pt_uji("G1A3")
    invalidate_status_cache()
    from pembantu import buka_sumber_hutang
    await buka_sumber_hutang(eid)   # G6-C (O6-5) — uji ini menguji jalur "Dibeli secara hutang" yang dibuka PT
    return eid


def _uid(awal: str) -> str:
    return f"{awal}_g1a3_{uuid.uuid4().hex[:8]}"


async def _pemetaan_lama(db, key: str, pt: str, kode: str) -> None:
    """FIXTURE — pemetaan yang SUDAH menunjuk akun kontrol sebelum G1-fix U-M2 (`tolak_kontrol` kini menolaknya saat
    disimpan), disisipkan langsung supaya pagar saat-dipakai tetap teruji."""
    from services import gl_mapping_service as glm
    await db.gl_account_mappings.update_one({"key": key, "entity_id": pt}, {"$set": {
        "key": key, "entity_id": pt, "scope_type": "entity", "account_code": kode, "reason": "fixture pemetaan lama",
        "id": _uid("glm")}}, upsert=True)
    glm.invalidate()


# ── U1–U2 — ongkir retur ───────────────────────────────────────────────────────────────────────────────────────────
async def test_G1A_T3_U1_pilihan_bayar_ongkir_tanpa_akun_kontrol(pt):
    from services import gl_mapping_service as glm
    from services import return_logistics_service as rl
    kontrol = set(await glm.control_accounts(pt))
    assert {"2-1100", "2-1250"} <= kontrol
    kode = {a["code"] for a in await rl.pay_accounts(pt)}
    assert not (kode & kontrol), kode & kontrol
    assert {"1-1100", "1-1110", "2-1900"} <= kode          # kas/bank dan kewajiban lain tetap ditawarkan


async def test_G1A_T3_U2_simpan_ongkir_ke_hutang_usaha_ditolak_tanpa_jurnal(db, pt):
    from services import return_logistics_service as rl
    ret = {"id": _uid("sr"), "number": "RJ/G1A3/ONG", "entity_id": pt, "customer_name": "Toko G1A3"}
    await db.sales_returns.insert_one(dict(ret))
    with pytest.raises(ValueError) as e:
        await rl.save(ret, [{"type": "customer_return", "mode": "third_party", "bearer": "company",
                             "amount": 50_000, "pay_account_code": "2-1100"}], AKTOR_UJI, True)
    pesan = str(e.value)
    assert "2-1100" in pesan and "akun kontrol" in pesan and "tagihan pemasok" in pesan, pesan
    assert not await db.journal_entries.find_one({"source_type": rl.SOURCE, "ref.return_id": ret["id"]})
    # kewajiban yang bukan akun kontrol tetap bisa dipakai (sampai tagihan biaya vendor tersedia)
    await rl.save(ret, [{"type": "customer_return", "mode": "third_party", "bearer": "company",
                         "amount": 50_000, "pay_account_code": "2-1900"}], AKTOR_UJI, True)
    jes = await db.journal_entries.find({"source_type": rl.SOURCE, "ref.return_id": ret["id"],
                                         "status": {"$ne": "void"}}, {"_id": 0}).to_list(5)
    assert len(jes) == 1
    assert {(ln["account_code"], ln["debit"], ln["credit"]) for ln in jes[0]["lines"]} == {
        ("6-4500", 50_000.0, 0.0), ("2-1900", 0.0, 50_000.0)}


async def test_G1A_T3_U2b_lawan_bawaan_dipetakan_ke_akun_kontrol_ditolak(db, pt):
    """Tanpa pilihan akun, lawan ongkir = pemetaan `retur.ongkir_pembayaran`; bila pemetaan itu menunjuk akun kontrol,
    simpan ditolak juga (jalan belakang M22)."""
    from services import gl_mapping_service as glm
    from services import return_logistics_service as rl
    await _pemetaan_lama(db, "retur.ongkir_pembayaran", pt, "2-1100")
    try:
        ret = {"id": _uid("sr"), "number": "RJ/G1A3/ONG2", "entity_id": pt, "customer_name": "Toko G1A3"}
        await db.sales_returns.insert_one(dict(ret))
        with pytest.raises(ValueError) as e:
            await rl.save(ret, [{"type": "customer_return", "mode": "third_party", "bearer": "company",
                                 "amount": 40_000}], AKTOR_UJI, True)
        assert "akun kontrol" in str(e.value) and "Lawan ongkir bawaan" in str(e.value), str(e.value)
        assert not await db.journal_entries.find_one({"source_type": rl.SOURCE, "ref.return_id": ret["id"]})
    finally:
        await glm.set_mapping("retur.ongkir_pembayaran", pt, "1-1110", "uji G1A T3 pulih", AKTOR_UJI)


# ── U3–U4 — aset tetap dibeli secara hutang ─────────────────────────────────────────────────────────────────────────
async def test_G1A_T3_U3a_usulan_bawaan_sumber_hutang_bukan_akun_kontrol(pt):
    """Perbaikan putaran 1 — usulan bawaan registri `aset.sumber_hutang` dulu 2-1100 (akun kontrol, pasti ditolak). Kini
    kosong (H4: akunnya tidak ditebak); pilihan "Dibeli secara hutang" mati sampai dipetakan, dengan alasan baku."""
    from services import fixed_asset_service as fa
    from services import gl_mapping_registry as reg
    from services import gl_mapping_service as glm
    e = reg.require("aset.sumber_hutang")
    assert (e["default"], e["allowed_types"]) == ("", ["liability"]), e
    assert e["default"] not in await glm.control_accounts(pt)
    pilih = {x["value"]: x for x in await fa.funding_options(pt)}
    assert (pilih["hutang"]["available"], pilih["hutang"]["reason"]) == (False, fa.FUNDING_NOT_MAPPED), pilih


async def test_G1A_T3_U3_sumber_hutang_ke_akun_kontrol_mati(db, pt):
    from services import fixed_asset_service as fa
    from services import gl_mapping_service as glm
    await _pemetaan_lama(db, "aset.sumber_hutang", pt, "2-1100")
    pilih = {x["value"]: x for x in await fa.funding_options(pt)}
    assert pilih["hutang"]["available"] is False
    assert "akun kontrol" in pilih["hutang"]["reason"] and "tagihan pemasok" in pilih["hutang"]["reason"], pilih
    await glm.set_mapping("aset.sumber_hutang", pt, "2-1900", "uji G1A T3", AKTOR_UJI)
    pilih = {x["value"]: x for x in await fa.funding_options(pt)}
    assert (pilih["hutang"]["available"], pilih["hutang"]["account_code"]) == (True, "2-1900")


async def test_G1A_T3_U4_buat_aset_hutang_ke_akun_kontrol_ditolak_tanpa_tulisan(klien, db, kepala_admin, pt):
    from services import gl_mapping_service as glm
    await _pemetaan_lama(db, "aset.sumber_hutang", pt, "2-1100")
    h = {**kepala_admin, "X-Entity-Id": pt}
    n_aset = await db.fixed_assets.count_documents({"entity_id": pt})
    n_je = await db.journal_entries.count_documents({"entity_id": pt, "source_type": "fixed_asset_acquisition"})
    r = await klien.post(URL_ASET, headers=h, json={
        "name": "Mesin G1A3", "category": "Peralatan & Mesin", "acquisition_cost": 5_000_000,
        "acquisition_date": tanggal_buku(), "useful_life_months": 48, "salvage_value": 0, "entity_id": pt,
        "funding_source": "hutang"})
    assert r.status_code == 409, r.text
    assert "akun kontrol" in r.json()["detail"], r.text
    assert await db.fixed_assets.count_documents({"entity_id": pt}) == n_aset
    assert await db.journal_entries.count_documents({"entity_id": pt,
                                                     "source_type": "fixed_asset_acquisition"}) == n_je
    await glm.set_mapping("aset.sumber_hutang", pt, "2-1900", "uji G1A T3", AKTOR_UJI)
    r = await klien.post(URL_ASET, headers=h, json={
        "name": "Mesin G1A3b", "category": "Peralatan & Mesin", "acquisition_cost": 5_000_000,
        "acquisition_date": tanggal_buku(), "useful_life_months": 48, "salvage_value": 0, "entity_id": pt,
        "funding_source": "hutang"})
    assert r.status_code == 200, r.text
    a = r.json()
    jes = await db.journal_entries.find({"source_type": "fixed_asset_acquisition", "source_id": a["id"],
                                         "status": {"$ne": "void"}}, {"_id": 0}).to_list(5)
    assert len(jes) == 1 and ("2-1900", 0.0, 5_000_000.0) in {
        (ln["account_code"], ln["debit"], ln["credit"]) for ln in jes[0]["lines"]}
