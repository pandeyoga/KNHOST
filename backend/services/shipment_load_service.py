"""G1-E (SJ-1 + SJ-2) — **MUATAN**: satu nomor Surat Jalan = satu SO × satu gudang × satu kendaraan.

Keputusan pemilik §O13 (29 Nov): T1 satu SJ = satu SO × satu truk; T2 SO dari dua gudang di truk yang sama = dua SJ;
T3 setiap SJ bernomor mandiri + tulisan "Pengiriman ke-n · SO"; T4 packing list = lampiran SJ. Audit sumber
`docs/audit/permintaan-pemilik-2026-11-29/16_dokumen_pengiriman_sj_packing.md` §4.

Dokumen `shipments` TETAP satu per barang per keberangkatan (jurnal pendapatan, baris tagihan per nomor, retur per roll,
dan gate per dokumen bergantung padanya — tidak diubah). Muatan = gabungan dokumen bernomor sama:

* **kunci** `(entity_id, shipment_no → batch_id → id)` — sama dengan kelompok SJ di rancangan kartu pihak §6;
* **kepala** = dokumen terawal (`created_at`, lalu `id`) — dipakai sebagai `source_id` cetak & tanda tangan elektronik,
  sehingga SJ ke-1 yang sudah ditandatangani tidak berubah saat SJ ke-2 terbit (dulu SJ terikat SO: gap G4);
* **"Pengiriman ke-n"** = urutan nomor SJ pesanan itu menurut waktu terbit. Nomor urut SJ yang dibatalkan dipakai SJ
  berikutnya, dan nomor urut yang sudah tercetak tidak pernah bergeser (`urutan`);
* **status muatan** = tahap paling belakang di antara dokumennya (belum diangkut < disiapkan < dimuat < di jalan <
  diterima); gagal kirim menang.

Semua pemakai (cetak SJ & lampiran, Rekap Pengiriman, manifest, daftar SJ belum diangkut, Perjalanan Pesanan, layar
rincian pesanan & Ambil & Kirim) membaca modul ini — satu sumber. Tidak ada harga maupun biaya roll di keluaran modul ini.
"""
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from core_utils import qty_num_id, safe_doc
from db import db

INACTIVE = ("cancelled", "void", "voided")      # = so_delivery_service.SJ_INACTIVE (penyaring; belum ada penulisnya)
POD_DONE = ("delivered", "completed")
# Tahap muatan dari status logistik dokumennya (urut maju). "" = keluar gudang, belum ada pengiriman logistik.
STAGES = ("", "prepared", "loaded", "in_transit", "delivered")
STAGE_LABEL = {"": "Belum diangkut", "prepared": "Disiapkan", "loaded": "Dimuat", "in_transit": "Dalam perjalanan",
               "delivered": "Diterima", "failed": "Gagal kirim"}
_SUMMARY_DROP = ("rolls", "_id")


def load_key(doc: Dict[str, Any]) -> Tuple[str, str]:
    return (doc.get("entity_id") or "", doc.get("shipment_no") or doc.get("batch_id") or doc.get("id") or "")


def _order(doc: Dict[str, Any]) -> Tuple[str, str]:
    return (str(doc.get("created_at") or ""), str(doc.get("id") or ""))


