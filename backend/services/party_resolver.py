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
                  "advance_reclass_reversal": DOC_PENYESUAIAN, "uang_muka_ditandai": DOC_PENYESUAIAN}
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
#: G6-D putaran 1 (tinjauan T2 I1) — kas `ref_type` sisi pelanggan → koleksi dokumen ber-`customer_id`, dicoba berurutan:
#: pengembalian dana pelanggan (`ar_refund`: kasus "kembalikan dari uang muka", Dr 2-1400, atau refund keputusan selisih
#: bayar) dan kas kasus keuangan (`finance_case`: cairkan saldo kredit Dr 2-1450, dll.; kasus pemasok → pemeta pemasok).
_KAS_PELANGGAN: Dict[str, Tuple[str, ...]] = {"ar_refund": ("finance_cases", "payment_variance_decisions"),
                                               "finance_case": ("finance_cases",)}
_PROYEKSI = {"_id": 0, "id": 1, "number": 1, "customer_id": 1, "order_id": 1, "ref_type": 1, "ref_id": 1,
             "shipment_no": 1, "customer_name": 1, "holding_allocated": 1, "entity_id": 1,
             # G5-A T3 — isian pemeta pemasok (tagihan, kontrabon, retur beli, kasus, voucher, keputusan selisih)
             "supplier_id": 1, "supplier_name": 1, "bill_number": 1, "return_number": 1, "voucher_number": 1,
             "bill_id": 1, "deductions": 1,
             # G5 perbaikan akhir (C-1) — Uang Muka Pemasok (`supplier_prepayments`) & pemakaiannya (`uang_muka_pemakaian`)
             "pihak_id": 1, "pihak_nama": 1, "jenis": 1, "pintu": 1, "dokumen_jenis": 1, "dokumen_id": 1,
             "dokumen_nomor": 1,
             # G6-D T2 — langkah SPK makloon, perbaikan di mitra
             "steps.seq": 1, "steps.makloon_id": 1, "partner_id": 1,
             "partner_type": 1, "employee_id": 1, "pemegang": 1, "cash_advance_id": 1,
             # G6-D putaran 1 — kas opname & dokumen opname (kekurangan kas → piutang karyawan 1-1290)
             "karyawan_id": 1}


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
    """{customer_id, doc_type, doc_number, doc_id, trace_type} dokumen sumber satu jurnal (lihat kepala modul).

    G6-D T2 — ID pelanggan yang disepakati baris jurnal (`pihak_baris`, dicap pintu posting / pemanggil / skrip jurnal
    lama) dipakai lebih dulu; dokumen sumber tetap memberi jenis, nomor, dan Jejak. Hasilnya sama untuk jurnal yang
    dicap dari dokumen yang sama (rekening koran identik sebelum/sesudah isi jurnal lama)."""
    src = await _sumber_pelanggan_dokumen(je, cache, depth)
    pid = pihak_baris(je, "pelanggan")
    out = {**src, "customer_id": pid} if pid and pid != src["customer_id"] else src
    # PLG-T12 — pelanggan yang sudah digabung dibaca sebagai tujuan akhir gabungnya (jurnal tidak ditulis ulang).
    akhir = await _alias(out["customer_id"], cache)
    return {**out, "customer_id": akhir} if akhir != out["customer_id"] else out


async def _alias(customer_id: str, cache: Dict[Tuple[str, str], Any]) -> str:
    """`customer_merge_refs.alias_pelanggan` satu id, berbekal `cache` (diisi sekaligus oleh `siapkan_pelanggan`)."""
    if not customer_id:
        return customer_id
    key = ("_alias_pelanggan", customer_id)
    if key not in cache:
        from services.customer_merge_refs import alias_pelanggan
        cache[key] = (await alias_pelanggan([customer_id])).get(customer_id, customer_id)
    return cache[key]


