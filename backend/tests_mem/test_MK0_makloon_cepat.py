"""G1-D MK-0 — makloon cepat (docs/superpowers/plans/2026-11-29-g1-d-makloon-cepat.md).

Sumber: docs/audit/permintaan-pemilik-2026-11-29/15_wip_makloon_rantai.md — N9-01 (§2.3), N10-01 & N10-02 (§3.2),
N12-02 (§5.2). PT uji `ent_ksc`, admin seed. Bawaan semua PT `makloon.jasa_jadi_hutang = saat_faktur` (K-82): jasa
yang diterima → Dr WIP 1-1350 / Cr GR/IR 2-1150; hutang 2-1100 baru lahir saat faktur mitra dicocokkan.

Fixture dokumen = disisipkan langsung (dicatat sebagai fixture); aksi (catat jasa, batal, cocokkan faktur, ulang posting,
buat/kirim/terima SPK, rencana dari rute) dijalankan lewat API (alur).
"""
import importlib.util
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict

import pytest

from core_utils import now_iso
from pembantu_batas import order_tanpa_batas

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

    _, rows = await _grir_spk(klien, kepala_admin, t, mko)
    assert len(rows) == 1 and rows[0]["received_value"] == 300_000.0 and rows[0]["balance"] == 300_000.0
    assert rows[0]["awaiting_bills"] == [(await db.vendor_bills.find_one({"id": bill_id}))["bill_number"]]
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
    # G6-A T5 — sejak 1-1350/2-1150 akun kontrol, pembalikan manual jurnal ini ditolak; "data lama dibalik" dibuat saat
    # pengaturan masih mengizinkan (keadaan sebelum MK-1a), lalu dipulihkan.
    from services import config_resolver as _res
    await _res.set_value("gl.jurnal_manual_akun_kontrol", "izinkan", scope_type="entity", scope_id=KSC,
                         reason="uji MK0 data lama")
    try:
        assert await gl.reverse_entry(je["id"], tanggal_buku(), "uji pembalik", {"name": "Uji", "id": "usr_uji"})
    finally:
        await _res.clear_layer("gl.jurnal_manual_akun_kontrol", scope_type="entity", scope_id=KSC,
                               reason="pulihkan uji MK0")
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


# ═══ Fixture rantai — benang (kg) → tenun → greige (yd) → PFD → celup → jadi (yd) ══════════════════════════════════
# Greige, PFD, dan jadi: GSM 120 × lebar 1,5 m → 120 × 1,5 ÷ 1000 × 0,9144 = 0,164592 kg/yd. Kontrak per langkah:
# tenun susut 3 % (lead time 5 hari), PFD susut 2 % (lead time di mitra 3 hari), celup susut 4 % (7 hari); tarif per
# satuan hasil.
KG_YD = 0.164592


