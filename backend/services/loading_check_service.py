"""FASE R4 — FINAL LOADING CHECK: sweep handheld vs manifest SO sebelum naik mobil.

Memakai koleksi `rfid_verify_sessions` yang sama (kind="loading_check") agar tidak
ada mesin kembar. Hasil terakhir disimpan di `sales_orders.loading_check`; dispatch
DIBLOKIR bila ada sesi terbuka atau hasil terakhir tidak bersih.

PREP-D2 (K-GDG-02/03) — gedung bermode gate dengan gate OUT tertaut: kebijakan "wajib cek muat" dipenuhi gate
(validasi per trip sesudah SJ terbit); cek muat handheld tetap tersedia sebagai cadangan dan hasilnya tetap mengikat.
"""
from typing import Any, Dict, List, Optional, Set

from fastapi import HTTPException

from db import db
from core_utils import new_id, now_iso, safe_doc

# FIX-10 (B3a SSOT-1) — status ROLL yang dipegang pesanan (`roll_service.RELEASABLE_HELD_STATUSES`). `allocated` milik
# `sales_orders.allocations[].status`, bukan status roll — dulu bocor ke daftar ini.
from services.roll_service import RELEASABLE_HELD_STATUSES as _HELD  # noqa: E402
EXPECTED_STATUSES = list(_HELD)
# DS-T20 — bukti radio C5 di sesi cek muat (ditulis `handheld_range.record`), dibaca layar hasil cek muat web.
RADIO_FIELDS = ("scan_ranges", "excluded_reads", "nearby_reads")


def _open_q(order_id: str, warehouse_id: Optional[str]) -> Dict[str, Any]:
    """G3 V3-WMS-02 — sesi per pengiriman (SO + gudang); sesi SO-lama (tanpa gudang) tetap menahan."""
    q: Dict[str, Any] = {"kind": "loading_check", "order_id": order_id, "status": "open"}
    if warehouse_id:
        q["warehouse_id"] = {"$in": [warehouse_id, None]}
    return q


def _result_for(so: Optional[Dict[str, Any]], warehouse_id: Optional[str]) -> Optional[Dict[str, Any]]:
    so = so or {}
    if warehouse_id and (so.get("loading_checks") or {}).get(warehouse_id):
        return so["loading_checks"][warehouse_id]
    lc = so.get("loading_check")
    if lc and lc.get("warehouse_id") and lc["warehouse_id"] != warehouse_id:
        return None  # hasil gudang lain tidak berlaku untuk pengiriman ini
    return lc


async def _save_result(order_id: str, warehouse_id: Optional[str], lc: Dict[str, Any]) -> None:
    s: Dict[str, Any] = {"loading_check": lc}
    if warehouse_id:
        s[f"loading_checks.{warehouse_id}"] = lc
    await db.sales_orders.update_one({"id": order_id}, {"$set": s})


async def _expected_rolls(order_id: str, warehouse_id: Optional[str] = None) -> List[Dict[str, Any]]:
    q: Dict[str, Any] = {"reserved_ref.type": "sales_order", "reserved_ref.id": order_id,
                         "status": {"$in": EXPECTED_STATUSES}, "length_remaining": {"$gt": 0}}
    if warehouse_id:
        q["warehouse_id"] = warehouse_id
    return await db.inventory_rolls.find(q, {
        "_id": 0, "id": 1, "roll_no": 1, "rfid_tag_id": 1, "product_id": 1, "status": 1,
        "length_remaining": 1, "warehouse_id": 1}).to_list(2000)


async def _snapshot(order_id: str, warehouse_id: Optional[str]) -> Dict[str, Any]:
    """Roll SO (gudang ini) yang diharapkan naik + EPC tag aktifnya SAAT INI (dipakai start & complete)."""
    rolls = await _expected_rolls(order_id, warehouse_id)
    tag_ids = [r["rfid_tag_id"] for r in rolls if r.get("rfid_tag_id")]
    tags = {t["id"]: t for t in await db.rfid_tags.find(
        {"id": {"$in": tag_ids}, "status": "active"}, {"_id": 0}).to_list(2000)}
    expected, untagged = [], []
    for r in rolls:
        t = tags.get(r.get("rfid_tag_id"))
        if t:
            expected.append({"epc": t["epc"], "roll_id": r["id"], "roll_no": r.get("roll_no", ""),
                             "sku": t.get("sku", ""), "product_name": t.get("product_name", "")})
        else:  # RF-05 — tanpa tag / tag nonaktif / retired / tag_id menggantung
            untagged.append({"roll_id": r["id"], "roll_no": r.get("roll_no", ""),
                             "reason": "tag tidak aktif" if r.get("rfid_tag_id") else "tanpa tag"})
    return {"rolls": rolls, "expected": expected, "untagged": untagged}


