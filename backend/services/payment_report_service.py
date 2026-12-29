"""Lapor Bayar CBD & DP (LB-T1, LB-T3, LB-T4) — layanan laporan bayar pelanggan.

Laporan bayar = sales/admin sales memberi tahu Finance bahwa pelanggan sudah membayar (bukti terlampir). Finance menerima
(lewat `ar_receipt_service.create_receipt`, satu-satunya pintu kas) atau menolak. Modul ini: konstanta status, penomoran,
bentuk tampil, pembuatan laporan (Tugas 3), dan keputusan terima/tolak (Tugas 4).

MESIN STATUS LAPORAN (LB-T4)
============================
    menunggu ──terima (klaim CAS)──→ memproses ──kwitansi tuntas──→ diterima
       ▲                                │
       └────── kwitansi gagal ──────────┘   (galat asli diteruskan; riwayat mencatat "Terima gagal: …")
    menunggu ──tolak (CAS, alasan ≥ 5 huruf)──→ ditolak
    memproses (klaim lebih tua dari KLAIM_BASI_MENIT) ──terima──→ memproses (klaim diambil alih) → …
    memproses basi, tanpa kwitansi ──tolak (CAS klaim basi yang sama, R18-b)──→ ditolak

* `memproses` = status SEMENTARA milik satu pemanggil (`claim.token`). Dua Terima bersamaan: hanya satu yang lolos CAS,
  yang lain 409 → tepat satu kwitansi (Review Focus 1).
* Kwitansi membawa rujukan balik (`source: "payment_report"`, `payment_report_id`), UNIK di basis data
  (`ar_receipts.uq_payment_report`, indeks wajib parsial): satu laporan = satu kwitansi walau klaim basi diambil alih
  dari proses yang masih hidup (yang kalah kena `DuplicateKeyError` → rollback `create_receipt`). Setiap klaim mencari
  kwitansi itu dulu: ada dan tuntas (`effects_done`) → laporan diselesaikan dengan kwitansi itu; ada tetapi setengah jadi
  → 409 (sementara), laporan tetap `memproses`.
* Gagal dan TIDAK ada kwitansi laporan ini (tidak lahir / dicabut rollback G3 V3-AR-01) → kembali `menunggu`, galat asli
  diteruskan (status & pesan utuh, Review Focus 2). Ada kwitansi tuntas + galat langkah turunan → `diterima` dengan
  kwitansi itu. Ada kwitansi (setengah jadi, atau tuntas tetapi penghentian paksa) → tetap `memproses`: laporan
  berkwitansi tidak pernah kembali bisa ditolak (tolak juga menolak laporan yang sudah berkwitansi).
* Sebelum klaim (tanpa tulisan): lampiran ≥ 1, pesanan hidup, nominal ≤ sisa tagihan pesanan (R10-b) — kecuali
  "Terima + kelebihan jadi titipan" (G4-B T1, keputusan pemilik D2): kwitansi bernominal penuh laporan dialokasikan
  sebesar sisa tagihan; sisanya masuk titipan pelanggan (`customers.deposit_balance`, Cr 2-1400 di PT pesanan) dengan
  keputusan selisih `deposit` sebagai jejak (`payment_variance_service`). Laporan di atas sisa hanya bisa DIBUAT bila
  pelapor mengonfirmasi kelebihannya (`lebih_sisa_dikonfirmasi`; tanpa itu 409 berkode `lebih_sisa`).
* R18-b — laporan `memproses` basi (pekerja mati di tengah Terima) tidak buntu: layar menerima `claim_stale`/`claim_at`
  (`tampil`) dan menawarkan "ulangi Terima / Tolak"; Tolak mengambil alih klaim basi bila laporan belum berkwitansi.
* R18-c — memutus laporan (Terima/Tolak) pada pesanan yang batasnya sudah lewat memberi tenggang
  (`pay_hold_service.perpanjang_sesudah_putusan`, `sales.tenggang_sesudah_putusan_jam`): penyapu tidak
  mengedaluwarsakannya ≤ 30 menit kemudian; sales diberi tahu batas barunya.
* LB-T5 — laporan `menunggu`/`memproses` menahan kedaluwarsa pesanannya (`TERTUNDA`). Laporan `menunggu` (atau
  `memproses` basi) yang tertinggal di pesanan batal/kedaluwarsa ditutup penyapu (`tutup_laporan_pesanan_mati`) →
  `ditolak` ("Pesanan sudah batal/kedaluwarsa"), atau — R13 — `diterima` bila kwitansinya sudah tuntas.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import logging
import math
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from core_utils import new_id, next_doc_number, now_iso
from db import db
from services import status_history
from services.book_date import tanggal_buku

logger = logging.getLogger(__name__)

MENUNGGU = "menunggu"
MEMPROSES = "memproses"
DITERIMA = "diterima"
DITOLAK = "ditolak"

#: Klaim `memproses` yang lebih tua dari ini dianggap ditinggal proses yang mati (kwitansi normal selesai < 1 detik) dan
#: boleh diambil alih oleh Terima berikutnya. Sama dengan `bank_recon_service.MATCH_LOCK_STALE_MINUTES` (PK-21). Proses
#: yang masih hidup tetapi macet lebih lama BISA disalip; kwitansi keduanya ditolak indeks unik `uq_payment_report`.
KLAIM_BASI_MENIT = 10
ALASAN_MIN = 5   # bawaan registri `payment.alasan_min_huruf` (G1-A, 10-CC-03); nilai berlaku dibaca di `tolak`

PESAN_TANPA_BUKTI = "Lampirkan bukti bayar dulu"
#: G4-B T1 (D2) — Terima biasa atas laporan di atas sisa: pemandu ke tombol "Terima + kelebihan jadi titipan".
PESAN_LEBIH_SISA = ("Nominal laporan melebihi sisa tagihan pesanan ({sisa}). Pakai “Terima + kelebihan jadi titipan”, "
                    "atau tolak bila nominalnya salah.")
#: G4-B T1 (D2) — buat laporan di atas sisa tanpa konfirmasi pelapor (penjaga salah ketik R10-b tetap ada).
KODE_LEBIH_SISA = "lebih_sisa"
PESAN_LEBIH_SISA_LAPOR = ("Nominal {nominal} melebihi sisa tagihan pesanan ({sisa}). Bila pelanggan memang mentransfer "
                          "lebih, kirim lagi dengan konfirmasi: kelebihan {lebih} menjadi titipan pelanggan saat Finance "
                          "menerima laporan ini.")
PESAN_SUDAH_LUNAS_LAPOR = "Tagihan pesanan ini sudah lunas — laporan bayar tidak diperlukan."
PESAN_LUNAS_TITIPAN = ("Tagihan pesanan ini sudah lunas — tidak ada bagian laporan yang bisa dialokasikan. Tolak laporan "
                       "ini, lalu catat uangnya sebagai titipan lewat kwitansi Finance.")
#: G4-B T1 (D2) — label alasan keputusan selisih untuk kelebihan yang dijadikan titipan: label bawaan taksonomi G-1
#: (`amendment_service.DEFAULT_REASONS`, "Pelanggan transfer berlebih"); pola alasan otomatis pembulatan `rounding_diff`.
ALASAN_KELEBIHAN = "customer_overtransfer"
#: G4-B T2 (keputusan pemilik D3) — aksi kontrol dua orang "Terima lapor bayar" (`kontrol_aksi.py`): pelapor tidak menerima
#: laporannya sendiri bila di PT ada pemegang `payment_report.decide` lain (O0-1), kecuali berizin putus sendiri (M7 a).
AKSI_KONTROL = "lapor_bayar"
PESAN_BERJATUH_TEMPO = ("Lapor bayar tidak untuk {nama} (cara bayar berjatuh tempo). Serahkan ke Finance untuk dicatat "
                        "sebagai kwitansi ber-jatuh tempo.")
PESAN_SUDAH_BERKWITANSI = "Laporan ini sudah punya kwitansi {nomor} — tidak bisa ditolak."
PESAN_KEMBAR = ("Kwitansi tidak jadi dibuat karena bentrok dengan data yang sudah ada. Muat ulang laporan ini lalu coba "
                "lagi; bila berulang, minta admin memeriksanya.")
PESAN_PESANAN_MATI = "Pesanan sudah batal/kedaluwarsa — tolak laporan ini"
PESAN_DIAJUKAN_BATAL = ("Pesanan {nomor} sedang diajukan batal — laporan bayar ini belum bisa diterima. "
                        "Tunggu keputusan permintaan itu dulu, lalu putuskan laporan ini.")
PESAN_ALASAN = "Alasan tolak wajib diisi (min. {n} huruf)."
PESAN_DIPROSES = "Laporan ini sedang diproses Finance lain. Tunggu sebentar lalu muat ulang."
PESAN_SUDAH = {DITERIMA: "Laporan ini sudah diterima.", DITOLAK: "Laporan ini sudah ditolak."}
PESAN_SETENGAH = ("Kwitansi {nomor} dari laporan ini belum tuntas. Tunggu sebentar lalu muat ulang; bila beberapa menit "
                  "kemudian masih begini, minta admin memeriksa kwitansi itu.")
#: Header PK-12: jawaban 4xx untuk keadaan SEMENTARA tidak disimpan penyimpan idempotensi (kirim ulang dijalankan lagi).
HEADER_ULANG = {"X-Idempotency-Retry": "true"}

#: G5-A T2 (E6 + B3, audit 10-DP-08) — laporan bayar TANPA pesanan: pelanggan mentransfer uang untuk dititipkan ("Lapor
#: titipan"). Finance menerimanya lewat pintu Terima yang sama → kwitansi `jadikan_titipan` (seluruh uang menjadi
#: titipan pelanggan di PT laporan); tidak ada tahan bayar, lepas gudang, atau sisa tagihan yang dinilai.
JENIS_TITIPAN = "titipan"
LABEL_TITIPAN = "Titipan (tanpa pesanan)"
PESAN_TITIPAN_SAMA = "Laporan titipan yang sama masih menunggu dicek"
#: G5-A R1 (tinjauan T2 Minor) — titipan baru hanya untuk pelanggan aktif (Lapor titipan & Terima titipan).
PESAN_PELANGGAN_NONAKTIF = "Pelanggan {nama} nonaktif — aktifkan dulu sebelum mencatat titipan."
PESAN_PELANGGAN_DIGABUNG = ("Pelanggan {nama} sudah digabung ke pelanggan lain — catat titipannya di pelanggan "
                            "tujuan penggabungan.")


def periksa_pelanggan_titipan(customer: Dict[str, Any]) -> None:
    """G5-A R1 (T2 Minor) — 400 berkalimat bila pelanggan nonaktif / sudah digabung (tanpa tulisan)."""
    st = (customer or {}).get("status") or "active"
    nama = (customer or {}).get("name") or ""
    if st == "merged":
        raise HTTPException(status_code=400, detail=PESAN_PELANGGAN_DIGABUNG.format(nama=nama))
    if st == "inactive":
        raise HTTPException(status_code=400, detail=PESAN_PELANGGAN_NONAKTIF.format(nama=nama))
#: G5-A R1/R2 (keputusan lead) — pagar catat ganda: uang yang dilaporkan lewat Lapor titipan tidak dicatat lagi lewat
#: kwitansi non-tunai lain (manual, Terima titipan, dari mutasi) selama laporannya menunggu. R2 (Q5) — pesan menuntun
#: menerima laporan yang sah lebih dulu (dulu "Tolak bila bukan" membuat laporan sah ditolak saat ada dua transfer sah
#: bernominal sama).
PESAN_TITIPAN_TERTUNDA = ("Ada Lapor titipan {nomor} yang menunggu dengan nominal & tanggal yang sama. Terima laporan itu "
                          "dulu bila uangnya sah (bisa bersama mutasi banknya di Rekonsiliasi), lalu catat kwitansi ini "
                          "bila uangnya lain.")
#: G5-A R2 (Q4) — urutan terbalik: kwitansi dari mutasi bank sudah ada, lalu Lapor titipan yang cocok diterima biasa.
PESAN_MUTASI_SUDAH_TERCATAT = ("Sudah ada kwitansi {nomor} dari mutasi bank bernominal & bertanggal sama untuk pelanggan "
                               "ini. Bila uang laporan ini mutasi lain, terima laporan ini bersama mutasinya di "
                               "Rekonsiliasi; bila uangnya sama, uang itu sudah tercatat — tolak laporan ini.")

#: Isian internal yang tidak pernah dikirim ke layar (kunci idempotensi dan klaim atomik).
_INTERNAL = ("_id", "idem_key", "claim")


async def next_number(entity_id: str) -> str:
    """Nomor laporan `LB-…` lewat penomoran baku dokumen (format & cara per PT dari tabel Penomoran Dokumen)."""
    return await next_doc_number("payment_reports", "number", "LB-", entity_id=entity_id)


def _basi_sebelum() -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=KLAIM_BASI_MENIT)).isoformat()


def klaim_basi(doc: Optional[Dict[str, Any]]) -> bool:
    """R18-b — laporan `memproses` yang klaimnya lebih tua dari `KLAIM_BASI_MENIT` (pekerja mati di tengah Terima):
    Terima berikutnya mengambil alih klaim itu, Tolak juga (tanpa kwitansi). Saringan yang sama dengan CAS `_klaim` /
    `tolak` (`claim.at` < batas; klaim tanpa waktu tidak pernah basi)."""
    d = doc or {}
    at = str((d.get("claim") or {}).get("at") or "")
    return d.get("status") == MEMPROSES and bool(at) and at < _basi_sebelum()


def tampil(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Salinan dokumen untuk layar: tanpa `_id`, isian internal, dan `storage_path` lampiran (jalur penyimpanan tidak
    pernah keluar; berkas diambil lewat rute unduh yang berpagar). R18-b — laporan `memproses` membawa `claim_at` /
    `claim_by_name` (kapan & oleh siapa Terima dimulai, tanpa token klaim) dan `claim_stale` (benar = macet, boleh
    diulang)."""
    out = {k: v for k, v in (doc or {}).items() if k not in _INTERNAL}
    lampiran = [{k: v for k, v in a.items() if k != "storage_path"}
                for a in (out.get("attachments") or []) if not a.get("is_deleted")]
    out["attachments"] = lampiran
    out["attachment_count"] = len(lampiran)
    out["claim_stale"] = klaim_basi(doc)
    if (doc or {}).get("status") == MEMPROSES:
        klaim = (doc or {}).get("claim") or {}
        out["claim_at"] = klaim.get("at") or ""
        out["claim_by_name"] = klaim.get("by_name") or ""
    return out


