"""M0 — Color Library service (Pantone-style master warna).

Koleksi `color_library` (prefix `col_`) = master warna internal bergaya Pantone
(code/name/hex/system/family). SHARED lintas-entitas (seperti products).
Dipakai lintas menu (Master Produk, Template Varian, POS, Special Order, Makloon).

Backward-compat: produk lama pakai `color` teks bebas; color_code opsional.
"""
import re
from typing import Any, Dict, Iterable, List, Optional

from db import db
from core_utils import new_id, now_iso, safe_doc
from services.book_date import tanggal_buku

PREFIX = "col"
VALID_SYSTEMS = {"TPX", "TCX", "C", "U", "KN"}
VALID_STATUSES = {"active", "inactive"}

_HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")


def normalize_hex(value: str) -> Optional[str]:
    """Normalisasi '#rrggbb' → 'RRGGBB' (uppercase, tanpa #). None bila invalid."""
    if not value:
        return None
    m = _HEX_RE.match(str(value).strip())
    if not m:
        return None
    return m.group(1).upper()


def hex_to_rgb(value: str) -> Optional[tuple]:
    h = normalize_hex(value)
    if not h:
        return None
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def color_distance(rgb1: tuple, rgb2: tuple) -> float:
    """Jarak warna 'redmean' (aproksimasi perseptual sederhana, tanpa dependency).

    Lebih baik dari Euclidean RGB polos untuk mendekati persepsi mata manusia.
    """
    r1, g1, b1 = rgb1
    r2, g2, b2 = rgb2
    rmean = (r1 + r2) / 2.0
    dr, dg, db_ = r1 - r2, g1 - g2, b1 - b2
    return (
        (2 + rmean / 256) * dr * dr
        + 4 * dg * dg
        + (2 + (255 - rmean) / 256) * db_ * db_
    ) ** 0.5


# ─── CRUD ────────────────────────────────────────────────────────────────────

async def _customer_owner(customer_id: str) -> Dict[str, str]:
    cid = (customer_id or "").strip()
    if not cid:
        return {"exclusive_customer_id": "", "exclusive_customer_name": ""}
    cust = await db.customers.find_one({"id": cid}, {"_id": 0, "id": 1, "name": 1})
    if not cust:
        raise ValueError("Pelanggan tidak ditemukan")
    return {"exclusive_customer_id": cust["id"], "exclusive_customer_name": cust.get("name", "")}


async def color_usage() -> Dict[str, Dict[str, Any]]:
    """{color_id: {"general": [produk], "exclusive": [produk]}} — dari `color_ref.id` (jalur R&D) atau
    `color_code` = kode pustaka (produk lama). Produk eksklusif = ber-`exclusive_customer_id`."""
    by_code = {c["code"]: c["id"] async for c in db.color_library.find({}, {"_id": 0, "id": 1, "code": 1})}
    out: Dict[str, Dict[str, Any]] = {}
    async for p in db.products.find(
            {"$or": [{"color_ref.id": {"$nin": ["", None]}}, {"color_code": {"$nin": ["", None]}}]},
            {"_id": 0, "id": 1, "sku": 1, "name": 1, "lifecycle": 1, "color_ref.id": 1, "color_code": 1,
             "exclusive_customer_id": 1, "exclusive_customer_name": 1, "special_order_number": 1, "supplier_colors": 1}):
        cid = (p.get("color_ref") or {}).get("id") or by_code.get(p.get("color_code") or "")
        if not cid:
            continue
        slot = out.setdefault(cid, {"general": [], "exclusive": []})
        slot["exclusive" if p.get("exclusive_customer_id") else "general"].append(p)
    return out


def is_customer_color(color: Dict[str, Any], usage: Dict[str, Any]) -> bool:
    """Warna pelanggan = dimiliki pelanggan, ATAU hanya dipakai produk eksklusif (tak satu pun produk umum)."""
    if color.get("exclusive_customer_id"):
        return True
    u = usage.get(color["id"]) or {}
    return bool(u.get("exclusive")) and not u.get("general")


