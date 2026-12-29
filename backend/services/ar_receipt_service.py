"""AR Receipt service (EPIC3B) — Penerimaan pembayaran customer + aplikasi ke SO.

Mencatat penerimaan kas dari customer lalu meng-apply-nya ke sales_orders
(`payments[]`, `paid_total`, `payment_status`). Karena credit gate &
Collection Worklist sudah membaca `payments[]`/`payment_status`, AR otomatis
ter-update tanpa perubahan lapisan lain (lihat customer_service.compute_customer_credit).

Integrasi tambahan (audit fix):
  - P0-1: setiap penerimaan KAS (amount > 0) di-posting ke `cash_transactions`
    (direction=in, ref_type=ar_receipt) lewat `cash_ledger.create_cash` (PK-20) ke REKENING PENERIMA kwitansi
    (PM-T3: dikirim / rekening tujuan pesanan / bawaan PT untuk cara bayar / rekening tunggal); jenis kas = jenis
    rekening itu.
  - PM-T3: status "terverifikasi bank" (`bank_verified`) diisi rekonsiliasi saat kas kwitansi cocok penuh dengan
    mutasi rekening yang sama; kwitansi terverifikasi tidak bisa dibatalkan sebelum pencocokannya dilepas.
  - P2-5: kelebihan bayar (unapplied) → `customers.deposit_balance`; deposit dapat
    dipakai mendanai alokasi via `use_deposit_amount`.
  - P2-6: void/reversal — membalik payments[], void cash, dan koreksi deposit.

Alokasi:
  - Eksplisit: payload.allocations = [{order_id, amount}].
  - Otomatis (default): FIFO ke order terbuka tertua sampai dana habis.

Idempotensi nomor: AR-##### via next_doc_number (deletion-safe).
"""
import logging
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from db import db
from services import pintu_status
from services.doc_events import catat_dibuat
from core_utils import new_id, now_iso, next_doc_number, safe_doc, DEFAULT_ENTITY_ID, rupiah

# Re-use kontrak AR yang sama dengan engine kredit (SSOT tunggal — hindari drift).
from services.customer_service import (
    _order_grand_total as order_grand_total,
    _order_paid as order_paid,
    order_payment_method,
    DEAD_STATUSES,
    NON_AR_METHODS,
)
from request_context import active_entity_or
from ai_card_context import card_field
logger = logging.getLogger(__name__)


EPS = 0.01

# ─── PM-T3 — kwitansi ber-rekening & ber-referensi; status "terverifikasi bank" ───────────────────────────────────
#: Pesan galat langkah PERIKSA (spesifikasi `docs/blueprint/unit/PM-T3.md` §Galat).
PESAN_REK_PT_LAIN = "Rekening penerima bukan milik PT kwitansi ini."
PESAN_REK_TIDAK_MENERIMA = "Rekening ini tidak bisa menerima pembayaran pelanggan lewat {nama}."
PESAN_REF_WAJIB = "Nomor referensi wajib diisi untuk {nama}."
PESAN_GIRO_WAJIB = "Jatuh tempo giro wajib diisi untuk {nama}."
PESAN_GIRO_FORMAT = "Jatuh tempo giro harus berupa tanggal yang sah (tahun-bulan-tanggal)."
PESAN_TIDAK_SESUAI = "Rekening penerima berbeda dari instruksi bayar pesanan. Isi catatan alasannya."
PESAN_BATAL_TERVERIFIKASI = "Kwitansi sudah terverifikasi bank. Lepaskan pencocokan mutasinya dulu."
#: Panjang minimum catatan "tidak sesuai instruksi" (validasi isian, sama dengan alasan pengecualian kirim).
CATATAN_MIN = 5
KEY_WAJIB_REF = "payment.wajib_nomor_referensi"
KEY_HARI_WAJAR = "payment.hari_wajar_verifikasi_bank"
#: Field status verifikasi bank kwitansi (diisi rekonsiliasi `bank_recon_service`, bawaan belum terverifikasi).
VERIFIKASI_AWAL = {"bank_verified": False, "bank_verified_at": "", "bank_verified_by": "", "bank_line_ids": []}


