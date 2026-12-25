"""G2-D — pemeriksa masa berlaku harga (INV-HRG-01) untuk `verify_data_integrity.py`.

Masa berlaku dibandingkan sebagai teks, jadi harus tersimpan `YYYY-MM-DD…`. Harga yang diimpor sebelum perbaikan G2-D bisa
menyimpan `17/12/2026` apa adanya: harga itu tidak pernah berlaku atau tidak pernah berakhir. `periksa_tanggal_harga(db)` murni
(hanya membaca, tidak mencetak, tidak memperbaiki) supaya bisa diuji sendiri. Cara membetulkannya: impor ulang berkasnya, atau
tetapkan harganya lagi dari layar."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

#: koleksi → sebutannya di laporan
KOLEKSI = {"entity_prices": "harga PT", "customer_prices": "harga pelanggan", "price_approvals": "pengajuan harga khusus"}
#: Sudah tidak dipakai siapa pun, jadi tanggalnya tidak berakibat lagi.
MATI = ("inactive", "rejected", "cancelled", "superseded", "revoked")
KOLOM = {"valid_from": "berlaku dari", "valid_until": "berlaku sampai"}


async def periksa_tanggal_harga(db) -> Dict[str, Any]:
    """→ {total, salah: [teks]} atas harga yang masih hidup; tanggal kosong = tanpa batas (sah)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
    from services.book_date import tanggal_buku

    def terbaca(nilai: Any) -> bool:
        try:
            return bool(tanggal_buku(nilai))
        except ValueError:
            return False
    total = 0
    salah: List[str] = []
    for koleksi, sebutan in KOLEKSI.items():
        async for d in db[koleksi].find({"status": {"$nin": list(MATI)}},
                                        {"_id": 0, "id": 1, "sku": 1, "entity_id": 1, "customer_name": 1, **{k: 1 for k in KOLOM}}):
            total += 1
            rusak = [f"{label} \u201c{d[k]}\u201d" for k, label in KOLOM.items() if d.get(k) not in (None, "") and not terbaca(d[k])]
            if rusak:
                pemilik = " ".join(str(x) for x in (d.get("entity_id"), d.get("customer_name")) if x)
                salah.append(f"{sebutan} {d.get('sku') or d.get('id')} ({pemilik or d.get('id')}): {', '.join(rusak)}")
    return {"total": total, "salah": salah}
