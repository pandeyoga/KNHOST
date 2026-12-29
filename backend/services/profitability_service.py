"""FINANCE — Analisis Profitabilitas / Margin (EPIC P0-2 · R5.6).

G3 D4-FIN-04 (keputusan user) — dua metrik terpisah:
- **Realisasi** (`totals`, `by_*`, `monthly`): barang yang BENAR-BENAR terkirim (surat jalan).
  Pendapatan = porsi nilai pesanan (grand − PPN) sesuai barang keluar, tanggal = tanggal kirim
  (WIB), HPP = snapshot biaya roll saat dispatch. Pesanan lama tanpa surat jalan yang sudah
  shipped/done diakui per pesanan (tanggal kirim/`delivered_at`, HPP WAC — ditandai `legacy`).
- **Estimasi nilai pesanan** (`estimate`): SO yang dihitung belanja (PLG-T7, `saring_belanja`) menurut tanggal pesanan,
  HPP WAC kini. Tidak dicampur dengan realisasi.

PK-41 (RP-08) — nota kredit (bukan nota debit, bukan batal) bertanggal dalam periode MENGURANGI pendapatan sebesar
`net_amount` dan HPP sebesar `cogs_amount` (barang retur yang kembali ke stok) di semua dimensi; jawaban membawa
`totals.credit_notes`, `totals.cogs_returned`, dan `reconciliation` (marjin layar ini → laba kotor Laba-Rugi).

PLG-T8 (KP-2) — dimensi per sales: kunci & label = sales UTAMA (porsi terbesar, `atribusi_sales.sales_utama`) potret
`sales_attribution` pesanan; pesanan tanpa potret → rantai `analytics_facts.attribute_sales` (tim → sales pesanan →
pembuat → pemilik toko PADA TANGGAL pesanan). Nama dari akun pengguna, bukan `sales_name` pesanan.
"""
import asyncio
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from db import db
from core_utils import from_cents, now_iso, to_cents
from services.costing_service import wac_for_product, wac_for_products
from services.customer_activity import saring_belanja
from services.analytics_time import to_wib_date
from services.analytics_facts import attribute_sales, snapshot_attribution
from services.atribusi_sales import pemilik_tanggal_pesanan, sales_utama
from services.muat_data import per_kelompok, peta_dokumen, produk_untuk

