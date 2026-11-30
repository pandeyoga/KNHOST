"""G2-fix (tinjauan akhir G2, jalur uang I-2; ketetapan lead) — pagar uang M4 (b) HANYA untuk permintaan BATAL.

Keputusan pemilik M4 (b): uang yang masuk untuk pesanan yang sedang diajukan BATAL ditahan sebagai kartu Finance. Tutup
sisa hanya ada untuk pesanan terkirim sebagian (`so_close_remaining_service`): bagian yang sudah dikirim dan ditagih tidak
bisa dibatalkan, dan eksekusi tutup sisa sudah memindahkan kelebihan bayar ke titipan (BTP-4). Jadi permintaan TUTUP SISA
yang menunggu tidak menolak uang: kwitansi eksplisit, Terima Lapor Bayar, mutasi berkode, dan FIFO tetap mengalir.

Persiapan = alur API `test_G2A_T4_uang_diajukan_batal` (pesanan CBD 100 m × Rp10.000 → `approved` + `pay_hold` + kode
bayar, rekening transfer A). FIXTURE: permintaan tutup sisa menunggu disisipkan langsung di pesanan (`cancel_request`
`action=close_remaining`, `status=pending`) — pagar uang hanya membaca permintaan itu, bukan status pengiriman.

Hitung tangan: tagihan CBD Rp1.000.000; kwitansi/laporan/mutasi Rp1.000.000 → `paid_total` Rp1.000.000.
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso
from tests_mem.test_G2A_T4_uang_diajukan_batal import (  # noqa: F401 — fixture modul ikut terdaftar di sini
    KATA, KSC, PDF, TGL, _ajukan_batal, _isi_kwitansi, _pesan, _so, _teks, _unggahan_sementara, siap)

pytestmark = pytest.mark.anyio


async def _ajukan_tutup_sisa(db, so) -> None:
    """FIXTURE — permintaan tutup sisa menunggu (pola dokumen `so_cancel_service`)."""
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"cancel_request": {
        "id": f"creq_g2fx_{uuid.uuid4().hex[:6]}", "status": "pending", "action": "close_remaining",
        "reason": "Sisa barang tidak jadi diambil", "requested_at": now_iso(), "requested_by": "uji"}}})


async def test_G2fix_U_I2a_pagar_uang_hanya_untuk_batal(klien, db, siap):
    from fastapi import HTTPException
    from services import so_cancel_service as scs
    tutup = await _pesan(klien, db, siap)
    await _ajukan_tutup_sisa(db, tutup)
    await scs.pagar_uang([tutup["id"]])   # tidak melempar
    assert scs.menahan_uang(await _so(db, tutup["id"])) is False
    batal = await _pesan(klien, db, siap)
    await _ajukan_batal(klien, siap, batal)
    assert scs.menahan_uang(await _so(db, batal["id"])) is True
    with pytest.raises(HTTPException) as e:
        await scs.pagar_uang([tutup["id"], batal["id"]])
    assert e.value.status_code == 409 and batal["number"] in str(e.value.detail)


async def test_G2fix_U_I2b_kwitansi_eksplisit_diterima_selama_tutup_sisa(klien, db, siap):
    so = await _pesan(klien, db, siap)
    await _ajukan_tutup_sisa(db, so)
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_isi_kwitansi(siap, so))
    assert r.status_code == 200, r.text
    assert round(float((await _so(db, so["id"]))["paid_total"]), 2) == 1_000_000


async def test_G2fix_U_I2c_kwitansi_fifo_tidak_melewati_tutup_sisa(klien, db, siap):
    from services.ar_receipt_service import list_open_orders
    so = await _pesan(klien, db, siap)
    await _ajukan_tutup_sisa(db, so)
    fifo = [o["order_id"] for o in await list_open_orders(so["customer_id"], entity_id=KSC,
                                                          kecuali_diajukan_batal=True)]
    assert so["id"] in fifo
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_isi_kwitansi(siap, so, alokasi=False))
    assert r.status_code == 200, r.text
    assert [a["order_id"] for a in r.json()["allocations"]] == [so["id"]], r.json()["allocations"]


async def test_G2fix_U_I2d_terima_lapor_bayar_selama_tutup_sisa(klien, db, siap):
    so = await _pesan(klien, db, siap)
    r = await klien.post(f"/api/sales-orders/{so['id']}/payment-reports", headers=siap["h_sa"], json={
        "amount": 1_000_000, "transfer_date": TGL, "account_id": siap["A"], "method": "transfer",
        "reference_no": f"TRF-G2FX-{uuid.uuid4().hex[:6]}", "note": "uji"})
    assert r.status_code == 200, r.text
    rep = r.json()
    r = await klien.post(f"/api/payment-reports/{rep['id']}/attachments", headers=siap["h_sa"],
                         files={"file": ("bukti.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    await _ajukan_tutup_sisa(db, so)
    r = await klien.post(f"/api/payment-reports/{rep['id']}/terima", headers=siap["h_fin"])
    assert r.status_code == 200, r.text
    assert (await db.payment_reports.find_one({"id": rep["id"]}, {"_id": 0}))["status"] == "diterima"


async def test_G2fix_U_I2e_mutasi_berkode_tidak_jadi_kartu_selama_tutup_sisa(klien, db, siap):
    from services import bank_recon_service as brs
    from services.bank_auto_receipt_service import nilai_baris
    so = await _pesan(klien, db, siap)
    kode = (await db.payment_codes.find_one({"order_id": so["id"]}, {"_id": 0}))["code"]
    await _ajukan_tutup_sisa(db, so)
    eid = f"ext_g2fx_{uuid.uuid4().hex[:8]}"
    res = await brs.import_lines(siap["A"], "", [{"stmt_date": TGL, "amount": 1_000_000, "direction": "in",
                                                 "description": f"TRF {kode}", "ref": "", "external_id": eid}],
                                 "uji G2-fix")
    assert res["imported"] == 1, res
    h = await nilai_baris(await db.bank_statement_lines.find_one({"external_id": eid}, {"_id": 0}))
    assert h.get("alasan_kode") != "diajukan_batal" and KATA not in str(h.get("alasan") or ""), h
    assert h["keputusan"] == "C" and h["harapan"] == 1_000_000, h


async def test_G2fix_U_I2f_batal_tetap_ditahan(klien, db, siap):
    """Kontrol: permintaan BATAL tetap menahan kwitansi eksplisit (M4 b tidak berubah)."""
    so = await _pesan(klien, db, siap)
    await _ajukan_batal(klien, siap, so)
    r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json=_isi_kwitansi(siap, so))
    assert r.status_code == 409 and KATA in _teks(r), r.text
