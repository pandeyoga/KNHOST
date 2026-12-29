"""L07 LN-070/071 — daftar ambil gabungan beberapa pesanan per gudang, cek siap terbit surat jalan, dan manifest armada."""
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from db import db
from core_utils import safe_doc
from services import daftar_muat
from services import loading_check_service as lcs
from services import saringan_gudang as sg
from services.shipment_service import picked_roll_ids

EPS = 0.01
OPEN_TASK = {"$nin": ["dispatched", "cancelled", "done", "escalated"]}


async def trip_candidates(entity_ids: List[str], warehouse_ids: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """SO yang masih punya tugas ambil (outbound) terbuka — bahan picking list / trip. `warehouse_ids` (G3-A) = gudang
    tempat kerja petugas (None = semua gudang)."""
    q: Dict[str, Any] = {"flow_type": "outbound", "status": OPEN_TASK}
    if entity_ids:
        q["entity_id"] = {"$in": entity_ids}
    if warehouse_ids is not None:
        q["warehouse_id"] = {"$in": list(warehouse_ids)}
    out: Dict[str, Dict[str, Any]] = {}
    async for t in db.wms_tasks.find(q, {"_id": 0, "order_id": 1, "order_number": 1, "warehouse_id": 1,
                                         "warehouse_name": 1, "fulfillment_method": 1}):
        row = out.setdefault(t["order_id"], {"order_id": t["order_id"], "order_number": t.get("order_number", ""),
                                             "warehouses": [], "fulfillment_method": t.get("fulfillment_method") or "kirim"})
        if t.get("warehouse_name") and t["warehouse_name"] not in row["warehouses"]:
            row["warehouses"].append(t["warehouse_name"])
    names = {o["id"]: o.get("customer_name", "") async for o in db.sales_orders.find(
        {"id": {"$in": list(out)}}, {"_id": 0, "id": 1, "customer_name": 1})}
    for r in out.values():
        r["customer_name"] = names.get(r["order_id"], "")
    return sorted(out.values(), key=lambda r: r["order_number"])


async def _orders_in_scope(order_ids: List[str], entity_ids: List[str],
                           warehouse_ids: Optional[List[str]] = None) -> Dict[str, Dict[str, Any]]:
    """Pesanan yang dipilih, seluruhnya di PT dan (G3-A) gudang tempat kerja pemakainya. `warehouse_ids` None = semua."""
    ids = [o for o in dict.fromkeys(order_ids) if o]
    if not ids:
        raise HTTPException(status_code=400, detail="Pilih minimal 1 pesanan.")
    sos = {o["id"]: o for o in await db.sales_orders.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "number": 1, "customer_name": 1, "entity_id": 1}).to_list(200)}
    missing = [i for i in ids if i not in sos]
    if missing:
        raise HTTPException(status_code=404, detail=f"Pesanan tidak ditemukan: {', '.join(missing)}")
    if entity_ids:
        foreign = [s["number"] for s in sos.values() if s.get("entity_id") and s["entity_id"] not in entity_ids]
        if foreign:
            raise HTTPException(status_code=403, detail=f"Pesanan di luar badan usaha Anda: {', '.join(foreign)}")
    if warehouse_ids is not None:
        ada = set(await db.wms_tasks.distinct("order_id", {"order_id": {"$in": ids}, "flow_type": "outbound",
                                                           "warehouse_id": {"$in": list(warehouse_ids)}}))
        if not ada:
            raise HTTPException(status_code=403, detail="Barang pesanan yang dipilih tidak ada di gudang tempat kerja Anda.")
        sos = {k: v for k, v in sos.items() if k in ada}      # satu truk bisa mengambil dari dua gudang: tiap petugas melihat bagiannya
    return sos


def _dipilih(t: Dict[str, Any], kiriman: Optional[List[Dict[str, str]]]) -> bool:
    """Tugas ini milik salah satu kiriman yang dipilih (`kiriman` kosong = semua kiriman pesanannya)."""
    return not kiriman or any(k["order_id"] == t["order_id"] and (not t.get("rencana_id") or not k.get("rencana_id") or k["rencana_id"] == t["rencana_id"])
                              for k in kiriman)


async def _tugas_terbuka(sos: Dict[str, Any], kiriman: Optional[List[Dict[str, str]]], warehouse_ids: Optional[List[str]]) -> List[Dict[str, Any]]:
    rows = await db.wms_tasks.find({"order_id": {"$in": list(sos)}, "flow_type": "outbound", "status": OPEN_TASK,
                                    **({"warehouse_id": {"$in": list(warehouse_ids)}} if warehouse_ids is not None else {})}, {"_id": 0}).to_list(1000)
    return [t for t in rows if _dipilih(t, kiriman)]


