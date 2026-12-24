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
Aturan 0 dijalankan untuk SEMUA kedatangan sebelum aturan 1, dan aturan 1 sebelum aturan 2.
Pembacaan dokumennya tetap satu tempat: `stock_figures.incoming_rows`, ditambah tahap yang bukan "di jalan" (`tahap`):
  periksa_mutu   barangnya sudah di gudang, belum diputus QC (`di_karantina`): tetap pasokan dokumen asalnya;
  siap           rollnya sudah bebas di gudang tetapi belum sempat dibagikan ke pesanan yang dijanjikan (sedang dibuka orang);
  setuju_ulang   PO yang diubah dan menunggu persetujuan lagi: janji lamanya tidak gugur, janji baru tidak diterima.
Janji hanya dipenuhi barang dari kedatangan itu sendiri (`sudah_tiba`); bagian yang tidak pernah datang atau ditolak kembali
menjadi "belum ada pasokannya".
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

from db import db

EPS = 0.01
SUMBER = ("po", "interco", "transfer", "makloon", "return")
#: Sumber yang boleh dijanjikan ke pelanggan.
DIJANJIKAN = ("po", "interco", "transfer", "makloon")
PERIKSA_MUTU, SIAP, SETUJU_ULANG = "periksa_mutu", "siap", "setuju_ulang"
LABEL_TAHAP = {PERIKSA_MUTU: "Sudah tiba, menunggu periksa mutu", SIAP: "Sudah tiba, menunggu dibagikan",
               SETUJU_ULANG: "PO diubah, menunggu persetujuan"}
_PR_PESANAN = ("so_repeat", "so")
_KHUSUS_SELESAI = ("cancelled", "rejected", "done", "completed", "closed", "shipped")


Janji = Dict[Tuple[str, str, str, str], List[Dict[str, Any]]]


async def _kekurangan(ids: List[str]) -> Tuple[Dict[Tuple[str, str], Dict[str, float]], Janji]:
    """({(barang, PT): {pesanan: jumlah yang masih ditunggu}}, {(sumber, dokumen, barang, PT): [{so_id, qty, at, number,
    lot}] urut waktu mengikat}) — pesanan yang akan diisi saat barang datang, dan kedatangan yang sudah dijanjikan kepadanya.
    `lot` = barangnya menunggu keputusan toko soal lot, jadi yang sudah tiba tidak lagi disebut miliknya."""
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
                        {"so_id": so["id"], "qty": float(k["qty"]), "at": k.get("at") or "", "number": k.get("number") or "",
                         "lot": bool(bo.get("lot_hold") or bo.get("lot_wait"))})
    for j in janji.values():
        j.sort(key=lambda x: x["at"])
    return out, janji


async def _khusus_berjalan(ids: Iterable[str]) -> Dict[str, str]:
    """{pesanan khusus yang belum selesai/batal: pesanan penjualannya ("" bila belum dibuat)}."""
    ids = sorted({x for x in ids if x})
    return {d["id"]: d.get("linked_sales_order_id") or d.get("so_id") or "" async for d in db.special_orders.find(
        {"id": {"$in": ids}, "status": {"$nin": list(_KHUSUS_SELESAI)}},
        {"_id": 0, "id": 1, "linked_sales_order_id": 1, "so_id": 1})} if ids else {}


async def _tautan_po(rows: List[Dict[str, Any]]) -> Dict[Tuple[str, str], List[List[Any]]]:
    """{(PO, barang): [[jenis "so"|"khusus", id, jumlah dasar | None = tidak tercatat]]} (jumlahnya berkurang saat dipakai)."""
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
    out: Dict[Tuple[str, str], List[List[Any]]] = {}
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
                        taut.append(["khusus", pr["source_ref_id"], n])
                    elif pr.get("source") in _PR_PESANAN and pr.get("source_ref_id"):
                        taut.append(["so", pr["source_ref_id"], n])
                    elif baris:
                        taut.append(["so", baris, n])
            elif po.get("special_order_id"):
                taut.append(["khusus", po["special_order_id"], None])
            else:   # PO lama tanpa rincian: paling banyak sebesar kekurangan pesanan yang disebut
                taut += [["so", s, None] for s in dict.fromkeys([it.get("source_so_id"), *(po.get("source_so_ids") or [])]) if s]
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