async def start(order_id: str, scope_ids: List[str], actor_name: str,
                warehouse_id: Optional[str] = None) -> Dict[str, Any]:
    so = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "id": 1, "number": 1,
                                                           "entity_id": 1})
    if not so:
        raise HTTPException(status_code=404, detail="SO tidak ditemukan")
    if so.get("entity_id") and so["entity_id"] not in scope_ids:
        raise HTTPException(status_code=403, detail="SO di luar entitas Anda")
    existing = await db.rfid_verify_sessions.find_one(_open_q(order_id, warehouse_id), {"_id": 0})
    if existing:
        return safe_doc(existing)
    from services.roll_service import assert_cut_identity_ready
    # WM-02 + G3 V3-WMS-02 — potong & tag anak hanya diperiksa untuk gudang pengiriman ini
    await assert_cut_identity_ready(order_id, warehouse_id=warehouse_id or "")
    snap = await _snapshot(order_id, warehouse_id)
    rolls, expected, untagged = snap["rolls"], snap["expected"], snap["untagged"]
    if not rolls:
        raise HTTPException(status_code=400, detail=(
            "Tidak ada roll ter-alokasi untuk SO ini" + (" di gudang ini" if warehouse_id else "") + " (pick dulu)."))
    sess = {
        "id": new_id("rvs"), "kind": "loading_check", "order_id": order_id,
        "so_number": so.get("number", ""), "print_job_id": None,
        "owner_entity_id": so.get("entity_id"), "warehouse_id": warehouse_id or None,
        "expected": expected, "scanned_epcs": [], "missing": [], "extra": [],
        "untagged_count": len(untagged), "untagged": untagged, "untagged_resolved": [], "scan_sources": [],
        # Peringatan dini: roll expected yang BELUM committed akan lolos check tapi
        # tertahan saat dispatch (ship_order_rolls hanya kirim roll committed).
        "not_committed_count": sum(1 for r in rolls
                                   if r.get("status") == "reserved"),
        "status": "open", "created_at": now_iso(), "created_by": actor_name,
        "completed_at": None,
    }
    await db.rfid_verify_sessions.insert_one(dict(sess))
    return safe_doc(sess)


