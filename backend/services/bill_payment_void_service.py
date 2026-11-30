"""G6-C putaran perbaikan 1 (ruling pemimpin) — SATU inti "Batalkan pembayaran" tagihan pemasok / tagihan biaya.

Dulu ada di dua tempat: pintu `POST /vendor-bills/{id}/payments/{pid}/void` (router) dan salinannya di
`expense_bill_service.batal_dari_mutasi` (G6-C RB-2) — salinan itu kehilangan pagar uang muka dan berurutan beda. Kini
keduanya memanggil modul ini, dengan pola `02` §1 yang sama dengan `contra_bon_service.void_payment`:

  PERIKSA (`periksa`, tanpa tulisan)
    * G4 X-1 — pelunasan lewat kontrabon dibatalkan di tingkat kontrabon (409);
    * alasan ≥ 5 karakter; pembayaran ada & belum batal; niat bayarnya selesai (NB: masih diproses → 409);
    * keputusan selisih bayar / kas uang muka `ap_advance` tagihan → 409 (batalkan keputusan itu dulu);
    * G5-B — potongan uang muka (`uang_muka:deduction`) → dibatalkan lewat `uang_muka_pemakaian_service.batalkan_potongan`;
    * kas pembayaran belum dicocokkan mutasi bank (kecuali baris mutasi asalnya sendiri, `tautan_baris`, yang dilepas
      pemanggil sebelum EFEK);
    * periode & baris jurnal pembalik kas pada tanggal pembalik (`posting_registry.tanggal_pembalik`, aturan V5).
  KLAIM saga tagihan (`vendor_bill_payment_void`, berprasyarat pembayaran belum batal; pintu bayar memakai kunci yang
    sama) — kecuali pemanggil sudah memegang klaim tagihan sendiri (`token`, mis. batal tagihan dari mutasi).
  NB-3 — kas dibaca ULANG di bawah klaim (tercocok di sela → 409, kunci dilepas).
  EFEK pembalik kas lewat pintu tahan-gagal `post_durable(raise_on_fail)` (gagal → kunci dilepas, 409, tidak ada yang
    berubah) → kas `void` → pembayaran ditandai batal, `amount_paid` turun, tagihan kembali `posted` → niat bayar
    ditandai batal → ringkasan PO.

Titik sambung G6-A (`kas_void_klaim`): BELUM ada di basis jalur ini (`6aa2adb`); bila jalur G6-A menambah klaim kas
sebelum pembalik, pasang di `jalankan()` tepat sebelum `post_durable` (satu tempat untuk semua pintu batal bayar).
"""
from __future__ import annotations

from typing import Any, Dict

from fastapi import HTTPException

from core_utils import now_iso, rupiah, safe_doc, timeline_entry
from db import db

COLL = "vendor_bills"
EPS = 0.01


def dari_kontrabon(pay: Dict[str, Any]) -> bool:
    """Entri pembayaran tagihan yang lahir dari pelunasan kontrabon (kas kontrabon atau potongan non-kasnya)."""
    return bool(pay.get("contra_bon_id")) or str(pay.get("method") or "").startswith("kontrabon")


async def _kas_tertaut_lain(txn: Dict[str, Any], tautan_baris: str) -> bool:
    """Kas sudah dicocokkan ke mutasi bank SELAIN baris asal yang dilepas pemanggil."""
    if float(txn.get("reconciled_amount") or 0) <= EPS:
        return False
    if not tautan_baris:
        return True
    lain = await db.bank_statement_lines.find_one(
        {"id": {"$ne": tautan_baris}, "status": "matched", "allocations.txn_id": txn["id"]}, {"_id": 0, "id": 1})
    return bool(lain)


async def _periksa_pembalik_kas(txn: Dict[str, Any], entity_id: str, tgl: str) -> None:
    from services import gl_service as gl
    try:
        await gl.preflight_posting(entity_id, tgl or now_iso())
        je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": txn["id"],
                                                "status": {"$ne": "void"}}, {"_id": 0, "lines": 1})
        if je:
            await gl.preflight_entry(lines=[{"account_code": ln.get("account_code"),
                                             "debit": float(ln.get("credit") or 0),
                                             "credit": float(ln.get("debit") or 0)} for ln in je.get("lines") or []],
                                     entity_id=entity_id, date=tgl or now_iso(), source_type="cash_transaction_void")
    except gl.ClosedPeriodError as exc:
        raise HTTPException(status_code=409, detail=f"{exc} Tidak ada yang dibatalkan.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=(f"Jurnal pembalik kas {txn.get('number') or ''} belum bisa "
                                                     f"diterbitkan: {exc}. Tidak ada yang dibatalkan.")) from exc