async def _siapkan_alias(journals: List[Dict[str, Any]], cache: Dict[Tuple[str, str], Any]) -> None:
    """Alias semua id pelanggan yang mungkin dibaca (pihak baris, dokumen sumber termuat, `ref.customer_id`) sekaligus."""
    from services.customer_merge_refs import alias_pelanggan
    ids = {str(ln.get("party_id")) for je in journals for ln in je.get("lines") or []
           if ln.get("party_type") == "pelanggan" and ln.get("party_id")}
    ids |= {str((je.get("ref") or {}).get("customer_id")) for je in journals if (je.get("ref") or {}).get("customer_id")}
    ids |= {str(d.get("customer_id")) for k, d in list(cache.items())
            if isinstance(k, tuple) and not str(k[0]).startswith("_") and isinstance(d, dict) and d.get("customer_id")}
    ids = {i for i in ids if ("_alias_pelanggan", i) not in cache}
    if not ids:
        return
    peta = await alias_pelanggan(ids)
    for i in ids:
        cache[("_alias_pelanggan", i)] = peta.get(i, i)


async def _sumber_pelanggan_dokumen(je: Dict[str, Any], cache: Dict[Tuple[str, str], Any],
                                    depth: int = 0) -> Dict[str, Any]:
    """Pemetaan dari DOKUMEN sumber saja (tanpa melihat ID pihak di baris)."""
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
        for coll in _KAS_PELANGGAN.get(rt, ()):   # G6-D putaran 1 — kas kasus / pengembalian dana pelanggan
            d = await _doc(coll, rid, cache)
            if d:
                # kas menyimpan pelanggan yang uangnya keluar (aksi kasus) — lebih tepat dari pelanggan kasus
                cid = txn.get("customer_id") or d.get("customer_id") or ""
                if not cid:
                    cid, _o = await _pelanggan_pesanan(d.get("order_id"), cache)
                return {**out, "customer_id": cid, "doc_type": DOC_PENYESUAIAN,
                        "doc_number": d.get("number") or out["doc_number"], "doc_id": rid,
                        "trace_type": "finance_case" if coll == "finance_cases" else "payment_variance"}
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
        if not cid:   # G6-D T2 — jurnal terbit sebelum dokumennya (tebus/sesuaikan saldo kredit): pihak dari pemanggil
            cid = str(ref.get("customer_id") or "")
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
    if ref.get("return_id"):   # G6-D T2 — ongkir retur ditagih ke pelanggan (`return_logistics`)
        rt = await _doc("sales_returns", ref["return_id"], cache) or {}
        cid = rt.get("customer_id") or ""
        if not cid:
            cid, _o = await _pelanggan_pesanan(rt.get("order_id"), cache)
        return {**out, "customer_id": cid, "doc_type": DOC_PENYESUAIAN,
                "doc_number": rt.get("number") or out["doc_number"]}
    return out


