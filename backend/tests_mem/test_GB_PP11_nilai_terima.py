"""PP-11 — barang masuk dinilai menurut isi PO yang sah: harga yang sudah disetujui, dan isi satuan saat PO-nya dibuat.

PG-266: harga PO diubah dan menunggu persetujuan, barangnya datang, lalu perubahannya ditolak: nilai rollnya tetap memakai harga yang ditolak.
PG-765: isi 1 roll di data barang diganti sesudah PO dibuat: barang yang sama masuk dengan nilai lain.
PG-093, PG-094: aturan antar satuan dibaca pesanan khusus juga, dan faktornya terkunci bila sudah dipakai dokumen."""
import pytest

from core_utils import now_iso
from test_GB_G1H_ubah_po_menunggu import _batas, _ubah  # noqa: F401 — `_batas` = fixture
from test_latih_s2_amandemen_po import KSC, bahan, buat_po, tagih, uid  # noqa: F401 — `bahan` = fixture

pytestmark = pytest.mark.anyio


async def _datang(klien, h, db, bahan, po, qty, *, unit="yard", isi=None):  # noqa: F811
    tid = uid("tsk")
    await db.wms_tasks.insert_one({
        "id": tid, "flow_type": "inbound", "status": "qc_check", "po_id": po["id"], "po_number": po["po_number"], "product_id": bahan["pid"],
        "warehouse_id": bahan["wid"], "entity_id": KSC, "quantity": qty, "expected_qty": qty, "received_qty": qty, "unit": unit, "legacy_in_flight": True,
        "supplier_dn_number": f"SJ-{tid[-6:]}", "created_at": now_iso()})
    r = await klien.post(f"/api/inbound/tasks/{tid}/complete", headers=h, json=isi or {})
    assert r.status_code == 200, r.text
    return tid


async def _nilai(db, tid):
    """(nilai jurnal terima, biaya per satuan dasar rollnya, panjang rollnya)."""
    je = await db.journal_entries.find_one({"source_type": "goods_receipt", "source_id": tid}, {"_id": 0})
    roll = await db.inventory_rolls.find_one({"$or": [{"grn_task_id": tid}, {"acquired.task_id": tid}, {"task_id": tid}]}, {"_id": 0}) or {}
    return round(sum(x["debit"] for x in je["lines"]), 2), roll.get("base_unit_cost"), roll.get("length_initial")


# ═══ PG-266 — harga yang disetujui ═══════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("lama", [False, True])
async def test_barang_datang_selagi_harga_menunggu_dinilai_harga_yang_disetujui(klien, kepala_admin, db, bahan, lama):  # noqa: F811
    po = await buat_po(db, bahan)
    d = await _ubah(klien, bahan, po, price=400_000)
    assert d["status"] == "waiting_approval"
    if lama:   # perubahan dari sebelum isi yang berlaku disimpan utuh: hanya potret ringkas di riwayatnya
        await db.purchase_orders.update_one({"id": po["id"]}, {"$unset": {"isi_berlaku": ""}})
    tid = await _datang(klien, kepala_admin, db, bahan, po, 250)
    assert (await _nilai(db, tid))[0] == 2_500_000
    r = await klien.post(f"/api/purchase-orders/{po['id']}/reject", headers=kepala_admin, json={"reason": "Kemahalan"})
    assert r.status_code == 200, r.text
    r = await tagih(klien, bahan, po, 250)
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    sisa = 0.0
    async for je in db.journal_entries.find({"source_id": {"$in": [tid, r.json()["id"]]}, "status": {"$ne": "void"}}):
        sisa += sum((x.get("credit") or 0) - (x.get("debit") or 0) for x in je["lines"] if x["account_code"] == "2-1150")
    assert round(sisa, 2) == 0


async def test_perubahan_harga_barang_yang_telanjur_datang_tidak_bisa_disetujui(klien, kepala_admin, db, bahan):  # noqa: F811
    """Barang yang sudah masuk gudang terkunci harganya (aturan revisi PO). Menunggu persetujuan bukan jalan memutarnya."""
    po = await buat_po(db, bahan)
    await _ubah(klien, bahan, po, price=400_000)
    await _datang(klien, kepala_admin, db, bahan, po, 250)
    r = await klien.post(f"/api/purchase-orders/{po['id']}/approve", headers=kepala_admin, json={})
    assert r.status_code == 409, r.text
    assert "sudah diterima 250 yard" in r.json()["detail"] and "Tolak" in r.json()["detail"], r.json()
    assert (await db.purchase_orders.find_one({"id": po["id"]}))["status"] == "waiting_approval"


