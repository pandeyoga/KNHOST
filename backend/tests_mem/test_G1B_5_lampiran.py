"""G1-B (TAX-S) Tugas 5 — lampiran bukti Setor pajak (opsional): unggah saat draf atau sesudah diposting, unduh, hapus
hanya saat draf (`docs/superpowers/plans/2026-11-29-g1-b-setor-pajak.md`).

Persiapan (FIXTURE, sisip langsung): PT uji `ent_uji_g1bl` (kode G1BL) + rekening `rek_g1bl`; pemetaan
`pajak.hutang_pph4_2` → 2-1300 lewat API. Berkas uji PDF kecil berawalan `%PDF-` (tanda isi PDF). "Hari ini"
dibekukan 10 Nov 2026 10.00 WIB.
"""
import datetime

import pytest

from pembantu import pt_uji as _pt_uji

pytestmark = pytest.mark.anyio
HARI_INI = datetime.datetime(2026, 11, 10, 3, 0, tzinfo=datetime.timezone.utc)
BASE = "/api/tax/remittances"
REK = "rek_g1bl"
PDF = b"%PDF-1.4\n% bukti setor uji\n%%EOF\n"


@pytest.fixture(scope="module", autouse=True)
def _hari_ini(tmp_path_factory):
    """Jam dibekukan + lampiran ditulis ke folder sementara uji, bukan `backend/uploads` (pola PK-24)."""
    from services import book_date, storage_service
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(book_date, "_sekarang", lambda: HARI_INI)
        mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("g1b_lampiran"))
        yield


@pytest.fixture(scope="module")
async def pt(aplikasi, db):
    from services.entity_lifecycle_service import invalidate_status_cache
    eid = await _pt_uji("G1BL")
    invalidate_status_cache()
    await db.bank_accounts.insert_one({"id": REK, "name": "BCA G1BL", "entity_id": eid, "account_type": "bank",
                                       "cash_type": "kas_besar", "bank_name": "BCA", "account_number": "3",
                                       "is_active": True, "opening_balance": 50_000_000.0})
    return eid


@pytest.fixture(scope="module")
async def adm(klien, sesi, pt):
    h = await sesi("admin@kainnusantara.id", entitas=pt)
    r = await klien.put("/api/gl/account-mappings/pajak.hutang_pph4_2", headers=h, json={
        "entity_id": pt, "account_code": "2-1300", "reason": "uji G1-B lampiran"})
    assert r.status_code == 200, r.text
    return h


async def _draf(klien, h, kunci):
    r = await klien.post(BASE, headers={**h, "Idempotency-Key": kunci}, json={
        "jenis": "pph4_2", "masa": "2026-10", "nominal": 25_000, "tanggal_setor": "2026-11-10", "account_id": REK})
    assert r.status_code == 200, r.text
    return r.json()


async def _unggah(klien, h, sid, isi=PDF, nama="bukti-setor.pdf", jenis="application/pdf"):
    return await klien.post(f"{BASE}/{sid}/attachments", headers=h, files={"file": (nama, isi, jenis)})


async def test_G1B_T5_U1_unggah_unduh_hapus_saat_draf(klien, adm, pt):
    d = await _draf(klien, adm, "g1bl-u1")
    r = await _unggah(klien, adm, d["id"])
    assert r.status_code == 200, r.text
    att = r.json()
    assert (att["filename"], att["content_type"], att["size"]) == ("bukti-setor.pdf", "application/pdf", len(PDF))
    r = await klien.get(f"{BASE}/{d['id']}/attachments/{att['id']}", headers=adm)
    assert r.status_code == 200 and r.content == PDF, r.text
    r = await klien.get(f"{BASE}/{d['id']}", headers=adm)
    assert [a["id"] for a in r.json()["attachments"]] == [att["id"]]
    r = await klien.delete(f"{BASE}/{d['id']}/attachments/{att['id']}", headers=adm)
    assert r.status_code == 200 and r.json()["attachments"] == [], r.text
    r = await klien.get(f"{BASE}/{d['id']}/attachments/{att['id']}", headers=adm)
    assert r.status_code == 404, r.text


async def test_G1B_T5_U2_berkas_tak_sah_400(klien, adm):
    d = await _draf(klien, adm, "g1bl-u2")
    r = await _unggah(klien, adm, d["id"], isi=b"bukan pdf", nama="bukti.pdf")
    assert r.status_code == 400, r.text
    r = await _unggah(klien, adm, d["id"], isi=b"MZ....", nama="virus.exe", jenis="application/octet-stream")
    assert r.status_code == 400 and "Tipe file tidak didukung" in r.json()["detail"], r.text


async def test_G1B_T5_U3_sesudah_diposting_boleh_unggah_tidak_boleh_hapus(klien, adm):
    d = await _draf(klien, adm, "g1bl-u3")
    a1 = (await _unggah(klien, adm, d["id"])).json()
    r = await klien.post(f"{BASE}/{d['id']}/post", headers=adm)
    assert r.status_code == 200 and r.json()["status"] == "diposting", r.text
    r = await _unggah(klien, adm, d["id"], nama="ntpn.pdf")
    assert r.status_code == 200, r.text
    r = await klien.delete(f"{BASE}/{d['id']}/attachments/{a1['id']}", headers=adm)
    assert r.status_code == 409 and "hanya bisa dihapus saat draf" in r.json()["detail"], r.text
    r = await klien.post(f"{BASE}/{d['id']}/void", headers=adm, json={"reason": "salah jenis pajak"})
    assert r.status_code == 200, r.text
    r = await _unggah(klien, adm, d["id"], nama="lagi.pdf")
    assert r.status_code == 409 and "Dibatalkan" in r.json()["detail"], r.text


async def test_G1B_T5_U4_izin_lampiran(klien, akun, sesi, adm, pt, peran_tanpa_acuan):
    d = await _draf(klien, adm, "g1bl-u4")
    lihat = await sesi(await akun(await peran_tanpa_acuan({"tax_remittance": ["view"]}), entitas=(pt,)), entitas=pt)
    assert (await _unggah(klien, lihat, d["id"])).status_code == 403
    a = (await _unggah(klien, adm, d["id"])).json()
    r = await klien.get(f"{BASE}/{d['id']}/attachments/{a['id']}", headers=lihat)
    assert r.status_code == 200 and r.content == PDF
    assert (await klien.delete(f"{BASE}/{d['id']}/attachments/{a['id']}", headers=lihat)).status_code == 403
