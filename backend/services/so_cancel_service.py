"""services/so_cancel_service.py — permintaan batal pesanan + persetujuan (BTP-2).

Rancangan `docs/superpowers/specs/2026-11-25-batal-tutup-sisa-pesanan-design.md` §5.1–§5.4, §5.8 (keputusan pemilik
A2-1…A2-5, 25 Nov 2026). Dulu pemegang `order.cancel` membatalkan pesanan langsung, termasuk pesanan yang sudah dibayar
atau yang barangnya sudah disiapkan gudang. Sekarang satu pintu:

* `submit` — jalur masuk tunggal (`POST /sales-orders/{id}/cancel` dan `/close-remaining`). Menilai
  `needs_approval` (pengaturan `sales.cancel_approval_when` + Aturan Persetujuan jenis `sales_order.batal`):
    - tidak wajib → eksekusi langsung (perilaku lama, 200);
    - wajib dan pengaju lolos aturan memutus → disetujui sendiri (`self_approved=True`), eksekusi di permintaan yang
      sama (200);
    - selain itu → `cancel_request` menunggu (202) + notifikasi ke pemegang izin `order.approve_cancel`.
* `decide` (setujui/tolak), `withdraw` (tarik), `void_pending` (pesanan mati lewat jalur lain, mis. kedaluwarsa).
* Siapa boleh memutus (`can_decide`): izin + rentang nominal (`approval_policy_service`), akses PT, **bukan sales
  pesanan** (`sales_id` / anggota `sales_team` — bukan `created_by`, bukan cakupan tim) dan bukan pengaju.

Data (§5.1): satu objek aktif `sales_orders.cancel_request`; putusan/penarikan/void memindahkan objek final ke riwayat
`cancel_requests[]` ($push) dan mengosongkan yang aktif ($unset). Semua transisi bersyarat
`{"cancel_request.status": "pending", "cancel_request.id": <id>}`. Selama eksekusi persetujuan berjalan, objek aktif
diberi penanda `deciding` (sewa singkat bertoken) supaya setujui/tolak/tarik yang datang bersamaan kalah 409 dan
eksekusi berjalan sekali.

Eksekutor per aksi: `EXECUTORS` (`execute_cancel` = isi lama endpoint batal, tanpa perubahan perilaku;
`close_remaining` = `so_close_remaining_service.execute_close_remaining`, BTP-4). Penilai per aksi: `ASSESSORS`
(status boleh + nominal dasar kebijakan + kelebihan uang, opsional `preview`). Tanda tangan keduanya dijaga
`Executor`/`Assessor`.
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Protocol, Tuple

from fastapi import HTTPException

from core_utils import new_id, now_iso, rupiah, safe_doc
from db import db
from services import so_close_remaining_service as _tutup_sisa   # BTP-4 — eksekutor & penilai tutup sisa

logger = logging.getLogger(__name__)

KIND = "sales_order.batal"                      # approval_kinds.APPROVAL_KINDS (Tugas 1)
NOTIF_REQUEST = "permintaan_batal_pesanan"
NOTIF_DECIDED = "permintaan_batal_diputus"
ACTION_TYPE = "so_cancel_request"
# Tautan notifikasi = layar Pesanan Penjualan: modul `penjualan` memuat sumber daya `order`, jadi SIAPA PUN pemegang
# `order.approve_cancel` (Finance, Manager, peran kustom tanpa acuan) boleh membukanya (penyaring relevansi tautan,
# `notification_scope`). `approval-inbox` tidak: ia milik modul Pusat Persetujuan/Harga/Pembelian.
LINK = "orders"
MESSAGE_PENDING = "Permintaan diajukan — menunggu persetujuan."
# BTP-3 (A2-4) — satu teks untuk semua pintu yang ditahan selama permintaan menunggu, dan label tanda di layar gudang.
MESSAGE_HELD = "Pesanan sedang diajukan batal/tutup sisa — tunggu keputusan."
HELD_LABEL = "Ditahan: menunggu keputusan batal"
STATUSES = ("pending", "approved", "rejected", "withdrawn", "void")
ACTION_LABEL = {"cancel": "pembatalan", "close_remaining": "tutup sisa"}
FAIL_MESSAGE = {"cancel": "Pembatalan belum bisa dijalankan — coba lagi atau hubungi Admin.",
                "close_remaining": "Tutup sisa belum bisa dijalankan — coba lagi atau hubungi Admin."}
DONE_LABEL = {"cancel": "pesanan dibatalkan", "close_remaining": "sisa pesanan ditutup"}
BASIS_LABEL = {"paid": "sudah ada pembayaran", "prepared": "barang sudah disiapkan gudang",
               "excess": "ada kelebihan uang yang pindah ke titipan"}
CANCEL_BLOCKED = ("done", "cancelled", "expired", "partially_shipped", "shipped")
TASK_INACTIVE = ("dispatched", "completed", "cancelled")
TASK_PREPARED = ("packing", "staging")
#: R27 (tinjauan akhir C1) — roll "disiapkan gudang": sudah diambil / dikemas, belum berangkat. Menurut
#: `roll_state.ROLL_TRANSITIONS`, `picked`/`packed` hanya keluar ke `available` (dilepas), `in_transit_sales`
#: (berangkat) atau `consumed` — tidak ada status gudang lain sesudahnya yang belum berangkat. `committed` (pesanan
#: disetujui — SEMUA jalur persetujuan pesanan meng-commit roll), `reserved`, `available` TIDAK dihitung.
ROLL_PREPARED = ("picked", "packed")
#: Batal penuh juga menghitung roll yang sudah berangkat tetapi belum diterima (`in_transit_sales`); tutup sisa tidak
#: (roll berangkat = bagian yang terkirim, bukan sisa).
ROLL_PREPARED_FULL = ROLL_PREPARED + ("in_transit_sales",)
# Batas TEKNIS (bukan aturan bisnis): penanda `deciding` yang lebih tua dari ini dianggap milik proses yang mati,
# sehingga permintaan tidak tertahan selamanya (setara kunci saga yang dilepas admin).
DECIDING_STALE_MINUTES = 10


# ── Identitas & bentuk ──────────────────────────────────────────────────────────────────────────────────────────────
def is_order_sales(order: Dict[str, Any], actor: Dict[str, Any]) -> bool:
    """Aktor = sales pesanan (`sales_id`) atau anggota tim penjualannya (`sales_team[].sales_id`, K-21).

    Sengaja BUKAN `sales_ownership.owns`: `created_by` tidak dihitung (Manager/Admin yang menginput atas nama sales tetap
    boleh memutus) dan cakupan "tim" tidak dihitung (supervisor boleh memutus pesanan anggotanya) — rancangan §5.3."""
    uid = str((actor or {}).get("id") or "")
    if not uid:
        return False
    o = order or {}
    return uid == str(o.get("sales_id") or "") or any(
        uid == str(m.get("sales_id") or "") for m in (o.get("sales_team") or []) if isinstance(m, dict))


def _public(req: Dict[str, Any]) -> Dict[str, Any]:
    """Objek permintaan tanpa penanda proses internal."""
    return {k: v for k, v in (req or {}).items() if k != "deciding"}


def _actor_name(actor: Dict[str, Any]) -> str:
    return str((actor or {}).get("name") or (actor or {}).get("email") or "")


def _pending_message(order: Dict[str, Any], req: Dict[str, Any]) -> str:
    label = ACTION_LABEL.get(req.get("action") or "cancel", "pembatalan")
    oleh = f" oleh {req.get('requested_by')}" if req.get("requested_by") else ""
    return (f"Pesanan {order.get('number') or ''} sudah punya permintaan {label} yang menunggu keputusan "
            f"(diajukan{oleh}). Tunggu keputusannya atau tarik permintaan itu dulu.").replace("  ", " ")


async def _load(order_id: str) -> Dict[str, Any]:
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    return order


async def pending_of(order_id: str) -> Optional[Dict[str, Any]]:
    """Permintaan batal/tutup sisa yang sedang menunggu untuk pesanan ini, atau None."""
    o = await db.sales_orders.find_one({"id": order_id, "cancel_request.status": "pending"},
                                       {"_id": 0, "cancel_request": 1})
    return _public(o["cancel_request"]) if o else None


async def assert_not_pending(order_id: str) -> None:
    """Pintu tahan (A2-4, §5.5/§5.6a): kirim, ambil, maju tahap, eskalasi tutup-sisa, dan batal item Pesanan Khusus
    ditolak 409 selama ada permintaan batal/tutup sisa menunggu. Satu teks untuk semua pintu; tidak mengubah apa pun."""
    if order_id and await pending_of(order_id):
        raise HTTPException(status_code=409, detail=MESSAGE_HELD)


#: G2-A T4 (10-DP-06, keputusan pemilik M4) — uang tidak diterima biasa untuk pesanan yang sedang diajukan batal/tutup sisa.
PESAN_UANG_DITAHAN = ("Pesanan {nomor} sedang diajukan {aksi} — uang belum bisa dicatat ke pesanan ini sampai "
                      "permintaannya diputus. Pilih pesanan tujuan lain, atau tunggu keputusannya lalu catat ulang.")
#: Keadaan sementara (PK-12): jawaban 409 ini tidak disimpan penyimpan idempotensi — kirim ulang sesudah diputus berjalan.
HEADER_ULANG = {"X-Idempotency-Retry": "true"}


def kalimat_uang_ditahan(order: Dict[str, Any]) -> str:
    """Kalimat penolakan uang untuk pesanan yang sedang diajukan batal (dipakai pagar uang dan kartu F1)."""
    req = (order or {}).get("cancel_request") or {}
    return PESAN_UANG_DITAHAN.format(nomor=(order or {}).get("number") or (order or {}).get("id") or "",
                                     aksi=ACTION_LABEL.get(req.get("action") or "cancel", "pembatalan"))


#: G2-fix (tinjauan akhir uang I-2, ketetapan lead) — aksi permintaan yang MENAHAN uang (M4 b: "uang untuk pesanan yang
#: sedang diajukan batal"). Tutup sisa tidak: bagian yang sudah dikirim & ditagih tidak bisa dibatalkan, dan eksekusinya
#: memindahkan kelebihan bayar ke titipan (BTP-4). Permintaan lama tanpa `action` = batal.
AKSI_MENAHAN_UANG = ("cancel",)


def menahan_uang(order: Optional[Dict[str, Any]]) -> bool:
    """SATU predikat pagar uang M4 (b): permintaan BATAL pesanan ini sedang menunggu. Dipakai `pagar_uang`, saringan FIFO
    `ar_receipt_service.list_open_orders(kecuali_diajukan_batal=…)`, Terima Lapor Bayar, dan kwitansi otomatis mutasi."""
    req = (order or {}).get("cancel_request") or {}
    return req.get("status") == "pending" and (req.get("action") or "cancel") in AKSI_MENAHAN_UANG


def saringan_menahan_uang() -> Dict[str, Any]:
    """Pasangan Mongo `menahan_uang` (permintaan lama tanpa `action` ikut)."""
    return {"cancel_request.status": "pending", "cancel_request.action": {"$nin": ["close_remaining"]}}


async def pagar_uang(order_ids: List[Any]) -> None:
    """G2-A T4 (10-DP-06, M4) — SATU pagar uang ke pesanan: alokasi uang/titipan/saldo ke pesanan yang permintaan
    BATALnya masih menunggu (`menahan_uang`) → 409 berkalimat (keadaan sementara, `HEADER_ULANG`), untuk SEMUA pelaku
    (Finance, tunai baru, kwitansi dari mutasi). Dipanggil `ar_receipt_service.pagar_lapor_bayar` / `_pagar_lapor_bayar`.
    Eksekusi batal/tutup sisa sendiri (uang muka → titipan) tidak lewat sini. Tanpa tulisan.

    G2-fix (I-2) — permintaan TUTUP SISA tidak lagi menolak uang (dulu 409 untuk tagihan SJ yang sudah terkirim)."""
    from services.ar_allocation_service import id_pesanan
    ids = list(dict.fromkeys(i for i in (id_pesanan(x) for x in order_ids or []) if i))
    if not ids:
        return
    o = await db.sales_orders.find_one({"id": {"$in": ids}, **saringan_menahan_uang()},
                                       {"_id": 0, "id": 1, "number": 1, "cancel_request": 1})
    if o and menahan_uang(o):
        raise HTTPException(status_code=409, detail=kalimat_uang_ditahan(o), headers=dict(HEADER_ULANG))


class DiajukanBatal(HTTPException):
    """G2-A T5 (10-DP-06, M4) — 409 dari pintu lepas ke gudang (`so_lifecycle_service.confirm_core`) selama permintaan
    batal/tutup sisa menunggu. Kelas sendiri supaya "Periksa & lepas" (`so_release_service.try_release`) menundanya
    (`waiting: "batal"`) tanpa menelan 409 lain."""

    def __init__(self) -> None:
        super().__init__(status_code=409, detail=MESSAGE_HELD)


async def assert_not_pending_lepas(order_id: str) -> None:
    """Pintu lepas ke gudang: pesanan yang permintaan batal/tutup sisanya menunggu tidak dilepas (`DiajukanBatal`)."""
    if order_id and await pending_of(order_id):
        raise DiajukanBatal()


async def _lanjut_lepas(order_id: str, actor: Dict[str, Any], why: str) -> None:
    """G2-A T5 — permintaan ditolak/ditarik: lepas otomatis yang tertunda berjalan lagi (hanya bila Admin Sales sudah
    "Periksa & lepas"; syarat lain — verifikasi, ACC, bayar — tetap diperiksa `try_release`). Tidak melempar."""
    try:
        from services import so_release_service as _rel
        await _rel.auto_release(order_id, {"id": str((actor or {}).get("id") or ""),
                                           "role": str((actor or {}).get("role") or ""),
                                           "name": _actor_name(actor)}, why=why)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Lepas otomatis sesudah %s untuk pesanan %s gagal: %s", why, order_id, exc)


async def held_orders(order_ids: List[str]) -> set:
    """Id pesanan (dari `order_ids`) yang punya permintaan menunggu — SATU kueri untuk seluruh halaman daftar."""
    ids = [i for i in dict.fromkeys(order_ids) if i]
    if not ids:
        return set()
    rows = await db.sales_orders.find({"id": {"$in": ids}, "cancel_request.status": "pending"},
                                      {"_id": 0, "id": 1}).to_list(len(ids))
    return {r["id"] for r in rows}


# ── Eksekusi batal (isi lama `POST /sales-orders/{id}/cancel`) ──────────────────────────────────────────────────────
async def sj_gagal(order_id: str) -> str:
    """PP-27 (PG-752) — surat jalan yang gagal diantar dan belum dibatalkan menahan Batalkan dan Tutup sisa: kalimat jalan keluarnya, atau ""."""
    nomor = await db.shipments.distinct("shipment_no", {"order_id": order_id, "status": {"$nin": ["cancelled", "void"]}, "logistics_status": "failed"})
    return "" if not nomor else (
        f"Surat jalan {', '.join(sorted(nomor))} gagal diantar dan masih tercatat terkirim. Minta Admin Gudang membatalkan surat jalan itu di rincian "
        "perjalanannya dulu, lalu ulangi di sini.")


async def _assert_cancellable(order: Dict[str, Any]) -> None:
    if order["status"] in ("shipped", "partially_shipped") and (gagal := await sj_gagal(order["id"])):
        raise HTTPException(status_code=409, detail=gagal)
    if order["status"] in CANCEL_BLOCKED:
        raise HTTPException(status_code=409, detail="Order tidak bisa dibatalkan (sudah terkirim sebagian/penuh atau terminal)")
    # P16 (SALE-03) — Faktur Pajak aktif sudah/akan dilaporkan (NSFP); membatalkan SO diam-diam
    # meninggalkan PPN Keluaran tanpa transaksi. Batalkan Faktur Pajaknya dulu (beralasan).
    fkt = await db.tax_invoices.find_one({"order_id": order["id"], "status": {"$ne": "batal"}, "trigger": {"$ne": "ongkir"}},
                                         {"_id": 0, "number": 1})
    if fkt:
        raise HTTPException(status_code=409, detail=(
            f"Pesanan ini sudah punya Faktur Pajak aktif ({fkt.get('number')}). "
            "Batalkan Faktur Pajak tersebut dulu (menu Faktur Pajak → Batalkan, alasan wajib), "
            "lalu batalkan pesanan."))
    from services import ongkir_nota
    await ongkir_nota.periksa_batal_pesanan(order)   # G4-A — tagihan ongkirnya ikut dibalik, kecuali sudah dibayar/berfaktur


async def execute_cancel(order_id: str, actor: Dict[str, Any], reason: str, request_id: str = "") -> Dict[str, Any]:
    """Batalkan pesanan — isi lama endpoint batal sesudah pemeriksaan izin/kepemilikan/alasan, TANPA perubahan
    perilaku. Status & Faktur Pajak diperiksa lagi di sini (keadaan bisa berubah selama permintaan menunggu).
    G6-B — berjalan sambil memegang kunci pesanan sampai roll, uang, dan jurnalnya selesai."""
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(order_id, "batalkan pesanan"):
        result = await _batalkan(order_id, actor, reason, request_id)
        from services import permintaan_perubahan_service as pps   # G6-B — tidak ada lagi yang bisa dikoreksi
        await pps.tutup_yang_mustahil(order_id)
        return result


async def _batalkan(order_id: str, actor: Dict[str, Any], reason: str, request_id: str) -> Dict[str, Any]:
    order = await _load(order_id)
    await _assert_cancellable(order)
    # T-01 Opsi B (INV-ATOMIC-01) — klaim SO sebelum roll dilepas + task gudang dibatalkan
    # + jurnal dibalik (3 koleksi tanpa transaksi). Kunci dicabut oleh `so_transition`.
    from services import atomic_claim as _saga
    kunci = await _saga.claim("sales_orders", order_id, "order_cancel",
                              precondition={"status": order["status"]}, actor=actor["name"],
                              niat={"dari": order["status"], "reason": reason, "request_id": request_id,
                                    "pelaku": {k: actor.get(k) for k in ("id", "name", "role")}})
    if await db.wms_tasks.find_one({"order_id": order_id, "saga_lock.action": "dispatch"}, {"_id": 0, "id": 1}):
        await _saga.release("sales_orders", order_id, kunci[_saga.LOCK]["token"])
        raise HTTPException(status_code=409, detail="Barang pesanan ini sedang dikirim dari gudang. Tunggu sampai "
                                                    "pengirimannya selesai, lalu muat ulang.")
    try:
        return await _jalankan_batal(kunci, actor)
    except Exception as exc:
        kini = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "status": 1}) or {}
        if kini.get("status") == "cancelled":   # sudah batal: sisanya diteruskan `lanjutkan_batal`
            await _saga.mark_failed("sales_orders", order_id, str(getattr(exc, "detail", exc)))
        else:                                   # belum ada yang berubah
            await _saga.release("sales_orders", order_id, kunci[_saga.LOCK]["token"])
        raise


async def lanjutkan_batal(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T (SKM-01) — teruskan pembatalan yang prosesnya mati; permintaan yang menunggu ikut ditutup sebagai disetujui."""
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(doc["id"], "batalkan pesanan"):
        hasil = await _lanjutkan_batal(doc)
        from services import permintaan_perubahan_service as pps
        await pps.tutup_yang_mustahil(doc["id"])
        return hasil