async def _roll_tugas(tasks: List[Dict[str, Any]], picked: set) -> Dict[str, Dict[str, Any]]:
    """{id roll: {order_id, panjang, potong}} yang dicadangkan untuk tugas-tugas ini dan belum berangkat. Bagian yang harus
    dipotong dulu disebut dengan panjang potongannya."""
    alok = {t["allocation_id"]: t for t in tasks if t.get("allocation_id")}
    out: Dict[str, Dict[str, Any]] = {}
    async for o in db.sales_orders.find({"id": {"$in": list({t["order_id"] for t in tasks})}}, {"_id": 0, "id": 1, "allocations": 1}):
        for a in o.get("allocations") or []:
            t = alok.get(a.get("id"))
            keluar = {r for e in (t or {}).get("scan_log") or [] if e.get("scan_type") == "dispatch" for r in e.get("rolls") or []}
            for e in (a.get("rolls") or []) if t else []:
                if e.get("roll_id") and e["roll_id"] not in keluar:
                    out[e["roll_id"]] = {"order_id": o["id"], "rencana_id": t.get("rencana_id") or "", "panjang": e.get("length"), "potong": bool(e.get("pending_cut")) and e["roll_id"] not in picked}
    return out


async def picking_list(order_ids: List[str], entity_ids: List[str], warehouse_ids: Optional[List[str]] = None,
                       kiriman: Optional[List[Dict[str, str]]] = None) -> Dict[str, Any]:
    """Daftar ambil beberapa pesanan sekaligus, per gudang, urut rak. Tiap roll tetap milik pesanannya. `kiriman` = hanya
    kiriman yang dipilih (pesanan yang dipecah bisa berangkat di hari yang berbeda)."""
    sos = await _orders_in_scope(order_ids, entity_ids, warehouse_ids)
    tasks = await _tugas_terbuka(sos, kiriman, warehouse_ids)
    picked = {rid for t in tasks for rid in picked_roll_ids(t)}
    # sample tidak dipindai ambil: hasil potongannya tercatat di tugasnya
    picked |= {t["roll_id"] for t in tasks if t.get("task_subtype") == "sample_cut" and t.get("roll_id")
               and float(t.get("picked_qty") or 0) - float(t.get("shipped_qty") or 0) > EPS}
    punya = await _roll_tugas(tasks, picked)
    pasang = {(t["order_id"], t["product_id"], t["warehouse_id"]) for t in tasks}
    info = await sg.info_kirim(sos)      # P1-B — tujuan tiap kiriman, sama dengan yang tertulis di tugasnya
    diambil = {rid: t.get("rencana_id") or "" for t in tasks for rid in [*picked_roll_ids(t), t.get("roll_id") if t.get("task_subtype") == "sample_cut" else ""] if rid}
    rolls = await db.inventory_rolls.find(
        {"$or": [{"id": {"$in": [*punya, *picked]}},
                 {"reserved_ref.type": "sales_order", "reserved_ref.id": {"$in": list(sos)}, "status": {"$in": lcs.EXPECTED_STATUSES}}],
         "length_remaining": {"$gt": 0}},
        {"_id": 0, "id": 1, "roll_no": 1, "product_id": 1, "warehouse_id": 1, "bin_id": 1, "bin_code": 1,
         "length_remaining": 1, "unit": 1, "status": 1, "lot": 1, "reserved_ref": 1, "rfid_tag_id": 1}).to_list(5000)
    from services.location_service import flatten_bins
    from services.roll_ditolak_pesanan import tanda_banyak   # G3-C
    ditolak = await tanda_banyak(r["id"] for r in rolls)
    bins: Dict[str, str] = {}
    nama_wh: Dict[str, str] = {}
    async for wh in db.warehouses.find({"id": {"$in": list({r["warehouse_id"] for r in rolls} | {t["warehouse_id"] for t in tasks})}}, {"_id": 0}):
        bins.update({b["bin_id"]: b.get("code", "") for b in flatten_bins(wh)})
        nama_wh[wh["id"]] = wh.get("name", "")
    whs: Dict[str, Dict[str, Any]] = {}
    for t in tasks:
        w = whs.setdefault(t["warehouse_id"], {"warehouse_id": t["warehouse_id"], "warehouse_name": t.get("warehouse_name") or nama_wh.get(t["warehouse_id"], ""),
                                               "lines": [], "rolls": []})
        w["lines"].append({"task_id": t["id"], "order_id": t["order_id"], "order_number": t.get("order_number", ""),
                           "rencana_id": t.get("rencana_id") or "", "kiriman_ke": sg.tujuan_kiriman(info, t["order_id"], t.get("rencana_id") or "")["kiriman_ke"],
                           "product_id": t["product_id"], "product_name": t.get("product_name", ""), "sku": t.get("sku", ""),
                           "quantity": t.get("quantity"), "picked_qty": t.get("picked_qty"), "shipped_qty": t.get("shipped_qty"),
                           "unit": t.get("unit"), "status": t.get("status")})
    from services.sample_sale_service import tandai_potong
    contoh = {k: t["sample_potong"]["teks"] for t in await tandai_potong(tasks) if t.get("sample_potong") for k in (t["id"], t.get("roll_id")) if k}      # per tugas dan per hasil potongnya
    pnames = {ln["product_id"]: ln["product_name"] for w in whs.values() for ln in w["lines"]}
    for r in rolls:
        p = punya.get(r["id"]) or {}
        oid = p.get("order_id") or (r.get("reserved_ref") or {}).get("id") or next((t["order_id"] for t in tasks if r["id"] in picked_roll_ids(t)), "")
        # roll pesanan yang tidak tercatat di alokasinya (data lama) hanya ikut bila tidak dipilih per kiriman
        if oid not in sos or r["warehouse_id"] not in whs or not (p or r["id"] in picked or (not kiriman and (oid, r.get("product_id"), r["warehouse_id"]) in pasang)):
            continue
        whs[r["warehouse_id"]]["rolls"].append({
            "roll_id": r["id"], "roll_no": r.get("roll_no", ""), "order_id": oid, "order_number": sos[oid].get("number", ""),
            "customer_name": sos[oid].get("customer_name", ""), "rencana_id": (rid := p.get("rencana_id") or diambil.get(r["id"], "")),
            "kiriman_ke": sg.tujuan_kiriman(info, oid, rid)["kiriman_ke"], "product_id": r.get("product_id"), "product_name": pnames.get(r.get("product_id"), ""),
            "lot": r.get("lot", ""), "bin": bins.get(r.get("bin_id")) or r.get("bin_code") or "",
            "length": p["panjang"] if p.get("potong") else r.get("length_remaining"), "unit": r.get("unit"), "status": r.get("status"),
            "potong": bool(p.get("potong")), "contoh": contoh.get(r["id"], ""), "picked": r["id"] in picked, "tagged": bool(r.get("rfid_tag_id")),
            "ditolak": ditolak.get(r["id"])})
    for w in whs.values():
        w["rolls"].sort(key=lambda x: (x["bin"], x["order_number"], x["roll_no"]))
        ada = {(x["order_id"], x["product_id"], x["rencana_id"]) for x in w["rolls"]} | {(x["order_id"], x["product_id"], "") for x in w["rolls"]}
        # belum ada rollnya: sample yang belum dipotong, atau roll yang baru dipilih saat diambil
        w["tanpa_roll"] = [{**{k: ln[k] for k in ("order_id", "order_number", "rencana_id", "kiriman_ke", "product_name", "sku", "unit")},
                            "customer_name": sos[ln["order_id"]].get("customer_name", ""),
                            "qty": round(float(ln["quantity"] or 0) - float(ln["shipped_qty"] or 0), 2), "contoh": contoh.get(ln["task_id"], "")}
                           for ln in w["lines"] if ((ln["order_id"], ln["product_id"], ln["rencana_id"]) not in ada or contoh.get(ln["task_id"]) and not float(ln["picked_qty"] or 0)) and float(ln["quantity"] or 0) - float(ln["shipped_qty"] or 0) > EPS]
        w["roll_count"] = len(w["rolls"])
        w["picked_count"] = sum(1 for x in w["rolls"] if x["picked"])
    return {"orders": [{"order_id": s["id"], "order_number": s.get("number", ""), "customer_name": s.get("customer_name", ""),
                        "entity_id": s.get("entity_id", "")} for s in sos.values()],
            "kiriman": [{"order_id": o, "order_number": sos[o].get("number", ""), "customer_name": sos[o].get("customer_name", ""),
                         **sg.tujuan_kiriman(info, o, rid)} for o, rid in sorted(
                             {(t["order_id"], t.get("rencana_id") or "") for t in tasks},
                             key=lambda k: (sos[k[0]].get("number", ""), sg.tujuan_kiriman(info, *k)["kiriman_ke"]))],
            "lain": len({k["order_id"] for k in kiriman or []} or set(order_ids)) - len(sos),
            "warehouses": sorted(whs.values(), key=lambda w: w["warehouse_name"]),
            "note": "Daftar ini untuk mengambil barang di rak. Surat jalan terbit per pesanan sesudah barangnya diambil."}


