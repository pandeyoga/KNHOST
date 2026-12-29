"""G2-A T2 (10-CC-02 bagian 2) — pembetul kode bayar dipanggil di setiap perubahan nilai, jadwal, status, dan uang.

Rencana `docs/superpowers/plans/2026-11-29-g2-a-instruksi-bayar.md` Task 2. Pembetul `payment_code_service.segarkan` (T1)
dipanggil oleh: `billing_schedule_service.sync_order` (konfirmasi, surat jalan, nota debit, pesanan berubah: amandemen,
override, tutup sisa, batal, batal item Pesanan Khusus), `ar_allocation_service` (uang masuk/keluar pesanan), rencana
pembayaran manual, dan kedaluwarsa. Sesudah amandemen/override tahan bayar ikut disegarkan
(`pay_hold_service.segarkan_sesudah_ubah`).

Persiapan (alur API): rekening penerimaan transfer A (tampil di dokumen), pesanan lewat `POST /api/sales-orders` +
"Periksa & lepas" (CBD → `approved` + `pay_hold` + kode bayar), kwitansi/batal kwitansi, batal, amandemen, override.
Pelanggan, produk, gudang, roll = FIXTURE. Tutup sisa memakai pembangun pesanan terkirim sebagian uji BTP-4 (alur nyata
`dispatch_task`); kode bayar pesanan itu dilahirkan `ensure_for_order` (FIXTURE, pesanannya disisipkan langsung).

Hitung tangan (PT `ent_ksc`, pesanan tanpa PPN): 100 m × Rp10.000 = Rp1.000.000 → kode CBD 100 % Rp1.000.000.
  U6 amandemen harga 10.000 → 9.000: Rp900.000 → kode Rp900.000, `pay_hold.required` 900.000
  U7 override jumlah 100 → 80 m: Rp800.000 → kode Rp800.000
  U5 tutup sisa BTP-4: CBD dibayar 11.100.000, kirim 40 m → nilai baru 4.440.000, kelebihan 6.660.000 ke titipan →
     terbayar 4.440.000 → kode Rp4.440.000 lunas
"""
from __future__ import annotations

import itertools
import uuid

import pytest

from core_utils import now_iso
from pembantu import koreksi_pesanan
from pembantu_ubah import nilai_langsung

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
TANPA_PPN = {"tax_override": "non_ppn", "tax_override_reason": "uji G2A T2 tanpa PPN"}
_n = itertools.count(1)


def _id(awal: str) -> str:
    return f"{awal}_g2a2_{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun, sesi):
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"], "name": "BCA G2A T2",
        "account_number": "222-333-4444", "holder_name": "PT Kain Suka Cita", "show_on_documents": True,
        "entity_id": KSC})
    assert r.status_code == 200, r.text
    cus, adr, prd, wid = _id("cus"), _id("adr"), _id("prd"), _id("wh")
    await db.customers.insert_one({"id": cus, "name": "Toko G2A T2", "entity_id": KSC, "status": "active",
                                   "addresses": [{"id": adr, "label": "Utama", "city": "Bandung",
                                                  "address": "Jl. Uji 2", "recipient_name": "Bu Uji",
                                                  "phone": "081200000002"}]})
    await db.products.insert_one({"id": prd, "sku": "G2A2-KAIN", "name": "Kain G2A T2", "price": 10000,
                                  "base_unit": "meter", "status": "active", "lifecycle": "produksi", "category": "uji",
                                  "harga_pokok": 6000, "is_active": True})
    await db.warehouses.insert_one({"id": wid, "name": "Gudang G2A T2", "entity_id": KSC, "city": "Bandung",
                                    "is_active": True, "created_at": now_iso()})
    sales, finance = await akun("sales"), await akun("finance")
    return {"h": kepala_admin, "A": r.json()["id"], "cus": cus, "adr": adr, "prd": prd, "pid": prd, "wid": wid,
            "sales": sales, "hs": await sesi(sales), "fin": finance, "hf": await sesi(finance)}


async def _so(db, oid: str) -> dict:
    return await db.sales_orders.find_one({"id": oid}, {"_id": 0})


