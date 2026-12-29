"""Pembantu fixture topik BS kiloan (BSK). Fungsi biasa, bukan fixture; dipakai bersama tugas BSK berikutnya
(jangan disalin ke berkas uji). Semua fungsi menulis langsung ke `db` aplikasi uji yang sedang aktif.
"""
import uuid
from contextlib import contextmanager
from typing import Any, Dict, List, Tuple

from core_utils import now_iso

#: Tanggal "hari ini" uji BSK — disuntik ke fungsi yang membaca tanggal (`hari_ini`), tidak bergantung jam sungguhan.
HARI = "2026-12-15"
PERIODE = HARI[:7]


def uid(awalan: str) -> str:
    return f"{awalan}_bsk_{uuid.uuid4().hex[:8]}"


async def gudang(db, ent: str) -> str:
    """Gudang uji satu per PT (dibuat sekali, dipakai ulang)."""
    wid = f"wh_bsk_{ent}"
    if not await db.warehouses.find_one({"id": wid}):
        await db.warehouses.insert_one({"id": wid, "name": f"Gudang Uji BSK {ent}", "entity_id": ent,
                                        "is_active": True, "created_at": now_iso()})
    return wid


async def produk(db, nama: str, base_unit: str = "yard", grade: str = "A", bs_kiloan: bool = False) -> str:
    """Produk uji; `bs_kiloan=True` → jenis BS kiloan (spec §6.3: satuan kg, grade BS, tahap sisa)."""
    pid = uid("prd")
    doc: Dict[str, Any] = {"id": pid, "name": nama, "sku": f"SKU-{pid}", "base_unit": base_unit, "grade": grade,
                           "harga_pokok": 0, "price": 0, "is_active": True, "created_at": now_iso()}
    if bs_kiloan:
        doc.update({"bs_kiloan": True, "stage": "remnant", "lifecycle": "produksi", "category": "BS Kiloan"})
    await db.products.insert_one(doc)
    return pid


async def roll(db, ent: str, grade: str = "A", length: float = 100.0, unit_cost: Any = 20_000.0,
               status: str = "available", unit: str = "yard", product_id: str = "", **lain: Any) -> Dict[str, Any]:
    """Roll uji milik PT `ent` (sisa = panjang awal, `base_unit_cost` = `unit_cost` kecuali diberi lewat `lain`)."""
    rid = uid("roll")
    pid = product_id or await produk(db, f"Kain Uji BSK {rid[-4:]}", unit, grade)
    doc: Dict[str, Any] = {
        "id": rid, "roll_no": f"BSK-{rid[-8:].upper()}", "product_id": pid, "warehouse_id": await gudang(db, ent),
        "owner_entity_id": ent, "entity_id": ent, "unit": unit, "status": status, "length": length,
        "length_initial": length, "length_remaining": length, "unit_cost": unit_cost, "base_unit_cost": unit_cost,
        "grade": grade, "lot": f"LOT-{rid[-6:]}", "created_at": now_iso()}
    doc.update(lain)
    await db.inventory_rolls.insert_one(dict(doc))
    return doc


# ── BSK-T5 — kedatangan barang (GRN) PO lewat API ────────────────────────────────────────────────────────────────────
async def pemasok(db, ent: str) -> str:
    sid = uid("sup")
    await db.suppliers.insert_one({"id": sid, "code": sid[-8:].upper(), "name": f"Pemasok Uji BSK {sid[-4:]}",
                                   "entity_id": ent, "status": "active", "is_active": True, "created_at": now_iso()})
    return sid


