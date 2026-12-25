"""G4-A — papan "Rencana kirim" logistik: semua kiriman yang belum selesai, satu baris per kiriman, terlihat sebelum barangnya
diambil gudang. Dibaca dari pesanan (`rencana_kirim`) dan keadaan barangnya (`rencana_keadaan`); tidak ada salinan sendiri.

Saringan: tanggal, kota, kurir, cara, keadaan, dan kata. Pilihan saringan dan jumlahnya dihitung dari daftar yang sama.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from db import db
from services import rencana_kirim as rk
from services.cari_dokumen import seperti_terlihat
from services import rencana_keadaan as keadaan
from services.kota import nama_kota
from services.saringan_gudang import KAPAN, _cocok_kata, cocok_tanggal, hari_ini

#: pesanan yang sudah pasti (tugas gudang lahir) dan yang masih menunggu persetujuan/stok
JALAN = ("confirmed", "partially_picked", "picked", "partially_shipped")
MENUNGGU = ("reserved", "waiting_approval", "approved", "waiting_stock")
#: kelompok keadaan di tab papan
KELOMPOK: Dict[str, tuple] = {
    "perlu": ("rencana",), "final": ("final", "disiapkan"), "siap": ("siap", "sj"), "jalan": ("jalan",), "gagal": ("gagal",)}
KELOMPOK_LABEL = {"perlu": "Perlu ditetapkan", "final": "Sudah ditetapkan", "siap": "Siap berangkat", "jalan": "Dalam perjalanan",
                  "gagal": "Gagal kirim"}
_PESANAN = {"_id": 0, "id": 1, "number": 1, "status": 1, "customer_id": 1, "customer_name": 1, "customer_city": 1, "entity_id": 1,
            "sales_id": 1, "sales_name": 1, "items": 1, "fulfillment_method": 1, "delivery_date": 1, "pickup_date": 1,
            "shipping_address": 1, "shipping_address_id": 1, "shipping_city": 1, "fulfillment_city": 1, "fulfillment_site_id": 1,
            "rencana_kirim": 1, "rencana_versi": 1, "created_at": 1, "order_type": 1, "backorders": 1}
_BARIS = ("id", "ke", "dari", "cara", "cara_label", "alamat_ringkas", "kota", "tanggal", "kurir", "kurir_label", "ongkir", "catatan",
          "status", "versi", "keadaan", "keadaan_label", "jumlah", "gudang", "gudang_mulai", "sudah_berangkat", "bisa_diubah", "bisa_dimuat", "surat_jalan",
          "perjalanan", "lokasi_ambil", "address_id", "sisa")


@dataclass(frozen=True)
class SaringPapan:
    kapan: str = ""
    dari: str = ""
    sampai: str = ""
    kota: str = ""
    kurir: str = ""        # "armada" | "ekspedisi" | "eks:<nama>" | "kurir_pelanggan" | "belum" | "ambil"
    kelompok: str = ""     # kunci KELOMPOK
    cari: str = ""
    menunggu: bool = False      # termasuk pesanan yang belum disetujui
    bebas: bool = False         # hanya yang dikirim dan belum masuk perjalanan mana pun


def kunci_kurir(r: Dict[str, Any]) -> str:
    if r["cara"] == "ambil":
        return "ambil"
    k = r.get("kurir") or {}
    if k.get("jenis") == "ekspedisi" and k.get("ekspedisi_nama"):
        return f"eks:{k['ekspedisi_nama']}"
    return k.get("jenis") or "belum"


def label_kurir(kunci: str) -> str:
    if kunci.startswith("eks:"):
        return kunci[4:]
    return {"ambil": "Ambil sendiri", "belum": "Belum ditentukan"}.get(kunci) or rk.KURIR.get(kunci, kunci)


def _nomor_barang(baris: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{k: b[k] for k in ("line_id", "product_id", "sku", "product_name", "qty", "unit", "qty_dasar", "satuan_dasar")} for b in baris]


def _pecah_jalan(r: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Sebagian barangnya sudah berangkat: yang di jalan dan sisanya jadi dua baris, supaya sisanya bisa dimuat truk lain. Yang gagal
    kirim satu baris dengan yang belum pernah berangkat (truk berikutnya membawa keduanya); jumlah masing-masing ada di `gagal`."""
    s = r.get("sisa")
    if not s:
        return [{**r, "sisa": False}]
    tinggal = {**r, "sisa": True, "baris": s["baris"], "surat_jalan": [x for x in r["surat_jalan"] if not x["berangkat"]],
               "perjalanan": [p for p in r["perjalanan"] if p["status"] == "disusun"]}
    if r["keadaan"] == "gagal":
        jalan = r["gagal"]["jalan"]
    elif r["keadaan"] == "jalan":
        per = {b["line_id"]: b for b in s["baris"]}
        jalan = [{**b, "qty": round(float(b["qty"]) - float(per[b["line_id"]]["qty"]), 4), "qty_dasar": round(b["qty_dasar"] - per[b["line_id"]]["qty_dasar"], 2)}
                 if b["line_id"] in per else b for b in r["baris"]]
    else:
        jalan = []
    if not jalan:
        return [tinggal]
    return [{**r, "sisa": False, "gagal": None, "keadaan": "jalan", "keadaan_label": keadaan.KEADAAN["jalan"], "bisa_dimuat": False,
             "baris": [b for b in jalan if b["qty_dasar"] > keadaan.EPS], "surat_jalan": [x for x in r["surat_jalan"] if x["berangkat"]],
             "perjalanan": [p for p in r["perjalanan"] if p["status"] != "disusun"]},
            {**tinggal, "keadaan": s["keadaan"], "keadaan_label": s["keadaan_label"]}]


