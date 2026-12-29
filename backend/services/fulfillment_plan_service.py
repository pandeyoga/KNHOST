"""2026-10 — RENCANA PEMENUHAN per baris (keputusan pemilik): Admin Sales membagi
kekurangan tiap baris ke: stok sendiri · transfer dari PT lain (bisa >1 PT) · PO supplier
(lewat PR) · tunggu barang datang. Boleh penuh atau sebagian; sisa tetap backorder.
Mesin yang dipakai = mesin lama (`fulfillment_decision_service`, `backorder_service`).
"""
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from db import db
from core_utils import now_iso
from services import fulfillment_decision_service as fds
from services.fulfillment_decision_service import FulfillmentError
from services.pegangan import KODE

EPS = 0.01
NON_STOCK = ("interco", "reorder", "wait")


async def _entity_names() -> Dict[str, str]:
    rows = await db.business_entities.find({}, {"_id": 0, "id": 1, "short_name": 1, "legal_name": 1}).to_list(200)
    return {e["id"]: e.get("short_name") or e.get("legal_name") or e["id"] for e in rows}


async def _rolls_for(product_id: str, entity_id: str, limit: int = 60, usable_for: str = "", bs: bool = False) -> List[Dict[str, Any]]:
    """Trial 22 Okt (E5) — roll TERSEDIA PT lain untuk dipilih (seperti pilih roll di pesanan), FIFO. Roll PT penjual
    sendiri datang dari `alokasi_pesanan.stok_layak` (kelayakan yang sama dengan pencadangannya).
    UAT 24 Okt (P10.6) — `usable_for` = PT pembeli: tiap roll diberi tanda `usable` (gudangnya boleh dipakai pembeli →
    bisa langsung berganti pemilik) beserta lokasinya; roll di gudang khusus penjual harus dipindah dulu.
    T-43 — daftarnya = yang dihitung di angkanya: tanpa BS dan gudang retur; `bs` (baris Barang BS) = roll BS saja."""
    from services.bs_nilai import GRADE_BS
    from services.roll_state import BEBAS
    from services.stock_figures import counted_warehouse_ids
    retur = set() if bs else set(await db.warehouses.distinct("id", {"roles": "return"}))
    rows = await db.inventory_rolls.find(
        {"product_id": product_id, "owner_entity_id": entity_id, "status": "available", **BEBAS,
         "grade": GRADE_BS if bs else {"$ne": GRADE_BS},
         "active_movement": None, "warehouse_id": {"$in": sorted(set(await counted_warehouse_ids()) - retur)},   # G1-D (SO-01)
         "length_remaining": {"$gt": EPS}},
        {"_id": 0, "id": 1, "roll_no": 1, "lot": 1, "grade": 1, "length_remaining": 1, "length_reserved": 1,
         "warehouse_id": 1, "unit": 1, "received_date": 1, "created_at": 1},
    ).sort([("received_date", 1), ("created_at", 1)]).to_list(limit)
    from services import hak_roll   # G5-B — yang sudah dijanjikan ke pesanan PT itu sendiri tidak ditawarkan
    return await _tampil_roll((await hak_roll.hitung([product_id], entity_id)).tanpa_janji(rows), usable_for)


async def _roll_sendiri(rolls: List[Dict[str, Any]], limit: int = 60) -> List[Dict[str, Any]]:
    """Roll layak PT penjual (`stok_layak`) dalam bentuk daftar pilihan, FIFO."""
    isian = ("id", "roll_no", "lot", "grade", "warehouse_id", "unit", "received_date", "created_at", "length_reserved")
    urut = sorted(rolls, key=lambda r: (r.get("received_date") or "", r.get("created_at") or ""))[:limit]
    return await _tampil_roll([{**{k: r[k] for k in isian if k in r},
                                "length_remaining": r.get("physical_length", r["length_remaining"]),
                                **({"length_reserved": round(float(r.get("length_reserved") or 0) + r["sisakan"], 4)}
                                   if r.get("sisakan") else {})} for r in urut])


async def _tampil_roll(rows: List[Dict[str, Any]], usable_for: str = "") -> List[Dict[str, Any]]:
    from services import warehouse_scope_service as _whs
    whs = {w["id"]: w async for w in db.warehouses.find({}, {"_id": 0})}
    sites = {s["id"]: s.get("name", "") async for s in db.warehouse_sites.find({}, {"_id": 0, "id": 1, "name": 1})}
    out = []
    for r in rows:
        w = whs.get(r.get("warehouse_id")) or {}
        # UAT 24 Okt — roll yang sebagian panjangnya sudah dicadangkan pesanan lain: yang bisa dipilih = panjang BEBAS
        # (dulu sisa roll penuh → Admin Sales memilih qty yang lalu ditolak "melebihi panjang bebas").
        on_roll = float(r.get("length_remaining") or 0)
        free = round(on_roll - float(r.pop("length_reserved", 0) or 0), 2)
        r.pop("sisakan", None)
        if free <= EPS:
            continue
        row = {**r, "length_remaining": free, "length_on_roll": round(on_roll, 2),
               "warehouse_name": w.get("name", r.get("warehouse_id")),
               "site_name": sites.get(w.get("site_id"), "")}
        if usable_for:
            row["usable"] = bool(w) and _whs.is_usable(w, usable_for)
            row["sharing_mode"] = _whs.mode_of(w) if w else ""
        out.append(row)
    from services.repair_order_service import tandai_draf   # P1-B (S-10)
    return await tandai_draf(out)


