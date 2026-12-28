"""G1-I (temuan X1-08) — tanggal lahirnya hutang dan uang muka pemasok, untuk menolak pelunasan yang mendahuluinya.

Hutang sebuah tagihan ada sejak tanggal JURNAL yang mengkredit akun hutangnya, bukan sejak tanggal di kertas fakturnya:
tagihan barang dibukukan saat diposting, tagihan biaya pada tanggal tagihan, jasa makloon saat faktur mitranya dicocokkan.
Pelunasan bertanggal sebelum itu membuat akun hutang bersaldo debit di bulan yang lebih awal. Uang yang memang sudah keluar
lebih dulu adalah uang muka pemasok. Semua tanggal = tanggal buku WIB (`services/book_date`).

Dibaca satu pintu bayar hutang (`ap_payment_service`): bayar tagihan, kontrabon, mutasi bank, kartu asisten.
"""
from __future__ import annotations

from typing import Any, Dict, List

from db import db

#: Isian tagihan yang dibutuhkan `tanggal_hutang` (untuk pemanggil yang memakai proyeksi).
KOLOM = {"_id": 0, "id": 1, "bill_type": 1, "bill_date": 1, "bill_number": 1, "posted_at": 1, "ap_mode": 1,
         "invoice_matched_at": 1, "tanggal_buku": 1}


def tanggal(nilai: Any) -> str:
    """Tanggal buku WIB, atau "" bila kosong / tidak dikenali."""
    from services.book_date import tanggal_buku
    try:
        return tanggal_buku(nilai) if nilai else ""
    except ValueError:
        return ""


def _jenis_jurnal(bill: Dict[str, Any]) -> str:
    """Jurnal yang mengkredit hutang tagihan ini."""
    if bill.get("bill_type") != "makloon_service":
        return "vendor_bill"
    return "subcon_service_invoice" if bill.get("ap_mode") == "saat_faktur" else "subcon_service"


def _tanpa_jurnal(bill: Dict[str, Any]) -> str:
    """Jurnalnya belum terbit (Posting Gagal, data lama): tanggal yang akan dipakai penulis jurnalnya."""
    if bill.get("bill_type") == "expense":
        return tanggal(bill.get("bill_date")) or tanggal(bill.get("posted_at"))
    if bill.get("bill_type") == "makloon_service" and bill.get("ap_mode") == "saat_faktur":
        return tanggal(bill.get("invoice_matched_at")) or tanggal(bill.get("posted_at"))
    return tanggal(bill.get("tanggal_buku")) or tanggal(bill.get("posted_at")) or tanggal(bill.get("bill_date"))


async def tanggal_hutang(bills: List[Dict[str, Any]]) -> Dict[str, str]:
    """→ `{bill_id: "YYYY-MM-DD"}` tanggal hutang tiap tagihan ("" bila tidak diketahui)."""
    ids = [b.get("id") for b in bills if b.get("id")]
    jurnal: Dict[Any, str] = {}
    async for je in db.journal_entries.find(
            {"source_type": {"$in": ["vendor_bill", "subcon_service_invoice", "subcon_service"]}, "source_id": {"$in": ids},
             "status": {"$ne": "void"}}, {"_id": 0, "source_type": 1, "source_id": 1, "date": 1}):
        jurnal[(je["source_type"], je["source_id"])] = tanggal(je.get("date"))
    return {b.get("id") or "": jurnal.get((_jenis_jurnal(b), b.get("id"))) or _tanpa_jurnal(b) for b in bills}


async def alasan_tolak_tanggal_bayar(bills: List[Dict[str, Any]], tanggal_bayar: str) -> str:
    """Kalimat penolakan untuk tagihan pertama yang hutangnya baru ada SESUDAH `tanggal_bayar` (kosong = hari ini), atau ""
    bila boleh. Tanggal bayar yang tidak dikenali ditolak pintu bayarnya sendiri."""
    from services.book_date import tanggal_buku, tanggal_panjang
    try:
        tgl = tanggal_buku(tanggal_bayar or None)
    except ValueError:
        return ""
    lahir = await tanggal_hutang(bills)
    for b in bills:
        t = lahir.get(b.get("id") or "") or ""
        if t and tgl < t:
            kalimat = (f"Tagihan {b.get('bill_number') or ''} dibukukan per {t} ({tanggal_panjang(t)}); "
                       f"pembayaran bertanggal {tgl} mendahului hutangnya. Bayar pada atau sesudah {t}")
            if b.get("bill_type") == "expense":
                return kalimat + "."
            return (kalimat + ", atau catat uang yang sudah keluar lebih dulu sebagai Uang Muka Pemasok lalu potongkan ke "
                              "tagihan ini.")
    return ""


async def alasan_tolak_potongan_kontrabon(deductions: List[Dict[str, Any]], tanggal_bayar: str) -> str:
    """Potongan `supplier_advance` kontrabon dibukukan pada tanggal bayarnya → uang muka sumbernya harus sudah dibayar."""
    from services import supplier_advance_service as sas
    from services.book_date import tanggal_buku
    try:
        tgl = tanggal_buku(tanggal_bayar or None)
    except ValueError:
        return ""
    for d in deductions or []:
        if d.get("kind") != "supplier_advance" or not d.get("ref_id"):
            continue
        s = await sas.sumber_menurut_ref(d["ref_id"]) or {}
        if s.get("tanggal") and tgl < s["tanggal"]:
            return pesan_uang_muka_belum_ada([s], tgl)
    return ""


def pesan_uang_muka_belum_ada(sumber: List[Dict[str, Any]], tgl: str) -> str:
    """`sumber` = `[{nomor, tanggal}]` uang muka yang dibayar sesudah `tgl`."""
    rinci = ", ".join(f"{x.get('nomor') or 'uang muka'} (dibayar {x['tanggal']})" for x in sumber)
    return (f"Uang muka {rinci} belum ada pada tanggal bayar {tgl}, jadi belum bisa dipotongkan. Pilih tanggal bayar pada "
            "atau sesudah uang mukanya dibayar.")


def tanggal_potong_faktur(bill: Dict[str, Any], hutang: str, sumber: List[Dict[str, Any]]) -> str:
    """Tanggal potongan otomatis saat faktur jasa dicocokkan: tanggal faktur, tetapi tidak sebelum hutangnya ada maupun
    sebelum uang muka yang dipakai dibayar."""
    return max([tanggal(bill.get("invoice_date")), hutang or "", *(x.get("tanggal") or "" for x in sumber)])
