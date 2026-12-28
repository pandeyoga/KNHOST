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
from core_utils import now_iso, new_id, DEFAULT_ENTITY_ID, safe_doc, timeline_entry
logger = logging.getLogger(__name__)


OPEN_STATUSES = {"draft", "open"}


async def next_rfq_number(entity_id: Optional[str] = None) -> str:
    """KN-A12 — sequence ATOMIK bersama (find_one_and_update $inc), bukan 'nomor tertinggi + 1'.
    KP-T5 — `entity_id` = PT dokumennya (N1): bawaan tetap deret bersama; berlaku bila grup memilih per PT."""
    from core_utils import next_doc_number
    return await next_doc_number("rfqs", "rfq_number", "RFQ-", width=5,
                                 entity_id=entity_id or None, scheme="shared", kind="rfq")


async def build_items_from_products(raw_items: List[Dict[str, Any]], entity_id: str = "") -> List[Dict[str, Any]]:
    """Normalisasi baris item RFQ (wajib product_id katalog). PP-07 — satuannya harus bisa dihitung ke satuan stok, sama dengan PO:
    dulu 10 panel lolos sampai PO, lalu kedatangannya tidak bisa dihitung."""
    from services import uom_rules_service as uomr
    from services.muat_data import produk_untuk
    engine = await uomr.load_engine(entity_id)
    products = await produk_untuk(it.get("product_id") for it in raw_items)
    items: List[Dict[str, Any]] = []
    for i, it in enumerate(raw_items):
        prod = products.get(it.get("product_id"))
        if not prod:
            raise ValueError(f"Produk {it.get('product_id')} tidak ditemukan di katalog")
        qty = float(it.get("quantity", 0) or 0)
        if qty <= 0:
            raise ValueError(f"Qty item {prod.get('sku')} harus > 0")
        try:
            await uomr.convert_with_trail(prod, qty, it.get("unit") or "", prod.get("base_unit", "meter"), engine=engine, line=it)
        except uomr.UomRuleError as exc:
            raise ValueError(f"Barang {prod.get('sku', '')}: {exc}") from exc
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


async def build_suppliers(supplier_ids: List[str], entity_id: str = "") -> List[Dict[str, Any]]:
    """Bentuk daftar supplier yang diundang (quote_status=pending)."""
    out: List[Dict[str, Any]] = []
    seen = set()
    for sid in supplier_ids:
        if not sid or sid in seen:
            continue
        seen.add(sid)
        # Pemeriksaan pemasok yang sama dengan PO: masih aktif, pemasok barang, dan bukan PT sendiri (harganya diatur kontrak internal).
        from services.po_susun import pemasok_sah
        sup = await pemasok_sah(sid, entity_id=entity_id, sebutan="Permintaan Penawaran (RFQ)")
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


def _sebanding(harga: float, s: Dict[str, Any], at: Dict[str, Any]) -> float:
    """Harga penawaran di dasar PPN bawaan PT, supaya penawaran "sudah termasuk PPN" dibandingkan adil dengan yang belum."""
    from services.harga_beli import dasar_ppn, ubah_ppn
    asal = dasar_ppn(s)
    return ubah_ppn(harga, at["termasuk_ppn"] if asal is None else asal, at["termasuk_ppn"], at["faktor"])