async def _periksa_roll_sendiri(order: Dict[str, Any], lines_in: List[Dict[str, Any]], opts: Dict[str, Any]) -> None:
    """G1-D — roll stok sendiri yang ditunjuk orang tetapi tidak layak untuk pesanan ini: tolak dengan sebab sebenarnya. LN-012 — roll PT lain yang
    ditunjuk juga ditolak bila mutunya di bawah batas toko (sesudah berpindah PT pun tidak akan masuk ke pesanan ini)."""
    from services import alokasi_pesanan as ap
    ctx = await ap.dari_pesanan(order)
    baris = {ln["product_id"]: ln for ln in opts["lines"]}
    for raw in lines_in or []:
        ln = baris.get(raw.get("product_id")) or {}
        for x in raw.get("interco") or [] if ln else []:
            await ap.periksa_mutu(ctx, ln["product_id"], [str(r) for r in x.get("roll_ids") or [] if r])
        ada = {r["id"] for r in ln.get("own_rolls") or []}
        for rid in [str(x) for x in raw.get("stock_roll_ids") or [] if x and str(x) not in ada] if ln else []:
            sebab = await ap.sebab_tidak_layak(ctx, ln["product_id"], rid)
            if sebab:
                r = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0, "roll_no": 1}) or {}
                raise FulfillmentError(f"{ln['product_name'] or ln['product_id']}: roll {r.get('roll_no') or rid} {sebab}. "
                                       "Pilih roll lain.")


async def _periksa_lot(order: Dict[str, Any], plan: List[Dict[str, Any]]) -> None:
    """Tolak SEBELUM ada yang dijalankan bila stok sendiri yang diminta melewati aturan lot toko (G1-D)."""
    from services import alokasi_pesanan as ap
    from services.field_visibility import pelaku_boleh_lihat
    ctx = await ap.dari_pesanan(order)
    for ln in plan:
        if ln["stock"] <= EPS or not ctx.wajib_satu:
            continue
        nm = ln["product_name"] or ln["product_id"]
        lots = await ap.lot_baru(ctx, ln["product_id"], ln.get("stock_roll_ids") or [])
        boleh = float((ln.get("own_lot") or {}).get("usable_qty") or 0)
        if lots or (not ln.get("stock_roll_ids") and ln["stock"] > boleh + EPS):
            sebut = f" ({', '.join(lots)})" if lots and await pelaku_boleh_lihat("lot") else ""
            raise FulfillmentError(
                f"{nm}: toko ini wajib satu lot. " + (f"Roll pilihan berasal dari lot berbeda{sebut}. " if lots else
                                                       f"Yang boleh dipakai sekarang {boleh:g}, sisanya dari lot lain. ")
                + ("Catat dulu persetujuan toko di detail pesanan." if await ap.boleh_mencatat() else
                   f"{ap.MINTA_SALES[0].upper()}{ap.MINTA_SALES[1:]} dulu."), code="LOT_NEEDS_APPROVAL")


def _planned(order: Dict[str, Any]) -> Dict[str, float]:
    """Kumulatif qty yang SUDAH direncanakan (transfer/PR/tunggu) per produk — untuk panduan."""
    out: Dict[str, float] = {}
    for d in fds.decision_history(order):
        for p in d.get("parts") or []:
            if p.get("mode") in NON_STOCK:
                out[p["product_id"]] = round(out.get(p["product_id"], 0.0) + float(p.get("qty") or 0), 2)
    return out


def _tahan(x: Dict[str, Any]) -> Dict[str, float]:
    t = x.get("mutu_tahan") or {}
    return {"mutu_tahan_qty": t.get("qty", 0.0), "belum_diisi_qty": t.get("belum_diisi", 0.0)}


async def _tanpa_di_bawah_batas(ctx: Any, product_id: str, o: Dict[str, Any], buyer: str) -> None:
    """LN-012 — stok PT lain yang mutunya di bawah batas toko tidak ditawarkan: transfernya tidak akan mengambilnya (`alokasi_pesanan.layak_pt_lain`)."""
    from services import roll_service, warehouse_scope_service as whs
    o["mutu_tahan_qty"], o["belum_diisi_qty"] = 0.0, 0.0
    if not ctx.mutu_minimum or ctx.grade_wajib.get(product_id):
        return
    khusus = set(await db.warehouses.distinct("id")) - set(await db.warehouses.distinct("id", whs.usable_query(buyer)))
    isi = (product_id, o["entity_id"], ctx.order_id, ctx.customer_id, ctx.mutu_minimum)
    o["mutu_tahan_qty"], o["belum_diisi_qty"] = await roll_service.mutu_tertahan(*isi)
    o["available"] = round(max(o["available"] - o["mutu_tahan_qty"] - o["belum_diisi_qty"], 0.0), 2)
    o["usable_available"] = round(min(o["available"], max(o["usable_available"] - sum(await roll_service.mutu_tertahan(*isi, khusus)), 0.0)), 2)
    from services.stok_pilih_roll import alasan_batas, kode_mutu
    kode = (await kode_mutu([product_id])).get(product_id)
    o["rolls"] = [r for r in o["rolls"] if not alasan_batas(ctx.mutu_minimum, r.get("grade"), kode)]


