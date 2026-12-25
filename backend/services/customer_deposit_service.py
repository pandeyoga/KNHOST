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

SIAP PAKAI vs MENUNGGU KEPASTIAN — DUA EMBER TERLACAK (G5-A R2, keputusan lead; R1 menghitungnya ulang dari kwitansi
dengan aturan hari ini → "kunci hantu", probe Q1a/Q1b): titipan dari uang yang BELUM PASTI boleh dicatat tetapi belum bisa
dipakai sampai sumbernya pasti (sejalan M3 "Kamis" / 10-CC-01).
* Ember MENUNGGU = `titipan_menunggu.{PT}.{id kwitansi asal}` = `{nominal, sebab, sejak, nomor, sumber}`, ditulis
  `ubah(..., menunggu=[entri])` SAAT uangnya masuk: sisa uang baru kwitansi (`sebab_uang_baru`, dinilai saat itu — tunai
  titipan sales kecuali PT `tercatat` + `finance.tunai_belum_disetor_dihitung`; giro/cek belum cair; non-tunai belum
  terverifikasi di PT `terverifikasi`; kwitansi dari mutasi = pasti) dan uang muka pesanan yang dipindah ke titipan
  (`menunggu_dari_pesanan`, kepastian baris `kas` pesanan per kwitansi asal).
* Ember SIAP = jumlah PT (`saldo_dari`) − Σ menunggu EFEKTIF (`_efektif`: kwitansi batal → 0; titipan tunai disetor → 0,
  sebagian → min(nominal, sisa belum disetor); non-tunai `bank_verified` → 0). Data lama tanpa entri = seluruhnya siap.
* Pemakaian = `ubah(−)` bersyarat `titipan_rev` dengan batas SIAP di tulisan yang sama (dua pemakaian bersamaan tidak bisa
  memakan ember menunggu — Q3); pembatalan kwitansi asal mencabut entrinya di tulisan yang sama (`cabut=`).
* Peristiwa kepastian (`rapikan`: setoran diterima, cocok mutasi / giro cair) melepas entri yang bernilai efektif 0 dan
  mencatat `ar_receipts.titipan_dilepas`; kebalikannya (`kunci_ulang`: tautan mutasi dilepas) mengunci lagi sebesar
  min(yang dulu dilepas, siap sekarang) dan mencatat kekurangannya di kwitansi (`titipan_kunci_ulang`).
Eksposur kredit dan tampilan siap/menunggu membaca kedua ember (`rincian`, `menunggu_eksposur`).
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
FIELD_MENUNGGU = "titipan_menunggu"   # G5-A R2 — ember menunggu per PT per kwitansi asal
EPS = 0.01
PERCOBAAN = 8
PESAN_KURANG = "Titipan pelanggan di PT ini tidak cukup (tersedia {tersedia})."
PESAN_BERSAING = "Titipan pelanggan baru saja dipakai proses lain. Muat ulang lalu coba lagi."
PROYEKSI = {"_id": 0, "id": 1, "name": 1, "entity_id": 1, "deposit_balance": 1, FIELD_PT: 1, FIELD_REV: 1,
            FIELD_MENUNGGU: 1}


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


#: G7-T — tanda langkah yang sudah mengubah titipan pelanggan ini (200 terakhir).
FIELD_SEKALI = "titipan_langkah"


async def sudah_langkah(customer_id: str, tanda: str) -> bool:
    return bool(await db.customers.find_one({"id": customer_id, FIELD_SEKALI: tanda}, {"_id": 1}))


async def tanda_pakai(customer_id: str, dasar: str) -> str:
    """P1-F — tanda langkah pemakaian titipan `dasar` yang BERLAKU. Titipan dikurangi dulu, baru kas atau pelunasannya
    ditulis; bila yang kedua ditolak, titipannya kembali dengan tanda `<tanda>:kembali`. Pemakaian berikutnya atas dokumen
    yang sama memakai nomor baru, supaya tidak dianggap sudah dikurangi."""
    n, tanda = 1, dasar
    while await sudah_langkah(customer_id, f"{tanda}:kembali"):
        n += 1
        tanda = f"{dasar}:{n}"
    return tanda


