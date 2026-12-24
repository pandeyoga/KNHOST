"""G4-A — keadaan tiap kiriman, DIBACA dari tugas gudang, surat jalan, dan pengirimannya (tidak disimpan di pesanan).

  banyak(orders)               {id pesanan: [kiriman + keadaan]} untuk daftar dan papan logistik
  satu_pesanan(order)          kiriman satu pesanan
  pastikan_belum_berangkat()   409 bila truknya sudah berangkat
  ikutkan(order, id, aktor)    surat jalan & pengiriman yang belum berangkat mengikuti keputusan logistik yang baru
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Set

from core_utils import now_iso
from db import db
from services import rencana_kirim as rk
from services import shipment_load_service as sls

EPS = 0.01
#: keadaan → (label, sudah tidak bisa diubah logistik)
KEADAAN: Dict[str, str] = {
    "rencana": "Rencana sales", "final": "Ditetapkan logistik", "disiapkan": "Disiapkan gudang", "siap": "Siap dimuat",
    "sj": "Surat jalan terbit", "jalan": "Dalam perjalanan", "gagal": "Gagal kirim", "selesai": "Diterima", "batal": "Dibatalkan"}
SUDAH_BERANGKAT = ("in_transit", "delivered", "completed")
_TUGAS = {"_id": 0, "id": 1, "order_id": 1, "rencana_id": 1, "status": 1, "quantity": 1, "picked_qty": 1, "shipped_qty": 1,
          "warehouse_id": 1, "warehouse_name": 1, "warehouse_city": 1, "product_id": 1, "hold_until": 1}
_KIRIM = {"_id": 0, "id": 1, "number": 1, "mode": 1, "status": 1, "vehicle_plate": 1, "driver_name": 1, "courier_name": 1,
          "tracking_no": 1, "eta": 1, "perjalanan_id": 1, "delivered_at": 1, "departed_at": 1, "fail_reason": 1, "pod": 1}


async def _kelompok(coll, saring: Dict[str, Any], proyeksi: Dict[str, int], kunci: str) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    async for d in coll.find(saring, proyeksi):
        out.setdefault(d.get(kunci) or "", []).append(d)
    return out


def _keadaan(r: Dict[str, Any], tugas: List[Dict[str, Any]], sj: List[Dict[str, Any]], kirim: List[Dict[str, Any]]) -> str:
    mau = sum(b["qty_dasar"] for b in r["baris"])
    dikirim = sum(float(s.get("qty") or 0) for s in sj)
    status = {k["status"] for k in kirim}
    if "failed" in status:
        return "gagal"
    if "in_transit" in status:
        return "jalan"
    if sj:
        diterima = all(sls.stage_of(s) == "delivered" for s in sj)
        if diterima and dikirim + EPS >= mau:
            return "selesai"
        if not diterima:
            return "sj"
    diambil = sum(float(t.get("picked_qty") or 0) - float(t.get("shipped_qty") or 0) for t in tugas)
    sisa = sum(float(t.get("quantity") or 0) - float(t.get("shipped_qty") or 0) for t in tugas)
    if diambil > EPS or any(t.get("status") not in ("created", "scheduled", "dispatched") for t in tugas):
        return "siap" if sisa > EPS and diambil + EPS >= sisa else "disiapkan"
    return "final" if r["status"] == rk.FINAL else "rencana"


async def banyak(orders: Iterable[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    orders = list(orders)
    ids = [o["id"] for o in orders]
    if not ids:
        return {}
    tugas = await _kelompok(db.wms_tasks, {"order_id": {"$in": ids}, "flow_type": "outbound", "status": {"$ne": "cancelled"}},
                            _TUGAS, "order_id")
    sj = await _kelompok(db.shipments, {"order_id": {"$in": ids}, "status": {"$nin": list(sls.INACTIVE)}},
                         {"_id": 0, "rolls": 0}, "order_id")
    lg = {x.get("logistics_id") for rows in sj.values() for x in rows if x.get("logistics_id")}
    kirim = {d["id"]: d async for d in db.logistics_deliveries.find({"id": {"$in": list(lg)}}, _KIRIM)}
    jalan: Dict[tuple, List[Dict[str, Any]]] = {}
    async for p in db.perjalanan_kirim.find({"muatan.order_id": {"$in": ids}, "status": {"$ne": "batal"}},
                                            {"_id": 0, "timeline": 0, "photos": 0}):
        for m in p.get("muatan") or []:
            jalan.setdefault((m["order_id"], m["rencana_id"]), []).append({
                **{k: p.get(k) for k in ("id", "number", "status", "tanggal", "mode", "vehicle_plate", "driver_name", "courier_name")},
                "baris": m.get("baris") or []})
    out: Dict[str, List[Dict[str, Any]]] = {}
    for o in orders:
        t_o, s_o = tugas.get(o["id"], []), sj.get(o["id"], [])
        mulai = {t.get("rencana_id") or "" for t in t_o if float(t.get("picked_qty") or 0) > EPS
                 or t.get("status") not in ("created", "scheduled")}
        semua = rk.baca(o, mulai)
        satu = len(semua) == 1
        rows = []
        for i, r in enumerate(semua, 1):
            t_r = t_o if satu else [t for t in t_o if t.get("rencana_id") == r["id"]]
            id_t = {t["id"] for t in t_r}
            s_r = s_o if satu else [s for s in s_o if s.get("rencana_id") == r["id"] or s.get("task_id") in id_t]
            k_r = [kirim[x] for x in dict.fromkeys(s.get("logistics_id") for s in s_r) if x in kirim]
            keadaan = "batal" if o.get("status") in ("cancelled", "expired", "rejected") else _keadaan(r, t_r, s_r, k_r)
            jalan_id = {k["id"] for k in k_r if k["status"] in SUDAH_BERANGKAT}
            mau = sum(b["qty_dasar"] for b in r["baris"])
            sudah = sum(float(s.get("qty") or 0) for s in s_r if s.get("logistics_id") in jalan_id)
            bisa_diubah = keadaan not in ("selesai", "batal") and not (jalan_id and sudah + EPS >= mau)   # = `pastikan_belum_berangkat`
            rows.append({
                **r, "ke": i, "dari": len(semua), "keadaan": keadaan, "keadaan_label": KEADAAN[keadaan], "kalimat": rk.kalimat(r),
                "cara_label": rk.CARA[r["cara"]], "kurir_label": rk.sebut_kurir(r),
                "gudang_mulai": bool(s_r) or any(t["status"] not in ("created", "scheduled")
                                                 or float(t.get("picked_qty") or 0) > EPS for t in t_r),
                "sudah_berangkat": bool(jalan_id), "bisa_diubah": bisa_diubah,
                "bisa_dimuat": bisa_diubah and r["cara"] == "kirim" and sum(float(s.get("qty") or 0) for s in s_r) + EPS < mau,
                "ada_sisa": keadaan not in ("selesai", "batal"),
                "jumlah": {"dipesan": round(sum(b["qty_dasar"] for b in r["baris"]), 2),
                           "dicadangkan": round(sum(float(t.get("quantity") or 0) for t in t_r), 2),
                           "diambil": round(sum(float(t.get("picked_qty") or 0) for t in t_r), 2),
                           "dikirim": round(sum(float(s.get("qty") or 0) for s in s_r), 2)},
                "gudang": [{"id": k, "nama": v} for k, v in {t["warehouse_id"]: t.get("warehouse_name", "") for t in t_r}.items()],
                "surat_jalan": sorted(({k: x[k] for k in ("id", "shipment_no", "shipment_ids", "qty_text", "qty_rolls", "stage",
                                                          "stage_label", "logistics_id", "logistics_number", "created_at")}
                                       for x in (sls.summarize(g) for g in sls.group_docs(s_r))), key=lambda x: x["created_at"]),
                "pengiriman": k_r, "perjalanan": jalan.get((o["id"], r["id"]), [])})
        out[o["id"]] = rows
    return out


async def satu_pesanan(order: Dict[str, Any]) -> List[Dict[str, Any]]:
    return (await banyak([order]))[order["id"]]


async def _sj_kiriman(order: Dict[str, Any], rencana_id: str) -> List[Dict[str, Any]]:
    """Baris surat jalan aktif milik satu kiriman."""
    q: Dict[str, Any] = {"order_id": order["id"], "status": {"$nin": list(sls.INACTIVE)}}
    if rk.dipecah(order):
        tugas = [t["id"] async for t in db.wms_tasks.find({"order_id": order["id"], "rencana_id": rencana_id}, {"_id": 0, "id": 1})]
        q["$or"] = [{"rencana_id": rencana_id}, {"task_id": {"$in": tugas}}]
    return await db.shipments.find(q, {"_id": 0}).to_list(1000)


async def _berangkat(sj: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Pengiriman yang sudah berangkat dari surat jalan ini: {id: pengiriman}."""
    ids: Set[str] = {s["logistics_id"] for s in sj if s.get("logistics_id")}
    return {d["id"]: d async for d in db.logistics_deliveries.find({"id": {"$in": list(ids)}, "status": {"$in": list(SUDAH_BERANGKAT)}},
                                                                   {"_id": 0, "id": 1, "number": 1, "status": 1})}