def pihak_baris(je: Dict[str, Any], jenis: str) -> str:
    """G6-D T2 — ID pihak `jenis` yang DISEPAKATI semua baris berpihak jurnal itu (satu id), selain itu "". Baris tanpa
    pihak tidak membatalkan kesepakatan; dua id berbeda = jurnal campuran → pemeta dokumen yang memutus."""
    ids = {str(ln.get("party_id")) for ln in je.get("lines") or []
           if ln.get("party_type") == jenis and ln.get("party_id")}
    return next(iter(ids)) if len(ids) == 1 else ""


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
    kasus = {d.get("ref_id") for (c, _), d in list(cache.items()) if c == "cash_transactions" and d
             and d.get("ref_type") in _KAS_PELANGGAN}
    for coll in ("finance_cases", "payment_variance_decisions"):
        await _muat(coll, kasus, cache)
    so = set(by.get("sales_orders") or ()) | {d.get("order_id") for (c, _), d in cache.items()
                                               if c in ("shipments", "credit_notes", "sales_returns") and d}
    await _muat("sales_orders", so, cache)
    await _siapkan_alias(journals, cache)   # PLG-T12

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
    # G6-D putaran 1 — kas bayar voucher biaya masuk ber-`ref_type="landed_cost"` (routers/landed_cost.py); kunci lama
    # `landed_cost_voucher` tidak pernah dipakai kas. Penyedia jasa teks bebas → `KAS_TAK_TERDAFTAR`.
    "landed_cost": ("landed_cost_vouchers", DOC_BAYAR, "landed_cost", "voucher_number"),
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
    "finance_case_reversal": ("finance_cases", DOC_KASUS, "finance_case", "number"),   # P1-F
    "landed_cost": ("landed_cost_vouchers", DOC_TAGIHAN, "landed_cost", "voucher_number"),
    "ap_variance_writeoff": ("payment_variance_decisions", DOC_PENYESUAIAN, "payment_variance", "number"),
    # G5 perbaikan akhir (C-1) — jurnal pemakaian uang muka (potongan tagihan/faktur jasa, jaminan hangus) & pembaliknya
    # (pembalik juga mengikuti jurnal asal lewat `ref.reverses_entry_id`).
    "uang_muka_pemakaian": ("uang_muka_pemakaian", DOC_UANG_MUKA, "", "dokumen_nomor"),
    "uang_muka_pemakaian_reversal": ("uang_muka_pemakaian", DOC_UANG_MUKA, "", "dokumen_nomor"),
    # G6-D T2 — makloon: tagihan jasa (`source_id` = tagihan; `supplier_id` = id mitra), faktur jasa dicocokkan,
    # perbaikan di mitra (Cr hutang ke mitra, `partner_id`).
    "subcon_service": ("vendor_bills", DOC_TAGIHAN, "vendor_bill", "bill_number"),
    "subcon_service_invoice": ("vendor_bills", DOC_TAGIHAN, "vendor_bill", "bill_number"),
    # Gabung G6-B × G6-D — selisih faktur jasa makloon (MK-2, O9-2 b): `source_id` = id tagihan jasa; Cr/Dr 2-1100 → pihak
    # = mitra di tagihan itu.
    "subcon_invoice_variance": ("vendor_bills", DOC_TAGIHAN, "vendor_bill", "bill_number"),
    "repair_order": ("repair_orders", DOC_TAGIHAN, "", "number"),
    "repair_order_reklas": ("repair_orders", DOC_TAGIHAN, "", "number"),   # P1-A
}
#: G6-D T2 — jurnal makloon ber-`source_id` = `{SPK}:{langkah}[:bagian]`: pihak = mitra langkah itu.
_LEWAT_LANGKAH_MAKLOON = {"makloon_claim": DOC_PENYESUAIAN, "makloon_material_loss": DOC_PENYESUAIAN}


async def _pemasok_dokumen(coll: str, doc_id: str, cache: Dict[Tuple[str, str], Any]) -> Tuple[str, Dict[str, Any]]:
    """(id pemasok, dokumen) — keputusan selisih hutang menunjuk tagihannya (`bill_id`); Uang Muka Pemasok & pemakaiannya
    memakai `pihak_id` (pemasok atau mitra makloon; G5 perbaikan akhir C-1); perbaikan di mitra memakai `partner_id` (G6-D)."""
    d = await _doc(coll, doc_id, cache) or {}
    sid = d.get("supplier_id") or d.get("pihak_id") or ""
    if not sid and d.get("partner_type") == "makloon":
        sid = d.get("partner_id") or ""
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


async def _mitra_langkah(sid: str, cache: Dict[Tuple[str, str], Any]) -> Tuple[str, Dict[str, Any]]:
    """(id mitra, SPK) dari `source_id` `{SPK}:{langkah}[:…]`; langkah tidak ada → "" (tidak menebak)."""
    bagian = str(sid or "").split(":")
    mko = await _doc("makloon_orders", bagian[0], cache) or {}
    try:
        seq = int(bagian[1]) if len(bagian) > 1 else None
    except ValueError:
        seq = None
    langkah = next((s for s in mko.get("steps") or [] if seq is not None and int(s.get("seq") or 0) == seq), {})
    return langkah.get("makloon_id") or "", mko


