"""Trial 22 Okt 2026 (E8/E10, keputusan pemilik) — **Periksa & lepas ke gudang** dalam SATU langkah Admin Sales.

KENAPA
======
Dulu Admin Sales menekan tiga tombol beruntun — Verifikasi → Ajukan persetujuan → Konfirmasi — padahal di data acuan
"Ajukan" hampir selalu disetujui otomatis (ambang nilai mati, kredit sudah diblokir di checkout). Gerbang yang tersisa
(harga khusus / nilai / makloon) diputus Manajer, dan sesudah ACC Admin Sales masih harus kembali menekan Konfirmasi.

ATURAN BARU
===========
* Admin Sales menekan **Periksa & lepas ke gudang** sekali: kelengkapan diverifikasi, gerbang persetujuan diajukan,
  dan bila semua sudah beres pesanan langsung dilepas ke gudang (tugas ambil + WA pelanggan).
* Masih ada yang menunggu Manajer → pesanan berstatus "sudah diperiksa, menunggu ACC" dan **dilepas otomatis** begitu
  keputusan terakhir disetujui (hook di `routers/so_approvals._apply_decision`).
* "Tahan dulu" → diperiksa tetapi tidak dilepas sampai Admin Sales menekan **Lepas ke gudang** (`release_hold`).
* Harga khusus DITOLAK → sales memilih: ajukan harga lain (pengajuan baru menggantikan), **lanjut harga normal**
  (`continue_normal_price` — entri penolakan ditutup, pesanan lanjut & dilepas otomatis bila sudah diperiksa),
  atau batalkan pesanan.

Penanda di dokumen SO: `release = {requested, hold, by, at, note, released_at, waiting}` (tanpa koleksi baru).

Lapor Bayar CBD & DP (LB-T2) — pesanan wajib bayar dulu yang belum dibayar TIDAK dilepas: `try_release` menulis
`release.waiting = "bayar"` dan mengembalikan `{released: False, waiting: "bayar"}` (bukan 409). Begitu tahan dibuka
(`pay_hold_service.clear_if_paid`), `auto_release` melepas sendiri karena `release.requested` tetap berlaku.
"""
from typing import Any, Dict, Optional

from fastapi import HTTPException

from core_utils import now_iso, safe_doc
from db import db
from services import so_approvals, syarat_kirim
from services.doc_events import oleh_sistem

OPEN_FOR_REVIEW = ("reserved", "waiting_stock", "waiting_approval", "approved")
#: Pesanan yang menunggu "Periksa & lepas ke gudang". Dibaca Meja Admin Sales dan ringkasan antrean (Pusat Persetujuan, Beranda,
#: pengingat lonceng), supaya angkanya sama.
PERLU_DIPERIKSA = {"status": {"$in": list(OPEN_FOR_REVIEW)}, "release.requested": {"$ne": True}, "order_type": {"$ne": "sample"}}


async def _load(order_id: str) -> Dict[str, Any]:
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan")
    return order


async def _verification_ok(order: Dict[str, Any]) -> bool:
    from services import so_verify_service as ver
    if (order.get("verification") or {}).get("status") == "verified":
        return True
    return not await ver._config_bool(ver.CONFIG_REQUIRE_VERIFY, order.get("entity_id") or "")


