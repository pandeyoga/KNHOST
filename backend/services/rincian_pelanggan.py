"""G5-C (S15) — isi rincian pelanggan yang sama untuk komputer dan HP: ringkasan belanja dan daftar yang dulu hanya ada di
layar lain (barang yang sering dibeli, faktur, harga khusus, retur, kunjungan).

Dibaca lewat pintu kartu yang sudah ada (`routers/customer_card_lists.py`, `GET /customers/{id}/card/{daftar}`), jadi pagar
pelanggan, PT, dan izin per daftar diperiksa di satu tempat. Pesanan yang ikut dihitung = pesanan yang memang terlihat oleh
pembacanya (`party_card_lists.kueri_pesanan`): angka ringkasan tidak pernah memuat pesanan yang tidak ada di daftarnya.

Angka belanja memakai definisi Pesanan (`definisi_penjualan`): tanpa PPN, tanpa pesanan batal, draf, dan sample. Tagihan dan
jatuh tempo memakai jadwal tagihan (`billing_schedule_service`), sama dengan bagian Tagihan & Jadwal.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional

from core_utils import safe_doc
from db import db
from dependencies import has_permission
from pagination import build_search, envelope, fetch_page, merge_query
from services import definisi_penjualan as penjualan
from services import party_card_lists as pcl
from services.book_date import tanggal_buku
from services.customer_service import DEAD_STATUSES

BULAN = ("Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des")
#: Pesanan yang sudah (sebagian) dikirim: Faktur Komersialnya sudah terbit.
BERFAKTUR = ("partially_shipped", "shipped", "dispatched", "delivered", "done", "completed")
BARANG_RINGKAS = 5


def dua_belas_bulan(hari_ini: str, mundur: int = 0) -> List[str]:
    """Dua belas `YYYY-MM` yang berakhir di bulan `hari_ini` (`mundur` 12 = dua belas bulan sebelumnya)."""
    t = date.fromisoformat(hari_ini[:10])
    akhir = t.year * 12 + t.month - 1 - mundur
    return [f"{i // 12:04d}-{i % 12 + 1:02d}" for i in range(akhir - 11, akhir + 1)]


# ── Barang yang sering dibeli ───────────────────────────────────────────────────────────────────────────────────────
async def _barang(cakupan: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Barang yang pernah dibeli toko ini, paling sering dulu: berapa pesanan, berapa banyak, kapan dan berapa harga
    terakhirnya. Barang yang sudah tidak dijual tetap terlihat, hanya tidak bisa dipesan lagi (`bisa_dipesan`)."""
    per: Dict[str, Dict[str, Any]] = {}
    async for o in db.sales_orders.find({"$and": [cakupan, penjualan.saring_pesanan()]},
                                        {"_id": 0, "items": 1, "created_at": 1}).sort("created_at", 1):
        dihitung = set()
        for it in o.get("items") or []:
            pid = it.get("product_id")
            if not pid or it.get("is_sample"):
                continue
            b = per.setdefault(pid, {"product_id": pid, "kali": 0, "jumlah": 0.0, "satuan": ""})
            if pid not in dihitung:
                b["kali"] += 1
                dihitung.add(pid)
            b["jumlah"] += float(it.get("base_quantity") or it.get("quantity") or 0)
            # urutan pesanan naik: baris terakhir yang tersisa = pembelian terakhir
            b.update(product_name=it.get("product_name") or "", sku=it.get("sku") or "",
                     satuan=it.get("base_unit") or it.get("unit") or "", terakhir=o.get("created_at") or "",
                     harga_terakhir=it.get("price"), satuan_terakhir=it.get("unit") or "",
                     jumlah_terakhir=it.get("quantity"))
    produk = {p["id"]: p async for p in db.products.find(
        {"id": {"$in": list(per)}}, {"_id": 0, "id": 1, "name": 1, "sku": 1, "status": 1, "superseded_by": 1})}
    for pid, b in per.items():
        p = produk.get(pid) or {}
        b["jumlah"] = round(b["jumlah"], 2)
        b["product_name"], b["sku"] = p.get("name") or b["product_name"], p.get("sku") or b["sku"]
        b["bisa_dipesan"] = bool(p) and p.get("status") != "inactive" and not p.get("superseded_by")
    return sorted(per.values(), key=lambda b: (-b["kali"], -b["jumlah"], b["product_name"]))