async def _lanjutkan_batal(doc: Dict[str, Any]) -> Dict[str, Any]:
    from services import niat as _niat
    kunci = await _niat.ambil_kunci("sales_orders", doc, "order_cancel")
    n = kunci["saga_lock"]["niat"]
    pelaku = await db.users.find_one({"id": n["pelaku"].get("id") or "__none__"}, {"_id": 0, "password_hash": 0}) or {}
    actor = {**pelaku, **{k: v for k, v in n["pelaku"].items() if v}}
    hasil = await _jalankan_batal(kunci, actor)
    await tutup_permintaan(kunci["id"], n["request_id"], actor, hasil)
    return hasil


async def tutup_permintaan(order_id: str, request_id: str, actor: Dict[str, Any], hasil: Dict[str, Any]) -> None:
    """Untuk pelanjut batal dan tutup sisa: permintaan yang putusannya sedang dijalankan saat servernya mati dicatat disetujui,
    beserta audit dan kabarnya, seperti bila prosesnya tidak mati. Permintaan lain tidak disentuh."""
    from dependencies import audit
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
    req = order.get("cancel_request") or {}
    if not request_id or req.get("id") != request_id:
        return
    name, uid = _actor_name(actor), str(actor.get("id") or "")
    sendiri = bool(uid) and uid == str(req.get("requested_by_id") or "")
    final = _final(req, "approved", name, uid, "", self_approved=sendiri, result=_summary(hasil))
    if await _close(order_id, req, final, respect_marker=False):
        await _resolve(request_id, "disetujui", name)
        await audit(name, "so_cancel_request_approved", "sales_order", order_id,
                    {"request_id": request_id, "action": req.get("action"), "self_approved": sendiri, "amount": req.get("amount"),
                     "requested_by": req.get("requested_by")}, req.get("reason") or "")
        if not sendiri:
            await _notify_decided(order, final)


