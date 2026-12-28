"""F1b — SATU definisi **batas bawah harga jual** (price floor) untuk seluruh sistem.

MENGAPA ADA (keputusan pemilik, sesi 2026-08-10):
    *"Harga khusus pelanggan wajib persetujuan manajer bila di bawah harga PT/HPP.
      Cek dengan logic special price yang ada — logikanya harus SAMA, jangan duplikasi."*

Sebelum modul ini, pertanyaan **"harga ini terlalu murah?"** dijawab dua kali dengan
cara berbeda:
  · layar **Harga Khusus** (`price_approvals`) memakai `products.price` (harga GLOBAL)
    sebagai `normal_price` — biaya pokok (HPP) tidak pernah dilihat;
  · layar **Daftar Harga per Pelanggan** (F1b) belum memeriksa apa pun.
Akibatnya harga di bawah biaya pokok bisa lolos tanpa satu pun peringatan.

Sekarang KEDUA alur memanggil `evaluate()` yang sama, sehingga ambang, dasar
perhitungan, dan kalimat penjelasannya TIDAK MUNGKIN berbeda.

Dasar batas dapat diatur pemilik di **Pusat Pengaturan → Harga, Diskon & Komisi**:
  · `pricelist.customer_price_approval`      — nyalakan/matikan penjagaan
  · `pricelist.customer_price_floor`         — entity_price | hpp | both (bawaan)
  · `pricelist.customer_price_tolerance_pct` — toleransi persen di bawah batas
  · `pricelist.ingat_harga_pt_hari`          — harga PT yang baru diturunkan masih menjadi pembanding selama sekian hari

HPP dibaca dari SUMBER YANG SAMA dengan yang dipakai baris pesanan penjualan
(`costing_service.wac_for_product` → fallback `products.harga_pokok`) supaya angka
di peringatan sama dengan angka di laporan margin.
"""
from typing import Any, Dict, Optional

from fastapi import HTTPException

from core_utils import rupiah
from services import costing_service, pricelist_service
from services.config_resolver import value_of

K_ON = "pricelist.customer_price_approval"
K_BASIS = "pricelist.customer_price_floor"
K_TOL = "pricelist.customer_price_tolerance_pct"
K_INGAT = "pricelist.ingat_harga_pt_hari"

BASIS_LABEL = {
    "entity_price": "harga jual PT",
    "hpp": "biaya pokok (HPP)",
    # UAT 24 Okt (audit UI tahap 2) — G2-11: tanpa kurung (layar membungkusnya dalam kurung → "((…))").
    "both": "harga PT & HPP, dipakai yang lebih tinggi",
}


