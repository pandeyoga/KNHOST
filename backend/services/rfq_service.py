"""RFQ / Quotation service — Fase 6.1 (P1 Sourcing).

Tender pengadaan: undang beberapa supplier → kumpulkan penawaran (quote) → banding
harga (matriks per item × supplier) → award (penuh atau per-baris) → konversi ke PO,
sekaligus upsert Supplier Price-List dari harga pemenang.

Keputusan desain owner:
  - Sumber RFQ: dari PR approved (tarik item) ATAU standalone manual.
  - Quote: purchaser input manual harga per supplier yang diundang.
  - Award: dukung FULL (1 supplier → 1 PO) dan PER-LINE (split → beberapa PO).
  - Compare: matriks item×supplier + harga terendah + total per supplier + rekomendasi.
  - Award → upsert `supplier_price_lists` dari harga pemenang (source=rfq_award).

Koleksi kanonik: `rfqs` (prefix rfq_). Status: draft → open → awarded | cancelled.
"""
import logging
from typing import Any, Dict, List, Optional
from db import db
from nominal_registry import MASK
from core_utils import now_iso, new_id, DEFAULT_ENTITY_ID, safe_doc, timeline_entry, next_doc_number, rupiah
from services import po_persetujuan
from services.config_service import compute_order_pricing
logger = logging.getLogger(__name__)


OPEN_STATUSES = {"draft", "open"}


async def next_rfq_number(entity_id: Optional[str] = None) -> str:
    """KN-A12 — sequence ATOMIK bersama (find_one_and_update $inc), bukan 'nomor tertinggi + 1'.
    KP-T5 — `entity_id` = PT dokumennya (N1): bawaan tetap deret bersama; berlaku bila grup memilih per PT."""
    from core_utils import next_doc_number
    return await next_doc_number("rfqs", "rfq_number", "RFQ-", width=5,
                                 entity_id=entity_id or None, scheme="shared", kind="rfq")


