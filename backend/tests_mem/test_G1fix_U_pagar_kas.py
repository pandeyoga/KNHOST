"""G1-fix (tinjauan akhir G1, uang) — sambungan A×B di kas manual dan registri pemetaan:

* U-M1 — pagar kata setor pajak (G1-B) tidak berlaku untuk kategori Prive (G1-A): "Setor PPh pribadi pemilik" yang
  dibayar dari kas perusahaan sah sebagai Prive (dulu 400, diarahkan ke Setor pajak yang membebankannya ke hutang pajak
  PERUSAHAAN). Dua pintu: rute kas manual dan persetujuan pengajuan kas keluar (PKK).
* U-M3 — bawaan kata pagar hanya frasa setor PPN/PPh; "kode billing", "e-billing", "billing pajak", "ntpn" (juga dipakai
  PBB/denda STP yang sah sebagai beban) keluar dari bawaan dan tetap bisa ditambah lewat pengaturan.
* U-M2 — `aset.sumber_hutang` dan `retur.ongkir_pembayaran` menolak akun kontrol saat pemetaan DISIMPAN (`tolak_kontrol`),
  bukan baru saat dipakai.

Persiapan (FIXTURE, sisip langsung): PT uji `G1FK` (bagan akun baku + akun ekuitas uji 3-1900 "Prive Uji") dan rekening kas
besar. Pemetaan, kas manual, pengajuan, dan persetujuan lewat API (ALUR).
Hitungan tangan U-M1: kas keluar Prive Rp 100.000 → Dr 3-1900 100.000 / Cr kas 100.000 (bukan hutang pajak).
"""
import pytest

from pembantu import pt_uji as _pt_uji

pytestmark = pytest.mark.anyio
KUNCI = "tax.setor_pajak_kata_kas_manual"
REK = "rek_g1fk"


@pytest.fixture(scope="module")
async def pt(aplikasi, db):
    from types import SimpleNamespace
    from services import gl_service as gl
    from services.entity_lifecycle_service import invalidate_status_cache
    eid = await _pt_uji("G1FK")
    invalidate_status_cache()
    await db.bank_accounts.insert_one({"id": REK, "name": "Kas G1FK", "entity_id": eid, "account_type": "bank",
                                       "cash_type": "kas_besar", "bank_name": "BCA", "account_number": "1",
                                       "is_active": True, "opening_balance": 50_000_000.0})
    await gl.create_account(SimpleNamespace(code="3-1900", name="Prive Uji", type="equity", parent_code="3-0000",
                                            is_postable=True, description="", currency="IDR"), entity_id=eid)
    return eid


@pytest.fixture(scope="module")
async def adm(sesi, pt):
    h = await sesi("admin@kainnusantara.id", entitas=pt)
    from services import gl_mapping_service as glm
    from pembantu import AKTOR_UJI
    await glm.set_mapping("ekuitas.prive", pt, "3-1900", "fixture uji G1-fix", AKTOR_UJI)
    return h


def _isi(kategori, ket, nominal=100_000):
    return {"cash_type": "kas_besar", "direction": "out", "amount": nominal, "category": kategori, "description": ket,
            "account_id": REK}


# ── U-M1 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_G1fix_UM1_prive_berketerangan_pajak_pribadi_diterima(klien, db, adm, pt):
    r = await klien.post("/api/cash-transactions", headers=adm, json=_isi("prive", "Setor PPh pribadi pemilik"))
    assert r.status_code == 200, r.text
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": r.json()["id"],
                                            "status": {"$ne": "void"}}, {"_id": 0})
    assert ("3-1900", 100_000, 0) in {(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]}
    # Kategori lain dengan kalimat yang sama tetap ditolak (pagar G1-B tidak melemah).
    r = await klien.post("/api/cash-transactions", headers=adm, json=_isi("operasional", "Setor PPh pribadi pemilik"))
    assert r.status_code == 400 and "Setor pajak" in r.json()["detail"], r.text