async def plan_options(order: Dict[str, Any]) -> Dict[str, Any]:
    from services.internal_request_service import availability
    kurang = await fds.shortages(order)
    buyer = order.get("entity_id") or ""
    names = await _entity_names()
    items = {it.get("product_id"): it for it in order.get("items") or []}
    bs = fds.produk_bs(order, [b["product_id"] for b in kurang])
    from services import interco_price_service as ips
    planned = _planned(order)
    from services import alokasi_pesanan as ap   # G1-D — toko "wajib satu lot": yang boleh dipakai ≠ semua yang tersedia
    ctx, catat = await ap.dari_pesanan(order), await ap.boleh_mencatat()
    usable_all = await fds._usable_stock_by_entity([b["product_id"] for b in kurang], buyer, bs)   # P10.6 (agregat penuh)
    lines = []
    for b in kurang:
        pid = b["product_id"]
        by = (await availability(pid, buyer, bs=pid in bs)).get("by_entity") or {}
        own = await ap.stok_layak(ctx, pid, b["backorder_qty"])
        others = sorted([{"entity_id": e, "entity_name": names.get(e, e), "available": round(q, 2)}
                         for e, q in by.items() if e and e != buyer and q > EPS], key=lambda r: -r["available"])
        for o in others:
            o.update(await ips.price_status(o["entity_id"], buyer, pid))
            o["rolls"] = await _rolls_for(pid, o["entity_id"], limit=200, usable_for=buyer, bs=pid in bs)
            # P10.6 — yang bisa diambil sekarang = stok di gudang yang boleh dipakai pembeli (agregat, bukan daftar roll
            # yang dibatasi 200 baris).
            o["usable_available"] = round(min(o["available"], usable_all.get((o["entity_id"], pid), 0.0)), 2)
            await _tanpa_di_bawah_batas(ctx, pid, o, buyer)
            o["needs_move"] = round(max(o["available"] - o["usable_available"], 0.0), 2)
        lines.append({
            "product_id": pid, "product_name": b.get("product_name"), "sku": b.get("sku"),
            "unit": b.get("unit", "meter"), "backorder_qty": b["backorder_qty"],
            "incoming_total": round(float(b.get("incoming_total") or 0), 2),
            "incoming_claimed_by_older": round(float(b.get("incoming_claimed_by_older") or 0), 2),
            "supply_is_forecast": True,
            "promise_date": b.get("promise_date") or "", "coverage": b.get("coverage", ""),
            # G1-D — aturan kelayakan roll = pencadangannya: yang ditawarkan di sini adalah yang akan didapat.
            "own_available": own["available"], "own_by_warehouse": own["by_warehouse"],
            "own_rolls": await _roll_sendiri(own["rolls"]),
            **_tahan(await ap.tahanan_mutu(ctx, pid, b["backorder_qty"])),   # LN-012
            # toko "wajib satu lot": yang boleh dipakai sekarang & yang menunggu persetujuan toko; None = tidak dibatasi
            "own_lot": {"usable_qty": own["usable_qty"], "blocked_qty": own["lot_blocked_qty"],
                        "can_record": catat} if ctx.wajib_satu else None,
            "stock_elsewhere": own["stock_elsewhere"], "city_note": own["city_note"],
            "other_entities": others,
            "proposal": (items.get(pid) or {}).get("fulfillment_proposal") or [],
            "planned_qty": planned.get(pid, 0.0),
        })
    return {"order_id": order["id"], "order_number": order.get("number"),
            "customer_name": order.get("customer_name"), "entity_id": buyer,
            "entity_name": names.get(buyer, buyer), "lines": lines,
            "decision": order.get("fulfillment_decision") or None,
            "decisions": fds.decision_history(order)}