async def ubah(customer_id: str, entity_id: str, delta: float, *,
               menunggu: Optional[List[Dict[str, Any]]] = None, cabut: str = "", sekali: str = "") -> None:
    """Tambah (+) / kurangi (−) titipan pelanggan di PT `entity_id`. PT kosong → PT pemilik data pelanggan.

    G5-A R2 — dua ember. Penambahan: `menunggu` = entri ember menunggu `{receipt_id, nominal, sebab, nomor, sumber}`
    (Σ nominal ≤ delta; sisanya siap), satu `$inc` tanpa syarat versi. Pengurangan: dibatasi titipan SIAP PT itu (+ nilai
    efektif entri `cabut` — kwitansi asal yang dibatalkan, entrinya dihapus di tulisan yang sama), bersyarat `titipan_rev`;
    kurang → 409 (`pesan_kurang`) tanpa tulisan; kalah balapan → baca ulang (≤ `PERCOBAAN`) → 409 `PESAN_BERSAING`.

    G7-T (UANG-07) — `sekali` = tanda langkah pemanggil, ditulis bersama saldonya: panggilan kedua dengan tanda yang sama
    (dilanjutkan sesudah server mati) tidak mengubah apa pun."""
    d = round(float(delta or 0), 2)
    if abs(d) < EPS and not cabut:
        return
    belum = {FIELD_SEKALI: {"$ne": sekali}} if sekali else {}
    tandai = {"$push": {FIELD_SEKALI: {"$each": [sekali], "$slice": -200}}} if sekali else {}
    if sekali and await sudah_langkah(customer_id, sekali):
        from services import customer_balance_service as _cbs   # dilanjutkan sesudah server mati: saldo tersimpannya mungkin belum disegarkan
        await _cbs.refresh_safe(customer_id, entity_id or None)
        return
    if d > 0 and not cabut:   # G5-A R1 (T1 M-1) — penambahan tanpa syarat versi
        c = await baca(customer_id)
        if not c:
            return
        eid = str(entity_id or "") or (c.get("entity_id") or "")
        inc: Dict[str, float] = {"deposit_balance": d, FIELD_REV: 1}
        setel: Dict[str, Any] = {"updated_at": now_iso()}
        if eid:
            inc[f"{FIELD_PT}.{eid}"] = d
            lama = entri_pt(c, eid)
            sisa = d
            for e in menunggu or []:
                rid, nom = str(e.get("receipt_id") or ""), round(min(_f(e.get("nominal")), sisa), 2)
                if not rid or nom <= EPS:
                    continue
                kunci = f"{FIELD_MENUNGGU}.{eid}.{rid}"
                inc[f"{kunci}.nominal"] = round(inc.get(f"{kunci}.nominal", 0.0) + nom, 2)
                if e.get("pesanan"):   # G5-A R3 (M3) — bagian uang muka per pesanan (bahan `alihkan_uang_muka`)
                    k_um = f"{kunci}.uang_muka.{e['pesanan']}"
                    inc[k_um] = round(inc.get(k_um, 0.0) + nom, 2)
                setel.update({f"{kunci}.sebab": e.get("sebab") or "", f"{kunci}.nomor": e.get("nomor") or "",
                              f"{kunci}.sumber": e.get("sumber") or "kwitansi",
                              f"{kunci}.sejak": (lama.get(rid) or {}).get("sejak") or now_iso()})
                sisa = round(sisa - nom, 2)
        await db.customers.update_one({"id": customer_id, **belum}, {"$inc": inc, "$set": setel, **tandai})
        from services import customer_balance_service as _cbs
        await _cbs.refresh_safe(customer_id, eid or None)
        return
    for _ in range(PERCOBAAN):
        c = await baca(customer_id)
        if not c:
            raise HTTPException(status_code=409, detail=PESAN_KURANG.format(tersedia=rupiah(0)))
        pemilik = c.get("entity_id") or ""
        eid = str(entity_id or "") or pemilik
        ent = entri_pt(c, eid)
        eff = await _efektif(ent)
        r = _ringkas(c, eid, ent, eff)
        lepas = eff.get(cabut, 0.0) if cabut else 0.0
        # G5-A R3 (I-1) — lantai: tarik tidak pernah melebihi titipan PT itu (Σ efektif bisa sementara > titipan bila
        # `bank_verified` berbalik sebelum ember dirapikan); diperiksa di tulisan bersyarat yang sama.
        boleh = round(min(max(r["saldo"], 0.0), r["siap"] + lepas), 2)
        if -d > boleh + EPS:
            raise HTTPException(status_code=409, detail=pesan_kurang({**r, "siap": boleh}, -d))
        inc: Dict[str, float] = {"deposit_balance": d, FIELD_REV: 1}
        if d < 0:
            lama = max(sisa_lama(c), 0.0) if eid and eid == pemilik else 0.0
            dari_buku = round(-d - min(lama, -d), 2)   # titipan lama di PT pemilik dipakai lebih dulu
            if dari_buku > EPS and eid:
                inc[f"{FIELD_PT}.{eid}"] = -dari_buku
        elif d > 0 and eid:
            inc[f"{FIELD_PT}.{eid}"] = d
        ops: Dict[str, Any] = {"$inc": inc, "$set": {"updated_at": now_iso()}, **tandai}
        if cabut and cabut in ent:
            ops["$unset"] = {f"{FIELD_MENUNGGU}.{eid}.{cabut}": ""}
        res = await db.customers.update_one({"id": customer_id, FIELD_REV: c.get(FIELD_REV), **belum}, ops)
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


# ─── PLG-T12 — gabung pelanggan: titipan sumber pindah ke target per PT ─────────────────────────────────────────────
#: Titipan sumber yang SUDAH dikurangi tetapi belum tercatat masuk di target: `{PT: {nominal, ke, kunci, sejak, oleh}}`.
FIELD_GABUNG = "titipan_gabung_keluar"
SEBAB_GABUNG = "gabung pelanggan"
PESAN_GABUNG_RAPIKAN = "Rapikan titipan sumber dulu (kwitansi menunggu / titipan lama)."


def _belum_rapi(c: Optional[Dict[str, Any]]) -> bool:
    """Titipan lama (belum per PT) atau buku PT negatif — tidak bisa dipindah apa adanya."""
    return abs(sisa_lama(c)) > EPS or any(v < -EPS for v in buku_pt(c).values())


async def hambatan_gabung(customer_id: str) -> str:
    """Baca-saja (pratinjau): `PESAN_GABUNG_RAPIKAN` bila titipan pelanggan sumber belum bisa dipindah — titipan lama,
    buku PT negatif, atau ember menunggu yang nilai efektifnya masih > 0 (kwitansi belum pasti); "" bila boleh."""
    c = await baca(customer_id) or {}
    if _belum_rapi(c):
        return PESAN_GABUNG_RAPIKAN
    for ent in (c.get(FIELD_MENUNGGU) or {}).values():
        if ent and any(v > EPS for v in (await _efektif(dict(ent))).values()):
            return PESAN_GABUNG_RAPIKAN
    return ""


async def rencana_gabung(customer_id: str) -> Dict[str, float]:
    """`{PT: nominal}` titipan sumber yang akan dipindah (buku PT + perpindahan tertunda dari gabung yang gagal)."""
    c = await db.customers.find_one({"id": customer_id or "__none__"}, {**PROYEKSI, FIELD_GABUNG: 1}) or {}
    out = {e: v for e, v in buku_pt(c).items() if v > EPS}
    for e, t in (c.get(FIELD_GABUNG) or {}).items():
        out[e] = round(out.get(e, 0.0) + _f((t or {}).get("nominal")), 2)
    return out