# ── Ringkasan ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def _jatuh_tempo(actor: Dict[str, Any], customer: Dict[str, Any], ctx: Any, entity_id: Optional[str],
                       hari_ini: str) -> Dict[str, Any]:
    """Tagihan yang belum lunas: yang sudah lewat tempo dan yang paling dekat jatuh temponya. Pesanannya sama dengan bagian
    Tagihan & Jadwal (`GET /customers/{id}/billing-schedule`), jadi sample yang ditagih ikut."""
    from entity_scope import resolve_list_scope
    from services import billing_schedule_service as bss
    q = resolve_list_scope("sales_orders", {"customer_id": customer["id"], "status": {"$nin": sorted(DEAD_STATUSES)},
                                            "payment_status": {"$ne": "paid"}}, ctx, entity_id or None)
    lingkup = await pcl.lingkup_pesanan(actor, customer)
    if lingkup is not None:
        q = {"$and": [q, lingkup.clause]}
    orders = [o async for o in db.sales_orders.find(q, {"_id": 0})]
    per = await bss.lines_for_orders(orders, {customer["id"]: customer}) if orders else {}
    rows = [r for v in per.values() for r in v["rows"] if r["outstanding"] > 0.0049]
    lewat = [r for r in rows if r.get("due_date") and r["due_date"] < hari_ini]
    nanti = sorted({r["due_date"] for r in rows if r.get("due_date") and r["due_date"] >= hari_ini})
    berikut = nanti[0] if nanti else ""
    return {"belum_lunas": round(sum(r["outstanding"] for r in rows), 2),
            "lewat": round(sum(r["outstanding"] for r in lewat), 2),
            "lewat_sejak": min((r["due_date"] for r in lewat), default=""),
            "berikutnya": berikut,
            "berikutnya_jumlah": round(sum(r["outstanding"] for r in rows if r.get("due_date") == berikut), 2) if berikut else 0.0}


async def ringkasan(actor: Dict[str, Any], customer: Dict[str, Any], ctx: Any, *,
                    entity_id: Optional[str]) -> Dict[str, Any]:
    hari_ini = tanggal_buku()
    out: Dict[str, Any] = {"customer_id": customer["id"], "belanja": None, "tagihan": None, "barang": []}
    cakupan, _ = await pcl.kueri_pesanan(actor, customer, ctx, entity_id, "all")
    if await has_permission(actor, "order", "view"):
        bulan = await penjualan.nilai_per_bulan(cakupan, dua_belas_bulan(hari_ini, 12) + dua_belas_bulan(hari_ini))
        lalu, kini = bulan[:12], bulan[12:]
        akhir = await db.sales_orders.find({"$and": [cakupan, penjualan.saring_pesanan()]},
                                           {"_id": 0, "id": 1, "number": 1, "created_at": 1}).sort("created_at", -1).to_list(1)
        semua = await penjualan.total_pesanan(cakupan)
        for b in kini:
            b["label"] = f"{BULAN[int(b['bulan'][5:]) - 1]} {b['bulan'][:4]}"
        nilai, jumlah = round(sum(b["nilai"] for b in kini), 2), sum(b["jumlah"] for b in kini)
        out["belanja"] = {
            "bulan": kini, "nilai": nilai, "jumlah": jumlah, "nilai_sebelumnya": round(sum(b["nilai"] for b in lalu), 2),
            "rata_rata": round(nilai / jumlah, 2) if jumlah else 0.0, "jumlah_semua": semua["jumlah"], "nilai_semua": semua["nilai"],
            "terakhir": {"id": akhir[0]["id"], "number": akhir[0].get("number", ""), "tanggal": akhir[0].get("created_at", ""),
                         "hari": (date.fromisoformat(hari_ini) - date.fromisoformat(tanggal_buku(akhir[0]["created_at"]))).days}
            if akhir and akhir[0].get("created_at") else None,
            "keterangan": penjualan.KETERANGAN[penjualan.PESANAN]}
        barang = await _barang(cakupan)
        out["barang"], out["barang_semua"] = barang[:BARANG_RINGKAS], len(barang)
    if await has_permission(actor, "payment_plan", "view"):
        out["tagihan"] = await _jatuh_tempo(actor, customer, ctx, entity_id, hari_ini)
    return out


# ── Daftar ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def _halaman(rows: List[Dict[str, Any]], page: int, page_size: int) -> Dict[str, Any]:
    mulai = (page - 1) * page_size
    return envelope(rows[mulai:mulai + page_size], len(rows), page, page_size)


async def daftar_barang(actor: Dict[str, Any], customer: Dict[str, Any], ctx: Any, *, entity_id: Optional[str],
                        state: str, page: int, page_size: int, q: str) -> Dict[str, Any]:
    cakupan, _ = await pcl.kueri_pesanan(actor, customer, ctx, entity_id, "all")
    rows = await _barang(cakupan)
    if q:
        rows = [r for r in rows if q.lower() in f"{r['product_name']} {r['sku']}".lower()]
    return _halaman(rows, page, page_size)


