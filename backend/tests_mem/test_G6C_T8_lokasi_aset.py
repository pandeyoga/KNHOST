"""G6-C T8 (AT-2, 14-AT-13) — lokasi kerja, pemegang, nomor seri aset + pindah lokasi berriwayat (tanpa jurnal).

Rencana `docs/superpowers/plans/2026-11-29-g6-c-tagihan-mutasi-aset.md` Tugas 8. Lokasi = lokasi kerja
(`warehouse_sites`, lingkup lokasi G3-B). `POST /api/fixed-assets/{id}/pindah-lokasi` (izin `fixed_asset.update`)
mencatat riwayat {dari, ke, pemegang lama/baru, tanggal, catatan}; lokasi diubah HANYA lewat pindah lokasi.
Fixture: dua lokasi uji disisipkan langsung; aset dibuat lewat API dengan sumber "Dibeli secara hutang" (PT uji
menyalakan jalur lama + pemetaan 2-1900) supaya tanpa kas.
"""
import datetime as dt

import pytest

from pembantu import AKTOR_UJI, buka_sumber_hutang, pt_uji

pytestmark = pytest.mark.anyio
SOR, BJR = "site_g6ct8_sor", "site_g6ct8_bjr"
URL = "/api/fixed-assets"


@pytest.fixture(scope="module", autouse=True)
def _hari_ini_tetap():
    """Tinjauan akhir G6 I-1 — "hari ini" tanggal buku (WIB) dibekukan 20 Nov 2026 untuk seluruh modul: aset diperoleh
    2026-11-02 lalu dilepas TANPA tanggal (= hari ini). Mulai Desember November belum disusutkan, sehingga Lepas 409
    "penyusutan tertinggal" (R1.9, ruling T11 — perilaku benar). Satu sumber "hari ini" = `book_date._sekarang`."""
    from services import book_date
    beku = dt.datetime(2026, 11, 20, 10, 0, tzinfo=book_date.WIB).astimezone(dt.timezone.utc)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(book_date, "_sekarang", lambda: beku)
        yield


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    from services import gl_mapping_service as glm
    eid = await pt_uji("G6CT8")
    await glm.set_mapping("aset.sumber_hutang", eid, "2-1900", "uji G6-C T8", AKTOR_UJI)
    await buka_sumber_hutang(eid)
    for sid, nama in ((SOR, "Soreang Uji T8"), (BJR, "Banjaran Uji T8")):
        await db.warehouse_sites.insert_one({"id": sid, "name": nama, "city": "Bandung", "is_active": True})
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


async def _aset(klien, pt, **kw):
    # PP-15 — laptop yang sama dicatat di beberapa uji: pertanyaan "mungkin sudah dicatat" dijawab tetap.
    r = await klien.post(URL, headers={**pt["h"], "X-Tetap-Catat": "1"}, json={
        "name": "Laptop kasir", "category": "Inventaris & Perabot Kantor", "acquisition_cost": 9_000_000,
        "acquisition_date": "2026-11-02", "useful_life_months": 36, "funding_source": "hutang",
        "entity_id": pt["id"], **kw})
    return r


async def test_G6C_T8_U1_buat_dengan_lokasi_lalu_pindah(klien, db, pt):
    r = await _aset(klien, pt, location_id=SOR, holder_name="Rina", serial_number="SN-001")
    assert r.status_code == 200, r.text
    a = r.json()
    assert (a["location_id"], a["holder_name"], a["serial_number"]) == (SOR, "Rina", "SN-001")
    n_je = await db.journal_entries.count_documents({})
    r = await klien.post(f"{URL}/{a['id']}/pindah-lokasi", headers=pt["h"],
                         json={"location_id": BJR, "holder_name": "Dodi", "date": "2026-11-20", "note": "kasir pindah"})
    assert r.status_code == 200, r.text
    b = await db.fin_fixed_assets.find_one({"id": a["id"]}, {"_id": 0})
    assert (b["location_id"], b["holder_name"]) == (BJR, "Dodi")
    h = b["location_history"]
    assert len(h) == 1 and (h[0]["from"], h[0]["to"], h[0]["holder_from"], h[0]["holder_to"], h[0]["date"]) == (
        SOR, BJR, "Rina", "Dodi", "2026-11-20")
    assert await db.journal_entries.count_documents({}) == n_je   # pindah lokasi tanpa jurnal
    # daftar disaring lokasi
    r = await klien.get(URL, headers=pt["h"], params={"location_id": BJR})
    assert [x["id"] for x in r.json()] == [a["id"]]
    meta = (await klien.get(f"{URL}/meta", headers=pt["h"])).json()
    assert {SOR, BJR} <= {x["id"] for x in meta["lokasi"]}


async def test_G6C_T8_U2_lokasi_tak_dikenal_400_tanpa_tulisan(klien, db, pt):
    n = await db.fin_fixed_assets.count_documents({})
    r = await _aset(klien, pt, location_id="site_tidak_ada")
    assert r.status_code == 400 and "Lokasi" in r.json()["detail"], r.text
    assert await db.fin_fixed_assets.count_documents({}) == n
    a = (await _aset(klien, pt)).json()
    r = await klien.post(f"{URL}/{a['id']}/pindah-lokasi", headers=pt["h"], json={"location_id": "site_tidak_ada"})
    assert r.status_code == 400, r.text


async def test_G6C_T8_U3_patch_pemegang_seri_lokasi_lewat_pindah(klien, db, pt):
    a = (await _aset(klien, pt, location_id=SOR)).json()
    r = await klien.patch(f"{URL}/{a['id']}", headers=pt["h"], json={"holder_name": "Budi", "serial_number": "SN-9"})
    assert r.status_code == 200 and (r.json()["holder_name"], r.json()["serial_number"]) == ("Budi", "SN-9"), r.text
    r = await klien.patch(f"{URL}/{a['id']}", headers=pt["h"], json={"location_id": BJR})
    assert r.status_code == 400 and "Pindah lokasi" in r.json()["detail"], r.text


async def test_G6C_T8_U4_aset_dilepas_tidak_bisa_dipindah(klien, db, pt):
    a = (await _aset(klien, pt, location_id=SOR)).json()
    assert (await klien.post(f"{URL}/{a['id']}/dispose", headers=pt["h"], json={"proceeds": 0})).status_code == 200
    r = await klien.post(f"{URL}/{a['id']}/pindah-lokasi", headers=pt["h"], json={"location_id": BJR})
    assert r.status_code == 409, r.text


async def test_G6C_T8_U5_izin(klien, db, pt, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong):
    a = (await _aset(klien, pt, location_id=SOR)).json()
    kosong = await sesi(await akun(await peran_manajer_kosong(), entitas=(pt["id"],)), entitas=pt["id"])
    r = await klien.post(f"{URL}/{a['id']}/pindah-lokasi", headers=kosong, json={"location_id": BJR})
    assert r.status_code == 403, r.text
    rid = await peran_tanpa_acuan({"fixed_asset": ["view", "update"]}, label="G6C T8 aset")
    h = await sesi(await akun(rid, entitas=(pt["id"],)), entitas=pt["id"])
    r = await klien.post(f"{URL}/{a['id']}/pindah-lokasi", headers=h, json={"location_id": BJR})
    assert r.status_code == 200, r.text
