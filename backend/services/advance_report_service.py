"""KEB-PDPT (Sesi #090) — Laporan Uang Muka Pelanggan.

Saldo 2-1400 per pelanggan dari dua sumber:
* **Uang muka pesanan** — pembayaran ber-`gl_bucket=advance` yang belum direklas ke Piutang
  (barang belum keluar), per pesanan, dengan umur sejak kwitansi tertua.
* **Deposit / kelebihan bayar** — titipan pelanggan PER PT (G5-A T1, M1: `customer_deposit_service`; kas tak
  teralokasi, FASE G-3). Baris per pelanggan = jumlah titipan di PT cakupan; `deposit_by_entity` merinci per PT.
"""
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from db import db
from core_utils import now_iso, safe_doc
from services import gl_service as _gl

EPS = 0.01


def _age_days(iso: str) -> int:
    if not iso:
        return 0
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return max(0, (datetime.now(timezone.utc) - d).days)
    except Exception:  # noqa: BLE001
        return 0


#: Id kolom umur uang muka (tetap). G2-D (4a, audit 05-A2-2) — batasnya = `ar.aging_buckets` PT (keputusan D-12 B: kelompok
#: umur Uang Muka Pelanggan disamakan dengan Piutang; bawaan 30/60/90 = perilaku sebelumnya). Umur 0 masuk kolom pertama.
BUCKETS = ("0_30", "31_60", "61_90", "90_plus")
K_UMUR = "ar.aging_buckets"


def _bucket(days: int, batas: Optional[List[int]] = None) -> str:
    from services import report_basis as rb
    return rb.kelompok_hari(days, batas or rb.batas_kelompok(None, K_UMUR, len(BUCKETS) - 1), BUCKETS)


#: AC-01 (G1-F) — reservasi yang dilepas mengembalikan pesanan ke draf BERSAMA uang mukanya; uang itu tetap di 2-1400,
#: jadi pesanan draf ikut dibaca. Pesanan batal/kedaluwarsa/ditolak tidak: uangnya sudah pindah menjadi titipan
#: (`ar_receipt_service.uang_muka_pesanan_batal_ke_titipan`).
STATUS_TANPA_UANG_MUKA = tuple(sorted(set(_gl.DEAD_STATUSES) - {"draft"}))


def saringan_uang_muka() -> Dict[str, Any]:
    """Pesanan yang uang mukanya bisa masih tertahan. SATU saringan untuk Laporan Uang Muka Pelanggan, cek harian buku
    pembantu, dan posisi bersih kartu pelanggan."""
    return {"payments.gl_bucket": {"$in": list(_gl.BUCKET_UANG_MUKA)}, "status": {"$nin": list(STATUS_TANPA_UANG_MUKA)}}