def potret_rekening(acc: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Potret rekening penerima yang disimpan di kwitansi (`02` D3): cetakan lama tetap menyebut rekening saat itu."""
    a = acc or {}
    return {"name": str(a.get("name") or ""), "bank_name": str(a.get("bank_name") or ""),
            "account_number": str(a.get("account_number") or "")}


def teks_potret(snap: Optional[Dict[str, Any]]) -> str:
    """"{bank} {nomor} ({nama rekening})" — bentuk tampil rekening kwitansi (cetakan, keterangan kas)."""
    s = snap or {}
    head = " ".join(x for x in (str(s.get("bank_name") or "").strip(), str(s.get("account_number") or "").strip()) if x)
    name = str(s.get("name") or "").strip()
    return f"{head} ({name})" if head and name else (head or name)


async def _rencana_alokasi(customer_id: str, entity_id: str, explicit: List[Dict[str, Any]], total_funds: float,
                           titipan_murni: bool = False) -> List[Any]:
    """`[(id pesanan, nominal, nomor baris jadwal)]` yang akan diterima dari kwitansi ini: alokasi eksplisit, atau pesanan
    terbuka tertua lebih dulu (FIFO). G5-A T2 — kwitansi "Terima titipan" (`jadikan_titipan`) tidak pernah dialokasikan:
    kosong. G6-B — satu hitungan untuk pratinjau, kunci pesanan (`_pegang_tujuan`), dan efeknya."""
    if titipan_murni:
        return []
    if explicit:
        return [(str(a.get("order_id") or ""), round(float(a.get("amount", 0) or 0), 2), int(a.get("plan_line_seq") or 0))
                for a in explicit if round(float(a.get("amount", 0) or 0), 2) > 0]
    out, sisa = [], round(total_funds, 2)
    for oo in await list_open_orders(customer_id, entity_id=entity_id, kecuali_diajukan_batal=True):   # G2-A I-2
        if sisa <= EPS:
            break
        take = round(min(sisa, oo["outstanding"]), 2)
        if take > EPS:
            out.append((oo["order_id"], take, 0))
            sisa = round(sisa - take, 2)
    return out


async def _rencana_pesanan(customer_id: str, entity_id: str, explicit: List[Dict[str, Any]],
                           total_funds: float, titipan_murni: bool = False) -> List[str]:
    """Id pesanan yang akan menerima alokasi kwitansi ini (dibaca SEBELUM tulisan)."""
    return [r[0] for r in await _rencana_alokasi(customer_id, entity_id, explicit, total_funds, titipan_murni) if r[0]]


@asynccontextmanager
async def _pegang_tujuan(payload: Dict[str, Any], customer_id: str, entity_id: str, total_funds: float):
    """G6-B — kunci HANYA pesanan yang menerima uangnya (pesanan lain pelanggan boleh sedang dikerjakan orang), lalu hitung
    lagi sesudah semuanya dipegang. Tujuannya bergeser selagi menunggu → lepas, tambahkan, ulangi. → rencana alokasinya."""
    from services.pesanan_tuntas import kunci_pesanan

    async def hitung() -> List[Any]:
        return await _rencana_alokasi(customer_id, entity_id, payload.get("allocations") or [], total_funds,
                                      bool(payload.get("jadikan_titipan")))
    tujuan = {r[0] for r in await hitung()}
    for _ke in range(5):
        async with kunci_pesanan(tujuan, "catat uang masuk"):
            rencana = await hitung()
            if {r[0] for r in rencana} <= tujuan:
                yield rencana
                return
        tujuan |= {r[0] for r in rencana}
    raise HTTPException(status_code=409, detail="Tagihan pelanggan ini sedang berubah. Tunggu sebentar, lalu coba lagi.")


async def periksa_uang_masuk(payload: Dict[str, Any], *, entity_id: str, cara: Dict[str, Any], amount: float,
                             customer_id: str, total_funds: float, titipan: bool = False) -> Dict[str, Any]:
    """PM-T3 — langkah PERIKSA rekening, referensi, dan instruksi bayar kwitansi (`02` §1 langkah 1: tanpa tulisan).

    → isian kwitansi `{account_id, account_snapshot, cash_type, reference_no, giro_due_date, proof_url,
    instruction_mismatch, mismatch_note, instruction_mismatch_orders, pay_codes, order_ids}`.

    Rekening (hanya bila ada uang baru): yang dikirim → (kosong) rekening tujuan pesanan yang dialokasi bila semua
    pesanan menunjuk rekening yang sama dan rekening itu menerima cara bayar ini → rekening bawaan (PT, cara bayar)
    PM-T1 → rekening tunggal PT untuk jenis kasnya (PK-20) → 409 pesan PK-20. Rekening PT lain → 400; nonaktif → 409
    (PK-20); bukan penerimaan pelanggan / tidak melayani cara bayar → 400.

    PM-T4 — `titipan=True` (tunai yang dicatat sebagai titipan di tangan sales): tanpa rekening penerima (tidak ada kas
    sampai setorannya diterima). "Tidak sesuai instruksi" = pesanan yang dialokasi berinstruksi rekening yang tidak
    menerima tunai di PT ini (catatan alasan wajib, sama dengan tunai ke rekening kas)."""
    from services import bank_account_change_service as bacs
    from services import cash_ledger
    from services.cash_entity_service import resolve_owner
    from services.payment_code_service import teks_rekening
    nama = cara.get("name") or cara.get("code") or ""
    kode = cara.get("code") or ""
    perlu = cara.get("needs_account") or ""
    explicit = payload.get("allocations") or []
    order_ids = await _rencana_pesanan(customer_id, entity_id, explicit, total_funds,
                                       titipan_murni=bool(payload.get("jadikan_titipan")))
    orders = await db.sales_orders.find({"id": {"$in": order_ids}},
                                        {"_id": 0, "id": 1, "number": 1, "receiving_account_id": 1,
                                         "receiving_account": 1}).to_list(len(order_ids) + 1) if order_ids else []
    out: Dict[str, Any] = {"account_id": "", "account_snapshot": {}, "cash_type": "", "reference_no": "",
                           "giro_due_date": "", "proof_url": str(payload.get("proof_url") or "").strip()[:500],
                           "instruction_mismatch": False, "mismatch_note": "", "instruction_mismatch_orders": [],
                           "pay_codes": [], "order_ids": order_ids}
    if order_ids:
        out["pay_codes"] = [c["code"] for c in await db.payment_codes.find(
            {"order_id": {"$in": order_ids}, "status": {"$ne": "batal"}}, {"_id": 0, "code": 1}).to_list(200)
            if c.get("code")]
    if amount <= EPS:
        return out   # deposit saja = tanpa kas baru, tanpa rekening (PK-20)
    owner = resolve_owner(entity_id, DEFAULT_ENTITY_ID, what="Kas masuk kwitansi")
    if titipan:
        penerima_tunai = {r["id"] for r in await bacs.daftar_penerima(owner, kode)}
        beda = [{"order_id": o["id"], "order_number": o.get("number") or o["id"],
                 "account_id": o.get("receiving_account_id") or "",
                 "account_text": teks_rekening(o.get("receiving_account") or {})}
                for o in orders if o.get("receiving_account_id") and o["receiving_account_id"] not in penerima_tunai]
        out["reference_no"] = str(payload.get("reference_no") or "").strip()[:80]
        if beda:
            catatan = str(payload.get("mismatch_note") or "").strip()
            if len(catatan) < CATATAN_MIN:
                raise HTTPException(status_code=400, detail=PESAN_TIDAK_SESUAI)
            out.update(instruction_mismatch=True, mismatch_note=catatan[:500], instruction_mismatch_orders=beda)
        return out
    cash_type = "kas_kecil" if perlu == "kas" else "kas_besar"
    dikirim = str(payload.get("account_id") or "").strip()
    penerima = await bacs.daftar_penerima(owner, kode) if perlu in ("bank", "kas") else []
    ids_penerima = {r["id"] for r in penerima}
    if perlu == "kas" and await _ada_kasir_penerima(owner, ids_penerima):
        # Kas & Bank 3 (C1, §7.8 butir 5, ketetapan R4) — PT berkas kasir: rekening tunai cadangan berjenis kas kasir.
        # Kasir tunggal sudah menjadi bawaan lewat `daftar_penerima` (bawaan tunai di rekening bukan kasir tidak
        # berlaku); dua kasir atau lebih tanpa bawaan kasir dan tanpa pilihan → 409 "pilih rekening", tidak jatuh ke
        # kas kecil.
        cash_type = "kas_kasir"
    if dikirim:
        acc = await db.bank_accounts.find_one({"id": dikirim}, {"_id": 0, "id": 1, "entity_id": 1})
        if acc and (acc.get("entity_id") or "") != owner:
            raise HTTPException(status_code=400, detail=PESAN_REK_PT_LAIN)
        pilih = dikirim
    else:
        tujuan = {o.get("receiving_account_id") for o in orders if o.get("receiving_account_id")}
        pilih = ""
        if len(tujuan) == 1 and next(iter(tujuan)) in ids_penerima:
            pilih = next(iter(tujuan))   # rekening tujuan pesanan = rekening yang paling mungkin dipakai pelanggan
        if not pilih:
            pilih = next((r["id"] for r in penerima if r.get("is_default")), "")
    rek = await cash_ledger.periksa_rekening(owner, pilih, cash_type)
    if perlu in ("bank", "kas") and rek["account_id"] not in ids_penerima:
        raise HTTPException(status_code=400, detail=PESAN_REK_TIDAK_MENERIMA.format(nama=nama))
    out.update(account_id=rek["account_id"], account_snapshot=potret_rekening(rek["account"]),
               cash_type=rek["cash_type"])
    out.update(await syarat_uang_masuk(
        entity_id=owner, cara=cara, account_id=rek["account_id"], orders=orders,
        reference_no=payload.get("reference_no") or "", giro_due_date=payload.get("giro_due_date") or "",
        mismatch_note=payload.get("mismatch_note") or ""))
    return out


async def _ada_kasir_penerima(entity_id: str, ids_penerima: set) -> bool:
    """Kas & Bank 3 (C1) — PT punya rekening kas kasir aktif yang menerima tunai pelanggan (di antara `ids_penerima`)."""
    if not ids_penerima:
        return False
    from services.bank_service import account_cash_type
    async for acc in db.bank_accounts.find({"entity_id": entity_id, "id": {"$in": sorted(ids_penerima)}},
                                           {"_id": 0, "id": 1, "cash_type": 1, "account_type": 1}):
        if account_cash_type(acc) == "kas_kasir":
            return True
    return False


async def syarat_uang_masuk(*, entity_id: str, cara: Dict[str, Any], account_id: str, orders: List[Dict[str, Any]],
                            reference_no: str = "", giro_due_date: str = "",
                            mismatch_note: str = "") -> Dict[str, Any]:
    """LB-T4 (R10-a) — SATU aturan isian uang masuk non-tunai ber-rekening, dipakai kwitansi (`periksa_uang_masuk`, juga
    pagar cadangan saat Terima lapor bayar) DAN pembuatan laporan bayar (`payment_report_service.create_report`, supaya
    laporan yang tidak akan bisa diterima ditolak saat dibuat oleh orang yang memegang datanya). Tanpa tulisan.

    * Nomor referensi wajib bila cara bayar memintanya (`needs_reference`) DAN `payment.wajib_nomor_referensi` PT menyala.
    * Jatuh tempo giro (`needs_due_date`): tanggal sah; wajib bila pengaturan yang sama menyala.
    * Rekening penerima ≠ rekening instruksi bayar salah satu pesanan (`receiving_account_id`) → catatan alasan
      ≥ `CATATAN_MIN` huruf wajib; tanda "tidak sesuai instruksi" + daftar pesanannya ikut tersimpan.

    → `{reference_no, giro_due_date, instruction_mismatch, mismatch_note, instruction_mismatch_orders}`."""
    from services.config_resolver import value_of
    from services.payment_code_service import teks_rekening
    nama = cara.get("name") or cara.get("code") or ""
    ref = str(reference_no or "").strip()[:80]
    giro = str(giro_due_date or "").strip()
    wajib_ref = bool(await value_of(KEY_WAJIB_REF, {"entity_id": entity_id}))
    if cara.get("needs_reference") and wajib_ref and not ref:
        raise HTTPException(status_code=400, detail=PESAN_REF_WAJIB.format(nama=nama))
    if cara.get("needs_due_date"):
        if giro:
            from services.baca_tanggal import strict_iso_date
            if not strict_iso_date(giro) or len(giro) != 10:
                raise HTTPException(status_code=400, detail=PESAN_GIRO_FORMAT)
        elif wajib_ref:
            raise HTTPException(status_code=400, detail=PESAN_GIRO_WAJIB.format(nama=nama))
    else:
        giro = ""
    out: Dict[str, Any] = {"reference_no": ref, "giro_due_date": giro, "instruction_mismatch": False,
                           "mismatch_note": "", "instruction_mismatch_orders": []}
    # Tidak sesuai instruksi: rekening penerima ≠ rekening tujuan salah satu pesanan yang dialokasi.
    beda = [{"order_id": o["id"], "order_number": o.get("number") or o["id"],
             "account_id": o.get("receiving_account_id") or "",
             "account_text": teks_rekening(o.get("receiving_account") or {})}
            for o in orders if o.get("receiving_account_id") and o["receiving_account_id"] != account_id]
    if beda:
        catatan = str(mismatch_note or "").strip()
        if len(catatan) < CATATAN_MIN:
            raise HTTPException(status_code=400, detail=PESAN_TIDAK_SESUAI)
        out.update(instruction_mismatch=True, mismatch_note=catatan[:500], instruction_mismatch_orders=beda)
    return out


def _titipan_id(receipt_id: str) -> str:
    from services.cash_holding_service import holding_id_for
    return holding_id_for(receipt_id)


def _payment_status(grand_total: float, paid: float) -> str:
    if paid >= grand_total - EPS:
        return "paid"
    if paid > EPS:
        return "partial"
    return "unpaid"


# ─── Cash posting (P0-1) ─────────────────────────────────────────────────────
# PM-T3 — `_cash_routing` (jenis kas dari cara bayar) DIHAPUS: jenis kas kwitansi = jenis rekening penerimanya
# (`periksa_uang_masuk` → `cash_ledger.periksa_rekening`), bukan tebakan dari kata cara bayar.


def keterangan_kas(receipt: Dict[str, Any], pay_codes: Optional[List[str]] = None) -> str:
    """PM-T3 — keterangan kas kwitansi: nomor, pelanggan, nomor referensi, dan kode bayar pesanan yang dialokasi
    (teks yang dibaca skor referensi rekonsiliasi bank)."""
    teks = f"Penerimaan {receipt.get('number')} — {receipt.get('customer_name', '')}"
    if receipt.get("reference_no"):
        teks += f" · Ref {receipt['reference_no']}"
    kode = [k for k in (pay_codes or []) if k]
    if kode:
        teks += " · Kode " + ", ".join(dict.fromkeys(kode))
    return teks


async def _post_cash_in(receipt: Dict[str, Any], actor: Dict[str, Any],
                        pay_codes: Optional[List[str]] = None, cash_type: str = "") -> Optional[str]:
    """Kas masuk penerimaan AR lewat pembuat kas satu pintu (PK-20). Mengembalikan id cash_transaction.

    Rekening = `receipt.account_id` (sudah diperiksa `create_receipt` sebelum tulisan; kosong = rekening tunggal PT untuk
    jenis kas cara bayarnya). FN-10 — kegagalan jurnal TIDAK disembunyikan: kas (`create_cash`) & kwitansi ditandai
    `gl_status=failed` (terlihat, bisa diulang lewat POST /ar-receipts/{id}/repost atau panel Posting Gagal).
    PM-T3 — kas membawa `counterparty_name` (nama pelanggan) dan `reference_no`; keterangannya memuat nomor referensi
    dan kode bayar pesanan yang dialokasi (`keterangan_kas`)."""
    amt = round(float(receipt.get("amount", 0) or 0), 2)
    if amt <= EPS:
        return None
    # E7.4 — pemilik uang = badan usaha kwitansinya (tidak ada lagi kas grup).
    from services.cash_entity_service import resolve_owner
    entity_id = resolve_owner(receipt.get("entity_id"), DEFAULT_ENTITY_ID,
                              what="Kas masuk kwitansi")
    from services import cash_ledger
    try:
        cdoc = await cash_ledger.create_cash(
            entity_id=entity_id, direction="in", amount=amt, ref_type="ar_receipt", ref_id=receipt["id"],
            account_id=receipt.get("account_id") or "", cash_type=cash_type,
            txn_date=receipt.get("receipt_date") or now_iso(), category="penagihan",
            description=keterangan_kas(receipt, pay_codes),
            actor=actor.get("name", "system"),
            extra={"counterparty_name": receipt.get("customer_name", ""),
                   "reference_no": receipt.get("reference_no", "")})
        # KN-G3: jurnal kas diposting SEKARANG (bukan menunggu backfill) supaya saldo Piutang & Uang Muka Pelanggan
        # langsung benar — penting sejak keputusan selisih pembayaran (FASE G-3) bisa menjurnal di detik yang sama.
        # Pelatihan 18 Nov — id jurnal kas ikut ditulis: label "Jurnal Terbit" di Riwayat Pembayaran (AR) membuka jurnalnya
        # (dulu kosong → label mati, peserta tidak bisa memeriksa Dr Bank / Cr Piutang dari kwitansinya).
        await db.ar_receipts.update_one({"id": receipt["id"]}, {"$set": {
            "gl_status": "posted", "gl_error": "", "journal_entry_id": (cdoc or {}).get("journal_entry_id") or ""}})
    except cash_ledger.CashPostingError as exc:
        logger.error("[_post_cash_in] jurnal kwitansi %s gagal: %s", receipt.get("number"), exc.error)
        cdoc = exc.txn
        await db.ar_receipts.update_one({"id": receipt["id"]}, {"$set": {
            "gl_status": "failed", "gl_error": exc.error[:300], "updated_at": now_iso()}})
    return cdoc.get("id")


async def _post_deposit_gl(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """W2-015 — jurnal reklas kwitansi murni deposit; gagal → gl_status=failed (bisa repost)."""
    from services import gl_service as _gl
    try:
        je = await _gl.post_deposit_only_receipt(doc, created_by=actor.get("name", "system"))
        await db.ar_receipts.update_one({"id": doc["id"]}, {"$set": {
            "gl_status": "posted", "gl_error": "", "journal_entry_id": (je or {}).get("id") or ""}})
    except Exception as exc:  # noqa: BLE001
        logger.error("[deposit_gl] jurnal kwitansi %s gagal: %s", doc.get("number"), exc)
        await db.ar_receipts.update_one({"id": doc["id"]}, {"$set": {
            "gl_status": "failed", "gl_error": str(exc)[:300], "updated_at": now_iso()}})


async def repost_receipt(receipt_id: str) -> Dict[str, Any]:
    """FN-10 — ulangi jurnal kas kwitansi yang gagal (idempotent per cash_transaction)."""
    rc = await db.ar_receipts.find_one({"id": receipt_id}, {"_id": 0})
    if not rc:
        raise HTTPException(status_code=404, detail="Kwitansi tidak ditemukan")
    if rc.get("cash_holding_id") and not rc.get("cash_txn_id"):
        # PM-T4 — kwitansi titipan: jurnalnya milik titipan (`cash_holding`); ulang lewat pintu yang sama.
        from services import cash_holding_service as _cth
        try:
            await _cth.ulang_jurnal(rc["cash_holding_id"], "repost")
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=409, detail=f"Jurnal masih gagal: {exc}")
        return safe_doc(await db.ar_receipts.find_one({"id": receipt_id}, {"_id": 0}))
    if not rc.get("cash_txn_id") and float(rc.get("used_deposit") or 0) > EPS:
        await _post_deposit_gl(rc, {"name": "repost"})
        fresh = await db.ar_receipts.find_one({"id": receipt_id}, {"_id": 0})
        if fresh.get("gl_status") == "failed":
            raise HTTPException(status_code=409, detail=f"Jurnal masih gagal: {fresh.get('gl_error')}")
        return safe_doc(fresh)
    txn = await db.cash_transactions.find_one({"id": rc.get("cash_txn_id") or "__none__"}, {"_id": 0})
    if not txn:
        raise HTTPException(status_code=409, detail="Kwitansi tanpa transaksi kas — tidak ada jurnal untuk diulang")
    from services import cash_ledger   # PK-20 — jurnal kas lewat pembuat kas (pintu tahan-gagal di dalamnya)
    try:
        je = await cash_ledger.ensure_posted(txn["id"])
    except cash_ledger.CashPostingError as exc:
        await db.ar_receipts.update_one({"id": receipt_id}, {"$set": {"gl_status": "failed", "gl_error": exc.error[:300]}})
        raise HTTPException(status_code=409, detail=f"Jurnal masih gagal: {exc.error}")
    await db.ar_receipts.update_one({"id": receipt_id}, {"$set": {"gl_status": "posted", "gl_error": "",
                                                                  "journal_entry_id": (je or {}).get("id") or "",
                                                                  "updated_at": now_iso()}})
    return safe_doc(await db.ar_receipts.find_one({"id": receipt_id}, {"_id": 0}))


# ─── Deposit (P2-5) — G5-A T1 (M1): titipan pelanggan PER PT (`customer_deposit_service`) ────────────────────────────
async def get_deposit_balance(customer_id: str, entity_id: Optional[str] = None) -> float:
    """Titipan pelanggan di PT `entity_id` (G5-A T1, M1). G5-A R1 (T1 M-2) — PT kosong ("") = PT pemilik data, sama dengan
    penulis; hanya `None` (tidak menyebut PT sama sekali) = jumlah semua PT (`deposit_balance`, keterangan saja —
    pemakaian titipan selalu menyebut PT dokumennya)."""
    from services import customer_deposit_service as _cds
    if entity_id is not None:
        return await _cds.saldo(customer_id, entity_id)
    c = await db.customers.find_one({"id": customer_id}, {"_id": 0, "deposit_balance": 1})
    return round(float((c or {}).get("deposit_balance", 0) or 0), 2)


async def _adjust_deposit(customer_id: str, delta: float, entity_id: str, *,
                          menunggu: Optional[List[Dict[str, Any]]] = None, cabut: str = "", sekali: str = "") -> None:
    """KN-B08 + G5-A T1 — titipan pelanggan di PT `entity_id` (PT dokumen pemicu) berubah `delta`; pengurangan
    berprasyarat titipan PT itu cukup (tulis bersyarat `customer_deposit_service.ubah`): dua pemakaian bersamaan tidak
    bisa membuat titipan negatif, dan titipan PT lain tidak pernah terpakai (409). G5-A R2 — dua ember: penambahan
    dari uang belum pasti membawa entri `menunggu`; pengurangan dibatasi titipan SIAP (+ entri kwitansi `cabut`)."""
    from services import customer_deposit_service as _cds
    await _cds.ubah(customer_id, entity_id, delta, menunggu=menunggu, cabut=cabut, sekali=sekali)


async def adjust_deposit(customer_id: str, delta: float, entity_id: str, sekali: str = "") -> None:
    """FASE G-3 — penyesuaian deposit dari keputusan selisih pembayaran / kasus (publik). G5-A T1 — PT wajib. G5-A R2 —
    pengurangan hanya dari titipan SIAP; penambahan (pengembalian pemakaian) kembali ke ember siap."""
    await _adjust_deposit(customer_id, delta, entity_id, sekali=sekali)


def _isi(d: Dict[str, Any], jalur: str) -> Dict[str, Any]:
    for k in jalur.split("."):
        d = (d or {}).get(k) or {}
    return d


def penanda_titipan(amount: float, reason: str, source_id: str, kata: str, actor: Any, at: str = "") -> Dict[str, Any]:
    """Uang muka `amount` harus menjadi titipan. Ditulis sebelum uangnya dipindah, paling baik bersama perubahan status
    pesanannya: selama `deposit_done` belum `True`, pemindahannya masih harus dituntaskan."""
    return {"amount": round(float(amount), 2), "deposit_done": False, "at": at or now_iso(), "reason": reason, "source_id": source_id,
            "kata": kata, "by": (actor or {}).get("name", "system") if isinstance(actor, dict) else str(actor or "system")}


async def tuntaskan_titipan(order_id: str, actor: Any) -> None:
    """P1-F (R1-10) — Posting Gagal › Uang Muka Belum Masuk Titipan: penandanya sudah tertulis, pemindahannya gagal di tengah."""
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(order_id, "pindah uang"):
        o = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
        tanda = o.get("advance_to_deposit") or {}
        if tanda and not tanda.get("deposit_done"):
            await pindah_uang_muka_ke_titipan(o, tanda.get("by") or actor, tanda.get("reason") or "", 0.0, tanda.get("source_id") or "",
                                              tanda.get("kata") or "")


async def pindah_uang_muka_ke_titipan(order: Dict[str, Any], actor: Any, reason: str, amount: float,
                                      source_id: str, kata: str, penanda: str = "advance_to_deposit") -> float:
    """INTI pemindahan uang muka pesanan → TITIPAN pelanggan (`customers.deposit_balance`), dipakai pesanan batal /
    kedaluwarsa (`uang_muka_pesanan_batal_ke_titipan`) dan tutup sisa (BTP-4, kelebihan sesudah nilai pesanan turun ke
    yang dikirim). `amount` = nominal yang dipindah (dihitung pemanggil; dipakai hanya bila penanda belum ada),
    `source_id` = sumber baris penarikan di `payments[]` (id baris turunan → aman diulang), `kata` = keadaan pesanan
    untuk teks ("dibatalkan", "kedaluwarsa", "sisa ditutup").

    Tanpa jurnal: uang muka pesanan dan titipan sama-sama 2-1400 Uang Muka Pelanggan. Di pesanan ditulis baris penarikan
    (`ar_allocation_service.withdraw`, jenis `deposit`, `gl_bucket=advance`, `moved_to_deposit`) → terbayar pesanan dan
    uang muka tertahan turun sebesar `amount`, dan kwitansi asalnya tidak bisa lagi dibatalkan tanpa menarik titipannya
    (`reverse_check` menolak, 409). Aman diulang: penanda `advance_to_deposit` (satu per pesanan) ditulis sebelum
    titipan ditambah; ulangan mengikuti nominal & sumber penandanya, dan titipannya bertambah sekali saja. P1-F — `penanda`
    lain untuk peristiwa yang bisa terjadi berkali-kali pada pesanan yang tetap berjalan (harga turun). Finance
    (pemegang izin Meja Finance) diberi tahu — berhasil atau gagal. → nominal yang dipindah (0 = tidak ada / sudah dipindah)."""
    from services import ar_allocation_service as _alloc
    from services import gl_service as _gl
    order_id = order.get("id") or ""
    tanda = _isi(order, penanda)
    if not tanda:
        held = round(float(amount or 0), 2)
        if held <= EPS:
            return 0.0
        tanda = penanda_titipan(held, reason, source_id, kata, actor)
        res = await db.sales_orders.update_one({"id": order_id, penanda: {"$exists": False}}, {"$set": {penanda: tanda}})
        if not res.modified_count:   # proses lain lebih dulu menandai — ikuti penandanya
            tanda = _isi(await db.sales_orders.find_one({"id": order_id}, {"_id": 0, penanda: 1}) or {}, penanda)
    held = round(float(tanda.get("amount") or 0), 2)
    if held <= EPS or tanda.get("deposit_done"):
        return 0.0
    kata = tanda.get("kata") or kata
    try:
        await _alloc.withdraw(
            kind="deposit", order_id=order_id, amount=held, source_id=tanda.get("source_id") or source_id,
            source_number=order.get("number") or order_id, customer_id=order.get("customer_id") or "",
            entity_id=order.get("entity_id") or "", date=now_iso(), actor=actor, method="deposit",
            note=f"Uang muka dipindah ke titipan pelanggan (pesanan {kata}){(': ' + reason) if reason else ''}",
            extra={"gl_bucket": _gl.ADVANCE_BUCKET, "moved_to_deposit": True})
        # G5-A — PT pesanan; R2 (Q2) — bagian dari uang kwitansi yang belum pasti masuk ember menunggu.
        # G4-A — titipan ditambah DULU, penanda selesai menyusul: server yang mati di antaranya dulu meninggalkan penanda
        # selesai tanpa uangnya. Tanda langkah di dokumen pelanggan (`sekali`) menjaga uangnya masuk satu kali saja.
        from services import customer_deposit_service as _cds
        tunggu = await _cds.menunggu_dari_pesanan(order, held)
        await _adjust_deposit(order.get("customer_id") or "", held, order.get("entity_id") or "", menunggu=tunggu,
                              sekali=f"uang_muka:{tanda.get('source_id') or source_id}")
        klaim = await db.sales_orders.update_one(
            {"id": order_id, f"{penanda}.deposit_done": False},
            {"$set": {f"{penanda}.deposit_done": True, f"{penanda}.done_at": now_iso()}})
        if not klaim.modified_count:
            return 0.0
    except Exception as exc:
        await _beri_tahu_finance_titipan(order, held, reason, galat=str(exc) or type(exc).__name__, kata=kata)
        raise
    await _beri_tahu_finance_titipan(order, held, reason, kata=kata)
    return held


async def uang_muka_pesanan_batal_ke_titipan(order_id: str, actor: Any, reason: str = "") -> float:
    """S3 (pelatihan 18 Nov) — pesanan BATAL / kedaluwarsa yang sudah menerima uang muka: uang muka yang masih tertahan
    untuk pesanan itu (pembayaran ber-`gl_bucket=advance` yang belum direklas ke Piutang, paling banyak yang terbayar)
    dipindah menjadi TITIPAN pelanggan lewat `pindah_uang_muka_ke_titipan`, supaya bisa dikembalikan (Kasus ›
    Pengembalian dana ke pelanggan) atau dipakai pesanan lain. Dulu uang itu tertinggal di pesanan mati: tidak tampil di
    titipan maupun Laporan Uang Muka, padahal akun 2-1400 masih memegangnya. Hanya untuk pesanan mati (`DEAD_STATUSES`).
    → nominal yang dipindah (0 = tidak ada uang muka / sudah dipindah)."""
    from services import gl_service as _gl
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not order or order.get("status") not in DEAD_STATUSES:
        return 0.0
    held = 0.0
    if not order.get("advance_to_deposit"):
        from services import ar_allocation_service as _alloc
        if await _alloc.tandai_uang_lama(order_id):   # P1-F — uang lama yang belum bertanda ikut pindah
            order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or order
        held = min(await _gl.order_advance_unrecognized(order), order_paid(order))
    kata = "kedaluwarsa" if order.get("status") == "expired" else "dibatalkan"
    return await pindah_uang_muka_ke_titipan(order, actor, reason, held, f"batal_titipan:{order_id}", kata)


async def kelebihan_uang_muka(order_id: str) -> Tuple[Dict[str, Any], float]:
    """P1-F — `(pesanan, uang muka yang melebihi nilai pesanannya sekarang)`: min(uang muka belum terpakai, uang pelanggan −
    nilai pesanan − ongkir yang ditagihkan). Hitungan yang sama dengan tutup sisa (BTP-4)."""
    from services import ar_allocation_service as _alloc
    from services import credit_note_service as _cns
    from services import gl_service as _gl
    await _alloc.tandai_uang_lama(order_id)
    o = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
    ongkir = sum(float(x.get("gross") or 0) for x in o.get("extra_billing_lines") or [] if x.get("jenis") == "ongkir")
    lebih = min(await _gl.order_advance_unrecognized(o),
                _cns._uang_pelanggan(o) - (await _gl.order_effective_totals(o))["grand"] - ongkir) if o else 0.0
    return o, round(max(0.0, lebih), 2)


async def kelebihan_harga_turun_ke_titipan(order_id: str, actor: Any, perubahan: Dict[str, Any]) -> float:
    """P1-F (R1-5) — nilai pesanan yang uang mukanya sudah masuk turun: kelebihannya menjadi titipan pelanggan lewat pintu
    yang sama dengan pesanan batal dan tutup sisa, supaya bisa dikembalikan atau dipakai pesanan lain. Sekali per
    permintaan perubahan (`perubahan` = dokumennya). Pesanan bernota kredit koreksi harga tidak ikut: kelebihannya sudah
    dipegang notanya (`credit_note_service.pakai_sisa_nota` memakainya lagi bila tagihannya terbuka)."""
    from services.gl_service import NOTE_BUCKETS
    from services.pesanan_tuntas import kunci_pesanan
    penanda = f"titipan_harga_turun.{perubahan['id']}"
    async with kunci_pesanan(order_id, "pindah uang"):
        o, lebih = await kelebihan_uang_muka(order_id)
        if not o or (lebih <= EPS and not _isi(o, penanda)) or any(
                x.get("gl_bucket") in NOTE_BUCKETS for x in o.get("payments") or []):
            return 0.0
        return await pindah_uang_muka_ke_titipan(o, actor, perubahan.get("reason_label") or "", lebih,
                                                 f"harga_turun:{perubahan['id']}", "nilainya turun", penanda)


#: Temuan alur pembatalan 25 Nov — penerima = pemegang izin Meja Finance (`routers/work_desks.finance_desk`), per orang.
IZIN_MEJA_FINANCE = ("payment_variance", "decide")
NOTIF_TITIPAN_BATAL = "titipan_pesanan_batal"


async def _beri_tahu_finance_titipan(order: Dict[str, Any], amount: Optional[float], reason: str = "",
                                     galat: str = "", kata: str = "") -> None:
    """Uang muka pesanan batal/kedaluwarsa/sisa ditutup sudah (atau GAGAL) menjadi titipan → beri tahu pemegang izin
    Meja Finance di PT pesanan. Dulu hanya sales pemilik yang diberi tahu; Finance yang harus mengembalikan uang atau
    memakainya untuk pesanan lain harus mengecek daftar titipan sendiri. Best-effort: tidak pernah menggagalkan
    pemindahan. Gagal = tingkat `critical` (audit notifikasi N-17: `"danger"` tidak dikenal). `amount=None` = nominal
    belum terhitung (galat sebelum kelebihan dihitung, tutup sisa langkah 6)."""
    from services import notification_service as _ns
    kata = kata or ("kedaluwarsa" if order.get("status") == "expired" else "dibatalkan")
    nomor = order.get("number") or order.get("id")
    pelanggan = order.get("customer_name") or order.get("customer_id") or "-"
    alasan = f" Alasan: {reason}." if reason else ""
    if galat:
        jenis, severity = f"{NOTIF_TITIPAN_BATAL}_gagal", "critical"
        jumlah = rupiah(amount) if amount is not None else "uang (nominal belum terhitung)"
        title = f"{nomor} {kata}: uang muka BELUM jadi titipan pelanggan"
        body = (f"{pelanggan} — {jumlah} masih tertahan di pesanan ini (pesanan {kata}) dan belum masuk "
                f"titipan. Periksa pesanan dan titipan pelanggan ini.{alasan} Galat: {galat}")
    else:
        jenis, severity = NOTIF_TITIPAN_BATAL, "warning"
        title = f"{nomor} {kata}: uang muka jadi titipan pelanggan"
        body = (f"{pelanggan} — {rupiah(amount)} sekarang menjadi titipan. Kembalikan lewat Kasus › Pengembalian dana "
                f"ke pelanggan, atau pakai untuk pesanan lain.{alasan}")
    try:
        await _ns.create_addressed(
            permission=IZIN_MEJA_FINANCE, notif_type=jenis, ref=f"{jenis}:{order.get('id')}", title=title,
            body=body[:400], severity=severity, link="advance-report", entity_id=order.get("entity_id") or None)
    except Exception as exc:  # noqa: BLE001
        logging.getLogger(__name__).warning("Notifikasi titipan pesanan %s gagal: %s", order.get("id"), exc)


#: Ukuran halaman baca `list_open_orders` (batas teknis, bukan aturan bisnis): daftar dibaca sampai habis.
HALAMAN_PESANAN = 500


async def list_open_orders(customer_id: str, entity_id: Any = None, *,
                           kecuali_diajukan_batal: bool = False) -> List[Dict[str, Any]]:
    """Order AR terbuka (ada outstanding) untuk customer, tertua dulu (FIFO).
    `entity_id` str atau list scope (CX-02 — alokasi/daftar tidak lintas badan usaha).

    G2-A perbaikan putaran 1 (I-2, keputusan lead) — `kecuali_diajukan_batal=True` (SATU saringan untuk semua jalan
    FIFO: rencana & efek kwitansi, penilaian selisih tanpa alokasi, penebusan saldo kredit): pesanan yang permintaan
    BATALnya menunggu (`so_cancel_service.menahan_uang`) dikeluarkan, sehingga uang tanpa alokasi mengalir ke pesanan
    berikutnya atau menjadi titipan. Alokasi EKSPLISIT ke pesanan itu tetap ditolak `so_cancel_service.pagar_uang` (409).
    G2-fix (tinjauan akhir uang I-2) — permintaan tutup sisa tidak lagi dikeluarkan dari FIFO."""
    from services.so_cancel_service import menahan_uang
    q: Dict[str, Any] = {"customer_id": customer_id, "status": {"$nin": list(DEAD_STATUSES)}}
    if isinstance(entity_id, list):
        q["entity_id"] = {"$in": entity_id}
    elif entity_id and entity_id != "all":
        q["entity_id"] = entity_id
    # G2-fix (tinjauan akhir uang M-5, `02` D4) — dulu `to_list(2000)` memotong diam-diam sumber FIFO; kini pesanan mati
    # disaring di kueri dan sisanya dibaca berhalaman sampai habis.
    orders: List[Dict[str, Any]] = []
    while True:
        halaman = await db.sales_orders.find(q, {"_id": 0}).sort([("created_at", 1), ("id", 1)]).skip(
            len(orders)).limit(HALAMAN_PESANAN).to_list(HALAMAN_PESANAN)
        orders += halaman
        if len(halaman) < HALAMAN_PESANAN:
            break
    # Cek UI UAT v3 (S3) — pesanan TUNAI yang keluar lewat Surat Jalan dijurnal Dr Piutang per SJ (gl_service.
    # post_shipment_revenue), jadi pembayarannya dicatat lewat kwitansi seperti biasa. Hanya tunai TANPA SJ
    # (jurnal lama Dr Kas saat jual) yang tetap bukan piutang.
    cash_ids = [o["id"] for o in orders if order_payment_method(o) in NON_AR_METHODS]
    cash_with_sj = set(await db.shipments.distinct(
        "order_id", {"order_id": {"$in": cash_ids}, "status": {"$nin": ["cancelled", "void", "voided"]}})) if cash_ids else set()
    rows = []
    for o in orders:
        if o.get("status") in DEAD_STATUSES:
            continue
        if kecuali_diajukan_batal and menahan_uang(o):   # G2-fix (I-2) — hanya permintaan BATAL
            continue
        if order_payment_method(o) in NON_AR_METHODS and o["id"] not in cash_with_sj:
            continue
        gt = order_grand_total(o)
        paid = order_paid(o)
        outstanding = round(gt - paid, 2)
        if outstanding <= EPS:
            continue
        rows.append({
            "order_id": o["id"],
            "entity_id": o.get("entity_id", ""),
            "number": o.get("number", o["id"]),
            "grand_total": round(gt, 2),
            "paid_total": round(paid, 2),
            "outstanding": outstanding,
            "payment_status": o.get("payment_status") or _payment_status(gt, paid),
            "created_at": o.get("created_at"),
            # PM-T3 — instruksi bayar pesanan (PM-T2): bahan isian "Rekening penerima" form kwitansi dan peringatan
            # "Tidak sesuai instruksi bayar pesanan {nomor} ({rekening instruksi})".
            "receiving_account_id": o.get("receiving_account_id") or "",
            "receiving_account": dict(o.get("receiving_account") or {}),
            "payment_code": o.get("payment_code") or "",
        })
    rows.sort(key=lambda r: str(r.get("created_at") or ""))
    return rows


async def isi_tagih_sekarang(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """S3 (pelatihan 18 Nov) — tagihan terbuka bertermin DP: `due_now` = yang ditagih SEKARANG menurut jadwal tagihan
    (uang muka "sebelum kirim"), angka yang sama dengan baris Penagihan & Penerimaan. Bahan isian bawaan alokasi form
    Terima pembayaran — dulu terisi seluruh sisa pesanan, padahal yang ditransfer pelanggan baru uang mukanya.
    Pesanan bukan termin DP / tidak ada baris jatuh tempo: tanpa `due_now` (perilaku lama). Hanya untuk daftar layar.
    R19 — pesanan yang masih wajib bayar sebelum gudang: `due_now` = sisa wajib itu (`pay_hold_service.
    sisa_wajib_sebelum_gudang`, angka yang sama dengan harapan penilaian selisih), karena baris uang mukanya baru lahir
    saat pesanan dilepas."""
    from services import entity_master_service as ems
    from services import pay_hold_service as _phs
    from services.payment_variance_service import tagihan_uang_muka
    kode = {r["order_id"]: r for r in rows}
    orders = [o async for o in db.sales_orders.find({"id": {"$in": list(kode)}}, {"_id": 0})]
    dp_cache: Dict[Any, float] = {}
    for o in orders:
        sisa_gudang = await _phs.sisa_wajib_sebelum_gudang(o)
        if sisa_gudang is not None:
            kode[o["id"]]["due_now"] = round(min(sisa_gudang, kode[o["id"]]["outstanding"]), 2)
            continue
        code = o.get("payment_term_code") or ""
        key = (code, o.get("entity_id") or "")
        if not code:
            continue
        if key not in dp_cache:
            row = await ems.resolve_row("payment-terms", code, key[1], include_inactive=True)
            dp_cache[key] = float((row or {}).get("dp_percent") or 0)
        if dp_cache[key] <= 0:
            continue
        um = await tagihan_uang_muka(o)
        if um and um["due_now"] > EPS:
            kode[o["id"]]["due_now"] = round(min(um["due_now"], kode[o["id"]]["outstanding"]), 2)
    return rows


#: LB-T4 (B3) — pesan pemandu kwitansi transfer sales ke pesanan yang menunggu lapor bayar.
PESAN_PAKAI_LAPOR_BAYAR = "Pesanan ini menunggu lapor bayar — pakai Lapor bayar"
#: G5-A T2 (E6 + B3, audit 10-DP-08) — "Terima titipan" non-tunai oleh pelaku tanpa `payment_report.decide`: uangnya belum
#: dicek Finance, jadi tidak langsung berjurnal; jalannya laporan bayar tanpa pesanan ("Lapor titipan").
KODE_LAPOR_TITIPAN = "lapor_titipan"
PESAN_LAPOR_TITIPAN = ("Transfer untuk titipan dicek Finance dulu. Kirim lewat “Lapor titipan” dengan bukti transfernya; "
                       "kwitansi terbit saat Finance menerima.")
PESAN_TITIPAN_ALOKASI = "Terima titipan tidak dialokasikan ke pesanan. Pakai Terima pembayaran untuk melunasi pesanan."
PESAN_TITIPAN_PAKAI = "Terima titipan tidak memakai titipan lama. Pakai Terima pembayaran untuk memakai titipan."
PESAN_TITIPAN_SELISIH = "Terima titipan tidak punya selisih bayar untuk diputus — seluruh uang menjadi titipan."
#: Kalimat selisih kwitansi titipan murni (disimpan di blok `variance`, tanpa keputusan).
KET_TITIPAN = "Seluruh uang diterima sebagai titipan pelanggan (tanpa pesanan)"


def _tujuan_keputusan_alokasi(payload: Dict[str, Any]) -> List[str]:
    """Pesanan yang akan dibayar keputusan selisih "alokasikan ke pesanan lain" yang dikirim bersama kwitansi
    (`payload.variance = {kind: "allocate", allocations: [...]}` → `payment_variance_service.decide_receipt`). Dibangun
    dengan rencana YANG SAMA dengan pembayarnya (`payment_variance_service._rencana_alokasi`, id dinormalkan
    `ar_allocation_service.id_pesanan`) — R11: id berspasi tidak bisa lolos pagar lalu tetap dibayar."""
    v = payload.get("variance") or {}
    if not isinstance(v, dict) or str(v.get("kind") or "").strip() != "allocate":
        return []
    from services import payment_variance_service as _pvs
    return [r["order_id"] for r in _pvs._rencana_alokasi([a for a in v.get("allocations") or [] if isinstance(a, dict)])]


async def pagar_lapor_bayar(actor: Any, order_ids: List[Any]) -> None:
    """LB-T4 (B3, ketetapan R11) — SATU pagar untuk setiap jalan uang/titipan ke pesanan: pelaku tanpa
    `payment_report.decide` tidak boleh mengalokasikan APA PUN ke pesanan yang wajib bayar dulu dan belum dilepas ke
    gudang (`pay_hold_service.wajib_bayar_sebelum_gudang`, R12 — termasuk sebelum disetujui, sebelum penanda `pay_hold`
    ada) — uang baru non-tunai, deposit/titipan pelanggan, saldo kredit, titipan bank, maupun pelunasan kasus keuangan.
    Pengecualian diputus pemanggilnya, tidak di sini: uang TUNAI baru di kwitansi (diatur `pembayaran.sales_terima_tunai`,
    `_pagar_lapor_bayar`) dan saldo retur pesanan pengganti (R18-a, `store_credit_service`). Id dinormalkan `ar_allocation_service.id_pesanan`. Tanpa tulisan; 409 berkalimat.

    Pemanggil: `create_receipt` (alokasi kwitansi + keputusan selisih yang dikirim bersamanya),
    `payment_variance_service.decide_receipt` (keputusan "alokasikan" dari antrean), `store_credit_service._redeem_locked`
    (penebusan saldo kredit — R18-a: kecuali saldo retur yang diterapkan otomatis ke pesanan pengganti,
    `store_credit_service.SUMBER_RETUR_PENGGANTI`), `routers/bank_reconciliation.allocate_holding` (titipan dana bank),
    dan `finance_case_service.resolve` (pelunasan lewat kasus keuangan)."""
    from services.ar_allocation_service import id_pesanan
    ids = list(dict.fromkeys(i for i in (id_pesanan(x) for x in order_ids or []) if i))
    if not ids:
        return
    # G2-A T4 (10-DP-06, M4) — pesanan yang sedang diajukan batal/tutup sisa tidak menerima uang biasa: berlaku untuk
    # SEMUA pelaku, jadi diperiksa sebelum pengecualian pemutus lapor bayar.
    from services import so_cancel_service as _scs
    await _scs.pagar_uang(ids)
    from dependencies import has_permission
    if await has_permission(actor if isinstance(actor, dict) else {}, "payment_report", "decide"):
        return
    from services import pay_hold_service as _phs
    async for o in db.sales_orders.find({"id": {"$in": ids}, "status": {"$in": list(_phs.STATUS_SEBELUM_GUDANG)}},
                                        {"_id": 0}):
        if await _phs.wajib_bayar_sebelum_gudang(o):
            raise HTTPException(status_code=409, detail=PESAN_PAKAI_LAPOR_BAYAR)


async def _pagar_lapor_bayar(payload: Dict[str, Any], actor: Dict[str, Any], *, entity_id: str, method: str,
                             amount: float, use_deposit_amount: float, customer_id: str, total_funds: float) -> None:
    """B3 untuk kwitansi: pesanan yang akan menerima dana kwitansi ini (alokasi eksplisit atau rencana FIFO yang sama
    dengan efeknya) + tujuan keputusan selisih "alokasikan" yang dikirim bersamanya → `pagar_lapor_bayar`. Alokasi
    kwitansi dikecualikan HANYA bila seluruh dananya uang TUNAI baru (cara bayar tunai daftar induk,
    `payment_method_service.is_cash`, tanpa deposit dipakai) — tunai diatur `pembayaran.sales_terima_tunai`. Keputusan
    selisih "alokasikan" memakai titipan pelanggan, jadi selalu dinilai."""
    # G2-A T4 (10-DP-06, M4) — pesanan tujuan (alokasi eksplisit / rencana FIFO + keputusan selisih) yang sedang
    # diajukan batal/tutup sisa → 409 untuk SEMUA pelaku, termasuk tunai baru dan kwitansi dari mutasi.
    titipan_murni = bool(payload.get("jadikan_titipan"))
    rencana = await _rencana_pesanan(customer_id, entity_id, payload.get("allocations") or [], total_funds,
                                     titipan_murni=titipan_murni)
    tujuan = _tujuan_keputusan_alokasi(payload)
    from services import so_cancel_service as _scs
    await _scs.pagar_uang(rencana + tujuan)
    # F1 — pelaku sistem mutasi bank (kwitansi bersumber mutasi, uangnya sudah terbukti masuk rekening) dikecualikan.
    from services.bank_auto_receipt_service import SUMBER as _SUMBER_MUTASI
    if payload.get("source") == _SUMBER_MUTASI and (actor or {}).get("sistem") == _SUMBER_MUTASI:
        return
    from services import payment_method_service as _pms
    tunai_baru = amount > EPS and use_deposit_amount <= EPS and await _pms.is_cash(entity_id, method)
    if titipan_murni:
        # G5-A T2 (E6 + B3) — tunai mengikuti D1 (`cash_holding_service.mode_tunai`); non-tunai hanya oleh pemutus laporan
        # bayar, selain itu lewat "Lapor titipan" (409 berkode, sebelum tulisan apa pun).
        from dependencies import has_permission
        if not tunai_baru and not await has_permission(actor if isinstance(actor, dict) else {},
                                                       "payment_report", "decide"):
            raise HTTPException(status_code=409, detail={"code": KODE_LAPOR_TITIPAN, "message": PESAN_LAPOR_TITIPAN})
        return
    ids: List[str] = [] if tunai_baru else rencana
    await pagar_lapor_bayar(actor, ids + tujuan)


async def buka_tahan_bayar(order_ids: List[str], actor: Dict[str, Any], why: str) -> List[str]:
    """LB-T4 (R5, R10-d, R10-e) — sesudah uang SAH masuk ke pesanan: pesanan yang sedang ditahan bayar
    (`pay_hold_service.ditahan`) diperiksa ulang lewat `pay_hold_service.clear_if_paid` (buka tahan bila bagian wajib
    sudah terbayar, lalu lepas otomatis bila Admin Sales sudah "Periksa & lepas"). Dipanggil di titik selesai setiap
    jalan uang ke pesanan: kwitansi tuntas (`create_receipt`, termasuk Terima lapor bayar), keputusan selisih
    "alokasikan" (`payment_variance_service`), dan kwitansi yang baru cocok mutasi bank (`bank_recon_service`, dasar
    `terverifikasi`). Efek samping: galat dicatat, uang tetap sah. → id pesanan yang dilepas ke gudang."""
    out: List[str] = []
    try:
        ids = list(dict.fromkeys(str(i) for i in order_ids or [] if i))
        if not ids:
            return out
        from services import pay_hold_service as _phs
        tahan = [o["id"] async for o in db.sales_orders.find(
            {"id": {"$in": ids}, **_phs.saringan_ditahan()}, {"_id": 0, "id": 1})]
        from services import syarat_kirim   # C5 — banyak pesanan sekaligus: sisanya menyusul di latar, uangnya dijawab dulu
        for oid in tahan[:syarat_kirim.LANGSUNG]:
            try:
                if await _phs.clear_if_paid(oid, actor, why=why):
                    out.append(oid)
            except Exception as exc:  # noqa: BLE001
                logger.warning("[pay_hold] buka tahan bayar %s sesudah %s gagal: %s", oid, why, exc)
        syarat_kirim.menyusul(lambda oid: _phs.clear_if_paid(oid, actor, why=why), tahan[syarat_kirim.LANGSUNG:])
    except Exception as exc:  # noqa: BLE001
        logger.warning("[pay_hold] pemeriksaan tahan bayar sesudah %s gagal: %s", why, exc)
    return out


async def create_receipt(payload: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import niat
    # G7-T (UANG-07) — kiriman ulang permintaan yang terputus: kwitansi pertama yang diteruskan, bukan yang kedua.
    # Dari lapor bayar / baris mutasi bank: kuncinya dokumen itu sendiri (Terima yang diulang tidak membawa kunci kirim).
    asal = next((f"{k}:{payload[k]}" for k in ("payment_report_id", "bank_line_id") if payload.get(k)), "")
    kunci = asal or niat.kunci_niat("ar_receipt", payload)
    lama = await niat.kiriman_ulang("ar_receipt", kunci)
    if lama and lama["gl_status"] != "posted":
        return await niat.lanjutkan(lama["id"], paksa=not asal)
    if lama:
        r = await db.ar_receipts.find_one({"id": lama["doc_id"], "status": {"$ne": "void"}}, {"_id": 0})
        if r:
            return safe_doc(r)
    customer = await db.customers.find_one({"id": payload.get("customer_id")}, {"_id": 0})
    if not customer:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")

    amount = round(float(payload.get("amount", 0) or 0), 2)              # kas baru diterima
    use_deposit_amount = round(float(payload.get("use_deposit_amount", 0) or 0), 2)  # dana dari deposit (P2-5)
    if amount < 0 or use_deposit_amount < 0:
        raise HTTPException(status_code=400, detail="Jumlah pembayaran tidak valid")

    total_funds = round(amount + use_deposit_amount, 2)
    if total_funds <= EPS:
        raise HTTPException(status_code=400, detail="Jumlah pembayaran harus > 0")
    # G5-A T2 (E6) — "Terima titipan": seluruh uang baru menjadi titipan PT kwitansi; tanpa alokasi, tanpa titipan lama,
    # tanpa keputusan selisih (400 sebelum tulisan apa pun).
    if payload.get("jadikan_titipan"):
        from services.payment_report_service import periksa_pelanggan_titipan
        periksa_pelanggan_titipan(customer)   # G5-A R1 (T2 Minor) — pelanggan nonaktif / sudah digabung → 400
        if payload.get("allocations"):
            raise HTTPException(status_code=400, detail=PESAN_TITIPAN_ALOKASI)
        if use_deposit_amount > EPS:
            raise HTTPException(status_code=400, detail=PESAN_TITIPAN_PAKAI)
        if payload.get("variance"):
            raise HTTPException(status_code=400, detail=PESAN_TITIPAN_SELISIH)

    receipt_date = payload.get("receipt_date") or now_iso()
    # FASE E-1 (E1.10) — kwitansi milik badan usaha pelanggan/konteks, bukan default.
    entity_id = (payload.get("entity_id") or customer.get("entity_id")
                 or active_entity_or(DEFAULT_ENTITY_ID))
    # G5-A T1 (M1) — titipan yang dipakai hanya titipan PT kwitansi ini (400 sebelum tulisan apa pun).
    if use_deposit_amount > EPS:
        from services import customer_deposit_service as _cds
        await _cds.periksa_cukup(customer["id"], entity_id, use_deposit_amount)
    # PM-T1 — cara bayar dari daftar induk (kata lama → kode kanonik; tak dikenal / nonaktif di PT ini → 400)
    # SEBELUM apa pun ditulis.
    from services import payment_method_service as _pms
    try:
        cara = await _pms.wajib(entity_id, payload.get("method") or "transfer", arah="masuk")
    except _pms.CaraBayarError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    method = cara["code"]
    # G5-A R1/R2 (keputusan lead, Q6) — kwitansi NON-TUNAI apa pun yang bukan kwitansi laporan (manual, Terima titipan,
    # dari mutasi) saat Lapor titipan pelanggan ini yang mungkin uang yang sama masih menunggu → 409 berarah.
    if not payload.get("payment_report_id") and amount > EPS and not await _pms.is_cash(entity_id, method):
        from services import payment_report_service as _prs_g
        titip = await _prs_g.laporan_titipan_tertunda(customer["id"], entity_id, amount, receipt_date)
        if titip:
            raise HTTPException(status_code=409, detail=_prs_g.PESAN_TITIPAN_TERTUNDA.format(nomor=", ".join(titip)))
    # LB-T4 (B3, R11) — pencatat tanpa `payment_report.decide` tidak boleh mengalokasikan apa pun (kecuali uang tunai baru)
    # ke pesanan yang tertahan bayar; ditolak SEBELUM apa pun ditulis — uangnya dilaporkan lewat Lapor bayar.
    await _pagar_lapor_bayar(payload, actor, entity_id=entity_id, method=method, amount=amount,
                             use_deposit_amount=use_deposit_amount, customer_id=customer["id"],
                             total_funds=total_funds)
    # FN-10 — periode tertutup ditolak SEBELUM kwitansi/alokasi/deposit dimutasi.
    from services import gl_service as _glp
    try:
        await _glp.preflight_posting(entity_id, receipt_date)
    except _glp.ClosedPeriodError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    # PM-T4 (K-36) — tunai yang dicatat bukan pemegang kas (`cash.create`): `pembayaran.sales_terima_tunai` PT kwitansi
    # menentukan kas langsung (bawaan, perilaku lama) / titipan di tangan pencatat / dilarang (403). Batas titipan per
    # orang diperiksa di sini (409) — semua SEBELUM nomor, deposit, dan alokasi.
    from services import cash_holding_service as _cth
    mode_tunai = await _cth.mode_tunai(entity_id, actor, cara, amount)
    titipan = mode_tunai == _cth.MODE_TITIPAN
    if titipan:
        await _cth.periksa_batas(entity_id, actor, amount)
    # PK-20 + PM-T3 — rekening penerima (milik PT, aktif, penerimaan pelanggan, melayani cara bayar), nomor referensi,
    # jatuh tempo giro, dan tanda "tidak sesuai instruksi" diperiksa SEBELUM kwitansi/alokasi/deposit.
    uang = await periksa_uang_masuk(payload, entity_id=entity_id, cara=cara, amount=amount,
                                    customer_id=customer["id"], total_funds=total_funds, titipan=titipan)
    uang["titipan"] = titipan
    payload["account_id"] = uang["account_id"]
    payload["_uang_masuk"] = uang
    # G6-B — semua pesanan yang akan dibayar dikunci dalam SATU panggilan, lalu sisa tagihannya diperiksa dan ditulis di
    # dalamnya: koreksi pesanan yang sedang disetujui selesai dulu, atau menunggu uang ini.
    async with _pegang_tujuan(payload, customer["id"], entity_id, total_funds) as tujuan:
        # PK-19 (SL-08, FX-05) — SEMUA target eksplisit diperiksa satu pemeriksa (pelanggan, PT, status pesanan, sisa
        # tagihan) SEBELUM deposit direservasi; tolak di sini = tidak ada kwitansi, kas, deposit, maupun baris.
        explicit = payload.get("allocations") or []
        if explicit:
            total_alloc = round(sum(float(a.get("amount", 0) or 0) for a in explicit), 2)
            if total_alloc > total_funds + EPS:
                raise HTTPException(status_code=400, detail="Total alokasi melebihi dana (kas + deposit)")
            from services import ar_allocation_service as _aas
            await _aas.validate_targets(
                "kas" if amount > EPS else "deposit",
                [{"order_id": a.get("order_id"), "amount": a.get("amount")} for a in explicit
                 if round(float(a.get("amount", 0) or 0), 2) > 0],
                customer_id=customer["id"], entity_id=entity_id)

        receipt_id = new_id("arc")
        number = await next_doc_number("ar_receipts", "number", "AR-", entity_id=entity_id)
        n = await niat.mulai("ar_receipt", receipt_id, entity_id=entity_id, number=number, amount=total_funds, actor=actor,
                             kunci=kunci, isi={"payload": payload, "customer_id": customer["id"], "amount": amount,
                                               "use_deposit_amount": use_deposit_amount, "total_funds": total_funds,
                                               "method": method, "receipt_date": receipt_date, "kartu": card_field()})
        return await _jalankan_kwitansi(n, actor, customer, tujuan)


async def lanjutkan_kwitansi(n: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T (UANG-07) — teruskan kwitansi yang prosesnya mati, atas nama pencatatnya (wewenangnya yang dinilai)."""
    pencatat = await db.users.find_one({"id": (n.get("actor") or {}).get("id") or "__none__"}, {"_id": 0, "password_hash": 0})
    customer = await db.customers.find_one({"id": n["isi"]["customer_id"]}, {"_id": 0})
    if not customer:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    lapor = (n["isi"].get("payload") or {}).get("payment_report_id")
    if lapor and not n["langkah"].get("batal") and await db.payment_reports.find_one(
            {"id": lapor, "status": "ditolak"}, {"_id": 1}) and not await db.ar_receipts.find_one(
            {"id": n["doc_id"], "effects_done": True}, {"_id": 1}):   # sempat ditolak Finance selagi terhenti
        from services import niat
        await niat.catat(n, batal="lapor bayarnya sudah ditolak")
    # G6-B — kunci pesanan yang sama dengan saat dicatat, diambil sebelum langkah apa pun diteruskan
    from services.pesanan_tuntas import kunci_pesanan
    pelaku = {**(n.get("actor") or {}), **(pencatat or {})}
    if n["langkah"].get("rencana"):
        rencana = n["langkah"]["rencana"].get("alokasi") or []
        async with kunci_pesanan([str(x[0]) for x in rencana], "catat uang masuk"):
            return await _jalankan_kwitansi(n, pelaku, customer, rencana, diteruskan=True)
    async with _pegang_tujuan(n["isi"].get("payload") or {}, customer["id"], n["entity_id"], n["isi"]["total_funds"]) as tujuan:
        return await _jalankan_kwitansi(n, pelaku, customer, tujuan, diteruskan=True)


NOTIF_KWITANSI_BATAL = "kwitansi_batal_tercatat"


async def _kabari_kwitansi_batal(n: Dict[str, Any], customer: Dict[str, Any], sebab: str) -> None:
    """P1-F (R1-17) — pembayaran yang sempat terhenti akhirnya dibatalkan sistem. Pencatatnya sudah tidak menunggu di layar, jadi
    Finance diberi tahu nomor, pelanggan, nominal, dan sebabnya. Tidak pernah menggagalkan pembatalannya."""
    from services import notification_service as _ns
    try:
        await _ns.create_addressed(
            permission=IZIN_MEJA_FINANCE, notif_type=NOTIF_KWITANSI_BATAL, ref=f"{NOTIF_KWITANSI_BATAL}:{n['doc_id']}",
            title=f"Pembayaran {n.get('number') or ''} batal tercatat", severity="critical", link="collection-worklist",
            entity_id=n.get("entity_id") or None,
            body=(f"{customer.get('name') or 'Pelanggan'}, {rupiah(n['isi'].get('total_funds') or 0)}. Pencatatannya sempat terhenti dan "
                  f"tidak bisa diteruskan: {sebab.rstrip('.')}. Catat lagi bila uangnya memang diterima.")[:400])
    except Exception as exc:  # noqa: BLE001
        logger.warning("Kabar pembayaran %s batal tercatat gagal dikirim: %s", n.get("number"), exc)


async def _jalankan_kwitansi(n: Dict[str, Any], actor: Dict[str, Any], customer: Dict[str, Any],
                             tujuan: List[Any], *, diteruskan: bool = False) -> Dict[str, Any]:
    """Semua tulisan kwitansi sesudah niatnya; aman diulang dari awal. `tujuan` = alokasinya, pesanannya sedang dipegang.
    `diteruskan` = prosesnya pernah mati: bila akhirnya dibatalkan, Finance dikabari."""
    from services import niat
    a, receipt_id, entity_id = n["isi"], n["doc_id"], n["entity_id"]
    pakai = a["use_deposit_amount"]
    if n["langkah"].get("batal"):   # mati saat sedang dibatalkan → pembatalannya yang diteruskan
        await _kabari_kwitansi_batal(n, customer, n["langkah"]["batal"])
        await _cabut_niat(n)
        raise HTTPException(status_code=409, detail=f"Pembayaran {n['number']} batal tercatat: {n['langkah']['batal']}")
    try:
        # W2-017 — dana deposit DIRESERVASI (CAS) sebelum alokasi SO; gagal → 409 tanpa efek apa pun.
        await _adjust_deposit(customer["id"], -pakai, entity_id, sekali=f"{receipt_id}:pakai")
    except BaseException as exc:
        if diteruskan:
            await _kabari_kwitansi_batal(n, customer, str(getattr(exc, "detail", "") or exc))
        await niat.tutup(n, batal=True)
        raise
    try:
        out = await _create_receipt_after_reserve(a["payload"], actor, customer, a["amount"], pakai, a["total_funds"],
                                                  a["method"], a["receipt_date"], entity_id, receipt_id, n["number"], n, tujuan)
    except BaseException as exc:
        # G3 V3-AR-01 — kwitansi yang efeknya belum tuntas (atau belum lahir) dibatalkan SELURUHNYA:
        # alokasi SO dicari dari data (payments.receipt_id), bukan daftar di memori.
        r = await db.ar_receipts.find_one({"id": receipt_id}, {"_id": 0})
        if not r or r.get("effects_done") is False:
            sebab = str(getattr(exc, "detail", "") or exc or exc.__class__.__name__)[:300]
            await niat.catat(n, batal=sebab)
            if diteruskan:
                await _kabari_kwitansi_batal(n, customer, sebab)
            await _rollback_unfinished_receipt(receipt_id, r, customer["id"], pakai, entity_id)
            await niat.tutup(n, batal=True)
        else:
            await niat.gagal(n, getattr(exc, "detail", None) or exc)
        raise
    if not await niat.tutup(n):
        raise HTTPException(status_code=409, detail="Pembayaran ini sudah diteruskan proses lain. Muat ulang.")
    return out


async def _cabut_niat(n: Dict[str, Any]) -> None:
    from services import niat
    r = await db.ar_receipts.find_one({"id": n["doc_id"]}, {"_id": 0})
    await _rollback_unfinished_receipt(n["doc_id"], r, n["isi"]["customer_id"], n["isi"]["use_deposit_amount"], n["entity_id"])
    await niat.tutup(n, batal=True)


async def batalkan_kwitansi_terhenti(n: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """G7-T — orang memutuskan kwitansi yang prosesnya terhenti tidak diteruskan. Hanya yang belum tuntas."""
    from services import niat
    if await db.ar_receipts.find_one({"id": n["doc_id"], "effects_done": {"$ne": False}}, {"_id": 1}):
        raise HTTPException(status_code=409, detail=(f"Kwitansi {n['number']} sudah jadi. Tekan Lanjutkan untuk menutup "
                                                     "prosesnya, lalu batalkan kwitansinya di Penerimaan Pembayaran."))
    await niat.catat(n, batal=f"tidak diteruskan oleh {actor.get('name') or 'Admin'}")
    await _cabut_niat(n)


async def _rollback_unfinished_receipt(receipt_id: str, r: Optional[Dict[str, Any]], customer_id: str,
                                       use_deposit_amount: float, entity_id: str) -> None:
    from services import customer_deposit_service as _cds
    from services import gl_service as _gl
    from services import kas_void_klaim as _kvk
    # P1-F — kas dulu, bersyarat belum dicocokkan mutasi bank: yang sudah tercocok menolak sebelum apa pun dicabut.
    async for c in db.cash_transactions.find({"ref_type": "ar_receipt", "ref_id": receipt_id, "status": {"$ne": "void"}},
                                             {"_id": 0, "id": 1}):
        try:
            await _kvk.void_dokumen(c["id"], alasan="pembayaran batal tercatat", oleh="system")
        except _kvk.KasTidakDibatalkan as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    # PK-19 — kwitansi yang gagal lahir tidak pernah sah: barisnya DICABUT (bukan dibalik) lewat modul alokasi.
    from services import ar_allocation_service as _aas
    await _aas.remove_unborn(receipt_id)
    # G7-T — termasuk kas yang sudah `void`: bila mati di sini, jurnal pembaliknya belum tentu sempat terbit (idempoten).
    async for c in db.cash_transactions.find({"ref_type": "ar_receipt", "ref_id": receipt_id}, {"_id": 0, "id": 1}):
        try:
            await _gl.post_cash_void(c["id"], label=f"rollback {receipt_id}", created_by="system")
        except Exception as exc:  # noqa: BLE001
            logger.error("[create_receipt] rollback jurnal kas %s gagal: %s", c["id"], exc)
    if r and r.get("cash_holding_id"):   # PM-T4 — titipan kwitansi yang gagal lahir dibatalkan + jurnalnya dibalik
        from services import cash_holding_service as _cth
        await _cth.batal_lahir(receipt_id)
    if r:
        try:
            await _gl.reverse_deposit_only_receipt(receipt_id, label=f"rollback {r.get('number', '')}",
                                                   created_by="system")
        except Exception as exc:  # noqa: BLE001
            logger.error("[create_receipt] rollback reklas deposit %s gagal: %s", receipt_id, exc)
        if r.get("deposit_credited"):   # G5-A R2 — entri ember menunggu kwitansi ini ikut dicabut
            await _adjust_deposit(customer_id, -float(r.get("unapplied_amount") or 0), entity_id, cabut=receipt_id,
                                  sekali=f"{receipt_id}:cabut")
        await db.ar_receipt_failures.update_one({"id": receipt_id}, {"$setOnInsert": {**r, "failed_at": now_iso()}},
                                                upsert=True)
    # Kompensasi reservasi. P1-F — hanya bila titipannya memang sempat dikurangi: proses yang mati sebelum langkah itu dulu
    # MENAMBAH titipan pelanggan dengan uang yang tidak pernah ada.
    if use_deposit_amount > EPS and await _cds.sudah_langkah(customer_id, f"{receipt_id}:pakai"):
        await _adjust_deposit(customer_id, use_deposit_amount, entity_id, sekali=f"{receipt_id}:kembali")
    if r:   # G7-T — dihapus PALING AKHIR: selama barisnya ada, pembatalan yang terputus masih bisa diulang
        from services import doc_refs_service as _refs
        await _refs.safe_unlink_all("ar_receipt", receipt_id)   # INV-REF-04 — pesanannya sudah ditautkan ke kwitansi ini
        await db.ar_receipts.delete_one({"id": receipt_id, "effects_done": False})


async def _create_receipt_after_reserve(payload, actor, customer, amount, use_deposit_amount, total_funds,
                                       method, receipt_date, entity_id, receipt_id, number, n, tujuan) -> Dict[str, Any]:

    from services import niat as _niat
    # FASE G-3 — hitung SELISIH PEMBAYARAN sebelum alokasi mengubah outstanding.
    # `expected` selalu dihitung server-side dari tagihan yang jatuh tempo, sehingga
    # sisi klien tidak bisa mengarang angka "seharusnya".
    from services import payment_variance_service as pvs
    explicit = payload.get("allocations") or []
    titipan_murni = bool(payload.get("jadikan_titipan"))
    if n["langkah"].get("rencana"):   # G7-T — dilanjutkan: sisa tagihan sekarang sudah berubah oleh sebagian alokasinya
        assessment = n["langkah"]["rencana"]["selisih"]
    elif titipan_murni:   # G5-A T2 — tanpa pesanan tujuan: bukan selisih, tidak ada yang diputus
        assessment = {"expected": 0.0, "funds": total_funds, "capacity": 0.0, "boundary": 0.0,
                      "boundary_label": "titipan pelanggan", "delta": 0.0, "direction": pvs.DIR_NONE,
                      "tolerance": 0.0, "needs_decision": False, "targets": [], "explain": [KET_TITIPAN]}
    else:
        assessment = await pvs.pre_assess(customer["id"], total_funds, explicit,
                                          as_of=receipt_date, entity_id=entity_id)

    # Tentukan alokasi (dibatasi total dana = kas baru + deposit dipakai). PK-19 — tiap alokasi lewat SATU fungsi
    # alokasi (`ar_allocation_service.allocate`) dan dipecah menurut sumber dananya: kas baru dipakai lebih dulu, lalu
    # deposit, menurut urutan alokasi (ASUMSI unit: baris `kas` = uang yang benar-benar masuk). Galat di tengah →
    # kompensasi `_rollback_unfinished_receipt` (kwitansi belum lahir → barisnya dicabut).
    from services import ar_allocation_service as _aas
    dana = {"kas": amount, "deposit": use_deposit_amount}

    async def _alokasikan(i: int, oid: str, amt: float, line_seq: int = 0) -> Dict[str, Any]:
        parts: List[Dict[str, Any]] = []
        res: Dict[str, Any] = {}
        for kind in ("kas", "deposit"):
            take = round(min(dana[kind], amt - sum(p["amount"] for p in parts)), 2)
            if take <= EPS:
                continue
            res = await _aas.allocate(
                kind=kind, order_id=oid, amount=take, source_id=receipt_id, source_number=number,
                customer_id=customer["id"], entity_id=entity_id, date=receipt_date, actor=actor,
                method=method if kind == "kas" else "deposit", plan_line_seq=line_seq, seq=str(i),
                saldo=False)   # G6-B — saldo pelanggan dihitung sekali di akhir kwitansi, bukan tiap pesanan
            dana[kind] = round(dana[kind] - take, 2)
            parts.append({"kind": kind, "amount": take, "payment_id": res["payment_id"]})
        return {"order_id": oid, "order_number": res.get("order_number", oid), "applied": round(amt, 2),
                "outstanding_after": res.get("outstanding_after"), "payment_status": res.get("payment_status"),
                "entity_id": res.get("entity_id", ""), "plan_line_seq": int(line_seq or 0), "parts": parts}

    allocations: List[Dict[str, Any]] = []
    planned = (n["langkah"].get("rencana") or {}).get("alokasi", tujuan)
    if not n["langkah"].get("rencana"):
        await _niat.catat(n, rencana={"selisih": assessment, "alokasi": [list(x) for x in planned]})
    for i, (oid, amt, seq) in enumerate(planned):
        allocations.append(await _alokasikan(i, oid, amt, seq))

    applied_total = round(sum(a["applied"] for a in allocations), 2)
    unapplied = round(total_funds - applied_total, 2)
    uang = payload.get("_uang_masuk") or {}
    # Perubahan deposit: deposit terpakai berkurang, sisa tak teralokasi masuk deposit (P2-5).
    deposit_delta = round(unapplied - use_deposit_amount, 2)

    doc = {
        "id": receipt_id,
        "number": number,
        "customer_id": customer["id"],
        "customer_name": customer.get("name", ""),
        "entity_id": entity_id,
        "receipt_date": receipt_date,
        "method": method,
        "amount": amount,
        "used_deposit": use_deposit_amount,
        "total_funds": total_funds,
        "applied_total": applied_total,
        "unapplied_amount": unapplied,
        "deposit_delta": deposit_delta,
        "allocations": allocations,
        "jadikan_titipan": titipan_murni,   # G5-A T2 (E6) — "Terima titipan": seluruh uang menjadi titipan pelanggan
        "account_id": payload.get("account_id") or "",   # PK-20 — rekening penerima kas (kosong = tanpa kas baru)
        # PM-T3 — cara bayar kanonik (`method` tetap ditulis sama untuk pembaca lama), potret rekening, referensi,
        # tanda tidak sesuai instruksi, dan status verifikasi bank (diisi rekonsiliasi).
        "payment_method_code": method,
        "account_snapshot": uang.get("account_snapshot") or {},
        "reference_no": uang.get("reference_no", ""),
        "giro_due_date": uang.get("giro_due_date", ""),
        "proof_url": uang.get("proof_url", ""),
        "instruction_mismatch": bool(uang.get("instruction_mismatch")),
        "mismatch_note": uang.get("mismatch_note", ""),
        "instruction_mismatch_orders": uang.get("instruction_mismatch_orders") or [],
        **VERIFIKASI_AWAL,
        # PM-T4 — kwitansi tunai yang uangnya dicatat sebagai titipan di tangan pencatatnya (tanpa kas sampai disetor).
        "cash_holding_id": _titipan_id(receipt_id) if uang.get("titipan") else "",
        "notes": payload.get("notes", ""),
        "status": "posted",
        "effects_done": False,   # G3 V3-AR-01 — True hanya setelah kas/GL/deposit tuntas
        # FASE G-3 — catatan selisih pembayaran (bahan antrean keputusan & INV-VAR).
        "variance": pvs.variance_block(assessment),
        "created_by": actor.get("id"),
        "created_by_name": actor.get("name", ""),
        "created_at": now_iso(),
        "updated_at": now_iso(),
        # AG-T3 — kwitansi dari kartu tindakan asisten yang disetujui (hanya kartu `running` milik sesi ini).
        **n["isi"]["kartu"],
        # LB-T4 — rujukan balik ke laporan bayar yang diterima Finance (opsional; hanya pemanggil layanan yang mengisinya —
        # `POST /ar-receipts` tidak menerima isian ini). Kunci pemulihan Terima: satu laporan = satu kwitansi.
        **({"source": "payment_report", "payment_report_id": str(payload["payment_report_id"]),
            "payment_report_number": str(payload.get("payment_report_number") or "")}
           if payload.get("payment_report_id") else {}),
        # F1 — kwitansi lahir dari satu baris mutasi bank (hanya pemanggil layanan; indeks `uq_bank_line_receipt` menjaga
        # satu kwitansi hidup per baris).
        **({"source": str(payload["source"]), "bank_line_id": str(payload["bank_line_id"])}
           if payload.get("source") == "mutasi_bank" and payload.get("bank_line_id") else {}),
    }
    ada = await db.ar_receipts.find_one({"id": receipt_id}, {"_id": 0})   # G7-T — dilanjutkan: barisnya sudah ada
    if ada:
        doc = ada
    else:
        await db.ar_receipts.insert_one(doc)
    # FASE G-4 — kwitansi menaut ke SETIAP pesanan yang dilunasinya (dua arah).
    from services import doc_refs_service as _refs
    for _al in allocations or []:
        if _al.get("order_id"):
            await _refs.safe_link(("ar_receipt", receipt_id), ("sales_order", _al["order_id"]),
                                  "settles", note="pembayaran dialokasikan ke pesanan")
            # FASE G-2 — jadwal pembayaran (rencana) sudah dihitung ulang oleh `allocate` (PK-19).

    # P0-1 — posting kas masuk (hanya untuk kas baru; deposit bukan kas baru). PM-T4 — kwitansi titipan: TANPA kas;
    # titipan + jurnalnya (Dr piutang titipan karyawan / Cr sisi kredit yang sama dengan jurnal kas kwitansi).
    if doc.get("cash_holding_id"):
        from services import cash_holding_service as _cth
        await _cth.buat_titipan(doc, actor)
        cash_txn_id = None
    else:
        cash_txn_id = await _post_cash_in(doc, actor, uang.get("pay_codes"), uang.get("cash_type") or "")
    if cash_txn_id:
        doc["cash_txn_id"] = cash_txn_id
        await db.ar_receipts.update_one({"id": receipt_id}, {"$set": {"cash_txn_id": cash_txn_id}})
    elif use_deposit_amount > EPS:
        await _post_deposit_gl(doc, actor)   # W2-015 — reklas nonkas, bukan kas fiktif

    # F-01 (audit 2026-09-02) — order yang menjadi berpendapatan karena pembayaran ini
    # (kebijakan `_revenue_eligible`) dijurnal SEKARANG, bukan menunggu restart.
    for _al in allocations or []:
        try:
            from services import gl_service as _gl
            await _gl.post_order_revenue_and_cogs(_al["order_id"])
        except Exception as exc:  # noqa: BLE001
            import logging
            logging.getLogger("ar_receipt").error(
                "GL pendapatan order %s gagal setelah kwitansi %s: %s",
                _al.get("order_id"), number, exc)

    # P2-5 — sesuaikan saldo deposit customer (pemakaian sudah direservasi di awal — W2-017).
    # G5-A T1 — titipan PT kwitansi; R2 — sisa UANG BARU (uang baru dialokasikan lebih dulu) dari uang yang belum pasti
    # saat dicatat masuk ember menunggu (`customer_deposit_service.sebab_uang_baru`).
    from services import customer_deposit_service as _cds_r2
    tunggu = await _cds_r2.menunggu_kwitansi(doc, max(0.0, round(amount - applied_total, 2))) if unapplied > EPS else []
    await _adjust_deposit(customer["id"], unapplied, entity_id, menunggu=tunggu, sekali=f"{receipt_id}:sisa")
    await db.ar_receipts.update_one({"id": receipt_id}, {"$set": {"deposit_credited": True, "effects_done": True}})
    await catat_dibuat("ar_receipts", doc, actor)   # sesudah sah: kwitansi yang gagal lahir dihapus lagi

    # ── FASE G-3 — selesaikan selisih pembayaran ────────────────────────────
    # Di dalam toleransi → diputus OTOMATIS (tetap berlabel, tetap bisa diaudit).
    # Di luar toleransi → keputusan eksplisit bila petugas sudah memilih di dialog,
    # kalau belum: kwitansi masuk antrean "Selisih Bayar" (tidak ada yang senyap).
    decision = None
    v = doc.get("variance") or {}
    try:
        if v.get("direction") == pvs.DIR_ROUNDING:
            decision = await pvs.auto_resolve_receipt(doc, actor)
        elif v.get("needs_decision") and (payload.get("variance") or {}).get("kind"):
            decision = await pvs.decide_receipt(receipt_id, payload["variance"], actor)
    except pvs.VarianceError as exc:
        # Keputusan gagal (mis. wewenang kurang) TIDAK boleh membatalkan uang yang sudah
        # masuk — kwitansi tetap sah dan selisihnya menunggu di antrean, lengkap dg sebab.
        await db.ar_receipts.update_one({"id": receipt_id}, {"$set": {
            "variance.decision_error": str(exc), "updated_at": now_iso()}})
    fresh = await db.ar_receipts.find_one({"id": receipt_id}, {"_id": 0})
    out = safe_doc(fresh or doc)
    if decision:
        out["variance_decision"] = decision
    # CR-T2 — kwitansi tersimpan (pembayaran terakhir, giro belum cair): saldo piutang tersimpan pasangan dihitung ulang
    from services import customer_balance_service as _cbs
    await _cbs.refresh_safe(out.get("customer_id") or "", out.get("entity_id") or None)
    # LB-T4 (R5) — tahan bayar pesanan yang dialokasi diperiksa ulang (buka + lepas otomatis); tidak disimpan di kwitansi.
    # Pesanan yang dibayar keputusan selisih "alokasikan" sudah diperiksa keputusannya sendiri (R10-d).
    dilepas = await buka_tahan_bayar([a.get("order_id") for a in allocations or []], actor, f"kwitansi {number}")
    out["released_order_ids"] = list(dict.fromkeys(dilepas + list((decision or {}).get("released_order_ids") or [])))
    return out


def _pesan_deposit_terpakai(r: Dict[str, Any], dep_delta: float, dari_pesanan: float = 0.0) -> str:
    if dari_pesanan > EPS:   # P1-F (R1-14)
        return (f"{rupiah(dari_pesanan)} dari kwitansi {r.get('number', '')} sudah menjadi titipan pelanggan dan titipannya sudah "
                "dipakai atau dikembalikan. Batalkan dulu pemakaian titipannya, lalu batalkan kwitansi ini.")
    return (f"Kelebihan bayar {rupiah(dep_delta)} dari kwitansi {r.get('number', '')} sudah dipakai sebagai deposit. "
            "Batalkan dulu kwitansi yang memakai deposit tersebut, lalu batalkan kwitansi ini.")


async def _void_step(receipt_id: str, update: Dict[str, Any]) -> None:
    """PK-19 — tulis penanda satu langkah EFEK pembatalan (`void_intent.steps.*`) sesudah langkahnya jadi."""
    await pintu_status.tulis("ar_receipts", {"id": receipt_id}, {**update, "$set": {
        **(update.get("$set") or {}), "updated_at": now_iso()}})


async def lanjutkan_batal_kwitansi(doc: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T (UANG-07) — teruskan pembatalan kwitansi yang prosesnya mati (langkahnya bertanda di `void_intent.steps`)."""
    n = doc["saga_lock"].get("niat") or {}
    return await void_receipt(doc["id"], {**actor, **{k: v for k, v in (n.get("pelaku") or {}).items() if v}}, n.get("reason") or "")


async def void_receipt(receipt_id: str, actor: Dict[str, Any], reason: str = "") -> Dict[str, Any]:
    """Batalkan penerimaan AR (P2-6) dengan urutan `02_STANDAR.md` §1 (PK-19, SL-06).

    PERIKSA status + periode buku hari ini (tanggal pembalik) → NIAT: klaim + `void_intent.status="pending"` → EFEK,
    tiap langkah memeriksa penandanya di `void_intent.steps` lalu menulisnya sesudah jadi: (1) kelebihan bayar ditarik
    dari deposit (CAS), (2) keputusan selisih dibatalkan, (3) baris pembayaran tiap pesanan DIBALIK lewat
    `ar_allocation_service.reverse` (baris pembalik bertanggal hari ini, baris asal tetap), (4) kas kwitansi di-void,
    (5) deposit yang dipakai dikembalikan → JURNAL pembalik (kas, reklas deposit, reklas uang muka) lewat
    `post_durable` (`void_gl_status`) → SELESAI `status="void"`, `void_intent.status="done"`. Kunci dilepas di
    `finally`: galat di tengah tidak meninggalkan kunci, dan panggilan ulang meneruskan dari langkah yang belum
    bertanda. `reason` (FASE P5) disimpan sebagai `voided_reason`. G6-B — semua pesanannya dikunci dalam satu panggilan."""
    from services.pesanan_tuntas import kunci_pesanan
    asal = await db.ar_receipts.find_one({"id": receipt_id}, {"_id": 0, "allocations.order_id": 1}) or {}
    async with kunci_pesanan([a.get("order_id") or "" for a in asal.get("allocations") or []], "batalkan uang masuk"):
        return await _batalkan_kwitansi(receipt_id, actor, reason)


async def _batalkan_kwitansi(receipt_id: str, actor: Dict[str, Any], reason: str) -> Dict[str, Any]:
    r = await db.ar_receipts.find_one({"id": receipt_id}, {"_id": 0})
    if not r:
        raise HTTPException(status_code=404, detail="Kwitansi tidak ditemukan.")
    if r.get("status") == "void":
        raise HTTPException(status_code=409, detail="Kwitansi ini sudah dibatalkan.")
    # PM-T3 — kwitansi yang kasnya sudah dicocokkan dengan mutasi bank (penuh = terverifikasi, atau sebagian) tidak
    # dibatalkan diam-diam: pencocokannya dilepas dulu di Rekonsiliasi Bank (baris mutasi tidak menunjuk kas batal).
    if r.get("bank_verified") or await db.cash_transactions.find_one(
            {"ref_type": "ar_receipt", "ref_id": receipt_id, "status": {"$ne": "void"},
             "reconciled_amount": {"$gt": EPS}}, {"_id": 0, "id": 1}):
        raise HTTPException(status_code=409, detail=PESAN_BATAL_TERVERIFIKASI)
    # PM-T4 — kwitansi titipan yang titipannya sudah (sebagian) disetor / sedang diajukan dalam setoran → 409.
    from services import cash_holding_service as _cth
    await _cth.periksa_batal_kwitansi(r)
    # PERIKSA — periode buku hari ini (tanggal jurnal pembalik) sebelum apa pun dibalik (`02` §1 P2).
    from services.book_date import periksa_periode_dokumen_409
    from services.posting_registry import tanggal_pembalik
    await periksa_periode_dokumen_409(r.get("entity_id") or "", tanggal_pembalik(r.get("receipt_date")) or None,
                                      jenis="pembatalan kwitansi")
    dep_delta = round(float(r.get("deposit_delta", 0) or 0), 2)
    # PK-19 — pembalik baris pembayaran tidak boleh membuat terbayar negatif (sudah dipindah lewat kasus) → 409 di sini,
    # sebelum niat dan efek apa pun. P1-F (R1-14) — uang pesanan yang sudah menjadi titipan (pesanan batal, sisa ditutup,
    # nilai turun) ditarik lagi dari titipan bersama kelebihan bayarnya; ditolak hanya bila titipannya sudah terpakai.
    from services import ar_allocation_service as _aas
    langkah_lama = (r.get("void_intent") or {}).get("steps") or {}
    tarik = langkah_lama.get("tarik_titipan")
    if tarik is None:
        tarik = await _aas.reverse_check(receipt_id, [a.get("order_id") for a in r.get("allocations") or [] if a.get("order_id")],
                                         dari_titipan=not langkah_lama)
    dari_pesanan = round(sum(tarik.values()), 2)
    ditarik = round(max(dep_delta, 0.0) + dari_pesanan, 2)
    from services import customer_deposit_service as _cds_v   # G5-A R2 — siap + entri menunggu kwitansi ini
    if ditarik > EPS and not langkah_lama.get("deposit_pulled") \
            and not await _cds_v.sudah_langkah(r.get("customer_id") or "", f"{receipt_id}:batal-tarik") \
            and await _cds_v.tersedia_untuk_cabut(r.get("customer_id") or "", r.get("entity_id") or "",
                                                  receipt_id) < ditarik - EPS:
        raise HTTPException(status_code=409, detail=_pesan_deposit_terpakai(r, dep_delta, dari_pesanan))

    # NIAT — INV-ATOMIC-01: klaim kwitansi SEBELUM uang dibalik (dua batal bersamaan → satu 409).
    from services import atomic_claim as _saga
    lk = await _saga.ambil_alih("ar_receipts", receipt_id, "ar_receipt_void") or await _saga.claim(   # G7-T — yang terputus
        "ar_receipts", receipt_id, "ar_receipt_void", precondition={"status": {"$ne": "void"}}, actor=actor.get("name", ""),
        niat={"reason": reason, "pelaku": {k: actor.get(k) for k in ("id", "name", "role")}})
    token = (lk.get(_saga.LOCK) or {}).get("token", "")
    from services import kas_void_klaim as _kvk
    ditahan: List[str] = []
    try:
        # P1-F — kas kwitansi (dan kas pengembalian kelebihan bayarnya) DITAHAN sebelum efek pertama: pencocokan mutasi bank
        # yang datang sesudah pemeriksaan di atas ditolak, atau — bila lebih dulu — pembatalan ini yang ditolak.
        kas_ids = [c["id"] async for c in db.cash_transactions.find(
            {"ref_type": "ar_receipt", "ref_id": receipt_id, "status": {"$ne": "void"}}, {"_id": 0, "id": 1})]
        keputusan = await db.payment_variance_decisions.find_one(
            {"id": ((r.get("variance") or {}).get("decision_id") or "").strip() or "__none__"}, {"_id": 0, "effect": 1}) or {}
        kas_ids.append(((keputusan.get("effect") or {}).get("refund") or {}).get("cash_txn_id") or "")
        try:
            ditahan = await _kvk.tahan(kas_ids, pemilik=receipt_id, dokumen="ar_receipts")
        except _kvk.KasTidakDibatalkan as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        intent = dict(lk.get("void_intent") or {})
        if intent.get("status") != "pending":
            intent = {"status": "pending", "reason": (reason or "").strip(), "by": actor.get("name", ""),
                      "at": now_iso(), "steps": {"deposit_pulled": False, "tarik_titipan": tarik, "decision_reversed": False, "orders": [],
                                                 "cash": [], "deposit_restored": False}}
            await _void_step(receipt_id, {"$set": {"void_intent": intent}})
        reason = (reason or "").strip() or intent.get("reason", "")
        steps = intent.get("steps") or {}
        label = f"kwitansi {r.get('number', '')} dibatalkan"

        # EFEK 0 — PM-T4: titipan kwitansi → `batal` dengan syarat belum disetor (kalah balapan dengan penerimaan
        # setoran → 409 sebelum efek lain). Jurnal pembaliknya di langkah JURNAL (`posting_registry.post_receipt_void`).
        await _cth.batalkan_untuk_kwitansi(r, reason or label)

        # EFEK 0b — G5-A R3 (M3): bagian uang muka pesanan yang dibebankan ke entri titipan menunggu kwitansi ini
        # dialihkan ke kwitansi belum pasti lain pesanan yang sama SEBELUM entrinya dicabut/bernilai 0.
        if not steps.get("uang_muka_dialihkan"):
            from services import customer_deposit_service as _cds_m3
            await _cds_m3.alihkan_uang_muka(r)
            await _void_step(receipt_id, {"$set": {"void_intent.steps.uang_muka_dialihkan": True}})

        # EFEK 1 — P20 APAR-02 / W2-016: kelebihan bayar kwitansi ini ditarik atomik (CAS) lebih dulu.
        if ditarik > EPS and not steps.get("deposit_pulled"):
            try:
                await _adjust_deposit(r["customer_id"], -ditarik, r.get("entity_id") or "", cabut=receipt_id,
                                      sekali=f"{receipt_id}:batal-tarik")
            except HTTPException:
                raise HTTPException(status_code=409, detail=_pesan_deposit_terpakai(r, dep_delta, dari_pesanan))
            await _void_step(receipt_id, {"$set": {"void_intent.steps.deposit_pulled": True}})

        # EFEK 2 — FASE G-3: keputusan selisih yang sudah dijalankan dibalik lebih dulu (jejaknya tetap).
        decision_id = ((r.get("variance") or {}).get("decision_id") or "").strip()
        if decision_id and not steps.get("decision_reversed"):
            from services import payment_variance_service as _pvs
            try:
                await _pvs.reverse_decision(decision_id, label, actor)
            except _pvs.VarianceError as exc:
                raise HTTPException(status_code=int(getattr(exc, "status_code", 400) or 400), detail=str(exc)) from exc
            await _void_step(receipt_id, {"$set": {"void_intent.steps.decision_reversed": True}})

        # EFEK 3 — baris pembayaran tiap pesanan dibalik (tidak dihapus); periode lalu tidak berubah mundur.
        from services import ar_allocation_service as _aas
        # Pelatihan 18 Nov (uji adversarial, kelas V-09) — kwitansi bertanggal MAJU: baris pembalik tidak boleh mendahului
        # baris pembayaran aslinya (umur piutang / rekening koran); tanggal sama dengan pembalik jurnal kasnya.
        from services.posting_registry import tanggal_pembalik
        hari_ini = r.get("receipt_date") if tanggal_pembalik(r.get("receipt_date")) else now_iso()
        done_orders = set(steps.get("orders") or [])
        for alloc in r.get("allocations") or []:
            oid = alloc.get("order_id")
            if not oid or oid in done_orders:
                continue
            if tarik.get(oid):
                await _aas.kembali_dari_titipan(oid, tarik[oid], source_id=receipt_id, source_number=r.get("number", ""),
                                                date=hari_ini, actor=actor)
            hasil = await _aas.reverse(source_id=receipt_id, date=hari_ini, actor=actor, reason=reason or label,
                                       order_id=oid)
            ringkas = next((h for h in hasil if h["order_id"] == oid), {})
            await _void_step(receipt_id, {
                "$addToSet": {"void_intent.steps.orders": oid},
                "$push": {"reversed_orders": {"order_id": oid, "reversed": ringkas.get("reversed", 0.0),
                                              "outstanding_after": ringkas.get("outstanding_after"),
                                              "payment_status": ringkas.get("payment_status")}}})
            done_orders.add(oid)
        # PP-28 — giro ditolak bank: pesanannya kembali belum dibayar, dan izin kirim yang bertumpu pada giro itu gugur. Aman diulang.
        from services import dispatch_payment_gate as _dpg, pay_hold_service as _phs
        for oid in sorted(done_orders):
            await _phs.mulai_lagi_sesudah_batal(oid, r, actor)
            await _dpg.kabari_izin_gugur(oid, r)

        # EFEK 4 — kas kwitansi di-void (saldo kas tak lagi menghitungnya); jurnal pembalik di langkah JURNAL.
        async for c in db.cash_transactions.find({"ref_type": "ar_receipt", "ref_id": receipt_id,
                                                  "status": {"$ne": "void"}}, {"_id": 0, "id": 1}):
            try:
                await _kvk.void_dokumen(c["id"], alasan=reason or label, oleh=actor.get("name", "") or "system")
            except _kvk.KasTidakDibatalkan as exc:   # hanya kas lama yang belum ditahan (pembatalan sebelum P1-F)
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            await _void_step(receipt_id, {"$addToSet": {"void_intent.steps.cash": c["id"]}})

        # EFEK 5 — deposit yang dipakai kwitansi ini dikembalikan (porsi kelebihan sudah ditarik di langkah 1).
        if dep_delta < -EPS and not steps.get("deposit_restored"):
            await _adjust_deposit(r["customer_id"], -dep_delta, r.get("entity_id") or "", sekali=f"{receipt_id}:batal-kembali")
            await _void_step(receipt_id, {"$set": {"void_intent.steps.deposit_restored": True}})

        # JURNAL — PK-18 (GL-02): pembalik kas, reklas deposit, dan reklas uang muka lewat pintu tahan-gagal
        # (`void_gl_status`/`void_gl_error`; ulang dari panel Posting Gagal).
        await _void_step(receipt_id, {"$set": {"void_gl_status": "pending"}})
        from services import posting_registry as _preg
        await _preg.durable_receipt_void(r, actor.get("name", "system"))

        # SELESAI
        await pintu_status.tulis("ar_receipts", {"id": receipt_id, **_saga.milik(lk)}, _saga.finish_set({
            "status": "void", "voided_by": actor.get("name", ""), "voided_at": now_iso(), "voided_reason": reason,
            "variance.needs_decision": False, "variance.resolved": True,
            "void_intent.status": "done", "void_intent.done_at": now_iso(), "updated_at": now_iso()}),
            aktor=actor, catatan=reason, hanya_dari=lk.get("status"))
    except BaseException:
        kini = ((await db.ar_receipts.find_one({"id": receipt_id}, {"_id": 0, "void_intent": 1}) or {}).get("void_intent")
                or {}).get("steps") or {}
        if ditahan and not (kini.get("deposit_pulled") or kini.get("decision_reversed") or kini.get("orders")
                            or kini.get("cash")):   # belum ada uang yang bergerak → kasnya bisa dicocokkan lagi
            await _kvk.lepas(ditahan, pemilik=receipt_id)
        raise
    finally:
        await _saga.release("ar_receipts", receipt_id, token)
    out = safe_doc(await db.ar_receipts.find_one({"id": receipt_id}, {"_id": 0}))
    from services import customer_balance_service as _cbs   # CR-T2 — kwitansi batal: saldo tersimpan (turunan)
    await _cbs.refresh_safe(out.get("customer_id") or "", out.get("entity_id") or None)
    return out


#: PK-42 (UX-12) — urutan daftar kwitansi: terbaru dulu, DI KUERI. Dulu 2.000 baris diambil tanpa urutan lalu diurutkan
#: di memori, jadi kwitansi terbaru bisa terbuang begitu baris lebih dari 2.000. `id` = pemecah seri (halaman stabil).
RECEIPT_SORT = [("created_at", -1), ("id", -1)]
#: Batas daftar tanpa halaman (bentuk jawaban lama, larik telanjang) — tetap 2.000, kini sesudah pengurutan.
RECEIPT_UNPAGED_LIMIT = 2000
#: PK-42 — kotak cari riwayat kwitansi (`q`): nomor kwitansi dan nama pelanggan.
RECEIPT_SEARCH_FIELDS = ("number", "customer_name")


def _receipt_query(customer_id: Optional[str], scope: Optional[Dict[str, Any]], q: str = "",
                   extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    from pagination import build_search, merge_query
    query: Dict[str, Any] = dict(scope or {})
    if customer_id:
        query["customer_id"] = customer_id
    query = merge_query(query, build_search(q, RECEIPT_SEARCH_FIELDS))
    return merge_query(query, extra) if extra else query


async def saringan_verifikasi(*, bank_verified: Optional[str] = None, older_than_days: Optional[str] = None,
                              method: Optional[str] = None, entity_id: str = "") -> Dict[str, Any]:
    """PM-T3 — saringan daftar kwitansi `?bank_verified=&older_than_days=&method=` → kueri tambahan.

    * `bank_verified=false` = daftar "Belum terverifikasi": kwitansi tidak batal, ber-uang baru, belum cocok mutasi
      bank — kwitansi tunai dan titipan TIDAK PERNAH masuk (tidak ada mutasi bank untuk dicocokkan); `true` = sudah.
    * `older_than_days` dikirim tanpa nilai → batas `payment.hari_wajar_verifikasi_bank` PT; angka → angka itu.
      Kwitansi bertanggal lebih lama dari batas saja yang tampil.
    * `method` = cara bayar (kode/alias; kata lama ikut ketemu)."""
    from datetime import timedelta
    from services import payment_method_service as _pms
    from services.book_date import akhir_hari, hari_ini
    syarat: List[Dict[str, Any]] = []
    bv = str(bank_verified or "").strip().lower()
    if bv in ("true", "1", "ya"):
        syarat.append({"bank_verified": True})
    elif bv in ("false", "0", "tidak"):
        syarat += [{"bank_verified": {"$ne": True}}, {"status": {"$ne": "void"}}, {"amount": {"$gt": EPS}},
                   {"method": {"$nin": await _pms.kata_bukan_bank()}}]
    if older_than_days is not None:
        teks = str(older_than_days).strip()
        if teks:
            try:
                hari = int(teks)
            except ValueError:
                raise HTTPException(status_code=400, detail="Umur kwitansi harus berupa angka hari.")
        else:
            from services.config_resolver import value_of
            hari = int(await value_of(KEY_HARI_WAJAR, {"entity_id": entity_id or ""}) or 0)
        batas = akhir_hari(hari_ini() - timedelta(days=max(hari, 0)))   # G2-D — tanggal kwitansi = hari WIB
        syarat.append({"receipt_date": {"$lt": batas}})
    if method and str(method).strip():
        syarat.append({"method": {"$in": await _pms.kata_untuk(method)}})
    if not syarat:
        return {}
    return syarat[0] if len(syarat) == 1 else {"$and": syarat}


async def _isi_id_jurnal(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Pelatihan 18 Nov — kwitansi lama (sebelum `journal_entry_id` ditulis) berjurnal tetapi tanpa id jurnal: id dibaca
    dari transaksi kasnya (atau jurnal reklas deposit) supaya label "Jurnal Terbit" bisa dibuka. Hanya baca, tanpa tulis."""
    kurang = [r for r in rows if r.get("gl_status") == "posted" and not r.get("journal_entry_id")]
    if not kurang:
        return rows
    kas = [r["cash_txn_id"] for r in kurang if r.get("cash_txn_id")]
    peta: Dict[str, str] = {}
    if kas:
        async for c in db.cash_transactions.find({"id": {"$in": kas}}, {"_id": 0, "id": 1, "journal_entry_id": 1}):
            peta[c["id"]] = c.get("journal_entry_id") or ""
    dep = [r["id"] for r in kurang if not r.get("cash_txn_id")]
    peta_dep: Dict[str, str] = {}
    if dep:
        async for j in db.journal_entries.find({"source_type": "ar_receipt_deposit", "source_id": {"$in": dep},
                                                "status": {"$ne": "void"}}, {"_id": 0, "id": 1, "source_id": 1}):
            peta_dep[j["source_id"]] = j["id"]
    for r in kurang:
        r["journal_entry_id"] = peta.get(r.get("cash_txn_id") or "", "") or peta_dep.get(r["id"], "")
    return rows


async def list_receipts(customer_id: Optional[str] = None,
                        scope: Optional[Dict[str, Any]] = None,
                        extra: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    rows = await db.ar_receipts.find(_receipt_query(customer_id, scope, extra=extra), {"_id": 0}) \
        .sort(RECEIPT_SORT).to_list(RECEIPT_UNPAGED_LIMIT)
    return await _isi_setor(await _isi_id_jurnal([safe_doc(r) for r in rows]))


async def list_receipts_page(customer_id: Optional[str], scope: Optional[Dict[str, Any]], *, page: int,
                             page_size: int, q: str = "", extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """PK-42 (UX-12) — satu halaman riwayat kwitansi + jumlah total (kontrak `pagination.envelope`)."""
    from pagination import envelope
    query = _receipt_query(customer_id, scope, q, extra)
    total = await db.ar_receipts.count_documents(query)
    rows = await db.ar_receipts.find(query, {"_id": 0}).sort(RECEIPT_SORT) \
        .skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    return envelope(await _isi_setor(await _isi_id_jurnal([safe_doc(r) for r in rows])), total, page, page_size)


#: G5-A T2 (audit 10 §8b-5) — tanda setor kwitansi tunai yang uangnya titipan di tangan pencatat (`cash_holdings`).
SETOR = {"dipegang": "belum_disetor", "sebagian_disetor": "sebagian_disetor", "disetor": "sudah_disetor"}


async def _isi_setor(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Tiap baris + `setor` (`belum_disetor` | `sebagian_disetor` | `sudah_disetor` | "" = bukan titipan tunai / batal)
    dan `jadikan_titipan` (bawaan false untuk kwitansi lama) — satu kueri `cash_holdings` per halaman."""
    ids = [r["cash_holding_id"] for r in rows if r.get("cash_holding_id")]
    status: Dict[str, str] = {}
    if ids:
        async for h in db.cash_holdings.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "status": 1}):
            status[h["id"]] = h.get("status") or ""
    for r in rows:
        r["setor"] = SETOR.get(status.get(r.get("cash_holding_id") or "", ""), "")
        r["jadikan_titipan"] = bool(r.get("jadikan_titipan"))
    return rows


async def get_receipt(receipt_id: str) -> Optional[Dict[str, Any]]:
    return safe_doc(await db.ar_receipts.find_one({"id": receipt_id}, {"_id": 0}))


async def isi_rekening_kwitansi_lama(tulis: bool = False, entity_id: str = "") -> Dict[str, Any]:
    """PM-T3 (H3) — isi `account_id` kas kwitansi LAMA tanpa rekening (sebelum PK-20) dan `account_id` +
    `account_snapshot` kwitansinya, HANYA bila PT kas itu punya tepat satu rekening aktif untuk jenis kasnya
    (`bank_service.sole_account_id` — aturan saldo rekening). Sisanya (PT berekening ganda / tanpa rekening) didaftar
    di `diputus_orang` untuk diputus manusia. `tulis=False` (bawaan) = lapor saja. Idempoten: syarat tulis = field masih
    kosong, jadi putaran kedua tidak mengubah apa pun.

    → `{mode, diisi: [{cash_id, cash_number, receipt_id, receipt_number, entity_id, cash_type, amount, account_id,
    account_name}], diputus_orang: [{… tanpa account, alasan}], diubah}`."""
    from services import bank_service as bs
    kosong = [{"account_id": {"$exists": False}}, {"account_id": {"$in": ["", None]}}]
    q: Dict[str, Any] = {"ref_type": "ar_receipt", "status": {"$ne": "void"}, "$or": kosong}
    if entity_id:
        q["entity_id"] = entity_id
    tunggal: Dict[tuple, str] = {}
    rekening: Dict[str, Dict[str, Any]] = {}
    diisi: List[Dict[str, Any]] = []
    putus: List[Dict[str, Any]] = []
    diubah = 0
    async for t in db.cash_transactions.find(q, {"_id": 0}).sort("txn_date", 1):
        ent, ct = t.get("entity_id") or "", t.get("cash_type") or ""
        kunci = (ent, ct)
        if kunci not in tunggal:
            tunggal[kunci] = await bs.sole_account_id(ent, ct) if ct in bs.CASH_TYPES else ""
        rc = await db.ar_receipts.find_one({"id": t.get("ref_id")}, {"_id": 0, "id": 1, "number": 1}) or {}
        baris = {"cash_id": t["id"], "cash_number": t.get("number", ""), "receipt_id": t.get("ref_id", ""),
                 "receipt_number": rc.get("number", ""), "entity_id": ent, "cash_type": ct,
                 "amount": round(float(t.get("amount") or 0), 2)}
        sole = tunggal[kunci]
        if not sole:
            n = await db.bank_accounts.count_documents({"entity_id": ent, "is_active": {"$ne": False}})
            putus.append({**baris, "alasan": (f"PT punya {n} rekening aktif — pilih rekening kas ini secara manual"
                                              if n else "PT belum punya rekening aktif")})
            continue
        if sole not in rekening:
            rekening[sole] = await db.bank_accounts.find_one({"id": sole}, {"_id": 0}) or {}
        acc = rekening[sole]
        diisi.append({**baris, "account_id": sole, "account_name": acc.get("name", "")})
        if tulis:
            res = await db.cash_transactions.update_one({"id": t["id"], "$or": kosong},
                                                        {"$set": {"account_id": sole, "updated_at": now_iso()}})
            diubah += res.modified_count
            if rc:
                await db.ar_receipts.update_one(
                    {"id": rc["id"], "$or": kosong},
                    {"$set": {"account_id": sole, "account_snapshot": potret_rekening(acc), "updated_at": now_iso()}})
    return {"mode": "tulis" if tulis else "lapor", "diisi": diisi, "diputus_orang": putus,
            "diubah": diubah if tulis else 0}
