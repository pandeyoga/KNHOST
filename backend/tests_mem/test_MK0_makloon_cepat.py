"""G1-D MK-0 — makloon cepat (docs/superpowers/plans/2026-11-29-g1-d-makloon-cepat.md).

Sumber: docs/audit/permintaan-pemilik-2026-11-29/15_wip_makloon_rantai.md — N9-01 (§2.3), N10-01 & N10-02 (§3.2),
N12-02 (§5.2). PT uji `ent_ksc`, admin seed. Bawaan semua PT `makloon.jasa_jadi_hutang = saat_faktur` (K-82): jasa
yang diterima → Dr WIP 1-1350 / Cr GR/IR 2-1150; hutang 2-1100 baru lahir saat faktur mitra dicocokkan.

Fixture dokumen = disisipkan langsung (dicatat sebagai fixture); aksi (catat jasa, batal, cocokkan faktur, ulang posting,
buat/kirim/terima SPK, rencana dari rute) dijalankan lewat API (alur).
"""
import importlib.util
import uuid
from pathlib import Path

import pytest

from core_utils import now_iso

KSC = "ent_ksc"
ROOT = Path(__file__).resolve().parents[2]
SKRIP_LAPOR = ROOT / "scripts" / "cek_data_2026_11_29_mk0_tagihan_makloon_batal.py"


def uid(awalan: str) -> str:
    return f"{awalan}_mk0_{uuid.uuid4().hex[:8]}"


def baris(je):
    """{akun: (debit, kredit)} — satu jurnal."""
    out = {}
    for ln in je["lines"]:
        d, c = out.get(ln["account_code"], (0.0, 0.0))
        out[ln["account_code"]] = (round(d + float(ln.get("debit") or 0), 2), round(c + float(ln.get("credit") or 0), 2))
    return out


async def jurnal_aktif(db, source_type: str, source_id: str):
    return await db.journal_entries.find(
        {"source_type": source_type, "source_id": source_id, "status": {"$ne": "void"}}, {"_id": 0}).to_list(10)


# ═══ Task 1 — N9-01 pagar batal tagihan jasa makloon ════════════════════════════════════════════════════════════════

async def _spk_jasa_murni(db, t: str) -> str:
    """Fixture: SPK satu langkah "jasa murni" (Screen) yang belum dicatat jasanya; mitra & produk secukupnya."""
    pid, wid, mko = uid("prd"), uid("wh"), uid("mko")
    await db.products.insert_one({"id": pid, "name": "Kain PFP MK0", "sku": f"MK0-{t}", "base_unit": "meter",
                                  "stage": "pfp", "is_active": True})
    await db.warehouses.insert_one({"id": wid, "name": "Gudang MK0", "entity_id": KSC, "is_active": True})
    await db.makloon_orders.insert_one({
        "id": mko, "mko_number": f"KSC/MKO-N9{t}", "entity_id": KSC, "status": "in_process",
        "from_warehouse_id": wid, "timeline": [], "steps": [{
            "seq": 1, "status": "pending", "material_flow": "service_only", "input_product_id": pid,
            "input_name": "Kain", "input_qty": 10, "input_unit": "meter", "output_product_id": pid,
            "process_type": "screen", "stage_label": "Screen", "makloon_id": "mitra_mk0", "makloon_name": "Mitra Screen MK0",
            "issue_ref": f"{mko}:1", "expected_output_qty": 10}]})
    return mko


async def _grir_spk(klien, h, t: str, mko: str, status: str = "terbuka"):
    r = await klien.get("/api/finance/gr-ir", headers=h, params={"status": status, "q": f"N9{t}"})
    assert r.status_code == 200, r.text
    return r.json(), [x for x in r.json()["items"] if x["doc_id"] == mko]


