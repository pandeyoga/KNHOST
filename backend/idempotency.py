"""Idempotency-Key — aksi gudang dari HP (juga saat sinkron ulang dari antrean offline).

Kunci sama → balasan PERTAMA dikembalikan apa adanya (kode + body), efek samping tidak diulang.
Hanya aktif bila klien mengirim header `Idempotency-Key` pada POST. Kunci diikat ke metode+path+
user_id sesi sah+entitas; payload berbeda dengan kunci sama → 409 (GN-01). Rekaman kedaluwarsa 7 hari.
"""
import hashlib
import itertools
import json
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from db import db
from core_utils import now_iso
from services.mungkin_kembar import PERTANYAAN

logger = logging.getLogger(__name__)

HEADER = "idempotency-key"
# PK-12 — jawaban 4xx yang menandai keadaan SEMENTARA ("dokumen tercatat, jurnal gagal — kirim ulang"; "berubah saat
# diproses") membawa header ini dan TIDAK disimpan, supaya kirim ulang dengan kunci sama benar-benar dijalankan lagi.
RETRY_HEADER = "x-idempotency-retry"
TTL_DAYS = 7
# G1-F (UANG-02) — "sedang diproses permintaan lain" (`atomic_claim.claim`) juga keadaan sementara: jangan jadi jawaban final.
# G7-T — "proses ini sudah diteruskan proses lain" juga: jawaban pastinya ada di kiriman ulangnya.
# PP-15 — "tagihan ekspedisi sedang dibuat, tunggu sebentar" (`ongkir_service`) juga: sesudah tandanya gugur, kunci yang sama harus bisa berhasil.
KODE_SEMENTARA = frozenset({"SAGA_IN_PROGRESS", "PROSES_DITERUSKAN", "SEDANG_DIBUAT"})
# G1-F (UANG-02) — permintaan yang belum selesai selama ini dianggap terputus (proses mati di tengah). Kirim ulang pertama
# diminta memeriksa datanya dulu, kirim ulang berikutnya dijalankan. Tanpa ini kuncinya terkunci sampai 7 hari.
PUTUS_MENIT = 10
# G1-F (tinjauan P1) — dikirim antrean HP yang mengirim sendiri. Dokumen lamanya sudah batal → jangan dicatat ulang diam-diam.
AUTO_HEADER = "x-idempotency-auto"
# G7-T2 — umur kiriman antrean itu dalam detik, dihitung HP dari jamnya sendiri: jam HP yang salah tidak berpengaruh.
UMUR_HEADER = "x-antre-detik"
IDEMPOTENT_PREFIXES = ("/api/inbound/", "/api/outbound/", "/api/wms/tasks/",
                       "/api/rfid/lookup", "/api/rfid/roll-scans", "/api/rfid/print-jobs",
                       "/api/transfers",   # PINDAH-1 — ajukan, terima, dan kirim pindah gudang dikirim ulang = satu tulisan
                       "/api/inspections",   # G3-C — hasil periksa roll, SPK, dan keputusan dari HP: kirim ulang = satu tulisan
                       # G6-D — rencana kunjungan, tindak lanjut, dan prospek dari HP: kirim ulang sesudah sinyal kembali = satu tulisan.
                       "/api/hr/visits", "/api/visit-plans", "/api/follow-ups", "/api/crm/leads", "/api/sales-orders", "/api/price-approvals",
                       "/api/amendments",   # G6-B — putusan & bukti permintaan perubahan: kirim ulang = satu tulisan
                       "/api/ar-receipts", "/api/sales-returns", "/api/special-orders",
                       "/api/marketing/campaigns/", "/api/goods-receipts/",
                       # PK-05 (SL-02) — bayar hutang: kirim ulang tidak boleh menggandakan kas keluar.
                       "/api/vendor-bills/", "/api/contra-bons/", "/api/ap-payments/",
                       # PK-06 — antar-PT: konfirmasi/pelunasan yang dikirim ulang tidak boleh ganda.
                       "/api/interco/",
                       # PK-12 (UX-01, UX-02, GL-08, FY-18) — semua form uang: klik ganda / kirim ulang = satu dokumen.
                       "/api/gl/", "/api/cash-transactions", "/api/vendor-bills", "/api/contra-bons",
                       "/api/landed-costs",   # PP-15 (PG-820) — biaya masuk: klik ganda = satu voucher, satu pembayaran
                       "/api/expense-bills",   # G4-C (VB-2) — tagihan biaya: kirim ulang = satu draf / satu jurnal
                       # G6-A (VB-3) — templat berulang: kirim ulang = satu templat (bukan dua draf tiap bulan).
                       "/api/recurring-bills", "/api/recurring-journals",
                       # G5-B — uang muka pemasok: buat/ajukan/putus/bayar/kembali/hangus dikirim ulang = satu tulisan.
                       "/api/supplier-prepayments", "/api/pembatalan/", "/api/cash-counts/", "/api/cash-advances/",
                       "/api/fixed-assets", "/api/cash-advances", "/api/cash-advance-settlements",
                       "/api/payment-plans", "/api/penalties", "/api/payment-variances", "/api/finance-cases",
                       "/api/tax/pph-records", "/api/input-tax-invoices", "/api/tax-invoices",
                       "/api/bank-reconciliation/lines/",
                       # PM-T1 — rekening kas/bank dan putusan perubahannya: kirim ulang = satu rekening / satu putusan.
                       "/api/bank-accounts", "/api/bank-account-changes",
                       # CR-T1 — putusan/pembatalan pengajuan perubahan kredit.
                       "/api/credit-profile-requests",
                       # PK-28 — kliring GR/IR menerbitkan jurnal: kirim ulang = satu kliring.
                       "/api/finance/gr-ir",
                       # PK-22 — posting/anulir/bayar gaji dan setoran kewajiban: kirim ulang = satu jurnal/kas.
                       "/api/hr/payroll/",
                       # AG-T3 — pintu yang dipanggil kartu tindakan asisten (kunci = id kartu): kirim ulang = satu
                       # tulisan. Hanya berlaku bila klien mengirim kunci; layar yang ada tidak mengirimnya. Tindak
                       # lanjut penagihan (`/api/customers/{id}/followups`) lewat pola di bawah, bukan awalan
                       # `/api/customers/` yang luas (CR-T1 menjaga `/api/customers/{id}` tetap di luar).
                       "/api/bank-reconciliation/", "/api/finance/posting-failures/",
                       "/api/collection-reminders", "/api/purchase-orders",
                       # PP-07 — permintaan beli (juga jadi PO), permintaan harga dan pemenangnya, pemasok, dan biaya masuk: tekan lagi sesudah
                       # jaringan putus = dokumen yang sama.
                       "/api/purchase-requisitions", "/api/rfqs", "/api/suppliers", "/api/landed-costs",
                       # PY-T2 — sahkan/tolak riwayat kompensasi & penugasan PT (sahkan bisa menerbitkan masukan rapel).
                       "/api/hr/compensation/", "/api/hr/assignments/",
                       # PM-T4 — setoran titipan tunai sales: ajukan/terima/tolak/batal dikirim ulang = satu tulisan.
                       "/api/cash-deposits",
                       # Kas & Bank 3 (C3) — opname kas: hitung / setujui / tolak / batal dikirim ulang = satu tulisan
                       # (kas penyesuaian juga ber-id tetap dari rujukan opname dan diklaim per status).
                       "/api/cash-counts",
                       # Kas & Bank 3 (C2, tinjauan akhir Minor 4) — isi ulang dana tetap kas kecil: kirim ulang sesudah
                       # jawaban hilang = jawaban pertama diputar (bukan 400 "tidak perlu diisi ulang").
                       "/api/kas-kecil/",
                       # G1-F (UANG-01) — saldo kredit pelanggan: pakai / sesuaikan / batalkan dikirim ulang = satu baris
                       # (id penyesuaian juga turunan kunci).
                       "/api/store-credit",
                       # CR-T3 — putusan izin kredit dikirim ulang = satu putusan.
                       "/api/credit-overrides",
                       # KM-T3 (N4) — Meja Insentif: buat lembar, ubah baris, ajukan, sahkan dikirim ulang = satu tulisan.
                       "/api/incentive/",
                       # LB-T3 — lapor bayar CBD & DP: unggah bukti / keputusan terima-tolak dikirim ulang = satu tulisan.
                       "/api/payment-reports",
                       # Kas & Bank 1 (Tugas 4) — Pindah Dana: buat/terima/setujui/batal dikirim ulang = satu dokumen,
                       # kas tidak ganda (layanan juga mengklaim per status).
                       "/api/fund-transfers",
                       # Kas & Bank 2 (C6) — putusan pengajuan kas keluar manual (setujui/tolak/batal) dikirim ulang =
                       # satu putusan, kas tidak ganda (layanan juga mengklaim per status). Pengajuannya sendiri lahir
                       # di `/api/cash-transactions` (202 tidak disimpan: kunci yang sama dijawab layanan, lihat
                       # `cash_out_request_service.jawab_diajukan`).
                       "/api/cash-out-requests",
                       # G1-B (TAX-S) — setor pajak: buat draf / posting / batal dikirim ulang = satu dokumen, satu kas,
                       # satu jurnal (layanan juga mengklaim per status; id draf turunan kunci).
                       "/api/tax/remittances",
                       # G5-C (BK-1) — bukti kas BKK/BKM: buat (per transaksi / gabung / dari mutasi) & batal dikirim
                       # ulang = satu bukti (id tetap dari kas / kunci; kas diklaim bersyarat).
                       "/api/bukti-kas",
                       "/api/bs/",   # BSK — terima karung / jenis BS: kirim ulang = satu set karung
                       # ADAPTASI P1a — Barang Masuk Manual: buat draf / posting / batal dikirim ulang = satu tulisan
                       # (posting juga CAS draf → posting: kirim ulang tanpa kunci → 409, roll tidak ganda).
                       "/api/inventory/manual-receipts",
                       # ADAPTASI P1b — Barang Keluar Manual: buat draf / posting / batal dikirim ulang = satu tulisan.
                       "/api/inventory/manual-issues",
                       # GUDANG-1 — isian harga pokok roll dan pembatalannya dikirim ulang = satu isian, satu jurnal (layanan
                       # juga memakai id tetap dari kunci kirimnya).
                       "/api/finance/harga-pokok",
                       # G3-A — retur ke pemasok dan SPK QC (4-point, cek acak) yang dibuat satu kali untuk beberapa PT:
                       # kirim ulang = dokumen yang sama, bukan satu set lagi.
                       "/api/purchase-returns", "/api/inspections/qc-4point", "/api/inspections/random-check")