def build_compare(rfq: Dict[str, Any], at: Dict[str, Any]) -> Dict[str, Any]:
    """`at` = `harga_beli.aturan` PT-nya: harga tampil seperti ditawarkan, sedangkan yang termurah dinilai di dasar PPN yang sama.
    Matriks perbandingan item×supplier + harga terendah/line + total + rekomendasi.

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
        best_sid, best_price, nilai_terbaik = "", None, 0.0
        for s in quoted:
            p = price_map.get(s["supplier_id"], {}).get(lid)
            if p is not None and (best_price is None or _sebanding(p, s, at) < nilai_terbaik):
                best_price, best_sid, nilai_terbaik = p, s["supplier_id"], _sebanding(p, s, at)
        lowest_per_line[lid] = {"supplier_id": best_sid, "price": best_price}
        if best_sid:
            line_awards.append({"line_id": lid, "supplier_id": best_sid, "price": best_price})

    totals = []
    for s in quoted:
        complete = all(price_map.get(s["supplier_id"], {}).get(lid) is not None for lid in line_ids)
        totals.append({
            "supplier_id": s["supplier_id"], "supplier_name": s["supplier_name"],
            "total": supplier_total(rfq, s), "complete": complete, "price_includes_ppn": s.get("price_includes_ppn"),
            "lead_time_days": s.get("lead_time_days", 0), "valid_until": s.get("valid_until", ""),
            "quoted_by_id": s.get("quoted_by_id", ""),
        })

    complete_totals = [t for t in totals if t["complete"]]
    pool = complete_totals or totals
    # Nilai pembandingnya tidak ikut di jawaban: yang tampil hanya total seperti ditawarkan.
    sebanding = {s["supplier_id"]: _sebanding(supplier_total(rfq, s), s, at) for s in quoted}
    recommended_full = min(pool, key=lambda t: sebanding[t["supplier_id"]])["supplier_id"] if pool else ""

    return {
        "items": items, "suppliers": totals, "price_map": price_map,
        "lowest_per_line": lowest_per_line,
        "recommended_full_supplier_id": recommended_full,
        "recommended_line_awards": line_awards,
    }


async def _upsert_price_list(supplier: Dict[str, Any], item: Dict[str, Any],
                             price: float, entity_id: str, actor_name: str, termasuk_ppn: bool) -> None:
    """Upsert harga pemenang ke supplier_price_lists (tier min_qty=0, source rfq_award). `termasuk_ppn` = dasar PPN PO pemenangnya."""
    if float(price or 0) <= 0:
        return
    q = {"supplier_id": supplier["supplier_id"], "product_id": item["product_id"],
         "min_qty": 0.0, "status": "active"}
    existing = await db.supplier_price_lists.find_one(q, {"_id": 0, "id": 1})
    now, sampai = now_iso(), str(supplier.get("valid_until") or "")[:10]
    if existing:
        await db.supplier_price_lists.update_one(
            {"id": existing["id"]},
            # PP-07 — masa berlakunya ikut penawaran ini: dulu tanggal harga lama tetap, jadi harga yang baru dimenangkan dianggap lewat.
            {"$set": {"price": round(float(price), 2), "unit": item.get("unit") or "", "currency": "IDR", "price_includes_ppn": termasuk_ppn, "valid_from": "", "valid_until": sampai,
                      **({"lead_time_days": int(supplier["lead_time_days"])} if supplier.get("lead_time_days") else {}),
                      "source": "rfq_award", "updated_at": now}})
    else:
        await db.supplier_price_lists.insert_one({
            "id": new_id("spl"), "supplier_id": supplier["supplier_id"],
            "supplier_name": supplier.get("supplier_name", ""),
            "product_id": item["product_id"], "sku": item.get("sku", ""),
            "product_name": item.get("product_name", ""),
            "price": round(float(price), 2), "unit": item.get("unit", "meter"),
            "min_qty": 0.0, "lead_time_days": int(supplier.get("lead_time_days", 0) or 0),
            "valid_from": "", "valid_until": sampai,
            "currency": "IDR", "price_includes_ppn": termasuk_ppn, "entity_id": entity_id, "notes": "Auto dari RFQ award",
            "status": "active", "source": "rfq_award",
            "created_by": actor_name, "created_at": now, "updated_at": now})


async def _create_po_from_lines(supplier_id: str, lines: List[Dict[str, Any]],
                                entity_id: str, tujuan: Dict[str, Any], actor: Dict[str, Any],
                                rfq: Dict[str, Any], po_id: str = "", lebih: Optional[List[Dict[str, Any]]] = None,
                                isi: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Buat 1 PO dari baris award, lewat penyusun PO yang sama dengan pintu lain (`po_susun`, PP-07); harganya harga penawaran. G7-T3 —
    `po_id` ditetapkan sebelum PO pertama lahir: penetapan pemenang yang diteruskan memakai PO yang sudah ada."""
    if lahir := po_id and await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}):
        return await _sesudah_po_lahir(lahir, rfq)
    from services import harga_beli, po_susun, uom_rules_service as uomr
    from services import special_order_fulfillment as _ful
    from services.pr_sourcing_service import peringatan_permintaan, po_origin_from_pr
    isi = isi or {}
    pemasok = await po_susun.pemasok_sah(supplier_id, entity_id=entity_id, sebutan="Pesanan Pembelian (PO) hasil award RFQ")
    # P-0 — asal dokumen & Nama Sales lewat SATU definisi bersama. RFQ yang lahir dari
    # PR membawa `pr_id`; PR itu yang menyimpan jejak SO asal (`source="so_repeat"`).
    _pr_doc = (await db.purchase_requisitions.find_one({"id": rfq["pr_id"]}, {"_id": 0})
               if rfq.get("pr_id") else None)
    penawar = next((x for x in rfq.get("suppliers") or [] if x.get("supplier_id") == supplier_id), {})
    ppn = harga_beli.dasar_ppn(penawar)   # harga dan dasar PPN-nya satu penawaran; yang tidak menyebutnya ditanyakan saat menetapkan
    ppn = isi.get("price_includes_ppn") if ppn is None else ppn
    isian = [{"product_id": ln["product_id"], "quantity": float(ln["quantity"]), "unit": ln.get("unit") or "",
              "harga_tetap": {"source": "rfq", "price": float(ln["price"]), "discount_percent": 0, "termasuk_ppn": ppn, "kalimat": "Harga penawaran yang dimenangkan"},
              "qty_rolls": ln.get("qty_rolls"), **{k: ln[k] for k in ("unit_factor", "unit_factor_to") if ln.get(k)}} for ln in lines]
    # Jalur barang dari permintaan sudah diputus saat diminta; penawaran yang berdiri sendiri mengikuti aturan PO biasa.
    produk = await po_susun.periksa_barang(isian, pemasok=pemasok, entity_id=entity_id, sebutan="PO dari RFQ", periksa_jalur=not _pr_doc,
                                           alasan_jalur=isi.get("route_reason") or rfq.get("route_reason") or "")
    engine = await uomr.load_engine(entity_id)
    async with po_susun.kunci_kontrak(supplier_id, produk, entity_id, actor.get("name", "")):
        baris = [await po_susun.susun(it, produk[it["product_id"]], pemasok=pemasok, entity_id=entity_id, engine=engine, grade_boleh_turun=True) for it in isian]
        for b, ln in zip(baris, lines):
            if ln.get("over_request"):   # dibeli di atas sisa permintaannya, dengan alasan
                b["over_request"] = ln["over_request"]
        for b in baris:   # lama kirim yang ditawarkan pemasok ini lebih baru dari catatan mana pun
            b["_ikut"]["lama_kirim"] = int(penawar.get("lead_time_days") or 0) or b["_ikut"]["lama_kirim"]
        _origin = await po_origin_from_pr(_pr_doc, source="pr")
        if not _pr_doc:
            _origin["source"] = "rfq"
        po = await po_susun.rakit(
            baris, entity_id=entity_id, pemasok=pemasok, tujuan=tujuan, actor=actor, judul=f"PO dibuat dari {rfq['rfq_number']}", po_id=po_id,
            tanggal=rfq.get("needed_by_date") or (_pr_doc or {}).get("needed_by_date") or "", catatan=f"Dari {rfq['rfq_number']}", periksa_harga=False,
            peringatan_lain=await peringatan_permintaan(produk, entity_id, kecuali=[rfq.get("pr_id") or ""]), termasuk_ppn=ppn, galat_anggaran=lambda e: ValueError(str(e)), asal={
                "source_rfq_id": rfq["id"], "source_rfq_number": rfq["rfq_number"], "source_pr_id": rfq.get("pr_id", ""), "source_pr_number": rfq.get("pr_number", ""),
                # P-0 — RFQ dari PR membawa rantai SO-nya, sehingga papan PO bisa menyebut sales-nya tanpa mengetik.
                **_origin, **await _ful.tautan_po_dari_pr([_pr_doc] if _pr_doc else []),   # G6-A — PR pesanan khusus yang ditenderkan
                **({"over_need": lebih} if lebih else {})})
        await db.purchase_orders.insert_one(dict(po))
    return await _sesudah_po_lahir(po, rfq)


