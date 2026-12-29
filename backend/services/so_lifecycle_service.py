"""Inti siklus SO yang dipakai bersama rute & `so_release_service` (Trial 22 Okt 2026, E8): **ajukan persetujuan**
(`submit_core`) dan **konfirmasi / lepas ke gudang** (`confirm_core`). Dipindah dari `routers/sales_orders_extra.py`
supaya "Periksa & lepas ke gudang" memakai logika yang SAMA dengan tombol lama (tanpa salinan)."""
import asyncio
import logging
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import now_iso, rupiah, safe_doc, strip_cost_fields
from db import db
from dependencies import audit
from services import atomic_claim as _saga
from services import pay_hold_service as _phs
from services import syarat_kirim as _syarat
from services import masa_tahan, pegangan, so_approvals
from services.config_service import evaluate_approval, get_effective_settings
from services.fulfillment_status import create_outbound_tasks_for_order, recompute_so_status
from services.roll_service import set_order_rolls_status
from services.sales_order_helpers import so_transition as _transition

logger = logging.getLogger(__name__)


async def submit_core(order: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Inti "Ajukan persetujuan" (dipakai rute & `so_release_service` — Trial 22 Okt E8: Periksa & lepas ke gudang)."""
    order_id = order["id"]
    # Fase 1B — re-evaluasi kebutuhan approval dari matriks (configurable) basis grand_total
    amount = float(order.get("grand_total", order.get("total_amount", 0)) or 0)
    appr = await evaluate_approval("sales_order", amount, order.get("entity_id"))
    settings_eff = await get_effective_settings(order.get("entity_id"))
    require_val = so_approvals.require_validation_default(settings_eff)
    summ = so_approvals.summarize(order)
    # F5/RBAC — SO WAJIB divalidasi admin/manager (default). Tidak ada auto-approve oleh sales.
    needs = bool(appr["requires_approval"] or summ["has_pending"] or require_val)
    req_role = appr["required_role"] or summ["required_role"] or ("manager" if require_val else "")
    # Pastikan ada entri 'nilai' sebagai penanda validasi bila belum ada approval spesifik.
    pa = list(order.get("pending_approvals") or [])
    if needs and not any(p.get("type") == "nilai" and p.get("status") == "pending" for p in pa) \
            and not any(p.get("type") in ("kredit", "special_price", "makloon") and p.get("status") == "pending" for p in pa):
        pa.append(so_approvals.make_approval(
            "nilai", required_role=req_role or "manager",
            reason="Validasi admin atas pesanan." if not appr["requires_approval"]
                   else f"Nilai order {rupiah(amount)} memerlukan persetujuan.",
            requested_by=actor["name"], requested_by_id=actor["id"], amount=amount,
        ))
    # G5-C — satu penekan pada satu waktu: "Lepas" yang sedang melepas roll memegang kunci pesanan yang sama, jadi pesanan
    # tidak bisa disetujui di tengahnya (dulu keduanya dijawab berhasil). Kunci dicabut `_transition`; gagal → dilepas di sini.
    # G2-C — hanya bila isinya masih seperti yang dinilai di atas: pengajuan kredit/harga khusus yang baru masuk dulu tertimpa.
    # P2-B — dipanggil dari dalam pengisian stok yang memegang kunci pesanan ini: kunci itu yang dipakai dan tidak dilepas di sini.
    # Dulu ditolak "sedang diproses", jadi pesanan yang menunggu stok tidak pernah dilepas otomatis begitu barangnya tiba.
    sendiri = pegangan.token("sales_orders", order_id)
    kunci = "" if sendiri else (await _saga.claim_terbaca("sales_orders", order, "order_submitted", actor=actor["name"]))[_saga.LOCK]["token"]
    try:
        # Bersyarat status: penekan kedua yang datang sesudah pesanan diajukan tidak menimpa daftar persetujuannya
        # (perubahan status di bawah menolaknya dengan 409).
        await db.sales_orders.update_one({"id": order_id, "status": {"$in": ["reserved", "waiting_stock"]}}, {"$set": {
            "pending_approvals": pa,
            "approval_required": needs,
            "required_approval_role": req_role,
            "approval_amount": amount, "updated_at": now_iso(),
            **await masa_tahan.ubahan(order, {**order, "pending_approvals": pa}),   # PP-28 (C32) — mulai menunggu keputusan
        }})
        if needs:
            return strip_cost_fields(
                await _transition(order_id, ["reserved", "waiting_stock"], "waiting_approval", actor["name"],
                                  "order_submitted", {"required_approval_role": req_role}, lepas_kunci=not sendiri),
                actor.get("role"))
        # Validasi nonaktif & di bawah ambang → auto-approve + hard-commit roll
        result = await _transition(order_id, ["reserved"], "approved", actor["name"],
                                   "order_auto_approved",
                                   {"approval_note": "Auto-approve (validasi nonaktif, di bawah threshold)"}, lepas_kunci=not sendiri)
    except HTTPException:
        if kunci:
            await _saga.release("sales_orders", order_id, kunci)
        raise
    await set_order_rolls_status(order_id, "committed")
    # LB-T2 — wajib bayar dulu (CBD/DP): tahan sebelum gudang + kode bayar sejak disetujui (B1).
    if await _phs.start(result, actor):
        result = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0})) or result
    return strip_cost_fields(result, actor.get("role"))


async def confirm_core(order_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Inti "Konfirmasi / lepas ke gudang" (dipakai rute & `so_release_service`)."""
    # FASE E-8 (E8.13) — gerbang VERIFIKASI ADMINISTRATIF (bawaan HIDUP sejak T1 2026-06).
    # Sengaja diperiksa SEBELUM transisi: kalau pesanan sudah jadi `confirmed`,
    # tugas gudang lahir dan penolakan sesudahnya tidak lagi menolong siapa pun.
    _pre = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if _pre:
        # G2-A T5 (10-DP-06, M4) — pesanan yang sedang diajukan batal/tutup sisa tidak dilepas ke gudang (tugas gudang
        # yang lahir akan langsung tertahan pintu BTP-3); "Periksa & lepas" menundanya (`waiting: "batal"`).
        from services import so_cancel_service as _scs
        await _scs.assert_not_pending_lepas(order_id)
        # Urutan mengikuti dokumen training: verifikasi Admin Sales dulu (E8.13),
        # baru persetujuan manajer, baru konfirmasi.
        from services import so_verify_service as _verify
        await _verify.assert_ready_to_confirm(_pre)
        # T1 (audit training 2026-06) — persetujuan manajer TIDAK boleh dilompati:
        # pesanan yang masih menunggu keputusan (nilai/kredit/validasi) tidak boleh
        # langsung `confirmed` dari `reserved`/`waiting_approval`.
        if _pre.get("status") != "approved" and (
                _pre.get("approval_required") or not so_approvals.all_approved(_pre)):
            raise HTTPException(
                status_code=409,
                detail=(f"Pesanan {_pre.get('number')} belum disetujui manajer "
                        f"(status: {_pre.get('status')}). Ajukan/tunggu persetujuan "
                        "nilai & kredit dulu — konfirmasi hanya untuk pesanan berstatus "
                        "Disetujui."))
    # Syarat bayar (CR-T3 kredit, LB-T2 bayar dulu) dinilai pintunya sendiri, di dalam kunci pesanan (C5): yang wajib bayar dulu →
    # `MenungguBayar`, ditangkap "Periksa & lepas" (`try_release`, bukan galat); yang menunggak → "Tahan kredit" lalu 409.
    await lepas_ke_gudang(order_id, actor, dari=["approved", "waiting_approval", "reserved"], catatan="order_confirmed")
    return await _kabari_dilepas(order_id, actor)


# ── Pintu ke gudang ─────────────────────────────────────────────────────────────────────────
AKSI_LEPAS = "order_confirm"


async def lepas_ke_gudang(order_id: str, actor: Dict[str, Any], *, dari: List[str], catatan: str,
                          isian: Optional[Dict[str, Any]] = None, rincian: Optional[Dict[str, Any]] = None) -> None:
    """P2-B — pesanan (juga pesanan contoh) menjadi `confirmed` beserta semua tugas ambilnya. Statusnya ditulis bersama kunci dan
    niatnya; server yang mati di tengah tugas-tugasnya diteruskan penyapu (`lanjutkan_lepas`). Dulu sisanya tidak pernah lahir:
    pesanan 3 barang dengan 1 tugas dianggap terkirim penuh dan ditagih penuh.

    C5 — satu-satunya pintu masuk gudang, jadi syarat bayarnya dinilai di sini, sesudah kuncinya didapat (`syarat_kirim`). PP-28 —
    begitu juga persetujuan yang belum diputus dan permintaan batal, untuk SEMUA pemicunya (tombol, uang masuk, stok tiba, pesanan khusus)."""
    from services import niat
    from services.pesanan_tuntas import kunci_pesanan
    kunci = _saga.kunci_baru(AKSI_LEPAS, actor["name"], {"pelaku": niat.pelaku(actor), "catatan": catatan, "rincian": rincian or {}})
    async with kunci_pesanan(order_id, "lepas ke gudang"):   # G6-B — tugas gudang lahir dari alokasi yang tidak sedang
        # diubah koreksi pesanan
        await _syarat.pastikan_lepas(order_id, dari, actor)
        for jeda in (*_saga.JEDA_TUNGGU, None):   # pengisian stok yang sedang menyimpan pesanan ini ditunggu sebentar
            try:
                order = await _transition(order_id, dari, "confirmed", actor["name"], catatan, isian or {}, rincian=rincian, kunci=kunci)
                break
            except HTTPException as exc:
                if jeda is None or not _saga.sedang_dikunci(exc):
                    raise
            await asyncio.sleep(jeda)
        await niat.akibat("sales_orders", order, _akibat_lepas)


async def lanjutkan_lepas(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Pelanjut `lepas_ke_gudang` (`niat.PELANJUT_KUNCI`)."""
    from services import niat
    from services.pesanan_tuntas import kunci_pesanan
    n = doc[_saga.LOCK]["niat"]
    async with kunci_pesanan(doc["id"], "meneruskan lepas ke gudang"):
        await niat.teruskan("sales_orders", doc, AKSI_LEPAS, _akibat_lepas)
    if n["catatan"] == "order_confirmed":
        await _kabari_dilepas(doc["id"], n["pelaku"])
    return {"order_id": doc["id"]}


async def _akibat_lepas(order: Dict[str, Any], n: Dict[str, Any]) -> None:
    """Semua yang mengikuti status `confirmed`; tiap langkah aman diulang dari awal."""
    order_id, nama = order["id"], n["pelaku"]["name"]
    jejak = {"entity_type": "sales_order", "entity_id": order_id}
    if not await db.audit_logs.find_one({**jejak, "action": n["catatan"]}, {"_id": 1}):
        await audit(nama, n["catatan"], "sales_order", order_id, {"status": "confirmed", **n["rincian"]})
    # LB-T2 — sudah dilepas ke gudang: penanda tahan bayar (bila masih ada, mis. dibayar lewat Uang Masuk) dicabut.
    await _phs.drop(order_id)
    await create_outbound_tasks_for_order(order_id, nama, lengkapi=True, lolos=True)   # C5 — dinilai sebelum statusnya ditulis
    jumlah = await db.wms_tasks.count_documents({"order_id": order_id, "flow_type": "outbound"})
    if jumlah and not await db.audit_logs.find_one({**jejak, "action": "outbound_tasks_auto_created"}, {"_id": 1}):
        await audit(nama, "outbound_tasks_auto_created", "sales_order", order_id, {"tasks_count": jumlah})
    await recompute_so_status(order_id)
    await db.sales_orders.update_one({"id": order_id, "release.requested": True, "release.released_at": {"$in": [None, ""]}}, {"$set": {
        "release.released_at": now_iso(), "release.released_by": nama}})
    if n["catatan"] == "sample_forwarded_to_warehouse":   # pesanan contoh: bayarnya sudah beres sebelum sampai di sini
        return
    # PM-T2 — pesanan bayar-dulu mendapat kode bayar (idempoten) SEBELUM dokumen dikirim otomatis, supaya Konfirmasi
    # Pesanan yang terkirim sudah memuat instruksi bayar. Gagal = dicatat; pesanan tetap terkonfirmasi.
    try:
        from services import payment_code_service as _pcs
        segar = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0})) or {}
        await _pcs.ensure_for_order(segar, percent=await _phs.persen_kode(segar))   # LB-T2
    except Exception as exc:  # noqa: BLE001
        logger.warning("[confirm_order] kode bayar %s gagal dibuat: %s", order_id, exc)
    # CR-T2 (K-16) — jadwal tagihan lahir (+ baris uang muka bila termin ber-DP); gagal = dicatat, pesanan tetap
    # terkonfirmasi (dibangun ulang kait berikutnya atau `scripts/build_billing_schedule.py`).
    from services import billing_schedule_service as _bss
    await _bss.kait_aman("konfirmasi", _bss.on_order_confirmed, order_id)


async def _kabari_dilepas(order_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Fase 5 — auto-kirim WhatsApp bila ada aturan aktif (best-effort, sesudah kuncinya lepas supaya tidak terkirim dua kali)."""
    final = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    try:
        from services import delivery_service as _ds
        await _ds.dispatch_event("sales_order", order_id, "confirmed", (final or {}).get("entity_id"), actor["name"])
    except Exception as exc:  # noqa: BLE001
        logger.warning("[confirm_order] efek samping gagal diabaikan: %s", exc)  # KN-C10
    return final
