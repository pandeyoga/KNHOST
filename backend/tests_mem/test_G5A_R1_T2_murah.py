"""G5-A putaran perbaikan 1 — T2 Minor (tinjauan per tugas; probe P2, P3).

  M-1  (P2) Laporan titipan yang diterima tidak ditulis sebagai "lebih bayar": dulu `_tulis_diterima` menulis
       `lebih_bayar_titipan` = seluruh nominal dan riwayat "kelebihan … jadi titipan pelanggan" (kwitansi titipan tidak
       punya alokasi, jadi seluruhnya `unapplied`). Kini dibedakan menurut jenis: riwayat "seluruhnya titipan pelanggan".
  M-2  `_terima_titipan` gagal membuat kwitansi lalu gagal MEMERIKSA kwitansi laporan → galat asli yang diteruskan dan
       laporan kembali `menunggu` (dulu galat pemeriksaan bocor dan laporan tertinggal `memproses`) — sama dengan `terima`.
  M-3  Lapor titipan dan Terima titipan menolak pelanggan nonaktif / sudah digabung (400 berkalimat, tanpa tulisan).
  M-4  Penyapu laporan pesanan mati tidak memuat laporan titipan (tanpa pesanan): dulu ikut dimuat dan memakan jatah 500
       baris, sehingga laporan pesanan mati di belakangnya tidak pernah ditutup.
  P2   Lapor titipan di mode Semua PT → 400 "Pilih satu PT …".
  P3   Terima titipan (`jadikan_titipan`) di mode Semua PT → 409 penjaga global, tanpa kwitansi.

    python -m pytest backend/tests_mem/test_G5A_R1_T2_murah.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import itertools
import uuid

import pytest
from fastapi import HTTPException

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
PDF = b"%PDF-1.4\n" + b"0" * 2048
_n = itertools.count(1)


@pytest.fixture(scope="module", autouse=True)
def _unggahan_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("unggahan_g5r1m2"))
    yield
    mp.undo()


def _id(awal: str) -> str:
    return f"{awal}_g5r1n_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun, sesi):
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"], "name": "BCA G5R1N",
        "account_number": "565-000-0001", "holder_name": "PT Kain Suka Cita", "entity_id": KSC})
    assert r.status_code == 200, r.text
    fin, sls, sls2 = await akun("finance"), await akun("sales"), await akun("sales", entitas=(KSC, "ent_kanda"))
    return {"T": r.json()["id"], "fin": fin, "sls": sls, "sls2": sls2, "h_fin": await sesi(fin),
            "h_sls": await sesi(sls), "h_sls_all": await sesi(sls2, entitas="all"),
            "h_adm_all": await sesi("admin@kainnusantara.id", entitas="all")}


async def _pelanggan(db, siap, **lain) -> str:
    P = _id("cus")
    await db.customers.insert_one({"id": P, "name": f"Toko G5R1N {P[-4:]}", "entity_id": KSC, "status": "active",
                                   "assigned_sales_id": siap["sls"]["id"], **lain})                      # FIXTURE
    return P


async def _lapor(klien, siap, P, amount=200_000, h=None):
    return await klien.post(f"/api/customers/{P}/payment-reports", headers=h or siap["h_sls"], json={
        "amount": amount, "transfer_date": now_iso()[:10], "account_id": siap["T"], "method": "transfer",
        "reference_no": f"TRF-G5R1N-{next(_n)}", "note": "titip"})


async def _lapor_berbukti(klien, siap, P, amount=200_000) -> dict:
    r = await _lapor(klien, siap, P, amount)
    assert r.status_code == 200, r.text
    rep = r.json()
    r = await klien.post(f"/api/payment-reports/{rep['id']}/attachments", headers=siap["h_sls"],
                         files={"file": ("bukti.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    return rep


async def test_G5A_R1_T2_M1_laporan_titipan_diterima_bukan_lebih_bayar(klien, db, siap):
    P = await _pelanggan(db, siap)
    rep = await _lapor_berbukti(klien, siap, P)
    r = await klien.post(f"/api/payment-reports/{rep['id']}/terima", headers=siap["h_fin"])
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["lebih_bayar_titipan"] == 0 and out["titipan"] == 200_000
    doc = await db.payment_reports.find_one({"id": rep["id"]}, {"_id": 0})
    assert "lebih_bayar_titipan" not in doc and "lebih_bayar_titipan" not in out["report"]
    note = doc["status_history"][-1]["note"]
    assert "kelebihan" not in note and "seluruhnya titipan pelanggan" in note, note


async def test_G5A_R1_T2_M2_gagal_periksa_kwitansi_laporan_kembali_menunggu(klien, db, siap, monkeypatch):
    from services import ar_receipt_service as ars
    from services import payment_report_service as prs
    P = await _pelanggan(db, siap)
    rep = await _lapor_berbukti(klien, siap, P)
    report = await db.payment_reports.find_one({"id": rep["id"]}, {"_id": 0})

    asli, panggil = prs._kwitansi_laporan, {"gagal": False}                            # noqa: SLF001

    async def gagal(*_a, **_k):
        panggil["gagal"] = True
        raise HTTPException(status_code=400, detail="kwitansi gagal (uji)")

    async def periksa(rid):   # pemeriksaan kwitansi laporan gagal HANYA di jalur gagal (sesudah create_receipt gagal)
        if panggil["gagal"]:
            raise RuntimeError("basis data sesaat tidak terjangkau (uji)")
        return await asli(rid)
    monkeypatch.setattr(ars, "create_receipt", gagal)
    monkeypatch.setattr(prs, "_kwitansi_laporan", periksa)
    with pytest.raises(HTTPException) as e:
        await prs._terima_titipan(report, siap["fin"])                                  # noqa: SLF001
    assert e.value.status_code == 400 and e.value.detail == "kwitansi gagal (uji)"
    doc = await db.payment_reports.find_one({"id": rep["id"]}, {"_id": 0})
    assert doc["status"] == "menunggu" and not doc.get("claim")


async def test_G5A_R1_T2_M3_pelanggan_nonaktif_atau_tergabung_ditolak(klien, db, siap):
    for status, kata in (("inactive", "nonaktif"), ("merged", "digabung")):
        P = await _pelanggan(db, siap, status=status)
        r = await _lapor(klien, siap, P)
        assert r.status_code == 400 and kata in r.text, r.text
        r = await klien.post("/api/ar-receipts", headers=siap["h_fin"], json={
            "customer_id": P, "amount": 50_000, "method": "transfer", "entity_id": KSC, "jadikan_titipan": True,
            "account_id": siap["T"], "reference_no": f"TRF-G5R1N-{next(_n)}"})
        assert r.status_code == 400 and kata in r.text, r.text
        assert not await db.payment_reports.find_one({"customer_id": P}, {"_id": 1})
        assert not await db.ar_receipts.find_one({"customer_id": P}, {"_id": 1})


@pytest.fixture
def to_list_seperti_motor(monkeypatch):
    """`mongomock_motor` mengabaikan panjang `to_list(n)`; Motor asli memotong di n (pola PK-41/PK-42)."""
    import mongomock_motor

    async def _to_list(self, length=None, *_a, **_kw):
        cur = self._AsyncCursor__cursor
        return list(cur) if length is None else list(itertools.islice(cur, int(length)))
    monkeypatch.setattr(mongomock_motor.AsyncCursor, "to_list", _to_list)


async def test_G5A_R1_T2_M4_penyapu_tidak_memuat_laporan_titipan(db, siap, to_list_seperti_motor):
    from services import payment_report_service as prs
    jejak = _id("isi")
    await db.payment_reports.insert_many([                                                               # FIXTURE
        {"id": f"{jejak}_{i}", "number": f"LB-ISI-{i}", "entity_id": KSC, "jenis": prs.JENIS_TITIPAN, "order_id": "",
         "customer_id": "cus_isi", "amount": 1.0, "status": prs.MENUNGGU, "uji": jejak} for i in range(500)])
    so = {"id": _id("so"), "number": "SO-G5R1N-MATI", "entity_id": KSC, "customer_id": "cus_isi", "status": "cancelled",
          "grand_total": 10_000.0, "payments": [], "created_at": now_iso()}
    await db.sales_orders.insert_one(dict(so))                                                           # FIXTURE
    rid = _id("lb")
    await db.payment_reports.insert_one({"id": rid, "number": "LB-G5R1N-MATI", "entity_id": KSC, "order_id": so["id"],
                                         "order_number": so["number"], "customer_id": "cus_isi", "amount": 10_000.0,
                                         "status": prs.MENUNGGU, "status_history": [], "created_at": now_iso()})
    try:
        await prs.tutup_laporan_pesanan_mati()
        assert (await db.payment_reports.find_one({"id": rid}, {"_id": 0}))["status"] == prs.DITOLAK
        assert await db.payment_reports.count_documents({"uji": jejak, "status": prs.MENUNGGU}) == 500
    finally:
        await db.payment_reports.delete_many({"uji": jejak})


async def test_G5A_R1_T2_P2_lapor_titipan_semua_PT_400(klien, db, siap):
    P = await _pelanggan(db, siap, assigned_sales_id=siap["sls2"]["id"])   # sales dua PT, sesi Semua PT
    r = await _lapor(klien, siap, P, 10_000, h=siap["h_sls_all"])
    assert r.status_code == 400 and "Pilih satu PT" in r.text, r.text


async def test_G5A_R1_T2_P3_terima_titipan_semua_PT_409_tanpa_kwitansi(klien, db, siap):
    P = await _pelanggan(db, siap)
    r = await klien.post("/api/ar-receipts", headers=siap["h_adm_all"], json={
        "customer_id": P, "amount": 50_000, "method": "transfer", "jadikan_titipan": True,
        "reference_no": f"TRF-ALL-{next(_n)}"})
    assert r.status_code == 409, r.text
    assert not await db.ar_receipts.find_one({"customer_id": P}, {"_id": 1})
