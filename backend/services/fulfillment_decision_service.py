"""FASE E-8 (E8.10b#4 · US16) — **KEPUTUSAN PEMENUHAN** milik Admin Sales.

Satu pintu untuk tiga jalan yang selama ini tersebar di lima layar:

  1. **Ambil dari PT lain**   → Permintaan Internal (PIN) + jadikan transaksi antar-PT
                                (mesin G-6, dokumen kembar) **bertaut ke pesanannya**.
  2. **Reorder ke supplier**  → PR dari SO (`restock_service`, jejak dua arah).
  3. **Tahan untuk barang masuk** → catat keputusan menunggu + tanggal janji dari PO
                                yang sudah di jalan (backorder tetap mesin yang bekerja).

PRINSIP: **tidak ada mesin baru.** Modul ini hanya menyatukan mesin yang sudah
terbukti + MENCATAT keputusannya pada pesanan (`sales_orders.fulfillment_decision`)
supaya pertanyaan "kenapa pesanan ini menunggu?" terjawab di layar, bukan di ingatan
orang. Karena keputusannya menempel pada dokumen pesanan, tidak ada koleksi baru.

WEWENANG: seluruh jalur di sini adalah wewenang PENUH Admin Sales — tanpa persetujuan
manajer (keputusan pemilik E8.10b#4). Satu-satunya kunci yang bisa menahan adalah
ambang rupiah antar-PT di Pusat Pengaturan (bawaan: tidak mengunci Admin Sales).
"""
from typing import Any, Dict, Iterable, List, Optional, Set

from db import db
from core_utils import now_iso, safe_doc

MODES = ("interco", "reorder", "wait")


class FulfillmentError(Exception):
    """Kegagalan ber-alasan (dipetakan ke 400/409 oleh router)."""

    def __init__(self, message: str = "", code: str = "", items: Optional[List[Dict[str, Any]]] = None):
        super().__init__(message)
        self.code = code
        self.items = items or []

    def detail(self) -> Any:
        return {"code": self.code, "message": str(self), "items": self.items} if self.code else str(self)


async def _order(order_id: str) -> Dict[str, Any]:
    o = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not o:
        raise FulfillmentError("Pesanan tidak ditemukan.")
    return o