async def sumber_pemasok(je: Dict[str, Any], cache: Dict[Tuple[str, str], Any], depth: int = 0) -> Dict[str, Any]:
    """{supplier_id, doc_type, doc_number, doc_id, trace_type[, reversal]} dokumen sumber satu jurnal sisi hutang.

    G6-D T2 — ID pemasok yang disepakati baris jurnal (`pihak_baris`) dipakai lebih dulu (lihat `sumber_pelanggan`)."""
    src = await _sumber_pemasok_dokumen(je, cache, depth)
    pid = pihak_baris(je, "pemasok")
    return {**src, "supplier_id": pid} if pid and pid != src["supplier_id"] else src


async def _sumber_pemasok_dokumen(je: Dict[str, Any], cache: Dict[Tuple[str, str], Any],
                                  depth: int = 0) -> Dict[str, Any]:
    """Pemetaan sisi hutang dari DOKUMEN sumber saja."""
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
    if st in _LEWAT_LANGKAH_MAKLOON:   # G6-D T2 — klaim potong bon / susut potong tagihan jasa mitra
        pid, mko = await _mitra_langkah(sid, cache)
        return {**out, "supplier_id": pid, "doc_type": _LEWAT_LANGKAH_MAKLOON[st],
                "doc_number": mko.get("number") or out["doc_number"]}
    if ref.get("supplier_id"):
        return {**out, "supplier_id": str(ref["supplier_id"])}
    if ref.get("bill_id") or ref.get("vendor_bill_id"):   # G6-D T2 — `vendor_bill_id` jurnal jasa makloon GR/IR
        pid, _d = await _pemasok_dokumen("vendor_bills", ref.get("bill_id") or ref["vendor_bill_id"], cache)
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
        elif st in _LEWAT_LANGKAH_MAKLOON:
            by.setdefault("makloon_orders", set()).add(_dasar(sid))
    await _muat("cash_transactions", by.get("cash_transactions", ()), cache)
    for (c, _), d in list(cache.items()):
        if c == "cash_transactions" and d and d.get("ref_type") in _KAS_PEMASOK:
            by.setdefault(_KAS_PEMASOK[d["ref_type"]][0], set()).add(d.get("ref_id") or "")
    for coll in ("vendor_bills", "contra_bons", "purchase_returns", "finance_cases", "landed_cost_vouchers",
                 "payment_variance_decisions", "supplier_prepayments", "uang_muka_pemakaian", "repair_orders",
                 "makloon_orders"):
        await _muat(coll, by.get(coll, ()), cache)
    ump = {d.get("dokumen_id") for (c, _), d in cache.items() if c == "uang_muka_pemakaian" and d
           and d.get("dokumen_jenis") == "supplier_prepayment"}
    await _muat("supplier_prepayments", ump, cache)
    tagihan = {d.get("bill_id") for (c, _), d in cache.items() if c == "payment_variance_decisions" and d}
    await _muat("vendor_bills", tagihan, cache)


# ─── Karyawan (G6-D T10) ────────────────────────────────────────────────────────────────────────────────────────────
#: G6-D T10 — kas `ref_type` → cara menemukan karyawan: klaim reimbursement (`employee_id`), PD (`pemegang` berjenis
#: karyawan), LPJ (rujukan LPJ → PD induk).
_KAS_KARYAWAN = {"reimbursement_claim": "klaim", "cash_advance": "pd", "cash_advance_return": "lpj",
                 "reimburse_payable": "lpj", "cash_count": "opname", "cash_advance_full_return": "pd", "cash_count_repay": "opname"}


async def _karyawan_pd(pd_id: Any, cache: Dict[Tuple[str, str], Any]) -> str:
    pd = await _doc("cash_advances", pd_id, cache) or {}
    pemegang = pd.get("pemegang") or {}
    return str(pemegang.get("id") or "") if pemegang.get("jenis") == "karyawan" else ""


async def _karyawan_lpj(stl_id: Any, cache: Dict[Tuple[str, str], Any]) -> str:
    stl = await _doc("cash_advance_settlements", stl_id, cache) or {}
    return await _karyawan_pd(stl.get("cash_advance_id"), cache)