async def trip_check(order_ids: List[str], entity_ids: List[str], warehouse_ids: Optional[List[str]] = None,
                     kiriman: Optional[List[Dict[str, str]]] = None) -> Dict[str, Any]:
    """Siap dibuatkan surat jalan atau belum, per pesanan per gudang, beserta sebabnya. Aturannya sama dengan saat surat jalan
    diterbitkan (`dispatch_guard`), jadi yang tertulis siap di sini memang bisa terbit."""
    sos = await _orders_in_scope(order_ids, entity_ids, warehouse_ids)
    per: Dict[tuple, Dict[str, Any]] = {}
    info = await sg.info_kirim(sos)
    for t in await _tugas_terbuka(sos, kiriman, warehouse_ids):
        k = sg.tujuan_kiriman(info, t["order_id"], t.get("rencana_id") or "")
        r = per.setdefault((t["order_id"], t["warehouse_id"], k["rencana_id"] if kiriman or k["kiriman_ke"] else ""), {
            "name": t.get("warehouse_name", ""), "butuh": 0.0, "diambil": 0.0, "unit": t.get("unit") or ""})
        kirim = float(t.get("shipped_qty") or 0)
        r["butuh"] += float(t.get("quantity") or 0) - kirim
        r["diambil"] += float(t.get("picked_qty") or 0) - kirim
    rows = []
    truk = {(k["order_id"], k.get("rencana_id") or ""): k["perjalanan_id"] for k in kiriman or [] if k.get("perjalanan_id")}
    for (oid, wid, rid), r in per.items():
        reason = "" if r["diambil"] > EPS else "Barangnya belum diambil gudang."
        if not reason:
            try:
                pj = truk.get((oid, rid), "")
                if pj and (await lcs.status_for_order(oid, wid, rid, pj))["sumber"] == daftar_muat.BELUM:
                    raise HTTPException(status_code=409, detail=daftar_muat.SEBUT_BELUM)
                await lcs.dispatch_guard(oid, wid, rid, perjalanan_id=pj)
            except HTTPException as e:
                reason = e.detail if isinstance(e.detail, str) else str((e.detail or {}).get("message") or "Belum bisa dikirim.")
        rows.append({"order_id": oid, "order_number": sos[oid].get("number", ""), "customer_name": sos[oid].get("customer_name", ""),
                     **sg.tujuan_kiriman(info, oid, rid), "warehouse_id": wid, "warehouse_name": r["name"], "ready": not reason,
                     "reason": reason or ("Baru sebagian diambil. Surat jalannya hanya memuat yang sudah diambil." if r["butuh"] - r["diambil"] > EPS else ""),
                     "butuh": round(r["butuh"], 2), "diambil": round(r["diambil"], 2), "unit": r["unit"]})
    ada = {k[0] for k in per}
    return {"ready": bool(rows) and all(r["ready"] for r in rows), "rows": rows,
            "no_open_tasks": [s.get("number", "") for oid, s in sos.items() if oid not in ada]}