async def _calon(cakupan: Dict[str, Any], menunggu: bool) -> List[Dict[str, Any]]:
    """Pesanan yang masih punya barang belum sampai: belum terkirim semua, atau surat jalannya belum diterima."""
    status = [*JALAN, *(MENUNGGU if menunggu else ())]
    belum_sampai = [x for x in await db.shipments.distinct("order_id", {
        "status": "dispatched", "logistics_status": {"$nin": ["delivered", "completed"]}}) if x]
    q = {"$and": [cakupan, {"$or": [{"status": {"$in": status}}, {"status": "shipped", "id": {"$in": belum_sampai}}]}]}
    return await db.sales_orders.find(q, _PESANAN).sort("created_at", -1).to_list(None)


async def semua(cakupan: Dict[str, Any], s: SaringPapan) -> List[Dict[str, Any]]:
    """Baris papan yang cocok (belum dipotong halaman), paling mendesak dulu; tanpa tanggal terakhir."""
    orders = await _calon(cakupan, s.menunggu)
    per = await keadaan.banyak(orders)
    out: List[Dict[str, Any]] = []
    for o in orders:
        for r in [x for semula in per.get(o["id"]) or [] for x in _pecah_jalan(semula)]:
            if r["keadaan"] in ("selesai", "batal"):
                continue
            g = r.get("gagal") and {k: _nomor_barang(r["gagal"][k]) for k in ("baris", "lain")}
            out.append({**{k: r.get(k) for k in _BARIS}, "gagal": g, "kota": nama_kota(r.get("kota")) if r.get("kota") else "",
                        "rencana_id": r["id"], "id": f"{o['id']}:{r['id']}" + (":sisa" if r["sisa"] else ""), "order_id": o["id"],
                        "order_number": o.get("number", ""), "order_status": o.get("status"), "customer_id": o.get("customer_id"),
                        "customer_name": o.get("customer_name", ""), "entity_id": o.get("entity_id", ""),
                        "sales_name": o.get("sales_name", ""), "baris": _nomor_barang(r["baris"]), "kurir_kunci": kunci_kurir(r),
                        "menunggu_setuju": o.get("status") in MENUNGGU, "sample": o.get("order_type") == "sample",
                        "alasan_final": ((r.get("final") or {}).get("alasan") or ""), "semula": (r.get("final") or {}).get("semula") or ""})
    if s.cari:   # barangnya dicari seperti terlihat pembaca
        for r, t in zip(out, await seperti_terlihat([{"baris": r["baris"]} for r in out])):
            r["_barang"] = [x for b in t["baris"] for x in (b.get("product_name"), b.get("sku"))]
    kini = hari_ini()
    for r in out:
        r["terlambat"] = bool(r["tanggal"] and r["tanggal"] < kini and r["keadaan"] not in ("jalan",))
    out = [{k: v for k, v in r.items() if k != "_barang"} for r in out if _cocok(r, s, kini)]
    return sorted(out, key=lambda r: (r["tanggal"] or "9999-99-99", r["kota"].lower(), r["order_number"], r["ke"]))


