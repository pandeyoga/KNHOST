"""Tanya KN F1.1 — tabel fakta `fact_sales_lines`.

Satu dokumen per baris pesanan per anggota sales (bila `sales_team` dibagi). Diskon pesanan,
PPN, atribusi sales, tanggal WIB, dan HPP diselesaikan SEKALI di sini sehingga kueri analitik
cepat dan konsisten. Nilai uang/qty sudah dikali `split`, jadi Σ baris = nilai pesanan.

Rumus (Katalog cat-v1 §B):
- net_alloc   = line_total × (grand_total − ppn_amount) / Σ line_total   (diskon pesanan proporsional)
- gross_alloc = total_amount × line_gross / Σ line_gross   (line_gross = line_total + diskon baris)
- discount    = gross_alloc − net_alloc   → gross − discount = net
- ppn_alloc   = ppn_amount × line_total / Σ line_total
- cost        = unit_cost × base_quantity  (HPP snapshot saat pesanan)

G5-A — baris ini dasar angka "Pesanan" (`definisi_penjualan`). Tambahan isian: warna, saluran (golongan pelanggan), penanda
pesanan pengganti retur, dan `skema`. Pesanan tanpa rincian barang tetap punya satu baris supaya nilainya tidak hilang.
`cocokkan()` membandingkan tabel ini dengan pesanannya satu per satu dan memperbaiki yang berbeda (pesanan terhapus,
penulis yang tidak menyetel `updated_at`, isian baru), jadi Σ baris selalu = Σ pesanan.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from db import db
from core_utils import now_iso
from services.analytics_config import ai_policy
from services.analytics_time import now_wib, to_wib_date, wib_midnight_utc
from services.customer_service import DEAD_STATUSES
from role_registry import category_of   # PR-T4 — kategori kerja dari sifat peran

logger = logging.getLogger(__name__)

STATE_ID = "fact_sales_lines"
BATCH = 500
#: Versi bentuk baris. Naik bila isian baris bertambah: `cocokkan` menulis ulang baris berversi lama.
SKEMA = 2
_SO_FIELDS = {"_id": 0, "payments": 0, "status_history": 0, "allocations": 0, "refs": 0, "verification": 0}


def _f(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def attribute_sales(so: Dict[str, Any], customer: Dict[str, Any], users: Dict[str, Dict[str, Any]],
                    mode: str = "team_split", owner_at: Optional[str] = None) -> List[Tuple[str, float]]:
    """Daftar (sales_id, split). Katalog §C: sales_team → sales_id → pembuat (bila sales) →
    sales penanggung jawab pelanggan → "" (Tanpa sales).

    PLG-T8 (KP-2) — `owner_at` = pemilik toko PADA TANGGAL pesanan (`atribusi_sales.pemilik_tanggal_pesanan`; "" = toko
    lepas saat itu). Bila bukan None, nilainya menggantikan `customer.assigned_sales_id` (pemilik sekarang) di mode
    `customer_owner` dan di langkah terakhir rantai."""
    owner = owner_at if owner_at is not None else (customer.get("assigned_sales_id") or "")
    if mode == "customer_owner":
        return [(owner, 1.0)]
    team = [m for m in (so.get("sales_team") or []) if m.get("sales_id")]
    if team:
        pcts = [_f(m.get("split_pct")) for m in team]
        total = sum(pcts)
        if total <= 0:
            return [(m["sales_id"], 1.0 / len(team)) for m in team]
        return [(m["sales_id"], p / total) for m, p in zip(team, pcts)]
    if so.get("sales_id"):
        return [(so["sales_id"], 1.0)]
    creator = so.get("created_by") or ""
    if creator and category_of((users.get(creator) or {}).get("role")) == "sales":
        return [(creator, 1.0)]
    return [(owner, 1.0)]


def snapshot_attribution(so: Dict[str, Any]) -> List[Tuple[str, float]]:
    """KM-T1 (KM-03, K-21) — potret pemilik angka `sales_attribution` yang dicatat saat pesanan dibuat
    (`routers/sales_orders.create_order`), split dinormalkan supaya Σ = 1. Kosong = pesanan lama tanpa potret (aturan
    `attribute_sales` dipakai). Mode `customer_owner` (pemilik toko pada tanggal pesanan, PLG-T8) sengaja tidak memakai
    potret."""
    snap = [(str(a.get("sales_id") or ""), _f(a.get("split"))) for a in (so.get("sales_attribution") or [])
            if isinstance(a, dict)]
    if not snap:
        return []
    total = sum(s for _, s in snap)
    return [(sid, (s / total) if total > 0 else 1.0 / len(snap)) for sid, s in snap]


def _alloc(total: float, weights: List[float]) -> List[float]:
    """G3 D4-AI-04 — bagi `total` ke bobot dalam SEN (largest remainder, seri → indeks terkecil):
    Σ hasil == round(total, 2) persis, deterministik untuk replay."""
    if not weights:
        return []
    cents = int(round(total * 100))
    sw = sum(weights)
    ws = weights if sw > 0 else [1.0] * len(weights)
    sw = sum(ws)
    raw = [cents * w / sw for w in ws]
    base = [int(x // 1) if x >= 0 else -int((-x) // 1) for x in raw]
    rem = cents - sum(base)
    order = sorted(range(len(raw)), key=lambda i: (-(abs(raw[i] - base[i])), i))
    step = 1 if rem >= 0 else -1
    for i in order[:abs(rem)]:
        base[i] += step
    return [b / 100 for b in base]


#: `customers.type` data lama → golongan pelanggan (isian `segment` yang dipakai sekarang).
_SALURAN_LAMA = {"Retailer": "Retail", "Wholesaler": "Wholesale", "Boutique": "Retail"}


def saluran(customer: Dict[str, Any]) -> str:
    """Saluran penjualan = golongan pelanggan (Distributor, Wholesale, Retail, VIP, Umum); kosong bila belum diisi."""
    c = customer or {}
    return str(c.get("segment") or _SALURAN_LAMA.get(c.get("type") or "", "") or "")


def kota_pesanan(so: Dict[str, Any], customer: Dict[str, Any]) -> str:
    """Kota tujuan dengan nama yang seragam (`services/kota.py`): "Kota Bandung" dan "Bandung" satu baris di laporan."""
    from services.kota import nama_kota
    return nama_kota(so.get("shipping_city") or so.get("customer_city") or (customer or {}).get("city") or "")


def build_rows(so: Dict[str, Any], customer: Dict[str, Any], products: Dict[str, Dict[str, Any]],
               users: Dict[str, Dict[str, Any]], mode: str = "team_split", gen: str = "",
               owner_at: Optional[str] = None) -> List[Dict[str, Any]]:
    items = [it for it in (so.get("items") or []) if isinstance(it, dict)]
    kosong = not items
    if kosong:
        items = [{}]   # G5-A — pesanan tanpa rincian barang (data lama): satu baris bernilai penuh, bukan hilang
    grand = _f(so.get("grand_total") if so.get("grand_total") is not None else so.get("total_amount"))
    ppn = _f(so.get("ppn_amount"))
    net_order = grand - ppn
    line_totals = [_f(it.get("line_total", it.get("subtotal"))) for it in items]
    line_gross = [lt + _f(it.get("discount_amount")) for lt, it in zip(line_totals, items)]
    s_lt, s_gross = sum(line_totals), sum(line_gross)
    total_amount = _f(so.get("total_amount")) or s_gross
    if so.get("ppn_mode") == "included" and ppn > 0:
        # KN-E35 — harga termasuk PPN: gross & diskon dinyatakan tanpa PPN (dulu "diskon" = PPN).
        net_sub = _f(so.get("net_subtotal")) or (total_amount - _f(so.get("discount_total")))
        if net_sub > 0:
            total_amount = total_amount * (net_order / net_sub)
    status = so.get("status") or ""
    built = now_iso()
    base = {
        "entity_id": so.get("entity_id") or "", "so_id": so["id"], "so_number": so.get("number") or "",
        "order_type": so.get("order_type") or "regular", "is_sample": (so.get("order_type") == "sample"),
        "is_replacement": bool(so.get("replacement_for_return")), "skema": SKEMA,
        **({"tanpa_rincian": True} if kosong else {}),
        "status": status, "is_live": status not in DEAD_STATUSES,
        "date_wib": to_wib_date(so.get("created_at")) or "", "created_at_utc": so.get("created_at") or "",
        "customer_id": so.get("customer_id") or "",
        "customer_name": so.get("customer_name") or customer.get("name") or "",
        "customer_city": kota_pesanan(so, customer),
        "customer_segment": customer.get("segment") or "", "channel": saluran(customer),
        "payment_status": so.get("payment_status") or "", "updated_at_src": so.get("updated_at") or "",
        "built_at": built,
    }
    rows: List[Dict[str, Any]] = []
    shares = [(lt / s_lt) if s_lt else (1.0 / len(items)) for lt in line_totals]
    gshares = [(lg / s_gross) if s_gross else sh for lg, sh in zip(line_gross, shares)]
    line_net = _alloc(net_order, shares)
    line_grs = _alloc(total_amount, gshares)
    line_ppn = _alloc(ppn, shares)
    attrs = snapshot_attribution(so) if mode == "team_split" else []
    attrs = attrs or attribute_sales(so, customer, users, mode, owner_at)
    splits = [sp for _, sp in attrs]
    per_line = []
    for idx, it in enumerate(items):
        qty_base = _f(it.get("base_quantity")) or _f(it.get("quantity"))
        per_line.append({
            "net": _alloc(line_net[idx], splits), "gross": _alloc(line_grs[idx], splits),
            "ppn": _alloc(line_ppn[idx], splits),
            "cost": _alloc(round(_f(it.get("unit_cost")) * qty_base, 2), splits), "qty": qty_base})
    for si, (sales_id, split) in enumerate(attrs):
        for idx, it in enumerate(items):
            pl = per_line[idx]
            net_alloc, gross_alloc = pl["net"][si], pl["gross"][si]
            prod = products.get(it.get("product_id") or "") or {}
            qty_base = pl["qty"]
            rows.append({
                **base,
                "_id": f"{so['id']}:{idx}:{sales_id}",
                "line_idx": idx, "sales_id": sales_id,
                "sales_name": (users.get(sales_id) or {}).get("name", "") if sales_id else "",
                "split": round(split, 6),
                "product_id": it.get("product_id") or "", "sku": it.get("sku") or prod.get("sku") or "",
                "product_name": it.get("product_name") or prod.get("name") or "",
                "category": it.get("category") or prod.get("category") or "",
                "line_code": (it.get("line_code") or prod.get("line_code") or "").lower(),
                "fabric_type": prod.get("fabric_type") or "", "color": prod.get("color") or it.get("color") or "",
                "base_unit": it.get("base_unit") or prod.get("base_unit") or it.get("unit") or "",
                "qty_base": round(qty_base * split, 4),
                "rolls": round(_f(it.get("qty_rolls")) * split, 4),
                "gross": gross_alloc,
                "net_alloc": net_alloc,
                "discount": round(gross_alloc - net_alloc, 2),
                "ppn_alloc": pl["ppn"][si],
                "cost": pl["cost"][si],
                "build_gen": gen,
            })
    return rows


async def _maps(orders: List[Dict[str, Any]]):
    cids = list({o.get("customer_id") for o in orders if o.get("customer_id")})
    pids = list({it.get("product_id") for o in orders for it in (o.get("items") or []) if it.get("product_id")})
    customers = {c["id"]: c for c in await db.customers.find(
        {"id": {"$in": cids}}, {"_id": 0, "id": 1, "name": 1, "city": 1, "segment": 1, "type": 1,
                                "assigned_sales_id": 1}).to_list(None)}
    products = {p["id"]: p for p in await db.products.find(
        {"id": {"$in": pids}}, {"_id": 0, "id": 1, "name": 1, "sku": 1, "category": 1, "line_code": 1,
                                "fabric_type": 1, "base_unit": 1, "color": 1}).to_list(None)}
    users = {u["id"]: u for u in await db.users.find({}, {"_id": 0, "id": 1, "name": 1, "role": 1}).to_list(None)}
    return customers, products, users


async def _write(orders: List[Dict[str, Any]], mode: str, gen: str = "") -> int:
    """G3 D4-AI-03 — upsert deterministik per `_id` (so:baris:sales) LALU pensiunkan baris basi SO itu.
    Gagal di tengah → snapshot lama tetap ada (tidak pernah hapus-dulu-baru-isi); retry idempoten."""
    if not orders:
        return 0
    from pymongo import ReplaceOne
    from services.atribusi_sales import pemilik_tanggal_pesanan
    gen = gen or now_iso()
    from services.kategori_rujukan import samakan_baris   # G1-F (SSOT-09) — kategori yang berganti nama = satu baris
    await samakan_baris(orders)
    customers, products, users = await _maps(orders)
    pemilik = await pemilik_tanggal_pesanan(orders)   # PLG-T8 — pemilik toko pada tanggal pesanan (KP-2)
    rows: List[Dict[str, Any]] = []
    for o in orders:
        rows.extend(build_rows(o, customers.get(o.get("customer_id") or "") or {}, products, users, mode, gen,
                               pemilik.get(o["id"])))
    if rows:
        await db.fact_sales_lines.bulk_write([ReplaceOne({"_id": r["_id"]}, r, upsert=True) for r in rows],
                                             ordered=False)
    await db.fact_sales_lines.delete_many({"so_id": {"$in": [o["id"] for o in orders]},
                                           "_id": {"$nin": [r["_id"] for r in rows]}})
    return len(rows)


async def _process(cursor_query: Dict[str, Any], gen: str = "") -> Tuple[int, int, str]:
    mode = (await ai_policy())["sales_attribution"]
    n_so = n_rows = 0
    max_upd = ""
    batch: List[Dict[str, Any]] = []
    async for o in db.sales_orders.find(cursor_query, _SO_FIELDS):
        batch.append(o)
        max_upd = max(max_upd, str(o.get("updated_at") or o.get("created_at") or ""))
        if len(batch) >= BATCH:
            n_rows += await _write(batch, mode, gen)
            n_so += len(batch)
            batch = []
    n_rows += await _write(batch, mode, gen)
    n_so += len(batch)
    return n_so, n_rows, max_upd


async def rebuild_facts(date_from: Optional[str] = None) -> Dict[str, Any]:
    """Bangun ulang fakta untuk pesanan bertanggal (WIB) ≥ `date_from` (YYYY-MM-DD); kosong = semua.
    G3 D4-AI-03 — rebuild penuh: generasi baru di-upsert dulu; baris generasi lama (SO terhapus)
    baru dipensiunkan SETELAH seluruh penggantian sukses. Error dicatat di state."""
    q: Dict[str, Any] = {}
    if date_from:
        q["created_at"] = {"$gte": wib_midnight_utc(datetime.fromisoformat(date_from).date())}
    gen = f"gen_{now_iso()}"
    try:
        n_so, n_rows, max_upd = await _process(q, gen)
    except Exception as exc:
        await db.ai_fact_state.update_one({"id": STATE_ID}, {"$set": {
            "id": STATE_ID, "last_error": str(exc)[:300], "last_error_at": now_iso()}}, upsert=True)
        raise
    if not date_from:
        await db.fact_sales_lines.delete_many({"build_gen": {"$ne": gen}})
    st = await db.ai_fact_state.find_one({"id": STATE_ID}, {"_id": 0}) or {}
    wm = max(st.get("watermark") or "", max_upd)
    await db.ai_fact_state.update_one({"id": STATE_ID}, {"$set": {
        "id": STATE_ID, "watermark": wm, "last_sync_at": now_iso(), "last_rebuild_at": now_iso(),
        "last_rebuild_from": date_from or "", "last_error": "",
        **({} if date_from else {"skema": SKEMA})}}, upsert=True)
    return {"orders": n_so, "rows": n_rows, "from": date_from or "", "watermark": wm}


async def sync_facts() -> Dict[str, Any]:
    """Inkremental: pesanan dengan `updated_at` (atau `created_at`) > watermark."""
    st = await db.ai_fact_state.find_one({"id": STATE_ID}, {"_id": 0})
    if not st or not st.get("watermark"):
        return await rebuild_facts()
    wm = st["watermark"]
    # KN-E41 — jendela tumpang 10 menit: SO yang ter-commit terlambat (updated_at < watermark) tetap terbaca.
    # Tulis ulang bersifat idempoten (hapus + sisip per so_id), jadi tumpang tindih aman.
    try:
        lo = (datetime.fromisoformat(wm) - timedelta(minutes=10)).isoformat()
    except ValueError:
        lo = wm
    n_so, n_rows, max_upd = await _process({"$or": [{"updated_at": {"$gt": lo}},
                                                    {"updated_at": {"$exists": False}, "created_at": {"$gt": lo}}]})
    await db.ai_fact_state.update_one({"id": STATE_ID}, {"$set": {
        "watermark": max(wm, max_upd), "last_sync_at": now_iso()}})
    return {"orders": n_so, "rows": n_rows, "watermark": max(wm, max_upd)}


# ── Pencocokan fakta ↔ pesanan (G5-A) ─────────────────────────────────────────────────────────────────────────────────
_TANDA = {"_id": 0, "id": 1, "entity_id": 1, "status": 1, "order_type": 1, "replacement_for_return.return_id": 1,
          "customer_id": 1, "created_at": 1, "updated_at": 1, "grand_total": 1, "total_amount": 1, "ppn_amount": 1}


def _tanda_pesanan(so: Dict[str, Any]) -> Tuple[Any, ...]:
    from services.definisi_penjualan import nilai_pesanan
    return (SKEMA, so.get("entity_id") or "", so.get("status") or "", so.get("order_type") == "sample",
            bool(so.get("replacement_for_return")), so.get("customer_id") or "", to_wib_date(so.get("created_at")) or "",
            so.get("updated_at") or "", int(round(nilai_pesanan(so) * 100)))


async def selisih_fakta(date_from: Optional[str] = None) -> Tuple[List[str], List[str]]:
    """(pesanan yang barisnya tidak ada atau berbeda, pesanan yang sudah tidak ada tetapi barisnya masih tertinggal),
    untuk pesanan bertanggal (WIB) ≥ `date_from`; kosong = semua. Hanya membaca."""
    awal = {"created_at": {"$gte": wib_midnight_utc(datetime.fromisoformat(date_from).date())}} if date_from else {}
    punya: Dict[str, Tuple[Any, ...]] = {}
    async for r in db.fact_sales_lines.aggregate([
            {"$match": {"date_wib": {"$gte": date_from}} if date_from else {}},
            {"$group": {"_id": "$so_id", "k": {"$min": {"$ifNull": ["$skema", 0]}}, "e": {"$first": "$entity_id"},
                        "s": {"$first": "$status"}, "sm": {"$first": "$is_sample"}, "rp": {"$first": "$is_replacement"},
                        "c": {"$first": "$customer_id"}, "d": {"$first": "$date_wib"},
                        "u": {"$first": "$updated_at_src"}, "v": {"$sum": "$net_alloc"}}}], allowDiskUse=True):
        punya[r["_id"]] = (r["k"], r["e"], r["s"], bool(r.get("sm")), bool(r.get("rp")), r["c"], r["d"], r.get("u") or "",
                           int(round(_f(r["v"]) * 100)))
    beda: List[str] = []
    async for so in db.sales_orders.find(awal, _TANDA):
        if punya.pop(so["id"], None) != _tanda_pesanan(so):
            beda.append(so["id"])
    sisa = list(punya)   # pesanan terhapus, atau tanggalnya pindah ke luar rentang
    ada = {o["id"] async for o in db.sales_orders.find({"id": {"$in": sisa}}, {"_id": 0, "id": 1})} if sisa else set()
    return beda + sorted(ada), [i for i in sisa if i not in ada]


async def cocokkan(date_from: Optional[str] = None) -> Dict[str, int]:
    """Samakan tabel fakta dengan pesanannya: tulis ulang baris pesanan yang berbeda, buang baris pesanan yang terhapus."""
    beda, yatim = await selisih_fakta(date_from)
    for i in range(0, len(beda), BATCH):
        await _process({"id": {"$in": beda[i:i + BATCH]}})
    for i in range(0, len(yatim), BATCH):
        await db.fact_sales_lines.delete_many({"so_id": {"$in": yatim[i:i + BATCH]}})
    return {"diperbaiki": len(beda), "dibuang": len(yatim)}


async def ensure_fresh(max_age_seconds: int = 60) -> Optional[str]:
    """Sinkron inkremental bila terakhir > `max_age_seconds`. Mengembalikan jam WIB data terakhir."""
    st = await db.ai_fact_state.find_one({"id": STATE_ID}, {"_id": 0}) or {}
    last = st.get("last_sync_at") or ""
    try:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(last)).total_seconds() if last else 1e9
    except ValueError:
        age = 1e9
    if age > max_age_seconds:
        if not st.get("watermark"):
            # KN-E41 — bangun ulang penuh (hapus semua fakta) TIDAK dijalankan di dalam request pengguna.
            logger.warning("[analytics_facts] fakta belum pernah dibangun — tunggu job sinkron terjadwal.")
            return last and datetime.fromisoformat(last).astimezone(now_wib().tzinfo).strftime("%H:%M")
        now = datetime.now(timezone.utc)
        got = await db.ai_fact_state.find_one_and_update(   # KN-E41 — satu penyinkron pada satu waktu
            {"id": STATE_ID, "$or": [{"sync_lock_until": {"$exists": False}}, {"sync_lock_until": {"$lt": now.isoformat()}}]},
            {"$set": {"sync_lock_until": (now + timedelta(minutes=2)).isoformat()}}, projection={"_id": 0, "id": 1})
        if not got:
            return last and datetime.fromisoformat(last).astimezone(now_wib().tzinfo).strftime("%H:%M")
        try:
            await sync_facts()
        except Exception as exc:  # noqa: BLE001 — kueri tetap jalan dengan fakta yang ada
            logger.warning("[analytics_facts] sync gagal: %s", exc)
            return last and datetime.fromisoformat(last).astimezone(now_wib().tzinfo).strftime("%H:%M")
        finally:
            await db.ai_fact_state.update_one({"id": STATE_ID}, {"$unset": {"sync_lock_until": ""}})
    return now_wib().strftime("%H:%M")


async def job_fact_sync() -> Dict[str, Any]:
    res = await sync_facts()
    st = await db.ai_fact_state.find_one({"id": STATE_ID}, {"_id": 0, "skema": 1}) or {}
    # G5-A — baris berbentuk lama (isian baru sesudah pembaruan aplikasi) → semua dicocokkan sekali; selanjutnya 90 hari.
    baru = st.get("skema") != SKEMA
    cocok = await cocokkan(None if baru else (now_wib().date() - timedelta(days=90)).isoformat())
    if baru:
        await db.ai_fact_state.update_one({"id": STATE_ID}, {"$set": {"skema": SKEMA}})
    return {"scanned": res["orders"], "created": 0,
            "detail": f"{res['orders']} pesanan → {res['rows']} baris fakta diperbarui"
                      + (f"; pencocokan memperbaiki {cocok['diperbaiki']} pesanan dan membuang {cocok['dibuang']} pesanan "
                         "yang sudah terhapus" if any(cocok.values()) else "")}


async def job_fact_nightly() -> Dict[str, Any]:
    since = (now_wib().date() - timedelta(days=90)).isoformat()
    res = await rebuild_facts(since)
    cocok = await cocokkan()   # G5-A — seluruh riwayat, bukan hanya 90 hari
    return {"scanned": res["orders"], "created": 0,
            "detail": f"Bangun ulang 90 hari ({since}): {res['orders']} pesanan → {res['rows']} baris; pencocokan seluruh "
                      f"riwayat memperbaiki {cocok['diperbaiki']} pesanan, membuang {cocok['dibuang']}"}