def dokumen_ambil(daftar: Dict[str, Any]) -> Dict[str, Any]:
    """Isi cetakan daftar ambil gabungan: satu tabel per gudang, urut rak, dengan kolom centang untuk petugas."""
    from services.pdf_resolvers import fmt_now, fmt_num, tabel_kiriman
    kolom = [{"key": k, "label": label, "align": a} for k, label, a in (
        ("bin", "Rak", ""), ("roll", "Nomor Roll", ""), ("lot", "Lot", ""), ("barang", "Barang", ""), ("pesanan", "Pesanan", ""),
        ("jumlah", "Jumlah", "num"), ("ambil", "Diambil", "ctr"))]

    def pesanan(r):
        return " · ".join(x for x in (r["order_number"], r["customer_name"], f"kiriman {r['kiriman_ke']}" if r.get("kiriman_ke") else "") if x)
    tabel = [{"title": f"{w['warehouse_name']}: {w['picked_count']} dari {w['roll_count']} roll sudah diambil", "columns": kolom, "items": [
        {"bin": r["bin"] or "-", "roll": r["roll_no"] or "-", "lot": r["lot"] or "-", "barang": r["product_name"] or "-",
         "pesanan": pesanan(r),
         "jumlah": f"{fmt_num(r['length'])} {r['unit'] or ''}".strip() + (" (potong)" if r["potong"] else ""),
         "ambil": r["ditolak"]["label"] if r.get("ditolak") and not r["ditolak"]["izin"] else "Sudah" if r["picked"] else "[   ]"}
        for r in w["rolls"]] + [{"bin": "-", "roll": "Belum ada roll", "lot": "-", "barang": r["product_name"] or "-", "pesanan": pesanan(r),
                                 "jumlah": f"{fmt_num(r['qty'])} {r['unit'] or ''}".strip(), "ambil": "[   ]"} for r in w["tanpa_roll"]]}
             for w in daftar["warehouses"]]
    return {"title": "Daftar Ambil Gabungan", "number": "", "date": fmt_now(), "status": None,
            "meta": [{"label": "Pesanan", "value": ", ".join(o["order_number"] for o in daftar["orders"])},
                     {"label": "Gudang", "value": ", ".join(w["warehouse_name"] for w in daftar["warehouses"]) or "-"}],
            "columns": [], "items": [], "totals": [], "extra_tables": [tabel_kiriman(daftar["kiriman"]), *tabel], "notes": daftar["note"],
            "signatures": [{"label": "Diambil oleh", "role": "Gudang", "name": ""}, {"label": "Diperiksa", "role": "Gudang", "name": ""}], "_amount": 0}


