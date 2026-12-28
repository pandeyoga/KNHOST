"""PRODUK-1 (T-11, T-13, T-15) — catatan kerja pendaftaran dipisahkan dari keterangan untuk pelanggan.

Impor Barang Masuk Manual dan skrip opname 18 dan 22 Des menulis nama berkas, batch, pemasok, dan "PERKIRAAN" di `description` artikel, lalu
diwarisi variannya. Kalimat itu tampil sebagai keterangan produk di katalog, kasir, dan etalase. Sejak ini:

* yang baru ditulis di `catatan_kerja` dan `perkiraan` = {"gramasi": 160, "lebar": 1.48} (angka bawaan, belum diukur);
* yang lama dikenali dari kalimat pembukanya saat dibaca (`pisahkan`), tanpa mengubah datanya. Begitu keterangannya diisi orang, catatannya
  ikut dipindahkan (`susun_simpanan`).

`catatan_kerja` hanya dikirim kepada yang boleh mengubah produk (`catalog_access.public_product`).
"""
import re
from typing import Any, Dict

PEMBUKA = re.compile(
    r"^\s*(Didaftarkan dari impor Excel Barang Masuk Manual|Barang baru opname Gudang|PRODUK SEMENTARA dari opname gudang)\b")
UKURAN = re.compile(r"[Ll]ebar (\d+(?:[.,]\d+)?) m & gramasi (\d+(?:[.,]\d+)?) g/m² PERKIRAAN")
_SAMA = 1e-6


def _angka(v: Any) -> float:
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return 0.0


def pisahkan(dok: Dict[str, Any]) -> Dict[str, Any]:
    """`{description, catatan_kerja, perkiraan}` satu artikel atau varian. `perkiraan` = nama ukuran yang nilainya masih angka bawaan."""
    teks, catatan, bawaan = str(dok.get("description") or ""), str(dok.get("catatan_kerja") or ""), dict(dok.get("perkiraan") or {})
    if PEMBUKA.match(teks):
        catatan, teks = teks.strip(), ""
        ukur = UKURAN.search(catatan)
        if ukur and not bawaan:
            bawaan = {"lebar": _angka(ukur.group(1)), "gramasi": _angka(ukur.group(2))}
    return {"description": teks, "catatan_kerja": catatan,
            "perkiraan": [k for k in ("gramasi", "lebar") if k in bawaan and abs(_angka(dok.get(k)) - _angka(bawaan[k])) < _SAMA]}


def untuk_layar(dok: Dict[str, Any], *, manage: bool) -> Dict[str, Any]:
    """Isian yang ditimpakan ke jawaban server. Catatan kerjanya hanya untuk yang boleh mengubah produk; nama pemasok ada di dalamnya."""
    p = pisahkan(dok)
    return {"description": p["description"], **({"catatan_kerja": p["catatan_kerja"]} if manage and p["catatan_kerja"] else {}),
            **({"perkiraan": p["perkiraan"]} if p["perkiraan"] else {})}


def seperti_dilihat(dok: Dict[str, Any]) -> Dict[str, Any]:
    """Dokumen dengan `description` seperti yang tampil di layar, untuk dibandingkan dengan nilai yang dilihat penyimpannya (P1-C)."""
    return {**dok, "description": pisahkan(dok)["description"]}


def susun_simpanan(dok: Dict[str, Any], upd: Dict[str, Any]) -> Dict[str, Any]:
    """Tambahan yang ditulis bersama `upd`: catatan lama yang masih di `description` dipindahkan sebelum tertimpa keterangan baru."""
    if "description" not in upd or not PEMBUKA.match(str(dok.get("description") or "")):
        return {}
    ukur = UKURAN.search(str(dok["description"]))
    return {"catatan_kerja": str(dok["description"]).strip(),
            **({"perkiraan": {"lebar": _angka(ukur.group(1)), "gramasi": _angka(ukur.group(2))}} if ukur and not dok.get("perkiraan") else {})}