PESAN_TITIPAN_TERTUNDA = ("Titipan pelanggan sumber belum bisa dicatat di pelanggan tujuan (tujuan sedang diproses atau "
                          "tidak ada). Titipan tetap tercatat tertunda; ulangi gabung.")


async def _kredit_target(src_id: str, pt: str, tunda: Dict[str, Any], oleh: str) -> str:
    """Langkah 2 satu PT: tambah titipan TUJUAN AKHIR penanda (`ke` diikuti rantai gabung — `ke` yang sudah digabung ke
    pelanggan lain menerima di tujuan akhirnya), sekali per `kunci`. Kredit yang sudah mendarat di mata rantai MANA PUN
    (mis. di `ke` sebelum `ke` digabung lagi — titipannya ikut pindah bersama `ke`) = sudah tercatat, tidak ditambah lagi.
    Tujuan yang sedang dikunci gabung lain tidak ditulisi. Kredit tidak mendarat dan belum pernah tercatat → 409
    `PESAN_TITIPAN_TERTUNDA` (penanda sumber TIDAK dihapus). → id penerima."""
    from services.customer_merge_refs import rantai_gabung
    x, kunci = _f(tunda.get("nominal")), tunda.get("kunci") or ""
    rantai = await rantai_gabung(tunda.get("ke") or "")
    if not rantai or not kunci:
        raise HTTPException(status_code=409, detail=PESAN_TITIPAN_TERTUNDA)
    sudah = await db.customers.find_one({"id": {"$in": rantai}, "titipan_pemetaan.kunci": kunci}, {"_id": 0, "id": 1})
    if sudah:
        return sudah["id"]
    tgt = rantai[-1]
    catat = {"kunci": kunci, "at": now_iso(), "oleh": oleh, "pt": pt, "amount": x, "sebab": SEBAB_GABUNG, "dari": src_id}
    from services.customer_merge_service import saring_kunci   # PLG-AKHIR (I4) — kunci gabung basi diambil alih (CAS)
    bebas = saring_kunci(await db.customers.find_one({"id": tgt}, {"_id": 0, "merge_lock": 1}) or {})
    res = bebas is not None and (await db.customers.update_one(
        {"id": tgt, "status": {"$ne": "merged"}, **bebas, "titipan_pemetaan.kunci": {"$ne": kunci}},
        {"$inc": {"deposit_balance": x, f"{FIELD_PT}.{pt}": x, FIELD_REV: 1}, "$set": {"updated_at": now_iso()},
         "$push": {"titipan_pemetaan": catat}})).modified_count
    if res or await db.customers.find_one({"id": tgt, "titipan_pemetaan.kunci": kunci}, {"_id": 1}):
        return tgt
    raise HTTPException(status_code=409, detail=PESAN_TITIPAN_TERTUNDA)


async def _tutup_penanda(src_id: str, pt: str, tunda: Dict[str, Any], penerima: str, oleh: str) -> None:
    """Langkah 3 satu PT: hapus penanda tertunda sumber (hanya penanda berkunci sama) + jejak keluar. Dipanggil HANYA
    sesudah `_kredit_target` memastikan kredit tercatat."""
    x, kunci = _f(tunda.get("nominal")), tunda.get("kunci") or ""
    await db.customers.update_one({"id": src_id, f"{FIELD_GABUNG}.{pt}.kunci": kunci}, {
        "$unset": {f"{FIELD_GABUNG}.{pt}": ""},
        "$push": {"titipan_pemetaan": {"kunci": kunci, "at": now_iso(), "oleh": oleh, "pt": pt, "amount": -x,
                                       "sebab": SEBAB_GABUNG, "ke": penerima}}})


async def belum_ada_titipan_pindah(src_id: str) -> bool:
    """Belum ada titipan sumber yang dipindah gabung: tanpa penanda tertunda dan tanpa jejak keluar (`ke`)."""
    c = await db.customers.find_one({"id": src_id or "__none__"}, {"_id": 0, FIELD_GABUNG: 1, "titipan_pemetaan": 1}) or {}
    return not c.get(FIELD_GABUNG) and not any(x.get("sebab") == SEBAB_GABUNG and x.get("ke")
                                               for x in c.get("titipan_pemetaan") or [])


async def _masuk_target(src_id: str, pt: str, tunda: Dict[str, Any], oleh: str) -> str:
    """Langkah 2+3 satu PT (aman diulang): kredit tujuan (terverifikasi), lalu hapus penanda. → id penerima."""
    penerima = await _kredit_target(src_id, pt, tunda, oleh)
    await _tutup_penanda(src_id, pt, tunda, penerima, oleh)
    from services import customer_balance_service as _cbs
    await _cbs.refresh_safe(penerima, pt)
    await _cbs.refresh_safe(src_id, pt)
    return penerima


