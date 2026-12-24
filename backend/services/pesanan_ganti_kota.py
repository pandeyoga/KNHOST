"""G1-D (gelombang besar, tinjauan 3) — pesanan yang diubah jadi AMBIL SENDIRI tidak boleh memegang roll kota lain.

Aturannya (`alokasi_pesanan.gudang_luar`): toko mengambil sendiri hanya dari kota tempat ambilnya. Saat pesanan dikirim
diubah jadi ambil sendiri, roll yang sudah dipegang di kota lain dilepas, dicarikan gantinya di kota tempat ambil, dan
sisanya jadi kekurangan. Orang yang mengubah melihat dampaknya SEBELUM menyimpan (`rencana`) dan di jawabannya (`hasil`).

G6-B — pesanan DIKIRIM yang alamatnya pindah kota boleh tetap memakai roll kota asal, jadi di sana orangnya yang memilih:
`kota_kirim` diisi hanya bila ia memilih melepasnya. Rollnya dicari lagi mulai dari kota tujuan dan boleh kembali ke kota asal.

  rencana(lama, baru, qty_plan)   baca saja: dampak per barang bila kepala pesanan jadi `baru`; hanya bila cara kirim atau
                                  kotanya memang berganti (perubahan lain tidak memindahkan roll diam-diam)
  lepas(order_id, dampak)         lepas roll kota lain itu; dijalankan `so_override_service` di bawah kunci pesanan
  hasil(dampak, items, alokasi)   angka sesudah digantikan
  pratinjau(order, header, lines) `rencana` untuk isian dialog yang belum disimpan
Dipakai dari `services/so_override_service.py`. Roll per kota dihitung dari roll yang benar-benar dipegang, bukan dari
potret alokasi.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from db import db
from services import alokasi_pesanan as ap
from services.kota import kota_dari_lokasi, nama_kota
from services.roll_service import RELEASABLE_HELD_STATUSES, release_order_rolls_partial

EPS = ap.EPS


async def _dipegang(order_id: str) -> Dict[str, List[Dict[str, Any]]]:
    """{barang: [{roll_id, warehouse_id, qty}]} — roll utuh dan potongan yang belum dipotong."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    async for r in db.inventory_rolls.find(
            {"$or": [{"reserved_ref.id": order_id, "status": {"$in": RELEASABLE_HELD_STATUSES}},
                     {"length_reservations.ref.id": order_id}]},
            {"_id": 0, "id": 1, "product_id": 1, "warehouse_id": 1, "length_remaining": 1, "reserved_ref": 1,
             "length_reservations": 1}):
        utuh = (r.get("reserved_ref") or {}).get("id") == order_id
        n = float(r.get("length_remaining") or 0) if utuh else sum(
            float(x.get("qty") or 0) for x in r.get("length_reservations") or [] if (x.get("ref") or {}).get("id") == order_id)
        out.setdefault(r["product_id"], []).append({"roll_id": r["id"], "warehouse_id": r["warehouse_id"], "qty": n})
    return out


def _jumlah_baru(item: Dict[str, Any], qty_plan: Dict[str, Any]) -> Optional[float]:
    """Jumlah dasar sesudah perubahan di simpanan yang sama; None = barisnya dihapus."""
    pid, q, dasar = item["product_id"], float(item.get("quantity") or 0), float(item.get("base_quantity") or item.get("quantity") or 0)
    if pid not in qty_plan:
        return dasar
    return None if qty_plan[pid] is None else round(qty_plan[pid] * (dasar / q if q > 0 else 1.0), 2)


def _berpindah(lama: Dict[str, Any], baru: Dict[str, Any]) -> bool:
    return any((lama.get(k) or "") != (baru.get(k) or "") for k in ("fulfillment_method", "fulfillment_city"))


