"""Fulfillment & ATP service (Fase 1 / Sub-fase 1.4 — ATP & Fulfillment Modes).

Mengklasifikasikan SUMBER PEMENUHAN per baris Sales Order (KN_16 §2) di atas
model inventory Roll-as-SSOT (KN_15):

  - from_stock     : stok on-hand milik entitas penjual cukup (available).
  - from_incoming  : sebagian/seluruh dipeg ke barang masuk (PO open / in-transit) → ATP.
  - inter_company  : kekurangan dapat dipenuhi dari stok entitas LAIN (perlu transfer antar-entitas).
  - backorder      : tidak ada sumber → menunggu stok (waiting_stock).

Siap dijanjikan (ATP) dan semua angka stok di sini dari satu layanan: `stock_figures.BahanStok` (STOK-1).

Catatan konsistensi (RC-1/RC-10): service ini READ-ONLY (tidak memutasi stok).
Klasifikasi dipakai oleh preview-allocation (POS) & Inventory Status Board agar
Sales tahu risiko pemenuhan SEBELUM order dibuat. Reservasi nyata tetap di
roll_service.allocate_and_reserve_rolls (owner-scoped) saat order dibuat.
"""
import asyncio
from typing import Any, Dict, List, Optional, Set
from db import db
from core_utils import DEFAULT_ENTITY_ID

EPS = 0.001


async def _entity_map() -> Dict[str, Dict[str, Any]]:
    return {e["id"]: e for e in await db.business_entities.find({}, {"_id": 0}).to_list(200)}


def _entity_label(entities: Dict[str, Dict[str, Any]], eid: str) -> str:
    e = entities.get(eid, {})
    return e.get("short_name") or e.get("legal_name") or eid


async def build_supply_index(
    product_ids: Optional[List[str]] = None,
    registered_only: bool = False,
    b: Any = None,
) -> Dict[str, Dict[str, Any]]:
    """Indeks pasokan per barang → PT → gudang: `{barang: {PT: {available, reserved, on_hand, incoming, atp, committed, makloon_reserved, pilih_roll,
    available_rolls, pending_demand, warehouses: {gudang: {…}}}}}`. Semua angkanya dari `stock_figures.BahanStok` (`b`, dibaca di sini bila tidak
    diberikan): `incoming` = di jalan yang belum dipesan + akan datang dalam batas hari, `atp` = siap dijanjikan. Hanya gudang yang dihitung;
    `registered_only` dipertahankan untuk pemanggil lama, hasilnya sama."""
    from services.stock_figures import bahan
    b = b or await bahan(product_ids or None)
    kosong = {"available": 0.0, "reserved": 0.0, "on_hand": 0.0, "makloon_reserved": 0.0, "pilih_roll": 0.0, "committed": 0.0, "available_rolls": 0}
    supply: Dict[str, Dict[str, Any]] = {}

    def isi(pid: str, pts: Set[str], whs: Optional[Set[str]], ke: Dict[str, Any]) -> None:
        s = b.siap(pid, pts, whs)
        ke.update(incoming=round(s["di_jalan"]["qty"] + s["akan_datang"]["qty"], 2), pending_demand=s["menunggu"]["qty"], atp=s["qty"],
                  **{k: round(ke[k], 2) for k in ("available", "reserved", "on_hand", "committed", "makloon_reserved", "pilih_roll")})

    for i, pid in enumerate(sorted(b.barang())):
        if i % 500 == 499:
            await asyncio.sleep(0)   # puluhan ribu barang: permintaan lain tetap dilayani di sela hitungan
        ents = supply.setdefault(pid, {})
        for s in b.segs.get(pid, ()):
            ent = ents.setdefault(s["owner_entity_id"] or DEFAULT_ENTITY_ID, {**kosong, "warehouses": {}})
            wh = ent["warehouses"].setdefault(s["warehouse_id"], dict(kosong))
            for x in (ent, wh):
                x["available"] += s["available_qty"]
                x["reserved"] += s["reserved_qty"]
                x["on_hand"] += s["on_hand_qty"]
                x["makloon_reserved"] += s["makloon_reserved_qty"]
                x["pilih_roll"] += s["pilih_roll_qty"]
                x["committed"] += s["committed_qty"] + s["picked_qty"] + s["packed_qty"]
                x["available_rolls"] += int(s["available_rolls"])
        for r in b.datang.get(pid, ()):
            ent = ents.setdefault(r["owner_entity_id"] or DEFAULT_ENTITY_ID, {**kosong, "warehouses": {}})
            if r.get("warehouse_id"):
                ent["warehouses"].setdefault(r["warehouse_id"], dict(kosong))
        for eid, ent in ents.items():
            isi(pid, {eid}, None, ent)
            for wid, wh in ent["warehouses"].items():
                isi(pid, {eid}, {wid}, wh)
    return supply


