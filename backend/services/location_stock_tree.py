"""L10 LN-100/LN-102 — stok per alamat fisik (Lokasi → Gudang → Zona → Lemari → Rak → Bin).

Sumber tunggal: saldo roll (`inventory_rolls.length_remaining` + status) — bukan snapshot + mutasi.
Induk = jumlah anak karena semua tingkat dihitung dari baris roll yang sama. Owner bukan lokasi:
owner hanya filter/rincian, tidak membentuk node.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from db import db
from services import placement_rules as pr
from services.roll_service import PHYSICAL_STATUS_TO_BUCKET, TRANSIT_STATUS_TO_BUCKET

BUCKETS = ("available", "reserved", "qc_hold", "wip", "in_transit")
BUCKET_LABEL = {"available": "Tersedia", "reserved": "Dipesan/dialokasikan", "qc_hold": "QC / ditahan (tidak tersedia)",
                "wip": "Sedang diproses", "in_transit": "Dalam perjalanan"}
DEFINITIONS = {
    "available": "Yang bisa dipesan sekarang: sama dengan Tersedia di layar Stok (`keadaan_roll`).",
    "reserved": "Dipesan, Keep, atau disisihkan untuk satu toko, termasuk panjang yang dipesan pada roll yang belum dipotong.",
    "qc_hold": "Ditahan, diperiksa, BS, barang retur, atau masih di draf perbaikan: belum bisa dipakai.",
    "wip": "Status wip (sedang diproses di gudang).",
    "in_transit": "Status in_transit_* dengan warehouse_id gudang ini — tidak berada di bin.",
    "source": "inventory_rolls (saldo roll SSOT), dihitung saat permintaan.",
}
ORDER_HELD = {"reserved", "committed", "picked", "packed"}
QC_HELD = set(pr.QC_STATUSES)


def _new_node(kind: str, nid: str, name: str) -> Dict[str, Any]:
    return {"kind": kind, "id": nid, "name": name, "rolls": 0, "by_unit": {}, "children": []}


def _add(node: Dict[str, Any], unit: str, parts: List[tuple], count) -> None:
    """`count` = True (satu roll) atau jumlah roll satu kelompok agregat (FIX-7)."""
    u = node["by_unit"].setdefault(unit, {b: 0.0 for b in BUCKETS} | {"total": 0.0})
    for b, q in parts:
        u[b] = round(u[b] + q, 4)
        u["total"] = round(u["total"] + q, 4)
    if count:
        node["rolls"] += 1 if count is True else int(count)


# FIX-7 (FIX-5 §8.2 pohon stok ±0,5 dtk) — `_bucket` dihitung DI MONGO ($group), bukan per roll di Python: dulu SEMUA roll
# fisik gudang dikirim ke backend lalu dijumlah satu per satu. Aturan kelompok = `_bucket` (urutan pemeriksaan sama);
# truthy Python (None/""/0/False = tidak) dinyatakan eksplisit karena `$cond` Mongo menganggap "" benar.
_FALSY = [None, "", False, 0]


def _truthy(path: str) -> Dict[str, Any]:
    return {"$not": [{"$in": [{"$ifNull": [path, None]}, _FALSY]}]}


def _kind_expr() -> Dict[str, Any]:
    st = {"$ifNull": ["$status", ""]}
    return {"$switch": {"branches": [
        {"case": {"$in": [st, list(TRANSIT_STATUS_TO_BUCKET)]}, "then": "in_transit"},
        {"case": {"$or": [_truthy("$inspection.hold.held"), {"$in": [st, sorted(QC_HELD)]}]}, "then": "qc_hold"},
        {"case": {"$in": [st, sorted(ORDER_HELD)]}, "then": "reserved"},
        {"case": {"$eq": [st, "wip"]}, "then": "wip"},
        {"case": _truthy("$active_movement.id"), "then": "qc_hold"},
    ], "default": "avail"}}


def _group_pipeline(q: Dict[str, Any]) -> List[Dict[str, Any]]:
    qty = {"$toDouble": {"$ifNull": ["$length_remaining", 0]}}
    res = {"$min": [qty, {"$toDouble": {"$ifNull": ["$length_reserved", 0]}}]}
    unit = {"$cond": [{"$in": [{"$ifNull": ["$unit", None]}, [None, ""]]}, "?", "$unit"]}
    owner = {"$cond": [{"$in": [{"$ifNull": ["$owner_entity_id", None]}, [None, ""]]}, "", "$owner_entity_id"]}
    binv = {"$cond": [_truthy("$bin_id"), "$bin_id", ""]}
    return [
        {"$match": q},
        {"$project": {"_id": 0, "k": _kind_expr(), "q": qty, "r": res, "u": unit, "o": owner, "b": binv}},
        # rp = panjang dipesan > 0 (roll tersedia): bagian "Dipesan" hanya ditambahkan bila > 0 (aturan `_bucket`)
        {"$group": {"_id": {"k": "$k", "u": "$u", "o": "$o", "b": "$b",
                            "rp": {"$and": [{"$eq": ["$k", "avail"]}, {"$gt": ["$r", 0]}]}},
                    "n": {"$sum": 1}, "q": {"$sum": "$q"}, "r": {"$sum": "$r"}}},
        {"$sort": {"_id.b": 1, "_id.u": 1, "_id.o": 1, "_id.k": 1, "_id.rp": 1}},
    ]


def _group_parts(g: Dict[str, Any]) -> List[tuple]:
    k, q = g["_id"]["k"], float(g["q"] or 0)
    if k != "avail":
        return [(k, q)]
    if g["_id"]["rp"]:
        r = float(g["r"] or 0)
        return [("available", q - r), ("reserved", r)]
    return [("available", q - float(g["r"] or 0))]


async def _bukan_tersedia(warehouse_id: str, owners: Optional[List[str]]) -> List[tuple]:
    """STOK-1 (W11) — agregat di atas hanya melihat statusnya. Roll berstatus tersedia yang keadaannya lain (disisihkan, dipegang pesanan yang
    menunggu, BS, retur, draf perbaikan) digeser ke kelompoknya menurut `keadaan_roll`: [(PT, rak, satuan, [(kelompok, selisih)])]."""
    from services import hak_roll, keadaan_roll as kr
    q = {"warehouse_id": warehouse_id, **({"owner_entity_id": {"$in": owners}} if owners is not None else {})}
    hak = await hak_roll.hitung(await db.inventory_rolls.distinct("product_id", {**q, "status": "available", "length_remaining": {"$gt": 0}}))
    isi, _ = await kr.baca(None, hak=hak, status=("available",), saring=q)
    out = []
    for r, k in isi:
        total, sisa = sum(b.qty for b in k.bagian), float(r["length_remaining"] or 0)
        bebas = sisa - min(sisa, float(r.get("length_reserved") or 0))      # yang dihitung `_group_parts` sebagai Tersedia
        if pr.is_held(r) or (r.get("active_movement") or {}).get("id") or bebas <= 0 or total <= 0:
            continue
        kini = {"available": 0.0, "reserved": 0.0, "qc_hold": 0.0}
        for b in k.bagian:
            kini["available" if b.kartu == kr.TERSEDIA else "qc_hold" if b.kartu == kr.BELUM_BISA else "reserved"] += b.qty / total * sisa
        geser = [("available", kini["available"] - bebas), ("reserved", kini["reserved"] - (sisa - bebas)), ("qc_hold", kini["qc_hold"])]
        if abs(geser[0][1]) > kr.EPS:
            out.append((r.get("owner_entity_id") or "", r.get("bin_id") or "", r.get("unit") or "?", geser))
    return out


async def warehouse_tree(wh: Dict[str, Any], owners: Optional[List[str]] = None, site_name: str = "") -> Dict[str, Any]:
    root = _new_node("warehouse", wh["id"], wh.get("name", ""))
    index: Dict[str, List[Dict[str, Any]]] = {}
    for z in wh.get("zones") or []:
        zn = _new_node("zone", z.get("id"), z.get("name", ""))
        root["children"].append(zn)
        for rk in z.get("racks") or []:
            rn = _new_node("lemari", rk.get("id"), rk.get("name", ""))
            zn["children"].append(rn)
            levels = rk.get("levels") or []
            groups = [(lv, lv.get("bins") or []) for lv in levels] or [(None, rk.get("bins") or [])]
            for lv, bins in groups:
                ln = None
                if lv is not None:
                    ln = _new_node("rak", lv.get("id"), lv.get("name", ""))
                    rn["children"].append(ln)
                for b in bins:
                    bn = _new_node("bin", b.get("id"), b.get("code", ""))
                    bn["address"] = " › ".join(x for x in (site_name, wh.get("name", ""), z.get("name", ""), rk.get("name", ""),
                                                          (lv or {}).get("name", ""), b.get("code", "")) if x)
                    (ln or rn)["children"].append(bn)
                    index[b.get("id")] = [n for n in (root, zn, rn, ln, bn) if n is not None]
    unassigned = _new_node("unassigned", f"{wh['id']}:unassigned", "Belum ditempatkan")
    orphan = _new_node("orphan", f"{wh['id']}:orphan", "Alamat yatim (bin tidak ada di master)")
    transit = _new_node("transit", f"{wh['id']}:transit", "Dalam perjalanan")
    by_owner: Dict[str, Dict[str, Any]] = {}
    q: Dict[str, Any] = {"warehouse_id": wh["id"], "length_remaining": {"$gt": 0},
                         "status": {"$in": list(PHYSICAL_STATUS_TO_BUCKET) + list(TRANSIT_STATUS_TO_BUCKET)}}
    if owners is not None:
        q["owner_entity_id"] = {"$in": owners}
    async for g in db.inventory_rolls.aggregate(_group_pipeline(q), allowDiskUse=True):
        parts, unit, n_rolls = _group_parts(g), g["_id"]["u"], int(g["n"])
        b = g["_id"]["b"]
        if g["_id"]["k"] == "in_transit":
            chain = [root, transit]
        elif not b:
            chain = [root, unassigned]
        else:
            chain = index.get(b) or [root, orphan]
        for n in chain:
            _add(n, unit, parts, n_rolls)
        owner = g["_id"]["o"]
        ow = by_owner.setdefault(owner, {"owner_entity_id": owner, "rolls": 0, "by_unit": {}})
        _add(ow, unit, parts, n_rolls)
    for owner, b, unit, geser in await _bukan_tersedia(wh["id"], owners):
        for n in [*(index.get(b) or [root, orphan] if b else [root, unassigned]), by_owner[owner]]:
            _add(n, unit, geser, 0)
    root["children"] += [n for n in (unassigned, orphan, transit) if n["rolls"]]
    root["by_owner"] = sorted(by_owner.values(), key=lambda o: o["owner_entity_id"])   # FIX-7 — urutan tetap
    return root


def _merge(dst: Dict[str, Any], src: Dict[str, Any]) -> None:
    dst["rolls"] += src["rolls"]
    for unit, vals in src["by_unit"].items():
        u = dst["by_unit"].setdefault(unit, {b: 0.0 for b in BUCKETS} | {"total": 0.0})
        for k, v in vals.items():
            u[k] = round(u[k] + v, 4)


async def site_tree(site: Dict[str, Any], warehouses: List[Dict[str, Any]], owners: Optional[List[str]]) -> Dict[str, Any]:
    root = _new_node("site", site["id"], site.get("name", ""))
    for wh in warehouses:
        t = await warehouse_tree(wh, owners, site.get("name", ""))
        root["children"].append(t)
        _merge(root, t)
    return root
