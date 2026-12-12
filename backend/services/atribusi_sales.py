"""PLG-T8 — atribusi sales BERTANGGAL: porsi per sales dan pemilik toko pada tanggal pesanan.

Keputusan pemilik KP-2 (spec `docs/superpowers/specs/2026-12-11-pelanggan-toko-design.md` §2, §6.6): sesudah toko pindah
sales, angka lama (Capaian, KPI, komisi) tetap milik sales PADA WAKTU ITU. Pemilik angka pesanan = potret
`sales_attribution` (K-21, dicatat saat pesanan dibuat). Pesanan lama TANPA potret memakai aturan berantai
`analytics_facts.attribute_sales` (tim → sales pesanan → pembuat berkategori sales → pemilik toko); langkah terakhir —
dan mode `customer_owner` fakta Tanya KN — memakai pemilik toko pada `tanggal_buku(created_at)` pesanan (`owner_at`,
riwayat `customer_owner_history` lewat `customer_ownership.pemilik_pada_banyak`), bukan pemilik sekarang. Toko tanpa
baris riwayat (data lama sebelum skrip isi-awal) → pemilik sekarang, sama dengan perilaku sebelum modul ini.

Pemakai: `analytics_facts._write` (fakta Tanya KN), `incentive_facts._context` (fakta insentif), `komisi_kb0.Atribusi`
(komisi & KPI), `incentive_achievement._kumpulkan` (Capaian mode `pemilik_pelanggan`), `profitability_service._Ctx`
(profitabilitas per sales).
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Set, Tuple

from db import db
from services.book_date import tanggal_buku

Atr = List[Tuple[str, float]]


def sales_utama(atr: Atr) -> str:
    """Sales dengan porsi terbesar; seri → yang pertama. Kosong → "" (Tanpa sales)."""
    utama, terbesar = "", None
    for sid, porsi in atr or []:
        if terbesar is None or porsi > terbesar:
            utama, terbesar = sid, porsi
    return utama


def bagi_porsi(jumlah: int, atr: Atr) -> Dict[str, int]:
    """Bagi `jumlah` (bilangan bulat, mis. rupiah) menurut porsi: `round` per anggota, selisih pembulatan ditaruh di
    anggota TERAKHIR sehingga Σ = `jumlah`. Sales yang muncul dua kali dijumlahkan. Tanpa anggota → {}."""
    out: Dict[str, int] = {}
    if not atr:
        return out
    sisa = int(jumlah)
    for sid, porsi in atr[:-1]:
        bagian = round(jumlah * porsi)
        out[sid] = out.get(sid, 0) + bagian
        sisa -= bagian
    akhir = atr[-1][0]
    out[akhir] = out.get(akhir, 0) + sisa
    return out


def tanggal_pesanan(order: Dict[str, Any]) -> str:
    """Tanggal buku WIB pesanan (`created_at`); kosong / tidak dikenali → ""."""
    nilai = order.get("created_at")
    if not nilai:
        return ""
    try:
        return tanggal_buku(nilai)
    except ValueError:
        return ""


async def pemilik_tanggal_pesanan(orders: Iterable[Dict[str, Any]]) -> Dict[str, str]:
    """`order_id` → sales pemilik toko pada tanggal pesanan ("" = toko lepas saat itu). Pesanan tanpa id, pelanggan,
    atau tanggal, dan pelanggan yang tidak ada, tidak dimuat — pemanggil memakai pemilik sekarang (langkah terakhir
    rantai lama). Satu kueri riwayat per 1.000 pelanggan."""
    from services.customer_ownership import pemilik_pada_banyak
    pasangan: Dict[str, Tuple[str, str]] = {}
    for o in orders:
        oid, cid, tgl = o.get("id") or "", o.get("customer_id") or "", tanggal_pesanan(o)
        if oid and cid and tgl:
            pasangan[oid] = (cid, tgl)
    if not pasangan:
        return {}
    peta = await pemilik_pada_banyak(pasangan.values())
    return {oid: peta[p] for oid, p in pasangan.items() if p in peta}


async def pemilik_pada_baris(rows: Iterable[Dict[str, Any]]) -> Dict[Tuple[str, str], str]:
    """(`customer_id`, `date_wib`) baris fakta → pemilik toko pada tanggal baris itu (Capaian `pemilik_pelanggan`)."""
    from services.customer_ownership import pemilik_pada_banyak
    pasangan = {(r.get("customer_id") or "", r.get("date_wib") or "") for r in rows}
    return await pemilik_pada_banyak(p for p in pasangan if p[0] and p[1])


async def pelanggan_pernah_dipegang(sales_id: str) -> Set[str]:
    """Toko yang PERNAH dipegang `sales_id` menurut riwayat pemilik (semua masa, termasuk yang sudah pindah) — supaya
    pesanan lama tanpa potret pada toko yang sudah pindah tetap terbaca untuk sales lamanya."""
    from services.customer_ownership import COLL
    if not sales_id:
        return set()
    return {c for c in await db[COLL].distinct("customer_id", {"sales_id": sales_id}) if c}
