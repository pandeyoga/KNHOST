"""Nama pemasok bagi pembaca tanpa `field_visibility.supplier` (bawaan: sales).

Isian berkunci pemasok di data barang sudah dibuang `field_visibility.redact`. Yang tersisa adalah nama pemasok sebagai pihak
dokumen (judul simpul Jejak Dokumen, "Kepada" di surat cetak) dan nama yang ikut di dalam kalimat (catatan tautan, langkah
rute). Keduanya diganti sebutan umum di sini; dokumen tersimpan tidak berubah.

Mitra makloon tidak ikut: sales memang membuka order makloon untuk tahu jalannya barang. Pemasok yang juga PT grup atau
pelanggan tidak dicari di dalam kalimat, karena nama yang sama dipakai untuk hal lain di layar sales."""
from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional, Tuple

SEBUTAN = "pemasok"
JUDUL = "Pemasok"
#: Jalur yang kalimatnya bisa menyebut pemasok (dipasang di `redaksi_respons`).
JALUR = ("/api/documents/", "/api/products/", "/api/product-templates/", "/api/product-routes/", "/api/kerja/", "/api/rnd/",
         "/api/purchase-returns")   # G4-B — posisi dan linimasa retur beli menyebut pemasoknya di dalam kalimat
_TTL = 60.0
_simpan: Tuple[float, Any] = (0.0, None)


def tersembunyi(izin: Optional[Dict[str, Any]]) -> bool:
    """Pembaca berizin `izin` tidak melihat pemasok? `None` = sistem (melihat semua)."""
    from services.field_visibility import hidden_for
    return izin is not None and "supplier" in hidden_for(izin)


async def pola() -> Any:
    """Pola nama semua pemasok luar; `None` bila tidak ada."""
    global _simpan
    if time.time() - _simpan[0] > _TTL:
        from db import db
        nama = {str(n).strip() for n in await db.suppliers.distinct("name", {"group_entity_id": {"$in": [None, ""]}}) if n}
        nama = {n for n in nama if len(n) >= 6}
        for koleksi in (db.customers, db.business_entities, db.makloons):
            if nama:
                nama -= set(await koleksi.distinct("name", {"name": {"$in": sorted(nama)}}))
        _simpan = (time.time(), re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(nama, key=len, reverse=True))) + r")(?!\w)",
                                           re.IGNORECASE) if nama else None)
    return _simpan[1]


def lupakan() -> None:
    global _simpan
    _simpan = (0.0, None)


def samarkan(o: Any, rx: Any) -> Any:
    """Nama pemasok di semua teks → "Pemasok" (seluruh isian) atau "pemasok" (di dalam kalimat)."""
    if rx is None:
        return o
    if isinstance(o, dict):
        return {k: samarkan(v, rx) for k, v in o.items()}
    if isinstance(o, list):
        return [samarkan(v, rx) for v in o]
    if not isinstance(o, str):
        return o
    return JUDUL if rx.fullmatch(o.strip()) else rx.sub(SEBUTAN, o)


def samarkan_surat(doc: Dict[str, Any], rx: Any) -> Dict[str, Any]:
    """Isi surat cetak: seperti `samarkan`, dan pihak surat (`party_*`) yang ternyata pemasok tinggal sebutannya — alamat,
    telepon, dan kontaknya ikut tidak dicetak."""
    out = samarkan(doc, rx)
    for k, v in list(out.items()):
        if str(k).startswith("party_") and isinstance(v, dict) and v.get("name") == JUDUL and doc[k].get("name") != JUDUL:
            out[k] = {"title": v.get("title"), "name": JUDUL}
    return out


def sebut_mitra(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Daftar pilihan mitra: pemasok jadi "Pemasok 1/2/…" tanpa kode, supaya tetap bisa dibedakan lewat kontrak atau PO-nya.
    Mitra makloon tetap bernama."""
    out, n = [], 0
    for r in rows:
        if r.get("partner_kind") != "makloon":
            n += 1
            r = {**r, "name": f"{JUDUL} {n}", "code": ""}
        out.append(r)
    return out