async def pindah_titipan_gabung(src_id: str, tgt_id: str, oleh: str) -> Dict[str, float]:
    """Pindahkan titipan pelanggan SUMBER gabung ke TARGET, per PT (PT sama; tanpa jurnal — akun 2-1400 PT itu tidak
    berubah, jurnal lama berpihak sumber dibaca sebagai target lewat `customer_merge_refs.alias_pelanggan`).

    Setara `ubah(src, pt, −x)` lalu `ubah(tgt, pt, +x)`, ditulis tiga langkah supaya gabung yang gagal di tengah bisa
    diulang tanpa uang hilang atau ganda: (1) kurangi sumber bersyarat `titipan_rev` + penanda tertunda `FIELD_GABUNG.{PT}`
    di tulisan yang sama; (2) tambah target sekali per kunci (`_kredit_target`: terverifikasi, tujuan diikuti rantai
    gabung); (3) hapus penanda (`_tutup_penanda`, hanya sesudah kredit tercatat). Pengulangan menuntaskan penanda tertunda
    lebih dulu (tujuan penanda wajib = `tgt_id`, selain itu 409). Ember menunggu sumber dirapikan dulu (`rapikan`); masih
    ada entri, titipan lama, atau buku PT negatif → 409 `PESAN_GABUNG_RAPIKAN`. → `{PT: nominal dipindah}`."""
    hasil: Dict[str, float] = {}
    c = await baca(src_id) or {}
    for pt, ent in (c.get(FIELD_MENUNGGU) or {}).items():
        if ent:
            await rapikan(src_id, pt, karena=SEBAB_GABUNG)
    kalah = 0
    while kalah < PERCOBAAN:
        c = await db.customers.find_one({"id": src_id or "__none__"}, {**PROYEKSI, FIELD_GABUNG: 1})
        if not c:
            return hasil
        tertunda = c.get(FIELD_GABUNG) or {}
        if tertunda:   # tujuan penanda (diikuti rantai gabung) wajib = tujuan gabung ini — dijaga juga oleh gabung
            from services.customer_merge_refs import alias_pelanggan
            ke = {(t or {}).get("ke") or "" for t in tertunda.values()}
            akhir = await alias_pelanggan(ke)
            if {akhir.get(k, k) for k in ke} != {tgt_id}:
                raise HTTPException(status_code=409, detail=PESAN_TITIPAN_TERTUNDA)
        for pt, tunda in tertunda.items():   # gabung sebelumnya gagal sesudah langkah (1)
            await _masuk_target(src_id, pt, tunda or {}, oleh)
            hasil[pt] = round(hasil.get(pt, 0.0) + _f((tunda or {}).get("nominal")), 2)
        if tertunda:   # dibaca ulang (penanda sudah dihapus); dibatasi `PERCOBAAN` supaya tidak berputar tanpa akhir
            kalah += 1
            continue
        if any(ent for ent in (c.get(FIELD_MENUNGGU) or {}).values()) or _belum_rapi(c):
            raise HTTPException(status_code=409, detail=PESAN_GABUNG_RAPIKAN)
        pindah = sorted((pt, v) for pt, v in buku_pt(c).items() if v > EPS)
        if not pindah:
            return hasil
        pt, x = pindah[0]
        kunci = f"gabung:{src_id}:{pt}:{c.get(FIELD_REV) or 0}"
        tunda = {"nominal": x, "ke": tgt_id, "kunci": kunci, "sejak": now_iso(), "oleh": oleh}
        res = await db.customers.update_one(
            {"id": src_id, FIELD_REV: c.get(FIELD_REV), f"{FIELD_GABUNG}.{pt}": {"$exists": False}},
            {"$inc": {"deposit_balance": -x, f"{FIELD_PT}.{pt}": -x, FIELD_REV: 1},
             "$set": {f"{FIELD_GABUNG}.{pt}": tunda, "updated_at": now_iso()}})
        if res.modified_count:
            await _masuk_target(src_id, pt, tunda, oleh)
            hasil[pt] = round(hasil.get(pt, 0.0) + x, 2)
        else:
            kalah += 1
    raise HTTPException(status_code=409, detail=PESAN_BERSAING)


# ─── G5-A R1/R2 — titipan siap pakai vs menunggu kepastian: dua ember terlacak (lihat kepala modul) ─────────────────
SEBAB_TUNAI = "tunai belum disetor"
SEBAB_GIRO = "giro belum cair"
SEBAB_TRANSFER = "transfer belum cocok mutasi bank"
LANGKAH = {SEBAB_TUNAI: "setorannya diterima kasir/Finance", SEBAB_GIRO: "giro cair dan cocok dengan mutasi bank",
           SEBAB_TRANSFER: "dicocokkan dengan mutasi bank di Rekonsiliasi Bank"}
PESAN_MENUNGGU = ("Titipan pelanggan di PT ini yang siap dipakai {siap}; {menunggu} lagi menunggu kepastian ({sebab}) "
                  "dan baru bisa dipakai sesudah {langkah}.")


def entri_pt(customer: Optional[Dict[str, Any]], entity_id: str) -> Dict[str, Dict[str, Any]]:
    """Ember menunggu PT itu apa adanya: {id kwitansi asal: entri}."""
    return dict(((customer or {}).get(FIELD_MENUNGGU) or {}).get(str(entity_id or "")) or {})


async def _efektif(entri: Dict[str, Dict[str, Any]]) -> Dict[str, float]:
    """Nilai efektif tiap entri menunggu menurut keadaan kwitansi asalnya SEKARANG (idempoten; tanpa tulisan): kwitansi
    batal / tidak ada → 0; titipan tunai `disetor` → 0, `dipegang`/`sebagian` → min(nominal, sisa belum disetor), dokumen
    titipan hilang / `batal` (kwitansi sedang dibatalkan) → nominal (gagal-tertutup); non-tunai `bank_verified` → 0,
    selain itu nominal. Pengaturan dasar
    bayar TIDAK dibaca ulang (kepastian dinilai saat uang masuk)."""
    if not entri:
        return {}
    from services.cash_holding_service import DISETOR, TERBUKA, _sisa
    rcs = {r["id"]: r async for r in db.ar_receipts.find(
        {"id": {"$in": sorted(entri)}}, {"_id": 0, "id": 1, "status": 1, "bank_verified": 1, "cash_holding_id": 1})}
    hids = sorted({r.get("cash_holding_id") for r in rcs.values() if r.get("cash_holding_id")})
    titipan = {h["id"]: h async for h in db.cash_holdings.find(
        {"id": {"$in": hids}}, {"_id": 0, "id": 1, "status": 1, "amount": 1, "deposited_amount": 1})} if hids else {}
    out: Dict[str, float] = {}
    for rid, e in entri.items():
        nom, rc = _f((e or {}).get("nominal")), rcs.get(rid)
        if nom <= EPS or not rc or rc.get("status") == "void":
            out[rid] = 0.0
        elif rc.get("cash_holding_id"):
            h = titipan.get(rc["cash_holding_id"])
            if h is None or h.get("status") not in (*TERBUKA, DISETOR):
                out[rid] = nom   # hilang (gagal-tertutup) / `batal` saat kwitansinya sedang dibatalkan (entri dicabut)
            else:
                out[rid] = round(min(nom, max(_sisa(h), 0.0)), 2) if h.get("status") in TERBUKA else 0.0
        else:
            out[rid] = 0.0 if rc.get("bank_verified") else nom
    return out


