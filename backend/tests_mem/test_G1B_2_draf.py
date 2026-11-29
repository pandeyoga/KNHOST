"""G1-B (TAX-S) Tugas 2 — dokumen draf Setor pajak + izin `tax_remittance.*` (`docs/superpowers/plans/
2026-11-29-g1-b-setor-pajak.md`).

Persiapan (FIXTURE, sisip langsung): PT uji `ent_uji_g1bd` (kode G1BD) + rekening bank `rek_g1bd` dan rekening kedua
`rek_g1bd_2`; rekening `rek_g1bd_lain` milik ent_ksc. "Hari ini" dibekukan 10 Nov 2026 10.00 WIB. Semua aksi lewat API
(ALUR). Peran uji baku (`02_STANDAR.md` §6): Tanpa Acuan (hanya izin yang diuji), Manajer Kosong, Sopir.
"""
import datetime

import pytest

from pembantu import jumlah, pt_uji as _pt_uji

pytestmark = pytest.mark.anyio
HARI_INI = datetime.datetime(2026, 11, 10, 3, 0, tzinfo=datetime.timezone.utc)
BASE = "/api/tax/remittances"
KSC = "ent_ksc"
REK, REK2, REK_LAIN = "rek_g1bd", "rek_g1bd_2", "rek_g1bd_lain"


@pytest.fixture(scope="module", autouse=True)
def _hari_ini():
    from services import book_date
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(book_date, "_sekarang", lambda: HARI_INI)
        yield


async def _rekening(db, rid, eid):
    await db.bank_accounts.insert_one({"id": rid, "name": f"Bank {rid}", "entity_id": eid, "account_type": "bank",
                                       "cash_type": "kas_besar", "bank_name": "BCA", "account_number": rid,
                                       "is_active": True, "opening_balance": 100_000_000.0})


@pytest.fixture(scope="module")
async def pt(aplikasi, db):
    from services.entity_lifecycle_service import invalidate_status_cache
    eid = await _pt_uji("G1BD")
    invalidate_status_cache()
    await _rekening(db, REK, eid)
    await _rekening(db, REK2, eid)
    await _rekening(db, REK_LAIN, KSC)
    return eid


@pytest.fixture(scope="module")
async def adm(sesi, pt):
    return await sesi("admin@kainnusantara.id", entitas=pt)


def _isi(**ubah):
    return {"jenis": "ppn", "masa": "2026-10", "nominal": "1.250.000", "tanggal_setor": "2026-11-10",
            "account_id": REK, "ntpn": "", "catatan": "uji draf", **ubah}


async def test_G1B_T2_U1_buat_draf(klien, db, adm, pt):
    r = await klien.post(BASE, headers={**adm, "Idempotency-Key": "g1bd-u1"}, json=_isi())
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["number"] == "G1BD/STP-00001" and d["status"] == "draf" and d["entity_id"] == pt
    # "1.250.000" (format Indonesia) → 1.250.000,00; jenis PPN → kunci akun hutang PPN (belum dipetakan: tidak dicek di draf)
    assert (d["nominal"], d["jenis"], d["jenis_nama"], d["akun_key"]) == (1_250_000.0, "ppn", "PPN", "pajak.hutang_ppn")
    assert (d["account_id"], d["cash_type"], d["masa"], d["tanggal_setor"]) == (REK, "kas_besar", "2026-10", "2026-11-10")
    assert d["cash_txn_id"] == "" and d["journal_entry_id"] == ""
    assert await jumlah("cash_transactions", {"ref_type": "tax_remittance"}) == 0
    assert await jumlah("journal_entries", {"entity_id": pt}) == 0


async def test_G1B_T2_U2_kirim_ulang_kunci_sama_satu_draf(klien, adm, pt):
    r = await klien.post(BASE, headers={**adm, "Idempotency-Key": "g1bd-u1"}, json=_isi())
    assert r.status_code == 200 and r.json()["number"] == "G1BD/STP-00001", r.text
    assert await jumlah("tax_remittances", {"entity_id": pt}) == 1


@pytest.mark.parametrize("ubah, pesan", [
    ({"jenis": "pph25"}, "Pilihan: PPN, PPh 23, PPh 4(2)"),
    ({"masa": "2026-13"}, "Masa pajak harus berbentuk TTTT-BB"),
    ({"nominal": 0}, "Nominal setoran harus lebih dari 0"),
    ({"nominal": "abc"}, "Nominal setoran harus angka"),
    ({"tanggal_setor": "kemarin"}, "Tanggal setor tidak dikenali"),
    ({"account_id": REK_LAIN}, "bukan rekening aktif"),
    ({"account_id": ""}, "Pilih rekening kas/bank"),
])
async def test_G1B_T2_U3_isian_tak_sah_400_tanpa_tulisan(klien, adm, pt, ubah, pesan):
    sebelum = await jumlah("tax_remittances", {"entity_id": pt})
    r = await klien.post(BASE, headers=adm, json=_isi(**ubah))
    assert r.status_code == 400, r.text
    assert pesan in r.json()["detail"], r.text
    assert await jumlah("tax_remittances", {"entity_id": pt}) == sebelum