async def complete(session_id: str, scope_ids: List[str]) -> Dict[str, Any]:
    from services.rfid_print_service import _verify_progress
    prog = await _verify_progress(session_id)
    if prog.get("kind") != "loading_check":
        raise HTTPException(status_code=400, detail="Bukan sesi loading check")
    if prog.get("owner_entity_id") and prog["owner_entity_id"] not in scope_ids:
        raise HTTPException(status_code=403, detail="Sesi di luar entitas Anda")
    if prog["status"] != "open":
        raise HTTPException(status_code=400, detail="Sesi sudah selesai")
    # INV-ATOMIC-01 — klaim sesi (status open) SESUDAH validasi, sebelum SO ditulis; finish_set.
    from services import atomic_claim as _saga
    from services.rfid_print_service import evidence_result
    await _saga.claim("rfid_verify_sessions", session_id, "loading_check_complete",
                      precondition={"status": "open"})
    # FIX-3b (FLW-OUT-6) — "yang diharapkan" dihitung ULANG saat selesai: tag yang ditulis selama sesi (C72 "tulis
    # EPC" di depan truk) tidak lagi dihitung "lebih"/"tanpa tag". Dulu dipotret sekali saat mulai.
    snap = await _snapshot(prog["order_id"], prog.get("warehouse_id"))
    await db.rfid_verify_sessions.update_one({"id": session_id}, {"$set": {
        "expected": snap["expected"], "untagged": snap["untagged"], "untagged_count": len(snap["untagged"]),
        "expected_refreshed_at": now_iso()}})
    prog = await _verify_progress(session_id)  # RF-10 — snapshot sesudah klaim; scan terlambat ditolak
    unresolved = [u for u in prog.get("untagged", []) if u["roll_id"] not in set(prog.get("untagged_resolved") or [])]
    # FIX-3b (K-B3b-02) — EPC yang hanya DITEMPEL/diketik (sumber manual) bukan bukti fisik: dihitung belum terbaca.
    raw = await db.rfid_verify_sessions.find_one({"id": session_id}, {"_id": 0, "manual_epcs": 1, "proof_epcs": 1,
                                                                       "simulated_epcs": 1, "excluded_reads": 1, "nearby_reads": 1,
                                                                       "rejected_exclusions": 1, "rejected_exclusions_overflow": 1})
    manual_only = set((raw or {}).get("manual_epcs") or []) - set((raw or {}).get("proof_epcs") or [])         - set((raw or {}).get("simulated_epcs") or [])
    exp_epcs = {e["epc"] for e in prog.get("expected") or []}
    missing_proof = sorted(set(prog["missing"]) | (exp_epcs & manual_only))
    extra = [e for e in prog["extra"] if e not in manual_only]
    # DS-FR4 (K-RFID-12, gagal-tertutup) — pengecualian yang ditolak ERP & tidak diganti yang sah = roll asing.
    rejected, overflow = _rejected_open(raw, exp_epcs), bool((raw or {}).get("rejected_exclusions_overflow"))
    extra += [r["epc"] for r in rejected if r["epc"] not in extra]
    # RF-07 — sesi berisi scan simulasi → 'simulated' (bukan bukti fisik; dispatch tetap terblokir)
    clean = evidence_result(prog, not missing_proof and not extra and not unresolved and not overflow)
    if clean == "with_issues" and manual_only and not prog["missing"] and not unresolved             and not (set(prog["extra"]) - manual_only) and not rejected and not overflow:
        clean = "manual_unverified"
    prog["missing"], prog["extra"] = missing_proof, extra
    wh = prog.get("warehouse_id")
    manifest = await _manifest(prog["order_id"], wh)  # RF-06 — hasil terikat roll+panjang saat check
    now = now_iso()
    await _save_result(prog["order_id"], wh, {
        "session_id": session_id, "result": clean, "warehouse_id": wh,
        "matched": prog["matched_count"], "expected": prog["expected_count"],
        "missing": prog["missing"], "extra": prog["extra"], "untagged_unresolved": unresolved,
        "scan_sources": prog.get("scan_sources") or [], "manifest": manifest, "checked_at": now,
        **_radio_result(raw, rejected, overflow)})
    await db.rfid_verify_sessions.update_one({"id": session_id}, _saga.finish_set({
        "status": "completed", "result": clean, "missing": prog["missing"],
        "extra": prog["extra"], "completed_at": now}))
    return await _verify_progress(session_id)


EXCLUDED_KEYS = ("epc", "roll_no", "reason", "note", "by", "at", "device_name")
REJECTED_KEYS = EXCLUDED_KEYS + ("error",)


def _rejected_open(raw: Optional[Dict[str, Any]], own: Set[str]) -> List[Dict[str, Any]]:
    """DS-FR4 — pengecualian ditolak ERP yang masih terbuka (`handheld_range` menghapus yang sudah diganti pengecualian
    sah): satu per EPC (catatan terakhir); EPC milik dokumen bukan roll asing."""
    out: Dict[str, Dict[str, Any]] = {}
    for x in (raw or {}).get("rejected_exclusions") or []:
        if x.get("epc") and x["epc"] not in own:
            out[x["epc"]] = {k: x.get(k) or "" for k in REJECTED_KEYS}
    return list(out.values())


def _radio_result(raw: Optional[Dict[str, Any]], rejected: List[Dict[str, Any]], overflow: bool) -> Dict[str, Any]:
    """DS-FR3 (ulasan akhir I2) — hasil tersimpan (penentu boleh kirim) menyebut pengecualian operator C5: jumlah
    dikeluarkan / roll di sekitar + daftar ringkas (roll, alasan, catatan, siapa, kapan, alat). "Bersih" yang dicapai
    dengan mengeluarkan bacaan merah terbaca beda dari bersih murni di SO, pengiriman, dan jejak roll.
    DS-FR4 — juga pengecualian yang ditolak ERP (dihitung roll asing → TIDAK BERSIH): jumlah + daftar (+ galat)."""
    ex, nb = (raw or {}).get("excluded_reads") or [], (raw or {}).get("nearby_reads") or []
    return {"excluded_count": len(ex), "nearby_count": len(nb),
            "excluded": [{k: x.get(k) or "" for k in EXCLUDED_KEYS} for x in ex],
            "rejected_exclusion_count": len(rejected), "rejected_exclusions": rejected,
            **({"rejected_exclusions_overflow": True} if overflow else {})}


