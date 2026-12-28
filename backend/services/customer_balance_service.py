"""CR-T2 (CR-09; `02` D2) — SALDO PIUTANG TERSIMPAN per (pelanggan, PT): koleksi `customer_balances` (awalan `cbl_`).

Angka TURUNAN: selalu hitung ulang penuh satu pasangan dari dokumen (`compute`), tidak pernah ditambah-kurang selisih.
Pembangun ulang: `rebuild_all` (+ `POST /api/ar/balances/rebuild`). Invarian: INV-BAL-01 (isi tersimpan = hasil hitung
ulang) dan INV-BAL-02 (Σ piutang terkirim per PT = saldo akun piutang; selisih yang terjelaskan disebut sebabnya) di
`scripts/verify_data_integrity.py` lapisan `balance`.

Rumus (per pesanan hidup pasangan itu; uang dalam sen bulat `02` D5, tanggal WIB `02` D6):

* `sisa`            = nilai tagihan (`_order_grand_total`) − Σ pembayaran bertanggal ≤ hari ini
* `ar_delivered`    = Σ min(sisa, max(0, pengakuan − terbayar)) — pengakuan = Σ debit akun piutang jurnal pengakuan
                      penjualan pesanan (surat jalan, jurnal lama per pesanan, nota debit), terbayar = tanpa nota kredit
                      tertangguh (PK-32; aturan `report_basis.baris_tagihan`)
* `open_orders_amount` = Σ (sisa − bagian terkirim di atas)
* `cash_term_amount`, `cash_term_open_amount` = bagian dua angka di atas dari pesanan bertermin tunai tanpa DP
  (`report_basis.pesanan_piutang` palsu) — CR-T2 (b) tetap melewatinya untuk status kredit (perilaku hari ini, CR-T3)
* `overdue_amount`  = Σ sisa baris jadwal tagihan (`billing_schedule_service`) ber-jatuh tempo < hari ini, pesanan
                      berpiutang saja; `oldest_due_date` = jatuh tempo tertua baris yang masih bersisa; `overdue_as_of`
* `giro_outstanding` = Σ kwitansi giro tidak-batal yang belum terverifikasi bank (PM-T3 `bank_verified`)
* `deposit_balance` = titipan pelanggan di PT pasangan itu (G5-A T1, M1 — `customer_deposit_service.saldo_dari`:
  buku titipan PT + titipan lama di PT pemilik data);
  `store_credit_balance` = buku saldo kredit pasangan itu; `penalty_outstanding` = Σ nota denda terbit − terbayar
* `last_payment_at`, `last_payment_amount` = kwitansi tidak-batal terakhir pasangan itu
* `first_order_at/_id`, `last_order_at/_id/_number`, `last_shipped_at` = aktivitas belanja pasangan itu (PLG-T6, satu
  definisi belanja di `customer_activity`; masukan `last_shipped_at` — banyak surat jalan + waktu surat jalan terbaru
  pesanan pasangan itu — ikut sidik, dan kait surat jalan juga memanggil `refresh`)

Kegagalan `refresh` tidak membatalkan dokumen pemicunya: pasangan ditandai `stale: true` dan dibetulkan pembaca (`get`)
atau job harian 00.10 WIB (`job_refresh_overdue`).
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Optional, Tuple

from core_utils import from_cents, new_id, now_iso, safe_doc, to_cents
from db import db
from services import report_basis as rb
from services.book_date import tanggal_buku

logger = logging.getLogger(__name__)

COLL = "customer_balances"
#: Field angka yang dibandingkan pembangun ulang dan INV-BAL-01.
FIELDS = ("ar_delivered", "cash_term_amount", "open_orders_amount", "cash_term_open_amount", "open_orders_count",
          "overdue_amount", "oldest_due_date", "overdue_as_of", "giro_outstanding", "deposit_balance",
          "store_credit_balance", "penalty_outstanding", "last_payment_at", "last_payment_amount",
          # PLG-T6 — aktivitas belanja/kirim (teks `YYYY-MM-DD`/id; dibandingkan dengan sama-dengan)
          "first_order_at", "first_order_id", "last_order_at", "last_order_id", "last_order_number",
          "last_shipped_at")
#: Kata cara bayar giro pada kwitansi (kode daftar induk PM-T1 + kata lama).
GIRO = ("giro", "cek", "bilyet_giro")


def _hari(today: Any = None) -> str:
    return tanggal_buku(today or None)


#: G5-D — bagian pesanan yang tidak ikut menentukan saldo (±separuh ukuran dokumennya); toko dengan ribuan pesanan terbuka
#: membuat setiap checkout membaca belasan MB.
_TAK_DIPAKAI = ("allocations", "credit_gate_at_order", "shipping_address", "billing_address", "backorders", "allocation_policy",
                "timeline", "status_history", "qc_request", "lot_approvals", "versi_approvals", "pending_approvals")


async def _orders(customer_id: str, entity_id: str) -> List[Dict[str, Any]]:
    from services.customer_service import DEAD_STATUSES
    q = {"customer_id": customer_id, "entity_id": entity_id, "status": {"$nin": sorted(DEAD_STATUSES)},
         "payment_status": {"$ne": "paid"}}
    return [o async for o in db.sales_orders.find(q, {"_id": 0, **{k: 0 for k in _TAK_DIPAKAI}})]


async def compute(customer_id: str, entity_id: str, today: Any = None) -> Dict[str, Any]:
    """Saldo satu pasangan, MURNI dari dokumen (tidak menulis). Lihat rumus di kepala modul."""
    from services import billing_schedule_service as bss
    from services import store_credit_service
    from services.customer_service import _order_grand_total
    hari = _hari(today)
    from services import customer_activity
    # G5-D — bacaan yang tidak saling menunggu dijalankan bersamaan (dulu ±12 kueri antre satu per satu di setiap checkout)
    customer, orders = await asyncio.gather(db.customers.find_one({"id": customer_id}, {"_id": 0}), _orders(customer_id, entity_id))
    customer = customer or {"id": customer_id}
    jurnal, jadwal, saldo_kredit, denda, kwitansi, aktivitas = await asyncio.gather(
        rb._jurnal_pendapatan([o["id"] for o in orders]),   # noqa: SLF001
        bss.lines_for_orders(orders, {customer_id: customer}, per=hari),
        store_credit_service.balance(customer_id, entity_id),
        db.penalties.find({"customer_id": customer_id, "entity_id": entity_id, "status": {"$in": ["issued", "adjusted"]}},
                          {"_id": 0, "amount": 1, "paid_amount": 1}).to_list(None),
        db.ar_receipts.find({"customer_id": customer_id, "entity_id": entity_id, "status": {"$ne": "void"}},
                            {"_id": 0, "amount": 1, "method": 1, "payment_method_code": 1, "bank_verified": 1, "receipt_date": 1,
                             "created_at": 1}).to_list(None),
        customer_activity.hitung_aktivitas(customer_id, entity_id))   # PLG-T6
    kode_cache: Dict[str, set] = {}
    delivered = cash_del = open_amt = cash_open = 0
    overdue = 0
    oldest: Optional[str] = None
    n_open = 0
    for o in orders:
        total = to_cents(_order_grand_total(o))
        bayar_semua = max(0, rb._terbayar_sen(o, hari))                  # noqa: SLF001
        bayar_kirim = max(0, rb._terbayar_sen(o, hari, tangguh=False))   # noqa: SLF001
        sisa = max(0, total - bayar_semua)
        if sisa <= 0:
            continue
        akui = await bss.recognized_sen(o, jurnal.get(o["id"], []), kode_cache, per=hari)
        kirim = min(sisa, max(0, akui - bayar_kirim))
        tunai = not rb.pesanan_piutang(o)
        delivered += kirim
        open_amt += sisa - kirim
        if tunai:
            cash_del += kirim
            cash_open += sisa - kirim
            continue
        n_open += 1
        for r in (jadwal.get(o["id"]) or {}).get("rows") or []:
            if r["outstanding"] <= rb.EPS or not r.get("due_date"):
                continue
            oldest = r["due_date"] if oldest is None else min(oldest, r["due_date"])
            if r["due_date"] < hari:
                overdue += to_cents(r["outstanding"])
    from services import customer_deposit_service as _cds
    deposit = _cds.saldo_dari(customer, entity_id)   # G5-A T1 (M1) — titipan per PT
    store = round(float(saldo_kredit or 0), 2)
    pen = 0
    for p in denda:
        pen += to_cents(float(p.get("amount") or 0)) - to_cents(float(p.get("paid_amount") or 0))
    giro = 0
    last: Optional[Dict[str, Any]] = None
    for rc in kwitansi:
        cara = str(rc.get("payment_method_code") or rc.get("method") or "").lower()
        if cara in GIRO and not rc.get("bank_verified"):
            giro += to_cents(float(rc.get("amount") or 0))
        kapan = str(rc.get("receipt_date") or rc.get("created_at") or "")
        if last is None or kapan > str(last.get("receipt_date") or last.get("created_at") or ""):
            last = rc
    return {
        "customer_id": customer_id, "entity_id": entity_id, **aktivitas,
        "ar_delivered": from_cents(delivered), "cash_term_amount": from_cents(cash_del),
        "open_orders_amount": from_cents(open_amt), "cash_term_open_amount": from_cents(cash_open),
        "open_orders_count": n_open,
        "overdue_amount": from_cents(overdue), "oldest_due_date": oldest, "overdue_as_of": hari,
        "giro_outstanding": from_cents(giro), "deposit_balance": deposit, "store_credit_balance": store,
        "penalty_outstanding": from_cents(max(0, pen)),
        "last_payment_at": (last or {}).get("receipt_date") or (last or {}).get("created_at") or None,
        "last_payment_amount": round(float((last or {}).get("amount") or 0), 2) if last else 0.0,
    }


#: Jenis jurnal pengakuan piutang pesanan (sama dengan `report_basis._jurnal_pendapatan`).
_JURNAL_PESANAN = ("shipment_revenue", "amendment_debit_note")


async def sidik(customer_id: str, entity_id: str) -> str:
    """Sidik murah dokumen sumber satu pasangan — lihat `sidik_banyak`."""
    return (await sidik_banyak([(customer_id, entity_id)]))[(customer_id, entity_id)]


#: G5-D — pasangan yang dihitung bersamaan. Hitungannya sama; yang dihemat waktu tunggu bolak-balik ke MongoDB.
SEREMPAK = 8


async def _serempak(pasangan: Iterable[Tuple[str, str]], kerja: Callable[[str, str], Awaitable[Any]]) -> Dict[Tuple[str, str], Any]:
    """`kerja(pelanggan, PT)` untuk tiap pasangan, paling banyak `SEREMPAK` sekaligus → `{pasangan: hasil}`."""
    antre = iter(list(dict.fromkeys(pasangan)))
    out: Dict[Tuple[str, str], Any] = {}

    async def pekerja() -> None:
        for p in antre:   # satu iterator dibagi semua pekerja: tiap pasangan diambil tepat sekali
            out[p] = await kerja(*p)
    await asyncio.gather(*(pekerja() for _ in range(SEREMPAK)))
    return out


def _kelompok(isi: List[Any], n: int) -> Iterable[List[Any]]:
    return (isi[i:i + n] for i in range(0, len(isi), n))


async def sidik_banyak(pasangan: Iterable[Tuple[str, str]]) -> Dict[Tuple[str, str], str]:
    """Sidik murah dokumen sumber tiap pasangan (pelanggan, PT): ringkasan pesanan (id, waktu ubah, status, terbayar) +
    banyak jurnal pengakuan piutang + banyak kwitansi/nota denda + banyak & waktu surat jalan. Berbeda dari sidik tersimpan
    → saldo basi (penulis yang melewati `refresh`, mis. data disisipkan langsung) → `get` menghitung ulang. Bukan angka
    bisnis; tidak dibandingkan INV-BAL-01.
    G5-D — massal: beberapa kueri per KELOMPOK pelanggan, bukan ≥ 6 kueri per pelanggan."""
    import hashlib
    per_pt: Dict[str, List[str]] = {}
    for cid, eid in dict.fromkeys(pasangan):
        per_pt.setdefault(eid, []).append(cid)
    out: Dict[Tuple[str, str], str] = {}
    for eid, semua in per_pt.items():
        for cids in _kelompok(semua, 500):
            punya: Dict[str, List[Dict[str, Any]]] = {}
            async for o in db.sales_orders.find({"customer_id": {"$in": cids}, "entity_id": eid},
                                                {"_id": 0, "id": 1, "customer_id": 1, "updated_at": 1, "created_at": 1,
                                                 "status": 1, "paid_total": 1, "grand_total": 1, "payment_status": 1,
                                                 "order_type": 1, "replacement_for_return": 1}):
                punya.setdefault(o["customer_id"], []).append(o)
            ids = [o["id"] for rows in punya.values() for o in rows]
            nj: Dict[str, int] = {}
            nsj: Dict[str, Tuple[int, str]] = {}
            for grup in _kelompok(ids, rb.KELOMPOK):
                *jurnal, kirim_ = await asyncio.gather(*(
                    db.journal_entries.aggregate([{"$match": {"status": {"$ne": "void"}, **saring}},
                                                  {"$group": {"_id": kunci, "n": {"$sum": 1}}}]).to_list(None)
                    for saring, kunci in (
                        ({"source_type": {"$in": list(_JURNAL_PESANAN)}, "ref.order_id": {"$in": grup}}, "$ref.order_id"),
                        ({"source_type": "sales_order", "source_id": {"$in": grup}}, "$source_id"))),
                    # PLG-T6 — masukan `last_shipped_at`: banyak + surat jalan terbaru atas pesanan pasangan ini
                    db.shipments.aggregate([{"$match": {"order_id": {"$in": grup}, "status": {"$nin": ["cancelled", "void"]}}},
                                            {"$group": {"_id": "$order_id", "n": {"$sum": 1},
                                                        "akhir": {"$max": "$created_at"}}}]).to_list(None))
                for r in (r for rows in jurnal for r in rows):
                    nj[r["_id"]] = nj.get(r["_id"], 0) + r["n"]
                nsj.update({r["_id"]: (r["n"], str(r.get("akhir") or "")) for r in kirim_})
            kwitansi, denda = await asyncio.gather(
                db.ar_receipts.aggregate(
                    [{"$match": {"customer_id": {"$in": cids}, "entity_id": eid, "status": {"$ne": "void"}}},
                     {"$group": {"_id": "$customer_id", "n": {"$sum": 1}}}]).to_list(None),
                db.penalties.aggregate(
                    [{"$match": {"customer_id": {"$in": cids}, "entity_id": eid,
                                 "status": {"$in": ["issued", "adjusted", "paid", "waived"]}}},
                     {"$group": {"_id": "$customer_id", "n": {"$sum": 1}}}]).to_list(None))
            nk, nd = {r["_id"]: r["n"] for r in kwitansi}, {r["_id"]: r["n"] for r in denda}
            for cid in cids:
                rows = sorted(punya.get(cid, []), key=lambda o: o["id"])
                h = hashlib.sha1()
                for o in rows:
                    h.update(f"{o['id']}:{o.get('updated_at') or o.get('created_at')}:{o.get('status')}:{o.get('paid_total')}:"
                             f"{o.get('grand_total')}:{o.get('payment_status')}:{o.get('order_type')}:"
                             f"{bool(o.get('replacement_for_return'))};".encode())   # PLG-T6 — masukan definisi belanja
                kirim = [nsj[o["id"]] for o in rows if o["id"] in nsj]
                out[(cid, eid)] = (f"{len(rows)}|{h.hexdigest()[:16]}|{sum(nj.get(o['id'], 0) for o in rows)}|"
                                   f"{nk.get(cid, 0)}|{nd.get(cid, 0)}|{sum(n for n, _ in kirim)}|"
                                   f"{max([a for _, a in kirim], default='')}")
    return out


def _beda(a: Dict[str, Any], b: Optional[Dict[str, Any]]) -> List[str]:
    if not b:
        return list(FIELDS)
    return [f for f in FIELDS if a.get(f) != b.get(f)]


async def _tulis(doc: Dict[str, Any], *, rebuilt: bool = False) -> Dict[str, Any]:
    now = now_iso()
    isi = {**doc, "stale": False, "stale_reason": "", "updated_at": now,
           "fingerprint": await sidik(doc["customer_id"], doc["entity_id"])}
    if rebuilt:
        isi["rebuilt_at"] = now
    lama = await db[COLL].find_one_and_update(
        {"customer_id": doc["customer_id"], "entity_id": doc["entity_id"]},
        {"$set": isi, "$setOnInsert": {"id": new_id("cbl"), "created_at": now}}, upsert=True, projection={"_id": 0}) or {}
    if any((lama.get(k) or 0) != (doc.get(k) or 0) for k in ("overdue_amount", "oldest_due_date")):
        # G8-B — tagihan lewat tempo toko ini berubah (kwitansi, koreksi, pembatalan, jatuh tempo): tugas menagihnya disamakan
        from services import doc_events
        doc_events._kabari_pendengar(COLL, doc["customer_id"])   # noqa: SLF001 — saldo bukan dokumen berstatus
    return safe_doc(await db[COLL].find_one({"customer_id": doc["customer_id"], "entity_id": doc["entity_id"]},
                                            {"_id": 0}))


async def _pasangan_pelanggan(customer_id: str) -> List[str]:
    from services import customer_deposit_service as _cds
    ents = set(e for e in await db.sales_orders.distinct("entity_id", {"customer_id": customer_id}) if e)
    ents |= set(e for e in await db[COLL].distinct("entity_id", {"customer_id": customer_id}) if e)
    c = await db.customers.find_one({"id": customer_id}, _cds.PROYEKSI)
    if (c or {}).get("entity_id"):
        ents.add(c["entity_id"])
    ents |= set(_cds.per_pt_dari(c))   # G5-A T1 — PT tempat titipan pelanggan berada
    return sorted(ents)


async def refresh(customer_id: str, entity_id: Optional[str] = None, today: Any = None) -> Optional[Dict[str, Any]]:
    """Hitung ulang penuh lalu simpan pasangan (pelanggan, PT); tanpa PT = semua PT pelanggan itu (PM-T3 memanggil
    `refresh(customer_id)`). Galat TIDAK dilempar: pasangan ditandai `stale` (dibetulkan pembaca/job harian)."""
    if not customer_id:
        return None
    ents = [entity_id] if entity_id else await _pasangan_pelanggan(customer_id)
    out = None
    for eid in ents:
        try:
            out = await _tulis(await compute(customer_id, eid, today))
        except Exception as exc:  # noqa: BLE001 — saldo turunan; dokumen pemicu tetap sah
            logger.warning("[CR-T2] saldo pelanggan %s/%s gagal dihitung: %s", customer_id, eid, exc)
            await db[COLL].update_one({"customer_id": customer_id, "entity_id": eid},
                                      {"$set": {"stale": True, "stale_reason": str(exc)[:300], "updated_at": now_iso()},
                                       "$setOnInsert": {"id": new_id("cbl"), "created_at": now_iso()}}, upsert=True)
    # CR-T3 — saldo berubah (pembayaran, nota, pesanan) → pesanan yang DITAHAN kredit pelanggan itu diperiksa ulang;
    # yang kini lolos dilepas sendiri (tertua dulu). Tidak pernah melempar; penjaga masuk-ulang di `credit_gate`.
    if today is None:
        from services import credit_gate as _cg
        for eid in ents:
            await _cg.recheck_holds_safe(customer_id, eid, None, "Pembayaran tercatat — kredit kini memenuhi syarat")
    return out


async def refresh_safe(customer_id: str, entity_id: Optional[str] = None) -> None:
    """Untuk kait di alur dokumen: tidak pernah melempar."""
    try:
        await refresh(customer_id, entity_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[CR-T2] kait saldo pelanggan %s gagal: %s", customer_id, exc)


def with_days(row: Optional[Dict[str, Any]], today: Any = None) -> Optional[Dict[str, Any]]:
    """`days_overdue` dihitung saat baca: hari sejak jatuh tempo tertua yang masih bersisa (0 bila belum lewat)."""
    if not row:
        return row
    hari = _hari(today)
    od = row.get("oldest_due_date")
    row = dict(row)
    row["days_overdue"] = max(0, rb.hari_antara(od, hari)) if od and od < hari else 0
    return row


async def get(customer_id: str, entity_id: str, today: Any = None) -> Dict[str, Any]:
    """Saldo tersimpan; disegarkan dulu bila belum ada, basi (`stale`), dihitung untuk tanggal lain, atau dokumen
    sumbernya berubah tanpa lewat `refresh` (sidik berbeda — jaring pengaman untuk penulis yang belum berkait)."""
    hari = _hari(today)
    row = await db[COLL].find_one({"customer_id": customer_id, "entity_id": entity_id}, {"_id": 0})
    if not row or row.get("stale") or row.get("overdue_as_of") != hari or \
            row.get("fingerprint") != await sidik(customer_id, entity_id):
        row = await refresh(customer_id, entity_id, today) or row
        if not row or row.get("stale"):   # gagal dihitung → jawab dari dokumen tanpa menyimpan
            row = {**(await compute(customer_id, entity_id, today)), "stale": True}
    return with_days(safe_doc(row), today)


async def muat(cache: Dict[str, Any], pasangan: Iterable[Tuple[str, str]], today: Any = None, *, periksa: bool = True) -> None:
    """G5-D — saldo tersimpan banyak pasangan sekaligus ke `cache["saldo"]` (pemanggil daftar; dibaca `get_many(siap=)`).
    Baris yang MASIH SAH (tanggal hari ini, tidak basi, sidiknya sama) dipakai apa adanya; sisanya lewat `get`, yang menghitung
    ulang dan menyimpan. Jadi angkanya sama dengan membaca satu per satu.
    `periksa=False` (ringkasan beranda atas ribuan pelanggan) = sidik dokumen tidak dihitung ulang: baris yang dihitung hari
    ini dan tidak ditandai basi dipercaya. Semua penulis menyegarkan barisnya lewat `refresh`; sidik hanya jaring pengaman,
    dan tetap diperiksa di daftar pelanggan, kartu, dan formulir pesanan."""
    hari = _hari(today)
    siap = cache.setdefault("saldo", {})
    per_pt: Dict[str, List[str]] = {}
    for cid, eid in dict.fromkeys(pasangan):
        if cid and eid and (cid, eid) not in siap:
            per_pt.setdefault(eid, []).append(cid)
    baris: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for eid, semua in per_pt.items():
        for cids in _kelompok(semua, 500):
            async for r in db[COLL].find({"entity_id": eid, "customer_id": {"$in": cids}, "overdue_as_of": hari}, {"_id": 0}):
                if not r.get("stale"):
                    baris[(r["customer_id"], eid)] = r
    tanda = await sidik_banyak(baris) if baris and periksa else {}
    for p, r in baris.items():
        if not periksa or r.get("fingerprint") == tanda[p]:
            siap[p] = with_days(safe_doc(r), today)
    basi = [(cid, eid) for eid, semua in per_pt.items() for cid in semua if (cid, eid) not in siap]
    siap.update(await _serempak(basi, lambda cid, eid: get(cid, eid, today)))


async def get_many(customer_id: str, entity_ids: Optional[Iterable[str]] = None, today: Any = None,
                   siap: Optional[Dict[Tuple[str, str], Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Jumlah saldo pelanggan atas beberapa PT (None = semua PT pelanggan itu) — untuk kartu pelanggan lintas PT.
    `siap` = saldo yang sudah dimuat massal (`muat`)."""
    ents = list(entity_ids) if entity_ids else await _pasangan_pelanggan(customer_id)
    rows = [(siap or {}).get((customer_id, e)) or await get(customer_id, e, today) for e in ents]
    tot: Dict[str, Any] = {"customer_id": customer_id, "entity_ids": ents, "rows": rows}
    for f in ("ar_delivered", "cash_term_amount", "open_orders_amount", "cash_term_open_amount", "overdue_amount",
              "giro_outstanding", "deposit_balance", "store_credit_balance", "penalty_outstanding"):
        tot[f] = from_cents(sum(to_cents(float(r.get(f) or 0)) for r in rows))
    tot["open_orders_count"] = sum(int(r.get("open_orders_count") or 0) for r in rows)
    tgl = [r["oldest_due_date"] for r in rows if r.get("oldest_due_date")]
    tot["oldest_due_date"] = min(tgl) if tgl else None
    tot["days_overdue"] = max([int(r.get("days_overdue") or 0) for r in rows] + [0])
    return tot


