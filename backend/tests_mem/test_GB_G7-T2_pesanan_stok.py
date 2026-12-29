"""G7-T2 butir 8 — sisa aksi yang memindahkan barang tanpa niat: lepas cadangan pesanan, pesanan kedaluwarsa, tugas ambil, hasil
produksi, pendaftaran stok awal, dan potong contoh. Mati di titik mana pun diteruskan penyapu; menekan lagi tidak menggandakan.

Dulu roll sudah lepas tetapi pesanannya masih "dipesan"; tugas ambil hanya lahir sebagian dan sisanya tidak pernah lahir; bahan
produksi sudah berkurang tanpa hasilnya; potongan contoh sudah lahir tanpa tercatat di pesanannya."""
from __future__ import annotations

import importlib
import types
import uuid

import pytest

from core_utils import now_iso

_g7t = importlib.import_module("tests_mem.test_GB_G7T_titik_mati")
mesin, dunia, toko = _g7t.mesin, _g7t.dunia, _g7t.toko
pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


def _jalankan(db, klien, h, mesin, siapkan, aksi, lihat):
    return _g7t._tiap_titik(db, klien, h, mesin, siapkan, aksi, lihat)


async def _produk(db, pid, **lain):
    await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": f"Kain {pid}", "base_unit": "yard", "price": 50_000.0, "status": "active",
                                  "harga_pokok": 10_000.0, "is_active": True, "lifecycle": "produksi", "created_at": now_iso(), **lain})


async def _gudang(db, *ids):
    for w in ids:
        await db.warehouses.insert_one({"id": w, "code": w, "name": w, "roles": ["storage"], "sharing_mode": "shared", "entity_ids": [],
                                        "active": True, "is_active": True, "zones": [], "created_at": now_iso()})


async def _rolls(db, pid, wid, panjang, **lain):
    from services.roll_service import rebuild_balance
    out = [{"id": f"r{i}_{pid}", "roll_no": f"R{i}{pid}".upper(), "product_id": pid, "warehouse_id": wid, "owner_entity_id": KSC, "unit": "yard",
            "status": "available", "grade": "A", "length": p, "length_initial": p, "length_remaining": p, "unit_cost": 10_000.0,
            "base_unit_cost": 10_000.0, "weight_kg": p / 5, "rfid_tag_id": None, "active_movement": None, "reserved_ref": None, "lot": "L1",
            "created_at": f"2026-12-0{i + 1}T00:00:00+00:00", **lain} for i, p in enumerate(panjang)]
    await db.inventory_rolls.insert_many([dict(r) for r in out])
    await rebuild_balance(pid, wid, KSC)
    return [r["id"] for r in out]


async def _stok(db, pid):
    """Semua roll, saldo, dan mutasi satu barang."""
    ids = [r["id"] async for r in db.inventory_rolls.find({"product_id": pid})]
    return {
        "roll": sorted([(r["status"], r["length_remaining"], r["length_initial"], bool(r.get("reserved_ref")), r.get("unit_cost") or 0, bool(r.get("lot")),
                         round(r.get("weight_kg") or 0, 2), len(r.get("belah_tertunda") or [])) async for r in db.inventory_rolls.find({"product_id": pid})]),
        "saldo": sorted([(b.get("available_qty") or 0, b.get("reserved_qty") or 0, b.get("on_hand_qty") or 0) async for b in db.inventory_balances.find(
            {"product_id": pid}) if b.get("on_hand_qty") or b.get("available_qty")]),
        "mutasi": sorted([(m["movement_type"], m.get("quantity") or 0, m["roll_id"] in ids) async for m in db.inventory_movements.find(
            {"product_id": pid, "reversed": {"$ne": True}, "movement_type": {"$ne": "production_consume_reversal"}})]),
    }


# ── pesanan: lepas cadangan dan kedaluwarsa ─────────────────────────────────────────────────────
@pytest.fixture
def pesanan(klien, kepala_admin, db, toko):
    async def siapkan(**kolom):
        pid = f"prd_{uuid.uuid4().hex[:8]}"
        await _produk(db, pid, base_unit="meter", price=10_000)
        await _rolls(db, pid, "wh_g7tm", (60.0, 40.0), unit="meter")
        r = await klien.post("/api/sales-orders", headers=kepala_admin, json={**_g7t._badan(toko), "items": [
            {"product_id": pid, "quantity": 100, "unit": "meter"}]})
        assert r.status_code == 200, r.text
        so = r.json()
        if kolom:
            await db.sales_orders.update_one({"id": so["id"]}, {"$set": kolom})
        return {"so": so["id"], "pid": pid}
    return siapkan