#: CR-T1 — jalur ber-id di tengah yang tidak bisa dinyatakan sebagai awalan (`/api/customers/{id}/credit-profile-requests`:
#: mengajukan perubahan kredit). Dicocokkan penuh terhadap jalur permintaan.
IDEMPOTENT_PATTERNS = (re.compile(r"^/api/customers/[^/]+/credit-profile-requests/?$"),
                       # AG-T3 — tindak lanjut penagihan / janji bayar dari kartu tindakan asisten
                       re.compile(r"^/api/customers/[^/]+/followups/?$"),
                       # PY-T2 — usulan riwayat kompensasi / penugasan PT karyawan: kirim ulang = satu baris usulan
                       re.compile(r"^/api/hr/employees/[^/]+/(compensation|assignments)/?$"),
                       # CR-T3 — pengajuan izin kredit: klik ganda = satu izin
                       re.compile(r"^/api/customers/[^/]+/credit-override/?$"),
                       # G5-A T2 — "Lapor titipan" (laporan bayar tanpa pesanan): klik ganda = satu laporan
                       re.compile(r"^/api/customers/[^/]+/payment-reports/?$"),
                       # MEJA-PERAN — keputusan pemenuhan bisa membuat transaksi antar-PT dan PR: kirim ulang = jawaban pertama. Yang dikirim
                       # sesudah jawabannya tiba ditolak lewat angka yang dilihat penyusunnya (`fulfillment_plan_service`).
                       re.compile(r"^/api/sales-admin/orders/[^/]+/fulfillment-plan/?$"),
                       # G6-B (MK-2) — cocokkan / ajukan / putuskan selisih faktur jasa makloon: kirim ulang = satu tulisan
                       re.compile(r"^/api/makloon-orders/[^/]+/steps/\d+/service-invoice(/(approve|reject))?/?$"))