def _classify_one(
    pid: str, qty: float, entity_id: str,
    supply: Dict[str, Any], products: Dict[str, Any], entities: Dict[str, Any],
) -> Dict[str, Any]:
    """Klasifikasi 1 baris → mode + breakdown + ATP + peluang inter-entitas."""
    prod = products.get(pid, {})
    ents = supply.get(pid, {})
    own = ents.get(entity_id, {"available": 0.0, "incoming": 0.0, "atp": 0.0})
    own_available = float(own.get("available", 0) or 0)
    own_incoming = float(own.get("incoming", 0) or 0)
    own_atp = round(own_available + own_incoming, 2)

    # Stok entitas lain (peluang inter-company)
    cross_entity: List[Dict[str, Any]] = []
    other_available_total = 0.0
    for eid, data in ents.items():
        if eid == entity_id:
            continue
        av = float(data.get("available", 0) or 0)
        if av > EPS:
            cross_entity.append({
                "entity_id": eid,
                "entity_name": _entity_label(entities, eid),
                "available_qty": round(av, 2),
            })
            other_available_total += av
    cross_entity.sort(key=lambda x: -x["available_qty"])

    # Waterfall alokasi (severity meningkat): stok → incoming → inter-entitas → backorder
    need = float(qty)
    from_stock = min(need, own_available); need -= from_stock
    from_incoming = min(need, own_incoming); need -= from_incoming
    inter_company = min(need, other_available_total); need -= inter_company
    backorder = round(max(0.0, need), 2)

    from_stock = round(from_stock, 2)
    from_incoming = round(from_incoming, 2)
    inter_company = round(inter_company, 2)

    if backorder > EPS:
        primary_mode = "backorder"
    elif inter_company > EPS:
        primary_mode = "inter_company"
    elif from_incoming > EPS:
        primary_mode = "from_incoming"
    else:
        primary_mode = "from_stock"

    fulfillable_qty = round(float(qty) - backorder, 2)
    explanation = _explain(primary_mode, qty, from_stock, from_incoming, inter_company,
                           backorder, own_available, own_incoming, cross_entity)
    if own_available + EPS < float(qty) and own.get("draf_qty"):
        from services.repair_order_service import kalimat_draf
        explanation += " " + kalimat_draf(own["draf_qty"], own["draf_nomor"], prod.get("base_unit", "meter"))

    return {
        "product_id": pid,
        "sku": prod.get("sku", ""),
        "product_name": prod.get("name", ""),
        "unit": prod.get("base_unit", "meter"),
        "requested_qty": round(float(qty), 2),
        "own_available": round(own_available, 2),
        **{k: round(float(own.get(asal) or 0), 2) if own_available + EPS < float(qty) else 0.0
           for k, asal in (("mutu_tahan_qty", "mutu_tahan"), ("belum_diisi_qty", "belum_diisi"))},
        "own_incoming": round(own_incoming, 2),
        "own_atp": own_atp,
        "other_entity_available": round(other_available_total, 2),
        "breakdown": {
            "from_stock": from_stock,
            "from_incoming": from_incoming,
            "inter_company": inter_company,
            "backorder": backorder,
        },
        "primary_mode": primary_mode,
        "can_fulfill_from_stock": own_available + EPS >= float(qty),
        "fulfillable_qty": fulfillable_qty,
        "cross_entity": cross_entity,
        "explanation": explanation,
    }


def _explain(mode, qty, fs, fi, ic, bo, own_av, own_inc, cross) -> str:
    if mode == "from_stock":
        return f"Stok on-hand cukup ({own_av:g}). Dapat langsung direservasi."
    if mode == "from_incoming":
        return (f"{f'{fs:g} dari stok, ' if fs else ''}{fi:g} dari barang yang akan datang "
                f"(masih bebas {own_inc:g}).")
    if mode == "inter_company":
        names = ", ".join(c["entity_name"] for c in cross) or "entitas lain"
        return (f"Kekurangan {ic:g} dapat dipenuhi dari {names} (transfer antar-entitas). "
                f"Stok sendiri {own_av:g}, incoming {own_inc:g}.")
    return (f"Kekurangan {bo:g} tidak ada sumber (stok {own_av:g} + incoming {own_inc:g} "
            f"+ entitas lain belum cukup) → Pending, menunggu barang datang.")


