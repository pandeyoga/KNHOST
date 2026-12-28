"""Katalog barang per halaman (G5-D) — dipakai POS, HP sales, Master Produk, dan pemilih barang.

Dulu dasbor mengirim SEMUA barang ke semua orang setiap aplikasi dibuka (35.740 barang = 83 MB), lalu tiap layar menyaring
sendiri di peramban. Kini saringan, urutan, dan pengelompokan per induk artikel dikerjakan server, dan yang dikirim hanya
satu halaman. Isi tiap barang (stok, HPP, warna, kode pemasok, tanda harga) sama dengan yang dulu dikirim dasbor: `lengkapi`.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from db import db
from core_utils import safe_doc, strip_cost_fields

URUTAN = ("relevance", "price_asc", "price_desc", "avail_desc", "name_asc")
UKURAN_MAKS = 200   # = MAX_PAGE_SIZE (`pagination.py`)
#: Pilihan warna paling banyak yang dikirim ke panel saringan (warna impor bisa ribuan; sisanya lewat kotak cari).
WARNA_MAKS = 300
#: Kolom impor/riwayat yang tidak dibaca layar katalog mana pun.
_TANPA = {"_id": 0, "batch_lot_rolls": 0, "status_history": 0, "import_batch": 0, "source_file": 0}
_KOLOM_CARI = ("category", "color", "motif", "design_code", "design_title", "pattern_category_name",
               "design_category_name", "design_tags")
_INDUK = {"$cond": [{"$eq": [{"$ifNull": ["$template_id", ""]}, ""]}, "$id", "$template_id"]}


async def lengkapi(products: List[Dict[str, Any]], actor: Dict[str, Any], ctx: Any, entity_id: Optional[str] = None,
                   *, segs: Optional[List[Dict[str, Any]]] = None, scope: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Isi barang untuk layar: pengganti SKU, HPP (peran yang boleh), stok lokal & semua PT, kode pemasok, warna, tanda harga PT.
    `segs` = segmen stok yang sudah dibaca pemanggil."""
    if not products:
        return []
    from core_utils import COST_SAFE_ROLES
    from entity_scope import resolve_list_scope, resolve_scope_ids
    from services import sales_stock_service, stock_figures as sf
    from services.catatan_artikel import untuk_layar
    from services.harga_pesanan import tandai_harga_pt
    from services.product_supersede import annotate
    from services.supplier_item_service import attach_supplier_codes
    from services.warna_varian import pasang_warna
    # PREP-A (K-OPN-06) — SKU tergantikan membawa `superseded_by_sku` supaya layar memberi petunjuk kode penggantinya.
    await annotate(products)
    # S#096 / FIX-7 — HPP turunan pembelian hanya untuk peran yang memang menerimanya (selain itu dibuang di bawah).
    if (actor.get("role") or "") in COST_SAFE_ROLES:   # PR-T2 — pemegang `costing.view`
        from services import costing_service
        try:
            wac = await costing_service.wac_for_products(products)
        except Exception:  # noqa: BLE001 — gagal hitung → HPP 0 "none", daftar tetap terbuka
            wac = {}
        for p in products:
            w = wac.get(p.get("id"))
            p["hpp"], p["hpp_source"] = (float(w.get("wac") or 0), w.get("source", "")) if w else (0.0, "none")
    # INV-PRODUK-01 — catatan pendaftaran tidak dibaca layar kasir, HP, maupun pemilih barang: tidak dikirim kepada siapa pun.
    out = strip_cost_fields([untuk_layar(safe_doc(p), manage=False) for p in products if p], actor.get("role"))
    ids = [p["id"] for p in out if p.get("id")]
    if segs is None:
        segs = await sf.segments(ids)
    own = resolve_list_scope("inventory_balances", {}, ctx, entity_id).get("owner_entity_id")
    satu_pt = own if isinstance(own, str) else ""
    if scope is None:
        scope = await sf.viewer_scope(ctx, entity_id=entity_id if entity_id and entity_id != "all" else "")
    await sales_stock_service.apply_global(out, satu_pt, scope=scope, segs=segs)
    if not satu_pt:
        # mode gabungan: "stok PT" = Σ PT dalam cakupan (definisi tunggal, makloon per PT pemilik)
        pemilik, gudang = set(resolve_scope_ids(ctx, entity_id)), getattr(ctx, "warehouse_ids", None)
        per: Dict[str, List[float]] = {}
        for s in segs:
            if s["owner_entity_id"] in pemilik and (gudang is None or s["warehouse_id"] in gudang):
                d = per.setdefault(s["product_id"], [0.0, 0])
                d[0] += max(float(s["available_qty"]), 0.0)
                d[1] += int(s.get("available_rolls") or 0)
        for p in out:
            qty, roll = per.get(p.get("id"), (0.0, 0))
            p["entity_available_qty"], p["entity_roll_count"] = round(qty, 2), int(roll)
    await attach_supplier_codes(out)      # MD-08 — kode versi pemasok
    await pasang_warna(out)               # G5-B (S16) — titik warna kartu
    from services import versi_warna
    await versi_warna.tandai(out)         # VP-3 — warna yang datang dari beberapa pemasok
    await tandai_harga_pt(out, satu_pt)   # G1-I (X1-18) — harga umum nol yang sudah punya harga PT
    return out


