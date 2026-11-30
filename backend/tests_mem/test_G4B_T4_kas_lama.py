"""G4-B T4 (keputusan pemilik B5, 29 Nov: "Kas lama tanpa rekening di PT yang sudah punya dua rekening sejenis: Finance
memilih per PT. Saya buatkan layar penetapan kecil. Sampai ditetapkan, opname/isi ulang jenis itu di PT tersebut
tertahan").

Perilaku tertahan SUDAH ada di basis (`bank_service.pesan_saldo_belum_pasti` di opname & isi ulang dana tetap; uji
`test_KB3_5_U8`). Paket ini menambah:
* `GET /api/bank-accounts/kas-lama?entity_id=` (izin `cash.view`) — keadaan ambigu per jenis kas PT itu: jumlah & bersih
  kas lama tanpa rekening, rekening aktif jenis itu (pilihan), bagian yang bisa ditetapkan dan yang tertahan;
* `POST /api/bank-accounts/kas-lama/tetapkan` (izin `cash.configure`, kelola rekening) — kas lama itu ditetapkan ke
  rekening PILIHAN Finance: hanya `account_id` + jejak `rekening_ditetapkan`, TANPA jurnal (aturan aman yang sama dengan
  penetapan otomatis `tetapkan_kas_tanpa_rekening`). Di PT yang sudah memakai akun buku besar per rekening, kas yang
  tercatat sebelum PT menyala butuh jurnal pindah akun yang tidak disebut keputusan → tidak ditetapkan (H4), dilaporkan.

Persiapan (pola & pembantu `test_KB3_5_kas_lama_rekening.py`): PT uji per uji + Admin PT itu (FIXTURE); rekening lewat ALUR
`POST /api/bank-accounts`; kas lama tanpa rekening disisip langsung + jurnalnya (FIXTURE) SESUDAH dua rekening kas kecil
ada (keadaan ambigu yang sudah terlanjur).

Hitung tangan: Kas Toko saldo awal 25.000.000; Kas Kecil Gudang saldo awal 0; kas lama kas kecil tanpa rekening
+10.000.000 −1.500.000 −750.000 = bersih 7.750.000. Ditetapkan ke Gudang → saldo Gudang 0 + 7.750.000 = 7.750.000, Toko
tetap 25.000.000; akun 1-1110 tetap (tanpa jurnal).

    python -m pytest backend/tests_mem/test_G4B_T4_kas_lama.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import pytest

from test_KB3_5_kas_lama_rekening import (AWAL_TOKO, BERSIH, DANA, KK, _buku_besar, _kas, _kas_lama, _kas_lama_toko,
                                          _pesan_belum_pasti, _pt, _rekening, _saldo)

pytestmark = pytest.mark.anyio


async def _ambigu(klien, db, akun, sesi, awal: str) -> dict:
    """PT ambigu: BCA (kas besar tunggal), Kas Toko & Kas Kecil Gudang (dua rekening kas kecil), lalu 3 kas lama kas kecil
    tanpa rekening (FIXTURE, data sebelum penetapan otomatis)."""
    pt = await _pt(akun, sesi, awal)
    eid = pt["id"]
    pt["rek"]["BCA"] = (await _rekening(klien, pt["h"], eid, f"BCA {pt['kode']}", "bank",
                                        opening_balance=100_000_000))["id"]
    pt["rek"]["TOKO"] = (await _rekening(klien, pt["h"], eid, f"Kas Toko {pt['kode']}", opening_balance=AWAL_TOKO,
                                         dana_tetap=DANA))["id"]
    pt["rek"]["GUDANG"] = (await _rekening(klien, pt["h"], eid, f"Kas Kecil Gudang {pt['kode']}"))["id"]
    pt["lama"] = await _kas_lama_toko(db, eid)
    return pt


async def _daftar(klien, pt: dict, h=None):
    return await klien.get("/api/bank-accounts/kas-lama", headers=h or pt["h"], params={"entity_id": pt["id"]})


async def _tetapkan(klien, pt: dict, rekening: str, jenis: str = KK, h=None, **lain):
    return await klien.post("/api/bank-accounts/kas-lama/tetapkan", headers=h or pt["h"],
                            json={"entity_id": pt["id"], "cash_type": jenis, "account_id": rekening, **lain})


# ── U1 — daftar keadaan ambigu: jenis, jumlah, bersih, pilihan rekening ─────────────────────────────────────────────
async def test_G4B_T4_U1_daftar_keadaan_ambigu(klien, db, akun, sesi):
    pt = await _ambigu(klien, db, akun, sesi, "G4B5A")
    r = await _daftar(klien, pt)
    assert r.status_code == 200, r.text
    [it] = r.json()["items"]
    assert (it["cash_type"], it["label"], it["jumlah"], it["bersih"]) == (KK, "kas kecil", 3, BERSIH), it
    assert [x["id"] for x in it["rekening"]] == [pt["rek"]["TOKO"], pt["rek"]["GUDANG"]], it["rekening"]
    assert (it["dapat_ditetapkan"], it["tertahan"], it["alasan_tertahan"]) == (
        {"jumlah": 3, "bersih": BERSIH}, {"jumlah": 0, "bersih": 0.0}, ""), it
    assert it["pesan_tertahan"] == _pesan_belum_pasti("kas kecil", pt["nama"], 3, "Rp 7.750.000", 2)


# ── U2 — tetapkan ke rekening pilihan: saldo rekening itu bertambah, buku besar tetap, opname & isi ulang terbuka ──────
async def test_G4B_T4_U2_tetapkan_ke_pilihan_finance(klien, db, akun, sesi):
    pt = await _ambigu(klien, db, akun, sesi, "G4B5B")
    gudang, toko = pt["rek"]["GUDANG"], pt["rek"]["TOKO"]
    buku = await _buku_besar(db, pt["id"])
    r = await klien.post("/api/cash-counts", headers=pt["h"], json={"account_id": toko, "jumlah_fisik": 1})
    assert r.status_code == 409, r.text                                   # tertahan sebelum ditetapkan
    r = await _tetapkan(klien, pt, gudang, catatan="Kas lama milik gudang")
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["jumlah"], j["bersih"], j["account_id"], j["rekening_nama"]) == (
        3, BERSIH, gudang, f"Kas Kecil Gudang {pt['kode']}"), j
    assert j["pesan"] == (f"3 kas lama tanpa rekening (bersih Rp 7.750.000) ditetapkan ke Kas Kecil Gudang {pt['kode']}."), j
    for lama in pt["lama"]:
        t = await _kas(db, lama["id"])
        assert t["account_id"] == gudang, t
        jj = t["rekening_ditetapkan"]
        assert (jj["oleh"], jj["oleh_id"]) == (pt["adm"]["name"], pt["adm"]["id"]), jj
        assert jj["alasan"] == (f"Ditetapkan lewat layar penetapan kas lama ke Kas Kecil Gudang {pt['kode']}: "
                                "Kas lama milik gudang"), jj
        assert (t["amount"], t["direction"], t["status"]) == (lama["amount"], lama["direction"], lama["status"])
    saldo = await _saldo(klien, pt)
    assert (saldo[gudang], saldo[toko]) == (BERSIH, float(AWAL_TOKO)), saldo
    assert await _buku_besar(db, pt["id"]) == buku                        # tanpa jurnal
    audit = await db.audit_logs.find_one({"action": "kas_lama_rekening_ditetapkan", "entity_id": gudang}, {"_id": 0})
    assert audit and audit["after"]["jumlah"] == 3 and audit["after"]["pilihan"] is True, audit
    assert (await _daftar(klien, pt)).json()["items"] == []
    for rid in (toko, gudang):
        r = await klien.post("/api/cash-counts", headers=pt["h"], json={"account_id": rid, "jumlah_fisik": 0})
        assert r.status_code == 200, r.text
    r = await klien.get(f"/api/kas-kecil/dana-tetap/{toko}", headers=pt["h"])
    assert r.json()["bisa_isi_ulang"] is True, r.json()


# ── U3 — rekening di luar pilihan sah → 400, tanpa tulisan ───────────────────────────────────────────────────────────
async def test_G4B_T4_U3_rekening_tidak_sah(klien, db, akun, sesi):
    pt = await _ambigu(klien, db, akun, sesi, "G4B5C")
    lain = await _ambigu(klien, db, akun, sesi, "G4B5D")
    mati = (await _rekening(klien, pt["h"], pt["id"], f"Kas Kecil Lama {pt['kode']}"))["id"]
    await db.bank_accounts.update_one({"id": mati}, {"$set": {"is_active": False}})   # FIXTURE: rekening nonaktif
    kasus = [(lain["rek"]["GUDANG"], KK, "Rekening bukan milik PT ini."),
             (pt["rek"]["BCA"], KK, "Rekening ini bukan rekening kas kecil."),
             (mati, KK, "Rekening ini sudah tidak aktif."),
             (pt["rek"]["TOKO"], "kas_entah", "Jenis kas tidak dikenal.")]
    for rek, jenis, pesan in kasus:
        r = await _tetapkan(klien, pt, rek, jenis)
        assert r.status_code == 400 and r.json()["detail"] == pesan, (rek, r.text)
    for lama in pt["lama"]:
        assert await _kas(db, lama["id"]) == lama


# ── U4 — ulang: tidak ada lagi yang ditetapkan → 409; jenis tanpa keadaan ambigu → 409 ──────────────────────────────
async def test_G4B_T4_U4_ulang_dan_tanpa_keadaan_ambigu(klien, db, akun, sesi):
    pt = await _ambigu(klien, db, akun, sesi, "G4B5E")
    assert (await _tetapkan(klien, pt, pt["rek"]["TOKO"])).status_code == 200
    r = await _tetapkan(klien, pt, pt["rek"]["GUDANG"])
    assert r.status_code == 409 and r.json()["detail"] == f"Tidak ada kas lama tanpa rekening kas kecil di {pt['nama']}.", r.text
    r = await _tetapkan(klien, pt, pt["rek"]["BCA"], "kas_besar")
    assert r.status_code == 409 and r.json()["detail"] == (
        f"{pt['nama']} hanya punya satu rekening kas besar aktif — kas lama tanpa rekening sudah ikut rekening itu."), r.text


# ── U5 — izin: kelola rekening (`cash.configure`) menetapkan; lihat saja hanya membaca; peran tanpa acuan ────────────
async def test_G4B_T4_U5_izin(klien, db, akun, sesi, peran_tanpa_acuan):
    pt = await _ambigu(klien, db, akun, sesi, "G4B5F")
    lihat = await peran_tanpa_acuan({"cash": ["view"]}, label="Lihat Kas G4B5")
    kelola = await peran_tanpa_acuan({"cash": ["view", "configure"]}, label="Kelola Rekening G4B5")
    h_lihat = await sesi(await akun(lihat, entitas=(pt["id"],)), entitas=pt["id"])
    h_kelola = await sesi(await akun(kelola, entitas=(pt["id"],)), entitas=pt["id"])
    assert (await _daftar(klien, pt, h_lihat)).status_code == 200
    r = await _tetapkan(klien, pt, pt["rek"]["TOKO"], h=h_lihat)
    assert r.status_code == 403 and "Kas, Bank & Kasus Keuangan" in r.json()["detail"], r.text
    r = await _tetapkan(klien, pt, pt["rek"]["TOKO"], h=h_kelola)
    assert r.status_code == 200 and r.json()["jumlah"] == 3, r.text
    tanpa = await peran_tanpa_acuan({"order": ["view"]}, label="Tanpa Kas G4B5")
    r = await _daftar(klien, pt, await sesi(await akun(tanpa, entitas=(pt["id"],)), entitas=pt["id"]))
    assert r.status_code == 403, r.text


# ── U6 — PT ber-akun per rekening: kas pra-penanda tidak ditetapkan di layar ini (butuh jurnal pindah akun — H4) ─────
async def test_G4B_T4_U6_mode_per_rekening_ditahan(klien, db, akun, sesi):
    from services import cash_account_mode as mode
    pt = await _pt(akun, sesi, "G4B5M")
    eid = pt["id"]
    pra = [await _kas_lama(db, eid, KK, "in", 2_000_000), await _kas_lama(db, eid, KK, "out", 500_000, akun="")]
    await mode.nyalakan(eid, "Uji G4-B T4")
    toko = (await _rekening(klien, pt["h"], eid, f"Kas Toko {pt['kode']}"))["id"]
    await _rekening(klien, pt["h"], eid, f"Kas Kecil Gudang {pt['kode']}")
    [it] = (await _daftar(klien, pt)).json()["items"]
    assert (it["jumlah"], it["dapat_ditetapkan"], it["tertahan"]) == (
        2, {"jumlah": 0, "bersih": 0.0}, {"jumlah": 2, "bersih": 1_500_000.0}), it
    alasan = (f"2 kas lama tanpa rekening (bersih Rp 1.500.000) tercatat sebelum {pt['nama']} memakai akun buku besar "
              "per rekening: jurnalnya milik akun kas lama, jadi tidak bisa ditetapkan di sini tanpa jurnal pindah akun. "
              "Minta akuntan memutuskan jurnal pindah akunnya.")
    assert it["alasan_tertahan"] == alasan, it
    r = await _tetapkan(klien, pt, toko)
    assert r.status_code == 409 and r.json()["detail"] == alasan, r.text
    for t in pra:
        assert await _kas(db, t["id"]) == t


# ── U7 — PT di luar penugasan pengguna → 403 ────────────────────────────────────────────────────────────────────────
async def test_G4B_T4_U7_pt_lain_403(klien, db, akun, sesi, peran_tanpa_acuan):
    pt = await _ambigu(klien, db, akun, sesi, "G4B5G")
    lain = await _pt(akun, sesi, "G4B5H")
    rid = await peran_tanpa_acuan({"cash": ["view", "configure"]}, label="Kelola Rekening PT Lain G4B5")
    h = await sesi(await akun(rid, entitas=(lain["id"],)), entitas=lain["id"])   # peran tanpa lintas PT
    r = await _daftar(klien, pt, h)
    assert r.status_code == 403, r.text
    r = await _tetapkan(klien, pt, pt["rek"]["TOKO"], h=h)
    assert r.status_code == 403, r.text
    for lama in pt["lama"]:
        assert await _kas(db, lama["id"]) == lama


# ── U8 — nilai bersih kas lama terdaftar di redaktor nominal sejak lahir (kelompok kas & bank, G3-C) ────────────────
def test_G4B_T4_U8_nominal_terdaftar():
    import nominal_registry as nr
    from services import nominal
    for jalur in ("/api/bank-accounts/kas-lama", "/api/bank-accounts/kas-lama/tetapkan"):
        assert nominal.jalur_untuk(jalur) == "kas_lama"
    assert nr.JENIS["kas_lama"]["kelompok"] == ("kas_bank",) and "bersih" in nr.KUNCI_KAS_LAMA
    assert nominal.jalur_untuk("/api/bank-accounts") is None   # jalur lain tidak ikut tersentuh
