"""G1-H × G7-T — server mati di tengah realisasi atau keputusan QC: pesanan khususnya ikut diteruskan, tepat sekali.

Tiap titik tulis dimatikan bergantian (`_tiap_titik` milik G7-T). Hasil akhirnya wajib sama dengan yang tidak mati atau belum
terjadi sama sekali: PO tertaut ke semua pesanannya, alasan pemasok lain tidak hilang dan tidak tercatat dua kali, biaya
mengikuti PO, dan pesanan yang barangnya lulus QC tidak tertinggal "Dalam produksi"."""
import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, pesanan, tanpa_rujukan_roll, uid
from test_BTP4_tutup_sisa import siap  # noqa: F401
from test_GB_G1H_ganti_ke_beli import _kontrak_beli, _setujui, d  # noqa: F401
from test_GB_G1H_jalur_biaya import _pemasok
from test_GB_G1H_siap_semua_barang import _dua_barang
from test_GB_G1H_tutup_sisa import _od
from test_GB_G7T_titik_mati import _tiap_titik, mesin  # noqa: F401

pytestmark = pytest.mark.anyio
ALASAN = "pemenang kehabisan benang"


@pytest.fixture(autouse=True)
def _tanpa_roll(monkeypatch):
    tanpa_rujukan_roll(monkeypatch)


async def _beli(db, d):
    """Pesanan khusus satu barang yang pemenangnya pemasok (Rp40.000/yard), sudah menjadi pesanan penjualan; PR-nya disetujui,
    menunggu PO."""
    from services import special_order_fulfillment as ful
    w, so = await _pemasok(db, d), uid("so")
    od = await pesanan(db, d, w, harga=50000, so=so)
    await db.sales_orders.insert_one({"id": so, "number": so, "entity_id": KSC, "status": "waiting_stock", "created_at": now_iso(), "items": [
        {"product_id": w["v"], "quantity": 100, "unit": "yard", "price": 50000, "special_order_price": True, "cost_price": 40000, "unit_cost": 40000}]})
    await db.md_samples.update_one({"id": od["sample_ids"][0]}, {"$set": {"decision.partner_kind": "supplier"}})
    p = await ful.ensure_pr(od, (await ful.needs(od))[0], "purchase", {"name": "Uji"}, d["wh"], est_price=36000)
    await _setujui(db, p["id"])
    return {"od": od, "pr": p["id"], "key": od["items"][0]["id"]}


async def _biaya(db, od):
    """Biaya di harga terkunci, harga pokok SKU, dan baris pesanan penjualan."""
    baris = (await db.sales_orders.find_one({"id": od["linked_sales_order_id"]}))["items"][0]
    return [od["pricing"]["cost_price"], (await db.products.find_one({"id": od["linked_product_id"]})).get("harga_pokok"), baris["cost_price"], baris["unit_cost"]]


async def _lihat_pr(db, c):
    pos = await db.purchase_orders.find({"pr_ids": {"$in": [x["pr"] for x in c]}}, {"_id": 0}).to_list(None)
    ids, semua = [p["id"] for p in pos], [x["od"]["id"] for x in c]
    hasil = [len(pos), [sorted(semua.index(o) for o in p.get("special_order_ids") or []) for p in pos], [i["price"] for p in pos for i in p["items"]],
             await db.wms_tasks.count_documents({"po_id": {"$in": ids}})]
    for x in c:
        pr, od = await db.purchase_requisitions.find_one({"id": x["pr"]}), await _od(db, x["od"])
        st = (od.get("fulfillment") or {}).get(x["key"]) or {}
        lain = next((k["supplier_deviation"] for k in st.get("docs") or [] if k.get("supplier_deviation")), {})
        hasil.append((
            pr["status"], "saga_lock" in pr, [(i.get("realized_qty") or 0, [r["ref_id"] in ids for r in i.get("realizations") or []]) for i in pr["items"]],
            od["status"], [(k["id"] in ids, k["quantity"]) for k in st.get("docs") or []], od.get("linked_po_id") in ids, lain.get("reason"),
            sum("bukan pemenang" in (h.get("note") or "") for h in od["status_history"]), sum("→ PO" in (h.get("note") or "") for h in od["status_history"]),
            sum("harga beli" in (h.get("note") or "") for h in od["status_history"]), await _biaya(db, od)))
    return hasil


async def test_po_gabungan_dua_pesanan_dari_halaman_pr(klien, kepala_admin, db, d, mesin):
    async def siapkan():
        c = [await _beli(db, d), await _beli(db, d)]
        for x in c:
            await _kontrak_beli(db, d, x["od"]["linked_product_id"], 36000, d["sup2"])
        return c
    utuh = {}

    async def lihat(c):
        utuh["akhir"] = await _lihat_pr(db, c)
        return utuh["akhir"]
    await _tiap_titik(db, klien, kepala_admin, mesin, siapkan, lambda c: ("/api/purchase-requisitions/realize-many", {
        "pr_refs": [{"pr_id": x["pr"]} for x in c], "supplier_id": d["sup2"], "supplier_reason": ALASAN}), lihat)
    n, tautan, harga, _tugas, *per_pesanan = utuh["akhir"]
    assert (n, tautan, harga) == (1, [[0, 1]], [36000, 36000])
    for _st, _kunci, _baris, status, dok, utama, alasan, menyimpang, tercatat, berubah, biaya in per_pesanan:
        assert (status, dok, utama, alasan, menyimpang, tercatat, berubah) == ("in_production", [(True, 100)], True, ALASAN, 1, 1, 1)
        assert biaya == [36000] * 4