async def scan_label(session_id: str, code: str, scope_ids: List[str], reason: str = "",
                     actor: str = "") -> Dict[str, Any]:
    """RF-05 + W2-REQ-08 — roll tanpa tag hanya lolos lewat PENGECUALIAN berizin
    (`wms.untagged_override`, dicek router) dengan alasan; label = no. roll."""
    from input_rules import reason_problem   # FIX-3b — K-14 dihitung HURUF
    reason = (reason or "").strip()
    if reason_problem(reason):
        raise HTTPException(status_code=422, detail=(
            "Roll tanpa tag wajib RFID — pengecualian lewat label butuh alasan (min. 5 huruf)."))
    sess = await db.rfid_verify_sessions.find_one({"id": session_id, "kind": "loading_check"}, {"_id": 0})
    if not sess:
        raise HTTPException(status_code=404, detail="Sesi loading check tidak ditemukan")
    if sess.get("owner_entity_id") and sess["owner_entity_id"] not in scope_ids:
        raise HTTPException(status_code=403, detail="Sesi di luar entitas Anda")
    norm = (code or "").strip().upper()
    hit = next((u for u in sess.get("untagged", []) if (u.get("roll_no") or "").strip().upper() == norm), None)
    if not hit:
        raise HTTPException(status_code=400, detail=f"Label '{code}' bukan roll tanpa-tag pada sesi ini.")
    res = await db.rfid_verify_sessions.update_one({"id": session_id, "status": "open", "saga_lock": {"$exists": False}},
                                                   {"$addToSet": {"untagged_resolved": hit["roll_id"]},
                                                    "$push": {"untagged_exceptions": {
                                                        "roll_id": hit["roll_id"], "roll_no": hit.get("roll_no", ""),
                                                        "reason": reason, "by": actor, "at": now_iso()}}})
    if res.matched_count != 1:
        raise HTTPException(status_code=400, detail="Sesi sudah selesai")
    return await db.rfid_verify_sessions.find_one({"id": session_id}, {"_id": 0})


async def _manifest(order_id: str, warehouse_id: Optional[str] = None) -> List[Dict[str, Any]]:
    return sorted(({"roll_id": r["id"], "length": round(float(r.get("length_remaining") or 0), 2)}
                   for r in await _expected_rolls(order_id, warehouse_id)), key=lambda x: x["roll_id"])


async def warehouse_policy(warehouse_id: Optional[str]) -> str:
    wh = await db.warehouses.find_one({"id": warehouse_id}, {"_id": 0, "loading_check_policy": 1}) if warehouse_id else None
    return (wh or {}).get("loading_check_policy") or "optional"


async def override(order_id: str, reason: str, actor: str, warehouse_id: Optional[str] = None) -> Dict[str, Any]:
    """RF-04 — pengecualian berizin (wms.approve): dispatch tanpa sweep RFID, tetap terikat manifest."""
    from input_rules import require_reason   # FIX-3b — K-14 dihitung HURUF
    reason = require_reason(reason, label="Alasan override loading check")
    if await db.rfid_verify_sessions.find_one(_open_q(order_id, warehouse_id), {"_id": 0, "id": 1}):
        raise HTTPException(status_code=400, detail="Masih ada sesi loading check terbuka — selesaikan dulu.")
    lc = {"session_id": None, "result": "override", "reason": reason, "by": actor,
          "warehouse_id": warehouse_id or None,
          "manifest": await _manifest(order_id, warehouse_id), "checked_at": now_iso()}
    await _save_result(order_id, warehouse_id, lc)
    return lc


async def simulation_on(order_id: str) -> bool:
    """UAT v3 — `wms.rfid_simulation` (per PT pesanan): tag & scan simulasi sah tanpa perangkat RFID."""
    so = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "entity_id": 1})
    from services.config_resolver import value_of
    try:
        return bool(await value_of("wms.rfid_simulation", {"entity_id": (so or {}).get("entity_id") or ""}))
    except Exception:   # noqa: BLE001 — registry belum termuat: anggap mati (aman)
        return False


