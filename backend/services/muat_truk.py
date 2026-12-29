"""G4-A — isi satu truk dibandingkan rencananya: barang yang tidak ikut, gudang asalnya, hasil tiap kiriman, dan bagian mana
yang boleh dilihat pembacanya. Dibaca `perjalanan_service`; modul ini tidak menulis apa pun.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from core_utils import qty_num_id
from db import db
from services import rencana_kirim as rk

EPS = 0.01
#: status pengiriman → keadaan kiriman di perjalanan itu
HASIL = {"prepared": "sj", "loaded": "sj", "in_transit": "jalan", "delivered": "selesai", "completed": "selesai", "failed": "gagal"}


# ── kurang muat ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def _jatah_lain(m: Dict[str, Any], perjalanan_id: str, faktor: Dict[str, tuple], lain: List[Dict[str, Any]]) -> Dict[str, float]:
    """{barang: jumlah} kiriman ini yang dibawa atau dijatahkan ke armada lain."""
    out: Dict[str, float] = {}
    per: Dict[str, Dict[str, float]] = {}
    for s in lain:
        x = per.setdefault(s.get("perjalanan_id") or "", {})
        x[s["product_id"]] = x.get(s["product_id"], 0.0) + float(s.get("qty") or 0)
    async for p in db.perjalanan_kirim.find({"status": "disusun", "id": {"$ne": perjalanan_id}, "muatan.order_id": m["order_id"]},
                                            {"_id": 0, "id": 1, "muatan": 1}):
        for y in p["muatan"]:
            if y["order_id"] == m["order_id"] and y["rencana_id"] == m["rencana_id"] and p["id"] not in per:      # yang sudah bersurat jalan: menurut surat jalannya
                x, jatah = per.setdefault(p["id"], {}), {}
                for b in y.get("baris") or []:
                    if b["line_id"] in faktor:
                        pid, f = faktor[b["line_id"]]
                        jatah[pid] = jatah.get(pid, 0.0) + float(b["qty"]) * f
                for pid, q in jatah.items():
                    x[pid] = max(x.get(pid, 0.0), q)
    for x in per.values():
        for pid, q in x.items():
            out[pid] = out.get(pid, 0.0) + q
    return out


async def _truk_berikutnya(m: Dict[str, Any], perjalanan_id: str, faktor: Dict[str, tuple], sj: List[Dict[str, Any]]) -> Dict[str, float]:
    """{barang: jumlah} yang sudah disusun ke truk lain dan surat jalannya belum terbit: bukan barang yang tertinggal. Truk yang membawa
    semua sisanya = tak terbatas."""
    out: Dict[str, float] = {}
    keluar = {s.get("perjalanan_id") for s in sj}
    async for p in db.perjalanan_kirim.find({"status": "disusun", "id": {"$ne": perjalanan_id}, "muatan.order_id": m["order_id"]}, {"_id": 0, "id": 1, "muatan": 1}):
        for y in p["muatan"] if p["id"] not in keluar else ():
            if y["order_id"] == m["order_id"] and y["rencana_id"] == m["rencana_id"]:
                for pid, q in ([(faktor[b["line_id"]][0], float(b["qty"]) * faktor[b["line_id"]][1]) for b in y["baris"] if b["line_id"] in faktor]
                               if y.get("baris") else [(pid, float("inf")) for pid, _ in faktor.values()]):
                    out[pid] = out.get(pid, 0.0) + q
    return out


async def kurang(m: Dict[str, Any], perjalanan_id: str) -> List[Dict[str, Any]]:
    """Barang satu muatan yang direncanakan naik truk ini tetapi tidak ada di surat jalannya, beserta roll yang tertinggal.
    Kosong bila surat jalannya belum terbit (itu ditolak tersendiri) atau tidak ada lagi barangnya."""
    from services.rencana_keadaan import _sj_kiriman
    from services.shipment_service import picked_roll_ids
    order = await db.sales_orders.find_one({"id": m["order_id"]}, {"_id": 0}) or {}
    r = rk.satu(order, m["rencana_id"]) if order else None
    if not r:
        return []
    sj = await _sj_kiriman(order, r["id"])
    ulang = set(m.get("kirim_ulang") or [])
    ikut = [s for s in sj if s.get("perjalanan_id") == perjalanan_id or s.get("logistics_id") in ulang]
    if not ikut:
        return []
    faktor = {b["line_id"]: (b["product_id"], float(b["qty_dasar"]) / float(b["qty"]) if float(b["qty"]) else 1.0) for b in r["baris"]}
    mau: Dict[str, float] = {}
    if m.get("baris"):
        for b in m["baris"]:
            if b["line_id"] in faktor:
                pid, f = faktor[b["line_id"]]
                mau[pid] = mau.get(pid, 0.0) + float(b["qty"]) * f
    else:
        for b in r["baris"]:
            mau[b["product_id"]] = mau.get(b["product_id"], 0.0) + float(b["qty_dasar"])
        for pid, q in (await _jatah_lain(m, perjalanan_id, faktor, [s for s in sj if s not in ikut])).items():
            mau[pid] = mau.get(pid, 0.0) - q
    for s in ikut:
        mau[s["product_id"]] = mau.get(s["product_id"], 0.0) - float(s.get("qty") or 0)
    tugas = [t async for t in db.wms_tasks.find({"order_id": order["id"], "flow_type": "outbound", "status": {"$ne": "cancelled"},
                                                 **({"rencana_id": r["id"]} if rk.dipecah(order) else {})}, {"_id": 0})]
    sisa: Dict[str, float] = {}
    for t in tugas:
        sisa[t["product_id"]] = sisa.get(t["product_id"], 0.0) + float(t.get("quantity") or 0) - float(t.get("shipped_qty") or 0)
    for b in order.get("backorders") or []:
        if b.get("status") != "fulfilled":
            sisa[b["product_id"]] = sisa.get(b["product_id"], 0.0) + float(b.get("backorder_qty") or 0)
    berikut = await _truk_berikutnya(m, perjalanan_id, faktor, sj)
    tinggal = {pid: min(q, sisa.get(pid, 0.0) - berikut.get(pid, 0.0)) for pid, q in mau.items()}
    tinggal = {pid: round(q, 2) for pid, q in tinggal.items() if q > EPS}
    if not tinggal:
        return []
    termuat = {x.get("roll_id") for s in sj for x in s.get("rolls") or []}
    alok = {a.get("id"): a for a in order.get("allocations") or []}
    rolls: Dict[str, List[Dict[str, Any]]] = {}
    for t in tugas:
        if t["product_id"] in tinggal:
            diambil = set(picked_roll_ids(t))
            entri = {e["roll_id"]: float(e.get("length") or 0) for e in (alok.get(t.get("allocation_id")) or {}).get("rolls") or [] if e.get("roll_id")}
            for rid in dict.fromkeys([*entri, *diambil]):
                if rid not in termuat:
                    rolls.setdefault(t["product_id"], []).append({"roll_id": rid, "panjang": entri.get(rid, 0.0), "diambil": rid in diambil})
    buku = {x["id"]: x async for x in db.inventory_rolls.find({"id": {"$in": [x["roll_id"] for rs in rolls.values() for x in rs]}},
                                                              {"_id": 0, "id": 1, "roll_no": 1, "length_remaining": 1})}
    nama = {b["product_id"]: b for b in r["baris"]}
    return [{"product_id": pid, "product_name": nama[pid]["product_name"], "qty": q, "unit": nama[pid]["satuan_dasar"], "rolls": [
        {"roll_no": buku[x["roll_id"]].get("roll_no") or "", "diambil": x["diambil"],
         "panjang": round(x["panjang"] or float(buku[x["roll_id"]].get("length_remaining") or 0), 2)}
        for x in rolls.get(pid, []) if x["roll_id"] in buku]} for pid, q in tinggal.items() if pid in nama]


def sebut_kurang(rows: Iterable[Dict[str, Any]]) -> str:
    """"Katun 50 meter (roll R-1, R-2), Rayon 12 yard"."""
    return ", ".join(f"{x['product_name']} {qty_num_id(x['qty'])} {x['unit']}".strip()
                     + (f" (roll {', '.join(z['roll_no'] for z in x['rolls'][:6])}{', …' if len(x['rolls']) > 6 else ''})" if x["rolls"] else "")
                     for x in rows)


# ── gudang asal barangnya ───────────────────────────────────────────────────────────────────────────────────────────
async def gudang_muatan(muatan: Iterable[Dict[str, Any]]) -> List[str]:
    """Gudang tempat barang semua kiriman ini diambil."""
    pasang = {(m["order_id"], m["rencana_id"]) for m in muatan}
    out = set()
    async for t in db.wms_tasks.find({"order_id": {"$in": [o for o, _ in pasang]}, "flow_type": "outbound", "status": {"$ne": "cancelled"}},
                                     {"_id": 0, "order_id": 1, "rencana_id": 1, "warehouse_id": 1}):
        if t.get("warehouse_id") and (not t.get("rencana_id") or (t["order_id"], t["rencana_id"]) in pasang):
            out.add(t["warehouse_id"])
    return sorted(out)


async def gudang_asal(ps: Iterable[Dict[str, Any]]) -> Dict[str, str]:
    """{perjalanan: gudang asal}: yang tersimpan, atau gudang surat jalan pertamanya yang masih berlaku. Yang belum punya surat jalan
    tidak disebut. Kiriman ulang memakai surat jalan truk yang gagal."""
    from services.shipment_load_service import INACTIVE
    ps = list(ps)
    out = {p["id"]: p["warehouse_id"] for p in ps if p.get("warehouse_id")}
    kosong = {p["id"]: {d for m in p.get("muatan") or [] for d in m.get("kirim_ulang") or []} for p in ps if p["id"] not in out}
    if not kosong:
        return out
    bawa: Dict[str, set] = {pid: set() for pid in kosong}
    async for d in db.logistics_deliveries.find({"$or": [{"perjalanan_id": {"$in": list(kosong)}}, {"id": {"$in": sorted(set().union(*kosong.values()))}}]},
                                                {"_id": 0, "id": 1, "perjalanan_id": 1, "shipment_ids": 1}):
        for pid, ulang in kosong.items():
            if d.get("perjalanan_id") == pid or d["id"] in ulang:
                bawa[pid] |= set(d.get("shipment_ids") or [])
    async for s in db.shipments.find({"$or": [{"perjalanan_id": {"$in": list(kosong)}}, {"id": {"$in": sorted(set().union(*bawa.values()))}}],
                                      "status": {"$nin": list(INACTIVE)}, "warehouse_id": {"$nin": [None, ""]}},
                                     {"_id": 0, "id": 1, "perjalanan_id": 1, "warehouse_id": 1}).sort([("created_at", 1), ("id", 1)]):
        for pid, ids in bawa.items():
            if pid not in out and (s.get("perjalanan_id") == pid or s["id"] in ids):
                out[pid] = s["warehouse_id"]
    return out


# ── hasil tiap kiriman di perjalanan ini ────────────────────────────────────────────────────────────────────────────
def hasil(m: Dict[str, Any], kirim: List[Dict[str, Any]]) -> Optional[Dict[str, str]]:
    """Yang terjadi pada kiriman ini DI TRUK INI: truk lain yang kemudian mengantarnya tidak mengubah riwayatnya."""
    milik = [d for d in kirim if m["order_id"] in (d.get("order_ids") or [d.get("order_id")])
             and (d.get("rencana_id") or m["rencana_id"]) == m["rencana_id"]]
    milik = [d for d in milik if d["status"] != "cancelled"] or [d for d in milik if d.get("fail_reason")]
    if not milik:
        return None
    d = next((x for x in milik if x["status"] in ("failed", "cancelled")), None) or min(
        milik, key=lambda x: list(HASIL).index(x["status"]))
    ganti = d.get("digantikan") or {}
    return {"keadaan": HASIL.get(d["status"], "gagal"), "alasan": d.get("fail_reason") or "",
            "lanjutan": f"Dikirim ulang dengan {ganti['perjalanan']}." if ganti else
            "Surat jalannya dibatalkan, barangnya kembali ke gudang." if d["status"] == "cancelled" else ""}


# ── bagian yang boleh dilihat ───────────────────────────────────────────────────────────────────────────────────────
def saring(p: Dict[str, Any], pts: Optional[Iterable[str]], pesanan: Optional[Iterable[str]]) -> Dict[str, Any]:
    """Isi perjalanan untuk satu pembaca: hanya kiriman PT-nya, dan hanya pesanannya bila akunnya bercakupan milik sendiri.
    `None` = tidak dibatasi. Yang tidak ditampilkan hanya dihitung (`jumlah_lain`)."""
    if pts is None and pesanan is None:
        return p
    pts, pesanan = None if pts is None else set(pts), None if pesanan is None else set(pesanan)

    def boleh(x: Dict[str, Any]) -> bool:
        return (pts is None or x.get("entity_id") in pts) and (pesanan is None or x.get("order_id") in pesanan)
    muatan, jemput = [m for m in p.get("muatan") or [] if boleh(m)], [j for j in p.get("jemput") or [] if boleh(j)]
    lain = len(p.get("muatan") or []) + len(p.get("jemput") or []) - len(muatan) - len(jemput)
    nomor = tuple(f"{m['order_number']}:" for m in muatan if m.get("order_number"))
    return {**p, "muatan": muatan, "jemput": jemput, "jumlah_lain": lain,
            "entity_ids": [e for e in p.get("entity_ids") or [] if pts is None or e in pts],
            "timeline": [e for e in p.get("timeline") or [] if e.get("aksi") not in ("kiriman_keluar", "kurang_muat")
                         or str(e.get("isi") or "").startswith(nomor or ("\0",))]}


def pengiriman_terlihat(d: Dict[str, Any], p: Dict[str, Any]) -> bool:
    """Pengiriman ini membawa salah satu kiriman yang tersisa sesudah `saring`."""
    return bool(set(d.get("order_ids") or [d.get("order_id")]) & {m["order_id"] for m in p["muatan"]})