async def periksa(bill: Dict[str, Any], payment_id: str, alasan: str, *, tautan_baris: str = "") -> Dict[str, Any]:
    """PERIKSA tanpa tulisan → rencana `{jenis: "kas"|"potongan", pay, txn, tgl, kas_void}`. Galat = HTTPException."""
    from services.posting_registry import tanggal_pembalik
    pay = next((p for p in bill.get("payments") or [] if p.get("id") == payment_id), None)
    if pay and dari_kontrabon(pay):   # G4 X-1
        nomor = pay.get("contra_bon_number") or pay.get("contra_bon_id") or "asalnya"
        raise HTTPException(status_code=409, detail=(f"Pembayaran ini bagian dari kontrabon {nomor}; batalkan "
                                                     "pembayaran kontrabon itu."))
    if len((alasan or "").strip()) < 5:
        raise HTTPException(status_code=400, detail="Alasan pembatalan pembayaran wajib (min. 5 karakter).")
    if not pay or pay.get("voided"):
        raise HTTPException(status_code=409, detail="Pembayaran tidak ditemukan atau sudah dibatalkan.")
    if pay.get("payment_intent_id"):
        niat = await db.ap_payment_intents.find_one({"id": pay["payment_intent_id"]}, {"_id": 0, "status": 1}) or {}
        if niat and niat.get("status") != "done":
            raise HTTPException(status_code=409, detail="Pembayaran ini masih diproses. Lanjutkan sampai selesai, lalu "
                                                        "batalkan.")
    if await db.payment_variance_decisions.count_documents({"bill_id": bill["id"], "status": {"$ne": "reversed"}}) \
            or await db.cash_transactions.count_documents({"ref_type": "ap_advance", "ref_id": bill["id"],
                                                           "status": {"$ne": "void"}}):
        raise HTTPException(status_code=409, detail="Bill ini punya keputusan selisih/uang muka — batalkan keputusan itu "
                                                    "dulu.")
    if pay.get("method") == "uang_muka:deduction" and pay.get("pemakaian_id"):   # G5-B
        return {"jenis": "potongan", "pay": pay}
    txn = await db.cash_transactions.find_one({"id": pay.get("cash_txn_id") or "__none__"}, {"_id": 0}) or {}
    # PK-21 — yang menahan hanya pencocokan nyata (`reconciled_amount`); tanda manual lama tidak bisa dilepas lagi.
    if txn and await _kas_tertaut_lain(txn, tautan_baris):
        raise HTTPException(status_code=409, detail="Kas pembayaran ini sudah dicocokkan dengan mutasi bank — lepaskan "
                                                    "dulu.")
    tgl = tanggal_pembalik(txn.get("txn_date")) if txn else ""
    kas_void = bool(txn) and txn.get("status") == "void"
    if txn and not kas_void:
        await _periksa_pembalik_kas(txn, bill.get("entity_id") or "", tgl)
    else:
        from services import gl_service as gl
        try:
            await gl.preflight_posting(bill.get("entity_id") or "", tgl or now_iso())
        except gl.ClosedPeriodError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"jenis": "kas", "pay": pay, "txn": txn, "tgl": tgl, "kas_void": kas_void}


