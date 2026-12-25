"""R5.2 — Store Credit (Saldo Kredit Pelanggan) ledger service.

SSOT = koleksi `store_credit_ledger` (append-only, entri BERTANDA):
    amount > 0  → penambahan saldo (issue / adjust+)
    amount < 0  → pemakaian saldo (redeem / adjust-)
Saldo per (customer_id, entity_id) = Σ amount entri non-void.

Sisi GL (idempotent, via gl_service):
    issue  → Cr 2-1450 (di-posting oleh post_sales_return saat settle store_credit)
    redeem → Dr 2-1450 / Cr 1-1200 Piutang  (post_store_credit_redemption; pesanan belum dikirim → Cr 2-1400 uang muka)
    adjust → post_store_credit_adjust

Redeem meng-apply saldo ke Sales Order ber-AR terbuka (payments[].method='store_credit'),
sehingga outstanding order berkurang selaras penurunan Piutang di GL (anti-drift).
Titik pakai: POS (order hasil checkout) + Sales Order + Invoice — semua bermuara ke order AR.
"""
import hashlib
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any, AsyncIterator, Dict, FrozenSet, List, Optional

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from db import db
from core_utils import new_id, now_iso, next_doc_number, safe_doc, DEFAULT_ENTITY_ID, rupiah
from services import gl_service, pegangan
from services.ar_receipt_service import list_open_orders

EPS = 0.01


# ─── G1-F (UANG-01) — satu kunci untuk semua yang MENGURANGI saldo ───────────
#: Pelanggan yang kuncinya sedang dipegang alur ini (boleh masuk lagi tanpa mengunci dua kali).
_DIPEGANG: ContextVar[FrozenSet[str]] = ContextVar("saldo_kredit_dipegang", default=frozenset())


#: Pembalikan uang retur: jurnalnya dibalik lebih dulu daripada baris saldonya, jadi kunci ini tidak boleh diwarisi sembarang.
BALIK_TERBITAN = "store_credit_return_reverse"


async def _warisi(customer_id: str, aksi: str, actor: Any, niat: Optional[Dict[str, Any]], pewaris: bool) -> Optional[Dict[str, Any]]:
    """G6-C — kunci saldo tinggalan server yang mati di tengah. Umumnya boleh diganti siapa pun yang datang berikutnya: baris
    saldonya sudah atau belum tertulis, jadi saldo yang dibaca tetap benar. Kunci `BALIK_TERBITAN` hanya diteruskan
    pembalikan retur yang SAMA (`pewaris` = pemanggil memegang giliran pesanannya, jadi pemilik lamanya pasti mati)."""
    from services import atomic_claim as _saga
    lama = (await db.customers.find_one({"id": customer_id}, {"_id": 0, _saga.LOCK: 1}) or {}).get(_saga.LOCK) or {}
    mati = _saga.terhenti(lama)
    if lama.get("action") == BALIK_TERBITAN:
        mati = niat is not None and lama.get("niat") == niat and (pewaris or mati)
    if not mati or not str(lama.get("action") or "").startswith("store_credit_"):
        return None
    doc = await db.customers.find_one_and_update(
        {"id": customer_id, f"{_saga.LOCK}.token": lama.get("token")},
        {"$set": {_saga.LOCK: _saga.kunci_baru(aksi, _actor_name(actor), niat)}}, projection={"_id": 0}, return_document=True)
    if doc:
        pegangan.pegang_kunci("customers", doc)   # G7-T
    return doc


@asynccontextmanager
async def kunci_saldo(customer_id: str, aksi: str, actor: Any = None, *, niat: Optional[Dict[str, Any]] = None,
                      pewaris: bool = False) -> AsyncIterator[None]:
    """Buku saldo kredit hanya bisa ditambah barisnya, jadi "saldo cukup" tidak bisa dijadikan syarat di tulisannya.
    Karena itu dokumen PELANGGAN diklaim (`atomic_claim`) sejak saldo dibaca sampai barisnya tertulis: pakai saldo,
    kurangi, batalkan, dan cairkan untuk pelanggan yang sama berjalan satu per satu; yang bersamaan → 409.
    Kunci tinggalan proses yang mati diwarisi (`_warisi`)."""
    if not customer_id or customer_id in _DIPEGANG.get():
        yield
        return
    from services import atomic_claim as _saga
    doc = (await _warisi(customer_id, aksi, actor, niat, pewaris)
           or await _saga.claim("customers", customer_id, aksi, actor=_actor_name(actor), niat=niat))
    tanda = _DIPEGANG.set(_DIPEGANG.get() | {customer_id})
    try:
        yield
    finally:
        _DIPEGANG.reset(tanda)
        await _saga.release("customers", customer_id, (doc.get(_saga.LOCK) or {}).get("token", ""))


@asynccontextmanager
async def kunci_terbitan(return_id: str, actor: Any = None) -> AsyncIterator[None]:
    """Pembatalan retur yang pernah menerbitkan saldo kredit: kunci pelanggannya dipegang dari pemeriksaan "saldo belum
    dipakai" sampai baris terbitnya dibatalkan. Retur tanpa saldo kredit → tanpa kunci."""
    from services.kunci_pesanan import dipegang
    e = await db.store_credit_ledger.find_one(
        {"type": "issue", "ref_type": "sales_return", "status": {"$ne": "void"},
         "$or": [{"ref_id": return_id}, {"ref_id": {"$gte": f"{return_id}:", "$lt": f"{return_id};"}}]},
        {"_id": 0, "customer_id": 1})
    if not e:   # sudah dibatalkan percobaan yang servernya mati: kunci pelanggannya masih tertinggal
        c = await db.customers.find_one({"saga_lock.action": BALIK_TERBITAN, "saga_lock.niat.return_id": return_id}, {"_id": 0, "id": 1})
        e = {"customer_id": (c or {}).get("id", "")}
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0, "order_id": 1}) or {}
    async with kunci_saldo(e.get("customer_id", ""), BALIK_TERBITAN, actor, niat={"return_id": return_id},
                           pewaris=dipegang(ret.get("order_id") or "")):
        yield


async def lepas_terbitan(doc: Dict[str, Any], aktor: Any) -> None:
    """Pelanjut `niat.PELANJUT_KUNCI`: servernya mati tepat sebelum kunci pelanggan dilepas. Pembalikan returnya sendiri
    diteruskan lewat kunci returnya; selama itu belum tuntas, kunci pelanggan ini tetap dipegang."""
    from services import atomic_claim as _saga
    kunci = doc[_saga.LOCK]
    ret = await db.sales_returns.find_one({"id": (kunci.get("niat") or {}).get("return_id") or ""}, {"_id": 0, "number": 1, _saga.LOCK: 1}) or {}
    if str((ret.get(_saga.LOCK) or {}).get("action") or "").endswith("_reverse"):
        raise HTTPException(status_code=409, detail=f"Pembalikan uang retur {ret.get('number', '')} belum tuntas. Lanjutkan retur itu dulu.")
    await _saga.release("customers", doc["id"], kunci.get("token") or "")