async def sumber_karyawan(je: Dict[str, Any], cache: Dict[Tuple[str, str], Any], depth: int = 0) -> str:
    """G6-D T10 — ID karyawan pemilik baris akun pihak karyawan (akun OPSIONAL: uang muka karyawan, hutang reimburse,
    piutang kekurangan kas), atau "" (pemegang PD berjenis pengguna, dokumen hilang: tidak menebak). Pembalik mengikuti
    jurnal asal. Kas opname (`cash_count`) menyimpan karyawan di `karyawan_id` (pembaca lain tetap `employee_id`)."""
    ref = je.get("ref") or {}
    asal = ref.get("reverses_entry_id")
    if asal and depth < 3:
        orig = await _doc("journal_entries", asal, cache)
        if orig:
            return pihak_baris(orig, "karyawan") or await sumber_karyawan(orig, cache, depth + 1)
    st, sid = str(je.get("source_type") or ""), _dasar(je.get("source_id"))
    if st in ("reimbursement_claim", "reimbursement_claim_reversal"):
        return str(((await _doc("reimbursement_claims", sid, cache)) or {}).get("employee_id") or "")
    if st == "petty_cash_settlement":
        return await _karyawan_lpj(sid, cache)
    if st in ("cash_transaction", "cash_transaction_void", "cash_transaction_reversal"):
        txn = await _doc("cash_transactions", sid, cache) or {}
        cara, rid = _KAS_KARYAWAN.get(txn.get("ref_type") or ""), txn.get("ref_id") or ""
        if cara == "klaim":
            return str(((await _doc("reimbursement_claims", rid, cache)) or {}).get("employee_id") or "")
        if cara == "pd":
            return await _karyawan_pd(rid, cache)
        if cara == "lpj":
            return await _karyawan_lpj(rid, cache)
        if cara == "opname":   # putaran 1 (tinjauan T10 I1) — kas opname menyimpan `karyawan_id`; kas lama → dokumen
            return str(txn.get("karyawan_id") or ((await _doc("cash_counts", rid, cache)) or {}).get("karyawan_id")
                       or txn.get("employee_id") or "")
        return str(txn.get("employee_id") or txn.get("karyawan_id") or "")
    return str(ref.get("employee_id") or "")


async def karyawan_of_journal(je: Dict[str, Any], cache: Optional[Dict[Tuple[str, str], Any]] = None) -> str:
    """ID karyawan baris akun pihak karyawan: disepakati baris jurnal lebih dulu, selain itu dokumen sumber."""
    return pihak_baris(je, "karyawan") or await sumber_karyawan(je, cache if cache is not None else {})


