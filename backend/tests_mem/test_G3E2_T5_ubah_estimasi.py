"""G3-E2 T5 — ubah estimasi prospektif (`POST /fixed-assets/{id}/estimate`): masa manfaat / nilai sisa / metode baru
berlaku mulai periode berikutnya; sisa nilai buku disusutkan ke depan; entri & jurnal periode lalu tidak berubah.
Klaim penyusutan bersyarat revisi estimasi supaya ubah estimasi dan jalankan penyusutan tidak saling menimpa.

Persiapan (fixture): pemetaan `aset.sumber_hutang` → 2-1900; jam dibekukan 15 Jan 2030 (periode depan ditolak, PK-22).
Aset lewat API (alur).
"""
import datetime as _dt

import pytest

from _aset_g3e2 import JT, KSC, URL, isi, jurnal, periode, siapkan_hutang, susutkan


@pytest.fixture(scope="module")
async def siap(db):
    await siapkan_hutang()
    return True


@pytest.fixture(autouse=True)
def jam_2030(monkeypatch):
    from services import book_date
    monkeypatch.setattr(book_date, "_sekarang", lambda: _dt.datetime(2030, 1, 15, 3, 0, tzinfo=_dt.timezone.utc))


async def _aset_susut(klien, h, nama, bulan, **kw):
    r = await klien.post(URL, headers=h, json=isi(name=nama, acquisition_date="2024-01-10", **kw))
    assert r.status_code == 200, r.text
    a = r.json()
    for i in range(bulan):
        assert (await susutkan(a["id"], periode("2024-01", i)))["posted"] == 1
    return a


async def _ubah(klien, h, aid, harap=200, **isian):
    r = await klien.post(f"{URL}/{aid}/estimate", headers=h, json={"reason": "umur ekonomis dikaji ulang", **isian})
    assert r.status_code == harap, r.text
    return r.json()


async def test_G3E2_T5_U1_garis_lurus_umur_dan_residu(klien, kepala_admin, db, siap):
    """12.000.000 / 48 bulan = 250.000; sesudah 12 bulan akumulasi 3.000.000, nilai buku 9.000.000. Umur → 60 bulan,
    nilai sisa → 600.000: mulai Jan 2025 (9.000.000 − 600.000) / (60 − 12) = 175.000 per bulan. Entri & jurnal 2024
    tetap 250.000. Sampai akhir umur Σ = 3.000.000 + 48 × 175.000 = 11.400.000; nilai buku = 600.000."""
    a = await _aset_susut(klien, kepala_admin, "Mesin E1", 12)
    jurnal_lama = await jurnal(db, "fixed_asset_depreciation", f"{a['id']}:2024-06")
    b = await _ubah(klien, kepala_admin, a["id"], useful_life_months=60, salvage_value=600_000)
    ch = b["estimate_changes"][0]
    assert (ch["effective_period"], ch["months_done"], ch["book_value"], ch["rev"]) == ("2025-01", 12, 9 * JT, 1)
    assert ch["before"]["useful_life_months"] == 48 and ch["after"]["salvage_value"] == 600_000
    assert (b["useful_life_months"], b["salvage_value"], b["monthly_depreciation"], b["estimate_rev"]) == \
        (60, 600_000, 175000.0, 1)
    assert b["next_depreciation"] == {"period": "2025-01", "amount": 175000.0, "needs_usage": False}
    assert [r["amount"] for r in b["schedule"][:12]] == [250000.0] * 12
    assert [r["amount"] for r in b["schedule"][12:]] == [175000.0] * 48
    ents = await db.fin_depreciation_entries.find({"asset_id": a["id"]}, {"_id": 0}).to_list(100)
    assert len(ents) == 12 and all(e["amount"] == 250000.0 for e in ents)
    assert await jurnal(db, "fixed_asset_depreciation", f"{a['id']}:2024-06") == jurnal_lama
    for i in range(12, 60):
        assert (await susutkan(a["id"], periode("2024-01", i)))["posted"] == 1
    e = await db.fin_depreciation_entries.find_one({"asset_id": a["id"], "period": "2025-01"}, {"_id": 0})
    assert (e["amount"], e["estimate_rev"]) == (175000.0, 1)
    f = await db.fin_fixed_assets.find_one({"id": a["id"]}, {"_id": 0})
    assert (f["accumulated_depreciation"], f["book_value"], f["status"]) == (11_400_000.0, 600_000.0,
                                                                            "fully_depreciated")


async def test_G3E2_T5_U2_smg_ke_garis_lurus(klien, kepala_admin, db, siap):
    """SMG 12.000.000 / 48 bulan: 12 × 500.000 → nilai buku 6.000.000. Metode → garis lurus, umur → 60:
    6.000.000 / (60 − 12) = 125.000 per bulan mulai Jan 2025."""
    a = await _aset_susut(klien, kepala_admin, "Mesin E2", 12, method="double_declining")
    b = await _ubah(klien, kepala_admin, a["id"], method="straight_line", useful_life_months=60)
    assert (b["method"], b["monthly_depreciation"]) == ("straight_line", 125000.0)
    assert [r["amount"] for r in b["schedule"][:12]] == [500000.0] * 12 and b["schedule"][12]["amount"] == 125000.0
    assert (await susutkan(a["id"], "2025-01"))["posted"] == 1
    assert (await db.fin_depreciation_entries.find_one({"asset_id": a["id"], "period": "2025-01"}))["amount"] == 125000.0