async def _sesudah_po_lahir(po: Dict[str, Any], rfq: Dict[str, Any]) -> Dict[str, Any]:
    """Langkah sesudah PO tersimpan; semuanya aman diulang."""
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
    from services.po_susun import sesudah_lahir
    await sesudah_lahir(po)   # sama dengan PO dari pintu lain
    return safe_doc(po)


async def award_rfq(rfq: Dict[str, Any], mode: str, full_supplier_id: str,
                    line_awards: List[Dict[str, Any]], actor: Dict[str, Any], over_reason: str = "",
                    isi: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Award RFQ → buat PO (full: 1 PO; line: 1 PO per supplier) + upsert price-list.

    G7-T3 — tahan mati: isian dan id PO tiap pemasok disimpan di kunci RFQ-nya sebelum PO pertama lahir, jadi yang terhenti
    diteruskan `lanjutkan_award` lewat pintu ini juga dan tidak pernah melahirkan PO kedua. Barang pesanan khusus yang dibeli
    melebihi kebutuhannya butuh `over_reason`, sama dengan PO dari PR. PP-07 — `isi` = {price_includes_ppn, route_reason,
    accept_expired, seen}: `seen` = penawaran yang dilihat penetapnya ({pemasok: jam penawaran})."""
    from fastapi import HTTPException
    from services import atomic_claim as _saga
    from services import site_receiving_service as srs
    isi, diteruskan = {"over_reason": over_reason, **(isi or {})}, ((rfq.get(_saga.LOCK) or {}).get("niat") or {}).get("lebih") is not None
    try:   # gudang penerimaan lokasinya, sama dengan PO lain (dulu gudang simpan yang dipilih di RFQ dipakai apa adanya)
        tujuan = await srs.resolve_destination(rfq.get("entity_id") or DEFAULT_ENTITY_ID, rfq.get("ship_to_site_id", ""), rfq.get("warehouse_id", ""))
    except HTTPException as exc:
        raise ValueError(str(exc.detail)) from exc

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

    from services import special_order_permintaan as _minta
    if not diteruskan:
        await _periksa_penetapan(rfq, [sup_by_id[sid] for sid in grouped], grouped, isi)
    lanjutan = ((rfq.get(_saga.LOCK) or {}).get("niat") or {}).get("lebih")   # sudah dinilai sebelum prosesnya terhenti
    if lanjutan is not None:
        return await _tetapkan(rfq, mode, full_supplier_id, line_awards, actor, tujuan, grouped, _price_of, lanjutan, isi)
    from services import pr_sourcing_service as _srcg
    q_pr = {"id": rfq.get("pr_id") or "", "status": {"$in": ["approved", "converted"]}}
    if await db.purchase_requisitions.find_one(q_pr, {"_id": 1}):
        # sudah dibeli lewat PO lain dari PR yang sama → disebut PO-nya, sebelum menilai lebih/tidaknya pembelian ini
        await _srcg.segarkan_realisasi(q_pr["id"])
        _srcg.periksa_sisa_rfq(await db.purchase_requisitions.find_one(q_pr, {"_id": 0}), [ln for lines in grouped.values() for ln in lines],
                               alasan=isi["over_reason"])
    pr = await db.purchase_requisitions.find_one(q_pr, {"_id": 0}) or {}
    asal = pr.get("source_ref_id") if pr.get("source") == "special_order" else ""
    baris = [(asal or "", {**ln, "jumlah": float(ln.get("quantity") or 0), "pr_id": pr.get("id", "")}) for lines in grouped.values() for ln in lines]
    async with _minta.beli_langsung(baris, over_reason, actor.get("name", "Admin"), po=bool(pr)) as lebih:
        return await _tetapkan(rfq, mode, full_supplier_id, line_awards, actor, tujuan, grouped, _price_of, lebih, isi)


async def _periksa_penetapan(rfq: Dict[str, Any], pemenang: List[Dict[str, Any]], grouped: Dict[str, List[Dict[str, Any]]], isi: Dict[str, Any]) -> None:
    """PP-07 — yang harus benar saat pemenang ditetapkan, sebelum ada PO: permintaannya masih dibutuhkan, penawarannya yang dilihat
    penetapnya, dan harganya masih diakui pemasok. Barang yang juga diminta lewat permintaan lain hanya diperingatkan di PO-nya."""
    from fastapi import HTTPException
    from services.book_date import tanggal_buku
    if rfq.get("pr_id"):
        pr = await db.purchase_requisitions.find_one({"id": rfq["pr_id"]}, {"_id": 0, "number": 1, "status": 1}) or {}
        if pr.get("status") not in ("approved", "converted"):
            from doc_status_registry import label
            raise ValueError(f"Permintaan {pr.get('number') or rfq.get('pr_number') or 'asalnya'} {label('purchase_requisition', pr.get('status'), pr).lower() if pr else 'sudah tidak ada'}, "
                             "jadi barangnya tidak jadi dibeli. Batalkan permintaan harga ini.")
    for s in pemenang:
        dilihat = (isi.get("seen") or {}).get(s["supplier_id"])
        if dilihat is not None and dilihat != (s.get("quoted_at") or ""):
            raise HTTPException(status_code=409, detail={"code": "PENAWARAN_BERUBAH", "message": (
                f"Penawaran {s.get('supplier_name')} baru saja diubah {s.get('quoted_by') or 'orang lain'}. Muat ulang, periksa harganya, lalu tetapkan lagi.")})
        if s.get("valid_until") and str(s["valid_until"])[:10] < tanggal_buku() and not isi.get("accept_expired"):
            raise HTTPException(status_code=409, detail={"code": "PENAWARAN_LEWAT", "message": (
                f"Penawaran {s.get('supplier_name')} hanya berlaku sampai {str(s['valid_until'])[:10]}. Minta harga baru, atau pastikan dulu pemasoknya masih mengakui harga itu.")})
    # Pemasok dan barang SEMUA pemenang diperiksa sebelum PO pertama lahir, supaya tidak ada yang gagal di tengah.
    from services import po_susun, restock_source_service as rss
    pt = rfq.get("entity_id") or DEFAULT_ENTITY_ID
    for sid, lines in grouped.items():
        pemasok = await po_susun.pemasok_sah(sid, entity_id=pt, sebutan="Pesanan Pembelian (PO) hasil award RFQ")
        try:
            await po_susun.periksa_barang(lines, pemasok=pemasok, entity_id=pt, sebutan="PO dari RFQ", periksa_jalur=not rfq.get("pr_id"),
                                          alasan_jalur=isi.get("route_reason") or rfq.get("route_reason") or "")
        except HTTPException as exc:
            if isinstance(exc.__cause__, rss.RestockRouteError):   # layar pemenang menanyakan alasannya
                raise HTTPException(status_code=409, detail={"code": "ALASAN_JALUR", "message": str(exc.detail)}) from exc
            raise


async def batal_bersama_permintaan(pr: Dict[str, Any], actor_name: str, alasan: str) -> List[str]:
    """Permintaan beli yang dibatalkan atau ditolak → permintaan harga yang masih berjalan untuknya ikut batal. Yang sedang diputus
    (terkunci) dibiarkan: pemenangnya ditolak `_periksa_penetapan` atau sudah menjadi PO. Aman diulang. → nomornya."""
    from services import pintu_status
    from services.atomic_claim import LOCK
    out = []
    async for f in db.rfqs.find({"pr_id": pr["id"], "status": {"$in": list(OPEN_STATUSES)}}, {"_id": 0, "id": 1, "rfq_number": 1, "status": 1}):
        hasil = await pintu_status.tulis("rfqs", {"id": f["id"], "status": f["status"], LOCK: {"$exists": False}}, {
            "$set": {"status": "cancelled", "cancel_reason": f"{pr.get('number')} dibatalkan" + (f": {alasan}" if alasan else ""), "updated_at": now_iso()},
            "$push": {"timeline": timeline_entry("cancelled", f"Batal bersama {pr.get('number')}", actor_name or "Sistem", alasan)}})
        if hasil.modified_count:
            out.append(f["rfq_number"])
    return out


async def _tetapkan(rfq: Dict[str, Any], mode: str, full_supplier_id: str, line_awards: List[Dict[str, Any]], actor: Dict[str, Any],
                    tujuan: Dict[str, Any], grouped: Dict[str, List[Dict[str, Any]]], _price_of: Any,
                    lebih: List[Dict[str, Any]], isi: Dict[str, Any]) -> Dict[str, Any]:
    """PO tiap pemenang lahir di bawah kunci RFQ, lalu tercatat di PR dan pesanan khususnya."""
    entity_id = rfq.get("entity_id") or DEFAULT_ENTITY_ID
    sup_by_id = {s["supplier_id"]: s for s in rfq.get("suppliers", [])}
    pos: List[Dict[str, Any]] = []
    # INV-ATOMIC-01 — klaim RFQ (status open) SESUDAH semua validasi, sebelum PO lahir;
    # award ganda / bersamaan → 409, bukan dua set PO.
    from services import atomic_claim as _saga
    from services import harga_beli
    from services import niat as _niat
    from services import pr_sourcing_service as _srcg
    actor_name = actor.get("name", "Admin")
    kunci = (await _saga.claim("rfqs", rfq["id"], "rfq_award", precondition={"status": "open"}, actor=actor_name, niat={
        "mode": mode, "full_supplier_id": full_supplier_id, "line_awards": line_awards, "pelaku": _niat.pelaku(actor), "lebih": lebih, "isi": isi,
        "po": {sid: new_id("po") for sid in grouped}}))[_saga.LOCK]
    po_ids = kunci["niat"]["po"]
    pr: Optional[Dict[str, Any]] = None
    try:
        pr = await _srcg.kunci_pr_rfq(rfq, [ln for lines in grouped.values() for ln in lines], actor_name, po_ids.values(),
                                      isi.get("over_reason") or "")
        for sid, lines in grouped.items():
            # Pagar pemasok (PT grup, pemasok biaya, sudah dihentikan) diulang di penyusunnya: RFQ lama bisa berisi pemasok yang kini terlarang.
            po = await _create_po_from_lines(sid, lines, entity_id, tujuan, actor, rfq, po_ids[sid],
                                             [] if pr else [x for x in lebih if x["product_id"] in {ln["product_id"] for ln in lines}], isi)
            pos.append(po)
            for ln in lines:
                await _upsert_price_list(sup_by_id[sid], ln, ln["price"], entity_id, actor_name, bool(harga_beli.dasar_ppn(po)))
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
        rfq, n["mode"], n["full_supplier_id"], n["line_awards"], n["pelaku"], isi=n.get("isi")))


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
