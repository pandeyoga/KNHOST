"""G4-C T9 (VB-2, rancangan vendor biaya §5.8; penyesuaian lead 3) — antrean TERPISAH tagihan biaya: Pusat Persetujuan
(`approval_backlog_service.QUEUES` `expense_bill`), Meja Keuangan (`tagihan_biaya`), dan antrean tagihan pemasok yang tidak
lagi menghitung tagihan biaya.

Fixture: satu tagihan biaya di atas batas bawaan (Rp 1.000.001, tanpa PPN) → menunggu orang kedua; satu tagihan pemasok
produk `pending_approval` disisipkan langsung (`vb_t9_usaha`).
"""
import pytest

from approval_kinds import APPROVAL_KINDS
from core_utils import now_iso
from services import config_resolver as resolver

KSC = "ent_ksc"
BARIS = [{"description": "Sewa ruang rapat", "expense_account_code": "6-4100", "amount": 1000001}]


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, akun, sesi, peran_tanpa_acuan, db):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-C T9")
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa Gedung T9"})).json()["id"]
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json={
        "vendor_id": vid, "supplier_invoice_no": "INV-T9", "bill_date": now_iso()[:10], "lines": BARIS})
    assert r.status_code == 200, r.text
    bid = r.json()["id"]
    r = await klien.post(f"/api/expense-bills/{bid}/submit", headers=kepala_admin)
    assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.text
    await db.vendor_bills.insert_one({"id": "vb_t9_usaha", "bill_number": "VB-T9-U", "entity_id": KSC,
                                      "status": "pending_approval", "supplier_id": "sup_t9",
                                      "supplier_name": "Pemasok Kain T9", "grand_total": 250000, "po_id": "po_t9",
                                      "bill_date": now_iso()[:10], "created_at": now_iso()})

    async def h(izin, label):
        return await sesi(await akun(await peran_tanpa_acuan(izin, label=label)))
    return {"vid": vid, "bid": bid, "h": h}


async def _papan(klien, h, key):
    r = await klien.get(f"/api/approvals/queue-board/{key}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


async def test_G4C_T9_U1_antrean_pusat_persetujuan_terpisah(klien, kepala_admin, siap):
    r = await klien.get("/api/approvals/backlog", headers=kepala_admin)
    assert r.status_code == 200, r.text
    hitung = {x["key"]: x["count"] for x in r.json()["all_items"]}
    assert hitung["vendor_bill"] == 1 and hitung["expense_bill"] == 1
    vb = await _papan(klien, kepala_admin, "vendor_bill")
    assert [x["id"] for x in vb["rows"]] == ["vb_t9_usaha"]
    eb = await _papan(klien, kepala_admin, "expense_bill")
    assert eb["label"] == "Tagihan biaya menunggu ACC" and eb["view"] == "vendor-bills"
    assert [x["id"] for x in eb["rows"]] == [siap["bid"]]
    baris = eb["rows"][0]
    assert baris["amount"] == 1000001 and baris["title"] == "Sewa Gedung T9"
    assert baris["action"]["path"] == f"/expense-bills/{siap['bid']}/approve"
    # tanpa `expense_bill.approve` → tanpa tombol (izin dibaca dari matriks peran pemanggil)
    h = await siap["h"]({"approval": ["view"], "vendor_bill": ["approve"]}, "Penyetuju Tagihan Pemasok T9")
    assert (await _papan(klien, h, "expense_bill"))["rows"][0]["action"] is None
    assert (await _papan(klien, h, "vendor_bill"))["rows"][0]["action"]["path"] == "/vendor-bills/vb_t9_usaha/approve"


def test_G4C_T9_U2_jenis_persetujuan_antrean_sendiri():
    assert APPROVAL_KINDS["vendor_bill.biaya"]["queue_key"] == "expense_bill"
    assert APPROVAL_KINDS["vendor_bill"]["queue_key"] == "vendor_bill"
    assert APPROVAL_KINDS["vendor_bill.kampanye"]["queue_key"] == "vendor_bill"


async def test_G4C_T9_U3_meja_keuangan(klien, siap):
    h = await siap["h"]({"expense_bill": ["approve", "view"]}, "Penyetuju Tagihan Biaya T9")
    r = await klien.get("/api/finance/desk", headers=h)
    assert r.status_code == 200, r.text
    q = {x["id"]: x for x in r.json()["queues"]}
    assert set(q) == {"tagihan_biaya"}, sorted(q)
    baris = q["tagihan_biaya"]["rows"]
    assert [(x["ref_type"], x["ref_id"], x["value"]) for x in baris] == [("vendor_bill", siap["bid"], 1000001)]
    assert q["tagihan_biaya"]["izin"] == [[["expense_bill", "approve"], ["expense_bill", "view"]]]
    h2 = await siap["h"]({"vendor_bill": ["view"]}, "Lihat Tagihan Pemasok T9")
    r = await klien.get("/api/finance/desk", headers=h2)
    assert r.status_code == 200 and "tagihan_biaya" not in {x["id"] for x in r.json()["queues"]}, r.text
    # (izin setujui tanpa izin lihat tidak bisa dibentuk lewat layar peran: aksi apa pun membawa `view` modulnya)


def test_G4C_T9_U4_kelompok_nominal_antrean_baru():
    import nominal_registry as nr
    assert nr.ANTREAN[("finance", "tagihan_biaya")] == ("hutang",)
    assert nr.PAPAN_SETUJU["expense_bill"] == ("hutang",)
