"""G5-B (S11) — tiga angka stok untuk yang berjualan: Tersedia · Dipesan · Akan datang bebas, per kota.

* Tersedia          = yang benar-benar bisa dicadangkan pesanan sekarang (`alokasi_pesanan.stok_layak` — aturan yang sama
                      dengan checkout dan layar pemenuhan: tanpa grade BS, gudang retur, yang disisihkan, cadangan makloon).
* Dipesan           = sudah dicadangkan atau disiapkan untuk pesanan (belum keluar gudang).
* Akan datang bebas = barang yang sedang datang dikurangi bagian yang sudah milik pesanan (`pasokan_bebas`).
Stok di gudang = Tersedia + Dipesan + Dipesan dengan memilih rollnya (PP-17, `stok_pilih_roll`) + Ditahan untuk makloon + Belum bisa dipesan (BS, diperiksa, dipindah, disisihkan).
Ketiganya milik PT penjual. Stok PT lain ditulis terpisah: hanya bisa dipakai lewat Admin Sales.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List

from db import db
from services.book_date import tanggal_buku

EPS = 0.01
DEFINISI = {
    "tersedia": "Bisa dipesan sekarang dari stok PT penjual.",
    "dipesan": "Sudah dicadangkan, disiapkan, atau tiba untuk pesanan yang menunggu; belum keluar gudang.",
    "akan_datang": "Sedang datang dan belum menjadi milik pesanan mana pun.",
}
TANPA_KOTA = "Lokasi belum ditentukan"
_DIPESAN = ("reserved_qty", "committed_qty", "picked_qty", "packed_qty")
_JUMLAH_KOTA = ("tersedia", "dipesan", "akan_datang", "untuk_makloon", "di_gudang", "pilih_roll", "tidak_bisa_dipesan")


def _terdekat(tanggal: Iterable[str]) -> str:
    """Perkiraan terdekat yang belum lewat; semuanya sudah lewat → yang paling baru (barangnya terlambat datang)."""
    ada = sorted(t for t in tanggal if t)
    hari = tanggal_buku()
    return next((t for t in ada if t >= hari), ada[-1] if ada else "")


def _tahap(kedatangan: Iterable[Dict[str, Any]]) -> str:
    """"periksa_mutu" bila semua yang akan datang sebenarnya sudah di gudang dan hanya menunggu periksa mutu."""
    ada = {k["tahap"] for k in kedatangan}
    return ada.pop() if len(ada) == 1 else ""


async def _tersedia(product_id: str, entity_id: str, customer_id: str) -> Dict[str, Any]:
    """{"available", "by_warehouse", "rolls"} stok PT itu yang bisa dicadangkan pesanan baru."""
    from services import alokasi_pesanan as ap
    from services.config_service import get_allocation_policy
    from services.stok_pilih_roll import minimum_toko
    cust = await db.customers.find_one({"id": customer_id}, {"_id": 0}) if customer_id else None
    ctx = ap.dari_checkout(order_id="", entity_id=entity_id, customer_id=customer_id, kota_pelanggan="",
                           kebijakan=await get_allocation_policy(entity_id, cust or {}), grade_wajib={},
                           mutu_minimum=await minimum_toko(customer_id))
    return await ap.stok_layak(ctx, product_id, 0.0)


async def tiga_angka(product_id: str, scope: Dict[str, Any], segs: List[Dict[str, Any]], pasokan: List[Dict[str, Any]],
                     *, city: str = "", customer_id: str = "") -> Dict[str, Any]:
    """`segs` = `stock_figures.segments`, `pasokan` = `pasokan_bebas.baris` barang itu (sudah dibaca pemanggil)."""
    from services import kota as _kota
    from services.pasokan_bebas import bisa_dijanjikan
    from services.stock_figures import entity_names
    from services.stok_pilih_roll import bukan_bs, jumlahkan, untuk_layar
    sites = {s["id"]: s async for s in db.warehouse_sites.find({}, {"_id": 0, "id": 1, "name": 1, "city": 1, "city_code": 1})}
    kota_wh = {w["id"]: _kota.kota_gudang(w, sites) async for w in db.warehouses.find({}, {"_id": 0})}
    nama_pt = await entity_names()
    penjual = [e for e in scope.get("entity_ids") or [] if e]
    pilihan = _kota.kunci_kota(city)
    per: Dict[str, Dict[str, Any]] = {}

    def slot(k: str) -> Dict[str, Any]:
        return per.setdefault(k, {"kota": k, "nama": _kota.nama_kota(k) or TANPA_KOTA, "dipilih": bool(k) and k == pilihan,
                                  "tersedia": 0.0, "roll": 0, "dipesan": 0.0, "untuk_makloon": 0.0, "di_gudang": 0.0,
                                  "akan_datang": 0.0, "perkiraan": "", "tahap": "", "pilih_roll": 0.0})
    if pilihan:
        slot(pilihan)
    bersaldo = sorted({s["owner_entity_id"] for s in segs if s["balance_available_qty"] > EPS})
    tersedia, roll, lain = 0.0, 0, 0.0
    for ent in bersaldo:
        if ent not in penjual:
            lain += (await _tersedia(product_id, ent, customer_id))["available"]
            continue
        st = await _tersedia(product_id, ent, customer_id)
        tersedia += st["available"]
        for w in st["by_warehouse"]:
            slot(kota_wh.get(w["warehouse_id"], ""))["tersedia"] += w["available_qty"]
        roll += len(st["rolls"])
        for r in st["rolls"]:
            slot(kota_wh.get(r["warehouse_id"], ""))["roll"] += 1
    dipesan = 0.0
    for s in segs:
        if s["owner_entity_id"] not in penjual or s["on_hand_qty"] <= EPS:
            continue
        n, k = sum(float(s.get(b) or 0) for b in _DIPESAN), slot(kota_wh.get(s["warehouse_id"], ""))
        k["dipesan"] += n
        dipesan += n
        k["untuk_makloon"] += s["makloon_reserved_qty"]
        k["di_gudang"] += s["on_hand_qty"]
        k["pilih_roll"] += bukan_bs(s["pilih_roll"])
    kedatangan, datang_lain = [], 0.0
    for r in pasokan:
        if not bisa_dijanjikan(r):
            continue
        if r["owner_entity_id"] not in penjual:
            datang_lain += r["qty_bebas"] if r["in_global"] else 0.0   # antar-PT = barang yang sudah ada di grup
            continue
        k = slot(kota_wh.get(r.get("warehouse_id") or "", ""))
        k["akan_datang"] += r["qty_bebas"]
        tgl = str(r.get("eta") or "")[:10]
        k["perkiraan"] = _terdekat((k["perkiraan"], tgl))
        kedatangan.append({"sumber": r["source"], "keterangan": r["label"], "tahap": r.get("tahap") or "", "nomor": r.get("number") or "",
                           "kota": k["kota"], "nama_kota": k["nama"], "perkiraan": tgl,
                           "perkiraan_kasar": r.get("eta_basis") == "perkiraan_lead_time",   # belum ada janji/tenggat
                           "qty": r["qty"], "qty_bebas": r["qty_bebas"], "qty_terikat": r["qty_terikat"],
                           "pt": nama_pt.get(r["owner_entity_id"], "") if len(penjual) > 1 else ""})
    for k in per.values():
        k["tahap"] = _tahap(d for d in kedatangan if d["kota"] == k["kota"])
        for f in _JUMLAH_KOTA[:-1]:
            k[f] = round(k[f], 2)
        k["tidak_bisa_dipesan"] = round(max(k["di_gudang"] - k["tersedia"] - k["dipesan"] - k["untuk_makloon"] - k["pilih_roll"], 0.0), 2)
    makloon, di_gudang = (round(sum(k[f] for k in per.values()), 2) for f in ("untuk_makloon", "di_gudang"))
    pilih = untuk_layar({g: v for g, v in jumlahkan(s for s in segs if s["owner_entity_id"] in penjual).items() if bukan_bs({g: v})})
    urut = sorted(per.values(), key=lambda k: (not k["dipilih"], not k["kota"], -k["tersedia"], -k["akan_datang"], k["nama"]))
    return {"pt": [nama_pt.get(e, e) for e in penjual], "kota": pilihan, "definisi": DEFINISI,
            "tersedia": {"qty": round(tersedia, 2), "rolls": roll}, "dipesan": {"qty": round(dipesan, 2)},
            "akan_datang": {"qty": round(sum(d["qty_bebas"] for d in kedatangan), 2), "perkiraan": _terdekat(d["perkiraan"] for d in kedatangan),
                            "tahap": _tahap(kedatangan)},
            "per_kota": [k for k in urut if k["dipilih"] or k["akan_datang"] or k["di_gudang"]],
            "kedatangan": kedatangan, "pt_lain": {"tersedia": round(lain, 2), "akan_datang": round(datang_lain, 2)},
            "untuk_makloon": makloon, "di_gudang": di_gudang, "pilih_roll": pilih,
            "tidak_bisa_dipesan": round(max(di_gudang - tersedia - dipesan - makloon - (pilih.get("qty") or 0), 0.0), 2)}


async def satu_barang(product_id: str, scope: Dict[str, Any], *, city: str = "", customer_id: str = "") -> Dict[str, Any]:
    """`tiga_angka` untuk pemanggil yang belum membaca saldo dan pasokan barang itu."""
    from services import hak_roll, pasokan_bebas
    from services import stock_figures as sf
    hak = await hak_roll.hitung([product_id])
    return await tiga_angka(product_id, scope, await sf.segments([product_id], hak), await pasokan_bebas.baris([product_id], hak=hak),
                            city=city, customer_id=customer_id)


def gabung(daftar: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Jumlah tiga angka beberapa barang bersatuan sama yang tampil sebagai satu pilihan di layar sales."""
    from services.stok_pilih_roll import gabungkan
    def jumlah(*jalur: str) -> float:
        n = 0.0
        for d in daftar:
            v: Any = d
            for k in jalur:
                v = v[k]
            n += v
        return round(n, 2)
    per: Dict[str, Dict[str, Any]] = {}
    for k in (k for d in daftar for k in d["per_kota"]):
        a = per.setdefault(k["kota"], {**k, "roll": 0, **{f: 0.0 for f in _JUMLAH_KOTA}})
        for f in ("roll", *_JUMLAH_KOTA):
            a[f] = round(a[f] + k[f], 2)
        a["perkiraan"] = _terdekat((a["perkiraan"], k["perkiraan"]))
    kedatangan = [k for d in daftar for k in d["kedatangan"]]
    for k in per.values():
        k["tahap"] = _tahap(d for d in kedatangan if d["kota"] == k["kota"])
    return {**daftar[0],
            "tersedia": {"qty": jumlah("tersedia", "qty"), "rolls": int(jumlah("tersedia", "rolls"))},
            "dipesan": {"qty": jumlah("dipesan", "qty")},
            "akan_datang": {"qty": jumlah("akan_datang", "qty"),
                            "perkiraan": _terdekat(d["akan_datang"]["perkiraan"] for d in daftar), "tahap": _tahap(kedatangan)},
            "per_kota": sorted(per.values(), key=lambda k: (not k["dipilih"], not k["kota"], -k["tersedia"], -k["akan_datang"], k["nama"])),
            "kedatangan": kedatangan,
            "pt_lain": {"tersedia": jumlah("pt_lain", "tersedia"), "akan_datang": jumlah("pt_lain", "akan_datang")},
            "pilih_roll": gabungkan(d["pilih_roll"] for d in daftar),
            **{k: jumlah(k) for k in ("untuk_makloon", "di_gudang", "tidak_bisa_dipesan")}}