async def _pesan(klien, db, siap, *, transfer: bool = True) -> dict:
    """Alur: pesanan CBD 100 m × Rp10.000 → "Periksa & lepas" → `approved` + `pay_hold` + kode bayar."""
    await db.inventory_rolls.insert_one({
        "id": _id("roll"), "roll_no": f"R-G2A2-{next(_n)}", "product_id": siap["prd"], "owner_entity_id": KSC,
        "warehouse_id": siap["wid"], "status": "available", "active_movement": None, "length_remaining": 100.0,
        "lot": "L-G2A2", "created_at": now_iso()})
    body = {"customer_id": siap["cus"], "shipping_address_id": siap["adr"], "entity_id": KSC,
            "payment_term_code": "CBD", "items": [{"product_id": siap["prd"], "quantity": 100, "unit": "meter"}],
            **TANPA_PPN}
    if transfer:
        body.update({"payment_method_code": "transfer", "receiving_account_id": siap["A"]})
    r = await klien.post("/api/sales-orders", headers=siap["h"], json=body)
    assert r.status_code == 200, r.text
    so = r.json()
    assert so["grand_total"] == 1_000_000, so["grand_total"]
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"sales_id": siap["sales"]["id"]}})   # FIXTURE
    r = await klien.post(f"/api/sales-orders/{so['id']}/review-release", headers=siap["h"], json={"note": "uji"})
    assert r.status_code == 200, r.text
    cur = await _so(db, so["id"])
    assert cur["status"] == "approved" and cur["pay_hold"], cur.get("status")
    return cur


async def _kode(db, oid: str) -> dict:
    rows = await db.payment_codes.find({"order_id": oid}, {"_id": 0}).to_list(10)
    assert len(rows) == 1, rows
    return rows[0]


async def _kwitansi(klien, siap, so: dict, jumlah: float) -> dict:
    r = await klien.post("/api/ar-receipts", headers=siap["h"], json={
        "customer_id": so["customer_id"], "amount": jumlah, "method": "transfer", "entity_id": KSC,
        "account_id": siap["A"], "reference_no": f"TRF-G2A2-{next(_n)}",
        "allocations": [{"order_id": so["id"], "amount": jumlah}]})
    assert r.status_code == 200, r.text
    return r.json()


async def test_G2A_T2_U1_U2_kwitansi_melunasi_lalu_batal_kwitansi(klien, db, siap):
    so = await _pesan(klien, db, siap)
    assert (await _kode(db, so["id"]))["status"] == "aktif"
    kw = await _kwitansi(klien, siap, so, 1_000_000)
    k = await _kode(db, so["id"])
    assert (k["status"], k["amount"]) == ("lunas", 1_000_000), k
    r = await klien.post(f"/api/ar-receipts/{kw['id']}/void", headers=siap["h"], params={"reason": "uji batal kwitansi"})
    assert r.status_code == 200, r.text
    assert (await _kode(db, so["id"]))["status"] == "aktif", "uang dicabut → instruksi berlaku lagi"


async def test_G2A_T2_U3_batal_langsung_kode_batal(klien, db, siap):
    so = await _pesan(klien, db, siap)
    r = await klien.post(f"/api/sales-orders/{so['id']}/cancel", headers=siap["h"], json={"reason": "Pelanggan batal"})
    assert r.status_code == 200, r.text
    assert (await _so(db, so["id"]))["status"] == "cancelled"
    k = await _kode(db, so["id"])
    assert k["status"] == "batal" and k["riwayat"][-1]["status_ke"] == "batal", k


async def test_G2A_T2_U4_kedaluwarsa_kode_batal(klien, db, siap):
    from services import inventory_service as inv
    so = await _pesan(klien, db, siap)

    async def _ya(_o):
        return True
    assert await inv._kedaluwarsakan(so, precondition={"status": "approved"}, masih_kedaluwarsa=_ya,
                                     alasan="uji kedaluwarsa", aksi_audit="uji_g2a", catatan_audit="uji",
                                     catatan_batal="uji")
    assert (await _so(db, so["id"]))["status"] == "expired"
    assert (await _kode(db, so["id"]))["status"] == "batal"


