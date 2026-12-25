"""Foto di baris SPK inspeksi (G3-C): foto cacat dari QC dan foto kain dari MD Quality.

Berkasnya lewat `storage_service` (awalan `inspections`); catatannya di baris SPK: `lines[].qc_photos` atau
`lines[].md_photos` (terpisah per bagian supaya QC dan MD Quality yang bekerja bersamaan tidak saling menimpa).
`ref` = tanda foto dari HP. HP mengirim SEMUA foto roll itu setiap menyimpan; foto yang sudah pernah diterima cukup
disebut tandanya, jadi kirim ulang tidak menggandakan foto. Tidak ada kolom foto = hasil ini tanpa foto (`hasil_baris`).
"""
from __future__ import annotations

import base64
import binascii
from typing import Any, Dict, List, Optional, Tuple

from core_utils import new_id, now_iso
from services import storage_service as storage

MAKS = 6
_KOLOM = {"qc": "qc_photos", "md_quality": "md_photos"}
KOLOM = tuple(_KOLOM.values())


class FotoTidakSah(ValueError):
    pass


def _isi(p: Dict[str, Any], ke: int) -> Tuple[str, bytes]:
    try:
        data = base64.b64decode(str(p.get("data") or "").rsplit(",", 1)[-1], validate=True)
        return storage.validate_upload(p.get("name") or "foto.jpg", p.get("type") or "", len(data), data[:16]), data
    except (binascii.Error, ValueError) as exc:
        raise FotoTidakSah(f"Foto {ke} tidak terbaca. Ambil ulang fotonya, lalu simpan lagi.") from exc


async def simpan(line: Dict[str, Any], bagian: str, photos: Optional[List[Dict[str, Any]]], nama: str) -> Tuple[Dict[str, Any], List[str]]:
    """→ (`{kolom: daftar foto baris}` tiap bagian yang disimpan, untuk ditulis bersama hasilnya, berkas baru yang dibuang bila tulisannya gagal).
    Semua foto diperiksa dulu sebelum satu pun disimpan."""
    if photos is None:
        return {}, []
    dari = {bagian: _KOLOM[bagian]} if bagian in _KOLOM else _KOLOM   # isian gabungan memuat foto kedua bagian
    lama = [(f, dari[h["part"]]) for h in line.get("hasil_lama") or [] if h.get("part") in dari for f in h.get("photos") or []]
    ada = {f.get("ref"): (f, k) for f, k in [*lama, *((f, k) for k in dari.values() for f in line.get(k) or [])]}   # foto dari hasil sendiri yang sempat digantikan orang lain tetap ada
    if len(photos) > MAKS:
        raise FotoTidakSah(f"Foto paling banyak {MAKS} untuk satu roll.")
    urut: List[Tuple[Dict[str, Any], str]] = []      # (foto, kolomnya); foto baru di isian gabungan masuk bagian cacat
    for i, p in enumerate(photos, 1):
        ref = str(p.get("id") or "") or new_id("foto")
        if ref in ada:
            urut.append(ada[ref])
        elif not p.get("data"):
            raise FotoTidakSah(f"Foto {i} belum sampai. Ambil ulang fotonya, lalu simpan lagi.")
        else:
            tipe, data = _isi(p, i)
            urut.append(({"id": new_id("att"), "ref": ref, "filename": str(p.get("name") or f"foto-{i}.jpg")[-80:], "content_type": tipe,
                         "size": len(data), "uploaded_by": nama, "uploaded_at": now_iso(), "_data": data},
                         next(iter(dari.values()))))
    baru: List[str] = []
    try:
        for f, _k in urut:
            if "_data" in f:
                f["path"] = storage.build_path("inspections", storage.ext_of(f["filename"]))
                await storage.put_object(f["path"], f.pop("_data"), f["content_type"])
                baru.append(f["path"])
    except OSError as exc:
        await buang(baru)
        raise FotoTidakSah("Foto belum tersimpan. Coba simpan lagi.") from exc
    return {k: [f for f, x in urut if x == k] for k in dari.values()}, baru


async def buang(paths: List[str]) -> None:
    """Berkas yang sudah tersimpan padahal hasilnya gagal ditulis."""
    for p in paths:
        await storage.delete_object(p)


async def buka(line: Dict[str, Any], foto_id: str) -> Tuple[bytes, str]:
    semua = [x for k in KOLOM for x in line.get(k) or []] + [x for h in line.get("hasil_lama") or [] for x in h.get("photos") or []]
    f = next((x for x in semua if x.get("id") == foto_id), None)
    if not f:
        raise FileNotFoundError("Foto tidak ditemukan.")
    data, tipe = await storage.get_object(f["path"])
    return data, f.get("content_type") or tipe
