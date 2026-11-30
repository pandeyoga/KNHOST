"""G5-A T3 (rancangan kartu pihak §6 E5, pendekatan B) — SATU pemeta jurnal → pihak.

Pemetaan jurnal → pelanggan (dulu `customer_statement_service._sumber`/`customer_of_journal`, CR-T5) dan jurnal →
pemasok (baru) di satu modul, dipakai rekening koran pelanggan, rekening koran gabungan & pemasok
(`party_statement_service`), dan kelak pengisi ID pihak saat posting, pengisi jurnal lama, serta cek harian (kartu pihak
Bagian 4). Aturan:

* Pemeta TIDAK PERNAH menebak: jurnal tanpa dokumen sumber (manual, impor) → "" ; jurnal milik banyak pihak (reklas
  pindah saldo uang muka pemasok satu PT) → "".
* Jurnal pembalik (`ref.reverses_entry_id`) mengikuti jurnal asalnya (+ `reversal: True`).
* Pemeta tidak pernah melempar galat karena data sumber hilang: dokumen tak ada → "".
* `cache` = kamus per panggilan daftar (`(koleksi, id) → dokumen`); `siapkan(...)` memuatnya sekaligus.

Bentuk jawaban `sumber_*`: `{customer_id|supplier_id, doc_type, doc_number, doc_id, trace_type[, reversal]}`.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

from db import db

DOC_SURAT_JALAN, DOC_KWITANSI, DOC_NOTA_KREDIT, DOC_PENYESUAIAN = "surat_jalan", "kwitansi", "nota_kredit", "penyesuaian"
DOC_NOTA_DENDA = "nota_denda"
DOC_LABEL = {DOC_SURAT_JALAN: "Surat jalan", DOC_KWITANSI: "Kwitansi", DOC_NOTA_KREDIT: "Nota kredit",
             DOC_PENYESUAIAN: "Penyesuaian", DOC_NOTA_DENDA: "Nota denda"}

#: Pesanan → pelanggan: jenis jurnal yang `source_id`-nya (sebelum ":") = id pesanan.
_LEWAT_PESANAN = {"sales_order": DOC_SURAT_JALAN, "advance_reclass": DOC_PENYESUAIAN,
                  "advance_reclass_reversal": DOC_PENYESUAIAN}
#: Dokumen ber-`customer_id` (atau ber-`order_id`): jenis jurnal → (koleksi, jenis baris, jenis Jejak Dokumen, isian nomor).
_LEWAT_DOKUMEN: Dict[str, Tuple[str, str, str, str]] = {
    "ar_receipt_deposit": ("ar_receipts", DOC_KWITANSI, "ar_receipt", "number"),
    "ar_receipt_deposit_void": ("ar_receipts", DOC_KWITANSI, "ar_receipt", "number"),
    "amendment_credit_note": ("credit_notes", DOC_NOTA_KREDIT, "credit_note", "number"),
    "amendment_debit_note": ("credit_notes", DOC_PENYESUAIAN, "credit_note", "number"),
    "sales_return": ("sales_returns", DOC_NOTA_KREDIT, "sales_return", "number"),
    "payment_variance_writeoff": ("payment_variance_decisions", DOC_PENYESUAIAN, "payment_variance", "number"),
    "payment_variance_alloc": ("payment_variance_decisions", DOC_PENYESUAIAN, "payment_variance", "number"),
    "payment_variance_reversal": ("payment_variance_decisions", DOC_PENYESUAIAN, "payment_variance", "number"),
    "finance_case": ("finance_cases", DOC_PENYESUAIAN, "finance_case", "number"),
    "store_credit_redeem": ("store_credit_redemptions", DOC_PENYESUAIAN, "", "number"),
    "penalty": ("penalties", DOC_NOTA_DENDA, "penalty", "number"),
    "penalty_reversal": ("penalties", DOC_NOTA_DENDA, "penalty", "number"),
    "penalty_payment": ("penalties", DOC_KWITANSI, "penalty", "number"),
}
_PROYEKSI = {"_id": 0, "id": 1, "number": 1, "customer_id": 1, "order_id": 1, "ref_type": 1, "ref_id": 1,
             "shipment_no": 1, "customer_name": 1, "holding_allocated": 1, "entity_id": 1,
             # G5-A T3 — isian pemeta pemasok (tagihan, kontrabon, retur beli, kasus, voucher, keputusan selisih)
             "supplier_id": 1, "supplier_name": 1, "bill_number": 1, "return_number": 1, "voucher_number": 1,
             "bill_id": 1, "deductions": 1,
             # G5 perbaikan akhir (C-1) — Uang Muka Pemasok (`supplier_prepayments`) & pemakaiannya (`uang_muka_pemakaian`)
             "pihak_id": 1, "pihak_nama": 1, "jenis": 1, "pintu": 1, "dokumen_jenis": 1, "dokumen_id": 1,
             "dokumen_nomor": 1}


async def _doc(coll: str, doc_id: Any, cache: Dict[Tuple[str, str], Any]) -> Optional[Dict[str, Any]]:
    key = (coll, str(doc_id or ""))
    if not key[1]:
        return None
    if key not in cache:
        cache[key] = await db[coll].find_one({"id": key[1]}, _PROYEKSI if coll != "journal_entries" else {"_id": 0})
    return cache[key]


async def _muat(coll: str, ids: Iterable[str], cache: Dict[Tuple[str, str], Any]) -> None:
    """Isi `cache` sekaligus untuk banyak id (satu kueri per 500)."""
    perlu = sorted({str(i) for i in ids if i and (coll, str(i)) not in cache})
    for i in range(0, len(perlu), 500):
        part = perlu[i:i + 500]
        for x in part:
            cache[(coll, x)] = None
        async for d in db[coll].find({"id": {"$in": part}}, _PROYEKSI):
            cache[(coll, d["id"])] = d


def _dasar(sid: Any) -> str:
    return str(sid or "").split(":")[0]


async def _pelanggan_pesanan(order_id: Any, cache) -> Tuple[str, Optional[Dict[str, Any]]]:
    o = await _doc("sales_orders", order_id, cache)
    return ((o or {}).get("customer_id") or ""), o


async def sumber_pelanggan(je: Dict[str, Any], cache: Dict[Tuple[str, str], Any],
                           depth: int = 0) -> Dict[str, Any]:
    """{customer_id, doc_type, doc_number, doc_id, trace_type} dokumen sumber satu jurnal (lihat kepala modul)."""
    ref = je.get("ref") or {}
    st = str(je.get("source_type") or "")
    sid = str(je.get("source_id") or "")
    out = {"customer_id": "", "doc_type": DOC_PENYESUAIAN, "doc_number": je.get("source_label") or je.get("number") or "",
           "doc_id": je.get("id") or "", "trace_type": "journal_entry"}
    asal = ref.get("reverses_entry_id")
    if asal and depth < 3:
        orig = await _doc("journal_entries", asal, cache)
        if orig:
            return {**await sumber_pelanggan(orig, cache, depth + 1), "reversal": True}
    if st == "shipment_revenue":
        shp = await _doc("shipments", sid, cache)
        cid, _o = await _pelanggan_pesanan(ref.get("order_id") or (shp or {}).get("order_id"), cache)
        return {**out, "customer_id": cid, "doc_type": DOC_SURAT_JALAN,
                "doc_number": je.get("source_label") or (shp or {}).get("shipment_no") or "", "doc_id": sid,
                "trace_type": "shipment"}
    if st in _LEWAT_PESANAN:
        cid, o = await _pelanggan_pesanan(ref.get("order_id") or _dasar(sid), cache)
        return {**out, "customer_id": cid, "doc_type": _LEWAT_PESANAN[st],
                "doc_number": (o or {}).get("number") or out["doc_number"], "doc_id": (o or {}).get("id") or "",
                "trace_type": "sales_order"}
    if st == "cash_transaction":
        txn = await _doc("cash_transactions", sid, cache) or {}
        rt, rid = txn.get("ref_type") or "", txn.get("ref_id") or ""
        if rt == "ar_receipt":
            rc = await _doc("ar_receipts", rid, cache) or {}
            return {**out, "customer_id": rc.get("customer_id") or "", "doc_type": DOC_KWITANSI,
                    "doc_number": rc.get("number") or out["doc_number"], "doc_id": rid, "trace_type": "ar_receipt"}
        if rt == "penalty":
            p = await _doc("penalties", rid, cache) or {}
            return {**out, "customer_id": p.get("customer_id") or "", "doc_type": DOC_KWITANSI,
                    "doc_number": p.get("number") or out["doc_number"], "doc_id": rid, "trace_type": "penalty"}
        if rt in ("sales_order", "order"):
            cid, o = await _pelanggan_pesanan(rid, cache)
            return {**out, "customer_id": cid, "doc_type": DOC_KWITANSI}
        return {**out, "customer_id": txn.get("customer_id") or ""}
    if st in ("cash_holding", "cash_holding_reversal"):
        rc = await _doc("ar_receipts", ref.get("receipt_id"), cache) or {}
        return {**out, "customer_id": rc.get("customer_id") or "", "doc_type": DOC_KWITANSI,
                "doc_number": rc.get("number") or out["doc_number"], "doc_id": rc.get("id") or "",
                "trace_type": "ar_receipt" if rc else "journal_entry"}
    if st == "bank_holding_alloc":
        line_id, _, item_id = sid.partition(":")
        ln = await _doc("bank_statement_lines", line_id, cache) or {}
        item = next((a for a in ln.get("holding_allocated") or [] if a.get("id") == item_id), {})
        cid, _o = await _pelanggan_pesanan(item.get("order_id"), cache)
        return {**out, "customer_id": cid, "doc_type": DOC_KWITANSI}
    if st in _LEWAT_DOKUMEN:
        coll, jenis, trace, fld = _LEWAT_DOKUMEN[st]
        d = await _doc(coll, _dasar(sid), cache) or {}
        cid = d.get("customer_id") or ""
        if not cid:
            cid, _o = await _pelanggan_pesanan(d.get("order_id") or ref.get("order_id"), cache)
        return {**out, "customer_id": cid, "doc_type": jenis, "doc_number": d.get(fld) or out["doc_number"],
                "doc_id": (d.get("id") or _dasar(sid)) if trace else out["doc_id"],
                "trace_type": trace or "journal_entry"}
    # cadangan: rujukan umum di jurnal (bukan jurnal manual tanpa rujukan)
    if ref.get("customer_id"):
        return {**out, "customer_id": str(ref["customer_id"])}
    if ref.get("order_id"):
        cid, _o = await _pelanggan_pesanan(ref["order_id"], cache)
        return {**out, "customer_id": cid}
    if ref.get("receipt_id"):
        rc = await _doc("ar_receipts", ref["receipt_id"], cache) or {}
        return {**out, "customer_id": rc.get("customer_id") or "", "doc_type": DOC_KWITANSI}
    return out


async def customer_of_journal(je: Dict[str, Any], cache: Optional[Dict[Tuple[str, str], Any]] = None) -> str:
    """SATU-SATUNYA pemetaan jurnal → pelanggan (id, atau "" bila tidak terpetakan). `cache` = per panggilan daftar."""
    return (await sumber_pelanggan(je, cache if cache is not None else {}))["customer_id"]


async def siapkan_pelanggan(journals: List[Dict[str, Any]], cache: Dict[Tuple[str, str], Any]) -> None:
    """Muat sekaligus dokumen sumber yang paling sering (surat jalan, kas, kwitansi, pesanan, nota)."""
    by: Dict[str, set] = {}
    for je in journals:
        st, sid = je.get("source_type"), str(je.get("source_id") or "")
        if st == "shipment_revenue":
            by.setdefault("shipments", set()).add(sid)
        elif st == "cash_transaction":
            by.setdefault("cash_transactions", set()).add(sid)
        elif st in _LEWAT_DOKUMEN:
            by.setdefault(_LEWAT_DOKUMEN[st][0], set()).add(_dasar(sid))
        oid = (je.get("ref") or {}).get("order_id")
        if oid:
            by.setdefault("sales_orders", set()).add(oid)
    for coll in ("shipments", "cash_transactions", "credit_notes", "sales_returns", "penalties"):
        await _muat(coll, by.get(coll, ()), cache)
    rc = {d.get("ref_id") for (c, _), d in cache.items() if c == "cash_transactions" and d
          and d.get("ref_type") == "ar_receipt"}
    await _muat("ar_receipts", (by.get("ar_receipts") or set()) | rc, cache)
    so = set(by.get("sales_orders") or ()) | {d.get("order_id") for (c, _), d in cache.items()
                                               if c in ("shipments", "credit_notes", "sales_returns") and d}
    await _muat("sales_orders", so, cache)

# ─── Pemasok (G5-A T3) ──────────────────────────────────────────────────────────────────────────────────────────────
#: Jenis baris rekening koran pemasok.
DOC_TAGIHAN, DOC_BAYAR, DOC_UANG_MUKA, DOC_KONTRABON = "tagihan", "pembayaran", "uang_muka", "kontrabon"
DOC_RETUR_BELI, DOC_KASUS = "retur_beli", "kasus"
#: G5 perbaikan akhir (C-1) — potongan uang muka saat bayar tagihan / faktur jasa makloon, dan jaminan vendor biaya
#: (dibayar, dikembalikan, hangus). Baris jaminan ditulis di bagian tersendiri rekening koran (tidak ikut posisi bersih).
DOC_POTONGAN, DOC_JAMINAN = "potongan_uang_muka", "jaminan"
DOC_LABEL_PEMASOK = {DOC_TAGIHAN: "Tagihan", DOC_BAYAR: "Pembayaran", DOC_UANG_MUKA: "Uang muka",
                     DOC_KONTRABON: "Kontrabon", DOC_RETUR_BELI: "Retur beli", DOC_KASUS: "Kasus keuangan",
                     DOC_PENYESUAIAN: "Penyesuaian", DOC_POTONGAN: "Potongan uang muka", DOC_JAMINAN: "Jaminan"}
#: Jurnal milik banyak pemasok sekaligus (reklas pindah saldo uang muka pemasok satu PT, Kas & Bank 4) — tidak dipetakan.
CAMPURAN_PEMASOK = frozenset({"pindah_uang_muka_pemasok"})
#: kas `ref_type` → (koleksi dokumen, jenis baris, jenis Jejak, isian nomor). Jenis Jejak "" = dokumen tanpa Jejak
#: Dokumen (baris menunjuk jurnalnya).
_KAS_PEMASOK: Dict[str, Tuple[str, str, str, str]] = {
    "vendor_bill": ("vendor_bills", DOC_BAYAR, "vendor_bill", "bill_number"),
    "ap_advance": ("vendor_bills", DOC_UANG_MUKA, "vendor_bill", "bill_number"),
    "contra_bon": ("contra_bons", DOC_KONTRABON, "contra_bon", "number"),
    "finance_case": ("finance_cases", DOC_KASUS, "finance_case", "number"),
    "landed_cost_voucher": ("landed_cost_vouchers", DOC_BAYAR, "landed_cost", "voucher_number"),
    "purchase_return": ("purchase_returns", DOC_RETUR_BELI, "purchase_return", "return_number"),
    # G5 perbaikan akhir (C-1) — kas bayar Uang Muka Pemasok (rujukan = id UMP) dan kas pengembalian UMP (rujukan = id
    # pemakaian `kembali`); pihak = `pihak_id` dokumennya.
    "supplier_prepayment": ("supplier_prepayments", DOC_UANG_MUKA, "", "number"),
    "supplier_prepayment_return": ("uang_muka_pemakaian", DOC_UANG_MUKA, "", "dokumen_nomor"),
}
#: jurnal `source_type` → (koleksi, jenis baris, jenis Jejak, isian nomor) — `source_id` (sebelum ":") = id dokumen.
_LEWAT_DOKUMEN_PEMASOK: Dict[str, Tuple[str, str, str, str]] = {
    "vendor_bill": ("vendor_bills", DOC_TAGIHAN, "vendor_bill", "bill_number"),
    "vendor_bill_reversal": ("vendor_bills", DOC_TAGIHAN, "vendor_bill", "bill_number"),
    "contra_bon_deduction": ("contra_bons", DOC_KONTRABON, "contra_bon", "number"),
    "purchase_return": ("purchase_returns", DOC_RETUR_BELI, "purchase_return", "return_number"),
    "finance_case": ("finance_cases", DOC_KASUS, "finance_case", "number"),
    "landed_cost": ("landed_cost_vouchers", DOC_TAGIHAN, "landed_cost", "voucher_number"),
    "ap_variance_writeoff": ("payment_variance_decisions", DOC_PENYESUAIAN, "payment_variance", "number"),
    # G5 perbaikan akhir (C-1) — jurnal pemakaian uang muka (potongan tagihan/faktur jasa, jaminan hangus) & pembaliknya
    # (pembalik juga mengikuti jurnal asal lewat `ref.reverses_entry_id`).
    "uang_muka_pemakaian": ("uang_muka_pemakaian", DOC_UANG_MUKA, "", "dokumen_nomor"),
    "uang_muka_pemakaian_reversal": ("uang_muka_pemakaian", DOC_UANG_MUKA, "", "dokumen_nomor"),
}


async def _pemasok_dokumen(coll: str, doc_id: str, cache: Dict[Tuple[str, str], Any]) -> Tuple[str, Dict[str, Any]]:
    """(id pemasok, dokumen) — keputusan selisih hutang menunjuk tagihannya (`bill_id`); Uang Muka Pemasok & pemakaiannya
    memakai `pihak_id` (G5 perbaikan akhir C-1)."""
    d = await _doc(coll, doc_id, cache) or {}
    sid = d.get("supplier_id") or d.get("pihak_id") or ""
    if not sid and d.get("bill_id"):
        sid = ((await _doc("vendor_bills", d["bill_id"], cache)) or {}).get("supplier_id") or ""
    return sid, d


async def _baris_uang_muka(coll: str, d: Dict[str, Any], hasil: Dict[str, Any],
                           cache: Dict[Tuple[str, str], Any]) -> Dict[str, Any]:
    """G5 perbaikan akhir (C-1) — jenis baris dokumen uang muka pemasok: jaminan (UMP jenis jaminan, pengembaliannya,
    hangus) → `DOC_JAMINAN`; potongan tagihan/faktur jasa → `DOC_POTONGAN` menunjuk tagihannya (Jejak Dokumen tagihan)."""
    if not d:
        return hasil
    if coll == "supplier_prepayments":
        return {**hasil, "doc_type": DOC_JAMINAN} if d.get("jenis") == "jaminan" else hasil
    if coll != "uang_muka_pemakaian":
        return hasil
    pintu = d.get("pintu") or ""
    if pintu in ("bayar_tagihan", "faktur_makloon"):
        ada = d.get("dokumen_jenis") == "vendor_bill" and d.get("dokumen_id")
        return {**hasil, "doc_type": DOC_POTONGAN,
                **({"doc_id": d["dokumen_id"], "trace_type": "vendor_bill"} if ada else {})}
    if pintu == "hangus":
        return {**hasil, "doc_type": DOC_JAMINAN}
    if pintu == "kembali" and d.get("dokumen_jenis") == "supplier_prepayment":
        u = await _doc("supplier_prepayments", d.get("dokumen_id"), cache) or {}
        if u.get("jenis") == "jaminan":
            return {**hasil, "doc_type": DOC_JAMINAN}
    return hasil


async def sumber_pemasok(je: Dict[str, Any], cache: Dict[Tuple[str, str], Any], depth: int = 0) -> Dict[str, Any]:
    """{supplier_id, doc_type, doc_number, doc_id, trace_type[, reversal]} dokumen sumber satu jurnal sisi hutang."""
    ref = je.get("ref") or {}
    st = str(je.get("source_type") or "")
    sid = str(je.get("source_id") or "")
    out = {"supplier_id": "", "doc_type": DOC_PENYESUAIAN, "doc_number": je.get("source_label") or je.get("number") or "",
           "doc_id": je.get("id") or "", "trace_type": "journal_entry"}
    asal = ref.get("reverses_entry_id")
    if asal and depth < 3:
        orig = await _doc("journal_entries", asal, cache)
        if orig:
            return {**await sumber_pemasok(orig, cache, depth + 1), "reversal": True}
    if st in CAMPURAN_PEMASOK:
        return out
    if st in ("cash_transaction", "cash_transaction_void"):
        txn = await _doc("cash_transactions", sid, cache) or {}
        rt, rid = txn.get("ref_type") or "", txn.get("ref_id") or ""
        if rt in _KAS_PEMASOK:
            coll, jenis, trace, fld = _KAS_PEMASOK[rt]
            pid, d = await _pemasok_dokumen(coll, rid, cache)
            hasil = {**out, "supplier_id": pid, "doc_type": jenis, "doc_number": d.get(fld) or out["doc_number"],
                     "doc_id": rid if d and trace else out["doc_id"],
                     "trace_type": trace if d and trace else "journal_entry"}
            return await _baris_uang_muka(coll, d, hasil, cache)
        return {**out, "supplier_id": txn.get("supplier_id") or ""}
    if st in _LEWAT_DOKUMEN_PEMASOK:
        coll, jenis, trace, fld = _LEWAT_DOKUMEN_PEMASOK[st]
        pid, d = await _pemasok_dokumen(coll, _dasar(sid), cache)
        hasil = {**out, "supplier_id": pid, "doc_type": jenis, "doc_number": d.get(fld) or out["doc_number"],
                 "doc_id": (d.get("id") or _dasar(sid)) if d and trace else out["doc_id"],
                 "trace_type": trace if d and trace else "journal_entry"}
        return await _baris_uang_muka(coll, d, hasil, cache)
    if ref.get("supplier_id"):
        return {**out, "supplier_id": str(ref["supplier_id"])}
    if ref.get("bill_id"):
        pid, _d = await _pemasok_dokumen("vendor_bills", ref["bill_id"], cache)
        return {**out, "supplier_id": pid}
    return out


async def supplier_of_journal(je: Dict[str, Any], cache: Optional[Dict[Tuple[str, str], Any]] = None) -> str:
    """SATU-SATUNYA pemetaan jurnal → pemasok (id, atau "" bila tidak terpetakan / campuran)."""
    return (await sumber_pemasok(je, cache if cache is not None else {}))["supplier_id"]


async def siapkan_pemasok(journals: List[Dict[str, Any]], cache: Dict[Tuple[str, str], Any]) -> None:
    """Muat sekaligus dokumen sumber yang paling sering (kas, tagihan, kontrabon, retur beli, kasus)."""
    by: Dict[str, set] = {}
    for je in journals:
        st, sid = je.get("source_type"), str(je.get("source_id") or "")
        if st in ("cash_transaction", "cash_transaction_void"):
            by.setdefault("cash_transactions", set()).add(sid)
        elif st in _LEWAT_DOKUMEN_PEMASOK:
            by.setdefault(_LEWAT_DOKUMEN_PEMASOK[st][0], set()).add(_dasar(sid))
    await _muat("cash_transactions", by.get("cash_transactions", ()), cache)
    for (c, _), d in list(cache.items()):
        if c == "cash_transactions" and d and d.get("ref_type") in _KAS_PEMASOK:
            by.setdefault(_KAS_PEMASOK[d["ref_type"]][0], set()).add(d.get("ref_id") or "")
    for coll in ("vendor_bills", "contra_bons", "purchase_returns", "finance_cases", "landed_cost_vouchers",
                 "payment_variance_decisions", "supplier_prepayments", "uang_muka_pemakaian"):
        await _muat(coll, by.get(coll, ()), cache)
    ump = {d.get("dokumen_id") for (c, _), d in cache.items() if c == "uang_muka_pemakaian" and d
           and d.get("dokumen_jenis") == "supplier_prepayment"}
    await _muat("supplier_prepayments", ump, cache)
    tagihan = {d.get("bill_id") for (c, _), d in cache.items() if c == "payment_variance_decisions" and d}
    await _muat("vendor_bills", tagihan, cache)