async def _perlu_bayar(order: Dict[str, Any]) -> bool:
    """Pesanan sedang menunggu bayar: tahan aktif, atau gerbang bayar masih menunjukkan kekurangan (mis. DP sudah masuk,
    pelunasan sebelum surat jalan belum). Keduanya dari `pay_hold_service` / `dispatch_payment_gate` — tanpa hitungan
    kedua."""
    from services import dispatch_payment_gate as gate
    from services import pay_hold_service as phs
    if order.get("pay_hold") or await phs.blocked(order):
        return True
    st = await gate.evaluate(order)
    return bool(st.get("applies")) and float(st.get("shortfall") or 0) > 0


def sisa_tagihan(order: Dict[str, Any]) -> float:
    """Sisa tagihan pesanan = nilai tagihan (grand total + tagihan tambahan nota debit) − Σ pembayaran: pengertian yang
    sama dengan pemeriksa alokasi kwitansi (`ar_allocation_service.validate_targets`) dan nilai gerbang bayar."""
    from services.customer_service import _order_grand_total, _order_paid
    return round(_order_grand_total(order) - _order_paid(order), 2)


def lebih_dari_sisa(order: Dict[str, Any], amount: float) -> float:
    """G4-B T1 (D2) — kelebihan nominal `amount` di atas sisa tagihan pesanan (0 bila tidak melebihi; selisih ≤ Rp 0,01
    bukan kelebihan)."""
    sisa = sisa_tagihan(order)
    return round(amount - max(sisa, 0.0), 2) if amount > sisa + 0.01 else 0.0


def _periksa_sisa(order: Dict[str, Any], amount: float) -> None:
    """LB-T4 (R10-b) — 409 pemandu bila nominal laporan melebihi sisa tagihan pesanan (Terima biasa). G4-B T1 (D2):
    kelebihan yang sungguh dibayar pelanggan diterima lewat "Terima + kelebihan jadi titipan"."""
    from core_utils import rupiah
    if lebih_dari_sisa(order, amount):
        raise HTTPException(status_code=409, detail=PESAN_LEBIH_SISA.format(sisa=rupiah(max(sisa_tagihan(order), 0.0))))


def _periksa_sisa_lapor(order: Dict[str, Any], amount: float, dikonfirmasi: bool) -> float:
    """G4-B T1 (D2) — laporan di atas sisa tagihan pesanan: tanpa konfirmasi pelapor → 409 berkode `lebih_sisa` (kalimat
    menyebut sisa & kelebihan; layar meminta konfirmasi lalu mengirim ulang); pesanan tanpa sisa → 409. → kelebihan (0 =
    tidak melebihi)."""
    from core_utils import rupiah
    lebih = lebih_dari_sisa(order, amount)
    if not lebih:
        return 0.0
    sisa = sisa_tagihan(order)
    if sisa <= 0.01:
        raise HTTPException(status_code=409, detail=PESAN_SUDAH_LUNAS_LAPOR)
    if not dikonfirmasi:
        raise HTTPException(status_code=409, detail={
            "code": KODE_LEBIH_SISA,
            "message": PESAN_LEBIH_SISA_LAPOR.format(nominal=rupiah(amount), sisa=rupiah(sisa), lebih=rupiah(lebih))})
    return lebih