async def _lihat_pesanan(db, c):
    so = await db.sales_orders.find_one({"id": c["so"]}, {"_id": 0})
    return {"pesanan": (so["status"], so.get("stage"), so.get("sub_status"), len(so["allocations"]), "saga_lock" in so,
                        sorted(p.get("status") or "" for p in so.get("pending_approvals") or [])),
            "titipan": [(d.get("amount"), d.get("status")) async for d in db.customer_deposits.find({"source_order_id": c["so"]})],
            "permintaan": (so.get("cancel_request") or {}).get("status"), **await _stok(db, c["pid"])}


async def test_lepas_cadangan_pesanan(klien, kepala_admin, db, pesanan, mesin):
    await _jalankan(db, klien, kepala_admin, mesin, pesanan, lambda c: (
        f"/api/sales-orders/{c['so']}/items/semua/release-rolls", {"roll_ids": [], "reason": "toko menunda"}),
                    lambda c: _lihat_pesanan(db, c))


async def test_pesanan_kedaluwarsa(db, klien, kepala_admin, pesanan, mesin):
    """Penyapu kedaluwarsa bukan layar, jadi "menekan" di sini = putaran penyapu berikutnya."""
    from services import inventory_service as inv

    async def siapkan():
        return await pesanan(reservation_expires_at="2026-01-01T00:00:00+00:00", status="reserved", cancel_request={
            "id": uuid.uuid4().hex, "status": "pending", "reason": "toko ragu", "requested_by": "Sales"})

    async def putaran(*_a, **_k):
        await inv.expire_old_reservations()
        return types.SimpleNamespace(status_code=200, text="")
    await _jalankan(db, types.SimpleNamespace(post=putaran), kepala_admin, mesin, siapkan,
                    lambda c: ("/api/scheduler/jobs/reservation_expiry/run", {}), lambda c: _lihat_pesanan(db, c))


# ── tugas ambil ───────────────────────────────────────────────────────────────────────────────────────
async def test_tugas_ambil_semua_alokasi(klien, kepala_admin, db, mesin):
    """Dua alokasi di dua gudang dan satu baris contoh: tiga tugas, tidak kurang dan tidak kembar."""
    async def siapkan():
        t = uuid.uuid4().hex[:8]
        pid, w1, w2, so = f"prd_{t}", f"wa_{t}", f"wb_{t}", f"so_{t}"
        await _produk(db, pid)
        await _gudang(db, w1, w2)
        ref = {"status": "committed", "reserved_ref": {"type": "sales_order", "id": so}}
        alok = [{"id": f"al{i}_{t}", "product_id": pid, "warehouse_id": w, "quantity": 50, "roll_ids": await _rolls(db, f"{pid}", w, (50.0,), **ref, **{
            "id": f"r{i}_{t}", "roll_no": f"T{i}{t}".upper()})} for i, w in enumerate((w1, w2))]
        await db.sales_orders.insert_one({
            "id": so, "number": f"SO/{t}", "entity_id": KSC, "customer_id": "cus_x", "customer_name": "Toko", "status": "confirmed", "has_sample": True,
            "items": [{"product_id": pid, "quantity": 100, "unit": "yard", "base_quantity": 100, "base_unit": "yard"},
                      {"product_id": pid, "quantity": 2, "unit": "yard", "base_quantity": 2, "base_unit": "yard", "is_sample": True,
                       "suggested_warehouse_id": w1}],
            "allocations": alok, "backorders": [], "created_at": now_iso()})
        return so

    async def lihat(so):
        d = await db.sales_orders.find_one({"id": so}, {"_id": 0})
        return ("saga_lock" in d, d["status"], (d.get("fulfillment") or {}).get("total_qty"), len(d.get("refs") or d.get("doc_refs") or []),
                sorted([(x["quantity"], x.get("task_subtype") or "", x["status"], x.get("allocation_id") is None, len(x.get("refs") or x.get("doc_refs") or []))
                        async for x in db.wms_tasks.find({"order_id": so})]))
    async def lahir(alamat, **_k):
        """Tidak ada tombolnya: dipanggil penyapu syarat bayar, pesanan khusus, dan pesanan contoh."""
        from services import pegangan
        from services.fulfillment_status import lahirkan_tugas
        with pegangan.lingkup():
            await lahirkan_tugas(alamat, {"id": "u", "name": "Uji"})
        return types.SimpleNamespace(status_code=200, text="")
    await _jalankan(db, types.SimpleNamespace(post=lahir), kepala_admin, mesin, siapkan, lambda c: (c, {}), lihat)


