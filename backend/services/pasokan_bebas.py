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
Ketiganya hanya untuk kedatangan yang memang boleh melayani pesanannya (`_boleh`): toko yang mengambil sendiri tidak dijanjikan
barang yang tiba di kota lain, dan baris yang wajib grade tertentu tidak dijanjikan barang yang gradenya belum diketahui.
Pembacaan dokumennya tetap satu tempat: `stock_figures.incoming_rows`, ditambah tahap yang bukan "di jalan" (`tahap`):
  periksa_mutu   barangnya sudah di gudang, belum diputus QC (`di_karantina`): tetap pasokan dokumen asalnya;
  siap           rollnya sudah bebas dan menjadi bagian pesanan itu (`hak_roll`), tinggal dibagikan; termasuk stok biasa yang
                 baru bebas (sumber `stok`), yang karena itu tidak lagi ditunggu dari kedatangan;
  dipindah       rollnya sudah di gudang dan sedang dipindah ke tempat simpannya (putaway), jadi belum bisa dibagikan;
  setuju_ulang   PO yang diubah dan menunggu persetujuan lagi: janji lamanya tidak gugur, janji baru tidak diterima;
  diproses       penerimaan atau periksa mutunya sedang berjalan: angkanya belum utuh, jadi janji lama dibiarkan dan janji baru
                 menunggu sampai selesai (yang menyelesaikannya menghitung ulang).
Janji hanya dipenuhi barang dari kedatangan itu sendiri; bagian yang tidak pernah datang, ditolak, atau ternyata tidak boleh
untuk pesanannya kembali menjadi "belum ada pasokannya".
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

from db import db

EPS = 0.01
SUMBER = ("po", "interco", "transfer", "makloon", "return")
#: Sumber yang boleh dijanjikan ke pelanggan.
DIJANJIKAN = ("po", "interco", "transfer", "makloon")
PERIKSA_MUTU, DIPINDAH, SIAP, SETUJU_ULANG, DIPROSES = "periksa_mutu", "dipindah", "siap", "setuju_ulang", "diproses"
LABEL_TAHAP = {PERIKSA_MUTU: "Sudah tiba, menunggu periksa mutu", SIAP: "Sudah tiba, menunggu dibagikan",
               DIPINDAH: "Sudah tiba, sedang dipindah ke gudang simpan",
               SETUJU_ULANG: "PO diubah, menunggu persetujuan", DIPROSES: "Sedang diterima gudang"}
#: Grade barang yang datang baru pasti sesudah diperiksa: hanya baris tanpa syarat grade (atau A) yang boleh dijanjikan.
GRADE_DATANG = ("", "A")
_PR_PESANAN = ("so_repeat", "so")
_KHUSUS_SELESAI = ("cancelled", "rejected", "done", "completed", "closed", "shipped")


Janji = Dict[Tuple[str, str, str, str], List[Dict[str, Any]]]


async def pesanan_menunggu(ids: Iterable[str], entity_id: str = "") -> List[Dict[str, Any]]:
    """Pesanan aktif yang menunggu barang-barang itu, tertua dulu (cukup untuk membagi, mengikat, dan mengabari)."""
    from services.backorder_service import ACTIVE
    f = ("id", "number", "status", "entity_id", "customer_id", "customer_name", "sales_id", "sales_team", "backorders", "quality_class",
         "rencana_kirim", "fulfillment_city", "fulfillment_site_id", "fulfillment_method",
         *(f"items.{x}" for x in ("product_id", "product_name", "sku", "unit", "base_unit", "required_grade", "quantity", "base_quantity")))
    return await db.sales_orders.find(
        {"has_backorder": True, "status": {"$in": ACTIVE}, "backorders.product_id": {"$in": list(ids)},
         **({"entity_id": entity_id} if entity_id else {})},
        {"_id": 0, **{x: 1 for x in f}}).sort([("created_at", 1), ("id", 1)]).to_list(None)


