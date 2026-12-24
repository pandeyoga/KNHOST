"""G6-D — pembantu uji kunjungan & prospek: dua sales ber-profil karyawan, toko berlokasi, pesanan, dan nilai pengaturan."""
import datetime
import uuid
from typing import Any, Dict

from services.book_date import tanggal_buku

KSC, KANDA = "ent_ksc", "ent_kanda"
TOKO_LAT, TOKO_LNG = -6.914744, 107.609810          # Bandung


def hari(geser: int = 0) -> str:
    return (datetime.date.fromisoformat(tanggal_buku()) + datetime.timedelta(days=geser)).isoformat()


def senin(tgl: str = "") -> str:
    d = datetime.date.fromisoformat(tgl or tanggal_buku())
    return (d - datetime.timedelta(days=d.weekday())).isoformat()


def saat(geser_hari: float = 0) -> str:
    return (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=geser_hari)).isoformat()


async def siapkan(akun, sesi, db, kepala_admin) -> Dict[str, Any]:
    s1, s2 = await akun("sales", entitas=(KSC,)), await akun("sales", entitas=(KSC,))
    m = await akun("manager", entitas=(KSC,))
    for s in (s1, s2):
        await db.hr_employees.insert_one({"id": f"emp_{s['id']}", "user_id": s["id"], "name": s["name"], "entity_id": KSC,
                                          "status": "active"})
    return {"s1": s1, "s2": s2, "m": m, "h1": await sesi(s1), "h2": await sesi(s2), "hm": await sesi(m),
            "adm": kepala_admin}


async def toko(db, sales, nama: str, *, lokasi=True, **kw) -> Dict[str, Any]:
    doc = {"id": f"cus_g6d_{uuid.uuid4().hex[:8]}", "name": nama, "code": "", "city": "Kota Bandung", "entity_id": KSC,
           "assigned_sales_id": (sales or {}).get("id", ""), "assigned_sales_name": (sales or {}).get("name", ""),
           "status": "active", "created_at": saat(-400), **kw}
    if lokasi:
        doc["verification"] = {"status": "terverifikasi", "lat": TOKO_LAT, "lng": TOKO_LNG}
    await db.customers.insert_one(dict(doc))
    return doc


async def pesanan(db, sales, cus, *, nilai=1_000_000.0, dibuat=None, **kw) -> Dict[str, Any]:
    kode = uuid.uuid4().hex[:8]
    doc = {"id": f"so_{kode}", "number": f"G6D/{kode}", "entity_id": KSC, "customer_id": cus["id"],
           "customer_name": cus["name"], "order_type": "regular", "status": "approved", "payment_status": "unpaid",
           "grand_total": nilai, "total_amount": nilai, "items": [], "sales_id": sales["id"], "sales_name": sales["name"],
           "created_by": sales["id"], "created_by_id": sales["id"], "created_at": dibuat or saat(), **kw}
    await db.sales_orders.insert_one(dict(doc))
    return doc


async def prospek(db, sales, nama="Rina", **kw) -> Dict[str, Any]:
    doc = {"id": f"lead_g6d_{uuid.uuid4().hex[:8]}", "entity_id": KSC, "name": nama, "company": "", "phone": "", "email": "",
           "stage": "new", "est_value": 0, "source": "other", "notes": "", "owner_id": sales["id"],
           "owner_name": sales["name"], "customer_id": None, "created_at": saat(), "updated_at": saat(), **kw}
    await db.crm_leads.insert_one(dict(doc))
    return doc


async def atur(klien, kepala, kunci: str, nilai: Any, entity_id: str = KSC) -> None:
    r = await klien.put("/api/config/values", headers=kepala, json={"items": [
        {"key": kunci, "value": nilai, "scope_type": "entity", "scope_id": entity_id, "reason": "uji G6-D"}]})
    assert r.status_code == 200, r.text