def release_state(order: Dict[str, Any]) -> Dict[str, Any]:
    """Ringkasan untuk layar: diperiksa? ditahan? menunggu apa sebelum lepas?"""
    rel = order.get("release") or {}
    s = so_approvals.summarize(order)
    # G2-A T5 (M4) — permintaan batal/tutup sisa menunggu: lepas ditunda sampai diputus (alasan paling atas)
    waiting = ("batal" if (order.get("cancel_request") or {}).get("status") == "pending"
               else "ditolak" if s["has_rejected"] else "acc" if s["has_pending"]
               else "stok" if order.get("status") == "waiting_stock" or not syarat_kirim.barang_ada(order)
               # LB-T2 — disetujui tetapi wajib bayar dulu: menunggu pembayaran dicek Finance (`pay_hold_service`)
               else "bayar" if order.get("pay_hold") and order.get("status") == "approved"
               # C5 — pelanggan menunggak: menunggu pembayaran atau izin kredit Finance
               else "kredit" if order.get("credit_hold") and order.get("status") in OPEN_FOR_REVIEW else "")
    return {"requested": bool(rel.get("requested")), "hold": bool(rel.get("hold")), "waiting": waiting,
            "by": rel.get("by", ""), "at": rel.get("at", ""), "released_at": rel.get("released_at", "")}


def dilepas(res: Optional[Dict[str, Any]]) -> bool:
    """Apakah hasil `try_release`/`auto_release` berarti pesanan benar-benar dilepas ke gudang. `None` = belum;
    `{released: False, waiting: "bayar"}` = menunggu bayar (LB-T2); dokumen pesanan = dilepas."""
    return bool(res) and res.get("released", True) is not False


def tinggal_lepas(order: Dict[str, Any]) -> bool:
    """Tidak ada lagi yang ditunggu sebelum pesanan ini dilepas: yang belum turun berarti terputus (`syarat_kirim.sapu`)."""
    rel = order.get("release") or {}
    return bool(rel.get("requested") and not rel.get("hold") and order.get("status") in ("reserved", "approved")
                and not menunggu_produksi(order) and not release_state(order)["waiting"])


def menunggu_produksi(order: Dict[str, Any]) -> bool:
    """C5 — pesanan khusus yang barangnya belum ada: uang atau izin yang masuk duluan tidak melepasnya ke gudang tanpa barang. Lepasnya
    saat barangnya diterima (`special_order_phase2.on_goods_received`)."""
    return bool(order.get("source_special_order_id") and not order.get("allocations"))


