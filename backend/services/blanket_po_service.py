"""Blanket / Contract PO service (P2 — call-off).

Aturan owner:
  1.c komitmen = kuantitas per item + plafon nilai (GROSS Rp).
  2.a tiap call-off = PO anak (approval + receiving normal) — dibuat oleh router via _create_po_core.
  3.b harga call-off boleh override (alasan WAJIB + audit).
  4.b call-off melebihi sisa → DIIZINKAN tapi WAJIB approval (force_approval).
  5.a kontrak kadaluarsa / kuantitas / nilai habis → 'closed/expired/exhausted' → call-off DITOLAK.

Drawdown dihitung LIVE dari PO anak (po_type='call_off', parent_po_id, status ∉ {cancelled,rejected}) DAN dari baris PO pintu lain yang
memakai harga kontrak ini (`items.blanket_id`, PP-07), basis GROSS (Σ qty×price) konsisten dgn invarian total_amount. Cache untuk display.
PP-07 — sisa dibaca dan PO-nya ditulis di bawah satu kunci kontrak (`terkunci`): dua tarikan bersamaan tidak sama-sama lolos sisa.
Service ini TIDAK membuat PO anak (hindari import siklik); router meng-orkestrasi pembuatan.
"""
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException

from db import db
from services import atomic_claim, pintu_status
from services import pr_sourcing_service as _pr_sourcing  # P-0 — asal dokumen PO
from services import po_board_service as _po_board       # FASE P — papan PO per lini
from core_utils import new_id, now_iso, safe_doc, DEFAULT_ENTITY_ID, timeline_entry, next_doc_number, rupiah
from request_context import active_entity_or
from services.book_date import tanggal_buku

EPS = 1e-6
CALLOFF_EXCLUDE_STATUSES = {"cancelled", "rejected"}


def _today_iso() -> str:
    return tanggal_buku()   # hari ini WIB (dulu `date.today()` = zona mesin)


