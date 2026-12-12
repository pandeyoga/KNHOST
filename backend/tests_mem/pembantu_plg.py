"""PLG (pelanggan = toko jelas, Tahap 1) — pembantu fixture bersama, dibuat Task 2. Fungsi biasa, bukan fixture.

* `pelanggan(db, **kw)` — sisip langsung satu toko `active` dengan satu alamat utama; tim sales = PIC pemegang (100 %).
  Tanpa baris `customer_owner_history` (seperti data lama): pintu kepemilikan menulis baris `isi_awal` saat pindah
  pertama (ruling R2).
* `pesanan(db, cus, **kw)` — sisip langsung satu pesanan penjualan untuk toko itu; `attribution` = potret
  `sales_attribution` (`[(sales_id, porsi)]` atau `[{"sales_id", "split"}]`).
* `riwayat(db, cid)` — baris riwayat pemilik toko, urut `valid_from` (baris tertutup lebih dulu bila sama).

Tanggal `YYYY-MM-DD` di `created_at` dibaca sebagai pukul 10.00 WIB hari itu (`…T03:00:00+00:00`).
"""
import uuid
from typing import Any, Dict, List, Optional

from core_utils import now_iso
from services.customer_identity import kunci_nama


def _id(awal: str) -> str:
    return f"{awal}_plg_{uuid.uuid4().hex[:10]}"


def _waktu(nilai: Optional[str]) -> str:
    if not nilai:
        return now_iso()
    return f"{nilai}T03:00:00+00:00" if len(nilai) == 10 else nilai


async def pelanggan(db, *, nama: str = "Toko Uji", ent: str = "ent_ksc", sales_id: str = "", team=None,
                    created_at: Optional[str] = None, **kw) -> Dict[str, Any]:
    cid = kw.pop("id", None) or _id("cus")
    sales_name = kw.pop("sales_name", None)
    if sales_name is None:
        u = await db.users.find_one({"id": sales_id}, {"_id": 0, "name": 1}) if sales_id else None
        sales_name = (u or {}).get("name") or ""
    if team is None:
        team = [{"sales_id": sales_id, "name": sales_name, "role": "pic", "split_pct": 100.0}] if sales_id else []
    waktu = _waktu(created_at)
    doc = {"id": cid, "code": cid.upper(), "name": nama, "name_key": kunci_nama(nama), "entity_id": ent,
           "status": "active", "segment": "Retail", "pic_name": "Bu Rina", "phone": "6281200000000", "email": "",
           "credit_limit": 0, "deposit_balance": 0.0, "city": "Bandung",
           "assigned_sales_id": sales_id, "assigned_sales_name": sales_name, "sales_team": team,
           "addresses": [{"id": f"addr_{cid}", "label": "Toko", "recipient_name": "Bu Rina", "phone": "6281200000000",
                          "address": "Jl. Uji No. 1", "city": "Bandung", "is_primary": True}],
           "created_at": waktu, "updated_at": waktu, **kw}
    await db.customers.insert_one(dict(doc))
    return doc


def _atribusi(attribution) -> List[Dict[str, Any]]:
    out = []
    for a in attribution:
        if isinstance(a, dict):
            out.append({"sales_id": a["sales_id"], "split": float(a.get("split", 1.0))})
        else:
            out.append({"sales_id": a[0], "split": float(a[1])})
    return out


async def pesanan(db, cus: Dict[str, Any], *, status: str = "confirmed", ent: Optional[str] = None,
                  total: float = 100_000, created_at: Optional[str] = None, attribution=None,
                  order_type: str = "regular", **kw) -> Dict[str, Any]:
    waktu = _waktu(created_at)
    so = {"id": _id("so"), "number": f"SO-PLG-{uuid.uuid4().hex[:6].upper()}", "entity_id": ent or cus["entity_id"],
          "customer_id": cus["id"], "customer_name": cus.get("name") or "", "status": status, "order_type": order_type,
          "subtotal": float(total), "grand_total": float(total), "total_amount": float(total), "ppn_amount": 0.0,
          "payments": [], "paid_total": 0.0, "payment_status": "unpaid", "items": [],
          "sales_id": cus.get("assigned_sales_id") or "", "sales_name": cus.get("assigned_sales_name") or "",
          "sales_team": [dict(m) for m in (cus.get("sales_team") or [])],
          "created_at": waktu, "updated_at": waktu, **kw}
    if attribution is not None:
        so["sales_attribution"] = _atribusi(attribution)
    await db.sales_orders.insert_one(dict(so))
    return so


async def riwayat(db, cid: str) -> List[Dict[str, Any]]:
    rows = await db.customer_owner_history.find({"customer_id": cid}, {"_id": 0}).to_list(None)
    return sorted(rows, key=lambda b: (str(b.get("valid_from") or ""), bool(b.get("terbuka"))))