async def test_po_dari_tombol_di_pesanan_memakai_harga_pemenang(klien, kepala_admin, db, d, mesin):
    """Perkiraan di PR Rp36.000, kontrak pemenang Rp40.000: PO yang prosesnya mati tetap berharga kontrak pemenangnya."""
    async def siapkan():
        x = await _beli(db, d)
        await db.supplier_contracts.update_many({"product_id": x["od"]["linked_product_id"]}, {"$set": {"contract_type": "sample"}})
        return x

    async def lihat(c):
        await db.special_orders.update_one({"id": c["od"]["id"]}, {"$unset": {"fulfillment_locks": ""}})   # aslinya kedaluwarsa sendiri
        return await _lihat_pr(db, [c])
    hasil = {}

    async def simpan(c):
        hasil["x"] = await lihat(c)
        return hasil["x"]
    await _tiap_titik(db, klien, kepala_admin, mesin, siapkan, lambda c: (
        f"/api/special-orders/{c['od']['id']}/fulfillment/{c['key']}/realize", {"warehouse_id": d["wh"]}), simpan)
    assert hasil["x"][:3] == [1, [[0]], [40000]]


async def test_tautkan_po_diulang_tidak_menggandakan(klien, kepala_admin, db, d):
    from services import special_order_beli as beli
    x = await _beli(db, d)
    r = await klien.post("/api/purchase-requisitions/realize-many", headers=kepala_admin,
                         json={"pr_refs": [{"pr_id": x['pr']}], "supplier_id": d["sup2"], "warehouse_id": d["wh"], "supplier_reason": ALASAN})
    assert r.status_code == 200 and any("bukan pemenang" in w for w in r.json()["warnings"]), r.text
    sebelum = await _lihat_pr(db, [x])
    riwayat = len((await _od(db, x["od"]))["status_history"])
    po = await db.purchase_orders.find_one({"id": r.json()["po"]["id"]}, {"_id": 0})
    ulang = await beli.tautkan_po(po, ALASAN, {"name": "Uji", "email": ""})
    assert sorted(ulang) == sorted(r.json()["warnings"])
    assert await _lihat_pr(db, [x]) == sebelum and len((await _od(db, x["od"]))["status_history"]) == riwayat


async def _qc(db, siap, *, tolak=0.0):
    """Barang kedua pesanan sudah dicadangkan; barang pertama 100 m diterima dan menunggu keputusan QC."""
    od, a, _b = await _dua_barang(db, cadangan={1: 60.0})
    did, tid, roll = uid("po"), uid("wt"), uid("roll")
    await db.wms_tasks.insert_one({"id": tid, "flow_type": "inbound", "po_id": did, "po_number": did, "product_id": a[1], "warehouse_id": siap["wid"], "entity_id": KSC,
                                   "quantity": 100.0, "received_qty": 100.0, "unit": "meter", "status": "qc_pending", "qc_plan": {"mode": "none"}, "created_at": now_iso()})
    await db.inventory_rolls.insert_one({"id": roll, "roll_no": roll, "product_id": a[1], "warehouse_id": siap["wid"], "owner_entity_id": KSC, "qc_task_id": tid,
                                         "status": "quarantine", "length_remaining": 100.0, "length_initial": 100.0, "unit": "meter", "lot": "L1", "grade": "A",
                                         "active_movement": None, "created_at": now_iso()})
    await db.purchase_orders.insert_one({"id": did, "po_number": did, "entity_id": KSC, "status": "completed", "supplier_id": "sup_x", "supplier_name": "Pemasok",
                                         "special_order_id": od["id"], "special_order_item_key": a[0], "created_at": now_iso(),
                                         "items": [{"product_id": a[1], "quantity": 100.0, "unit": "meter", "received_qty": 100.0, "price": 1000}]})
    return {"od": od, "t": tid, "pid": a[1]}


@pytest.mark.parametrize("tolak, status", [(0, "ready"), (40, "in_production")])
async def test_keputusan_qc_menandai_siap(klien, kepala_admin, db, siap, mesin, tolak, status):  # noqa: F811
    """Yang ditolak QC tidak ikut dihitung tersedia, juga saat pesanannya dinilai di tengah keputusan."""
    async def siapkan():
        return await _qc(db, siap)

    async def lihat(c):
        t, od = await db.wms_tasks.find_one({"id": c["t"]}), await _od(db, c["od"])
        roll = await db.inventory_rolls.find({"product_id": c["pid"]}).to_list(None)
        return (t["status"], "saga_lock" in t, t.get("qc_reject_qty") or 0, len(t.get("qc_decisions") or []), od["status"],
                sum(h.get("status") == "ready" for h in od["status_history"]), sorted((r["status"], r["length_remaining"]) for r in roll))
    hasil = {}

    async def simpan(c):
        hasil["x"] = await lihat(c)
        return hasil["x"]
    await _tiap_titik(db, klien, kepala_admin, mesin, siapkan, lambda c: (f"/api/inbound/tasks/{c['t']}/qc-decision", {
        "accept_qty": 100 - tolak, "reject_qty": tolak, "reject_disposition": "damaged", "reason": "Rusak basah" if tolak else "", "accept_grade": "A"}), simpan)
    assert hasil["x"][0] == "completed" and hasil["x"][4] == status
