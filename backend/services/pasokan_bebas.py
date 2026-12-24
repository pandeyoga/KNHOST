"""G5-B (S11) — SATU hitungan "akan datang bebas": dari barang yang sedang datang, berapa yang sudah milik pesanan.

Kenapa ada: dulu sebuah PO dianggap terikat SELURUHNYA begitu satu pesanan ikut melahirkannya (`source_so_ids`), jadi
sales melihat 0 padahal sebagian besar isinya masih bebas; sebaliknya pesanan menunggu tanpa tautan tidak mengurangi apa
pun, sehingga barang yang sama bisa dijanjikan dua kali.

Aturan (per barang × PT, satuan dasar), mengikuti cara barang datang benar-benar dibagikan (`backorder_service`):
  0. yang sudah DIJANJIKAN saat pesanan disimpan (`sales_orders.backorders[].kedatangan`, ditulis hanya oleh
     `alokasi_pesanan.ikat_kedatangan`) didahulukan, urut waktu mengikat; pesanan lain tidak bisa merebutnya;
  1. tautan langsung: jumlah yang lahir dari permintaan pembelian pesanan itu (`pr_allocations`), antar-PT untuk
     pesanan itu, roll pindahan yang sudah dipesan, dan pesanan khusus — paling banyak sebesar kekurangan pesanan itu;
  2. kekurangan pesanan lain (PT & barang sama) mengambil sisa kedatangan paling awal dulu;
  3. yang tersisa = bebas. Draf antar-PT dan retur tidak dijanjikan (retur diperiksa dulu), jadi tidak melayani antrean.
Pembacaan dokumennya tetap satu tempat: `stock_figures.incoming_rows`.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

from db import db

EPS = 0.01
SUMBER = ("po", "interco", "transfer", "makloon", "return")
#: Sumber yang boleh dijanjikan ke pelanggan.
DIJANJIKAN = ("po", "interco", "transfer", "makloon")
_PR_PESANAN = ("so_repeat", "so")
_KHUSUS_SELESAI = ("cancelled", "rejected", "done", "completed", "closed", "shipped")


Janji = Dict[Tuple[str, str, str, str], List[Dict[str, Any]]]


async def _kekurangan(ids: List[str]) -> Tuple[Dict[Tuple[str, str], Dict[str, float]], Janji]:
    """({(barang, PT): {pesanan: jumlah yang masih ditunggu}}, {(sumber, dokumen, barang, PT): [{so_id, qty, at}] urut waktu
    mengikat}) — pesanan yang akan diisi saat barang datang, dan kedatangan yang sudah dijanjikan kepadanya."""
    from services.backorder_service import ACTIVE
    q: Dict[str, Any] = {"has_backorder": True, "status": {"$in": ACTIVE}, "backorders.product_id": {"$in": ids}}
    out: Dict[Tuple[str, str], Dict[str, float]] = {}
    janji: Janji = {}
    async for so in db.sales_orders.find(q, {"_id": 0, "id": 1, "entity_id": 1, "backorders": 1}).sort(
            [("created_at", 1), ("id", 1)]):
        for bo in so.get("backorders") or []:
            n = float(bo.get("backorder_qty") or 0)
            if bo.get("product_id") in ids and bo.get("status") != "fulfilled" and n > EPS:
                per = out.setdefault((bo["product_id"], so.get("entity_id") or ""), {})
                per[so["id"]] = round(per.get(so["id"], 0.0) + n, 4)
                for k in bo.get("kedatangan") or []:
                    janji.setdefault((k["source"], k["doc_id"], bo["product_id"], so.get("entity_id") or ""), []).append(
                        {"so_id": so["id"], "qty": float(k["qty"]), "at": k.get("at") or ""})
    for j in janji.values():
        j.sort(key=lambda x: x["at"])
    return out, janji


async def _khusus_berjalan(ids: Iterable[str]) -> Dict[str, str]:
    """{pesanan khusus yang belum selesai/batal: pesanan penjualannya ("" bila belum dibuat)}."""
    ids = sorted({x for x in ids if x})
    return {d["id"]: d.get("linked_sales_order_id") or d.get("so_id") or "" async for d in db.special_orders.find(
        {"id": {"$in": ids}, "status": {"$nin": list(_KHUSUS_SELESAI)}},
        {"_id": 0, "id": 1, "linked_sales_order_id": 1, "so_id": 1})} if ids else {}


async def _tautan_po(rows: List[Dict[str, Any]]) -> Dict[Tuple[str, str], List[Tuple[str, str, Optional[float]]]]:
    """{(PO, barang): [(jenis "so"|"khusus", id, jumlah dasar | None = tidak tercatat)]}."""
    ids = sorted({r["doc_id"] for r in rows if r["source"] == "po"})
    if not ids:
        return {}
    pos = await db.purchase_orders.find({"id": {"$in": ids}}, {
        "_id": 0, "id": 1, "source_so_ids": 1, "special_order_id": 1, "items.product_id": 1, "items.quantity": 1,
        "items.qty": 1, "items.quantity_base": 1, "items.base_quantity": 1, "items.pr_allocations": 1,
        "items.source_so_id": 1}).to_list(len(ids))
    pr_ids = sorted({a.get("pr_id") for po in pos for it in po.get("items") or [] for a in it.get("pr_allocations") or []
                     if a.get("pr_id")})
    prs = {p["id"]: p async for p in db.purchase_requisitions.find({"id": {"$in": pr_ids}}, {
        "_id": 0, "id": 1, "source": 1, "source_ref_id": 1, "items.product_id": 1,
        "items.source_ref_id": 1})} if pr_ids else {}
    out: Dict[Tuple[str, str], List[Tuple[str, str, Optional[float]]]] = {}
    for po in pos:
        for it in po.get("items") or []:
            pid, taut = it.get("product_id"), out.setdefault((po["id"], it.get("product_id") or ""), [])
            q_dok = float(it.get("quantity", it.get("qty", 0)) or 0)
            faktor = float(it.get("quantity_base") or it.get("base_quantity") or q_dok or 0) / q_dok if q_dok else 1.0
            if it.get("pr_allocations"):
                for a in it["pr_allocations"]:
                    pr, n = prs.get(a.get("pr_id")) or {}, round(float(a.get("qty") or 0) * faktor, 4)
                    baris = next((str(x["source_ref_id"]) for x in pr.get("items") or []
                                  if x.get("product_id") == pid and x.get("source_ref_id")), "")
                    if pr.get("source") == "special_order" and pr.get("source_ref_id"):
                        taut.append(("khusus", pr["source_ref_id"], n))
                    elif pr.get("source") in _PR_PESANAN and pr.get("source_ref_id"):
                        taut.append(("so", pr["source_ref_id"], n))
                    elif baris:
                        taut.append(("so", baris, n))
            elif po.get("special_order_id"):
                taut.append(("khusus", po["special_order_id"], None))
            else:   # PO lama tanpa rincian: paling banyak sebesar kekurangan pesanan yang disebut
                taut += [("so", s, None) for s in dict.fromkeys([it.get("source_so_id"), *(po.get("source_so_ids") or [])]) if s]
    return out


async def _tautan_makloon(rows: List[Dict[str, Any]]) -> Dict[str, str]:
    ids = sorted({r["doc_id"] for r in rows if r["source"] == "makloon"})
    return {m["id"]: m["special_order_id"] async for m in db.makloon_orders.find(
        {"id": {"$in": ids}, "special_order_id": {"$nin": [None, ""]}}, {"_id": 0, "id": 1, "special_order_id": 1})} if ids else {}


async def _pindahan_dipesan(rows: List[Dict[str, Any]]) -> Dict[Tuple[str, str, str], float]:
    """{(transfer, barang, PT): panjang roll yang sudah dicadangkan/disisihkan untuk pesanan}."""
    ids = sorted({r["doc_id"] for r in rows if r["source"] == "transfer"})
    out: Dict[Tuple[str, str, str], float] = {}
    if not ids:
        return out
    async for r in db.inventory_rolls.find(
            {"status": "in_transit_transfer", "transfer_ref.id": {"$in": ids}},
            {"_id": 0, "product_id": 1, "owner_entity_id": 1, "transfer_ref": 1, "length_remaining": 1,
             "length_reserved": 1, "reserved_ref": 1, "earmarked_for": 1}):
        utuh = (r.get("reserved_ref") or {}).get("id") or (r.get("earmarked_for") or {}).get("id")
        n = float(r.get("length_remaining") or 0) if utuh else float(r.get("length_reserved") or 0)
        k = (r["transfer_ref"]["id"], r.get("product_id") or "", r.get("owner_entity_id") or "")
        out[k] = round(out.get(k, 0.0) + n, 4)
    return out


async def baris(product_ids: Iterable[str], *, include_tentative: bool = False) -> List[Dict[str, Any]]:
    """Semua pasokan (`stock_figures.incoming_rows`) + `qty_terikat`, `qty_bebas`, `bound_so` (tidak ada sisa bebas), dan
    `untuk` = pesanan mana yang menunggu bagiannya ([{so_id, qty}]; dipakai layar Keep & Pending, G5-C).
    Selalu dihitung dari SEMUA sumber supaya hasilnya sama di layar mana pun; pemanggil menyaring sesudahnya."""
    from services.stock_figures import incoming_rows
    ids = [p for p in dict.fromkeys(product_ids or []) if p]
    if not ids:
        return []
    rows = await incoming_rows(ids, include_tentative=include_tentative, sources=SUMBER)
    if not rows:
        return []
    kurang, janji = await _kekurangan(ids)
    po, mko, pindah = await _tautan_po(rows), await _tautan_makloon(rows), await _pindahan_dipesan(rows)
    khusus = await _khusus_berjalan([x for t in po.values() for j, x, _ in t if j == "khusus"] + list(mko.values()))

    def untuk(r: Dict[str, Any], so: str, n: float) -> None:
        if n > EPS:
            ada = next((u for u in r["untuk"] if u["so_id"] == so), None)
            if ada:
                ada["qty"] = round(ada["qty"] + n, 2)
            else:
                r["untuk"].append({"so_id": so, "qty": round(n, 2)})

    for r in rows:
        r["qty_terikat"], r["untuk"] = 0.0, []
        dijanjikan = r["source"] in DIJANJIKAN and not r["tentative"]
        per = kurang.get((r["product_id"], r["owner_entity_id"]), {}) if dijanjikan else {}

        def ikat(jenis: str, siapa: str, batas: Optional[float], r=r, per=per) -> None:
            sisa = round(r["qty"] - r["qty_terikat"], 4)
            n = min(sisa, sisa if batas is None else batas)
            if jenis == "khusus":
                if siapa not in khusus:
                    return
                siapa = khusus[siapa]          # pesanan penjualannya tidak menunggu lagi dari kedatangan lain
            else:
                n = min(n, per.get(siapa, 0.0))
            r["qty_terikat"] = round(r["qty_terikat"] + max(n, 0.0), 4)
            if siapa in per:
                per[siapa] = max(round(per[siapa] - n, 4), 0.0)
                untuk(r, siapa, n)

        for j in janji.get((r["source"], r["doc_id"], r["product_id"], r["owner_entity_id"]), []):
            sudah = r["qty_terikat"]
            ikat("so", j["so_id"], j["qty"])
            n = round(r["qty_terikat"] - sudah, 4)
            j["qty"] = round(j["qty"] - n, 4)     # dokumen yang sama bisa punya dua baris barang
            if n > EPS:
                r.setdefault("dijanjikan", []).append({"so_id": j["so_id"], "qty": round(n, 2)})
        if r["source"] == "po":
            for jenis, siapa, batas in po.get((r["doc_id"], r["product_id"]), []):
                ikat(jenis, siapa, batas)
        elif r["source"] == "interco" and r.get("source_order_id"):
            ikat("so", r["source_order_id"], None)
        elif r["source"] == "makloon" and mko.get(r["doc_id"]):
            ikat("khusus", mko[r["doc_id"]], None)
        elif r["source"] == "transfer":
            r["qty_terikat"] = min(r["qty"], round(r["qty_terikat"] + pindah.get(
                (r["doc_id"], r["product_id"], r["owner_entity_id"]), 0.0), 4))
    for r in rows:   # antrean tanpa tautan: kedatangan paling awal dulu (`rows` sudah urut perkiraan tiba)
        if r["source"] in DIJANJIKAN and not r["tentative"]:
            per = kurang.get((r["product_id"], r["owner_entity_id"]), {})
            for so in per:
                n = min(round(r["qty"] - r["qty_terikat"], 4), per[so])
                if n > 0:
                    r["qty_terikat"], per[so] = round(r["qty_terikat"] + n, 4), round(per[so] - n, 4)
                    untuk(r, so, n)
        r["qty_terikat"] = round(r["qty_terikat"], 2)
        r["qty_bebas"] = round(max(r["qty"] - r["qty_terikat"], 0.0), 2)
        r["bound_so"] = r["qty_bebas"] <= EPS
    return rows


def bisa_dijanjikan(r: Dict[str, Any]) -> bool:
    """Masih ada bagian yang boleh ditawarkan ke pelanggan."""
    return r["source"] in DIJANJIKAN and not r.get("tentative") and r["qty_bebas"] > EPS


def bagian(r: Dict[str, Any], order_id: str) -> float:
    """Berapa dari kedatangan `r` (baris `baris`) yang untuk pesanan itu."""
    return round(sum(u["qty"] for u in r["untuk"] if u["so_id"] == order_id), 2)


def kekurangan_pesanan(order: Dict[str, Any]) -> Dict[str, float]:
    """{barang: jumlah yang masih ditunggu pesanan ini}."""
    out: Dict[str, float] = {}
    for b in order.get("backorders") or []:
        n = float(b.get("backorder_qty") or 0)
        if b.get("product_id") and b.get("status") != "fulfilled" and n > EPS:
            out[b["product_id"]] = round(out.get(b["product_id"], 0.0) + n, 2)
    return out


async def pasokan_pesanan(order: Dict[str, Any], rows: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Per barang yang kurang di satu pesanan: berapa yang ditutup kedatangan (yang mana, kapan), berapa yang rollnya sudah
    ada tetapi menunggu persetujuan toko (lot lain), dan berapa yang belum ada pasokannya. Satu bentuk untuk jawaban simpan pesanan, rincian pesanan, dan layar mana pun yang menyebut Pending."""
    from services.backorder_service import ACTIVE
    kurang = kekurangan_pesanan(order) if order.get("status") in ACTIVE else {}
    if not kurang:
        return []
    rows = await baris(kurang) if rows is None else rows
    nama = {i.get("product_id"): i for i in order.get("items") or []}
    out = []
    for pid, n in kurang.items():
        datang = [{"source": r["source"], "doc_id": r["doc_id"], "label": r["label"], "number": r.get("number") or "",
                   "eta": str(r.get("eta") or "")[:10], "qty": bagian(r, order["id"])}
                  for r in rows if r["product_id"] == pid and bagian(r, order["id"]) > EPS]
        ada, it = round(sum(d["qty"] for d in datang), 2), nama.get(pid) or {}
        lot = min(sum(float((b.get("lot_hold") or {}).get("qty") or 0) for b in order["backorders"]
                      if b.get("product_id") == pid and b.get("status") != "fulfilled"), max(n - ada, 0.0))
        out.append({"product_id": pid, "product_name": it.get("product_name") or "", "sku": it.get("sku") or "",
                    "unit": it.get("base_unit") or it.get("unit") or "", "kurang": n, "dari_kedatangan": ada,
                    "ditahan_lot": round(lot, 2), "belum_ada_pasokan": round(max(n - ada - lot, 0.0), 2), "kedatangan": datang})
    return out