async def grn_api(klien, h: Dict[str, str], db, buat: Dict[str, Any], baris: Dict[str, Any],
                  rolls: List[Dict[str, Any]], dn: str) -> Dict[str, Any]:
    """Kedatangan barang lewat API sampai `reconcile`: buat (`buat` = isi `POST /goods-receipts`) → isi manual →
    kepala SJ `dn` → satu baris (`baris` = isi `POST …/lines` tanpa versi) → mulai hitung → roll dihitung `rolls` (isi
    `POST …/lines/1/rolls` tanpa versi) → selesai hitung. → `{grn, roll_ids}` (urut hitung)."""
    async def _ok(r):
        assert r.status_code == 200, r.text
        return r.json()
    g = await _ok(await klien.post("/api/goods-receipts", headers=h, json=buat))
    url = f"/api/goods-receipts/{g['id']}"
    g = await _ok(await klien.post(f"{url}/manual-entry", headers=h, json={"expected_version": g["version"]}))
    g = await _ok(await klien.patch(f"{url}/dn", headers=h, json={"expected_version": g["version"], "number": dn,
                                                                  "date": HARI}))
    g = await _ok(await klien.post(f"{url}/lines", headers=h, json={"expected_version": g["version"], **baris}))
    g = await _ok(await klien.post(f"{url}/start-count", headers=h, json={"expected_version": g["version"]}))
    ids = []
    for isi in rolls:
        res = await _ok(await klien.post(f"{url}/lines/1/rolls", headers=h,
                                         json={**isi, "expected_version": g["version"]}))
        g = res["grn"]
        ids.append(res["roll"]["id"])
    await _ok(await klien.post(f"{url}/finish-count", headers=h, json={"expected_version": g["version"]}))
    return {"grn": await db.goods_receipts.find_one({"id": g["id"]}, {"_id": 0}), "roll_ids": ids}


async def grn_po(klien, h: Dict[str, str], db, ent: str, rolls: List[Tuple[float, str]],
                 harga: float = 20_000.0) -> Dict[str, Any]:
    """PO satu baris (satuan yard, `harga`/yd, non-PPN) + tugas terima, lalu GRN lewat API sampai `reconcile`
    (`grn_api`): satu baris SJ ber-target tugas PO (qty SJ = Σ panjang, jumlah roll = len(rolls)), roll dihitung
    `rolls` = [(panjang yd, grade)] berurutan. → `{grn, po, task_id, rolls}` (`rolls` = dokumen roll urut hitung,
    status `receiving`)."""
    wid, sid = await gudang(db, ent), await pemasok(db, ent)
    pid = await produk(db, f"Kain PO BSK {uid('x')[-4:]}")
    qty = round(sum(p for p, _ in rolls), 2)
    po = {"id": uid("po"), "entity_id": ent, "status": "approved", "supplier_id": sid,
          "supplier_name": "Pemasok Uji BSK", "warehouse_id": wid, "tax_mode": "non_ppn",
          "items": [{"line_id": "L1", "product_id": pid, "sku": f"SKU-{pid}", "product_name": "Kain PO BSK",
                     "unit": "yard", "quantity": qty, "price": harga, "discount_percent": 0.0,
                     "subtotal": round(qty * harga, 2), "line_total": round(qty * harga, 2), "received_qty": 0.0}],
          "total_amount": round(qty * harga, 2), "net_subtotal": round(qty * harga, 2), "ppn_amount": 0.0,
          "grand_total": round(qty * harga, 2), "timeline": [], "created_at": now_iso()}
    po["po_number"] = f"PO/BSK/{po['id'][-8:]}"
    await db.purchase_orders.insert_one(dict(po))
    tid = uid("tsk")
    await db.wms_tasks.insert_one({
        "id": tid, "flow_type": "inbound", "status": "waiting_goods", "po_id": po["id"], "po_number": po["po_number"],
        "product_id": pid, "product_name": "Kain PO BSK", "sku": f"SKU-{pid}", "warehouse_id": wid, "entity_id": ent,
        "unit": "yard", "expected_qty": qty, "quantity": 0.0, "received_qty": 0.0, "created_at": now_iso()})
    g = await grn_api(
        klien, h, db, {"partner_type": "supplier", "partner_id": sid, "po_ids": [po["id"]]},
        {"declared": {"qty": qty, "unit": "yard", "rolls": len(rolls)}, "target": {"type": "po_task", "task_id": tid},
         "description": "Kain PO BSK"},
        [{"length": p, "length_unit": "yard", "lot": f"LOT-{tid[-6:]}", "grade": gr} for p, gr in rolls],
        dn=f"SJ-{tid[-6:]}")
    ids = g["roll_ids"]
    rr = {r["id"]: r for r in await db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0}).to_list(len(ids))}
    return {"grn": g["grn"], "po": po, "task_id": tid, "rolls": [rr[i] for i in ids]}