async def test_G2A_T2_U5_tutup_sisa_nominal_ikut_nilai_baru(klien, db, siap, monkeypatch):
    from services import payment_code_service as pcs
    from test_BTP4_tutup_sisa import _kirim_sebagian, _tutup
    k = await _kirim_sebagian(klien, db, siap, monkeypatch, termin="CBD", bayar_awal=11_100_000)
    kode = await pcs.ensure_for_order(await _so(db, k["so"]["id"]), percent=100.0)   # FIXTURE: kode pesanan CBD
    assert kode["amount"] == 11_100_000
    r = await _tutup(klien, siap["hs"], k["so"], "Pelanggan membatalkan sisa 60 m")
    assert r.status_code == 202, r.text
    r = await klien.post(f"/api/sales-orders/{k['so']['id']}/cancel-request/decision", headers=siap["hf"],
                         json={"decision": "approve", "note": "Kelebihan jadi titipan"})
    assert r.status_code == 200, r.text
    o = await _so(db, k["so"]["id"])
    assert o["status"] == "shipped" and o["grand_total"] == 4_440_000
    c = await db.payment_codes.find_one({"id": kode["id"]}, {"_id": 0})
    assert (c["amount"], c["status"]) == (4_440_000, "lunas"), c


async def test_G2A_T2_U6_amandemen_nominal_kode_dan_tahan_ikut(klien, db, siap):
    so = await _pesan(klien, db, siap, transfer=False)   # tanpa instruksi transfer: tidak terkunci M4 (T3)
    r = await koreksi_pesanan(klien, headers=siap["h"], json={
        "doc_type": "sales_order", "doc_id": so["id"], "reason_code": "price_correction",
        "changes": [{"product_id": siap["prd"], "field": "price", "to": 9000}],
        "note": "Harga yang disepakati Rp9.000/m"})
    assert r.status_code == 200, r.text
    amd = r.json()
    if amd["status"] == "pending_approval":
        r = await klien.post(f"/api/amendments/{amd['id']}/decision", headers=siap["h"],
                             json={"action": "approve", "note": "ok"})
        assert r.status_code == 200, r.text
    cur = await _so(db, so["id"])
    assert cur["grand_total"] == 900_000, cur["grand_total"]
    k = await _kode(db, so["id"])
    assert (k["status"], k["amount"]) == ("aktif", 900_000), k
    assert cur["pay_hold"]["required"] == 900_000, cur["pay_hold"]
    # Perbaikan putaran 1 (M-1): pesanan tanpa instruksi transfer tidak memicu "kirim ulang instruksi bayar"
    assert await db.notifications.count_documents({"type": "instruksi_bayar_berubah",
                                                   "ref": {"$regex": f"^{k['id']}"}}) == 0


async def test_G2A_T2_U6b_boleh_amandemen_instruksi_transfer_ikut_dan_sales_diberi_tahu(klien, db, siap):
    """Rencana U6 (tinjauan M-2): pengaturan `boleh` untuk PT itu, pesanan CBD bertransfer tertahan → amandemen harga
    10.000 → 9.000 berlaku; kode Rp900.000, `pay_hold.required` 900.000, sales diberi tahu sekali."""
    from services import config_resolver as resolver
    kunci = "sales.ubah_pesanan_sesudah_instruksi_bayar"
    so = await _pesan(klien, db, siap)
    await resolver.set_value(kunci, "boleh", scope_type="entity", scope_id=KSC, actor="uji", reason="uji G2A T2 U6b")
    try:
        r = await koreksi_pesanan(klien, headers=siap["h"], json={
            "doc_type": "sales_order", "doc_id": so["id"], "reason_code": "price_correction",
            "changes": [{"product_id": siap["prd"], "field": "price", "to": 9000}],
            "note": "Harga yang disepakati Rp9.000/m"})
        assert r.status_code == 200, r.text
        amd = r.json()
        if amd["status"] == "pending_approval":
            r = await klien.post(f"/api/amendments/{amd['id']}/decision", headers=siap["h"],
                                 json={"action": "approve", "note": "ok"})
            assert r.status_code == 200, r.text
    finally:
        await resolver.set_value(kunci, "tolak", scope_type="entity", scope_id=KSC, actor="uji", reason="uji G2A T2")
    cur = await _so(db, so["id"])
    k = await _kode(db, so["id"])
    assert (cur["grand_total"], k["status"], k["amount"]) == (900_000, "aktif", 900_000), k
    assert cur["pay_hold"]["required"] == 900_000, cur["pay_hold"]
    n = await db.notifications.find({"type": "instruksi_bayar_berubah", "recipient_user": siap["sales"]["id"],
                                     "ref": {"$regex": f"^{k['id']}"}}, {"_id": 0}).to_list(5)
    assert len(n) == 1 and "900.000" in n[0]["body"], n