async def test_perubahan_jumlah_tetap_bisa_disetujui_walau_barangnya_datang(klien, kepala_admin, db, bahan):  # noqa: F811
    po = await buat_po(db, bahan)
    await _ubah(klien, bahan, po, quantity=6000)
    tid = await _datang(klien, kepala_admin, db, bahan, po, 250)
    r = await klien.post(f"/api/purchase-orders/{po['id']}/approve", headers=kepala_admin, json={})
    assert r.status_code == 200, r.text
    assert (await _nilai(db, tid))[0] == 2_500_000


async def test_tagihan_lama_dibandingkan_dengan_harga_yang_disetujui(klien, kepala_admin, db, bahan):  # noqa: F811
    """Draf tagihan yang sudah ada selagi harga PO-nya menunggu: pembandingnya harga yang berlaku, bukan harga yang diajukan."""
    from services.tagihan_po_service import terkini
    po = await buat_po(db, bahan)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"items.0.received_qty": 0}})
    r = await tagih(klien, bahan, po, 100, submit=False)
    assert r.status_code == 200, r.text
    await _ubah(klien, bahan, po, price=400_000)
    await _datang(klien, kepala_admin, db, bahan, po, 250)
    m = await terkini(await db.vendor_bills.find_one({"id": r.json()["id"]}, {"_id": 0}))
    assert (m["match_status"], [i["po_net_price"] for i in m["items"]]) == ("matched", [10_000]), m["match_exceptions"]


# ═══ PG-765 — isi satuan saat PO dibuat ══════════════════════════════════════════════════════════════════════════════
@pytest.fixture
async def per_roll(db, bahan):  # noqa: F811
    await db.products.update_one({"id": bahan["pid"]}, {"$set": {"uom_conversions": [{"from_unit": "roll", "to_unit": "yard", "factor": 120}]}})
    yield
    await db.products.update_one({"id": bahan["pid"]}, {"$unset": {"uom_conversions": ""}})


async def _po_roll(db, bahan):  # noqa: F811
    """PO 2 roll Rp 4.800.000 (1 roll = 120 yard saat dibuat)."""
    po = await buat_po(db, bahan, qty=2, harga=2_400_000)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"items.0.unit": "roll", "items.0.quantity_base": 240.0, "items.0.uom_trail": {
        "doc_uom": "roll", "doc_qty": 2, "base_uom": "yard", "base_qty": 240.0, "factor": 120.0, "source": "product_override"}}})
    return po


@pytest.mark.parametrize("isi_baru", [120, 100, 150])
async def test_isi_roll_diganti_sesudah_po_nilai_barang_sama(klien, kepala_admin, db, bahan, per_roll, isi_baru):  # noqa: F811
    po = await _po_roll(db, bahan)
    await db.products.update_one({"id": bahan["pid"]}, {"$set": {"uom_conversions.0.factor": isi_baru}})
    tid = await _datang(klien, kepala_admin, db, bahan, po, 2, unit="roll")
    nilai, per_dasar, panjang = await _nilai(db, tid)
    assert (nilai, per_dasar, panjang) == (4_800_000, 20_000, 240)


@pytest.mark.parametrize("isi_baru", [120, 100, 150])
async def test_surat_jalan_dalam_yard_dibaca_dengan_isi_roll_po(db, bahan, per_roll, isi_baru):  # noqa: F811
    from services.receiving_uom_service import convert_doc_qty
    po = await _po_roll(db, bahan)
    await db.products.update_one({"id": bahan["pid"]}, {"$set": {"uom_conversions.0.factor": isi_baru}})
    t = await convert_doc_qty({"id": uid("tsk"), "product_id": bahan["pid"], "po_id": po["id"], "unit": "roll", "expected_qty": 2, "entity_id": KSC}, "yard", 240)
    assert t["task_qty"] == 2, t


async def test_roll_yang_dihitung_satu_satu_memakai_isi_roll_po(klien, kepala_admin, db, bahan, per_roll):  # noqa: F811
    """Jalan hitung roll (Kedatangan dan pindai label) memakai konversi barang tugasnya."""
    from services.receiving_uom_service import barang_tugas
    from services.receiving_roll_service import conv_qty, uom_engine
    po = await _po_roll(db, bahan)
    await db.products.update_one({"id": bahan["pid"]}, {"$set": {"uom_conversions.0.factor": 100}})
    barang = await barang_tugas({"product_id": bahan["pid"], "po_id": po["id"], "unit": "roll"})
    assert conv_qty(barang, 240, "yard", "roll", await uom_engine()) == 2