async def test_MK0_T1_U1_batal_tagihan_menunggu_faktur_ditolak(klien, kepala_admin, db):
    """Catat jasa Rp 300.000 → tagihan "menunggu faktur" + jurnal Dr 1-1350 300.000 / Cr 2-1150 300.000.
    Batal dari Hutang › Tagihan → 409 yang menunjuk Order Makloon (cocokkan faktur / klaim potong bon);
    tagihan tetap menunggu faktur, jurnal tetap satu dan tidak dibalik."""
    t = uuid.uuid4().hex[:6]
    mko = await _spk_jasa_murni(db, t)
    r = await klien.post(f"/api/makloon-orders/{mko}/record-service", headers=kepala_admin,
                         json={"step_seq": 1, "tariff": 300_000})
    assert r.status_code == 200, r.text
    bill_id = r.json()["steps"][0]["service_bill_id"]
    vb = await db.vendor_bills.find_one({"id": bill_id}, {"_id": 0})
    assert vb["status"] == "awaiting_invoice" and vb["bill_type"] == "makloon_service"
    jes = await jurnal_aktif(db, "subcon_service", bill_id)
    assert len(jes) == 1 and baris(jes[0]) == {"1-1350": (300_000.0, 0.0), "2-1150": (0.0, 300_000.0)}

    r = await klien.post(f"/api/vendor-bills/{bill_id}/cancel", headers=kepala_admin, json={"notes": "salah catat"})
    assert r.status_code == 409, r.text
    pesan = r.json()["detail"]
    assert "Order Makloon" in pesan and "klaim potong bon" in pesan and "Cocokkan faktur" in pesan
    assert f"KSC/MKO-N9{t}" in pesan and "langkah 1" in pesan
    vb = await db.vendor_bills.find_one({"id": bill_id}, {"_id": 0})
    assert vb["status"] == "awaiting_invoice" and not vb.get("cancelled_at") and not vb.get("saga_lock")
    assert len(await jurnal_aktif(db, "subcon_service", bill_id)) == 1
    assert await db.journal_entries.count_documents({"ref.reverses_entry_id": jes[0]["id"]}) == 0


async def test_MK0_T1_U2_grir_spk_tetap_sejalan_ulang_posting_dan_faktur(klien, kepala_admin, db):
    """Sesudah batal ditolak: baris GR/IR SPK sisa 300.000 dengan petunjuk "Cocokkan faktur", Σ sisa + tak terhubung =
    saldo buku besar 2-1150. Ulang posting langkah → tetap satu jurnal jasa. Faktur 300.000 + PPN 33.000 dicocokkan →
    Dr 2-1150 300.000 + Dr 1-1500 33.000 / Cr 2-1100 333.000; sisa GR/IR SPK 0. Batal tagihan yang kini terposting → 409;
    cocokkan ulang → 409 (satu jurnal faktur)."""
    t = uuid.uuid4().hex[:6]
    mko = await _spk_jasa_murni(db, t)
    r = await klien.post(f"/api/makloon-orders/{mko}/record-service", headers=kepala_admin,
                         json={"step_seq": 1, "tariff": 300_000})
    assert r.status_code == 200, r.text
    bill_id = r.json()["steps"][0]["service_bill_id"]
    r = await klien.post(f"/api/vendor-bills/{bill_id}/cancel", headers=kepala_admin, json={"notes": "batal"})
    assert r.status_code == 409, r.text

    j, rows = await _grir_spk(klien, kepala_admin, t, mko)
    assert len(rows) == 1 and rows[0]["received_value"] == 300_000.0 and rows[0]["balance"] == 300_000.0
    assert rows[0]["awaiting_bills"] == [(await db.vendor_bills.find_one({"id": bill_id}))["bill_number"]]
    j, _ = await _grir_spk(klien, kepala_admin, t, mko, "semua")
    r = await klien.get("/api/finance/gr-ir", headers=kepala_admin, params={"status": "semua"})
    semua = r.json()
    assert round(semua["total_balance"] + semua["unlinked_balance"], 2) == semua["ledger_balance"]

    # Ulang posting: panel menolak langkah yang sudah terposting (404); pintu tahan-gagal dipanggil langsung dua kali
    # tetap satu jurnal jasa.
    r = await klien.post(f"/api/finance/posting-failures/makloon_step/{mko}:1/retry", headers=kepala_admin)
    assert r.status_code == 404, r.text
    from services import posting_registry as preg
    for _ in range(2):
        jr = await preg.durable_makloon_step(await db.makloon_orders.find_one({"id": mko}, {"_id": 0}), 1)
        assert jr.get("gl_status") == "posted", jr
    assert len(await jurnal_aktif(db, "subcon_service", bill_id)) == 1

    url = f"/api/makloon-orders/{mko}/steps/1/service-invoice"
    r = await klien.post(url, headers=kepala_admin, json={"supplier_invoice_no": f"INV-N9{t}", "net_amount": 300_000,
                                                          "ppn_amount": 33_000})
    assert r.status_code == 200, r.text
    jes = await jurnal_aktif(db, "subcon_service_invoice", bill_id)
    assert len(jes) == 1 and baris(jes[0]) == {"2-1150": (300_000.0, 0.0), "1-1500": (33_000.0, 0.0),
                                               "2-1100": (0.0, 333_000.0)}
    _, rows = await _grir_spk(klien, kepala_admin, t, mko)
    assert rows == []
    _, rows = await _grir_spk(klien, kepala_admin, t, mko, "semua")
    assert rows[0]["billed_value"] == 300_000.0 and rows[0]["balance"] == 0.0

    r = await klien.post(f"/api/vendor-bills/{bill_id}/cancel", headers=kepala_admin, json={"notes": "batal lagi"})
    assert r.status_code == 409, r.text
    assert (await db.vendor_bills.find_one({"id": bill_id}))["status"] == "posted"
    r = await klien.post(url, headers=kepala_admin, json={"supplier_invoice_no": f"INV-N9{t}", "net_amount": 300_000})
    assert r.status_code == 409, r.text
    assert len(await jurnal_aktif(db, "subcon_service_invoice", bill_id)) == 1
    r = await klien.get("/api/finance/gr-ir", headers=kepala_admin, params={"status": "semua"})
    semua = r.json()
    assert round(semua["total_balance"] + semua["unlinked_balance"], 2) == semua["ledger_balance"]