def _validate(lines_in: List[Dict[str, Any]], opts: Dict[str, Any]) -> List[Dict[str, Any]]:
    by_pid = {ln["product_id"]: ln for ln in opts["lines"]}
    plan = []
    seen: set = set()
    for raw in lines_in or []:
        ln = by_pid.get(raw.get("product_id"))
        if not ln:
            raise FulfillmentError("Barang ini tidak (lagi) punya kekurangan di pesanan — muat ulang.")
        nm = ln["product_name"] or ln["product_id"]
        # G3 D4-PLAN-02 — satu baris per produk; dua baris 100+100 tidak boleh lolos kekurangan 100
        if ln["product_id"] in seen:
            raise FulfillmentError(f"{nm}: produk ini muncul lebih dari sekali di rencana — gabungkan jadi satu baris.")
        seen.add(ln["product_id"])
        stock = round(float(raw.get("stock_qty") or 0), 2)
        reorder = round(float(raw.get("reorder_qty") or 0), 2)
        wait = round(float(raw.get("wait_qty") or 0), 2)
        ic_sum: Dict[str, float] = {}
        ic_rolls: Dict[str, List[str]] = {}
        for x in raw.get("interco") or []:
            if float(x.get("qty") or 0) < 0:
                raise FulfillmentError(f"{nm}: qty tidak boleh negatif.")
            if float(x.get("qty") or 0) > EPS:
                ic_sum[x.get("entity_id")] = round(ic_sum.get(x.get("entity_id"), 0.0) + float(x["qty"]), 2)
                ic_rolls.setdefault(x.get("entity_id"), []).extend(str(r) for r in x.get("roll_ids") or [] if r)
        ic = [{"entity_id": e, "qty": q, "roll_ids": ic_rolls.get(e, [])} for e, q in ic_sum.items()]
        # Trial 22 Okt (E5) — roll pilihan wajib roll tersedia dari sumber itu dan cukup untuk qty-nya.
        stock_rolls = [str(r) for r in raw.get("stock_roll_ids") or [] if r]
        own = {r["id"]: r for r in ln.get("own_rolls") or []}
        if stock_rolls:
            if any(r not in own for r in stock_rolls):
                raise FulfillmentError(f"{nm}: roll pilihan stok sendiri sudah tidak tersedia — muat ulang.")
            if sum(own[r]["length_remaining"] for r in stock_rolls) + EPS < stock:
                raise FulfillmentError(f"{nm}: roll yang dipilih ({sum(own[r]['length_remaining'] for r in stock_rolls):g}) "
                                       f"kurang dari qty stok sendiri {stock:g}.")
        for x in ic:
            src = {r["id"]: r for o in ln["other_entities"] if o["entity_id"] == x["entity_id"] for r in o.get("rolls") or []}
            if x["roll_ids"] and any(r not in src for r in x["roll_ids"]):
                raise FulfillmentError(f"{nm}: roll pilihan di PT sumber sudah tidak tersedia — muat ulang.")
            # UAT 24 Okt (P10.6) — roll di gudang khusus PT penjual tidak bisa langsung berganti pemilik.
            blok = [src[r].get("roll_no") or r for r in x["roll_ids"] if src.get(r) and src[r].get("usable") is False]
            if blok:
                raise FulfillmentError(
                    f"{nm}: roll {', '.join(blok[:4])} ada di gudang khusus PT sumber — pindahkan dulu ke gudang "
                    "bersama lewat Transfer Gudang, atau pilih roll di gudang bersama.")
            # P10-K2 — roll pilihan dikirim utuh: totalnya minimal sebesar qty yang diambil.
            if x["roll_ids"] and sum(src[r]["length_remaining"] for r in x["roll_ids"]) + EPS < x["qty"]:
                raise FulfillmentError(f"{nm}: roll pilihan ({sum(src[r]['length_remaining'] for r in x['roll_ids']):g}) "
                                       f"kurang dari qty ambil PT lain {x['qty']:g}.")
        if min(stock, reorder, wait) < 0:
            raise FulfillmentError(f"{nm}: qty tidak boleh negatif.")
        total = stock + reorder + wait + sum(x["qty"] for x in ic)
        if total <= EPS:
            continue
        if total > ln["backorder_qty"] + EPS:
            raise FulfillmentError(f"{nm}: total rencana {total:g} melebihi kekurangan {ln['backorder_qty']:g}.")
        if stock > ln["own_available"] + EPS and not raw.get("stock_roll_ids"):
            raise FulfillmentError(f"{nm}: stok sendiri hanya {ln['own_available']:g}.")
        if wait > ln["incoming_total"] + EPS:
            raise FulfillmentError(f"{nm}: perkiraan sisa barang datang untuk SO ini hanya {ln['incoming_total']:g} "
                                   "(SO yang lebih lama didahulukan).")
        avail = {o["entity_id"]: o["available"] for o in ln["other_entities"]}
        usable = {o["entity_id"]: o.get("usable_available", o["available"]) for o in ln["other_entities"]}
        for x in ic:
            if x["qty"] > avail.get(x["entity_id"], 0.0) + EPS:
                raise FulfillmentError(f"{nm}: stok di PT sumber hanya {avail.get(x['entity_id'], 0.0):g}.")
            if x["qty"] > usable.get(x["entity_id"], 0.0) + EPS:
                raise FulfillmentError(
                    f"{nm}: stok PT sumber yang ada di gudang bersama hanya {usable.get(x['entity_id'], 0.0):g} — "
                    "sisanya di gudang khusus PT itu; pindahkan dulu lewat Transfer Gudang.")
        plan.append({**ln, "stock": stock, "reorder": reorder, "wait": wait, "interco": ic, "stock_roll_ids": stock_rolls})
    if not plan:
        raise FulfillmentError("Isi minimal satu qty pemenuhan.")
    return plan


async def _assert_prices(plan: List[Dict[str, Any]], buyer: str) -> None:
    """Tolak SEBELUM ada yang dijalankan bila transfer belum punya harga internal."""
    from services import interco_price_service as ips
    missing: List[Dict[str, Any]] = []
    for ln in plan:
        for x in ln["interco"]:
            missing += await ips.ready_for(x["entity_id"], buyer, [ln["product_id"]]) or []
    if missing:
        skus = ", ".join(m["sku"] or m["product_id"] for m in missing)
        raise FulfillmentError(f"Belum ada harga internal untuk {skus} — buat/minta harga internal dulu, "
                               "lalu jalankan ulang rencana. Belum ada yang dijalankan.",
                               code="INTERCO_PRICE_MISSING", items=missing)


def _row(ln: Dict[str, Any], qty: float) -> Dict[str, Any]:
    return {"product_id": ln["product_id"], "product_name": ln["product_name"],
            "unit": ln["unit"], "backorder_qty": qty, "incoming_total": ln["incoming_total"],
            "promise_date": ln["promise_date"]}


