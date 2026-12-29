"""SATU layanan "Batalkan pembayaran" tagihan pemasok / tagihan biaya (putusan pemimpin, G6-C putaran perbaikan 1 +
G6-A putaran perbaikan 1).

Dipakai dua pintu: `POST /vendor-bills/{id}/payments/{pid}/void` (router `vendor_bills`) dan "Batalkan pencatatan"
tagihan biaya dari mutasi (`expense_bill_service.batal_dari_mutasi`). Urutan `02` §1 sama dengan batal bayar kontrabon
(`contra_bon_service.void_payment`), dan efek kasnya lewat modul G6-A yang sama, `services/kas_void_klaim.py`:

  PERIKSA (`periksa`, tanpa tulisan)
    * G4 X-1 — pelunasan lewat kontrabon dibatalkan di tingkat kontrabon (409);
    * alasan ≥ 5 karakter; pembayaran ada & belum batal; niat bayarnya selesai (masih diproses → 409);
    * keputusan selisih bayar lain di tagihan → 409 (batalkan keputusan itu dulu); kelebihan bayar yang menjadi uang muka
      (kas `ap_advance` pembayaran ini, atau lewat kasus) ikut mundur, dan yang sudah dipakai → 409 (`uang_muka_mundur`);
    * G5-B — potongan uang muka (`uang_muka:deduction`) → `uang_muka_pemakaian_service.batalkan_potongan`;
    * kas pembayaran belum dicocokkan mutasi bank (kecuali baris mutasi asalnya sendiri, `tautan_baris`, yang dilepas
      pemanggil sebelum EFEK);
    * tanggal pembalik (`posting_registry.tanggal_pembalik`, aturan V5) + periode & baris pembalik jurnal kas
      (`kas_void_klaim.periksa_pembalik`). Kas `void` lama tanpa penanda klaim tidak dibalik lagi; kas `void` +
      `void_klaim` = pembatalan terputus → diteruskan.
  KLAIM saga tagihan (`vendor_bill_payment_void`, berprasyarat pembayaran belum batal; pintu bayar memakai kunci yang
    sama) — kecuali pemanggil sudah memegang klaim tagihan sendiri (`token`, mis. batal tagihan dari mutasi; veto
    aset/ADP & pemegang kontrabon diperiksa pemanggil itu sebelum klaim).
  EFEK kas (`kas_void_klaim.batalkan`): jurnal asal dipastikan → kas diklaim BERSYARAT (`status` dibaca, belum
    tercocok; pencocok mutasi yang datang sesudahnya gagal) → pembalik `post_durable(raise_on_fail)` → kas selesai.
    Gagal → kas dipulihkan (bila belum ada pembalik), kunci dilepas, 409, tagihan TIDAK dibuka.
  SELESAI → pembayaran ditandai batal, `amount_paid` turun, tagihan kembali `posted` (bersyarat token kunci) → niat bayar
    ditandai batal → ringkasan PO → klaim sendiri dilepas → audit.

G7-T3 — mati di tengah: kunci tagihan menyimpan niatnya (pembayaran dan alasannya), `lanjutkan` menjalankan urutan yang sama
lagi. Kas yang sudah dibalik tidak dibalik dua kali, dan pembayaran yang sudah ditandai batal tinggal dituntaskan turunannya.
"""
from __future__ import annotations

from typing import Any, Dict

from fastapi import HTTPException

from core_utils import now_iso, rupiah, safe_doc, timeline_entry
from db import db

COLL = "vendor_bills"
EPS = 0.01
PESAN_TERCOCOK = "Kas pembayaran ini sudah dicocokkan dengan mutasi bank — lepaskan dulu."


def dari_kontrabon(pay: Dict[str, Any]) -> bool:
    """Entri pembayaran tagihan yang lahir dari pelunasan kontrabon (kas kontrabon atau potongan non-kasnya)."""
    return bool(pay.get("contra_bon_id")) or str(pay.get("method") or "").startswith("kontrabon")


def _niat_kas(pay: Dict[str, Any]) -> str:
    """Niat bayar yang kas uang mukanya ikut mundur: milik pembayaran kasnya, bukan potongan uang muka di niat yang sama."""
    return "" if pay.get("pemakaian_id") or pay.get("nota_pemakaian_id") else pay.get("payment_intent_id") or ""