EPS = 0.005
#: PK-41 — status nota kredit yang tidak (lagi/belum) mengurangi penjualan: batal, atau menunggu putusan Finance (belum
#: berjurnal, `od_cancel_credit_note`).
CN_SKIP_STATUSES = ("void", "pending_finance")
SHIPPED_STATUSES = ["partially_shipped", "shipped", "done"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
DIMS = ("by_product", "by_category", "by_customer", "by_sales", "by_entity")
BARIS_LAYAR = 500   # G5-D — baris satu dimensi per permintaan layar (±140 KB)
# G5-D — hanya kolom yang dipakai hitungan di bawah; dulu dokumen utuh (±290 MB untuk satu tahun satu PT besar).
KOLOM_PESANAN = {"_id": 0, **{k: 1 for k in (
    "id", "status", "entity_id", "customer_id", "customer_name", "merged_from_customer_id", "created_at", "created_by",
    "delivered_at", "shipped_at", "grand_total", "ppn_amount", "sales_id", "sales_team", "sales_attribution",
    *(f"items.{k}" for k in ("product_id", "product_name", "category", "base_unit", "unit", "base_quantity", "quantity",
                             "line_total", "subtotal", "price", "unit_price", "unit_cost")))}}
#: Dokumen per kelompok (kolomnya ramping): sedikit bolak-balik ke database, memori tetap terbatas.
KELOMPOK = 5000
KOLOM_ISI = [k for k in KOLOM_PESANAN if k != "_id"]
KOLOM_KIRIM = {"_id": 0, **{k: 1 for k in ("id", "order_id", "product_id", "qty", "created_at", "rolls.unit_cost",
                                           "rolls.extended_cost", "rolls.length")}}


def _pct(margin: float, revenue: float) -> Optional[float]:
    return round(margin / revenue * 100, 1) if revenue > EPS else None


def _date_filter(start: Optional[str], end: Optional[str]) -> Dict[str, str]:
    f: Dict[str, str] = {}
    if start:
        f["$gte"] = start[:10] if "T" not in start else start  # G3 V3-DATE-01
    if end:
        f["$lte"] = end if "T" in end else f"{end}T23:59:59.999999"
    return f


def _new_acc(dims: Iterable[str] = DIMS) -> Dict[str, Any]:
    return {**{d: {} for d in dims}, "monthly": {}, "orders": set(),
            "rev": 0.0, "base": 0.0, "landed": 0.0, "qty": 0.0, "qty_by_unit": {}, "cn": 0.0, "cn_cogs": 0.0}


def _bump(bucket: Dict[str, Dict[str, Any]], key: str, name: str, r: Dict[str, Any]) -> None:
    row = bucket.setdefault(key, {"key": key, "name": name, "revenue": 0.0, "cogs_base": 0.0,
                                  "cogs_landed": 0.0, "qty": 0.0, "qty_by_unit": {}, "orders": set()})
    row["revenue"] += r["revenue"]
    row["qty_by_unit"][r["unit"]] = row["qty_by_unit"].get(r["unit"], 0.0) + r["qty"]
    row["cogs_base"] += r["cogs_base"]
    row["cogs_landed"] += r["cogs_landed"]
    row["qty"] += r["qty"]
    if r["oid"]:   # PK-41 — baris nota kredit tidak menambah hitungan pesanan
        row["orders"].add(r["oid"])


#: Kunci dan nama baris per dimensi.
_KUNCI = {"by_product": lambda r: (r["pid"], r["pname"]), "by_category": lambda r: (r["cat"], r["cat"]),
          "by_customer": lambda r: (r["cid"] or r["cust_name"], r["cust_name"]),
          "by_sales": lambda r: (r["sales_key"], r["sales_name"]), "by_entity": lambda r: (r["ent"] or "(none)", r["ent_name"])}


def _add(acc: Dict[str, Any], r: Dict[str, Any]) -> None:
    for d, kunci in _KUNCI.items():
        if d in acc:
            _bump(acc[d], *kunci(r), r)
    mkey = (to_wib_date(r["date"]) or "")[:7]
    m = acc["monthly"].setdefault(mkey, {"revenue": 0.0, "cogs_base": 0.0, "cogs_landed": 0.0})
    m["revenue"] += r["revenue"]
    m["cogs_base"] += r["cogs_base"]
    m["cogs_landed"] += r["cogs_landed"]
    acc["rev"] += r["revenue"]
    acc["base"] += r["cogs_base"]
    acc["landed"] += r["cogs_landed"]
    acc["qty"] += r["qty"]
    acc["qty_by_unit"][r["unit"]] = acc["qty_by_unit"].get(r["unit"], 0.0) + r["qty"]
    if r["oid"]:
        acc["orders"].add(r["oid"])
    acc["cn"] += r.get("cn", 0.0)
    acc["cn_cogs"] += r.get("cn_cogs", 0.0)


def _finalize(bucket: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for row in bucket.values():
        rev, cb, cl = round(row["revenue"], 2), round(row["cogs_base"], 2), round(row["cogs_landed"], 2)
        cogs = round(cb + cl, 2)
        margin = round(rev - cogs, 2)
        out.append({"key": row["key"], "name": row["name"], "revenue": rev, "cogs_base": cb,
                    "cogs_landed": cl, "cogs": cogs, "landed_included": cl > EPS, "margin": margin,
                    "margin_pct": _pct(margin, rev), "qty": round(row["qty"], 2),
                    "qty_by_unit": {u: round(q, 2) for u, q in row["qty_by_unit"].items()},
                    "orders": len(row["orders"])})
    out.sort(key=lambda r: r["margin"], reverse=True)
    return out


def _trend(monthly: Dict[str, Dict[str, float]]) -> List[Dict[str, Any]]:
    trend = []
    for mk in sorted(monthly.keys()):
        rev = round(monthly[mk]["revenue"], 2)
        cb, cl = round(monthly[mk]["cogs_base"], 2), round(monthly[mk]["cogs_landed"], 2)
        cg = round(cb + cl, 2)
        mm = int(mk[5:7]) if len(mk) >= 7 and mk[5:7].isdigit() else 0
        trend.append({"month": mk, "label": f"{MONTHS[mm - 1]} {mk[:4]}" if mm else mk,
                      "revenue": rev, "cogs_base": cb, "cogs_landed": cl, "cogs": cg,
                      "margin": round(rev - cg, 2)})
    return trend


def _totals(acc: Dict[str, Any]) -> Dict[str, Any]:
    rev, base, landed = round(acc["rev"], 2), round(acc["base"], 2), round(acc["landed"], 2)
    cogs = round(base + landed, 2)
    gross = round(rev - cogs, 2)
    return {"revenue": rev, "cogs_base": base, "cogs_landed": landed, "cogs": cogs,
            "landed_included": landed > EPS, "margin": gross, "margin_pct": _pct(gross, rev),
            "qty": round(acc["qty"], 2), "orders": len(acc["orders"]),
            # UAT 24 Okt (audit UI 072) — `qty` menjumlah satuan dasar berbeda (yard + kg); tampilan memakai per satuan.
            "qty_by_unit": {u: round(q, 2) for u, q in acc["qty_by_unit"].items()},
            # PK-41 (RP-08) — nota kredit yang SUDAH dikurangkan dari `revenue` / `cogs` di atas
            "credit_notes": round(acc["cn"], 2), "cogs_returned": round(acc["cn_cogs"], 2)}


def _order_net_alloc(o: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[float]]:
    """G3 D4-FIN-03 — pendapatan order = grand_total − ppn_amount dialokasikan proporsional ke baris."""
    lines = [it for it in o.get("items", [])
             if float(it.get("base_quantity") or it.get("quantity") or 0) > 0
             or float(it.get("line_total", it.get("subtotal", 0)) or 0) > 0]
    raw = [float(it.get("line_total", it.get("subtotal", 0)) or 0) for it in lines]
    gt = float(o.get("grand_total") or 0)
    net = round(gt - float(o.get("ppn_amount") or 0), 2) if gt > 0 else round(sum(raw), 2)
    tot_raw = sum(raw)
    alloc = [round(r * net / tot_raw, 2) if tot_raw else 0.0 for r in raw]
    if alloc:
        alloc[-1] = round(alloc[-1] + net - sum(alloc), 2)
    return lines, alloc


class _Ctx:
    def __init__(self, entity_id: Optional[str], dims: Iterable[str] = DIMS):
        self.entity_id = entity_id
        self.dims = tuple(dims)   # G5-D — nama pelanggan/sales/PT hanya dimuat untuk dimensi yang diminta
        self.cmap: Dict[str, Dict[str, Any]] = {}
        self.emap: Dict[str, str] = {}
        self.wac: Dict[str, Tuple[float, float]] = {}
        self.wac_siap: Dict[Tuple[str, str], Dict[str, Any]] = {}   # G5-D — WAC yang sudah dihitung sekaligus
        self.users: Optional[Dict[str, Dict[str, Any]]] = None
        self.pemilik: Dict[str, str] = {}   # PLG-T8 — order_id → pemilik toko pada tanggal pesanan

    async def load(self, orders: List[Dict[str, Any]]) -> None:
        if "by_sales" in self.dims:
            await self._muat_pemilik(orders)
        if "by_sales" in self.dims or "by_customer" in self.dims:
            await self._muat_pelanggan(orders)
        if "by_entity" in self.dims:
            await self._muat_pt(orders)

    async def _muat_pemilik(self, orders: List[Dict[str, Any]]) -> None:
        if self.users is None:
            self.users = {u["id"]: u for u in await db.users.find({}, {"_id": 0, "id": 1, "name": 1, "role": 1})
                          .to_list(None)}
        self.pemilik.update(await pemilik_tanggal_pesanan([o for o in orders if o.get("id") not in self.pemilik]))

    async def _muat_pelanggan(self, orders: List[Dict[str, Any]]) -> None:
        cids = list({o.get("customer_id") for o in orders if o.get("customer_id")} - set(self.cmap))
        if cids:
            for c in await db.customers.find({"id": {"$in": cids}}, {"_id": 0, "id": 1, "name": 1,
                                             "assigned_sales_id": 1, "assigned_sales_name": 1}).to_list(None):
                self.cmap[c["id"]] = c

    async def _muat_pt(self, orders: List[Dict[str, Any]]) -> None:
        eids = list({o.get("entity_id") or self.entity_id for o in orders
                     if (o.get("entity_id") or self.entity_id)} - set(self.emap))
        if eids:
            for e in await db.business_entities.find({"id": {"$in": eids}}, {"_id": 0, "id": 1,
                                                     "short_name": 1, "legal_name": 1}).to_list(None):
                self.emap[e["id"]] = e.get("short_name") or e.get("legal_name") or e["id"]

    async def siapkan_wac(self, orders: List[Dict[str, Any]]) -> None:
        """G5-D — WAC semua barang pesanan-pesanan ini sekaligus per PT (dulu satu kueri roll per barang per PT)."""
        perlu: Dict[str, set] = {}
        for o in orders:
            ent = o.get("entity_id") or self.entity_id or ""
            for it in o.get("items") or []:
                pid = it.get("product_id") or ""
                if pid and (pid, ent) not in self.wac_siap:
                    perlu.setdefault(ent, set()).add(pid)
        for ent, pids in perlu.items():
            for pid, w in (await wac_for_products(list((await produk_untuk(pids)).values()), entity_id=ent or None)).items():
                self.wac_siap[(pid, ent)] = w

    async def wac_split(self, pid: str, ent: Optional[str], it: Dict[str, Any]) -> Tuple[float, float]:
        ck = f"{pid}::{ent or ''}"
        if ck not in self.wac:
            w = self.wac_siap.get((pid, ent or "")) or await wac_for_product(pid, entity_id=ent)
            wac = float(w.get("wac", 0) or 0)
            wb, wl = float(w.get("wac_base", 0) or 0), float(w.get("wac_landed", 0) or 0)
            if wac <= 0:
                wb, wl = float(it.get("unit_cost", 0) or 0), 0.0  # fallback snapshot roll
            elif wb <= 0 and wl <= 0:
                wb = wac
            self.wac[ck] = (wb, wl)
        return self.wac[ck]

    def row(self, o: Dict[str, Any], it: Dict[str, Any], revenue: float, cb: float, cl: float,
            qty: float, date: str) -> Dict[str, Any]:
        ent = o.get("entity_id") or self.entity_id
        cid = o.get("customer_id") or ""
        cust = self.cmap.get(cid, {})
        users = self.users or {}
        sid = sales_utama(snapshot_attribution(o) or attribute_sales(
            o, cust, users, "team_split", self.pemilik.get(o.get("id") or ""))) if "by_sales" in self.dims else ""
        sales_name = ((users.get(sid) or {}).get("name") or sid) if sid else "(Tanpa Sales)"
        pid = it.get("product_id") or ""
        return {"oid": o.get("id"), "ent": ent, "ent_name": self.emap.get(ent or "", ent or "(Tanpa PT)"),
                "cid": cid, "cust_name": o.get("customer_name") or cust.get("name") or "(Tanpa Pelanggan)",
                "sales_key": sid or sales_name, "sales_name": sales_name, "pid": pid,
                "pname": it.get("product_name") or pid,
                "cat": it.get("category") or "(Tanpa Kategori)", "revenue": revenue,
                "cogs_base": cb, "cogs_landed": cl, "qty": qty, "date": date,
                "unit": it.get("base_unit") or it.get("unit") or "meter"}


async def _order_rows(ctx: _Ctx, o: Dict[str, Any], date: str):
    lines, alloc = _order_net_alloc(o)
    for idx, it in enumerate(lines):
        qty = float(it.get("base_quantity") or it.get("quantity") or 0)
        wb, wl = await ctx.wac_split(it.get("product_id") or "", o.get("entity_id") or ctx.entity_id, it)
        yield ctx.row(o, it, alloc[idx], round(wb * qty, 2), round(wl * qty, 2), qty, date)


def _snapshot_lengkap(sh: Dict[str, Any]) -> bool:
    """Semua roll surat jalan membawa biaya saat kirim (HPP tidak perlu cadangan WAC)."""
    snap = sh.get("rolls") or []
    return bool(snap) and all(float(r.get("unit_cost") or 0) > 0 for r in snap)


async def _shipment_row(ctx: _Ctx, o: Dict[str, Any], sh: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    from services import gl_service as gl
    it = gl._order_item_for(o, sh.get("product_id", ""))
    qty = float(sh.get("qty") or 0)
    if not it or qty <= 0:
        return None
    _, alloc = _order_net_alloc(o)
    net = round(sum(alloc), 2)
    revenue = round(net * await gl.porsi_kiriman(o, sh), 2)
    snap = sh.get("rolls") or []
    if _snapshot_lengkap(sh):
        cb = round(sum(float(r.get("extended_cost") or float(r["unit_cost"]) * float(r.get("length") or 0))
                       for r in snap), 2)
        cl = 0.0  # snapshot roll sudah memuat landed cost yang terbebankan saat kirim
    else:
        wb, wl = await ctx.wac_split(it.get("product_id") or "", o.get("entity_id") or ctx.entity_id, it)
        cb, cl = round(wb * qty, 2), round(wl * qty, 2)
    return ctx.row(o, it, revenue, cb, cl, qty, sh.get("created_at") or "")


def _nota_tangguh(ctx: _Ctx, o: Dict[str, Any], cn: Dict[str, Any], kirim: List[Dict[str, Any]], date_f: Dict[str, str]):
    """Baris nota koreksi yang sebagian barangnya belum terkirim, per tanggal pengakuannya di buku besar (`incentive_facts.nota_menurut_buku`)."""
    from services import baris_pesanan
    from services.incentive_facts import nota_menurut_buku
    lines = [ln for ln in cn.get("lines") or [] if ln.get("product_id")] or [{}]
    for tgl, isi in nota_menurut_buku(o, cn, kirim):
        if (date_f.get("$gte") and tgl < date_f["$gte"][:10]) or (date_f.get("$lte") and tgl > date_f["$lte"][:10]):
            continue
        per = isi if isinstance(isi, dict) else {lines[0].get("product_id") or "": isi}
        for pid, nilai in per.items():
            src = next((it for _id, it in baris_pesanan.baris(o, pid)), {}) if pid else {}   # nama dan satuannya; nilainya sudah per baris dari bukunya
            r = ctx.row(o, {"product_id": pid, "product_name": src.get("product_name") or "(Tanpa Produk)", "category": src.get("category") or "",
                            "base_unit": src.get("base_unit") or src.get("unit") or ""}, -nilai, 0.0, 0.0, 0.0, tgl)
            r["oid"] = ""
            r["cn"], r["cn_cogs"] = nilai, 0.0
            yield r


async def _credit_note_rows(ctx: _Ctx, date_f: Dict[str, str], scope: Optional[Dict[str, Any]]):
    """PK-41 (RP-08) — baris NEGATIF per produk untuk nota kredit dalam periode: pendapatan −`net_amount`, HPP
    −`cogs_amount`, qty −jumlah retur; dibagi ke `lines[]` menurut `line_total` (tanpa nilai baris → rata per baris,
    tanpa baris → satu baris tanpa produk). Pelanggan, sales, PT, dan kategori dari pesanan asal."""
    from services import gl_service as gl
    q: Dict[str, Any] = {"status": {"$nin": list(CN_SKIP_STATUSES)}, "kind": {"$ne": "debit_note"},
                         "source": {"$ne": "perubahan_pesanan"},   # G6-B — nilainya sudah ada di pesanan
                         "direction": {"$ne": "increase"}, **(scope or {})}
    if date_f:
        q["created_at"] = date_f
    # PP-09 (PG-730) — nota koreksi yang sebagian barangnya belum terkirim dipotong menurut buku besar: bagiannya bisa jatuh di periode ini
    # walau notanya terbit lebih dulu.
    tangguh = {**q, "source": "amendment", "deferred_net": {"$gt": 0.005}, **({"created_at": {"$lte": date_f["$lte"]}} if "$lte" in date_f else {})}
    if "$lte" not in date_f:
        tangguh.pop("created_at", None)
    notes = [c async for c in db.credit_notes.find({"$and": [q, {"$nor": [{"source": "amendment", "deferred_net": {"$gt": 0.005}}]}]}, {"_id": 0})]
    notes += [c async for c in db.credit_notes.find(tangguh, {"_id": 0})]
    if not notes:
        return
    oids = list({c.get("order_id") for c in notes if c.get("order_id")})
    orders = await peta_dokumen("sales_orders", oids, KOLOM_ISI)
    await ctx.load(list(orders.values()))
    kirim: Dict[str, List[Dict[str, Any]]] = {}
    ids = sorted({c["order_id"] for c in notes if c.get("order_id") and c.get("source") == "amendment" and float(c.get("deferred_net") or 0) > EPS})
    if ids:
        async for sh in db.shipments.find({"order_id": {"$in": ids}, "status": {"$nin": list(gl.SHIPMENT_DEAD)}}, {"_id": 0}):
            kirim.setdefault(sh["order_id"], []).append(sh)
    for cn in notes:
        o = orders.get(cn.get("order_id") or "") or {
            "id": "", "entity_id": cn.get("entity_id"), "customer_id": cn.get("customer_id") or "",
            "customer_name": cn.get("customer_name") or ""}
        if not orders.get(cn.get("order_id") or ""):
            await ctx.load([o])
        net, cogs = to_cents(float(cn.get("net_amount") or 0)), to_cents(float(cn.get("cogs_amount") or 0))
        if net <= 0 and cogs <= 0:
            continue
        if cn.get("source") == "amendment" and float(cn.get("deferred_net") or 0) > EPS and o.get("id"):
            for r in _nota_tangguh(ctx, o, cn, kirim.get(o["id"], []), date_f):
                yield r
            continue
        lines = [ln for ln in cn.get("lines") or [] if ln.get("product_id")] or [{}]
        bobot = [to_cents(float(ln.get("line_total") or 0)) for ln in lines]
        if sum(bobot) <= 0:
            bobot = [1] * len(lines)
        tot = sum(bobot)
        sisa_net, sisa_cogs = net, cogs
        for i, (ln, w) in enumerate(zip(lines, bobot)):
            last = i == len(lines) - 1
            n = sisa_net if last else net * w // tot
            g = sisa_cogs if last else cogs * w // tot
            sisa_net -= n
            sisa_cogs -= g
            src = gl._order_item_for(o, ln.get("product_id", "")) if ln.get("product_id") and o.get("items") else {}
            it = {"product_id": ln.get("product_id") or "", "product_name": ln.get("product_name") or (src or {}).get(
                "product_name") or "(Tanpa Produk)", "category": (src or {}).get("category") or "",
                  "base_unit": ln.get("unit") or (src or {}).get("base_unit") or (src or {}).get("unit") or ""}
            qty = -float(ln.get("quantity") or 0)
            r = ctx.row(o, it, -from_cents(n), -from_cents(g), 0.0, qty, cn.get("created_at") or "")
            r["oid"] = ""   # baris nota kredit tidak menambah hitungan pesanan (atribusi tetap dari pesanan asal)
            r["cn"], r["cn_cogs"] = from_cents(n), from_cents(g)
            yield r


async def _angka_buku(start: Optional[str], end: Optional[str], scope: Optional[Dict[str, Any]]) -> Dict[str, int]:
    """Bagian `_reconciliation` yang datang dari jurnal (sen): laba kotor, penyesuaian persediaan, antar-PT, pendapatan lain."""
    from services import financial_statement_service as fs
    from services.gl_mapping_service import known_codes
    pl = await fs.income_statement(start, end, scope)
    gross_pl = to_cents(float(pl.get("gross_profit") or 0))
    hpp = set(await known_codes("persediaan.hpp", fs.scope_entity(scope)))
    cogs_lines = [ln for sec in pl.get("sections") or [] if sec.get("key") == "cogs" for ln in sec.get("lines") or []]
    lain = -sum(to_cents(float(ln.get("amount") or 0)) for ln in cogs_lines if ln.get("code") not in hpp)
    amap = await fs._accounts_map(scope)   # noqa: SLF001 — bagan akun efektif laporan (pembantu yang sama)
    jq: Dict[str, Any] = {"status": {"$ne": "void"}, "source_type": {"$regex": "^interco_(transaction|return)"},
                          **(scope or {})}
    df: Dict[str, str] = {}
    if start:
        df["$gte"] = fs._day_start(start)
    if end:
        df["$lte"] = fs._day_end(end)
    if df:
        jq["date"] = df
    interco = 0
    async for je in db.journal_entries.find(jq, {"_id": 0, "lines": 1}):
        for ln in je.get("lines") or []:
            code = ln.get("account_code") or ""
            t = (amap.get(code) or {}).get("type") or ""
            sen = to_cents(float(ln.get("credit") or 0)) - to_cents(float(ln.get("debit") or 0))
            if t == "income" or (t == "expense" and code.startswith("5")):
                interco += sen
    # Pelatihan 18 Nov (F17) — pendapatan di luar penjualan barang yang ikut di bagian Pendapatan Laba-Rugi (denda
    # 4-9300, bunga/lain 4-9000, klaim makloon 4-9200, laba pelepasan aset 4-9100 …) tidak pernah ada di layar ini;
    # dulu jatuh ke "Selisih belum dijelaskan" (mis. denda Rp 42.739 di data latihan). Jurnal antar-PT sudah di baris
    # antar-PT, jadi dikecualikan di sini.
    from services.bs_penjualan import kode_pendapatan_penjualan   # BSK — penjualan barang = reguler ∪ Penjualan BS
    jual = await kode_pendapatan_penjualan(fs.scope_entity(scope))   # BSK
    # G5-D — hanya jurnal yang memuat akun pendapatan selain penjualan; jurnal penjualan biasa tidak menyumbang apa pun.
    oq: Dict[str, Any] = {"status": {"$ne": "void"}, "lines": {"$elemMatch": {"account_code": {
        "$regex": "^4", "$nin": sorted(jual)}}}, **(scope or {})}
    if df:
        oq["date"] = df
    lainnya = 0
    async for je in db.journal_entries.find(oq, {"_id": 0, "lines": 1, "source_type": 1}):
        if re.match(r"^interco_(transaction|return)", str(je.get("source_type") or "")):
            continue
        for ln in je.get("lines") or []:
            code = ln.get("account_code") or ""
            if (amap.get(code) or {}).get("type") == "income" and code not in jual:
                lainnya += to_cents(float(ln.get("credit") or 0)) - to_cents(float(ln.get("debit") or 0))
    return {"laba_kotor": gross_pl, "penyesuaian": lain, "interco": interco, "lainnya": lainnya}


async def _reconciliation(start: Optional[str], end: Optional[str], scope: Optional[Dict[str, Any]],
                          margin: float, buku: Optional[Dict[str, int]] = None) -> List[Dict[str, Any]]:
    """PK-41 (RP-08) — pencocokan marjin layar ini ke laba kotor Laba-Rugi periode & cakupan yang sama, berurutan:
    marjin layar → penghapusan/penyesuaian persediaan (akun beban pokok selain HPP, mengurangi) → penjualan antar-PT
    (laba kotor jurnal antar-PT, tidak dihitung layar ini) → pendapatan lain (akun pendapatan selain penjualan barang)
    → selisih belum dijelaskan → laba kotor Laba-Rugi."""
    buku = buku or await _angka_buku(start, end, scope)
    gross_pl, lain, interco, lainnya = (buku[k] for k in ("laba_kotor", "penyesuaian", "interco", "lainnya"))
    layar = to_cents(margin)
    selisih = gross_pl - (layar + lain + interco + lainnya)
    return [{"key": "margin", "label": "Marjin kotor layar ini", "amount": from_cents(layar)},
            {"key": "inventory_adjustments",
             "label": "Penghapusan dan penyesuaian persediaan (akun beban pokok selain HPP)", "amount": from_cents(lain)},
            {"key": "interco", "label": "Penjualan antar-PT (tidak termasuk di layar ini)", "amount": from_cents(interco)},
            {"key": "other_income", "label": "Pendapatan lain di Laba-Rugi (denda, bunga, klaim — bukan penjualan barang)",
             "amount": from_cents(lainnya)},
            {"key": "unexplained", "label": "Selisih belum dijelaskan", "amount": from_cents(selisih)},
            {"key": "gross_profit_pl", "label": "Laba kotor menurut Laba-Rugi", "amount": from_cents(gross_pl)}]


def _section(acc: Dict[str, Any]) -> Dict[str, Any]:
    return {"totals": _totals(acc), **{d: _finalize(acc[d]) for d in DIMS if d in acc}, "monthly": _trend(acc["monthly"])}


async def _pesanan_sah(ids: List[Any], scope: Optional[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    from services import gl_service as gl
    unik = list({i for i in ids if i})
    if not unik:
        return {}
    return {o["id"]: o async for o in db.sales_orders.find(
        {"id": {"$in": unik}, "status": {"$nin": list(gl.DEAD_STATUSES)}, **(scope or {})}, KOLOM_PESANAN).batch_size(KELOMPOK)}


async def _surat_jalan(ctx: _Ctx, real: Dict[str, Any], date_f: Dict[str, str], scope: Optional[Dict[str, Any]]) -> None:
    """Surat jalan dalam periode (tanggal kirim) → `real`."""
    from services import gl_service as gl
    sq: Dict[str, Any] = {"status": {"$nin": list(gl.SHIPMENT_DEAD)}}
    if date_f:
        sq["created_at"] = date_f
    # G5-D (SKL-08) — dibaca per kelompok: dulu semua surat jalan dan semua pesanan dimuat utuh sekaligus (3 GB, aplikasi mati).
    async for ships in per_kelompok(db.shipments.find(sq, KOLOM_KIRIM).batch_size(KELOMPOK), KELOMPOK):
        ship_orders = await _pesanan_sah([s.get("order_id") for s in ships], scope)
        await ctx.load(list(ship_orders.values()))
        await ctx.siapkan_wac([ship_orders[s["order_id"]] for s in ships
                               if s.get("order_id") in ship_orders and not _snapshot_lengkap(s)])
        for sh in ships:
            o = ship_orders.get(sh.get("order_id"))
            r = await _shipment_row(ctx, o, sh) if o else None
            if r:
                _add(real, r)


async def _tanpa_surat_jalan(date_f: Dict[str, str], scope: Optional[Dict[str, Any]]) -> List[Tuple[Dict[str, Any], str]]:
    """Pesanan lama shipped/done TANPA surat jalan sama sekali → `[(pesanan, tanggal kirim)]` dalam periode."""
    from services import gl_service as gl
    q: Dict[str, Any] = {"status": {"$in": SHIPPED_STATUSES}, **(scope or {})}
    if "$gte" in date_f:   # salah satu dari tiga tanggal ini yang dipakai; tanggal pastinya dipilih di bawah
        q["$and"] = [*q.get("$and", []), {"$or": [{k: date_f} for k in ("delivered_at", "shipped_at", "created_at")]}]
    out: List[Tuple[Dict[str, Any], str]] = []
    async for calon in per_kelompok(db.sales_orders.find(q, {"_id": 0, "id": 1, "delivered_at": 1, "shipped_at": 1,
                                                             "created_at": 1}).batch_size(KELOMPOK), KELOMPOK):
        tgl = {}
        for o in calon:
            d = o.get("delivered_at") or o.get("shipped_at") or o.get("created_at") or ""
            if not (("$gte" in date_f and d < date_f["$gte"]) or ("$lte" in date_f and d > date_f["$lte"])):
                tgl[o["id"]] = d
        has_ship = set(await db.shipments.distinct("order_id", {"order_id": {"$in": list(tgl)},
                                                                "status": {"$nin": list(gl.SHIPMENT_DEAD)}})) if tgl else set()
        isi = await peta_dokumen("sales_orders", set(tgl) - has_ship, KOLOM_ISI)
        out += [(isi[i], d) for i, d in tgl.items() if i in isi]
    return out


async def _realisasi(ctx: _Ctx, date_f: Dict[str, str], scope: Optional[Dict[str, Any]]) -> Tuple[Dict[str, Any], int]:
    """Barang terkirim dalam periode (surat jalan, pesanan lama tanpa surat jalan, nota kredit) → (hitungan, jumlah
    pesanan lama)."""
    real = _new_acc(ctx.dims)
    _, legacy = await asyncio.gather(_surat_jalan(ctx, real, date_f, scope), _tanpa_surat_jalan(date_f, scope))
    await ctx.load([o for o, _ in legacy])
    await ctx.siapkan_wac([o for o, _ in legacy])
    for o, d in legacy:
        async for r in _order_rows(ctx, o, d):
            _add(real, r)
    async for r in _credit_note_rows(ctx, date_f, scope):   # PK-41 (RP-08) — nota kredit periode ini
        _add(real, r)
    return real, len(legacy)


async def _estimasi(ctx: _Ctx, date_f: Dict[str, str], scope: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Nilai pesanan menurut tanggal pesanan, HPP WAC kini."""
    # PLG-T7 — "dipesan" = definisi belanja yang sama dengan kartu pelanggan (`customer_activity.saring_belanja`).
    eq: Dict[str, Any] = saring_belanja(scope)
    if date_f:
        eq["created_at"] = date_f
    est = _new_acc(ctx.dims)
    async for booked in per_kelompok(db.sales_orders.find(eq, KOLOM_PESANAN).batch_size(KELOMPOK), KELOMPOK):
        await ctx.load(booked)
        await ctx.siapkan_wac(booked)
        for o in booked:
            async for r in _order_rows(ctx, o, o.get("created_at") or ""):
                _add(est, r)
    return est


def _kepala(start: Optional[str], end: Optional[str]) -> Dict[str, Any]:
    return {"period": {"start": start or "", "end": end or ""}, "metric": "realised_shipped",
            "metric_label": "Realisasi = barang terkirim (tanggal & HPP saat kirim), dikurangi nota kredit"}


async def profitability(start: Optional[str] = None, end: Optional[str] = None,
                        scope: Optional[Dict[str, Any]] = None,
                        entity_id: Optional[str] = None) -> Dict[str, Any]:
    """Laporan lengkap: semua dimensi, realisasi dan estimasi (unduhan Excel, asisten). Layar memakai `realisasi_layar`
    lalu `pelengkap_layar`: jawaban lengkap satu tahun satu PT besar ±6 MB."""
    ctx = _Ctx(entity_id)
    date_f = _date_filter(start, end)
    real, n_legacy = await _realisasi(ctx, date_f, scope)
    est = await _estimasi(ctx, date_f, scope)
    real_section = _section(real)
    return {
        **_kepala(start, end),
        **real_section,
        "reconciliation": await _reconciliation(start, end, scope, real_section["totals"]["margin"]),
        "legacy_orders": n_legacy,
        "estimate": {"label": "Nilai pesanan (estimasi, tanggal pesanan · HPP WAC kini)", **_section(est)},
        "cost_basis": "HPP snapshot roll saat kirim (fallback WAC), dikurangi barang retur yang kembali ke stok",
        "tz": "Asia/Jakarta",
        "generated_at": now_iso(),
    }


async def realisasi_layar(start: Optional[str], end: Optional[str], scope: Optional[Dict[str, Any]],
                          entity_id: Optional[str], dim: str, mulai: int = 0, baris: int = BARIS_LAYAR) -> Dict[str, Any]:
    """G5-D — isi pertama layar: kartu realisasi, tren bulanan, delapan marjin terbesar, dan sepotong baris satu dimensi
    (urutan sama dengan laporan lengkap). Rumus = `profitability`; hanya dimensi yang diminta yang disusun."""
    ctx = _Ctx(entity_id, (dim,))
    real, n_legacy = await _realisasi(ctx, _date_filter(start, end), scope)
    bagian = _section(real)
    semua = bagian.pop(dim)
    return {**_kepala(start, end), **bagian, "dimensi": dim, "rows": semua[mulai:mulai + baris], "mulai": mulai,
            "jumlah": len(semua), "teratas": semua[:8], "legacy_orders": n_legacy}


async def pelengkap_layar(start: Optional[str], end: Optional[str], scope: Optional[Dict[str, Any]],
                          entity_id: Optional[str]) -> Dict[str, Any]:
    """G5-D — menyusul sesudah tabel tampil: jumlah estimasi nilai pesanan dan pencocokan ke Laba-Rugi."""
    ctx = _Ctx(entity_id, ())
    date_f = _date_filter(start, end)

    async def hitung() -> Tuple[Dict[str, Any], Dict[str, Any]]:   # berurutan: estimasi memakai HPP cadangan realisasi
        real, _ = await _realisasi(ctx, date_f, scope)
        return real, await _estimasi(ctx, date_f, scope)
    (real, est), buku = await asyncio.gather(hitung(), _angka_buku(start, end, scope))
    return {"period": {"start": start or "", "end": end or ""}, "estimate": {"totals": _totals(est)},
            "reconciliation": await _reconciliation(start, end, scope, _totals(real)["margin"], buku)}