async def simulate_tags(order_id: str, warehouse_id: Optional[str], scope_ids: List[str], actor: str) -> Dict[str, Any]:
    """UAT v3 — buat tag RFID aktif (EPC dari sistem, `simulated=True`) untuk roll SO di gudang ini yang belum bertag."""
    if not await simulation_on(order_id):
        raise HTTPException(status_code=409, detail=(
            "Mode simulasi RFID tidak aktif untuk badan usaha pesanan ini — nyalakan di Pusat Pengaturan "
            "(Stok & Satuan → Mode simulasi RFID) atau cetak tag nyata."))
    from services import rfid_service
    q: Dict[str, Any] = {"reserved_ref.type": "sales_order", "reserved_ref.id": order_id,
                         "status": {"$in": EXPECTED_STATUSES}, "length_remaining": {"$gt": 0}}
    if warehouse_id:
        q["warehouse_id"] = warehouse_id
    rolls = await db.inventory_rolls.find(q, {"_id": 0, "id": 1, "roll_no": 1, "rfid_tag_id": 1}).to_list(2000)
    live = {t["id"] for t in await db.rfid_tags.find(
        {"id": {"$in": [r["rfid_tag_id"] for r in rolls if r.get("rfid_tag_id")]},
         "status": {"$in": list(rfid_service.LIVE_TAG_STATUSES)}}, {"_id": 0, "id": 1}).to_list(2000)}
    made = []
    for r in rolls:
        if r.get("rfid_tag_id") in live:
            continue
        if r.get("rfid_tag_id"):   # tag lama sudah pensiun → lepas dulu supaya bisa di-encode ulang
            await db.inventory_rolls.update_one({"id": r["id"], "rfid_tag_id": r["rfid_tag_id"]},
                                                {"$set": {"rfid_tag_id": None, "updated_at": now_iso()}})
        tag = await rfid_service.encode_tag(r["id"], scope_ids, actor_name=actor)
        await db.rfid_tags.update_one({"id": tag["id"]}, {"$set": {"simulated": True}})
        made.append({"roll_id": r["id"], "roll_no": r.get("roll_no", ""), "epc": tag["epc"]})
    return {"order_id": order_id, "warehouse_id": warehouse_id, "created": made, "count": len(made)}


async def untagged_rolls(order_id: str, warehouse_id: Optional[str] = None) -> List[str]:
    """W2-REQ-08 — no. roll SO (gudang ini) yang belum punya tag RFID aktif."""
    q: Dict[str, Any] = {"reserved_ref.type": "sales_order", "reserved_ref.id": order_id,
                         "status": {"$in": EXPECTED_STATUSES}, "length_remaining": {"$gt": 0}}
    if warehouse_id:
        q["warehouse_id"] = warehouse_id
    rolls = await db.inventory_rolls.find(q, {"_id": 0, "roll_no": 1, "rfid_tag_id": 1}).to_list(2000)
    tag_ids = [r["rfid_tag_id"] for r in rolls if r.get("rfid_tag_id")]
    active = {t["id"] for t in await db.rfid_tags.find(
        {"id": {"$in": tag_ids}, "status": "active"}, {"_id": 0, "id": 1}).to_list(2000)}
    return [r.get("roll_no", "") for r in rolls if r.get("rfid_tag_id") not in active]


async def so_alloc_rolls(order_id: str) -> List[Dict[str, Any]]:
    """Roll alokasi TERBARU sebuah SO: roll utuh (`reserved_ref`) + roll potong (`length_reservations`)."""
    # Cek UI UAT v3 (S6) — termasuk roll yang SUDAH diambil/dikemas (belum terkirim): dulu hanya 'reserved', sehingga
    # SPK QC pesanan tidak bisa dibuat setelah gudang mengambil barang, padahal kirim menunggu QC (buntu).
    return await db.inventory_rolls.find(
        {"$or": [{"reserved_ref.id": order_id, "status": {"$in": EXPECTED_STATUSES}},
                 {"length_reservations": {"$elemMatch": {"ref.id": order_id, "status": {"$in": ["reserved", "committed"]}}}}]},
        {"_id": 0}).to_list(2000)


async def qc_uncovered(order_id: str) -> List[str]:
    """Roll alokasi terbaru yang belum tercakup SPK QC pesanan yang lulus (mode seluruh)."""
    docs = await db.inspections.find({"kind": "sales_order", "ref_doc_id": order_id, "status": {"$in": ["done", "closed"]}},
                                     {"_id": 0, "decision": 1, "lines.roll_id": 1}).sort("finished_at", 1).to_list(50)
    latest: Dict[str, bool] = {}   # keputusan TERAKHIR per roll — QC ulang yang ditolak membatalkan lulus lama
    for d in docs:
        for ln in d.get("lines") or []:
            latest[ln.get("roll_id")] = d.get("decision") in ("terima", "turun_grade")
    return [r["id"] for r in await so_alloc_rolls(order_id) if not latest.get(r["id"])]