# ─── Klasifikasi jenis jurnal & cap pihak per baris (G6-D T2) ───────────────────────────────────────────────────────
#: Kelas jenis jurnal otomatis (`source_type`) untuk penjaga INV-PIHAK-01 (`scripts/guardrails/verify_party_journal.py`):
#: `pelanggan` / `pemasok` / `karyawan` — pihaknya dari dokumen sumber jenis itu; `kas` — kas: pihak menurut `ref_type`
#: dokumen kas (kwitansi, tagihan, UMP, PD, …); `kasus` — kasus keuangan (pelanggan atau pemasok); `campuran` — satu
#: jurnal milik banyak pihak, tidak dipetakan (reklas pindah saldo uang muka pemasok per PT); `tak_terdaftar` — pihaknya
#: bukan pihak terdaftar (biaya masuk: penyedia jasa teks bebas); `tanpa` — tidak menyentuh akun pihak; `manual` — jurnal
#: manual / reklas akun penampung (pihak dari pengisi); `pembalik` — pembalik manual (mengikuti jurnal asalnya).
KELAS = ("pelanggan", "pemasok", "karyawan", "kas", "kasus", "campuran", "tak_terdaftar", "tanpa", "manual", "pembalik")
KLASIFIKASI: Dict[str, str] = {
    # pelanggan
    "shipment_revenue": "pelanggan", "sales_order": "pelanggan", "advance_reclass": "pelanggan",
    "uang_muka_ditandai": "pelanggan",
    "ar_receipt_deposit": "pelanggan", "amendment_credit_note": "pelanggan", "amendment_debit_note": "pelanggan",
    "sales_return": "pelanggan", "payment_variance_writeoff": "pelanggan", "payment_variance_alloc": "pelanggan",
    "payment_variance_reversal": "pelanggan", "store_credit_redeem": "pelanggan", "store_credit_adjust": "pelanggan",
    "penalty": "pelanggan", "penalty_payment": "pelanggan", "cash_holding": "pelanggan",
    "bank_holding_alloc": "pelanggan", "return_logistics": "pelanggan",
    # pemasok (termasuk mitra makloon)
    "vendor_bill": "pemasok", "contra_bon_deduction": "pemasok", "purchase_return": "pemasok",
    "ap_variance_writeoff": "pemasok", "uang_muka_pemakaian": "pemasok", "subcon_service": "pemasok",
    "subcon_service_invoice": "pemasok", "makloon_claim": "pemasok", "makloon_material_loss": "pemasok",
    "repair_order": "pemasok", "repair_order_reklas": "pemasok", "subcon_invoice_variance": "pemasok",
    # karyawan (akun opsional)
    "petty_cash_settlement": "karyawan", "reimbursement_claim": "karyawan",
    # kas & kasus: pihak menurut dokumen kas / kasus
    "cash_transaction": "kas", "finance_case": "kasus",
    # khusus
    "pindah_uang_muka_pemasok": "campuran", "landed_cost": "tak_terdaftar",
    "manual": "manual", "manual_void": "manual", "suspense_reclass": "manual", "reversal": "pembalik",
    # tidak menyentuh akun pihak
    "closing": "tanpa", "inventory_opening": "tanpa", "goods_receipt": "tanpa", "grir_clearing": "tanpa",
    "interco_transaction": "tanpa", "interco_return": "tanpa", "interco_settlement": "tanpa", "interco_loan": "tanpa",
    "interco_loan_repayment": "tanpa", "interco_incentive_charge": "tanpa",
    "interco_incentive_charge_settlement": "tanpa", "inter_company_transfer": "tanpa", "production_output": "tanpa",
    "subcon_issue": "tanpa", "subcon_receipt": "tanpa", "subcon_service_unabsorbed": "tanpa",
    # Gabung G6-B × G6-D — susut di atas toleransi ke beban (O9-5) dan tutup langkah per kiriman (O9-4): hanya 1-1300/1-1350/
    # beban/HPP, tidak menyentuh akun pihak.
    "makloon_susut_abnormal": "tanpa", "subcon_tutup_kiriman": "tanpa",
    "shipment_cogs": "tanpa", "sales_cogs": "tanpa", "cycle_count_variance": "tanpa", "inventory_writeoff": "tanpa",
    "return_grade_impairment": "tanpa", "return_cutloss": "tanpa", "rnd_sample_issue": "tanpa",
    "fixed_asset_acquisition": "tanpa", "fixed_asset_depreciation": "tanpa", "fixed_asset_disposal": "tanpa",
    "fixed_asset_transfer": "tanpa", "fixed_asset_transfer_settlement": "tanpa", "incentive_accrual": "tanpa",
    "incentive_accrual_adj": "tanpa", "incentive_sheet": "tanpa", "payroll_run": "tanpa", "pindah_saldo_kas": "tanpa",
    "bank_opening_balance": "tanpa", "bank_opening_adjustment": "tanpa", "tanpa sumber": "manual",
    "inventory_opening_cost": "tanpa", "inventory_opening_cost_reversal": "tanpa",   # GUDANG-1 — persediaan / ekuitas saldo awal
    "bs_penurunan_mutu": "tanpa",   # BSK — turun mutu ke BS: Dr beban penurunan mutu / Cr persediaan, tanpa pihak
    "bs_penghapusan": "tanpa",   # BSK — hapus BS bernilai: Dr beban penghapusan / Cr persediaan, tanpa pihak
    # RQC — pendaratan nilai roll retur qc2 (Dr persediaan / Cr persediaan retur dalam perjalanan): tanpa akun pihak.
    "return_transit_landing": "tanpa",
    # RQC-T5 — roll retur qc2 hilang di perjalanan (Dr beban penghapusan / Cr persediaan retur dalam perjalanan).
    "return_transit_loss": "tanpa",
    # RQC-T6 — biaya kiriman retur ke Rancamalang (Dr beban ongkir / Cr kas-bank-hutang non-kontrol): tanpa akun pihak.
    "return_manifest": "tanpa",
    # RQC-T8 — koreksi panjang hasil QC retur qc2 (Dr/Cr beban penghapusan ↔ persediaan): tanpa akun pihak.
    "return_qc_qty_adjust": "tanpa",
}
_AKHIRAN_PEMBALIK = ("_reversal", "_void")
#: Jenis jurnal yang pihaknya dibaca dari rujukan jurnal itu sendiri (cadangan `ref.*` di pemeta), bukan dari tabel
#: dokumen — dikenali penjaga INV-PIHAK-01 sebagai "terpetakan".
PELANGGAN_LEWAT_REF = ("return_logistics", "store_credit_adjust")
PEMASOK_LEWAT_REF: Tuple[str, ...] = ()