async def try_release(order_id: str, actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Lepas ke gudang bila semua syarat terpenuhi; None bila belum (bukan error). Idempoten.
    LB-T2 — wajib bayar dulu & belum dibayar → `{released: False, waiting: "bayar"}` (bukan 409); pakai `dilepas()`."""
    order = await _load(order_id)
    rel = order.get("release") or {}
    if not rel.get("requested") or rel.get("hold") or order.get("status") not in ("reserved", "approved"):
        return None
    if not await _verification_ok(order) or not so_approvals.all_approved(order):
        return None
    from services.so_lifecycle_service import confirm_core, submit_core
    if order.get("status") == "reserved":
        # Belum ada gerbang yang menunggu (mis. ACC harga datang sebelum Admin Sales memeriksa): ajukan ulang supaya
        # aturan nilai/validasi tetap dievaluasi. Butuh ACC → berhenti di Menunggu persetujuan (lepas nanti otomatis).
        order = await submit_core(order, actor)
        if (order or {}).get("status") != "approved":
            return None
    from services.pay_hold_service import MenungguBayar
    from services.so_cancel_service import DiajukanBatal
    from services.syarat_kirim import BelumAdaBarang
    try:
        out = await confirm_core(order_id, actor)
    except DiajukanBatal:
        # G2-A T5 (10-DP-06, M4) — sedang diajukan batal/tutup sisa: lepas ditunda (tanpa tugas gudang); dilepas otomatis
        # bila permintaannya ditolak/ditarik (`so_cancel_service._lanjut_lepas`). `release_state.waiting = "batal"`.
        return {"released": False, "waiting": "batal"}
    except BelumAdaBarang:   # PP-28 — semua barangnya Pending: dilepas sendiri begitu barangnya ditahan (`syarat_kirim._batas_ikut`)
        return {"released": False, "waiting": "stok"}
    except MenungguBayar:
        # Jalur anggun "Periksa & lepas": pesanan pindah ke tahap "Bayar dicek Finance" dan dilepas otomatis sesudah
        # tahan dibuka (`pay_hold_service.clear_if_paid` → `auto_release`). `confirm_core` sendiri tetap menolak 409.
        await db.sales_orders.update_one({"id": order_id}, {"$set": {"release.waiting": "bayar",
                                                                    "updated_at": now_iso()}})
        return {"released": False, "waiting": "bayar"}
    return out   # `release.released_at/by` ditulis pintunya (`so_lifecycle_service._akibat_lepas`)


#: Izin yang dipegang SEMUANYA oleh penekan "Periksa & lepas ke gudang": melepas pesanan, dan memeriksa kelengkapannya.
IZIN_PERIKSA = (("order", "confirm"), ("order", "verify"))


async def _pastikan_boleh_periksa(order: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """403 bila penekan tidak memegang salah satu `IZIN_PERIKSA` (kalimatnya menyebut izin yang kurang), atau bila pesanan belum
    diperiksa dan Aturan Persetujuan "Verifikasi administratif pesanan" menunjuk peran lain (PP-02, PG-025; dulu hanya dijaga di
    cara lama `/verify` yang tidak punya tombol)."""
    from dependencies import denied, has_permission
    sudah = (order.get("verification") or {}).get("status") == "verified"
    for izin in IZIN_PERIKSA[:1] if sudah else IZIN_PERIKSA:
        if not await has_permission(actor, *izin):
            raise denied([izin])
    if not sudah:
        from services.approval_policy_service import assert_can_decide
        await assert_can_decide("so_verify", order.get("entity_id") or None, 0.0, actor)


async def wewenang_periksa(order: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Untuk layar: `{boleh, pesan, siapa}` dengan syarat yang sama dengan pintunya. `siapa` = peran yang memenuhinya."""
    from services.approval_policy_service import role_label, roles_allowed
    from services.notification_audience import roles_with_permission
    boleh, pesan = True, ""
    try:
        await _pastikan_boleh_periksa(order, actor)
    except HTTPException as exc:
        boleh, pesan = False, str(exc.detail)
    peran = [set(await roles_with_permission(*izin)) for izin in IZIN_PERIKSA]
    batas = await roles_allowed("so_verify", order.get("entity_id") or None)   # kosong = semua pemegang izinnya
    return {"boleh": boleh, "pesan": pesan, "siapa": [role_label(r) for r in sorted(peran[0] & peran[1]) if not batas or r in batas]}


async def review_and_release(order_id: str, actor: Dict[str, Any], note: str = "", hold: bool = False) -> Dict[str, Any]:
    """Satu tombol Admin Sales: verifikasi → ajukan gerbang → lepas (atau tunggu ACC / tahan). Menunggu kunci pesanannya: pembagian stok yang
    berjalan sesudah jawaban orang lain memegangnya sampai setengah detik, dan dulu penekannya langsung ditolak."""
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(order_id, "memeriksa dan melepas pesanan"):
        return await _periksa_dan_lepas(order_id, actor, note, hold)


async def _periksa_dan_lepas(order_id: str, actor: Dict[str, Any], note: str, hold: bool) -> Dict[str, Any]:
    from services import so_verify_service as ver
    order = await _load(order_id)
    if order.get("order_type") == "sample":
        raise HTTPException(status_code=409, detail="Pesanan sample diurus Admin Sample, bukan lewat meja Admin Sales.")
    if order.get("status") not in OPEN_FOR_REVIEW:
        raise HTTPException(status_code=409, detail=(
            f"Pesanan {order.get('number')} sudah dilepas/ditutup (status {order.get('status')})."))
    await _pastikan_boleh_periksa(order, actor)
    if (order.get("verification") or {}).get("status") != "verified":
        try:
            await ver.verify(order, actor, note)
        except ver.VerifyError as exc:
            raise HTTPException(status_code=409, detail={"message": str(exc), "checks": exc.checks}) from exc
    await db.sales_orders.update_one({"id": order_id}, {"$set": {
        "release": {"requested": True, "hold": bool(hold), "by": actor.get("name", ""), "by_id": actor.get("id", ""),
                    "at": now_iso(), "note": (note or "").strip()[:400]},
        "updated_at": now_iso()}})
    order = await _load(order_id)
    from services.so_lifecycle_service import submit_core
    s = so_approvals.summarize(order)
    if order.get("status") == "reserved" and (s["has_pending"] or not hold):
        # Ada gerbang menunggu → status jadi Menunggu persetujuan (antrean Manajer). Tanpa gerbang & tidak ditahan →
        # ajukan (otomatis Disetujui) lalu lepas.
        await submit_core(order, actor)
    released = None if hold else await try_release(order_id, actor)
    final = await _load(order_id)
    return {"order": final, "released": dilepas(released), "release_state": release_state(final)}


async def release_hold(order_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Lepas pesanan yang sebelumnya "Tahan dulu"."""
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(order_id, "memeriksa dan melepas pesanan"):
        return await _lepas_tahanan(order_id, actor)


async def _lepas_tahanan(order_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    order = await _load(order_id)
    if not (order.get("release") or {}).get("requested"):
        raise HTTPException(status_code=409, detail="Pesanan belum diperiksa Admin Sales — gunakan Periksa & lepas ke gudang.")
    await db.sales_orders.update_one({"id": order_id}, {"$set": {"release.hold": False, "updated_at": now_iso()}})
    if order.get("status") == "reserved":
        from services.so_lifecycle_service import submit_core
        await submit_core(await _load(order_id), actor)
    released = await try_release(order_id, actor)
    final = await _load(order_id)
    return {"order": final, "released": dilepas(released), "release_state": release_state(final)}


async def _tutup_penolakan(order: Dict[str, Any], entry: Dict[str, Any], actor: Dict[str, Any], kunci: str) -> None:
    """Entri harga khusus yang ditolak ditutup, lalu pesanan naik ke Disetujui bila itu gerbang terakhirnya."""
    from routers.so_approvals import _persist_pending
    from services.roll_service import set_order_rolls_status
    from services.sales_order_helpers import so_transition
    entry.update({"status": "cancelled", "previous_status": "rejected", "cancel_reason": "Sales lanjut dengan harga normal",
                  "cancelled_by": actor.get("name", ""), "cancelled_at": now_iso()})
    order = await _persist_pending(order["id"], order["pending_approvals"], kunci)
    if so_approvals.all_approved(order) and order.get("status") == "waiting_approval":
        approved = await so_transition(order["id"], ["waiting_approval"], "approved", actor.get("name", ""),
                                       "order_approved",
                                       {"approved_by": actor.get("name", ""), "approval_note": "Lanjut harga normal"})
        await set_order_rolls_status(order["id"], "committed")
        from services import pay_hold_service as _phs
        await _phs.start(approved, actor)   # LB-T2 — wajib bayar dulu: tahan + kode bayar sejak disetujui


async def lanjut_bila_tuntas(order_id: str, actor: Dict[str, Any], why: str) -> bool:
    """PP-27 (PG-1256) — persetujuan yang ditunggu pesanan ini habis karena barangnya diubah atau dihapus, bukan karena diputus: pesanannya
    jalan seperti saat persetujuan terakhirnya diberikan. Aman diulang. → True bila naik ke Disetujui."""
    from services.roll_service import set_order_rolls_status
    from services.sales_order_helpers import so_transition
    order = await _load(order_id)
    gugur = any(p.get("type") == "special_price" and p.get("status") == "cancelled" for p in order.get("pending_approvals") or [])
    if order.get("status") != "waiting_approval" or not gugur or not so_approvals.all_approved(order):
        return False
    naik = await so_transition(order_id, ["waiting_approval"], "approved", actor.get("name", ""), "order_approved",
                               {"approved_by": actor.get("name", ""), "approval_note": why})
    await set_order_rolls_status(order_id, "committed")
    from services import pay_hold_service as _phs
    await _phs.start(naik, actor)
    await auto_release(order_id, actor, why=why)
    return True


async def continue_normal_price(order_id: str, approval_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Harga khusus DITOLAK → sales lanjut dengan harga normal: entri penolakan ditutup (riwayat tetap), pesanan naik
    ke Disetujui bila tak ada gerbang lain, lalu dilepas otomatis bila Admin Sales sudah memeriksa."""
    from services import atomic_claim as _saga
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(order_id, "lanjut harga normal"):
        order = await _load(order_id)
        entry = next((p for p in order.get("pending_approvals") or [] if p.get("id") == approval_id), None)
        if not entry or entry.get("type") != "special_price" or entry.get("status") != "rejected":
            raise HTTPException(status_code=409, detail="Hanya harga khusus yang DITOLAK yang bisa dilanjutkan dengan harga normal.")
        kunci = (await _saga.claim_terbaca("sales_orders", order, "so_lanjut_harga_normal",
                                           actor=actor.get("name", "")))[_saga.LOCK]["token"]
        try:
            await _tutup_penolakan(order, entry, actor, kunci)
        finally:
            await _saga.release("sales_orders", order_id, kunci)
    if not await _yang_tertahan(order_id, actor, "harga normal dilanjutkan"):
        await try_release(order_id, actor)
    from dependencies import audit
    await audit(actor.get("name", ""), "so_special_price_continue_normal", "sales_order", order_id,
                {"approval_id": approval_id, "product": entry.get("product_name")})
    final = await _load(order_id)
    return {"order": final, "release_state": release_state(final)}


async def _yang_tertahan(order_id: str, trigger: Dict[str, Any], why: str) -> bool:
    """PP-28 — barangnya sudah dipesan dan hanya menunggu keputusan ini (pesanan khusus yang barangnya sudah datang, sisa pesanan yang
    sudah di gudang): tugasnya turun sekarang, tanpa menunggu "Periksa & lepas" lagi. → True bila turun."""
    return bool(syarat_kirim.tertunda(await _load(order_id)) and await syarat_kirim.lanjutkan_aman(order_id, trigger, why))


async def auto_release(order_id: str, trigger: Dict[str, Any], why: str = "ACC") -> Optional[Dict[str, Any]]:
    """Kait sesudah gerbang terakhir beres (ACC Manajer / stok backorder tiba / tahan bayar dibuka): lepas bila Admin
    Sales SUDAH meminta (`release.requested`). Belum diminta → tidak dilepas; pesanan menunggu Admin Sales seperti biasa
    (R4 LB-T2: uang yang masuk tidak melompati verifikasi Admin Sales). Kembalian = dokumen pesanan bila dilepas, selain
    itu `None` (termasuk menunggu bayar). Efek samping — kegagalan tidak boleh membatalkan keputusan yang memicunya."""
    import logging
    try:
        if await _yang_tertahan(order_id, trigger, why):
            return await _load(order_id)
        order = await _load(order_id)
        rel = order.get("release") or {}
        if syarat_kirim.tertunda(order) or not rel.get("requested") or rel.get("hold") or menunggu_produksi(order):
            return None
        actor = {"id": trigger.get("id", ""), "role": trigger.get("role", ""),
                 "name": f"{rel.get('by') or 'Admin Sales'} (otomatis sesudah {why} {trigger.get('name', '')})".strip()}
        with oleh_sistem(f"Dilepas otomatis sesudah {why}"):
            res = await try_release(order_id, actor)
        return res if dilepas(res) else None
    except Exception as exc:  # noqa: BLE001
        logging.getLogger(__name__).warning("[so_release] lepas otomatis %s gagal: %s", order_id, exc)
        return None