async def pastikan_belum_berangkat(order: Dict[str, Any], rencana_id: str) -> None:
    """409 bila seluruh barang kiriman ini sudah berangkat. Sebagian berangkat → sisanya masih bisa diatur logistik."""
    sj = await _sj_kiriman(order, rencana_id)
    jalan = await _berangkat(sj)
    if not jalan:
        return
    r = rk.satu(order, rencana_id)
    mau = sum(b["qty_dasar"] for b in (r or {}).get("baris") or [])
    if sum(float(s.get("qty") or 0) for s in sj if s.get("logistics_id") in jalan) + EPS >= mau:
        d = next(iter(jalan.values()))
        sudah = "sedang dalam perjalanan" if d["status"] == "in_transit" else "sudah diterima"
        raise rk.galat("SUDAH_BERANGKAT", f"Barangnya {sudah} ({d['number']}), jadi pengirimannya tidak bisa diubah lagi.", 409)


async def ikutkan(order: Dict[str, Any], rencana_id: str, actor: Dict[str, Any]) -> None:
    """Sesudah logistik menetapkan: surat jalan yang belum berangkat memakai alamat & cara yang baru, pengirimannya ikut."""
    from services import logistics_service as lg
    from services import perjalanan_service
    from services.alamat_cetak import potret_alamat
    r: Optional[Dict[str, Any]] = rk.satu(order, rencana_id)
    if not r:
        return
    if r["cara"] == "ambil":
        await perjalanan_service.keluarkan(order["id"], rencana_id, actor, "kiriman ini jadi diambil sendiri")
    sj = await _sj_kiriman(order, rencana_id)
    jalan = await _berangkat(sj)
    sj = [s for s in sj if s.get("logistics_id") not in jalan]   # yang sudah berangkat tetap pada alamat & caranya
    if not sj:
        return
    pelanggan = await db.customers.find_one({"id": order.get("customer_id")}, {"_id": 0}) or {}
    tujuan = potret_alamat(r["alamat"], pelanggan)
    await db.shipments.update_many({"id": {"$in": [s["id"] for s in sj]}}, {"$set": {
        "ship_to": tujuan, "fulfillment_method": r["cara"], "rencana_id": rencana_id, "rencana_tanggal": r["tanggal"],
        **({"perjalanan_id": ""} if r["cara"] == "ambil" else {}), "updated_at": now_iso()}})
    for did in dict.fromkeys(s["logistics_id"] for s in sj if s.get("logistics_id")):
        await lg.ikut_rencana(did, [s["id"] for s in sj if s.get("logistics_id") == did], r, tujuan, actor)