async def build_items_from_products(raw_items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Normalisasi baris item RFQ (wajib product_id katalog)."""
    from services.muat_data import produk_untuk
    products = await produk_untuk(it.get("product_id") for it in raw_items)
    items: List[Dict[str, Any]] = []
    for i, it in enumerate(raw_items):
        prod = products.get(it.get("product_id"))
        if not prod:
            raise ValueError(f"Produk {it.get('product_id')} tidak ditemukan di katalog")
        qty = float(it.get("quantity", 0) or 0)
        if qty <= 0:
            raise ValueError(f"Qty item {prod.get('sku')} harus > 0")
        items.append({
            "line_id": it.get("line_id") or f"L{i + 1}",
            "product_id": prod["id"], "sku": prod.get("sku", ""),
            "product_name": prod.get("name", ""),
            "quantity": qty,
            "unit": (it.get("unit") or prod.get("base_unit", "meter")),
            "note": it.get("note", ""),
            # FASE U — dua satuan (rencana jumlah roll saat meminta penawaran).
            "qty_rolls": (None if it.get("qty_rolls") in (None, "") else int(it["qty_rolls"])),
            **({"unit_factor": float(it["unit_factor"]),
                "unit_factor_to": it.get("unit_factor_to", "")} if it.get("unit_factor") else {}),
            **({"pr_line_no": it["pr_line_no"]} if it.get("pr_line_no") else {}),   # G6-A — baris PR yang ditenderkan
        })
    return items


async def build_suppliers(supplier_ids: List[str]) -> List[Dict[str, Any]]:
    """Bentuk daftar supplier yang diundang (quote_status=pending)."""
    out: List[Dict[str, Any]] = []
    seen = set()
    for sid in supplier_ids:
        if not sid or sid in seen:
            continue
        seen.add(sid)
        sup = await db.suppliers.find_one({"id": sid}, {"_id": 0})
        if not sup:
            raise ValueError(f"Supplier {sid} tidak ditemukan")
        # FASE E-7 (E7.2) — RFQ adalah undangan menawar ke pemasok LUAR. Badan usaha
        # grup tidak menawar: harganya diatur kontrak internal. HTTPException di sini
        # SENGAJA (bukan ValueError) supaya kalimat menuntunnya sampai ke pengguna utuh.
        from services import vendor_kind as _vk   # G4-C (VB-1) — + vendor non-produk
        await _vk.assert_pemasok_produk(sup, doc_label="Permintaan Penawaran (RFQ)")
        out.append({
            "supplier_id": sid, "supplier_name": sup.get("name", ""),
            "quote_status": "pending", "quoted_at": "", "valid_until": "",
            "lead_time_days": 0, "note": "", "lines": [], "total": 0.0,
        })
    if not out:
        raise ValueError("Minimal 1 supplier diundang")
    return out


def supplier_total(rfq: Dict[str, Any], sup: Dict[str, Any]) -> float:
    """Total penawaran supplier = Σ (harga × qty) untuk baris available yang diisi."""
    qty_by_line = {it["line_id"]: float(it["quantity"]) for it in rfq.get("items", [])}
    total = 0.0
    for ln in sup.get("lines", []):
        if ln.get("available", True) and float(ln.get("price", 0) or 0) > 0:
            total += float(ln["price"]) * qty_by_line.get(ln["line_id"], 0.0)
    return round(total, 2)


def build_compare(rfq: Dict[str, Any]) -> Dict[str, Any]:
    """Matriks perbandingan item×supplier + harga terendah/line + total + rekomendasi.

    Rekomendasi FULL = supplier dgn total terendah yang mengisi SEMUA baris (lengkap);
    bila tak ada yang lengkap → total terendah di antara yang sudah quote.
    Rekomendasi PER-LINE = supplier harga termurah per baris.
    """
    items = rfq.get("items", [])
    line_ids = [it["line_id"] for it in items]
    quoted = [s for s in rfq.get("suppliers", []) if s.get("quote_status") == "quoted"]

    # peta harga per (supplier, line)
    price_map: Dict[str, Dict[str, Optional[float]]] = {}
    for s in quoted:
        pm: Dict[str, Optional[float]] = {}
        for ln in s.get("lines", []):
            if ln.get("available", True) and float(ln.get("price", 0) or 0) > 0:
                pm[ln["line_id"]] = float(ln["price"])
        price_map[s["supplier_id"]] = pm

    lowest_per_line: Dict[str, Dict[str, Any]] = {}
    line_awards: List[Dict[str, Any]] = []
    for lid in line_ids:
        best_sid, best_price = "", None
        for s in quoted:
            p = price_map.get(s["supplier_id"], {}).get(lid)
            if p is not None and (best_price is None or p < best_price):
                best_price, best_sid = p, s["supplier_id"]
        lowest_per_line[lid] = {"supplier_id": best_sid, "price": best_price}
        if best_sid:
            line_awards.append({"line_id": lid, "supplier_id": best_sid, "price": best_price})

    totals = []
    for s in quoted:
        complete = all(price_map.get(s["supplier_id"], {}).get(lid) is not None for lid in line_ids)
        totals.append({
            "supplier_id": s["supplier_id"], "supplier_name": s["supplier_name"],
            "total": supplier_total(rfq, s), "complete": complete,
            "lead_time_days": s.get("lead_time_days", 0), "valid_until": s.get("valid_until", ""),
            "quoted_by_id": s.get("quoted_by_id", ""),
        })

    complete_totals = [t for t in totals if t["complete"]]
    pool = complete_totals or totals
    recommended_full = min(pool, key=lambda t: t["total"])["supplier_id"] if pool else ""

    return {
        "items": items, "suppliers": totals, "price_map": price_map,
        "lowest_per_line": lowest_per_line,
        "recommended_full_supplier_id": recommended_full,
        "recommended_line_awards": line_awards,
    }


async def _upsert_price_list(supplier: Dict[str, Any], item: Dict[str, Any],
                             price: float, entity_id: str, actor_name: str) -> None:
    """Upsert harga pemenang ke supplier_price_lists (tier min_qty=0, source rfq_award)."""
    if float(price or 0) <= 0:
        return
    q = {"supplier_id": supplier["supplier_id"], "product_id": item["product_id"],
         "min_qty": 0.0, "status": "active"}
    existing = await db.supplier_price_lists.find_one(q, {"_id": 0, "id": 1})
    now = now_iso()
    if existing:
        await db.supplier_price_lists.update_one(
            {"id": existing["id"]},
            {"$set": {"price": round(float(price), 2), "unit": item.get("unit", "meter"),
                      "source": "rfq_award", "updated_at": now}})
    else:
        await db.supplier_price_lists.insert_one({
            "id": new_id("spl"), "supplier_id": supplier["supplier_id"],
            "supplier_name": supplier.get("supplier_name", ""),
            "product_id": item["product_id"], "sku": item.get("sku", ""),
            "product_name": item.get("product_name", ""),
            "price": round(float(price), 2), "unit": item.get("unit", "meter"),
            "min_qty": 0.0, "lead_time_days": int(supplier.get("lead_time_days", 0) or 0),
            "valid_from": "", "valid_until": supplier.get("valid_until", "") or "",
            "currency": "IDR", "entity_id": entity_id, "notes": "Auto dari RFQ award",
            "status": "active", "source": "rfq_award",
            "created_by": actor_name, "created_at": now, "updated_at": now})


async def _create_po_from_lines(supplier_id: str, lines: List[Dict[str, Any]],
                                entity_id: str, warehouse: Dict[str, Any], actor: Dict[str, Any],
                                rfq: Dict[str, Any], po_id: str = "", lebih: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Buat 1 PO dari baris award (mirror PR→PO: pricing P0-1, approval, inbound tasks). G7-T3 — `po_id` ditetapkan sebelum PO
    pertama lahir: penetapan pemenang yang diteruskan memakai PO yang sudah ada."""
    if lahir := po_id and await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}):
        return await _sesudah_po_lahir(lahir, rfq)
    supplier = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0})
    if not supplier:
        raise ValueError(f"Supplier {supplier_id} tidak ditemukan")
    # KN-E48 — satu produk hanya boleh satu baris PO (sama dengan jalur buat PO / PR→PO / amandemen).
    from services.po_line_guard import duplicate_line_message
    _dup = duplicate_line_message([ln["product_id"] for ln in lines])
    if _dup:
        raise ValueError(_dup)
    # R-7 (FASE F / PS-12) — PO hasil award RFQ tunduk gerbang produk sah yang sama dengan PO standar.
    from services import rnd_gate
    _prods = await db.products.find({"id": {"$in": [ln["product_id"] for ln in lines]}}, {"_id": 0}).to_list(len(lines))
    from services import special_order_beli as _odb
    _bebas = await _odb.bebas_rilis(_prods)   # G1-H — SKU pesanan khusus yang jalurnya diputus beli (sama dengan PR)
    await rnd_gate.assert_orderable([p for p in _prods if p["id"] not in _bebas], entity_id=entity_id or "", where="PO dari RFQ")

    raw_items = [{
        "product_id": ln["product_id"], "sku": ln["sku"], "product_name": ln["product_name"],
        "quantity": float(ln["quantity"]), "unit": ln.get("unit", "meter"),
        "price": float(ln["price"]), "discount_percent": 0, "received_qty": 0.0,
    } for ln in lines]

    pricing = await compute_order_pricing(raw_items, entity_id, 0.0, cfg_section="purchasing")
    total_amount = pricing["total_amount"]
    grand_total = pricing["grand_total"]

    appr = await po_persetujuan.nilai(entity_id, total_amount, supplier_id, pricing["items"], periksa_harga=False)
    sup_contact = " | ".join([x for x in [supplier.get("pic_name", ""), supplier.get("phone", "")] if x])
    now = now_iso()
    # P-0 — asal dokumen & Nama Sales lewat SATU definisi bersama. RFQ yang lahir dari
    # PR membawa `pr_id`; PR itu yang menyimpan jejak SO asal (`source="so_repeat"`).
    from services.pr_sourcing_service import po_origin_from_pr
    from services import po_board_service as _board      # FASE P — papan PO per lini
    from services import special_order_fulfillment as _ful
    _pr_doc = (await db.purchase_requisitions.find_one({"id": rfq["pr_id"]}, {"_id": 0})
               if rfq.get("pr_id") else None)
    _origin = await po_origin_from_pr(_pr_doc, source="pr")
    if not _pr_doc:
        _origin["source"] = "rfq"
    po = {
        "id": po_id or new_id("po"), "po_number": await next_doc_number("purchase_orders", "po_number", "PO-", entity_id=entity_id),
        "supplier_id": supplier_id, "supplier_name": supplier.get("name", ""),
        "supplier_contact": sup_contact, "supplier_npwp": supplier.get("npwp", ""),
        "warehouse_id": warehouse["id"], "warehouse_name": warehouse.get("name", ""),
        "warehouse_city": warehouse.get("city", ""),
        "items": pricing["items"], "total_amount": total_amount, "entity_id": entity_id,
        "items_discount_total": pricing["items_discount_total"],
        "order_discount_percent": pricing["order_discount_percent"],
        "order_discount_amount": pricing["order_discount_amount"],
        "discount_total": pricing["discount_total"], "net_subtotal": pricing["net_subtotal"],
        "dpp": pricing["dpp"], "ppn_rate": pricing["ppn_rate"], "ppn_mode": pricing["ppn_mode"],
        "is_pkp": pricing["is_pkp"], "ppn_amount": pricing["ppn_amount"],
        "tax_snapshot": pricing["tax_snapshot"],   # TX-T1 (D3) — aturan pajak saat PO dibuat
        "grand_total": grand_total, "tax_mode": "",
        "expected_delivery_date": rfq.get("needed_by_date", ""),
        "notes": f"Dari {rfq['rfq_number']}",
        **po_persetujuan.kolom(appr, total_amount),
        "amount_paid": 0.0, "returned_amount": 0.0, "outstanding": round(grand_total, 2),
        "payment_status": "unpaid", "payments": [],
        "source_rfq_id": rfq["id"], "source_rfq_number": rfq["rfq_number"],
        "source_pr_id": rfq.get("pr_id", ""), "source_pr_number": rfq.get("pr_number", ""),
        # P-0 (prasyarat FASE P) — asal dokumen & Nama Sales lewat SATU definisi
        # bersama. PO hasil award RFQ boleh lahir dari PR (RFQ dibuat dari PR) atau
        # berdiri sendiri; kalau dari PR, rantai SO-nya ikut terbawa sehingga papan PO
        # bisa menyebut sales-nya tanpa mengetik.
        **_origin,
        **await _ful.tautan_po_dari_pr([_pr_doc] if _pr_doc else []),   # G6-A — PR pesanan khusus yang ditenderkan
        # FASE P — papan PO per lini: progres tahap ADA sejak PO lahir (kosong).
        **_board.PO_BOARD_EMPTY,
        "timeline": [timeline_entry("created", f"PO dibuat dari {rfq['rfq_number']}",
                                    actor.get("name", "Admin"), f"{len(raw_items)} item · {rupiah(total_amount)}")],
        "created_by": actor.get("name", "Admin"), "created_by_id": actor.get("id", ""),
        "created_at": now, "updated_at": now,
    }
    # Fase A · PS-09/D-19 — PO hasil award RFQ: grade diturunkan dari master produk.
    from services import grade_service
    await grade_service.stamp_expected_grade(po["items"], allow_derive=True, context="PO dari RFQ")
    from services import line_scope as _lines            # FASE L
    await _lines.stamp_doc(db, po)
    if lebih:
        po["over_need"] = lebih
    await db.purchase_orders.insert_one(dict(po))
    return await _sesudah_po_lahir(po, rfq)