# ── BSK-T6 — Pesanan BS ──────────────────────────────────────────────────────────────────────────────────────────────
async def pelanggan_bs(db, ent: str, accept_bs: bool = True, **kw: Any) -> Dict[str, Any]:
    """Toko sah (`pembantu_plg.pelanggan`, aturan nama toko Tahap 1–2) + aturan grade pelanggan
    (`customer_grade_rules`) ber-`accept_bs`."""
    from pembantu_plg import pelanggan
    cus = await pelanggan(db, nama=kw.pop("nama", f"Toko BS Sentosa {uid('t')[-6:]}"), ent=ent, **kw)
    await db.customer_grade_rules.insert_one({"id": uid("cgr"), "customer_id": cus["id"], "customer_name": cus["name"],
                                              "min_grade": "", "preferred_grades": [], "accept_bs": accept_bs,
                                              "note": "", "history": [], "created_at": now_iso()})
    return cus


async def harga_pt(db, ent: str, product_id: str, harga: float) -> None:
    """Harga jual di Daftar Harga PT (`entity_prices`, berlaku sejak 1 Jan 2026)."""
    await db.entity_prices.insert_one({"id": uid("ep"), "entity_id": ent, "product_id": product_id, "sell_price": harga,
                                       "status": "active", "is_listed": True, "valid_from": "2026-01-01",
                                       "created_at": now_iso()})


async def jenis_campur() -> str:
    """Id jenis bawaan "BS Kiloan Campur" (`BSK-CAMPUR`, dipastikan ada seperti saat start)."""
    from services import bs_karung
    return (await bs_karung.pastikan_jenis_bawaan())["id"]


async def karung(db, ent: str, berat=(25.5, 30.0), product_id: str = "") -> List[Dict[str, Any]]:
    """Karung BS kiloan lewat pintu terima karung (stok lama, nilai 0, status `available`); bawaan jenis Campur."""
    from services import bs_karung
    pid = product_id or await jenis_campur()
    return await bs_karung.terima_karung(
        entity_id=ent, sumber="stok_awal", karung=[{"berat_kg": b, "product_id": pid} for b in berat],
        warehouse_id=await gudang(db, ent), actor={"name": "Uji BSK"}, kunci=uid("krg"))


async def produk_dua_grade(db, ent: str, harga: float = 30_000.0, panjang: float = 50.0) -> Dict[str, Any]:
    """Produk X (yard, harga PT `harga`/yd) dengan roll A dan roll BS masing-masing `panjang` yd (lot berbeda)."""
    pid = await produk(db, f"Kain X BSK {uid('x')[-4:]}")
    await harga_pt(db, ent, pid, harga)
    return {"product_id": pid, "a": await roll(db, ent, "A", panjang, product_id=pid),
            "bs": await roll(db, ent, "BS", panjang, product_id=pid)}


