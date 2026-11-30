"""G5 perbaikan akhir — NB-R6: penyelesaian kasus yang niatnya `pending` tanpa jurnal gagal (proses terhenti; tidak tampil
di Posting Gagal) bisa DITERUSKAN atau DIBATALKAN dari rincian kasus.

  POST /finance-cases/{id}/intent/resume   finance_case.resolve — teruskan dengan isi niat tersimpan
  POST /finance-cases/{id}/intent/cancel   finance_case.resolve — cabut niat yang belum berefek (alasan wajib)

Pola fixture = `test_G5B_R2_5_refund_niat_pulih` (kasus uang muka 500.000 tuntas; kasus refund 200.000 mati di langkah
kunci kolam sebelum berefek). Hitung tangan uang muka tersedia (kolam usaha, PT KSC):
  U1 — niat refund 200.000 tertunda: tersedia 300.000 (niat ikut mengurangi). Batalkan → niat hilang, tersedia 500.000,
       tanpa kas; kasus tetap terbuka dan bisa diselesaikan lagi.
  U2 — niat refund tertunda kedua: Lanjutkan → kas masuk 200.000, kasus `resolved`, tersedia 300.000.
  U3 — niat yang SUDAH berefek (langkah tercatat) → Batalkan 409, niat tetap.
  U4 — alasan < 5 huruf → 400; tanpa izin `finance_case.resolve` → 403.

    python -m pytest backend/tests_mem/test_G5F_7_niat_kasus_tertunda.py -n 0 -q -p no:cacheprovider
"""
import pytest

from test_G5B_R2_5_refund_niat_pulih import KSC, _refund_mati, siap  # noqa: F401 — fixture modul dipakai ulang

pytestmark = pytest.mark.anyio


async def _tersedia(sup):
    from services import supplier_advance_service as sas
    return (await sas.uang_muka_tersedia(KSC, sup, "usaha"))["tersedia"]


async def test_G5F_7_U1_batalkan_niat_belum_berefek(klien, kepala_admin, db, siap, monkeypatch):  # noqa: F811
    case = await _refund_mati(db, klien, kepala_admin, "sup_g5f7a", monkeypatch, sesudah_naik=False)
    assert await _tersedia("sup_g5f7a") == 300_000
    r = await klien.post(f"/api/finance-cases/{case['id']}/intent/cancel", headers=kepala_admin,
                         json={"reason": "salah pilih kasus"})
    assert r.status_code == 200, r.text
    c = await db.finance_cases.find_one({"id": case["id"]}, {"_id": 0})
    assert "resolution_intent" not in c and c["status"] not in ("resolved", "rejected"), c
    assert (c["timeline"][-1]["event"], c["timeline"][-1]["note"]) == ("niat_dibatalkan", "salah pilih kasus")
    assert await _tersedia("sup_g5f7a") == 500_000
    assert await db.cash_transactions.count_documents({"ref_type": "finance_case", "ref_id": case["id"]}) == 0


async def test_G5F_7_U2_lanjutkan_niat_dari_rincian(klien, kepala_admin, db, siap, monkeypatch):  # noqa: F811
    case = await _refund_mati(db, klien, kepala_admin, "sup_g5f7b", monkeypatch, sesudah_naik=True)
    r = await klien.post(f"/api/finance-cases/{case['id']}/intent/resume", headers=kepala_admin)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "resolved", r.json()
    kas = [t async for t in db.cash_transactions.find({"ref_type": "finance_case", "ref_id": case["id"]}, {"_id": 0})]
    assert [(t["direction"], t["amount"]) for t in kas] == [("in", 200_000)]
    assert await _tersedia("sup_g5f7b") == 300_000
    r = await klien.post(f"/api/finance-cases/{case['id']}/intent/resume", headers=kepala_admin)
    assert r.status_code == 400, r.text   # sudah tuntas


async def test_G5F_7_U3_niat_berefek_tidak_bisa_dibatalkan(klien, kepala_admin, db, siap, monkeypatch):  # noqa: F811
    case = await _refund_mati(db, klien, kepala_admin, "sup_g5f7c", monkeypatch, sesudah_naik=False)
    await db.finance_cases.update_one({"id": case["id"]}, {"$set": {"resolution_intent.steps.kas": {"hasil": {}}}})
    r = await klien.post(f"/api/finance-cases/{case['id']}/intent/cancel", headers=kepala_admin,
                         json={"reason": "salah pilih kasus"})
    assert r.status_code == 409 and "sudah berefek" in r.json()["detail"], r.text
    c = await db.finance_cases.find_one({"id": case["id"]}, {"_id": 0})
    assert c["resolution_intent"]["status"] == "pending" and "saga_lock" not in c


async def test_G5F_7_U4_alasan_dan_izin(klien, kepala_admin, db, siap, monkeypatch, akun, sesi,  # noqa: F811
                                        peran_tanpa_acuan):
    case = await _refund_mati(db, klien, kepala_admin, "sup_g5f7d", monkeypatch, sesudah_naik=False)
    r = await klien.post(f"/api/finance-cases/{case['id']}/intent/cancel", headers=kepala_admin, json={"reason": "x"})
    assert r.status_code == 400 and "Alasan" in r.json()["detail"], r.text
    h = await sesi(await akun(await peran_tanpa_acuan({"finance_case": ["view"]}, label="Kasus Lihat G5F7")))
    for p in ("resume", "cancel"):
        r = await klien.post(f"/api/finance-cases/{case['id']}/intent/{p}", headers=h, json={"reason": "salah pilih"})
        assert r.status_code == 403, (p, r.text)