@pytest.fixture(scope="module")
async def rantai(db, klien, kepala_admin):
    t = uuid.uuid4().hex[:6]
    d = {k: f"{k}_mk0_{t}" for k in ("tpl", "y", "g", "p", "v", "g0", "p0", "vkg", "mA", "mB", "mC",
                                      "kA", "kB", "kC", "kCkg", "wh")}
    d["t"] = t
    await db.warehouses.insert_one({"id": d["wh"], "code": f"MK0-{t}", "name": "Gudang Uji MK-0", "roles": ["storage"],
                                    "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True,
                                    "zones": [], "created_at": now_iso()})
    await db.product_templates.insert_one({"id": d["tpl"], "name": f"Artikel MK0 {t}", "stage": "finished",
                                           "status": "active", "created_at": now_iso()})
    produk = (("y", "yarn", "kg", 0, 0, ""), ("g", "grey", "yard", 120, 1.5, ""), ("p", "pfd", "yard", 120, 1.5, ""),
              ("v", "finished", "yard", 120, 1.5, d["tpl"]),
              # tanpa gramasi/lebar: greige G0 (untuk rencana), PFD P0 + jadi berat (untuk estimasi ulang `unknown`)
              ("g0", "grey", "yard", 0, 0, ""), ("p0", "pfd", "yard", 0, 0, ""), ("vkg", "finished", "kg", 0, 0, ""))
    for key, stage, unit, gsm, lebar, tpl in produk:
        await db.products.insert_one({"id": d[key], "sku": f"MK0-{key.upper()}-{t}", "name": f"MK0 {stage} {key}",
                                      "stage": stage, "fabric_type": "woven", "gramasi": gsm, "lebar": lebar,
                                      "template_id": tpl, "base_unit": unit, "status": "active",
                                      "lifecycle": "produksi", "created_at": now_iso()})
    await db.makloons.insert_many([
        {"id": d["mA"], "name": "Penenun MK0", "process_types": ["tenun"], "entity_id": KSC, "status": "active",
         "lead_time_days": 0},
        {"id": d["mB"], "name": "Pretreat MK0", "process_types": ["pre_treatment"], "entity_id": KSC,
         "status": "active", "lead_time_days": 3},
        {"id": d["mC"], "name": "Pencelup MK0", "process_types": ["celup"], "entity_id": KSC, "status": "active",
         "lead_time_days": 9}])
    for k, mitra, proses, susut, lead, basis in (("kA", "mA", "tenun", 3, 5, "yard"),
                                                 ("kB", "mB", "pre_treatment", 2, 0, "yard"),
                                                 ("kC", "mC", "celup", 4, 7, "yard"),
                                                 ("kCkg", "mC", "celup", 4, 7, "kg")):
        await db.supplier_contracts.insert_one({
            "id": d[k], "contract_number": f"KSC/SCT-{k}-{t}", "contract_type": "makloon", "partner_kind": "makloon",
            "partner_id": d[mitra], "process_type": proses, "tariff_basis": basis, "tariff_rate": 1_000,
            "shrinkage_pct": susut, "lead_time_days": lead, "status": "active", "entity_id": KSC,
            "tariff_qty_source": "output"})
    r = await klien.post(f"/api/product-templates/{d['tpl']}/routes", headers=kepala_admin, json={
        "name": "Benang sampai jadi", "steps": [
            {"kind": "makloon", "stage_code": "tenun", "input_product_id": d["y"], "output_product_id": d["g"],
             "partner_id": d["mA"], "contract_id": d["kA"]},
            {"kind": "makloon", "stage_code": "pfd", "input_product_id": d["g"], "output_product_id": d["p"],
             "partner_id": d["mB"], "contract_id": d["kB"]},
            {"kind": "makloon", "stage_code": "celup", "input_product_id": d["p"], "partner_id": d["mC"],
             "contract_id": d["kC"]}]})
    assert r.status_code == 200, r.text
    return d


def tiga_langkah(d):
    return [{"stage_code": "tenun", "process_type": "tenun", "makloon_id": d["mA"], "contract_id": d["kA"],
             "output_product_id": d["g"]},
            {"stage_code": "pfd", "process_type": "pre_treatment", "makloon_id": d["mB"], "contract_id": d["kB"],
             "output_product_id": d["p"]},
            {"stage_code": "celup", "process_type": "celup", "makloon_id": d["mC"], "contract_id": d["kC"],
             "output_product_id": d["v"]}]


async def buat_spk(klien, h, d, *, material, qty, steps, unit="kg", **lain):
    """SPK lewat API. Bahan = satu roll utuh sepanjang qty SPK, disisipkan sebelumnya (fixture): cadangan bahan SPK
    mengunci roll utuh (FIX-9), jadi tiap SPK uji butuh rollnya sendiri."""
    from db import db
    from services.roll_service import rebuild_balance
    rid = uid("roll")
    await db.inventory_rolls.insert_one({
        "id": rid, "roll_no": f"R-{rid[-8:]}", "product_id": material, "warehouse_id": d["wh"], "owner_entity_id": KSC,
        "entity_id": KSC, "unit": unit, "status": "available", "length_initial": float(qty),
        "length_remaining": float(qty), "unit_cost": 40_000.0, "base_unit_cost": 40_000.0, "grade": "A",
        "lot": f"LOT-{rid[-6:]}", "created_at": now_iso()})
    await rebuild_balance(material, d["wh"], KSC)
    await order_tanpa_batas()
    r = await klien.post("/api/makloon-orders", headers=h, json={
        "mode": "process_only", "material_product_id": material, "material_qty": qty, "material_unit": unit,
        "from_warehouse_id": d["wh"], "target_warehouse_id": d["wh"], "manual_material_reason": "uji MK-0",
        "purpose": {"kind": "stok"}, "steps": steps, **lain})
    assert r.status_code == 200, r.text
    return r.json()


async def kirim(klien, h, d, mko, seq, **lain):
    r = await klien.post(f"/api/makloon-orders/{mko}/issue", headers=h,
                         json={"step_seq": seq, "from_warehouse_id": d["wh"], **lain})
    assert r.status_code == 200, r.text
    return r.json()