async def _execute(order, plan, actor, note, done: List[Dict[str, Any]], n: Optional[Dict[str, Any]] = None, *, isi_stok: bool = True) -> None:
    """Jalankan rencananya; yang berhasil masuk `done`. `n` = niatnya: tiap dokumen yang lahir membawa penanda dari sana, jadi diulang sesudah
    server mati memakai dokumen yang sudah lahir. Rencana yang diteruskan disaring dulu (`_saring`). `isi_stok` False = stok sendiri tidak
    ditambah lagi, yang sempat terisi saja yang dihitung."""
    from services import backorder_service, niat as _niat
    tanda = (n or {}).get("id", "")
    for i, ln in enumerate(plan):
        if ln["stock"] > EPS:
            sudah = 0.0
            if n:   # yang tercadang sebelum langkah ini dicatat dulu: sesudah server mati terlihat berapa yang sempat terisi
                kunci = f"stok_{ln['product_id']}"
                awal = (n.get("langkah") or {}).get(kunci)
                if awal is not None:
                    sudah = round(max(0.0, _tercadang(order, ln["product_id"]) - awal), 2)
                elif isi_stok:
                    await _niat.catat(n, **{kunci: _tercadang(order, ln["product_id"])})
            got = sudah
            if isi_stok and ln["stock"] - sudah > EPS and not (sudah > EPS and ln.get("stock_roll_ids")):
                got = round(sudah + await backorder_service.fulfill_from_stock(order["id"], ln["product_id"], round(ln["stock"] - sudah, 2),
                                                                               actor.get("name", ""), roll_ids=ln.get("stock_roll_ids") or None), 2)
            if got <= EPS and not isi_stok:
                continue
            done.append({"mode": "stock", "product_id": ln["product_id"], "qty": got, "requested": ln["stock"],
                         "summary": f"{ln['product_name']}: {got:g} dari stok sendiri"})
    by_ent: Dict[str, List[Dict[str, Any]]] = {}
    for ln in plan:
        for x in ln["interco"]:
            by_ent.setdefault(x["entity_id"], []).append({**_row(ln, x["qty"]), "roll_ids": x.get("roll_ids") or []})
    for ent, rows in by_ent.items():
        penanda = f"{tanda}:{ent}" if tanda else ""
        res = await fds._take_from_other_entity(order, rows, actor, ent, note, **({"penanda": penanda} if penanda else {}))
        for r in rows:
            done.append({"mode": "interco", "product_id": r["product_id"], "qty": r["backorder_qty"],
                         "entity_id": ent, "ref_type": res.get("ref_type"), "ref_id": res.get("ref_id"),
                         "ref_number": res.get("ref_number"),
                         "summary": f"{r['product_name']}: {r['backorder_qty']:g} transfer dari PT lain ({res.get('ref_number') or '-'})"})
    rows = [_row(ln, ln["reorder"]) for ln in plan if ln["reorder"] > EPS]
    penanda = f"{tanda}:beli" if tanda else ""
    if rows:
        res = await fds._reorder_supplier(order, rows, actor, note, **({"penanda": penanda} if penanda else {}))
        added, existing = res.get("added") or {}, res.get("existing_pr_qty") or {}
        for r in rows:
            pid = r["product_id"]
            got = round(float(added.get(pid, 0.0)), 2)
            summ = (f"{r['product_name']}: {got:g} PO ke supplier ({res.get('ref_number') or '-'})" if got > EPS else
                    f"{r['product_name']}: PR terbuka {res.get('ref_number') or '-'} sudah ada "
                    f"({existing.get(pid, 0):g}) — qty TIDAK ditambah")
            done.append({"mode": "reorder", "product_id": pid, "qty": got, "requested": r["backorder_qty"],
                         "existing_pr_qty": existing.get(pid, 0.0), "reaffirmed": got <= EPS,
                         "ref_type": res.get("ref_type"), "ref_id": res.get("ref_id"), "ref_number": res.get("ref_number"),
                         "summary": summ})
    for ln in plan:
        if ln["wait"] > EPS:
            done.append({"mode": "wait", "product_id": ln["product_id"], "qty": ln["wait"],
                         "promise_date": ln["promise_date"],
                         "summary": f"{ln['product_name']}: {ln['wait']:g} tunggu barang datang (perkiraan, tidak dijamin)"
                                    + (f" (perkiraan {str(ln['promise_date'])[:10]})" if ln["promise_date"] else "")})


def _tercadang(order: Dict[str, Any], product_id: str) -> float:
    return round(sum(float(b.get("reserved_qty") or 0) for b in order.get("backorders") or [] if b.get("product_id") == product_id), 2)


def _angka_baris(ln: Dict[str, Any]) -> Dict[str, float]:
    return {"kurang": ln["backorder_qty"], "direncanakan": ln.get("planned_qty") or 0.0}


def _tolak_usang(opts: Dict[str, Any], lines_in: List[Dict[str, Any]], dilihat: Dict[str, Any]) -> None:
    """Rencana disusun dari kekurangan yang TAMPIL di layar. Bila kekurangan atau yang sudah direncanakan kini lain (keputusan yang sama
    terkirim dua kali, rekan mendahului, barang masuk) → 409 `ISIAN_USANG`, belum ada yang dijalankan (`services/simpan_usang.py`)."""
    from services import simpan_usang as su
    from services.special_order_status import angka
    kini = {ln["product_id"]: ln for ln in opts["lines"]}
    riwayat, usang = opts.get("decisions") or [], []
    for pid in dict.fromkeys(str(x.get("product_id") or "") for x in lines_in or []):
        lihat, ln = dilihat.get(pid), kini.get(pid)
        if not isinstance(lihat, dict) or not ln or su.sama({k: lihat.get(k) for k in ("kurang", "direncanakan")}, _angka_baris(ln)):
            continue
        baru = [d for d in riwayat[int(lihat.get("keputusan") or 0):] if pid in (d.get("products") or [])]
        orang = su.siapa(baru[-1].get("by_id"), baru[-1].get("by"), baru[-1].get("at")) if baru else {"oleh": "barang masuk atau perubahan pesanan", "pada": ""}
        usang.append({"field": pid, "label": f"Kekurangan {ln.get('product_name') or 'barang'} (kini {angka(ln['backorder_qty'])} {ln.get('unit') or ''}".rstrip() + ")", **orang})
    if usang:
        raise su.galat_usang(usang, {x["field"]: _angka_baris(kini[x["field"]]) for x in usang})


SISANYA = "Sisanya tidak dijalankan: "
JENIS = "rencana_pemenuhan"   # niatnya di `niat_transaksi` (`services/niat.py`)
#: Isian rencana yang disimpan di niatnya: cukup untuk diteruskan tanpa menghitung ulang pilihannya.
_ISI_BARIS = ("product_id", "product_name", "unit", "backorder_qty", "incoming_total", "promise_date", "stock", "stock_roll_ids", "interco", "reorder",
              "wait")


