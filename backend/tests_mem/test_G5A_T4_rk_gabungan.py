"""G5-A T4 (keputusan pemilik E5) — REKENING KORAN GABUNGAN pelanggan per PT: piutang + titipan & saldo kredit.

`GET /customers/{id}/statement/combined?entity_id&from&to` disusun dari BARIS JURNAL (buku besar) akun piutang usaha dan
akun titipan (uang muka pelanggan + saldo kredit) yang sumbernya milik pelanggan itu (pemeta `party_resolver`), di satu
PT. Kolom: Piutang (±) · Titipan & kredit (±) · Posisi bersih (saldo piutang − saldo titipan & kredit). Baris yang
menggerakkan dua akun (reklas uang muka, pakai titipan) tampil satu baris dengan dua angka.

Persiapan (ALUR lewat API kecuali FIXTURE): PT `ent_ksc` + `ent_kanda`, rekening transfer di keduanya, pelanggan G,
pesanan Rp 1.000.000 tanpa PPN (FIXTURE dokumen; jurnalnya lewat `gl_service.post_order_revenue_and_cogs`).

Hitung tangan (rancangan §10 Bagian 2):
  1. DP 300.000 sebelum kirim (kwitansi → Dr kas / Cr 2-1400)        piutang 0          titipan +300.000 bersih −300.000
  2. kirim → pendapatan Dr 1-1200 1.000.000 / Cr pendapatan           piutang +1.000.000                 bersih  700.000
  3. reklas uang muka Dr 2-1400 300.000 / Cr 1-1200 300.000           piutang −300.000   titipan −300.000 bersih  700.000
  4. kwitansi 400.000 (Dr kas / Cr 1-1200)                            piutang −400.000                   bersih  300.000
  5. Terima titipan 200.000 tanpa pesanan (Dr kas / Cr 2-1400)        —                  titipan +200.000 bersih  100.000
  6. pakai titipan 100.000 untuk pesanan (Dr 2-1400 / Cr 1-1200)      piutang −100.000   titipan −100.000 bersih  100.000
  Akhir: piutang 200.000 · titipan 100.000 · posisi bersih 100.000.

    python -m pytest backend/tests_mem/test_G5A_T4_rk_gabungan.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import datetime as _dt
import itertools
import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
_n = itertools.count(1)
SIMPAN: dict = {}


def _id(awal: str) -> str:
    return f"{awal}_g5a4_{uuid.uuid4().hex[:8]}"


def _hari(n: int) -> str:
    return (_dt.datetime.now(_dt.timezone(_dt.timedelta(hours=7))) + _dt.timedelta(days=n)).date().isoformat()


async def _rekening(klien, h, eid: str, nomor: str) -> None:
    r = await klien.post("/api/bank-accounts", headers=h, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"], "name": f"BCA {nomor}",
        "account_number": nomor, "holder_name": "PT Uji", "entity_id": eid})
    assert r.status_code == 200, r.text


@pytest.fixture(scope="module")
async def siap(klien, db, sesi):
    h = await sesi("admin@kainnusantara.id", entitas=KSC)
    hk = await sesi("admin@kainnusantara.id", entitas=KANDA)
    await _rekening(klien, h, KSC, "554-000-0001")
    await _rekening(klien, hk, KANDA, "554-000-0002")
    G = _id("cus")
    await db.customers.insert_one({"id": G, "name": "Toko G5A4", "code": "G5A4", "entity_id": KSC,
                                   "status": "active"})                                              # FIXTURE
    return {"h": h, "hk": hk, "G": G}


async def _kw(klien, h, cid, eid, amount, **lain):
    body = {"customer_id": cid, "amount": amount, "method": "transfer", "entity_id": eid,
            "reference_no": f"TRF-G5A4-{next(_n)}", "notes": "uji G5-A T4", **lain}
    r = await klien.post("/api/ar-receipts", headers=h, json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def test_G5A_T4_U0_alur_hitung_tangan(klien, db, siap):
    from services import gl_service as gl
    G = siap["G"]
    so = {"id": _id("so"), "number": "SO-G5A4-1", "entity_id": KSC, "customer_id": G, "customer_name": "Toko G5A4",
          "status": "confirmed", "grand_total": 1_000_000.0, "ppn_amount": 0.0, "payments": [], "paid_total": 0,
          "payment_status": "unpaid", "payment_term_code": "DP30", "items": [], "created_at": now_iso()}   # FIXTURE
    await db.sales_orders.insert_one(dict(so))
    await _kw(klien, siap["h"], G, KSC, 300_000, allocations=[{"order_id": so["id"], "amount": 300_000}])   # 1
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"status": "shipped"}})              # FIXTURE kirim
    await gl.post_order_revenue_and_cogs(so["id"])                                                    # 2 + 3
    await _kw(klien, siap["h"], G, KSC, 400_000, allocations=[{"order_id": so["id"], "amount": 400_000}])   # 4
    await _kw(klien, siap["h"], G, KSC, 200_000, jadikan_titipan=True)                                # 5
    await _kw(klien, siap["h"], G, KSC, 0, use_deposit_amount=100_000,
              allocations=[{"order_id": so["id"], "amount": 100_000}])                                # 6
    SIMPAN["so"] = so


async def _rk(klien, siap, **params):
    return await klien.get(f"/api/customers/{siap['G']}/statement/combined", headers=siap["h"],
                           params={"entity_id": KSC, "from": _hari(-1), "to": _hari(0), **params})


async def test_G5A_T4_U1_rekening_koran_gabungan_hitung_tangan(klien, siap):
    r = await _rk(klien, siap)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["opening"] == {"piutang": 0, "titipan": 0, "bersih": 0}
    langkah = [(x["piutang"], x["titipan"], x["bersih"]) for x in j["rows"]]
    assert langkah == [(0, 300_000, -300_000), (1_000_000, 0, 700_000), (-300_000, -300_000, 700_000),
                       (-400_000, 0, 300_000), (0, 200_000, 100_000), (-100_000, -100_000, 100_000)], langkah
    assert j["closing"] == {"piutang": 200_000, "titipan": 100_000, "bersih": 100_000}
    assert {x["doc_label"] for x in j["rows"]} <= {"Kwitansi", "Surat jalan", "Penyesuaian"}


async def test_G5A_T4_U2_saldo_awal_melintasi_batas_tanggal(klien, siap):
    r = await _rk(klien, siap, **{"from": _hari(1), "to": _hari(1)})
    j = r.json()
    assert j["rows"] == []
    assert j["opening"] == j["closing"] == {"piutang": 200_000, "titipan": 100_000, "bersih": 100_000}


async def test_G5A_T4_U3_PT_terpisah(klien, siap):
    await _kw(klien, siap["hk"], siap["G"], KANDA, 50_000, jadikan_titipan=True)
    r = await _rk(klien, siap)
    assert r.json()["closing"] == {"piutang": 200_000, "titipan": 100_000, "bersih": 100_000}
    r = await klien.get(f"/api/customers/{siap['G']}/statement/combined", headers=siap["hk"],
                        params={"entity_id": KANDA, "from": _hari(-1), "to": _hari(0)})
    assert r.status_code == 200, r.text
    assert r.json()["closing"] == {"piutang": 0, "titipan": 50_000, "bersih": -50_000}


async def test_G5A_T4_U4_semua_PT_ditolak(klien, sesi, siap):
    semua = await sesi("admin@kainnusantara.id", entitas="all")
    r = await klien.get(f"/api/customers/{siap['G']}/statement/combined", headers=semua)
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == "Pilih satu PT untuk rekening koran."


async def test_G5A_T4_U5_cetak_rekening_koran_gabungan(klien, siap):
    r = await klien.get(f"/api/customers/{siap['G']}/statement/combined.pdf", headers=siap["h"],
                        params={"entity_id": KSC, "from": _hari(-1), "to": _hari(0), "format": "html"})
    assert r.status_code == 200, r.text
    assert "Rekening Koran Gabungan" in r.text and "Posisi bersih" in r.text and "100.000" in r.text


async def test_G5A_T4_U6_izin(klien, siap, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong):
    tanpa = await akun(await peran_tanpa_acuan({"ar_receipt": ["view"]}))
    r = await klien.get(f"/api/customers/{siap['G']}/statement/combined", headers=await sesi(tanpa),
                        params={"entity_id": KSC, "from": _hari(-1), "to": _hari(0)})
    assert r.status_code == 200, r.text
    # Redaktor nominal (G3-C, M36 d): tanpa izin lihat harga jual, angka satu rantai pesanan tersamar — kolom tetap ada.
    assert r.json()["closing"]["bersih"] == "••••" and r.json()["rows"][0]["piutang"] == "••••", r.json()["closing"]
    kosong = await akun(await peran_manajer_kosong())
    r = await klien.get(f"/api/customers/{siap['G']}/statement/combined", headers=await sesi(kosong),
                        params={"entity_id": KSC})
    assert r.status_code == 403, r.text
    tanpa_cetak = await sesi(tanpa)
    r = await klien.get(f"/api/customers/{siap['G']}/statement/combined.pdf", headers=tanpa_cetak,
                        params={"entity_id": KSC, "format": "html"})
    assert r.status_code == 403, r.text