async def rencana(lama: Dict[str, Any], order: Dict[str, Any], qty_plan: Dict[str, Any],
                  kota_kirim: str = "") -> List[Dict[str, Any]]:
    """Dampak per barang. [] = tidak ada roll di kota lain (atau pesanan dikirim). `kota_kirim` = pesanan dikirim yang roll
    di luar kota itu dipilih untuk dilepas; barang yang dibeli per roll tetap dipegang."""
    if not (kota_kirim or _berpindah(lama, order)):
        return []
    ctx = await ap.dari_pesanan(order)
    luar = await ap.gudang_di_luar(kota_kirim) if kota_kirim else await ap.gudang_luar(ctx)
    if not luar:
        return []
    kota, pegang, out = nama_kota(kota_kirim or await ap.kota_ambil(ctx)), await _dipegang(order["id"]), []
    for it in order.get("items") or []:
        pid, jumlah = it.get("product_id"), _jumlah_baru(it, qty_plan)
        jauh = [r for r in pegang.get(pid) or [] if r["warehouse_id"] in luar]
        if not jauh or jumlah is None or (kota_kirim and it.get("purchase_mode") == "roll"):
            continue
        gudang: Dict[str, float] = {}
        for r in jauh:
            gudang[r["warehouse_id"]] = round(gudang.get(r["warehouse_id"], 0.0) + r["qty"], 2)
        lepas_ = round(sum(gudang.values()), 2)
        tetap = round(sum(r["qty"] for r in pegang[pid]) - lepas_, 2)
        # Yang dicari gantinya: jumlah baru bila baris ini ikut diubah; selain itu hanya sebanyak yang dilepas
        # (kekurangan lama tetap menunggu seperti sebelumnya).
        ruang = max(0.0, round(jumlah - tetap - float(it.get("intercompany_pending_qty") or 0), 2))
        butuh = ruang if pid in qty_plan else min(lepas_, ruang)
        stok = await ap.stok_layak(ctx, pid, butuh, [r["roll_id"] for r in jauh],
                                   bool(ap.penanda_lama(order, pid).get("lot_wait"))) if butuh > EPS else {}
        ganti = min(float(stok.get("usable_qty") or 0), butuh)
        out.append(_lengkap({
            "product_id": pid, "product_name": it.get("product_name") or it.get("sku") or pid,
            "unit": it.get("base_unit") or it.get("unit") or "", "city": kota,
            "from_cities": _per_kota(gudang, luar), "released_qty": lepas_,
            "needed_qty": butuh, "kept_qty": tetap, "other_lot_qty": round(float(stok.get("lot_blocked_qty") or 0), 2),
            "warehouses": dict(sorted(gudang.items())), "warehouse_cities": luar,
            "blocked": it.get("purchase_mode") == "roll"}, ganti, selesai=False))
    return out


def _per_kota(gudang: Dict[str, float], nama: Dict[str, str]) -> Dict[str, float]:
    """{nama kota: jumlah} dari {id gudang: jumlah}; hanya gudang yang ada di `nama`."""
    out: Dict[str, float] = {}
    for w, q in gudang.items():
        if w in nama:
            out[nama[w]] = round(out.get(nama[w], 0.0) + q, 2)
    return out


def _lengkap(d: Dict[str, Any], ganti: float, *, selesai: bool) -> Dict[str, Any]:
    d = {**d, "replaced_qty": round(ganti, 2), "waiting_qty": round(max(0.0, d["needed_qty"] - ganti), 2)}
    return {**d, "message": kalimat(d, selesai)}


def kalimat(d: Dict[str, Any], selesai: bool) -> str:
    dari = " dan ".join(d["from_cities"])
    if d["blocked"]:
        return (f"{d['product_name']} dibeli per roll dan rollnya ada di {dari}. Ganti dulu dengan roll di {d['city']} lewat "
                "Ganti Roll, atau lepas rollnya, baru ubah jadi ambil sendiri.")
    bagian = [f"{d['released_qty']:g} {d['unit']} dari {dari} {'dilepas' if selesai else 'akan dilepas'}"]
    if d["replaced_qty"] > EPS:
        bagian.append(f"{d['replaced_qty']:g} {'diganti dari' if selesai else 'tersedia di'} {d['city']}")
    if d.get("elsewhere_qty", 0) > EPS:
        bagian.append(f"{d['elsewhere_qty']:g} diambil dari kota lain")
    if d["waiting_qty"] > EPS:
        bagian.append(f"{d['waiting_qty']:g} menunggu barang")
    lot = (f" Di {d['city']} masih ada {d['other_lot_qty']:g} dari lot berbeda, perlu persetujuan toko."
           if d["other_lot_qty"] > EPS else "")
    return f"{d['product_name']}: {', '.join(bagian)}.{lot}"