def _ringkas(c: Optional[Dict[str, Any]], eid: str, ent: Dict[str, Dict[str, Any]],
             eff: Dict[str, float]) -> Dict[str, Any]:
    total = saldo_dari(c, eid)
    rows = [{"receipt_id": rid, "number": (ent[rid] or {}).get("nomor") or "", "sebab": (ent[rid] or {}).get("sebab") or "",
             "sejak": (ent[rid] or {}).get("sejak") or "", "sumber": (ent[rid] or {}).get("sumber") or "kwitansi",
             "amount": v} for rid, v in eff.items() if v > EPS]
    rows.sort(key=lambda x: (x["sejak"], x["receipt_id"]))
    tunggu = round(min(max(total, 0.0), sum(x["amount"] for x in rows)), 2)
    per: Dict[str, float] = {}
    for x in rows:
        per[x["sebab"]] = round(per.get(x["sebab"], 0.0) + x["amount"], 2)
    return {"entity_id": eid, "saldo": total, "siap": round(max(total - tunggu, 0.0), 2) if total > 0 else total,
            "menunggu": tunggu, "pending": rows, "per_sebab": per}


async def rincian(customer_id: str, entity_id: str) -> Dict[str, Any]:
    """Titipan pelanggan di PT itu dalam dua ember: `{entity_id, saldo, siap, menunggu, pending: [entri efektif],
    per_sebab}`. PT kosong = PT pemilik data (tafsir `saldo_dari`)."""
    c = await baca(customer_id)
    eid = str(entity_id or "") or ((c or {}).get("entity_id") or "")
    ent = entri_pt(c, eid)
    return _ringkas(c, eid, ent, await _efektif(ent))


async def siap(customer_id: str, entity_id: str) -> float:
    return (await rincian(customer_id, entity_id))["siap"]


async def tersedia_untuk_cabut(customer_id: str, entity_id: str, receipt_id: str) -> float:
    """Titipan yang boleh ditarik bila kwitansi asal `receipt_id` dibatalkan: min(titipan PT, siap + nilai efektif
    entrinya) — G5-A R3 (I-1): dilantai titipan PT, jadi pembatalan tidak pernah membuat titipan negatif."""
    c = await baca(customer_id)
    eid = str(entity_id or "") or ((c or {}).get("entity_id") or "")
    ent = entri_pt(c, eid)
    eff = await _efektif(ent)
    r = _ringkas(c, eid, ent, eff)
    return round(max(min(r["saldo"], r["siap"] + eff.get(receipt_id, 0.0)), 0.0), 2)


async def sebab_uang_baru(receipt: Dict[str, Any]) -> str:
    """Sebab uang baru kwitansi belum pasti SAAT DICATAT ("" = pasti): tunai titipan sales (`cash_holding_id`) kecuali PT
    `tercatat` + `finance.tunai_belum_disetor_dihitung`; giro/cek belum terverifikasi (semua dasar); non-tunai belum
    terverifikasi di PT `terverifikasi`. Kwitansi dari mutasi bank (`bank_line_id`) / sudah terverifikasi = pasti. Aturan
    dasar & tunai = gerbang bayar (`dispatch_payment_gate`)."""
    from services import dispatch_payment_gate as dpg
    from services.customer_balance_service import GIRO
    from services.payment_method_service import is_cash
    if receipt.get("bank_line_id") or receipt.get("bank_verified"):
        return ""
    eid = receipt.get("entity_id") or ""
    cache: Dict = {}
    basis = await dpg._basis(eid, cache)                                              # noqa: SLF001
    if receipt.get("cash_holding_id"):
        if basis != "terverifikasi" and await dpg._tunai_dihitung(eid, cache):       # noqa: SLF001
            return ""
        return SEBAB_TUNAI
    cara = str(receipt.get("payment_method_code") or receipt.get("method") or "").lower()
    if cara in GIRO:
        return SEBAB_GIRO
    if basis == "terverifikasi" and not await is_cash(eid, cara):
        return SEBAB_TRANSFER
    return ""


async def menunggu_kwitansi(receipt: Dict[str, Any], nominal: float) -> List[Dict[str, Any]]:
    """Entri ember menunggu untuk sisa uang baru kwitansi (`nominal`), atau [] bila uangnya pasti."""
    sebab = await sebab_uang_baru(receipt)
    if not sebab or _f(nominal) <= EPS:
        return []
    return [{"receipt_id": receipt["id"], "nominal": _f(nominal), "sebab": sebab, "nomor": receipt.get("number") or "",
             "sumber": "kwitansi"}]


