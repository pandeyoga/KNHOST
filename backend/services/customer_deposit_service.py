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

SIAP PAKAI vs MENUNGGU KEPASTIAN (G5-A R1, tinjauan T2 I-1 — keputusan lead, sejalan M3 "Kamis" / 10-CC-01): titipan dari
uang yang BELUM PASTI boleh dicatat tetapi belum bisa dipakai. Belum pasti = sisa titipan kwitansi asalnya
(`amount − applied_total`, uang baru dialokasikan lebih dulu) bila kwitansi itu:
* tunai yang uangnya titipan di tangan pencatat (`cash_holdings` belum `disetor`; bagian = min(sisa titipan kwitansi,
  sisa belum disetor)) — kecuali PT berdasar `tercatat` memilih `finance.tunai_belum_disetor_dihitung`;
* giro/cek yang belum terverifikasi bank (giro belum cair) — semua dasar;
* non-tunai yang belum terverifikasi bank di PT berdasar `terverifikasi` (`finance.tahan_kirim_dasar_bayar`).
Aturan dasar & tunai = aturan gerbang bayar (`dispatch_payment_gate._basis`, `_tunai_dihitung`), jadi titipan dan
pembayaran langsung ke pesanan menilai "pasti" dengan cara yang sama. `menunggu = min(titipan PT, Σ bagian belum pasti)`,
`siap = titipan PT − menunggu` (status kwitansi hanya bergerak dari belum pasti ke pasti; pemakaian hanya mengambil
titipan siap, jadi titipan menunggu tidak pernah termakan). Pemakaian (kwitansi pakai titipan, keputusan selisih
alokasi/kembalikan, kasus) memeriksa `siap`; eksposur kredit hanya dikurangi titipan siap (`menunggu_eksposur`).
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


# ─── G5-A R1 (T2 I-1) — titipan siap pakai vs menunggu kepastian (lihat kepala modul) ─────────────────────────────────
SEBAB_TUNAI = "tunai belum disetor"
SEBAB_GIRO = "giro belum cair"
SEBAB_TRANSFER = "transfer belum cocok mutasi bank"
LANGKAH = {SEBAB_TUNAI: "setorannya diterima kasir/Finance", SEBAB_GIRO: "giro cair dan cocok dengan mutasi bank",
           SEBAB_TRANSFER: "dicocokkan dengan mutasi bank di Rekonsiliasi Bank"}
PESAN_MENUNGGU = ("Titipan pelanggan di PT ini yang siap dipakai {siap}; {menunggu} lagi menunggu kepastian ({sebab}) "
                  "dan baru bisa dipakai sesudah {langkah}.")


async def baris_menunggu(customer_id: str, entity_id: str) -> List[Dict[str, Any]]:
    """Kwitansi pelanggan di PT itu yang sisa titipannya belum pasti → `[{receipt_id, number, receipt_date, method,
    sebab, amount}]` (aturan di kepala modul). Satu kueri kwitansi bersisa + satu kueri titipan tunai."""
    from services import dispatch_payment_gate as dpg
    from services.cash_holding_service import TERBUKA, _sisa
    from services.customer_balance_service import GIRO
    from services.payment_method_service import is_cash
    cache: Dict = {}
    basis = await dpg._basis(entity_id, cache)                                       # noqa: SLF001
    tunai_dihitung = basis != "terverifikasi" and await dpg._tunai_dihitung(entity_id, cache)   # noqa: SLF001
    rcs = [rc async for rc in db.ar_receipts.find(
        {"customer_id": customer_id or "__none__", "entity_id": entity_id, "status": {"$ne": "void"},
         "unapplied_amount": {"$gt": EPS}},
        {"_id": 0, "id": 1, "number": 1, "amount": 1, "applied_total": 1, "method": 1, "payment_method_code": 1,
         "bank_verified": 1, "cash_holding_id": 1, "receipt_date": 1})]
    hids = sorted({rc["cash_holding_id"] for rc in rcs if rc.get("cash_holding_id")})
    titipan: Dict[str, Dict[str, Any]] = {}
    if hids:
        async for h in db.cash_holdings.find({"id": {"$in": hids}},
                                             {"_id": 0, "id": 1, "status": 1, "amount": 1, "deposited_amount": 1}):
            titipan[h["id"]] = h
    tunai: Dict[str, bool] = {}
    out: List[Dict[str, Any]] = []
    for rc in rcs:
        dari = round(_f(rc.get("amount")) - _f(rc.get("applied_total")), 2)
        if dari <= EPS:
            continue
        cara = str(rc.get("payment_method_code") or rc.get("method") or "").lower()
        hid = rc.get("cash_holding_id") or ""
        if hid:
            if tunai_dihitung:
                continue
            h = titipan.get(hid)
            if h is None:
                belum = _f(rc.get("amount"))   # gagal-tertutup: dokumen titipan hilang = belum disetor
            elif h.get("status") in TERBUKA:
                belum = _sisa(h)
            else:
                continue                        # disetor (pasti) / batal (kwitansinya ikut batal)
            amt, sebab = round(min(dari, belum), 2), SEBAB_TUNAI
        elif rc.get("bank_verified"):
            continue
        elif cara in GIRO:
            amt, sebab = dari, SEBAB_GIRO
        elif basis == "terverifikasi":
            if cara not in tunai:
                tunai[cara] = bool(await is_cash(entity_id, cara))
            if tunai[cara]:
                continue
            amt, sebab = dari, SEBAB_TRANSFER
        else:
            continue
        if amt > EPS:
            out.append({"receipt_id": rc.get("id"), "number": rc.get("number") or "",
                        "receipt_date": rc.get("receipt_date") or "", "method": cara, "sebab": sebab, "amount": amt})
    return out