async def _kekurangan(ids: List[str], pesanan: Optional[List[Dict[str, Any]]] = None,
                      pegang: Optional[List[Dict[str, Any]]] = None) -> Tuple[Dict[Tuple[str, str], Dict[str, float]], Janji, Dict[Tuple[str, str], Dict[str, str]]]:
    """({(barang, PT): {pesanan: jumlah yang masih ditunggu}}, {(sumber, dokumen, barang, PT): [{so_id, qty, at, number,
    lot}] urut waktu mengikat}, {(pesanan, barang): syaratnya}) — pesanan yang akan diisi saat barang datang, kedatangan yang
    sudah dijanjikan kepadanya (yang belum sampai ke tangannya), dan kota ambil + grade wajibnya.
    `lot` = barangnya menunggu keputusan toko soal lot, jadi yang sudah tiba tidak lagi disebut miliknya.
    Pesanannya dibaca DULU, baru roll yang dipegangnya: pengisi menahan roll lebih dulu baru menyimpan pesanannya."""
    from services.alokasi_pesanan import syarat_barang
    from services.hak_roll import tersisa
    out: Dict[Tuple[str, str], Dict[str, float]] = {}
    janji: Janji = {}
    syarat: Dict[Tuple[str, str], Dict[str, str]] = {}
    lokasi: Dict[str, str] = {}
    for so in await pesanan_menunggu(ids) if pesanan is None else pesanan:
        for bo in so.get("backorders") or []:
            n = float(bo.get("backorder_qty") or 0)
            if bo.get("product_id") in ids and bo.get("status") != "fulfilled" and n > EPS:
                per = out.setdefault((bo["product_id"], so.get("entity_id") or ""), {})
                per[so["id"]] = round(per.get(so["id"], 0.0) + n, 4)
                syarat[(so["id"], bo["product_id"])] = await syarat_barang(so, bo["product_id"], lokasi)
                for k in bo.get("kedatangan") or []:
                    janji.setdefault((k["source"], k["doc_id"], bo["product_id"], so.get("entity_id") or ""), []).append(
                        {"so_id": so["id"], "qty": float(k["qty"]), "dipegang": float(k.get("dipegang") or 0), "at": k.get("at") or "",
                         "number": k.get("number") or "", "label": k.get("label") or "", "eta": k.get("eta") or "",
                         "lot": bool(bo.get("lot_hold") or bo.get("lot_wait"))})
    if janji:   # yang sudah sampai ke tangan pesanannya bukan janji lagi, walau barisnya belum ditulis ulang
        punya = await dipegang({k[:2] for k in janji}, {k[2] for k in janji}, {j["so_id"] for d in janji.values() for j in d}, pegang)
        for k, daftar in janji.items():
            for j in daftar:
                j["qty"] = tersisa(j["qty"], j["dipegang"], punya.get((j["so_id"], k[2], k[:2]), 0.0))
            daftar.sort(key=lambda x: (x["at"], x["so_id"]))
    return out, janji, syarat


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
    from services.keadaan_roll import id_pindah
    async for r in db.inventory_rolls.find(
            {"status": "in_transit_transfer", "$or": [{"transfer_ref.id": {"$in": ids}}, {"reserved_ref.id": {"$in": ids}}]},
            {"_id": 0, "product_id": 1, "owner_entity_id": 1, "transfer_ref": 1, "length_remaining": 1,
             "length_reserved": 1, "reserved_ref": 1, "earmarked_for": 1}):
        ref = r.get("reserved_ref") or {}   # rujukan ke dokumen pindahnya sendiri bukan pesanan
        utuh = (ref.get("id") and ref.get("type") not in ("wh_transfer", "transfer")) or (r.get("earmarked_for") or {}).get("id")
        n = float(r.get("length_remaining") or 0) if utuh else float(r.get("length_reserved") or 0)
        k = (id_pindah(r), r.get("product_id") or "", r.get("owner_entity_id") or "")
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


async def penanda_roll(dok: Iterable[Dok]) -> Dict[str, Dok]:
    """{id yang tercatat di roll: kedatangannya}. Barang antar-PT mencatat pindahannya, bukan transaksinya."""
    out = {d: (s, d) for s, d in dok}
    antar_pt = [d for s, d in out.values() if s == "interco"]
    if antar_pt:
        async for t in db.interco_transactions.find({"id": {"$in": antar_pt}, "warehouse_transfer_id": {"$nin": [None, ""]}},
                                                    {"_id": 0, "id": 1, "warehouse_transfer_id": 1}):
            out[t["warehouse_transfer_id"]] = ("interco", t["id"])
    return out


def saring_asal(tanda: Dict[str, Dok]) -> Dict[str, Any]:
    """Saringan roll yang berasal dari kedatangan-kedatangan itu."""
    k = {"$in": sorted(tanda)}
    return {"$or": [{"po_id": k}, {"acquired.ref_id": k}, {"last_transfer.ref_id": k}]}