def kelas(source_type: Any) -> str:
    """Kelas jenis jurnal (`KLASIFIKASI`); jenis pembalik (`…_reversal`, `…_void`) = kelas jenis asalnya; tak dikenal →
    `tak_dikenal` (penjaga INV-PIHAK-01 merah)."""
    st = str(source_type or "")
    if st in KLASIFIKASI:
        return KLASIFIKASI[st]
    for akhir in _AKHIRAN_PEMBALIK:
        if st.endswith(akhir) and st[:-len(akhir)] in KLASIFIKASI:
            return KLASIFIKASI[st[:-len(akhir)]]
    return "tak_dikenal"


#: G6-D putaran 1 — kas yang membayar pihak TIDAK terdaftar: bayar voucher biaya masuk (penyedia jasa teks bebas).
KAS_TAK_TERDAFTAR = frozenset({"landed_cost"})


async def kelas_jurnal(je: Dict[str, Any], cache: Dict[Tuple[str, str], Any], depth: int = 0) -> str:
    """Kelas SATU jurnal (status baris tanpa pihak di pintu posting, sebab terjelaskan cek harian): jurnal pembalik
    (`ref.reverses_entry_id`) = kelas jurnal asalnya (pembalik jurnal manual tetap `manual`); kas = menurut `ref_type`
    kasnya (bayar biaya masuk → `tak_terdaftar`); selain itu `kelas(source_type)`. Data hilang → kelas jenisnya saja."""
    asal = (je.get("ref") or {}).get("reverses_entry_id")
    if asal and depth < 3:
        orig = await _doc("journal_entries", asal, cache)
        if orig:
            return await kelas_jurnal(orig, cache, depth + 1)
    k = kelas(je.get("source_type"))
    if k == "kas":
        txn = await _doc("cash_transactions", _dasar(je.get("source_id")), cache) or {}
        if txn.get("ref_type") in KAS_TAK_TERDAFTAR:
            return "tak_terdaftar"
    return k


PIHAK_FIELDS = ("party_type", "party_id", "party_src", "party_status")
#: Status baris akun pihak. `ada` = berpihak; `belum` = tak terpetakan (dihitung cek harian; ditolak bila
#: `gl.pihak_wajib_akun_kontrol` = tolak); `campuran` / `tak_terdaftar` = terjelaskan, tidak ditolak.
STATUS_TANPA = {"campuran": "campuran", "tak_terdaftar": "tak_terdaftar"}