def is_idempotent_path(path: str) -> bool:
    return path.startswith(IDEMPOTENT_PREFIXES) or any(p.match(path) for p in IDEMPOTENT_PATTERNS)


async def _session_user_id(request: Request) -> str:
    """GN-01 — identitas stabil dari sesi SAH (cookie `session_token` / Bearer), bukan potongan token."""
    from dependencies import extract_token, _as_utc
    token = extract_token(request)
    if not token:
        return ""
    sess = await db.sessions.find_one({"token": token}, {"_id": 0, "user_id": 1, "expires_at": 1})
    if not sess:
        return ""
    exp = _as_utc(sess.get("expires_at"))
    if exp is not None and exp <= datetime.now(timezone.utc):
        return ""
    return sess.get("user_id") or ""


def _sementara(code: str, message: str) -> JSONResponse:
    """409 yang BUKAN keputusan: layar menahan kuncinya dan mencoba lagi (`frontend/src/utils/intentKeys.js`)."""
    return JSONResponse(status_code=409, content={"detail": {"code": code, "message": message}},
                        headers={RETRY_HEADER: "true", "Retry-After": "2"})


async def _ambil_alih(doc_id: str, jalan: str, now: datetime) -> str:
    """Kunci yang belum selesai: "jalan" (masih diproses) · "putus" (baru ditandai terputus) · "ambil" (boleh dijalankan
    ulang; tepat satu pemanggil). Semua perpindahan bersyarat keadaan lama."""
    batas = now + timedelta(days=TTL_DAYS) - timedelta(minutes=PUTUS_MENIT)
    if await db.idempotency_keys.find_one_and_update(
            {"_id": doc_id, "status": "stale"},
            {"$set": {"status": "in_progress", "jalan": jalan, "created_at": now_iso(),
                      "expires_at": now + timedelta(days=TTL_DAYS)}}):
        return "ambil"
    if await db.idempotency_keys.find_one_and_update(
            {"_id": doc_id, "status": "in_progress", "expires_at": {"$lte": batas}},
            {"$set": {"status": "stale", "stale_at": now_iso()}}):
        return "putus"
    return "jalan"