async def sapu_putusan(tua: str, basi: str) -> int:
    """G7-T2 — pembatalan atau tutup sisa yang sudah jalan, tetapi servernya mati tepat sebelum putusannya tercatat: dicatat sekarang,
    supaya permintaannya tidak tinggal di antrean persetujuan. Dipanggil `niat.sapu`."""
    n = 0
    async for o in db.sales_orders.find({"cancel_request.status": "pending", "cancel_request.deciding.at": {"$lt": basi, "$gt": tua},
                                         "saga_lock": {"$exists": False}, "cancel_request_id": {"$exists": True}}, {"_id": 0}):
        if o["cancel_request_id"] != o["cancel_request"]["id"]:   # penanda eksekutornya: permintaan INI yang sudah jalan
            continue
        oleh = o["cancel_request"]["deciding"]
        await tutup_permintaan(o["id"], o["cancel_request"]["id"], {"id": oleh.get("by_id"), "name": oleh.get("by")}, o)
        n += 1
    return n


async def _jalankan_batal(order: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Langkah batal di bawah kunci `order_cancel`; tiap langkah aman diulang. G7-T (SKM-01) — status berganti DULU, lalu
    tugas gudang ditutup, baru roll dilepas: tidak pernah ada pesanan hidup yang rollnya sudah bebas."""
    from dependencies import audit
    from services import atomic_claim as _saga
    from services.roll_service import release_order_rolls
    from services.sales_order_helpers import so_transition as _transition
    kunci = order[_saga.LOCK]
    n, order_id = kunci["niat"], order["id"]
    reason, request_id = n["reason"], n["request_id"]
    pengganti = bool(order.get("replacement_for_return"))
    if pengganti:
        from services import return_replacement_service as rpl
    if order["status"] != "cancelled":
        from services import ongkir_nota   # G4-A — tagihan ongkir truk yang gagal dibalik SEBELUM pesanan mati; gagal = tidak jadi batal
        await ongkir_nota.balik_untuk_pesanan(order, reason, actor)
        if pengganti:   # G6-C — saldo retur kembali SEBELUM pesanan mati; gagal = tidak jadi batal
            await rpl.kembalikan_saldo(order, "dibatalkan", actor)
        result = await _transition(order_id, [n["dari"]], "cancelled", actor["name"], "order_cancelled",
                                   {"cancel_reason": reason, "cancelled_by": actor["name"], "cancelled_at": now_iso(),
                                    # penanda eksekusi permintaan ini (bukan jalur batal lain) — dibaca `_execute_and_finalize`
                                    **({"cancel_request_id": request_id} if request_id else {})}, lepas_kunci=False)
    else:   # dilanjutkan: ekor `so_transition` yang mungkin belum jalan
        from services import billing_schedule_service as _bss, so_approvals
        result = dict(order)
        tutup = [p for p in order.get("pending_approvals") or [] if p.get("previous_status") == "pending" and p.get("status") == "cancelled"]
        await so_approvals.close_detail_docs(db, tutup, reason, actor["name"])
        await _bss.kait_aman("pesanan berubah", _bss.on_order_changed, order_id)
    result.pop(_saga.LOCK, None)
    if pengganti:   # retur langsung boleh membuat pengganti baru
        await rpl.on_replacement_cancelled(order, actor)
    # S-4 (Gelombang 2) — batalkan task picking gudang yang masih aktif utk order ini
    # (antrean gudang bersih; barang order batal tidak ikut disiapkan).
    # FIX-3b (STM-OUT-2) — lewat tabel transisi (CAS daftar-izin); eskalasi yang menunggu ikut ditutup.
    from services import outbound_task_state as _ots
    n_cancelled = await _ots.cancel_for_order(order_id, actor["name"], "SO dibatalkan")
    # FIX-3b — (STM-OUT-4) roll SELALU dilepas untuk status non-terminal mana pun, termasuk `draft` (Ganti Roll pada
    # draf dulu meninggalkan roll `reserved` untuk pesanan mati). (FLW-OUT-4) roll yang SUDAH diambil dari rak →
    # "kembalikan ke rak" (bin dikosongkan, antrean Penempatan Rak), bukan langsung tampil di bin asal yang kosong.
    picked_ids: List[str] = []
    async for t in db.wms_tasks.find({"order_id": order_id, "flow_type": "outbound",
                                      "$or": [{"status": {"$nin": ["dispatched", "cancelled", "completed"]}},
                                              {"status": "cancelled", "cancelled_at": {"$gte": kunci.get("sejak") or kunci["started_at"]}}]},
                                     {"_id": 0, "scan_log": 1, "roll_id": 1, "task_subtype": 1}):
        picked_ids += [e.get("roll_id") for e in t.get("scan_log") or []
                       if e.get("scan_type") == "pick" and e.get("roll_id")]
        if t.get("task_subtype") == "sample_cut" and t.get("roll_id"):
            picked_ids.append(t["roll_id"])
    lepas = f"batal:{kunci.get('sejak') or kunci['started_at']}"   # G7-T2 — sama setiap kali diteruskan
    for _ in range(2):   # putaran kedua: roll yang sedang dipindai saat putaran pertama lewat
        await release_order_rolls(order_id, return_to_rack_ids=picked_ids, why=f"SO dibatalkan: {reason}", kunci=lepas)
    from services import bawa_transit   # ALUR-KIRIM — yang sedang dibawa ke Transit dipulangkan ke gudang asalnya
    await bawa_transit.pesanan_batal(order_id, reason, actor)
    if order["status"] == "cancelled":   # dilanjutkan: rollnya mungkin sudah lepas semua tetapi saldonya belum dihitung
        from services.roll_service import dilepas_dari
        await dilepas_dari(order_id, lepas)
    from services.alokasi_pesanan import bagikan_ulang   # G5-B — rollnya kini bebas: pemilik janji kedatangannya menerimanya dulu
    await bagikan_ulang(order)
    from services import turunan_pesanan   # SKM-16 — SPK QC pesanan dan sesi cek muat ikut ditutup
    ditutup = await turunan_pesanan.tutup(order_id, actor, f"Pesanan dibatalkan: {reason}" if reason else "Pesanan dibatalkan")
    if any(ditutup.values()):
        await audit(actor["name"], "order_work_closed", "sales_order", order_id, ditutup)
    # S3 (pelatihan 18 Nov) — uang muka yang sudah diterima pesanan ini menjadi TITIPAN pelanggan (tanpa jurnal:
    # sama-sama 2-1400). Dulu tertinggal di pesanan mati: tidak bisa dikembalikan maupun dipakai pesanan lain.
    from services import ar_receipt_service as _ar
    try:
        result["advance_to_deposit"] = await _ar.uang_muka_pesanan_batal_ke_titipan(order_id, actor, reason)
    except Exception as exc:  # noqa: BLE001 — pesanan sudah batal; pemindahan aman diulang (dicatat untuk Finance)
        logger.error("Uang muka pesanan batal %s gagal dipindah ke titipan: %s", order_id, exc)
        result["advance_to_deposit"] = 0.0
        result["advance_to_deposit_error"] = "Uang muka pesanan ini belum terpindah ke titipan pelanggan — hubungi Finance."
    if result.get("advance_to_deposit"):
        await audit(actor["name"], "advance_moved_to_deposit", "sales_order", order_id,
                    {"amount": result["advance_to_deposit"], "customer_id": order.get("customer_id", ""),
                     "reason": reason})
    # 2026-10 — dokumen pemenuhan (transfer/PR) dari keputusan Admin Sales TIDAK ikut batal otomatis:
    # disebut di respons agar ditindaklanjuti, dan sales pemilik diberi tahu di aplikasi.
    result["open_fulfillment_refs"] = sorted({p.get("ref_number") for d in (order.get("fulfillment_decisions") or [])
                                              for p in (d.get("parts") or []) if p.get("ref_number")})
    from services.so_override_service import notify_sales
    await notify_sales(order, actor, f"{order.get('number')} dibatalkan oleh {actor['name']}",
                       f"Alasan: {reason or '-'}")
    if n_cancelled:
        await audit(actor["name"], "outbound_tasks_cancelled", "sales_order", order_id,
                    {"count": n_cancelled, "reason": "SO dibatalkan",
                     "return_to_rack": len(picked_ids)})
    # Gelombang 1 F-1 — jurnal balik otomatis bila order sudah berjurnal (best-effort).
    try:
        from services import gl_service
        await gl_service.reverse_order_journals(order_id, reason="order dibatalkan",
                                                actor_name=actor["name"])
    except Exception as exc:  # noqa: BLE001 — pesanan sudah batal; galat jurnal balik dicatat, tidak menggagalkan
        logger.error("Gagal reversal GL utk order %s: %s", order_id, exc)
    if order.get("sample_billing") == "paid" and order.get("sample_payment_status") in ("approved", "reapproval_required"):
        # FIX-3b (B2b CUT-6) — sample berbayar yang dibatalkan: status bayar tidak lagi "disetujui"; Finance diberi tahu
        # untuk pengembalian/pembatalan tagihan.
        await db.sales_orders.update_one({"id": order_id}, {"$set": {
            "sample_payment_status": "refund_pending", "sample_payment_cancelled_at": now_iso(),
            "sample_payment_cancel_reason": reason}})
        result["sample_payment_status"] = "refund_pending"
        try:
            from services import notification_service as _ns
            await _ns.create_notification(
                notif_type="sample_payment_refund", ref=f"sample_refund:{order_id}",
                title=f"Sample berbayar {order.get('number', '')} dibatalkan",
                body=f"{order.get('customer_name', '')} — pembayaran sample perlu dikembalikan/dibatalkan. Alasan: {reason}"[:400],
                severity="warning", link="sample-orders", entity_id=order.get("entity_id") or None,
                recipient_role="finance")
        except Exception:  # noqa: BLE001
            pass
    await _saga.release("sales_orders", order_id, kunci["token"])
    return result


async def _assess_cancel(order: Dict[str, Any]) -> Dict[str, Any]:
    """Batal penuh: status boleh + Faktur Pajak (409 bila tidak) · nominal dasar = `grand_total` (§5.2)."""
    await _assert_cancellable(order)
    return {"amount": float(order.get("grand_total") or 0), "excess": 0.0}


class Executor(Protocol):
    """Eksekutor aksi: `request_id` (bila eksekusi atas nama permintaan) WAJIB ditulis ke pesanan sebagai
    `cancel_request_id` pada tulisan yang mengubah pesanan — `_execute_and_finalize` membacanya untuk membedakan
    "terlanjur dieksekusi permintaan ini" dari perubahan lewat jalur lain. → hasil (dokumen pesanan sesudahnya +
    ringkasan)."""

    async def __call__(self, order_id: str, actor: Dict[str, Any], reason: str,
                       request_id: str = "") -> Dict[str, Any]: ...


class Assessor(Protocol):
    """Penilai aksi: `{"amount": nominal dasar kebijakan, "excess": uang ke titipan[, "preview"]}`; 409 bila aksi tidak
    mungkin untuk pesanan itu."""

    async def __call__(self, order: Dict[str, Any]) -> Dict[str, Any]: ...


#: Eksekutor per aksi (lihat `Executor`).
EXECUTORS: Dict[str, Executor] = {"cancel": execute_cancel,
                                  "close_remaining": _tutup_sisa.execute_close_remaining}
#: Penilai per aksi (lihat `Assessor`).
ASSESSORS: Dict[str, Assessor] = {"cancel": _assess_cancel, "close_remaining": _tutup_sisa.assess}


def _check_action(action: str) -> str:
    a = str(action or "").strip()
    if a not in EXECUTORS or a not in ASSESSORS:
        raise HTTPException(status_code=400, detail=f"Aksi '{a}' tidak dikenal atau belum tersedia.")
    return a


# ── Kapan wajib persetujuan (§5.2) ──────────────────────────────────────────────────────────────────────────────────
async def prepared_basis(order: Dict[str, Any], remaining_only: bool = False) -> bool:
    """"Barang sudah disiapkan" (§5.2, ralat R27): roll pesanan berstatus `picked`/`packed` (`ROLL_PREPARED`; batal
    penuh juga `in_transit_sales`) ATAU tugas ambil aktif yang sudah mencatat ambil (`scan_log` pick, `picked_qty > 0`)
    atau sudah `packing`/`staging`. Roll `committed` (pesanan disetujui), `reserved`, `available` bukan "disiapkan".

    `remaining_only=True` (tutup sisa) menilai bagian SISA saja: roll yang sudah berangkat (`in_transit_sales`,
    `delivered`) tidak dihitung, dan tugas aktif dihitung bila mengambil lebih dari yang sudah dikirimnya."""
    oid = (order or {}).get("id")
    if not oid:
        return False
    roll_status = {"$in": list(ROLL_PREPARED if remaining_only else ROLL_PREPARED_FULL)}
    if await db.inventory_rolls.find_one({"reserved_ref.id": oid, "status": roll_status}, {"_id": 0, "id": 1}):
        return True
    tasks = await db.wms_tasks.find(
        {"order_id": oid, "flow_type": "outbound", "status": {"$nin": list(TASK_INACTIVE)}},
        {"_id": 0, "status": 1, "picked_qty": 1, "shipped_qty": 1, "scan_log": 1}).to_list(500)
    for t in tasks:
        if t.get("status") in TASK_PREPARED:
            return True
        picked = float(t.get("picked_qty") or 0)
        if remaining_only:
            if picked > float(t.get("shipped_qty") or 0) + 1e-9:
                return True
        elif picked > 0 or any((e or {}).get("scan_type") == "pick" for e in t.get("scan_log") or []):
            return True
    return False


async def needs_approval(order: Dict[str, Any], action: str, *, amount: float,
                         excess: float = 0.0) -> Dict[str, Any]:
    """`{"needs", "basis", "amount"}`. `basis` = alasan wajib-setuju untuk layar: batal → `paid` (uang yang benar-benar masuk > 0);
    tutup sisa → `excess` (kelebihan uang ke titipan > 0); keduanya → `prepared` (`prepared_basis`, tutup sisa atas
    bagian sisa). `needs` = pengaturan `sales.cancel_approval_when` menyatakan wajib (`selalu`, atau
    `dibayar_atau_disiapkan` dengan `basis` tidak kosong) DAN Aturan Persetujuan memberi jenjang untuk `amount`."""
    from services import approval_policy_service as aps
    from services.nilai_pengaturan import nilai
    ent = (order or {}).get("entity_id") or ""
    basis: List[str] = []
    if action == "close_remaining":
        if float(excess or 0) > 0:
            basis.append("excess")
        if await prepared_basis(order, remaining_only=True):
            basis.append("prepared")
    else:
        from services.ar_allocation_service import uang_masuk
        if uang_masuk(order) > 0:
            basis.append("paid")
        if await prepared_basis(order):
            basis.append("prepared")
    when = str(await nilai("sales.cancel_approval_when", ent)).strip().lower()
    required = when == "selalu" or (when != "tidak_pernah" and bool(basis))
    amt = round(float(amount or 0), 2)
    needs = bool(required and await aps.required_levels(KIND, ent, amt))
    return {"needs": needs, "basis": basis, "amount": amt}


# ── Siapa boleh memutus (§5.3) ──────────────────────────────────────────────────────────────────────────────────────
async def _decide_check(order: Dict[str, Any], amount: float, actor: Dict[str, Any],
                        requester_id: Optional[str] = None) -> Dict[str, Any]:
    from entity_scope import allowed_entities_for
    from services import approval_policy_service as aps
    ent = order.get("entity_id") or ""
    # R26 (tinjauan akhir I2) — pembatalan SATU jenjang (A2-2: satu keputusan = final). Penyimpanan Aturan Persetujuan
    # menolak jenjang > 1 (`approval_kinds.max_levels`); baris jenjang > 1 yang terlanjur ada diabaikan (dulu aktor
    # wajib lolos SETIAP jenjang → Manajer di jenjang 1 + Direktur di jenjang 2 membuat permintaan tak bisa diputus).
    lebih = [int(lv.get("level") or 1) for lv in await aps.required_levels(KIND, ent, amount)
             if int(lv.get("level") or 1) > 1]
    if lebih:
        logger.warning("Aturan Persetujuan %s PT %s memuat jenjang %s — diabaikan: pembatalan pesanan satu jenjang "
                       "(R26). Rapikan di Pengaturan › Persetujuan › Aturan Persetujuan.", KIND, ent or "-", lebih)
    res = await aps.can_decide(KIND, ent, amount, actor, 1)
    if not res["allowed"]:
        return {"allowed": False, "message": res["message"]}
    if ent and ent not in await allowed_entities_for(actor):
        return {"allowed": False, "message": f"Pesanan {order.get('number') or ''} milik PT yang tidak Anda tangani."}
    if is_order_sales(order, actor):
        return {"allowed": False, "message": (f"Anda sales pesanan {order.get('number') or ''} — permintaan pada pesanan "
                                              "Anda sendiri diputus penyetuju lain.")}
    if requester_id and str(actor.get("id") or "") == str(requester_id):
        return {"allowed": False, "message": "Anda yang mengajukan permintaan ini — keputusannya diambil penyetuju lain."}
    return {"allowed": True, "message": ""}


async def can_decide(order: Dict[str, Any], req: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """`{"allowed", "message"}` — izin `order.approve_cancel` + rentang nominal Aturan Persetujuan + akses PT + bukan
    sales pesanan + bukan pengaju."""
    return await _decide_check(order, float((req or {}).get("amount") or 0), actor,
                               requester_id=str((req or {}).get("requested_by_id") or "") or None)


async def check(order: Dict[str, Any], action: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Untuk dialog: `{"needs_approval", "basis", "can_self_approve", "amount"}` (+ `preview` bila penilai aksi
    menyediakannya). `can_self_approve` hanya bermakna saat `needs_approval`."""
    a = _check_action(action)
    try:
        assessed = await ASSESSORS[a](order)
    except HTTPException as exc:
        if a != "close_remaining" or exc.status_code != 409:
            raise
        # R21 — dialog Tutup sisa perlu daftar penghalang: pemeriksaan melapor 200 + `preview.allowed=False`.
        # Pengajuan (`submit`) tetap lewat penilai dan tetap 409.
        return {"needs_approval": False, "basis": [], "can_self_approve": False, "amount": 0.0,
                "preview": await _tutup_sisa.preview(order)}
    v = await needs_approval(order, a, amount=assessed["amount"], excess=float(assessed.get("excess") or 0))
    can_self = bool(v["needs"]) and (await _decide_check(order, v["amount"], actor))["allowed"]
    out = {"needs_approval": v["needs"], "basis": v["basis"], "can_self_approve": can_self, "amount": v["amount"]}
    if "preview" in assessed:
        out["preview"] = assessed["preview"]
    return out


# ── Tulisan bersyarat ────────────────────────────────────────────────────────────────────────────────────────────────
def _stale_cutoff() -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=DECIDING_STALE_MINUTES)).isoformat()