async def qc_request_guard(order_id: str) -> None:
    """L05 LN-050-T01 — SO yang minta QC di checkout tidak boleh berangkat sebelum SPK QC pesanan selesai & lulus,
    dan (mode seluruh) semua roll alokasi terbaru sudah diperiksa."""
    so = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "qc_request": 1, "number": 1})
    qr = (so or {}).get("qc_request") or {}
    if qr.get("mode") not in ("full", "sampling"):
        return
    docs = await db.inspections.find({"kind": "sales_order", "ref_doc_id": order_id, "status": {"$in": ["done", "closed"]}},
                                     {"_id": 0, "decision": 1, "lines.roll_id": 1, "finished_at": 1}
                                     ).sort("finished_at", -1).to_list(50)
    passed = [d for d in docs if d.get("decision") in ("terima", "turun_grade")]
    # Keputusan TERAKHIR yang menentukan: QC ulang yang ditolak membatalkan kelulusan sebelumnya.
    if not passed or qr.get("status") == "failed" or (docs and docs[0].get("decision") not in ("terima", "turun_grade")):
        raise HTTPException(status_code=400, detail=(
            f"Pesanan {so.get('number', '')} meminta QC ({'seluruh roll' if qr['mode'] == 'full' else 'sampling'}) — "
            "kirim menunggu SPK QC pesanan selesai & diterima."))
    if qr["mode"] == "full":
        missing = await qc_uncovered(order_id)
        if missing:
            await db.sales_orders.update_one({"id": order_id}, {"$set": {"qc_request.status": "required"}})
            raise HTTPException(status_code=400, detail=(
                f"{len(missing)} roll alokasi terbaru belum di-QC (alokasi berubah sesudah QC) — buat SPK QC pesanan lagi."))


async def dispatch_guard(order_id: Optional[str], warehouse_id: Optional[str] = None) -> None:
    """Blokir dispatch bila loading check terbuka / tidak bersih / basi (RF-06) / wajib tapi tidak ada (RF-04)."""
    if not order_id:
        return
    # F-10 (keputusan owner Q-02) — termin CBD/DP: belum dibayar sesuai termin & tanpa pengecualian berizin → 409
    # (dapat dimatikan per PT lewat `finance.dispatch_payment_gate`).
    from services import dispatch_payment_gate
    await dispatch_payment_gate.guard(order_id)
    # CR-T3 — titik periksa `surat_jalan` (`ar.periksa_kredit_surat_jalan`, bawaan mati) SESUDAH gerbang bayar, SEBELUM
    # pemeriksaan muat/RFID (logika gerbang RFID tidak diubah): "Tahan kredit" → 409 walau titiknya mati.
    from services import credit_gate
    await credit_gate.gate_checkpoint(order_id, credit_gate.SURAT_JALAN)
    # BTP-3 (A2-4) — pesanan yang sedang diajukan batal/tutup sisa tidak boleh berangkat sebelum diputus.
    from services import so_cancel_service
    await so_cancel_service.assert_not_pending(order_id)
    await qc_request_guard(order_id)
    from services.cutting_service import pending_handoffs   # L06 LN-061 — potong → Admin Cutting → kirim
    waiting = await pending_handoffs(order_id)
    if waiting:
        raise HTTPException(status_code=400, detail=(
            f"{len(waiting)} hasil potong sample belum diterima Admin Cutting ({', '.join(w for w in waiting if w) or '-'}) — "
            "serahkan ke Admin Cutting dulu sebelum kirim."))
    from services import roll_ditolak_pesanan   # G3-C — roll yang sudah disiapkan lalu ditolak MD Quality/QC
    await roll_ditolak_pesanan.periksa_kirim(order_id, warehouse_id)
    if await db.rfid_verify_sessions.find_one(_open_q(order_id, warehouse_id), {"_id": 0, "id": 1}):
        raise HTTPException(status_code=400, detail="Final Loading Check masih berjalan — selesaikan dulu sebelum kirim.")
    so = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "loading_check": 1, "loading_checks": 1})
    lc = _result_for(so, warehouse_id)
    if not lc:
        # PREP-D2 (K-GDG-02/03) — gedung bermode GATE dengan gate OUT tertaut: gate = alat utama yang memvalidasi
        # barang keluar per trip SESUDAH SJ terbit (sesi dokumen K-RFID-10); cek muat handheld menjadi CADANGAN
        # (opsional — bila dijalankan, hasilnya tetap mengikat di bawah). Syarat roll bertag tetap berlaku.
        gate_out = await _gate_validates_out(warehouse_id)
        if await warehouse_policy(warehouse_id) == "required" and not gate_out:
            raise HTTPException(status_code=400, detail=(
                "Gudang ini mewajibkan Final Loading Check sebelum kirim — jalankan check (RFID / scan label) "
                "atau minta override berizin dengan alasan."))
        # W2-REQ-08 — semua roll wajib bertag aktif; tanpa check, roll tanpa tag tidak boleh berangkat.
        untagged = await untagged_rolls(order_id, warehouse_id)
        if untagged:
            raise HTTPException(status_code=400, detail=(
                f"{len(untagged)} roll belum bertag RFID aktif ({', '.join(untagged[:5])}) — cetak/verifikasi tag, "
                "atau jalankan Final Loading Check dengan pengecualian berizin."))
        return
    sim_complete = not (lc.get("missing") or lc.get("extra") or lc.get("untagged_unresolved"))
    if lc.get("result") == "simulated" and not (sim_complete and await simulation_on(order_id)):
        raise HTTPException(status_code=400, detail=(
            "Final Loading Check hanya berisi scan SIMULASI — bukan bukti fisik. Ulangi dengan handheld/scan "
            "nyata atau minta override berizin dengan alasan."))
    if lc.get("result") == "manual_unverified":
        raise HTTPException(status_code=400, detail=(
            "Final Loading Check hanya berisi EPC yang DITEMPEL/diketik manual — bukan bukti fisik. Pindai dengan "
            "handheld (perangkat) atau minta override berizin dengan alasan."))
    if lc.get("result") not in ("clean", "override", "simulated"):
        raise HTTPException(status_code=400, detail=(
            f"Final Loading Check TIDAK BERSIH (missing {len(lc.get('missing') or [])}, "
            f"extra {len(lc.get('extra') or [])}, roll tanpa tag belum diverifikasi {len(lc.get('untagged_unresolved') or [])})"
            " — ulangi check atau perbaiki muatan sebelum kirim."))
    # RF-06 — roll siap kirim sekarang harus subset manifest saat check (roll & panjang sama).
    checked = {m["roll_id"]: m["length"] for m in (lc.get("manifest") or [])}
    changed = [m["roll_id"] for m in await _manifest(order_id, warehouse_id) if checked.get(m["roll_id"]) != m["length"]]
    if lc.get("manifest") is None or changed:
        raise HTTPException(status_code=400, detail=(
            "Alokasi/roll berubah sesudah Final Loading Check"
            + (f" ({len(changed)} roll baru/berubah)" if changed else " (hasil lama tanpa manifest)")
            + " — ulangi check sebelum kirim."))