async def _keterangan(rekaman: Dict[str, Any], path: str, kunci: str) -> Dict[str, Any]:
    """Dokumen di balik jawaban yang diputar ulang. Gagal membacanya tidak boleh menggagalkan putar ulang."""
    if not 200 <= int(rekaman.get("code") or 0) < 300:
        return {}
    try:
        from services import idempotency_doc
        return await idempotency_doc.keterangan(rekaman.get("body"), path, kunci, rekaman.get("done_at") or "")
    except Exception as exc:  # noqa: BLE001
        logger.warning("[idempotency] keterangan dokumen putar ulang gagal dibaca: %s", exc)
        return {}


def _putar(rekaman: Dict[str, Any], ket: Dict[str, Any]) -> JSONResponse:
    from services.idempotency_doc import header
    return JSONResponse(status_code=rekaman["code"], content=rekaman["body"],
                        headers={"X-Idempotent-Replay": "true", **header(ket)})


def kunci_berikut(kunci: str, ke: int) -> str:
    """Kunci pengganti sesudah dokumen dari kunci lama batal. Tetap (bukan acak): kirim ulang berikutnya menemukan
    rekaman yang sama, dan layanan yang menurunkan id dokumen dari kunci mendapat id baru."""
    return f"{kunci[:100]}~{ke}"