def _free_marker() -> Dict[str, Any]:
    return {"$or": [{"cancel_request.deciding": {"$exists": False}},
                    {"cancel_request.deciding.at": {"$lt": _stale_cutoff()}}]}


async def _claim_new(order: Dict[str, Any], req: Dict[str, Any]) -> None:
    """Pasang permintaan baru: klaim atomik (prasyarat status sama seperti dibaca + belum ada permintaan menunggu),
    lalu tulisan akhir yang mencabut kuncinya. Kalah → 409 berpesan."""
    from services import atomic_claim as _saga
    try:
        await _saga.claim("sales_orders", order["id"], "cancel_request_submit",
                          precondition={"status": order["status"], "cancel_request.status": {"$ne": "pending"}},
                          actor=req.get("requested_by") or "", niat={})
    except HTTPException:
        cur = await db.sales_orders.find_one({"id": order["id"]}, {"_id": 0, "number": 1, "cancel_request": 1}) or {}
        if (cur.get("cancel_request") or {}).get("status") == "pending":
            raise HTTPException(status_code=409, detail=_pending_message(cur, cur["cancel_request"]))
        raise
    await db.sales_orders.update_one({"id": order["id"]}, _saga.finish_set({"cancel_request": req}))


async def lepas_pengajuan(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> None:
    """G7-T — permintaan yang prosesnya mati sebelum tersimpan tidak pernah terjadi: kuncinya saja yang dilepas."""
    from services import atomic_claim as _saga
    from services import niat as _niat
    lk = await _niat.ambil_kunci("sales_orders", doc, "cancel_request_submit")
    await _saga.release("sales_orders", lk["id"], lk[_saga.LOCK]["token"])


async def _mark_deciding(order_id: str, req_id: str, actor: Dict[str, Any]) -> str:
    token = new_id("lk")
    res = await db.sales_orders.update_one(
        {"id": order_id, "cancel_request.status": "pending", "cancel_request.id": req_id, **_free_marker()},
        {"$set": {"cancel_request.deciding": {"by": _actor_name(actor), "by_id": actor.get("id") or "",
                                              "at": now_iso(), "token": token}}})
    if not res.matched_count:
        raise HTTPException(status_code=409, detail=("Permintaan ini sudah diputus, ditarik, atau sedang diproses "
                                                     "penyetuju lain. Muat ulang untuk melihat keadaannya."))
    return token


async def _release_marker(order_id: str, req_id: str, token: str, *, drop: bool) -> None:
    """Lepas penanda milik pemanggil; `drop` = buang permintaannya sekalian (disetujui sendiri yang gagal)."""
    q = {"id": order_id, "cancel_request.id": req_id, "cancel_request.deciding.token": token}
    unset = {"cancel_request": ""} if drop else {"cancel_request.deciding": ""}
    await db.sales_orders.update_one(q, {"$unset": unset})


def _final(req: Dict[str, Any], status: str, actor_name: str, actor_id: str, note: str, **extra: Any) -> Dict[str, Any]:
    return {**_public(req), "status": status, "decided_by": actor_name, "decided_by_id": actor_id,
            "decided_at": now_iso(), "decision_note": note, **extra}


async def _close(order_id: str, req: Dict[str, Any], final: Dict[str, Any], *, token: str = "",
                 respect_marker: bool = True) -> bool:
    """Pindahkan permintaan aktif ke riwayat (bersyarat menunggu + id sama [+ penanda milik pemanggil / bebas])."""
    q: Dict[str, Any] = {"id": order_id, "cancel_request.status": "pending", "cancel_request.id": req["id"]}
    if token:
        q["cancel_request.deciding.token"] = token
    elif respect_marker:
        q.update(_free_marker())
    res = await db.sales_orders.update_one(q, {"$push": {"cancel_requests": final}, "$unset": {"cancel_request": ""}})
    return bool(res.matched_count)


def _summary(result: Dict[str, Any]) -> Dict[str, Any]:
    keys = ("status", "advance_to_deposit", "advance_to_deposit_error", "open_fulfillment_refs",
            "sample_payment_status", "closed_value", "released_qty", "tasks_cancelled", "tasks_closed")
    return {k: result.get(k) for k in keys if k in (result or {})}


def _keep_pending(exc: HTTPException, still_pending: bool) -> HTTPException:
    tail = " Permintaan tetap menunggu keputusan." if still_pending else ""
    d = exc.detail
    if isinstance(d, dict):
        d = {**d, "message": f"{d.get('message') or ''}{tail}".strip()}
    else:
        d = f"{d or 'Eksekusi gagal.'}{tail}"
    return HTTPException(status_code=exc.status_code, detail=d)   # kode asli (403/404/400…); 409 tetap 409


class _SudahTereksekusi(Exception):
    """Eksekutor gagal SESUDAH pesanan terlanjur berubah: putusan sudah dicatat `approved`; pemanggil menuntaskan
    notifikasi/audit lalu melempar ulang galat aslinya."""

    def __init__(self, final: Dict[str, Any], original: Exception) -> None:
        super().__init__(str(original))
        self.final, self.original = final, original


async def _execute_and_finalize(order_id: str, req: Dict[str, Any], actor: Dict[str, Any], token: str, note: str,
                                *, self_approved: bool) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Jalankan eksekutor aksi lalu catat putusan `approved`. Gagal → penanda dilepas, permintaan tetap menunggu
    (persetujuan) atau dibuang (disetujui sendiri: tidak pernah menunggu siapa pun), 409 berpesan."""
    name, uid = _actor_name(actor), str(actor.get("id") or "")
    try:
        result = await EXECUTORS[req["action"]](order_id, actor, req["reason"], request_id=req["id"])
    except Exception as exc:
        cur = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "status": 1, "cancel_request_id": 1}) or {}
        if cur.get("cancel_request_id") == req["id"]:
            # Pesanan TERLANJUR berubah oleh eksekusi permintaan ini (penanda `cancel_request_id` yang ditulis
            # eksekutor, bukan waktu): putusan tetap dicatat (riwayat jujur); notifikasi/audit dituntaskan pemanggil.
            final = _final(req, "approved", name, uid, note, self_approved=self_approved,
                           result={"status": cur.get("status") or "", "error": str(exc)[:300]})
            await _close(order_id, req, final, token=token)
            logger.error("Eksekusi permintaan %s pesanan %s gagal SESUDAH pesanan berubah: %s",
                         req["id"], order_id, exc)
            raise _SudahTereksekusi(final, exc) from exc
        await _release_marker(order_id, req["id"], token, drop=self_approved)
        if self_approved:
            raise
        if cur.get("status") in ("cancelled", "expired"):
            # Pesanan mati lewat jalur lain selama permintaan menunggu → permintaan ditutup, tidak ada yang dieksekusi.
            word = "dibatalkan" if cur.get("status") == "cancelled" else "kedaluwarsa"
            await void_pending(order_id, f"Pesanan sudah {word} lewat jalur lain.", name)
            raise HTTPException(status_code=409, detail=(f"Pesanan ini sudah {word} lewat jalur lain — permintaan "
                                                         "ditutup tanpa dieksekusi.")) from exc
        still = (await pending_of(order_id) or {}).get("id") == req["id"]
        if isinstance(exc, HTTPException):
            raise _keep_pending(exc, still) from exc
        logger.error("Eksekusi permintaan %s pesanan %s gagal: %s", req["id"], order_id, exc)
        raise _keep_pending(HTTPException(status_code=409, detail=FAIL_MESSAGE.get(req["action"], FAIL_MESSAGE["cancel"])),
                            still) from exc
    final = _final(req, "approved", name, uid, note, self_approved=self_approved, result=_summary(result))
    if not await _close(order_id, req, final, token=token):
        logger.error("Putusan permintaan %s pesanan %s tidak tercatat (penanda hilang)", req["id"], order_id)
    # Potret pesanan hasil eksekusi diambil SEBELUM putusan dicatat: samakan dengan yang tersimpan.
    result = {k: v for k, v in result.items() if k != "cancel_request"}
    if "cancel_requests" in result or "status" in result:
        result["cancel_requests"] = [*(result.get("cancel_requests") or []), final]
    return result, final


# ── Notifikasi (§5.8) ───────────────────────────────────────────────────────────────────────────────────────────────
async def _notify_pending(order: Dict[str, Any], req: Dict[str, Any]) -> None:
    from services import notification_service as ns
    from services.ar_allocation_service import uang_masuk
    label = ACTION_LABEL.get(req["action"], "pembatalan")
    alasan = []
    for b in req.get("approval_basis") or []:
        alasan.append(f"{BASIS_LABEL['paid']} {rupiah(uang_masuk(order))}" if b == "paid"
                      else BASIS_LABEL.get(b, b))
    wajib = f" Perlu persetujuan karena {', '.join(alasan)}." if alasan else ""
    try:
        notes = await ns.create_addressed(
            permission=("order", "approve_cancel"), entity_id=order.get("entity_id") or None,
            notif_type=NOTIF_REQUEST, ref=f"{NOTIF_REQUEST}:{req['id']}",
            title=f"Permintaan {label} {order.get('number') or ''} menunggu persetujuan",
            body=(f"{order.get('customer_name') or '-'} — {rupiah(req.get('amount') or 0)}. Diajukan "
                  f"{req.get('requested_by') or '-'}: {req.get('reason') or '-'}.{wajib}")[:400],
            severity="warning", link=LINK, action_type=ACTION_TYPE, action_id=req["id"])
        # Pengaju & sales pesanan yang memegang `order.approve_cancel` (peran kustom) tidak boleh memutus (403): tombol
        # setujui di lonceng mereka pasti gagal — notifikasinya langsung ditutup.
        mati = [n["id"] for n in notes or [] if n.get("id") and n.get("recipient_user")
                and (str(n["recipient_user"]) == str(req.get("requested_by_id") or "")
                     or is_order_sales(order, {"id": n["recipient_user"]}))]
        if mati:
            await db.notifications.update_many(
                {"id": {"$in": mati}},
                {"$set": {"read": True, "read_at": now_iso(), "resolved_at": now_iso(),
                          "resolution": "bukan penyetuju permintaan ini", "resolved_by": "system"}})
    except Exception as exc:  # noqa: BLE001 — permintaan sudah tercatat & terhitung antrean; notifikasi pelengkap
        logger.warning("Notifikasi permintaan batal %s gagal: %s", req["id"], exc)


async def _notify_gudang_berhenti(order: Dict[str, Any], final: Dict[str, Any]) -> None:
    """PP-27 (PG-1260) — disetujui: gudang yang tadinya disuruh menahan diri diberi tahu berhenti. Yang ditolak atau ditarik mendapat lagi
    gilirannya sendiri (`turn_notification_service`)."""
    from services.ubah_sebagian import kabari_gudang
    tugas = [t async for t in db.wms_tasks.find({"order_id": order["id"], "flow_type": "outbound"}, {"_id": 0, "warehouse_id": 1})]
    await kabari_gudang(tugas, entity_id=order.get("entity_id") or None, notif_type=NOTIF_DECIDED, ref=f"{NOTIF_DECIDED}:{final['id']}:gudang", severity="warning",
                        title=f"Berhenti: {order.get('number') or ''} {'dibatalkan' if final['action'] == 'cancel' else 'sisanya ditutup'}",
                        body="Barang yang belum berangkat tidak jadi dikirim. Yang sudah diambil dikembalikan ke rak.")


async def _notify_decided(order: Dict[str, Any], final: Dict[str, Any]) -> None:
    from services import notification_service as ns
    label = ACTION_LABEL.get(final["action"], "pembatalan")
    setuju = final["status"] == "approved"
    if setuju:
        await _notify_gudang_berhenti(order, final)
    users = [final.get("requested_by_id"), order.get("sales_id"),
             *[m.get("sales_id") for m in order.get("sales_team") or [] if isinstance(m, dict)]]
    users = [str(u) for u in dict.fromkeys(users) if u and str(u) != str(final.get("decided_by_id") or "")]
    if not users:
        return
    hasil = DONE_LABEL.get(final["action"], "pesanan dibatalkan") if setuju else "pesanan berjalan seperti biasa"
    catatan = f" Catatan: {final.get('decision_note')}" if final.get("decision_note") else ""
    try:
        await ns.create_addressed(
            also_users=tuple(users), entity_id=order.get("entity_id") or None,
            notif_type=NOTIF_DECIDED, ref=f"{NOTIF_DECIDED}:{final['id']}",
            title=(f"Permintaan {label} {order.get('number') or ''} "
                   f"{'disetujui' if setuju else 'ditolak'} oleh {final.get('decided_by') or '-'}"),
            body=f"{order.get('customer_name') or '-'} — {hasil}.{catatan}"[:400],
            severity="info" if setuju else "warning", link=LINK)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Notifikasi putusan permintaan batal %s gagal: %s", final["id"], exc)


async def _resolve(req_id: str, outcome: str, actor_name: str) -> None:
    from services import notification_service as ns
    await ns.resolve_action(ACTION_TYPE, req_id, outcome=outcome, actor=actor_name)


# ── Pintu ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def submit(order_id: str, action: str, actor: Dict[str, Any], reason: str) -> Tuple[int, Dict[str, Any]]:
    """Jalur masuk batal/tutup sisa (izin, kepemilikan, dan alasan sudah diperiksa pemanggil).

    200 + hasil eksekusi (tanpa persetujuan, atau disetujui sendiri — tercatat `self_approved` di `cancel_requests[]`),
    atau 202 + `{"request", "order_status", "message"}`.
    G6-B — nilai dan keadaan pesanan dibaca sesudah kunci pesanan dipegang: koreksi yang disetujui bersamaan sudah terhitung
    (nominalnya menentukan jenjang penyetuju), atau baru dinilai sesudah pesanannya batal."""
    from services.pesanan_tuntas import kunci_pesanan
    a = _check_action(action)
    async with kunci_pesanan(order_id, "ajukan pembatalan"):
        return await _ajukan(order_id, a, actor, reason)


async def _ajukan(order_id: str, a: str, actor: Dict[str, Any], reason: str) -> Tuple[int, Dict[str, Any]]:
    from dependencies import audit
    order = await _load(order_id)
    cur = order.get("cancel_request") or {}
    if cur.get("status") == "pending":
        tanda = cur.get("deciding") or {}
        if not (tanda.get("by_id") and tanda["by_id"] == cur.get("requested_by_id") == str(actor.get("id") or "")
                and str(tanda.get("at") or "") < _stale_cutoff() and not order.get("saga_lock")):
            raise HTTPException(status_code=409, detail=_pending_message(order, cur))
        # G7-T — disetujui sendiri, prosesnya mati sebelum pesanan berubah: tidak pernah menunggu siapa pun, ulangi dari awal
        await _release_marker(order_id, cur["id"], tanda["token"], drop=True)
        order = await _load(order_id)
    assessed = await ASSESSORS[a](order)
    verdict = await needs_approval(order, a, amount=assessed["amount"], excess=float(assessed.get("excess") or 0))
    name, uid = _actor_name(actor), str(actor.get("id") or "")
    if not verdict["needs"]:
        result = await EXECUTORS[a](order_id, actor, reason)
        await void_pending(order_id, f"{DONE_LABEL.get(a, 'pesanan dibatalkan').capitalize()} langsung oleh {name}.",
                           name)
        return 200, result
    req = {"id": new_id("scr"), "action": a, "status": "pending", "reason": reason,
           "requested_by": name, "requested_by_id": uid, "requested_at": now_iso(),
           "needs_approval": True, "approval_basis": list(verdict["basis"]), "amount": verdict["amount"],
           "decided_by": "", "decided_by_id": "", "decided_at": "", "decision_note": "", "self_approved": False,
           "result": {}}
    if (await _decide_check(order, verdict["amount"], actor))["allowed"]:
        token = new_id("lk")
        await _claim_new(order, {**req, "deciding": {"by": name, "by_id": uid, "at": now_iso(), "token": token}})
        audit_data = {"request_id": req["id"], "action": a, "self_approved": True, "amount": req["amount"],
                      "approval_basis": req["approval_basis"]}
        try:
            result, final = await _execute_and_finalize(order_id, req, actor, token, "", self_approved=True)
        except _SudahTereksekusi as done:   # pesanan terlanjur berubah: putusan tercatat, audit tetap ditulis
            await audit(name, "so_cancel_request_approved", "sales_order", order_id,
                        {**audit_data, "execution_error": True}, reason)
            raise done.original from done
        await audit(name, "so_cancel_request_approved", "sales_order", order_id, audit_data, reason)
        return 200, result
    await _claim_new(order, req)
    await audit(name, "so_cancel_request_submitted", "sales_order", order_id,
                {"request_id": req["id"], "action": a, "amount": req["amount"],
                 "approval_basis": req["approval_basis"]}, reason)
    await _notify_pending(order, req)
    return 202, {"request": _public(req), "order_status": order["status"], "message": MESSAGE_PENDING}


async def decide(order_id: str, actor: Dict[str, Any], decision: str, note: str) -> Dict[str, Any]:
    """Setujui (`approve`) atau tolak (`reject`, alasan wajib) permintaan yang menunggu. Setujui menjalankan eksekutor
    aksi (status & Faktur Pajak diperiksa lagi); eksekusi gagal → permintaan tetap menunggu, 409 berpesan.
    G6-B — seluruhnya sambil memegang kunci pesanan."""
    from input_rules import MAX_REASON_LEN, reason_problem
    from services.pesanan_tuntas import kunci_pesanan
    d = str(decision or "").strip().lower()
    if d not in ("approve", "reject"):
        raise HTTPException(status_code=422, detail="Keputusan harus 'approve' (setujui) atau 'reject' (tolak).")
    note = str(note or "").strip()
    if d == "reject":
        msg = reason_problem(note, label="Alasan penolakan")
        if msg:
            raise HTTPException(status_code=422, detail=msg)
    elif len(note) > MAX_REASON_LEN:
        raise HTTPException(status_code=422, detail=f"Catatan terlalu panjang (maksimal {MAX_REASON_LEN} karakter).")
    async with kunci_pesanan(order_id, "putusan pembatalan"):
        return await _putus(order_id, actor, d, note)


async def _putus(order_id: str, actor: Dict[str, Any], d: str, note: str) -> Dict[str, Any]:
    from dependencies import audit
    order = await _load(order_id)
    req = order.get("cancel_request") or {}
    if req.get("status") != "pending":
        raise HTTPException(status_code=409, detail=("Tidak ada permintaan pembatalan/tutup sisa yang menunggu keputusan "
                                                     "untuk pesanan ini — mungkin sudah diputus atau ditarik."))
    chk = await can_decide(order, req, actor)
    if not chk["allowed"]:
        raise HTTPException(status_code=403, detail=chk["message"])
    if order.get("cancel_request_id") == req["id"]:   # G7-T2 — sudah dijalankan, servernya mati sebelum putusannya tercatat
        oleh = req.get("deciding") or {}
        await tutup_permintaan(order_id, req["id"], {"id": oleh.get("by_id") or actor.get("id"), "name": oleh.get("by") or _actor_name(actor)}, order)
        kini = await _load(order_id)
        return {"request": (kini.get("cancel_requests") or [_public(req)])[-1], "order_status": kini["status"], "result": kini,
                "message": f"Permintaan ini sudah dijalankan sebelumnya — {DONE_LABEL.get(req.get('action'), 'pesanan dibatalkan')}."}
    name, uid = _actor_name(actor), str(actor.get("id") or "")
    if d == "reject":
        final = _final(req, "rejected", name, uid, note, self_approved=False)
        if not await _close(order_id, req, final):
            raise HTTPException(status_code=409, detail=("Permintaan ini sudah diputus, ditarik, atau sedang diproses "
                                                         "penyetuju lain. Muat ulang untuk melihat keadaannya."))
        await _resolve(req["id"], "ditolak", name)
        await audit(name, "so_cancel_request_rejected", "sales_order", order_id,
                    {"request_id": req["id"], "action": req.get("action")}, note)
        await _notify_decided(order, final)
        await _lanjut_lepas(order_id, actor, "permintaan batal ditolak")   # G2-A T5
        cur = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "status": 1}) or order
        return {"request": final, "order_status": cur.get("status") or order["status"],
                "message": "Permintaan ditolak — pesanan berjalan seperti biasa."}
    token = await _mark_deciding(order_id, req["id"], actor)
    audit_data = {"request_id": req["id"], "action": req.get("action"), "self_approved": False,
                  "amount": req.get("amount"), "requested_by": req.get("requested_by")}
    try:
        result, final = await _execute_and_finalize(order_id, req, actor, token, note, self_approved=False)
    except _SudahTereksekusi as done:
        # Pesanan terlanjur berubah lalu eksekutor gagal: putusan sudah tercatat `approved` — tutup notifikasi
        # "menunggu persetujuan", audit, dan beri tahu pengaju sebelum galat aslinya dilempar ulang.
        await _resolve(req["id"], "disetujui (eksekusi bergalat)", name)
        await audit(name, "so_cancel_request_approved", "sales_order", order_id,
                    {**audit_data, "execution_error": True}, note)
        await _notify_decided(order, done.final)
        raise done.original from done
    await _resolve(req["id"], "disetujui", name)
    await audit(name, "so_cancel_request_approved", "sales_order", order_id, audit_data, note)
    await _notify_decided(order, final)
    return {"request": final, "order_status": result.get("status") or "", "result": result,
            "message": f"Permintaan disetujui — {DONE_LABEL.get(req.get('action'), 'pesanan dibatalkan')}."}


async def withdraw(order_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Tarik permintaan yang menunggu (pengaju atau pemegang `order.cancel` atas pesanan itu — dijaga endpoint)."""
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(order_id, "tarik pembatalan"):
        return await _tarik(order_id, actor)


async def _tarik(order_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from dependencies import audit
    order = await _load(order_id)
    req = order.get("cancel_request") or {}
    if req.get("status") != "pending":
        raise HTTPException(status_code=409, detail="Tidak ada permintaan yang menunggu keputusan untuk ditarik.")
    name = _actor_name(actor)
    final = _final(req, "withdrawn", name, str(actor.get("id") or ""), "")
    if not await _close(order_id, req, final):
        raise HTTPException(status_code=409, detail=("Permintaan ini sudah diputus atau sedang diproses penyetuju. "
                                                     "Muat ulang untuk melihat keadaannya."))
    await _resolve(req["id"], "ditarik pengaju", name)
    await audit(name, "so_cancel_request_withdrawn", "sales_order", order_id,
                {"request_id": req["id"], "action": req.get("action")})
    await _lanjut_lepas(order_id, actor, "permintaan batal ditarik")   # G2-A T5
    cur = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "status": 1}) or order
    return {"request": final, "order_status": cur.get("status") or order["status"],
            "message": "Permintaan ditarik — pesanan berjalan seperti biasa."}