def _f(value: Any, fallback: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


async def settings_for(entity_id: str = "") -> Dict[str, Any]:
    """Kebijakan penjagaan harga yang BERLAKU (global → ditimpa per entitas)."""
    ctx = {"entity_id": entity_id or ""}
    basis = str(await value_of(K_BASIS, ctx) or "both").strip().lower()
    if basis not in BASIS_LABEL:
        basis = "both"
    tol = _f(await value_of(K_TOL, ctx), 0.0)
    return {
        "guard_on": bool(await value_of(K_ON, ctx)),
        "basis": basis,
        "basis_label": BASIS_LABEL[basis],
        "tolerance_pct": max(0.0, min(100.0, tol)),
    }


async def floor_for(entity_id: str, product: Optional[Dict[str, Any]],
                    cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Batas bawah harga untuk satu produk di satu entitas (per base unit).

    `entity_reference` = harga PT bila entitas punya pricelist sendiri, kalau tidak
    jatuh ke harga global — sengaja SAMA dengan yang dipakai saat menghitung harga
    baris pesanan, supaya "pembanding" di layar bukan angka karangan.
    """
    product = product or {}
    cfg = cfg or await settings_for(entity_id)
    pid = str(product.get("id") or "")
    global_price = round(_f(product.get("price")), 2)
    pt = await pricelist_service.resolve_sell_price(entity_id, pid, product)
    entity_reference = round(_f(pt.get("price"), global_price), 2)
    has_entity_price = pt.get("source") == "entity"

    hpp = await _modal(entity_id, product)

    candidates: Dict[str, float] = {}
    if cfg["basis"] in ("entity_price", "both") and entity_reference > 0:
        candidates["entity_price"] = entity_reference
    if cfg["basis"] in ("hpp", "both") and hpp > 0:
        candidates["hpp"] = hpp
    floor = round(max(candidates.values()), 2) if candidates else 0.0
    floor_from = max(candidates, key=lambda k: candidates[k]) if candidates else ""
    tol = cfg["tolerance_pct"]
    threshold = round(floor * (1 - tol / 100.0), 2) if floor > 0 else 0.0
    return {
        "product_id": pid, "sku": product.get("sku", ""),
        "product_name": product.get("name", ""),
        "base_unit": product.get("base_unit", "meter"),
        "global_price": global_price,
        "entity_price": entity_reference if has_entity_price else None,
        "entity_reference": entity_reference,
        "has_entity_price": has_entity_price,
        "hpp": hpp,
        "floor": floor, "floor_from": floor_from, "threshold": threshold,
        "guard_on": cfg["guard_on"], "basis": cfg["basis"],
        "basis_label": cfg["basis_label"], "tolerance_pct": tol,
    }


async def _modal(entity_id: str, product: Dict[str, Any]) -> float:
    """Harga pokok satu barang di satu PT: WAC roll PT itu, tanpa roll = harga pokok di data barangnya (0 = belum diketahui)."""
    hpp = 0.0
    if product.get("id"):
        try:
            hpp = _f((await costing_service.wac_for_product(product["id"], entity_id=entity_id or None, product=product) or {}).get("wac"))
        except Exception:  # noqa: BLE001 — HPP tidak boleh menjatuhkan penyimpanan harga
            hpp = 0.0
    return round(hpp if hpp > 0 else _f(product.get("harga_pokok")), 2)


async def di_bawah_modal(price: float, entity_id: str, product: Dict[str, Any]) -> bool:
    hpp = await _modal(entity_id, product)
    return hpp > 0 and round(_f(price), 2) < hpp - 0.005


async def alasan_di_bawah_modal(price: float, entity_id: str, product: Dict[str, Any], alasan: Any) -> str:
    """C16 (pemilik) — harga jual di bawah harga pokok diperingatkan dan diminta alasannya, tidak ditahan. Alasan yang sah → teksnya untuk disimpan
    bersama harganya; "" = tidak di bawah harga pokok. Angka harga pokoknya tidak disebut (belum tentu boleh dilihat pemakainya)."""
    if not await di_bawah_modal(price, entity_id, product):
        return ""
    from input_rules import MIN_REASON_LETTERS, reason_problem
    if reason_problem(alasan):
        raise HTTPException(status_code=409, detail={
            "code": "DI_BAWAH_MODAL", "product_id": product.get("id"),
            "message": f"{rupiah(price)} untuk {product.get('name') or product.get('sku')} di bawah harga pokok. Bila memang disengaja, isi "
                       f"alasannya (paling sedikit {MIN_REASON_LETTERS} huruf)."})
    return str(alasan).strip()


def _pct(value: float) -> str:
    """Persen gaya Indonesia: 45.9 → '45,9' (bukan '45.9')."""
    return f"{value:.1f}".replace(".", ",")


async def _acuan_pt_lalu(entity_id: str, product_id: str) -> float:
    """PG-772 — harga PT tertinggi yang pernah dipakai sedikitnya sehari dalam `pricelist.ingat_harga_pt_hari` hari terakhir (0 = tidak dilihat).
    Tanpa ini batas bawah harga pelanggan bisa dilewati dengan menurunkan harga PT sebentar. Harga yang dibetulkan pada hari yang sama tidak
    dihitung."""
    from datetime import datetime, timedelta

    from core_utils import now_iso
    from db import db
    from services.harga_masa import hari_buku
    from services.versi_warna import versi_lain
    hari = int(_f(await value_of(K_INGAT, {"entity_id": entity_id or ""})))
    if hari <= 0 or not entity_id or not product_id:
        return 0.0
    kini = now_iso()
    batas = hari_buku((datetime.fromisoformat(kini) - timedelta(days=hari)).isoformat())
    for ids in ([product_id], (await versi_lain([product_id])).get(product_id, [])):
        rows = await db.entity_prices.find({"entity_id": entity_id, "product_id": {"$in": ids}, "is_listed": {"$ne": False}}, {
            "_id": 0, "sell_price": 1, "valid_from": 1, "valid_until": 1, "created_at": 1, "updated_at": 1, "status": 1}).to_list(None)
        harga = []
        for r in rows:
            mulai = max(hari_buku(r.get("valid_from") or ""), hari_buku(r.get("created_at") or ""))
            akhir = hari_buku(min(x for x in (r.get("valid_until"), kini, r.get("updated_at") if r.get("status") != "active" else "") if x))
            if akhir >= batas and akhir > mulai:
                harga.append(_f(r.get("sell_price")))
        if harga:
            return max(harga)
    return 0.0


async def evaluate(price: float, entity_id: str, product: Optional[Dict[str, Any]],
                   cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Boleh langsung berlaku, atau wajib persetujuan manajer?

    Return (dipakai backend & ditampilkan apa adanya di layar):
      {..floor_for.., price, below_floor, needs_approval, gap, gap_pct,
       margin_pct, reasons[], summary}
    """
    info = await floor_for(entity_id, product, cfg)
    price = round(_f(price), 2)
    unit = info["base_unit"]
    lalu = await _acuan_pt_lalu(entity_id, info["product_id"]) if info["basis"] in ("entity_price", "both") else 0.0
    if lalu > info["entity_reference"] and lalu > info["floor"]:   # PG-772 — harga PT baru saja diturunkan
        info.update(floor=round(lalu, 2), floor_from="entity_price", threshold=round(lalu * (1 - info["tolerance_pct"] / 100.0), 2),
                    harga_pt_sebelumnya=round(lalu, 2))
    floor = info["floor"]
    below = bool(floor > 0 and price < info["threshold"] - 0.005)
    reasons = []
    if info["basis"] in ("entity_price", "both") and info["entity_reference"] > 0 \
            and price < info["entity_reference"] - 0.005:
        drop = (info["entity_reference"] - price) / info["entity_reference"] * 100.0
        label = "harga PT" if info["has_entity_price"] else "harga umum"
        reasons.append(f"{rupiah(price)}/{unit} berada {_pct(drop)}% di bawah {label} "
                       f"{rupiah(info['entity_reference'])}/{unit}.")
    if info.get("harga_pt_sebelumnya") and price < info["harga_pt_sebelumnya"] - 0.005:
        reasons.append(f"Harga PT baru saja turun dari {rupiah(info['harga_pt_sebelumnya'])}/{unit}, jadi pembandingnya masih harga itu.")
    if info["basis"] in ("hpp", "both") and info["hpp"] > 0 and price < info["hpp"] - 0.005:
        reasons.append(f"{rupiah(price)}/{unit} berada DI BAWAH biaya pokok "
                       f"{rupiah(info['hpp'])}/{unit} — setiap {unit} terjual merugi.")
    margin_pct = (round((price - info["hpp"]) / price * 100.0, 2)
                  if price > 0 and info["hpp"] > 0 else None)
    needs = bool(info["guard_on"] and below)
    if not below:
        summary = (f"Harga aman: {rupiah(price)}/{unit} tidak di bawah batas "
                   f"{rupiah(floor)}/{unit}." if floor > 0 else
                   "Belum ada pembanding harga PT/HPP untuk produk ini.")
    elif needs:
        summary = ("Harga di bawah batas — perlu persetujuan manajer sebelum berlaku. "
                   + " ".join(reasons))
    else:
        summary = ("Harga di bawah batas, tetapi penjagaan persetujuan sedang DIMATIKAN "
                   "di Pusat Pengaturan. " + " ".join(reasons))
    return {
        **info, "price": price, "below_floor": below, "needs_approval": needs,
        "gap": round(floor - price, 2) if floor > 0 else 0.0,
        "gap_pct": round((floor - price) / floor * 100.0, 2) if floor > 0 else 0.0,
        "margin_pct": margin_pct, "reasons": reasons, "summary": summary,
    }


#: Isian batas bawah yang SAMA DENGAN modal bila dasar batasnya HPP (`floor_from == "hpp"`).
_TURUNAN_BATAS = ("floor", "floor_price", "threshold", "gap", "gap_pct")


def tanpa_hpp(info: Dict[str, Any]) -> Dict[str, Any]:
    """G1-E (O3-4) — hasil penjaga harga untuk pembaca tanpa izin lihat harga pokok: keputusannya (di bawah batas? butuh
    persetujuan?) tetap ada, angka modal dan turunannya tidak. Batas yang berasal dari harga jual PT tidak berubah."""
    out = {k: v for k, v in info.items() if k not in ("hpp", "margin_pct")}
    dari_modal = info.get("floor_from") == "hpp"
    if dari_modal:
        out = {k: v for k, v in out.items() if k not in _TURUNAN_BATAS}
        out["floor_from"] = ""
    alasan = info.get("reasons")
    if isinstance(alasan, list):
        jual = [r for r in alasan if "biaya pokok" not in str(r)]
        if len(jual) < len(alasan):
            jual.append("Harga berada di bawah batas perusahaan.")
        out["reasons"] = jual
    if "summary" in info and (dari_modal or "biaya pokok" in str(info.get("summary") or "")):
        out["summary"] = ("Harga aman: tidak di bawah batas perusahaan." if not info.get("below_floor") else
                          "Harga di bawah batas perusahaan — perlu persetujuan manajer sebelum berlaku."
                          if info.get("needs_approval") else
                          "Harga di bawah batas perusahaan, tetapi penjagaan persetujuan sedang DIMATIKAN "
                          "di Pusat Pengaturan.")
    return out


async def evaluate_product_id(price: float, entity_id: str, product_id: str,
                              cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Versi praktis bila pemanggil hanya punya `product_id`."""
    from db import db  # impor lokal: modul ini dipakai juga oleh skrip audit
    product = await db.products.find_one({"id": product_id}, {"_id": 0}) or {}
    return await evaluate(price, entity_id, product, cfg)