async def rincian(customer_id: str, entity_id: str) -> Dict[str, Any]:
    """Titipan pelanggan di PT itu dipecah: `{entity_id, saldo, siap, menunggu, pending: baris_menunggu, per_sebab}`.
    PT kosong = PT pemilik data (tafsir `saldo_dari`)."""
    c = await baca(customer_id)
    eid = str(entity_id or "") or ((c or {}).get("entity_id") or "")
    total = saldo_dari(c, eid)
    rows = await baris_menunggu(customer_id, eid) if (c and eid and total > EPS) else []
    tunggu = round(min(max(total, 0.0), sum(r["amount"] for r in rows)), 2)
    per: Dict[str, float] = {}
    for r in rows:
        per[r["sebab"]] = round(per.get(r["sebab"], 0.0) + r["amount"], 2)
    return {"entity_id": eid, "saldo": total, "siap": round(max(total - tunggu, 0.0), 2) if total > 0 else total,
            "menunggu": tunggu, "pending": rows, "per_sebab": per}


async def siap(customer_id: str, entity_id: str) -> float:
    return (await rincian(customer_id, entity_id))["siap"]


def kalimat_menunggu(r: Dict[str, Any]) -> str:
    """Kalimat tambahan pesan pemakaian: ' Rp X lagi menunggu kepastian (sebab) dan baru bisa dipakai sesudah …' atau
    kosong bila tidak ada yang menunggu."""
    if _f(r.get("menunggu")) <= EPS:
        return ""
    sebab = list(r.get("per_sebab") or {})
    return (f" {rupiah(r['menunggu'])} lagi menunggu kepastian ({', '.join(sebab)}) dan baru bisa dipakai sesudah "
            f"{'; '.join(LANGKAH[s] for s in sebab if s in LANGKAH)}.")


def pesan_kurang(r: Dict[str, Any], amount: float) -> str:
    """Pesan bila `amount` melebihi titipan siap pakai: `PESAN_MENUNGGU` bila ada yang menunggu, selain itu
    `PESAN_KURANG`; "" bila cukup."""
    if _f(amount) <= _f(r.get("siap")) + EPS:
        return ""
    if _f(r.get("menunggu")) > EPS:
        sebab = list(r.get("per_sebab") or {})
        return PESAN_MENUNGGU.format(siap=rupiah(max(_f(r["siap"]), 0)), menunggu=rupiah(r["menunggu"]),
                                     sebab=", ".join(sebab),
                                     langkah="; ".join(LANGKAH[s] for s in sebab if s in LANGKAH))
    return PESAN_KURANG.format(tersedia=rupiah(max(_f(r.get("siap")), 0)))


async def periksa_cukup(customer_id: str, entity_id: str, amount: float) -> float:
    """Tanpa tulisan: titipan SIAP PAKAI PT itu (→ angka) atau 400 bila `amount` melebihinya (`pesan_kurang`)."""
    r = await rincian(customer_id, entity_id)
    pesan = pesan_kurang(r, amount)
    if pesan:
        raise HTTPException(status_code=400, detail=pesan)
    return r["siap"]


async def menunggu_eksposur(customer_id: str, entity_id: str, *, giro_dihitung: bool) -> float:
    """Bagian titipan PT itu yang TIDAK mengurangi eksposur kredit: titipan menunggu kepastian — kecuali giro belum cair
    bila PT menghitung giro belum cair di eksposur (`ar.eksposur_giro_belum_cair`): giro itu sudah ditambahkan sebagai
    "giro belum cair", jadi titipannya dibiarkan mengurangi supaya tidak terhitung dua kali (bersihnya tetap 0)."""
    r = await rincian(customer_id, entity_id)
    jumlah = sum(x["amount"] for x in r["pending"] if not (giro_dihitung and x["sebab"] == SEBAB_GIRO))
    return round(min(max(r["saldo"], 0.0), jumlah), 2)


async def baris_per_pt(customer_id: str, scope_ids: List[str]) -> List[Dict[str, Any]]:
    """`[{entity_id, label, deposit_balance, deposit_ready, deposit_pending}]` untuk PT cakupan (urut cakupan; PT tanpa
    titipan ikut bernilai 0). G5-A R1 (T2 I-1) — siap pakai vs menunggu kepastian per PT."""
    from services.party_card import _nama_pt
    per = await saldo_per_pt(customer_id)
    ids = list(dict.fromkeys(list(scope_ids) + [e for e in per if e in set(scope_ids)]))
    names = await _nama_pt(ids)
    out = []
    for e in ids:
        r = await rincian(customer_id, e) if abs(per.get(e, 0.0)) > EPS else {"siap": 0.0, "menunggu": 0.0}
        out.append({"entity_id": e, "label": names.get(e, e), "deposit_balance": round(per.get(e, 0.0), 2),
                    "deposit_ready": r["siap"], "deposit_pending": r["menunggu"]})
    return out