async def decide_plan(order_id: str, lines_in: List[Dict[str, Any]], actor: Dict[str, Any],
                      note: str = "", *, dilihat: Optional[Dict[str, Any]] = None, dari_layar: bool = False) -> Dict[str, Any]:
    """Jalankan rencana pemenuhan. Satu orang pada satu waktu per pesanan (`kunci_pesanan`), angkanya dibaca ulang di dalam kunci, dan
    `dilihat` = {barang: {kurang, direncanakan, keputusan}} yang tampil di layar penyusunnya: rencana yang sudah basi ditolak, jadi
    keputusan yang sama terkirim dua kali tidak menjadi dua transaksi. `dari_layar` = penandanya wajib ada.

    Rencananya melahirkan transaksi antar-PT dan PR sebelum tercatat di pesanan, jadi niatnya ditulis dulu. Rencana pesanan ini yang terhenti:
    permintaan yang sama dikirim lagi → diteruskan; pilihan LAIN → yang lama tidak pernah dijalankan. Yang belum melahirkan apa pun ditutup dan
    pilihan ini langsung jalan; yang sudah melahirkan dokumen dicatat dulu apa adanya dan orangnya diberi tahu, karena sisanya sudah lain."""
    from services import atomic_claim as saga, niat as _niat
    from services.pesanan_tuntas import kunci_pesanan   # jumlahnya dibaca di sini: koreksi yang terhenti dituntaskan dulu
    async with kunci_pesanan(order_id, "menjalankan rencana pemenuhan"):
        kunci = _niat.kunci_niat(JENIS, [order_id, lines_in, dilihat])
        sama = await _niat.kiriman_ulang(JENIS, kunci)
        if sama and sama["gl_status"] == "posted":
            return await _jawaban(order_id, sama["id"])
        terhenti = await db[_niat.COLL].find_one({"jenis": JENIS, "doc_id": order_id, "gl_status": {"$in": ["pending", "failed"]}}, {"_id": 0, "id": 1})
        if terhenti:
            if (await fds._order(order_id)).get(saga.LOCK):   # isian stoknya sendiri belum tuntas; penyapu meneruskan keduanya berurutan
                await saga.tolak_kalah("sales_orders", order_id)
            if sama and sama["id"] == terhenti["id"]:
                await _niat.lanjutkan(terhenti["id"], actor, paksa=True)
                return await _jawaban(order_id, terhenti["id"])
            sudah = {d.get("rencana_id") for d in fds.decision_history(await fds._order(order_id))}   # sudah terbaca di layarnya
            n = await _niat.ambil(terhenti["id"], paksa=True)
            tercatat = await _hentikan(n, f"{actor.get('name') or 'Admin Sales'} memilih cara lain")
            if tercatat and n["id"] not in sudah:
                raise HTTPException(status_code=409, detail={"code": "RENCANA_LAMA_TERCATAT", "message": (
                    f"Rencana sebelumnya sempat terhenti, tetapi ini sudah jalan: {'; '.join(p['summary'] for p in tercatat['parts'])}. Itu sekarang "
                    "tercatat, dan yang baru saja Anda pilih belum dijalankan. Lihat sisanya, lalu kirim lagi.")})
        return await _mulai(order_id, lines_in, actor, note, dilihat, dari_layar, kunci)


async def _mulai(order_id: str, lines_in: List[Dict[str, Any]], actor: Dict[str, Any], note: str,
                 dilihat: Optional[Dict[str, Any]], dari_layar: bool, kunci: str) -> Dict[str, Any]:
    from services import niat as _niat
    order = await fds._order(order_id)
    opts = await plan_options(order)
    _tolak_usang(opts, lines_in, dilihat or {})
    await _periksa_roll_sendiri(order, lines_in, opts)
    plan = _validate(lines_in, opts)
    await _periksa_lot(order, plan)
    await _assert_prices(plan, order.get("entity_id") or "")
    if dari_layar and any(not isinstance((dilihat or {}).get(ln["product_id"]), dict) for ln in plan):
        from services.simpan_usang import galat_penanda
        raise galat_penanda(["Rencana pemenuhan"])
    n = await _niat.mulai(JENIS, order_id, entity_id=order.get("entity_id") or "", number=order.get("number") or "", actor=actor, kunci=kunci, isi={
        "rencana": [{k: ln[k] for k in _ISI_BARIS if k in ln} for ln in plan], "baris_kurang": len(opts["lines"]),
        "catatan": note or "", "pada": now_iso()})
    await _jalankan(n, order, actor)
    return await _jawaban(order_id, n["id"])