async def daftar_faktur(actor: Dict[str, Any], customer: Dict[str, Any], ctx: Any, *, entity_id: Optional[str],
                        state: str, page: int, page_size: int, q: str) -> Dict[str, Any]:
    """Faktur Komersial = satu per pesanan yang barangnya sudah dikirim; faktur pajaknya di baris yang sama."""
    from services import billing_schedule_service as bss
    cakupan, _ = await pcl.kueri_pesanan(actor, customer, ctx, entity_id, "all")
    query = merge_query(cakupan, {"status": {"$in": list(BERFAKTUR)}})
    if state == "open":
        query = merge_query(query, {"payment_status": {"$ne": "paid"}})
    if q:
        query = merge_query(query, build_search(q, ["number", "items.sku", "items.product_name"]))
    orders, total = await fetch_page(db.sales_orders, query, page, page_size)
    pajak: Dict[str, List[Dict[str, Any]]] = {}
    if await has_permission(actor, "tax_invoice", "view"):
        async for f in db.tax_invoices.find({"order_id": {"$in": [o["id"] for o in orders]}},
                                            {"_id": 0, "id": 1, "order_id": 1, "number": 1, "nsfp": 1, "status": 1,
                                             "faktur_date": 1}).sort("created_at", 1):
            pajak.setdefault(f["order_id"], []).append({k: f.get(k, "") for k in ("id", "number", "nsfp", "status", "faktur_date")})
    jadwal = (await bss.lines_for_orders(orders, {customer["id"]: customer})
              if orders and await has_permission(actor, "payment_plan", "view") else {})
    rows = []
    for o in orders:
        total_, bayar = pcl._order_grand_total(o), round(pcl._order_paid(o), 2)   # noqa: SLF001 — nilai tagihan kartu
        buka = [r["due_date"] for r in (jadwal.get(o["id"]) or {}).get("rows") or [] if r["outstanding"] > 0.0049 and r.get("due_date")]
        rows.append({"id": o["id"], "number": o.get("number", ""), "entity_id": o.get("entity_id", ""),
                     "created_at": o.get("created_at", ""), "status": o.get("status", ""),
                     "payment_status": o.get("payment_status", ""), "grand_total": total_, "paid": bayar,
                     "outstanding": round(max(total_ - bayar, 0.0), 2), "due_date": min(buka, default=""),
                     "faktur_pajak": pajak.get(o["id"], [])})
    return envelope(rows, total, page, page_size)


async def daftar_harga(actor: Dict[str, Any], customer: Dict[str, Any], ctx: Any, *, entity_id: Optional[str],
                       state: str, page: int, page_size: int, q: str) -> Dict[str, Any]:
    """Harga langganan toko (daftar harga per pelanggan) dan harga khusus yang pernah diajukan, yang berlaku dulu."""
    from entity_scope import resolve_list_scope
    from services import customer_price_service as cps
    from services import pemilik_dokumen
    from services import price_approval_service as pas
    rows: List[Dict[str, Any]] = []
    if await has_permission(actor, "pricelist", "view"):
        lingkup = resolve_list_scope("customer_prices", {}, ctx, entity_id or None)
        for r in await cps.list_records(lingkup, customer_id=customer["id"]):
            rows.append({"id": r["id"], "jenis": "Harga langganan", "product_id": r.get("product_id", ""), "sku": r.get("sku", ""),
                         "product_name": r.get("product_name", ""), "price": r.get("sell_price"), "normal_price": None,
                         "unit": r.get("unit") or r.get("base_unit") or "", "min_quantity": r.get("min_quantity") or 0,
                         "valid_from": r.get("valid_from", ""), "valid_until": r.get("valid_until") or r.get("valid_to") or "",
                         "berlaku": bool(r.get("is_current")), "status": r.get("effective_status") or r.get("status", ""),
                         "status_label": r.get("status_label", ""), "entity_id": r.get("entity_id", ""),
                         "created_at": r.get("created_at", "")})
    if await has_permission(actor, "price_approval", "view"):
        query = resolve_list_scope("price_approvals", {"customer_id": customer["id"]}, ctx, entity_id or None)
        query = await pemilik_dokumen.saring("price_approvals", query, actor)
        async for x in db.price_approvals.find(query, {"_id": 0, "attachments": 0}).sort("created_at", -1).limit(300):
            r = pas.decorate(safe_doc(x))
            sekali = r.get("scope") == "order"   # hanya untuk pesanannya sendiri, tidak berlaku untuk pesanan berikutnya
            rows.append({"id": r["id"], "jenis": "Khusus satu pesanan" if sekali else "Harga khusus",
                         "product_id": r.get("product_id", ""), "sku": r.get("sku", ""), "product_name": r.get("product_name", ""),
                         "price": r.get("approved_price") or r.get("requested_price"), "normal_price": r.get("normal_price"),
                         "unit": r.get("unit", ""), "min_quantity": r.get("min_quantity") or 0, "valid_from": r.get("decided_at") or "",
                         "valid_until": r.get("valid_until", ""), "berlaku": not sekali and pas.is_active(r, _kini()),
                         "status": r.get("status", ""), "status_label": r.get("status_label", ""),
                         "entity_id": r.get("entity_id", ""), "created_at": r.get("created_at", "")})
    tanpa_kode = [r["product_id"] for r in rows if r["product_id"] and not (r["sku"] and r["product_name"] and r["unit"])]
    if tanpa_kode:
        produk = {p["id"]: p async for p in db.products.find({"id": {"$in": tanpa_kode}}, {"_id": 0, "id": 1, "name": 1, "sku": 1, "base_unit": 1})}
        for r in rows:
            p = produk.get(r["product_id"]) or {}
            r["sku"], r["product_name"] = r["sku"] or p.get("sku", ""), r["product_name"] or p.get("name", "")
            r["unit"] = r["unit"] or p.get("base_unit", "")
    if state == "open":
        rows = [r for r in rows if r["berlaku"]]
    if q:
        rows = [r for r in rows if q.lower() in f"{r['product_name']} {r['sku']}".lower()]
    rows.sort(key=lambda r: str(r["created_at"] or ""), reverse=True)
    rows.sort(key=lambda r: not r["berlaku"])
    return _halaman(rows, page, page_size)


