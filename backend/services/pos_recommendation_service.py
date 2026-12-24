"""
F-4b — POS advanced recommendations, dihitung dari histori `sales_orders` (TANPA AI, TANPA koleksi baru).
- best_sellers: produk terlaris (frekuensi order > volume > revenue).
- frequently_bought_together: produk yang sering muncul di order yang sama (market-basket).
- substitutes: alternatif in-stock saat produk habis (kategori sama, prioritas grade sama).
UAT 24 Okt (P12) — sorotan POS bisa dinyalakan/dimatikan per PT (`pos.*`); terlaris memakai JENDELA WAKTU dan hanya
menampilkan produk yang boleh dipesan pelanggan aktif; REKOMENDASI per pelanggan (keputusan pemilik P12-K1 b:
desain/kategori yang pernah dibeli).
Gelombang besar G5-B — BAGIAN sorotan bernama (`etalase_service`) menggantikan satu daftar "Produk Unggulan": `sections` =
semua deretan etalase berurutan dalam satu jawaban. "Terlaris" memakai definisi Pesanan (`definisi_penjualan`: tanpa sample
dan pengganti retur). Setiap baris membawa HARGA YANG BERLAKU (`harga`, urutan yang sama dengan pesanan: khusus → pelanggan →
PT → umum) dan warnanya; `price` = harga jual PT itu, sama dengan katalog.
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from db import db
from services import definisi_penjualan as penjualan

HIGHLIGHT_KEYS = {"best_sellers": "pos.best_sellers.enabled", "reorder": "pos.reorder.enabled", "fbt": "pos.fbt.enabled",
                  "featured": "pos.featured.enabled", "recommendation": "pos.recommendation.enabled"}


async def highlights_config(entity_id: str) -> Dict[str, Any]:
    from services.config_resolver import value_of
    ctx = {"entity_id": entity_id or ""}
    out: Dict[str, Any] = {k: {"enabled": bool(await value_of(key, ctx))} for k, key in HIGHLIGHT_KEYS.items()}
    out["best_sellers"]["window_days"] = int(await value_of("pos.best_sellers.window_days", ctx) or 90)
    return out


async def _live_orders(scope_ids: List[str], window_days: int = 0, customer_id: str = "") -> List[Dict[str, Any]]:
    q: Dict[str, Any] = {"entity_id": {"$in": list(scope_ids)}}  # GN-10 — scope wajib, tanpa fallback global
    if window_days and window_days > 0:
        q["created_at"] = {"$gte": (datetime.now(timezone.utc) - timedelta(days=int(window_days))).isoformat()}
    if customer_id:
        q["customer_id"] = customer_id
    return await db.sales_orders.find(penjualan.saring_pesanan(q), {"_id": 0, "items": 1, "status": 1, "id": 1}).to_list(8000)


def visible_for(p: Optional[Dict[str, Any]], customer_id: str = "") -> bool:
    """Boleh DITAWARKAN di POS: aktif, sudah boleh dipesan (lifecycle), belum digantikan, dan bukan SKU eksklusif pelanggan lain
    (pembeli lama desain customer label tetap boleh — P1-K1). Tanpa pelanggan aktif, SKU eksklusif tidak ditawarkan."""
    from services import rnd_gate
    if not p or p.get("superseded_by") or not rnd_gate.is_orderable(p):
        return False
    owner = p.get("exclusive_customer_id") or ""
    if not owner:
        return True
    return bool(customer_id) and (owner == customer_id or customer_id in (p.get("exclusive_allow_customer_ids") or []))


async def _products(ids: Iterable[str], actor: Optional[Dict[str, Any]] = None) -> Dict[str, Dict[str, Any]]:
    """Barang menurut id. `actor` terisi = hanya yang boleh ia lihat (lini & eksklusif sales), sama dengan katalog."""
    ids = [i for i in dict.fromkeys(ids) if i]
    if not ids:
        return {}
    q: Dict[str, Any] = {"id": {"$in": ids}}
    if actor:
        from services.catalog_access import visible_query
        q = visible_query(actor, q)
    return {p["id"]: p async for p in db.products.find(q, {"_id": 0})}


async def _available_many(ids: List[str]) -> Dict[str, float]:
    """Stok global (minus cadangan makloon) untuk banyak produk sekaligus — dulu satu query per produk (N+1)."""
    # FIX-2 — definisi tunggal `stock_figures` (cadangan makloon per PT, gudang dihitung saja).
    from services.sales_stock_service import global_available_many
    if not ids:
        return {}
    return await global_available_many(ids)


async def _harga(prods: List[Dict[str, Any]], entity_id: str, customer_id: str,
                 actor: Optional[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Harga berlaku per barang, resolver yang sama dengan pesanan. Tanpa pelanggan, atau pelakunya tidak memegang
    `pricelist.view` (pintu `/customer-prices/quote`) → harga PT/umum."""
    from dependencies import has_permission
    from services import customer_price_service as cps
    if customer_id and actor and not await has_permission(actor, "pricelist", "view"):
        customer_id = ""
    return await cps.resolve_many(entity_id, customer_id, [p["id"] for p in prods], {p["id"]: p for p in prods},
                                  include_special=bool(customer_id))