async def _kas_tertaut_lain(txn: Dict[str, Any], tautan_baris: str) -> bool:
    """Kas sudah dicocokkan ke mutasi bank SELAIN baris asal yang dilepas pemanggil."""
    if float(txn.get("reconciled_amount") or 0) <= EPS:
        return False
    if not tautan_baris:
        return True
    lain = await db.bank_statement_lines.find_one(
        {"id": {"$ne": tautan_baris}, "status": "matched", "allocations.txn_id": txn["id"]}, {"_id": 0, "id": 1})
    return bool(lain)


async def periksa(bill: Dict[str, Any], payment_id: str, alasan: str, *, tautan_baris: str = "") -> Dict[str, Any]:
    """PERIKSA tanpa tulisan → rencana `{jenis: "kas"|"potongan", pay, txn, tgl, balik_kas}`. Galat = HTTPException."""
    from services import gl_service as gl
    from services import kas_void_klaim as kvk
    from services import uang_muka_mundur as umm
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
    ikut = await umm.kas_lebih(bill["id"], _niat_kas(pay))   # P1-F — kas uang muka yang lahir bersama pembayaran ini
    lain = await db.cash_transactions.find_one({"ref_type": "ap_advance", "ref_id": bill["id"], "status": {"$ne": "void"},
                                                "id": {"$nin": [k["id"] for k in ikut]}}, {"_id": 0}) or {}
    if lain.get("payment_intent_id"):
        raise HTTPException(status_code=409, detail=(f"Kelebihan bayar tagihan ini sudah menjadi uang muka lewat pembayaran lain (kas "
                                                     f"{lain.get('number') or lain['id']}). Batalkan pembayaran itu dulu."))
    if lain or await db.payment_variance_decisions.count_documents(
            {"bill_id": bill["id"], "status": {"$ne": "reversed"}, "id": {"$nin": [k["putusan"].get("id") for k in ikut]}}):
        raise HTTPException(status_code=409, detail="Bill ini punya keputusan selisih/uang muka — batalkan keputusan itu "
                                                    "dulu.")
    await umm.periksa({bill["id"]: float(pay.get("amount") or 0)}, pemilik=payment_id, intent_id=_niat_kas(pay))
    if pay.get("method") == "uang_muka:deduction" and pay.get("pemakaian_id"):   # G5-B
        return {"jenis": "potongan", "pay": pay}
    if pay.get("nota_pemakaian_id"):   # PP-13 — potongan nota debit: tanpa kas dan tanpa jurnal
        from services import nota_debit_service as _nds
        await _nds.pemakaian_bisa_ditarik(bill, pay)
        return {"jenis": "nota_debit", "pay": pay}
    txn = await db.cash_transactions.find_one({"id": pay.get("cash_txn_id") or "__none__"}, {"_id": 0}) or {}
    # PK-21 — yang menahan hanya pencocokan nyata (`reconciled_amount`); tanda manual lama tidak bisa dilepas lagi.
    if txn and await _kas_tertaut_lain(txn, tautan_baris):
        raise HTTPException(status_code=409, detail=PESAN_TERCOCOK)
    # Pelatihan 18 Nov (V5) — pembalik tidak boleh sebelum jurnal aslinya: tanggal kas asli bila masih di depan.
    tgl = tanggal_pembalik(txn.get("txn_date")) if txn else ""
    # G6-A — kas void lama tanpa penanda klaim (atau tanpa kas) tidak dibalik lagi; kas `void` + `void_klaim` =
    # pembatalan yang terputus sesudah klaim kas → diteruskan (pembalik idempoten).
    balik_kas = bool(txn) and not (txn.get("status") == "void" and not kvk.terputus(txn))
    try:
        if balik_kas:
            await kvk.periksa_pembalik(txn, bill.get("entity_id") or "", tgl)
        else:
            await gl.preflight_posting(bill.get("entity_id") or "", tgl or now_iso())
    except gl.ClosedPeriodError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except kvk.KasTidakDibatalkan as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"jenis": "kas", "pay": pay, "txn": txn, "tgl": tgl, "balik_kas": balik_kas}