def asal_roll(r: Dict[str, Any], tanda: Dict[str, Dok]) -> Optional[Dok]:
    """Kedatangan asal satu roll, menurut perpindahannya yang terakhir. Barang yang sudah pernah dijual lalu kembali bukan lagi
    barang kedatangan itu."""
    if r.get("returned_from_customer_ids"):
        return None
    return next((tanda[x] for x in ((r.get("last_transfer") or {}).get("ref_id"), (r.get("acquired") or {}).get("ref_id"),
                                    r.get("po_id")) if x in tanda), None)


async def roll_dipegang(product_ids: Iterable[str], order_ids: Iterable[str]) -> List[Dict[str, Any]]:
    """Roll barang-barang itu yang sedang dipegang pesanan-pesanan ini (untuk `dipegang` dan `alokasi_pesanan.lot_dipegang`)."""
    k = {"$in": sorted(set(order_ids))}
    return await db.inventory_rolls.find(
        {"product_id": {"$in": sorted(set(product_ids))}, "$or": [{"reserved_ref.id": k}, {"length_reservations.ref.id": k}]},
        {"_id": 0, "id": 1, "po_id": 1, "acquired.ref_id": 1, "last_transfer.ref_id": 1, "product_id": 1, "returned_from_customer_ids": 1,
         "length_remaining": 1, "reserved_ref": 1, "length_reservations": 1, "status": 1, "lot": 1, "dye_lot": 1}).to_list(None) if k["$in"] else []


async def dipegang(dok: Iterable[Dok], product_ids: Iterable[str], order_ids: Iterable[str],
                   rolls: Optional[List[Dict[str, Any]]] = None) -> Dict[Tuple[str, str, Dok], float]:
    """{(pesanan, barang, kedatangan): panjang roll kedatangan itu yang sekarang dipegang pesanannya}. `rolls` = potret
    `roll_dipegang` yang sudah dibaca pemanggil."""
    ids, out = set(order_ids), {}
    tanda = await penanda_roll(dok)
    if not tanda or not ids:
        return out
    for r in await roll_dipegang(product_ids, ids) if rolls is None else rolls:
        d = asal_roll(r, tanda)
        isi = [((r.get("reserved_ref") or {}).get("id"), r.get("length_remaining")),
               *(((b.get("ref") or {}).get("id"), b.get("qty")) for b in r.get("length_reservations") or [])] if d else []
        for so, n in isi:
            if so in ids:
                out[(so, r["product_id"], d)] = round(out.get((so, r["product_id"], d), 0.0) + float(n or 0), 4)
    return out


async def _siap(ids: List[str], hak: Any = None) -> Dict[Tuple[str, str, str, str], float]:
    """{(sumber, dokumen, barang, PT): panjang roll bebas yang disimpan untuk pemilik janjinya} (`hak_roll`): pintu yang sama
    dengan pencadangannya, jadi roll yang tidak layak untuk pemiliknya (mutu, kota, lot) tidak dihitung."""
    from services import hak_roll
    out: Dict[Tuple[str, str, str, str], float] = {}
    for b in (hak or await hak_roll.hitung(ids)).bagian:
        if b["dok"] != hak_roll.STOK:
            k = (*b["dok"], b["product_id"], b["entity_id"])
            out[k] = round(out.get(k, 0.0) + b["qty"], 2)
    return out


def _dari_stok(hak: Any, kurang: Dict[Tuple[str, str], Dict[str, float]]) -> List[Dict[str, Any]]:
    """Baris tahap `siap` untuk stok bebas yang menjadi bagian pesanan yang menunggu; `kurang` dikurangi sebesar itu, jadi barang
    yang akan datang tidak ikut dijanjikan untuk jumlah yang sama."""
    from services import hak_roll
    per: Dict[Tuple[str, str], Dict[str, float]] = {}
    for b in hak.bagian:
        k = (b["product_id"], b["entity_id"])
        sisa = kurang.get(k, {}).get(b["so_id"], 0.0)
        n = min(b["qty"], sisa)
        if b["dok"] == hak_roll.STOK and n > EPS:
            kurang[k][b["so_id"]] = round(sisa - n, 4)
            isi = per.setdefault(k, {})
            isi[b["so_id"]] = round(isi.get(b["so_id"], 0.0) + n, 2)
    return [{**_baris_tahap(SIAP, *hak_roll.STOK, "", "", pid, pt, "", "", sum(isi.values())), "qty_terikat": round(sum(isi.values()), 2),
             "label": "stok gudang", "qty_bebas": 0.0, "bound_so": True, "untuk": (bagi := [{"so_id": so, "qty": n} for so, n in isi.items()]),
             "dijanjikan": bagi}
            for (pid, pt), isi in per.items()]