async def _semua_pasangan(entity_id: Optional[str] = None) -> List[Tuple[str, str]]:
    from services.customer_service import DEAD_STATUSES
    q: Dict[str, Any] = {"status": {"$nin": sorted(DEAD_STATUSES)}}
    if entity_id:
        q["entity_id"] = entity_id
    pairs = set()
    async for o in db.sales_orders.find(q, {"_id": 0, "customer_id": 1, "entity_id": 1}):
        if o.get("customer_id") and o.get("entity_id"):
            pairs.add((o["customer_id"], o["entity_id"]))
    async for b in db[COLL].find({"entity_id": entity_id} if entity_id else {}, {"_id": 0, "customer_id": 1,
                                                                                 "entity_id": 1}):
        if b.get("customer_id") and b.get("entity_id"):
            pairs.add((b["customer_id"], b["entity_id"]))
    # G5-A T1 (M1) — pasangan bertitipan: tiap PT di buku titipan + PT pemilik data untuk titipan lama.
    from services import customer_deposit_service as _cds
    async for c in db.customers.find(_cds.saringan_bertitipan(entity_id), _cds.PROYEKSI):
        for eid in _cds.per_pt_dari(c):
            if c.get("id") and eid and (not entity_id or eid == entity_id):
                pairs.add((c["id"], eid))
    return sorted(pairs)