@contextmanager
def _filter_larik():
    """Penyesuai database tiruan: mongomock belum mendukung `array_filters` (`NotImplementedError`), yang dipakai
    `receive_step._save_prog` (`steps.$[s].receive_progress` + `[{"s.seq": n}]`). Bentuk satu-penanda itu diterjemahkan
    ke operator posisi yang setara (`steps.$.receive_progress` + saringan `steps.seq = n`) — semantik MongoDB sama untuk
    satu unsur per seq. Bentuk lain tetap ditolak (bukan tebakan)."""
    import mongomock.collection as mc
    asli = mc.Collection.update_one

    def update_one(self, filter, update, upsert=False, bypass_document_validation=False, collation=None,
                   array_filters=None, hint=None, session=None, let=None):
        if array_filters:
            if len(array_filters) != 1 or len(array_filters[0]) != 1:
                raise NotImplementedError(f"penyesuai uji hanya satu penanda: {array_filters}")
            (kunci, nilai), = array_filters[0].items()
            penanda, medan = kunci.split(".", 1)
            baru: Dict[str, Any] = {}
            larik = ""
            for op, isi in update.items():
                baru[op] = {}
                for jalur, v in isi.items():
                    larik, sisa = jalur.split(f".$[{penanda}]", 1)
                    baru[op][f"{larik}.${sisa}"] = v
            filter, update = {**filter, f"{larik}.{medan}": nilai}, baru
        return asli(self, filter, update, upsert=upsert, bypass_document_validation=bypass_document_validation,
                    collation=collation, hint=hint, session=session, let=let)

    mc.Collection.update_one = update_one
    try:
        yield
    finally:
        mc.Collection.update_one = asli


async def terima(db, mko, seq, qty):
    """Terima hasil langkah `seq` sebanyak `qty` lewat `receive_step` UTUH (jalur tulis produksi `_receive_final_set`),
    dengan penyesuai `array_filters` database tiruan (`_filter_larik`). Satu roll ber-LOT sepanjang hasil."""
    from services.makloon_order_service import receive_step
    order = await db.makloon_orders.find_one({"id": mko}, {"_id": 0, "target_warehouse_id": 1})
    with _filter_larik():
        await receive_step(mko, seq, {"actual_output_qty": qty, "output_warehouse_id": order["target_warehouse_id"],
                                      "rolls": [{"lot": f"LOT-{mko[-6:]}-{seq}", "length": qty, "grade": "A"}]},
                           actor_name="Uji MK-0")
    return await db.makloon_orders.find_one({"id": mko}, {"_id": 0})


def dekat(a, b, tol=0.01):
    return abs(float(a) - float(b)) <= tol


# ═══ Task 2 — N10-01 estimasi beruntun + forecast ═══════════════════════════════════════════════════════════════════

async def test_MK0_T2_U1_hasil_kurang_diteruskan_sampai_langkah_akhir(klien, kepala_admin, db, rantai):
    """1.000 kg benang → tenun (susut 3 %) = 970 kg ÷ 0,164592 = 5.893,361 yd greige → PFD (2 %) = 5.775,493 yd →
    celup (4 %) = 5.544,474 yd jadi. Hasil tenun nyata 8 % kurang: 5.893,361 × 0,92 = 5.421,89 yd →
    PFD = 5.421,89 × 0,98 = 5.313,454 yd → jadi = 5.313,454 × 0,96 = 5.100,916 yd (langkah 3 ikut, bukan tetap 5.544,474).
    `forecast.expected_finished_qty` = estimasi langkah 3; daftar SPK memuat angka yang sama."""
    d = rantai
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=1000, steps=tiga_langkah(d))
    s1, s2, s3 = o["steps"]
    assert dekat(s1["expected_output_qty"], 5893.361) and dekat(s2["expected_output_qty"], 5775.493)
    assert dekat(s3["expected_output_qty"], 5544.474) and dekat(o["forecast"]["expected_finished_qty"], 5544.474)
    await kirim(klien, kepala_admin, d, o["id"], 1)
    o = await terima(db, o["id"], 1, 5421.89)
    s1, s2, s3 = o["steps"]
    assert o["status"] == "partially_received"
    assert s1["status"] == "received" and s1["service_bill_id"] and s1["lots"]   # receive_step utuh (roll + tagihan)
    assert dekat(s2["input_qty"], 5421.89) and dekat(s2["expected_output_qty"], 5313.454)
    assert dekat(s3["input_qty"], 5313.454) and dekat(s3["expected_output_qty"], 5100.916), s3
    assert dekat(o["forecast"]["expected_finished_qty"], 5100.916) and o["forecast"]["based_on_step"] == 1
    simpan = await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0})
    assert dekat(simpan["forecast"]["expected_finished_qty"], 5100.916)
    assert dekat(simpan["steps"][2]["expected_output_qty"], 5100.916)
    r = await klien.get("/api/makloon-orders", headers=kepala_admin)
    assert r.status_code == 200, r.text
    rows = r.json() if isinstance(r.json(), list) else r.json().get("items", [])
    row = next(x for x in rows if x["id"] == o["id"])
    assert dekat(row["forecast"]["expected_finished_qty"], 5100.916)


