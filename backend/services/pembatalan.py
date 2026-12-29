"""PP-41 — SATU pintu membatalkan uang yang sudah tercatat, dari dokumennya.

Sebabnya: Transaksi Kas menolak membatalkan kas milik dokumen dan menyuruh ke dokumen asalnya, sedangkan banyak dokumen tidak punya jalan
batalnya. Salah rekening, salah nominal, atau transfer yang ditolak bank akhirnya ditambal jurnal tangan.

Tiap jenis menjelaskan dirinya (`Jenis`, daftarnya di `pembatalan_dokumen.JENIS`): kas dan jurnal mana yang dibalik, syaratnya, dan bagaimana
dokumennya kembali seperti sebelum uangnya tercatat. Urutannya di sini, sama untuk semua:

  PERIKSA  tanpa tulisan: alasan, dokumennya masih boleh, kasnya belum dicocokkan dengan mutasi bank, bulan pembaliknya terbuka di semua PT yang
           tersentuh, dan orang kedua (aturan `kontrol.*` yang sama dengan saat uangnya keluar: yang mencatat bukan yang membatalkan)
  KLAIM    dokumennya (`atomic_claim`, niatnya tersimpan di kunci: mati di tengah → `lanjutkan`)
  EFEK     kasnya ditahan (tidak bisa dicocokkan lagi) → jurnal dibalik → kasnya batal → dokumennya ditulis
Penolakan selalu menyebut sebab dan jalan keluarnya (`Tolak`). Aman diulang: jurnal dibalik tepat sekali, kas batal sekali, dan tulisan
dokumennya bersyarat.

`KAS` = tiap jenis kas (`cash_transactions.ref_type`) → pintu batalnya, dan `LETAK` = tempat tombolnya di layar. Penjaga
`verify_pembatal_kas.py` memerah bila ada jenis kas baru yang tidak terdaftar."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import now_iso, rupiah, safe_doc
from db import db

AKSI = "batal_uang"
K_HURUF = "payment.alasan_min_huruf"

#: Jenis kas → pintu batalnya: nama `Jenis` di sini, atau "berkas.py:fungsi" pintu yang sudah ada sebelumnya.
KAS: Dict[str, str] = {
    "landed_cost": "bayar_biaya_masuk", "supplier_prepayment": "bayar_uang_muka", "supplier_prepayment_return": "kembali_uang_muka",
    "reimbursement_claim": "bayar_reimbursement", "cash_deposit": "terima_setoran", "cash_advance": "cair_pd", "reimburse_payable": "bayar_lebih_lpj",
    "cash_advance_return": "terima_sisa_lpj", "cash_advance_full_return": "pd_kembali_utuh", "penalty": "bayar_denda", "fixed_asset": "perolehan_aset",
    "interco_settlement": "pelunasan_antar_pt", "interco_loan": "cair_pinjaman", "interco_loan_repayment": "angsur_pinjaman",
    "interco_incentive_charge_settlement": "bayar_tagihan_insentif", "fixed_asset_transfer": "bayar_pindah_aset", "payroll_run": "bayar_gaji",
    "cash_count_repay": "pelunasan_kurang_kas",
    "manual": "routers/cash.py:void_cash_transaction", "vendor_bill": "services/bill_payment_void_service.py:batalkan_pembayaran",
    "contra_bon": "services/contra_bon_service.py:void_payment", "ap_advance": "services/uang_muka_mundur.py:tuntaskan",
    "ar_receipt": "services/ar_receipt_service.py:void_receipt", "ar_refund": "services/payment_variance_service.py:reverse_decision",
    "bank_statement_line": "services/bank_line_booking_service.py:batal_catat", "petty_expense": "services/petty_expense_service.py:anulir",
    "cash_count": "services/cash_count_service.py:batal", "fund_transfer": "services/fund_transfer_service.py:batal",
    "tax_remittance": "services/tax_remittance_service.py:batal", "statutory_remittance": "services/hr_remittance_service.py:void_remittance",
    "mkt_campaign_cost": "services/marketing_cost_service.py:void_cost", "sales_return": "routers/sales_returns.py:reverse_return_settlement",
    "purchase_return": "routers/purchase_returns.py:reverse_purchase_return", "return_logistics": "services/return_logistics_service.py:save",
    "return_manifest": "services/return_manifest_service.py:set_cost",
}
#: Belum punya pembatal. Hanya boleh berkurang (`verify_pembatal_kas.py`).
BELUM = {"finance_case": "putusan kasus keuangan (PP-44)", "fixed_asset_disposal": "pelepasan aset", "fixed_asset_disposal_receipt": "pelunasan pelepasan aset"}
#: Tempat tombolnya, untuk kalimat di Transaksi Kas: "Buka <ini>".
LETAK: Dict[str, str] = {
    "landed_cost": "Keuangan › Hutang › Biaya Masuk, rincian biaya masuknya, lalu Batalkan pembayaran",
    "supplier_prepayment": "Keuangan › Hutang › Per Pemasok, uang mukanya, lalu Batalkan pembayaran",
    "supplier_prepayment_return": "Keuangan › Hutang › Per Pemasok, uang mukanya, lalu Batalkan pengembalian",
    "reimbursement_claim": "Keuangan › Kas & Bank › Kas Kecil, klaimnya, lalu Batalkan pembayaran",
    "cash_deposit": "Keuangan › Kas & Bank › Titipan Sales, setorannya, lalu Batalkan penerimaan",
    "cash_advance": "Keuangan › Kas & Bank › Kas Kecil, uang mukanya, lalu Batalkan pencairan",
    "cash_advance_full_return": "Keuangan › Kas & Bank › Kas Kecil, uang mukanya, lalu Batalkan pengembalian",
    "reimburse_payable": "Keuangan › Kas & Bank › Kas Kecil, LPJ-nya, lalu Batalkan bayar kelebihan",
    "cash_advance_return": "Keuangan › Kas & Bank › Kas Kecil, LPJ-nya, lalu Batalkan terima sisa",
    "penalty": "Keuangan › Piutang › Rencana & Denda, nota dendanya, lalu Batalkan pembayaran",
    "fixed_asset": "Akuntansi & Pajak › Aset Tetap, asetnya, lalu Batalkan aset",
    "fixed_asset_transfer": "Akuntansi & Pajak › Aset Tetap, asetnya, lalu Batalkan pembayaran",
    "interco_settlement": "Keuangan › Antar-PT › Pelunasan, pelunasannya, lalu Batalkan pelunasan",
    "interco_loan": "Keuangan › Antar-PT › Pinjaman Antar-PT, pinjamannya, lalu Batalkan pencairan",
    "interco_loan_repayment": "Keuangan › Antar-PT › Pinjaman Antar-PT, pinjamannya, lalu Batalkan angsuran",
    "interco_incentive_charge_settlement": "Keuangan › Antar-PT › Pinjaman Antar-PT, bagian Tagihan insentif, tagihannya, lalu Batalkan pelunasan",
    "payroll_run": "SDM › Penggajian › Proses Gaji, penggajiannya, lalu Batalkan pembayaran",
    "cash_count_repay": "Keuangan › Kas & Bank › Opname Kas, opnamenya, lalu Batalkan pelunasan",
    "vendor_bill": "Keuangan › Hutang › Tagihan, tagihannya, lalu Batalkan pembayaran",
    "ap_advance": "Keuangan › Hutang › Tagihan, tagihan yang kelebihan bayar, lalu Batalkan pembayaran",
    "contra_bon": "Keuangan › Hutang › Kontrabon, kontrabonnya, lalu Batalkan pembayaran",
    "ar_receipt": "Keuangan › Piutang › Penagihan & Penerimaan, bagian Riwayat penerimaan, kwitansinya, lalu Batalkan penerimaan",
    "ar_refund": "Keuangan › Piutang › Rencana & Denda, bagian Selisih Bayar, keputusannya, lalu Batalkan",
    "bank_statement_line": "Keuangan › Kas & Bank › Rekonsiliasi, baris mutasinya, lalu Batalkan pencatatan",
    "petty_expense": "Keuangan › Kas & Bank › Kas Kecil, pengeluarannya, lalu Anulir",
    "cash_count": "Keuangan › Kas & Bank › Opname Kas, opnamenya, lalu Batalkan putusan",
    "fund_transfer": "Keuangan › Kas & Bank › Pindah Dana, dokumennya, lalu Batalkan",
    "tax_remittance": "Akuntansi & Pajak › Pajak, setorannya, lalu Batalkan",
    "statutory_remittance": "SDM › Penggajian › Setoran & Pajak, setorannya, lalu Anulir",
    "mkt_campaign_cost": "Marketing & Sosmed › Kampanye, biayanya, lalu Batalkan",
    "sales_return": "Retur, returnya, lalu Batalkan uang retur", "purchase_return": "Pembelian › Retur beli, returnya, lalu Batalkan",
    "return_logistics": "Retur, returnya, tab Pengiriman, lalu ubah atau kosongkan ongkirnya",
    "return_manifest": "Retur › Kiriman retur, kirimannya, lalu ubah atau kosongkan ongkirnya",
}


class Tolak(HTTPException):
    """Pembatalan ditolak tanpa tulisan apa pun. Kalimatnya: sebab, lalu yang harus dilakukan."""

    def __init__(self, sebab: str, jalan: str = "", status_code: int = 409):
        super().__init__(status_code=status_code, detail=" ".join(x for x in (sebab, jalan) if x))


@dataclass(frozen=True)
class Jenis:
    coll: str
    sebutan: str                                                        # "pembayaran gaji"; dipakai di judul dan kalimat
    tombol: str                                                         # "Batalkan pembayaran"
    izin: Callable[[Dict[str, Any]], Tuple[Tuple[str, str], ...]]       # semuanya wajib; sama dengan izin mencatat uangnya
    #: PERIKSA tanpa tulisan → {kas: [id], jurnal: [(jenis, id, PT)], syarat, nominal, pt: [id PT], pencatat: [id/nama], akibat,
    #: jurnal_asal: jurnal yang harus ada tetapi dibalik `jurnal_sendiri`, tanggal: dokumennya, kunci_hari: kunci jatah harian di `uang_keluar`}
    siapkan: Callable[[Dict[str, Any], str], Awaitable[Dict[str, Any]]]
    tulis: Callable[[Dict[str, Any], Dict[str, Any]], Awaitable[None]]  # (dokumen, niat) → dokumennya kembali terbuka; aman diulang
    kontrol: str = ""                                                   # aksi `kontrol.*` yang ditanya saat uangnya dicatat; kosong = tidak ditanya
    pesan: Optional[Callable[[Dict[str, Any], Dict[str, Any]], Awaitable[None]]] = None     # sesudah klaim, sebelum kasnya disentuh
    batal_pesan: Optional[Callable[[Dict[str, Any], Dict[str, Any]], Awaitable[None]]] = None
    jurnal_sendiri: Optional[Callable[[Dict[str, Any], Dict[str, Any]], Awaitable[None]]] = None    # pembalik yang bukan cermin jurnal asalnya
    mulai: Optional[Callable[[Dict[str, Any]], Awaitable[bool]]] = None                             # sudah ada yang berubah selain kas dan `jurnal`
    sesudah: Optional[Callable[[Dict[str, Any], Dict[str, Any]], Awaitable[None]]] = None
    pembayar: Optional[Callable[[Dict[str, Any]], str]] = None          # uang antar-PT: PT yang uangnya keluar


def jenis(nama: str) -> Jenis:
    from services.pembatalan_dokumen import JENIS
    j = JENIS.get(nama)
    if not j:
        raise HTTPException(status_code=404, detail="Jenis pembatalan ini tidak dikenal.")
    return j


def kalimat_kas(kas: Dict[str, Any]) -> str:
    """Untuk Transaksi Kas: kas milik dokumen dibatalkan di dokumennya, dan di mana tombolnya."""
    from services.cash_ledger import REF_LABEL
    tipe = kas.get("ref_type") or ""
    asal = f"Kas ini milik {REF_LABEL.get(tipe, 'dokumen lain')}, jadi dibatalkan dari dokumennya supaya sisanya ikut kembali."
    if tipe in LETAK:
        return f"{asal} Buka {LETAK[tipe]}."
    return f"{asal} Dokumen jenis ini belum punya tombol batal; betulkan lewat dokumen barunya dan kabari Finance."


async def _alasan(teks: str, entity_id: str) -> str:
    from input_rules import count_letters
    from services.nilai_pengaturan import nilai
    n, teks = int(await nilai(K_HURUF, entity_id or "") or 5), " ".join(str(teks or "").split())
    if count_letters(teks) < n:
        raise Tolak(f"Tulis alasan membatalkannya, paling sedikit {n} huruf.", status_code=400)
    return teks[:500]


async def _kas(ids: List[str]) -> List[Dict[str, Any]]:
    rows = {k["id"]: k async for k in db.cash_transactions.find({"id": {"$in": [i for i in ids if i]}}, {"_id": 0})}
    return [rows[i] for i in ids if i in rows]


def _pemilik(nama: str, doc: Dict[str, Any], butir: str) -> str:
    return f"{nama}:{doc['id']}:{butir}"


async def _periksa(nama: str, doc: Dict[str, Any], butir: str, actor: Dict[str, Any], *, jalan: bool) -> Dict[str, Any]:
    """PERIKSA → rencana, ditambah tanggal pembalik. Tidak boleh → `Tolak`. Tanpa tulisan; hanya yang benar-benar dijalankan (`jalan`) tercatat di
    jejak persetujuan sebagai "diputuskan sendiri"."""
    from services import dual_control
    from services import gl_service as gl
    from services import kas_void_klaim as kvk
    from services import uang_keluar
    from services.posting_registry import tanggal_pembalik
    from services.twin_journal import _entity_name
    j = jenis(nama)
    r = await j.siapkan(doc, butir)
    kas = await _kas(r.get("kas") or [])
    for k in kas:
        if float(k.get("reconciled_amount") or 0) > 0:
            raise Tolak(f"Kas {k.get('number') or ''} sudah dicocokkan dengan mutasi bank.",
                        "Buka Keuangan › Kas & Bank › Rekonsiliasi, lepas pencocokannya, lalu batalkan lagi.")
        if k.get("status") == "void":
            raise Tolak(f"Kas {k.get('number') or ''} sudah dibatalkan.", "Muat ulang untuk melihat keadaannya.")
        if k.get("voiding") and (k.get("voiding_niat") or {}).get("pemilik") != _pemilik(nama, doc, butir):
            raise Tolak(f"Kas {k.get('number') or ''} sedang dibatalkan orang lain.", "Tunggu sebentar lalu muat ulang.")
    tgl = max((tanggal_pembalik(x) for x in [*(k.get("txn_date") for k in kas), r.get("tanggal")] if x), default="")
    pt = [p for p in dict.fromkeys([*(r.get("pt") or []), doc.get("entity_id") or ""]) if p]
    harus = {(t, s) for t, s, *_ in [*(r.get("jurnal") or []), *(r.get("jurnal_asal") or [])]}
    ada = {(x["source_type"], x["source_id"]) async for x in db.journal_entries.find(
        {"$or": [{"source_type": t, "source_id": s} for t, s in harus], "status": {"$ne": "void"}}, {"_id": 0, "source_type": 1, "source_id": 1})} if harus else set()
    if doc.get("gl_status") in ("failed", "pending") or any(k.get("gl_status") == "failed" for k in kas) or harus - ada:
        # kalau tidak, ulang postingnya menyusul sesudah batal, atau dokumennya batal tanpa jurnalnya dibalik
        raise Tolak("Jurnalnya belum terbit, jadi belum ada yang bisa dibalik.", "Terbitkan dulu di Akuntansi & Pajak › Tutup Buku › Posting Gagal, lalu batalkan lagi.")
    try:
        for p in pt:
            try:
                await gl.preflight_posting(p, tgl or now_iso())
            except gl.ClosedPeriodError as exc:   # uang antar-PT menyentuh dua buku: yang tertutup disebut
                raise Tolak(f"{await _entity_name(p)}: {exc}", "Belum ada yang berubah.") from exc
        for k in kas:
            if k.get("gl_posted") is not True:
                await kvk.periksa_pembalik(k, k.get("owner_entity_id") or k.get("entity_id") or "", tgl)
    except gl.ClosedPeriodError as exc:
        raise Tolak(str(exc), "Belum ada yang berubah.") from exc
    except kvk.KasTidakDibatalkan as exc:
        raise Tolak(str(exc)) from exc
    if j.kontrol:   # membatalkan bukan jalan memutar: uang yang butuh dua orang saat keluar juga dua orang saat dibatalkan
        nominal, pencatat, sebab = float(r.get("nominal") or 0), [x for x in r.get("pencatat") or [] if x], f"Anda yang mencatat {j.sebutan} ini"
        if jalan:
            await uang_keluar.periksa(j.kontrol, doc, actor, entity_id=pt[0] if pt else "", nominal=nominal, pengaju=pencatat, sebab=sebab, izin=j.izin(doc), tindakan="cancel")
        elif (n := await dual_control.periksa(j.kontrol, doc, actor, pt[0] if pt else "", nominal=nominal, pengaju=pencatat, sebab=sebab, izin=j.izin(doc)))["ditolak"]:
            raise Tolak(n["pesan"], status_code=403)
    return {**r, "tgl": tgl, "pt": pt}


async def nilai(nama: str, doc: Dict[str, Any], butir: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Untuk layar sebelum tombolnya ditekan: boleh atau tidak, sebabnya, dan akibatnya. Tanpa tulisan."""
    from services.nilai_pengaturan import nilai as _nilai
    j = jenis(nama)
    out = {"judul": f"{j.tombol}?", "tombol": j.tombol, "alasan_min": int(await _nilai(K_HURUF, doc.get("entity_id") or "") or 5)}
    try:
        r = await _periksa(nama, doc, butir, actor, jalan=False)
    except HTTPException as exc:
        return {**out, "boleh": False, "sebab": exc.detail if isinstance(exc.detail, str) else (exc.detail or {}).get("message", ""), "akibat": ""}
    return {**out, "boleh": True, "sebab": "", "akibat": r["akibat"], "nominal": round(float(r.get("nominal") or 0), 2)}