async def pihak_jurnal(je: Dict[str, Any], cache: Dict[Tuple[str, str], Any],
                       jenis: Iterable[str] = ("pelanggan", "pemasok", "karyawan")) -> Dict[str, str]:
    """`{jenis: id | ""}` dari DOKUMEN sumber (baris jurnal tidak dilihat). Pemeta yang melempar → "" untuk jenis itu."""
    dasar = {**je, "lines": []}
    out: Dict[str, str] = {}
    for j in jenis:
        try:
            if j == "pelanggan":
                out[j] = str((await sumber_pelanggan(dasar, cache))["customer_id"] or "")
            elif j == "pemasok":
                out[j] = str((await sumber_pemasok(dasar, cache))["supplier_id"] or "")
            else:
                out[j] = str(await karyawan_of_journal(dasar, cache) or "")
        except Exception:  # noqa: BLE001 — pemeta tidak boleh menggagalkan posting (rancangan §6)
            out[j] = ""
    return out


async def cap_baris(je: Dict[str, Any], akun: Dict[str, Dict[str, Any]],
                    cache: Dict[Tuple[str, str], Any], *, warisan: bool = False) -> List[Dict[str, Any]]:
    """SALINAN baris jurnal `je` dengan bidang pihak pada baris akun pihak (`akun` = `gl_mapping_service.party_accounts`):

    1. baris membawa `party_type` (jenis akun itu) + `party_id` dari pemanggil → `party_src="pemanggil"` (`warisan`:
       jurnal pembalik yang menyalin baris asal → `party_src` baris asal dipertahankan);
    2. selain itu pihak dokumen sumber (`pihak_jurnal`) → `party_src="dokumen"`;
    3. selain itu satu-satunya pihak pemanggil sejenis di jurnal itu → `pemanggil`;
    4. tak ada: akun WAJIB → `party_status` `belum` (atau `campuran` / `tak_terdaftar` menurut kelas jurnal; `warisan`:
       status baris asal dipertahankan); akun opsional → tidak dicap (kecuali `warisan` membawa status).
    Bidang pihak pada baris akun bukan pihak dibuang. TIDAK PERNAH melempar."""
    lines = [dict(ln) for ln in je.get("lines") or []]
    try:
        perlu = {t for ln in lines for t in (akun.get(ln.get("account_code") or "") or {}).get("types", ())}
        dok = await pihak_jurnal(je, cache, sorted(perlu)) if perlu else {}
        st_kelas = await kelas_jurnal(je, cache) if perlu else ""
    except Exception:  # noqa: BLE001
        dok, st_kelas = {}, ""
    sepakat = {t: pihak_baris(je, t) for t in ("pelanggan", "pemasok", "karyawan")}
    for ln in lines:
        info = akun.get(ln.get("account_code") or "")
        bawaan = {k: ln.pop(k) for k in PIHAK_FIELDS if k in ln}
        if not info:
            continue
        jenis = info["types"]
        if bawaan.get("party_id") and bawaan.get("party_type") in jenis:
            src = str(bawaan.get("party_src") or "pemanggil") if warisan else "pemanggil"
            ln.update(party_type=bawaan["party_type"], party_id=str(bawaan["party_id"]), party_src=src,
                      party_status="ada")
            continue
        t = next((t for t in jenis if dok.get(t)), "")
        if t:
            ln.update(party_type=t, party_id=dok[t], party_src="dokumen", party_status="ada")
            continue
        t = next((t for t in jenis if sepakat.get(t)), "")
        if t:
            ln.update(party_type=t, party_id=sepakat[t], party_src="pemanggil", party_status="ada")
            continue
        diwarisi = str(bawaan.get("party_status") or "") if warisan else ""
        if diwarisi in ("belum", *STATUS_TANPA.values()):
            ln["party_status"] = diwarisi
            if bawaan.get("party_type") in jenis:
                ln["party_type"] = bawaan["party_type"]
            elif len(jenis) == 1:
                ln["party_type"] = jenis[0]
        elif info.get("wajib"):
            ln["party_status"] = STATUS_TANPA.get(st_kelas, "belum")
            if len(jenis) == 1:
                ln["party_type"] = jenis[0]
    return lines