async def _calon_pesanan(order: Dict[str, Any], kecuali: Iterable[str] = ()) -> List[Dict[str, Any]]:
    """Kwitansi asal baris `kas` pesanan yang uangnya SEKARANG belum pasti (`dispatch_payment_gate._kwitansi_kas`: titipan
    tunai belum disetor penuh, terverifikasi, tunai; + giro belum cair; + transfer belum terverifikasi di PT `terverifikasi`),
    urut baris → `[{receipt_id, kapasitas (Σ baris kas kwitansi itu di pesanan), sebab, nomor}]`."""
    from services import dispatch_payment_gate as dpg
    from services.ar_allocation_service import payment_kind
    from services.customer_balance_service import GIRO
    rows = await dpg._baris_pembayaran(order)                                         # noqa: SLF001
    eid = order.get("entity_id") or ""
    cache: Dict = {}
    await dpg._kwitansi_kas(order, rows, cache)                                       # noqa: SLF001
    basis = await dpg._basis(eid, cache)                                              # noqa: SLF001
    tunai_dihitung = basis != "terverifikasi" and await dpg._tunai_dihitung(eid, cache)   # noqa: SLF001
    lewati = set(kecuali or ())
    per: Dict[str, float] = {}
    for r in rows:
        if payment_kind(r) == "kas" and r.get("receipt_id") and r["receipt_id"] not in lewati:
            per[r["receipt_id"]] = round(per.get(r["receipt_id"], 0.0) + _f(r.get("amount")), 2)
    info = {rc["id"]: rc async for rc in db.ar_receipts.find(
        {"id": {"$in": sorted(per)}}, {"_id": 0, "id": 1, "number": 1, "method": 1, "payment_method_code": 1,
                                       "bank_line_id": 1, "status": 1})} if per else {}
    out: List[Dict[str, Any]] = []
    for rid, amt in per.items():
        k = cache.get(("rc", rid)) or {}
        rc = info.get(rid) or {}
        if amt <= EPS or rc.get("status") == "void":
            continue
        cara = str(rc.get("payment_method_code") or rc.get("method") or "").lower()
        if k.get("titipan_terbuka"):
            sebab = "" if tunai_dihitung else SEBAB_TUNAI
        elif k.get("verified") or rc.get("bank_line_id"):
            sebab = ""
        elif cara in GIRO:
            sebab = SEBAB_GIRO
        elif basis == "terverifikasi" and not k.get("tunai"):
            sebab = SEBAB_TRANSFER
        else:
            sebab = ""
        if sebab:
            out.append({"receipt_id": rid, "kapasitas": amt, "sebab": sebab, "nomor": rc.get("number") or ""})
    return out


async def menunggu_dari_pesanan(order: Dict[str, Any], amount: float) -> List[Dict[str, Any]]:
    """G5-A R2 (Q2) — uang muka pesanan yang dipindah ke titipan (batal/kedaluwarsa, tutup sisa) membawa kepastian baris
    `kas` pesanan per kwitansi asal (`_calon_pesanan`). Bagian belum pasti = min(`amount`, Σ kas kwitansi belum pasti),
    dibebankan per kwitansi asal URUT BARIS (G5-A R3 M3 — pilihan dicatat di rencana; pembatalan kwitansi asal
    mengalihkan bagiannya, `alihkan_uang_muka`). → entri ember menunggu (sumber `uang_muka:{pesanan}`, `pesanan` = id
    pesanan → disimpan per entri di `uang_muka.{pesanan}`)."""
    sisa = _f(amount)
    if sisa <= EPS:
        return []
    out: List[Dict[str, Any]] = []
    for k in await _calon_pesanan(order):
        if sisa <= EPS:
            break
        take = round(min(sisa, k["kapasitas"]), 2)
        out.append({"receipt_id": k["receipt_id"], "nominal": take, "sebab": k["sebab"], "nomor": k["nomor"],
                    "sumber": f"uang_muka:{order.get('id') or ''}", "pesanan": order.get("id") or ""})
        sisa = round(sisa - take, 2)
    return out


async def alihkan_uang_muka(receipt: Dict[str, Any]) -> Dict[str, float]:
    """G5-A R3 (M3) — kwitansi asal `receipt` DIBATALKAN: bagian uang muka pesanan yang dibebankan ke entrinya
    (`uang_muka.{pesanan}`) dialihkan ke kwitansi belum pasti LAIN pesanan yang sama (`_calon_pesanan`, urut baris,
    sebatas kas kwitansi itu di pesanan dikurangi yang sudah dibebankan kepadanya), di tulisan bersyarat `titipan_rev`
    yang sama dengan pengurangan entri kwitansi ini. Sisa yang tidak bersandar kwitansi belum pasti mana pun dilepas
    (sandarannya uang pasti). Aman diulang (entri tanpa bagian uang muka = tanpa tulisan). → `{pesanan: dialihkan}`."""
    rid = receipt.get("id") or ""
    cid = receipt.get("customer_id") or ""
    for _ in range(PERCOBAAN):
        c = await baca(cid)
        eid = str(receipt.get("entity_id") or "") or ((c or {}).get("entity_id") or "")
        ent = entri_pt(c, eid)
        e = ent.get(rid) or {}
        bagian = {o: round(min(_f(v), _f(e.get("nominal"))), 2) for o, v in (e.get("uang_muka") or {}).items()
                  if _f(v) > EPS}
        if not c or not bagian:
            return {}
        inc: Dict[str, float] = {FIELD_REV: 1}
        setel: Dict[str, Any] = {"updated_at": now_iso()}
        unset: Dict[str, str] = {}
        hasil: Dict[str, float] = {}
        for oid, amt in bagian.items():
            order = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
            calon = await _calon_pesanan(order, kecuali=[rid]) if order else []
            sisa = amt
            for k in calon:
                lain = ent.get(k["receipt_id"]) or {}
                ruang = round(k["kapasitas"] - _f((lain.get("uang_muka") or {}).get(oid)), 2)
                take = round(min(sisa, ruang), 2)
                if take <= EPS:
                    continue
                kunci = f"{FIELD_MENUNGGU}.{eid}.{k['receipt_id']}"
                inc[f"{kunci}.nominal"] = round(inc.get(f"{kunci}.nominal", 0.0) + take, 2)
                inc[f"{kunci}.uang_muka.{oid}"] = round(inc.get(f"{kunci}.uang_muka.{oid}", 0.0) + take, 2)
                setel.update({f"{kunci}.sebab": lain.get("sebab") or k["sebab"], f"{kunci}.nomor": k["nomor"],
                              f"{kunci}.sumber": lain.get("sumber") or f"uang_muka:{oid}",
                              f"{kunci}.sejak": lain.get("sejak") or now_iso()})
                sisa = round(sisa - take, 2)
            inc[f"{FIELD_MENUNGGU}.{eid}.{rid}.nominal"] = round(
                inc.get(f"{FIELD_MENUNGGU}.{eid}.{rid}.nominal", 0.0) - amt, 2)
            unset[f"{FIELD_MENUNGGU}.{eid}.{rid}.uang_muka.{oid}"] = ""
            hasil[oid] = round(amt - sisa, 2)
        res = await db.customers.update_one({"id": cid, FIELD_REV: c.get(FIELD_REV)},
                                            {"$inc": inc, "$set": setel, "$unset": unset})
        if res.modified_count:
            from services import customer_balance_service as _cbs
            await _cbs.refresh_safe(cid, eid or None)
            return hasil
    raise HTTPException(status_code=409, detail=PESAN_BERSAING)