async def batalkan(nama: str, doc: Dict[str, Any], butir: str, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """PERIKSA → KLAIM → EFEK. → dokumen sesudahnya."""
    from services import atomic_claim as saga
    from services import niat
    j = jenis(nama)
    teks = await _alasan(alasan, doc.get("entity_id") or "")
    r = await _periksa(nama, doc, butir, actor, jalan=True)
    n = {"jenis": nama, "butir": butir, "alasan": teks, "tgl": r["tgl"], "kas": r.get("kas") or [], "jurnal": [list(x) for x in r.get("jurnal") or []],
         "nominal": round(float(r.get("nominal") or 0), 2), "kunci_hari": r.get("kunci_hari") or "", "pelaku": niat.pelaku(actor)}
    lk = await saga.claim(j.coll, doc["id"], AKSI, precondition=r["syarat"], actor=actor.get("name", ""), niat=n,
                          detail=f"{j.sebutan[:1].upper()}{j.sebutan[1:]} ini baru saja berubah. Muat ulang, lalu periksa lagi.")
    await niat.jalankan(j.coll, lk, _jalankan)
    return safe_doc(await db[j.coll].find_one({"id": doc["id"]}, {"_id": 0}) or {})


async def lanjutkan(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Any:
    """Pelanjut `niat.PELANJUT_KUNCI`: pembatalan yang prosesnya mati diteruskan dari niatnya."""
    from services import niat
    from services.atomic_claim import LOCK
    return await niat.teruskan(jenis(doc[LOCK]["niat"]["jenis"]).coll, doc, AKSI, _jalankan)


async def _sudah_mulai(doc: Dict[str, Any], n: Dict[str, Any]) -> bool:
    """Ada yang sudah terbalik: pembatalannya harus diteruskan, bukan dilepas."""
    from services import gl_service as gl
    mulai = jenis(n["jenis"]).mulai
    if mulai and await mulai(doc):
        return True
    if n["kas"] and await db.cash_transactions.find_one({"id": {"$in": n["kas"]}, "status": "void"}, {"_id": 1}):
        return True
    for tipe, sid, _pt in n["jurnal"]:
        if await db.journal_entries.find_one({"source_type": gl.jenis_pembalik(tipe), "source_id": sid, "status": {"$ne": "void"}}, {"_id": 1}):
            return True
    return False


async def _jalankan(doc: Dict[str, Any], n: Dict[str, Any]) -> None:
    from dependencies import audit
    from services import gl_service as gl
    from services import kas_void_klaim as kvk
    from services import niat
    j, pemilik = jenis(n["jenis"]), _pemilik(n["jenis"], doc, n["butir"])
    oleh, tgl = n["pelaku"].get("name") or "system", n["tgl"]
    try:
        if j.pesan and not await _sudah_mulai(doc, n):
            await j.pesan(doc, n)
        await kvk.tahan(n["kas"], pemilik=pemilik, dokumen=AKSI)   # dicocokkan di sela pemeriksaan → berhenti tanpa perubahan
        for tipe, sid, _pt in n["jurnal"]:
            await gl.post_durable(j.coll, doc["id"], lambda tipe=tipe, sid=sid: gl.jurnal_pertama(gl.reverse_document(tipe, sid, reason=n["alasan"][:200], actor_name=oleh, date=tgl)),
                                  source_type=gl.jenis_pembalik(tipe), source_id=sid, field="batal_gl_status", raise_on_fail=True)
        if j.jurnal_sendiri:
            await j.jurnal_sendiri(doc, n)
        for k in await _kas(n["kas"]):
            if k.get("status") == "void":
                continue
            if k.get("gl_posted") is True:   # jurnalnya milik dokumen, sudah dibalik di atas
                await kvk.void_dokumen(k["id"], alasan=n["alasan"], oleh=oleh)
            else:
                await kvk.batal_kas(k["id"], alasan=n["alasan"], pelaku=n["pelaku"], tgl=tgl, label=k.get("number") or "", dokumen=AKSI, pemilik=pemilik)
                if await db.cash_transactions.find_one({"id": k["id"], "status": {"$ne": "void"}}, {"_id": 1}):
                    raise kvk.KasTidakDibatalkan(f"Kas {k.get('number') or ''} sedang dibatalkan proses lain. Coba lagi sebentar.")
    except Exception as exc:
        tercatat = HTTPException(status_code=409, detail=str(exc)) if isinstance(exc, (kvk.KasTidakDibatalkan, ValueError)) else exc
        if not await _sudah_mulai(doc, n):
            await kvk.lepas(n["kas"], pemilik=pemilik)
            if j.batal_pesan:
                await j.batal_pesan(doc, n)
            raise niat.belum_berubah(tercatat) from exc
        raise tercatat from exc
    kini = await db[j.coll].find_one({"id": doc["id"]}, {"_id": 0}) or doc
    await j.tulis(kini, n)
    if j.sesudah:
        await j.sesudah(kini, n)
    if n.get("kunci_hari"):
        from services import uang_keluar
        await uang_keluar.sesudah_batal(n["kunci_hari"], n["pelaku"], n["kas"][0])
    await audit(oleh, "uang_dibatalkan", j.coll, doc["id"], {"jenis": n["jenis"], "butir": n["butir"], "nominal": n["nominal"], "kas": n["kas"]},
                reason=n["alasan"], scope_entity_id=doc.get("entity_id") or "")


def jejak(n: Dict[str, Any]) -> Dict[str, Any]:
    """Isian baku "siapa, kapan, kenapa" untuk dokumen yang uangnya dibatalkan."""
    return {"at": now_iso(), "tgl": n["tgl"] or now_iso(), "oleh": n["pelaku"].get("name") or "", "oleh_id": n["pelaku"].get("id") or "", "alasan": n["alasan"], "nominal": n["nominal"],
            "kas": n["kas"]}


def uang(x: Any) -> str:
    return rupiah(round(float(x or 0), 2))
