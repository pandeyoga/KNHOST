"""G5-D — pembantu uji bersama (fixture rantai benang → greige → PFD → jadi, isi aturan). Bukan berkas uji."""
import datetime
import uuid

from core_utils import now_iso
from pembantu_batas import order_tanpa_batas

KSC = "ent_ksc"
KSC2 = "ent_kanda"


def uid(awalan: str) -> str:
    return f"{awalan}_g5d_{uuid.uuid4().hex[:8]}"


def hari(n: int = 0) -> str:
    from services.book_date import tanggal_buku
    return (datetime.date.fromisoformat(tanggal_buku()) + datetime.timedelta(days=n)).isoformat()


def dekat(a, b, tol=0.01):
    return abs(float(a) - float(b)) <= tol


# ═══ Fixture rantai: benang (kg) → tenun → greige (yd) → PFD → celup → jadi (yd) ═══════════════════════════════════
# Greige, PFD, jadi: GSM 120 × lebar 1,5 m → 120 × 1,5 ÷ 1000 × 0,9144 = 0,164592 kg/yd.
KG_YD = 0.164592


async def buat_rantai(db):
    t = uuid.uuid4().hex[:6]
    d = {k: f"{k}_g5d_{t}" for k in ("tplY", "tplG", "tplP", "tplV", "tplG2", "y", "g", "p", "v", "g2",
                                      "mA", "mA2", "mB", "mC", "kB", "kC", "wh")}
    d["t"] = t
    await db.warehouses.insert_one({"id": d["wh"], "code": f"G5D-{t}", "name": "Gudang Uji G5-D", "roles": ["storage"],
                                    "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True,
                                    "zones": [], "created_at": now_iso()})
    for key, stage, nama in (("tplY", "yarn", "Benang"), ("tplG", "grey", "Greige Lurik"), ("tplP", "pfd", "PFD Lurik"),
                             ("tplV", "finished", "Jadi Lurik"), ("tplG2", "grey", "Greige Polos")):
        kain = {} if stage == "yarn" else {"fabric_type": "woven", "gramasi": 120, "lebar": 1.5, "base_unit": "yard"}
        await db.product_templates.insert_one({"id": d[key], "name": f"{nama} G5D {t}", "stage": stage,
                                               "status": "active", "created_at": now_iso(), **kain})
    produk = (("y", "yarn", "kg", 0, 0, "tplY"), ("g", "grey", "yard", 120, 1.5, "tplG"),
              ("p", "pfd", "yard", 120, 1.5, "tplP"), ("v", "finished", "yard", 120, 1.5, "tplV"),
              ("g2", "grey", "yard", 120, 1.5, "tplG2"))
    for key, stage, unit, gsm, lebar, tpl in produk:
        await db.products.insert_one({"id": d[key], "sku": f"G5D-{key.upper()}-{t}", "name": f"G5D {stage} {key}",
                                      "stage": stage, "fabric_type": "woven", "gramasi": gsm, "lebar": lebar,
                                      "template_id": d[tpl], "base_unit": unit, "status": "active",
                                      "lifecycle": "produksi", "created_at": now_iso()})
    await db.makloons.insert_many([
        {"id": d["mA"], "name": "Penenun G5D", "process_types": ["tenun"], "entity_id": KSC, "status": "active"},
        {"id": d["mA2"], "name": "Penenun Dua G5D", "process_types": ["tenun"], "entity_id": KSC, "status": "active"},
        {"id": d["mB"], "name": "Pretreat G5D", "process_types": ["pre_treatment"], "entity_id": KSC,
         "status": "active"},
        {"id": d["mC"], "name": "Pencelup G5D", "process_types": ["celup"], "entity_id": KSC, "status": "active"}])
    for k, mitra, proses, susut in (("kB", "mB", "pre_treatment", 2), ("kC", "mC", "celup", 4)):
        await db.supplier_contracts.insert_one({
            "id": d[k], "contract_number": f"KSC/SCT-{k}-{t}", "contract_type": "makloon", "partner_kind": "makloon",
            "partner_id": d[mitra], "process_type": proses, "tariff_basis": "yard", "tariff_rate": 1_000,
            "shrinkage_pct": susut, "status": "active", "entity_id": KSC, "tariff_qty_source": "output"})
    return d