async def rebuild_all(entity_id: Optional[str] = None, today: Any = None) -> Dict[str, Any]:
    """Pembangun ulang (`02` D2): hitung ulang penuh tiap pasangan; tulis hanya yang berbeda. → `{pairs, changed,
    seconds}` (+ `changed_pairs` untuk jejak)."""
    t0 = time.perf_counter()
    pairs = await _semua_pasangan(entity_id)
    changed: List[Dict[str, Any]] = []

    async def bangun(cid: str, eid: str) -> None:
        baru = await compute(cid, eid, today)
        lama = await db[COLL].find_one({"customer_id": cid, "entity_id": eid}, {"_id": 0})
        beda = _beda(baru, lama)
        if beda or (lama or {}).get("stale"):
            await _tulis(baru, rebuilt=True)
            changed.append({"customer_id": cid, "entity_id": eid, "fields": beda})
    await _serempak(pairs, bangun)
    changed.sort(key=lambda c: (c["customer_id"], c["entity_id"]))
    return {"pairs": len(pairs), "changed": len(changed), "seconds": round(time.perf_counter() - t0, 3),
            "changed_pairs": changed[:200]}


async def job_refresh_overdue() -> Dict[str, Any]:
    """Job harian 00.10 WIB: pergantian hari mengubah lewat tempo tanpa dokumen baru → pasangan yang dihitung untuk
    tanggal lain atau basi dihitung ulang."""
    hari = _hari()
    pasangan = [(b["customer_id"], b["entity_id"]) async for b in db[COLL].find(
        {"$or": [{"overdue_as_of": {"$ne": hari}}, {"stale": True}]}, {"_id": 0, "customer_id": 1, "entity_id": 1})]
    # daftar diambil dulu: kursor tidak membaca ulang baris yang baru ditulis
    # G1-I (X1-15) — `refresh` menelan galat (baris ditandai `stale`, hasil None); dihitung supaya terlihat
    gagal = sum(1 for r in (await _serempak(pasangan, refresh)).values() if r is None)
    detail = f"{len(pasangan) - gagal} saldo pelanggan dihitung ulang" + (f", {gagal} gagal" if gagal else "")
    return {"refreshed": len(pasangan), "as_of": hari, "scanned": len(pasangan), "gagal": gagal, "detail": detail}


