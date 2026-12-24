"""G5-A — SATU definisi angka penjualan (keputusan pemilik #2, `docs/gelombang-besar/KEPUTUSAN.md`).

Dulu ada enam cara menghitung "penjualan" (termasuk PPN atau tidak, hanya pesanan terpenuhi atau semua yang hidup, sample
ikut atau tidak, hari UTC atau WIB), sehingga angka bulan yang sama berbeda di tiap layar. Kini dua angka saja, dan keduanya
diberi nama:

    Pesanan    nilai pesanan TANPA PPN, sesudah diskon, dan TANPA pesanan batal. Tanggal = tanggal pesanan dibuat (WIB).
               Tidak dihitung: batal, draf, kedaluwarsa, ditolak; pesanan sample; pesanan pengganti retur (barang yang
               sama sudah dihitung di pesanan asalnya). Retur TIDAK mengurangi angka ini: retur mengurangi Terkirim.
    Terkirim   nilai barang yang sudah dikirim TANPA PPN, dikurangi retur dan koreksi turun (nota kredit), ditambah koreksi
               naik (nota debit). Tanggal = tanggal surat jalan / retur disetujui / nota terbit (WIB). Sama dengan pendapatan
               penjualan di buku besar (`incentive_facts`, dijaga INV-KM-1), jadi sample berbayar ikut.

Berkas ini satu-satunya tempat menulis saringan status dan rumus nilainya: kueri Mongo atas `sales_orders`, padanan Python
satu dokumen, dan saringan atas tabel fakta `fact_sales_lines` / `fact_shipment_sales`. Penjaga
`scripts/guardrails/verify_definisi_penjualan.py` (INV-JUAL-01) menolak penjumlahan penjualan baru di luar berkas ini dan
`services/dasbor_penjualan.py`.

Aturan yang SENGAJA berbeda dan tidak diubah nilainya, hanya diberi nama:
* `sales_force_service.sales_kpi` dan target sales: "nilai pesanan termasuk PPN menurut porsi sales" (dasar KPI & komisi).
* Insentif: dasar omzet per PT menurut pengaturannya sendiri (`incentive_definitions`); dasar "terkirim" = Terkirim TANPA
  koreksi naik (`incentive_facts.BACA_INSENTIF`).
* Nilai tagihan/piutang (`customer_service._order_grand_total`): yang ditagih ke pelanggan, termasuk PPN dan nota debit.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from db import db

#: Status yang tidak pernah dihitung sebagai penjualan. Satu daftar: `customer_service.DEAD_STATUSES` membacanya dari sini.
STATUS_TIDAK_DIHITUNG = ("cancelled", "draft", "expired", "rejected")

PESANAN = "pesanan"
TERKIRIM = "terkirim"

NAMA: Dict[str, str] = {
    PESANAN: "Pesanan", TERKIRIM: "Terkirim", "jumlah_pesanan": "Jumlah pesanan", "rata_rata": "Rata-rata per pesanan",
    "pelanggan_aktif": "Pelanggan aktif",
}
KETERANGAN: Dict[str, str] = {
    PESANAN: "Nilai pesanan yang dibuat pada periode ini, sesudah diskon, tanpa PPN dan tanpa pesanan batal. Draf, pesanan "
             "ditolak atau kedaluwarsa, sample, dan pesanan pengganti retur juga tidak dihitung.",
    TERKIRIM: "Nilai barang yang dikirim pada periode ini, tanpa PPN, sesudah dikurangi retur dan koreksi turun, ditambah "
              "koreksi naik (nota debit). Sama dengan pendapatan penjualan di pembukuan.",
    "jumlah_pesanan": "Jumlah pesanan pembentuk angka Pesanan.",
    "rata_rata": "Pesanan dibagi jumlah pesanan.",
    "pelanggan_aktif": "Pelanggan berbeda yang memesan pada periode ini.",
}
#: Nama angka lain yang rumusnya memang berbeda (dipakai label layar supaya tidak terbaca "penjualan" yang sama).
NAMA_DASAR_KPI = "Nilai pesanan termasuk PPN (dasar KPI)"

#: Nilai satu pesanan di kueri Mongo: total tagihan − PPN (sesudah diskon).
NILAI_PESANAN: Dict[str, Any] = {"$subtract": [{"$ifNull": ["$grand_total", "$total_amount"]},
                                               {"$ifNull": ["$ppn_amount", 0]}]}
#: Nilai satu baris barang (sebelum `$unwind`: simpan `RASIO_BARIS`; sesudahnya: `NILAI_BARIS` × rasio itu). Bagian baris atas
#: nilai pesanan, jadi Σ baris = Pesanan juga bila ada diskon pesanan atau harga termasuk PPN.
_BARIS = {"$ifNull": ["$$it.line_total", {"$ifNull": ["$$it.subtotal", 0]}]}
_JUMLAH_BARIS = {"$sum": {"$map": {"input": {"$ifNull": ["$items", []]}, "as": "it", "in": _BARIS}}}
RASIO_BARIS: Dict[str, Any] = {"$cond": [{"$gt": [_JUMLAH_BARIS, 0]}, {"$divide": [NILAI_PESANAN, _JUMLAH_BARIS]}, 0]}
NILAI_BARIS: Dict[str, Any] = {"$ifNull": ["$items.line_total", {"$ifNull": ["$items.subtotal", 0]}]}
#: Nilai baris di tabel fakta. Keduanya SUDAH dikali porsi sales (`split`) saat dibangun: jangan dikalikan lagi.
NILAI_FAKTA_PESANAN = "$net_alloc"
NILAI_FAKTA_TERKIRIM = "$net"


def _f(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def saring_pesanan(extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Kueri `sales_orders` yang dihitung sebagai Pesanan. `replacement_for_return: None` cocok untuk kolom kosong maupun
    tidak ada (tautan pengganti ditulis sesudah pesanannya lahir)."""
    return {"status": {"$nin": list(STATUS_TIDAK_DIHITUNG)}, "order_type": {"$ne": "sample"}, "replacement_for_return": None,
            **(extra or {})}


