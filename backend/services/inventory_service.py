"""Inventory service: reservation expiry projections & document rendering.

Alokasi/reservasi stok kini SEPENUHNYA berbasis roll (roll-as-SSOT, KN_15) —
lihat services/roll_service.py. Fungsi lama berbasis $inc balance (allocate_stock/
atomic_reserve/rollback_reservations) telah DIHAPUS (D4) karena melanggar SSOT.
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, Optional
from fastapi import HTTPException
from db import db
from core_utils import now_iso, rupiah
from services.book_date import hari_ini

logger = logging.getLogger(__name__)


async def product_summary(product_id: str) -> Dict[str, float]:
    balances = await db.inventory_balances.find({"product_id": product_id}, {"_id": 0}).to_list(100)
    return {
        "on_hand_qty": sum(float(b.get("on_hand_qty", 0)) for b in balances),
        "reserved_qty": sum(float(b.get("reserved_qty", 0)) for b in balances),
        "available_qty": sum(float(b.get("available_qty", 0)) for b in balances),
        # F2 (UoM SSOT) — jumlah roll agregat lintas gudang/owner (1 produk = 1 base_unit)
        "roll_count": sum(int(b.get("roll_count", 0) or 0) for b in balances),
        "on_hand_roll_count": sum(int(b.get("on_hand_roll_count", 0) or 0) for b in balances),
    }


EXPIRABLE_SO_STATUSES = ("reserved", "waiting_approval")
"""FIX-3b (ANOM-06, keputusan K-B2b-12) — kedaluwarsa reservasi (masa reservasi menurut pengaturan, bawaan 3 hari) HANYA
untuk pesanan yang belum disetujui. SO `approved` (sudah diputus atasan) dan `waiting_stock` (menunggu barang/backorder)
TIDAK pernah kedaluwarsa karena masa reservasi. LB-T5 — satu-satunya jalan `approved` ke `expired` otomatis: pesanan yang
wajib bayar dulu dan BATAS BAYAR-nya (`pay_hold.due_at`, `sales.batas_bayar_hari`) lewat tanpa laporan bayar menunggu."""


async def reservation_expires_at(entity_id: Optional[str], now: Optional[datetime] = None) -> datetime:
    """KF-T7 (#5) — kapan reservasi stok pesanan baru di PT `entity_id` kedaluwarsa: `now` + `sales.reservation_days`
    (per PT; dulu `timedelta(days=3)` tertulis di `routers/sales_orders.py`). Pesanan lama tetap pada tanggalnya."""
    from services.nilai_pengaturan import nilai
    hari = int(await nilai("sales.reservation_days", entity_id))
    return (now or datetime.now(timezone.utc)) + timedelta(days=hari)


async def _kedaluwarsakan(order: Dict[str, Any], *, precondition: Dict[str, Any],
                          masih_kedaluwarsa: Callable[[Dict[str, Any]], Awaitable[bool]], alasan: str,
                          aksi_audit: str, catatan_audit: str, catatan_batal: str) -> bool:
    """SATU rantai kedaluwarsa pesanan — dipakai masa reservasi lewat DAN batas bayar lewat (LB-T5, §5.3 "langkahnya sama
    persis"): klaim saga berprasyarat → periksa ulang sesudah klaim (`masih_kedaluwarsa`, dokumen terklaim; salah → kunci
    dilepas, dilewati) → roll dilepas → `expired` + entri persetujuan ditutup + tahap → permintaan batal ditutup → audit
    → jurnal dibalik → uang muka ke titipan pelanggan (Finance diberi tahu `titipan_pesanan_batal`). → benar bila
    pesanan dikedaluwarsakan panggilan ini.

    Galat (R13, Minor-3) diteruskan ke penyapu, yang mencatatnya dan lanjut ke pesanan berikutnya: galat saat periksa
    ulang (belum ada tulisan) → kunci dilepas; galat saat roll dilepas / status ditulis → kunci DIBIARKAN bertanda gagal
    (`atomic_claim.mark_failed`, pola saga: terlihat di Kunci Saga, tidak ditulis dua kali).

    G6-B — berjalan sambil memegang kunci pesanan; pesanan yang sedang dikerjakan orang dilewati seperti klaim kalah."""
    from services.atomic_claim import sedang_dikunci
    from services.pesanan_tuntas import kunci_pesanan
    dapat = False
    try:
        async with kunci_pesanan(order["id"], "pesanan kedaluwarsa", tunggu=1.0):
            dapat = True
            jadi = await _kedaluwarsakan_terkunci(
                order, precondition=precondition, masih_kedaluwarsa=masih_kedaluwarsa, alasan=alasan,
                aksi_audit=aksi_audit, catatan_audit=catatan_audit, catatan_batal=catatan_batal)
            if jadi:
                from services import permintaan_perubahan_service as pps
                await pps.tutup_yang_mustahil(order["id"])
            return jadi
    except HTTPException as exc:
        if not dapat and sedang_dikunci(exc):
            return False
        raise


async def _kedaluwarsakan_terkunci(order: Dict[str, Any], *, precondition: Dict[str, Any],
                                   masih_kedaluwarsa: Callable[[Dict[str, Any]], Awaitable[bool]], alasan: str,
                                   aksi_audit: str, catatan_audit: str, catatan_batal: str) -> bool:
    from core_utils import new_id
    from services import atomic_claim as _saga
    from services import niat as _niat
    try:
        terklaim = await _saga.claim("sales_orders", order["id"], "reservation_expire", precondition=precondition, actor="system", niat={
            "perbuatan": new_id("kdl"), "alasan": alasan, "aksi_audit": aksi_audit, "catatan_audit": catatan_audit,
            "catatan_batal": catatan_batal})
    except HTTPException:
        return False   # status berubah / sedang diproses aksi lain — dilewati, dicoba putaran berikutnya

    async def kerja(kini: Dict[str, Any], n: Dict[str, Any]) -> bool:
        try:   # galat di sini = belum ada tulisan selain kunci: dilepas, dicoba putaran berikutnya
            if not await masih_kedaluwarsa(kini):
                return False   # laporan bayar / uang masuk tepat sebelum klaim
            if kini.get("replacement_for_return"):   # G6-C — saldo retur kembali sebelum pesanan pengganti mati (sama dengan batal)
                from services import return_replacement_service as _rpl
                await _rpl.kembalikan_saldo(kini, "kedaluwarsa", {"name": "system"})
        except Exception as exc:
            _niat.belum_berubah(exc)
            raise
        await _saga.catat("sales_orders", kini, lolos=True)
        return await _tuntaskan_kedaluwarsa(kini, n)
    return await _niat.jalankan("sales_orders", terklaim, kerja)


async def lanjutkan_kedaluwarsa(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> bool:
    """G7-T2 — kedaluwarsa yang servernya mati di tengah. Belum lolos pemeriksaan ulangnya = belum ada yang berubah: kuncinya
    cukup lepas dan penyapu berikutnya menilainya lagi."""
    from services import niat as _niat
    from services import permintaan_perubahan_service as pps
    from services.pesanan_tuntas import kunci_pesanan

    async def kerja(order: Dict[str, Any], n: Dict[str, Any]) -> bool:
        return await _tuntaskan_kedaluwarsa(order, n) if (order["saga_lock"].get("langkah") or {}).get("lolos") else False
    async with kunci_pesanan(doc["id"], "pesanan kedaluwarsa"):
        jadi = await _niat.teruskan("sales_orders", doc, "reservation_expire", kerja)
        if jadi:
            await pps.tutup_yang_mustahil(doc["id"])
        return jadi


async def _tuntaskan_kedaluwarsa(order: Dict[str, Any], n: Dict[str, Any]) -> bool:
    """G7-T2 — sejak roll pertama lepas sampai ekornya, di bawah satu kunci; tiap langkahnya aman diulang. Dulu server yang mati
    sesudah roll lepas meninggalkan pesanan "dipesan" tanpa roll; mati sesudah statusnya, uang mukanya tidak pindah ke titipan."""
    from services import alokasi_pesanan as ap
    from services import atomic_claim as _saga
    from services import so_approvals
    from services.roll_service import dilepas_dari, release_order_rolls
    from services.so_status import stage_fields
    lanjut = bool(order[_saga.LOCK].get("sejak"))
    if order["status"] != "expired":
        await release_order_rolls(order["id"], kunci=n["perbuatan"])
        _exp_set = {"status": "expired", "allocations": [], "backorders": [],
                    "has_backorder": False, "updated_at": now_iso()}
        # Fase 4 · R8 — entri persetujuan yang masih menunggu ikut ditutup (dulu tetap `pending` di Pusat Persetujuan).
        _dead, _closed = so_approvals.dead_order_patch(order, "expired", actor_name="system")   # G2-C — isi yang terkunci
        _exp_set.update(_dead)
        # F4 — stage/sub_status: expired → Cancelled/kedaluwarsa.
        _exp_set.update(stage_fields({**order, **_exp_set}))
        if not await ap.simpan_pesanan({"id": order["id"], "status": order["status"], **_saga.milik(order)}, {"$set": _exp_set},
                                       aktor="Sistem", catatan=n["catatan_audit"]):
            await _saga.tolak_kalah("sales_orders", order["id"])
    else:   # diteruskan: ekor tulisan statusnya yang mungkin belum jalan
        _closed = [p for p in order.get("pending_approvals") or [] if p.get("previous_status") == "pending" and p.get("status") == "cancelled"]
        await ap.rapikan_tahanan(order)
        await ap.bagikan_ulang(order)
    if lanjut:   # rollnya mungkin sudah lepas semua tetapi saldonya belum dihitung
        await dilepas_dari(order["id"], n["perbuatan"])
    if _closed:
        await so_approvals.close_detail_docs(db, _closed, _closed[0].get("cancel_reason", ""), "system")
    # BTP-2 — permintaan batal yang masih menunggu ditutup `void` (pesanannya sudah mati; tidak ada yang diputus).
    try:
        from services import so_cancel_service as _scs
        await _scs.void_pending(order["id"], n["catatan_batal"])
    except Exception as exc:  # noqa: BLE001 — pesanan sudah kedaluwarsa; permintaan basi dicatat untuk ditindak
        logger.error("Permintaan batal order expired %s gagal ditutup: %s", order["id"], exc)
    from services import turunan_pesanan   # SKM-16
    await turunan_pesanan.tutup(order["id"], {"id": "", "name": "Sistem"}, "Reservasi pesanan kedaluwarsa")
    # G2-A T2 (10-CC-02) — kode bayar pesanan kedaluwarsa yang masih aktif → batal (tidak melempar)
    from services import payment_code_service as _pcs
    await _pcs.segarkan_aman(order["id"], alasan="pesanan kedaluwarsa")
    from dependencies import audit
    await audit("system", n["aksi_audit"], "sales_order", order["id"], {"status": "expired"}, n["catatan_audit"])
    # Gelombang 1 F-1 — jurnal balik bila order sempat berjurnal (best-effort).
    from services import gl_service
    balik = await gl_service.post_durable(
        "sales_orders", order["id"], lambda: gl_service.reverse_order_journals(order["id"], reason=n["alasan"]),
        source_type=gl_service.jenis_pembalik("sales_order"), source_id=order["id"], field="batal_gl_status")
    if balik["gl_status"] == "failed":
        logger.error("Gagal reversal GL utk order expired %s: %s", order["id"], balik["gl_error"])
    if order.get("replacement_for_return"):
        try:
            from services import return_replacement_service as _rpl
            await _rpl.on_replacement_cancelled(order, {"name": "system"})
        except Exception as exc:  # noqa: BLE001 — pesanan sudah kedaluwarsa; tautan retur bisa dilepas lagi (aman diulang)
            logger.error("Tautan retur pengganti %s gagal dilepas: %s", order["id"], exc)
    # S3 (pelatihan 18 Nov) — uang muka yang sudah diterima pesanan kedaluwarsa menjadi titipan pelanggan (sama
    # dengan pembatalan; tanpa jurnal, aman diulang).
    try:
        from services import ar_receipt_service as _ar
        await _ar.uang_muka_pesanan_batal_ke_titipan(order["id"], {"name": "system"}, n["alasan"])
    except Exception as exc:  # noqa: BLE001
        logger.error("Uang muka order expired %s gagal dipindah ke titipan: %s", order["id"], exc)
    # PLG-T6 — kedaluwarsa menulis `expired` langsung (bukan lewat `so_transition`): aktivitas belanja pasangan disegarkan.
    from services import customer_balance_service as _cbs
    await _cbs.refresh_safe(order.get("customer_id"), order.get("entity_id"))
    _sinyal_kedaluwarsa(order)
    return True


def _sinyal_kedaluwarsa(order: Dict[str, Any]) -> None:
    """DS-T5 — job `reservation_expiry` menulis di luar HTTP (spec §5.2-2): roll dilepas ke stok, pesanan `expired`,
    persetujuan menunggu ditutup → satu sinyal "data seketika" ber-PT pesanan. Tidak pernah melempar."""
    try:
        from services.live_bus import bus
        pt = order.get("entity_id")
        bus.publish(["sales-orders", "approvals", "wms", "inventory"], entity_ids=[pt] if pt else (),
                    exact=bool(pt), ids=[order["id"]], rule=1 if pt else 4)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[live] sinyal pesanan kedaluwarsa %s gagal diabaikan: %s", order.get("id"), exc)


async def _beri_tahu_lewat_batas(order: Dict[str, Any], sebab: str, batas_iso: str, nomor: Any = None) -> None:
    """Finance diberi tahu pesanan lewat batas yang tetap hidup (LB-T5, §7-2). Efek samping: tidak pernah melempar."""
    try:
        from services import notification_service as _ns
        await _ns.notify_pay_overdue_pending(order, sebab=sebab, batas_iso=batas_iso, report_numbers=nomor)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Notifikasi lewat batas pesanan %s gagal: %s", order.get("id"), exc)


async def _satu_per_satu(orders: list, proses: Callable[[Dict[str, Any]], Awaitable[bool]], putaran: str) -> int:
    """R13 (Minor-3) — jalankan `proses` per pesanan; galat satu pesanan dicatat (id + nomor) dan tidak menghentikan
    pesanan berikutnya. → jumlah pesanan yang `proses`-nya mengembalikan benar (dikedaluwarsakan)."""
    n = 0
    for order in orders:
        try:
            if await proses(order):
                n += 1
        except Exception as exc:  # noqa: BLE001 — dicoba lagi putaran penyapu berikutnya
            logger.error("[penyapu %s] pesanan %s (%s) gagal diproses: %s", putaran, order.get("id"),
                         order.get("number", ""), exc)
    return n


async def _lepas_menunggu(order: Dict[str, Any]) -> bool:
    """PP-28 (C32) — batas menunggu manajer lewat: rollnya lepas, pesanannya hidup sebagai Pending, sales dan penyetujunya dikabari. Manajer
    yang memutus lebih dulu (atau orang yang sedang membuka pesanannya) menang: tidak ada yang dilepas. → True bila dilepas."""
    from services import lepas_reservasi
    from services.atomic_claim import sedang_dikunci
    batas = order.get("reservation_expires_at") or ""
    try:
        await lepas_reservasi.lepas_semua(order, "Batas menunggu keputusan manajer lewat", lepas_reservasi.SISTEM, batas_tunggu=batas, tunggu=1.0,
                                          syarat={"reservation_expires_at": batas, "pending_approvals.status": "pending"})
        return True
    except HTTPException as exc:
        if exc.status_code != 409:
            raise
        logger.info("[C32] %s belum dilepas (%s), dicoba putaran berikutnya", order.get("number"), "sedang dikerjakan" if sedang_dikunci(exc) else "sudah berubah")
        return False


async def expire_old_reservations() -> int:
    """Penyapu kedaluwarsa pesanan (job `reservation_expiry`, tiap 30 menit). → jumlah pesanan yang dikedaluwarsakan.

    FIX-3b (B3a STK-11, ANOM-06) — dijalankan PENJADWAL (`reservation_expiry`), tidak lagi dari GET daftar SO /
    ringkasan / dasbor / katalog (GET tidak boleh menulis). Per pesanan diklaim (saga, prasyarat status sama seperti
    dibaca) sebelum roll dilepas — balapan dengan konfirmasi/batal tidak lagi menimpa status. Tiga putaran:

    1. **Masa reservasi lewat** — `EXPIRABLE_SO_STATUSES` dengan `reservation_expires_at` lewat (release di level ROLL,
       KN_15).
       PP-28 (C32) — yang masih menunggu keputusan manajer ditahan paling lama `sales.tahan_tunggu_putusan_hari`; lewat itu rollnya
       dilepas dan pesanannya tetap hidup sebagai Pending (tidak kedaluwarsa).
    2. **Batas bayar lewat** (LB-T5, §5.3) — `approved` ber-`pay_hold.due_at` lewat; nasib dari
       `pay_hold_service.nasib_lewat_batas`: masih wajib bayar → rantai yang SAMA (`_kedaluwarsakan`); tidak lagi
       menahan → tahan basi dibuka (`clear_if_paid`); uang tercatat cukup menunggu cocok mutasi bank atau menunggu
       setoran tunai sales (G1-A, 10-CC-01) → tetap hidup, Finance diberi tahu.
    3. **Laporan bayar di pesanan mati** — `payment_report_service.tutup_laporan_pesanan_mati`.

    Review Focus 3 / §7-2 — pesanan dengan laporan bayar `menunggu`/`memproses` TIDAK dikedaluwarsakan di putaran 1
    maupun 2 (uang pelanggan mungkin sudah masuk; yang terlambat pengecekan Finance): pemegang `payment_report.decide`
    diberi tahu `lapor_bayar_lewat_batas` (sekali per pesanan per hari). Diperiksa lagi sesudah klaim.

    R13 (Minor-3) — tiap pesanan diproses terpisah: galat satu pesanan dicatat (id + nomor) lalu pesanan berikutnya
    tetap diproses."""
    from services import masa_tahan
    from services import pay_hold_service as _phs
    from services import payment_report_service as _prs
    cutoff = datetime.now(timezone.utc)
    expired = 0

    async def _tanpa_laporan(so: Dict[str, Any]) -> bool:
        return not await _prs.laporan_tertunda([so["id"]])

    # 1) masa reservasi lewat (belum disetujui)
    orders = await db.sales_orders.find(
        {
            "status": {"$in": list(EXPIRABLE_SO_STATUSES)},
            "reservation_expires_at": {"$lte": cutoff.isoformat()},
            "tugas_tertahan": None,   # C5 — barangnya sudah datang untuk pesanan ini, tinggal menunggu syarat bayar
        },
        {"_id": 0},
    ).to_list(200)
    dilapor = await _prs.laporan_tertunda([o["id"] for o in orders])

    async def _cadangan(order: Dict[str, Any]) -> bool:
        if order["id"] in dilapor:
            await _beri_tahu_lewat_batas(order, "laporan", order.get("reservation_expires_at") or "",
                                         dilapor[order["id"]])
            return False
        if masa_tahan.menunggu(order):   # PP-28 (C32) — menunggu keputusan manajer: batasnya sendiri, dan pesanannya tidak gugur
            if not await masa_tahan.geser_bila_menunggu(order):
                await _lepas_menunggu(order)
            return False
        # R18-c — prasyarat juga memuat masa reservasi yang dibaca: bila Finance baru saja memutus laporan bayarnya dan
        # masa itu digeser (`pay_hold_service.perpanjang_sesudah_putusan`), klaim gagal dan pesanan dilewati.
        return await _kedaluwarsakan(order, precondition={"status": order["status"],
                                                          "reservation_expires_at": order.get("reservation_expires_at")},
                                     masih_kedaluwarsa=_tanpa_laporan,
                                     alasan="reservasi kedaluwarsa", aksi_audit="reservation_expired",
                                     catatan_audit="Masa reservasi terlewati",
                                     catatan_batal="Reservasi pesanan kedaluwarsa — permintaan ditutup otomatis.")

    expired += await _satu_per_satu(orders, _cadangan, "masa reservasi")

    # 2) LB-T5 — batas bayar lewat (sudah disetujui, wajib bayar dulu, tertahan)
    held = await db.sales_orders.find(
        {"status": "approved", "pay_hold.due_at": {"$lte": cutoff.isoformat()}}, {"_id": 0}).to_list(200)
    dilapor = await _prs.laporan_tertunda([o["id"] for o in held])

    async def _masih_lewat_bayar(so: Dict[str, Any]) -> bool:
        return await _tanpa_laporan(so) and await _phs.nasib_lewat_batas(so) == _phs.NASIB_KEDALUWARSA

    async def _batas_bayar(order: Dict[str, Any]) -> bool:
        batas = (order.get("pay_hold") or {}).get("due_at") or ""
        if order["id"] in dilapor:
            await _beri_tahu_lewat_batas(order, "laporan", batas, dilapor[order["id"]])
            return False
        nasib = await _phs.nasib_lewat_batas(order)
        if nasib == _phs.NASIB_BUKA:
            await _phs.clear_if_paid(order["id"], why="batas bayar lewat: tidak lagi wajib bayar dulu")
            return False
        if nasib in _phs.NASIB_TETAP_HIDUP:
            await _beri_tahu_lewat_batas(order, nasib, batas)
            return False
        return await _kedaluwarsakan(order, precondition={"status": "approved", "pay_hold.due_at": batas},
                                     masih_kedaluwarsa=_masih_lewat_bayar, alasan="batas bayar lewat",
                                     aksi_audit="pay_hold_expired", catatan_audit="Batas bayar terlewati",
                                     catatan_batal="Pesanan kedaluwarsa (batas bayar lewat) — permintaan ditutup "
                                                   "otomatis.")

    expired += await _satu_per_satu(held, _batas_bayar, "batas bayar")

    # 3) LB-T5 — laporan bayar yang tertinggal di pesanan batal/kedaluwarsa
    try:
        await _prs.tutup_laporan_pesanan_mati()
    except Exception as exc:  # noqa: BLE001 — putaran berikutnya mencoba lagi
        logger.error("Laporan bayar pesanan mati gagal ditutup: %s", exc)
    return expired


def jsonable(value: Any) -> Any:
    """Recursively convert MongoDB documents to JSON-safe types."""
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items() if k != "_id"}
    if isinstance(value, list):
        return [jsonable(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


async def _resolve_template(document_type: str, entity_id: str = "") -> Optional[Dict[str, Any]]:
    """Template cetak yang BERLAKU untuk satu badan usaha (override → global).

    FASE E-4 (E4.2). Dipisah jadi fungsi sendiri supaya jalur "kop surat siapa yang
    dipakai" bisa diuji langsung tanpa merender seluruh HTML.
    """
    from services import entity_master_service as ems
    return await ems.resolve_row("document-templates", document_type, entity_id)


async def render_order_html(
    order_id: str, document_type: str, template_override: Optional[Dict[str, Any]] = None
) -> str:
    """Render an order as printable HTML based on document type and template."""
    from core_utils import safe_doc
    if document_type == "surat_jalan":
        # G1-E (T11, keputusan O13-11) — Surat Jalan mesin lama (barang pesanan + harga + subtotal, satu lembar per SO)
        # dipensiunkan: SJ tidak memuat harga dan terbit per muatan. Satu pintu ini dipakai generate, pratinjau, dan
        # pratinjau templat `surat_jalan`.
        raise HTTPException(status_code=410, detail=(
            "Cetakan Surat Jalan lama sudah dipensiunkan. Cetak Surat Jalan per muatan dari daftar pengiriman di rincian "
            "pesanan (atau Pusat Dokumen › Surat Jalan); ringkasan per pesanan ada di Rekap Pengiriman."))
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    customer = safe_doc(await db.customers.find_one({"id": order["customer_id"]}, {"_id": 0})) or {}
    
    # G1-G — alamat = potret di pesanannya (dulu alamat pelanggan TERKINI, sehingga cetakan lama ikut berubah).
    from html import escape
    from services.alamat_cetak import alamat_cetak
    potret = order.get("shipping_address")
    tujuan = alamat_cetak(order, customer)
    label_alamat = (potret.get("label") if isinstance(potret, dict) else "") or "Alamat"
    nama_pelanggan = order.get("customer_name") or customer.get("name") or "-"

    title_map = {
        "surat_jalan": "SURAT JALAN",
        "invoice": "INVOICE",
        "receipt": "RECEIPT",
        "surat_barang_keluar": "SURAT BARANG KELUAR",
        "surat_penerimaan_barang": "SURAT PENERIMAAN BARANG"
    }
    template = template_override or safe_doc(
        # FASE E-4 (E4.2) — template mengikuti BADAN USAHA pemilik dokumen: override
        # badan usaha menang, kalau tidak ada baru pakai template global. Dulu
        # `find_one({"document_type": ...})` bisa mengambil kop surat badan usaha lain.
        await _resolve_template(document_type, str(order.get("entity_id") or ""))
    ) or {}
    section_order = template.get("section_order") or ["header", "customer", "items", "allocation", "signature", "footer"]
    orientation = template.get("orientation", "portrait")
    margin_mm = int(template.get("margin_mm", 12))
    paper_size = template.get("paper_size", "A4")
    if template.get("logo_url"):
        logo_html = f"<img src='{template.get('logo_url')}' style='height:48px;object-fit:contain'/>"
    else:
        # KP-T6 — tanpa logo di template: logo & nama dari kop PT pemilik dokumen (Profil PT), bukan nama tertulis mati.
        from services.pdf_service import get_branding
        brand = await get_branding(order.get("entity_id") or None)
        logo_html = (f"<img src='{escape(brand['logo_src'], quote=True)}' style='height:48px;object-fit:contain'/>"
                     if brand.get("logo_src") else "") + f"<h1>{escape(brand.get('company_name') or '')}</h1>"
    # Defensive rendering: dokumen TIDAK BOLEH 500 karena field display opsional
    # hilang (mis. allocation tanpa warehouse_city). Selalu pakai .get() + fallback.
    def _money(v):
        try:
            return f"{rupiah(float(v or 0))}"
        except (TypeError, ValueError):
            return "Rp 0"

    rows = "".join(
        f"<tr><td>{item.get('sku','')}</td><td>{item.get('product_name','')}</td>"
        f"<td>{item.get('quantity', item.get('qty',''))}</td>"
        f"<td>{item.get('unit','')}</td><td>{_money(item.get('price'))}</td>"
        f"<td>{_money(item.get('subtotal'))}</td></tr>"
        for item in order.get("items", [])
    )

    def _alloc_li(a):
        wh = a.get("warehouse_name") or a.get("warehouse_id") or "-"
        city = a.get("warehouse_city")
        loc = f"{wh} ({city})" if city else wh
        qty = a.get("quantity", a.get("qty", ""))
        unit = next((i.get("unit", "") for i in order.get("items", [])
                     if i.get("product_id") == a.get("product_id")), "")
        return f"<li>{loc} — {qty} {unit}</li>"

    allocation_rows = "".join(_alloc_li(a) for a in order.get("allocations", []))

    # Fase 1B — ringkasan pajak/diskon (tampil bila order punya breakdown grand_total)
    has_breakdown = order.get("grand_total") is not None
    if has_breakdown:
        srows = [f"<tr><td>Subtotal (bruto)</td><td class='r'>{_money(order.get('total_amount'))}</td></tr>"]
        if float(order.get("discount_total", 0) or 0) > 0:
            srows.append(f"<tr><td>Diskon</td><td class='r'>− {_money(order.get('discount_total'))}</td></tr>")
            srows.append(f"<tr><td>Subtotal Netto (DPP)</td><td class='r'>{_money(order.get('net_subtotal'))}</td></tr>")
        if float(order.get("ppn_amount", 0) or 0) > 0:
            srows.append(f"<tr><td>PPN {float(order.get('ppn_rate', 0) or 0):g}%</td><td class='r'>{_money(order.get('ppn_amount'))}</td></tr>")
        grand = order.get("grand_total", order.get("total_amount"))
        term = order.get("payment_term_name") or order.get("payment_term_code")
        totals_html = (
            f"<table class='totals'><tbody>{''.join(srows)}"
            f"<tr class='grand'><td><b>GRAND TOTAL</b></td><td class='r'><b>{_money(grand)}</b></td></tr>"
            f"</tbody></table>"
            + (f"<p class='muted'>Term Pembayaran: {term}</p>" if term else "")
        )
    else:
        totals_html = f"<h2>Total: {_money(order.get('total_amount'))}</h2>"

    sections = {
        "header": (
            f"<div class='top'><div>{logo_html}<p class='muted'>"
            f"{template.get('header', 'Enterprise Textile Warehouse')}</p></div>"
            f"<div><h2>{title_map.get(document_type, document_type)}</h2>"
            f"<p>{order.get('number','')}</p><p>{hari_ini().strftime('%d %b %Y')}</p></div></div>"
        ),
        "customer": (
            f"<section><h3>Customer & Tujuan</h3><p><b>{escape(str(nama_pelanggan))}</b> — {escape(str(customer.get('pic_name') or ''))}<br/>"
            f"{escape(str(label_alamat))} | {escape(tujuan['nama'])} | {escape(tujuan['telepon'])}<br/>"
            f"{escape(tujuan['alamat'])}</p></section>"
        ),
        "items": (
            f"<section><h3>Item</h3><table><thead><tr><th>SKU</th><th>Barang</th><th>Qty</th>"
            f"<th>Unit</th><th>Harga</th><th>Subtotal</th></tr></thead><tbody>{rows}</tbody></table>"
            f"{totals_html}</section>"
        ),
        "allocation": f"<section><h3>Fulfillment Gudang</h3><ul>{allocation_rows}</ul></section>",
        "signature": (
            f"<div class='sign'><div><p>{template.get('signature_left', 'Disiapkan Oleh')}</p>"
            f"<br/><br/><b>Warehouse</b></div>"
            f"<div><p>{template.get('signature_right', 'Diterima Oleh')}</p>"
            f"<br/><br/><b>{escape(tujuan['nama'] or str(customer.get('pic_name') or ''))}</b></div></div>"
        ),
        "footer": f"<footer>{template.get('footer', 'Barang diterima dalam kondisi baik.')}</footer>",
    }
    body_html = "".join(sections.get(section, "") for section in section_order)
    return f"""
    <html><head><title>{title_map.get(document_type, document_type)} {order['number']}</title>
    <style>@page{{size:{paper_size} {orientation}; margin:{margin_mm}mm}} body{{font-family:Arial,sans-serif;padding:0;color:#111}} .top{{display:flex;justify-content:space-between;border-bottom:2px solid #111;padding-bottom:16px}} table{{width:100%;border-collapse:collapse;margin-top:18px}} td,th{{border:1px solid #ddd;padding:10px;text-align:left}} .muted{{color:#555}} .sign{{display:flex;justify-content:space-between;margin-top:56px}} section{{margin-top:22px}} footer{{margin-top:34px;border-top:1px solid #ddd;padding-top:12px;color:#555}} .totals{{width:auto;min-width:300px;margin-left:auto;margin-top:14px}} .totals td{{border:none;padding:4px 10px}} .totals td.r{{text-align:right}} .totals tr.grand td{{border-top:2px solid #111;font-size:15px}}</style></head>
    <body>{body_html}</body></html>
    """
