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
# Putaran perbaikan 1 (minor T5) — U2/U3 lewat pintu nyata: pembantu alur makloon MK-0 (buat SPK, kirim bahan, terima
# hasil) dan alur GR/IR PK-28 (terima gudang, faktur, tutup-kurang, kliring). Fixture modul `rantai`/`bahan` ikut dipakai.
from test_MK0_makloon_cepat import buat_spk, kirim, rantai  # noqa: F401 — `rantai` = fixture
from test_MK0_makloon_cepat import terima as terima_spk
from test_PK28_gr_ir import AKUN as AKUN_SELISIH
from test_PK28_gr_ir import _po_sisa_satu_meter, bahan, jurnal_aktif, kliring, terpetakan  # noqa: F401 — `bahan` = fixture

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


def _baris(je):
    out = {}
    for ln in je["lines"]:
        d, c = out.get(ln["account_code"], (0.0, 0.0))
        out[ln["account_code"]] = (round(d + float(ln.get("debit") or 0), 2), round(c + float(ln.get("credit") or 0), 2))
    return out


async def _tolak_berlaku():
    from services.nilai_pengaturan import nilai
    assert await nilai(KUNCI, KSC) == "tolak"


async def test_G6A_T5_U2_kirim_dan_terima_makloon_tetap_menjurnal_wip_grir(klien, kepala_admin, db, rantai):
    """Pintu nyata (pembantu MK-0): SPK satu langkah PFD greige 100 yd @ Rp 40.000, tarif Rp 1.000/yd hasil, jasa jadi
    hutang saat faktur (bawaan K-82). Kirim bahan → Dr 1-1350 4.000.000 / Cr 1-1300 4.000.000; terima 98 yd → jasa
    98 × 1.000 = 98.000 → Dr 1-1350 98.000 / Cr 2-1150 98.000 — dengan pengaturan akun kontrol `tolak` (bawaan)."""
    await _tolak_berlaku()
    d = rantai
    o = await buat_spk(klien, kepala_admin, d, material=d["g"], qty=100, unit="yard", steps=[
        {"stage_code": "pfd", "process_type": "pre_treatment", "makloon_id": d["mB"], "contract_id": d["kB"],
         "output_product_id": d["p"]}])
    await kirim(klien, kepala_admin, d, o["id"], 1)
    kirim_je = await db.journal_entries.find_one({"source_type": "subcon_issue", "source_id": f"{o['id']}:1",
                                                  "status": {"$ne": "void"}}, {"_id": 0})
    assert _baris(kirim_je) == {"1-1350": (4_000_000.0, 0.0), "1-1300": (0.0, 4_000_000.0)}, kirim_je["lines"]
    o = await terima_spk(db, o["id"], 1, 98)
    bill = o["steps"][0]["service_bill_id"]
    jasa = await db.journal_entries.find_one({"source_type": "subcon_service", "source_id": bill,
                                              "status": {"$ne": "void"}}, {"_id": 0})
    assert _baris(jasa) == {"1-1350": (98_000.0, 0.0), "2-1150": (0.0, 98_000.0)}, jasa["lines"]


async def test_G6A_T5_U3_kliring_grir_tetap_menjurnal(klien, kepala_admin, db, bahan):
    """Pintu nyata (alur PK-28): PO 100 m, terima 60 m (Cr 2-1150 600.000), faktur 59 m (Dr 2-1150 590.000),
    tutup-kurang → sisa 10.000 → kliring Dr 2-1150 10.000 / Cr akun selisih 10.000 — dengan pengaturan `tolak`."""
    await _tolak_berlaku()
    async with terpetakan():
        po = await _po_sisa_satu_meter(klien, kepala_admin, db, bahan)
        r = await kliring(klien, kepala_admin, po)
        assert r.status_code == 200, r.text
        assert r.json()["clearing"]["gl_status"] == "posted" and r.json()["balance"] == 0
        je = await jurnal_aktif("grir_clearing", f"{po['id']}:1")
        assert len(je) == 1 and _baris(je[0]) == {"2-1150": (10_000.0, 0.0), AKUN_SELISIH: (0.0, 10_000.0)}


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