# ── Invarian (dipanggil `scripts/verify_data_integrity.py` lapisan `balance` dan uji) ───────────────────────────────
async def verify_stored(today: Any = None) -> Dict[str, Any]:
    """INV-BAL-01: tiap baris tersimpan yang sidik dokumennya masih sama = hasil hitung ulang untuk tanggal hitungnya
    (`overdue_as_of`); baris `stale` = merah. → `{bad, checked, missing, stale}`; `missing` = pasangan berpiutang yang belum
    punya baris, `stale` = baris yang sidiknya sudah berbeda (disegarkan saat dibaca) — keduanya WARN."""
    bad: List[str] = []
    basi: List[Tuple[str, str]] = []
    checked = 0
    async for row in db[COLL].find({}, {"_id": 0}):
        checked += 1
        if not row.get("stale") and row.get("fingerprint") != await sidik(row["customer_id"], row["entity_id"]):
            # dokumen sumber berubah lewat jalur yang belum memanggil `refresh` (mis. pesanan baru belum dikonfirmasi):
            # baris mengaku basi lewat sidiknya dan disegarkan pembaca (`get`) / job harian — bukan kerusakan angka
            basi.append((row["customer_id"], row["entity_id"]))
            continue
        baru = await compute(row["customer_id"], row["entity_id"], row.get("overdue_as_of") or today)
        beda = _beda(baru, row)
        if beda or row.get("stale"):
            nama = (await db.customers.find_one({"id": row["customer_id"]}, {"_id": 0, "name": 1}) or {}).get("name")
            bad.append(f"{nama or row['customer_id']} ({row['customer_id']}) / {row['entity_id']}: "
                       f"{', '.join(beda) or 'ditandai basi'}")
    ada = {(b["customer_id"], b["entity_id"]) async for b in db[COLL].find({}, {"_id": 0, "customer_id": 1,
                                                                                 "entity_id": 1})}
    missing = [p for p in await _semua_pasangan() if p not in ada]
    return {"bad": bad, "checked": checked, "missing": missing, "stale": basi}