async def lanjutkan(n: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Pelanjut niatnya (`niat.PELANJUT_NIAT`), atas nama orang yang memutuskannya. Rencana yang ditutup karena keadaannya sudah lain bukan
    kegagalan: penyapu melewatinya, orang yang menekan Lanjutkan diberi tahu sebabnya."""
    from services import niat as _niat
    from services.pesanan_tuntas import kunci_pesanan
    pemutus = await db.users.find_one({"id": (n.get("actor") or {}).get("id") or "__none__"}, {"_id": 0, "password_hash": 0})
    async with kunci_pesanan(n["doc_id"], "meneruskan rencana pemenuhan"):
        order = await fds._order(n["doc_id"])
        plan, sebab = await _saring(n, order)
        try:
            await _jalankan(n, order, pemutus or n.get("actor") or actor, plan, sebab)
        except FulfillmentError:
            if actor.get("id") != _niat.SISTEM["id"]:
                raise


async def batalkan(n: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """`niat.PEMBATAL_NIAT`: orang memutuskan rencananya tidak diteruskan. Dokumen yang sudah lahir tetap ada dan dicatat; yang belum, ditutup."""
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(n["doc_id"], "membatalkan rencana pemenuhan"):
        await _hentikan(n, f"Dibatalkan {actor.get('name') or 'Admin'}")


async def _hentikan(n: Dict[str, Any], sebab: str) -> Optional[Dict[str, Any]]:
    """Rencana yang terhenti tidak diteruskan: tidak ada dokumen baru. → keputusan yang tercatat untuk yang sudah lahir, atau None."""
    order = await fds._order(n["doc_id"])
    pemutus = await db.users.find_one({"id": (n.get("actor") or {}).get("id") or "__none__"}, {"_id": 0, "password_hash": 0})
    rencana, plan, awal = n["isi"]["rencana"], await _yang_lahir(n), n.get("langkah") or {}
    if all(a["interco"] == ln["interco"] and a["reorder"] == ln["reorder"] and _tercadang(order, ln["product_id"]) - awal.get(
            f"stok_{ln['product_id']}", _tercadang(order, ln["product_id"])) + EPS >= ln["stock"] for a, ln in zip(plan, rencana)):
        plan, sebab = rencana, ""             # semuanya sudah jalan sebelum servernya mati, tinggal dicatat
    try:
        return await _jalankan(n, order, pemutus or n.get("actor") or {}, plan, sebab and f"{SISANYA}{sebab}.", isi_stok=False)
    except FulfillmentError:   # belum ada yang lahir: niatnya sudah ditutup batal
        return None


async def _yang_lahir(n: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Rencana yang tersisa bila hanya dokumen yang SUDAH lahir yang dihitung (transaksi, bukan permintaannya; PR)."""
    ada_pr = await fds.pr_rencana(f"{n['id']}:beli")
    lahir = {e: await fds.transaksi_rencana(f"{n['id']}:{e}") for e in {x["entity_id"] for ln in n["isi"]["rencana"] for x in ln["interco"]}}
    return [{**ln, "interco": [x for x in ln["interco"] if lahir[x["entity_id"]]], "reorder": ln["reorder"] if ada_pr else 0.0, "wait": 0.0}
            for ln in n["isi"]["rencana"]]


async def _saring(n: Dict[str, Any], order: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], str]:
    """Rencana yang diteruskan sesudah server mati, dan sebab bagian yang gugur. Yang sudah lahir tetap. Yang belum hanya dibuat bila lolos
    pemeriksaan yang sama dengan rencana baru pada keadaan SEKARANG: pesanannya bisa sudah batal atau dikurangi, barangnya datang, stok PT
    lain habis, atau harganya berakhir. Bila tidak, semuanya yang belum lahir gugur dan orangnya memutuskan lagi."""
    lahir = await _yang_lahir(n)
    kurang = {b["product_id"]: float(b["backorder_qty"]) for b in await fds.shortages(order)}
    awal = n.get("langkah") or {}
    belum, isi = [], []
    for ln, ada in zip(n["isi"]["rencana"], lahir):
        pt = [x for x in ln["interco"] if x not in ada["interco"]]
        beli = ln["reorder"] - ada["reorder"]
        dipakai = sum(x["qty"] for x in ada["interco"]) + ada["reorder"]
        baru = sum(x["qty"] for x in pt) + beli
        if baru > EPS:
            terisi = max(0.0, _tercadang(order, ln["product_id"]) - awal.get(f"stok_{ln['product_id']}", _tercadang(order, ln["product_id"])))
            sisa = round(kurang.get(ln["product_id"], 0.0) - dipakai - max(0.0, ln["stock"] - terisi), 2)
            if baru > sisa + EPS:
                if order.get("status") in ("cancelled", "expired"):
                    return lahir, "pesanannya sudah batal"
                return lahir, f"kekurangan {ln['product_name'] or 'barang'} sudah berubah (kini {max(sisa, 0):g} {ln.get('unit') or ''}".rstrip() + ")"
            isi.append({"product_id": ln["product_id"], "interco": pt, "reorder_qty": beli})
        belum.append({**ln, "wait": ln["wait"] if kurang.get(ln["product_id"], 0.0) > EPS else 0.0})
    if isi:
        try:
            baru = _validate(isi, await plan_options(order))
            await _assert_prices(baru, order.get("entity_id") or "")
        except FulfillmentError as exc:
            return lahir, str(exc)
    return belum, ""


def _ditolak(exc: Exception) -> str:
    """Kalimat penolakan aturan, atau "" bila galatnya bukan penolakan (server bermasalah, kunci sedang dipakai, proses sudah diteruskan)."""
    from services import atomic_claim as saga, niat as _niat
    from services.gl_service import ClosedPeriodError, JournalValidationError
    from services.interco_service import IntercoConflict, IntercoError
    from services.internal_request_service import InternalRequestError
    from services.restock_service import RestockError
    if isinstance(exc, HTTPException):
        return _niat._pesan(exc) if 400 <= exc.status_code < 500 and not saga.sedang_dikunci(exc) else ""
    if isinstance(exc, (FulfillmentError, InternalRequestError, IntercoError, IntercoConflict, RestockError, ClosedPeriodError, JournalValidationError)):
        return _niat._pesan(exc)
    return ""


