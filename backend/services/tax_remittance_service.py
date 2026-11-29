"""G1-B (TAX-S, 14-RB-04) — dokumen Setor pajak: PPN, PPh 23, PPh 4(2), dan jenis tambahan per PT.

Keputusan pemilik O5-3 (29 Nov 2026): dibuat sekarang, tidak menunggu paket pajak TX-T3. Sebelum ini setor pajak lewat
kas manual jatuh ke beban 6-4000 (hutang pajak tidak pernah turun, beban terlalu besar).

Jenis setoran = pengaturan `tax.setor_pajak_jenis` (bisa ditambah baris); tiap jenis menunjuk satu kunci Pemetaan Akun
`pajak.*` yang berbawaan KOSONG (titik henti H4: akun tidak ditebak). Kunci kosong untuk PT itu → posting ditolak.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

KUNCI_JENIS = "tax.setor_pajak_jenis"


class SetorPajakError(ValueError):
    """Ditolak di langkah PERIKSA (router → 400). Pesan siap tampil."""


class SetorPajakConflict(ValueError):
    """Keadaan dokumen/pengaturan menahan aksi (router → 409). Pesan siap tampil."""


def _label_akun(akun_key: str) -> str:
    from services import gl_mapping_registry as reg
    try:
        return reg.require(akun_key)["label"]
    except KeyError:
        return akun_key


async def daftar_jenis(entity_id: Optional[str], *, semua: bool = False) -> List[Dict[str, Any]]:
    """Jenis setoran yang berlaku untuk PT `entity_id` (lapisan PT → grup → bawaan registry). `semua=False` = aktif
    saja. → `[{kode, nama, akun_key, akun_label, aktif}]` (urutan = urutan baris pengaturan)."""
    from services.config_resolver import value_of
    ctx = {"entity_id": entity_id} if entity_id and entity_id != "all" else {}
    baris = await value_of(KUNCI_JENIS, ctx)
    if not isinstance(baris, list):   # nilai lama rusak: bawaan registry (KF-06), bukan cadangan lain
        import config_registry as registry
        baris = registry.default_of(KUNCI_JENIS)
    out: List[Dict[str, Any]] = []
    for r in baris:
        if not isinstance(r, dict) or not r.get("kode"):
            continue
        aktif = r.get("aktif", True) is not False
        if not aktif and not semua:
            continue
        akun_key = str(r.get("akun") or "")
        out.append({"kode": str(r["kode"]), "nama": str(r.get("nama") or r["kode"]), "akun_key": akun_key,
                    "akun_label": _label_akun(akun_key), "aktif": aktif})
    return out


async def jenis_dari_kode(entity_id: str, kode: str) -> Dict[str, Any]:
    """Jenis AKTIF ber-`kode` untuk PT itu; tidak ada → `SetorPajakError` berpesan pilihan yang tersedia."""
    kode = (kode or "").strip().lower()
    jenis = await daftar_jenis(entity_id)
    for j in jenis:
        if j["kode"] == kode:
            return j
    pilihan = ", ".join(j["nama"] for j in jenis) or "—"
    raise SetorPajakError(f"Jenis setor pajak tidak dikenal atau tidak aktif. Pilihan: {pilihan}.")