async def _sesudah_po_lahir(po: Dict[str, Any], rfq: Dict[str, Any]) -> Dict[str, Any]:
    """Langkah sesudah PO tersimpan; semuanya aman diulang."""
    from routers.purchase_orders import _create_inbound_tasks_for_po
    # P-0 / FASE G-4 — rantai dokumen disambung DUA ARAH. Sebelum ini jalur award RFQ
    # sama sekali tidak menaut apa pun, sehingga PO hasil tender berhenti sebagai
    # dokumen yatim: pertanyaan "PO ini dari RFQ/PR mana" hanya terjawab lewat catatan.
    from services import doc_refs_service as _refs
    await _refs.safe_link(("purchase_order", po["id"]), ("rfq", rfq["id"]), "parent",
                          note="hasil award RFQ")
    if rfq.get("pr_id"):
        await _refs.safe_link(("purchase_order", po["id"]),
                              ("purchase_requisition", rfq["pr_id"]), "parent",
                              note="realisasi permintaan pembelian lewat RFQ")
    if po["status"] == "pending":
        await _create_inbound_tasks_for_po(po)
        from services.alokasi_pesanan import kedatangan_berubah
        await kedatangan_berubah(po)   # G5-B — sama dengan PO dari pintu lain
    elif po["status"] == "waiting_approval":
        try:
            from services.notification_service import notify_po_awaiting_approval
            await notify_po_awaiting_approval(po)
        except Exception as exc:
            logger.warning("[_sesudah_po_lahir] efek samping gagal diabaikan: %s", exc)  # KN-C10
    return safe_doc(po)