async def test_MK0_T2_U2_kirim_kurang_dari_rencana_diteruskan(klien, kepala_admin, db, rantai):
    """Rencana 1.000 kg, dikirim 900 kg (dokumen mitra) → estimasi langkah 1 diskalakan 0,9: 5.304,025 yd; langkah 2 =
    5.304,025 × 0,98 = 5.197,944 yd; langkah 3 = 5.197,944 × 0,96 = 4.990,024 yd; forecast ikut."""
    d = rantai
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=1000, steps=tiga_langkah(d))
    # GRG — 900 dari 1.000 (−10 %) di luar toleransi kirim 3 %: Admin (pemegang izin) menyetujui dengan alasan.
    o = await kirim(klien, kepala_admin, d, o["id"], 1, doc_uom="kg", doc_qty=900,
                    deviation_reason="dokumen mitra 900 kg")
    s1, s2, s3 = o["steps"]
    assert dekat(s1["input_qty"], 900) and dekat(s1["expected_output_qty"], 5304.025)
    assert dekat(s2["input_qty"], 5304.025) and dekat(s2["expected_output_qty"], 5197.944)
    assert dekat(s3["expected_output_qty"], 4990.024), s3
    assert dekat(o["forecast"]["expected_finished_qty"], 4990.024)
    assert o["forecast"]["based_on_step"] == 0   # belum ada langkah diterima: rencana dari qty kirim nyata
    simpan = await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0})
    assert dekat(simpan["forecast"]["expected_finished_qty"], 4990.024)


async def test_MK0_T2_U3_langkah_tanpa_gsm_tidak_jadi_satu_banding_satu(klien, kepala_admin, db, rantai):
    """Greige 100 yd → PFD P0 (tanpa gramasi/lebar, yard) → celup → jadi berat (kg, tanpa gramasi). Langkah 2: bahan yard
    tanpa berat, hasil kg → estimasi tidak bisa dihitung (0 + peringatan) saat dibuat. Sesudah langkah 1 diterima 90 yd,
    langkah 2 dihitung ulang tetap "tidak bisa" (0), bukan 90 × (1 − 4 %) = 86,4 "kg" (1:1 lintas satuan diam-diam)."""
    d = rantai
    o = await buat_spk(klien, kepala_admin, d, material=d["g"], qty=100, unit="yard", steps=[
        {"stage_code": "pfd", "process_type": "pre_treatment", "makloon_id": d["mB"], "contract_id": d["kB"],
         "output_product_id": d["p0"]},
        {"stage_code": "celup", "process_type": "celup", "makloon_id": d["mC"], "contract_id": d["kCkg"],
         "output_product_id": d["vkg"]}])
    assert o["steps"][1]["estimate"]["method"] == "unknown" and o["steps"][1]["expected_output_qty"] == 0
    await kirim(klien, kepala_admin, d, o["id"], 1)
    o = await terima(db, o["id"], 1, 90)
    s2 = o["steps"][1]
    assert dekat(s2["input_qty"], 90)
    assert s2["expected_output_qty"] == 0 and s2["estimate"]["method"] == "unknown", s2["estimate"]
    assert any("gramasi" in w for w in s2["estimate"]["warnings"])


