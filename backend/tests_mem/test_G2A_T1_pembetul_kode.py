"""G2-A T1 (10-CC-02 bagian 1) — satu pembaca keadaan kode bayar + satu pembetul nominal/status.

Rencana `docs/superpowers/plans/2026-11-29-g2-a-instruksi-bayar.md` Task 1. Dulu nominal kode bayar adalah potret saat
lahir: amandemen, tutup sisa, atau jadwal yang berubah tidak ikut, instruksi bayar menyebut nominal lahir (bukan sisa), dan
status `lunas`/`batal` tidak pernah ditulis. Kini `payment_code_service.keadaan_kode` menghitung keadaan tiap kode (nominal,
sisa, status) dan `segarkan` menuliskannya bersyarat nilai lama; instruksi bayar memakai pembaca yang sama.

Persiapan: rekening penerimaan transfer A tampil di dokumen (alur API). Pelanggan, pesanan, pembayaran, dan jadwal tagihan
= FIXTURE (disisipkan langsung); kode bayar dilahirkan lewat `ensure_for_order` / `ensure_for_line` (layanan nyata).

Hitung tangan:
  U1  CBD (100 %) nilai Rp1.000.000 → kode Rp1.000.000; nilai turun ke Rp800.000 → kode Rp800.000 (100 % × 800.000)
  U2  terbayar Rp800.000 ≥ nominal → lunas; pembayaran dicabut → sisa Rp800.000 → aktif
  U4  baris SJ Rp500.000 → nominal baris turun ke Rp300.000 → kode Rp300.000; dibayar Rp300.000 → lunas
  U5  CBD Rp1.000.000 dibayar Rp400.000 → instruksi "Jumlah Rp 600.000"
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
NOTIF = "instruksi_bayar_berubah"


def _id(awal: str) -> str:
    return f"{awal}_g2a1_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun):
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"], "name": "BCA G2A T1",
        "account_number": "121-212-1212", "holder_name": "PT Kain Suka Cita", "show_on_documents": True,
        "entity_id": KSC})
    assert r.status_code == 200, r.text
    cus = _id("cus")
    await db.customers.insert_one({"id": cus, "name": "Toko G2A T1", "entity_id": KSC, "status": "active"})
    sales = await akun("sales")
    return {"A": r.json()["id"], "cus": cus, "sales": sales}


async def _pesanan(db, siap, *, status="approved", termin="CBD", total=1_000_000.0, **lain) -> dict:
    """FIXTURE: pesanan bertransfer ke rekening A."""
    so = {"id": _id("so"), "number": f"SO-G2A1-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_id": siap["cus"],
          "customer_name": "Toko G2A T1", "status": status, "payment_term_code": termin, "grand_total": total,
          "total_amount": total, "ppn_amount": 0.0, "items": [], "payments": [], "paid_total": 0.0,
          "payment_status": "unpaid", "payment_method_code": "transfer", "receiving_account_id": siap["A"],
          "receiving_account": {"bank_name": "BCA", "account_number": "121-212-1212",
                                "holder_name": "PT Kain Suka Cita"},
          "sales_id": siap["sales"]["id"], "sales_name": siap["sales"]["name"], "created_at": now_iso(), **lain}
    await db.sales_orders.insert_one(dict(so))
    return so


async def _kode_pesanan(db, so: dict) -> dict:
    from services import payment_code_service as pcs
    kode = await pcs.ensure_for_order(await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0}), percent=100.0)
    assert kode and kode["amount"] == 1_000_000, kode
    return kode


async def _kode(db, kid: str) -> dict:
    return await db.payment_codes.find_one({"id": kid}, {"_id": 0})


async def _bayar(db, so: dict, jumlah: float) -> None:
    """FIXTURE: satu baris pembayaran kas di pesanan (yang ditulis `ar_allocation_service.allocate`)."""
    p = {"id": _id("pay"), "kind": "kas", "amount": jumlah, "date": now_iso()[:10], "receipt_id": _id("arc")}
    await db.sales_orders.update_one({"id": so["id"]}, {"$push": {"payments": p}, "$inc": {"paid_total": jumlah}})


async def _notif(db, kode_id: str) -> list:
    return await db.notifications.find({"type": NOTIF, "ref": {"$regex": f"^{kode_id}"}}, {"_id": 0}).to_list(20)


async def test_G2A_T1_U1_nominal_kode_ikut_nilai_pesanan(db, siap):
    from services import payment_code_service as pcs
    so = await _pesanan(db, siap)
    kode = await _kode_pesanan(db, so)
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"grand_total": 800_000.0, "total_amount": 800_000.0}})

    hasil = await pcs.segarkan(so["id"], alasan="uji nilai turun")
    assert hasil["diubah"] == 1, hasil
    k = await _kode(db, kode["id"])
    assert (k["status"], k["amount"]) == ("aktif", 800_000), k
    [r] = k["riwayat"]
    assert (r["dari"], r["ke"], r["status_dari"], r["status_ke"]) == (1_000_000, 800_000, "aktif", "aktif"), r
    rows = await _notif(db, kode["id"])
    assert [n["recipient_user"] for n in rows] == [siap["sales"]["id"]], rows
    assert kode["code"] in rows[0]["body"] and "800.000" in rows[0]["body"], rows[0]

    # idempoten: panggilan kedua tanpa tulisan dan tanpa notifikasi baru
    assert (await pcs.segarkan(so["id"]))["diubah"] == 0
    assert len((await _kode(db, kode["id"]))["riwayat"]) == 1
    assert len(await _notif(db, kode["id"])) == 1


async def test_G2A_T1_U2_lunas_lalu_aktif_lagi(db, siap):
    from services import payment_code_service as pcs
    so = await _pesanan(db, siap)
    kode = await _kode_pesanan(db, so)
    await _bayar(db, so, 1_000_000)
    await pcs.segarkan(so["id"])
    assert (await _kode(db, kode["id"]))["status"] == "lunas"
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"payments": [], "paid_total": 0.0}})
    await pcs.segarkan(so["id"])
    k = await _kode(db, kode["id"])
    assert (k["status"], k["amount"]) == ("aktif", 1_000_000), k
    assert [x["status_ke"] for x in k["riwayat"]] == ["lunas", "aktif"]
    assert await _notif(db, kode["id"]) == [], "status berubah karena uang — bukan instruksi baru"


async def test_G2A_T1_U3_pesanan_batal_kode_aktif_batal(db, siap):
    from services import payment_code_service as pcs
    so = await _pesanan(db, siap)
    kode = await _kode_pesanan(db, so)
    so2 = await _pesanan(db, siap)
    kode2 = await _kode_pesanan(db, so2)
    await _bayar(db, so2, 1_000_000)
    await pcs.segarkan(so2["id"])
    for o in (so, so2):
        await db.sales_orders.update_one({"id": o["id"]}, {"$set": {"status": "cancelled"}})
        await pcs.segarkan(o["id"], alasan="pesanan dibatalkan")
    k = await _kode(db, kode["id"])
    assert k["status"] == "batal" and k["riwayat"][-1]["alasan"], k
    assert (await _kode(db, kode2["id"]))["status"] == "lunas", "kode yang sudah dibayar tetap lunas (riwayat)"


async def test_G2A_T1_U4_kode_baris_ikut_baris_jadwal(db, siap):
    from services import payment_code_service as pcs
    so = await _pesanan(db, siap, status="shipped", termin="NET30", total=500_000.0)
    plan = {"id": _id("pyp"), "number": "", "entity_id": KSC, "doc_type": "sales_order", "doc_id": so["id"],
            "doc_number": so["number"], "customer_id": siap["cus"], "origin": "term", "mode": "term",
            "status": "active", "rev": 0, "total_amount": 500_000.0, "billed_total": 500_000.0,
            "lines": [{"line_id": _id("ppl"), "seq": 1, "kind": "shipment", "label": "Surat jalan SJ-1",
                       "amount": 500_000.0, "paid_amount": 0.0, "status": "open", "due_date": "2026-12-30",
                       "billed_at": "2026-11-01", "source_type": "shipment", "source_id": "SJ-1"}],
            "created_at": now_iso()}
    await db.payment_plans.insert_one(dict(plan))
    kode = await pcs.ensure_for_line(plan, plan["lines"][0])
    assert kode["amount"] == 500_000

    await db.payment_plans.update_one({"id": plan["id"]}, {"$set": {"lines.0.amount": 300_000.0,
                                                                    "total_amount": 300_000.0}})
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"grand_total": 300_000.0}})
    await pcs.segarkan(so["id"])
    assert ((await _kode(db, kode["id"]))["amount"], (await _kode(db, kode["id"]))["status"]) == (300_000, "aktif")

    await _bayar(db, so, 300_000)
    await pcs.segarkan(so["id"])
    assert (await _kode(db, kode["id"]))["status"] == "lunas"

    await db.payment_plans.update_one({"id": plan["id"]}, {"$set": {"lines.0.amount": 0.0}})
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"payments": [], "paid_total": 0.0}})
    await pcs.segarkan(so["id"])
    assert (await _kode(db, kode["id"]))["status"] == "batal", "baris tagihan bernilai 0 = tidak berlaku"

    await db.payment_plans.update_one({"id": plan["id"]}, {"$set": {"lines.0.amount": 300_000.0, "status": "void"}})
    await pcs.segarkan(so["id"])
    assert (await _kode(db, kode["id"]))["status"] == "batal", "jadwal diganti (void) = kode baris batal"


async def test_G2A_T1_U5_instruksi_menyebut_sisa(db, siap):
    from services import payment_code_service as pcs
    so = await _pesanan(db, siap)
    kode = await _kode_pesanan(db, so)
    await _bayar(db, so, 400_000)
    ins = await pcs.instruction(so["id"])
    [it] = ins["items"]
    assert (it["pay_code"], it["amount"]) == (kode["code"], 600_000), it
    assert "Jumlah        : Rp 600.000" in ins["text"], ins["text"]

    await _bayar(db, so, 600_000)
    ins = await pcs.instruction(so["id"])
    assert ins["items"] == [] and ins["note"] == pcs.CATATAN["lunas"], ins


async def test_G2A_T1_U6_kode_lunas_dibuka_lagi_bila_nilai_naik(db, siap):
    """Perbaikan putaran 1 (I-1): CBD Rp1.000.000 lunas, nilai naik ke Rp1.200.000 (100 % × 1.200.000) → kode dibuka
    lagi `aktif` bernominal Rp1.200.000; instruksi menyebut sisa Rp200.000 (1.200.000 − 1.000.000); sales diberi tahu
    (instruksi transfer berlaku lagi)."""
    from services import payment_code_service as pcs
    so = await _pesanan(db, siap)
    kode = await _kode_pesanan(db, so)
    await _bayar(db, so, 1_000_000)
    await pcs.segarkan(so["id"])
    assert (await _kode(db, kode["id"]))["status"] == "lunas"
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"grand_total": 1_200_000.0,
                                                                 "total_amount": 1_200_000.0}})
    await pcs.segarkan(so["id"], alasan="uji nilai naik")
    k = await _kode(db, kode["id"])
    assert (k["status"], k["amount"]) == ("aktif", 1_200_000), k
    [it] = (await pcs.instruction(so["id"]))["items"]
    assert (it["pay_code"], it["amount"]) == (kode["code"], 200_000), it
    rows = await _notif(db, kode["id"])
    assert len(rows) == 1 and "1.200.000" in rows[0]["body"], rows

    # nilai turun di bawah yang sudah dibayar → kode tetap lunas dengan nominal riwayatnya
    so2 = await _pesanan(db, siap)
    kode2 = await _kode_pesanan(db, so2)
    await _bayar(db, so2, 1_000_000)
    await pcs.segarkan(so2["id"])
    await db.sales_orders.update_one({"id": so2["id"]}, {"$set": {"grand_total": 800_000.0}})
    await pcs.segarkan(so2["id"])
    k2 = await _kode(db, kode2["id"])
    assert (k2["status"], k2["amount"]) == ("lunas", 1_000_000), k2


async def test_G2A_T1_U7_tanpa_instruksi_transfer_tanpa_pemberitahuan(db, siap):
    """Perbaikan putaran 1 (M-1): nominal kode berubah pada pesanan tanpa instruksi transfer (cara bayar kosong) →
    kode dibetulkan, sales TIDAK diberi tahu "kirim ulang instruksi" (tidak ada instruksi yang pernah dikirim)."""
    from services import payment_code_service as pcs
    so = await _pesanan(db, siap, payment_method_code="", receiving_account_id="", receiving_account={})
    kode = await _kode_pesanan(db, so)
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"grand_total": 700_000.0}})
    await pcs.segarkan(so["id"])
    assert (await _kode(db, kode["id"]))["amount"] == 700_000
    assert await _notif(db, kode["id"]) == []