async def create_report(order: Dict[str, Any], payload: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Buat laporan bayar `menunggu` untuk satu pesanan. Semua pemeriksaan DI SINI sebelum menulis apa pun; galat berkalimat
    (HTTPException). Pagar PT/pemilik/izin milik router."""
    from services import payment_method_service as pms
    from services.bank_account_change_service import daftar_penerima
    from services.customer_service import DEAD_STATUSES

    entity_id = order.get("entity_id") or ""
    if order.get("status") in DEAD_STATUSES:
        raise HTTPException(status_code=409, detail="Pesanan ini sudah tidak aktif")
    if not await _perlu_bayar(order):
        raise HTTPException(status_code=409, detail="Pesanan ini tidak menunggu bayar")
    try:
        amount = float(payload.get("amount") or 0)
    except (TypeError, ValueError):
        amount = 0.0
    if not math.isfinite(amount) or amount <= 0:
        raise HTTPException(status_code=400, detail="Nominal harus lebih dari nol")
    # LB-T4 (R10-b) + G4-B T1 (D2) — di atas sisa tagihan pesanan hanya dengan konfirmasi pelapor (kelebihan → titipan)
    lebih = _periksa_sisa_lapor(order, amount, bool(payload.get("lebih_sisa_dikonfirmasi")))
    try:
        tgl = date.fromisoformat(str(payload.get("transfer_date") or "")[:10]).isoformat()
    except ValueError:
        raise HTTPException(status_code=400, detail="Tanggal transfer tidak sah (format YYYY-MM-DD)") from None
    # cara bayar: dari master PT, bukan tunai (uang tunai tidak punya bukti transfer; masuk lewat kasir/kas)
    try:
        cara = await pms.wajib(entity_id, str(payload.get("method") or ""), arah="masuk")
    except pms.CaraBayarError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    kode = cara["code"]
    if await pms.is_cash(entity_id, kode):
        raise HTTPException(status_code=400, detail="Lapor bayar hanya untuk pembayaran non-tunai")
    if cara.get("needs_due_date"):
        # LB-T4 (R10-a) — cara bayar berjatuh tempo (giro/cek) belum menjadi uang saat dilaporkan: dicatat Finance
        # sebagai kwitansi ber-jatuh tempo, bukan lewat Lapor bayar.
        raise HTTPException(status_code=400, detail=PESAN_BERJATUH_TEMPO.format(nama=cara.get("name") or kode))
    rekening = next((a for a in await daftar_penerima(entity_id, kode) if a["id"] == payload.get("account_id")), None)
    if not rekening:
        raise HTTPException(status_code=400, detail="Rekening tujuan bukan rekening penerimaan PT pesanan ini")
    # LB-T4 (R10-a) — aturan isian uang masuk yang SAMA dengan kwitansi (satu pemeriksa, `ar_receipt_service`): nomor
    # referensi wajib bila PT memintanya; rekening ≠ rekening instruksi bayar pesanan → pelapor menulis alasannya (B7
    # tetap boleh memilih rekening penerimaan PT mana pun; alasannya tercatat dan ikut ke kwitansi saat Terima).
    from services import ar_receipt_service as ars
    syarat = await ars.syarat_uang_masuk(entity_id=entity_id, cara=cara, account_id=rekening["id"], orders=[order],
                                         reference_no=str(payload.get("reference_no") or ""),
                                         mismatch_note=str(payload.get("mismatch_note") or ""))
    if await db.payment_reports.find_one({"order_id": order["id"], "status": MENUNGGU, "amount": amount,
                                          "transfer_date": tgl}, {"_id": 1}):
        raise HTTPException(status_code=409, detail="Laporan yang sama masih menunggu dicek")
    # G4-B T2 (D3) — potret keputusan "butuh orang kedua" SAAT DIAJUKAN (`02_STANDAR.md` §2.3): Terima memakai potret ini,
    # jadi mengubah jumlah orang/batas sesudahnya tidak menggeser laporan yang sudah menunggu.
    from services import dual_control
    potret = await dual_control.potret_keputusan(AKSI_KONTROL, entity_id, amount)
    now = now_iso()
    from core_utils import rupiah
    catatan_buat = "Laporan dibuat" + (f" — melebihi sisa tagihan {rupiah(lebih)} (dikonfirmasi pelapor)" if lebih else "")
    doc = {
        "id": new_id("lb"), "number": await next_number(entity_id), "entity_id": entity_id,
        "order_id": order["id"], "order_number": order.get("number", ""),
        "customer_id": order.get("customer_id", ""), "customer_name": order.get("customer_name", ""),
        "amount": amount, "transfer_date": tgl, "method": kode,
        "account_id": rekening["id"], "account_name": rekening.get("name", ""),
        "reference_no": str(payload.get("reference_no") or "").strip()[:100],
        "note": str(payload.get("note") or "").strip()[:500],
        "instruction_mismatch": bool(syarat["instruction_mismatch"]), "mismatch_note": syarat["mismatch_note"],
        "status": MENUNGGU, "attachments": [],
        "created_by": actor.get("id", ""), "created_by_name": actor.get("name", ""),
        "created_at": now, "updated_at": now,
        "status_history": [status_history.entry(MENUNGGU, user=actor.get("name", ""), note=catatan_buat)],
        **({"lebih_sisa_dikonfirmasi": True} if lebih else {}),
        "kontrol_potret": potret,
    }
    await db.payment_reports.insert_one(dict(doc))
    await _beritahu_finance(doc)
    return tampil(doc)


def laporan_titipan(report: Optional[Dict[str, Any]]) -> bool:
    """G5-A T2 — laporan bayar tanpa pesanan ("Lapor titipan")."""
    return (report or {}).get("jenis") == JENIS_TITIPAN


async def create_report_titipan(customer: Dict[str, Any], entity_id: str, payload: Dict[str, Any],
                                actor: Dict[str, Any]) -> Dict[str, Any]:
    """G5-A T2 (E6 + B3) — laporan bayar TANPA pesanan untuk pelanggan di PT `entity_id` (PT sesi; pagar milik router).
    Aturan isian sama dengan laporan berpesanan (nominal > 0, tanggal sah, cara bayar non-tunai tanpa jatuh tempo, rekening
    penerimaan PT itu, nomor referensi bila PT memintanya — `ar_receipt_service.syarat_uang_masuk`), tanpa pemeriksaan
    pesanan. Potret empat mata `lapor_bayar` saat diajukan (sama dengan laporan berpesanan). G5-A R1 — pelanggan nonaktif /
    sudah digabung → 400 (`periksa_pelanggan_titipan`)."""
    from services import payment_method_service as pms
    from services.bank_account_change_service import daftar_penerima
    periksa_pelanggan_titipan(customer)
    try:
        amount = float(payload.get("amount") or 0)
    except (TypeError, ValueError):
        amount = 0.0
    if not math.isfinite(amount) or amount <= 0:
        raise HTTPException(status_code=400, detail="Nominal harus lebih dari nol")
    try:
        tgl = date.fromisoformat(str(payload.get("transfer_date") or "")[:10]).isoformat()
    except ValueError:
        raise HTTPException(status_code=400, detail="Tanggal transfer tidak sah (format YYYY-MM-DD)") from None
    try:
        cara = await pms.wajib(entity_id, str(payload.get("method") or ""), arah="masuk")
    except pms.CaraBayarError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    kode = cara["code"]
    if await pms.is_cash(entity_id, kode):
        raise HTTPException(status_code=400, detail="Lapor bayar hanya untuk pembayaran non-tunai")
    if cara.get("needs_due_date"):
        raise HTTPException(status_code=400, detail=PESAN_BERJATUH_TEMPO.format(nama=cara.get("name") or kode))
    rekening = next((a for a in await daftar_penerima(entity_id, kode) if a["id"] == payload.get("account_id")), None)
    if not rekening:
        raise HTTPException(status_code=400, detail="Rekening tujuan bukan rekening penerimaan PT ini")
    from services import ar_receipt_service as ars
    await ars.syarat_uang_masuk(entity_id=entity_id, cara=cara, account_id=rekening["id"], orders=[],
                                reference_no=str(payload.get("reference_no") or ""), mismatch_note="")
    if await db.payment_reports.find_one({"customer_id": customer["id"], "jenis": JENIS_TITIPAN, "status": MENUNGGU,
                                          "amount": amount, "transfer_date": tgl}, {"_id": 1}):
        raise HTTPException(status_code=409, detail=PESAN_TITIPAN_SAMA)
    from services import dual_control
    potret = await dual_control.potret_keputusan(AKSI_KONTROL, entity_id, amount)
    now = now_iso()
    doc = {
        "id": new_id("lb"), "number": await next_number(entity_id), "entity_id": entity_id, "jenis": JENIS_TITIPAN,
        "order_id": "", "order_number": "", "customer_id": customer["id"], "customer_name": customer.get("name", ""),
        "amount": amount, "transfer_date": tgl, "method": kode,
        "account_id": rekening["id"], "account_name": rekening.get("name", ""),
        "reference_no": str(payload.get("reference_no") or "").strip()[:100],
        "note": str(payload.get("note") or "").strip()[:500],
        "instruction_mismatch": False, "mismatch_note": "",
        "status": MENUNGGU, "attachments": [],
        "created_by": actor.get("id", ""), "created_by_name": actor.get("name", ""),
        "created_at": now, "updated_at": now,
        "status_history": [status_history.entry(MENUNGGU, user=actor.get("name", ""), note="Laporan titipan dibuat")],
        "kontrol_potret": potret,
    }
    await db.payment_reports.insert_one(dict(doc))
    await _beritahu_finance(doc)
    return tampil(doc)


async def list_for_customer(customer_id: str, *, entity_ids: Optional[List[str]] = None,
                            pemutus: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """G5-A T2 — laporan titipan satu pelanggan (terbaru dulu), PT cakupan. `pemutus` → `terima_kontrol` empat mata."""
    q: Dict[str, Any] = {"customer_id": customer_id, "jenis": JENIS_TITIPAN}
    if entity_ids is not None:
        q["entity_id"] = {"$in": list(entity_ids)}
    rows = await db.payment_reports.find(q, {"_id": 0}).sort("created_at", -1).to_list(200)
    out = [tampil(r) for r in rows]
    if pemutus is not None:
        asli = {r["id"]: r for r in rows}
        for r in out:
            if r.get("status") in (MENUNGGU, MEMPROSES):
                r["terima_kontrol"] = await penilaian_terima(asli.get(r["id"]) or r, pemutus)
    from services.cash_ledger import _nama_pt
    for r in out:
        r["pt_nama"] = await _nama_pt(r.get("entity_id") or "")
    return out


async def _beritahu_finance(doc: Dict[str, Any]) -> None:
    """Notifikasi `lapor_bayar_masuk` ke pemegang izin `payment_report.decide` di PT pesanan (satu per orang)."""
    from services import notification_service as ns
    from core_utils import rupiah
    if laporan_titipan(doc):   # G5-A T2 — laporan titipan: tanpa pesanan, tautan ke Meja Keuangan
        await ns.create_addressed(
            permission=("payment_report", "decide"), notif_type="lapor_bayar_masuk",
            title=f"Lapor titipan masuk — {doc['customer_name']}",
            body=(f"{doc['customer_name']} menitipkan {rupiah(doc['amount'])} ({doc['number']}, tanpa pesanan). Cek bukti "
                  "dan putuskan."),
            severity="info", link="/?view=finance-desk", entity_id=doc["entity_id"] or None, ref=doc["id"])
        return
    await ns.create_addressed(
        permission=("payment_report", "decide"), notif_type="lapor_bayar_masuk",
        title=f"Lapor bayar masuk — {doc['order_number']}",
        body=f"{doc['customer_name']} melaporkan bayar {rupiah(doc['amount'])} ({doc['number']}). Cek bukti dan putuskan.",
        severity="info", link=f"/?view=orders&id={doc['order_id']}", entity_id=doc["entity_id"] or None,
        ref=doc["id"])


async def add_attachment(report: Dict[str, Any], att: Dict[str, Any]) -> Dict[str, Any]:
    """Tambah lampiran ke laporan yang masih `menunggu` (klaim atomik pada status). Kembalian = lampiran tanpa jalur
    penyimpanan."""
    res = await db.payment_reports.update_one(
        {"id": report["id"], "status": MENUNGGU},
        {"$push": {"attachments": att}, "$set": {"updated_at": now_iso()}})
    if not res.matched_count:
        raise HTTPException(status_code=409, detail="Laporan sudah diputus; lampiran tidak bisa ditambah")
    return {k: v for k, v in att.items() if k != "storage_path"}


async def penilaian_terima(report: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """G4-B T2 (D3) — penilaian empat mata Terima untuk layar, tanpa efek (`dual_control.periksa`, aturan & potret yang
    SAMA dengan `terima`). → `{ditolak, pesan}`. Perbaikan G4 (M-7) — kwitansi laporan sudah tuntas = penuntasan, bukan
    keputusan baru: tidak ditolak (sama dengan `terima`)."""
    from services import dual_control
    kw = await _kwitansi_laporan(report.get("id") or "")
    if kw and kw.get("effects_done") is not False:
        return {"ditolak": False, "pesan": ""}
    res = await dual_control.periksa(AKSI_KONTROL, report, actor, report.get("entity_id") or "",
                                     nominal=float(report.get("amount") or 0), pengaju=[report.get("created_by")],
                                     dua_orang=dual_control.dua_orang_dari(report.get("kontrol_potret")))
    return {"ditolak": bool(res["ditolak"]), "pesan": res["pesan"]}


async def list_for_order(order_id: str, *, order: Optional[Dict[str, Any]] = None,
                         pemutus: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Laporan bayar satu pesanan (terbaru dulu). G4-B T1 (D2) — laporan yang masih bisa diputus (`menunggu`,
    `memproses`) membawa `sisa_tagihan` (sisa pesanan SEKARANG — satu hitungan dengan Terima), `lebih_bayar` (kelebihan
    laporan di atas sisa itu, 0 bila tidak) dan `ada_kelebihan`; layar memakainya untuk tombol "Terima + kelebihan jadi
    titipan". Angka bernama uang di jalur `/api/sales-orders` disamarkan redaktor nominal (kelompok harga jual).
    `pt_nama` = PT pesanan (konfirmasi uang menyebut nominal DAN PT, `02_STANDAR.md` §3.4 N5).

    G4-B T2 (D3) — `pemutus` (pemegang `payment_report.decide`, dari router): laporan yang masih bisa diputus membawa
    `terima_kontrol` `{ditolak, pesan}` (empat mata) — tombol Terima mati beralasan, server tetap penentu."""
    rows = await db.payment_reports.find({"order_id": order_id}, {"_id": 0}).sort("created_at", -1).to_list(None)
    out = [tampil(r) for r in rows]
    tertunda = [r for r in out if r.get("status") in (MENUNGGU, MEMPROSES)]
    if pemutus is not None:
        asli = {r["id"]: r for r in rows}
        for r in tertunda:
            r["terima_kontrol"] = await penilaian_terima(asli.get(r["id"]) or r, pemutus)
    if order is not None and tertunda:
        from services.cash_ledger import _nama_pt
        sisa = round(max(sisa_tagihan(order), 0.0), 2)
        pt = await _nama_pt(order.get("entity_id") or "")
        for r in tertunda:
            lebih = lebih_dari_sisa(order, float(r.get("amount") or 0))
            r.update({"sisa_tagihan": sisa, "lebih_bayar": lebih, "ada_kelebihan": lebih > 0, "pt_nama": pt})
    return out


# ── LB-T4 — keputusan Finance: terima / tolak ────────────────────────────────────────────────────────────────────────
def _lampiran(report: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [a for a in (report.get("attachments") or []) if not a.get("is_deleted")]


def _galat_status(status: Optional[str]) -> HTTPException:
    """409 untuk laporan yang tidak (lagi) bisa diputus. `memproses` = keadaan sementara (header kirim ulang)."""
    if status == MEMPROSES:
        return HTTPException(status_code=409, detail=PESAN_DIPROSES, headers=dict(HEADER_ULANG))
    return HTTPException(status_code=409, detail=PESAN_SUDAH.get(status or "", "Laporan ini sudah diputus."))


def _pelaku(actor: Dict[str, Any]) -> Dict[str, str]:
    return {"id": str(actor.get("id") or ""), "name": str(actor.get("name") or "")}


async def _kwitansi_laporan(report_id: str) -> Optional[Dict[str, Any]]:
    """Kwitansi hidup (`posted`, belum batal) yang lahir dari laporan ini — rujukan balik `payment_report_id`. Saringan
    sama dengan indeks unik parsial `ar_receipts.uq_payment_report`."""
    return await db.ar_receipts.find_one({"payment_report_id": report_id, "status": "posted"}, {"_id": 0})


def isi_kwitansi(report: Dict[str, Any], order: Dict[str, Any],
                 bank_line: Optional[Dict[str, Any]] = None, *, kelebihan: float = 0.0) -> Dict[str, Any]:
    """Isian `create_receipt` dari laporan: kwitansi AR biasa (jurnal uang muka/piutang menurut pesanan), bertanggal
    transfer, ke rekening & cara bayar yang dilaporkan, bukti = lampiran pertama (rute unduh berpagar), dialokasikan
    penuh ke pesanan laporan. `payment_report_id`/`payment_report_number` = rujukan balik (isian opsional kwitansi).

    F1 — `bank_line` (Terima yang membawa baris mutasi bank; laporan & mutasi bernominal sama, selisih < Rp 1, rekening
    sama): mutasi = buktinya (lampiran tidak wajib, `proof_url` kosong bila tidak ada). Kas kwitansi = nominal & tanggal
    MUTASI supaya kasnya cocok penuh dengan mutasi itu (`bank_recon_service._link` menautkan cent-tepat); alokasi =
    nominal laporan, paling banyak nominal mutasi — selisih pecahan diputus aturan pembulatan selisih bayar. Kwitansi
    bersumber `mutasi_bank` + `bank_line_id` (indeks `uq_bank_line_receipt`: satu kwitansi hidup per mutasi).

    G4-B T1 (D2) — `kelebihan` > 0 ("Terima + kelebihan jadi titipan", tanpa mutasi): kas = nominal laporan, alokasi =
    nominal − kelebihan (sisa tagihan pesanan); sisa tak teralokasi menjadi titipan pelanggan oleh `create_receipt`
    (P2-5) dan keputusan selisih `deposit` berlabel `ALASAN_KELEBIHAN` dicatat saat kwitansi dibuat (jejak per PT
    pesanan; gagal memutus tidak membatalkan uang — selisih menunggu di antrean Selisih Bayar)."""
    lampiran = _lampiran(report)
    nominal = float(report.get("amount") or 0)
    isi = {
        "customer_id": report.get("customer_id") or order.get("customer_id") or "",
        "entity_id": report.get("entity_id") or order.get("entity_id") or "",
        "amount": nominal,
        "method": report.get("method") or "",
        "account_id": report.get("account_id") or "",
        "receipt_date": report.get("transfer_date") or "",
        "reference_no": report.get("reference_no") or "",
        "proof_url": f"/api/payment-reports/{report['id']}/attachments/{lampiran[0]['id']}" if lampiran else "",
        "allocations": [{"order_id": order["id"], "amount": nominal}],
        "notes": f"Lapor bayar {report.get('number', '')}".strip(),
        # R10-a — alasan pelapor bila rekening ≠ rekening instruksi bayar pesanan (diperiksa ulang `create_receipt`)
        "mismatch_note": report.get("mismatch_note") or "",
        "payment_report_id": report["id"],
        "payment_report_number": report.get("number", ""),
    }
    if kelebihan > 0 and not bank_line:
        from core_utils import rupiah
        isi["allocations"] = [{"order_id": order["id"], "amount": round(nominal - kelebihan, 2)}]
        isi["variance"] = {"kind": "deposit", "reason_code": ALASAN_KELEBIHAN,
                           "note": (f"Lapor bayar {report.get('number', '')}: kelebihan {rupiah(kelebihan)} jadi "
                                    "titipan pelanggan")}
    if bank_line:
        from services.bank_auto_receipt_service import SUMBER
        uang = round(float(bank_line.get("amount") or 0), 2)
        isi.update({"amount": uang, "account_id": bank_line.get("bank_account_id") or isi["account_id"],
                    "receipt_date": bank_line.get("stmt_date") or isi["receipt_date"],
                    "reference_no": isi["reference_no"] or bank_line.get("ref") or "",
                    "allocations": [{"order_id": order["id"], "amount": round(min(nominal, uang), 2)}],
                    "source": SUMBER, "bank_line_id": bank_line["id"]})
    return isi


async def _klaim(report_id: str, actor: Dict[str, Any]) -> tuple:
    """CAS `menunggu` (atau `memproses` basi) → `memproses` ber-token. Kalah → 409 sesuai status sekarang."""
    token = new_id("klaim")
    now = now_iso()
    rep = await db.payment_reports.find_one_and_update(
        {"id": report_id, "$or": [{"status": MENUNGGU},
                                  {"status": MEMPROSES, "claim.at": {"$lt": _basi_sebelum()}}]},
        {"$set": {"status": MEMPROSES, "updated_at": now,
                  "claim": {"token": token, "by": _pelaku(actor)["id"], "by_name": _pelaku(actor)["name"], "at": now}}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not rep:
        cur = await db.payment_reports.find_one({"id": report_id}, {"_id": 0, "status": 1}) or {}
        raise _galat_status(cur.get("status"))
    return rep, token


def titipan_kwitansi(receipt: Optional[Dict[str, Any]]) -> float:
    """G4-B T1 (D2) — bagian kwitansi laporan yang menjadi titipan pelanggan (dana tak teralokasi)."""
    return round(max(float((receipt or {}).get("unapplied_amount") or 0), 0.0), 2)


async def _tulis_diterima(saring: Dict[str, Any], receipt: Dict[str, Any], actor: Dict[str, Any],
                          catatan: str = "") -> Optional[Dict[str, Any]]:
    """SATU tulisan `diterima` (CAS pada `saring`): kwitansi + pemutus + riwayat status, klaim dicabut. → dokumen sesudah,
    atau `None` bila CAS kalah. Dipakai Terima (`_selesai_diterima`) dan penyapu pesanan mati (R13).

    G4-B T1 (D2) — kwitansi bertitipan: `lebih_bayar_titipan` ditulis dan riwayat menyebut kelebihannya. G5-A R1 (T2
    Minor, probe P2) — kwitansi laporan TITIPAN (`jadikan_titipan`) bukan lebih bayar: tanpa `lebih_bayar_titipan`,
    riwayat "seluruhnya titipan pelanggan"."""
    from core_utils import rupiah
    p = _pelaku(actor)
    now = now_iso()
    murni = bool(receipt.get("jadikan_titipan"))
    titipan = 0.0 if murni else titipan_kwitansi(receipt)
    note = (f"Kwitansi {receipt.get('number', '')}" + (f" — {catatan}" if catatan else "")
            + (f" — {rupiah(receipt.get('amount') or 0)} seluruhnya titipan pelanggan" if murni else "")
            + (f" — kelebihan {rupiah(titipan)} jadi titipan pelanggan" if titipan else ""))
    return await db.payment_reports.find_one_and_update(
        saring,
        {"$set": {"status": DITERIMA, "receipt_id": receipt.get("id", ""), "receipt_number": receipt.get("number", ""),
                  "decided_by": p["id"], "decided_by_name": p["name"], "decided_at": now, "updated_at": now,
                  **({"lebih_bayar_titipan": titipan} if titipan else {})},
         "$unset": {"claim": ""},
         "$push": {"status_history": status_history.entry(DITERIMA, user=p["name"], note=note)}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)


async def _selesai_diterima(report_id: str, token: str, receipt: Dict[str, Any],
                            actor: Dict[str, Any], catatan: str = "") -> Dict[str, Any]:
    """Tulisan akhir: `memproses` (klaim milik pemanggil) → `diterima` + kwitansi + riwayat; klaim dicabut."""
    doc = await _tulis_diterima({"id": report_id, "status": MEMPROSES, "claim.token": token}, receipt, actor,
                                catatan=catatan)
    if not doc:
        # Klaim diambil alih proses lain (lewat KLAIM_BASI_MENIT): ia menemukan kwitansi ini lewat rujukan balik dan
        # menyelesaikan laporan — tidak ada kwitansi kedua. Pemanggil ini TIDAK melaporkan sukses dan tidak mengirim
        # notifikasi/jejak (pemenang yang melakukannya): 409 dengan keadaan sebenarnya.
        logger.error("[payment_report] klaim %s atas laporan %s hilang sebelum selesai; kwitansi %s tetap sah",
                     token, report_id, receipt.get("number"))
        cur = await db.payment_reports.find_one({"id": report_id}, {"_id": 0, "status": 1}) or {}
        raise _galat_status(cur.get("status") if cur.get("status") in (DITERIMA, DITOLAK) else MEMPROSES)
    return doc


async def _kembali_menunggu(report_id: str, token: str, actor: Dict[str, Any], exc: BaseException) -> None:
    """Kwitansi gagal → laporan kembali `menunggu` (hanya bila klaim masih milik pemanggil). Tidak pernah melempar: galat
    asli yang diteruskan."""
    pesan = str(getattr(exc, "detail", "") or exc or exc.__class__.__name__)
    if isinstance(getattr(exc, "detail", None), dict):
        pesan = str(exc.detail.get("message") or exc.detail)
    try:
        await db.payment_reports.update_one(
            {"id": report_id, "status": MEMPROSES, "claim.token": token},
            {"$set": {"status": MENUNGGU, "updated_at": now_iso()}, "$unset": {"claim": ""},
             "$push": {"status_history": status_history.entry(MENUNGGU, user=_pelaku(actor)["name"],
                                                              note=f"Terima gagal: {pesan[:300]}")}})
    except Exception as err:  # noqa: BLE001
        logger.error("[payment_report] laporan %s gagal dikembalikan ke menunggu: %s", report_id, err)


async def _lepas(order_id: str, actor: Dict[str, Any]) -> bool:
    """Buka tahan + lepas otomatis untuk jalur pemulihan (kwitansi lama dipakai ulang). Efek samping: tidak melempar."""
    try:
        from services import pay_hold_service as phs
        return await phs.clear_if_paid(order_id, actor, why="lapor bayar diterima")
    except Exception as err:  # noqa: BLE001
        logger.warning("[payment_report] buka tahan %s gagal: %s", order_id, err)
        return False


async def _menunggu_bank(order_id: str) -> bool:
    """§7-5 — dasar `terverifikasi` dan pesanan masih tertahan sesudah kwitansi: menunggu cocok mutasi bank."""
    from services import dispatch_payment_gate as gate
    from services import pay_hold_service as phs
    so = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not so:
        return False
    st = await gate.evaluate(so)
    return st.get("basis") == "terverifikasi" and await phs.blocked(so)


async def _perpanjang_sesudah_putusan(order_id: str, actor: Dict[str, Any], report: Dict[str, Any],
                                      putusan: str) -> str:
    """R18-c — sesudah keputusan tertulis: geser batas pesanan yang sudah lewat (`pay_hold_service.
    perpanjang_sesudah_putusan`). → kalimat tambahan notifikasi putusan ke sales ("" bila tidak digeser). Efek samping:
    tidak melempar (keputusan sudah sah; kegagalan dicatat)."""
    try:
        from services import pay_hold_service as phs
        hasil = await phs.perpanjang_sesudah_putusan(order_id, actor, laporan=report.get("number", ""), putusan=putusan)
    except Exception as err:  # noqa: BLE001
        logger.error("[payment_report] batas pesanan %s sesudah laporan %s %s gagal digeser: %s", order_id,
                     report.get("number"), putusan, err)
        return ""
    if not hasil:
        return ""
    from services import pay_hold_service as phs
    from services.notification_service import _jam_wib
    if hasil["jenis"] == phs.BATAS_BAYAR:
        return (f" Batas bayar diperpanjang sampai {_jam_wib(hasil['sampai'])} — lewat itu tanpa laporan bayar baru, "
                "pesanan kedaluwarsa.")
    return (f" Masa reservasi diperpanjang sampai {_jam_wib(hasil['sampai'])} — pesanan perlu disetujui sebelum itu.")


async def _beritahu_putusan(report: Dict[str, Any], order: Dict[str, Any], jenis: str, title: str, body: str) -> None:
    """Notifikasi ke pelapor + penanggung jawab tagih + co-sales aktif (G2-B 10-DP-02/03, O1-6 —
    `penanggung_tagih.penerima_kabar`; per orang, `create_addressed`). Efek samping: tidak melempar."""
    from services import notification_service as ns
    from services import penanggung_tagih
    # G5-A T2 — laporan titipan (tanpa pesanan): hanya pelapor; tautan ke daftar pelanggan
    tagih = await penanggung_tagih.penerima_kabar_aman(order) if order else []   # G2-fix — satu pintu
    orang = tuple(dict.fromkeys(x for x in (report.get("created_by"), *tagih) if x))
    try:
        await ns.create_addressed(also_users=orang, notif_type=jenis, title=title, body=body, severity="info",
                                  link=(f"/?view=orders&id={order.get('id', '')}" if order else "customers-crm"),
                                  entity_id=report.get("entity_id") or None, ref=report["id"])
    except Exception as err:  # noqa: BLE001
        logger.warning("[payment_report] notifikasi %s laporan %s gagal: %s", jenis, report.get("id"), err)


async def terima(report: Dict[str, Any], order: Dict[str, Any], actor: Dict[str, Any], *,
                 bank_line: Optional[Dict[str, Any]] = None, kelebihan_titipan: bool = False) -> Dict[str, Any]:
    """Finance menerima laporan: kwitansi AR lewat `create_receipt` (pintu kas satu-satunya; pencatat = Finance, jadi
    pagar B3 tidak menghalanginya), tahan bayar dibuka + lepas otomatis (di dalam `create_receipt`, R5), notifikasi.

    → `{report, receipt_number, released, waiting_bank}`. `released` = pesanan dilepas ke gudang oleh Terima ini;
    `waiting_bank` = PT berdasar `terverifikasi` dan pesanan masih tertahan (kwitansi belum cocok mutasi bank).
    Pagar izin/PT/pemilik milik router.

    F1 — `bank_line` = baris mutasi bank yang menjadi bukti laporan ini (jalur B kwitansi otomatis, §5.2-11): lampiran
    tidak wajib, kwitansinya bersumber mutasi (`isi_kwitansi`). Pemanggil yang menautkan mutasi ke kas kwitansinya.
    Pelaku sistem mutasi (`actor.sistem == "mutasi_bank"`) → riwayat laporan "Diterima otomatis dari mutasi bank …".

    G4-B T1 (D2) — `kelebihan_titipan` ("Terima + kelebihan jadi titipan", hanya tanpa `bank_line`): laporan di atas
    sisa tagihan diterima dengan alokasi = sisa (dihitung sebelum klaim) dan kelebihan menjadi titipan pelanggan
    (`isi_kwitansi`); pesanan tanpa sisa → 409 (tidak ada alokasi otomatis ke pesanan lain). Laporan yang tidak melebihi
    sisa = Terima biasa. Jawaban + `lebih_bayar_titipan` (0 bila tidak ada)."""
    from services import ar_receipt_service as ars
    from services.bank_auto_receipt_service import SUMBER
    from services.customer_service import DEAD_STATUSES
    if laporan_titipan(report):
        return await _terima_titipan(report, actor, bank_line=bank_line)
    if report.get("status") in (DITERIMA, DITOLAK):
        raise _galat_status(report.get("status"))
    if report.get("status") == MEMPROSES and str((report.get("claim") or {}).get("at") or "") >= _basi_sebelum():
        raise _galat_status(MEMPROSES)   # klik kedua selagi Terima pertama berjalan: "sedang diproses", bukan sisa Rp 0
    if not _lampiran(report) and not bank_line:
        # keadaan sementara (pelapor bisa melampirkan bukti): kirim ulang kunci sama dijalankan lagi (Minor-3)
        raise HTTPException(status_code=409, detail=PESAN_TANPA_BUKTI, headers=dict(HEADER_ULANG))
    if order.get("status") in DEAD_STATUSES:
        raise HTTPException(status_code=409, detail=PESAN_PESANAN_MATI)
    from services.so_cancel_service import menahan_uang
    if menahan_uang(order):
        # G2-A T4 (10-DP-06, M4) — uang tidak diterima biasa selama pesanan diajukan BATAL; laporan tetap `menunggu`
        # (sebelum klaim, tanpa tulisan) dan bisa diterima/ditolak sesudah permintaannya diputus. G2-fix (I-2) —
        # permintaan tutup sisa tidak menahan uang.
        raise HTTPException(status_code=409, detail=PESAN_DIAJUKAN_BATAL.format(nomor=order.get("number") or ""),
                            headers=dict(HEADER_ULANG))
    kelebihan = 0.0
    kw_awal = await _kwitansi_laporan(report["id"])
    if not kw_awal:   # pemulihan (kwitansi sudah ada) sudah tercatat di sisa tagihan
        nominal = float(report.get("amount") or 0)
        if kelebihan_titipan and not bank_line:
            # G4-B T1 (D2) — sebelum klaim, tanpa tulisan: sisa 0 → 409 (tidak pernah alokasi FIFO ke pesanan lain)
            if sisa_tagihan(order) <= 0.01:
                raise HTTPException(status_code=409, detail=PESAN_LUNAS_TITIPAN)
            kelebihan = lebih_dari_sisa(order, nominal)
        else:
            _periksa_sisa(order, nominal)   # R10-b — sebelum klaim, tanpa tulisan
    # G4-B T2 (D3) — empat mata SESUDAH pemeriksaan tanpa tulisan lain dan SEBELUM klaim: pelapor tidak menerima laporannya
    # sendiri (403), kecuali izin putus sendiri / satu-satunya pemegang izin terima di PT (tercatat di jejak persetujuan).
    # Pelaku sistem mutasi bank (F1) bukan pelapor. Keputusan dua orang = potret saat laporan dibuat.
    # Perbaikan G4 (M-7) — kwitansi laporan ini SUDAH tuntas (Terima sebelumnya oleh pemutus yang lolos D3 mati sebelum
    # laporan ditandai diterima): mengulang Terima hanya menuntaskan keputusan itu memakai kwitansi yang ada (cabang
    # pemulihan `lama` di bawah), bukan keputusan uang baru — D3 tidak diperiksa. Kwitansi setengah jadi / tidak ada →
    # D3 tetap berlaku.
    from services import dual_control
    if not (kw_awal and kw_awal.get("effects_done") is not False):
        await dual_control.tolak_bila_pelaku_sama("lapor_bayar", report, actor, report.get("entity_id") or "",
                                                  nominal=float(report.get("amount") or 0),
                                                  pengaju=[report.get("created_by")],
                                                  dua_orang=dual_control.dua_orang_dari(report.get("kontrol_potret")))
    rep, token = await _klaim(report["id"], actor)
    lama = await _kwitansi_laporan(rep["id"])
    if lama and lama.get("effects_done") is False:
        # Kwitansi setengah jadi (proses lain sedang membuatnya, atau mati di tengah): jangan menerbitkan yang kedua.
        # Laporan tetap `memproses` (klaim ini basi lagi sesudah KLAIM_BASI_MENIT; tidak bisa ditolak).
        raise HTTPException(status_code=409, detail=PESAN_SETENGAH.format(nomor=lama.get("number", "")),
                            headers=dict(HEADER_ULANG))
    released = False
    if lama:
        receipt = lama   # pemulihan: proses sebelumnya mati sesudah kwitansi tuntas
        released = await _lepas(order["id"], actor)
    else:
        try:
            receipt = await ars.create_receipt(isi_kwitansi(rep, order, bank_line, kelebihan=kelebihan), actor)
            released = order["id"] in (receipt.get("released_order_ids") or [])
        except BaseException as exc:
            try:
                tuntas = await _kwitansi_laporan(rep["id"])
            except Exception as err:  # noqa: BLE001 — galat asli yang diteruskan
                logger.error("[payment_report] kwitansi laporan %s tidak bisa diperiksa: %s", rep["id"], err)
                tuntas = None
            if tuntas is None:
                # Kwitansi tidak pernah lahir / sudah dicabut rollback `create_receipt`: laporan kembali `menunggu`.
                await _kembali_menunggu(rep["id"], token, actor, exc)
                if isinstance(exc, DuplicateKeyError):   # R11 — data kembar (indeks unik) → 409 pemandu, bukan 500
                    raise HTTPException(status_code=409, detail=PESAN_KEMBAR, headers=dict(HEADER_ULANG)) from exc
                if isinstance(exc, HTTPException):
                    exc.headers = {**(exc.headers or {}), **HEADER_ULANG}   # laporan bisa diterima lagi: bukan putusan
                raise
            if not (isinstance(exc, Exception) and tuntas.get("effects_done")):
                # Kwitansi laporan ini ADA tetapi belum tuntas (proses lain sedang membuatnya — indeks unik
                # `uq_payment_report` menolak kwitansi kedua — atau rollback gagal), atau penghentian paksa sesudah
                # kwitansi tuntas: laporan TIDAK dikembalikan ke `menunggu` (tidak bisa ditolak / diterima dua kali);
                # tetap `memproses` sampai Terima berikutnya sesudah klaim basi memakai kwitansi itu.
                logger.error("[payment_report] Terima laporan %s terhenti dengan kwitansi %s (tuntas=%s): %s",
                             rep["id"], tuntas.get("number"), tuntas.get("effects_done"), exc)
                if isinstance(exc, Exception) and not tuntas.get("effects_done"):
                    raise HTTPException(status_code=409, detail=PESAN_SETENGAH.format(nomor=tuntas.get("number", "")),
                                        headers=dict(HEADER_ULANG)) from exc
                raise
            # Galat datang SESUDAH kwitansi tuntas (langkah turunan): uangnya sah, laporan diterima dengan kwitansi itu.
            logger.error("[payment_report] galat sesudah kwitansi %s tuntas (laporan %s): %s",
                         tuntas.get("number"), rep["id"], exc)
            receipt = tuntas
            released = await _lepas(order["id"], actor)
    sistem = bool(bank_line) and actor.get("sistem") == SUMBER
    catatan = ""
    if sistem:
        from services.bank_auto_receipt_service import label_mutasi
        catatan = f"Diterima otomatis dari mutasi bank {await label_mutasi(bank_line)}"
    doc = await _selesai_diterima(rep["id"], token, receipt, actor, catatan)
    from core_utils import rupiah
    # R18-c — diterima tetapi pesanan masih kurang (atau belum disetujui) dan batasnya sudah lewat: diberi tenggang
    batas = "" if released else await _perpanjang_sesudah_putusan(order["id"], actor, doc or rep, "diterima")
    titipan = titipan_kwitansi(receipt)
    kabar_titipan = f" Kelebihan {rupiah(titipan)} dicatat sebagai titipan pelanggan." if titipan else ""
    await _beritahu_putusan(doc or rep, order, "lapor_bayar_diterima",
                            f"Lapor bayar diterima — {rep.get('order_number', '')}",
                            f"{rep.get('number', '')} {rupiah(rep.get('amount') or 0)} diterima "
                            f"{'otomatis dari mutasi bank' if sistem else 'Finance'}; kwitansi "
                            f"{receipt.get('number', '')}." + kabar_titipan + batas)
    return {"report": tampil(doc), "receipt_number": receipt.get("number", ""), "released": bool(released),
            "waiting_bank": await _menunggu_bank(order["id"]), "lebih_bayar_titipan": titipan}


def isi_kwitansi_titipan(report: Dict[str, Any], bank_line: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """G5-A T2 — isian `create_receipt` dari laporan titipan: kwitansi `jadikan_titipan` di PT laporan (seluruh uang menjadi
    titipan pelanggan), bertanggal transfer, rekening & cara bayar laporan, bukti = lampiran pertama.

    G5-A R1 (T2 I-2) — `bank_line` (Terima bersama mutasi bank, jalur F1 B): kas = nominal & tanggal & rekening MUTASI
    (tautan cent-tepat), sumber `mutasi_bank` + `bank_line_id` — aturan yang sama dengan `isi_kwitansi`."""
    lampiran = _lampiran(report)
    isi = {
        "customer_id": report.get("customer_id") or "", "entity_id": report.get("entity_id") or "",
        "amount": float(report.get("amount") or 0), "method": report.get("method") or "",
        "account_id": report.get("account_id") or "", "receipt_date": report.get("transfer_date") or "",
        "reference_no": report.get("reference_no") or "",
        "proof_url": f"/api/payment-reports/{report['id']}/attachments/{lampiran[0]['id']}" if lampiran else "",
        "notes": f"Lapor titipan {report.get('number', '')}".strip(), "jadikan_titipan": True,
        "payment_report_id": report["id"], "payment_report_number": report.get("number", ""),
    }
    if bank_line:
        from services.bank_auto_receipt_service import SUMBER
        isi.update({"amount": round(float(bank_line.get("amount") or 0), 2),
                    "account_id": bank_line.get("bank_account_id") or isi["account_id"],
                    "receipt_date": bank_line.get("stmt_date") or isi["receipt_date"],
                    "reference_no": isi["reference_no"] or bank_line.get("ref") or "",
                    "source": SUMBER, "bank_line_id": bank_line["id"]})
    return isi


async def _terima_titipan(report: Dict[str, Any], actor: Dict[str, Any], *,
                         bank_line: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """G5-A T2 — Terima laporan titipan: urutan & penjaga yang SAMA dengan `terima` (status, bukti wajib, empat mata
    `lapor_bayar` dari potret, klaim CAS, kwitansi tunggal lewat rujukan balik `payment_report_id`, gagal tanpa kwitansi →
    kembali `menunggu`), tanpa pesanan: tidak ada sisa tagihan, tahan bayar, atau lepas gudang. G5-A R1 (T2 I-2) —
    `bank_line` = mutasi bank bukti laporan ini (jalur F1 B, `bank_auto_receipt_service.kwitansi_dari_mutasi`): lampiran
    tidak wajib, kwitansinya bersumber mutasi (`isi_kwitansi_titipan`); pemanggil yang menautkan mutasi ke kasnya."""
    from services import ar_receipt_service as ars
    from core_utils import rupiah
    if report.get("status") in (DITERIMA, DITOLAK):
        raise _galat_status(report.get("status"))
    if report.get("status") == MEMPROSES and str((report.get("claim") or {}).get("at") or "") >= _basi_sebelum():
        raise _galat_status(MEMPROSES)
    if not _lampiran(report) and not bank_line:
        raise HTTPException(status_code=409, detail=PESAN_TANPA_BUKTI, headers=dict(HEADER_ULANG))
    kw_awal = await _kwitansi_laporan(report["id"])
    if not bank_line and not kw_awal:
        # G5-A R2 (Q4) — kwitansi dari mutasi yang cocok sudah ada → jangan catat uang yang sama dua kali (sebelum klaim)
        ada = await kwitansi_mutasi_cocok(report.get("customer_id") or "", report.get("entity_id") or "",
                                          report.get("amount"), report.get("transfer_date") or "")
        if ada:
            raise HTTPException(status_code=409, detail=PESAN_MUTASI_SUDAH_TERCATAT.format(nomor=", ".join(ada)))
    from services import dual_control
    # G5 perbaikan akhir (M-1 titipan) — aturan perbaikan G4 M-7 (`terima`, `penilaian_terima`): kwitansi titipan laporan
    # ini SUDAH tuntas (Terima sebelumnya oleh pemutus yang lolos D3 mati sebelum laporan ditandai diterima) → mengulang
    # Terima hanya menuntaskan keputusan itu (cabang `lama` di bawah), D3 tidak diperiksa. Layar & server sejalan.
    if not (kw_awal and kw_awal.get("effects_done") is not False):
        await dual_control.tolak_bila_pelaku_sama("lapor_bayar", report, actor, report.get("entity_id") or "",
                                                  nominal=float(report.get("amount") or 0),
                                                  pengaju=[report.get("created_by")],
                                                  dua_orang=dual_control.dua_orang_dari(report.get("kontrol_potret")))
    rep, token = await _klaim(report["id"], actor)
    lama = await _kwitansi_laporan(rep["id"])
    if lama and lama.get("effects_done") is False:
        raise HTTPException(status_code=409, detail=PESAN_SETENGAH.format(nomor=lama.get("number", "")),
                            headers=dict(HEADER_ULANG))
    if lama:
        receipt = lama
    else:
        try:
            receipt = await ars.create_receipt(isi_kwitansi_titipan(rep, bank_line), actor)
        except BaseException as exc:
            try:   # G5-A R1 (T2 Minor) — sama dengan `terima`: galat pemeriksaan tidak menggantikan galat asli
                tuntas = await _kwitansi_laporan(rep["id"])
            except Exception as err:  # noqa: BLE001 — galat asli yang diteruskan
                logger.error("[payment_report] kwitansi laporan titipan %s tidak bisa diperiksa: %s", rep["id"], err)
                tuntas = None
            if tuntas is None:
                await _kembali_menunggu(rep["id"], token, actor, exc)
                if isinstance(exc, DuplicateKeyError):
                    raise HTTPException(status_code=409, detail=PESAN_KEMBAR, headers=dict(HEADER_ULANG)) from exc
                if isinstance(exc, HTTPException):
                    exc.headers = {**(exc.headers or {}), **HEADER_ULANG}
                raise
            if not (isinstance(exc, Exception) and tuntas.get("effects_done")):
                if isinstance(exc, Exception):
                    raise HTTPException(status_code=409, detail=PESAN_SETENGAH.format(nomor=tuntas.get("number", "")),
                                        headers=dict(HEADER_ULANG)) from exc
                raise
            receipt = tuntas
    doc = await _selesai_diterima(rep["id"], token, receipt, actor)
    await _beritahu_putusan(doc or rep, None, "lapor_bayar_diterima",
                            f"Lapor titipan diterima — {rep.get('customer_name', '')}",
                            f"{rep.get('number', '')} {rupiah(rep.get('amount') or 0)} diterima Finance sebagai titipan "
                            f"pelanggan; kwitansi {receipt.get('number', '')}.")
    return {"report": tampil(doc), "receipt_number": receipt.get("number", ""), "released": False,
            "waiting_bank": False, "lebih_bayar_titipan": 0.0, "titipan": round(float(rep.get("amount") or 0), 2)}


# ── LB-T5 — penyapu batas bayar ──────────────────────────────────────────────────────────────────────────────────────
#: Laporan yang masih menunggu keputusan Finance: `menunggu` dan `memproses` (Terima sedang/pernah berjalan). Keduanya
#: menahan kedaluwarsa pesanannya (Review Focus 3, §7-2).
TERTUNDA = (MENUNGGU, MEMPROSES)
#: Status pesanan mati yang membuat laporan tertunda ditutup penyapu (ketetapan pengendali Tugas 5). `draft` tidak: pesanan
#: yang dikembalikan untuk direvisi bisa hidup lagi.
STATUS_PESANAN_MATI = ("cancelled", "expired", "rejected")
ALASAN_PESANAN_MATI = "Pesanan sudah batal/kedaluwarsa"
SISTEM = {"id": "", "name": "Sistem"}


async def laporan_titipan_tertunda(customer_id: str, entity_id: str, amount: Any, tanggal: str) -> List[str]:
    """Nomor laporan dari `laporan_titipan_cocok` (pesan pagar catat ganda)."""
    return [r["number"] for r in await laporan_titipan_cocok(customer_id, entity_id, amount, tanggal)]


async def laporan_titipan_cocok(customer_id: str, entity_id: str, amount: Any, tanggal: str) -> List[Dict[str, str]]:
    """G5-A R1 (tinjauan T2 I-2, keputusan lead) — nomor Lapor titipan pelanggan itu di PT itu yang masih menunggu
    (`menunggu`/`memproses`) dan mungkin uang yang SAMA: nominal berselisih < `bank.kwitansi_otomatis_selisih_rp`
    (aturan cocok F1, G2-D) dan tanggal transfer dalam `bank.date_window_days` hari dari `tanggal` (tanggal mutasi /
    kwitansi).
    Satu kueri; tanpa tulisan. → `[{id, number}]` (G5-A R2: juga bahan daftar cocok layar kwitansi dari mutasi — aturan
    yang sama, bukan angka tertanam di layar)."""
    from services.bank_auto_receipt_service import selisih_cocok
    from services.nilai_pengaturan import nilai
    if not customer_id or not entity_id:
        return []
    try:
        uang = float(amount or 0)
        hari = date.fromisoformat(tanggal_buku(tanggal or None))
    except (TypeError, ValueError):
        return []
    cocok = await selisih_cocok(entity_id)
    jendela = int(await nilai("bank.date_window_days", entity_id) or 0)
    dari, sampai = (hari - timedelta(days=jendela)).isoformat(), (hari + timedelta(days=jendela)).isoformat()
    out: List[Dict[str, str]] = []
    async for r in db.payment_reports.find(
            {"customer_id": customer_id, "entity_id": entity_id, "jenis": JENIS_TITIPAN,
             "status": {"$in": list(TERTUNDA)}, "transfer_date": {"$gte": dari, "$lte": sampai}},
            {"_id": 0, "number": 1, "id": 1, "amount": 1}):
        if abs(float(r.get("amount") or 0) - uang) < cocok:
            out.append({"id": r["id"], "number": r.get("number") or r["id"]})
    return out


async def kwitansi_mutasi_cocok(customer_id: str, entity_id: str, amount: Any, tanggal: str) -> List[str]:
    """G5-A R2 (Q4) — nomor kwitansi hidup pelanggan itu di PT itu yang LAHIR dari mutasi bank (`source = mutasi_bank`,
    bukan kwitansi laporan) dan mungkin uang yang sama dengan laporan titipan: aturan cocok yang sama dengan
    `laporan_titipan_tertunda` (nominal < `bank.kwitansi_otomatis_selisih_rp`, tanggal dalam `bank.date_window_days`)."""
    from services.bank_auto_receipt_service import SUMBER, selisih_cocok
    from services.nilai_pengaturan import nilai
    if not customer_id or not entity_id:
        return []
    try:
        uang = float(amount or 0)
        hari = date.fromisoformat(tanggal_buku(tanggal or None))
    except (TypeError, ValueError):
        return []
    cocok = await selisih_cocok(entity_id)
    jendela = int(await nilai("bank.date_window_days", entity_id) or 0)
    dari, sampai = (hari - timedelta(days=jendela)).isoformat(), (hari + timedelta(days=jendela)).isoformat()
    out: List[str] = []
    async for r in db.ar_receipts.find(
            {"customer_id": customer_id, "entity_id": entity_id, "status": "posted", "source": SUMBER,
             "payment_report_id": {"$in": [None, ""]}},
            {"_id": 0, "id": 1, "number": 1, "amount": 1, "receipt_date": 1}):
        tgl = str(r.get("receipt_date") or "")[:10]
        if dari <= tgl <= sampai and abs(float(r.get("amount") or 0) - uang) < cocok:
            out.append(r.get("number") or r["id"])
    return out


async def laporan_tertunda(order_ids: List[str]) -> Dict[str, List[str]]:
    """id pesanan → nomor laporan bayarnya yang `menunggu`/`memproses` (hanya pesanan yang punya). Satu kueri."""
    ids = [i for i in dict.fromkeys(order_ids or []) if i]
    out: Dict[str, List[str]] = {}
    if not ids:
        return out
    async for r in db.payment_reports.find({"order_id": {"$in": ids}, "status": {"$in": list(TERTUNDA)}},
                                           {"_id": 0, "order_id": 1, "number": 1}):
        out.setdefault(r["order_id"], []).append(r.get("number") or "")
    return out


async def _selesaikan_berkwitansi(cas: Dict[str, Any], rep: Dict[str, Any], order: Dict[str, Any],
                                 kw: Dict[str, Any]) -> bool:
    """R13 (Minor-1) — laporan tertunda di pesanan mati yang kwitansinya sudah tuntas → `diterima` dengan kwitansi itu
    (CAS `cas`), jejak audit `payment_report_accepted` (aktor `system`), pelapor + sales pemilik diberi tahu. → benar bila
    ditulis panggilan ini."""
    doc = await _tulis_diterima(cas, kw, SISTEM, catatan="diselesaikan otomatis, pesanan sudah batal/kedaluwarsa")
    if not doc:
        return False
    from dependencies import audit
    await audit("system", "payment_report_accepted", "payment_report", rep["id"],
                {"number": rep.get("number", ""), "order_id": order["id"], "receipt_number": kw.get("number", ""),
                 "order_status": order.get("status"), "from_status": rep["status"], "auto": True})
    from core_utils import rupiah
    await _beritahu_putusan(doc, order, "lapor_bayar_diterima",
                            f"Lapor bayar diterima — {doc.get('order_number', '')}",
                            f"{doc.get('number', '')} {rupiah(doc.get('amount') or 0)} tercatat dengan kwitansi "
                            f"{kw.get('number', '')}. Pesanan sudah batal/kedaluwarsa — uang yang masuk diurus Finance "
                            "(titipan pelanggan).")
    return True


async def tutup_laporan_pesanan_mati() -> int:
    """LB-T5 — laporan `menunggu` (atau `memproses` yang klaimnya basi, > KLAIM_BASI_MENIT) milik pesanan yang sudah
    batal/kedaluwarsa/ditolak tidak boleh menunggu selamanya di antrean Finance (Terima menolaknya dengan 409 pemandu,
    Tolak menolak laporan berkwitansi). Penyapu menutupnya lewat CAS pada status (+ klaim basi yang sama) + riwayat status
    + jejak audit, lalu pelapor dan sales pemilik diberi tahu:

    * tanpa kwitansi → `ditolak` beralasan `ALASAN_PESANAN_MATI` (`lapor_bayar_ditolak`);
    * R13 (Minor-1) — kwitansi laporan ini sudah TUNTAS (`effects_done`, uangnya sah — Terima mati sesudah kwitansi) →
      `diterima` dengan kwitansi itu (tulisan yang sama dengan Terima, `_tulis_diterima`; `lapor_bayar_diterima`), tidak
      ada kwitansi kedua;
    * kwitansi setengah jadi → dibiarkan `memproses` + log (laporan berkwitansi tidak pernah ditolak, Minor-1 Tugas 4).

    `memproses` yang masih baru dibiarkan (pemeriksaan pesanan mati milik Terima sendiri). Aman diulang. → jumlah laporan
    yang ditutup (ditolak + diterima)."""
    basi = _basi_sebelum()
    # G5-A R1 (T2 Minor) — laporan titipan (tanpa pesanan) tidak pernah ditutup penyapu ini: tidak dimuat (dulu memakan
    # jatah 500 baris sehingga laporan pesanan mati di belakangnya tidak tersapu).
    rows = await db.payment_reports.find(
        {"$or": [{"status": MENUNGGU}, {"status": MEMPROSES, "claim.at": {"$lt": basi}}],
         "jenis": {"$ne": JENIS_TITIPAN}}, {"_id": 0}).to_list(500)
    if not rows:
        return 0
    mati = {o["id"]: o async for o in db.sales_orders.find(
        {"id": {"$in": list({r.get("order_id") for r in rows if r.get("order_id")})},
         "status": {"$in": list(STATUS_PESANAN_MATI)}}, {"_id": 0})}
    ditutup = 0
    for rep in rows:
        order = mati.get(rep.get("order_id"))
        if not order:
            continue
        cas: Dict[str, Any] = {"id": rep["id"], "status": rep["status"]}
        if rep["status"] == MEMPROSES:   # klaim yang SAMA dan masih basi (tidak menyalip Terima yang baru mengklaim)
            cas.update({"claim.token": (rep.get("claim") or {}).get("token"), "claim.at": {"$lt": basi}})
        kw = await _kwitansi_laporan(rep["id"])
        if kw:
            if kw.get("effects_done") is not True:
                logger.warning("[payment_report] laporan %s (pesanan mati %s) punya kwitansi setengah jadi %s — dibiarkan",
                               rep.get("number"), order.get("number"), kw.get("number"))
                continue
            if await _selesaikan_berkwitansi(cas, rep, order, kw):
                ditutup += 1
            continue
        now = now_iso()
        doc = await db.payment_reports.find_one_and_update(
            cas,
            {"$set": {"status": DITOLAK, "reason": ALASAN_PESANAN_MATI, "decided_by": SISTEM["id"],
                      "decided_by_name": SISTEM["name"], "decided_at": now, "updated_at": now},
             "$unset": {"claim": ""},
             "$push": {"status_history": status_history.entry(DITOLAK, user=SISTEM["name"],
                                                              note=ALASAN_PESANAN_MATI)}},
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
        if not doc:
            continue   # diputus/diklaim proses lain lebih dulu
        ditutup += 1
        from dependencies import audit
        await audit("system", "payment_report_rejected", "payment_report", rep["id"],
                    {"number": rep.get("number", ""), "order_id": order["id"], "reason": ALASAN_PESANAN_MATI,
                     "order_status": order.get("status"), "from_status": rep["status"]})
        from core_utils import rupiah
        await _beritahu_putusan(doc, order, "lapor_bayar_ditolak",
                                f"Lapor bayar ditutup — {doc.get('order_number', '')}",
                                f"{doc.get('number', '')} {rupiah(doc.get('amount') or 0)} ditutup otomatis: "
                                f"{ALASAN_PESANAN_MATI}. Bila pelanggan sudah mentransfer, serahkan ke Finance untuk "
                                "dicatat sebagai titipan atau dikembalikan.")
    return ditutup


async def tolak(report: Dict[str, Any], order: Optional[Dict[str, Any]], reason: str,
                actor: Dict[str, Any]) -> Dict[str, Any]:
    """Finance menolak laporan (alasan ≥ 5 huruf): CAS `menunggu` → `ditolak`, tanpa uang. Pesanan mati boleh ditolak.
    Sales diberi tahu alasannya (dan batas bayar barunya, R18-c) dan boleh melapor ulang.

    R18-b — laporan `memproses` yang klaimnya BASI (`klaim_basi`, pekerja mati di tengah Terima) juga bisa ditolak bila
    belum berkwitansi: CAS pada klaim basi yang SAMA (`claim.at` < batas — Terima yang baru saja mengambil alih memperbarui
    `claim.at`, jadi tolak kalah dan menjawab "sedang diproses"); klaim dicabut, riwayat mencatat klaim yang diambil alih.
    `memproses` baru (pekerja hidup) tetap 409 sementara."""
    from services.nilai_pengaturan import nilai
    n = int(await nilai("payment.alasan_min_huruf", report.get("entity_id") or ""))   # G1-A (10-CC-03)
    alasan = str(reason or "").strip()
    if len(alasan) < n:
        raise HTTPException(status_code=400, detail=PESAN_ALASAN.format(n=n))
    alasan = alasan[:500]
    kw = await _kwitansi_laporan(report["id"])
    if kw:   # Minor-1 — uang laporan ini sudah dibukukan: tolak tidak boleh membuka jalan ke kwitansi kedua
        raise HTTPException(status_code=409, detail=PESAN_SUDAH_BERKWITANSI.format(nomor=kw.get("number", "")))
    p = _pelaku(actor)
    now = now_iso()
    catatan = alasan
    if klaim_basi(report):
        klaim = report.get("claim") or {}
        from services.notification_service import _jam_wib
        catatan = (f"{alasan} (Terima {klaim.get('by_name') or 'sebelumnya'} macet di status memproses sejak "
                   f"{_jam_wib(klaim.get('at')) or klaim.get('at')}; klaimnya diambil alih)")
    doc = await db.payment_reports.find_one_and_update(
        {"id": report["id"], "$or": [{"status": MENUNGGU},
                                     {"status": MEMPROSES, "claim.at": {"$lt": _basi_sebelum()}}]},
        {"$set": {"status": DITOLAK, "reason": alasan, "decided_by": p["id"], "decided_by_name": p["name"],
                  "decided_at": now, "updated_at": now},
         "$unset": {"claim": ""},
         "$push": {"status_history": status_history.entry(DITOLAK, user=p["name"], note=catatan)}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not doc:
        cur = await db.payment_reports.find_one({"id": report["id"]}, {"_id": 0, "status": 1}) or {}
        raise _galat_status(cur.get("status"))
    from core_utils import rupiah
    if laporan_titipan(doc) or not order:   # G5-A T2 — laporan titipan: tanpa batas pesanan
        await _beritahu_putusan(doc, None, "lapor_bayar_ditolak",
                                f"Lapor titipan ditolak — {doc.get('customer_name', '')}",
                                f"{doc.get('number', '')} {rupiah(doc.get('amount') or 0)} ditolak Finance: {alasan}. "
                                "Periksa lalu lapor ulang bila perlu.")
        return tampil(doc)
    batas = await _perpanjang_sesudah_putusan(order["id"], actor, doc, "ditolak")
    await _beritahu_putusan(doc, order, "lapor_bayar_ditolak",
                            f"Lapor bayar ditolak — {doc.get('order_number', '')}",
                            f"{doc.get('number', '')} {rupiah(doc.get('amount') or 0)} ditolak Finance: {alasan}. "
                            "Periksa lalu lapor ulang bila perlu." + batas)
    return tampil(doc)