async def test_G1B_T2_U4_semua_pt_ditolak(klien, sesi):
    h = await sesi("admin@kainnusantara.id", entitas="all")
    r = await klien.post(BASE, headers=h, json=_isi())
    # Pagar tulis "Semua Entitas" aplikasi (409) mendahului pemeriksaan layanan ("Pilih satu PT dulu", 400).
    assert r.status_code in (400, 409) and ("Pilih satu" in r.json()["detail"]), r.text


async def test_G1B_T2_U5_ubah_draf_dan_daftar(klien, adm, pt):
    d = (await klien.post(BASE, headers={**adm, "Idempotency-Key": "g1bd-u5"},
                          json=_isi(jenis="pph23", nominal=300_000))).json()
    r = await klien.patch(f"{BASE}/{d['id']}", headers=adm, json={"nominal": "325.500,50", "account_id": REK2,
                                                                  "ntpn": "NTPN0001"})
    assert r.status_code == 200, r.text
    assert (r.json()["nominal"], r.json()["account_id"], r.json()["ntpn"], r.json()["jenis"]) == \
        (325_500.5, REK2, "NTPN0001", "pph23")
    r = await klien.patch(f"{BASE}/{d['id']}", headers=adm, json={"masa": "10-2026"})
    assert r.status_code == 400, r.text
    r = await klien.get(BASE, headers=adm, params={"masa": "2026-10", "page_size": 1})
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 2 and len(r.json()["items"]) == 1
    r = await klien.get(BASE, headers=adm, params={"jenis": "pph23"})
    assert [x["id"] for x in r.json()["items"]] == [d["id"]]
    r = await klien.get(f"{BASE}/{d['id']}", headers=adm)
    assert r.status_code == 200 and r.json()["number"] == d["number"], r.text


async def test_G1B_T2_U6_jenis_dan_akun_belum_dipetakan(klien, adm):
    r = await klien.get(f"{BASE}/jenis", headers=adm)
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert [(j["kode"], j["akun_siap"], j["akun_kode"]) for j in items] == \
        [("ppn", False, ""), ("pph23", False, ""), ("pph4_2", False, "")]


async def test_G1B_T2_U7_izin_tanpa_acuan_manajer_kosong_sopir(klien, akun, sesi, pt, peran_tanpa_acuan,
                                                              peran_manajer_kosong, peran_sopir):
    lihat = await sesi(await akun(await peran_tanpa_acuan({"tax_remittance": ["view"]}), entitas=(pt,)), entitas=pt)
    buat = await sesi(await akun(await peran_tanpa_acuan({"tax_remittance": ["create"]}), entitas=(pt,)), entitas=pt)
    kosong = await sesi(await akun(await peran_manajer_kosong(), entitas=(pt,)), entitas=pt)
    sopir = await sesi(await akun(peran_sopir, entitas=(pt,)), entitas=pt)
    assert (await klien.get(BASE, headers=lihat)).status_code == 200
    assert (await klien.get(f"{BASE}/jenis", headers=lihat)).status_code == 200
    r = await klien.post(BASE, headers=lihat, json=_isi())
    assert r.status_code == 403, r.text
    r = await klien.post(BASE, headers=buat, json=_isi(nominal=10_000))
    assert r.status_code == 200, r.text
    for h in (kosong, sopir):
        assert (await klien.get(BASE, headers=h)).status_code == 403
        assert (await klien.post(BASE, headers=h, json=_isi())).status_code == 403
    # Z6 — pesan 403 untuk manusia, tanpa `x.y`
    r = await klien.post(BASE, headers=kosong, json=_isi())
    assert "tax_remittance" not in r.json()["detail"], r.text


async def test_G1B_T2_U8_dokumen_pt_lain(klien, akun, sesi, adm, pt, peran_tanpa_acuan):
    d = (await klien.get(BASE, headers=adm)).json()["items"][0]
    luar = await sesi(await akun(await peran_tanpa_acuan({"tax_remittance": ["view", "create"]}), entitas=(KSC,)))
    # Dokumen PT di luar penugasan: 404 "tidak ditemukan untuk entitas ini" (keberadaannya tidak dibocorkan).
    r = await klien.get(f"{BASE}/{d['id']}", headers=luar)
    assert r.status_code in (403, 404), r.text
    r = await klien.patch(f"{BASE}/{d['id']}", headers=luar, json={"ntpn": "X"})
    assert r.status_code in (403, 404), r.text
    assert (await klien.get(f"{BASE}/{d['id']}", headers=adm)).json()["ntpn"] != "X"
    r = await klien.get(BASE, headers=luar)
    assert r.status_code == 200 and all(x["entity_id"] == KSC for x in r.json()["items"]), r.text
    r = await klien.get(f"{BASE}/trm_tidak_ada", headers=adm)
    assert r.status_code == 404, r.text
