"""G7-T2 butir 4 dan 8 — barang retur yang servernya mati di tengah: pecah roll cacat, surat jalan potongan baik, lepas karantina, batal
buang, nasib barang, roll hilang di jalan, dan pindah PT. Tiap titik diteruskan penyapu; menekan lagi tidak menggandakan.

Dulu pecah roll memendekkan induknya lalu melahirkan potongan satu per satu tanpa rencana yang tersimpan: mati di sela itu
menghilangkan panjang kain, dan menekannya lagi memecah roll yang sudah pendek. Versi `kill -9` + MongoDB asli:
`scripts/uji_mati/gudang_roll.py`."""
from __future__ import annotations

import importlib
import uuid

import pytest

from core_utils import now_iso

_g7t = importlib.import_module("tests_mem.test_GB_G7T_titik_mati")
mesin = _g7t.mesin
pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


async def _benih(db, *, kunci=None, roll=None, cut=None, **ret_kw):
    """Retur + satu roll karantina 120 yd berbiaya 30.000 (sudah bernilai), harga daftar 50.000."""
    t = uuid.uuid4().hex[:8]
    pid, wid, rid, sid = f"prd_{t}", f"wh_{t}", f"roll_{t}", f"sret_{t}"
    await db.products.insert_one({"id": pid, "sku": f"G7R-{t}", "name": "Kain Retur G7", "base_unit": "yard", "price": 50_000.0,
                                  "status": "active", "is_active": True, "created_at": now_iso()})
    await db.warehouses.insert_one({"id": wid, "code": wid, "name": "Gudang Retur", "roles": ["return", "storage"], "sharing_mode": "shared",
                                    "entity_ids": [], "active": True, "is_active": True, "zones": [], "created_at": now_iso()})
    await db.inventory_rolls.insert_one({
        "id": rid, "roll_no": f"R{t}", "product_id": pid, "warehouse_id": wid, "owner_entity_id": KSC, "unit": "yard",
        "status": "quarantine", "grade": "A", "length": 120.0, "length_initial": 120.0, "length_remaining": 120.0, "unit_cost": 30_000.0,
        "base_unit_cost": 30_000.0, "weight_kg": 24.0, "rfid_tag_id": None, "return_id": sid, "origin_type": "return",
        "return_intake": {"return_id": sid, "source_roll_id": rid, "state": "valued", "mode": "whole"}, "active_movement": None,
        "created_at": now_iso(), **(roll or {})})
    await db.sales_returns.insert_one({
        "id": sid, "number": f"RJ/{t}", "status": "inspected", "entity_id": KSC, "order_id": "", "order_number": "SO-UJI", "customer_id": "",
        "customer_name": "Toko Uji", "created_at": now_iso(), "items": [{
            "product_id": pid, "product_name": "Kain Retur G7", "quantity_returned": 120, "unit": "yard", "roll_ids": [rid], "roll_qtys": {rid: 120.0}}],
        **({"cutloss": [{"id": f"ctl_{t}", "product_id": pid, "roll_id": rid, "qty_base": 15, **cut}]} if cut else {}), **ret_kw})
    return {"t": t, "pid": pid, "wid": wid, "roll": rid, "ret": sid, "ctl": f"ctl_{t}"}


async def _lihat(db, c) -> dict:
    """Semua yang ditulis alurnya: roll (panjang total, biaya, mutu), mutasi, jurnal, riwayat biaya, saldo, dan dokumennya."""
    ret = await db.sales_returns.find_one({"id": c["ret"]}, {"_id": 0})
    rolls = [r async for r in db.inventory_rolls.find({"product_id": c["pid"]}, {"_id": 0})]
    ids = [r["id"] for r in rolls]
    sj = [s async for s in db.shipments.find({"return_id": c["ret"]}, {"_id": 0})]
    sumber = {"$or": [{"source_id": {"$regex": f"{c['ctl']}|{c['ret']}"}}, {"source_id": {"$in": ids}}]}
    return {
        "retur": (ret["status"], "saga_lock" in ret, bool(ret.get("quarantine_released")), ret.get("grade_impairment_total") or 0),
        "pecah": [((e.get("split") or {}).get("status"), len((e.get("split") or {}).get("pieces") or []), bool((e.get("split") or {}).get("shipment_no")))
                  for e in ret.get("cutloss") or []],
        "roll": sorted((r["status"], r["length_remaining"], r.get("grade"), r.get("unit_cost"), r["owner_entity_id"], bool(r.get("reserved_ref")),
                        "cutloss_split_lock" in r, round(r.get("weight_kg") or 0, 2), len(r.get("grade_history") or [])) for r in rolls),
        "nomor": len({r["roll_no"] for r in rolls}),
        "mutasi": sorted([(m["movement_type"], m["quantity"]) async for m in db.inventory_movements.find({"product_id": c["pid"]})]),
        "jurnal": sorted([(j["source_type"], j["total_debit"]) async for j in db.journal_entries.find(sumber)]),
        "biaya": sorted([(b["reason"], b.get("new_unit_cost", b.get("unit_cost_after"))) async for b in db.roll_cost_history.find({"roll_id": {"$in": ids}})],
                        key=str),
        "turun_nilai": sorted([(g["qty"], g["amount"]) async for g in db.return_grade_impairments.find({"return_id": c["ret"]})]),
        "saldo": sorted([(b["owner_entity_id"], b.get("available_qty") or 0, b.get("reserved_qty") or 0, b.get("on_hand_qty") or 0)
                         async for b in db.inventory_balances.find({"product_id": c["pid"]}) if b.get("on_hand_qty") or b.get("available_qty")]),
        "sj": [(s["quantity"], len(s["rolls"])) for s in sj],
        "nasib": [(f["status"], f["fate"], f.get("writeoff_gl_status") or "", f.get("impairment_amount") or 0)
                  async for f in db.return_roll_fates.find({"return_id": c["ret"]})],
        "transfer": [(x["status"], len(x.get("items") or [])) async for x in db.warehouse_transfers.find({"origin_sales_return_id": c["ret"]})],
        "pindah": len(ret.get("ownership_transfers") or []),
    }