async def create_blanket(payload, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Buat kontrak Blanket PO (po_type='blanket', status 'active'). Tanpa inbound task."""
    if not payload.items:
        raise HTTPException(status_code=400, detail="Kontrak harus punya minimal 1 item")
    # FASE E-1 (E1.10) — kontrak blanket milik badan usaha konteks bila tak disebut.
    entity_id = payload.entity_id or active_entity_or(DEFAULT_ENTITY_ID)
    from services import harga_beli, po_susun, site_receiving_service as srs
    # PP-07 — gudang & pemasok diperiksa seperti PO biasa, atas nama PT pemilik kontraknya (dulu gudang PT lain lolos di sini, lalu
    # tarikannya ditolak).
    tujuan = await srs.resolve_destination(entity_id, "", payload.warehouse_id)
    wh = tujuan["warehouse"]
    pemasok = await po_susun.pemasok_sah(payload.supplier_id, payload.supplier_name, payload.supplier_contact, entity_id=entity_id,
                                         sebutan="Kontrak Blanket PO")
    sid, sname, scontact, snpwp = pemasok["id"], pemasok["name"], pemasok["contact"], pemasok["npwp"]

    products = {p["id"]: p for p in await db.products.find(
        {"id": {"$in": [it.product_id for it in payload.items]}}, {"_id": 0}).to_list(len(payload.items))}
    # R-7 (FASE F / PS-12) — gerbang produk sah SAMA dengan PO standar: SKU R&D yang belum
    # dirilis tidak boleh diikat kontrak blanket.
    from services import rnd_gate
    await rnd_gate.assert_orderable(
        [products[it.product_id] for it in payload.items if it.product_id in products],
        entity_id=entity_id, where="Blanket PO")
    # Satuan kontrak WAJIB dari master (sama seperti PO standar): tanpa ini drawdown
    # called/remaining membandingkan qty beda satuan tanpa konversi.
    from services import uom_rules_service as uomr
    _uom_engine = await uomr.load_engine(entity_id)   # KF-T3 — PT kontrak
    items: List[Dict[str, Any]] = []
    seen, dicari = set(), {}
    for it in payload.items:
        p = products.get(it.product_id)
        if not p:
            raise HTTPException(status_code=404, detail=f"Produk {it.product_id} tidak ditemukan")
        if it.product_id in seen:
            raise HTTPException(status_code=400, detail=f"Produk {p.get('sku')} duplikat dalam kontrak")
        seen.add(it.product_id)
        if float(it.contract_qty or 0) <= 0:
            raise HTTPException(status_code=400, detail=f"Qty kontrak {p.get('sku')} harus > 0")
        base_unit = p.get("base_unit", "meter")
        unit = (it.unit or base_unit).strip()
        if unit.lower() != (base_unit or "meter").strip().lower():
            try:
                await uomr.convert_with_trail(p, float(it.contract_qty), unit, base_unit,
                                              engine=_uom_engine, context="blanket_po", line=it)
            except uomr.UomRuleError as exc:
                raise HTTPException(
                    status_code=400,
                    detail=f"Item {p.get('sku')}: satuan '{unit}' tidak sah — {exc}") from exc
        harga = round(float(it.contract_price or 0), 2)
        if harga <= 0:   # PP-07 — kosong dicari dari kontrak harga, harga terakhir, atau daftar harga; tidak pernah harga jual
            src = await harga_beli.cari(supplier_id=sid, product_id=p["id"], qty=float(it.contract_qty), unit=unit, entity_id=entity_id, prod=p, engine=_uom_engine,
                                        termasuk_ppn=payload.price_includes_ppn)
            if src["price"] <= 0:
                raise HTTPException(status_code=400, detail=harga_beli.pesan_belum_ada(src, p, sname))
            dicari[p["id"]], harga = src, 0.0   # ditetapkan di bawah, sesudah dasar PPN kontraknya pasti
        items.append({
            "product_id": p["id"], "sku": p.get("sku", ""), "product_name": p.get("name", ""),
            "unit": unit, "base_unit": base_unit,
            "contract_qty": round(float(it.contract_qty), 2),
            "contract_price": harga, "harga_asal": dicari[p["id"]]["source"] if p["id"] in dicari else "manual",
            "called_qty": 0.0, "remaining_qty": round(float(it.contract_qty), 2),
        })

    # Satu dasar PPN untuk satu kontrak; kontrak tidak punya kolom diskon, jadi harganya ditulis sesudah diskon.
    tax_mode = (payload.tax_mode or "").strip().lower()
    if tax_mode not in ("", "ppn", "non_ppn"):
        raise HTTPException(status_code=400, detail="tax_mode harus '', 'ppn', atau 'non_ppn'.")
    from services.supplier_service import pajak_pemasok
    tax_mode = tax_mode or (await pajak_pemasok(sid, entity_id))["tax_mode"]
    aturan = await harga_beli.aturan(entity_id)
    ketik = [i for i in items if i["product_id"] not in dicari]
    ppn = False if harga_beli.tanpa_ppn(tax_mode) else payload.price_includes_ppn if payload.price_includes_ppn is not None else \
        harga_beli.pilih_dasar([*(s["price_includes_ppn"] for s in dicari.values()), *([aturan["termasuk_ppn"]] if ketik else [])], aturan["termasuk_ppn"])
    for i in items:
        if i["product_id"] in dicari:
            src = dicari[i["product_id"]]
            i["contract_price"] = harga_beli.ubah_ppn(harga_beli.bersih(src), src["price_includes_ppn"], ppn, aturan["faktor"])

    valid_from = (payload.valid_from or "").strip()
    valid_until = (payload.valid_until or "").strip()
    if valid_until and valid_from and valid_until < valid_from:
        raise HTTPException(status_code=400, detail="valid_until tidak boleh sebelum valid_from")
    cap = round(float(payload.contract_value_cap or 0), 2)
    if cap <= 0:
        cap = round(sum(i["contract_qty"] * i["contract_price"] for i in items), 2)

    # PB-01 — syarat komersial kontrak: termin (kode payload → supplier), PPN, harga incl/excl.
    from services.supplier_service import resolve_payment_term, tolak_termin_nonaktif
    term_code = (payload.payment_term_code or "").strip().upper()
    await tolak_termin_nonaktif(term_code, entity_id)
    if not term_code and sid:
        sup = await db.suppliers.find_one({"id": sid}, {"_id": 0, "payment_term_code": 1})
        term_code = str((sup or {}).get("payment_term_code") or "").upper()
    term = await resolve_payment_term(term_code, entity_id)
    if term_code and not term:
        raise HTTPException(status_code=400, detail=f"Termin pembayaran '{term_code}' tidak ada di master.")
    po_number = await next_doc_number("purchase_orders", "po_number", "PO-", entity_id=entity_id)
    actor_name = payload.created_by or actor.get("name", "Admin")
    doc = {
        "id": new_id("po"), "po_number": po_number, "po_type": "blanket",
        # P-0 — kontrak payung (blanket PO) juga dokumen `purchase_orders`, jadi
        # field asal-dokumen wajib ADA & kosong. Kontrak payung memang tidak lahir
        # dari PR/SO: ia perjanjian harga, bukan pesanan atas permintaan.
        **_pr_sourcing.PO_ORIGIN_EMPTY,
        # FASE P — kontrak payung TIDAK muncul di papan per lini (ia perjanjian harga,
        # bukan pesanan yang menempuh tahap), tetapi field-nya tetap ADA & kosong
        # supaya tidak ada dokumen `purchase_orders` yang bentuknya berbeda.
        **_po_board.PO_BOARD_EMPTY,
        "source": "blanket",
        "supplier_id": sid, "supplier_name": sname, "supplier_contact": scontact, "supplier_npwp": snpwp,
        "warehouse_id": wh["id"], "warehouse_name": wh.get("name", ""), "warehouse_city": wh.get("city", ""),
        "ship_to_site_id": tujuan["site_id"], "ship_to_site_name": tujuan["site_name"],
        "contract_items": items, "contract_value_cap": cap, "value_called": 0.0,
        "valid_from": valid_from, "valid_until": valid_until,
        "status": "active", "contract_status": "active",
        "notes": payload.notes or "", "entity_id": entity_id,
        # PB-01 — turun otomatis ke tiap call-off.
        "payment_term_code": term.get("code", ""), "payment_term": term,
        "tax_mode": tax_mode, "price_includes_ppn": ppn,
        # display helpers (bukan AP — status 'active' di luar AP_LIABILITY_STATUSES)
        "total_amount": cap, "grand_total": cap,
        "timeline": [timeline_entry("created", "Kontrak Blanket PO dibuat", actor_name,
                                    f"{len(items)} item · plafon {rupiah(cap)}")],
        "version": 1, "amendments": [],
        "created_by": actor_name, "created_by_id": actor.get("id", ""),
        "created_at": now_iso(), "updated_at": now_iso(),
    }
    # Fase A · PS-09/D-19 — Blanket/kontrak: grade diturunkan dari master produk.
    from services import grade_service
    await grade_service.stamp_expected_grade(doc.get("items", []), allow_derive=True,
                                             context="Blanket PO")
    from services import line_scope as _lines            # FASE L
    await _lines.stamp_doc(db, doc)
    await db.purchase_orders.insert_one(doc)
    return safe_doc(await db.purchase_orders.find_one({"id": doc["id"]}, {"_id": 0}))


async def _aggregate_calloffs(blanket_id: str, *, kecuali: str = ""):
    """Σ jumlah per produk (satuan kontrak) + Σ nilai GROSS dari tarikan aktif (non batal/tolak), selain `kecuali`. Tarikan = PO call-off,
    ditambah baris PO dari pintu lain yang memakai harga kontrak ini (PP-07)."""
    pakai = await db.purchase_orders.find(
        {"$or": [{"parent_po_id": blanket_id, "po_type": "call_off"}, {"items.blanket_id": blanket_id}], "id": {"$ne": kecuali},
         "status": {"$nin": list(CALLOFF_EXCLUDE_STATUSES)}},
        {"_id": 0, "items": 1, "total_amount": 1, "id": 1, "po_number": 1, "po_type": 1,
         "status": 1, "created_at": 1, "approval_required": 1, "approval_reason": 1}).to_list(None)
    qty_by_prod: Dict[str, float] = {}
    value_called = 0.0
    for po in pakai:
        anak = po.get("po_type") == "call_off"
        baris = po.get("items", []) if anak else [i for i in po.get("items", []) if i.get("blanket_id") == blanket_id]
        for it in baris:
            qty_by_prod[it["product_id"]] = qty_by_prod.get(it["product_id"], 0.0) + jumlah_kontrak(it)
        value_called += float(po.get("total_amount", 0) or 0) if anak and not any(i.get("blanket_value") is not None for i in baris) else sum(nilai_baris(i) for i in baris)
    return qty_by_prod, round(value_called, 2), pakai


def jumlah_kontrak(it: Dict[str, Any]) -> float:
    """Jumlah baris PO dalam satuan kontraknya."""
    return float(it.get("blanket_qty") if it.get("blanket_qty") is not None else it.get("quantity") or 0)


def nilai_baris(it: Dict[str, Any]) -> float:
    """Nilai baris PO menurut kontraknya: di dasar PPN kontrak, walau PO-nya memakai dasar lain."""
    if it.get("blanket_value") is not None:
        return float(it["blanket_value"])
    return float(it.get("quantity") or 0) * float(it.get("price") or 0)


async def berjalan(supplier_id: str, product_id: str, entity_id: str) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """PP-07 — (kontrak berjumlah, barisnya) milik pemasok ini yang masih berlaku dan masih bersisa untuk barang itu; yang paling dulu
    berakhir lebih dulu dihabiskan. None = tidak ada."""
    if not (supplier_id and product_id):
        return None
    hari = _today_iso()
    saring: Dict[str, Any] = {"po_type": "blanket", "status": "active", "supplier_id": supplier_id, "contract_items.product_id": product_id}
    if entity_id:
        saring["entity_id"] = entity_id
    rows = [b async for b in db.purchase_orders.find(saring, {"_id": 0})
            if not (b.get("valid_from") and b["valid_from"] > hari) and not (b.get("valid_until") and b["valid_until"] < hari)]
    for b in sorted(rows, key=lambda r: (r.get("valid_until") or "9999", r.get("created_at") or "")):
        draw = await recompute_blanket_drawdown(b, persist=False)
        ci = next((i for i in draw["contract_items"] if i["product_id"] == product_id and i["remaining_qty"] > EPS), None)
        if draw["contract_status"] == "active" and ci:
            return b, ci
    return None


@asynccontextmanager
async def terkunci(blanket_ids: Iterable[str], pelaku: str) -> AsyncIterator[None]:
    """PP-07 — selama PO-nya ditulis, sisa kontrak-kontrak ini tidak dipakai orang lain. Yang kedua menunggu sebentar lalu membaca sisa
    yang baru. Prosesnya mati = kuncinya dilepas penyapu (`niat.LEPAS_OTOMATIS`)."""
    dipegang: List[Tuple[str, str]] = []
    try:
        for bid in sorted({b for b in blanket_ids if b}):
            doc = await atomic_claim.claim_tunggu("purchase_orders", bid, "kontrak_tarik", precondition={"po_type": "blanket"}, actor=pelaku)
            dipegang.append((bid, doc[atomic_claim.LOCK]["token"]))
        yield
    finally:
        for bid, token in dipegang:
            await atomic_claim.release("purchase_orders", bid, token)


def _derive_status(blanket: Dict[str, Any], items_enriched: List[Dict[str, Any]], value_called: float) -> str:
    if blanket.get("status") == "closed":
        return "closed"
    vu = (blanket.get("valid_until") or "").strip()
    if vu and vu < _today_iso():
        return "expired"
    cap = float(blanket.get("contract_value_cap", 0) or 0)
    qty_exhausted = bool(items_enriched) and all(i["remaining_qty"] <= EPS for i in items_enriched)
    value_exhausted = cap > 0 and value_called >= cap - EPS
    if qty_exhausted or value_exhausted:
        return "exhausted"
    return "active"


async def recompute_blanket_drawdown(blanket: Dict[str, Any], persist: bool = True) -> Dict[str, Any]:
    """Hitung called/remaining per item + nilai terpakai/sisa + status turunan (5.a)."""
    qty_by_prod, value_called, calloffs = await _aggregate_calloffs(blanket["id"])
    enriched: List[Dict[str, Any]] = []
    for it in blanket.get("contract_items", []):
        called = round(qty_by_prod.get(it["product_id"], 0.0), 2)
        remaining = round(max(float(it.get("contract_qty", 0) or 0) - called, 0.0), 2)
        enriched.append({
            **it, "product_id": it["product_id"], "sku": it.get("sku", ""), "product_name": it.get("product_name", ""),
            "unit": it.get("unit", "meter"), "base_unit": it.get("base_unit", "meter"),
            "contract_qty": round(float(it.get("contract_qty", 0) or 0), 2),
            "contract_price": round(float(it.get("contract_price", 0) or 0), 2),
            "called_qty": called, "remaining_qty": remaining,
        })
    cap = float(blanket.get("contract_value_cap", 0) or 0)
    value_remaining = round(max(cap - value_called, 0.0), 2)
    derived = _derive_status(blanket, enriched, value_called)
    result = {
        "contract_items": enriched, "value_called": value_called, "value_remaining": value_remaining,
        "contract_value_cap": round(cap, 2), "contract_status": derived,
        "call_off_count": len(calloffs),
        "call_offs": sorted(calloffs, key=lambda c: c.get("created_at", ""), reverse=True),
    }
    if persist:
        await db.purchase_orders.update_one({"id": blanket["id"]}, {"$set": {
            "contract_items": enriched, "value_called": value_called,
            "contract_status": derived, "updated_at": now_iso()}})
    return result


async def harga_ragu(ci: Dict[str, Any], prod: Dict[str, Any]) -> bool:
    """PP-07 — kontrak lama terisi harga jual sendiri. Yang tidak mencatat asal harganya dan persis sama dengan harga jual barangnya tidak
    dipakai sampai orangnya memastikan (`pastikan_harga`)."""
    from services.harga_beli import sama_harga_jual
    return not (ci.get("harga_asal") or ci.get("harga_dipastikan")) and await sama_harga_jual(prod, float(ci.get("contract_price") or 0), ci.get("unit") or "")


async def tandai_ragu(blankets: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """`contract_items[].harga_ragu` dan `harga_ragu` (berapa barang) di tiap kontrak, untuk daftar yang perlu dibereskan. Tidak disimpan."""
    lama = {i["product_id"] for b in blankets for i in b.get("contract_items") or [] if not (i.get("harga_asal") or i.get("harga_dipastikan"))}
    prods = {p["id"]: p async for p in db.products.find({"id": {"$in": sorted(lama)}}, {"_id": 0})} if lama else {}
    for b in blankets:
        for i in b.get("contract_items") or []:
            i["harga_ragu"] = i["product_id"] in prods and await harga_ragu(i, prods[i["product_id"]])
        b["harga_ragu"] = sum(bool(i["harga_ragu"]) for i in b.get("contract_items") or [])
    return blankets


async def pastikan_harga(blanket_id: str, isian: Dict[str, float], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Orangnya memastikan harga kontrak yang meragukan, atau membetulkannya. {id barang: harga}. PO yang sudah ditarik tidak berubah."""
    async with terkunci([blanket_id], actor.get("name", "")):
        b = await db.purchase_orders.find_one({"id": blanket_id, "po_type": "blanket"}, {"_id": 0})
        if not b:
            raise HTTPException(status_code=404, detail="Kontrak Pembelian tidak ditemukan.")
        if b.get("status") == "closed":
            raise HTTPException(status_code=400, detail=f"Kontrak {b.get('po_number')} sudah ditutup, jadi harganya tidak bisa diubah.")
        baris, catatan = [dict(i) for i in b.get("contract_items") or []], []
        if asing := set(isian) - {i["product_id"] for i in baris}:
            raise HTTPException(status_code=400, detail=f"{len(asing)} barang tidak ada di kontrak ini. Muat ulang halamannya.")
        if any(not float(h or 0) > 0 for h in isian.values()):
            raise HTTPException(status_code=400, detail="Isi harga setiap barangnya, lebih dari 0.")
        dulu = sum(float(i.get("contract_qty") or 0) * float(i.get("contract_price") or 0) for i in baris)
        if all((i.get("harga_dipastikan") or i.get("harga_asal")) and abs(float(i.get("contract_price") or 0) - round(float(isian[i["product_id"]]), 2)) <= 0.005
               for i in baris if i["product_id"] in isian):   # ditekan lagi: sudah dipastikan dengan harga itu, tidak ada yang ditulis
            return {**safe_doc(b), **await recompute_blanket_drawdown(b, persist=False)}
        for i in [x for x in baris if x["product_id"] in isian]:
            lama, i["contract_price"] = float(i.get("contract_price") or 0), round(float(isian[i["product_id"]]), 2)
            i["harga_dipastikan"] = {"by": actor.get("name", ""), "at": now_iso(), "harga_lama": lama}
            catatan.append(f"{i.get('sku')} {rupiah(lama)} → {rupiah(i['contract_price'])}" if abs(lama - i["contract_price"]) > 0.005 else f"{i.get('sku')} tetap {rupiah(lama)}")
        kini, plafon = sum(float(i["contract_qty"]) * float(i["contract_price"]) for i in baris), float(b.get("contract_value_cap") or 0)
        if abs(plafon - dulu) <= 1:   # nilai kontraknya dulu dihitung dari harga itu
            plafon = round(kini, 2)
        await db.purchase_orders.update_one({"id": blanket_id}, {
            "$set": {"contract_items": baris, "contract_value_cap": plafon, "total_amount": plafon, "grand_total": plafon, "updated_at": now_iso()},
            "$push": {"timeline": timeline_entry("price_confirmed", "Harga kontrak dipastikan", actor.get("name", "Admin"), "; ".join(catatan))}})
    baru = await db.purchase_orders.find_one({"id": blanket_id}, {"_id": 0})
    return {**safe_doc(baru), **await recompute_blanket_drawdown(baru, persist=True)}


async def prepare_call_off(blanket_id: str, payload, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Validasi call-off & susun payload PO anak. Mengembalikan flag force_approval (4.b)."""
    blanket = await db.purchase_orders.find_one({"id": blanket_id}, {"_id": 0})
    if not blanket:
        raise HTTPException(status_code=404, detail="Blanket PO tidak ditemukan")
    if blanket.get("po_type") != "blanket":
        raise HTTPException(status_code=400, detail="PO ini bukan kontrak Blanket PO")

    draw = await recompute_blanket_drawdown(blanket, persist=True)
    cstatus = draw["contract_status"]
    if cstatus != "active":  # 5.a
        msg = {"expired": "Kontrak sudah kadaluarsa", "exhausted": "Kuantitas/nilai kontrak sudah habis",
               "closed": "Kontrak sudah ditutup"}.get(cstatus, "Kontrak tidak aktif")
        raise HTTPException(status_code=400, detail=f"{msg} — call-off baru ditolak (aturan 5.a).")
    if not payload.items:
        raise HTTPException(status_code=400, detail="Call-off harus punya minimal 1 item")

    cmap = {i["product_id"]: i for i in draw["contract_items"]}
    over_call, over_items, has_override = False, [], False
    new_gross, out_items, seen = 0.0, [], set()
    # G2-D — yang tidak melihat harga kontrak menarik dengan harga kontraknya; harga atau diskon ketikannya ditolak.
    from services.isian_tersembunyi import mata, tertutup
    pembaca = await mata(f"/api/purchase-orders/{blanket_id}")
    tampil = await pembaca.tampak(blanket)
    if any("contract_price" in tertutup(a, b) for a, b in zip(blanket.get("contract_items") or [], tampil.get("contract_items") or [])) and (
            float(payload.order_discount_percent or 0) or any(float(it.price or 0) or float(it.discount_percent or 0) for it in payload.items)):
        pembaca.tolak("price")
    for it in payload.items:
        ci = cmap.get(it.product_id)
        if not ci:
            raise HTTPException(status_code=400,
                                detail=f"Produk {it.product_id} tidak ada dalam kontrak — gunakan PO standar.")
        if it.product_id in seen:
            raise HTTPException(status_code=400, detail=f"Produk {ci['sku']} duplikat dalam call-off")
        seen.add(it.product_id)
        qty = float(it.quantity or 0)
        if qty <= 0:
            raise HTTPException(status_code=400, detail=f"Qty {ci['sku']} harus > 0")
        # Satuan call-off HARUS sama dengan satuan kontrak: drawdown (sisa qty) dan
        # harga sepakat dihitung per satuan kontrak — beda satuan = salah hitung diam-diam.
        co_unit = (it.unit or "").strip()
        if co_unit and co_unit.lower() != str(ci["unit"]).strip().lower():
            raise HTTPException(
                status_code=400,
                detail=f"Item {ci['sku']}: satuan call-off '{co_unit}' harus sama dengan "
                       f"satuan kontrak '{ci['unit']}'.")
        price = float(it.price or 0)
        if (price <= 0 or abs(price - float(ci["contract_price"])) <= 0.01) and await harga_ragu(ci, await db.products.find_one({"id": it.product_id}, {"_id": 0}) or {}):
            raise HTTPException(status_code=409, detail={"code": "HARGA_KONTRAK_RAGU", "product_id": it.product_id, "message": (
                f"Harga {ci['sku']} di kontrak {blanket.get('po_number')} sama persis dengan harga jualnya. Pastikan dulu harga belinya di layar Kontrak Pembelian, "
                "lalu tarik lagi.")})
        if price <= 0:
            price = float(ci["contract_price"])
        elif abs(price - float(ci["contract_price"])) > 0.01:  # 3.b override
            has_override = True
        new_gross += qty * price
        if qty > ci["remaining_qty"] + EPS:  # 4.b over-call (qty)
            over_call = True
            over_items.append(f"{ci['sku']} (minta {qty:g}, sisa {ci['remaining_qty']:g})")
        out_items.append({"product_id": it.product_id, "quantity": qty,
                          "unit": it.unit or ci["unit"], "price": round(price, 2),
                          "discount_percent": float(it.discount_percent or 0)})

    if has_override and not (payload.price_override_reason or "").strip():
        raise HTTPException(status_code=400, detail="Override harga call-off wajib menyertakan alasan (aturan 3.b).")
    if draw["contract_value_cap"] > 0 and new_gross > draw["value_remaining"] + EPS:  # 4.b over-call (nilai)
        over_call = True
        over_items.append(f"nilai (minta {rupiah(new_gross)}, sisa {rupiah(draw['value_remaining'])})")

    from schemas import PurchaseOrderCreate
    from services import harga_beli
    po_payload = PurchaseOrderCreate(
        supplier_id=blanket.get("supplier_id", ""),
        supplier_name=blanket.get("supplier_name", ""),
        supplier_contact=blanket.get("supplier_contact", ""),
        warehouse_id=payload.warehouse_id or blanket["warehouse_id"],
        items=out_items,
        expected_delivery_date=payload.expected_delivery_date or "",
        notes=payload.notes or "", route_reason=(getattr(payload, "route_reason", "") or "").strip(),
        over_reason=payload.over_reason, supplier_reason=payload.supplier_reason,
        created_by=payload.created_by or actor.get("name", "Admin"),
        entity_id=blanket.get("entity_id", ""),
        order_discount_percent=float(payload.order_discount_percent or 0),
        # PB-01 — termin/PPN/harga incl-excl TURUN dari kontrak (call-off boleh override tax_mode).
        tax_mode=payload.tax_mode or blanket.get("tax_mode", "") or "",
        payment_term_code=blanket.get("payment_term_code", "") or "",
        price_includes_ppn=harga_beli.dasar_ppn(blanket),
    )
    return {
        "blanket": blanket, "po_payload": po_payload,
        "force_approval": over_call, "force_reason": "blanket_overcall",
        "over_items": over_items, "has_override": has_override,
        "price_override_reason": (payload.price_override_reason or "").strip(),
    }


def _satuan(baris: Dict[str, Any]) -> str:
    return str(baris.get("unit") or "").strip().lower()


async def lebih_dari_kontrak(po: Dict[str, Any], baru: Dict[str, Any], jumlah_lama: Dict[str, float], nilai_lama: float) -> List[str]:
    """G1-H — call-off yang diubah mengikuti aturan call-off baru: barang dan satuannya harus ada di kontrak, kontrak yang sudah
    tidak berlaku tidak bisa ditambah, dan kenaikan yang melewati sisa kontrak (tanpa menghitung call-off ini sendiri) wajib
    disetujui. → uraian yang melewati sisa; [] = masih dalam kontrak. PP-07 — PO pintu lain dinilai untuk baris yang memakai kontrak."""
    if po.get("po_type") != "call_off":
        naik = {i["blanket_id"] for i in baru.get("items") or [] if i.get("blanket_id") and float(i.get("quantity") or 0) > float(jumlah_lama.get(i.get("sku")) or 0) + EPS}
        return [x for bid in sorted(naik) for x in await lebih_baris(bid, baru["items"], kecuali=po["id"])]
    induk = await db.purchase_orders.find_one({"id": po.get("parent_po_id") or "", "po_type": "blanket"}, {"_id": 0})
    if not induk:
        return []
    terpakai, nilai_terpakai, _ = await _aggregate_calloffs(induk["id"], kecuali=po["id"])
    kontrak = {i["product_id"]: i for i in induk.get("contract_items") or []}
    lama = {i.get("product_id"): _satuan(i) for i in po.get("items") or []}
    lebih, naik = [], False
    for it in baru["items"]:
        ci, sku, qty = kontrak.get(it.get("product_id")), it.get("sku") or "", float(it.get("quantity") or 0)
        if not ci:
            if it.get("product_id") in lama:
                continue
            raise HTTPException(status_code=400, detail=f"{sku} tidak ada dalam kontrak {induk.get('po_number')}. Buat PO biasa untuk barang ini.")
        if _satuan(it) not in (_satuan(ci), lama.get(it["product_id"])):
            raise HTTPException(status_code=400, detail=f"{sku}: satuannya harus sama dengan satuan kontrak, yaitu {ci.get('unit')}.")
        if qty <= float(jumlah_lama.get(sku) or 0) + EPS:
            continue
        naik = True
        sisa = max(round(float(ci.get("contract_qty") or 0) - terpakai.get(it["product_id"], 0.0), 2), 0.0)
        if qty > sisa + EPS:
            lebih.append(f"{sku} (minta {qty:g}, sisa {sisa:g})")
    nilai_baru, plafon = float(baru.get("total_amount") or 0), float(induk.get("contract_value_cap") or 0)
    if plafon > 0 and nilai_baru > nilai_lama + 1:
        naik, sisa = True, max(round(plafon - nilai_terpakai, 2), 0.0)
        if nilai_baru > sisa + EPS:
            lebih.append(f"nilai (minta {rupiah(nilai_baru)}, sisa {rupiah(sisa)})")
    keadaan = _derive_status(induk, [], 0.0)
    if naik and keadaan in ("closed", "expired"):
        raise HTTPException(status_code=400, detail=f"Kontrak {induk.get('po_number')} sudah {'ditutup' if keadaan == 'closed' else 'kedaluwarsa'}, "
                                                    "jadi call-off ini tidak bisa ditambah. Buat PO biasa untuk tambahannya.")
    return lebih


async def lebih_baris(blanket_id: str, items: List[Dict[str, Any]], *, kecuali: str = "") -> List[str]:
    """PP-07 — baris PO biasa yang memakai harga kontrak ini dan jumlah atau nilainya melewati sisa kontraknya, dibaca saat PO itu ditulis."""
    induk = await db.purchase_orders.find_one({"id": blanket_id, "po_type": "blanket"}, {"_id": 0})
    if not induk:
        return []
    terpakai, nilai_terpakai, _ = await _aggregate_calloffs(blanket_id, kecuali=kecuali)
    kontrak = {i["product_id"]: i for i in induk.get("contract_items") or []}
    baris, lebih = [i for i in items if i.get("blanket_id") == blanket_id], []
    for it in baris:
        ci = kontrak.get(it.get("product_id")) or {}
        sisa = max(round(float(ci.get("contract_qty") or 0) - terpakai.get(it["product_id"], 0.0), 2), 0.0)
        if jumlah_kontrak(it) > sisa + 0.01:
            lebih.append(f"{it.get('sku') or ''} (minta {jumlah_kontrak(it):g} {ci.get('unit') or ''}, sisa {sisa:g} di {induk.get('po_number')})")
    plafon, nilai = float(induk.get("contract_value_cap") or 0), sum(nilai_baris(i) for i in baris)
    if plafon > 0 and nilai > max(plafon - nilai_terpakai, 0.0) + 1:
        lebih.append(f"nilai (minta {rupiah(nilai)}, sisa {rupiah(max(plafon - nilai_terpakai, 0.0))} di {induk.get('po_number')})")
    return lebih


async def list_blankets(entity_id: str = None,
                        scope: Dict[str, Any] = None) -> List[Dict[str, Any]]:
    """Daftar Blanket PO + drawdown ringkas (called/remaining/status)."""
    q: Dict[str, Any] = dict(scope or {})
    q["po_type"] = "blanket"
    if scope is None and entity_id and entity_id != "all":
        q["entity_id"] = entity_id
    blankets = await db.purchase_orders.find(q, {"_id": 0}).sort("created_at", -1).to_list(200)
    out = []
    for b in blankets:
        draw = await recompute_blanket_drawdown(b, persist=True)
        b["contract_items"] = draw["contract_items"]
        b["value_called"] = draw["value_called"]
        b["value_remaining"] = draw["value_remaining"]
        b["contract_status"] = draw["contract_status"]
        b["call_off_count"] = draw["call_off_count"]
        out.append(b)
    return await tandai_ragu(out)


async def close_blanket(blanket_id: str, reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Tutup kontrak Blanket secara manual (call-off baru ditolak)."""
    blanket = await db.purchase_orders.find_one({"id": blanket_id}, {"_id": 0})
    if not blanket:
        raise HTTPException(status_code=404, detail="Blanket PO tidak ditemukan")
    if blanket.get("po_type") != "blanket":
        raise HTTPException(status_code=400, detail="PO ini bukan kontrak Blanket PO")
    if blanket.get("status") == "closed":
        raise HTTPException(status_code=400, detail="Kontrak sudah ditutup")
    await pintu_status.tulis("purchase_orders", {"id": blanket_id}, {"$set": {
        "status": "closed", "contract_status": "closed", "close_reason": reason,
        "closed_by": actor.get("name", "Admin"), "closed_at": now_iso(), "updated_at": now_iso()},
        "$push": {"timeline": timeline_entry("closed", "Kontrak ditutup", actor.get("name", "Admin"), reason or "")}},
        hanya_dari=blanket.get("status"))
    updated = await db.purchase_orders.find_one({"id": blanket_id}, {"_id": 0})
    return await recompute_blanket_drawdown(updated, persist=True) | {"po": safe_doc(updated)}
