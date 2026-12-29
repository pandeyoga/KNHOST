"""G4-A (Kartu Bagian 1, E3–E4) — daftar kartu PEMASOK berhalaman: tagihan, kontrabon, pembayaran, PO, retur beli,
biaya masuk, penerimaan barang (GRN). Rencana `docs/superpowers/plans/2026-11-29-kartu-pihak-bagian-1.md` (Tugas 2 +
Revisi G4).

Setiap daftar memanggil layanan sumbernya (`02` D1): `vendor_bill_service.bill_financials`, `contra_bon_service.decorate`,
`party_card._payment_rows` (bentuk baris pembayaran), `landed_cost_service.voucher_financials`, pagar daftar GRN
(`resolve_work_scope` + `location_scope.narrow`). PT = PT sesi (`resolve_scope_ids`); Semua PT = baris per PT berlabel.
Barang ≤ 20 per dokumen + `items_more` (sisanya lewat pratinjau). "Terbuka" = satu fungsi per daftar.

GRN (hitung buta): yang dikirim hanya ringkasan `counted` (qty, roll) per baris + nama barang dari `target`; angka SJ
pemasok, bacaan, konversi, dan selisih (`declared`, `read`, `converted`, `recon`) TIDAK PERNAH dikirim kartu — sama
dengan `goods_receipt_service.public_view` untuk pengguna tanpa `goods_receipt.review`, dan lebih ketat untuk yang
punya (kartu = ringkasan, rincian di layar Kedatangan Barang).

Pagar lokasi GRN (08 IZ-12): hanya kategori kerja `location_scope.SCOPED_CATEGORY` (`gudang`) yang dipagari keras;
peran lain (mis. keuangan) melihat semua gudang PT-nya. Perilaku kartu ikut berubah bila sifat peran "dibatasi lokasi"
(W1) dibangun.

Nominal: jalur terdaftar di `nominal_registry.JALUR` (`kartu_hutang`, `kartu_pembelian`, `kartu_penerimaan`); kelompok
`hutang`/`harga_beli` masih `rencana` (izin lahir G9-A) → hari ini tidak disamarkan registri. Kontrabon sudah disamarkan
per jenis hutang oleh aturan pintu Kontrabon (PK-17, `contra_bon_service.untuk_pembaca`).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from core_utils import safe_doc
from db import db
from pagination import build_search, envelope, fetch_page, merge_query
from services.book_date import tanggal_buku
from services.cari_dokumen import saring_cari

Izin = Tuple[str, str]

#: G4-C (M25) — tagihan & pembayaran: pemegang lihat Hutang Usaha ATAU Hutang Biaya; baris disaring per jenis yang
#: terlihat (`vendor_kind.saring_tagihan`); kontrabon per potret `ap_ledger` (`vendor_kind.saring_kontrabon`).
SUPPLIER_LISTS: Dict[str, Sequence[Izin]] = {
    "tagihan": (("vendor_bill", "view"), ("expense_bill", "view")),
    "kontrabon": (("contra_bon", "view"),),
    "pembayaran": (("vendor_bill", "view"), ("expense_bill", "view")),
    "po": (("purchase_order", "view"),),
    "retur": (("purchase_return", "view"),),
    "biaya_masuk": (("landed_cost", "view"),),
    "penerimaan": (("goods_receipt", "view"), ("purchase_order", "view")),
}
#: Daftar riwayat tanpa saringan Terbuka (layar tidak menampilkan dropdown).
TANPA_SARINGAN = ("pembayaran", "biaya_masuk")
MAKS_BARANG = 20
KONTRABON_TUTUP = ("paid", "cancelled", "draft")
GRN_TERBUKA = ("review", "counting", "reconcile", "closing")
BELUM_DICOCOKKAN = "Barang belum dicocokkan"


# ─── "Terbuka" ─────────────────────────────────────────────────────────────────────────────────────────────────────
def kueri_terbuka_tagihan() -> Dict[str, Any]:
    from services.vendor_bill_service import PAYABLE_BILL_STATUSES
    return {"status": {"$in": list(PAYABLE_BILL_STATUSES)}, "payment_status": {"$ne": "paid"}, "grand_total": {"$ne": 0}}   # nol = barang gratis


def terbuka_tagihan(b: Dict[str, Any]) -> bool:
    from services.vendor_bill_service import PAYABLE_BILL_STATUSES, bill_financials
    return (b.get("status") in PAYABLE_BILL_STATUSES and b.get("payment_status") != "paid"
            and bill_financials(b)["outstanding"] > 0.01)


def kueri_terbuka_kontrabon() -> Dict[str, Any]:
    return {"status": {"$nin": list(KONTRABON_TUTUP)}}


def kueri_terbuka_po() -> Dict[str, Any]:
    from services.supplier_service import _PO_CLOSED
    return {"status": {"$nin": sorted(set(_PO_CLOSED) | {"draft"})}}


def kueri_terbuka_retur() -> Dict[str, Any]:
    from services import purchase_return_state as prs
    return {"$or": [{"status": "pending_approval"},
                    {"status": "approved", "supplier_status": {"$in": [prs.REQUESTED, prs.SHIPPED]}}]}


def kueri_terbuka_grn() -> Dict[str, Any]:
    return {"status": {"$in": list(GRN_TERBUKA)}}


# ─── Pembantu ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _ent_q(scope_ids: List[str]) -> Dict[str, Any]:
    return {"entity_id": scope_ids[0]} if len(scope_ids) == 1 else {"entity_id": {"$in": list(scope_ids)}}


async def _q_tagihan(sid: str, scope_ids: List[str], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Tagihan pemasok di PT kartu, hanya jenis hutang yang terlihat pelaku (G4-C, M25)."""
    from services import vendor_kind as vk
    return vk.saring_tagihan({"supplier_id": sid, **_ent_q(scope_ids)}, await vk.jenis_terlihat(actor))