async def test_G1fix_UM1_pengajuan_prive_berketerangan_pajak_bisa_disetujui(klien, db, akun, sesi, adm, pt,
                                                                          peran_tanpa_acuan):
    from services import config_resolver as resolver
    await resolver.set_value("kontrol.kas_keluar_manual.batas_nominal", 500_000, scope_type="entity", scope_id=pt,
                             reason="uji G1-fix U-M1", actor="uji")
    try:
        r = await klien.post("/api/cash-transactions", headers=adm,
                             json=_isi("prive", "Setor PPh pribadi pemilik tahunan", nominal=1_000_000))
        assert r.status_code == 202, r.text
        rid = r.json()["request"]["id"]
        setuju = await sesi(await akun(await peran_tanpa_acuan({"cash": ["view", "approve"]}), entitas=(pt,)),
                            entitas=pt)
        r = await klien.post(f"/api/cash-out-requests/{rid}/approve", headers=setuju)
        assert r.status_code == 200, r.text
        assert await db.cash_transactions.count_documents({"ref_type": "manual", "ref_id": rid}) == 1
    finally:
        await resolver.set_value("kontrol.kas_keluar_manual.batas_nominal", 0, scope_type="entity", scope_id=pt,
                                 reason="pulihkan uji G1-fix", actor="uji")


# ── U-M3 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_G1fix_UM3_bawaan_hanya_frasa_setor_ppn_pph():
    import config_registry
    assert config_registry.require(KUNCI)["default"] == [
        "setor ppn", "setoran ppn", "setor pph", "setoran pph", "setor pajak pph", "setor pajak ppn"]


@pytest.mark.parametrize("ket", ["Bayar PBB-P2 gudang, kode billing 0123", "Denda STP pajak lewat e-billing",
                                 "Billing pajak PBB 2026", "NTPN 0123ABCD bayar PBB"])
async def test_G1fix_UM3_beban_pajak_sah_tidak_ditolak_bawaan(klien, adm, ket):
    r = await klien.post("/api/cash-transactions", headers=adm, json=_isi("operasional", ket, nominal=10_000))
    assert r.status_code == 200, (ket, r.text)


async def test_G1fix_UM3_kata_lama_tetap_bisa_ditambah_lewat_pengaturan(klien, adm, kepala_admin, pt):
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": KUNCI, "value": ["setor ppn", "kode billing"], "scope_type": "entity", "scope_id": pt,
        "reason": "uji G1-fix kata tambahan"}]})
    assert r.status_code == 200, r.text
    try:
        r = await klien.post("/api/cash-transactions", headers=adm, json=_isi("operasional", "Kode billing PPN Okt"))
        assert r.status_code == 400 and '"kode billing"' in r.json()["detail"], r.text
    finally:
        await klien.post("/api/config/values/clear", headers=kepala_admin, json={
            "key": KUNCI, "scope_type": "entity", "scope_id": pt, "reason": "pulihkan sesudah uji G1-fix"})


# ── U-M2 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("kunci,kontrol,boleh", [("aset.sumber_hutang", "2-1100", "2-1900"),
                                                  ("retur.ongkir_pembayaran", "2-1100", "1-1110")])
async def test_G1fix_UM2_pemetaan_ke_akun_kontrol_ditolak_saat_disimpan(klien, adm, pt, kunci, kontrol, boleh):
    from services import gl_mapping_registry as reg
    assert reg.require(kunci)["tolak_kontrol"] is True
    r = await klien.put(f"/api/gl/account-mappings/{kunci}", headers=adm, json={
        "entity_id": pt, "account_code": kontrol, "reason": "uji G1-fix U-M2"})
    assert r.status_code == 400 and "akun kontrol" in r.json()["detail"], r.text
    r = await klien.put(f"/api/gl/account-mappings/{kunci}", headers=adm, json={
        "entity_id": pt, "account_code": boleh, "reason": "uji G1-fix U-M2"})
    assert r.status_code == 200, r.text