async def manifest(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Manifest satu armada: semua SJ (per SO) yang diangkut + roll aktualnya.

    G1-E (SJ-2) — satu entri per NOMOR Surat Jalan (muatan), bukan per baris barang: `shipment_id` = kepala nomor itu
    (sumber cetak SJ), `products` = barang di dalamnya, `totals.shipments` = jumlah nomor SJ."""
    from services import shipment_load_service as sls
    ships = await db.shipments.find({"id": {"$in": doc.get("shipment_ids") or []}}, {"_id": 0}).to_list(500)
    rids = [r["roll_id"] for s in ships for r in (s.get("rolls") or []) if r.get("roll_id")]
    rnos = {r["id"]: r.get("roll_no", "") async for r in db.inventory_rolls.find(
        {"id": {"$in": rids}}, {"_id": 0, "id": 1, "roll_no": 1})}
    by_order: Dict[str, Dict[str, Any]] = {}
    groups = sorted(sls.group_docs(ships), key=lambda g: (g[0].get("order_number", ""), g[0].get("shipment_no", ""),
                                                           sls.head_of(g).get("created_at", "")))
    for g in groups:
        head, load = sls.head_of(g), sls.summarize(g)
        o = by_order.setdefault(head["order_id"], {"order_id": head["order_id"],
                                                   "order_number": head.get("order_number", ""),
                                                   "shipments": [], "roll_count": 0})
        rolls = [{"roll_id": r["roll_id"], "roll_no": rnos.get(r["roll_id"], ""), "length": r.get("length"),
                  "unit": r.get("unit"), "lot": r.get("lot", ""), "product_name": s.get("product_name", "")}
                 for s in sorted(g, key=lambda x: (x.get("created_at", ""), x["id"])) for r in (s.get("rolls") or [])]
        o["shipments"].append({"shipment_id": head["id"], "shipment_no": head.get("shipment_no", ""),
                               "shipment_ids": load["shipment_ids"], "warehouse_name": head.get("warehouse_name", ""),
                               "product_name": load["product_name"], "products": load["products"],
                               "sku": head.get("sku", "") if len(g) == 1 else "",
                               "qty": load["qty"], "unit": load["unit"], "qty_text": load["qty_text"],
                               "is_partial": load["is_partial"], "rolls": rolls})
        o["roll_count"] += len(rolls)
    meta = {o["order_id"]: o for o in (doc.get("orders") or [])}
    for oid, o in by_order.items():
        o["customer_name"] = (meta.get(oid) or {}).get("customer_name") or doc.get("customer_name", "")
        o["destination"] = (meta.get(oid) or {}).get("destination") or doc.get("destination", "")
    return safe_doc({"delivery_id": doc["id"], "number": doc.get("number"), "mode_label": doc.get("mode_label"),
                     "vehicle_plate": doc.get("vehicle_plate"), "driver_name": doc.get("driver_name"),
                     "courier_name": doc.get("courier_name"), "tracking_no": doc.get("tracking_no"),
                     "status_label": doc.get("status_label"), "orders": list(by_order.values()),
                     "totals": {"orders": len(by_order), "shipments": len(groups),
                                "rolls": sum(o["roll_count"] for o in by_order.values())}})