async def award_rfq(rfq: Dict[str, Any], mode: str, full_supplier_id: str,
                    line_awards: List[Dict[str, Any]], actor: Dict[str, Any], over_reason: str = "") -> Dict[str, Any]:
    """Award RFQ → buat PO (full: 1 PO; line: 1 PO per supplier) + upsert price-list.

    G7-T3 — tahan mati: isian dan id PO tiap pemasok disimpan di kunci RFQ-nya sebelum PO pertama lahir, jadi yang terhenti
    diteruskan `lanjutkan_award` lewat pintu ini juga dan tidak pernah melahirkan PO kedua. Barang pesanan khusus yang dibeli
    melebihi kebutuhannya butuh `over_reason`, sama dengan PO dari PR."""
    warehouse = await db.warehouses.find_one({"id": rfq.get("warehouse_id")}, {"_id": 0})
    if not warehouse:
        raise ValueError("Gudang RFQ tidak valid — set gudang dulu")

    items_by_line = {it["line_id"]: it for it in rfq.get("items", [])}
    sup_by_id = {s["supplier_id"]: s for s in rfq.get("suppliers", [])}
    # kumpulan baris PO per supplier
    grouped: Dict[str, List[Dict[str, Any]]] = {}

    # G2-D — yang tidak melihat harga penawaran tidak bisa menggantinya: harga PO = harga yang ditawarkan pemasok.
    from services.isian_tersembunyi import mata
    pembaca = await mata(f"/api/rfqs/{rfq['id']}")
    tampil = {s.get("supplier_id"): s for s in (await pembaca.tampak(rfq)).get("suppliers") or []} \
        if any(float(la.get("price") or 0) for la in line_awards or []) else sup_by_id

    def _price_of(sid: str, lid: str, sumber: Dict[str, Any] = sup_by_id) -> float:
        s = sumber.get(sid, {})
        for ln in s.get("lines", []):
            if ln["line_id"] == lid:
                if ln.get("available") is False:   # G3 D4-RFQ-01 — supplier menyatakan tak bisa memasok
                    return 0.0
                return float(ln.get("price", 0) or 0) if ln.get("price") != MASK else 0.0
        return 0.0

    if mode == "full":
        if not full_supplier_id or full_supplier_id not in sup_by_id:
            raise ValueError("Supplier pemenang (full) tidak valid")
        s = sup_by_id[full_supplier_id]
        if s.get("quote_status") != "quoted":
            raise ValueError("Supplier pemenang belum mengisi penawaran")
        for it in rfq["items"]:
            price = _price_of(full_supplier_id, it["line_id"])
            if price <= 0:
                raise ValueError(f"Supplier belum memberi harga untuk {it['sku']}")
            grouped.setdefault(full_supplier_id, []).append({**it, "price": price})
    elif mode == "line":
        if not line_awards:
            raise ValueError("line_awards wajib untuk award per-baris")
        awarded_lines = set()
        for la in line_awards:
            lid, sid = la.get("line_id"), la.get("supplier_id")
            if lid not in items_by_line:
                raise ValueError(f"line_id {lid} tidak ada di RFQ")
            if sid not in sup_by_id or sup_by_id[sid].get("quote_status") != "quoted":
                raise ValueError(f"Supplier {sid} belum quote untuk baris {lid}")
            price = float(la.get("price", 0) or 0)
            if price and _price_of(sid, lid) != _price_of(sid, lid, tampil):
                pembaca.tolak("price")
            price = price or _price_of(sid, lid)
            if price <= 0:
                raise ValueError(f"Harga 0 untuk baris {lid}")
            grouped.setdefault(sid, []).append({**items_by_line[lid], "price": price})
            awarded_lines.add(lid)
        if len(awarded_lines) != len(items_by_line):
            raise ValueError("Semua baris RFQ harus di-award ke supplier")
    else:
        raise ValueError("mode award harus 'full' atau 'line'")

    from services import atomic_claim as _saga
    from services import special_order_permintaan as _minta
    lanjutan = ((rfq.get(_saga.LOCK) or {}).get("niat") or {}).get("lebih")   # sudah dinilai sebelum prosesnya terhenti
    if lanjutan is not None:
        return await _tetapkan(rfq, mode, full_supplier_id, line_awards, actor, warehouse, grouped, _price_of, lanjutan)
    from services import pr_sourcing_service as _srcg
    q_pr = {"id": rfq.get("pr_id") or "", "status": {"$in": ["approved", "converted"]}}
    if await db.purchase_requisitions.find_one(q_pr, {"_id": 1}):
        # sudah dibeli lewat PO lain dari PR yang sama → disebut PO-nya, sebelum menilai lebih/tidaknya pembelian ini
        await _srcg.segarkan_realisasi(q_pr["id"])
        _srcg.periksa_sisa_rfq(await db.purchase_requisitions.find_one(q_pr, {"_id": 0}), [ln for lines in grouped.values() for ln in lines])
    pr = await db.purchase_requisitions.find_one(q_pr, {"_id": 0}) or {}
    asal = pr.get("source_ref_id") if pr.get("source") == "special_order" else ""
    baris = [(asal or "", {**ln, "jumlah": float(ln.get("quantity") or 0), "pr_id": pr.get("id", "")}) for lines in grouped.values() for ln in lines]
    async with _minta.beli_langsung(baris, over_reason, actor.get("name", "Admin"), po=bool(pr)) as lebih:
        return await _tetapkan(rfq, mode, full_supplier_id, line_awards, actor, warehouse, grouped, _price_of, lebih)