def _jalankan(db, klien, h, mesin, siapkan, aksi):
    return _g7t._tiap_titik(db, klien, h, mesin, siapkan, aksi, lambda c: _lihat(db, c))


@pytest.mark.parametrize("perlakuan", ["bs", "dispose"])
async def test_pecah_roll_cacat_tidak_menghilangkan_panjang(klien, kepala_admin, db, mesin, perlakuan):
    """120 yd, cacat 45 sampai 60: potongan baik 45 dan 60, cacat 15. Jumlah panjangnya selalu 120 (yang dibuang tercatat keluar)."""
    await _jalankan(db, klien, kepala_admin, mesin,
                    lambda: _benih(db, cut={"defect_from": 45, "defect_to": 60, "treatment": perlakuan}),
                    lambda c: (f"/api/sales-returns/{c['ret']}/cutloss/{c['ctl']}/split", {}))


async def test_pecah_roll_yang_masih_atas_nama_pelanggan(klien, kepala_admin, db, mesin):
    """Roll sudah dipindai tiba tetapi belum masuk stok (penyelesaian Nego): masuk gudang beserta nilainya, lalu dipecah."""
    async def siapkan():
        c = await _benih(db, cut={"defect_yard": 20, "treatment": "dispose"}, status="nego_settled", roll={"status": "delivered"})
        await db.inventory_rolls.update_one({"id": c["roll"]}, {"$unset": {"return_intake": "", "return_id": ""}})
        await db.sales_returns.update_one({"id": c["ret"]}, {"$set": {f"roll_locations.{c['roll']}": {
            "stage": "received", "warehouse_id": c["wid"], "at": now_iso()}}})
        return c
    await _jalankan(db, klien, kepala_admin, mesin, siapkan, lambda c: (f"/api/sales-returns/{c['ret']}/cutloss/{c['ctl']}/split", {}))


async def test_surat_jalan_potongan_baik_satu_kali(klien, kepala_admin, db, mesin):
    async def siapkan():
        c = await _benih(db, cut={"defect_from": 45, "defect_to": 60, "treatment": "bs"})
        r = await klien.post(f"/api/sales-returns/{c['ret']}/cutloss/{c['ctl']}/split", headers=kepala_admin)
        assert r.status_code == 200, r.text
        return c
    await _jalankan(db, klien, kepala_admin, mesin, siapkan, lambda c: (f"/api/sales-returns/{c['ret']}/cutloss/{c['ctl']}/return-shipment", {}))


@pytest.mark.parametrize("aksi,mutu", [("release", "B"), ("scrap", "A")])
async def test_lepas_karantina(klien, kepala_admin, db, mesin, aksi, mutu):
    """Dilepas turun mutu A ke B: nilainya turun sekali. Dibuang: hapus nilai sekali, biaya rollnya nol."""
    await _jalankan(db, klien, kepala_admin, mesin, lambda: _benih(db, status="settled"), lambda c: (
        f"/api/sales-returns/{c['ret']}/quarantine/release", {"decisions": [{"roll_id": c["roll"], "action": aksi, "grade": mutu}], "notes": "uji"}))