async def advance_report(entity_id: Optional[Any] = None, q: str = "") -> Dict[str, Any]:
    flt: Dict[str, Any] = saringan_uang_muka()
    if entity_id and entity_id != "all":
        flt["entity_id"] = entity_id
    orders = await db.sales_orders.find(flt, {"_id": 0, "items": 0}).to_list(None)
    from services import report_basis as rb
    batas = await rb.batas_pengaturan(K_UMUR, rb.pt_tunggal({"entity_id": entity_id}), len(BUCKETS) - 1)

    per_cust: Dict[str, Dict[str, Any]] = {}
    for o in orders:
        tertahan = await _gl.order_advance_unrecognized(o)
        if tertahan <= EPS:
            continue
        adv_pay = [p for p in (o.get("payments") or []) if p.get("gl_bucket") == _gl.ADVANCE_BUCKET]
        oldest = min((p.get("date") or p.get("created_at") or "" for p in adv_pay), default="")
        age = _age_days(oldest)
        rec = await _gl.order_revenue_recognized(o["id"])
        grand = float(o.get("grand_total") or o.get("total_amount") or 0)
        row = {
            "order_id": o["id"], "order_number": o.get("number", ""), "status": o.get("status", ""),
            "entity_id": o.get("entity_id", ""), "grand_total": round(grand, 2),
            "paid_total": round(float(o.get("paid_total") or 0), 2),
            "advance_total": _gl.order_advance_total(o), "advance_unrecognized": tertahan,
            "revenue_recognized_pct": round(100.0 * rec["ar"] / grand, 1) if grand > 0 else 0.0,
            "oldest_receipt_date": oldest, "age_days": age, "bucket": _bucket(age, batas),
            "receipts": [{"receipt_number": p.get("receipt_number", ""), "amount": p.get("amount"),
                          "date": p.get("date") or p.get("created_at", "")} for p in adv_pay],
        }
        cid = o.get("customer_id", "")
        c = per_cust.setdefault(cid, {
            "customer_id": cid, "customer_name": o.get("customer_name", "—"),
            "advance_orders": 0.0, "deposit_balance": 0.0, "total": 0.0,
            "oldest_days": 0, "orders": []})
        c["orders"].append(row)
        c["advance_orders"] = round(c["advance_orders"] + tertahan, 2)
        c["oldest_days"] = max(c["oldest_days"], age)

    # deposit / kelebihan bayar (tak terikat pesanan) — G5-A T1 (M1): titipan PER PT, hanya PT cakupan.
    from services import customer_deposit_service as _cds
    cakupan = entity_id if entity_id and entity_id != "all" else None
    tunggal = cakupan if isinstance(cakupan, str) else None
    async for cst in db.customers.find(_cds.saringan_bertitipan(tunggal), _cds.PROYEKSI):
        per = {e: v for e, v in _cds.per_pt_dari(cst).items()
               if cakupan is None or e in (set(cakupan.get("$in") or []) if isinstance(cakupan, dict) else {cakupan})}
        dep = round(sum(per.values()), 2)
        if dep <= EPS:
            continue
        c = per_cust.setdefault(cst["id"], {
            "customer_id": cst["id"], "customer_name": cst.get("name", "—"),
            "advance_orders": 0.0, "deposit_balance": 0.0, "total": 0.0, "oldest_days": 0, "orders": []})
        c["deposit_balance"] = dep
        c["deposit_by_entity"] = [{"entity_id": e, "deposit_balance": v} for e, v in sorted(per.items())]

    rows: List[Dict[str, Any]] = []
    ql = (q or "").strip().lower()
    for c in per_cust.values():
        c["total"] = round(c["advance_orders"] + c["deposit_balance"], 2)
        c["orders"].sort(key=lambda r: -r["age_days"])
        if ql and ql not in (c["customer_name"] or "").lower() and not any(
                ql in (r["order_number"] or "").lower() for r in c["orders"]):
            continue
        rows.append(c)
    rows.sort(key=lambda c: (-c["total"], -c["oldest_days"]))
    # Ringkasan mengikuti hasil filter supaya kartu metrik konsisten dengan tabel.
    tot_adv = round(sum(c["advance_orders"] for c in rows), 2)
    tot_dep = round(sum(c["deposit_balance"] for c in rows), 2)
    buckets = {k: 0.0 for k in BUCKETS}
    for c in rows:
        for r in c["orders"]:
            buckets[r["bucket"]] = round(buckets[r["bucket"]] + r["advance_unrecognized"], 2)
    return safe_doc({
        "generated_at": now_iso(),
        "filtered": bool(ql),
        "totals": {"advance_orders": tot_adv, "deposit_balance": tot_dep,
                   "liability": round(tot_adv + tot_dep, 2),
                   "customers": len(rows), "orders": sum(len(c["orders"]) for c in rows),
                   "buckets": buckets, "aging_batas": batas,
                   "bucket_labels": rb.judul_kelompok(batas, BUCKETS, mulai=0)},
        "rows": rows,
    })