async def _sesuai_tokonya(supply: Dict[str, Any], product_ids: List[str], customer_id: str) -> None:
    """Pratinjau POS (`preview-allocation`) menjawab sama dengan saat pesanannya disimpan. "Tersedia" sudah tanpa roll yang tidak bisa dipesan toko mana
    pun (`stock_figures.segments`); yang ditambahkan di sini: roll yang memang disisihkan untuk toko ini, dan nomor draf perbaikan yang memegang
    kainnya (`draf_qty`/`draf_nomor`), untuk penjelasannya."""
    from services.keadaan_roll import di_luar_tersedia
    for r in await di_luar_tersedia(product_ids):
        ent = (supply.get(r["product_id"]) or {}).get(r["owner_entity_id"])
        if ent is None:
            continue
        if customer_id and r["pemilik_sisihan"] == customer_id and r["bisa_pemiliknya"]:
            ent["available"] = round(float(ent.get("available") or 0) + r["qty"], 2)
        elif r["sebab"] == "draf":
            ent["draf_qty"] = round(ent.get("draf_qty", 0.0) + r["qty"], 2)
            ent.setdefault("draf_nomor", set()).add(r["draf"])


async def _kurangi_di_bawah_batas(supply: Dict[str, Any], product_ids: List[str], entity_id: str, customer_id: str) -> None:
    """LN-012 — kain PT penjual yang mutunya di bawah batas toko tidak akan dibagikan ke pesanannya, jadi tidak ditawarkan di pratinjaunya."""
    from services import roll_service
    from services.stok_pilih_roll import minimum_toko
    minimum = await minimum_toko(customer_id)
    for pid in dict.fromkeys(product_ids) if minimum else ():
        ent = (supply.get(pid) or {}).get(entity_id)
        n, kosong = await roll_service.mutu_tertahan(pid, entity_id, "", customer_id, minimum) if ent else (0.0, 0.0)
        if n + kosong > EPS:
            ent.update(available=round(max(0.0, float(ent.get("available") or 0) - n - kosong), 2), mutu_tahan=n, belum_diisi=kosong)


async def classify_lines(items: List[Dict[str, Any]], entity_id: str, customer_id: str = "") -> Dict[str, Any]:
    """Klasifikasi daftar baris order untuk preview-allocation (READ-ONLY)."""
    entity_id = entity_id or DEFAULT_ENTITY_ID
    product_ids = [it.get("product_id") for it in items if it.get("product_id")]
    products = {p["id"]: p for p in await db.products.find(
        {"id": {"$in": product_ids}} if product_ids else {}, {"_id": 0}).to_list(2000)}
    entities = await _entity_map()
    supply = await build_supply_index(product_ids or None)
    await _sesuai_tokonya(supply, product_ids, customer_id)
    await _kurangi_di_bawah_batas(supply, product_ids, entity_id, customer_id)
    # G5-B — yang akan datang = yang masih BEBAS (`pasokan_bebas`: angka yang dilihat sales dan yang diikat saat pesanan
    # disimpan). Dulu seluruh PO terbuka, jadi kedatangan yang sudah milik pesanan lain masih ditulis "terpenuhi".
    from services import pasokan_bebas
    for ents in supply.values():
        for ent in ents.values():
            ent["incoming"] = 0.0
    for r in await pasokan_bebas.baris(product_ids):
        if pasokan_bebas.bisa_dijanjikan(r):
            ent = supply.setdefault(r["product_id"], {}).setdefault(
                r["owner_entity_id"] or DEFAULT_ENTITY_ID, {"available": 0.0, "incoming": 0.0})
            ent["incoming"] = round(ent["incoming"] + r["qty_bebas"], 2)

    lines: List[Dict[str, Any]] = []
    for it in items:
        pid = it.get("product_id")
        qty = float(it.get("quantity", 0) or 0)
        if not pid:
            continue
        lines.append(_classify_one(pid, qty, entity_id, supply, products, entities))

    modes_count: Dict[str, int] = {"from_stock": 0, "from_incoming": 0, "inter_company": 0, "backorder": 0}
    for ln in lines:
        modes_count[ln["primary_mode"]] = modes_count.get(ln["primary_mode"], 0) + 1

    return {
        "entity_id": entity_id,
        "entity_name": _entity_label(entities, entity_id),
        "lines": lines,
        "summary": {
            "total_lines": len(lines),
            "modes_count": modes_count,
            "all_from_stock": all(ln["primary_mode"] == "from_stock" for ln in lines) if lines else True,
            "has_backorder": any(ln["primary_mode"] == "backorder" for ln in lines),
            "has_intercompany": any(ln["primary_mode"] == "inter_company" for ln in lines),
            "has_incoming": any(ln["primary_mode"] == "from_incoming" for ln in lines),
        },
    }