async def gate_out_state(warehouse_id: Optional[str]) -> Dict[str, Any]:
    """FIX-3b (RFID-12) — gedung gate membebaskan wajib cek muat HANYA bila minimal satu reader OUT yang tertaut
    `enabled` dan SEHAT (tidak berhenti membaca, laporan/telemetry tidak basi — aturan `rfid_v2_health`). Reader
    nonaktif/offline → kembali wajib cek muat handheld (K §10 opsi a: gate padam → SOP handheld). Dulu cukup
    konfigurasi profil + pasangan, walau reader mati."""
    from services import gate_txn_service as _gt
    try:
        pol = await _gt.gate_policy(warehouse_id) if warehouse_id else None
    except Exception:   # noqa: BLE001 — profil gedung tak terbaca: perilaku lama (handheld)
        pol = None
    ids = list((pol or {}).get("device_ids_out") or [])
    if not (pol and pol.get("effective_mode") == "gate" and ids):
        return {"configured": False, "healthy": False, "reason": ""}
    from services import rfid_v2_health as _hl
    problems = []
    async for d in db.rfid_devices.find({"id": {"$in": ids}}, {"_id": 0, "api_key": 0, "api_key_hash": 0}):
        if d.get("enabled") is False:
            problems.append(f"{d.get('code') or d['id']}: nonaktif")
            continue
        try:
            bad = [r for r in await _hl.evaluate(d) if r["active"] and r["rule"] in ("READER_STOPPED", "TELEMETRY_STALE")]
        except Exception as exc:   # noqa: BLE001 — kesehatan tak terbaca = tidak dianggap sehat
            bad = [{"message": f"kesehatan tidak terbaca ({exc})"}]
        if not bad:
            return {"configured": True, "healthy": True, "reason": ""}
        problems.append(f"{d.get('code') or d['id']}: {bad[0].get('message')}")
    return {"configured": True, "healthy": False,
            "reason": "Reader gate OUT tidak sehat (" + "; ".join(problems or ["perangkat tidak ditemukan"])
                      + ") — cek muat handheld kembali WAJIB."}


async def _gate_validates_out(warehouse_id: Optional[str]) -> bool:
    return (await gate_out_state(warehouse_id))["healthy"]


