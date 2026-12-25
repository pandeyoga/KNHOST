"""G4-A (Kartu Bagian 1, E2–E3) — daftar kartu PELANGGAN berhalaman: Pesanan berbarang, Surat Jalan per muatan
berbarang, Denda, Kasus. Rencana `docs/superpowers/plans/2026-11-29-kartu-pihak-bagian-1.md` (Tugas 1 + Revisi G4).

Pintu baca kartu `GET /customers/{id}/card/{daftar}` memanggil layanan sumber (`02` D1: tidak ada angka baru):
* **Pesanan** — dokumen `sales_orders` pelanggan itu (tanpa sample), nilai tagihan `customer_service._order_grand_total`
  (termasuk nota debit) dan bayar `_order_paid` (= Riwayat Lain `/360`); barang ≤ 20 per pesanan + `items_more`;
  jumlah terkirim per barang dari SATU agregasi `shipments` per halaman.
* **Surat Jalan** — MUATAN G1-E (`shipment_load_service`): satu baris = satu nomor SJ (kunci `load_key`), ringkasan
  `summarize` (kepala = dokumen terawal, tahap muatan, roll per barang) + "Pengiriman ke-n" pesanan itu — sama dengan
  cetakan SJ, Rekap Pengiriman, dan daftar SJ di rincian pesanan. Harga = harga satuan baris pesanan untuk barang itu
  (lebih dari satu harga → `None` + "beberapa harga", tidak ditebak); nilai tagihan = Σ baris jadwal tagihan `shipment`
  yang `shipment_ids`-nya beririsan dengan muatan (cadangan `source_id == shipment_no`).
* **Denda / Kasus** — `penalties` / `finance_cases` pelanggan itu (pola daftar sumbernya), berhalaman.

**Cakupan pesanan (R5; keputusan pemilik M2, O1-6)** — SATU aturan untuk Pesanan, Surat Jalan, dan jadwal tagihan
(`routers/customer_balances.py`): pengguna berkakupan sendiri (`data_scope` ≠ semua) melihat pesanan miliknya
(`sales_ownership.owner_clause`: pembuat, `sales_id`, anggota tim — co-sales ikut melihat) DITAMBAH pesanan yang
penanggung jawab tagihnya dia (`penanggung_tagih.Penilai`: pemilik pesanan nonaktif → sales pelanggan sekarang).

**Nominal (R1–R3)** — angka dikirim apa adanya; middleware redaktor G3-C menyamarkannya per kelompok
(`nominal_registry.JALUR` → jenis `kartu_pesanan` / `kartu_piutang`). K-18 per kolom: harga pesanan di SJ hanya untuk
`order.view`, nilai tagihan SJ hanya untuk `payment_plan.view`; tanpa izin itu kolomnya berisi penanda redaktor
`"••••"` (bukan `None`, bukan kolom hilang — 12-NM-07).

"Terbuka" = satu fungsi per daftar (pasangan kueri Mongo + predikat Python, diuji sama).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import nominal_registry as nreg
from core_utils import safe_doc, strip_cost_fields
from db import db
from dependencies import has_permission
from pagination import build_search, envelope, fetch_page, merge_query
from services.cari_dokumen import saring_cari
from services import shipment_load_service as sls
from services.customer_service import DEAD_STATUSES, _order_grand_total, _order_paid

Izin = Tuple[str, str]

#: Daftar kartu pelanggan → izin (salah satu cukup). Bagian kartu (`party_card.CUSTOMER_SECTIONS`) memakai pasangan sama.
CUSTOMER_LISTS: Dict[str, Sequence[Izin]] = {
    "orders": (("order", "view"),),
    "shipments": (("order", "view"), ("wms", "view")),
    "penalties": (("penalty", "view"),),
    "cases": (("finance_case", "view"),),
    # G5-C (S15) — isi yang dulu hanya ada di layar lain (`services/rincian_pelanggan.py`)
    "products": (("order", "view"),),
    "invoices": (("order", "view"),),
    "prices": (("pricelist", "view"), ("price_approval", "view")),
    "returns": (("sales_return", "view"),),
    "visits": (("customer", "view"),),
}
#: Baris barang paling banyak per dokumen di baris kartu; sisanya lewat pratinjau ("+n barang lagi").
MAKS_BARANG = 20
#: Status pesanan yang barangnya sudah keluar seluruhnya (pesanan lunas berstatus ini = selesai).
TERKIRIM = ("shipped", "dispatched", "delivered", "done", "completed")
#: Nota denda yang masih berjalan (terbit / disesuaikan); lunas, dihapus, draf = bukan terbuka.
DENDA_TERBUKA = ("issued", "adjusted")
PERAN_TAGIH_LABEL = {"penanggung_jawab": "Penanggung jawab tagih", "co_sales": "Co-sales (melihat)"}
BEBERAPA_HARGA = "beberapa harga"


# ─── "Terbuka" ─────────────────────────────────────────────────────────────────────────────────────────────────────
def kueri_terbuka_pesanan() -> Dict[str, Any]:
    """Pesanan hidup DAN (belum lunas ATAU belum terkirim seluruhnya)."""
    return {"$and": [{"status": {"$nin": sorted(DEAD_STATUSES)}},
                     {"$or": [{"payment_status": {"$ne": "paid"}}, {"status": {"$nin": list(TERKIRIM)}}]}]}


def terbuka_pesanan(o: Dict[str, Any]) -> bool:
    st = str(o.get("status") or "")
    return st not in DEAD_STATUSES and (o.get("payment_status") != "paid" or st not in TERKIRIM)


def kueri_terbuka_denda() -> Dict[str, Any]:
    return {"status": {"$in": list(DENDA_TERBUKA)}}


def terbuka_denda(p: Dict[str, Any]) -> bool:
    return str(p.get("status") or "") in DENDA_TERBUKA


def kueri_terbuka_kasus() -> Dict[str, Any]:
    from services.finance_case_service import OPEN_STATUSES
    return {"status": {"$in": list(OPEN_STATUSES)}}


def terbuka_kasus(c: Dict[str, Any]) -> bool:
    from services.finance_case_service import OPEN_STATUSES
    return str(c.get("status") or "") in OPEN_STATUSES


# ─── Cakupan pesanan (R5) ──────────────────────────────────────────────────────────────────────────────────────────
class Lingkup:
    """Cakupan pesanan pelanggan untuk pengguna berkakupan sendiri: klausa Mongo + penilai peran tagih per baris."""

    def __init__(self, clause: Dict[str, Any], ids: List[str], penilai: Any):
        self.clause = clause
        self.ids = ids
        self.penilai = penilai

    async def peran(self, orders: List[Dict[str, Any]]) -> Dict[str, str]:
        await self.penilai.muat(orders)
        return {o["id"]: self.penilai.peran(o, self.ids) for o in orders if o.get("id")}


async def lingkup_pesanan(actor: Dict[str, Any], customer: Dict[str, Any]) -> Optional[Lingkup]:
    """`None` = cakupan "semua" (tanpa saringan pemilik). Selain itu klausa: milik pelaku (`owner_clause`) ATAU pesanan
    pelanggan ini yang penanggung jawab tagihnya pelaku (pemilik nonaktif → sales pelanggan sekarang, O1-6)."""
    from services import penanggung_tagih as ptg
    from services import sales_ownership as so
    from services.data_scope import owner_ids_now, own_scoped
    if not own_scoped(actor):
        return None
    uid = str((actor or {}).get("id") or "")
    ids = [i for i in (owner_ids_now(actor) or [uid]) if i]
    base = so.owner_clause(actor)
    penilai = ptg.Penilai({customer["id"]: customer})
    tambah: List[str] = []
    if ids and (customer.get("assigned_sales_id") or "") in ids:
        calon = [o async for o in db.sales_orders.find(
            {"customer_id": customer["id"], "order_type": {"$ne": "sample"}},
            {"_id": 0, "id": 1, "customer_id": 1, "sales_team": 1, "sales_id": 1, "created_by": 1})]
        calon = [o for o in calon if not so.owns(o, actor)]
        if calon:
            await penilai.muat(calon)
            tambah = [o["id"] for o in calon if penilai.penanggung_jawab(o) in ids]
    ors = list(base.get("$or") or [])
    if tambah:
        ors.append({"id": {"$in": tambah}})
    clause = {"$or": ors} if ors else base
    return Lingkup(clause, ids, penilai)


async def kueri_pesanan(actor: Dict[str, Any], customer: Dict[str, Any], ctx: Any, entity_id: Optional[str],
                        state: str) -> Tuple[Dict[str, Any], Optional[Lingkup]]:
    """Kueri pesanan kartu (tanpa sample): PT (`resolve_list_scope`) + cakupan R5 + pagar lini + "Terbuka"."""
    from entity_scope import resolve_list_scope
    from services import line_scope
    q: Dict[str, Any] = resolve_list_scope("sales_orders", {"customer_id": customer["id"],
                                                            "order_type": {"$ne": "sample"}}, ctx, entity_id or None)
    lingkup = await lingkup_pesanan(actor, customer)
    if lingkup is not None:
        q = merge_query(q, lingkup.clause)
    q = line_scope.narrow(q, actor, "", field=line_scope.LINES_FIELD)
    if state == "open":
        q = merge_query(q, kueri_terbuka_pesanan())
    return q, lingkup


# ─── Pesanan ───────────────────────────────────────────────────────────────────────────────────────────────────────
def _num(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _tim(o: Dict[str, Any]) -> List[Dict[str, Any]]:
    team = [m for m in (o.get("sales_team") or []) if isinstance(m, dict) and (m.get("sales_id") or m.get("name"))]
    if not team:
        return [{"name": o.get("sales_name") or "", "role": "pic", "split_pct": 100.0}] if o.get("sales_name") else []
    return [{"name": m.get("name") or m.get("user_name") or "", "role": m.get("role") or "member",
             "split_pct": round(_num(m.get("split_pct")), 2)} for m in team]


def _baris_barang(it: Dict[str, Any], terkirim: Dict[str, Tuple[float, str]]) -> Dict[str, Any]:
    sub = it.get("subtotal", it.get("line_total"))
    if sub is None:
        sub = round(_num(it.get("price")) * _num(it.get("quantity")), 2)
    sq = terkirim.get(it.get("product_id") or "")
    return {"product_id": it.get("product_id", ""), "product_name": it.get("product_name", ""), "sku": it.get("sku", ""),
            "quantity": it.get("quantity"), "unit": it.get("unit", ""), "price": it.get("price"),
            "discount_percent": it.get("discount_percent"), "discount_amount": it.get("discount_amount"),
            "subtotal": sub, "shipped_qty": round(sq[0], 2) if sq else 0.0,
            "shipped_unit": sq[1] if sq else (it.get("unit") or "")}


async def _terkirim_per_barang(order_ids: List[str]) -> Dict[str, Dict[str, Tuple[float, str]]]:
    """Σ qty surat jalan aktif per (pesanan, barang) — SATU agregasi untuk satu halaman."""
    out: Dict[str, Dict[str, Tuple[float, str]]] = {}
    if not order_ids:
        return out
    async for g in db.shipments.aggregate([
            {"$match": {"order_id": {"$in": order_ids}, "status": {"$nin": list(sls.INACTIVE)}}},
            {"$group": {"_id": {"o": "$order_id", "p": "$product_id"}, "qty": {"$sum": "$qty"},
                        "unit": {"$first": "$unit"}}}]):
        k = g.get("_id") or {}
        out.setdefault(k.get("o") or "", {})[k.get("p") or ""] = (_num(g.get("qty")), g.get("unit") or "")
    return out


async def daftar_pesanan(actor: Dict[str, Any], customer: Dict[str, Any], ctx: Any, *, entity_id: Optional[str],
                         state: str, page: int, page_size: int, q: str) -> Dict[str, Any]:
    query, lingkup = await kueri_pesanan(actor, customer, ctx, entity_id, state)
    if q:   # R8 — nomor, SKU, nama barang; tidak pernah kolom harga
        query = await saring_cari("sales_orders", query, q, ["number", "items.sku", "items.product_name"])
    docs, total = await fetch_page(db.sales_orders, query, page, page_size)
    terkirim = await _terkirim_per_barang([o["id"] for o in docs if o.get("id")])
    peran = await lingkup.peran(docs) if lingkup is not None and docs else {}
    rows = []
    for o in docs:
        grand = _order_grand_total(o)
        paid = round(_order_paid(o), 2)
        items = [it for it in (o.get("items") or []) if isinstance(it, dict)]
        rows.append({
            "id": o.get("id"), "number": o.get("number", ""), "entity_id": o.get("entity_id", ""),
            "created_at": o.get("created_at", ""), "sales_name": o.get("sales_name", ""), "team": _tim(o),
            "status": o.get("status", ""), "payment_status": o.get("payment_status", ""),
            "grand_total": grand, "paid": paid, "outstanding": 0.0 if o.get("status") in DEAD_STATUSES
            else round(max(grand - paid, 0.0), 2),   # G1-C — pesanan yang tidak jadi tidak bersisa
            "is_open": terbuka_pesanan(o), "peran_tagih": peran.get(o.get("id"), "") if lingkup is not None else "",
            "items": [_baris_barang(it, terkirim.get(o.get("id") or "", {})) for it in items[:MAKS_BARANG]],
            "items_more": max(len(items) - MAKS_BARANG, 0),
        })
    return envelope(strip_cost_fields(rows, actor.get("role")), total, page, page_size)


# ─── Surat Jalan (muatan G1-E) ─────────────────────────────────────────────────────────────────────────────────────
#: Kunci muatan di agregasi = `shipment_load_service.load_key` (PT, `shipment_no` → `batch_id` → `id`; teks kosong = tidak ada).
_KUNCI_MUATAN = {"$cond": [{"$eq": [{"$ifNull": ["$shipment_no", ""]}, ""]},
                           {"$cond": [{"$eq": [{"$ifNull": ["$batch_id", ""]}, ""]}, "$id", "$batch_id"]},
                           "$shipment_no"]}
_PROYEKSI_SJ = {"_id": 0, "id": 1, "entity_id": 1, "shipment_no": 1, "batch_id": 1, "created_at": 1, "created_by": 1,
                "order_id": 1, "order_number": 1, "product_id": 1, "product_name": 1, "sku": 1, "qty": 1, "unit": 1,
                "qty_rolls": 1, "rolls.roll_id": 1, "is_partial": 1, "status": 1, "warehouse_id": 1,
                "warehouse_name": 1, "logistics_id": 1, "logistics_number": 1, "logistics_status": 1}


def _harga_per_barang(order: Dict[str, Any]) -> Dict[str, Tuple[Any, str]]:
    """Harga satuan pesanan per barang: satu harga → harga itu; lebih dari satu → (None, "beberapa harga")."""
    seen: Dict[str, set] = {}
    for it in order.get("items") or []:
        if isinstance(it, dict) and it.get("product_id"):
            seen.setdefault(it["product_id"], set()).add(it.get("price"))
    return {pid: ((next(iter(v)), "") if len(v) == 1 else (None, BEBERAPA_HARGA)) for pid, v in seen.items()}


def _nilai_tagihan_sj(rows: List[Dict[str, Any]], shipment_ids: List[str], shipment_no: str) -> float:
    ids = set(shipment_ids)
    tot = 0.0
    for r in rows:
        if r.get("kind") != "shipment":
            continue
        if ids & set(r.get("shipment_ids") or []) or (shipment_no and r.get("source_id") == shipment_no):
            tot += _num(r.get("amount"))
    return round(tot, 2)


async def daftar_sj(actor: Dict[str, Any], customer: Dict[str, Any], ctx: Any, *, entity_id: Optional[str], state: str,
                    page: int, page_size: int, q: str) -> Dict[str, Any]:
    """Jumlah kueri tetap berapa pun banyak pesanannya: (1) id pesanan, (2) satu agregasi muatan berhalaman, (3) dokumen
    SJ pesanan di halaman (ringkasan + urutan ke-n), (4) harga pesanan (`order.view` / `payment_plan.view`), (5) satu
    `lines_for_orders` (`payment_plan.view`)."""
    query, _lingkup = await kueri_pesanan(actor, customer, ctx, entity_id, state)
    oids = [o["id"] async for o in db.sales_orders.find(query, {"_id": 0, "id": 1}) if o.get("id")]
    if not oids:
        return envelope([], 0, page, page_size)
    match: Dict[str, Any] = {"order_id": {"$in": oids}}
    if q:   # R8 — nomor SJ, nomor pesanan, SKU, nama barang
        match = await saring_cari("shipments", match, q, ["shipment_no", "order_number", "sku", "product_name"])
    res = [r async for r in db.shipments.aggregate([
        {"$match": match},
        {"$group": {"_id": {"e": {"$ifNull": ["$entity_id", ""]}, "k": _KUNCI_MUATAN},
                    "head_at": {"$min": "$created_at"}, "order_id": {"$first": "$order_id"}}},
        {"$sort": {"head_at": -1, "_id.k": -1}},
        {"$facet": {"page": [{"$skip": (page - 1) * page_size}, {"$limit": page_size}], "total": [{"$count": "n"}]}},
    ])]
    facet = res[0] if res else {}
    total = int(((facet.get("total") or [{}])[0] or {}).get("n") or 0)
    halaman = facet.get("page") or []
    if not halaman:
        return envelope([], total, page, page_size)
    page_orders = list(dict.fromkeys(g.get("order_id") or "" for g in halaman))
    docs = await db.shipments.find({"order_id": {"$in": page_orders}}, _PROYEKSI_SJ).to_list(None)
    groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for g in sls.group_docs(docs):
        groups[sls.load_key(sls.head_of(g))] = g
    urut: Dict[Tuple[str, str], int] = {}
    per_order: Dict[str, List[Dict[str, Any]]] = {}
    for g in groups.values():
        h = sls.head_of(g)
        per_order.setdefault(h.get("order_id") or "", []).append(h)
    for heads in per_order.values():
        for i, h in enumerate(sorted(heads, key=lambda d: (str(d.get("created_at") or ""), str(d.get("id") or ""))), 1):
            urut[sls.load_key(h)] = i

    lihat_harga = await has_permission(actor, "order", "view")
    lihat_tagihan = await has_permission(actor, "payment_plan", "view")
    orders: Dict[str, Dict[str, Any]] = {}
    if lihat_harga or lihat_tagihan:
        orders = {o["id"]: o async for o in db.sales_orders.find({"id": {"$in": page_orders}}, {"_id": 0})}
    tagihan: Dict[str, Dict[str, Any]] = {}
    if lihat_tagihan and orders:
        from services import billing_schedule_service as bss
        tagihan = await bss.lines_for_orders(list(orders.values()), {customer["id"]: customer})
    rows = []
    for g in halaman:
        k = ((g.get("_id") or {}).get("e") or "", (g.get("_id") or {}).get("k") or "")
        docs_g = groups.get(k) or []
        if not docs_g:
            continue
        s = sls.summarize(docs_g, seq=urut.get(k))
        oid = s.get("order_id") or ""
        harga = _harga_per_barang(orders.get(oid) or {}) if lihat_harga else {}
        items = []
        for p in s.get("products") or []:
            pr, note = harga.get(p.get("product_id") or "", (None, "")) if lihat_harga else (nreg.MASK, "")
            items.append({"product_id": p.get("product_id", ""), "product_name": p.get("product_name", ""),
                          "sku": p.get("sku", ""), "qty": p.get("qty"), "unit": p.get("unit", ""),
                          "rolls": p.get("rolls"), "price": pr, "price_note": note})
        billed = (_nilai_tagihan_sj((tagihan.get(oid) or {}).get("rows") or [], s["shipment_ids"], s["shipment_no"])
                  if lihat_tagihan else nreg.MASK)
        rows.append({
            "key": f"{k[0]}|{k[1]}", "head_id": s["head_id"], "entity_id": s.get("entity_id", ""),
            "shipment_no": s.get("shipment_no", ""), "seq": s.get("seq"), "date": s.get("created_at", ""),
            "order_id": oid, "order_number": s.get("order_number", ""), "warehouse_name": s.get("warehouse_name", ""),
            "status": s.get("status", ""), "stage": s.get("stage", ""), "stage_label": s.get("stage_label", ""),
            "shipment_ids": s.get("shipment_ids") or [], "qty_rolls": s.get("qty_rolls"), "qty_text": s.get("qty_text"),
            "billed_amount": billed, "items": items[:MAKS_BARANG], "items_more": max(len(items) - MAKS_BARANG, 0),
        })
    return envelope(rows, total, page, page_size)


# ─── Denda & Kasus ─────────────────────────────────────────────────────────────────────────────────────────────────
async def daftar_denda(customer: Dict[str, Any], ctx: Any, *, entity_id: Optional[str], state: str, page: int,
                       page_size: int, q: str) -> Dict[str, Any]:
    from entity_scope import scope_value
    flt: Dict[str, Any] = {"customer_id": customer["id"], "entity_id": scope_value(ctx, entity_id or None)}
    if state == "open":
        flt.update(kueri_terbuka_denda())
    if q:
        flt = merge_query(flt, build_search(q, ["number", "doc_number"]))
    rows, total = await fetch_page(db.penalties, flt, page, page_size)
    return envelope([safe_doc(r) for r in rows], total, page, page_size)


async def daftar_kasus(customer: Dict[str, Any], ctx: Any, *, entity_id: Optional[str], state: str, page: int,
                       page_size: int, q: str) -> Dict[str, Any]:
    from entity_scope import resolve_scope_ids
    from services import finance_case_service as fcs
    ids = resolve_scope_ids(ctx, entity_id or None)
    flt: Dict[str, Any] = {**fcs._scope_q(ids), "customer_id": customer["id"]}   # noqa: SLF001 — pola daftar kasus
    if state == "open":
        flt.update(kueri_terbuka_kasus())
    if q:
        flt = merge_query(flt, build_search(q, ["number"]))
    rows, total = await fetch_page(db[fcs.COLL], flt, page, page_size)
    pol = await fcs.policy(ids[0] if ids else "")
    return envelope([await fcs._enrich(r, pol) for r in rows], total, page, page_size)   # noqa: SLF001


PEMBANGUN = {"orders": daftar_pesanan, "shipments": daftar_sj}
PEMBANGUN_PELANGGAN = {"penalties": daftar_denda, "cases": daftar_kasus}