def dihitung(order: Dict[str, Any]) -> bool:
    """Padanan Python `saring_pesanan` untuk satu dokumen pesanan."""
    return (order.get("status") not in STATUS_TIDAK_DIHITUNG and order.get("order_type") != "sample"
            and not order.get("replacement_for_return"))


def nilai_pesanan(order: Dict[str, Any]) -> float:
    """Padanan Python `NILAI_PESANAN`: nilai satu pesanan tanpa PPN."""
    total = order.get("grand_total") if order.get("grand_total") is not None else order.get("total_amount")
    return round(_f(total) - _f(order.get("ppn_amount")), 2)


def saring_fakta_pesanan(extra: Optional[Dict[str, Any]] = None, *, sample: Optional[bool] = False) -> Dict[str, Any]:
    """Saringan `fact_sales_lines` untuk angka Pesanan. `sample`: False = tanpa sample (bawaan), True = hanya sample,
    None = keduanya."""
    q: Dict[str, Any] = {"is_live": True, "is_replacement": {"$ne": True}}
    if sample is not None:
        q["is_sample"] = bool(sample)
    return {**q, **(extra or {})}


def saring_fakta_terkirim(extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Saringan `fact_shipment_sales` untuk angka Terkirim: tanpa baris nota utuh yang hanya untuk insentif (pecahannya per
    barang sudah ada di tabel yang sama)."""
    return {"untuk": {"$ne": "insentif"}, **(extra or {})}


# ── Penjumlahan langsung dari pesanan (layar yang belum/tidak perlu tabel fakta) ─────────────────────────────────────
def _gabung(cakupan: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Cakupan pemanggil (PT, kepemilikan, lini, tanggal) DAN saringan Pesanan: tidak saling menimpa kunci."""
    return {"$and": [cakupan, saring_pesanan()]} if cakupan else saring_pesanan()


async def total_pesanan(cakupan: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`{jumlah, nilai}` pesanan yang dihitung di dalam `cakupan`."""
    r = await db.sales_orders.aggregate([{"$match": _gabung(cakupan)}, {"$group": {
        "_id": None, "n": {"$sum": 1}, "v": {"$sum": NILAI_PESANAN}}}]).to_list(1)
    return {"jumlah": int(r[0]["n"]) if r else 0, "nilai": round(_f(r[0]["v"]), 2) if r else 0.0}


async def nilai_per_pelanggan(cakupan: Optional[Dict[str, Any]] = None, *, limit: int = 0,
                              urut: str = "nilai") -> List[Dict[str, Any]]:
    """`[{customer_id, customer_name, jumlah, nilai, terakhir}]`, terbesar dulu (`urut`: `nilai` | `jumlah`)."""
    kunci = {"nilai": "v", "jumlah": "n"}[urut]
    pipa: List[Dict[str, Any]] = [
        {"$match": _gabung(cakupan)},
        {"$group": {"_id": "$customer_id", "nama": {"$first": "$customer_name"}, "n": {"$sum": 1},
                    "v": {"$sum": NILAI_PESANAN}, "akhir": {"$max": "$created_at"}}},
        {"$sort": {kunci: -1, "_id": 1}}]
    if limit:
        pipa.append({"$limit": int(limit)})
    return [{"customer_id": r["_id"], "customer_name": r.get("nama") or "", "jumlah": int(r["n"]),
             "nilai": round(_f(r["v"]), 2), "terakhir": r.get("akhir")} async for r in db.sales_orders.aggregate(pipa)]


async def nilai_per_bulan(cakupan: Optional[Dict[str, Any]], bulan: List[str]) -> List[Dict[str, Any]]:
    """`[{bulan, jumlah, nilai}]` untuk tiap `YYYY-MM` di `bulan` (urut naik, bulan tanpa pesanan bernilai 0). Dijumlah di
    sini, bukan di database, karena batas bulannya WIB sedangkan jam pesanan tersimpan UTC."""
    from services.book_date import tanggal_buku
    out = {b: {"bulan": b, "jumlah": 0, "nilai": 0.0} for b in bulan}
    if not bulan:
        return []
    # Mundur satu hari dari awal bulan pertama: pesanan lewat tengah malam WIB masih bertanggal kemarin menurut UTC.
    awal = f"{bulan[0]}-01"
    from datetime import date, timedelta
    mulai = (date.fromisoformat(awal) - timedelta(days=1)).isoformat()
    async for o in db.sales_orders.find({"$and": [_gabung(cakupan), {"created_at": {"$gte": mulai}}]},
                                        {"_id": 0, "created_at": 1, "grand_total": 1, "total_amount": 1, "ppn_amount": 1}):
        b = out.get(tanggal_buku(o.get("created_at"))[:7])
        if b:
            b["jumlah"] += 1
            b["nilai"] = round(b["nilai"] + nilai_pesanan(o), 2)
    return [out[b] for b in bulan]
