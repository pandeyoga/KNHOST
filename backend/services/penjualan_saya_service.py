"""G4-E (N2-b; keputusan pemilik O1-1, O1-6, O1-7) — layar "Penjualan Saya": pesanan, retur, dan outstanding milik pelaku.

SATU definisi "milik saya" (tidak ada definisi ketiga):
* pesanan & retur = `sales_ownership.owner_clause` / `return_clause` (pembuat, `sales_id`, anggota `sales_team`; cakupan
  "tim" ikut memuat anggota timnya) — definisi yang sama dengan daftar pesanan, Keep & Pending, dan Meja Saya (N2-a);
* outstanding = `customer_service.collection_worklist` (penanggung jawab tagih G2-B: pemilik pesanan; pemilik nonaktif ->
  sales pelanggan sekarang; co-sales melihat, tidak menagih) — sama dengan daftar tagih & pengingat.
Layar ini bernama "Saya": peran bercakupan data "semua" pun hanya melihat miliknya di sini (pemantauan seluruh tim tetap di
daftar pesanan dan laporan).

Kelompok status kerja (G5-C, menggantikan arti O1-1): Keep = barangnya ada dan ditahan, pesanan belum jalan, tidak ada
yang ditunggu; Pending = masih ada barang yang ditunggu; Belum diverifikasi Admin Sales = keadaan pesanannya
(`services/keep_pending.py`, definisi yang sama); Menunggu ACC = sub-status approval; Menunggu bayar = sub-status `menunggu_bayar`; Tahan kredit = `credit_hold`.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from db import db
from doc_status_registry import KEADAAN_BARANG
from services import sales_ownership
from services.so_status import SUBSTATUS_LABELS

#: sub-status "menunggu ACC" (alasan approval) — dibaca dari `so_status` (satu sumber label).
SUB_ACC = ("menunggu_validasi", "menunggu_approval_nilai", "menunggu_approval_kredit", "menunggu_approval_harga",
           "menunggu_approval_makloon", "menunggu_persetujuan_bayar_sample")
TERBUKA = ["draft", "reserved", "waiting_approval", "pending_approval", "approved", "waiting_stock", "confirmed",
           "partially_picked", "picked", "partially_shipped"]
SELESAI = ["shipped", "dispatched", "delivered", "done", "completed"]
GAGAL = ["rejected", "cancelled", "expired"]
BUKAN_SAMPLE = {"order_type": {"$ne": "sample"}}

#: kunci kelompok -> (label, saringan Mongo tambahan). Urutan = urutan kartu di layar.
KELOMPOK_STATUS: Dict[str, Tuple[str, Dict[str, Any]]] = {
    "semua": ("Semua", {}),
    "keep": (KEADAAN_BARANG["keep"], {"status": {"$in": ["reserved", "waiting_approval", "pending_approval", "approved"]},
                                      "has_backorder": {"$ne": True}}),
    "belum_verifikasi": (KEADAAN_BARANG["belum_verifikasi"], {
        "status": {"$in": ["draft", "reserved", "waiting_approval", "pending_approval", "approved", "waiting_stock", "confirmed"]},
        "verification.status": {"$ne": "verified"}, "admin_verified": {"$ne": True}}),
    "menunggu_acc": ("Menunggu ACC", {"status": {"$in": TERBUKA}, "sub_status": {"$in": list(SUB_ACC)}}),
    # C5 — dulu `pay_hold: True` tidak pernah cocok (isinya dokumen), jadi kelompok ini selalu kosong
    "menunggu_bayar": ("Menunggu bayar", {"status": {"$in": TERBUKA}, "sub_status": "menunggu_bayar"}),
    "tahan_kredit": ("Tahan kredit", {"credit_hold": True, "status": {"$in": TERBUKA}}),
    "pending_stok": (KEADAAN_BARANG["pending"], {"status": {"$in": TERBUKA}, "$or": [
        {"status": "waiting_stock"}, {"has_backorder": True}, {"sub_status": {"$in": ["menunggu_stok", "sebagian_menunggu_stok"]}}]}),
    "kirim_sebagian": ("Dikirim sebagian", {"status": "partially_shipped"}),
    "selesai": ("Terkirim / selesai", {"status": {"$in": SELESAI}}),
    "ditolak": ("Ditolak / dibatalkan", {"status": {"$in": GAGAL}}),
}
KELOMPOK_URUT = tuple(KELOMPOK_STATUS)

#: kolom urut daftar pesanan saya (daftar putih; `grand_total` hanya bila harga jual tidak tersamar).
PESANAN_SORT = ("created_at", "updated_at", "number", "customer_name", "status", "grand_total")
PESANAN_SORT_NOMINAL = ("grand_total",)
PESANAN_CARI = ("number", "customer_name", "sales_name")      # kotak cari layar & unduhannya (G1-C)
RETUR_SORT = ("created_at", "updated_at", "number", "customer_name", "status", "order_number")
OUTSTANDING_SORT_SO = ("days_late", "outstanding", "due_date", "customer_name", "order_number")
OUTSTANDING_SORT_PEL = ("outstanding", "max_days_late", "nearest_due", "customer_name", "so_count")
OUTSTANDING_SORT_NOMINAL = ("outstanding",)


def _and(*qs: Dict[str, Any]) -> Dict[str, Any]:
    parts = [q for q in qs if q]
    return parts[0] if len(parts) == 1 else {"$and": parts} if parts else {}


def klausa_pesanan(actor: Dict[str, Any], scope: Dict[str, Any], kelompok: str = "semua") -> Dict[str, Any]:
    """Query pesanan milik pelaku (selalu `owner_clause`, apa pun cakupan datanya) pada kelompok status `kelompok`."""
    label_q = KELOMPOK_STATUS.get(kelompok) or KELOMPOK_STATUS["semua"]
    return _and({**(scope or {}), **BUKAN_SAMPLE}, sales_ownership.owner_clause(actor), label_q[1])


async def ringkasan_status(actor: Dict[str, Any], scope: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for k in KELOMPOK_URUT:
        out[k] = {"label": KELOMPOK_STATUS[k][0], "count": await db.sales_orders.count_documents(klausa_pesanan(actor, scope, k))}
    return out


def baris_pesanan(o: Dict[str, Any]) -> Dict[str, Any]:
    """Baris layar (tanpa isi baris pesanan/harga satuan): hanya penanda status kerja + total (uang, disamarkan redaktor)."""
    subs = [s for s in (o.get("sub_status") or []) if isinstance(s, str)]
    return {"id": o.get("id"), "number": o.get("number"), "customer_id": o.get("customer_id"),
            "customer_name": o.get("customer_name", ""), "status": o.get("status"),
            "sub_status": subs, "sub_status_label": " · ".join(SUBSTATUS_LABELS.get(s, s) for s in subs),
            "payment_status": o.get("payment_status") or "", "grand_total": round(float(o.get("grand_total") or o.get("total_amount") or 0), 2),
            "sales_name": o.get("sales_name") or "", "entity_id": o.get("entity_id", ""),
            "created_at": o.get("created_at"), "updated_at": o.get("updated_at")}


def _sortir(rows: List[Dict[str, Any]], field: str, arah: int) -> List[Dict[str, Any]]:
    def kunci(r):
        v = r.get(field)
        return (v is None or v == "", v if v is not None else "")
    return sorted(rows, key=kunci, reverse=arah < 0)


def _halaman(rows: List[Dict[str, Any]], page: int, page_size: int) -> List[Dict[str, Any]]:
    a = (page - 1) * page_size
    return rows[a:a + page_size]


def _cari(rows: List[Dict[str, Any]], q: str, fields: Tuple[str, ...]) -> List[Dict[str, Any]]:
    q = (q or "").strip().lower().strip('"')
    if not q:
        return rows
    return [r for r in rows if any(q in str(r.get(f) or "").lower() for f in fields)]


async def baris_outstanding(actor: Dict[str, Any], entity_ids: Optional[List[str]]) -> List[Dict[str, Any]]:
    """Outstanding per SO milik pelaku (penagih + co-sales) — `collection_worklist` apa pun cakupan data peran."""
    from services.customer_service import collection_worklist
    rows = await collection_worklist(actor, sales_id=str(actor.get("id") or ""), entity_ids=entity_ids)
    return [{"order_id": r["order_id"], "order_number": r.get("order_number"), "customer_id": r.get("customer_id"),
             "customer_name": r.get("customer_name") or "", "outstanding": round(float(r.get("outstanding") or 0), 2),
             "overdue_amount": round(float(r.get("overdue_amount") or 0), 2),
             "exposure": round(float(r.get("exposure") or 0), 2), "due_date": r.get("due_date"),
             "days_late": int(r.get("days_late") or 0), "overdue": bool(r.get("overdue")),
             "peran_tagih": r.get("peran_tagih"), "sales_name": r.get("sales_name") or "",
             "entity_id": r.get("entity_id", "")} for r in rows]


def per_pelanggan(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Agregasi outstanding per SO -> per pelanggan (jumlah = jumlah baris SO; tidak dihitung ulang dari sumber lain)."""
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        p = out.setdefault(r.get("customer_id") or "", {
            "customer_id": r.get("customer_id") or "", "customer_name": r.get("customer_name") or "", "so_count": 0,
            "outstanding": 0.0, "exposure": 0.0, "max_days_late": None, "nearest_due": None, "overdue_count": 0})
        p["so_count"] += 1
        p["outstanding"] = round(p["outstanding"] + float(r.get("outstanding") or 0), 2)
        p["exposure"] = round(p["exposure"] + float(r.get("exposure") or 0), 2)
        dl = int(r.get("days_late") or 0)
        p["max_days_late"] = dl if p["max_days_late"] is None else max(p["max_days_late"], dl)
        if r.get("overdue"):
            p["overdue_count"] += 1
        d = r.get("due_date")
        if d and (p["nearest_due"] is None or str(d) < str(p["nearest_due"])):
            p["nearest_due"] = d
    return list(out.values())


async def sort_nominal_boleh(actor: Dict[str, Any]) -> bool:
    """Urut menurut kolom uang hanya bila harga jual tidak tersamar bagi pelaku (G3-C)."""
    from services.nominal import tersembunyi_untuk
    return not ({"harga_jual", "piutang"} & set(await tersembunyi_untuk(actor)))
