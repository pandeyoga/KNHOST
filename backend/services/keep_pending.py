"""G5-C (S14) — Keep dan Pending, per barang dan per pesanan. Satu definisi untuk layar, ringkasan, dan pemberitahuan.

* **Keep** = barangnya ADA dan ditahan untuk pesanan yang belum jalan (belum dikonfirmasi ke gudang).
* **Pending** = barangnya BELUM ada; pesanan menunggu kedatangan.
* **Belum diverifikasi Admin Sales** = keadaan pesanannya, bukan keadaan barangnya. Dihitung sendiri.

Per barang, tiap yard hanya berada di satu tempat: ditahan (Keep) atau ditunggu (Pending). Satu pesanan bisa punya
keduanya untuk barang yang berbeda atau jumlah yang berbeda; di daftar per pesanan ia tampil SEKALI: Pending selama masih
ada yang ditunggu, selain itu Keep, dan barisnya menyebut kedua jumlahnya.

Sumber angka:
* ditahan = roll nyata (`reserved_ref` pesanan itu atau pindahan untuk pesanan itu, dan panjang di `length_reservations`).
  Pesanan lama yang pembagian stoknya tidak mencatat roll dibaca dari jumlah pembagiannya;
* ditunggu = `backorders` pesanan; kedatangannya dari `pasokan_bebas` (pembagian yang sama dengan info stok sales dan rincian
  pesanan). Yang sudah terikat ke kedatangan disebut terpisah dari yang belum ada pasokannya.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import now_iso
from db import db
from services.lepas_reservasi import BISA as BISA_DILEPAS, bisa_dipesan_ulang   # satu daftar dengan pintunya
from services.masa_tahan import tercatat
from services.so_release_service import OPEN_FOR_REVIEW
from services.so_status import sudah_diverifikasi

EPS = 0.01
#: Pesanan yang belum jalan: barangnya masih "ditahan", belum menjadi pekerjaan gudang.
BELUM_JALAN = ("draft", "reserved", "waiting_approval", "pending_approval", "approved", "waiting_stock")
SUDAH_JALAN = ("confirmed", "partially_picked", "picked", "partially_shipped")
#: Pesanan yang masih boleh berstatus "belum diverifikasi".
BISA_DIVERIFIKASI = (*BELUM_JALAN, "confirmed")
ROLL_DITAHAN = ("reserved", "committed", "in_transit_transfer")
BATAS_PESAN, BATAS_BAYAR = "pesan", "bayar"

_KOLOM = {"_id": 0, "id": 1, "number": 1, "customer_id": 1, "customer_name": 1, "status": 1, "entity_id": 1, "created_at": 1,
          "grand_total": 1, "sales_name": 1, "created_by": 1, "order_type": 1, "verification.status": 1, "admin_verified": 1,
          "backorders": 1, "items": 1, "allocations": 1, "linked_transfer_ids": 1, "reservation_expires_at": 1,
          "pay_hold": 1, "fulfillment_decision": 1, "fulfillment_decisions": 1, "tahan_ke": 1, "tahan_sejak": 1,
          "reservation_releases.id": 1, "status_history.stage": 1, "status_history.status": 1, "status_history.timestamp": 1, "pesan_ulang_pada": 1}


# ── Batas waktu ──────────────────────────────────────────────────────────────────────────────────────────────────
def _waktu(iso: Any) -> Optional[datetime]:
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def batas_pesanan(o: Dict[str, Any]) -> Tuple[str, str]:
    """(sampai kapan barang ditahan, jenis batasnya). ("", "") = tanpa batas waktu (sudah disetujui, atau pesanan lama)."""
    from services.inventory_service import EXPIRABLE_SO_STATUSES
    if o.get("status") in EXPIRABLE_SO_STATUSES:
        sampai = o.get("reservation_expires_at") or ""
        return sampai, BATAS_PESAN if sampai else ""
    tahan = o.get("pay_hold")
    if o.get("status") == "approved" and isinstance(tahan, dict) and tahan.get("due_at"):
        return tahan["due_at"], BATAS_BAYAR
    return "", ""


async def batas_pt(entity_id: str) -> Dict[str, int]:
    """Batas waktu yang ditampilkan di layar: lama barang ditahan, batas umur pesanan (0 = tanpa batas), dan jam pengingat."""
    from services import masa_tahan
    from services import nilai_pengaturan as np
    return {"hari_tahan": int(await np.nilai("sales.reservation_days", entity_id or None)),
            "hari_tunggu": await masa_tahan.hari_tunggu(entity_id or ""),
            "hari_umur": int(await np.nilai("sales.keep_max_age_days", entity_id or None)),
            "jam_ingat": int(await np.nilai("notif.reservation_expiry_warn_hours"))}


# ── Barang yang ditahan ──────────────────────────────────────────────────────────────────────────────────────────
def _sejak_roll(roll: Dict[str, Any], rujukan: Iterable[str]) -> str:
    """Saat roll ini ditahan untuk pesanan itu (riwayat roll bisa memuat pesanan sebelumnya)."""
    from services.status_history import time_of
    ids = set(rujukan)
    for h in reversed(roll.get("status_history") or []):
        if h.get("status") == "reserved" and (h.get("ref_id") or h.get("ref")) in ids:
            return time_of(h)
    return ""


async def _pindahan(ids: List[str], orders: List[Dict[str, Any]]) -> Dict[str, str]:
    """{pindahan stok: pesanan} — roll milik PT/gudang lain yang sudah ditahan lewat dokumen pindahan untuk pesanan itu."""
    out = {str(t): o["id"] for o in orders for t in o.get("linked_transfer_ids") or [] if t}
    async for t in db.warehouse_transfers.find({"sales_order_id": {"$in": ids}, "status": {"$nin": ["cancelled", "rejected"]}},
                                               {"_id": 0, "id": 1, "sales_order_id": 1}):
        out[t["id"]] = t["sales_order_id"]
    return out


async def ditahan(orders: List[Dict[str, Any]]) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """{pesanan: {barang: {qty, di_jalan, rolls, sejak}}} dari roll nyata; pesanan lama tanpa daftar roll dari pembagiannya."""
    out: Dict[str, Dict[str, Dict[str, Any]]] = {}
    ids = [o["id"] for o in orders]
    if not ids:
        return out
    pindahan = await _pindahan(ids, orders)
    milik = {**{i: i for i in ids}, **pindahan}
    kunci = list(milik)

    def catat(oid: str, pid: str, qty: float, sejak: str, jalan: bool) -> None:
        r = out.setdefault(oid, {}).setdefault(pid, {"qty": 0.0, "di_jalan": 0.0, "rolls": 0, "sejak": ""})
        r["qty"] = round(r["qty"] + qty, 2)
        r["rolls"] += 1
        if jalan:
            r["di_jalan"] = round(r["di_jalan"] + qty, 2)
        if sejak and (not r["sejak"] or sejak < r["sejak"]):
            r["sejak"] = sejak

    kolom = {"_id": 0, "product_id": 1, "status": 1, "length_remaining": 1, "reserved_ref": 1, "length_reservations": 1,
             "status_history": 1}
    async for r in db.inventory_rolls.find({"reserved_ref.id": {"$in": kunci}, "status": {"$in": list(ROLL_DITAHAN)}}, kolom):
        ref = r["reserved_ref"]["id"]
        n = float(r.get("length_remaining") or 0)
        if n > EPS:
            catat(milik[ref], r.get("product_id") or "", n, _sejak_roll(r, (ref, milik[ref])),
                  r.get("status") == "in_transit_transfer")
    async for r in db.inventory_rolls.find({"length_reservations.ref.id": {"$in": kunci}}, kolom):
        for b in r.get("length_reservations") or []:
            ref = (b.get("ref") or {}).get("id")
            n = float(b.get("qty") or 0)
            if ref in milik and n > EPS:
                catat(milik[ref], r.get("product_id") or "", n, b.get("created_at") or "", False)
    for o in orders:
        for a in o.get("allocations") or []:
            pid, n = a.get("product_id") or "", float(a.get("quantity") or 0)
            if n > EPS and not a.get("rolls") and pid not in out.get(o["id"], {}):
                out.setdefault(o["id"], {})[pid] = {"qty": round(n, 2), "di_jalan": 0.0, "rolls": 0, "sejak": ""}
        for r in out.get(o["id"], {}).values():
            r["sejak"] = r["sejak"] or o.get("created_at") or ""
    return out


def kekurangan(o: Dict[str, Any]) -> Dict[str, float]:
    """{barang: jumlah yang masih ditunggu} pesanan ini."""
    out: Dict[str, float] = {}
    for b in o.get("backorders") or []:
        n = float(b.get("backorder_qty") or 0)
        if n > EPS and b.get("status") != "fulfilled" and b.get("product_id"):
            out[b["product_id"]] = round(out.get(b["product_id"], 0.0) + n, 2)
    return out


PASOKAN = ("terikat", "perkiraan", "ditahan_lot", "dilepas", "belum_ada_pasokan")


async def _pasokan(orders: List[Dict[str, Any]], kurang: Dict[str, Dict[str, float]]) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """{(pesanan, barang): dari mana kekurangannya akan ditutup}. Pembagiannya sama dengan rincian pesanan
    (`pasokan_bebas.pasokan_pesanan`), dihitung dari SEMUA pesanan yang menunggu. Jumlah lima bagian = yang ditunggu:
      terikat            kedatangannya sudah diikat ke pesanan ini saat disimpan; pesanan lain tidak bisa mengambilnya
      perkiraan          kebagian menurut antrean, belum diikat
      ditahan_lot        barangnya ada di lot lain, menunggu persetujuan toko
      dilepas            rollnya dilepas orang, belum dipesan ulang, dan stok bebasnya MASIH ada sebanyak ini (PP-28)
      belum_ada_pasokan  belum ada kedatangan yang bisa menutupnya"""
    from services import hak_roll
    from services import pasokan_bebas as pb
    per_barang: Dict[str, List[Dict[str, Any]]] = {}
    for r in await pb.baris(sorted({p for k in kurang.values() for p in k})):
        per_barang.setdefault(r["product_id"], []).append(r)
    bebas = await hak_roll.sisa_dilepas(sorted({p for o in orders for p in pb.yang_dilepas(o)}))
    out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for o in orders:
        if o["id"] not in kurang:
            continue
        rows = [r for p in kurang[o["id"]] for r in per_barang.get(p, [])]
        for p in await pb.pasokan_pesanan(o, rows, bebas):
            sumber = [r for r in per_barang.get(p["product_id"], []) if pb.bagian(r, o["id"]) > pb.EPS]
            datang = [{k: d[k] for k in ("source", "label", "tahap", "number", "eta", "qty")} | {"terikat": round(min(d["qty"], sum(
                j["qty"] for j in r.get("dijanjikan") or [] if j["so_id"] == o["id"])), 2)} for d, r in zip(p["kedatangan"], sumber)]
            ikat = round(sum(d["terikat"] for d in datang), 2)
            out[(o["id"], p["product_id"])] = {
                "terikat": ikat, "perkiraan": round(p["dari_kedatangan"] - ikat, 2), "ditahan_lot": p["ditahan_lot"], "dilepas": p["dilepas"],
                "belum_ada_pasokan": p["belum_ada_pasokan"], "kedatangan": datang}
        for pid, n in kurang[o["id"]].items():   # pesanan yang belum masuk antrean (draf lama): belum ada yang menutupnya
            out.setdefault((o["id"], pid), {**dict.fromkeys(PASOKAN, 0.0), "belum_ada_pasokan": n, "kedatangan": []})
    return out


def _lengkap(asal: Iterable[Dict[str, Any]]) -> str:
    """STOK-1 — kapan semua yang ditunggu pesanan itu sudah datang (dulu "Janji" di Stok per Keadaan). Kosong bila masih ada yang belum ada
    pasokannya, tertahan lot, dilepas, atau datangnya belum bertanggal."""
    asal = list(asal)
    eta = [k["eta"] for a in asal for k in a["kedatangan"]]
    return "" if not all(eta) or any(a[k] > 0 for a in asal for k in ("belum_ada_pasokan", "ditahan_lot", "dilepas")) else max(eta, default="")


def _tahap(asal: Iterable[Dict[str, Any]]) -> str:
    """Keadaan yang mendahului tanggal: barang yang ditunggu sudah di gudang (diperiksa, atau menunggu dibagikan)."""
    from services.pasokan_bebas import DIPINDAH, PERIKSA_MUTU, SIAP
    ada = {k["tahap"] for a in asal for k in a["kedatangan"]}
    return next((t for t in (SIAP, DIPINDAH, PERIKSA_MUTU) if t in ada), "")


# ── Isi layar ────────────────────────────────────────────────────────────────────────────────────────────────────
def _umur(iso: Any) -> int:
    dt = _waktu(iso)
    return max(0, (datetime.now(timezone.utc) - dt).days) if dt else 0


def _baris(o: Dict[str, Any], batas: Dict[str, int], sekarang: datetime) -> Dict[str, Any]:
    sampai, jenis = batas_pesanan(o)
    akhir, umur = _waktu(sampai), _umur(o.get("created_at"))
    return {"order_id": o["id"], "number": o.get("number"), "customer_id": o.get("customer_id") or "",
            "customer_name": o.get("customer_name", ""), "status": o.get("status"), "entity_id": o.get("entity_id"),
            "created_at": o.get("created_at"), "age_days": umur, "grand_total": round(float(o.get("grand_total") or 0), 2),
            "sales_name": o.get("sales_name") or "", "items_count": len(o.get("items") or []),
            "sampai": sampai, "jenis_batas": jenis, "lewat": bool(akhir and akhir <= sekarang),
            "segera_habis": bool(akhir and sekarang < akhir <= sekarang + timedelta(hours=batas["jam_ingat"])),
            "overdue": bool(batas["hari_umur"] and umur > batas["hari_umur"]),
            "belum_verifikasi": belum_diverifikasi(o),
            # Yang masuk akal menurut keadaan pesanannya; izin orangnya diperiksa layar dan pintunya sendiri. "Jadikan
            # pesanan jalan" = diajukan (sales) atau diperiksa lalu dilepas ke gudang (Admin Sales).
            "tahan": tercatat(o),   # PP-28 — sudah berapa kali dan sejak kapan stoknya ditahan
            "pesan_ulang": bisa_dipesan_ulang(o),   # PP-28 — barangnya dilepas orang, atau pesanan draf lama: bisa ditahan lagi
            "bisa": {"perpanjang": jenis == BATAS_PESAN, "lepas": o.get("status") in BISA_DILEPAS,
                     "ajukan": o.get("status") in ("reserved", "waiting_stock") and o.get("order_type") != "sample",
                     "lepas_gudang": o.get("status") in OPEN_FOR_REVIEW and o.get("order_type") != "sample"}}


def belum_diverifikasi(o: Dict[str, Any]) -> bool:
    # Trial 22 Okt — contoh (alur Admin Sample) dan pesanan dari Pesanan Khusus tidak melewati verifikasi Admin Sales.
    return o.get("status") in BISA_DIVERIFIKASI and o.get("order_type") != "sample" and not sudah_diverifikasi(o)


async def isi(scope: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    """Isi `GET /api/sales/keep-pending`. `scope` = saringan PT + pemilik dari pintunya."""
    from services import sales_p04_service as p04
    orders = await db.sales_orders.find({**scope, "status": {"$in": [*BELUM_JALAN, *SUDAH_JALAN]}}, _KOLOM
                                        ).sort("created_at", 1).to_list(None)   # G5-D — hitungannya untuk semua pesanan
    batas, sekarang = await batas_pt(entity_id), datetime.now(timezone.utc)
    tahan = await ditahan(orders)
    kurang = {o["id"]: k for o in orders if (k := kekurangan(o))}
    asal = await _pasokan(orders, kurang)
    pids = sorted({p for d in (*tahan.values(), *kurang.values()) for p in d})
    kain = {p["id"]: p async for p in db.products.find({"id": {"$in": pids}}, {
        "_id": 0, "id": 1, "name": 1, "sku": 1, "color": 1, "base_unit": 1})}
    keep: Dict[str, Dict[str, Any]] = {}
    pending: Dict[str, Dict[str, Any]] = {}
    per_pesanan: Dict[str, List[Dict[str, Any]]] = {"keep": [], "pending": []}
    belum: List[Dict[str, Any]] = []

    def barang(o: Dict[str, Any], pid: str) -> Dict[str, Any]:
        it, p = next((i for i in o.get("items") or [] if i.get("product_id") == pid), {}), kain.get(pid) or {}
        return {"product_id": pid, "product_name": p.get("name") or it.get("product_name") or pid,
                "sku": p.get("sku") or it.get("sku") or "", "color": p.get("color") or "",
                "unit": p.get("base_unit") or it.get("base_unit") or it.get("unit") or ""}

    for o in orders:
        baris, ada, kur = _baris(o, batas, sekarang), tahan.get(o["id"], {}), kurang.get(o["id"], {})
        baris["bisa"]["lepas"] = bool(baris["bisa"]["lepas"] and ada)
        baris["bisa"]["perpanjang"] = bool(baris["bisa"]["perpanjang"] and ada)
        for pid, r in ada.items():
            k = keep.setdefault(pid, {**barang(o, pid), "qty": 0.0, "qty_jalan": 0.0, "di_jalan": 0.0, "orders": []})
            if o["status"] not in BELUM_JALAN:
                k["qty_jalan"] = round(k["qty_jalan"] + r["qty"], 2)
                continue
            k["qty"], k["di_jalan"] = round(k["qty"] + r["qty"], 2), round(k["di_jalan"] + r["di_jalan"], 2)
            k["orders"].append({**baris, "qty": r["qty"], "di_jalan": r["di_jalan"], "rolls": r["rolls"], "sejak": r["sejak"]})
        for pid, n in kur.items():
            p = pending.setdefault(pid, {**barang(o, pid), "short_qty": 0.0, **dict.fromkeys(PASOKAN, 0.0), "orders": []})
            p["short_qty"] = round(p["short_qty"] + n, 2)
            for k in PASOKAN:
                p[k] = round(p[k] + asal[(o["id"], pid)][k], 2)
            p["orders"].append({**baris, "short_qty": n, "sejak": o.get("created_at") or "", **asal[(o["id"], pid)],
                                "supply": await p04._supply_refs(o, pid)})
        if baris["belum_verifikasi"]:
            belum.append({**baris, "also_pending": bool(kur)})
        isi_barang = [{**barang(o, pid), "ditahan": (ada.get(pid) or {}).get("qty", 0.0), "kurang": kur.get(pid, 0.0),
                       **{k: (asal.get((o["id"], pid)) or {}).get(k, 0.0) for k in PASOKAN}}
                      for pid in dict.fromkeys([*ada, *kur])]
        sejak = min((r["sejak"] for r in ada.values() if r["sejak"]), default="")
        if kur:
            eta = min((x["eta"] for pid in kur for x in asal[(o["id"], pid)]["kedatangan"] if x["eta"]), default="")
            per_pesanan["pending"].append({**baris, "barang": isi_barang, "sejak": sejak, "eta": eta, "lengkap": _lengkap(asal[(o["id"], pid)] for pid in kur),
                                           "tahap": _tahap(asal[(o["id"], pid)] for pid in kur)})
        elif ada and o["status"] in BELUM_JALAN:
            per_pesanan["keep"].append({**baris, "barang": isi_barang, "sejak": sejak})

    def dekat(r: Dict[str, Any]) -> Tuple[bool, str, str]:
        return (not r["sampai"], r["sampai"], r.get("created_at") or "")
    for k in keep.values():
        k["orders"].sort(key=dekat)
        k["so_count"] = len(k["orders"])
    per_pesanan["keep"].sort(key=dekat)
    for p in pending.values():
        p["so_count"] = len(p["orders"])
        p["eta"] = min((x["eta"] for r in p["orders"] for x in r["kedatangan"] if x["eta"]), default="")
        p["tahap"] = _tahap(p["orders"])
        p["supply_unknown_eta"] = any(not s.get("eta") for r in p["orders"] for s in r["supply"])
    keep_products = sorted((k for k in keep.values() if k["orders"]), key=lambda k: dekat(k["orders"][0]))
    pend_list = sorted(pending.values(), key=lambda p: -p["so_count"])
    di_jalan = await p04._transit_by_order([o["id"] for o in orders])
    dalam_jalan = [{**_baris(o, batas, sekarang), "lines": di_jalan[o["id"]]} for o in orders if di_jalan.get(o["id"])]
    n_keep, n_pend = len(per_pesanan["keep"]), len(per_pesanan["pending"])
    return {"keep": per_pesanan["keep"], "keep_products": keep_products, "pending": pend_list,
            "pending_orders": per_pesanan["pending"], "belum_verifikasi": belum, "in_transit": dalam_jalan,
            "keep_limit_days": batas["hari_umur"], "batas": batas,
            "counts": {"keep": n_keep, "keep_products": len(keep_products),
                       "keep_segera_habis": sum(1 for k in per_pesanan["keep"] if k["segera_habis"] or k["lewat"]),
                       "keep_overdue": sum(1 for k in belum if k["overdue"]),
                       "pending_orders": n_pend, "pending_products": len(pend_list),
                       "belum_verifikasi": len(belum), "in_transit_orders": len(dalam_jalan),
                       # satu pesanan tidak pernah muncul di dua daftar (kunci lama dipertahankan untuk pembaca lama)
                       "both": 0, "unique_orders": n_keep + n_pend}}


# ── Perpanjang ───────────────────────────────────────────────────────────────────────────────────────────────────
def _jam(iso: Any) -> str:
    dt = _waktu(iso)
    return f"{dt.astimezone(timezone(timedelta(hours=7))):%d/%m/%Y %H.%M} WIB" if dt else "-"


async def perpanjang(order: Dict[str, Any], actor: Dict[str, Any], *, batas_lama: str = "",
                     lewat_umur: bool = False) -> Dict[str, Any]:
    """Geser batas tahan sebuah pesanan ke sekarang + `sales.reservation_days`.

    Aman bila dua orang menekan bersamaan: tulisannya bersyarat pada batas yang DILIHAT penekan (`batas_lama`); yang kedua
    mendapat 409 berisi batas barunya. Penyapu pesanan lewat batas memakai syarat yang sama, jadi pesanan yang sedang
    digugurkan atau dilepas tidak ikut terpanjang. `sales.keep_max_age_days` > 0 → sales tidak bisa menahan melewati umur
    itu; `lewat_umur` = pelaku memegang izin verifikasi pesanan. Pembagian stok di latar yang sedang memegang pesanannya ditunggu."""
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(order["id"], "memperpanjang masa tahan"):
        return await _perpanjang(await db.sales_orders.find_one({"id": order["id"]}, {"_id": 0}) or order, actor,
                                  batas_lama=batas_lama or order.get("reservation_expires_at") or "", lewat_umur=lewat_umur)


async def _perpanjang(order: Dict[str, Any], actor: Dict[str, Any], *, batas_lama: str, lewat_umur: bool) -> Dict[str, Any]:
    from services import atomic_claim as saga
    from services import nilai_pengaturan as np
    from services import status_history as sh
    from services.inventory_service import EXPIRABLE_SO_STATUSES, reservation_expires_at
    status, lama = order.get("status"), order.get("reservation_expires_at")
    if status not in EXPIRABLE_SO_STATUSES:
        raise HTTPException(status_code=409, detail=(
            "Batas pesanan ini adalah batas bayar, jadi tidak diperpanjang dari sini." if order.get("pay_hold")
            else "Pesanan ini tidak punya batas tahan yang bisa diperpanjang. Muat ulang untuk melihat keadaannya."))
    if batas_lama and batas_lama != lama:
        raise HTTPException(status_code=409, detail=f"Batasnya sudah diubah orang lain menjadi {_jam(lama)}. Muat ulang untuk melihatnya.")
    sekarang = datetime.now(timezone.utc)
    baru = await reservation_expires_at(order.get("entity_id"), sekarang)
    from services import masa_tahan
    if masa_tahan.menunggu(order):   # PP-28 (C32) — selama menunggu manajer ada batasnya sendiri; tidak bisa dilewati dengan memperpanjang
        paling_lama = await masa_tahan.batas_menunggu(order)
        akhir = _waktu(lama)
        if baru > paling_lama and (paling_lama <= sekarang or (akhir and akhir >= paling_lama - timedelta(minutes=1))):
            raise HTTPException(status_code=409, detail=(
                f"Pesanan ini menunggu keputusan manajer, jadi barangnya ditahan paling lama sampai {_jam(lama)}. Minta keputusannya lebih dulu. "
                "Bila batasnya lewat, barangnya dilepas tetapi pesanannya tetap ada dan bisa dipesan ulang."))
        baru = min(baru, paling_lama)
    umur = int(await np.nilai("sales.keep_max_age_days", order.get("entity_id")))
    dibuat = _waktu(order.get("created_at"))
    if umur and dibuat and not lewat_umur:
        baru = min(baru, dibuat + timedelta(days=umur))
        if baru <= sekarang:
            raise HTTPException(status_code=409, detail=(
                f"Pesanan ini sudah lewat batas umur {umur} hari. Minta Admin Sales memperpanjangnya, atau jadikan pesanan jalan."))
    if (akhir := _waktu(lama)) and akhir >= baru:
        raise HTTPException(status_code=409, detail=f"Belum perlu diperpanjang. Barangnya ditahan sampai {_jam(lama)}.")
    sampai = baru.isoformat()
    catatan = f"Batas tahan diperpanjang sampai {_jam(sampai)}" + (f" (sebelumnya {_jam(lama)})" if lama else "")
    res = await db.sales_orders.update_one(
        {"id": order["id"], "status": status, "reservation_expires_at": lama, saga.LOCK: {"$exists": False}},
        {"$set": {"reservation_expires_at": sampai, "updated_at": now_iso(), **masa_tahan.hitung_lagi(order)},
         "$push": {"status_history": sh.entry(status, user=actor.get("name", ""), note=catatan, stage="batas_diperpanjang")}})
    if not res.modified_count:
        raise HTTPException(status_code=409, detail="Pesanan ini baru saja diubah orang lain. Muat ulang lalu periksa batasnya.")
    from dependencies import audit
    from services.doc_events import catat_kejadian
    await audit(actor.get("name", ""), "reservation_extended", "sales_order", order["id"],
                {"dari": lama, "sampai": sampai, "order_number": order.get("number", "")})
    await catat_kejadian("sales_order", order, "tenggat", aktor=actor, tenggat=sampai, catatan=catatan)
    return {"order_id": order["id"], "number": order.get("number"), "dari": lama or "", "sampai": sampai}