async def rapikan(customer_id: str, entity_id: str, karena: str = "") -> List[str]:
    """Peristiwa kepastian (idempoten): entri ember menunggu yang nilai efektifnya 0 dihapus, yang menyusut (setoran
    sebagian) diperkecil — bersyarat `titipan_rev`. Nominal yang dilepas dicatat di kwitansi asal (`titipan_dilepas`,
    bahan `kunci_ulang`). Tidak pernah melempar (efek samping peristiwa). → id kwitansi yang entrinya berubah."""
    try:
        for _ in range(PERCOBAAN):
            c = await baca(customer_id)
            eid = str(entity_id or "") or ((c or {}).get("entity_id") or "")
            ent = entri_pt(c, eid)
            if not c or not ent:
                return []
            eff = await _efektif(ent)
            unset: Dict[str, str] = {}
            setel: Dict[str, Any] = {}
            dilepas: Dict[str, float] = {}
            for rid, e in ent.items():
                nom, v = _f((e or {}).get("nominal")), eff.get(rid, 0.0)
                if v <= EPS:
                    unset[f"{FIELD_MENUNGGU}.{eid}.{rid}"] = ""
                    dilepas[rid] = nom
                elif v < nom - EPS:
                    setel[f"{FIELD_MENUNGGU}.{eid}.{rid}.nominal"] = v
                    dilepas[rid] = round(nom - v, 2)
            if not dilepas:
                return []
            ops: Dict[str, Any] = {"$inc": {FIELD_REV: 1}, "$set": {**setel, "updated_at": now_iso()}}
            if unset:
                ops["$unset"] = unset
            res = await db.customers.update_one({"id": customer_id, FIELD_REV: c.get(FIELD_REV)}, ops)
            if not res.modified_count:
                continue
            for rid, nom in dilepas.items():
                await db.ar_receipts.update_one({"id": rid}, {"$inc": {"titipan_dilepas.nominal": nom},
                                                              "$set": {"titipan_dilepas.at": now_iso(),
                                                                       "titipan_dilepas.karena": karena,
                                                                       "titipan_dilepas.entity_id": eid}})
            from services import customer_balance_service as _cbs
            await _cbs.refresh_safe(customer_id, eid or None)
            return list(dilepas)
        logger.warning("[titipan] rapikan %s/%s kalah balapan terus — dibaca efektif sampai peristiwa berikutnya",
                       customer_id, entity_id)
    except Exception as exc:  # noqa: BLE001
        logger.error("[titipan] rapikan %s/%s gagal: %s", customer_id, entity_id, exc)
    return []