async def jalankan(bill: Dict[str, Any], rencana: Dict[str, Any], alasan: str, actor: Dict[str, Any], *,
                   token: str = "", tautan_baris: str = "", label: str = "Pembayaran dibatalkan") -> Dict[str, Any]:
    """KLAIM (bila `token` kosong) → EFEK kas `kas_void_klaim.batalkan` → pembayaran batal. → tagihan terbaru.

    PP-13 — tanpa kas: `jenis` `nota_debit` = potongan nota debit di tagihan (pemakaiannya dibatalkan, notanya tersedia lagi), dan `kontrabon` =
    potongan kontrabon yang ditarik, di bawah kunci kontrabonnya (`contra_bon_service.tarik_potongan`); uang muka dari kelebihannya sudah
    ditarik pemanggil untuk semua tagihannya sekaligus, kalimatnya di `rencana["ikut"]`."""
    from dependencies import audit
    from services import atomic_claim as _saga
    from services import kas_void_klaim as kvk
    from services import uang_muka_mundur as umm
    pay = rencana["pay"]
    alasan = (alasan or "").strip()
    nama = actor.get("name", "")
    if rencana["jenis"] == "potongan":   # G5-B — klaim, pembalik potongan, pemakaian kembali ke kolam
        from services import uang_muka_pemakaian_service as _ump
        return await _ump.batalkan_potongan(bill, pay, alasan, actor)
    kontrabon, nota = rencana["jenis"] == "kontrabon", rencana["jenis"] == "nota_debit"
    if kontrabon or nota:
        label = "Potongan kontrabon ditarik" if kontrabon else "Potongan nota debit ditarik"
    belum_batal = {"payments": {"$elemMatch": {"id": pay["id"], "voided": {"$ne": True}}}}
    sendiri = not token and not kontrabon
    if sendiri:
        klaim = await _saga.claim(COLL, bill["id"], "vendor_bill_payment_void", actor=nama, precondition=belum_batal,
                                  niat=niat_batal(pay, alasan, actor))
        token = klaim[_saga.LOCK]["token"]

    async def _lepas() -> None:
        if sendiri:
            await _saga.release(COLL, bill["id"], token)

    amount = round(float(pay.get("amount") or 0), 2)
    try:   # P1-F — uang muka dari kelebihan pembayaran ini ditahan sebelum kasnya dibalik; sudah dipakai → ditolak
        mundur = None if kontrabon else await umm.tahan({bill["id"]: amount}, pemilik=pay["id"], alasan=alasan, oleh=nama, intent_id=_niat_kas(pay))
    except HTTPException:
        await _lepas()
        raise
    txn = rencana.get("txn") or {}
    rev: Dict[str, Any] = {"id": txn.get("void_journal_entry_id") or ""}   # kas yang sudah dibalik sebelum prosesnya mati
    if rencana.get("balik_kas"):
        kini = await db.cash_transactions.find_one({"id": txn["id"]}, {"_id": 0}) or txn
        if await _kas_tertaut_lain(kini, tautan_baris):   # NB-3 — tercocok ke mutasi lain di sela PERIKSA & klaim
            await umm.lepas(mundur)
            await _lepas()
            raise HTTPException(status_code=409, detail=PESAN_TERCOCOK)
        try:   # G6-A — kas diklaim bersyarat sebelum pembalik; gagal → kas dipulihkan, tagihan tidak dibuka
            rev = (await kvk.batalkan(kini, token, alasan=alasan, oleh=nama, tgl=rencana.get("tgl") or ""))["jurnal"]
        except kvk.KasTidakDibatalkan as exc:
            await umm.lepas(mundur)
            await _lepas()
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    if nota:
        from services import nota_debit_service as _nds
        await _nds.lepas_pemakaian(pay, alasan, nama)
    ikut = rencana["ikut"] if kontrabon else await umm.tuntaskan(mundur, alasan=alasan, oleh=nama)
    # Tinjauan akhir G6 (kursi tutup M-4) — status bayar sesudah batal dihitung `bill_financials` (sisa pembayaran lain
    # tetap dihitung: "partial"), bukan selalu "unpaid". Dibaca di bawah kunci tagihan (pembayar lain mengklaim kunci sama).
    from services.vendor_bill_service import bill_financials
    kini_bill = await db[COLL].find_one({"id": bill["id"]}, {"_id": 0}) or bill
    sesudah = {**kini_bill, "amount_paid": round(float(kini_bill.get("amount_paid") or 0) - amount, 2)}
    ubah = {"payments.$.voided": True, "payments.$.voided_at": now_iso(), "payments.$.voided_by": nama,
            "payments.$.void_reason": alasan, "payments.$.void_journal_entry_id": rev.get("id", ""),
            "status": "posted", "payment_status": bill_financials(sesudah)["payment_status"], "updated_at": now_iso()}
    hasil = await db[COLL].update_one({"id": bill["id"], **({} if kontrabon else {f"{_saga.LOCK}.token": token}), **belum_batal}, {
        "$set": ubah, "$inc": {"amount_paid": -amount}, "$unset": umm.LEPAS_TAGIHAN,
        "$push": {"timeline": timeline_entry("payment_voided", label, nama, f"{rupiah(amount)} · {alasan}{ikut}")}})
    if not hasil.matched_count:
        # Kunci dicabut paksa di tengah (Pengaturan › Kunci Saga): kas sudah dibalik, tagihan belum dibuka. Mengulang
        # aman: kas kini `void` tanpa penanda → tidak dibalik lagi, hanya tagihan yang dibuka.
        raise HTTPException(status_code=409, detail="Kunci tagihan ini dilepas di tengah pembatalan. Muat ulang lalu "
                                                    "ulangi Batalkan Pembayaran (kas tidak dibalik dua kali).")
    await turunan(bill, {} if kontrabon or nota else pay, alasan, nama)   # niat bayarnya tetap berlaku bila yang ditarik hanya potongannya
    await _lepas()
    await audit(nama, "vendor_bill_payment_voided", "vendor_bill", bill["id"],
                {"payment_id": pay["id"], "amount": amount, "cash": txn.get("number", ""),
                 "reversal_je": rev.get("number") or rev.get("id", ""),
                 **({"dari_mutasi": True} if tautan_baris else {})}, reason=alasan)
    return safe_doc(await db[COLL].find_one({"id": bill["id"]}, {"_id": 0}))