async def dijanjikan(product_ids: Iterable[str]) -> Dict[Tuple[str, str], Dict[str, List[Dict[str, Any]]]]:
    """{(barang, PT): {pesanan: [{source, doc_id, eta, qty}]}} — kedatangan yang diikat saat pesanan disimpan dan masih
    berlaku (dokumennya masih berjalan, kekurangannya masih ada)."""
    out: Dict[Tuple[str, str], Dict[str, List[Dict[str, Any]]]] = {}
    for r in await baris(product_ids):
        for u in r.get("dijanjikan") or []:
            out.setdefault((r["product_id"], r["owner_entity_id"]), {}).setdefault(u["so_id"], []).append(
                {"source": r["source"], "doc_id": r["doc_id"], "eta": r.get("eta") or "", "qty": u["qty"]})
    return out


_KOLEKSI = {"po": "purchase_orders", "interco": "interco_transactions", "transfer": "warehouse_transfers",
            "makloon": "makloon_orders"}


async def sudah_tiba(product_id: str, entity_id: str) -> Dict[str, float]:
    """{pesanan: jumlah yang dijanjikan dari kedatangan yang barangnya sudah diterima}. Dipakai saat barang dibagikan:
    yang dijanjikan kedatangan itu dilayani dulu, walau ada pesanan lebih tua yang dijanjikan kedatangan lain."""
    from services.stock_figures import incoming_rows
    _, janji = await _kekurangan([product_id])
    janji = {k: v for k, v in janji.items() if k[3] == entity_id}
    if not janji:
        return {}
    di_jalan: Dict[Tuple[str, str], float] = {}
    for r in await incoming_rows([product_id], sources=DIJANJIKAN):
        k = (r["source"], r["doc_id"])
        di_jalan[k] = di_jalan.get(k, 0.0) + r["qty"]
    out: Dict[str, float] = {}
    for (sumber, dok, _pid, _pt), daftar in janji.items():
        tiba = round(sum(j["qty"] for j in daftar) - di_jalan.get((sumber, dok), 0.0), 4)
        if tiba <= EPS:
            continue
        d = await db[_KOLEKSI[sumber]].find_one({"id": dok}, {"_id": 0, "status": 1, "items.received_qty": 1}) or {}
        if d.get("status") in (None, "cancelled", "rejected") or (
                sumber == "po" and not any(float(i.get("received_qty") or 0) > 0 for i in d.get("items") or [])):
            continue                          # batal atau dikurangi, bukan diterima
        for j in daftar:
            n = min(j["qty"], tiba)
            out[j["so_id"]], tiba = round(out.get(j["so_id"], 0.0) + n, 2), round(tiba - n, 4)
    return {k: v for k, v in out.items() if v > EPS}
