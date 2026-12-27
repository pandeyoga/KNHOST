"""Isi pembelian di dokumen yang bukan PO: hanya untuk yang boleh melihat PO.

Order makloon "Beli + Proses" menyimpan isian PO bahannya (pemasok, harga, tanggal) supaya bisa dibuat lagi. Pembaca order yang tidak
memegang `purchase_order.view`, atau yang nama pemasoknya disembunyikan (`field_visibility.supplier`), menerima order itu tanpa isinya.
SATU tempat: `redaksi_respons` melewatkan semua jawaban JSON ke `saring` (daftar, rincian, meja, dan jawaban rute tulis, di jalur mana pun);
unduhan dari layar memakai jawaban yang sama. Cetakan, ekspor server, Tanya KN, dan pemberitahuan tidak pernah membaca isian ini
(`tests_mem/test_T26_po_bahan_lanjut.py` menjaga daftar pembacanya)."""
from __future__ import annotations

import time
from typing import Any, Dict, Optional, Tuple

from nominal_registry import MASK
from services import field_visibility as fv

#: Potongan yang ada di setiap jawaban yang perlu disaring; tanpa satu pun, badannya tidak diurai untuk ini.
PENANDA = (b'"po_bahan', b'"material_po"', b'"mko_po_bahan"', b'"buy_process"')
SEBAB_UMUM = "Sebabnya terlihat oleh yang mengurus pembelian."
#: Nilai order yang memuat harga beli bahannya.
_NILAI = ("material_est_price", "approval_amount")
_NILAI_PENGAJUAN = ("amount", "from_amount")
_BERKALIMAT = ("timeline", "warnings", "approval", "approval_request")


async def boleh_lihat(aktor: Optional[Dict[str, Any]]) -> bool:
    from dependencies import has_permission
    return bool(aktor) and await has_permission(aktor, "purchase_order", "view") and "supplier" not in await fv.hidden_for_user(aktor)


_hak: Dict[str, Tuple[float, int, bool]] = {}


async def boleh_token(token: str) -> bool:
    """`boleh_lihat` untuk pemilik sesi, disimpan sebentar seperti `field_visibility.hidden_for_token`. Tanpa sesi = tidak."""
    from db import db
    if not token:
        return False
    kini, versi, simpan = time.time(), fv.versi(), _hak.get(token)
    if simpan and simpan[0] > kini and simpan[1] == versi:
        return simpan[2]
    sesi = await db.sessions.find_one({"token": token}, {"_id": 0, "user_id": 1})
    aktor = await db.users.find_one({"id": (sesi or {}).get("user_id")}, {"_id": 0, "password_hash": 0}) if sesi else None
    boleh = await boleh_lihat(aktor)
    if len(_hak) > 5000:
        _hak.clear()
    _hak[token] = (kini + fv.TTL, versi, boleh)
    return boleh


def mungkin_ada(badan: bytes) -> bool:
    return any(p in badan for p in PENANDA)


def _tutup_angka(o: Dict[str, Any], kunci: Tuple[str, ...]) -> Dict[str, Any]:
    return {k: MASK if k in kunci and isinstance(v, (int, float)) and v else v for k, v in o.items()}


def _kalimat(o: Any) -> Any:
    from services.nominal import samarkan_teks
    if isinstance(o, dict):
        return {k: _kalimat(v) for k, v in o.items()}
    return [_kalimat(x) for x in o] if isinstance(o, list) else samarkan_teks(o)


def saring(o: Any) -> Any:
    """Isi jawaban tanpa isian pembelian, di kedalaman mana pun."""
    if isinstance(o, list):
        return [saring(x) for x in o]
    if not isinstance(o, dict):
        return o
    out = {k: saring(v) for k, v in o.items()}
    if isinstance(out.get("po_bahan"), dict):
        out["po_bahan"] = {"isian": {}}
    if "material_po" in out:
        out["material_po"] = {}
    if isinstance(out.get("niat"), dict) and "isian" in out["niat"]:
        out["niat"] = {}
    if isinstance(out.get("po_bahan_belum"), dict):
        p = out["po_bahan_belum"]
        out["po_bahan_belum"] = {**p, "sebab": p.get("umum") or SEBAB_UMUM, "isian": None}
    if out.get("mode") == "buy_process":
        out = _tutup_angka(out, _NILAI)
        for k in ("approval", "approval_request"):
            if isinstance(out.get(k), dict) and not (out[k].get("can_approve") or out[k].get("can_reject")):   # pemutusnya tetap melihat nilainya
                out[k] = _tutup_angka(out[k], _NILAI_PENGAJUAN)
        pemutus = (out.get("approval") or {}).get("can_approve")
        out.update({k: _kalimat(out[k]) for k in _BERKALIMAT if k in out and not pemutus})
    return out