def _pagar(actor: Dict[str, Any], line: str) -> Dict[str, Any]:
    from services import line_scope, product_exclusivity
    return line_scope.narrow(product_exclusivity.visibility_query(actor), actor, line)


async def lewat_cari(dasar: Dict[str, Any], teks: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Saringan teks. Tiap kata harus ada di salah satu: SKU (seperti TERLIHAT pelaku), nama, kategori, warna, motif, desain;
    atau kode lama / kode pemasok yang sama. Mongo menyaring lebar, keputusan akhir kode & nama di `cocok_cari_produk`."""
    from pagination import search_pattern
    from services import kode_produk_service as kps
    from services.field_visibility import hidden_for_user
    kata = [teks] if teks[0] == teks[-1] == '"' or "•" in teks else teks.split()
    syarat = [{"$or": [{"sku": {"$regex": kps.pola_cari_luas(k), "$options": "i"}},
                       {"name": {"$regex": search_pattern(k), "$options": "i"}},
                       *({f: {"$regex": search_pattern(k), "$options": "i"}} for f in _KOLOM_CARI)]} for k in kata]
    kode = [kps.kueri_kode_lama(teks)]
    tersembunyi = await hidden_for_user(actor)
    if "supplier" not in tersembunyi:
        pemasok = await db.supplier_items.distinct("product_id", {"status": {"$ne": "inactive"}, "$or": [
            {f: {"$regex": search_pattern(teks), "$options": "i"}} for f in ("supplier_sku", "supplier_item_name")]})
        if pemasok:
            kode.append({"id": {"$in": pemasok}})
    q = {"$and": [dasar, {"$or": [{"$and": syarat}, *kode]}]}
    if not tersembunyi:
        return q
    import re
    lolos = []
    async for p in db.products.find(q, {"_id": 0, "id": 1, "sku": 1, "name": 1, "grade": 1, "variant_attrs": 1, "kode_lama": 1,
                                        **{f: 1 for f in _KOLOM_CARI}}):
        lain = " ".join(str(p.get(f) or "") for f in _KOLOM_CARI)
        if kps.cocok_kode_lama(p, teks) or all(
                kps.cocok_cari_produk(p, k, tersembunyi) or re.search(search_pattern(k), lain, re.IGNORECASE) for k in kata):
            lolos.append(p["id"])
    return {"$and": [dasar, {"id": {"$in": lolos}}]}


async def _stok_semua() -> Dict[str, float]:
    """Tersedia semua PT per barang (definisi `stock_figures`) — hanya untuk saringan/urutan ketersediaan."""
    from services import stock_figures as sf
    per: Dict[str, List[Dict[str, Any]]] = {}
    for s in await sf.segments():
        per.setdefault(s["product_id"], []).append(s)
    return {pid: sf.sum_segments(ss)["available_qty"] for pid, ss in per.items()}


async def _kueri(actor: Dict[str, Any], f: Dict[str, Any], stok: Dict[str, float]) -> Dict[str, Any]:
    syarat: List[Dict[str, Any]] = [_pagar(actor, f.get("line") or "")]
    if f.get("ids"):
        syarat.append({"id": {"$in": f["ids"]}})
    if not f.get("tergantikan"):
        from services.product_supersede import not_superseded_query
        syarat.append(not_superseded_query())
    if f.get("jual"):                         # GRG-BSK-FIX (M11) — BS kiloan hanya lewat Pesanan BS
        syarat.append({"bs_kiloan": {"$ne": True}})
    if f.get("customer_id"):                  # UAT 24 Okt (P1.3) — barang eksklusif pelanggan lain tidak tampil
        syarat.append({"$or": [{"exclusive_customer_id": {"$in": [None, "", f["customer_id"]]}},
                               {"exclusive_allow_customer_ids": f["customer_id"]}]})
    for kunci, kolom in (("category", "category"), ("grade", "grade"), ("color", "color"), ("design_code", "design_code"),
                         ("pattern_category", "pattern_category_name"), ("design_category", "design_category_name"),
                         ("stage", "stage"), ("status", "status")):
        if f.get(kunci):
            syarat.append({kolom: {"$in": f[kunci]}})
    harga = {op: f[k] for op, k in (("$gte", "harga_min"), ("$lte", "harga_max")) if f.get(k) is not None}
    if harga:
        # Barang tanpa harga = Rp0 (sama dengan kartu katalog): ikut bila tidak ada batas bawah.
        syarat.append({"price": harga} if f.get("harga_min") else {"$or": [{"price": harga}, {"price": None}]})
    if f.get("stok") == "ada":
        syarat.append({"id": {"$in": [pid for pid, q in stok.items() if q > 0]}})
    elif f.get("stok") == "rendah":
        from services.stock_availability import low_stock_qty
        from services.stock_figures import stock_state
        batas = await low_stock_qty()
        syarat.append({"id": {"$in": [pid for pid, q in stok.items() if stock_state(q, batas) == "rendah"]}})
    if f.get("hanya_kota") is not None:
        syarat.append({"id": {"$in": f["hanya_kota"]}})
    q = {"$and": [s for s in syarat if s]} if any(syarat) else {}
    teks = (f.get("q") or "").strip()
    return await lewat_cari(q, teks, actor) if teks else q


async def halaman(actor: Dict[str, Any], ctx: Any, f: Dict[str, Any], *, entity_id: Optional[str] = None,
                  per_induk: bool = True, page: int = 1, page_size: int = 12, urut: str = "relevance") -> Dict[str, Any]:
    """Satu halaman katalog. `per_induk` = halaman dihitung per induk artikel (kartu POS) dan semua varian yang cocok ikut;
    selain itu per barang. `total` = jumlah kartu/barang yang cocok, `total_varian` = jumlah variannya
    (dua versi satu warna = satu varian, seperti di kartunya)."""
    from services.versi_warna import SATU_VARIAN
    page, page_size = max(1, page), max(1, min(page_size, UKURAN_MAKS))
    stok = await _stok_semua() if f.get("stok") in ("ada", "rendah") or urut == "avail_desc" else {}
    q = await _kueri(actor, f, stok)
    kunci = _INDUK if per_induk else "$id"
    ringkas = await db.products.aggregate([
        {"$match": q}, {"$group": {"_id": kunci, "n": {"$addToSet": SATU_VARIAN}}},
        {"$group": {"_id": None, "kartu": {"$sum": 1}, "varian": {"$sum": {"$size": "$n"}}}}]).to_list(1)
    total, varian = (ringkas[0]["kartu"], ringkas[0]["varian"]) if ringkas else (0, 0)
    kelompok = {"_id": kunci, "ids": {"$push": "$id"}, "awal": {"$min": "$created_at"}, "nama": {"$min": "$name"},
                "murah": {"$min": "$price"}, "mahal": {"$max": "$price"}}
    if urut == "avail_desc":
        baris = await db.products.aggregate([{"$match": q}, {"$group": {"_id": kunci, "ids": {"$push": "$id"}}}]).to_list(None)
        baris.sort(key=lambda g: (-max(stok.get(i, 0.0) for i in g["ids"]), str(g["_id"])))
        grup = baris[(page - 1) * page_size:page * page_size]
    else:
        arah = {"price_asc": [("murah", 1)], "price_desc": [("mahal", -1)], "name_asc": [("nama", 1)]}.get(urut, [("awal", 1)])
        grup = await db.products.aggregate([
            {"$match": q}, {"$group": kelompok}, {"$sort": dict([*arah, ("_id", 1)])},
            {"$skip": (page - 1) * page_size}, {"$limit": page_size}]).to_list(page_size)
    urutan = {pid: i for i, pid in enumerate(pid for g in grup for pid in g["ids"])}
    rows = [p async for p in db.products.find({"id": {"$in": list(urutan)}}, _TANPA)]
    rows.sort(key=lambda p: urutan.get(p["id"], 0))
    return {"items": await lengkapi(rows, actor, ctx, entity_id), "total": total, "total_varian": varian,
            "page": page, "page_size": page_size, "has_more": page * page_size < total}


async def pilihan_saringan(actor: Dict[str, Any], f: Dict[str, Any]) -> Dict[str, Any]:
    """Isi panel saringan katalog: nilai yang benar-benar ada di barang yang boleh dilihat pelaku."""
    from services.warna_varian import pasang_warna
    q = await _kueri(actor, {k: f.get(k) for k in ("jual", "customer_id", "line", "tergantikan")}, {})

    async def _nilai(kolom: str) -> List[str]:
        return sorted(str(v) for v in await db.products.distinct(kolom, q) if v not in (None, ""))
    warna = [{**(g.get("contoh") or {}), "id": g["_id"], "n": g["n"]} for g in await db.products.aggregate([
        {"$match": q}, {"$group": {"_id": "$color", "n": {"$sum": 1}, "contoh": {"$first": {
            "color": "$color", "color_name": "$color_name", "color_code": "$color_code", "color_hex": "$color_hex",
            "variant_attrs": "$variant_attrs"}}}}]).to_list(None) if g["_id"]]
    await pasang_warna(warna)
    hexa = lambda w: w.get("warna_hex") or w.get("color_hex") or ""  # noqa: E731
    warna.sort(key=lambda w: (not hexa(w), -w["n"], str(w["id"])))   # warna yang dikenal didahulukan, lalu yang terbanyak
    return {"categories": await _nilai("category"), "grades": await _nilai("grade"),
            "colors": [w["id"] for w in warna[:WARNA_MAKS]], "colors_total": len(warna),
            "color_hex": {w["id"]: hexa(w) for w in warna[:WARNA_MAKS] if hexa(w)},
            "design_codes": await _nilai("design_code"), "pattern_categories": await _nilai("pattern_category_name"),
            "design_categories": await _nilai("design_category_name")}