HARGA_KIRIM = ("price", "source", "special_price", "customer_price", "entity_price", "global_price", "min_quantity",
               "price_approval_id", "valid_until")


async def _baris(isi: List[Tuple[Dict[str, Any], Dict[str, Any]]], entity_id: str, customer_id: str,
                 actor: Optional[Dict[str, Any]], avail: Optional[Dict[str, float]] = None) -> List[Dict[str, Any]]:
    """[(barang, keterangan deretan)] → baris kartu etalase: stok, harga berlaku, dan warna."""
    from services.warna_varian import pasang_warna
    prods = list({p["id"]: p for p, _ in isi}.values())
    if not prods:
        return []
    avail = avail if avail is not None else await _available_many([p["id"] for p in prods])
    harga = await _harga(prods, entity_id, customer_id, actor)
    await pasang_warna(prods)
    out = []
    for p, extra in isi:
        h = harga[p["id"]]
        out.append({"product_id": p["id"], "sku": p.get("sku"), "product_name": p.get("name"), "category": p.get("category"),
                    "color": p.get("color"), "warna_hex": p.get("warna_hex") or "", "grade": p.get("grade"),
                    "image": p.get("image"), "price": float(h["entity_price"] if h["entity_price"] is not None else h["global_price"]),
                    "harga": {k: h[k] for k in HARGA_KIRIM if k in h}, "base_unit": p.get("base_unit"),
                    "available_qty": round(float(avail.get(p["id"]) or 0), 2), **extra})
    return out


async def _peringkat(scope_ids: List[str], window_days: int = 0) -> List[Tuple[str, Dict[str, float]]]:
    """Barang paling sering dipesan: jumlah pesanan, lalu qty, lalu nilai."""
    agg: Dict[str, Dict[str, float]] = {}
    for o in await _live_orders(scope_ids, window_days):
        counted = set()
        for it in (o.get("items") or []):
            pid = it.get("product_id")
            if not pid:
                continue
            a = agg.setdefault(pid, {"order_count": 0.0, "qty": 0.0, "revenue": 0.0})
            a["qty"] += float(it.get("base_quantity") or it.get("quantity") or 0)
            a["revenue"] += float(it.get("line_total") or it.get("subtotal") or 0)
            if pid not in counted:
                a["order_count"] += 1
                counted.add(pid)
    return sorted(agg.items(), key=lambda kv: (kv[1]["order_count"], kv[1]["qty"], kv[1]["revenue"]), reverse=True)