async def _dipindah(janji: Janji) -> Dict[Tuple[str, str, str, str, str], float]:
    """{(sumber, dokumen, barang, PT, gudang tujuan): panjang roll kedatangan yang dijanjikan dan sedang dipindah ke gudang
    simpannya}. Dulu selama perintah putaway berjalan pesanannya tertulis "belum ada pasokan", padahal barangnya di gudang."""
    tanda = await penanda_roll({k[:2] for k in janji})
    pa: Dict[str, str] = {}
    out: Dict[Tuple[str, str, str, str, str], float] = {}
    if not tanda:
        return out
    rolls = await db.inventory_rolls.find(
        {"product_id": {"$in": sorted({k[2] for k in janji})}, "status": {"$in": ["available", "in_transit_transfer"]},
         "active_movement.type": "putaway", "length_remaining": {"$gt": EPS}, **saring_asal(tanda)},
        {"_id": 0, "po_id": 1, "acquired.ref_id": 1, "last_transfer.ref_id": 1, "returned_from_customer_ids": 1, "product_id": 1,
         "owner_entity_id": 1, "warehouse_id": 1, "length_remaining": 1, "length_reserved": 1, "active_movement.id": 1}).to_list(None)
    if rolls:
        pa = {p["id"]: p.get("to_warehouse_id") or "" async for p in db.putaway_orders.find(
            {"id": {"$in": sorted({r["active_movement"]["id"] for r in rolls})}}, {"_id": 0, "id": 1, "to_warehouse_id": 1})}
    for r in rolls:
        d = asal_roll(r, tanda)
        k = (*(d or ("", "")), r["product_id"], r.get("owner_entity_id") or "",
             pa.get(r["active_movement"]["id"]) or r.get("warehouse_id") or "")
        if k[:4] in janji:
            out[k] = round(out.get(k, 0.0) + float(r["length_remaining"]) - float(r.get("length_reserved") or 0), 2)
    return out


async def _sedang_diproses(ids: List[str]) -> set:
    """{(sumber, dokumen)} yang penerimaan atau periksa mutunya sedang berjalan: rollnya sudah berubah tetapi jumlah di dokumennya
    belum (atau sebaliknya), jadi dihitung sekarang hasilnya dua kali atau kurang."""
    from services.stock_figures import RUNNING_MKO_STATUSES
    out = set()
    async for t in db.wms_tasks.find({"flow_type": "inbound", "product_id": {"$in": ids}, "saga_lock": {"$exists": True}},
                                     {"_id": 0, "po_id": 1, "mko_id": 1}):
        out.add(("makloon", t["mko_id"]) if t.get("mko_id") else ("po", t.get("po_id") or ""))
    async for m in db.makloon_orders.find({"status": {"$in": RUNNING_MKO_STATUSES}, "saga_lock": {"$exists": True}}, {"_id": 0, "id": 1}):
        out.add(("makloon", m["id"]))
    pasangan = [t["interco_pair_id"] async for t in db.warehouse_transfers.find(
        {"status": "waiting_approval", "saga_lock": {"$exists": True}, "interco_pair_id": {"$nin": [None, ""]}},
        {"_id": 0, "interco_pair_id": 1})]
    if pasangan:
        async for d in db.interco_transactions.find({"pair_id": {"$in": pasangan}, "role": "buyer"}, {"_id": 0, "id": 1}):
            out.add(("interco", d["id"]))
    return out


async def sidik(ids: List[str]) -> Any:
    """Penanda keadaan roll barang-barang ini di luar dokumen yang sedang diproses. Berbeda sebelum dan sesudah menghitung =
    yang dibaca bukan satu keadaan (periksa mutu, penerimaan, atau pengisian menyela), jadi hitungannya tidak boleh disimpan."""
    diproses = await _sedang_diproses(ids)
    tanda = await penanda_roll(diproses)
    g = await db.inventory_rolls.aggregate([
        {"$match": {"product_id": {"$in": list(ids)}, **({"$nor": saring_asal(tanda)["$or"]} if tanda else {})}},
        {"$group": {"_id": None, "n": {"$sum": 1}, "terakhir": {"$max": "$updated_at"}, "panjang": {"$sum": "$length_remaining"}}}]).to_list(1)
    return diproses, [(x["n"], x["terakhir"], round(float(x["panjang"] or 0), 2)) for x in g]