async def status_for_order(order_id: str, warehouse_id: Optional[str] = None) -> Dict[str, Any]:
    open_sess = await db.rfid_verify_sessions.find_one(_open_q(order_id, warehouse_id), {"_id": 0})
    so = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "loading_check": 1, "loading_checks": 1})
    last = _result_for(so, warehouse_id)
    # G3 V3-WMS-02 — SO menampilkan agregat progres per pengiriman/gudang, bukan satu status global
    by_wh = [{"warehouse_id": w, "result": r.get("result"), "matched": r.get("matched"),
              "expected": r.get("expected"), "checked_at": r.get("checked_at"),
              "excluded_count": r.get("excluded_count") or 0, "nearby_count": r.get("nearby_count") or 0,   # DS-FR3 (I2)
              "rejected_exclusion_count": r.get("rejected_exclusion_count") or 0}                         # DS-FR4
             for w, r in ((so or {}).get("loading_checks") or {}).items()]
    log, done = [], None
    if last and last.get("session_id"):  # riwayat scan sesi terakhir (siapa, kapan, dari perangkat apa)
        done = await db.rfid_verify_sessions.find_one({"id": last["session_id"]}, {
            "_id": 0, "scan_log": 1, **{k: 1 for k in RADIO_FIELDS}})
        log = (done or {}).get("scan_log") or []
    # DS-T20 (spec §14) — bukti radio C5 sesi: jangkauan dipakai, bacaan dikeluarkan beralasan, roll di sekitar.
    if last:
        last = {**last, **{k: (done or {}).get(k) or [] for k in RADIO_FIELDS}}
    if open_sess:
        open_sess = {**open_sess, **{k: open_sess.get(k) or [] for k in RADIO_FIELDS}}
    return {"open_session": safe_doc(open_sess) if open_sess else None, "last_result": last,
            "last_scan_log": log, "by_warehouse": by_wh,
            # UAT v3 — layar Barang Keluar menawarkan [Buat tag simulasi] bila mode aktif & ada roll tanpa tag
            "rfid_simulation": await simulation_on(order_id),
            "untagged_rolls": await untagged_rolls(order_id, warehouse_id),
            "ditolak": await _ditolak(order_id, warehouse_id),
            # PREP-D2 — gedung bergate: cek muat handheld opsional (cadangan), gate OUT memvalidasi per trip.
            # FIX-3b (RFID-12) — hanya bila reader OUT sehat; selain itu alasan ditampilkan.
            **await _gate_view(warehouse_id)}


async def _ditolak(order_id: str, warehouse_id: Optional[str]) -> List[Dict[str, Any]]:
    """G3-C — roll pesanan ini yang sedang ditahan (ditolak MD Quality/QC), untuk layar muat dan surat jalan."""
    from services.roll_ditolak_pesanan import tanda_banyak
    rolls = await _expected_rolls(order_id, warehouse_id)
    t = await tanda_banyak(r["id"] for r in rolls)
    return [{"roll_id": r["id"], "roll_no": r.get("roll_no") or "", **t[r["id"]]} for r in rolls if r["id"] in t]


async def _gate_view(warehouse_id: Optional[str]) -> Dict[str, Any]:
    st = await gate_out_state(warehouse_id)
    return {"gate_out_primary": st["healthy"], "gate_out_configured": st["configured"],
            "gate_out_reason": st["reason"]}


async def cancel(session_id: str, scope_ids: List[str], reason: str, actor: str) -> Dict[str, Any]:
    """FIX-3b (FLW-OUT-6) — batalkan sesi cek muat yang masih terbuka (salah mulai / muatan berubah) dengan alasan
    K-14. Dulu sesi `open` hanya bisa diselesaikan (hasil tidak bersih) — dan menahan dispatch."""
    from input_rules import require_reason
    reason = require_reason(reason, label="Alasan batal cek muat")
    sess = await db.rfid_verify_sessions.find_one({"id": session_id, "kind": "loading_check"}, {"_id": 0})
    if not sess:
        raise HTTPException(status_code=404, detail="Sesi loading check tidak ditemukan")
    if sess.get("owner_entity_id") and sess["owner_entity_id"] not in scope_ids:
        raise HTTPException(status_code=403, detail="Sesi di luar entitas Anda")
    res = await db.rfid_verify_sessions.update_one(
        {"id": session_id, "status": "open", "saga_lock": {"$exists": False}},
        {"$set": {"status": "cancelled", "cancel_reason": reason, "cancelled_by": actor, "completed_at": now_iso()}})
    if not res.modified_count:
        raise HTTPException(status_code=409, detail="Sesi sudah selesai / sedang diselesaikan.")
    return await db.rfid_verify_sessions.find_one({"id": session_id}, {"_id": 0})