async def _terlaris(scope_ids: List[str], limit: int, window_days: int, customer_id: str,
                    actor: Optional[Dict[str, Any]]) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    ranked = await _peringkat(scope_ids, window_days)
    prods = await _products((pid for pid, _ in ranked[: max(limit * 6, 60)]), actor)
    # SKU hasil Pesanan Khusus bukan barang katalog — tidak ikut "Terlaris" (audit UI 143).
    return [(prods[pid], {"order_count": int(a["order_count"]), "qty_sold": round(a["qty"], 2), "window_days": window_days})
            for pid, a in ranked if visible_for(prods.get(pid), customer_id)
            and not (prods.get(pid) or {}).get("special_order_id")][:limit]


async def best_sellers(scope_ids: List[str], limit: int = 8, *, window_days: int = 0, customer_id: str = "",
                       entity_id: str = "", actor: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    return await _baris(await _terlaris(scope_ids, limit, window_days, customer_id, actor), entity_id, customer_id, actor)


async def _isi_sorotan(isi: List[Dict[str, Any]], customer_id: str, limit: int, actor: Optional[Dict[str, Any]],
                       prods: Optional[Dict[str, Dict[str, Any]]] = None) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    prods = prods if prods is not None else await _products((x["product_id"] for x in isi), actor)
    return [(prods[x["product_id"]], {"catatan": x.get("catatan") or "", "sampai": x.get("sampai") or "",
                                      "featured_note": x.get("catatan") or "", "featured_until": x.get("sampai") or ""})
            for x in isi if visible_for(prods.get(x["product_id"]), customer_id)][:limit]


async def featured(customer_id: str = "", limit: int = 12, *, entity_id: str = "",
                   actor: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Satu daftar gabungan isi semua bagian sorotan PT itu yang sedang tampil (klien lama dan sorotan e-katalog)."""
    from services import etalase_service as etalase
    return await _baris(await _isi_sorotan(await etalase.id_sorotan(entity_id), customer_id, limit, actor), entity_id, customer_id, actor)


async def sections(entity_id: str, scope_ids: List[str], customer_id: str = "", *, actor: Optional[Dict[str, Any]] = None,
                   limit: int = 24) -> List[Dict[str, Any]]:
    """G5-B (S5) — semua deretan etalase yang sedang tampil di PT itu, urut: [{id, jenis, nama, barang[]}]. Deretan yang
    tidak punya barang untuk ditawarkan tidak dikirim."""
    from services import etalase_service as etalase
    bagian = await etalase.bagian_tampil(entity_id)
    prods = await _products((x["product_id"] for b in bagian for x in etalase.isi_berlaku(b)), actor)
    cfg = (await highlights_config(entity_id))["best_sellers"]
    susun = []
    for b in bagian:
        isi = (await _terlaris(scope_ids, 10, cfg["window_days"], customer_id, actor) if b["jenis"] == etalase.TERLARIS
               else await _isi_sorotan(etalase.isi_berlaku(b), customer_id, limit, actor, prods))
        if isi:
            susun.append((b, isi))
    # stok, harga, dan warna dibaca SEKALI untuk semua deretan
    semua = {r["product_id"]: r for r in await _baris([(p, {}) for _, isi in susun for p, _ in isi], entity_id, customer_id, actor)}
    return [{"id": b["id"], "jenis": b["jenis"], "nama": b["nama"], "selesai": b.get("selesai") or "",
             **({"window_days": cfg["window_days"]} if b["jenis"] == etalase.TERLARIS else {}),
             "barang": [{**semua[p["id"]], **extra} for p, extra in isi]} for b, isi in susun]


REC_WEIGHT = {"design_code": 4, "design_category_code": 3, "pattern_category_code": 2, "category": 1}
REC_LABEL = {"design_code": "desain sama", "design_category_code": "kategori desain sama", "pattern_category_code": "pattern sama",
             "category": "kategori sama"}


async def recommended_for_customer(customer_id: str, scope_ids: List[str], limit: int = 10, *, entity_id: str = "",
                                   actor: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """P12-K1 (b) — rekomendasi per pelanggan: produk BERSTOK yang berbagi kode/kategori desain, pattern, atau kategori
    dengan barang yang pernah dibeli pelanggan itu, belum pernah ia beli, dan boleh ia pesan."""
    if not customer_id:
        return []
    orders = await _live_orders(scope_ids, customer_id=customer_id)
    bought = {it.get("product_id") for o in orders for it in o.get("items") or [] if it.get("product_id")}
    if not bought:
        return []
    hist = await _products(bought)
    keys = {f: {p.get(f) for p in hist.values() if p.get(f)} for f in REC_WEIGHT}
    ors = [{f: {"$in": list(v)}} for f, v in keys.items() if v]
    if not ors:
        return []
    q: Dict[str, Any] = {"$or": ors, "id": {"$nin": list(bought)}, "status": {"$ne": "inactive"}, "special_order_id": {"$in": [None, ""]}}
    if actor:
        from services.catalog_access import visible_query
        q = visible_query(actor, q)
    cands = [p for p in await db.products.find(q, {"_id": 0}).to_list(600) if visible_for(p, customer_id)]
    avail = await _available_many([p["id"] for p in cands])
    scored = []
    for p in cands:
        hits = [f for f in REC_WEIGHT if p.get(f) and p.get(f) in keys[f]]
        if hits and avail.get(p["id"], 0) > 0:
            scored.append((sum(REC_WEIGHT[f] for f in hits), avail[p["id"]], p, REC_LABEL[max(hits, key=REC_WEIGHT.get)]))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return await _baris([(p, {"reason": why}) for _, _, p, why in scored[:limit]], entity_id, customer_id, actor, avail)


async def frequently_bought_together(product_id: str, scope_ids: List[str], limit: int = 6, *, entity_id: str = "",
                                     customer_id: str = "", actor: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    co: Dict[str, int] = {}
    for o in await _live_orders(scope_ids):
        pids = {it.get("product_id") for it in (o.get("items") or []) if it.get("product_id")}
        if product_id in pids:
            for pid in pids - {product_id}:
                co[pid] = co.get(pid, 0) + 1
    ranked = sorted(co.items(), key=lambda kv: kv[1], reverse=True)[:limit * 4]
    prods = await _products((pid for pid, _ in ranked), actor)
    return await _baris([(prods[pid], {"together_count": n}) for pid, n in ranked if visible_for(prods.get(pid), customer_id)][:limit],
                        entity_id, customer_id, actor)


async def substitutes(product_id: str, scope_ids: List[str], limit: int = 6, *, entity_id: str = "",
                      customer_id: str = "", actor: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Alternatif in-stock saat produk OOS. Tiered: kategori sama > grade sama > populer.
    Selalu hanya mengembalikan produk yang masih ADA stok (available_qty > 0)."""
    base = await db.products.find_one({"id": product_id}, {"_id": 0})
    if not base:
        return []
    q: Dict[str, Any] = {"id": {"$ne": product_id}, "status": {"$ne": "inactive"}}
    if actor:
        from services.catalog_access import visible_query
        q = visible_query(actor, q)
    cands = [p for p in await db.products.find(q, {"_id": 0}).to_list(5000) if visible_for(p, customer_id)]
    avail = await _available_many([p["id"] for p in cands])
    scored = []
    for p in cands:
        ada = avail.get(p["id"], 0)
        if ada <= 0:
            continue
        same_cat = p.get("category") == base.get("category")
        same_grade = p.get("grade") == base.get("grade")
        reason = "kategori" if same_cat else ("grade" if same_grade else "populer")
        scored.append(((2 if same_cat else 0) + (1 if same_grade else 0), ada, p,
                       {"same_category": same_cat, "same_grade": same_grade, "match_reason": reason}))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return await _baris([(p, extra) for _, _, p, extra in scored[:limit]], entity_id, customer_id, actor, avail)