# ─── Saldo & Ledger ──────────────────────────────────────────────────────────
def _scope_clause(q: Dict[str, Any], entity_id: Optional[str],
                  scope_ids: Optional[List[str]]) -> Dict[str, Any]:
    """FASE E-9 — pagar badan usaha untuk saldo kredit pelanggan.

    `store_credit_ledger` adalah UANG milik pelanggan pada SATU badan usaha. Dulu
    seluruh endpoint store credit hanya memakai `entity_id` OPSIONAL dari query,
    tanpa pernah membandingkannya dengan wewenang pemanggil — jadi sales PT-B bisa
    membaca (dan menebus) saldo kredit pelanggan PT-A. Koleksinya kebetulan kosong
    di data demo, sehingga gate isolasi tidak pernah bisa memerah sampai rantai
    retur E-9 menerbitkan store credit pertama.
    """
    if entity_id:
        q["entity_id"] = entity_id
    elif scope_ids is not None:
        q["entity_id"] = {"$in": list(scope_ids)}
    return q


async def balance(customer_id: str, entity_id: Optional[str] = None,
                  scope_ids: Optional[List[str]] = None) -> float:
    q: Dict[str, Any] = {"customer_id": customer_id, "status": {"$ne": "void"}}
    _scope_clause(q, entity_id, scope_ids)
    total = 0.0
    async for e in db.store_credit_ledger.find(q, {"_id": 0, "amount": 1}):
        total += float(e.get("amount", 0) or 0)
    return round(total, 2)


async def balances_by_entity(customer_id: str,
                             scope_ids: Optional[List[str]] = None) -> Dict[str, float]:
    out: Dict[str, float] = {}
    _q = _scope_clause({"customer_id": customer_id, "status": {"$ne": "void"}}, None, scope_ids)
    async for e in db.store_credit_ledger.find(
            _q, {"_id": 0, "entity_id": 1, "amount": 1}):
        eid = e.get("entity_id", "") or ""
        out[eid] = round(out.get(eid, 0.0) + float(e.get("amount", 0) or 0), 2)
    return {k: v for k, v in out.items() if abs(v) > EPS}