async def test_G2A_T2_U7_override_jumlah_nominal_kode_ikut(klien, db, siap):
    so = await _pesan(klien, db, siap, transfer=False)
    async with nilai_langsung():   # G6-B — jadwal & kode bayarnya yang diuji, bukan persetujuan perubahannya
        r = await klien.post(f"/api/sales-orders/{so['id']}/changes", headers=siap["h"], json={
            "note": "Pelanggan hanya ambil 80 m", "header": {},
            "lines": [{"product_id": siap["prd"], "quantity": 80}], "add_items": []})
    assert r.status_code == 200, r.text
    cur = await _so(db, so["id"])
    assert cur["grand_total"] == 800_000, cur["grand_total"]
    assert (await _kode(db, so["id"]))["amount"] == 800_000
    assert cur["pay_hold"]["required"] == 800_000


async def test_G2A_T2_U8_rencana_manual_kode_baris_lama_batal(db, siap):
    from services import payment_code_service as pcs
    from services import payment_plan_service as pps
    so = {"id": _id("so"), "number": f"SO-G2A2-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_id": siap["cus"],
          "customer_name": "Toko G2A T2", "status": "shipped", "payment_term_code": "NET30", "grand_total": 500_000.0,
          "total_amount": 500_000.0, "items": [], "payments": [], "paid_total": 0.0, "created_at": now_iso()}
    await db.sales_orders.insert_one(dict(so))
    plan = {"id": _id("pyp"), "number": "", "entity_id": KSC, "doc_type": "sales_order", "doc_id": so["id"],
            "doc_number": so["number"], "customer_id": siap["cus"], "origin": "term", "mode": "term",
            "status": "active", "rev": 0, "total_amount": 500_000.0, "billed_total": 500_000.0,
            "lines": [{"line_id": _id("ppl"), "seq": 1, "kind": "shipment", "label": "Surat jalan SJ-9",
                       "amount": 500_000.0, "paid_amount": 0.0, "status": "open", "due_date": "2026-12-30",
                       "billed_at": "2026-11-01", "source_type": "shipment", "source_id": "SJ-9"}],
            "created_at": now_iso()}
    await db.payment_plans.insert_one(dict(plan))   # FIXTURE: jadwal mesin bergaris SJ
    kode = await pcs.ensure_for_line(plan, plan["lines"][0])
    await pps.create_plan("sales_order", so["id"], {"mode": "net", "net_days": 30}, {"id": "", "name": "Finance Uji"})
    c = await db.payment_codes.find_one({"id": kode["id"]}, {"_id": 0})
    assert c["status"] == "batal" and c["riwayat"][-1]["alasan"], c


async def test_G2A_T2_U9_batal_item_pesanan_khusus_nominal_ikut(db, siap):
    from services import payment_code_service as pcs
    from services import so_line_cancel_service as slc
    od1, od2 = _id("odi"), _id("odi")
    items = [{"product_id": _id("prd"), "product_name": "Kain OD 1", "quantity": 10, "base_quantity": 10,
              "unit": "meter", "base_unit": "meter", "price": 50_000, "special_order_item_id": od1},
             {"product_id": _id("prd"), "product_name": "Kain OD 2", "quantity": 10, "base_quantity": 10,
              "unit": "meter", "base_unit": "meter", "price": 50_000, "special_order_item_id": od2}]
    from services import config_service
    pr = await config_service.compute_order_pricing(items, entity_id=KSC, tax_override="non_ppn")
    so = {"id": _id("so"), "number": f"SO-G2A2-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_id": siap["cus"],
          "customer_name": "Toko G2A T2", "status": "approved", "payment_term_code": "DP50", "payments": [],
          "paid_total": 0.0, "source_special_order_id": _id("od"), "tax_override": "non_ppn",
          "created_at": now_iso(), **pr}
    await db.sales_orders.insert_one(dict(so))   # FIXTURE: SO dari Pesanan Khusus (di luar gerbang tahan, R6)
    kode = await pcs.ensure_for_order(await _so(db, so["id"]))
    assert kode["amount"] == round(so["grand_total"] * 0.5, 2), (kode, so["grand_total"])
    await slc.cancel_line(await _so(db, so["id"]), od2, "Item pesanan khusus dibatalkan", {"id": "", "name": "Uji"})
    cur = await _so(db, so["id"])
    assert cur["grand_total"] < so["grand_total"]
    c = await db.payment_codes.find_one({"id": kode["id"]}, {"_id": 0})
    assert c["amount"] == round(cur["grand_total"] * 0.5, 2), (c, cur["grand_total"])