def _kode(parsed: Any) -> str:
    d = parsed.get("detail") if isinstance(parsed, dict) else None
    return str(d.get("code") or "") if isinstance(d, dict) else ""


def dibuat_pada(request: Request) -> Optional[str]:
    """G7-T2 — saat isian ini dibuat orangnya, menurut jam server (ISO, sebanding dengan `now_iso()`): kiriman langsung =
    sekarang, kiriman antrean HP = sekarang dikurangi umurnya. `None` = dari antrean tetapi umurnya tidak diketahui."""
    if (request.headers.get(AUTO_HEADER) or "").lower() != "true":
        return now_iso()
    try:
        umur = timedelta(seconds=float(request.headers.get(UMUR_HEADER) or "x"))
        return (datetime.now(timezone.utc) - umur).isoformat() if umur >= timedelta(0) else None
    except (ValueError, OverflowError):
        return None


class IdempotencyMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        key = request.headers.get(HEADER, "").strip()
        if not key or request.method not in ("POST", "PUT", "PATCH", "DELETE") \
                or not is_idempotent_path(request.url.path):
            return await call_next(request)
        user_id = await _session_user_id(request)
        if not user_id:
            # GN-01 — tanpa sesi sah tidak ada lookup/replay; endpoint yang menolak (401)
            return await call_next(request)
        entity = (request.headers.get("X-Entity-Id") or "").strip()
        body_bytes = await request.body()
        ctype = request.headers.get("content-type", "")
        if ctype.lower().startswith("multipart/form-data") and "boundary=" in ctype:
            # LB-T3 — klien (axios/httpx) membuat batas multipart BARU tiap kirim, jadi kirim ulang unggahan yang sama
            # berisi beda byte. Batas dibuang dari sidik supaya kirim ulang = isi sama = jawaban diputar, bukan 409.
            batas = ctype.split("boundary=", 1)[1].split(";", 1)[0].strip().strip('"')
            if batas:
                body_bytes = body_bytes.replace(batas.encode(), b"")
        payload_hash = hashlib.sha256(
            request.url.query.encode() + b"\n" + body_bytes).hexdigest()
        now = datetime.now(timezone.utc)
        jalan = uuid.uuid4().hex   # tanda jalannya permintaan ini: yang terlambat selesai tidak menimpa pengambil alih
        kunci = key
        for ke in itertools.count(1):
            doc_id = f"{kunci}|{request.method}|{request.url.path}|{user_id}|{entity}"
            try:
                await db.idempotency_keys.insert_one({
                    "_id": doc_id, "key": kunci, "path": request.url.path, "status": "in_progress", "jalan": jalan,
                    "user_id": user_id, "entity": entity, "payload_hash": payload_hash,
                    "created_at": now_iso(), "expires_at": now + timedelta(days=TTL_DAYS)})
                break
            except Exception:
                existing = await db.idempotency_keys.find_one({"_id": doc_id})
                if existing and existing.get("payload_hash") not in (None, payload_hash):
                    return JSONResponse(status_code=409, content={"detail": {
                        "code": "IDEMPOTENCY_KEY_REUSED",
                        "message": "Pengiriman sebelumnya memakai isian yang berbeda. Periksa dulu apakah datanya sudah "
                                   "tercatat, lalu kirim lagi."}})
                if existing and existing.get("status") == "done":
                    ket = await _keterangan(existing, request.url.path, kunci)
                    if not (ket.get("batal") and request.method == "POST"):
                        return _putar(existing, ket)
                    # Dokumen lamanya sudah batal: jawaban "berhasil" yang lama tidak berlaku lagi → kiriman baru.
                    if (request.headers.get(AUTO_HEADER) or "").lower() == "true":
                        return JSONResponse(status_code=409, content={"detail": {
                            "code": "IDEMPOTENT_DOC_CANCELLED",
                            "message": f"Data ini sudah pernah tercatat sebagai {ket.get('number') or 'dokumen'} lalu "
                                       "dibatalkan. Kirim lagi hanya bila memang perlu dicatat ulang."}})
                    kunci = kunci_berikut(key, ke)
                    continue
                keadaan = await _ambil_alih(doc_id, jalan, now) if existing else "jalan"
                if keadaan == "ambil":
                    break
                if keadaan == "putus":
                    return _sementara("IDEMPOTENT_STALE", "Pengiriman sebelumnya terputus di tengah jalan. Periksa dulu "
                                      "apakah datanya sudah tercatat. Kalau belum, kirim sekali lagi.")
                return _sementara("IDEMPOTENT_IN_PROGRESS", "Pengiriman sebelumnya masih diproses. Tunggu sebentar lalu "
                                  "coba lagi — tidak akan tercatat dua kali.")
        if kunci != key:   # rute dan layanannya memakai kunci pengganti, bukan kunci dokumen yang sudah batal
            request.scope["headers"] = [(n, kunci.encode() if n.lower() == HEADER.encode() else v)
                                        for n, v in request.scope["headers"]]
        milik = {"_id": doc_id, "jalan": jalan}
        from services.niat import KUNCI_KIRIM
        KUNCI_KIRIM.set({"kunci": doc_id, "ke": {}})   # G7-T — niat dokumen baru menyimpan kunci ini: kirim ulang meneruskan dokumen pertama
        try:
            response = await call_next(request)
        except Exception:
            await db.idempotency_keys.delete_one(milik)
            raise
        body = b""
        async for chunk in response.body_iterator:
            body += chunk
        parsed: Any = None
        try:
            parsed = json.loads(body.decode() or "null")
        except Exception:
            parsed = None
        retry = (response.headers.get(RETRY_HEADER) or "").lower() == "true" or _kode(parsed) in KODE_SEMENTARA
        # PP-15 — "mungkin sudah dicatat" adalah pertanyaan, bukan jawaban akhir: kunci yang sama dikirim lagi sesudah orangnya menjawab.
        if parsed is not None and response.status_code < 500 and not retry and _kode(parsed) not in PERTANYAAN:
            await db.idempotency_keys.update_one(milik, {"$set": {
                "status": "done", "code": response.status_code, "body": parsed, "done_at": now_iso()}})
        else:
            await db.idempotency_keys.delete_one(milik)   # 5xx/non-JSON/sementara: biarkan klien coba lagi
        headers: Dict[str, str] = {k: v for k, v in response.headers.items() if k.lower() != "content-length"}
        if retry:
            headers[RETRY_HEADER] = "true"   # layar menahan kuncinya (lihat `belumPasti` di intentKeys.js)
        return Response(content=body, status_code=response.status_code, headers=headers,
                        media_type=response.media_type)


async def ensure_indexes() -> None:
    await db.idempotency_keys.create_index("expires_at", expireAfterSeconds=0)


# GRG (spec §7.4) — kirim bahan dari daftar kirim makloon: klik ganda / kirim ulang = satu kiriman (jalur ber-id di
# tengah, jadi pola, bukan awalan). `is_idempotent_path` membaca `IDEMPOTENT_PATTERNS` saat jalan.
# G7-T3 — bahan kembali dan susut di mitra: kirim ulang tidak memotong roll yang sama dua kali.
IDEMPOTENT_PATTERNS += (re.compile(r"^/api/makloon-orders/[^/]+/steps/\d+/(issue-plan/issue|return-material|material-loss)/?$"),)
