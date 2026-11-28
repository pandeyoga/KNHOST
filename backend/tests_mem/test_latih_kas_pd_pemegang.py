"""Kas & Bank 4 (gelombang perbaikan akhir, tinjauan akhir Minor 13) — data latihan keuangan F07
(`scripts/latih_keuangan/c_kas.pd_kas_kecil`) tidak melanggar batas PD terbuka per pemegang (`kas.pd_terbuka_maks`,
bawaan 1). Dulu PD semua peserta diajukan atas nama SATU akun sales, jadi peserta 02 dst. tertahan 409 ("… masih memegang
uang muka …") dan langkahnya tercatat ✗. Kini tiap peserta mendapat PD atas nama karyawan sales latihannya sendiri
(`sales.latihNN@`, bertanda latihan), jadi PD tiap peserta bisa diajukan, disetujui, dan dicairkan.

ALUR: prep seed dijalankan apa adanya lewat klien ASGI dalam-proses (`scripts.demo_api.Api`, endpoint resmi) di atas
database tiruan — peserta 01 dan 02 — lalu PD keduanya dicairkan lewat API. Akun karyawan latihan yang sudah ada dipakai
ulang (skrip dijalankan lagi), tidak dibuat dua kali.
"""
import pytest

pytestmark = pytest.mark.anyio


async def test_latih_F07_pd_tiap_peserta_atas_nama_karyawan_latihannya(klien, db, kepala_admin):
    from scripts.demo_api import Api
    from scripts.latih_keuangan import c_kas
    from scripts.latih_keuangan.konteks import KSC, TANDA, LatihCtx, Peserta
    cst = (await db.business_entities.find_one({"doc_prefix": "CST"}, {"_id": 0, "id": 1}) or {}).get("id", "")
    api = Api()
    lc = LatihCtx(api, cst)
    try:
        hasil = [await c_kas.pd_kas_kecil(lc, Peserta(i)) for i in (1, 2)]
        ulang = await c_kas._karyawan_pd(lc, Peserta(1))          # dijalankan lagi: akun yang sama
    finally:
        await api.close()
    assert [h["status"] for h in hasil] == ["approved"] * 2, hasil
    pds = [await db.cash_advances.find_one({"id": h["pd_id"]}, {"_id": 0}) for h in hasil]
    pemegang = [pd["pemegang"] for pd in pds]
    assert [p["jenis"] for p in pemegang] == ["pengguna", "pengguna"] and pemegang[0]["id"] != pemegang[1]["id"], pemegang
    assert [p["nama"] for p in pemegang] == ["Latihan 01 · Karyawan Sales", "Latihan 02 · Karyawan Sales"], pemegang
    assert ulang.user["id"] == pemegang[0]["id"]
    staf = await db.users.find({"email": {"$regex": r"^sales\.latih0[12]@"}}, {"_id": 0}).to_list(10)
    assert sorted((u["email"], u["role"], u.get("training_batch")) for u in staf) == [
        ("sales.latih01@kainnusantara.id", "sales", TANDA), ("sales.latih02@kainnusantara.id", "sales", TANDA)], staf
    # Peserta mencairkan PD masing-masing dari Kas Toko (FIXTURE: rekening kas kecil KSC): pemegang berbeda → tidak
    # saling menahan
    await db.bank_accounts.insert_one({"id": "rek_latih_kas_toko", "name": "Kas Toko KSC (uji latihan)",
                                       "entity_id": KSC, "account_type": "cash", "cash_type": "kas_kecil",
                                       "is_active": True})
    for pd in pds:
        r = await klien.post(f"/api/cash-advances/{pd['id']}/disburse", headers={**kepala_admin, "X-Entity-Id": KSC},
                             json={"cash_type": "kas_kecil", "account_id": "rek_latih_kas_toko",
                                   "note": "uji latihan F07"})
        assert r.status_code == 200 and r.json()["status"] == "disbursed", r.text