async def jalankan(bill: Dict[str, Any], rencana: Dict[str, Any], alasan: str, actor: Dict[str, Any], *,
                   token: str = "", tautan_baris: str = "", label: str = "Pembayaran dibatalkan") -> Dict[str, Any]:
    """KLAIM (bila `token` kosong) → NB-3 → pembalik kas tahan-gagal → kas void → pembayaran batal. → tagihan terbaru."""
    from dependencies import audit
    from services import atomic_claim as _saga
    from services import gl_service as gl
    from services.vendor_bill_service import sync_po_billing
    pay = rencana["pay"]
    alasan = (alasan or "").strip()
    nama = actor.get("name", "")
    if rencana["jenis"] == "potongan":   # G5-B — klaim, pembalik potongan, pemakaian kembali ke kolam
        from services import uang_muka_pemakaian_service as _ump
        baru = await _ump.batalkan_potongan(bill, pay, alasan, actor)
        if baru.get("po_id"):
            await sync_po_billing(baru["po_id"])
        return baru
    sendiri = not token
    if sendiri:
        klaim = await _saga.claim(COLL, bill["id"], "vendor_bill_payment_void", actor=nama,
                                  precondition={"payments": {"$elemMatch": {"id": pay["id"], "voided": {"$ne": True}}}})
        token = klaim[_saga.LOCK]["token"]

    async def _lepas() -> None:
        if sendiri:
            await _saga.release(COLL, bill["id"], token)

    txn = rencana.get("txn") or {}
    rev: Dict[str, Any] = {}
    if txn:
        kini = await db.cash_transactions.find_one({"id": txn["id"]}, {"_id": 0}) or {}
        if await _kas_tertaut_lain(kini, tautan_baris):   # NB-3 — tercocok di sela pemeriksaan & klaim
            await _lepas()
            raise HTTPException(status_code=409, detail="Kas pembayaran ini sudah dicocokkan dengan mutasi bank — "
                                                        "lepaskan dulu.")
        if kini.get("status") != "void":
            try:
                from services import cash_ledger   # PK-20 — jurnal asal dipastikan ada lewat pembuat kas
                await cash_ledger.ensure_posted(txn["id"])
                res = await gl.post_durable(
                    "cash_transactions", txn["id"],
                    lambda: gl.post_cash_void(txn["id"], label=txn.get("number", ""), created_by=nama,
                                              date=rencana.get("tgl") or ""),
                    source_type="cash_transaction_void", source_id=txn["id"], field="void_gl_status",
                    raise_on_fail=True)
                rev = res.get("journal") or ({"id": res["journal_entry_id"]} if res.get("journal_entry_id") else {})
            except Exception as exc:  # noqa: BLE001 — `void_gl_status=failed` tercatat; batal bisa diulang
                await _lepas()
                raise HTTPException(status_code=409, detail=(
                    f"Jurnal pembalik kas {txn.get('number') or ''} gagal diterbitkan: {str(exc)[:200]}. Tidak ada yang "
                    "dibatalkan; perbaiki penyebabnya lalu ulangi.")) from exc
            await db.cash_transactions.update_one({"id": txn["id"]}, {"$set": {
                "status": "void", "updated_at": now_iso(), "void_journal_entry_id": rev.get("id", ""),
                "void_reason": alasan, "voided_by": nama, "voided_at": now_iso()}})
    amount = round(float(pay.get("amount") or 0), 2)
    perubahan: Dict[str, Any] = {
        "$set": {"payments.$.voided": True, "payments.$.voided_at": now_iso(), "payments.$.voided_by": nama,
                 "payments.$.void_reason": alasan, "status": "posted", "payment_status": "unpaid",
                 "updated_at": now_iso()},
        "$inc": {"amount_paid": -amount},
        "$push": {"timeline": timeline_entry("payment_voided", label, nama, f"{rupiah(amount)} · {alasan}")}}
    if sendiri:
        perubahan["$unset"] = {_saga.LOCK: ""}
    syarat = {"id": bill["id"], "payments": {"$elemMatch": {"id": pay["id"], "voided": {"$ne": True}}},
              f"{_saga.LOCK}.token": token}
    hasil = await db[COLL].update_one(syarat, perubahan)
    if not hasil.matched_count:
        await _lepas()
        raise HTTPException(status_code=409, detail="Pembayaran sedang/sudah dibatalkan. Muat ulang.")
    if pay.get("payment_intent_id"):
        await db.ap_payment_intents.update_one({"id": pay["payment_intent_id"]}, {"$set": {
            "voided_at": now_iso(), "voided_by": nama, "void_reason": alasan, "updated_at": now_iso()}})
    if bill.get("po_id"):   # G4-C — tagihan tanpa PO (biaya, kampanye) tidak punya ringkasan PO
        await sync_po_billing(bill["po_id"])
    await audit(nama, "vendor_bill_payment_voided", "vendor_bill", bill["id"],
                {"payment_id": pay["id"], "amount": amount, "cash": txn.get("number", ""),
                 "reversal_je": rev.get("id", ""), **({"dari_mutasi": True} if tautan_baris else {})}, reason=alasan)
    return safe_doc(await db[COLL].find_one({"id": bill["id"]}, {"_id": 0}))


async def batalkan_pembayaran(bill: Dict[str, Any], payment_id: str, alasan: str, actor: Dict[str, Any],
                              *, tautan_baris: str = "") -> Dict[str, Any]:
    """Pintu tunggal bagi router: PERIKSA lalu EFEK dengan klaim sendiri."""
    rencana = await periksa(bill, payment_id, alasan, tautan_baris=tautan_baris)
    return await jalankan(bill, rencana, alasan, actor, tautan_baris=tautan_baris)