def _kini() -> str:
    from core_utils import now_iso
    return now_iso()


async def daftar_retur(actor: Dict[str, Any], customer: Dict[str, Any], ctx: Any, *, entity_id: Optional[str],
                       state: str, page: int, page_size: int, q: str) -> Dict[str, Any]:
    """Retur toko ini dengan pagar yang sama dengan layar Retur (retur atas pesanan sendiri, lini produk)."""
    from entity_scope import resolve_list_scope
    from services import line_scope, sales_ownership
    from services.return_compensation_service import sisipkan_perkiraan_nilai
    query = resolve_list_scope("sales_returns", {"customer_id": customer["id"]}, ctx, entity_id or None)
    query = line_scope.narrow(query, actor, "", field=line_scope.LINES_FIELD)
    query = sales_ownership.merge(query, await sales_ownership.return_clause(actor) or {})
    if state == "open":
        from services.return_state import TERMINAL_STATES
        query = merge_query(query, {"status": {"$nin": sorted(TERMINAL_STATES)}})
    if q:
        query = merge_query(query, build_search(q, ["number", "order_number"]))
    docs, total = await fetch_page(db.sales_returns, query, page, page_size)
    docs = await sisipkan_perkiraan_nilai([safe_doc(d) for d in docs])
    return envelope([{
        "id": d["id"], "number": d.get("number", ""), "order_id": d.get("order_id", ""), "order_number": d.get("order_number", ""),
        "entity_id": d.get("entity_id", ""), "created_at": d.get("created_at", ""), "status": d.get("status", ""),
        "return_type": d.get("return_type", ""), "outcome": d.get("outcome", ""),
        "credit_note_amount": d.get("credit_note_amount"), "estimated_value": d.get("estimated_value"),
        "items": [{**{k: it.get(k) for k in ("product_id", "product_name", "sku", "unit")},
                   "quantity": it.get("quantity_returned", it.get("quantity"))}
                  for it in (d.get("items") or [])[:pcl.MAKS_BARANG] if isinstance(it, dict)],
    } for d in docs], total, page, page_size)


async def daftar_kunjungan(actor: Dict[str, Any], customer: Dict[str, Any], ctx: Any, *, entity_id: Optional[str],
                           state: str, page: int, page_size: int, q: str) -> Dict[str, Any]:
    from entity_scope import resolve_list_scope
    from services import kunjungan_service as kj
    from services.data_scope import owner_ids
    query = merge_query(resolve_list_scope("hr_visits", {"customer_id": customer["id"]}, ctx, entity_id or None),
                        await kj.klausa_sales(await owner_ids(actor)))
    if q:
        query = merge_query(query, build_search(q, ["employee_name", "notes"]))
    docs, total = await fetch_page(db.hr_visits, query, page, page_size, sort_field="date", sort_dir=-1)
    return envelope([{k: d.get(k) for k in ("id", "date", "employee_name", "outcome", "notes", "status", "duration_min",
                                            "linked_so_id", "entity_id")} for d in docs], total, page, page_size)


#: Daftar kartu → pembangunnya (tanda tangan sama dengan `party_card_lists.PEMBANGUN`).
PEMBANGUN = {"products": daftar_barang, "invoices": daftar_faktur, "prices": daftar_harga, "returns": daftar_retur,
             "visits": daftar_kunjungan}