# ── hasil produksi ────────────────────────────────────────────────────────────────────────────────────
async def test_hasil_produksi(klien, kepala_admin, db, mesin):
    """Bahan 60 dari roll 50 + 30, hasil 60 dengan ongkos 1.000 per yard: satu roll hasil, satu jurnal, bahan tepat 60."""
    async def siapkan():
        t = uuid.uuid4().hex[:8]
        c = {"bahan": f"bhn_{t}", "hasil": f"jdi_{t}", "wo": f"wo_{t}"}
        await _gudang(db, f"wh_{t}")
        for p in (c["bahan"], c["hasil"]):
            await _produk(db, p)
        await _rolls(db, c["bahan"], f"wh_{t}", (50.0, 30.0))
        await db.mfg_work_orders.insert_one({
            "id": c["wo"], "wo_number": f"WO/{t}", "entity_id": KSC, "warehouse_id": f"wh_{t}", "status": "released", "planned_qty": 60,
            "output_product_id": c["hasil"], "output_name": "Kain jadi", "overhead_per_unit": 1_000, "bom_components": [
                {"material_product_id": c["bahan"], "sku": "BHN", "name": "Bahan", "unit": "yard", "qty_per_unit": 1}], "created_at": now_iso()})
        return c

    async def lihat(c):
        w = await db.mfg_work_orders.find_one({"id": c["wo"]}, {"_id": 0})
        return {"wo": (w["status"], "saga_lock" in w, w.get("material_cost"), w.get("total_cost"), len(w.get("produced_roll_ids") or []),
                       bool(w.get("output_lot_number")), bool(w.get("je_id"))),
                "jurnal": [j["total_debit"] async for j in db.journal_entries.find({"source_id": c["wo"]})],
                "lot": await db.lots.count_documents({"product_id": c["hasil"]}),
                "bahan": await _stok(db, c["bahan"]), "hasil": await _stok(db, c["hasil"])}
    await _jalankan(db, klien, kepala_admin, mesin, siapkan, lambda c: (f"/api/production/work-orders/{c['wo']}/complete", {}), lihat)


# ── pendaftaran stok awal ─────────────────────────────────────────────────────────────────────────────
async def test_pendaftaran_stok_awal(klien, kepala_admin, db, mesin, monkeypatch):
    """Satu roll baru, satu roll lama dipakai lagi (50 menjadi 45, tagnya diganti), satu roll lama hilang beserta tagnya."""
    from services import config_resolver, stock_count_roll_service
    from services import initial_registration_approve as ira
    monkeypatch.setattr(stock_count_roll_service, "LEASE_TTL", 0)   # aslinya 2 menit, penyapu baru jalan sesudah 10
    await config_resolver.set_value("registration.finance_approval", False, scope_type="global", scope_id="", reason="uji G7-T2", actor="uji")

    async def siapkan():
        t = uuid.uuid4().hex[:8]
        pid, wid, sid = f"prd_{t}", f"wh_{t}", f"reg_{t}"
        await _produk(db, pid)
        await _gudang(db, wid)
        lama, _ = await _rolls(db, pid, wid, (50.0, 30.0), bin_id="bin_a", bin_code="A1")
        for i, r in enumerate((lama, _)):
            tag = {"id": f"tag{i}_{t}", "epc": f"E1{i}{t}".upper().ljust(24, "0"), "roll_id": r, "status": "active", "owner_entity_id": KSC}
            await db.rfid_tags.insert_one(tag)
            await db.inventory_rolls.update_one({"id": r}, {"$set": {"rfid_tag_id": tag["id"], "rfid_epc": tag["epc"], "tracking_mode": "rfid"}})
        await db.cycle_count_sessions.insert_one({
            "id": sid, "number": sid, "name": sid, "warehouse_id": wid, "entity_id": KSC, "mode": "registration", "kind": "initial_registration",
            "status": "pending_approval", "created_at": now_iso(), "registration": {"bin_ids": ["bin_a"], "started_at": "2026-12-20T00:00:00+00:00"},
            "freeze": {"active": True}})
        await db[ira.LINES].insert_many([{
            "id": f"ln{i}_{t}", "session_id": sid, "status": "draft", "product_id": pid, "owner_entity_id": KSC, "bin_id": "bin_a", "bin_code": "A1",
            "epc": f"E2{i}{t}".upper().ljust(24, "0"), "epc_display": "E", "lot": "", "grade": "A", **x}
            for i, x in enumerate(({"qty": 40}, {"qty": 45, "matched_roll_id": lama}))])
        return {"sid": sid, "pid": pid}

    async def lihat(c):
        s = await db.cycle_count_sessions.find_one({"id": c["sid"]}, {"_id": 0})
        ids = [r["id"] async for r in db.inventory_rolls.find({"product_id": c["pid"]})]
        return {"sesi": (s["status"], "saga_lock" in s, bool((s.get("freeze") or {}).get("active")), [
            (g["status"], g["value"], g["new_rolls"], g["reused_rolls"], g["written_off"]) for g in ((s["registration"].get("groups") or {}).values())]),
                "baris": sorted([x["status"] async for x in db[ira.LINES].find({"session_id": c["sid"]})]),
                "tag": sorted([(x["status"], bool(await db.inventory_rolls.find_one({"id": x["roll_id"], "rfid_tag_id": x["id"], "rfid_epc": x["epc"]})))
                               async for x in db.rfid_tags.find({"roll_id": {"$in": ids}})]),
                "jurnal": [j["total_debit"] async for j in db.journal_entries.find({"source_id": {"$regex": f"^{c['sid']}"}})], **await _stok(db, c["pid"])}
    await _jalankan(db, klien, kepala_admin, mesin, siapkan, lambda c: (
        f"/api/registration/sessions/{c['sid']}/approve", {"reason": "uji pendaftaran", "zero_cost_reason": "uji biaya", "group_keys": []}), lihat)