async def shortages(order: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Baris yang kurang stok pada satu pesanan — dari papan pending SO yang sudah ada."""
    from services import stock_bucket_service as sbs
    board = await sbs.pending_so_board({"entity_id": order.get("entity_id")})
    return [b for b in board if b.get("order_id") == order["id"]]


async def _usable_stock_by_entity(product_ids: List[str], buyer_entity_id: str, bs: Iterable[str] = ()) -> Dict[Any, float]:
    """{(pemilik, produk): panjang tersedia} — hanya roll di gudang yang boleh dipakai PT pembeli.
    T-43 — rumus stok umum yang sama dengan `internal_request_service.availability`: BS, gudang retur, dan yang disisihkan tidak ikut;
    `bs` = barang yang barisnya Barang BS, yang justru memakai roll BS."""
    from services import warehouse_scope_service as _whs
    if not product_ids or not buyer_entity_id:
        return {}
    ok_wh = [w["id"] async for w in db.warehouses.find(_whs.usable_query(buyer_entity_id), {"_id": 0, "id": 1})]
    # FIX-2 (B3a STK-5 D7/DUP-4) — definisi tunggal `stock_figures`: dulu Σ `length_remaining` roll `available` mentah
    # (panjang dipesan potong & cadangan makloon ikut "bisa dipakai").
    from services.stock_figures import available_by_owner
    out: Dict[Any, float] = {}
    bs = set(bs)
    for ids, umum in (([p for p in product_ids if p not in bs], True), ([p for p in product_ids if p in bs], False)):
        if not ids:
            continue
        for (pid, owner), v in (await available_by_owner(ids, warehouse_ids=ok_wh, untuk_pesanan=True, umum=umum)).items():
            out[(owner or "", pid or "")] = round(float(v["qty"]), 4)
    return out


def produk_bs(order: Dict[str, Any], product_ids: Iterable[str]) -> Set[str]:
    """Barang yang barisnya di pesanan ini Barang BS."""
    from services.bs_penjualan import baris_bs
    baris = {it.get("product_id"): it for it in order.get("items") or []}
    return {p for p in product_ids if baris_bs(order, baris.get(p) or {})}


async def options(order: Dict[str, Any]) -> Dict[str, Any]:
    """Tiga pilihan + kelayakannya masing-masing (supaya tombol tidak mati tanpa alasan)."""
    from services.internal_request_service import availability
    from services import restock_service

    kurang = await shortages(order)
    buyer = order.get("entity_id") or ""
    bs = produk_bs(order, [b["product_id"] for b in kurang])

    # Kandidat PT sumber: yang punya stok cukup untuk SETIAP baris kurang.
    ent_rows = await db.business_entities.find(
        {"status": "active"}, {"_id": 0, "id": 1, "short_name": 1, "legal_name": 1}).to_list(200)
    kandidat: List[Dict[str, Any]] = []
    usable = await _usable_stock_by_entity([b["product_id"] for b in kurang], buyer, bs)
    for ent in ent_rows:
        if ent["id"] == buyer:
            continue
        lines, cukup_semua = [], bool(kurang)
        for b in kurang:
            av = await availability(b["product_id"], buyer, bs=b["product_id"] in bs)
            punya = round(float((av.get("by_entity") or {}).get(ent["id"], 0.0)), 4)
            # UAT 24 Okt (P10.6) — yang bisa langsung berganti pemilik hanya stok di gudang yang BOLEH dipakai PT
            # pembeli (gudang bersama). Sisanya ada di gudang khusus penjual → pindahkan dulu (Transfer Gudang).
            pakai = round(min(punya, usable.get((ent["id"], b["product_id"]), 0.0)), 4)
            cukup = pakai + 0.0001 >= float(b["backorder_qty"])
            cukup_semua = cukup_semua and cukup
            lines.append({"product_id": b["product_id"], "product_name": b["product_name"],
                          "needed": b["backorder_qty"], "available": punya, "usable_available": pakai,
                          "needs_move": round(max(punya - pakai, 0.0), 4), "enough": cukup})
        kandidat.append({
            "entity_id": ent["id"],
            "entity_name": ent.get("short_name") or ent.get("legal_name") or ent["id"],
            "enough": cukup_semua, "lines": lines,
        })
    kandidat.sort(key=lambda c: (not c["enough"], c["entity_name"]))

    state = {}
    try:
        state = await restock_service.order_restock_state(order["id"])
    except Exception:  # noqa: BLE001 — panel tetap harus tampil walau kandidat gagal dihitung
        state = {}

    incoming = round(sum(float(b.get("incoming_total") or 0) for b in kurang), 4)
    promise = next((b.get("promise_date") for b in kurang if b.get("promise_date")), "")

    from services import so_verify_service

    open_pr = next((str(r.get("open_pr_number") or "") for r in (state or {}).get("candidates", [])
                    if r.get("open_pr_number")), "")
    return {
        "order_id": order["id"], "order_number": order.get("number"),
        "customer_name": order.get("customer_name"),
        "entity_id": buyer,
        "order_preview": await so_verify_service.order_preview(order),
        "shortages": kurang,
        "decision": order.get("fulfillment_decision") or None,
        # T4 audit training 2026-06 — JEJAK keputusan (lama → baru); memutuskan ulang
        # menambah baris, tidak menimpa.
        "decisions": decision_history(order),
        "options": {
            "interco": {
                "available": any(c["enough"] for c in kandidat),
                "candidates": kandidat,
                "reason": ("" if any(c["enough"] for c in kandidat) else
                           ("Stok PT lain ada, tetapi di gudang khusus PT itu — pindahkan dulu ke gudang bersama "
                            "lewat Transfer Gudang, baru ambil dari PT lain."
                            if any(ln["needs_move"] > 0 for c in kandidat for ln in c["lines"]) else
                            "Belum ada badan usaha grup yang stoknya cukup untuk semua baris.")),
            },
            "reorder": {
                "available": bool(kurang),
                "open_pr_number": open_pr,
                "reason": ("" if kurang else "Tidak ada kekurangan pada pesanan ini."),
                "hint": (f"{open_pr} masih terbuka — memilih Reorder lagi MENEGASKAN PR itu "
                         "(tidak membuat PR kembar)." if open_pr and kurang else ""),
            },
            "wait": {
                "available": incoming > 0,
                "incoming_total": incoming,
                "promise_date": promise,
                "reason": ("" if incoming > 0 else
                           "Tidak ada barang masuk terjadwal — pilih ambil dari PT lain "
                           "atau reorder ke supplier."),
            },
        },
    }


def decision_history(order: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Jejak keputusan lama → baru. Dokumen lama (hanya `fulfillment_decision`)
    dibaca sebagai jejak satu baris supaya riwayatnya tidak hilang."""
    hist = list(order.get("fulfillment_decisions") or [])
    last = order.get("fulfillment_decision")
    if not hist and last:
        hist = [last]
    return hist


async def _record(order: Dict[str, Any], decision: Dict[str, Any]) -> None:
    prev = order.get("fulfillment_decision") or None
    if prev:
        decision["supersedes"] = {"mode": prev.get("mode", ""), "summary": prev.get("summary", ""),
                                  "by": prev.get("by", ""), "at": prev.get("at", "")}
    hist = decision_history(order) + [decision]
    await db.sales_orders.update_one(
        {"id": order["id"]},
        {"$set": {"fulfillment_decision": decision, "fulfillment_decisions": hist,
                  "updated_at": now_iso()},
         "$push": {"status_history": {
             "status": "fulfillment_decision", "stage": decision["mode"],
             "timestamp": decision["at"], "user": decision["by"],
             "note": decision["summary"]}}})
    # 2026-10 — keputusan Admin Sales = SUMBER resmi pemenuhan → tercatat sebagai amandemen SO.
    from services import amendment_service as _amd
    labels = {"stock": "Stok sendiri", "interco": "Transfer PT lain", "reorder": "PO supplier",
              "wait": "Tunggu barang datang"}
    # Audit UI tahap 2 (G1-17) — satuan ikut dicatat supaya Pusat Amandemen menulis "1,35 yard", bukan angka polos.
    units = {it.get("product_id"): (it.get("base_unit") or it.get("unit") or "") for it in (order.get("items") or [])}
    changes = [{"product_id": p.get("product_id", ""),
                "unit": p.get("unit") or units.get(p.get("product_id"), ""),
                "product_name": str(p.get("summary") or "").split(":")[0] or "Pesanan",
                "field": "fulfillment", "label": labels.get(p.get("mode"), p.get("mode") or "Pemenuhan"),
                "from": "Kekurangan",
                "to": f"{float(p.get('qty') or 0):g}" + (f" · {p['ref_number']}" if p.get("ref_number") else "")}
               for p in decision.get("parts") or []] or [
        {"product_id": "", "product_name": "Pesanan", "field": "fulfillment", "label": "Pemenuhan",
         "from": "Kekurangan", "to": decision.get("summary", "")}]
    await _amd.record_event(order, "fulfillment_decision", "Keputusan pemenuhan Admin Sales", changes,
                            {"name": decision.get("by", ""), "id": decision.get("by_id", "")},
                            note=decision.get("note") or decision.get("summary", ""))


async def decide(order_id: str, mode: str, actor: Dict[str, Any], *,
                 source_entity_id: str = "", note: str = "",
                 product_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    if mode not in MODES:
        raise FulfillmentError(f"Mode pemenuhan tidak dikenal: {mode}")
    # Dua putusan bersamaan atas pesanan yang sama: yang kedua membaca sisa kekurangannya. Koreksi yang terhenti dituntaskan dulu.
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(order_id, "memutuskan pemenuhan"):
        return await _putuskan(order_id, mode, actor, source_entity_id, note, product_ids)


async def _putuskan(order_id: str, mode: str, actor: Dict[str, Any], source_entity_id: str, note: str,
                    product_ids: Optional[List[str]]) -> Dict[str, Any]:
    order = await _order(order_id)
    kurang = await shortages(order)
    if product_ids:
        kurang = [b for b in kurang if b["product_id"] in set(product_ids)]
    if not kurang:
        raise FulfillmentError(
            "Tidak ada kekurangan yang perlu diputuskan pada pesanan ini "
            "(tidak ada barang Pending di pesanan ini).")

    hasil: Dict[str, Any] = {}
    if mode == "interco":
        hasil = await _take_from_other_entity(order, kurang, actor, source_entity_id, note)
    elif mode == "reorder":
        hasil = await _reorder_supplier(order, kurang, actor, note)
    else:
        hasil = await _wait_incoming(order, kurang, actor, note)

    decision = {
        "mode": mode, "by": actor.get("name", ""), "by_id": actor.get("id", ""),
        "by_role": actor.get("role", ""), "at": now_iso(),
        "note": (note or "").strip()[:400],
        "summary": hasil["summary"],
        "ref_type": hasil.get("ref_type", ""), "ref_id": hasil.get("ref_id", ""),
        "ref_number": hasil.get("ref_number", ""),
        "products": [b["product_id"] for b in kurang],
    }
    await _record(order, decision)
    return {"order_id": order["id"], "order_number": order.get("number"),
            "decision": decision, "decisions": decision_history(order) + [decision], **hasil}


async def _roll_note(roll_ids) -> str:
    if not roll_ids:
        return ""
    nos = [r.get("roll_no") or r["id"] async for r in db.inventory_rolls.find({"id": {"$in": list(roll_ids)}},
                                                                            {"_id": 0, "id": 1, "roll_no": 1})]
    return f" · roll pilihan: {', '.join(nos)}"


async def _take_from_other_entity(order, kurang, actor, source_entity_id, note):
    """PIN → transaksi antar-PT, bertaut pesanan (E8.12: `source_order_id`)."""
    from services import internal_request_service as irs
    if not source_entity_id:
        raise FulfillmentError(
            "Pilih badan usaha sumber dulu — daftar kandidat beserta stok & kesiapan "
            "harga internalnya ada di panel pemenuhan.")
    # UAT 24 Okt (P10-K2) — roll pilihan dikirim UTUH (tidak dipotong di gudang penjual): qty transaksi antar-PT =
    # total panjang roll pilihan, supaya tagihan = barang yang benar-benar pindah. Kelebihannya jadi stok PT pembeli.
    lens: Dict[str, float] = {}
    _ids = [r for b in kurang for r in (b.get("roll_ids") or [])]
    if _ids:
        async for r in db.inventory_rolls.find({"id": {"$in": _ids}}, {"_id": 0, "id": 1, "length_remaining": 1}):
            lens[r["id"]] = float(r.get("length_remaining") or 0)
    payload = {
        "items": [{"product_id": b["product_id"],
                   "quantity": round(max(float(b["backorder_qty"]),
                                         sum(lens.get(r, 0.0) for r in (b.get("roll_ids") or []))), 2),
                   # Trial 22 Okt (E5) — roll yang dipilih Admin Sales di PT sumber (dipakai gudang penjual).
                   "preferred_roll_ids": b.get("roll_ids") or [],
                   "notes": f"kekurangan {order.get('number')}" + (await _roll_note(b.get("roll_ids")))} for b in kurang],
        "reason": (note or f"Memenuhi kekurangan pesanan {order.get('number')} "
                           f"({order.get('customer_name')})")[:400],
        "notes": note or "",
        "source_order_id": order["id"],
    }
    req = None
    try:
        # `cross_entity=False`: Admin Sales BUKAN peran lintas-entitas — sumber tidak
        # ditulis saat membuat permintaan, melainkan saat mengesahkannya di bawah.
        req = await irs.create(payload, actor, order.get("entity_id") or "", cross_entity=False)
        pair = await irs.convert(req["id"], actor, source_entity_id=source_entity_id,
                                 submit_now=True,
                                 notes=f"Pemenuhan {order.get('number')}")
    except irs.InternalRequestError as exc:
        # 2026-10 — konversi gagal (mis. belum ada harga internal) → permintaan tidak boleh yatim.
        if req:
            try:
                await irs.cancel(req["id"], actor, f"Otomatis batal: {exc}"[:300])
            except irs.InternalRequestError:
                pass
        raise FulfillmentError(str(exc)) from exc

    ic = (pair.get("interco") or {}) if isinstance(pair, dict) else {}
    buyer_doc = ic.get("buyer") or {}
    seller_doc = ic.get("seller") or {}
    nomor = buyer_doc.get("number") or seller_doc.get("number") or ""

    # E8.12/A8 — JEJAK DUA ARAH pesanan ⇄ transaksi antar-PT. Tanpa ini pertanyaan
    # "transaksi antar-PT ini untuk pesanan siapa?" hanya terjawab dari catatan bebas.
    from services import doc_refs_service as refs
    for ict_id in (buyer_doc.get("id", ""), seller_doc.get("id", "")):
        if ict_id:
            await refs.safe_link(("interco_transaction", ict_id),
                                 ("sales_order", order["id"]), "fulfills",
                                 note=f"kekurangan {order.get('number')}")
    return {
        "ref_type": "interco_transaction",
        "ref_id": buyer_doc.get("id", "") or seller_doc.get("id", ""),
        "ref_number": nomor,
        "internal_request": {"id": req["id"], "number": req.get("number")},
        "interco": {"pair_id": ic.get("pair_id", ""),
                    "buyer_number": buyer_doc.get("number", ""),
                    "seller_number": seller_doc.get("number", ""),
                    "grand_total": seller_doc.get("grand_total", 0)},
        "summary": (f"Kekurangan diambil dari PT lain lewat {nomor or 'transaksi antar-PT'} "
                    f"(permintaan {req.get('number')})"),
    }


async def _reorder_supplier(order, kurang, actor, note):
    """PR dari SO — mesin `restock_service` (jejak dua arah `source_ref_id`)."""
    from services import restock_service
    # T4 — memutuskan ulang "Reorder" saat PR-nya masih terbuka BUKAN galat: keputusan
    # ditegaskan ulang menunjuk PR yang ada (tidak lahir PR kembar). Baris yang belum
    # ber-PR tetap dibuatkan PR.
    open_prs = [p for p in await restock_service._open_restock_prs(order["id"])
                if p.get("status") in restock_service.OPEN_PR_STATUSES]
    already: Dict[str, Dict[str, Any]] = {}
    for p in open_prs:
        for it in p.get("items") or []:
            already.setdefault(it.get("product_id", ""), p)
    baru = [b for b in kurang if b["product_id"] not in already]
    # G3 D4-PLAN-01 — qty yang BENAR-BENAR menjadi pasokan baru per produk (reaffirm = 0) +
    # qty PR terbuka yang sudah ada, supaya rencana tidak mencatat pembelian yang tidak terjadi.
    existing = {pid: round(sum(float(it.get("quantity") or 0) for it in (p.get("items") or [])
                               if it.get("product_id") == pid), 2) for pid, p in already.items()}
    if not baru:
        pr = already[kurang[0]["product_id"]]
        nomor = pr.get("number") or ""
        return {"ref_type": "purchase_requisition", "ref_id": pr.get("id", ""),
                "ref_number": nomor, "requisition": pr, "reaffirmed": True,
                "added": {}, "existing_pr_qty": existing,
                "summary": f"Reorder ditegaskan ulang — {nomor} masih terbuka"}
    items = [{"product_id": b["product_id"], "quantity": b["backorder_qty"],
              "unit": b.get("unit", ""), "note": f"kekurangan {order.get('number')}"}
             for b in baru]
    try:
        res = await restock_service.request_repeat_restock(
            order["id"], items, actor,
            reason=(note or f"Reorder untuk memenuhi {order.get('number')}")[:300],
            notes=note or "", submit_now=True, route_reason=note or "")
    except restock_service.RestockError as exc:
        raise FulfillmentError(str(exc)) from exc
    pr = res.get("requisition") or res.get("pr") or res
    nomor = pr.get("number") or pr.get("pr_number") or ""
    return {"ref_type": "purchase_requisition", "ref_id": pr.get("id", ""),
            "ref_number": nomor, "requisition": pr,
            "added": {b["product_id"]: b["backorder_qty"] for b in baru}, "existing_pr_qty": existing,
            "summary": (f"Reorder lewat produksi makloon {nomor}"
                        if any(i.get("fulfillment_mode") == "makloon" for i in pr.get("items") or [])
                        else f"Reorder ke supplier lewat {nomor or 'permintaan pembelian'}")}


async def _wait_incoming(order, kurang, actor, note):
    """Tahan untuk barang masuk: tegaskan janji tanggal dari PO yang sudah di jalan."""
    incoming = round(sum(float(b.get("incoming_total") or 0) for b in kurang), 4)
    promise = next((b.get("promise_date") for b in kurang if b.get("promise_date")), "")
    if incoming <= 0:
        raise FulfillmentError(
            "Tidak ada barang masuk terjadwal untuk baris ini — menahan berarti pesanan "
            "menggantung. Pilih ambil dari PT lain atau reorder ke supplier.")
    return {"ref_type": "incoming_supply", "ref_id": "", "ref_number": "",
            "incoming_total": incoming, "promise_date": promise,
            "summary": (f"Ditahan menunggu barang masuk {incoming:g} "
                        + (f"· janji {str(promise)[:10]}" if promise else "")).strip()}