async def test_MK0_T2_U4_catat_jasa_juga_beruntun(klien, kepala_admin, db, rantai):
    """Perilaku (bukan teks sumber — tinjauan putaran 1): jalur "Catat Jasa" (`record_service_step`, tulis
    `replace_one`) juga beruntun. SPK PFP 100 yd: Screen (jasa murni) → Screen (jasa murni) → Printing → jadi (GSM 120 ×
    1,5 m semua). Fixture: estimasi langkah 3 dibuat basi (1 yd, seperti SPK lama). Catat jasa langkah 1 → langkah 2 =
    100 yd (tidak mengubah kain), langkah 3 = 100 yd × 0,164592 = 16,459 kg ÷ 0,164592 = 99,999 yd; forecast ikut.
    Kode lama hanya menghitung ulang langkah 2 → langkah 3 & forecast tetap 1."""
    d = rantai
    t = d["t"]
    pfp, jadi, mk = f"pfp_mk0_{t}", f"jadiP_mk0_{t}", f"mkP_mk0_{t}"
    for pid, stage in ((pfp, "pfp"), (jadi, "finished")):
        await db.products.insert_one({"id": pid, "sku": f"MK0-{stage.upper()}-P{t}", "name": f"MK0 {stage} P",
                                      "stage": stage, "fabric_type": "woven", "gramasi": 120, "lebar": 1.5,
                                      "base_unit": "yard", "status": "active", "lifecycle": "produksi",
                                      "created_at": now_iso()})
    await db.makloons.insert_one({"id": mk, "name": "Printing MK0", "process_types": ["screen", "printing"],
                                  "entity_id": KSC, "status": "active"})
    langkah = [{"stage_code": "screen", "process_type": "screen", "material_flow": "service_only", "makloon_id": mk,
                "tariff": 50_000},
               {"stage_code": "screen", "process_type": "screen", "material_flow": "service_only", "makloon_id": mk,
                "tariff": 50_000},
               {"stage_code": "printing", "process_type": "printing", "makloon_id": mk, "output_product_id": jadi,
                "tariff": 100_000}]
    o = await buat_spk(klien, kepala_admin, d, material=pfp, qty=100, unit="yard", steps=langkah)
    await db.makloon_orders.update_one({"id": o["id"]}, {"$set": {   # fixture: estimasi lama yang basi
        "steps.2.expected_output_qty": 1.0, "forecast.expected_finished_qty": 1.0}})
    r = await klien.post(f"/api/makloon-orders/{o['id']}/record-service", headers=kepala_admin,
                         json={"step_seq": 1, "tariff": 50_000})
    assert r.status_code == 200, r.text
    simpan = await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0})
    s2, s3 = simpan["steps"][1], simpan["steps"][2]
    assert simpan["steps"][0]["status"] == "received" and dekat(s2["expected_output_qty"], 100)
    assert dekat(s3["input_qty"], 100) and dekat(s3["expected_output_qty"], 99.999), s3["expected_output_qty"]
    assert dekat(simpan["forecast"]["expected_finished_qty"], 99.999) and simpan["forecast"]["based_on_step"] == 1


async def test_MK0_T2_U5_skrip_lapor_estimasi_spk_berjalan_basi(klien, kepala_admin, db, rantai):
    """Data lama: SPK yang langkah 1-nya diterima dengan KODE LAMA (hanya langkah 2 dihitung ulang) → langkah 3 dan
    forecast tetap 5.544,474. Skrip lapor menghitung ulang di salinan: 5.100,916 (= T2-U1), langkah berubah [3].
    SPK yang baru dikirim tanpa selisih tidak dilaporkan. Skrip hanya membaca (SPK tersimpan tidak berubah)."""
    d = rantai
    basi = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=1000, steps=tiga_langkah(d))
    await kirim(klien, kepala_admin, d, basi["id"], 1)
    segar = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=1000, steps=tiga_langkah(d))
    await kirim(klien, kepala_admin, d, segar["id"], 1)
    await db.makloon_orders.update_one({"id": basi["id"]}, {"$set": {   # fixture: hasil penerimaan kode lama
        "status": "partially_received", "steps.0.status": "received", "steps.0.actual_output_qty": 5421.89,
        "steps.1.input_qty": 5421.89, "steps.1.expected_output_qty": 5313.454}})
    sebelum = await db.makloon_orders.find_one({"id": basi["id"]}, {"_id": 0})
    spec = importlib.util.spec_from_file_location("cek_mk0_estimasi",
                                                  ROOT / "scripts" / "cek_data_2026_11_29_mk0_estimasi_spk_berjalan.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    hasil = {h["mko_id"]: h for h in await mod.cari(db)}
    assert segar["id"] not in hasil
    h = hasil[basi["id"]]
    assert dekat(h["estimasi_akhir_lama"], 5544.474) and dekat(h["estimasi_akhir_baru"], 5100.916)
    assert [x["seq"] for x in h["langkah"]] == [3] and h["dari_langkah"] == 1
    assert await db.makloon_orders.find_one({"id": basi["id"]}, {"_id": 0}) == sebelum


# ═══ Task 3 — N10-02 SPK "Sebagian" di barang akan datang + ETA ═════════════════════════════════════════════════════

def _tambah_hari(tgl: str, n: int) -> str:
    import datetime as _dt
    return (_dt.date.fromisoformat(tgl) + _dt.timedelta(days=n)).isoformat()


async def _akan_datang(d, mko):
    from services.stock_figures import incoming_rows
    return [r for r in await incoming_rows([d["v"]], sources=("makloon",)) if r["doc_id"] == mko]


async def test_MK0_T3_U1_spk_sebagian_tetap_akan_datang(klien, kepala_admin, db, rantai):
    """SPK 3 langkah, langkah 1 diterima (status Sebagian, langkah 2 belum dikirim) → tetap di "akan datang" untuk barang
    jadi dengan qty = estimasi akhir beruntun 5.100,92 yd − 0 diterima. STOK-1 (W11): ikut Siap dijanjikan bila tibanya dalam batas hari."""
    d = rantai
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=1000, steps=tiga_langkah(d))
    await kirim(klien, kepala_admin, d, o["id"], 1)
    rows = await _akan_datang(d, o["id"])
    assert len(rows) == 1 and rows[0]["status"] == "in_process" and dekat(rows[0]["qty"], 5544.47)
    o = await terima(db, o["id"], 1, 5421.89)
    assert o["status"] == "partially_received"
    rows = await _akan_datang(d, o["id"])
    assert len(rows) == 1, "SPK Sebagian hilang dari barang akan datang"
    assert rows[0]["status"] == "partially_received" and dekat(rows[0]["qty"], 5100.92)
    assert rows[0]["in_atp"] is True and rows[0]["warehouse_id"] == d["wh"]
    r = await klien.get(f"/api/stock/figures/{d['v']}", headers=kepala_admin)   # rincian angka stok (pintu layar)
    assert r.status_code == 200, r.text
    assert [x["status"] for x in r.json()["akan_datang"] if x["doc_id"] == o["id"]] == ["partially_received"]