def _baris_tahap(tahap: str, sumber: str, dok: str, nomor: str, status: str, pid: str, pt: str, gudang: str, eta: str,
                 qty: float) -> Dict[str, Any]:
    """Bentuk yang sama dengan `stock_figures.incoming_rows`; `in_atp` False: rumus ATP tidak berubah."""
    return {"source": sumber, "label": LABEL_TAHAP[tahap], "tahap": tahap, "number": nomor, "doc_id": dok, "status": status,
            "product_id": pid, "owner_entity_id": pt, "warehouse_id": gudang, "eta": eta, "qty": round(qty, 2),
            "in_atp": False, "in_global": tahap == PERIKSA_MUTU, "tentative": tahap == SETUJU_ULANG}


async def di_karantina(product_ids: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
    """Barang PO dan makloon yang sudah tiba tetapi belum diputus QC (karantina, atau ditahan saat diperiksa), per dokumen ×
    barang × PT × gudang. Dulu hilang dari hitungan sejak tiba sampai lulus, jadi pesanan yang dijanjikan ditulis "perlu
    dibeli". Barang yang sedang diklaim ke pemasok tidak dihitung: ia akan dikembalikan."""
    ids = [p for p in dict.fromkeys(product_ids or []) if p]
    rolls = await db.inventory_rolls.find(
        {"status": {"$in": ["quarantine", "blocked"]}, "qc_task_id": {"$nin": [None, ""]}, "length_remaining": {"$gt": EPS},
         "bs_po.keputusan": {"$ne": "klaim"}, **({"product_id": {"$in": ids}} if ids else {})},
        {"_id": 0, "product_id": 1, "owner_entity_id": 1, "warehouse_id": 1, "length_remaining": 1, "qc_task_id": 1}).to_list(None)
    tugas = {t["id"]: t async for t in db.wms_tasks.find(
        {"id": {"$in": sorted({r["qc_task_id"] for r in rolls})}},
        {"_id": 0, "id": 1, "po_id": 1, "po_number": 1, "mko_id": 1, "mko_number": 1})} if rolls else {}
    per: Dict[Tuple[str, ...], float] = {}
    for r in rolls:
        t = tugas.get(r["qc_task_id"]) or {}
        asal = (("makloon", t["mko_id"], t.get("mko_number") or "") if t.get("mko_id")
                else ("po", t.get("po_id") or "", t.get("po_number") or ""))
        if asal[1]:
            k = (*asal, r.get("product_id") or "", r.get("owner_entity_id") or "", r.get("warehouse_id") or "")
            per[k] = per.get(k, 0.0) + float(r["length_remaining"])
    return [_baris_tahap(PERIKSA_MUTU, sumber, dok, nomor, "", pid, pt, gudang, "", n)
            for (sumber, dok, nomor, pid, pt, gudang), n in sorted(per.items())]


async def _setuju_ulang(ids: List[str]) -> List[Dict[str, Any]]:
    from services.stock_figures import po_open_base_qty
    rows: List[Dict[str, Any]] = []
    async for po in db.purchase_orders.find(
            {"status": "waiting_approval", "version": {"$gt": 1}, "items.product_id": {"$in": ids}},
            {"_id": 0, "id": 1, "po_number": 1, "items": 1, "entity_id": 1, "warehouse_id": 1, "expected_delivery_date": 1}):
        rows += [_baris_tahap(SETUJU_ULANG, "po", po["id"], po.get("po_number") or "", "waiting_approval", it["product_id"],
                              po.get("entity_id") or "", po.get("warehouse_id") or "", po.get("expected_delivery_date") or "",
                              po_open_base_qty(it))
                 for it in po.get("items") or [] if it.get("product_id") in ids and po_open_base_qty(it) > EPS]
    return rows


# ── roll yang berasal dari sebuah kedatangan ────────────────────────────────────────────────────────────────────────
Dok = Tuple[str, str]   # (sumber, id dokumen)


async def _penanda_roll(dok: Iterable[Dok]) -> Dict[str, Dok]:
    """{id yang tercatat di roll: kedatangannya}. Barang antar-PT mencatat pindahannya, bukan transaksinya."""
    out = {d: (s, d) for s, d in dok}
    antar_pt = [d for s, d in out.values() if s == "interco"]
    if antar_pt:
        async for t in db.interco_transactions.find({"id": {"$in": antar_pt}, "warehouse_transfer_id": {"$nin": [None, ""]}},
                                                    {"_id": 0, "id": 1, "warehouse_transfer_id": 1}):
            out[t["warehouse_transfer_id"]] = ("interco", t["id"])
    return out


async def _roll_dari(dok: Iterable[Dok], product_ids: Iterable[str], saring: Dict[str, Any]) -> List[Tuple[Dok, Dict[str, Any]]]:
    tanda = await _penanda_roll(dok)
    if not tanda:
        return []
    k = {"$in": list(tanda)}
    return [(next(tanda[x] for x in ((r.get("last_transfer") or {}).get("ref_id"), (r.get("acquired") or {}).get("ref_id"),
                                     r.get("po_id")) if x in tanda), r)
            async for r in db.inventory_rolls.find(
                {"product_id": {"$in": sorted(set(product_ids))},
                 "$and": [{"$or": [{"po_id": k}, {"acquired.ref_id": k}, {"last_transfer.ref_id": k}]}, saring]},
                {"_id": 0, "po_id": 1, "acquired.ref_id": 1, "last_transfer.ref_id": 1, "product_id": 1, "owner_entity_id": 1,
                 "length_remaining": 1, "length_reserved": 1, "reserved_ref": 1, "length_reservations": 1})]


async def _siap(janji: Janji) -> Janji:
    """Janji yang barangnya sudah bisa dibagikan: roll bebas yang benar-benar berasal dari kedatangan itu, dibagi menurut
    waktu mengikat. Yang tidak pernah datang, ditutup kurang, atau ditolak QC tidak punya roll."""
    from services.roll_service import free_length
    bebas: Dict[Tuple[str, str, str, str], float] = {}
    for dok, r in await _roll_dari({k[:2] for k in janji}, {k[2] for k in janji},
                                   {"status": "available", "earmarked_for": {"$in": [None, ""]}}):
        kunci = (*dok, r["product_id"], r.get("owner_entity_id") or "")
        bebas[kunci] = round(bebas.get(kunci, 0.0) + max(free_length(r), 0.0), 4)
    out: Janji = {}
    for kunci, daftar in janji.items():
        for j in daftar:
            n = round(min(j["qty"], bebas.get(kunci, 0.0)), 2)
            if n > EPS:
                bebas[kunci] = round(bebas[kunci] - n, 4)
                out.setdefault(kunci, []).append({**j, "qty": n})
    return out


async def dipegang(dok: Iterable[Dok], product_ids: Iterable[str], order_ids: Iterable[str]) -> Dict[Tuple[str, str, Dok], float]:
    """{(pesanan, barang, kedatangan): panjang roll kedatangan itu yang sekarang dipegang pesanannya}."""
    ids, out = set(order_ids), {}
    k = {"$in": sorted(ids)}
    for d, r in await _roll_dari(dok, product_ids, {"$or": [{"reserved_ref.id": k}, {"length_reservations.ref.id": k}]}):
        isi = [((r.get("reserved_ref") or {}).get("id"), r.get("length_remaining")),
               *(((b.get("ref") or {}).get("id"), b.get("qty")) for b in r.get("length_reservations") or [])]
        for so, n in isi:
            if so in ids:
                out[(so, r["product_id"], d)] = round(out.get((so, r["product_id"], d), 0.0) + float(n or 0), 4)
    return out


async def baris(product_ids: Iterable[str], *, include_tentative: bool = False) -> List[Dict[str, Any]]:
    """Semua pasokan (`stock_figures.incoming_rows`, didahului yang menunggu periksa mutu) + `qty_terikat`, `qty_bebas`,
    `bound_so` (tidak ada sisa bebas), dan `untuk` = pesanan mana yang menunggu bagiannya ([{so_id, qty}]; dipakai layar Keep
    & Pending, G5-C). Selalu dihitung dari SEMUA sumber supaya hasilnya sama di layar mana pun; pemanggil menyaring
    sesudahnya."""
    from services.stock_figures import incoming_rows
    ids = [p for p in dict.fromkeys(product_ids or []) if p]
    if not ids:
        return []
    rows = [*await di_karantina(ids), *await incoming_rows(ids, include_tentative=include_tentative, sources=SUMBER),
            *await _setuju_ulang(ids)]
    kurang, janji = await _kekurangan(ids)
    for (sumber, dok, pid, pt), daftar in (await _siap({k: v for k, v in (
            (k, [j for j in d if not j["lot"]]) for k, d in janji.items()) if v}) if janji else {}).items():
        rows.insert(0, _baris_tahap(SIAP, sumber, dok, daftar[0]["number"], "", pid, pt, "", "", sum(j["qty"] for j in daftar)))
    if not rows:
        return []
    po, mko, pindah = await _tautan_po(rows), await _tautan_makloon(rows), await _pindahan_dipesan(rows)
    khusus = await _khusus_berjalan([x for t in po.values() for j, x, _ in t if j == "khusus"] + list(mko.values()))

    def untuk(r: Dict[str, Any], so: str, n: float) -> None:
        if n > EPS:
            ada = next((u for u in r["untuk"] if u["so_id"] == so), None)
            if ada:
                ada["qty"] = round(ada["qty"] + n, 2)
            else:
                r["untuk"].append({"so_id": so, "qty": round(n, 2)})

    def menunggu(r: Dict[str, Any]) -> Dict[str, float]:
        boleh = r["source"] in DIJANJIKAN and (not r["tentative"] or r.get("tahap") == SETUJU_ULANG)
        return kurang.get((r["product_id"], r["owner_entity_id"]), {}) if boleh else {}

    def ikat(r: Dict[str, Any], jenis: str, siapa: str, batas: Optional[float]) -> float:
        sisa, per = round(r["qty"] - r["qty_terikat"], 4), menunggu(r)
        n = min(sisa, sisa if batas is None else batas)
        if jenis == "khusus":
            if siapa not in khusus:
                return 0.0
            siapa = khusus[siapa]          # pesanan penjualannya tidak menunggu lagi dari kedatangan lain
        else:
            n = min(n, per.get(siapa, 0.0))
        n = max(n, 0.0)
        r["qty_terikat"] = round(r["qty_terikat"] + n, 4)
        if siapa in per:
            per[siapa] = max(round(per[siapa] - n, 4), 0.0)
            untuk(r, siapa, n)
        return n

    for r in rows:   # janji semua kedatangan dulu: yang dilepas satu dokumen tidak menggeser janji dokumen lain
        r["qty_terikat"], r["untuk"] = 0.0, []
        for j in janji.get((r["source"], r["doc_id"], r["product_id"], r["owner_entity_id"]), []):
            n = ikat(r, "so", j["so_id"], j["qty"])
            j["qty"] = round(j["qty"] - n, 4)     # dokumen yang sama bisa punya beberapa baris (sebagian sudah di karantina)
            if n > EPS:
                r.setdefault("dijanjikan", []).append({"so_id": j["so_id"], "qty": round(n, 2)})
    for r in rows:
        if r.get("tahap") == SETUJU_ULANG:
            continue
        if r["source"] == "po":
            for taut in po.get((r["doc_id"], r["product_id"]), []):
                n = ikat(r, *taut)
                taut[2] = None if taut[2] is None else round(taut[2] - n, 4)
        elif r["source"] == "interco" and r.get("source_order_id"):
            ikat(r, "so", r["source_order_id"], None)
        elif r["source"] == "makloon" and mko.get(r["doc_id"]):
            ikat(r, "khusus", mko[r["doc_id"]], None)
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
                   "tahap": r.get("tahap") or "", "eta": str(r.get("eta") or "")[:10], "qty": bagian(r, order["id"])}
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


async def sudah_tiba(product_id: str, entity_id: str) -> Dict[str, float]:
    """{pesanan: jumlah janjinya yang barangnya sudah bisa dibagikan} (`_siap`). Dipakai saat barang dibagikan: yang
    dijanjikan kedatangan itu dilayani dulu, dan tidak pernah dari barang kedatangan lain."""
    _, janji = await _kekurangan([product_id])
    out: Dict[str, float] = {}
    for daftar in (await _siap({k: v for k, v in janji.items() if k[3] == entity_id})).values():
        for j in daftar:
            out[j["so_id"]] = round(out.get(j["so_id"], 0.0) + j["qty"], 2)
    return out