async def _boleh(syarat: Dict[Tuple[str, str], Dict[str, str]]):
    """(pesanan, baris kedatangan) → boleh dijanjikan: kota ambil toko dan grade wajib, aturan yang sama dengan pengambilannya."""
    from services.kota import sama_kota
    from services.roll_service import _gudang_alokasi
    whs = await _gudang_alokasi() if any(s["kota"] for s in syarat.values()) else {}

    def boleh(so: str, r: Dict[str, Any]) -> bool:
        s = syarat.get((so, r["product_id"]))
        if not s or r.get("tahap") in (SIAP, DIPROSES):
            return True
        if s["grade"] not in GRADE_DATANG:
            return False
        return not (s["kota"] and r.get("warehouse_id") in whs) or sama_kota(whs[r["warehouse_id"]].get("_kota"), s["kota"])
    return boleh


async def baris(product_ids: Iterable[str], *, include_tentative: bool = False, pesanan: Optional[List[Dict[str, Any]]] = None,
                pegang: Optional[List[Dict[str, Any]]] = None, hak: Any = None) -> List[Dict[str, Any]]:
    """Semua pasokan (`stock_figures.incoming_rows`, didahului yang menunggu periksa mutu) + `qty_terikat`, `qty_bebas`,
    `bound_so` (tidak ada sisa bebas), dan `untuk` = pesanan mana yang menunggu bagiannya ([{so_id, qty}]; dipakai layar Keep
    & Pending, G5-C). Selalu dihitung dari SEMUA sumber supaya hasilnya sama di layar mana pun; pemanggil menyaring
    sesudahnya. `pesanan` + `pegang` = potret `pesanan_menunggu` dan `roll_dipegang` milik yang akan menyimpan hasilnya
    (`alokasi_pesanan.segarkan_ikatan`). `hak` = `hak_roll.hitung(product_ids)` yang sudah dihitung pemanggil."""
    from services.stock_figures import incoming_rows
    ids = [p for p in dict.fromkeys(product_ids or []) if p]
    if not ids:
        return []
    diproses = await _sedang_diproses(ids)
    rows = [*await di_karantina(ids), *await incoming_rows(ids, include_tentative=include_tentative, sources=SUMBER),
            *await _setuju_ulang(ids)]
    kurang, janji, syarat = await _kekurangan(ids, pesanan, pegang)
    if kurang and hak is None:
        from services import hak_roll
        hak = await hak_roll.hitung(ids)
    siap = await _siap(ids, hak) if janji else {}
    dari_stok = _dari_stok(hak, kurang) if kurang else []
    rows = [r for r in rows if (r["source"], r["doc_id"]) not in diproses]
    for (sumber, dok, pid, pt), daftar in janji.items():
        sisa = round(sum(j["qty"] for j in daftar) - siap.get((sumber, dok, pid, pt), 0.0), 2)
        if (sumber, dok) in diproses and sisa > EPS:
            rows.insert(0, {**_baris_tahap(DIPROSES, sumber, dok, daftar[0]["number"], "", pid, pt, "", daftar[0]["eta"], sisa)})
    for (sumber, dok, pid, pt, gudang), n in (await _dipindah(janji) if janji else {}).items():
        sisa = round(sum(j["qty"] for j in janji[(sumber, dok, pid, pt)]) - siap.get((sumber, dok, pid, pt), 0.0), 2)
        if (sumber, dok) not in diproses and min(n, sisa) > EPS:   # hanya untuk pemilik janjinya: selebihnya bukan kedatangan
            nomor = next((j["number"] for j in janji[(sumber, dok, pid, pt)]), "")
            rows.insert(0, _baris_tahap(DIPINDAH, sumber, dok, nomor, "", pid, pt, gudang, "", min(n, sisa)))
    for (sumber, dok, pid, pt), n in siap.items():
        nomor = next((j["number"] for j in janji.get((sumber, dok, pid, pt), [])), "")
        rows.insert(0, _baris_tahap(SIAP, sumber, dok, nomor, "", pid, pt, "", "", n))
    if not rows:
        return dari_stok
    boleh_untuk = await _boleh(syarat)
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
        n, boleh = max(n, 0.0), boleh_untuk(siapa, r)
        if not boleh and siapa in per and n > EPS:   # disebut di pesanannya: barangnya ada, tetapi tiba di kota lain
            r.setdefault("kota_lain", []).append({"so_id": siapa, "qty": round(min(n, per[siapa]), 2)})
        if jenis != "khusus" and not boleh:
            return 0.0
        r["qty_terikat"] = round(r["qty_terikat"] + n, 4)
        if siapa in per and boleh:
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
        if r.get("tahap") in (SETUJU_ULANG, DIPROSES):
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
                if n > 0 and boleh_untuk(so, r):
                    r["qty_terikat"], per[so] = round(r["qty_terikat"] + n, 4), round(per[so] - n, 4)
                    untuk(r, so, n)
        r["qty_terikat"] = round(r["qty_terikat"], 2)
        r["qty_bebas"] = round(max(r["qty"] - r["qty_terikat"], 0.0), 2)
        r["bound_so"] = r["qty_bebas"] <= EPS
    return dari_stok + rows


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