async def lepas(order_id: str, dampak: List[Dict[str, Any]]) -> None:
    for d in dampak:
        for wid, qty in d["warehouses"].items():
            await release_order_rolls_partial(order_id, d["product_id"], wid, qty)


def hasil(dampak: List[Dict[str, Any]], items: List[Dict[str, Any]], alokasi: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Dampak dengan angka yang benar-benar terjadi: ganti = yang dipegang sekarang dikurangi yang memang tetap. Pesanan
    dikirim boleh mengambil lagi dari luar kota tujuan; yang kembali ke kota asalnya tidak dihitung dilepas."""
    dicadangkan = {i["product_id"]: float(i.get("reserved_qty") or 0) for i in items}
    out = []
    for d in dampak:
        gudang: Dict[str, float] = {}
        for a in alokasi:
            if a.get("product_id") == d["product_id"]:
                gudang[a["warehouse_id"]] = gudang.get(a["warehouse_id"], 0.0) + float(a.get("quantity") or 0)
        kini = _per_kota(gudang, d["warehouse_cities"])                      # dipegang di luar kota tujuan sesudah perubahan
        dari = {k: round(q - kini.get(k, 0.0), 2) for k, q in d["from_cities"].items() if q - kini.get(k, 0.0) > EPS}
        if not dari:
            continue
        luar = round(sum(kini.values()), 2)
        d = {**d, "from_cities": dari, "released_qty": round(sum(dari.values()), 2),
             "needed_qty": round(d["needed_qty"] - luar, 2), "elsewhere_qty": round(
                 sum(max(0.0, q - d["from_cities"].get(k, 0.0)) for k, q in kini.items()), 2)}
        out.append(_lengkap(d, max(0.0, dicadangkan.get(d["product_id"], 0.0) - d["kept_qty"] - luar), selesai=True))
    return out


def dari_menjadi(d: Dict[str, Any]) -> Tuple[str, str]:
    """Isian "dari → menjadi" untuk catatan perubahan pesanan."""
    ke = [f"{d['replaced_qty']:g} {d['unit']} di {d['city']}"] if d["replaced_qty"] > EPS else []
    ke += [f"{d['elsewhere_qty']:g} {d['unit']} di kota lain"] if d.get("elsewhere_qty", 0) > EPS else []
    ke += [f"{d['waiting_qty']:g} {d['unit']} menunggu barang"] if d["waiting_qty"] > EPS else []
    return ", ".join(f"{q:g} {d['unit']} di {k}" for k, q in d["from_cities"].items()), ", ".join(ke) or "dilepas"


def tanda_lot_basi(lama: Dict[str, Any], baru: Dict[str, Any]) -> List[str]:
    """Barang yang tanda "menunggu persetujuan toko"-nya dihitung dari stok tempat yang lama."""
    if not _berpindah(lama, baru):
        return []
    return [b["product_id"] for b in lama.get("backorders") or [] if b.get("lot_hold") and b.get("status") != "fulfilled"]


async def pratinjau(order: Dict[str, Any], header: Dict[str, Any], lines: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    site = header.get("fulfillment_site_id") or order.get("fulfillment_site_id") or ""
    baru = {**order, "fulfillment_method": header.get("fulfillment_method") or order.get("fulfillment_method"),
            "fulfillment_site_id": site, "fulfillment_city": order.get("fulfillment_city") or await kota_dari_lokasi(site)}
    lama = {i["product_id"]: float(i.get("quantity") or 0) for i in order.get("items") or []}
    ubah: Dict[str, Any] = {ln["product_id"]: None for ln in lines if ln.get("remove")}
    ubah.update({ln["product_id"]: float(ln["quantity"]) for ln in lines if not ln.get("remove") and ln.get("quantity")
                 and abs(float(ln["quantity"]) - lama.get(ln["product_id"], 0.0)) > 0.0001})
    return await rencana(order, baru, ubah)