async def status_board(
    product_id: Optional[str] = None,
    owner_entity_id: Optional[str] = None,
    visible_entity_ids: Optional[List[str]] = None,
    cross_entity_detail: bool = True,
    registered_only: bool = False,
    product_ids: Optional[List[str]] = None,
    pt_dikenal: Optional[List[str]] = None,
    gudang: Optional[List[str]] = None,
    b: Any = None,
    rinci: bool = True,
    terbatas: bool = False,
) -> List[Dict[str, Any]]:
    """Layar Stok, satu baris per barang (STOK-1): `kartu` (tujuh angka), `sisa` (belum bisa dipakai, per sebab), `di_gudang`, dan `siap` (siap
    dijanjikan) dari `stock_figures.BahanStok`, menurut PT (`owner_entity_id` atau `visible_entity_ids`; None = semua) dan `gudang` yang dilihat.
    Kunci `total_*` = angka yang sama dalam satu bilangan, untuk pembaca lama.

      * E5.1 (keputusan pemilik #1) — `cross_entity_detail=False` (sales, gudang): `by_entity` hanya PT sendiri; PT lain hanya jumlahnya di
        `global_total` dan `other_entities_available`, tanpa rincian gudang.
      * T-43 — `other_entities_available` = Tersedia di PT di luar yang dibuka. `pt_lain` = PT pemiliknya, hanya PT yang ditugaskan pada
        pembacanya (`pt_dikenal`; lintas PT = semua).
      * W13 — `terbatas`: roll di gudang lain disebut jumlahnya saja (`gudang_lain`).
      * `rinci=False` = tanpa `by_entity`, untuk hitungan semua barang sekaligus."""
    from services import stock_figures as sf
    if product_id:
        product_ids = [product_id]
    if product_ids is not None and not product_ids:
        return []
    products = {p["id"]: p for p in await db.products.find(   # G5-D — `product_ids` = barang di satu halaman
        {"id": {"$in": product_ids}} if product_ids else {}, {"_id": 0, "id": 1, "sku": 1, "name": 1, "base_unit": 1, "image": 1}).to_list(None)}
    b = b or await sf.bahan(product_ids)
    entities, ada = await _entity_map(), b.barang()
    pts = {owner_entity_id} if owner_entity_id and owner_entity_id != "all" else None if visible_entity_ids is None else set(visible_entity_ids)
    whs = None if gudang is None else set(gudang)
    supply = await build_supply_index(b=b) if rinci else {}
    warehouses = {w["id"]: w for w in await db.warehouses.find({}, {"_id": 0, "id": 1, "name": 1, "city": 1}).to_list(None)} if rinci else {}

    def angka(pid: str) -> Dict[str, Any]:
        segs = b.segs.get(pid, ())
        ss = [x for x in segs if (pts is None or x["owner_entity_id"] in pts) and (whs is None or x["warehouse_id"] in whs)]
        k, siap = b.kartu(pid, pts, whs), b.siap(pid, pts, whs)
        t = {x: round(sum(y[x] for y in ss), 2) for x in ("available_qty", "on_hand_qty", "reserved_qty", "makloon_reserved_qty", "pilih_roll_qty")}
        t["committed"] = round(sum(y["committed_qty"] + y["picked_qty"] + y["packed_qty"] for y in ss), 2)
        semua = b.siap(pid) if pts is not None or whs is not None else siap
        per_pt: Dict[str, float] = {}
        for x in segs:
            per_pt[x["owner_entity_id"]] = per_pt.get(x["owner_entity_id"], 0.0) + max(x["available_qty"], 0.0)
        lain = [{"entity_id": e, "entity_name": _entity_label(entities, e), "available": round(n, 2)} for e, n in per_pt.items()
                if pts is not None and e not in pts and n > EPS]
        by_entity = []
        for eid, ent in (supply.get(pid) or {}).items():
            whr = {w: v for w, v in ent["warehouses"].items() if whs is None or w in whs}
            if (pts is not None and eid not in pts) or (whs is not None and not whr):
                continue
            if whs is not None:   # T-41 — angka PT itu hanya di gudang yang dilihat
                ent = {x: round(sum(float(v.get(x) or 0) for v in whr.values()), 2) for x in next(iter(whr.values()))}
            by_entity.append({"entity_id": eid, "entity_name": _entity_label(entities, eid), **{x: ent[x] for x in _PER_PT},
                              "by_warehouse": sorted(({"warehouse_id": w, "warehouse_name": (warehouses.get(w) or {}).get("name", w),
                                                       "warehouse_city": (warehouses.get(w) or {}).get("city", ""), **{x: v[x] for x in _PER_GUDANG}}
                                                      for w, v in whr.items()), key=lambda x: -x["available"])})
        by_entity.sort(key=lambda x: -x["available"])
        on_hand = round(sum(x["on_hand_qty"] for x in segs), 2)
        berisi = sum(1 for n in per_pt.values() if n > EPS)
        return {
            **k, "siap": siap, **({"gudang_lain": sf.gudang_lain(b, pid, {"entity_ids": pts or entities, "warehouse_ids": gudang})} if terbatas else {}),
            "total_on_hand": t["on_hand_qty"], "total_available": t["available_qty"], "total_reserved": t["reserved_qty"], "total_committed": t["committed"],
            "total_incoming": round(siap["di_jalan"]["qty"] + siap["akan_datang"]["qty"], 2), "total_atp": siap["qty"],
            "total_pending_demand": siap["menunggu"]["qty"], "total_available_rolls": k["kartu"]["tersedia"]["rolls"],
            "total_makloon_reserved": t["makloon_reserved_qty"], "total_pilih_roll": t["pilih_roll_qty"],
            "total_hold": round(max(t["on_hand_qty"] - t["available_qty"] - t["reserved_qty"] - t["committed"] - t["makloon_reserved_qty"] - t["pilih_roll_qty"], 0.0), 2),
            "entities_with_stock": sum(1 for e, n in per_pt.items() if n > EPS and (pts is None or e in pts)) if cross_entity_detail else berisi,
            "has_intercompany_opportunity": bool(lain), "other_entities_available": round(sum(x["available"] for x in lain), 2),
            "pt_lain": sorted((x for x in lain if cross_entity_detail or x["entity_id"] in (pt_dikenal or [])), key=lambda x: -x["available"]),
            "global_total": {"on_hand": on_hand, "available": semua["tersedia"]["qty"], "reserved": round(sum(x["reserved_qty"] for x in segs), 2),
                             "incoming": round(semua["di_jalan"]["qty"] + semua["akan_datang"]["qty"], 2), "atp": semua["qty"],
                             "available_rolls": semua["tersedia"]["rolls"], "entities_with_stock": berisi},
            "detail_scope": "group" if cross_entity_detail else "own_entity", "by_entity": by_entity}

    rows: List[Dict[str, Any]] = []
    kosong: Optional[Dict[str, Any]] = None   # G5-D — barang tanpa stok dan tanpa barang datang; isinya sama untuk semua
    for i, (pid, prod) in enumerate(products.items()):
        if i % 500 == 499:
            await asyncio.sleep(0)   # puluhan ribu barang: permintaan lain tetap dilayani di sela hitungan
        if pid not in ada:
            kosong = kosong or angka(pid)
        rows.append({"product_id": pid, "sku": prod.get("sku", ""), "product_name": prod.get("name", ""), "unit": prod.get("base_unit", "meter"),
                     "image": prod.get("image", ""), **(angka(pid) if pid in ada else kosong)})
    rows.sort(key=lambda r: r["product_name"])
    return rows


_PER_GUDANG = ("on_hand", "available", "reserved", "incoming", "atp", "committed", "available_rolls", "pending_demand")
_PER_PT = (*_PER_GUDANG, "makloon_reserved", "pilih_roll")