def yang_dilepas(order: Dict[str, Any]) -> Dict[str, float]:
    """{barang: jumlah yang rollnya dilepas orang dan belum dipesan ulang}."""
    out: Dict[str, float] = {}
    for b in order.get("backorders") or []:
        if b.get("stok_sejak") and b.get("status") != "fulfilled" and float(b.get("backorder_qty") or 0) > EPS:
            out[b.get("product_id") or ""] = round(out.get(b.get("product_id") or "", 0.0) + float(b["backorder_qty"]), 2)
    return out


async def pasokan_pesanan(order: Dict[str, Any], rows: Optional[List[Dict[str, Any]]] = None,
                          bebas: Optional[Dict[Tuple[str, str], float]] = None) -> List[Dict[str, Any]]:
    """Per barang yang kurang di satu pesanan: berapa yang ditutup kedatangan (yang mana, kapan), berapa yang rollnya sudah
    ada tetapi menunggu persetujuan toko (lot lain), berapa yang rollnya dilepas orang dan belum dipesan ulang (PP-28: hanya sebanyak
    stok yang masih bebas untuknya, `hak_roll.sisa_dilepas`; `bebas` = hasilnya bila pemanggil sudah menghitung untuk banyak pesanan), dan berapa
    yang belum ada pasokannya. Satu bentuk untuk jawaban simpan pesanan, rincian pesanan, dan layar mana pun yang menyebut Pending."""
    from services.backorder_service import ACTIVE
    kurang = kekurangan_pesanan(order) if order.get("status") in ACTIVE else {}
    if not kurang:
        return []
    rows = await baris(kurang) if rows is None else rows
    dilepas = yang_dilepas(order)
    if dilepas and bebas is None:
        from services import hak_roll
        bebas = await hak_roll.sisa_dilepas(sorted(dilepas))
    nama = {i.get("product_id"): i for i in order.get("items") or []}
    out = []
    for pid, n in kurang.items():
        datang = [{"source": r["source"], "doc_id": r["doc_id"], "label": r["label"], "number": r.get("number") or "",
                   "tahap": r.get("tahap") or "", "eta": str(r.get("eta") or "")[:10], "qty": bagian(r, order["id"])}
                  for r in rows if r["product_id"] == pid and bagian(r, order["id"]) > EPS]
        ada, it = round(sum(d["qty"] for d in datang), 2), nama.get(pid) or {}
        lot = min(sum(float((b.get("lot_hold") or {}).get("qty") or 0) for b in order["backorders"]
                      if b.get("product_id") == pid and b.get("status") != "fulfilled"), max(n - ada, 0.0))
        lepas = min(dilepas.get(pid, 0.0), (bebas or {}).get((order["id"], pid), 0.0), max(n - ada - lot, 0.0))
        out.append({"product_id": pid, "product_name": it.get("product_name") or "", "sku": it.get("sku") or "",
                    "unit": it.get("base_unit") or it.get("unit") or "", "kurang": n, "dari_kedatangan": ada,
                    "ditahan_lot": round(lot, 2), "dilepas": round(lepas, 2), "belum_ada_pasokan": round(max(n - ada - lot - lepas, 0.0), 2),
                    "kedatangan": datang})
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