#: INV-BAL-02 — sebab selisih yang terjelaskan (daftar PK-41): source_type jurnal → label sebab.
SEBAB = {"manual": "jurnal tanpa pesanan", "manual_void": "jurnal tanpa pesanan", "finance_case": "kasus keuangan"}


async def sebab_selisih_sen(entity_id: str, hari: str) -> Dict[str, int]:
    """INV-BAL-02 — selisih saldo akun piutang (`penjualan.piutang`) vs Σ `ar_delivered` PT itu yang TERJELASKAN, per sebab
    (`SEBAB`), dalam sen. SATU daftar untuk `reconcile_gl` dan cek harian buku pembantu (G6-D,
    `subledger_check_service`): jurnal tanpa pesanan (manual) dan kasus keuangan (dikurangi bagian yang menempel ke
    pesanan). Jurnal per `hari` (≤ hari itu, tidak-void). G6-D putaran 1 (tinjauan T7 I3) — jurnal PEMBALIK
    (`ref.reverses_entry_id`, PK-10) ikut sebab jurnal asalnya: membalik jurnal manual lama ke piutang tidak lagi
    meninggalkan selisih "tak terjelaskan" sebesar nominalnya."""
    from services.gl_mapping_service import known_codes
    codes = [c for c in await known_codes("penjualan.piutang", entity_id) if c]
    explained: Dict[str, int] = {}
    kasus: set = set()
    if codes:
        jurnal = [je async for je in db.journal_entries.find(
            {"entity_id": entity_id, "status": {"$ne": "void"},
             "$or": [{"source_type": {"$in": sorted(SEBAB)}}, {"ref.reverses_entry_id": {"$nin": [None, ""]}}],
             "lines.account_code": {"$in": codes}, "date": {"$lte": f"{hari}T23:59:59.999999"}},
            {"_id": 0, "source_type": 1, "source_id": 1, "lines": 1, "ref.reverses_entry_id": 1})]
        asal_ids = sorted({(je.get("ref") or {}).get("reverses_entry_id") for je in jurnal
                           if je.get("source_type") not in SEBAB} - {None, ""})
        asal = {a["id"]: a.get("source_type") or "" async for a in db.journal_entries.find(
            {"id": {"$in": asal_ids}}, {"_id": 0, "id": 1, "source_type": 1})} if asal_ids else {}
        for je in jurnal:
            st = je["source_type"] if je.get("source_type") in SEBAB else \
                asal.get((je.get("ref") or {}).get("reverses_entry_id") or "", "")
            if st not in SEBAB:
                continue
            net = sum(to_cents(float(ln.get("debit") or 0)) - to_cents(float(ln.get("credit") or 0))
                      for ln in je.get("lines") or [] if ln.get("account_code") in codes)
            sebab = SEBAB[st]
            explained[sebab] = explained.get(sebab, 0) + net
            if je["source_type"] == "finance_case" and je.get("source_id"):
                kasus.add(str(je["source_id"]).split(":")[0])   # kunci jurnal kasus = `{id kasus}:{akhiran}`
    if kasus:
        # Penyelesaian kasus yang mengkredit piutang (biaya bank, titipan, uang muka, titipan karyawan, salah PT) JUGA
        # menempelkan pelunasan ke pesanan (`ar_allocation_service`, `receipt_id` = id kasus): piutang dokumen sudah
        # ikut turun, jadi bagian itu BUKAN sebab selisih (dulu dihitung dua kali → INV-BAL-02 merah palsu sebesar
        # nominal kasus). Hanya sisa jurnal kasus yang tidak menempel di pesanan yang tetap "kasus keuangan".
        tempel = 0
        async for o in db.sales_orders.find({"entity_id": entity_id, "payments.receipt_id": {"$in": sorted(kasus)}},
                                            {"_id": 0, "payments": 1}):
            for p in o.get("payments") or []:
                if p.get("receipt_id") not in kasus:
                    continue
                # aturan tanggal sama dengan `report_basis._terbayar_sen`
                tgl = rb._tgl_aman(p.get("date") or p.get("created_at"))   # noqa: SLF001
                if tgl is not None and tgl > hari:
                    continue
                tempel += to_cents(float(p.get("amount") or 0))
        explained[SEBAB["finance_case"]] = explained.get(SEBAB["finance_case"], 0) + tempel
    return explained


async def reconcile_gl(entity_id: str, today: Any = None) -> Dict[str, Any]:
    """INV-BAL-02 per PT: Σ `ar_delivered` (dihitung dari dokumen untuk semua pasangan PT itu) vs saldo akun piutang
    (`penjualan.piutang`, semua akun yang pernah dipakai) per hari ini. Selisih dipecah per sebab (`sebab_selisih_sen`);
    sisa yang tidak terjelaskan = merah. → `{entity_id, ar_delivered, gl_balance, difference, explained: {sebab: rupiah},
    unexplained}`."""
    hari = _hari(today)
    pairs = [p for p in await _semua_pasangan(entity_id) if p[1] == entity_id]
    total = 0
    for cid, eid in pairs:
        total += to_cents((await compute(cid, eid, hari))["ar_delivered"])
    gl = await rb.saldo_akun_sen("penjualan.piutang", [entity_id], hari)
    explained = await sebab_selisih_sen(entity_id, hari)
    diff = gl - total
    return {"entity_id": entity_id, "ar_delivered": from_cents(total), "gl_balance": from_cents(gl),
            "difference": from_cents(diff), "explained": {k: from_cents(v) for k, v in explained.items() if v},
            "unexplained": from_cents(diff - sum(explained.values()))}