@pytest.mark.parametrize("sumber", ["jejak_terima", "roll_terima", "isian_baris"])
async def test_po_lama_tanpa_patokan_memakai_penerimaan_pertamanya(klien, kepala_admin, db, bahan, per_roll, sumber):  # noqa: F811
    """PO dari sebelum isi satuan dicatat di barisnya: isi roll 120 → 100 yard dulu membuat 2 roll tercatat 2,4 roll."""
    from services.receiving_uom_service import convert_doc_qty
    from services.tagihan_po_service import _ke_satuan_po, konteks
    from services.vendor_bill_service import _qty_in_po_unit
    po = await _po_roll(db, bahan)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"items.0.quantity": 4}, "$unset": {"items.0.quantity_base": "", "items.0.uom_trail": "", "items.0.base_unit": ""}})
    if sumber == "isian_baris":   # "1 roll = 120 yard" ditulis pembuat PO-nya
        await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"items.0.unit_factor": 120, "items.0.unit_factor_to": "yard"}})
    else:
        tid = await _datang(klien, kepala_admin, db, bahan, po, 2, unit="roll")
        if sumber == "roll_terima":
            await db.wms_tasks.update_one({"id": tid}, {"$unset": {"uom_trail": ""}})
    await db.products.update_one({"id": bahan["pid"]}, {"$set": {"uom_conversions.0.factor": 100}})
    t = await convert_doc_qty({"id": uid("tsk"), "product_id": bahan["pid"], "po_id": po["id"], "unit": "roll", "expected_qty": 2, "entity_id": KSC}, "yard", 240)
    assert t["task_qty"] == 2, t
    po = await db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0})
    baris = po["items"][0]
    assert (await _ke_satuan_po(baris, 240, "yard", po["id"]))[0] == 2
    assert await _qty_in_po_unit(baris, {"product_id": bahan["pid"], "quantity": 240, "unit": "yard"}, po["id"]) == 2
    from services.nilai_retur_beli import harga_po
    prod = await db.products.find_one({"id": bahan["pid"]}, {"_id": 0})
    assert round(await harga_po(po, prod), 2) == 10_000   # Rp 1.200.000 per roll 120 yard: nilai retur = nilai terimanya (dulu 12.000)
    faktor = {x["unit"]: x["faktor"] for x in (await konteks(po))["items"][0]["satuan"]}
    assert round(240 * faktor["yard"], 4) == 2, faktor


async def test_revisi_isi_roll_yang_menunggu_tidak_dipakai(klien, kepala_admin, db, bahan, per_roll):  # noqa: F811
    from services.receiving_uom_service import barang_tugas
    po = await _po_roll(db, bahan)
    kini = await db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0})
    berlaku = {"items": kini["items"], "order_discount_percent": 0}
    baru = [{**kini["items"][0], "quantity_base": 200.0, "uom_trail": {**kini["items"][0]["uom_trail"], "factor": 100.0, "base_qty": 200.0}}]
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"status": "waiting_approval", "items": baru, "isi_berlaku": berlaku}})
    b = await barang_tugas({"product_id": bahan["pid"], "po_id": po["id"], "unit": "roll"})
    assert [c["factor"] for c in b["uom_conversions"]] == [120]


# ═══ PG-093, PG-094 — aturan antar satuan ════════════════════════════════════════════════════════════════════════════
@pytest.fixture
async def aturan(db):
    from services.uom_rules_service import create_rule
    a, b = uid("ikat").lower(), uid("bal").lower()
    r = await create_rule({"from_unit": a, "to_unit": b, "kind": "fixed", "factor": 12, "status": "active"}, "uji")
    yield {"id": r["id"], "dari": a, "ke": b}
    await db.uom_conversion_rules.delete_one({"id": r["id"]})


async def test_aturan_antar_satuan_dibaca_semua_dokumen(db, aturan):
    """Pesanan khusus dan pesanan penjualan memakai `to_base` dengan `load_fixed_factors`: aturannya ikut terbaca di sana."""
    from services.uom_service import load_fixed_factors, to_base
    assert to_base({"id": "x", "sku": "X", "base_unit": aturan["ke"]}, 2, aturan["dari"], await load_fixed_factors()) == 24


async def test_faktor_aturan_terkunci_bila_sudah_dipakai_dokumen(klien, kepala_admin, db, aturan):
    ubah = lambda f: klien.patch(f"/api/uom-conversions/rules/{aturan['id']}", headers=kepala_admin, json={"factor": f})  # noqa: E731
    r = await ubah(11)
    assert r.status_code == 200, r.text   # belum dipakai siapa pun
    pid = uid("prd")
    await db.products.insert_one({"id": pid, "sku": pid, "base_unit": aturan["ke"], "status": "active"})
    await db.purchase_orders.insert_one({"id": uid("po"), "status": "pending", "items": [{"product_id": pid, "unit": aturan["dari"], "quantity": 2}]})
    r = await ubah(10)
    assert r.status_code == 409 and "dipakai" in r.json()["detail"], r.text
    assert (await db.uom_conversion_rules.find_one({"id": aturan["id"]}))["factor"] == 11
    r = await klien.patch(f"/api/uom-conversions/rules/{aturan['id']}", headers=kepala_admin, json={"note": "catatan boleh"})
    assert r.status_code == 200, r.text