async def _jalankan(n: Dict[str, Any], order: Dict[str, Any], actor: Dict[str, Any], plan: Optional[List[Dict[str, Any]]] = None, sebab: str = "",
                    *, isi_stok: bool = True) -> Dict[str, Any]:
    """Jalankan (sisa) rencananya lalu catat keputusannya. → keputusannya. Tidak ada satu pun yang lahir → niatnya ditutup batal dan sebabnya
    dilempar; yang menggantung hanya rencana yang dokumennya sudah lahir tetapi servernya bermasalah sebelum mencatatnya."""
    from services import niat as _niat
    isi, order_id = n["isi"], order["id"]
    note = isi["catatan"]
    tercatat = next((d for d in fds.decision_history(order) if d.get("rencana_id") == n["id"]), None)
    if tercatat:   # mati sesudah tercatat: tinggal ekor catatannya
        await fds.catat_amandemen(order, tercatat)
        await _niat.tutup(n)
        return tercatat
    done: List[Dict[str, Any]] = []
    error = sebab
    try:
        await _execute(order, isi["rencana"] if plan is None else plan, actor, note, done, n, isi_stok=isi_stok and not sebab)
    except Exception as exc:
        if isinstance(exc, HTTPException) and isinstance(exc.detail, dict) and exc.detail.get("code") == KODE:
            raise                      # niatnya sudah diteruskan proses lain: tidak ada yang ditulis dari sini
        tolak = _ditolak(exc)
        if not done and not await _ada_lahir(n):
            await _gugurkan(n, tolak or "server bermasalah sebelum ada yang dibuat", actor)
            if isinstance(exc, (FulfillmentError, HTTPException)) or not tolak:
                raise
            raise FulfillmentError(tolak) from exc
        if not tolak or not done:
            await _niat.belum_jadi(n, exc)
            raise
        error = tolak
    if not done:
        await _gugurkan(n, sebab or "barangnya sudah tidak kurang", actor)
        raise FulfillmentError(f"Rencana ini tidak diteruskan: {(sebab or 'barangnya sudah tidak kurang').rstrip('.')}.")
    if sebab or error:
        await _tutup_permintaan(n, error, actor)
    plan = isi["rencana"]
    modes = {p["mode"] for p in done}
    # G3 D4-PLAN-03 — "penuh" dihitung dari qty yang BENAR-BENAR tercatat, bukan qty permintaan;
    # kegagalan sebagian selalu partial dan sisa tetap backorder.
    got: Dict[str, float] = {}
    for p in done:
        got[p["product_id"]] = got.get(p["product_id"], 0.0) + float(p.get("qty") or 0)
    full = (not error and len(plan) == isi["baris_kurang"]
            and all(abs(got.get(ln["product_id"], 0.0) - ln["backorder_qty"]) <= EPS for ln in plan))
    decision = {
        "rencana_id": n["id"],
        "mode": next(iter(modes)) if len(modes) == 1 else "split",
        "scope": "full" if full else "partial",
        "by": actor.get("name", ""), "by_id": actor.get("id", ""), "by_role": actor.get("role", ""),
        "at": isi["pada"], "note": (note or "").strip()[:400],
        "summary": ("Penuh" if full else "Sebagian") + " — " + "; ".join(p["summary"] for p in done),
        "parts": done, "products": sorted({p["product_id"] for p in done}),
        "error": error or None,
        "remaining": {ln["product_id"]: round(max(0.0, ln["backorder_qty"] - got.get(ln["product_id"], 0.0)), 2)
                      for ln in plan},
        "ref_type": next((p.get("ref_type") for p in done if p.get("ref_type")), ""),
        "ref_id": next((p.get("ref_id") for p in done if p.get("ref_id")), ""),
        "ref_number": next((p.get("ref_number") for p in done if p.get("ref_number")), ""),
    }
    await fds._record(await fds._order(order_id), decision)
    await _niat.tutup(n)
    return decision


async def _ada_lahir(n: Dict[str, Any]) -> bool:
    return any(ln["interco"] or ln["reorder"] > EPS for ln in await _yang_lahir(n))


async def _gugurkan(n: Dict[str, Any], sebab: str, actor: Dict[str, Any]) -> None:
    from services import niat as _niat
    await _tutup_permintaan(n, sebab, actor)
    await _niat.tutup(n, batal=True)


async def _tutup_permintaan(n: Dict[str, Any], sebab: str, actor: Dict[str, Any]) -> None:
    """Permintaan antar-PT rencana ini yang tidak jadi transaksi tidak dibiarkan menunggu di antrean orang lain."""
    from services import internal_request_service as irs
    async for r in db.internal_requests.find({"rencana_ref": {"$regex": f"^{n['id']}:"}, "status": irs.STATUS_SUBMITTED}, {"_id": 0, "id": 1}):
        sebab = sebab[len(SISANYA):] if sebab.startswith(SISANYA) else sebab      # kalimat keputusannya, bukan kalimat permintaannya
        await irs.tutup_dari_rencana(r["id"], actor, f"Tidak jadi: {sebab}"[:300])


async def _jawaban(order_id: str, rencana_id: str) -> Dict[str, Any]:
    """Jawaban rencana yang sudah tuntas, untuk permintaan yang sama yang dikirim lagi."""
    order = await fds._order(order_id)
    return _balasan(order, next((d for d in fds.decision_history(order) if d.get("rencana_id") == rencana_id), {}))


def _balasan(order: Dict[str, Any], decision: Dict[str, Any]) -> Dict[str, Any]:
    if decision.get("error"):
        raise FulfillmentError(f"{decision['error'][0].upper()}{decision['error'][1:]} — bagian yang SUDAH dijalankan & tercatat: {decision['summary']}")
    return {"order_id": order["id"], "order_number": order.get("number"), "decision": decision, "decisions": fds.decision_history(order)}