async def aturan(klien, h, **isi):
    r = await klien.post("/api/makloon-hasil/aturan", headers=h, json=isi)
    assert r.status_code == 200, r.text
    return r.json()


async def roll(db, d, product_id, qty, *, unit="kg", unit_cost=40_000.0):
    """Fixture: satu roll tersedia milik KSC di gudang uji + saldo dibangun ulang."""
    from services.roll_service import rebuild_balance
    rid = uid("roll")
    await db.inventory_rolls.insert_one({
        "id": rid, "roll_no": f"R-{rid[-8:]}", "product_id": product_id, "warehouse_id": d["wh"],
        "owner_entity_id": KSC, "entity_id": KSC, "unit": unit, "status": "available", "length_initial": float(qty),
        "length_remaining": float(qty), "unit_cost": unit_cost, "base_unit_cost": unit_cost, "grade": "A",
        "lot": f"LOT-{rid[-6:]}", "created_at": now_iso()})
    await rebuild_balance(product_id, d["wh"], KSC)
    return rid


async def buat_spk(klien, h, d, *, material, qty, steps, unit="kg", **lain):
    """SPK lewat API (alur). Bahan = satu roll utuh sepanjang qty, disisipkan sebelumnya (fixture): cadangan bahan SPK
    mengunci roll utuh (FIX-9), jadi tiap SPK uji butuh rollnya sendiri."""
    from db import db
    await roll(db, d, material, qty, unit=unit)
    await order_tanpa_batas()
    r = await klien.post("/api/makloon-orders", headers=h, json={
        "mode": "process_only", "material_product_id": material, "material_qty": qty, "material_unit": unit,
        "from_warehouse_id": d["wh"], "target_warehouse_id": d["wh"], "manual_material_reason": "uji G5-D",
        "purpose": {"kind": "stok"}, "steps": steps, **lain})
    assert r.status_code == 200, r.text
    return r.json()


def langkah_tenun(d, mitra="mA"):
    return {"stage_code": "tenun", "process_type": "tenun", "makloon_id": d[mitra], "output_product_id": d["g"]}


async def kontrak(db, d, kunci, *, mitra, proses, susut, produk="", **lain):
    d[kunci] = uid("sct")
    await db.supplier_contracts.insert_one({
        "id": d[kunci], "contract_number": f"KSC/SCT-{kunci}-{d['t']}", "contract_type": "makloon",
        "partner_kind": "makloon", "partner_id": d[mitra], "process_type": proses, "product_id": produk,
        "tariff_basis": "yard", "tariff_rate": 1_000, "shrinkage_pct": susut, "status": "active", "entity_id": KSC,
        "tariff_qty_source": "output", **lain})
    return d[kunci]


async def rute_jadi(klien, h, d):
    """Rute utama artikel jadi: tenun (benang → greige, mA) → PFD (greige → PFD, mB, kontrak kB) → celup (PFD → jadi,
    mC, kontrak kC)."""
    r = await klien.post(f"/api/product-templates/{d['tplV']}/routes", headers=h, json={
        "name": "Benang sampai jadi G5D", "steps": [
            {"kind": "makloon", "stage_code": "tenun", "input_product_id": d["y"], "output_product_id": d["g"],
             "partner_id": d["mA"]},
            {"kind": "makloon", "stage_code": "pfd", "input_product_id": d["g"], "output_product_id": d["p"],
             "partner_id": d["mB"], "contract_id": d["kB"]},
            {"kind": "makloon", "stage_code": "celup", "input_product_id": d["p"], "partner_id": d["mC"],
             "contract_id": d["kC"]}]})
    assert r.status_code == 200, r.text
    return r.json()