async def list_colors(q: str = "", family: str = "", system: str = "",
                      status: str = "active", scope: str = "") -> List[Dict[str, Any]]:
    query: Dict[str, Any] = {}
    if status and status != "all":
        query["status"] = status
    if family:
        query["family"] = family
    if system:
        query["system"] = system
    rows = await db.color_library.find(query, {"_id": 0}).sort("code", 1).to_list(2000)
    if q:
        s = q.lower()
        rows = [r for r in rows
                if s in f"{r.get('code','')}{r.get('name','')}{r.get('factory_name','')}{r.get('family','')}".lower()]
    # MD-06 lanjutan — putaran labdip yang LEWAT tanggal butuh per warna (lencana merah di kartu).
    today = tanggal_buku()   # G1-I (X1-13) — tanggal WIB
    overdue: Dict[str, int] = {}
    async for smp in db.md_samples.find(
            {"color_target.color_id": {"$in": [r["id"] for r in rows]},
             "status": {"$nin": ["decided", "cancelled"]},
             "rounds": {"$elemMatch": {"result": {"$in": ["", None]}, "due_date": {"$gt": "", "$lt": today}}}},
            {"_id": 0, "color_target.color_id": 1, "rounds.result": 1, "rounds.due_date": 1}):
        cid = (smp.get("color_target") or {}).get("color_id", "")
        n = sum(1 for rd in smp.get("rounds") or []
                if not rd.get("result") and rd.get("due_date") and rd["due_date"] < today)
        if n:
            overdue[cid] = overdue.get(cid, 0) + n
    usage = await color_usage()
    for r in rows:
        r["labdip_overdue_count"] = overdue.get(r["id"], 0)
        r["is_customer_color"] = is_customer_color(r, usage)
    if scope == "internal":
        rows = [r for r in rows if not r["is_customer_color"]]
    elif scope == "customer":
        rows = [r for r in rows if r["is_customer_color"]]
    return [safe_doc(r) for r in rows]


async def list_customer_colors(visible_customer_ids: Optional[set] = None, customer_id: str = "") -> List[Dict[str, Any]]:
    """Tab "Warna Pelanggan": per pelanggan — warna milik pelanggan + warna yang dipakai produk eksklusifnya."""
    usage = await color_usage()
    colors = {c["id"]: c async for c in db.color_library.find({}, _COLOR_PROJ | {"exclusive_customer_id": 1, "exclusive_customer_name": 1})}
    groups: Dict[str, Dict[str, Any]] = {}

    def slot(cid: str, cname: str, color: Dict[str, Any]) -> Dict[str, Any]:
        g = groups.setdefault(cid, {"customer_id": cid, "customer_name": cname, "colors": {}})
        if not g["customer_name"] and cname:
            g["customer_name"] = cname
        u = usage.get(color["id"]) or {}
        reqs = color.get("use_requests") or []
        return g["colors"].setdefault(color["id"], {
            **{k: v for k, v in color.items() if k not in ("supplier_variants", "use_requests")},
            "owned": color.get("exclusive_customer_id") == cid, "products": [],
            "general_products_count": len(u.get("general") or []),
            "supplier_variants_count": len(color.get("supplier_variants") or []),
            "supplier_versions": [{"supplier_name": v.get("supplier_name", ""), "supplier_color_name": v.get("supplier_color_name", ""),
                                   "supplier_color_code": v.get("supplier_color_code", ""), "at": v.get("at", "")}
                                  for v in color.get("supplier_variants") or []],
            "grants": [{"id": r["id"], "target_customer_id": r.get("target_customer_id", ""),
                        "target_customer_name": r.get("target_customer_name", "")} for r in reqs if r.get("status") == "approved"],
            "pending_requests_count": sum(1 for r in reqs if r.get("status") == "pending")})

    for c in colors.values():
        if c.get("exclusive_customer_id"):
            slot(c["exclusive_customer_id"], c.get("exclusive_customer_name", ""), c)
    for color_id, u in usage.items():
        c = colors.get(color_id)
        if not c:
            continue
        for p in u.get("exclusive") or []:
            row = slot(p["exclusive_customer_id"], p.get("exclusive_customer_name", ""), c)
            row["products"].append({"id": p["id"], "sku": p.get("sku", ""), "name": p.get("name", ""),
                                    "lifecycle": p.get("lifecycle", ""), "special_order_number": p.get("special_order_number", ""),
                                    "supplier_colors": [{"supplier_name": s.get("supplier_name", ""), "supplier_color_name": s.get("supplier_color_name", ""),
                                                         "supplier_color_code": s.get("supplier_color_code", ""), "at": s.get("at", "")}
                                                        for s in p.get("supplier_colors") or []]})
    names = {x["id"]: x.get("name", "") async for x in db.customers.find({"id": {"$in": list(groups)}}, {"_id": 0, "id": 1, "name": 1})}
    out = []
    for cid, g in groups.items():
        if visible_customer_ids is not None and cid not in visible_customer_ids:
            continue
        if customer_id and cid != customer_id:
            continue
        rows = sorted(g["colors"].values(), key=lambda r: (not r["owned"], r.get("code", "")))
        out.append({"customer_id": cid, "customer_name": names.get(cid) or g["customer_name"] or cid, "colors": rows})
    return sorted(out, key=lambda g: g["customer_name"].lower())


