"""Perbaikan tinjauan akhir G4 (kursi uang) M-7 — empat mata Lapor Bayar (D3) tidak menghalangi PENUNTASAN Terima yang
macet bila kwitansinya sudah tuntas.

Terima pertama (oleh rekan yang berwenang) menerbitkan kwitansi lalu mati sebelum laporan ditandai diterima; laporan
tertinggal `memproses` dan klaimnya basi. Mengulang Terima hanya menuntaskan keputusan yang SUDAH diambil (kwitansi yang
ada dipakai, tidak ada kwitansi baru) — bukan keputusan uang baru, jadi D3 tidak berlaku. Dulu pemeriksaan D3 berjalan
sebelum cabang pemulihan, sehingga pelapor yang mengulang mendapat 403. Tanpa kwitansi (atau kwitansi setengah jadi), D3
tetap berlaku seperti biasa.

Persiapan (pola `test_G4B_T2_empat_mata.py`): pesanan CBD Rp 1.000.000 tertahan bayar di `ent_ksc`; pelapor Finance A,
rekan Finance B; bawaan `kontrol.lapor_bayar.min_orang` "2".
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from test_G4B_T1_kelebihan_titipan import KSC, PDF, _id, _isi, _kwitansi, _laporan, _pesan, _rekening

PESAN_D3 = ("Terima lapor bayar harus diputuskan orang lain: Anda yang mengajukannya. Minta rekan yang berwenang. "
            "Admin dapat mengubah aturan ini di Pengaturan › Persetujuan › Kontrol dua orang.")


@pytest.fixture(scope="module", autouse=True)
def _unggahan_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("unggahan_g4fix_m7"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun, sesi):
    A = await _rekening(klien, kepala_admin, name="BCA Penerimaan M7", account_number="434-555-6667",
                        show_on_documents=True)
    cus, adr, prd = _id("cus"), _id("adr"), _id("prd")
    await db.customers.insert_one({"id": cus, "name": "Toko M7", "entity_id": KSC, "status": "active",
                                   "addresses": [{"id": adr, "label": "Utama", "city": "Bandung",
                                                  "address": "Jl. Uji 7", "recipient_name": "Bu Uji",
                                                  "phone": "081200000077"}]})
    await db.products.insert_one({"id": prd, "sku": "M7-KAIN", "name": "Kain M7", "price": 10000,
                                  "base_unit": "meter", "status": "active", "lifecycle": "produksi", "category": "uji"})
    await db.warehouses.insert_one({"id": "wh_g4b1", "name": "Gudang M7", "entity_id": KSC, "city": "Bandung"})
    sales = await akun("sales")
    fin, fin2 = await akun("finance"), await akun("finance")
    return {"h": kepala_admin, "A": A, "cus": cus, "adr": adr, "prd": prd, "sales": sales, "fin": fin, "fin2": fin2,
            "h_fin": await sesi(fin), "h_fin2": await sesi(fin2)}


async def _lapor(klien, siap, oid):
    r = await klien.post(f"/api/sales-orders/{oid}/payment-reports", headers=siap["h_fin"],
                         json=_isi(siap, 1_000_000))
    assert r.status_code == 200, r.text
    rep = r.json()
    r = await klien.post(f"/api/payment-reports/{rep['id']}/attachments", headers=siap["h_fin"],
                         files={"file": ("bukti.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    return rep


def _klaim_basi():
    from services import payment_report_service as prs
    at = (datetime.now(timezone.utc) - timedelta(minutes=prs.KLAIM_BASI_MENIT + 5)).isoformat()
    return {"token": "klaim_lama", "by": "usr_lama", "by_name": "Finance B", "at": at}


async def test_G4fix_M7_pelapor_menuntaskan_terima_yang_kwitansinya_sudah_ada(klien, db, siap):
    from services import ar_receipt_service as ars
    from services import payment_report_service as prs
    so = await _pesan(klien, db, siap)
    rep = await _lapor(klien, siap, so["id"])
    lap = await _laporan(db, rep["id"])
    # Terima pertama oleh rekan (Finance B) menerbitkan kwitansi tuntas, lalu mati sebelum laporan ditandai diterima.
    kw = await ars.create_receipt(prs.isi_kwitansi(lap, await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})),
                                  {"id": siap["fin2"]["id"], "name": siap["fin2"]["name"], "role": "finance"})
    await db.payment_reports.update_one({"id": rep["id"]}, {"$set": {"status": "memproses", "claim": _klaim_basi()}})
    # Layar: tombol Terima pelapor tidak dimatikan D3 untuk penuntasan (penilaian = aturan Terima).
    r = await klien.get(f"/api/sales-orders/{so['id']}/payment-reports", headers=siap["h_fin"])
    baris = next(x for x in r.json()["items"] if x["id"] == rep["id"])
    assert baris["terima_kontrol"] == {"ditolak": False, "pesan": ""}, baris
    r = await klien.post(f"/api/payment-reports/{rep['id']}/terima", headers=siap["h_fin"])
    assert r.status_code == 200, r.text
    assert r.json()["receipt_number"] == kw["number"]
    assert [k["id"] for k in await _kwitansi(db, rep["id"])] == [kw["id"]]     # tidak ada kwitansi kedua
    lap = await _laporan(db, rep["id"])
    assert lap["status"] == "diterima" and lap["receipt_id"] == kw["id"]


async def test_G4fix_M7_tanpa_kwitansi_d3_tetap_berlaku(klien, db, siap):
    so = await _pesan(klien, db, siap)
    rep = await _lapor(klien, siap, so["id"])
    await db.payment_reports.update_one({"id": rep["id"]}, {"$set": {"status": "memproses", "claim": _klaim_basi()}})
    r = await klien.get(f"/api/sales-orders/{so['id']}/payment-reports", headers=siap["h_fin"])
    baris = next(x for x in r.json()["items"] if x["id"] == rep["id"])
    assert baris["terima_kontrol"] == {"ditolak": True, "pesan": PESAN_D3}, baris
    r = await klien.post(f"/api/payment-reports/{rep['id']}/terima", headers=siap["h_fin"])
    assert r.status_code == 403 and r.json()["detail"] == PESAN_D3, r.text
    assert await _kwitansi(db, rep["id"]) == []


async def test_G4fix_M7_kwitansi_setengah_jadi_d3_tetap_berlaku(klien, db, siap):
    from core_utils import now_iso
    so = await _pesan(klien, db, siap)
    rep = await _lapor(klien, siap, so["id"])
    await db.ar_receipts.insert_one({"id": _id("arc"), "number": "AR-M7-SETENGAH", "payment_report_id": rep["id"],
                                     "status": "posted", "effects_done": False, "customer_id": siap["cus"],
                                     "entity_id": KSC, "amount": 1_000_000, "created_at": now_iso()})
    await db.payment_reports.update_one({"id": rep["id"]}, {"$set": {"status": "memproses", "claim": _klaim_basi()}})
    r = await klien.post(f"/api/payment-reports/{rep['id']}/terima", headers=siap["h_fin"])
    assert r.status_code == 403 and r.json()["detail"] == PESAN_D3, r.text