def _muat_skrip():
    spec = importlib.util.spec_from_file_location("cek_mk0_tagihan_batal", SKRIP_LAPOR)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


async def test_MK0_T1_U3_skrip_lapor_tagihan_batal_menggantung(klien, kepala_admin, db):
    """Data lama (sebelum pagar): tagihan jasa 450.000 "menunggu faktur" yang telanjur dibatalkan, jurnal GR/IR-nya tidak
    dibalik → dilaporkan beserta sisa GR/IR SPK (angka yang sama dengan baris SPK di Hutang › GR/IR). Tidak dilaporkan:
    tagihan batal yang jurnalnya sudah dibalik, tagihan yang masih menunggu faktur. Skrip hanya membaca."""
    from services import gl_service as gl
    t = uuid.uuid4().hex[:6]
    mko = uid("mko")
    await db.makloon_orders.insert_one({"id": mko, "mko_number": f"KSC/MKO-L{t}", "entity_id": KSC,
                                        "status": "partially_received", "timeline": [], "steps": [{"seq": 1}]})
    ids = {}
    for kunci, status in (("gantung", "cancelled"), ("dibalik", "cancelled"), ("menunggu", "awaiting_invoice")):
        bid = uid(f"vb{kunci}")
        ids[kunci] = bid
        await db.vendor_bills.insert_one({"id": bid, "bill_number": f"VBM-{kunci}-{t}", "bill_type": "makloon_service",
                                          "entity_id": KSC, "status": status, "ap_mode": "saat_faktur",
                                          "makloon_order_id": mko, "step_seq": 1, "net_amount": 450_000.0,
                                          "grand_total": 450_000.0, "amount_paid": 0.0, "created_at": now_iso(),
                                          "cancelled_at": now_iso() if status == "cancelled" else ""})
        await gl.post_subcon_service(bill_id=bid, mko_id=mko, step_seq=1, entity_id=KSC, net_amount=450_000,
                                     ap_mode="saat_faktur", label="uji lapor")
    from services.book_date import tanggal_buku
    je = (await jurnal_aktif(db, "subcon_service", ids["dibalik"]))[0]
    assert await gl.reverse_entry(je["id"], tanggal_buku(), "uji pembalik", {"name": "Uji", "id": "usr_uji"})
    sebelum = {k: await db[k].count_documents({}) for k in ("vendor_bills", "journal_entries", "makloon_orders")}
    hasil = await _muat_skrip().cari(db)
    mine = [h for h in hasil if h["makloon_order_id"] == mko]
    assert [h["bill_number"] for h in mine] == [f"VBM-gantung-{t}"]
    assert mine[0]["net_amount"] == 450_000.0 and mine[0]["mko_number"] == f"KSC/MKO-L{t}"
    # Sisa GR/IR SPK = baris SPK di Hutang › GR/IR. Catatan: pembalik MANUAL (`reverse_entry`, sumber "reversal") masuk
    # "tak terhubung", bukan baris SPK — perilaku lama layar GR/IR (dicatat untuk MK-1), jadi baris SPK = 3 × 450.000.
    r = await klien.get("/api/finance/gr-ir", headers=kepala_admin, params={"status": "semua", "q": f"L{t}"})
    layar = next(x for x in r.json()["items"] if x["doc_id"] == mko)
    assert mine[0]["grir_sisa_spk"] == layar["balance"] == 1_350_000.0
    sesudah = {k: await db[k].count_documents({}) for k in ("vendor_bills", "journal_entries", "makloon_orders")}
    assert sebelum == sesudah