async def test_MK0_T3_U2_eta_dari_lead_time_tenggat_menang(klien, kepala_admin, db, rantai):
    """ETA = hari kirim langkah berjalan (atau hari ini bila langkah berikut belum dikirim) + Σ lead time langkah tersisa
    (langkah > kontrak > mitra). Langkah 1: kontrak 5 hari; langkah 2: kontrak 0 → mitra 3 hari; langkah 3: kontrak 7.
    Dikirim hari ini → ETA = hari ini + 5 + 3 + 7 = +15. Sesudah langkah 1 diterima → hari ini + 3 + 7 = +10.
    Tenggat tersimpan di langkah terakhir (MK-4 nanti) menang. Satu langkah tanpa lead time → ETA kosong."""
    from services.book_date import tanggal_buku
    d = rantai
    hari_ini = tanggal_buku()
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=1000, steps=tiga_langkah(d))
    await kirim(klien, kepala_admin, d, o["id"], 1)
    row = (await _akan_datang(d, o["id"]))[0]
    assert row["eta"] == _tambah_hari(hari_ini, 15) and row["eta_basis"] == "perkiraan_lead_time", row
    await terima(db, o["id"], 1, 5421.89)
    row = (await _akan_datang(d, o["id"]))[0]
    assert row["eta"] == _tambah_hari(hari_ini, 10) and row["eta_basis"] == "perkiraan_lead_time", row
    await db.makloon_orders.update_one({"id": o["id"], "steps.seq": 3}, {"$set": {"steps.$.due_date": "2026-12-24"}})
    row = (await _akan_datang(d, o["id"]))[0]
    assert row["eta"] == "2026-12-24" and row["eta_basis"] == "tenggat"
    # Mitra & kontrak tanpa lead time di langkah 1 → tidak ada ETA (jumlah sebagian akan menyesatkan).
    k0 = f"k0_mk0_{d['t']}"
    await db.supplier_contracts.insert_one({
        "id": k0, "contract_number": f"KSC/SCT-K0-{d['t']}", "contract_type": "makloon", "partner_kind": "makloon",
        "partner_id": d["mA"], "process_type": "tenun", "tariff_basis": "yard", "tariff_rate": 1_000,
        "shrinkage_pct": 3, "lead_time_days": 0, "status": "active", "entity_id": KSC, "tariff_qty_source": "output"})
    langkah = tiga_langkah(d)
    langkah[0]["contract_id"] = k0
    o2 = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=100, steps=langkah)
    await kirim(klien, kepala_admin, d, o2["id"], 1)
    row = (await _akan_datang(d, o2["id"]))[0]
    assert row["eta"] == "" and row["eta_basis"] == ""


async def test_MK0_T3_U3_mitra360_spk_sebagian_terbuka(klien, kepala_admin, db, rantai):
    """Mitra 360: SPK berstatus Sebagian masih order terbuka (dulu hanya draf/proses — `partially_received` terlewat)."""
    from services.makloon_service import makloon_360
    d = rantai
    mk = f"mkS_mk0_{d['t']}"
    await db.makloons.insert_one({"id": mk, "name": "Mitra Sebagian MK0", "process_types": ["celup"],
                                  "entity_id": KSC, "status": "active"})
    await db.makloon_orders.insert_many([
        {"id": f"mkoS1_{d['t']}", "mko_number": "S1", "entity_id": KSC, "status": "partially_received",
         "steps": [{"seq": 1, "makloon_id": mk}], "created_at": now_iso()},
        {"id": f"mkoS2_{d['t']}", "mko_number": "S2", "entity_id": KSC, "status": "completed",
         "steps": [{"seq": 1, "makloon_id": mk}], "created_at": now_iso()}])
    out = await makloon_360(mk)
    assert out["finance"]["open_order_count"] == 1