async def _tetapkan(rfq: Dict[str, Any], mode: str, full_supplier_id: str, line_awards: List[Dict[str, Any]], actor: Dict[str, Any],
                    warehouse: Dict[str, Any], grouped: Dict[str, List[Dict[str, Any]]], _price_of: Any,
                    lebih: List[Dict[str, Any]]) -> Dict[str, Any]:
    """PO tiap pemenang lahir di bawah kunci RFQ, lalu tercatat di PR dan pesanan khususnya."""
    entity_id = rfq.get("entity_id") or DEFAULT_ENTITY_ID
    sup_by_id = {s["supplier_id"]: s for s in rfq.get("suppliers", [])}
    pos: List[Dict[str, Any]] = []
    # INV-ATOMIC-01 — klaim RFQ (status open) SESUDAH semua validasi, sebelum PO lahir;
    # award ganda / bersamaan → 409, bukan dua set PO.
    from services import atomic_claim as _saga
    from services import niat as _niat
    from services import pr_sourcing_service as _srcg
    actor_name = actor.get("name", "Admin")
    kunci = (await _saga.claim("rfqs", rfq["id"], "rfq_award", precondition={"status": "open"}, actor=actor_name, niat={
        "mode": mode, "full_supplier_id": full_supplier_id, "line_awards": line_awards, "pelaku": _niat.pelaku(actor), "lebih": lebih,
        "po": {sid: new_id("po") for sid in grouped}}))[_saga.LOCK]
    po_ids = kunci["niat"]["po"]
    pr: Optional[Dict[str, Any]] = None
    try:
        pr = await _srcg.kunci_pr_rfq(rfq, [ln for lines in grouped.values() for ln in lines], actor_name, po_ids.values())
        for sid, lines in grouped.items():
            # FASE E-7 (E7.2) — undangan RFQ sudah dipagari, tetapi RFQ LAMA (dibuat sebelum
            # fase ini) bisa berisi badan usaha grup. Award-nya melahirkan PO biasa, jadi
            # pagarnya diulang tepat sebelum PO dibuat.
            from services import vendor_kind as _vk   # G4-C (VB-1) — + vendor non-produk
            await _vk.assert_pemasok_produk(
                await db.suppliers.find_one({"id": sid}, {"_id": 0}),
                doc_label="Pesanan Pembelian (PO) hasil award RFQ")
            po = await _create_po_from_lines(sid, lines, entity_id, warehouse, actor, rfq, po_ids[sid],
                                             [] if pr else [x for x in lebih if x["product_id"] in {ln["product_id"] for ln in lines}])
            pos.append(po)
            for ln in lines:
                await _upsert_price_list(sup_by_id[sid], ln, ln["price"], entity_id, actor_name)
        await _srcg.catat_po_rfq(pr, pos, actor, lebih)
    except Exception as exc:  # noqa: BLE001
        lahir = await db.purchase_orders.find({"id": {"$in": list(po_ids.values())}}, {"_id": 0}).to_list(None)
        if lahir:
            await _saga.mark_failed("rfqs", rfq["id"], str(getattr(exc, "detail", None) or exc), kunci["token"])
            await _srcg.catat_po_rfq(pr, lahir, actor, lebih)   # PO yang sudah lahir tetap tercatat di PR-nya
        else:   # belum ada PO lahir → aman dilepas
            if pr:
                await _saga.release("purchase_requisitions", pr["id"], pr[_saga.LOCK]["token"])
            await _saga.release("rfqs", rfq["id"], kunci["token"])
        raise

    award = {
        "mode": mode, "awarded_by": actor.get("name", "Admin"), "awarded_at": now_iso(),
        "full_supplier_id": full_supplier_id if mode == "full" else "",
        "line_awards": line_awards if mode == "line" else
                       [{"line_id": it["line_id"], "supplier_id": full_supplier_id,
                         "price": _price_of(full_supplier_id, it["line_id"])} for it in rfq["items"]],
        "po_ids": [p["id"] for p in pos], "po_numbers": [p["po_number"] for p in pos],
    }
    await db.rfqs.update_one({"id": rfq["id"], f"{_saga.LOCK}.token": kunci["token"]}, {
        **_saga.finish_set({"status": "awarded", "award": award, "updated_at": now_iso()}),
        "$push": {"timeline": timeline_entry(
            "awarded", f"RFQ di-award ({mode}) → {len(pos)} PO",
            actor.get("name", "Admin"), ", ".join(award["po_numbers"]))}})

    return {"rfq": safe_doc(await db.rfqs.find_one({"id": rfq["id"]}, {"_id": 0})), "pos": pos}