async def _pantone(raw: Any) -> str:
    from services import rnd_flow_service as _flow
    try:
        return _flow.normalize_pantone(raw or "")
    except _flow.FlowError as exc:
        raise ValueError(str(exc)) from exc


async def warna_target(row: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Potret satu warna yang DIMINTA — satu pintu untuk pesanan khusus, permintaan desain, dan R&D (G1-A).

    `color_id`/`code` → warna Pustaka; selain itu warna BEBAS (belum ada di Pustaka): cukup nama, hex, atau kode Pantone
    (tidak ada yang wajib selain salah satunya). Baris kosong → {}. Pustaka untuk warna bebas lahir saat labdip di-ACC
    (`rnd_flow_service.color_from_labdip`). Isian tidak sah → ValueError berkalimat siap tampil."""
    r = row or {}
    teks = {k: str(r.get(k) or "").strip() for k in ("color_id", "code", "name", "hex", "pantone_code", "family", "note")}
    catatan = {"note": teks["note"]} if teks["note"] else {}
    if teks["color_id"] or teks["code"]:
        q = {"id": teks["color_id"]} if teks["color_id"] else {"code": teks["code"].upper()}
        warna = await db.color_library.find_one(q, {"_id": 0})
        if not warna:
            raise ValueError(
                "Warna target tidak ada di Pustaka Warna. Pilih dari pustaka "
                "(Produk & Harga → Pustaka Warna) — warna tidak boleh diketik bebas.")
        from services import rnd_flow_service as _flow
        return {"color_id": warna["id"], "code": warna.get("code", ""), "name": warna.get("name", ""),
                "hex": warna.get("hex", ""), "pantone_code": _flow.pantone_of(warna), **catatan}
    if not (teks["name"] or teks["hex"] or teks["pantone_code"]):
        if catatan:
            raise ValueError("Isi nama, hex, atau kode Pantone warna — catatan saja belum menunjukkan warnanya.")
        return {}
    hex_norm = normalize_hex(teks["hex"])
    if teks["hex"] and not hex_norm:
        raise ValueError("Hex warna target tidak sah (6 digit, mis. #1A2B3C).")
    pantone = await _pantone(teks["pantone_code"])
    hex_ = f"#{hex_norm}" if hex_norm else ""
    return {"color_id": "", "code": "", "name": teks["name"] or pantone or hex_, "hex": hex_,
            "pantone_code": pantone, "family": teks["family"], "new_color": True, **catatan}


async def create_color(data: Dict[str, Any], actor_name: str = "") -> Dict[str, Any]:
    code = (data.get("code") or "").strip().upper()
    name = (data.get("name") or "").strip()
    if not code:
        raise ValueError("Kode warna wajib diisi")
    if not name:
        raise ValueError("Nama warna wajib diisi")
    hex_norm = normalize_hex(data.get("hex") or "")
    if not hex_norm:
        raise ValueError("Hex warna tidak valid (harus 6 digit, mis. #1A2B3C)")
    if await db.color_library.find_one({"code": code}, {"_id": 0}):
        raise ValueError(f"Kode warna '{code}' sudah digunakan")
    system = (data.get("system") or "KN").strip().upper()
    if system not in VALID_SYSTEMS:
        system = "KN"
    doc = {
        "id": new_id(PREFIX),
        "code": code,
        "name": name,
        "factory_name": (data.get("factory_name") or "").strip(),
        "hex": f"#{hex_norm}",
        "system": system,
        "family": (data.get("family") or "").strip() or "Lainnya",
        # UAT 24 Okt (P3.5) — kode Pantone eksplisit (wajib untuk labdip ke supplier).
        "pantone_code": await _pantone(data.get("pantone_code")),
        **(await _customer_owner(data.get("exclusive_customer_id") or "")),
        "exclusive_source": {"kind": "manual", "at": now_iso()} if data.get("exclusive_customer_id") else {},
        "status": "active",
        "created_by": actor_name,
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    await db.color_library.insert_one(doc)
    return safe_doc(doc)


async def update_color(color_id: str, patch: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    upd: Dict[str, Any] = {}
    if patch.get("name") is not None:
        upd["name"] = str(patch["name"]).strip()
        if not upd["name"]:
            raise ValueError("Nama warna wajib diisi")
    if patch.get("factory_name") is not None:
        upd["factory_name"] = str(patch["factory_name"]).strip()
    if patch.get("hex") is not None:
        hex_norm = normalize_hex(patch["hex"])
        if not hex_norm:
            raise ValueError("Hex warna tidak valid")
        upd["hex"] = f"#{hex_norm}"
    if patch.get("family") is not None:
        upd["family"] = str(patch["family"]).strip() or "Lainnya"
    if patch.get("pantone_code") is not None:
        upd["pantone_code"] = await _pantone(patch["pantone_code"])
    if patch.get("system") is not None:
        sysv = str(patch["system"]).strip().upper()
        upd["system"] = sysv if sysv in VALID_SYSTEMS else "KN"
    if patch.get("status") is not None:
        upd["status"] = str(patch["status"]).strip()
        if upd["status"] not in VALID_STATUSES:
            raise ValueError("Status warna harus 'active' atau 'inactive'")
    if patch.get("exclusive_customer_id") is not None:
        upd.update(await _customer_owner(patch["exclusive_customer_id"]))
        upd["exclusive_source"] = {"kind": "manual", "at": now_iso()} if upd["exclusive_customer_id"] else {}
    if not upd:
        return safe_doc(await db.color_library.find_one({"id": color_id}, {"_id": 0}))
    upd["updated_at"] = now_iso()
    await db.color_library.update_one({"id": color_id}, {"$set": upd})
    return safe_doc(await db.color_library.find_one({"id": color_id}, {"_id": 0}))


async def delete_color(color_id: str) -> Dict[str, Any]:
    res = await db.color_library.update_one(
        {"id": color_id}, {"$set": {"status": "inactive", "updated_at": now_iso()}})
    if res.matched_count == 0:
        raise ValueError("Warna tidak ditemukan")
    return {"deleted": True, "id": color_id}


async def nearest(hex_value: str, limit: int = 8, kecuali: Iterable[str] = ()) -> Dict[str, Any]:
    """Cari warna terdekat by hex (ΔE redmean sederhana); `kecuali` = id warna yang tidak ditawarkan."""
    target = hex_to_rgb(hex_value)
    if target is None:
        raise ValueError("Hex tidak valid (mis. #1A2B3C)")
    rows = await db.color_library.find(
        {"status": "active"}, {"_id": 0}).to_list(5000)
    scored = []
    for r in rows:
        rgb = hex_to_rgb(r.get("hex", ""))
        if rgb is None or r.get("id") in kecuali:
            continue
        d = color_distance(target, rgb)
        scored.append({**safe_doc(r), "distance": round(d, 2)})
    scored.sort(key=lambda x: x["distance"])
    top = scored[: max(1, min(limit, 24))]
    return {
        "query_hex": f"#{normalize_hex(hex_value)}",
        "nearest_id": top[0]["id"] if top else None,
        "results": top,
    }


# ── Keterkaitan warna internal ↔ versi supplier ↔ master produk ↔ sample R&D ────────────────
_COLOR_PROJ = {"_id": 0, "id": 1, "code": 1, "name": 1, "hex": 1, "family": 1, "system": 1, "status": 1,
               "factory_name": 1, "supplier_variants": 1, "exclusive_customer_id": 1, "exclusive_customer_name": 1,
               "exclusive_source": 1, "use_requests": 1, "pantone_code": 1, "source": 1}


async def _products_of_color(color_id: str) -> List[Dict[str, Any]]:
    """Produk master yang lahir dari spesifikasi ber-warna target ini (jalur utama R&D → produk)."""
    return (await _products_of_colors([color_id])).get(color_id, [])


async def _products_of_colors(color_ids: List[str]) -> Dict[str, List[Dict[str, Any]]]:
    """Versi batch: {color_id: [produk]} — satu query spesifikasi + satu query produk untuk semua warna."""
    specs = await db.md_specs.find({"color_target.color_id": {"$in": color_ids}, "product_id": {"$nin": ["", None]}},
                                   {"_id": 0, "id": 1, "number": 1, "product_id": 1, "status": 1,
                                    "color_target.color_id": 1}).to_list(2000)
    by_pid = {s["product_id"]: s for s in specs}
    if not by_pid:
        return {}
    prods = await db.products.find({"id": {"$in": list(by_pid)}},
                                   {"_id": 0, "id": 1, "sku": 1, "name": 1, "lifecycle": 1, "template_id": 1,
                                    "variant_attrs": 1, "is_active": 1}).to_list(len(by_pid) + 1)
    tpl_ids = list({p.get("template_id") for p in prods if p.get("template_id")})
    tpls = {t["id"]: t for t in await db.product_templates.find({"id": {"$in": tpl_ids}}, {"_id": 0, "id": 1, "name": 1}).to_list(len(tpl_ids) + 1)} if tpl_ids else {}
    out: Dict[str, List[Dict[str, Any]]] = {}
    for p in prods:
        s = by_pid.get(p["id"], {})
        out.setdefault(s["color_target"]["color_id"], []).append({"id": p["id"], "sku": p.get("sku", ""), "name": p.get("name", ""), "lifecycle": p.get("lifecycle", ""),
                    "variant_attrs": p.get("variant_attrs") or {}, "template_name": (tpls.get(p.get("template_id")) or {}).get("name", ""),
                    "spec_id": s.get("id", ""), "spec_number": s.get("number", ""), "via": "spesifikasi"})
    return out


async def _samples_of_color(color_id: str) -> List[Dict[str, Any]]:
    rows = await db.md_samples.find({"color_target.color_id": color_id},
                                     {"_id": 0, "id": 1, "number": 1, "title": 1, "status": 1, "sample_types": 1,
                                      "decision.supplier_id": 1, "decision.supplier_name": 1, "decision.supplier_color_name": 1,
                                      "decision.supplier_color_code": 1, "decision.decided_at": 1, "decision.product_sku": 1,
                                      "created_at": 1}).sort("created_at", -1).to_list(200)
    return [{"id": r["id"], "number": r.get("number", ""), "title": r.get("title", ""), "status": r.get("status", ""),
             "sample_types": r.get("sample_types") or [], "decision": r.get("decision") or {}, "created_at": r.get("created_at", "")}
            for r in rows]


async def color_links(color_id: str) -> Dict[str, Any]:
    color = await db.color_library.find_one({"id": color_id}, _COLOR_PROJ)
    if not color:
        raise ValueError("Warna tidak ditemukan.")
    products = await _products_of_color(color_id)
    samples = await _samples_of_color(color_id)
    # produk yang lahir dari sample pemenang supplier X → dilekatkan ke versi supplier X
    variants = []
    for v in color.get("supplier_variants") or []:
        smp = next((s for s in samples if s["id"] == v.get("sample_id")), None)
        prod_sku = ((smp or {}).get("decision") or {}).get("product_sku", "")
        variants.append({**v, "sample_status": (smp or {}).get("status", ""),
                         "products": [p for p in products if prod_sku and p["sku"] == prod_sku]})
    return {"color": {k: v for k, v in color.items() if k != "supplier_variants"}, "supplier_variants": variants,
            "products": products, "samples": samples}


async def list_supplier_variants() -> List[Dict[str, Any]]:
    """Daftar rata semua versi warna supplier — satu baris per (warna internal × supplier)."""
    cols = await db.color_library.find({"supplier_variants.0": {"$exists": True}}, _COLOR_PROJ).to_list(2000)
    prods_by_color = await _products_of_colors([c["id"] for c in cols]) if cols else {}
    smp_ids = [v.get("sample_id") for c in cols for v in c.get("supplier_variants") or [] if v.get("sample_id")]
    smps = {s["id"]: s for s in await db.md_samples.find({"id": {"$in": smp_ids}}, {"_id": 0, "id": 1, "status": 1, "decision.product_sku": 1}).to_list(len(smp_ids) + 1)} if smp_ids else {}
    out: List[Dict[str, Any]] = []
    for c in cols:
        prods = prods_by_color.get(c["id"], [])
        for v in c.get("supplier_variants") or []:
            smp = smps.get(v.get("sample_id"), {})
            sku = (smp.get("decision") or {}).get("product_sku", "")
            out.append({"supplier_color_name": "", **v, "color_id": c["id"], "color_code": c.get("code", ""), "color_name": c.get("name", ""),
                        "hex": c.get("hex", ""), "family": c.get("family", ""), "color_status": c.get("status", ""),
                        "sample_status": smp.get("status", ""),
                        "products": [{"id": p["id"], "sku": p["sku"], "name": p["name"], "lifecycle": p["lifecycle"]} for p in prods if sku and p["sku"] == sku],
                        "color_products_count": len(prods)})
    out.sort(key=lambda r: r.get("at", ""), reverse=True)
    return out


async def sync_product_colors(product_id: str) -> Optional[Dict[str, Any]]:
    """Denormalisasi 'dua warna' ke master produk: warna internal (color_ref), versi warna supplier
    (supplier_colors, dilabeli supplier) & supplier pemenang R&D (rnd_supplier) — dibaca semua menu
    (MD, Pembelian RFQ/PO, pemilih produk, katalog) tanpa join."""
    prod = await db.products.find_one({"id": product_id}, {"_id": 0, "id": 1, "sku": 1})
    if not prod:
        return None
    spec = await db.md_specs.find_one({"product_id": product_id}, {"_id": 0, "id": 1, "number": 1, "color_target": 1, "sample_ids": 1})
    color_id = ((spec or {}).get("color_target") or {}).get("color_id") or ""
    patch: Dict[str, Any] = {"color_ref": None, "supplier_colors": [], "rnd_supplier": None,
                             "rnd_spec_number": (spec or {}).get("number", "")}
    if color_id:
        col = await db.color_library.find_one({"id": color_id}, _COLOR_PROJ)
        if col:
            patch["color_ref"] = {"id": col["id"], "code": col.get("code", ""), "name": col.get("name", ""),
                                  "hex": col.get("hex", ""), "factory_name": col.get("factory_name", "")}
            patch["supplier_colors"] = [{"supplier_id": v.get("supplier_id", ""), "supplier_name": v.get("supplier_name", ""),
                                         "supplier_color_name": v.get("supplier_color_name", ""),
                                         "supplier_color_code": v.get("supplier_color_code", ""),
                                         "sample_number": v.get("sample_number", ""), "at": v.get("at", "")}
                                        for v in (col.get("supplier_variants") or [])]
    smp = await db.md_samples.find_one({"$or": [{"decision.product_id": product_id}, {"decision.product_sku": prod.get("sku", "")},
                                                 {"spec_id": (spec or {}).get("id", "-"), "status": "decided"}]},
                                       {"_id": 0, "number": 1, "decision": 1}, sort=[("decision.decided_at", -1)])
    dec = (smp or {}).get("decision") or {}
    if dec.get("supplier_id"):
        patch["rnd_supplier"] = {"id": dec["supplier_id"], "name": dec.get("supplier_name", ""), "sample_number": (smp or {}).get("number", ""),
                                 "supplier_color_name": dec.get("supplier_color_name", ""), "supplier_color_code": dec.get("supplier_color_code", ""),
                                 "contract_number": dec.get("contract_number", ""), "price": dec.get("price")}
        # versi warna pemenang ditaruh paling depan
        patch["supplier_colors"].sort(key=lambda v: 0 if v["supplier_id"] == dec["supplier_id"] else 1)
    await db.products.update_one({"id": product_id}, {"$set": patch})
    return patch


async def backfill_product_colors() -> int:
    ids = {s["product_id"] async for s in db.md_specs.find({"product_id": {"$nin": ["", None]}}, {"_id": 0, "product_id": 1})}
    n = 0
    for pid in ids:
        if await sync_product_colors(pid):
            n += 1
    return n