# ── BSK-T7 — Pesanan BS sampai surat jalan lewat API ─────────────────────────────────────────────────────────────────
def baris_karung(krg: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Baris BS kiloan "Beli per Roll": karung utuh (`take_qty` 0), jumlah = Σ berat karung (aturan Task 6)."""
    return {"product_id": krg[0]["product_id"], "quantity": round(sum(k["length_remaining"] for k in krg), 2),
            "unit": "kg", "purchase_mode": "roll", "roll_lines": [{"roll_id": k["id"], "take_qty": 0} for k in krg]}


async def pesanan_bs_api(klien, h: Dict[str, str], db, ent: str, cus: Dict[str, Any],
                         krg: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Pesanan BS berisi karung `krg` lewat `POST /api/sales-orders`, lalu dikonfirmasi lewat API. Verifikasi Admin
    Sales dan persetujuan manajer = fixture (bukan pokok uji BSK). → dokumen pesanan sesudah konfirmasi."""
    r = await klien.post("/api/sales-orders", headers=h, json={
        "customer_id": cus["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": ent, "quality_class": "bs",
        "items": [baris_karung(krg)]})
    assert r.status_code == 200, r.text
    so_id = r.json()["id"]
    await db.sales_orders.update_one({"id": so_id}, {"$set": {
        "status": "approved", "verification": {"status": "verified"}, "admin_verified": True,
        "approval_required": False, "pending_approvals": []}})
    r = await klien.post(f"/api/sales-orders/{so_id}/review-release", headers=h, json={})
    assert r.status_code == 200 and r.json()["released"] is True, r.text
    return await db.sales_orders.find_one({"id": so_id}, {"_id": 0})


async def ambil_kirim(klien, h: Dict[str, str], db, so_id: str, krg: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Ambil karung `krg` (`scan-pick` per nomor karung) lalu kirim satu muatan lewat Buat pengiriman dan Berangkat
    (jurnal lewat `post_durable`). → hasil muatan."""
    from tests_mem.pembantu_kirim import kirim_muatan
    t = await db.wms_tasks.find_one({"order_id": so_id, "flow_type": "outbound"}, {"_id": 0})
    for k in krg:
        r = await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick", headers=h, params={"roll_id": k["roll_no"]})
        assert r.status_code == 200, r.text
    r = await kirim_muatan(klien, {"h_log": h, "adm": h, "wid": t["warehouse_id"]}, so_id, izin=True)
    assert r.status_code == 200, r.text
    return r.json()


# ── BSK-T10 — penghapusan BS ─────────────────────────────────────────────────────────────────────────────────────────
async def tag_aktif(db, r: Dict[str, Any]) -> str:
    """Tag RFID `active` yang menunjuk roll/karung `r` (`rfid_tags` + `inventory_rolls.rfid_tag_id`). → id tag."""
    tid = uid("tag")
    await db.rfid_tags.insert_one({"id": tid, "epc": f"E2BSK{uuid.uuid4().hex[:19].upper()}", "status": "active",
                                   "roll_id": r["id"], "created_at": now_iso()})
    await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"rfid_tag_id": tid}})
    return tid


@contextmanager
def baris_grn_tiruan():
    """Penyesuai database tiruan: mongomock tidak mendukung `array_filters`, yang dipakai
    `goods_receipt_close_service._mark_lines` (`lines.$[l].posted` + `{"l.line_no": {"$in": nos},
    "l.posted.status": {"$ne": "done"}}`). Diganti tulisan setara: baris ber-`line_no` ∈ `nos` yang `posted.status`-nya
    bukan `done` mendapat `posted` baru (baca → ubah → tulis seluruh `lines`, satu proses uji)."""
    from db import db
    from services import goods_receipt_close_service as gc
    asli = gc._mark_lines

    async def _mark_lines(grn_id: str, nos, posted) -> None:
        doc = await db.goods_receipts.find_one({"id": grn_id}, {"_id": 0, "lines": 1}) or {}
        lines = [({**ln, "posted": posted} if ln.get("line_no") in nos
                  and (ln.get("posted") or {}).get("status") != "done" else ln) for ln in doc.get("lines") or []]
        await db.goods_receipts.update_one({"id": grn_id}, {"$set": {"lines": lines}})
    gc._mark_lines = _mark_lines
    try:
        yield
    finally:
        gc._mark_lines = asli