# ── potong contoh ─────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("panjang", [2.0, 3.0], ids=["sesuai permintaan", "lebih panjang"])
async def test_potong_contoh(klien, kepala_admin, db, mesin, panjang):
    """Permintaan 2 yard dari roll 50: satu potongan, satu alokasi; bila yang dipotong 3 yard, nilai pesanannya ikut sekali."""
    async def siapkan():
        t = uuid.uuid4().hex[:8]
        c = {"pid": f"prd_{t}", "so": f"so_{t}", "tugas": f"wms_{t}"}
        await _produk(db, c["pid"])
        await _gudang(db, f"wh_{t}")
        [c["roll"]] = await _rolls(db, c["pid"], f"wh_{t}", (50.0,))
        await db.sales_orders.insert_one({
            "id": c["so"], "number": f"SO/{t}", "entity_id": KSC, "customer_id": "cus_x", "customer_name": "Toko", "status": "confirmed", "has_sample": True,
            "sample_billing": "paid", "sample_payment_status": "approved", "sample_payment_approved_amount": 100_000, "tax_override": "non_ppn",
            "items": [{"product_id": c["pid"], "quantity": 2, "unit": "yard", "base_quantity": 2, "base_unit": "yard", "is_sample": True, "price": 50_000.0,
                       "unit_price": 50_000.0, "subtotal": 100_000.0}], "total_amount": 100_000.0, "grand_total": 100_000.0,
            "allocations": [], "backorders": [], "timeline": [], "pending_approvals": [], "payments": [], "created_at": now_iso()})
        await db.wms_tasks.insert_one({
            "id": c["tugas"], "flow_type": "outbound", "source_type": "sales_order", "task_subtype": "sample_cut", "status": "created", "order_id": c["so"],
            "order_number": f"SO/{t}", "product_id": c["pid"], "quantity": 2, "picked_qty": 0.0, "shipped_qty": 0.0, "unit": "yard", "entity_id": KSC,
            "warehouse_id": f"wh_{t}", "scan_log": [], "created_at": now_iso()})
        return c

    async def lihat(c):
        so, tugas = await db.sales_orders.find_one({"id": c["so"]}, {"_id": 0}), await db.wms_tasks.find_one({"id": c["tugas"]}, {"_id": 0})
        b = so["items"][0]
        return {"pesanan": (so["status"], so["grand_total"], b["quantity"], b.get("reserved_qty"), b.get("sample_cut_status"), len(so["allocations"]),
                            len([e for e in so["timeline"] if e.get("event") == "qty_adjusted"]), so["sample_payment_status"],
                            len(so.get("sample_payment_adjustments") or []), len(so["pending_approvals"])),
                "tugas": (tugas["status"], "saga_lock" in tugas, tugas["picked_qty"], bool(tugas.get("roll_id")), len(tugas["scan_log"]),
                          tugas.get("allocation_id") in [a["id"] for a in so["allocations"]]), **await _stok(db, c["pid"])}
    await _jalankan(db, klien, kepala_admin, mesin, siapkan, lambda c: (
        f"/api/outbound/tasks/{c['tugas']}/cut-sample", {"roll_id": c["roll"], "actual_length": panjang}), lihat)
