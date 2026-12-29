"""S5 (pelatihan keuangan 18 Nov, permintaan pemilik: hutang & piutang per pihak) — **Hutang per Pemasok**.

Pemilik: "sekarang hanya berdasarkan PO atau SO … saya ingin ada UI di finance yang view-nya per orang atau supplier, di
klik muncul semua hutang atau piutangnya dan bisa aksi bayar juga". Sisi piutang sudah ada (Keuangan › Piutang › Saldo &
Umur, `ar_aging_service`); sisi hutang dulu hanya per dokumen (Hutang › Tagihan & Kontrabon).

Tidak ada angka baru yang disimpan: semuanya dibaca dari pemilik yang sudah ada (D1).
  * Tagihan berhutang terbuka, jatuh tempo, hari lewat = `vendor_bill_service.open_payables` (pembaca yang sama dengan
    ringkasan Hutang › Tagihan `GET /vendor-bills/payables/summary` dan kartu pemasok `GET /suppliers/{id}/360`).
  * Kelompok umur = `vendor_bill_service.ap_aging_bucket` (sama dengan ringkasan Hutang › Tagihan).
  * Tagihan yang sedang dipegang kontrabon aktif tidak boleh dibayar langsung (PK-05) — dipetakan dari `contra_bons`
    berstatus selain `paid`/`cancelled` (aturan `contra_bon_service.active_holder_of`).
  * Potongan yang belum dipakai (nota debit retur beli + uang muka ke pemasok) = `contra_bon_service.available_credits`
    (sumber yang sama dengan pilihan potongan di form kontrabon).
  * Kontrabon bisa dibayar bila statusnya ada di `ap_payment_service.cb_payable_statuses` (kebijakan PT).

Satu baris daftar = satu pasangan (pemasok, PT): angka lintas PT tidak dijumlah dalam satu baris (N3).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core_utils import from_cents, to_cents
from db import db
from services import vendor_kind as _vk

#: Status kontrabon yang masih memegang tagihannya (aturan `contra_bon_service.active_holder_of`).
_CB_CLOSED = ("paid", "cancelled")


async def _pt_names(ids: List[str]) -> Dict[str, str]:
    from services.party_card import _nama_pt
    return await _nama_pt([i for i in ids if i])


async def _holders(bill_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    """{bill_id: {id, number, status, status_label}} kontrabon AKTIF yang memegang tagihan (satu kueri)."""
    from services.contra_bon_service import STATUS_LABEL
    out: Dict[str, Dict[str, Any]] = {}
    if not bill_ids:
        return out
    async for cb in db.contra_bons.find({"bills.bill_id": {"$in": bill_ids}, "status": {"$nin": list(_CB_CLOSED)}},
                                        {"_id": 0, "id": 1, "number": 1, "status": 1, "bills.bill_id": 1}):
        info = {"id": cb.get("id", ""), "number": cb.get("number", ""), "status": cb.get("status", ""),
                "status_label": STATUS_LABEL.get(cb.get("status", ""), cb.get("status", ""))}
        for b in cb.get("bills") or []:
            if b.get("bill_id") in bill_ids:
                out[b["bill_id"]] = info
    return out


async def _credits(supplier_id: str, entity_id: str, ledgers: Tuple[str, ...] = _vk.LEDGER) -> Dict[str, Any]:
    """Potongan belum dipakai pemasok di satu PT: nota debit (retur beli potong hutang) + uang muka ke pemasok.
    G5 perbaikan akhir (I-1) — `ledgers` = jenis hutang yang boleh dilihat pembaca (`vendor_kind.jenis_terlihat`): uang
    muka per kolam yang terlihat; nota debit retur beli (Hutang Usaha) hanya bila `usaha` terlihat. Bawaan = keduanya."""
    from services.contra_bon_service import available_credits
    satu = [lg for lg in _vk.LEDGER if lg in ledgers]
    cr = await available_credits(supplier_id, entity_id, ledger=satu[0] if len(satu) == 1 else "") if satu \
        else {"purchase_returns": [], "supplier_advances": []}
    notes = (cr.get("purchase_returns") or []) if _vk.USAHA in satu else []
    # Review S5 (R-S5-01) — uang muka milik PT-nya: dulu disaring lewat pemilik KAS (`cash_transactions`). G5-B putaran 1
    # (butir 4, tinjauan T6 I6-1) — `available_credits` kini membaca uang muka per PT dari satu pembaca
    # (`supplier_advance_service.uang_muka_tersedia`: lebih bayar, kasus, Uang Muka Pemasok) dan tiap butir membawa
    # `entity_id`; saringan kas dulu membuang UMP (`ump_…`) dan kasus (`fcs_…`). Angka layar = angka tawaran kontrabon.
    adv = [x for x in cr.get("supplier_advances") or [] if (x.get("entity_id") or entity_id) == entity_id]
    return {"debit_notes": from_cents(sum(to_cents(x.get("amount")) for x in notes)), "debit_note_count": len(notes),
            "advance": from_cents(sum(to_cents(x.get("amount")) for x in adv)), "advance_count": len(adv),
            "items": [{**x, "entity_id": entity_id} for x in notes + adv]}


def _tgl_buku(nilai: Any) -> str:
    """Tanggal buku WIB tagihan (agen zona waktu 18 Nov): tagihan makloon menyimpan `bill_date = now_iso()` (UTC) —
    dulu dipotong 10 huruf sehingga tagihan pukul 00.00–07.00 WIB tampil bertanggal kemarin."""
    if not nilai:
        return ""
    from services.book_date import tanggal_buku
    try:
        return tanggal_buku(nilai)
    except ValueError:
        return str(nilai)[:10]


def _bill_row(item: Dict[str, Any], holder: Optional[Dict[str, Any]],
             batas: Optional[List[int]] = None) -> Dict[str, Any]:
    from services.vendor_bill_service import ap_aging_bucket, ap_aging_labels
    b, fin = item["bill"], item["fin"]
    bucket = ap_aging_bucket(item["days"], batas)
    return {
        "bill_id": b.get("id", ""), "bill_number": b.get("bill_number", ""),
        "supplier_invoice_no": b.get("supplier_invoice_no", ""), "po_id": b.get("po_id") or "",
        "po_number": b.get("po_number", ""), "entity_id": b.get("entity_id", ""),
        "bill_date": _tgl_buku(b.get("bill_date") or b.get("created_at")),
        "due_date": item["due"] or "", "due_basis": item["basis"], "days_past_due": item["days"],
        "aging_bucket": bucket, "aging_label": {x["key"]: x["label"] for x in ap_aging_labels(batas)}[bucket],
        "grand_total": fin["grand_total"], "amount_paid": fin["amount_paid"], "outstanding": fin["outstanding"],
        "status": b.get("status", ""), "contra_bon": holder,
        "ap_ledger": _vk.ledger_tagihan(b), "bill_type": b.get("bill_type", ""),   # G4-C T8 — jenis hutang
        "jenis": item["jenis"],   # PP-22 — `biaya_masuk` dibayar di voucher Biaya Masuk-nya
    }


#: G5 perbaikan akhir (I-3) — status Uang Muka Pemasok yang masih butuh tindakan di layar (buat/ajukan/putus/bayar);
#: yang dibayar ikut bila sisanya (uang muka tersedia atau sisa jaminan) masih ada (Catat pengembalian / Hanguskan).
UMP_PROSES = ("draft", "submitted", "approved", "rejected")


async def _pasangan_ump(scope_q: Dict[str, Any], ledgers: Tuple[str, ...]) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """{(pemasok, PT): {proses, dibayar: [UMP], nama}} dari Uang Muka Pemasok pihak pemasok di PT dalam cakupan, jenis
    hutang `ledgers` (izin lihat UMP per jenis, `supplier_prepayment_service.ledger_terlihat`)."""
    out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    if not ledgers:
        return out
    q: Dict[str, Any] = {"pihak_jenis": "pemasok", "status": {"$in": [*UMP_PROSES, "paid"]}}
    if "entity_id" in scope_q:
        q["entity_id"] = scope_q["entity_id"]
    if tuple(ledgers) != _vk.LEDGER:
        q["ledger"] = _vk.BIAYA if tuple(ledgers) == (_vk.BIAYA,) else {"$ne": _vk.BIAYA}
    async for u in db.supplier_prepayments.find(q, {"_id": 0, "id": 1, "pihak_id": 1, "pihak_nama": 1, "entity_id": 1,
                                                     "status": 1, "jenis": 1, "amount": 1, "ledger": 1}):
        p = out.setdefault((u.get("pihak_id") or "", u.get("entity_id") or ""),
                           {"proses": 0, "dibayar": [], "nama": u.get("pihak_nama") or ""})
        if u.get("status") == "paid":
            p["dibayar"].append(u)
        else:
            p["proses"] += 1
    return out


async def _ump_bersisa(sid: str, eid: str, dibayar: List[Dict[str, Any]]) -> bool:
    """UMP dibayar pihak itu masih bersisa: uang muka tersedia kolamnya (pembaca satu pintu) atau sisa jaminan."""
    from services import supplier_advance_service as sas
    for u in dibayar:
        if u.get("jenis") == "jaminan":
            if to_cents(await sas.sisa_jaminan(u)) > 0:
                return True
        elif to_cents((await sas.uang_muka_tersedia(eid, sid, _vk.BIAYA if u.get("ledger") == _vk.BIAYA
                                                     else _vk.USAHA))["tersedia"]) > 0:
            return True
    return False


async def supplier_rows(scope_q: Dict[str, Any], ump_ledgers: Tuple[str, ...] = ()) -> Dict[str, Any]:
    """Daftar Hutang per Pemasok: satu baris per (pemasok, PT) yang punya tagihan berhutang terbuka.

    `scope_q` = saringan PT dari `resolve_list_scope("vendor_bills", …)` (G4-C T8: + saringan jenis hutang
    `vendor_kind.saring_tagihan`). Baris diurut: lewat jatuh tempo terbesar, lalu sisa hutang terbesar. Kelompok umur sama
    dengan ringkasan Hutang › Tagihan. G4-C T8 — tiap baris membawa `vendor_kind` (jenis pemasok, `produk`/`non_produk`).

    G5 perbaikan akhir (I-3, rancangan kartu pihak Bagian 3 / E7 "uang muka tanpa PO/tagihan") — `ump_ledgers` = jenis
    hutang yang UMP-nya boleh dilihat pelaku: pasangan (pemasok, PT) TANPA tagihan terbuka ikut tampil (hutang 0) bila
    punya Uang Muka Pemasok yang masih diproses (draf/diajukan/disetujui/ditolak) atau dibayar dan masih bersisa, supaya
    panel Uang Muka (Bayar, Catat pengembalian) bisa dibuka. Tiap baris membawa `ump_proses` (jumlah UMP dalam proses)."""
    from services import report_basis as rb
    from services.vendor_bill_service import (AP_AGING_KEYS, ap_aging_bucket, ap_aging_labels, batas_umur_hutang,
                                              open_payables)
    batas = await batas_umur_hutang(rb.pt_tunggal(scope_q))   # G2-D — `ap.aging_buckets` (beberapa PT = grup)
    items = await open_payables(scope_q)
    holders = await _holders([it["bill"].get("id", "") for it in items])
    rows: Dict[Tuple[str, str], Dict[str, Any]] = {}
    tot_aging = {k: 0 for k in AP_AGING_KEYS}
    tot_sen = 0
    for it in items:
        b = it["bill"]
        sid = b.get("supplier_id") or ""
        eid = b.get("entity_id") or ""
        kunci = (sid or f"nama:{b.get('supplier_name') or ''}", eid)   # PP-22 — penyedia biaya masuk yang belum terdaftar: per namanya
        sen = to_cents(it["fin"]["outstanding"])
        bucket = ap_aging_bucket(it["days"], batas)
        r = rows.setdefault(kunci, {
            "supplier_id": sid, "supplier_name": b.get("supplier_name") or "—", "entity_id": eid,
            "bill_count": 0, "_sen": 0, "_aging": {k: 0 for k in AP_AGING_KEYS}, "_overdue": 0,
            "nearest_due": "", "max_days_past_due": 0, "held_count": 0, "_held": 0})
        r["bill_count"] += 1
        r["_sen"] += sen
        r["_aging"][bucket] += sen
        if it["days"] > 0:
            r["_overdue"] += sen
        r["max_days_past_due"] = max(r["max_days_past_due"], int(it["days"] or 0))
        if it["due"] and (not r["nearest_due"] or it["due"] < r["nearest_due"]):
            r["nearest_due"] = it["due"]
        if b.get("id") in holders:
            r["held_count"] += 1
            r["_held"] += sen
        tot_aging[bucket] += sen
        tot_sen += sen
    ump = await _pasangan_ump(scope_q, tuple(ump_ledgers))
    tambahan: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for (sid, eid), p in ump.items():
        if (sid, eid) in rows or not sid:
            continue
        if p["proses"] or await _ump_bersisa(sid, eid, p["dibayar"]):
            tambahan[(sid, eid)] = {
                "supplier_id": sid, "supplier_name": p["nama"] or "—", "entity_id": eid, "bill_count": 0, "_sen": 0,
                "_aging": {k: 0 for k in AP_AGING_KEYS}, "_overdue": 0, "nearest_due": "", "max_days_past_due": 0,
                "held_count": 0, "_held": 0}
    supplier_count = len({s for s, _ in rows})
    rows.update(tambahan)
    names = await _pt_names(sorted({e for _, e in rows}))
    sids = sorted({s for s, _ in rows if s and not s.startswith("nama:")})
    nama_kini = {s["id"]: s.get("name") or "" async for s in db.suppliers.find({"id": {"$in": sorted(
        {s for s, _ in tambahan})}}, {"_id": 0, "id": 1, "name": 1})} if tambahan else {}
    kind = {s["id"]: _vk.jenis(s) async for s in db.suppliers.find({"id": {"$in": sids}},
                                                                     {"_id": 0, "id": 1, "vendor_kind": 1})}
    out: List[Dict[str, Any]] = []
    tot_adv = tot_dn = 0
    for (kunci, eid), r in rows.items():
        sid = r["supplier_id"]
        kosong = {"advance": 0.0, "debit_notes": 0.0, "advance_count": 0, "debit_note_count": 0}
        cr = await _credits(sid, eid) if sid else kosong
        tot_adv += to_cents(cr["advance"])
        tot_dn += to_cents(cr["debit_notes"])
        out.append({
            "supplier_id": sid, "supplier_name": nama_kini.get(sid) or r["supplier_name"], "entity_id": eid,
            "vendor_kind": kind.get(sid, _vk.PRODUK),
            "entity_label": names.get(eid, eid), "bill_count": r["bill_count"],
            "outstanding": from_cents(r["_sen"]), "overdue": from_cents(r["_overdue"]),
            "aging": {k: from_cents(v) for k, v in r["_aging"].items()},
            "nearest_due": r["nearest_due"], "max_days_past_due": r["max_days_past_due"],
            "held_count": r["held_count"], "held_outstanding": from_cents(r["_held"]),
            "advance": cr["advance"], "advance_count": cr["advance_count"],
            "debit_notes": cr["debit_notes"], "debit_note_count": cr["debit_note_count"],
            "ump_proses": (ump.get((sid, eid)) or {}).get("proses", 0),   # G5 perbaikan akhir (I-3)
        })
    out.sort(key=lambda x: (-x["overdue"], -x["outstanding"], x["supplier_name"]))
    return {
        "rows": out,
        "aging_labels": ap_aging_labels(batas), "aging_batas": batas,
        "totals": {"outstanding": from_cents(tot_sen), "aging": {k: from_cents(v) for k, v in tot_aging.items()},
                   "overdue": from_cents(sum(v for k, v in tot_aging.items() if k != "not_due")),
                   "bill_count": len(items), "supplier_count": supplier_count, "row_count": len(out),
                   "advance": from_cents(tot_adv), "debit_notes": from_cents(tot_dn)},
    }


async def _tolerance(entity_id: str) -> Optional[float]:
    """Toleransi selisih bayar pemasok PT (`payment.variance_ap_tolerance_rupiah`), sama dengan rincian tagihan."""
    from services.config_resolver import resolve
    try:
        return round(float((await resolve("payment.variance_ap_tolerance_rupiah", {"entity_id": entity_id}))["value"]
                           or 0), 2)
    except Exception:  # noqa: BLE001 — pengaturan tak terbaca tidak boleh menggagalkan rincian
        return None


async def supplier_detail(supplier_id: str, scope_ids: List[str], scope_q: Dict[str, Any], *,
                          with_contra_bons: bool = True,
                          ledgers: Tuple[str, ...] = _vk.LEDGER) -> Optional[Dict[str, Any]]:
    """Rincian hutang satu pemasok di PT dalam cakupan: tagihan terbuka (umur, kontrabon pemegang, toleransi bayar),
    kontrabon terbuka (boleh dibayar sekarang atau belum), dan potongan belum dipakai. None = pemasok tidak ada.
    G4-C T8 — `scope_q` membawa saringan jenis hutang tagihan; `ledgers` = jenis hutang kontrabon yang ditampilkan
    (kontrabon berpotret `ap_ledger`, satu jenis per kontrabon, T7)."""
    from services import contra_bon_service as cbs
    from services.ap_payment_service import cb_payable_statuses
    from services import report_basis as rb
    from services.vendor_bill_service import AP_AGING_KEYS, ap_aging_labels, batas_umur_hutang, open_payables
    kolom = {"_id": 0, "id": 1, "name": 1, "code": 1, "entity_id": 1, "payment_term_code": 1, "status": 1}
    sup = await db.suppliers.find_one({"id": supplier_id}, kolom) or await db.makloons.find_one({"id": supplier_id}, kolom)   # PP-22 — mitra juga
    if not sup:
        return None
    items = await open_payables({**(scope_q or {}), "supplier_id": supplier_id})
    holders = await _holders([it["bill"].get("id", "") for it in items])
    if not with_contra_bons:
        # Review S5 (R-S5-03) — tanpa `contra_bon.view` hanya FAKTA "dipegang kontrabon" (alasan tidak bisa dibayar
        # langsung) yang dikirim; nomor, status, dan id kontrabonnya tidak (dulu bocor lewat baris tagihan).
        holders = {k: {"id": "", "number": "", "status": "", "status_label": ""} for k in holders}
    batas = await batas_umur_hutang(rb.pt_tunggal({"entity_id": {"$in": list(scope_ids)}} if scope_ids
                                                  else scope_q))   # G2-D — `ap.aging_buckets`
    bills = [_bill_row(it, holders.get(it["bill"].get("id", "")), batas) for it in items]
    bills.sort(key=lambda r: (r["due_date"] or "9999-99-99", r["bill_number"]))
    ents = sorted({b["entity_id"] for b in bills} | set(scope_ids or []))
    tol = {e: await _tolerance(e) for e in ents}
    for b in bills:
        b["payment_tolerance"] = tol.get(b["entity_id"])
    cbs_out: Optional[List[Dict[str, Any]]] = None
    if with_contra_bons:
        cbs_out = []
        pol_cache: Dict[str, Dict[str, Any]] = {}
        for cb in await cbs.list_contra_bons(scope_ids, "", supplier_id=supplier_id, limit=None):
            if cb.get("status") in _CB_CLOSED:
                continue
            if (_vk.BIAYA if cb.get("ap_ledger") == _vk.BIAYA else _vk.USAHA) not in ledgers:
                continue
            e = cb.get("entity_id") or ""
            if e not in pol_cache:
                pol_cache[e] = await cbs.policy(e)
            t = cb.get("totals") or {}
            cbs_out.append({
                "id": cb.get("id", ""), "number": cb.get("number", ""), "entity_id": e,
                "status": cb.get("status", ""), "status_label": cb.get("status_label", ""),
                "bill_count": len(cb.get("bills") or []), "net_payable": t.get("net_payable", 0),
                "deductions_total": t.get("deductions_total", 0), "outstanding": t.get("outstanding", 0),
                "payable": cb.get("status") in cb_payable_statuses(pol_cache[e]),
                "scheduled_date": (cb.get("schedule") or {}).get("date", ""),
            })
    credits: List[Dict[str, Any]] = []
    for e in ents:
        credits.extend((await _credits(supplier_id, e))["items"])
    names = await _pt_names(ents)
    aging = {k: 0 for k in AP_AGING_KEYS}
    for b in bills:
        aging[b["aging_bucket"]] += to_cents(b["outstanding"])
    sen = sum(to_cents(b["outstanding"]) for b in bills)
    return {
        "supplier": {k: sup.get(k) for k in ("id", "name", "code", "entity_id", "payment_term_code", "status")},
        "entities": [{"entity_id": e, "label": names.get(e, e)} for e in ents],
        "bills": bills, "contra_bons": cbs_out, "credits": credits,
        "aging_labels": ap_aging_labels(batas), "aging_batas": batas,
        "totals": {
            "outstanding": from_cents(sen), "bill_count": len(bills),
            "aging": {k: from_cents(v) for k, v in aging.items()},
            "overdue": from_cents(sum(v for k, v in aging.items() if k != "not_due")),
            "payable_direct": from_cents(sum(to_cents(b["outstanding"]) for b in bills if not b["contra_bon"] and b["jenis"] == "tagihan")),
            "held": from_cents(sum(to_cents(b["outstanding"]) for b in bills if b["contra_bon"])),
            "credits": from_cents(sum(to_cents(c.get("amount")) for c in credits)),
        },
    }