async def void_pending(order_id: str, reason: str, actor_name: str = "system") -> bool:
    """Pesanan mati lewat jalur lain (kedaluwarsa, batal langsung) → permintaan menunggu ditutup `void` beralasan.
    Aman diulang (False bila tidak ada yang menunggu)."""
    o = await db.sales_orders.find_one({"id": order_id, "cancel_request.status": "pending"},
                                       {"_id": 0, "cancel_request": 1})
    if not o:
        return False
    req = o["cancel_request"]
    if not await _close(order_id, req, _final(req, "void", actor_name, "", reason), respect_marker=False):
        return False
    await _resolve(req["id"], f"ditutup: {reason}"[:120], actor_name)
    from dependencies import audit
    await audit(actor_name, "so_cancel_request_void", "sales_order", order_id,
                {"request_id": req["id"], "action": req.get("action")}, reason)
    return True


async def list_requests(scope_q: Dict[str, Any], status: str = "pending") -> List[Dict[str, Any]]:
    """Antrean penyetuju (Ruling R1): satu baris per permintaan pada pesanan dalam cakupan `scope_q`."""
    st = str(status or "pending").strip().lower()
    if st not in STATUSES:
        raise HTTPException(status_code=400, detail=f"Status permintaan '{st}' tidak dikenal.")
    field = "cancel_request.status" if st == "pending" else "cancel_requests.status"
    rows = await db.sales_orders.find(
        {"$and": [scope_q or {}, {field: st}]},
        {"_id": 0, "id": 1, "number": 1, "customer_name": 1, "entity_id": 1, "cancel_request": 1,
         "cancel_requests": 1}).to_list(500)
    out: List[Dict[str, Any]] = []
    for o in rows:
        reqs = [o.get("cancel_request") or {}] if st == "pending" else \
            [r for r in o.get("cancel_requests") or [] if r.get("status") == st]
        for r in reqs:
            out.append({"request_id": r.get("id"), "order_id": o.get("id"), "number": o.get("number") or "",
                        "customer_name": o.get("customer_name") or "", "entity_id": o.get("entity_id") or "",
                        "action": r.get("action") or "cancel", "amount": float(r.get("amount") or 0),
                        "reason": r.get("reason") or "", "requested_by": r.get("requested_by") or "",
                        "requested_at": r.get("requested_at") or "",
                        "approval_basis": list(r.get("approval_basis") or [])})
    out.sort(key=lambda x: x["requested_at"])
    return out
