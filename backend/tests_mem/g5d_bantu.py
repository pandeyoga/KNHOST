"""G5-D — pembantu uji bersama (fixture rantai benang → greige → PFD → jadi, isi aturan). Bukan berkas uji."""
import datetime
import uuid

from core_utils import now_iso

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
        await db.product_templates.insert_one({"id": d[key], "name": f"{nama} G5D {t}", "stage": stage,
                                               "status": "active", "created_at": now_iso()})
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