async def test_batal_buang(klien, kepala_admin, db, mesin):
    async def siapkan():
        c = await _benih(db, status="settled")
        r = await klien.post(f"/api/sales-returns/{c['ret']}/quarantine/release", headers=kepala_admin, json={
            "decisions": [{"roll_id": c["roll"], "action": "scrap"}], "notes": "uji"})
        assert r.status_code == 200, r.text
        return c
    await _jalankan(db, klien, kepala_admin, mesin, siapkan, lambda c: (
        f"/api/sales-returns/{c['ret']}/reverse-writeoff", {"roll_ids": [c["roll"]], "reason": "uji batal buang"}))


async def test_pindah_pt_roll_retur(klien, kepala_admin, db, mesin):
    await _jalankan(db, klien, kepala_admin, mesin, lambda: _benih(db, status="settled", roll={"status": "available"}), lambda c: (
        f"/api/sales-returns/{c['ret']}/rolls/{c['roll']}/transfer-ownership", {"dest_entity_id": "ent_kanda", "notes": "uji"}))


async def test_kirim_balik_roll_ditolak_satu_surat(klien, kepala_admin, db, mesin):
    async def siapkan():
        c = await _benih(db, status="settled", roll={"status": "delivered"})
        await db.sales_returns.update_one({"id": c["ret"]}, {"$set": {
            f"roll_outcomes.{c['roll']}": {"outcome": "tolak", "back_pending": True, "qty_back": 120.0},
            f"roll_locations.{c['roll']}": {"stage": "received", "warehouse_id": c["wid"], "at": now_iso()}}})
        return c
    await _jalankan(db, klien, kepala_admin, mesin, siapkan, lambda c: (
        f"/api/sales-returns/{c['ret']}/roll-settlement/back-shipment", {"roll_ids": [c["roll"]]}))


async def test_roll_hilang_di_jalan_satu_jurnal(klien, kepala_admin, db, mesin):
    """Ditandai hilang: nilai dalam perjalanannya dihapus sekali dan tahap barang returnya ikut maju."""
    async def siapkan():
        c = await _benih(db, status="credit_settled", flow="qc2", roll={"status": "delivered"})
        await db.inventory_rolls.update_one({"id": c["roll"]}, {"$unset": {"return_intake": ""}})
        await db.sales_returns.update_one({"id": c["ret"]}, {"$set": {f"roll_locations.{c['roll']}": {"stage": "with_holder", "holder": {"type": "ekspedisi", "name": "Uji"}, "at": now_iso()}}})
        await db.return_transit_values.insert_one({
            "id": f"{c['ret']}:{c['roll']}", "return_id": c["ret"], "return_number": f"RJ/{c['t']}", "roll_id": c["roll"], "roll_no": f"R{c['t']}",
            "entity_id": KSC, "qty": 120.0, "value": 3_600_000.0, "unit_cost": 30_000.0, "status": "open", "created_at": now_iso()})
        return c

    async def lihat(c):
        t = await db.return_transit_values.find_one({"return_id": c["ret"]})
        ret = await db.sales_returns.find_one({"id": c["ret"]})
        return (t["status"], t.get("loss_gl_status"), "saga_lock" in ret, ret.get("goods_stage"),
                ret["roll_locations"][c["roll"]]["stage"], await db.journal_entries.count_documents({"source_id": t["id"]}))
    await _g7t._tiap_titik(db, klien, kepala_admin, mesin, siapkan, lambda c: (
        f"/api/sales-returns/{c['ret']}/qc2/rolls/{c['roll']}/lost", {"reason": "hilang di ekspedisi"}), lihat)


NASIB = {
    "stok": {"grade_after": "B", "actual_qty": 118.0, "qc2": {"fate": "stok", "cause": "pengiriman"}},
    "buang": {"grade_after": "BS", "actual_qty": 120.0, "qc2": {"fate": "buang", "cause": "tidak_diketahui"}},
    "potong": {"grade_after": "A", "actual_qty": 120.0, "qc2": {
        "fate": "potong", "cut_from": 40.0, "cut_to": 48.0, "cut_treatment": "bs", "cause": "pengiriman"}},
}


@pytest.mark.parametrize("nasib", list(NASIB))
async def test_nasib_barang(klien, kepala_admin, db, mesin, nasib):
    async def siapkan():
        c = await _benih(db, status="credit_settled", flow="qc2")
        await db.inspections.insert_one({"id": f"insp_{c['t']}", "kind": "return_customer", "ref_doc_id": c["ret"], "created_at": now_iso(),
                                         "lines": [{"id": f"ln_{c['t']}", "roll_id": c["roll"], "roll_no": f"R{c['t']}", **NASIB[nasib]}]})
        return c
    await _jalankan(db, klien, kepala_admin, mesin, siapkan, lambda c: (f"/api/sales-returns/{c['ret']}/qc2/rolls/{c['roll']}/fate",
                                                                            {"alasan": "Lapuk semua, tidak layak jual"} if nasib == "buang" else {}))      # PP-06, PG-450
