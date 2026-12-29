"""G2-fix (tinjauan akhir G2, jalur uang) — penerima notifikasi pembayaran pesanan = SATU aturan penanggung jawab tagih.

Temuan: `final-review-uang.md` I-1 (instruksi bayar berubah tidak ke penanggung jawab tagih), M-1 (lem `b5a9dce` putusan
Lapor Bayar tanpa uji), M-4 (`_notify_pay_due_soon` tanpa `try` per pesanan). Keputusan pemilik O1-6: pemilik pesanan
nonaktif → penanggung jawab tagih = sales pelanggan sekarang; co-sales aktif ikut diberi tahu.

Fixture (disisipkan langsung): pelanggan milik Budi; pesanan CBD Rp1.000.000 milik Ani (PIC 100 %), dibuat Admin Sales;
rekening transfer A tampil di dokumen (lewat API). Ani dinonaktifkan di uji yang membutuhkannya.
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


def _id(a: str) -> str:
    return f"{a}_g2fxk_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun):
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"], "name": "BCA G2FX",
        "account_number": "131-777-1313", "holder_name": "PT Kain Suka Cita", "show_on_documents": True,
        "entity_id": KSC})
    assert r.status_code == 200, r.text
    ani, budi, adm = await akun("sales"), await akun("sales"), await akun("sales_admin")
    cus = _id("cus")
    await db.customers.insert_one({"id": cus, "name": "Toko G2FX", "entity_id": KSC, "status": "active",
                                   "assigned_sales_id": budi["id"]})
    return {"A": r.json()["id"], "cus": cus, "ani": ani, "budi": budi, "adm": adm}


async def _pesanan(db, siap, **lain) -> dict:
    so = {"id": _id("so"), "number": f"SO-G2FX-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_id": siap["cus"],
          "customer_name": "Toko G2FX", "status": "approved", "payment_term_code": "CBD", "grand_total": 1_000_000.0,
          "total_amount": 1_000_000.0, "ppn_amount": 0.0, "items": [], "payments": [], "paid_total": 0.0,
          "payment_status": "unpaid", "payment_method_code": "transfer", "receiving_account_id": siap["A"],
          "receiving_account": {"bank_name": "BCA", "account_number": "131-777-1313",
                                "holder_name": "PT Kain Suka Cita"},
          "sales_id": siap["ani"]["id"], "sales_name": siap["ani"]["name"], "created_by": siap["adm"]["id"],
          "sales_team": [{"sales_id": siap["ani"]["id"], "role": "pic", "split_pct": 100.0}],
          "created_at": now_iso(), **lain}
    await db.sales_orders.insert_one(dict(so))
    return so


async def _aktif(db, user, aktif: bool) -> None:
    await db.users.update_one({"id": user["id"]}, {"$set": {"status": "active" if aktif else "inactive"}})


async def test_G2fix_U_I1_instruksi_berubah_ke_penanggung_jawab_tagih(db, siap):
    """Ani (pemilik) nonaktif → `penerima_kabar` = [Budi]. Nominal kode CBD berubah Rp1.000.000 → Rp800.000 lewat
    `segarkan` → notifikasi `instruksi_bayar_berubah` sampai ke Budi (dulu hanya ke Admin Sales pembuat). Pembuat tetap
    diberi tahu (bukan pelaku); pemilik nonaktif tidak."""
    from services import payment_code_service as pcs
    so = await _pesanan(db, siap)
    kode = await pcs.ensure_for_order(await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0}), percent=100.0)
    assert kode and kode["amount"] == 1_000_000
    await _aktif(db, siap["ani"], False)
    try:
        await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"grand_total": 800_000.0,
                                                                     "total_amount": 800_000.0}})
        hasil = await pcs.segarkan(so["id"], alasan="uji G2-fix")
        assert hasil["diubah"] == 1
        rows = await db.notifications.find({"type": "instruksi_bayar_berubah", "ref": {"$regex": f"^{kode['id']}"}},
                                           {"_id": 0}).to_list(20)
        penerima = {n["recipient_user"] for n in rows}
        assert siap["budi"]["id"] in penerima, penerima
        assert siap["adm"]["id"] in penerima and siap["ani"]["id"] not in penerima, penerima
    finally:
        await _aktif(db, siap["ani"], True)


async def test_G2fix_U_I1b_galat_penerima_kabar_cadangan_penerima_lama(db, siap, monkeypatch):
    """Penilai penanggung jawab tagih galat → penerima cadangan = penerima sebelum perbaikan (tim, sales, pembuat):
    pemberitahuan tidak pernah hilang karena galat baca."""
    from services import payment_code_service as pcs
    from services import penanggung_tagih

    async def rusak(_o):
        raise RuntimeError("galat baca (uji)")
    so = await _pesanan(db, siap)
    kode = await pcs.ensure_for_order(await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0}), percent=100.0)
    monkeypatch.setattr(penanggung_tagih, "penerima_kabar", rusak)
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"grand_total": 900_000.0, "total_amount": 900_000.0}})
    assert (await pcs.segarkan(so["id"], alasan="uji G2-fix"))["diubah"] == 1
    rows = await db.notifications.find({"type": "instruksi_bayar_berubah", "ref": {"$regex": f"^{kode['id']}"}},
                                       {"_id": 0}).to_list(20)
    assert {siap["ani"]["id"], siap["adm"]["id"]} <= {n["recipient_user"] for n in rows}


async def test_G2fix_U_M1_putusan_lapor_bayar_ke_penanggung_jawab_tagih(db, siap):
    """Lem penggabung `b5a9dce`: putusan Lapor Bayar → pelapor + penanggung jawab tagih (Budi, karena Ani nonaktif)."""
    from services import payment_report_service as prs
    so = await _pesanan(db, siap)
    await _aktif(db, siap["ani"], False)
    try:
        o = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
        rep = {"id": _id("lpb"), "created_by": siap["adm"]["id"], "entity_id": KSC}
        await prs._beritahu_putusan(rep, o, "lapor_bayar_diterima", "uji", "uji")
        rows = await db.notifications.find({"type": "lapor_bayar_diterima", "ref": {"$regex": rep["id"]}},
                                           {"_id": 0}).to_list(20)
        penerima = {n["recipient_user"] for n in rows}
        assert {siap["budi"]["id"], siap["adm"]["id"]} <= penerima and siap["ani"]["id"] not in penerima, penerima
    finally:
        await _aktif(db, siap["ani"], True)


async def test_G2fix_U_M4_pengingat_batas_bayar_tidak_putus_karena_satu_pesanan(db, siap, monkeypatch):
    """Dua pesanan berbatas bayar dalam jendela pengingat. Penilai penanggung jawab tagih galat untuk pesanan pertama →
    pesanan pertama tetap diingatkan ke penerima cadangan (sales pesanan), dan pesanan KEDUA tetap diingatkan (dulu satu
    galat menghentikan seluruh putaran)."""
    from datetime import datetime, timedelta, timezone
    from services import dispatch_payment_gate as gate
    from services import notification_service as ns
    from services import pay_hold_service as phs
    from services import penanggung_tagih
    now = datetime.now(timezone.utc)
    due = (now + timedelta(hours=2)).isoformat()
    a = await _pesanan(db, siap, pay_hold={"due_at": due}, created_at=(now - timedelta(days=2)).isoformat())
    b = await _pesanan(db, siap, pay_hold={"due_at": due}, created_at=(now - timedelta(days=1)).isoformat())
    asli = penanggung_tagih.penerima_kabar

    async def sebagian_rusak(o):
        if o.get("id") == a["id"]:
            raise RuntimeError("galat baca (uji)")
        return await asli(o)

    async def kedaluwarsa(_o):
        return phs.NASIB_KEDALUWARSA

    async def gerbang(_o):
        return {"shortfall": 1_000_000.0}
    monkeypatch.setattr(penanggung_tagih, "penerima_kabar", sebagian_rusak)
    monkeypatch.setattr(phs, "nasib_lewat_batas", kedaluwarsa)
    monkeypatch.setattr(gate, "evaluate", gerbang)
    await ns._notify_pay_due_soon(now.isoformat(), (now + timedelta(hours=24)).isoformat())
    for so in (a, b):
        rows = await db.notifications.find({"type": ns.PAY_DUE_SOON_TYPE, "ref": {"$regex": f"^paydue:{so['id']}(#|$)"}},
                                           {"_id": 0}).to_list(50)
        assert siap["ani"]["id"] in {n["recipient_user"] for n in rows}, (so["number"], rows)
