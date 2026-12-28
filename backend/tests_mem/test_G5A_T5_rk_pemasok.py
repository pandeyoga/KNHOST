"""G5-A T5 (keputusan pemilik E5) — REKENING KORAN PEMASOK per PT: hutang + uang muka + posisi bersih.

`GET /suppliers/{id}/statement?entity_id&from&to` (`vendor_bill.view`; Semua PT → 400; `.pdf` + `document.print`) dari
baris jurnal akun hutang (`pembelian.hutang`) dan akun uang muka pemasok (`hutang.uang_muka_pemasok` + baris 1-1400 jurnal
milik dokumen uang muka pemasok — PT yang belum memindah saldonya, Kas & Bank 4) yang sumbernya milik pemasok itu
(pemeta `party_resolver`). Jurnal reklas pindah saldo dilewati, jadi posisi bersih sama sebelum & sesudah pindah saldo.

Persiapan: PT `ent_ksc`, rekening bank (FIXTURE), pemasok S, tagihan TG Rp 1.000.000 `posted` (FIXTURE dokumen; jurnalnya
lewat `gl_service.post_vendor_bill`), bayar lewat API `POST /vendor-bills/{id}/pay` dengan keputusan "jadi uang muka".

Hitung tangan:
  1. tagihan TG (Dr GR/IR / Cr 2-1100 1.000.000)                         hutang +1.000.000             bersih 1.000.000
  2. bayar 1.200.000: kas tagihan Dr 2-1100 1.000.000 / Cr bank           hutang −1.000.000             bersih 0
     kas uang muka `ap_advance` Dr 1-1400 200.000 / Cr bank (PT belum pindah)      uang muka +200.000   bersih −200.000
  Akhir: hutang 0 · uang muka 200.000 · posisi bersih −200.000.
  3. PT pindah saldo (reklas Dr 1-1410 / Cr 1-1400 200.000 — dilewati) → akhir tetap −200.000.
  4. tagihan TG2 500.000 dibayar 600.000 sesudah pindah → uang muka 1-1410 +100.000 → hutang 0 · uang muka 300.000 ·
     bersih −300.000.

    python -m pytest backend/tests_mem/test_G5A_T5_rk_pemasok.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import pytest

from core_utils import now_iso
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
HARI_INI = tanggal_buku()
SUP, SUP_LAIN = "sup_g5a5", "sup_g5a5_lain"
PENYIAP = {"id": "usr_g5a5_siap", "name": "Sinta Penyiap", "role": "finance", "email": "sinta.g5a5@uji.id"}
PENYETUJU = {"id": "usr_g5a5_setuju", "name": "Bayu Penyetuju", "role": "finance", "email": "bayu.g5a5@uji.id"}


def _tagihan(bid: str, total: float, sup: str = SUP, eid: str = KSC) -> dict:
    return {"id": bid, "bill_number": bid.upper().replace("_", "-"), "entity_id": eid, "supplier_id": sup,
            "supplier_name": "Pemasok G5A5", "status": "posted", "grand_total": float(total), "subtotal": float(total),
            "amount_paid": 0.0, "payments": [], "timeline": [], "po_id": None, "bill_date": HARI_INI,
            "created_at": now_iso()}


@pytest.fixture(scope="module")
async def dunia(db):
    from services import amendment_service
    from services import gl_service as gl
    await amendment_service.ensure_reasons()
    await db.bank_accounts.insert_one({"id": "rek_g5a5", "name": "Bank G5A5", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0,
                                       "created_at": "2000-01-01T00:00:00"})
    for sid, nama in ((SUP, "Pemasok G5A5"), (SUP_LAIN, "Pemasok Lain G5A5")):
        await db.suppliers.insert_one({"id": sid, "name": nama, "code": sid.upper(), "entity_id": KSC,
                                       "status": "active", "advance_balance": 0.0, "payment_term_code": "NET30"})
    for b in (_tagihan("vb_g5a5_1", 1_000_000), _tagihan("vb_g5a5_lain", 700_000, SUP_LAIN)):
        await db.vendor_bills.insert_one(dict(b))
        assert await gl.post_vendor_bill(b)
    return True


async def _bayar(klien, h, bid: str, amount: float, **lain):
    r = await klien.post(f"/api/vendor-bills/{bid}/pay", headers={**h, "Idempotency-Key": f"g5a5-{bid}"}, json={
        "amount": amount, "paid_at": HARI_INI, "bank_account_id": "rek_g5a5",
        "variance": {"kind": "ap_advance", "reason_code": "supplier_advance", "note": "uji G5-A T5"}, **lain})
    assert r.status_code == 200, r.text


async def _rk(klien, h, sup=SUP, **params):
    return await klien.get(f"/api/suppliers/{sup}/statement", headers=h,
                           params={"entity_id": KSC, "from": HARI_INI, "to": HARI_INI, **params})


async def test_G5A_T5_U1_rekening_koran_pemasok_hitung_tangan(klien, kepala_admin, dunia):
    await _bayar(klien, kepala_admin, "vb_g5a5_1", 1_200_000)
    r = await _rk(klien, kepala_admin)
    assert r.status_code == 200, r.text
    j = r.json()
    langkah = [(x["hutang"], x["uang_muka"], x["bersih"]) for x in j["rows"]]
    assert langkah == [(1_000_000, 0, 1_000_000), (-1_000_000, 0, 0), (0, 200_000, -200_000)], langkah
    assert [x["doc_label"] for x in j["rows"]] == ["Tagihan", "Pembayaran", "Uang muka"]
    assert j["closing"] == {"hutang": 0, "uang_muka": 200_000, "bersih": -200_000}


async def test_G5A_T5_U2_pemasok_dan_PT_lain_tidak_ikut(klien, kepala_admin, sesi, dunia):
    r = await _rk(klien, kepala_admin, sup=SUP_LAIN)
    assert r.json()["closing"] == {"hutang": 700_000, "uang_muka": 0, "bersih": 700_000}
    hk = await sesi("admin@kainnusantara.id", entitas=KANDA)
    r = await klien.get(f"/api/suppliers/{SUP}/statement", headers=hk, params={"entity_id": KANDA})
    assert r.status_code == 200, r.text
    assert r.json()["closing"] == {"hutang": 0, "uang_muka": 0, "bersih": 0} and r.json()["rows"] == []


async def test_G5A_T5_U3_posisi_bersih_sama_sebelum_dan_sesudah_pindah_saldo(klien, db, kepala_admin, dunia):
    from services import gl_service as gl
    from services import supplier_advance_cutover_service as cut
    from services import supplier_advance_mode as mode
    u = await cut.siapkan(KSC, PENYIAP)
    await cut.setujui(u["id"], u["sidik"], PENYETUJU)
    assert await mode.aktif(KSC) and await gl.akun_uang_muka_pemasok(KSC) == "1-1410"
    r = await _rk(klien, kepala_admin)
    assert r.json()["closing"] == {"hutang": 0, "uang_muka": 200_000, "bersih": -200_000}
    assert all(x["doc_type"] != "penyesuaian" for x in r.json()["rows"])   # reklas pindah saldo tidak tampil
    b2 = _tagihan("vb_g5a5_2", 500_000)
    await db.vendor_bills.insert_one(dict(b2))
    assert await gl.post_vendor_bill(b2)
    await _bayar(klien, kepala_admin, "vb_g5a5_2", 600_000, alasan_potongan="Uang mukanya untuk pesanan lain")   # PP-13 — melewati potongan wajib beralasan
    r = await _rk(klien, kepala_admin)
    assert r.json()["closing"] == {"hutang": 0, "uang_muka": 300_000, "bersih": -300_000}


async def test_G5A_T5_U4_semua_PT_dan_izin(klien, sesi, akun, peran_tanpa_acuan, peran_manajer_kosong, dunia):
    semua = await sesi("admin@kainnusantara.id", entitas="all")
    r = await klien.get(f"/api/suppliers/{SUP}/statement", headers=semua)
    assert r.status_code == 400, r.text
    tanpa = await akun(await peran_tanpa_acuan({"vendor_bill": ["view"]}))
    r = await _rk(klien, await sesi(tanpa))
    assert r.status_code == 200, r.text
    kosong = await akun(await peran_manajer_kosong())
    r = await _rk(klien, await sesi(kosong))
    assert r.status_code == 403, r.text


async def test_G5A_T5_U5_cetak(klien, kepala_admin, dunia):
    r = await klien.get(f"/api/suppliers/{SUP}/statement.pdf", headers=kepala_admin,
                        params={"entity_id": KSC, "from": HARI_INI, "to": HARI_INI, "format": "html"})
    assert r.status_code == 200, r.text
    assert "Rekening Koran Pemasok" in r.text and "Uang muka" in r.text