async def lanjutkan_award(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Any:
    """G7-T3 — penetapan pemenang yang prosesnya mati: PO yang sudah lahir dipakai, sisanya dilahirkan. Dipanggil untuk kunci RFQ,
    atau kunci PR asalnya (diteruskan lewat RFQ-nya; RFQ yang sudah tuntas atau dilepas → kunci PR ikut dilepas)."""
    from services import atomic_claim as _saga
    from services import niat as _niat
    rfq_id = doc[_saga.LOCK]["niat"].get("rfq_id")
    if rfq_id:
        if await db.rfqs.find_one({"id": rfq_id, f"{_saga.LOCK}.action": "rfq_award"}, {"_id": 1}):
            return await _niat.lanjutkan_kunci("rfqs", rfq_id, _aktor)
        lk = await _niat.ambil_kunci("purchase_requisitions", doc, "rfq_award")
        return await _saga.release("purchase_requisitions", doc["id"], lk[_saga.LOCK]["token"])
    return await _niat.teruskan("rfqs", doc, "rfq_award", lambda rfq, n: award_rfq(
        rfq, n["mode"], n["full_supplier_id"], n["line_awards"], n["pelaku"]))


# ── Ringkasan daftar (G7-L2) ─────────────────────────────────────────────────

def ringkas_rfq(rfq: Dict[str, Any]) -> Dict[str, Any]:
    """Kolom turunan daftar RFQ. `siap_diputuskan` = masih berjalan dan (semua pemasok sudah menawar, atau batas waktunya
    lewat dan sudah ada penawaran)."""
    from services.book_date import tanggal_buku
    diundang = rfq.get("suppliers") or []
    menawar = sum(1 for s in diundang if s.get("quote_status") == "quoted")
    batas = str(rfq.get("due_date") or "")[:10]
    lewat = bool(batas) and batas < tanggal_buku()
    berjalan = rfq.get("status") == "open"
    return {"supplier_count": len(diundang), "quoted_count": menawar, "lewat_batas": berjalan and lewat,
            "siap_diputuskan": berjalan and menawar > 0 and (menawar == len(diundang) or lewat)}


def urut_rfq(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Yang siap diputuskan di atas → berjalan → draf → selesai/batal; urutan dalam kelompok tidak berubah (stabil)."""
    kelompok = {"open": 1, "draft": 2}
    return sorted(rows, key=lambda r: 0 if r.get("siap_diputuskan") else kelompok.get(r.get("status"), 3))