async def _q_kontrabon(sid: str, scope_ids: List[str], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Kontrabon pemasok di PT kartu menurut potret `ap_ledger` yang terlihat pelaku (G4-C, M25)."""
    from services import vendor_kind as vk
    return vk.saring_kontrabon({"supplier_id": sid, **_ent_q(scope_ids)}, await vk.jenis_terlihat(actor))


def _potong_barang(doc: Dict[str, Any], key: str = "items") -> Dict[str, Any]:
    items = [it for it in (doc.get(key) or []) if isinstance(it, dict)]
    return {**doc, key: items[:MAKS_BARANG], f"{key}_more": max(len(items) - MAKS_BARANG, 0)}


async def _halaman(coll: str, flt: Dict[str, Any], page: int, page_size: int) -> Tuple[List[Dict[str, Any]], int]:
    return await fetch_page(db[coll], flt, page, page_size)


# ─── Daftar ────────────────────────────────────────────────────────────────────────────────────────────────────────
async def daftar_tagihan(sid, scope_ids, actor, ctx, *, state, page, page_size, q) -> Dict[str, Any]:
    from services.vendor_bill_service import bill_financials
    flt: Dict[str, Any] = await _q_tagihan(sid, scope_ids, actor)
    if state == "open":
        flt.update(kueri_terbuka_tagihan())
    if q:
        flt = await saring_cari("vendor_bills", flt, q, ["bill_number", "supplier_invoice_no", "items.sku",
                                                         "items.product_name"])
    rows, total = await _halaman("vendor_bills", flt, page, page_size)
    out = [{**_potong_barang(safe_doc(b)), "financials": bill_financials(b)} for b in rows]
    return envelope(out, total, page, page_size)


async def daftar_kontrabon(sid, scope_ids, actor, ctx, *, state, page, page_size, q) -> Dict[str, Any]:
    """Kontrabon pemasok berhalaman. Nominal per baris mengikuti aturan pintu Kontrabon (PK-17 + G4-C R1/R2:
    `contra_bon_service.untuk_pembaca`, izin lihat JENIS hutang kontrabon) — tanpa izin itu angka menjadi penanda "••••"
    (tinjauan akhir G4 Kartu I-1: dulu kartu mengirim nominal yang disamarkan Keuangan › Kontrabon)."""
    from nominal_registry import MASK
    from services import contra_bon_service as cbs
    from services import vendor_kind as vk
    terlihat = await vk.jenis_terlihat(actor)
    flt: Dict[str, Any] = vk.saring_kontrabon({"supplier_id": sid, **_ent_q(scope_ids)}, terlihat)
    if state == "open":
        flt.update(kueri_terbuka_kontrabon())
    if q:
        flt = merge_query(flt, build_search(q, ["number", "bills.bill_number"]))
    rows, total = await _halaman(cbs.COLL, flt, page, page_size)
    out = [await cbs.untuk_pembaca(actor, await cbs.decorate(r), penanda=MASK, terlihat=terlihat) for r in rows]
    bill_ids = sorted({b.get("bill_id") for c in out for b in (c.get("bills") or []) if b.get("bill_id")})
    tgl: Dict[str, Tuple[str, str]] = {}
    if bill_ids:   # satu kueri tanggal faktur untuk satu halaman
        async for b in db.vendor_bills.find({"id": {"$in": bill_ids}}, {"_id": 0, "id": 1, "bill_date": 1,
                                                                          "created_at": 1, "supplier_invoice_no": 1}):
            tgl[b["id"]] = (b.get("bill_date") or (tanggal_buku(b["created_at"]) if b.get("created_at") else ""), b.get("supplier_invoice_no") or "")
    for c in out:
        c["bills"] = [{"bill_id": b.get("bill_id", ""), "bill_number": b.get("bill_number", ""),
                       "bill_date": (tgl.get(b.get("bill_id")) or ("", ""))[0],
                       "supplier_invoice_no": (tgl.get(b.get("bill_id")) or ("", ""))[1],
                       "applied_amount": b.get("applied_amount")} for b in c.get("bills") or []]
    return envelope(out, total, page, page_size)


async def daftar_pembayaran(sid, scope_ids, actor, ctx, *, state, page, page_size, q) -> Dict[str, Any]:
    """Satu agregasi `vendor_bills` ($unwind pembayaran, tanpa yang dibatalkan, terbaru dulu, $facet) — baris berbentuk
    `party_card._payment_rows` (bayar langsung dan pelunasan lewat kontrabon)."""
    from services.party_card import _payment_rows
    match: Dict[str, Any] = await _q_tagihan(sid, scope_ids, actor)
    pipe: List[Dict[str, Any]] = [
        {"$match": match}, {"$unwind": "$payments"}, {"$match": {"payments.voided": {"$ne": True}}},
    ]
    if q:
        pipe.append({"$match": build_search(q, ["bill_number", "payments.cash_txn_number",
                                                "payments.contra_bon_number"])})
    pipe += [{"$sort": {"payments.paid_at": -1, "payments.id": -1}},
             {"$facet": {"page": [{"$skip": (page - 1) * page_size}, {"$limit": page_size},
                                  {"$project": {"_id": 0, "id": 1, "bill_number": 1, "entity_id": 1,
                                                "payments": 1}}],
                         "total": [{"$count": "n"}]}}]
    res = [r async for r in db.vendor_bills.aggregate(pipe)]
    facet = res[0] if res else {}
    total = int(((facet.get("total") or [{}])[0] or {}).get("n") or 0)
    rows: List[Dict[str, Any]] = []
    for d in facet.get("page") or []:
        rows += _payment_rows([{**d, "payments": [d.get("payments") or {}]}])
    return envelope(rows, total, page, page_size)


async def daftar_po(sid, scope_ids, actor, ctx, *, state, page, page_size, q) -> Dict[str, Any]:
    flt: Dict[str, Any] = {"supplier_id": sid, **_ent_q(scope_ids)}
    if state == "open":
        flt.update(kueri_terbuka_po())
    if q:
        flt = await saring_cari("purchase_orders", flt, q, ["po_number", "items.sku", "items.product_name"])
    rows, total = await _halaman("purchase_orders", flt, page, page_size)
    return envelope([_potong_barang(safe_doc(p)) for p in rows], total, page, page_size)


async def daftar_retur(sid, scope_ids, actor, ctx, *, state, page, page_size, q) -> Dict[str, Any]:
    flt: Dict[str, Any] = {"supplier_id": sid, **_ent_q(scope_ids)}
    if state == "open":
        flt = merge_query(flt, kueri_terbuka_retur())
    if q:
        flt = await saring_cari("purchase_returns", flt, q, ["number", "debit_note_number", "po_number", "items.sku",
                                                             "items.product_name"])
    rows, total = await _halaman("purchase_returns", flt, page, page_size)
    from services.retur_tanpa_harga import untuk_layar
    return envelope([_potong_barang(r) for r in await untuk_layar([safe_doc(r) for r in rows])], total, page, page_size)


async def _po_ids(sid: str, scope_ids: List[str]) -> List[str]:
    return [i for i in await db.purchase_orders.distinct("id", {"supplier_id": sid, **_ent_q(scope_ids)}) if i]


async def daftar_biaya_masuk(sid, scope_ids, actor, ctx, *, state, page, page_size, q) -> Dict[str, Any]:
    from services.landed_cost_service import voucher_financials
    po_ids = await _po_ids(sid, scope_ids)
    if not po_ids:
        return envelope([], 0, page, page_size)
    flt: Dict[str, Any] = {"po_ids": {"$in": po_ids}, **_ent_q(scope_ids)}
    if q:
        flt = merge_query(flt, build_search(q, ["voucher_number"]))
    rows, total = await _halaman("landed_cost_vouchers", flt, page, page_size)
    return envelope([{**safe_doc(v), "financials": voucher_financials(v)} for v in rows], total, page, page_size)


async def kueri_grn(sid: str, scope_ids: List[str], actor: Dict[str, Any], ctx: Any) -> Dict[str, Any]:
    """Pagar daftar GRN (`routers/goods_receipts.list_grn`) + PT kartu."""
    from entity_scope import resolve_work_scope
    from services import location_scope
    flt = await resolve_work_scope("goods_receipts", {"partner_id": sid, "partner_type": "supplier"}, ctx, None)
    flt = location_scope.narrow("goods_receipts", flt, await location_scope.warehouse_ids_for(actor))
    flt["entity_id"] = {"$in": [e for e in scope_ids if e in set(ctx.allowed_entity_ids)]}
    return flt


def _baris_grn(ln: Dict[str, Any]) -> Dict[str, Any]:
    tgt = ln.get("target") or {}
    c = ln.get("counted") or {}
    return {"product_name": tgt.get("product_name") or BELUM_DICOCOKKAN, "sku": tgt.get("sku") or "",
            "qty": c.get("qty") or 0, "unit": tgt.get("unit") or "", "rolls": c.get("rolls") or 0}


#: Medan GRN yang memuat nomor PO dalam bentuk yang DITULIS aplikasi (tinjauan akhir G4 Kartu I-2): kepala SJ pemasok
#: (`dn.po_refs` — nomor PO saat dibuka dari PO; teks tercetak sesudah OCR) dan baris yang dicocokkan ke tugas PO
#: (`lines.target.po_number`). Id PO kepala (`source.po_ids`) dicari lewat nomor PO pemasok ini.
_GRN_CARI = ("number", "dn.number", "dn.po_refs", "lines.target.po_number")


async def _cari_grn(q: str, sid: str, scope_ids: List[str]) -> Dict[str, Any]:
    cari = build_search(q, _GRN_CARI)
    po_ids = [p["id"] async for p in db.purchase_orders.find(
        merge_query({"supplier_id": sid, **_ent_q(scope_ids)}, build_search(q, ["po_number"])),
        {"_id": 0, "id": 1})]
    if po_ids:
        cari["$or"].append({"source.po_ids": {"$in": po_ids}})
    return cari


def _po_grn(r: Dict[str, Any], nomor_po: Dict[str, str]) -> List[str]:
    """Nomor PO satu GRN, urut & tanpa ganda: PO kepala (`source.po_ids`) → PO baris (`lines.target.po_number`) →
    teks kepala SJ (`dn.po_refs`)."""
    calon = [nomor_po.get(i, "") for i in (r.get("source") or {}).get("po_ids") or []]
    calon += [(ln.get("target") or {}).get("po_number") for ln in r.get("lines") or [] if isinstance(ln, dict)]
    calon += list((r.get("dn") or {}).get("po_refs") or [])
    out: List[str] = []
    for x in calon:
        x = str(x or "").strip()
        if x and x not in out:
            out.append(x)
    return out


async def daftar_penerimaan(sid, scope_ids, actor, ctx, *, state, page, page_size, q) -> Dict[str, Any]:
    from services import grn_state
    flt = await kueri_grn(sid, scope_ids, actor, ctx)
    if state == "open":
        flt.update(kueri_terbuka_grn())
    if q:
        flt = merge_query(flt, await _cari_grn(q, sid, scope_ids))
    rows, total = await _halaman("goods_receipts", flt, page, page_size)
    whs = {w["id"]: w.get("name") or w.get("code") or "" async for w in db.warehouses.find(
        {"id": {"$in": sorted({r.get("warehouse_id") for r in rows if r.get("warehouse_id")})}},
        {"_id": 0, "id": 1, "name": 1, "code": 1})} if rows else {}
    po_ids = sorted({i for r in rows for i in (r.get("source") or {}).get("po_ids") or [] if i})
    nomor_po = {p["id"]: p.get("po_number") or "" async for p in db.purchase_orders.find(
        {"id": {"$in": po_ids}}, {"_id": 0, "id": 1, "po_number": 1})} if po_ids else {}   # satu kueri per halaman
    out = []
    for r in rows:
        lines = [_baris_grn(ln) for ln in (r.get("lines") or []) if isinstance(ln, dict)]
        out.append({"id": r.get("id"), "number": r.get("number", ""), "entity_id": r.get("entity_id", ""),
                    "created_at": r.get("created_at", ""), "closed_at": r.get("closed_at", ""),
                    "status": r.get("status", ""), "status_label": grn_state.status_label(r.get("status", "")),
                    "dn_number": (r.get("dn") or {}).get("number", ""), "warehouse_id": r.get("warehouse_id", ""),
                    "warehouse_name": whs.get(r.get("warehouse_id"), ""), "po_numbers": _po_grn(r, nomor_po),
                    "lines": lines[:MAKS_BARANG], "lines_more": max(len(lines) - MAKS_BARANG, 0)})
    return envelope(out, total, page, page_size)


PEMBANGUN = {"tagihan": daftar_tagihan, "kontrabon": daftar_kontrabon, "pembayaran": daftar_pembayaran,
             "po": daftar_po, "retur": daftar_retur, "biaya_masuk": daftar_biaya_masuk,
             "penerimaan": daftar_penerimaan}


# ─── Hitungan kepala kartu (`/360` › `counts`) ─────────────────────────────────────────────────────────────────────
async def hitungan(sid: str, scope_ids: List[str], actor: Dict[str, Any], ctx: Any,
                   boleh: Dict[str, bool]) -> Dict[str, Optional[int]]:
    """Jumlah dokumen per daftar (chip bagian kartu); `None` = izin daftar tidak dipegang."""
    eq = {"supplier_id": sid, **_ent_q(scope_ids)}
    out: Dict[str, Optional[int]] = {k: None for k in SUPPLIER_LISTS}
    if boleh.get("tagihan"):
        out["tagihan"] = await db.vendor_bills.count_documents(await _q_tagihan(sid, scope_ids, actor))
    if boleh.get("pembayaran"):
        res = [r async for r in db.vendor_bills.aggregate([
            {"$match": await _q_tagihan(sid, scope_ids, actor)}, {"$unwind": "$payments"},
            {"$match": {"payments.voided": {"$ne": True}}}, {"$count": "n"}])]
        out["pembayaran"] = int((res[0] if res else {}).get("n") or 0)
    if boleh.get("kontrabon"):
        from services import contra_bon_service as cbs
        out["kontrabon"] = await db[cbs.COLL].count_documents(await _q_kontrabon(sid, scope_ids, actor))
    if boleh.get("po"):
        out["po"] = await db.purchase_orders.count_documents(eq)
    if boleh.get("retur"):
        out["retur"] = await db.purchase_returns.count_documents(eq)
    if boleh.get("biaya_masuk"):
        po_ids = await _po_ids(sid, scope_ids)
        out["biaya_masuk"] = (await db.landed_cost_vouchers.count_documents({"po_ids": {"$in": po_ids},
                                                                              **_ent_q(scope_ids)})
                              if po_ids else 0)
    if boleh.get("penerimaan"):
        out["penerimaan"] = await db.goods_receipts.count_documents(await kueri_grn(sid, scope_ids, actor, ctx))
    return out