def _cocok(r: Dict[str, Any], s: SaringPapan, kini: str) -> bool:
    return (cocok_tanggal(r["tanggal"], s.kapan, s.dari, s.sampai, kini)
            and (not s.kota or r["kota"].lower() == s.kota.strip().lower())
            and (not s.kurir or r["kurir_kunci"] == s.kurir or (s.kurir == "ekspedisi" and r["kurir_kunci"].startswith("eks:")))
            and (not s.bebas or (r["bisa_dimuat"] and not r["menunggu_setuju"]
                                 and not any(p["status"] == "disusun" and not p["baris"] for p in r["perjalanan"])))
            and _cocok_kata(s.cari, r["order_number"], r["customer_name"], r["kota"], r["alamat_ringkas"], r["sales_name"],
                            *r.get("_barang", ()),
                            *(x["shipment_no"] for x in r["surat_jalan"])))


async def papan(cakupan: Dict[str, Any], s: SaringPapan, page: int, page_size: int) -> Dict[str, Any]:
    from pagination import envelope
    rows = await semua(cakupan, s)
    hitung = {k: sum(1 for r in rows if r["keadaan"] in v) for k, v in KELOMPOK.items()}
    isi = [r for r in rows if not s.kelompok or r["keadaan"] in KELOMPOK.get(s.kelompok, ())]
    return {**envelope(isi[(page - 1) * page_size:page * page_size], len(isi), page, page_size), "counts": hitung,
            "semua": len(rows), "terlambat": sum(1 for r in rows if r["terlambat"]),
            "pilihan": {"kota": _pilihan(r["kota"] for r in rows if r["kota"]),
                        "kurir": [{**x, "label": label_kurir(x["value"])} for x in _pilihan(r["kurir_kunci"] for r in rows)],
                        "kapan": [{"value": k, "label": v} for k, v in KAPAN.items()],
                        "kelompok": [{"value": k, "label": v, "jumlah": hitung[k]} for k, v in KELOMPOK_LABEL.items()]}}


def _pilihan(nilai) -> List[Dict[str, Any]]:
    n: Dict[str, int] = {}
    for x in nilai:
        n[x] = n.get(x, 0) + 1
    return [{"value": k, "label": k, "jumlah": v} for k, v in sorted(n.items(), key=lambda x: x[0].lower())]


async def satu(order: Dict[str, Any], rencana_id: str) -> Optional[Dict[str, Any]]:
    """Satu kiriman lengkap dengan riwayatnya (rincian di papan)."""
    r = next((x for x in await keadaan.satu_pesanan(order) if x["id"] == rencana_id), None)
    if not r:
        return None
    return {**r, "rencana_id": r["id"], "order_id": order["id"], "order_number": order.get("number", ""),
            "customer_id": order.get("customer_id"), "customer_name": order.get("customer_name", ""), "entity_id": order.get("entity_id", ""),
            "sales_name": order.get("sales_name", "")}