async def ledger(customer_id: Optional[str] = None, entity_id: Optional[str] = None,
                 limit: int = 300, scope_ids: Optional[List[str]] = None,
                 pemilik: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """`pemilik` = klausa cakupan pemilik pemanggil (`owner_scope.klausa_pemilik`; `None` = tanpa saringan)."""
    q: Dict[str, Any] = {"$and": [pemilik]} if pemilik else {}
    if customer_id:
        q["customer_id"] = customer_id
    _scope_clause(q, entity_id, scope_ids)
    rows = await db.store_credit_ledger.find(q, {"_id": 0}).sort("created_at", -1).to_list(limit)
    return rows


async def summary(entity_id: Optional[str] = None,
                  scope_ids: Optional[List[str]] = None,
                  pemilik: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Daftar pelanggan dgn saldo store credit != 0 (untuk halaman ledger). `pemilik` = klausa cakupan pemilik."""
    match: Dict[str, Any] = {"status": {"$ne": "void"}, **({"$and": [pemilik]} if pemilik else {})}
    _scope_clause(match, entity_id, scope_ids)
    pipeline = [
        {"$match": match},
        {"$group": {"_id": {"customer_id": "$customer_id", "entity_id": "$entity_id"},
                    "customer_name": {"$last": "$customer_name"},
                    "balance": {"$sum": "$amount"},
                    "last_at": {"$max": "$created_at"},
                    "entries": {"$sum": 1}}},
        {"$sort": {"last_at": -1}},
    ]
    rows: List[Dict[str, Any]] = []
    async for g in db.store_credit_ledger.aggregate(pipeline):
        bal = round(float(g.get("balance", 0) or 0), 2)
        if abs(bal) <= EPS:
            continue
        rows.append({
            "customer_id": g["_id"]["customer_id"],
            "entity_id": g["_id"].get("entity_id", ""),
            "customer_name": g.get("customer_name", ""),
            "balance": bal,
            "entries": g.get("entries", 0),
            "last_at": g.get("last_at"),
        })
    return rows


async def _id_baris(kind: str, ref_type: str, ref_id: str) -> str:
    """Id tetap baris per (jenis, rujukan), dipakai juga sebagai `_id`: dua tulisan bersamaan untuk rujukan yang sama
    berebut SATU kunci utama, jadi hanya satu baris yang lahir (tidak bergantung pada indeks tambahan). Baris lama yang sudah dibatalkan tidak menghalangi terbitan ulangnya."""
    batal = await db.store_credit_ledger.count_documents(
        {"type": kind, "ref_type": ref_type, "ref_id": ref_id, "status": "void"})
    return "scl_" + hashlib.sha256(f"{kind}|{ref_type}|{ref_id}|{batal}".encode()).hexdigest()[:24]


async def _append(*, customer_id: str, entity_id: str, kind: str, amount_signed: float,
                  ref_type: str, ref_id: str, ref_number: str = "", note: str = "",
                  actor: Any = None, je_id: str = "", customer_name: str = "",
                  sekali: bool = False, gl_status: str = "", id_tetap: str = "") -> Dict[str, Any]:
    """SATU pintu baris buku saldo kredit. Baris yang mengurangi saldo ditulis di bawah kunci pelanggan dan ditolak bila
    saldonya tidak cukup. `sekali=True`: satu baris per (jenis, rujukan) — yang kedua mengembalikan baris yang ada.
    `id_tetap` = id baris yang ditentukan pemanggil (penebusan: rujukannya boleh milik pemanggil lain, mis. retur)."""
    amount_signed = round(amount_signed, 2)
    if amount_signed < 0:
        async with kunci_saldo(customer_id, f"store_credit_{kind}", actor):
            avail = await balance(customer_id, entity_id)
            if -amount_signed > avail + EPS:
                raise HTTPException(status_code=400, detail=(
                    f"Saldo pelanggan tidak cukup (tersedia {rupiah(avail)}, dibutuhkan {rupiah(-amount_signed)})."))
            return await _sisip(customer_id, entity_id, kind, amount_signed, ref_type, ref_id, ref_number, note, actor,
                                je_id, customer_name, sekali, gl_status, id_tetap)
    return await _sisip(customer_id, entity_id, kind, amount_signed, ref_type, ref_id, ref_number, note, actor, je_id,
                        customer_name, sekali, gl_status)


async def _sisip(customer_id: str, entity_id: str, kind: str, amount_signed: float, ref_type: str, ref_id: str,
                 ref_number: str, note: str, actor: Any, je_id: str, customer_name: str, sekali: bool,
                 gl_status: str, id_tetap: str = "") -> Dict[str, Any]:
    cur = await balance(customer_id, entity_id)
    by = actor.get("name") if isinstance(actor, dict) else (str(actor) if actor else "system")
    sekali = sekali or bool(id_tetap)
    entry = {
        "id": id_tetap or (await _id_baris(kind, ref_type, ref_id) if sekali else new_id("scl")),
        "customer_id": customer_id,
        "customer_name": customer_name or "",
        "entity_id": entity_id or "",
        "type": kind,                      # issue | redeem | adjust
        "amount": amount_signed,
        "balance_after": round(cur + amount_signed, 2),
        "ref_type": ref_type,
        "ref_id": ref_id,
        "ref_number": ref_number,
        "note": note,
        "journal_entry_id": je_id,
        "status": "posted",
        "created_by": by,
        "created_at": now_iso(),
        **({"gl_status": gl_status} if gl_status else {}),
    }
    try:
        await db.store_credit_ledger.insert_one({**entry, **({"_id": entry["id"]} if sekali else {})})
    except DuplicateKeyError:
        ada = await db.store_credit_ledger.find_one({"id": entry["id"]}, {"_id": 0}) if sekali else None
        if not ada:
            raise
        return ada
    from services import customer_balance_service as _cbs   # CR-T2 — saldo kredit di saldo tersimpan (turunan)
    await _cbs.refresh_safe(customer_id, entity_id or None)
    return entry


# ─── Issue (terbit saat settle store_credit) ─────────────────────────────────
async def issue(*, customer_id: str, entity_id: str, amount: float, ref_type: str, ref_id: str,
                ref_number: str = "", note: str = "", actor: Any = None,
                je_id: str = "", customer_name: str = "") -> Optional[Dict[str, Any]]:
    """Terbitkan store credit. Idempotent per (type=issue, ref_type, ref_id).
    GL sisi kredit (Cr 2-1450) di-posting oleh post_sales_return — issue di sini hanya
    mencatat ledger saldo pelanggan (SSOT), me-refer JE bila ada."""
    amount = round(float(amount or 0), 2)
    if not customer_id or amount <= EPS:
        return None
    existing = await db.store_credit_ledger.find_one(
        {"type": "issue", "ref_type": ref_type, "ref_id": ref_id, "status": {"$ne": "void"}}, {"_id": 0})
    if existing:
        return existing
    return await _append(customer_id=customer_id, entity_id=entity_id, kind="issue",
                         amount_signed=amount, ref_type=ref_type, ref_id=ref_id,
                         ref_number=ref_number, note=note or "Terbit dari retur",
                         actor=actor, je_id=je_id, customer_name=customer_name, sekali=True)


# ─── Redeem (pakai saldo utk melunasi order AR) ──────────────────────────────
#: R18-a (pengendali, 26 Nov) — SATU-SATUNYA sumber penebusan yang dikecualikan dari pagar lapor bayar B3
#: (`ar_receipt_service.pagar_lapor_bayar`): saldo retur yang diterapkan OTOMATIS oleh layanan pengganti retur
#: (`return_replacement_service._apply_credit`) ke pesanan penggantinya. Nilainya milik pelanggan dari retur yang sudah
#: diputus lewat alurnya sendiri (QC + penyelesaian Store Credit), bukan klaim bayar sales yang perlu dicek Finance —
#: dulu pagar menolaknya diam-diam untuk pengganti CBD (pembuatnya Admin Sales, tanpa `payment_report.decide`). Rute
#: `POST /store-credit/redeem` tidak pernah meneruskan isian ini, jadi pemanggil lain tetap dipagari.
SUMBER_RETUR_PENGGANTI = "retur_pengganti"


def _aktor_dict(actor: Any) -> Dict[str, Any]:
    if isinstance(actor, dict):
        return actor
    return {"id": "", "name": str(actor or "system"), "role": ""}


async def redeem(*, customer_id: str, entity_id: Optional[str], amount: float,
                 allocations: Optional[List[Dict[str, Any]]] = None, note: str = "",
                 actor: Any = None, ref_type: str = "redemption", ref_id: str = "",
                 ref_number: str = "", sumber: str = "") -> Dict[str, Any]:
    """Pakai saldo kredit pelanggan untuk melunasi pesanan ber-piutang terbuka. `sumber` = `SUMBER_RETUR_PENGGANTI`
    hanya dari layanan pengganti retur (pengecualian pagar B3, R18-a); selain itu kosong.

    Sesudah penebusan sah (kunci pelanggan sudah dilepas): pesanan yang ditahan bayar diperiksa ulang
    (`ar_receipt_service.buka_tahan_bayar` → `pay_hold_service.clear_if_paid`, R5 / R18-a) — tahan dibuka bila bagian
    wajibnya kini terbayar, lepas otomatis HANYA bila Admin Sales sudah "Periksa & lepas" (R4). Kembalian memuat
    `released_order_ids`."""
    amount = round(float(amount or 0), 2)
    if amount <= EPS:
        raise HTTPException(status_code=400, detail="Jumlah pemakaian saldo pelanggan harus > 0")
    customer = await db.customers.find_one({"id": customer_id}, {"_id": 0})
    if not customer:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    entity_id = entity_id or customer.get("entity_id") or DEFAULT_ENTITY_ID
    try:  # CX-03 — periode diperiksa sebelum satu pun order dimutasi
        await gl_service.preflight_posting(entity_id, now_iso())
    except gl_service.ClosedPeriodError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    # KN-B06 — ledger append-only tidak bisa di-CAS, maka pelanggan DIKUNCI atomik selama
    # penukaran (klaim saga pada dokumen customer): dua penukaran bersamaan → yang kedua 409,
    # dan saldo diperiksa SETELAH kunci dipegang sehingga tak bisa negatif.
    # G1-F (UANG-01) — kunci yang sama dipakai semua pintu yang mengurangi saldo (`kunci_saldo`).
    async with kunci_saldo(customer_id, "store_credit_redeem", actor):
        # K1 — pemakaian sebelumnya yang prosesnya mati di tengah: isi sama = ulangannya → langkah yang kurang saja.
        terhenti = await _yang_terhenti(customer_id, entity_id, amount, allocations)
        hasil = await _tuntaskan_tebus(terhenti, actor) if terhenti else await _redeem_locked(
            customer_id=customer_id, entity_id=entity_id, amount=amount, allocations=allocations, note=note, actor=actor,
            ref_type=ref_type, ref_id=ref_id, ref_number=ref_number, customer=customer, sumber=sumber)
    from services import ar_receipt_service as _ars
    hasil["released_order_ids"] = await _ars.buka_tahan_bayar(
        [a.get("order_id") for a in hasil.get("allocations") or []], _aktor_dict(actor),
        f"saldo pelanggan {hasil.get('number', '')}".strip())
    return hasil


async def _redeem_locked(*, customer_id: str, entity_id: Optional[str], amount: float,
                         allocations: Optional[List[Dict[str, Any]]], note: str, actor: Any,
                         ref_type: str, ref_id: str, ref_number: str,
                         customer: Dict[str, Any], sumber: str = "") -> Dict[str, Any]:
    avail = await balance(customer_id, entity_id)
    if amount > avail + EPS:
        raise HTTPException(status_code=400, detail=f"Saldo pelanggan tidak cukup (tersedia {rupiah(avail)})")
    redemption_id = new_id("scr")
    number = await next_doc_number("store_credit_redemptions", "number", "SCR-", entity_id=entity_id)
    now = now_iso()

    from services import ar_allocation_service as _aas   # PK-19 — satu fungsi alokasi
    applied: List[Dict[str, Any]] = []
    remaining = amount
    if allocations:
        # CX-02 — validasi SEMUA tujuan (pelanggan & badan usaha sama) sebelum satu pun order dimutasi
        # CX-01 — normalisasi: gabung order sama, nominal wajib > 0, Σ alokasi == amount diminta.
        merged: Dict[str, float] = {}
        for a in allocations:
            amt = round(float(a.get("amount", 0) or 0), 2)
            if amt <= 0:
                raise HTTPException(status_code=400, detail="Nominal alokasi saldo pelanggan harus > 0")
            oid = a.get("order_id") or ""
            merged[oid] = round(merged.get(oid, 0.0) + amt, 2)
        alloc_total = round(sum(merged.values()), 2)
        if abs(alloc_total - amount) > EPS:
            raise HTTPException(status_code=400, detail=(
                f"Σ alokasi {rupiah(alloc_total)} harus sama dengan nominal penebusan {rupiah(amount)}"))
        # PK-19 — satu pemeriksa alokasi (pelanggan, PT, status pesanan, sisa tagihan, pesanan tunai tanpa piutang).
        planned = [(oid, amt) for oid, amt in merged.items()]
        await _aas.validate_targets("saldo_kredit", [{"order_id": oid, "amount": amt} for oid, amt in planned],
                                    customer_id=customer_id, entity_id=entity_id or "")
    else:
        planned = []
        for oo in await list_open_orders(customer_id, entity_id=entity_id,
                                         kecuali_diajukan_batal=True):   # G2-A I-2 — FIFO melewati diajukan batal
            if remaining <= EPS:
                break
            take = round(min(remaining, oo["outstanding"]), 2)
            if take <= EPS:
                continue
            planned.append((oo["order_id"], take))
            remaining = round(remaining - take, 2)
    # LB-T4 (B3, R11) — saldo kredit ke pesanan yang ditahan bayar hanya oleh pemegang `payment_report.decide`
    # (409 SEBELUM pesanan pertama dimutasi; kunci pelanggan dilepas `finally` pemanggil).
    from services import ar_receipt_service as _ars_b3
    try:
        await _ars_b3.pagar_lapor_bayar(actor, [oid for oid, _amt in planned])
    except HTTPException as exc:
        # G2-A perbaikan putaran 1 (M-5) — pengecualian R18-a HANYA untuk pagar B3; penolakan lain (mis. pesanan
        # sedang diajukan batal, `so_cancel_service.pagar_uang`) tetap berlaku untuk saldo retur pengganti.
        if sumber != SUMBER_RETUR_PENGGANTI or exc.detail != _ars_b3.PESAN_PAKAI_LAPOR_BAYAR:
            raise
        # R18-a — saldo retur yang diterapkan otomatis ke pesanan pengganti: pagar dilewati, tercatat di jejak audit.
        from dependencies import audit
        for oid, amt in planned:
            await audit(_aktor_dict(actor).get("name", "") or "system", "store_credit_b3_exempt", "sales_order", oid,
                        {"sumber": sumber, "amount": amt, "ref_type": ref_type, "ref_id": ref_id,
                         "ref_number": ref_number, "customer_id": customer_id})
    if not planned:
        raise HTTPException(status_code=400,
                            detail="Tidak ada pesanan berpiutang yang bisa dipotong saldo pelanggan")
    # K1 — NIAT ditulis sebelum pesanan pertama berkurang (`status: pending`): proses yang mati di tengah meninggalkan
    # jejak yang tampil di Posting Gagal, dan mengulangnya melanjutkan pemakaian ini, bukan membuat yang kedua.
    doc = {
        "id": redemption_id,
        "number": number,
        "customer_id": customer_id,
        "customer_name": customer.get("name", ""),
        "entity_id": entity_id,
        "requested_amount": amount,
        "applied_amount": 0.0,
        "unapplied_amount": amount,
        "planned": [{"order_id": oid, "amount": amt} for oid, amt in planned],
        "chosen_orders": bool(allocations),   # pesanan dipilih pengguna (bukan urutan tertua)
        "allocations": [{"order_id": oid, "applied": 0.0} for oid, _amt in planned],   # nilainya diisi saat tuntas
        "note": note,
        "ref_type": ref_type or "redemption",
        "ref_id": ref_id or redemption_id,
        "ref_number": ref_number or number,
        "status": "pending",
        "gl_status": "pending",
        "created_by": _actor_name(actor),
        "created_at": now,
        "updated_at": now,
    }
    await db.store_credit_redemptions.insert_one(dict(doc))
    return await _tuntaskan_tebus(doc, actor)


async def _yang_terhenti(customer_id: str, entity_id: str, amount: float,
                         allocations: Optional[List[Dict[str, Any]]]) -> Optional[Dict[str, Any]]:
    """Pemakaian saldo pelanggan ini yang belum tuntas (dibaca di bawah kunci pelanggan, jadi prosesnya sudah mati). Isi
    sama dengan permintaan ini → dokumennya, untuk dilanjutkan. Isi lain → 409: selesaikan dulu di Posting Gagal."""
    doc = await db.store_credit_redemptions.find_one(
        {"customer_id": customer_id, "entity_id": entity_id, "status": "pending"}, {"_id": 0})
    if not doc:
        return None
    minta: Dict[str, float] = {}
    for a in allocations or []:
        oid = a.get("order_id") or ""
        minta[oid] = round(minta.get(oid, 0.0) + float(a.get("amount") or 0), 2)
    rencana = {p["order_id"]: p["amount"] for p in doc.get("planned") or []} if doc.get("chosen_orders") else {}
    if abs(float(doc.get("requested_amount") or 0) - amount) <= EPS and minta == rencana:
        return doc
    raise HTTPException(status_code=409, detail=(
        f"Pemakaian saldo pelanggan {doc.get('number', '')} sebesar {rupiah(doc.get('requested_amount') or 0)} untuk pelanggan "
        "ini terhenti di tengah. Lanjutkan dulu di Keuangan › Posting Gagal, lalu ulangi yang ini."))


async def lanjutkan_tebus(redemption_id: str, actor: Any = None) -> Dict[str, Any]:
    """Posting Gagal (`store_credit_redeem`) — tuntaskan pemakaian saldo yang terhenti, di bawah kunci pelanggan."""
    red = await db.store_credit_redemptions.find_one({"id": redemption_id}, {"_id": 0}) or {}
    async with kunci_saldo(red.get("customer_id", ""), "store_credit_redeem", actor):
        red = await db.store_credit_redemptions.find_one({"id": redemption_id}, {"_id": 0}) or {}
        if red.get("status") not in ("pending", "posted"):
            return safe_doc(red)
        hasil = await _tuntaskan_tebus(red, actor) if red["status"] == "pending" else safe_doc(red)
    from services import ar_receipt_service as _ars
    await _ars.buka_tahan_bayar([a.get("order_id") for a in hasil.get("allocations") or []], _aktor_dict(actor),
                                f"saldo pelanggan {hasil.get('number', '')}".strip())
    return hasil


async def _tuntaskan_tebus(doc: Dict[str, Any], actor: Any) -> Dict[str, Any]:
    """Langkah pemakaian saldo sesudah niatnya tertulis; tiap langkah ber-id tetap dari id pemakaiannya, jadi diulang =
    hanya yang kurang: alokasi pesanan → jurnal → baris buku saldo → dokumen `posted`."""
    from services import ar_allocation_service as _aas
    redemption_id, number, now = doc["id"], doc["number"], doc["created_at"]
    customer_id, entity_id = doc["customer_id"], doc.get("entity_id") or ""
    applied: List[Dict[str, Any]] = []

    async def urungkan() -> None:
        """Belum pernah sah: baris pesanannya dicabut dan niatnya dihapus (tidak ada pemakaian setengah jadi)."""
        await _aas.remove_unborn(redemption_id)
        await db.store_credit_redemptions.delete_one({"id": redemption_id, "status": "pending"})

    berjurnal = await gl_service._already_posted("store_credit_redeem", redemption_id)   # lanjutan sesudah jurnalnya terbit
    id_baris = "scl_" + hashlib.sha256(f"redeem|{redemption_id}".encode()).hexdigest()[:24]
    entry = await db.store_credit_ledger.find_one({"id": id_baris}, {"_id": 0})
    if not entry:   # saldonya bisa terpakai pintu lain selama pemakaian ini terhenti
        perlu = round(sum(float(p["amount"]) for p in doc.get("planned") or []), 2)
        avail = await balance(customer_id, entity_id)
        if perlu > avail + EPS:
            if not berjurnal:
                await urungkan()
            raise HTTPException(status_code=409 if berjurnal else 400, detail=(
                f"Saldo pelanggan tinggal {rupiah(avail)}, kurang untuk menuntaskan pemakaian {number} ({rupiah(perlu)}). "
                + ("Tambah dulu saldonya, lalu ulangi." if berjurnal else "Pemakaian itu dibatalkan; tagihannya kembali "
                   "seperti semula.")))

    for i, p in enumerate(doc.get("planned") or []):
        try:
            applied.append(await _aas.allocate(
                kind="saldo_kredit", order_id=p["order_id"], amount=p["amount"], source_id=redemption_id,
                source_number=number, customer_id=customer_id, entity_id=entity_id, date=now, actor=actor,
                method="store_credit", seq=str(i)))
        except HTTPException:
            if not berjurnal:
                await urungkan()
            raise

    applied_total = round(sum(a["applied"] for a in applied), 2)
    label = f"{number} — {doc.get('customer_name', '')}"
    adv_orders: List[str] = []
    # CX-03 — jurnal gagal → alokasi AR yang sudah ditulis DIKOMPENSASI (tidak ada AR terbayar tanpa
    # kredit terpotong), lalu galat dilempar; retry memakai saldo yang masih utuh secara konsisten.
    try:
        # KEB-PDPT (gate INV-BAL-02, 18 Nov) — pesanan yang pendapatannya belum lahir (belum dikirim): bagian itu uang
        # muka (Cr 2-1400, baris bayar `gl_bucket=advance`, direklas saat surat jalan) — aturan sama dengan kwitansi kas
        # (`gl_service._receipt_lines`). Dulu selalu Cr 1-1200 → piutang buku besar minus untuk pesanan belum terkirim.
        advance = 0.0
        for a in applied:
            oid, amt_al = a.get("order_id"), round(float(a.get("applied") or 0), 2)
            if oid and amt_al > EPS and \
                    amt_al > (await gl_service.order_ar_room(oid, exclude_receipt_id=redemption_id)) + EPS:
                advance = round(advance + amt_al, 2)
                adv_orders.append(oid)
                await gl_service.tag_advance_payment(oid, redemption_id)
        await gl_service.post_durable(
            "store_credit_redemptions", redemption_id,
            lambda: gl_service.post_store_credit_redemption(
                redemption_id=redemption_id, entity_id=entity_id, amount=applied_total,
                customer_label=label, date=now, advance=advance, customer_id=customer_id),   # G6-D — ID pihak jurnal
            source_type="store_credit_redeem", source_id=redemption_id, raise_on_fail=True)
    except Exception as exc:
        if await gl_service._already_posted("store_credit_redeem", redemption_id):   # jurnalnya hidup: jangan diurungkan
            raise HTTPException(status_code=409, detail=f"Pemakaian saldo pelanggan {number} belum tuntas: {exc}. Ulangi dari "
                                                        "Keuangan › Posting Gagal.") from exc
        await urungkan()   # PK-19 — penebusan tidak pernah sah → barisnya dicabut
        raise HTTPException(status_code=409, detail=f"Jurnal saldo pelanggan gagal, penebusan dibatalkan: {exc}")
    je = await db.journal_entries.find_one({"source_type": "store_credit_redeem", "source_id": redemption_id,
                                            "status": {"$ne": "void"}}, {"_id": 0, "id": 1}) or {}

    entry = entry or await _append(
        customer_id=customer_id, entity_id=entity_id, kind="redeem", amount_signed=-applied_total,
        ref_type=doc.get("ref_type") or "redemption", ref_id=doc.get("ref_id") or redemption_id,
        ref_number=doc.get("ref_number") or number, note=doc.get("note") or "Pemakaian saldo pelanggan",
        actor=actor, je_id=je.get("id", ""), customer_name=doc.get("customer_name", ""), id_tetap=id_baris)

    await db.store_credit_redemptions.update_one({"id": redemption_id}, {"$set": {
        "applied_amount": applied_total,
        "unapplied_amount": round(float(doc.get("requested_amount") or 0) - applied_total, 2),
        "allocations": applied,
        "journal_entry_id": je.get("id", ""),
        "ledger_entry_id": entry["id"],
        "balance_after": entry["balance_after"],
        "status": "posted",
        "gl_status": "posted",
        "updated_at": now_iso(),
    }})
    # Pesanan yang SUDAH sebagian berpendapatan: porsi uang muka yang piutangnya sudah lahir direklas ke piutang
    # sekarang (Dr 2-1400 / Cr 1-1200), bukan menunggu surat jalan berikutnya — pola kwitansi kas (`_post_cash_transaction`
    # sesudah `_receipt_lines`). Pesanan belum dikirim: tidak ada yang direklas. Gagal reklas tidak membatalkan
    # penebusan (penandanya di `reclass_gl_status`; surat jalan berikutnya menghitung ulang selisih reklasnya).
    for oid in dict.fromkeys(adv_orders):
        fresh = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
        if fresh:
            await gl_service.post_durable(
                "store_credit_redemptions", redemption_id,
                lambda fresh=fresh: gl_service.post_advance_reclass(fresh),
                source_type="advance_reclass", source_id=oid, field="reclass_gl_status")
    return safe_doc(await db.store_credit_redemptions.find_one({"id": redemption_id}, {"_id": 0}) or doc)


# ─── Adjust (koreksi manual admin) ───────────────────────────────────────────
def _id_penyesuaian(customer_id: str, entity_id: str, kunci: str) -> str:
    """Kunci kirim ulang yang sama → id penyesuaian yang sama: kirim ulang meneruskan, tidak membuat yang kedua."""
    if not kunci:
        return new_id("sca")
    return "sca_" + hashlib.sha256(f"{customer_id}|{entity_id}|{kunci}".encode()).hexdigest()[:24]


async def adjust(*, customer_id: str, entity_id: Optional[str], amount_signed: float,
                 note: str = "", actor: Any = None, kunci: str = "") -> Dict[str, Any]:
    """Tambah/kurangi saldo dengan tangan. Urutan `02_STANDAR.md` §1: periksa → baris buku (`gl_status: pending`) → jurnal
    lewat pintu tahan-gagal. Jurnal gagal → barisnya tetap tercatat dan tampil di Posting Gagal; diulang = jurnal yang
    kurang saja. Seluruhnya di bawah kunci pelanggan (UANG-01)."""
    amt = round(float(amount_signed or 0), 2)
    if abs(amt) <= EPS:
        raise HTTPException(status_code=400, detail="Nilai penyesuaian harus != 0")
    customer = await db.customers.find_one({"id": customer_id}, {"_id": 0})
    if not customer:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    entity_id = entity_id or customer.get("entity_id") or DEFAULT_ENTITY_ID
    # PK-37 (K-03) — PERIKSA periode buku hari ini sebelum jurnal & buku saldo kredit ditulis.
    from services.book_date import periksa_periode_dokumen_409
    await periksa_periode_dokumen_409(entity_id, None, jenis="saldo pelanggan")
    try:   # akun nonaktif / belum terpasang ditolak di sini, sebelum satu baris pun ditulis
        await gl_service.preflight_entry(
            lines=gl_service.baris_penyesuaian_saldo_kredit(amt, customer.get("name", "")), entity_id=entity_id,
            date=now_iso(), source_type="store_credit_adjust")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    adjust_id = _id_penyesuaian(customer_id, entity_id, kunci)
    async with kunci_saldo(customer_id, "store_credit_adjust", actor):
        entry = await db.store_credit_ledger.find_one({"type": "adjust", "ref_type": "adjust", "ref_id": adjust_id},
                                                      {"_id": 0}) if kunci else None
        if entry and round(float(entry.get("amount") or 0), 2) != amt:
            raise HTTPException(status_code=409, detail="Penyesuaian ini sudah tercatat dengan nilai lain. Muat ulang "
                                                        "riwayat saldonya lalu buat penyesuaian baru.")
        if not entry:
            if amt < 0:
                avail = await balance(customer_id, entity_id)
                if -amt > avail + EPS:
                    raise HTTPException(status_code=400,
                                        detail=f"Saldo tidak cukup untuk dikurangi (tersedia {rupiah(avail)})")
            entry = await _append(
                customer_id=customer_id, entity_id=entity_id, kind="adjust", amount_signed=amt,
                ref_type="adjust", ref_id=adjust_id, ref_number="", note=note or "Penyesuaian manual",
                actor=actor, customer_name=customer.get("name", ""), sekali=True, gl_status="pending")
        await _jurnal_penyesuaian(entry)
    return safe_doc(await db.store_credit_ledger.find_one({"id": entry["id"]}, {"_id": 0}) or entry)


async def _jurnal_penyesuaian(entry: Dict[str, Any], *, raise_on_fail: bool = False) -> Dict[str, Any]:
    """Jurnal satu baris penyesuaian (`adjust`) atau pembatalannya (`reversal`), hasilnya ditulis ke `gl_status` baris."""
    if entry.get("type") == "adjust":
        adjust_id, amt = entry.get("ref_id", ""), round(float(entry.get("amount") or 0), 2)
        label = f"{entry.get('customer_name', '')} ({'+' if amt > 0 else ''}{amt:,.0f})"
        return await gl_service.post_durable(
            "store_credit_ledger", entry["id"],
            lambda: gl_service.post_store_credit_adjust(
                adjust_id=adjust_id, entity_id=entry.get("entity_id", ""), amount_signed=amt, customer_label=label,
                date=entry.get("created_at", ""), customer_id=entry.get("customer_id", "")),   # G6-D — ID pihak jurnal
            source_type="store_credit_adjust", source_id=adjust_id, raise_on_fail=raise_on_fail)
    asal = await db.store_credit_ledger.find_one({"id": entry.get("ref_id", "")}, {"_id": 0}) or {}
    adjust_id = asal.get("ref_id", "")
    return await gl_service.post_durable(
        "store_credit_ledger", entry["id"],
        lambda: gl_service.reverse_document(
            "store_credit_adjust", adjust_id, reason=entry.get("note") or "Pembatalan penyesuaian saldo pelanggan",
            actor_name=entry.get("created_by") or "system"),
        source_type=gl_service.jenis_pembalik("store_credit_adjust"), source_id=adjust_id, raise_on_fail=raise_on_fail)


async def ulang_jurnal(entry_id: str, actor: Any = None) -> None:
    """Panel Posting Gagal — terbitkan jurnal penyesuaian (atau pembatalannya) yang belum ada; tidak pernah dua kali."""
    e = await db.store_credit_ledger.find_one({"id": entry_id}, {"_id": 0})
    if not e:
        raise RuntimeError("Baris saldo pelanggan tidak ditemukan.")
    async with kunci_saldo(e.get("customer_id", ""), "store_credit_repost", actor):
        await _jurnal_penyesuaian(e, raise_on_fail=True)


# ─── Backfill (jaring pengaman: CN store_credit lama tanpa entri ledger) ─────
async def backfill_from_credit_notes() -> int:
    """Idempotent — buat entri ledger `issue` untuk CN store_credit yang GL-nya SUDAH
    mengkredit 2-1450 tetapi belum punya entri ledger (mis. issue() gagal setelah CN posted).
    Menjaga GL 2-1450 selaras ledger BY CONSTRUCTION (tanpa mengubah GL sama sekali).
    CN store_credit lama yang dulu mengkredit Piutang (pra-R5.2) sengaja DILEWATI —
    tak membuat ledger tanpa GL padanannya (hindari drift)."""
    from services.gl_mapping_service import known_codes
    created = 0
    async for cn in db.credit_notes.find({"settlement": "store_credit"}, {"_id": 0}):
        amt = round(float(cn.get("gross_amount", 0) or 0), 2)
        if amt <= EPS or not cn.get("customer_id"):
            continue
        exists = await db.store_credit_ledger.find_one(
            {"type": "issue", "ref_type": "sales_return", "ref_id": cn.get("return_id"),
             "status": {"$ne": "void"}}, {"_id": 0, "id": 1})
        if exists:
            continue
        je = await db.journal_entries.find_one(
            {"source_type": "sales_return", "source_id": cn.get("return_id"), "status": {"$ne": "void"}},
            {"_id": 0, "lines": 1, "entity_id": 1})
        cr_sc = 0.0
        if je:   # G1-F (SSOT-11) — akun saldo kredit PT itu menurut Pemetaan Akun (bawaan + pemetaan + riwayat)
            kode = set(await known_codes("retur.store_credit", je.get("entity_id") or cn.get("entity_id") or None))
            cr_sc = round(sum(float(l.get("credit", 0) or 0)
                              for l in je.get("lines", []) if l.get("account_code") in kode), 2)
        if cr_sc <= EPS:
            continue  # CN lama tanpa GL saldo kredit → lewati (tak buat ledger tanpa padanan GL)
        await issue(customer_id=cn["customer_id"], entity_id=cn.get("entity_id", ""),
                    amount=amt, ref_type="sales_return", ref_id=cn.get("return_id"),
                    ref_number=cn.get("number", ""), note="Disusulkan dari Nota Kredit",
                    je_id=cn.get("journal_entry_id", ""), customer_name=cn.get("customer_name", ""))
        created += 1
    return created


# ─── R5.4 Reversals / Koreksi ────────────────────────────────────────────────
def _actor_name(actor: Any) -> str:
    return actor.get("name") if isinstance(actor, dict) else (str(actor) if actor else "system")


async def _pembalik_sekali(**kw: Any) -> Dict[str, Any]:
    """Baris pembatalan sekali per rujukan, termasuk terhadap baris lama yang id-nya belum tetap."""
    ada = await db.store_credit_ledger.find_one(
        {"type": kw["kind"], "ref_type": kw["ref_type"], "ref_id": kw["ref_id"], "status": {"$ne": "void"}}, {"_id": 0})
    return ada or await _append(**kw, sekali=True)


async def reverse_redemption(redemption_id: str, *, reason: str = "",
                             actor: Any = None) -> Dict[str, Any]:
    """Batalkan pemakaian (redeem) store credit: kembalikan outstanding order, balik GL redeem
    (Dr Piutang / Cr 2-1450), dan tambahkan kembali saldo ledger. Append-only & idempotent.
    G1-F (UANG-01) — di bawah kunci pelanggan: dua pembatalan bersamaan tidak mengembalikan saldo dua kali."""
    red = await db.store_credit_redemptions.find_one({"id": redemption_id}, {"_id": 0})
    if not red:
        raise HTTPException(status_code=404, detail="Data pemakaian saldo pelanggan tidak ditemukan")
    async with kunci_saldo(red.get("customer_id", ""), "store_credit_redeem_reverse", actor):
        return await _reverse_redemption_locked(redemption_id, reason, actor)


async def _reverse_redemption_locked(redemption_id: str, reason: str, actor: Any) -> Dict[str, Any]:
    red = await db.store_credit_redemptions.find_one({"id": redemption_id}, {"_id": 0}) or {}   # dibaca lagi di bawah kunci
    if red.get("status") == "void":
        return safe_doc(red)   # idempotent
    if red.get("status") == "pending":   # K1 — belum tuntas: dilanjutkan dulu, baru bisa dibatalkan utuh
        raise HTTPException(status_code=409, detail=(
            f"Pemakaian saldo pelanggan {red.get('number', '')} terhenti di tengah. Lanjutkan dulu di Keuangan › Posting Gagal, "
            "lalu batalkan."))

    applied_total = round(float(red.get("applied_amount", 0) or 0), 2)
    # Uang muka (pesanan belum berpendapatan saat ditebus) per pesanan — dibaca SEBELUM baris dibalik
    # (pola `posting_registry.post_receipt_void`).
    uang_muka: Dict[str, float] = {}
    for oid in dict.fromkeys(a.get("order_id") for a in red.get("allocations") or [] if a.get("order_id")):
        o = await db.sales_orders.find_one({"id": oid}, {"_id": 0, "payments": 1}) or {}
        adv = round(sum(float(p.get("amount") or 0) for p in o.get("payments") or []
                        if p.get("receipt_id") == redemption_id and p.get("gl_bucket") == gl_service.ADVANCE_BUCKET
                        and float(p.get("amount") or 0) > 0 and not p.get("reverses")), 2)
        if adv > EPS:
            uang_muka[oid] = adv
    # 1) Kembalikan outstanding tiap order yang sempat dilunasi via redemption ini. PK-19 (SL-06) — baris DIBALIK
    #    (baris pembalik bertanggal hari ini), tidak dihapus; periode lalu tidak berubah mundur.
    from services import ar_allocation_service as _aas
    await _aas.reverse(source_id=redemption_id, date=now_iso(), actor=_actor_name(actor),
                       reason=reason or "Pembatalan pemakaian saldo pelanggan")

    # 2) Balik GL redeem (Dr 1-1200 / Dr 2-1400 uang muka / Cr 2-1450) — idempotent. Uang muka yang SUDAH direklas ke
    #    piutang saat surat jalan dikembalikan dulu ke piutang (Dr 1-1200 / Cr 2-1400), sama dengan batal kwitansi.
    for oid, adv in uang_muka.items():
        o = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
        if o:
            await gl_service.post_durable(
                "store_credit_redemptions", redemption_id,
                lambda o=o, adv=adv: gl_service.post_advance_reclass_reversal(
                    o, redemption_id, adv, label=f"batal {red.get('number', '')}"),
                source_type="advance_reclass_reversal", source_id=f"{oid}:{redemption_id}",
                field="reclass_void_gl_status", raise_on_fail=True)
    balik = await gl_service.post_durable(
        "store_credit_redemptions", redemption_id,
        lambda: gl_service.reverse_document("store_credit_redeem", redemption_id,
                                            reason=reason or "Pembatalan pemakaian saldo pelanggan",
                                            actor_name=_actor_name(actor)),
        source_type=gl_service.jenis_pembalik("store_credit_redeem"), source_id=redemption_id,
        field="void_gl_status", raise_on_fail=True)
    # G6-C — piutang yang terbuka lagi ditutup dulu oleh uang muka lain pesanan itu yang masih menunggu
    for oid in dict.fromkeys(a.get("order_id") for a in red.get("allocations") or [] if a.get("order_id")):
        await gl_service.seimbangkan_uang_muka(oid)

    # 3) Tambahkan kembali saldo ledger (entri reversal +applied).
    entry = None
    if applied_total > EPS:
        entry = await _pembalik_sekali(
            customer_id=red["customer_id"], entity_id=red.get("entity_id", ""), kind="reversal",
            amount_signed=applied_total, ref_type="redemption_reversal", ref_id=redemption_id,
            ref_number=red.get("number", ""), note=reason or "Pembatalan pemakaian saldo pelanggan",
            actor=actor, je_id=balik["journal_entry_id"], customer_name=red.get("customer_name", ""))

    # 4) Tandai redemption + entri redeem asal sebagai dibatalkan (audit trail utuh).
    now = now_iso()
    await db.store_credit_redemptions.update_one(
        {"id": redemption_id, "status": {"$ne": "void"}},
        {"$set": {"status": "void", "reversed": True, "reversed_by": _actor_name(actor),
                  "reversed_at": now, "reversal_reason": reason,
                  "reversal_ledger_entry_id": (entry or {}).get("id", ""), "updated_at": now}})
    await db.store_credit_ledger.update_many(
        {"type": "redeem", "ref_id": redemption_id, "status": {"$ne": "void"}},
        {"$set": {"reversed": True, "reversed_at": now, "reversal_reason": reason,
                  "updated_at": now}})
    return safe_doc(await db.store_credit_redemptions.find_one({"id": redemption_id}, {"_id": 0}))


async def reverse_adjust(entry_id: str, *, reason: str = "", actor: Any = None) -> Dict[str, Any]:
    """Batalkan penyesuaian manual (adjust) store credit: entri ledger lawan + balik GL adjust.
    Guard: pembatalan tak boleh membuat saldo negatif (mis. saldo sudah dipakai). Idempotent.
    G1-F (UANG-01) — di bawah kunci pelanggan; baris pembatalannya ber-id tetap (paling banyak satu)."""
    e = await db.store_credit_ledger.find_one({"id": entry_id}, {"_id": 0})
    if not e:
        raise HTTPException(status_code=404, detail="Baris saldo pelanggan tidak ditemukan")
    if e.get("type") != "adjust":
        raise HTTPException(status_code=400, detail="Hanya entri penyesuaian (adjust) yang didukung di sini")
    async with kunci_saldo(e["customer_id"], "store_credit_adjust_reverse", actor):
        return await _reverse_adjust_locked(entry_id, reason, actor)


async def _reverse_adjust_locked(entry_id: str, reason: str, actor: Any) -> Dict[str, Any]:
    e = await db.store_credit_ledger.find_one({"id": entry_id}, {"_id": 0}) or {}   # dibaca lagi di bawah kunci
    if e.get("status") == "void" or e.get("reversed"):
        return safe_doc(e)   # idempotent
    if e.get("gl_status") in ("pending", "failed"):
        raise HTTPException(status_code=409, detail="Jurnal penyesuaian ini belum terbit. Selesaikan dulu di Posting "
                                                    "Gagal, lalu batalkan penyesuaiannya.")
    from services.book_date import periksa_periode_dokumen_409
    await periksa_periode_dokumen_409(e.get("entity_id", ""), None, jenis="saldo pelanggan")

    amt = round(float(e.get("amount", 0) or 0), 2)      # bertanda
    customer_id = e["customer_id"]
    entity_id = e.get("entity_id", "")
    rev_entry = await db.store_credit_ledger.find_one(
        {"type": "reversal", "ref_type": "adjust_reversal", "ref_id": entry_id, "status": {"$ne": "void"}}, {"_id": 0})
    if not rev_entry:
        # Guard saldo: setelah balik (−amt) saldo tak boleh < 0.
        cur = await balance(customer_id, entity_id)
        if round(cur - amt, 2) < -EPS:
            raise HTTPException(
                status_code=400,
                detail=(f"Tidak bisa membatalkan penyesuaian — saldo akan negatif "
                        f"(tersedia {rupiah(cur)}, perlu {rupiah(amt)}). Kemungkinan saldo sudah dipakai."))
        rev_entry = await _append(
            customer_id=customer_id, entity_id=entity_id, kind="reversal", amount_signed=-amt,
            ref_type="adjust_reversal", ref_id=entry_id, ref_number=e.get("ref_number", ""),
            note=reason or "Pembatalan penyesuaian saldo pelanggan", actor=actor,
            customer_name=e.get("customer_name", ""), sekali=True, gl_status="pending")
    await _jurnal_penyesuaian(rev_entry)
    now = now_iso()
    await db.store_credit_ledger.update_one(
        {"id": entry_id},
        {"$set": {"reversed": True, "reversed_at": now, "reversal_reason": reason,
                  "reversal_entry_id": rev_entry.get("id", ""), "updated_at": now}})
    return safe_doc(await db.store_credit_ledger.find_one({"id": rev_entry["id"]}, {"_id": 0}) or rev_entry)


async def void_issue_entry(*, return_id: str, reason: str = "", actor: Any = None) -> int:
    """Void entri ledger `issue` yang terbit dari sebuah sales_return (dipakai saat retur di-reversal).
    GL 2-1450 dibalik oleh reversal sales_return itu sendiri → ledger cukup di-void agar selaras.
    Return jumlah entri yang di-void (idempotent)."""
    now = now_iso()
    res = await db.store_credit_ledger.update_many(
        {"type": "issue", "ref_type": "sales_return", "ref_id": return_id, "status": {"$ne": "void"}},
        {"$set": {"status": "void", "reversed": True, "reversed_at": now,
                  "reversal_reason": reason or "Reversal retur sumber",
                  "reversed_by": _actor_name(actor), "updated_at": now}})
    return res.modified_count


async def issued_from_return(*ref_ids: str) -> Dict[str, Any]:
    """Saldo yang terbit dari sebuah retur, untuk pemeriksaan sebelum dibalik: `issued` = jumlah semua terbitannya. Retur per
    roll punya satu terbitan per penyelesaian (`ref_ids`); sisanya dibandingkan dengan jumlahnya, per pelanggan dan PT.
    `fully_available` = belum ada yang dipakai."""
    terbit = [e async for e in db.store_credit_ledger.find(
        {"type": "issue", "ref_type": "sales_return", "ref_id": {"$in": list(ref_ids)}, "status": {"$ne": "void"}}, {"_id": 0})]
    if not terbit:
        return {"has_issue": False, "issued": 0.0, "balance": 0.0, "fully_available": True}
    per: Dict[tuple, float] = {}
    for e in terbit:
        milik = (e["customer_id"], e.get("entity_id", ""))
        per[milik] = round(per.get(milik, 0.0) + float(e.get("amount", 0) or 0), 2)
    sisa = {milik: await balance(*milik) for milik in per}
    return {"has_issue": True, "issued": round(sum(per.values()), 2), "balance": round(sum(sisa.values()), 2),
            "fully_available": all(sisa[k] + EPS >= v for k, v in per.items()), "entry_id": terbit[0].get("id", "")}


def pesan_terpakai(info: Dict[str, Any]) -> str:
    """Penolakan bila saldo terbitan (`issued_from_return`) sudah dipakai; kosong bila masih utuh."""
    if not info.get("has_issue") or info.get("fully_available"):
        return ""
    return (f"Saldo pelanggan dari retur ini sudah dipakai sebagian (saldo {rupiah(info.get('balance', 0))} dari "
            f"{rupiah(info.get('issued', 0))} yang diberikan), misalnya untuk pesanan pengganti. Batalkan pemakaiannya lebih dulu.")


async def get_entry(entry_id: str) -> Optional[Dict[str, Any]]:
    """Satu baris ledger (dipakai router untuk memeriksa kepemilikan badan usaha)."""
    return await db.store_credit_ledger.find_one({"id": entry_id}, {"_id": 0})


async def reverse_ledger_entry(entry_id: str, *, reason: str = "", actor: Any = None) -> Dict[str, Any]:
    """Dispatcher reversal dari 1 baris ledger (dipakai tombol UI 'Batalkan')."""
    e = await db.store_credit_ledger.find_one({"id": entry_id}, {"_id": 0})
    if not e:
        raise HTTPException(status_code=404, detail="Baris saldo pelanggan tidak ditemukan")
    if e.get("status") == "void" or e.get("reversed"):
        raise HTTPException(status_code=400, detail="Entri sudah dibatalkan/di-reversal")
    t = e.get("type")
    if t == "adjust":
        return await reverse_adjust(entry_id, reason=reason, actor=actor)
    if t == "redeem":
        return await reverse_redemption(e.get("ref_id", ""), reason=reason, actor=actor)
    if t == "issue":
        raise HTTPException(
            status_code=400,
            detail="Saldo pelanggan ini terbit dari retur. Batalkan lewat Pembalikan di returnya.")
    raise HTTPException(status_code=400, detail=f"Jenis entri '{t}' tidak dapat dibalik.")
