"""G5-A T1 (keputusan pemilik M1, 29 Nov 2026) — BUKU TITIPAN PELANGGAN PER PT.

Pemilik: "Titipan dibatasi ke PT yang menerimanya." Dulu titipan pelanggan (uang pelanggan yang disimpan untuk pesanan
berikutnya; Cr 2-1400 di PT kwitansi) hanya satu angka per pelanggan (`customers.deposit_balance`) dan bisa dipakai di
kwitansi PT MANA PUN: titipan Rp 5 jt diterima PT A lalu dipakai membayar pesanan PT B → buku PT B minus Rp 5 jt, buku
PT A lebih Rp 5 jt (audit 10-DP-01). Modul ini satu-satunya pemegang aturan titipan per PT.

DATA (di dokumen pelanggan, tanpa koleksi baru — `02` D1):
* `customers.titipan_per_pt.{PT}` — titipan per PT yang lahir sesudah buku ini ada (atau dipetakan skrip).
* `customers.deposit_balance` — tetap JUMLAH semua PT (cermin, diubah di tulisan yang sama), dipakai pembaca lama yang
  membaca jumlah (latihan, keterangan).
* `customers.titipan_rev` — nomor versi untuk tulisan bersyarat (CAS optimis).

TITIPAN LAMA (keputusan M1: "titipan lama dipetakan ke PT pemilik data"): bagian `deposit_balance` yang belum ada di
buku PT (`sisa_lama` = `deposit_balance − Σ titipan_per_pt`) DIBACA sebagai milik PT pemilik data pelanggan
(`customers.entity_id`) — aturan baca, tanpa tulisan data apa pun saat pembaruan (H3). Pemakaian titipan di PT pemilik
menghabiskan titipan lama lebih dulu. Skrip `backend/scripts/titipan_per_pt.py` (mode lapor bawaan; `--apply` hanya atas
izin pemilik) memindahkan titipan lama ke buku PT pemilik secara eksplisit tanpa mengubah saldo PT mana pun.

TULISAN — satu pintu `ubah(pelanggan, PT, delta)`. PENGURANGAN: baca dokumen → periksa titipan PT itu cukup → tulis
bersyarat `titipan_rev` (sama dengan versi yang dibaca) dengan `$inc` pada `deposit_balance` dan buku PT sekaligus →
kalah balapan = baca ulang (≤ `PERCOBAAN`) → habis = 409. PENAMBAHAN (G5-A R1, T1 M-1): `$inc` tanpa syarat versi (tetap
menaikkan `titipan_rev`) — kelebihan kwitansi dan kompensasi (rollback, batal, gagal kas) tidak pernah gagal karena
persaingan. Titipan tidak menjurnal di sini: jurnal milik dokumen
pemicunya (kwitansi, pindah uang muka, kasus, keputusan selisih) di PT dokumen itu.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import now_iso, rupiah
from db import db

logger = logging.getLogger(__name__)

FIELD_PT = "titipan_per_pt"
FIELD_REV = "titipan_rev"
EPS = 0.01
PERCOBAAN = 8
PESAN_KURANG = "Titipan pelanggan di PT ini tidak cukup (tersedia {tersedia})."
PESAN_BERSAING = "Titipan pelanggan baru saja dipakai proses lain. Muat ulang lalu coba lagi."
PROYEKSI = {"_id": 0, "id": 1, "name": 1, "entity_id": 1, "deposit_balance": 1, FIELD_PT: 1, FIELD_REV: 1}


def _f(x: Any) -> float:
    try:
        return round(float(x or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def buku_pt(customer: Optional[Dict[str, Any]]) -> Dict[str, float]:
    """Isi `titipan_per_pt` apa adanya (tanpa titipan lama)."""
    return {str(k): _f(v) for k, v in ((customer or {}).get(FIELD_PT) or {}).items() if k}


def sisa_lama(customer: Optional[Dict[str, Any]]) -> float:
    """Titipan lama yang belum masuk buku PT: `deposit_balance − Σ titipan_per_pt` (milik PT pemilik data)."""
    c = customer or {}
    return round(_f(c.get("deposit_balance")) - sum(buku_pt(c).values()), 2)


def saldo_dari(customer: Optional[Dict[str, Any]], entity_id: str) -> float:
    """Titipan pelanggan di PT `entity_id` = buku PT itu + titipan lama bila PT itu = PT pemilik data. G5-A R1 (T1 M-2) —
    PT kosong = PT pemilik data (tafsir yang sama dengan penulis `ubah`)."""
    c = customer or {}
    eid = str(entity_id or "") or (c.get("entity_id") or "")
    out = buku_pt(c).get(eid, 0.0)
    if eid and eid == (c.get("entity_id") or ""):
        out += sisa_lama(c)
    return round(out, 2)


def per_pt_dari(customer: Optional[Dict[str, Any]]) -> Dict[str, float]:
    """{PT: titipan} — semua PT yang bertitipan ≠ 0 (titipan lama di PT pemilik data)."""
    c = customer or {}
    ents = set(buku_pt(c))
    if c.get("entity_id"):
        ents.add(c["entity_id"])
    out = {e: saldo_dari(c, e) for e in ents}
    return {e: v for e, v in out.items() if abs(v) > EPS}


def saldo_cakupan(customer: Optional[Dict[str, Any]], scope: Any) -> float:
    """Jumlah titipan di PT cakupan: `scope` = id PT (str) · `{"$in": [...]}` · daftar · `None`/"all" (semua PT)."""
    per = per_pt_dari(customer)
    if scope is None or scope == "all" or scope == "":
        return round(sum(per.values()), 2)
    if isinstance(scope, dict):
        ids = set(scope.get("$in") or [])
    elif isinstance(scope, (list, tuple, set)):
        ids = set(scope)
    else:
        ids = {str(scope)}
    return round(sum(v for e, v in per.items() if e in ids), 2)


async def baca(customer_id: str) -> Optional[Dict[str, Any]]:
    return await db.customers.find_one({"id": customer_id or "__none__"}, PROYEKSI)


async def saldo(customer_id: str, entity_id: str) -> float:
    return saldo_dari(await baca(customer_id), entity_id)


async def saldo_per_pt(customer_id: str, scope_ids: Optional[Iterable[str]] = None) -> Dict[str, float]:
    per = per_pt_dari(await baca(customer_id))
    if scope_ids is None:
        return per
    ids = set(scope_ids)
    return {e: v for e, v in per.items() if e in ids}


def saringan_bertitipan(entity_id: Optional[str] = None) -> Dict[str, Any]:
    """Saringan `customers` yang MUNGKIN bertitipan di PT itu (sisa dihitung `saldo_dari`; bukan angka)."""
    if not entity_id or entity_id == "all":
        return {"$or": [{"deposit_balance": {"$gt": EPS}}, {FIELD_PT: {"$exists": True}}]}
    return {"$or": [{f"{FIELD_PT}.{entity_id}": {"$exists": True}},
                    {"entity_id": entity_id, "deposit_balance": {"$gt": EPS}}]}


async def ubah(customer_id: str, entity_id: str, delta: float) -> None:
    """Tambah (+) / kurangi (−) titipan pelanggan di PT `entity_id`. Pengurangan melebihi titipan PT itu → 409
    `PESAN_KURANG` tanpa tulisan. PT kosong → PT pemilik data pelanggan (data lama tanpa PT)."""
    d = round(float(delta or 0), 2)
    if abs(d) < EPS:
        return
    if d > 0:   # G5-A R1 (T1 M-1) — penambahan tanpa syarat versi
        c = await baca(customer_id)
        if not c:
            return
        eid = str(entity_id or "") or (c.get("entity_id") or "")
        inc: Dict[str, float] = {"deposit_balance": d, FIELD_REV: 1}
        if eid:
            inc[f"{FIELD_PT}.{eid}"] = d
        await db.customers.update_one({"id": customer_id}, {"$inc": inc, "$set": {"updated_at": now_iso()}})
        from services import customer_balance_service as _cbs
        await _cbs.refresh_safe(customer_id, eid or None)
        return
    for _ in range(PERCOBAAN):
        c = await baca(customer_id)
        if not c:
            raise HTTPException(status_code=409, detail=PESAN_KURANG.format(tersedia=rupiah(0)))
        pemilik = c.get("entity_id") or ""
        eid = str(entity_id or "") or pemilik
        inc: Dict[str, float] = {"deposit_balance": d, FIELD_REV: 1}
        tersedia = saldo_dari(c, eid)
        if tersedia < -d - EPS:
            raise HTTPException(status_code=409, detail=PESAN_KURANG.format(tersedia=rupiah(max(tersedia, 0))))
        lama = max(sisa_lama(c), 0.0) if eid and eid == pemilik else 0.0
        dari_buku = round(-d - min(lama, -d), 2)   # titipan lama di PT pemilik dipakai lebih dulu
        if dari_buku > EPS and eid:
            inc[f"{FIELD_PT}.{eid}"] = -dari_buku
        res = await db.customers.update_one({"id": customer_id, FIELD_REV: c.get(FIELD_REV)},
                                            {"$inc": inc, "$set": {"updated_at": now_iso()}})
        if res.modified_count:
            from services import customer_balance_service as _cbs   # CR-T2 — titipan di saldo tersimpan (turunan)
            await _cbs.refresh_safe(customer_id, eid or None)
            return
    raise HTTPException(status_code=409, detail=PESAN_BERSAING)


SEBAB_GANTI_PEMILIK = "ganti PT pemilik"
PESAN_GANTI_BERSAING = "Titipan pelanggan ini sedang berubah. Muat ulang lalu simpan lagi."


def ganti_pemilik(existing: Dict[str, Any], entity_baru: str, oleh: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """G5-A R1 (tinjauan T1 I-1) — PT pemilik data pelanggan berganti: titipan lama (dibaca milik PT pemilik) DIPINDAH ke
    buku PT pemilik LAMA dalam tulisan yang sama dengan pergantiannya, supaya tidak ikut pindah PT tanpa jurnal.

    → (saringan tambahan, operasi tambahan) untuk `find_one_and_update` pemanggil: bersyarat PT pemilik lama + `titipan_rev`
    yang dibaca (kalah balapan = tidak ada dokumen → pemanggil menjawab 409 `PESAN_GANTI_BERSAING`). Tanpa titipan lama
    atau PT tidak berubah → ({}, {})."""
    lama_pt = existing.get("entity_id") or ""
    lama = sisa_lama(existing)
    if not lama_pt or lama_pt == (entity_baru or "") or abs(lama) <= EPS:
        return {}, {}
    catat = {"at": now_iso(), "oleh": oleh, "pt": lama_pt, "amount": lama, "sebab": SEBAB_GANTI_PEMILIK,
             "pt_baru": entity_baru}
    return ({"entity_id": lama_pt, FIELD_REV: existing.get(FIELD_REV)},
            {"$inc": {f"{FIELD_PT}.{lama_pt}": lama, FIELD_REV: 1}, "$push": {"titipan_pemetaan": catat}})


async def periksa_cukup(customer_id: str, entity_id: str, amount: float) -> float:
    """Tanpa tulisan: titipan PT itu (→ angka) atau 400 `PESAN_KURANG` bila `amount` melebihinya."""
    tersedia = await saldo(customer_id, entity_id)
    if _f(amount) > tersedia + EPS:
        raise HTTPException(status_code=400, detail=PESAN_KURANG.format(tersedia=rupiah(max(tersedia, 0))))
    return tersedia


async def baris_per_pt(customer_id: str, scope_ids: List[str]) -> List[Dict[str, Any]]:
    """`[{entity_id, label, deposit_balance}]` untuk PT cakupan (urut cakupan; PT tanpa titipan ikut bernilai 0)."""
    from services.party_card import _nama_pt
    per = await saldo_per_pt(customer_id)
    ids = list(dict.fromkeys(list(scope_ids) + [e for e in per if e in set(scope_ids)]))
    names = await _nama_pt(ids)
    return [{"entity_id": e, "label": names.get(e, e), "deposit_balance": round(per.get(e, 0.0), 2)} for e in ids]