async def test_G3E2_T5_U3_smg_ruas_baru(klien, kepala_admin, db, siap):
    """SMG tetap, umur → 72 bulan: ruas baru 60 bulan, tarif 24/60 = 40 % → 6.000.000 × 40 % / 12 = 200.000."""
    a = await _aset_susut(klien, kepala_admin, "Mesin E3", 12, method="double_declining")
    b = await _ubah(klien, kepala_admin, a["id"], useful_life_months=72)
    assert b["monthly_depreciation"] == 200000.0 and b["schedule"][12]["amount"] == 200000.0
    assert round(sum(r["amount"] for r in b["schedule"]), 2) == 12 * JT


async def test_G3E2_T5_U4_penolakan(klien, kepala_admin, db, siap, paksa_jurnal_gagal):
    baru = (await klien.post(URL, headers=kepala_admin, json=isi(name="Mesin E4 baru"))).json()
    r = await _ubah(klien, kepala_admin, baru["id"], harap=409, useful_life_months=60)
    assert r["detail"] == ("Aset ini belum pernah disusutkan — ubah masa manfaat, nilai sisa, atau metode langsung di "
                           "data aset.")
    a = await _aset_susut(klien, kepala_admin, "Mesin E4", 12)
    r = await _ubah(klien, kepala_admin, a["id"], harap=400, salvage_value=9 * JT)
    assert r["detail"] == "Nilai sisa harus ≥ 0 dan lebih kecil dari nilai buku sekarang (Rp 9.000.000)."
    r = await _ubah(klien, kepala_admin, a["id"], harap=400, useful_life_months=12)
    assert r["detail"] == "Masa manfaat baru harus lebih dari 12 bulan yang sudah disusutkan."
    r = await klien.post(f"{URL}/{a['id']}/estimate", headers=kepala_admin, json={"useful_life_months": 60})
    assert r.status_code == 400 and r.json()["detail"] == "Alasan ubah estimasi wajib diisi (minimal 5 huruf)."
    r = await _ubah(klien, kepala_admin, a["id"], harap=400, method="declining_balance")
    assert r["detail"] == "Isi tarif saldo menurun (1–100% per tahun)."
    # penyusutan yang belum berjurnal menahan ubah estimasi
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="fixed_asset_depreciation"):
        assert (await susutkan(a["id"], "2025-01"))["failed"]
    r = await _ubah(klien, kepala_admin, a["id"], harap=409, useful_life_months=60)
    assert "2025-01 yang belum berjurnal" in r["detail"]
    # PATCH sesudah ada penyusutan diarahkan ke Ubah Estimasi
    r = await klien.patch(f"{URL}/{a['id']}", headers=kepala_admin, json={"useful_life_months": 60})
    assert r.status_code == 400 and "lewat Ubah Estimasi" in r.json()["detail"], r.text
    f = await db.fin_fixed_assets.find_one({"id": a["id"]}, {"_id": 0})
    assert (f["useful_life_months"], f.get("estimate_changes") or []) == (48, [])


async def test_G3E2_T5_U5_kirim_ulang_isi_sama_tanpa_ruas_kedua(klien, kepala_admin, db, siap):
    a = await _aset_susut(klien, kepala_admin, "Mesin E5", 3)
    b1 = await _ubah(klien, kepala_admin, a["id"], useful_life_months=60)
    b2 = await _ubah(klien, kepala_admin, a["id"], useful_life_months=60)
    assert len(b2["estimate_changes"]) == 1 and b2["estimate_rev"] == b1["estimate_rev"] == 1


async def test_G3E2_T5_U6_klaim_periode_berikutnya_sedang_jalan(klien, kepala_admin, db, siap):
    """Fixture: klaim penyusutan Jan 2025 segar (proses lain sedang menjurnal) → ubah estimasi 409, tidak ada ruas."""
    from core_utils import now_iso
    a = await _aset_susut(klien, kepala_admin, "Mesin E6", 12)
    await db.fin_fixed_assets.update_one({"id": a["id"]}, {"$addToSet": {"depreciation_periods": "2025-01"},
                                                           "$set": {"depreciation_claims.2025-01": now_iso()}})
    r = await _ubah(klien, kepala_admin, a["id"], harap=409, useful_life_months=60)
    assert r["detail"] == f"Aset {a['number']} sedang disusutkan untuk 2025-01. Muat ulang lalu ulangi."
    assert not (await db.fin_fixed_assets.find_one({"id": a["id"]})).get("estimate_changes")


async def test_G3E2_T5_U7_estimasi_berubah_di_tengah_jalan_klaim_kalah(klien, kepala_admin, db, siap, monkeypatch):
    """Ubah estimasi terjadi SESUDAH penyusutan membaca aset tetapi SEBELUM klaim (disimulasikan di pemeriksa entri
    terbuka yang dipanggil tepat sebelum klaim): klaim bersyarat revisi estimasi kalah → aset dilewati, tanpa entri."""
    from services import fixed_asset_service as fas
    a = await _aset_susut(klien, kepala_admin, "Mesin E7", 1)
    asli = fas._open_depreciation

    async def _sela(aid, exclude_period=""):
        await db.fin_fixed_assets.update_one({"id": aid}, {"$inc": {"estimate_rev": 1}})
        return await asli(aid, exclude_period)
    monkeypatch.setattr(fas, "_open_depreciation", _sela)
    res = await susutkan(a["id"], "2024-02")
    assert res["posted"] == 0
    assert await db.fin_depreciation_entries.find_one({"asset_id": a["id"], "period": "2024-02"}) is None