def niat_batal(pay: Dict[str, Any], alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import niat
    return {"payment_id": pay["id"], "alasan": alasan, "pelaku": niat.pelaku(actor)}


async def turunan(bill: Dict[str, Any], pay: Dict[str, Any], alasan: str, nama: str) -> None:
    """Yang ikut berubah sesudah pembayarannya ditandai batal; aman diulang."""
    from services.tagihan_po_service import segarkan_po
    if pay.get("payment_intent_id"):
        await db.ap_payment_intents.update_one({"id": pay["payment_intent_id"]}, {"$set": {
            "voided_at": now_iso(), "voided_by": nama, "void_reason": alasan, "updated_at": now_iso()}})
    await segarkan_po(bill)   # G4-C — tagihan tanpa PO (biaya, kampanye) tidak punya ringkasan PO


async def lanjutkan(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """Pelanjut `vendor_bill_payment_void` dan `uang_muka_potongan_batal` (`niat.PELANJUT_KUNCI`)."""
    from services import atomic_claim as _saga
    from services import niat

    async def kerja(bill: Dict[str, Any], n: Dict[str, Any]) -> Any:
        pay = next((p for p in bill.get("payments") or [] if p.get("id") == n["payment_id"]), {})
        if pay.get("voided"):
            return await turunan(bill, {} if pay.get("nota_pemakaian_id") else pay, n["alasan"], n["pelaku"].get("name", ""))
        return await batalkan_pembayaran(bill, n["payment_id"], n["alasan"], n["pelaku"])
    return await niat.teruskan(COLL, doc, doc[_saga.LOCK]["action"], kerja)


async def batalkan_pembayaran(bill: Dict[str, Any], payment_id: str, alasan: str, actor: Dict[str, Any],
                              *, tautan_baris: str = "") -> Dict[str, Any]:
    """Pintu tunggal bagi router: PERIKSA lalu EFEK dengan klaim sendiri."""
    rencana = await periksa(bill, payment_id, alasan, tautan_baris=tautan_baris)
    return await jalankan(bill, rencana, alasan, actor, tautan_baris=tautan_baris)