def head_of(docs: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    return min(docs, key=_order)


def stage_of(doc: Dict[str, Any]) -> str:
    lst = doc.get("logistics_status") or ""
    if lst == "failed":
        return "failed"
    if doc.get("status") == "delivered" or lst in POD_DONE:
        return "delivered"
    return lst if lst in STAGES else ""


def load_stage(docs: Iterable[Dict[str, Any]]) -> str:
    stages = [stage_of(d) for d in docs]
    if not stages:
        return ""
    if "failed" in stages:
        return "failed"
    return min(stages, key=STAGES.index)


def _qty_text(pairs: Iterable[Tuple[float, str]]) -> str:
    agg: Dict[str, float] = {}
    for q, u in pairs:
        agg[(u or "").strip()] = agg.get((u or "").strip(), 0.0) + float(q or 0)
    return " + ".join(f"{qty_num_id(v)} {u}".strip() for u, v in agg.items() if v) or "0"


def _roll_count(doc: Dict[str, Any]) -> Optional[int]:
    if doc.get("rolls"):
        return len(doc["rolls"])
    n = doc.get("qty_rolls")
    return int(n) if isinstance(n, (int, float)) and not isinstance(n, bool) else None


def _jumlah(doc: Dict[str, Any]) -> float:
    """Jumlah satu dokumen: `qty` (pengiriman penjualan) atau `quantity` (kirim balik retur)."""
    return float(doc.get("qty") or doc.get("quantity") or 0)


def _satuan(doc: Dict[str, Any]) -> str:
    return doc.get("unit") or next((r["unit"] for r in doc.get("rolls") or [] if r.get("unit")), "")


def summarize(docs: Sequence[Dict[str, Any]], *, seq: Optional[int] = None,
              rolls: Optional[Sequence[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Ringkasan satu muatan (tanpa biaya): kepala, barang, jumlah, roll, tahap. `rolls` (hasil `roll_rows`) dipakai untuk
    dokumen yang tidak menyebut barangnya (kirim balik retur): barang dihitung dari roll yang dimuat."""
    docs = sorted(docs, key=_order)
    head = docs[0]
    products: Dict[str, Dict[str, Any]] = {}
    tanpa_barang = {d["id"] for d in docs if not d.get("product_id")} if rolls else set()
    for r in rolls or []:
        if r["shipment_id"] in tanpa_barang:
            p = products.setdefault(r["product_id"] or "-", {
                "product_id": r["product_id"], "product_name": r["product_name"], "sku": r["sku"],
                "qty": 0.0, "unit": r["unit"], "rolls": 0})
            p["qty"], p["rolls"] = round(p["qty"] + r["length"], 2), p["rolls"] + 1
    for d in docs:
        if d["id"] in tanpa_barang and d.get("rolls"):
            continue
        p = products.setdefault(d.get("product_id") or d["id"], {
            "product_id": d.get("product_id", ""), "product_name": d.get("product_name", ""), "sku": d.get("sku", ""),
            "qty": 0.0, "unit": _satuan(d), "rolls": None})
        p["qty"] = round(p["qty"] + _jumlah(d), 2)
        n = _roll_count(d)
        if n is not None:
            p["rolls"] = (p["rolls"] or 0) + n
    units = {_satuan(d) for d in docs}
    counts = [_roll_count(d) for d in docs]
    plist = list(products.values())
    stage = load_stage(docs)
    lead = plist[0]["product_name"] if plist else ""
    return {
        "id": head["id"], "head_id": head["id"], "shipment_no": head.get("shipment_no") or "",
        "shipment_ids": [d["id"] for d in docs], "lines": len(docs),
        "order_id": head.get("order_id", ""), "order_number": head.get("order_number", ""),
        "entity_id": head.get("entity_id", ""), "warehouse_id": head.get("warehouse_id", ""),
        "warehouse_name": head.get("warehouse_name", ""), "products": plist,
        "product_name": lead if len(plist) <= 1 else f"{lead} + {len(plist) - 1} barang lain",
        "qty": round(sum(_jumlah(d) for d in docs), 2) if len(units) == 1 else None,
        "unit": next(iter(units)) if len(units) == 1 else "",
        "qty_text": _qty_text((_jumlah(d), _satuan(d)) for d in docs),
        "qty_rolls": sum(c for c in counts if c is not None) if any(c is not None for c in counts) else None,
        "is_partial": any(d.get("is_partial") for d in docs),
        "status": "cancelled" if all(d.get("status") in INACTIVE for d in docs) else (head.get("status") or ""),
        "stage": stage, "stage_label": STAGE_LABEL.get(stage, stage),
        "logistics_id": head.get("logistics_id") or "", "logistics_number": head.get("logistics_number") or "",
        "logistics_status": head.get("logistics_status") or "",
        "created_at": head.get("created_at", ""), "created_by": head.get("created_by", ""),
        "seq": seq,
    }


def group_docs(rows: Iterable[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """Kelompok dokumen per kunci muatan, urutan kemunculan pertama dipertahankan."""
    groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault(load_key(r), []).append(r)
    return list(groups.values())


def group_rows(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Baris per dokumen → satu baris per nomor SJ: kolom baris kepala (mis. nama pelanggan hasil pengayaan) + ringkasan
    muatan. Dipakai daftar "SJ belum diangkut" (Logistik) dan Pusat Dokumen."""
    out = []
    for g in group_docs(rows):
        head = head_of(g)
        base = {k: v for k, v in head.items() if k not in _SUMMARY_DROP}
        out.append(safe_doc({**base, **summarize(g)}))
    return out


async def siblings(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Semua dokumen satu muatan (kepala dulu). Dokumen tanpa nomor/batch = muatan sendiri."""
    if doc.get("shipment_no"):
        q: Dict[str, Any] = {"shipment_no": doc["shipment_no"]}
        q.update({"entity_id": doc["entity_id"]} if doc.get("entity_id") else {"order_id": doc.get("order_id")})
    elif doc.get("batch_id"):
        q = {"batch_id": doc["batch_id"]}
    else:
        return [doc]
    rows = await db.shipments.find(q, {"_id": 0}).to_list(500)
    return sorted(rows or [doc], key=_order)


async def _order_docs(order_id: str, projection: Optional[Dict[str, int]] = None) -> List[Dict[str, Any]]:
    return await db.shipments.find({"order_id": order_id}, projection or {"_id": 0}).sort(
        [("created_at", 1), ("id", 1)]).to_list(2000)


def urutan(groups: Iterable[Sequence[Dict[str, Any]]]) -> Dict[Tuple[str, str], int]:
    """{kunci muatan: ke-n}. Tiap SJ memakai angka terkecil yang tidak sedang dipakai SJ lain yang masih berlaku saat ia
    terbit: pengganti SJ batal meneruskan angkanya, sedangkan SJ yang sudah terbit tidak berganti angka."""
    pakai: List[Tuple[int, str]] = []        # (angka, dibatalkan pada; "~" = masih berlaku)
    out: Dict[Tuple[str, str], int] = {}
    for h in sorted((head_of(g) for g in groups), key=_order):
        berlaku = {n for n, sampai in pakai if sampai > str(h.get("created_at") or "")}
        n = next(i for i in range(1, len(berlaku) + 2) if i not in berlaku)
        out[load_key(h)] = n
        pakai.append((n, str((h.get("batal") or {}).get("pada") or "") if h.get("status") in INACTIVE else "~"))
    return out


async def seq_of(doc: Dict[str, Any]) -> int:
    """Urutan "Pengiriman ke-n" muatan dokumen ini di antara nomor SJ pesanannya (`urutan`)."""
    rows = await _order_docs(doc.get("order_id", ""), {"_id": 0, "id": 1, "entity_id": 1, "shipment_no": 1,
                                                       "batch_id": 1, "created_at": 1, "status": 1, "batal.pada": 1})
    return urutan(group_docs(rows)).get(load_key(doc), 1)


async def nomor_berikut(order_id: str) -> int:
    """Urutan surat jalan berikutnya pesanan ini: untuk lembar yang dicetak sebelum suratnya berlaku."""
    rows = await _order_docs(order_id, {"_id": 0, "id": 1, "entity_id": 1, "shipment_no": 1, "batch_id": 1, "created_at": 1, "status": 1, "batal.pada": 1})
    return max(urutan(group_docs(rows)).values(), default=0) + 1


async def lg_info(logistics_ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    """Kendaraan/sopir/ekspedisi pengiriman logistik — untuk SJ dan Rekap ("dari LG bila ada")."""
    ids = [i for i in dict.fromkeys(logistics_ids) if i]
    if not ids:
        return {}
    from services.logistics_service import MODES
    out = {}
    async for d in db.logistics_deliveries.find({"id": {"$in": ids}}, {
            "_id": 0, "id": 1, "number": 1, "mode": 1, "vehicle_plate": 1, "driver_name": 1, "courier_name": 1,
            "service_level": 1, "tracking_no": 1, "status": 1}):
        if d.get("mode") == "self_pickup":
            carrier = "Diambil pelanggan"
        elif d.get("mode") == "expedition":
            carrier = " · ".join(x for x in (d.get("courier_name") or "Ekspedisi", d.get("service_level"),
                                             f"resi {d['tracking_no']}" if d.get("tracking_no") else "") if x)
        else:
            carrier = " · ".join(x for x in (d.get("vehicle_plate"), d.get("driver_name")) if x) or "Armada sendiri"
        out[d["id"]] = {**d, "mode_label": MODES.get(d.get("mode"), d.get("mode") or ""), "carrier": carrier}
    return out


async def loads_for_order(order_id: str) -> List[Dict[str, Any]]:
    """Semua muatan satu pesanan, urut "Pengiriman ke-1 … ke-n", berikut pengangkutnya bila sudah ada."""
    return await _rincikan(sorted(group_docs(await _order_docs(order_id)), key=lambda g: _order(head_of(g))))


async def load_of(ship: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Muatan yang memuat Surat Jalan `ship` (satu baris). SJ tanpa pesanan (kirim balik retur) berdiri sendiri."""
    if ship.get("order_id"):
        return [x for x in await loads_for_order(ship["order_id"]) if ship["id"] in x["shipment_ids"]]
    return await _rincikan([await siblings(ship)])


async def _rincikan(groups: List[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    ke = urutan(groups)
    out = [summarize(g, seq=ke[load_key(g[0])]) for g in groups]
    lgs = await lg_info(x["logistics_id"] for x in out)
    from services.logistics_service import lengkapi_tujuan
    kepala = {r["id"]: r for r in await lengkapi_tujuan([dict(head_of(g)) for g in groups])}
    for x in out:
        x.update({k: (kepala.get(x["id"]) or {}).get(k) or "" for k in ("customer_name", "shipping_address", "delivery_date", "pickup_date", "fulfillment_method")})
    from services.roll_ditolak_pesanan import tanda_banyak   # G3-C — rollnya ditolak sesudah surat jalannya terbit
    isi = {x["id"]: {r.get("roll_id") for d in g for r in d.get("rolls") or []} for x, g in zip(out, groups) if x["stage"] in ("", "prepared", "loaded")}
    ditolak = await tanda_banyak(r for ids in isi.values() for r in ids)
    for x in out:
        x["ditolak"] = [{"roll_no": t["roll_no"], "label": t["label"]} for rid, t in ditolak.items() if rid in isi.get(x["id"], ())]
        lg = lgs.get(x["logistics_id"])
        x["logistics"] = ({k: lg.get(k) for k in ("number", "mode", "mode_label", "vehicle_plate", "driver_name",
                                                  "courier_name", "tracking_no", "status", "carrier")} if lg else None)
    return out


async def roll_rows(docs: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Baris roll muatan (urut dokumen lalu urut muat): nomor roll tercetak, lot, warna, grade & berat dari master roll
    bila ada — bahan packing list (lampiran SJ) dan status roll Rekap. Tanpa biaya roll."""
    docs = sorted(docs, key=_order)
    rids = [r["roll_id"] for d in docs for r in (d.get("rolls") or []) if r.get("roll_id")]
    master = {r["id"]: r async for r in db.inventory_rolls.find(
        {"id": {"$in": rids}}, {"_id": 0, "id": 1, "roll_no": 1, "grade": 1, "weight_kg": 1, "lot": 1,
                                "product_id": 1, "unit": 1})} if rids else {}
    # Kirim balik retur tidak menyebut barang di dokumennya → barang diambil dari master roll.
    pids = list({d.get("product_id") for d in docs if d.get("product_id")}
                | {m["product_id"] for m in master.values() if m.get("product_id")})
    prods = {p["id"]: p async for p in db.products.find(
        {"id": {"$in": pids}}, {"_id": 0, "id": 1, "color": 1, "name": 1, "sku": 1})} if pids else {}
    out = []
    for d in docs:
        for r in d.get("rolls") or []:
            m = master.get(r.get("roll_id"), {})
            kg = m.get("weight_kg")
            pid = d.get("product_id") or m.get("product_id") or ""
            prod = prods.get(pid, {})
            out.append({"roll_id": r.get("roll_id", ""), "roll_no": m.get("roll_no") or r.get("roll_no") or r.get("roll_id", ""),
                        "product_id": pid, "product_name": d.get("product_name") or prod.get("name") or "",
                        "sku": d.get("sku") or prod.get("sku") or "", "color": prod.get("color") or "",
                        "lot": r.get("lot") or m.get("lot") or "", "grade": m.get("grade") or "",
                        "weight_kg": float(kg) if isinstance(kg, (int, float)) and kg else None,
                        "length": float(r.get("length") or r.get("qty") or 0),
                        "unit": r.get("unit") or d.get("unit") or m.get("unit") or "",
                        "shipment_no": d.get("shipment_no", ""), "shipment_id": d["id"]})
    return out


async def with_unassigned_siblings(ships: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """SJ-2 — satu nomor SJ hanya naik SATU kendaraan: memilih satu baris SJ ikut membawa seluruh baris bernomor sama
    yang belum diangkut. Baris yang sudah diangkut pengiriman lain (SJ lama yang terlanjur terbelah) tidak ditarik."""
    have = {s["id"] for s in ships}
    ors = [{"shipment_no": s["shipment_no"], **({"entity_id": s["entity_id"]} if s.get("entity_id")
                                                 else {"order_id": s.get("order_id")})}
           for s in ships if s.get("shipment_no")]
    if not ors:
        return list(ships)
    extra = await db.shipments.find({"$or": ors, "logistics_id": {"$in": [None, ""]}, "id": {"$nin": list(have)}},
                                    {"_id": 0, "rolls": 0}).to_list(500)
    return list(ships) + [e for e in extra if e.get("status") not in INACTIVE]