# ═══ Task 4 — N12-02 rumus mundur rute = kebalikan rumus maju ═══════════════════════════════════════════════════════

async def _rencana(klien, h, pid, qty):
    r = await klien.get("/api/makloon-orders/plan-from-route", headers=h, params={"product_id": pid, "qty": qty})
    assert r.status_code == 200, r.text
    return r.json()


async def test_MK0_T4_U1_rencana_benang_ke_jadi_pakai_gsm(klien, kepala_admin, rantai):
    """Target 5.000 yd jadi. Mundur dengan rumus maju yang sama dengan SPK:
    celup (susut 4 %, GSM sama) → PFD = 5.000 ÷ 0,96 = 5.208,333 yd; PFD (susut 2 %) → greige = 5.208,333 ÷ 0,98 =
    5.314,626 yd; tenun: 1 kg benang → (1 − 3 %) ÷ 0,164592 kg/yd = 5,893361 yd greige → benang = 5.314,626 ÷ 5,893361
    = 901,7989 → dibulatkan ke atas 901,80 kg. Rumus lama tanpa konversi satuan: 5.000 ÷ 0,96 ÷ 0,98 ÷ 0,97 = 5.479 "kg"."""
    d = rantai
    j = await _rencana(klien, kepala_admin, d["v"], 5000)
    assert j["ready"] is True and j["qty_ready"] is True and j["warnings"] == []
    pl = j["payload"]
    assert pl["material_product_id"] == d["y"] and pl["material_unit"] == "kg"
    assert pl["material_qty"] == 901.80, pl["material_qty"]
    assert [s["estimate_method"] for s in pl["steps"]] == ["gsm", "gsm", "gsm"]
    assert any("kg" in ln and "yard" in ln for ln in j["explain"]), j["explain"]


async def test_MK0_T4_U2_spk_dari_rencana_menghasilkan_target(klien, kepala_admin, rantai):
    """5.000 yd → 901,80 kg: 901,80 × 0,97 ÷ 0,164592 = 5.314,66 yd greige → × 0,98 = 5.208,36 yd PFD → × 0,96 =
    5.000,03 yd jadi ≥ target (selisih hanya pembulatan ke atas bahan 0,01)."""
    await _spk_dari_rencana_capai_target(klien, kepala_admin, rantai, 5000, 901.80)


async def test_MK0_T4_U2b_pembulatan_maju_tetap_capai_target(klien, kepala_admin, rantai):
    """Tinjauan putaran 1 — 472 yd: kebalikan faktor tanpa pembulatan = 85,121 kg → dibulatkan ke atas 85,13 kg, tetapi
    mesin maju SPK membulatkan 3 desimal di tiap langkah → 85,13 kg memberi 471,997 yd (< 472: baris PR tertinggal
    "Sebagian" 0,003 yd dan bisa melahirkan SPK remah). Rencana kini memeriksa dengan rantai maju yang sama dan menambah
    0,01 sampai tercapai → 85,14 kg → ≥ 472 yd."""
    await _spk_dari_rencana_capai_target(klien, kepala_admin, rantai, 472, 85.14)


async def _spk_dari_rencana_capai_target(klien, kepala_admin, rantai, target, bahan):
    """Estimasi akhir SPK yang dibuat dari payload rencana ≥ target (Review Focus T4)."""
    d = rantai
    pl = (await _rencana(klien, kepala_admin, d["v"], target))["payload"]
    assert pl["material_qty"] == bahan, pl["material_qty"]
    o = await buat_spk(klien, kepala_admin, d, material=pl["material_product_id"], qty=pl["material_qty"],
                       steps=pl["steps"])
    akhir = float(o["forecast"]["expected_finished_qty"])
    assert target <= akhir <= target + 0.2, akhir