async def kunci_ulang(receipt_id: str, sebab: str = SEBAB_TRANSFER, karena: str = "") -> Dict[str, float]:
    """Peristiwa KEBALIKAN (tautan mutasi dilepas → `bank_verified` kembali false). Yang diminta dikunci lagi = titipan
    yang dulu DILEPAS kwitansi ini (`titipan_dilepas.nominal`, lewat `rapikan`) + entri kwitansi ini yang BELUM dirapikan
    (G5-A R3, I-1: `rapikan` terlewat → nilai efektifnya kini naik lagi tanpa tulisan). Yang benar-benar dikunci =
    min(diminta, titipan PT − Σ efektif entri lain), jadi Σ menunggu efektif ≤ titipan PT; bagian yang sudah terpakai
    tidak bisa ditarik — kekurangannya dicatat di kwitansi (`titipan_kunci_ulang`), jejak audit, dan diberitahukan ke
    Finance (G5-A R3 M1, `_beri_tahu_kurang`). Tidak pernah melempar. → `{diminta, dikunci, kurang}`."""
    try:
        rc = await db.ar_receipts.find_one({"id": receipt_id}, {"_id": 0, "id": 1, "number": 1, "customer_id": 1,
                                                                "entity_id": 1, "titipan_dilepas": 1, "status": 1})
        if not rc or rc.get("status") == "void":
            return {}
        lepas = _f((rc.get("titipan_dilepas") or {}).get("nominal"))
        cid = rc.get("customer_id") or ""
        for _ in range(PERCOBAAN):
            c = await baca(cid)
            if not c:
                return {}
            eid = ((rc.get("titipan_dilepas") or {}).get("entity_id") or rc.get("entity_id") or c.get("entity_id")
                   or "")
            ent = entri_pt(c, eid)
            eff = await _efektif(ent)
            sekarang = eff.get(receipt_id, 0.0)   # entri yang belum dirapikan (nilai efektif naik lagi)
            diminta = round(lepas + sekarang, 2)
            if diminta <= EPS:
                return {}
            lain = sum(v for k, v in eff.items() if k != receipt_id)
            kunci = round(min(diminta, max(saldo_dari(c, eid) - lain, 0.0)), 2)
            kurang = round(diminta - kunci, 2)
            k = f"{FIELD_MENUNGGU}.{eid}.{receipt_id}"
            ops: Dict[str, Any] = {"$inc": {FIELD_REV: 1}, "$set": {"updated_at": now_iso()}}
            if kunci > EPS:
                ops["$set"].update({f"{k}.nominal": kunci, f"{k}.sebab": (ent.get(receipt_id) or {}).get("sebab") or sebab,
                                    f"{k}.nomor": rc.get("number") or "", f"{k}.sumber": "kunci_ulang",
                                    f"{k}.sejak": (ent.get(receipt_id) or {}).get("sejak") or now_iso()})
            elif receipt_id in ent:
                ops["$unset"] = {k: ""}
            res = await db.customers.update_one({"id": cid, FIELD_REV: c.get(FIELD_REV)}, ops)
            if not res.modified_count:
                continue
            hasil = {"diminta": diminta, "dikunci": kunci, "kurang": kurang}
            await db.ar_receipts.update_one({"id": receipt_id}, {
                "$inc": {"titipan_dilepas.nominal": -lepas},
                "$set": {"titipan_kunci_ulang": {**hasil, "at": now_iso(), "karena": karena}}})
            if kurang > EPS:
                from dependencies import audit
                await audit("system", "titipan_kunci_ulang_kurang", "ar_receipt", receipt_id,
                            {**hasil, "number": rc.get("number") or "", "customer_id": cid, "karena": karena},
                            scope_entity_id=eid)
                await _beri_tahu_kurang(c, eid, rc, hasil)
            from services import customer_balance_service as _cbs
            await _cbs.refresh_safe(cid, eid or None)
            return hasil
    except Exception as exc:  # noqa: BLE001
        logger.error("[titipan] kunci ulang kwitansi %s gagal: %s", receipt_id, exc)
    return {}


#: G5-A R3 (M1) — jenis pemberitahuan kekurangan kunci ulang (penerima = pemegang izin Meja Finance di PT itu).
NOTIF_KUNCI_ULANG_KURANG = "titipan_kunci_ulang_kurang"


async def _beri_tahu_kurang(c: Dict[str, Any], eid: str, rc: Dict[str, Any], hasil: Dict[str, float]) -> None:
    """Pemberitahuan ke pemegang izin Meja Finance (`ar_receipt_service.IZIN_MEJA_FINANCE`, alamat per orang lewat
    `notification_service.create_addressed` — bukan nama peran) di PT titipan: kwitansi yang tautan mutasinya dilepas
    sudah menyandari pemakaian titipan yang kini tidak bisa dikunci lagi. Best-effort: tidak pernah melempar."""
    try:
        from services import notification_service as _ns
        from services.ar_receipt_service import IZIN_MEJA_FINANCE
        from services.party_card import _nama_pt
        pt = (await _nama_pt([eid])).get(eid, eid) if eid else "-"
        pelanggan = (c or {}).get("name") or rc.get("customer_id") or "-"
        nomor = rc.get("number") or rc.get("id")
        title = f"Titipan {pelanggan} kurang {rupiah(hasil['kurang'])} sesudah tautan mutasi dilepas"
        body = (f"Tautan mutasi bank kwitansi {nomor} ({pelanggan}, PT {pt}) dilepas, padahal titipan dari kwitansi itu "
                f"sudah terpakai {rupiah(hasil['kurang'])}. Yang masih bisa dikunci lagi {rupiah(hasil['dikunci'])} "
                f"dari {rupiah(hasil['diminta'])}. Periksa: cocokkan lagi kwitansi itu dengan mutasinya, atau tagih "
                "kekurangannya ke pelanggan.")
        await _ns.create_addressed(
            permission=IZIN_MEJA_FINANCE, notif_type=NOTIF_KUNCI_ULANG_KURANG,
            ref=f"{NOTIF_KUNCI_ULANG_KURANG}:{rc.get('id')}:{now_iso()}", title=title[:160], body=body[:400],
            severity="warning", link="bank-reconciliation", entity_id=eid or None)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[titipan] pemberitahuan kekurangan kunci ulang %s gagal: %s", rc.get("id"), exc)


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
    """Tanpa tulisan: titipan SIAP PAKAI PT itu (→ angka) atau 400 bila `amount` melebihinya (`pesan_kurang`). Pagar
    sebenarnya ada di tulisan bersyarat `ubah` (pemeriksaan ini hanya supaya galat datang sebelum tulisan apa pun)."""
    r = await rincian(customer_id, entity_id)
    pesan = pesan_kurang(r, amount)
    if pesan:
        raise HTTPException(status_code=400, detail=pesan)
    return r["siap"]


async def menunggu_eksposur(customer_id: str, entity_id: str, *, giro_dihitung: bool) -> float:
    """Bagian titipan PT itu yang TIDAK mengurangi eksposur kredit: ember menunggu — kecuali giro belum cair bila PT
    menghitung giro belum cair di eksposur (`ar.eksposur_giro_belum_cair`): giro itu sudah ditambahkan sebagai "giro belum
    cair", jadi titipannya dibiarkan mengurangi supaya tidak terhitung dua kali (bersihnya tetap 0)."""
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
