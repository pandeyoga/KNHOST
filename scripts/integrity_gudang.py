"""G2-C (SKM-16, SKM-18) — pemeriksa data gudang yang dihitung di database, bukan dari potongan baris.

* `periksa_mutasi(db)`    INV-MOV-01..04 atas SEMUA baris `inventory_movements` (dulu hanya 20.000 baris pertama).
* `periksa_turunan(db)`   INV-TURUN-01: SPK QC dan sesi cek muat yang masih terbuka untuk pesanan yang sudah mati. Daftarnya sama
                          dengan yang dipakai pembatal (`services/turunan_pesanan.TERBUKA`).
* `jaga_batas(...)`       pembungkus `to_list(n)`: pemeriksa yang membaca tepat `n` baris berarti datanya terpotong, dan itu
                          dicatat sebagai pelanggaran (INV-BATAS-01), bukan lolos diam-diam.

Ketiganya murni (tidak mencetak) supaya bisa diuji sendiri."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Callable, Dict, List

SKRIP = Path(__file__).resolve().parent
#: Waktu lengkap dengan zona: `2026-12-17T01:24:10+00:00` atau berakhiran `Z`.
WAKTU_LENGKAP = r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})$"
WAKTU_TANPA_ZONA = r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?)?$"


async def periksa_mutasi(db) -> Dict[str, Any]:
    """→ {total, awal, ganda: [teks], yatim: [teks], nol, waktu: {kosong, tanpa_zona, tak_terbaca}}.

    Stok awal dicatat per roll (satu baris satu roll), jadi "ganda" berarti roll yang sama dicatat dua kali; baris lama
    tanpa roll dibandingkan per barang, gudang, dan pemilik."""
    sys.path.insert(0, str(SKRIP.parent / "backend"))
    from services.movement_catalog import MOVEMENT_TYPES, N, P
    # Pindah rak, potong sample, dan sejenisnya tidak mengubah jumlah: angka nol di situ memang benar (panjangnya di `cut_length`).
    tanpa_jumlah = [k for k, v in MOVEMENT_TYPES.items() if v["arah"] in (P, N)]
    mov = db.inventory_movements
    ganda: List[str] = []
    awal = 0
    async for g in mov.aggregate([
            {"$match": {"movement_type": "initial_stock"}},
            {"$group": {"_id": {"p": "$product_id", "w": "$warehouse_id", "o": "$owner_entity_id", "r": "$roll_id"}, "n": {"$sum": 1}}},
            {"$group": {"_id": {"n": "$n"}, "kelompok": {"$sum": 1}, "contoh": {"$first": "$_id"}}}], allowDiskUse=True):
        awal += g["kelompok"]
        if g["_id"]["n"] > 1:
            c = g["contoh"]
            ganda.append(f"{g['kelompok']} kelompok tercatat {g['_id']['n']} kali, mis. {c.get('r') or c.get('p')} di {c.get('w')}")
    produk = set(await db.products.distinct("id"))
    gudang = set(await db.warehouses.distinct("id"))
    yatim = [f"{g['n']} mutasi {g['_id'].get('p')} di {g['_id'].get('w')}"
             async for g in mov.aggregate([{"$group": {"_id": {"p": "$product_id", "w": "$warehouse_id"}, "n": {"$sum": 1}}}],
                                          allowDiskUse=True)
             if g["_id"].get("p") not in produk or g["_id"].get("w") not in gudang]
    kosong = await mov.count_documents({"timestamp": {"$in": [None, ""]}})
    lengkap = await mov.count_documents({"timestamp": {"$regex": WAKTU_LENGKAP}})
    tanpa = await mov.count_documents({"timestamp": {"$regex": WAKTU_TANPA_ZONA}})
    total = await mov.count_documents({})
    return {"total": total, "awal": awal, "ganda": ganda, "yatim": yatim,
            "nol": await mov.count_documents({"quantity": {"$in": [0, None]}, "movement_type": {"$nin": tanpa_jumlah}}),
            "waktu": {"kosong": kosong, "tanpa_zona": tanpa, "tak_terbaca": total - kosong - lengkap - tanpa}}


async def periksa_turunan(db) -> List[str]:
    """Kerja gudang yang masih terbuka untuk pesanan batal/kedaluwarsa (satu teks per dokumen)."""
    sys.path.insert(0, str(SKRIP.parent / "backend"))
    from services.turunan_pesanan import MATI, TERBUKA
    out: List[str] = []
    for koleksi, saring, kolom, sebutan in TERBUKA:
        per: Dict[str, List[str]] = {}
        async for d in db[koleksi].find(saring, {"_id": 0, "id": 1, "number": 1, kolom: 1}):
            per.setdefault(d.get(kolom) or "", []).append(d.get("number") or d["id"])
        async for so in db.sales_orders.find({"id": {"$in": [k for k in per if k]}, "status": {"$in": list(MATI)}},
                                             {"_id": 0, "id": 1, "number": 1, "status": 1}):
            out += [f"{sebutan} {n} untuk {so.get('number')} ({so['status']})" for n in per[so["id"]]]
    return out


def jaga_batas(asli: Callable[..., Any], terpotong: List[str], folder: Path = SKRIP) -> Callable[..., Any]:
    """Bungkus `cursor.to_list`: panggilan dari berkas di `folder` yang mengembalikan tepat sebanyak batasnya dicatat di
    `terpotong`. Panggilan layanan aplikasi (yang memang membaca per halaman) tidak ikut dinilai."""
    def to_list(self, length=None):
        pemanggil = sys._getframe(1)
        hasil = asli(self, length)
        berkas = Path(pemanggil.f_code.co_filename).resolve()
        if not length or berkas.parent != folder:
            return hasil
        asal = f"{berkas.name}:{pemanggil.f_lineno} batas {length}"

        async def _baca():
            rows = await hasil
            if len(rows) >= length and asal not in terpotong:
                terpotong.append(asal)
            return rows
        return _baca()
    return to_list