async def test_MK0_T4_U3_gsm_kosong_ditandai_bukan_satu_banding_satu(klien, kepala_admin, db, rantai):
    """Rute benang → greige G0 (tanpa gramasi/lebar) → PFD → jadi. Langkah tenun kg → yard tanpa berat per yard: qty
    benang tidak bisa dihitung → `qty_ready` false, `material_qty` kosong (wizard meminta diisi), peringatan menyebut SKU
    greige dan gramasi/lebar. Langkah PFD dari greige tanpa berat (yard → yard) memakai satuan sama dikurangi susut —
    juga diberi peringatan. Rute & langkah tetap terisi (mitra, kontrak)."""
    d = rantai
    t = d["t"]
    v2 = await _artikel_rute_tanpa_gsm(db, klien, kepala_admin, d, "u3")
    j = await _rencana(klien, kepala_admin, v2, 5000)
    assert j["ready"] is True and j["qty_ready"] is False
    assert j["payload"]["material_qty"] is None
    assert [s["estimate_method"] for s in j["payload"]["steps"]] == ["unknown", "same_unit", "gsm"]
    assert [s["makloon_id"] for s in j["payload"]["steps"]] == [d["mA"], d["mB"], d["mC"]]
    pesan = " ".join(j["warnings"])
    assert f"MK0-G0-{t}" in pesan and "gramasi" in pesan and "Langkah 1" in pesan and "Langkah 2" in pesan, pesan


async def _artikel_rute_tanpa_gsm(db, klien, h, d, akhiran: str) -> str:
    """Artikel jadi baru (GSM lengkap) dengan rute benang → greige G0 (tanpa gramasi/lebar) → PFD → jadi."""
    t = d["t"]
    tpl2, v2 = f"tpl2{akhiran}_mk0_{t}", f"v2{akhiran}_mk0_{t}"
    await db.product_templates.insert_one({"id": tpl2, "name": f"Artikel MK0 tanpa GSM {akhiran} {t}",
                                           "stage": "finished", "status": "active", "created_at": now_iso()})
    await db.products.insert_one({"id": v2, "sku": f"MK0-V2{akhiran}-{t}", "name": "MK0 jadi v2", "stage": "finished",
                                  "fabric_type": "woven", "gramasi": 120, "lebar": 1.5, "template_id": tpl2,
                                  "base_unit": "yard", "status": "active", "lifecycle": "produksi",
                                  "created_at": now_iso()})
    r = await klien.post(f"/api/product-templates/{tpl2}/routes", headers=h, json={
        "name": "Benang sampai jadi (greige tanpa GSM)", "steps": [
            {"kind": "makloon", "stage_code": "tenun", "input_product_id": d["y"], "output_product_id": d["g0"],
             "partner_id": d["mA"], "contract_id": d["kA"]},
            {"kind": "makloon", "stage_code": "pfd", "input_product_id": d["g0"], "output_product_id": d["p"],
             "partner_id": d["mB"], "contract_id": d["kB"]},
            {"kind": "makloon", "stage_code": "celup", "input_product_id": d["p"], "partner_id": d["mC"],
             "contract_id": d["kC"]}]})
    assert r.status_code == 200, r.text
    return v2


async def test_MK0_T4_U4_realisasi_pr_tanpa_gsm_ditolak_jelas(klien, kepala_admin, db, rantai):
    """Peta dampak: realisasi otomatis PR → SPK (dipakai Pesanan Khusus) memakai rencana rute. Rencana tanpa qty bahan
    → `SourcingError` yang menyebut gramasi/lebar dan SKU greige (dulu SPK lahir dengan qty bahan 1:1 tanpa konversi);
    tidak ada SPK lahir. Rencana dengan GSM lengkap tetap memberi payload ber-qty (prefill PR)."""
    from services import pr_sourcing_service as src
    d = rantai
    v2 = await _artikel_rute_tanpa_gsm(db, klien, kepala_admin, d, "u4")
    pr = uid("pr")
    await db.purchase_requisitions.insert_one({"id": pr, "number": f"KSC/PR-MK0-{d['t']}", "entity_id": KSC,
                                               "warehouse_id": d["wh"], "status": "approved",
                                               "items": [{"line_no": 1, "product_id": v2, "quantity": 5000,
                                                          "unit": "yard", "fulfillment_mode": "makloon"},
                                                         {"line_no": 2, "product_id": d["v"], "quantity": 5000,
                                                          "unit": "yard", "fulfillment_mode": "makloon"}],
                                               "created_at": now_iso()})
    sebelum = await db.makloon_orders.count_documents({})
    with pytest.raises(src.SourcingError) as e:
        await src.realize_to_makloon(pr, 1, {}, {"name": "Uji MK-0", "id": "usr_uji"})
    assert "gramasi" in str(e.value) and f"MK0-G0-{d['t']}" in str(e.value)
    assert await db.makloon_orders.count_documents({}) == sebelum
    pre = await src.makloon_prefill(pr, 2)
    assert pre["ready"] is True and pre["qty_ready"] is True and pre["payload"]["material_qty"] == 901.80
