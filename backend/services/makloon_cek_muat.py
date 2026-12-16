"""GRG-T4 — sesi cek muat C5 untuk kirim bahan makloon (`rfid_verify_sessions` kind `makloon_loading`)
(`docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md` §7.2, §8.1, §12 KP-10).

Cermin cek muat SO (`loading_check_service.start`/`complete`) dengan dokumen = daftar kirim (`makloon_issue_plans`):

* `mulai` — sesi terbuka daftar dikembalikan bila ada (idempoten). Bila belum: daftar disinkronkan dulu (langkah sudah
  dikirim / SPK batal → galat, tidak ada sesi), sesi disisip, lalu daftar `draft`/`checked` → `loading` (CAS `_cas`:
  status + sesi + rev yang dibaca). Kalah CAS → sesi sendiri ditutup lalu dinilai ulang (tidak ada sesi `open` yatim).
* `hitung_hasil` — MURNI. Bukti = pindaian perangkat ∪ simulasi; EPC yang hanya diketik (`manual`) bukan bukti
  (K-B3b-02). Roll daftar terbaca = dikirim; tidak terbaca = `tidak_dimuat` (tidak mengotori hasil, KP-10).
  `kembalikan` = asing kuat yang tidak dikeluarkan + pengecualian yang ditolak ERP (DS-FR4, K-RFID-12).
  `result = evidence_result(sess, clean)`, clean = tanpa `kembalikan`, tidak meluap, ≥ 1 roll daftar terbaca.
* `selesai` — sesi diklaim (INV-ATOMIC-01), harapan dihitung ulang dari roll daftar (tag aktif saat itu), daftar
  `loading` → `checked` (CAS status + sesi + rev), sesi `completed`. Daftar mati / berubah → sesi ditutup, 409.
* `batal_cek` — sesi `cancelled`, daftar `loading` → `draft`.
* `segarkan_harapan` — daftar diubah saat `loading` → harapan sesi terbuka ikut berubah.

Logika keputusan gerbang (`gate_evaluator`, `gate_txn_service`) tidak disentuh (spec §9).
"""
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import new_id, now_iso, qty_num_id
from db import db
from dependencies import audit
from input_rules import require_reason
from services import atomic_claim as _saga
from services import makloon_daftar_kirim as dk
from services import makloon_kirim_toleransi as _tol

SESSION_KIND = "makloon_loading"
KOLEKSI_SESI = "rfid_verify_sessions"   # kueri memakai `db.rfid_verify_sessions` (terbaca `verify_contract.py`)
AKSI_KLAIM = "makloon_loading_complete"
T_KALAH_MULAI = "Daftar kirim berubah saat sesi cek muat dimulai — sesi ini ditutup."
T_TIDAK_BERJALAN = "Tidak ada cek muat yang berjalan untuk daftar kirim ini."
T_PULIH = "Sesi cek muat sudah tertutup — daftar kembali draft."
T_SEDANG_SELESAI = "Cek muat ini sedang diselesaikan di handheld — tunggu sebentar lalu muat ulang."
LABEL_HASIL = {"clean": "Bersih", "simulated": "Simulasi", "with_issues": "Tidak bersih"}


def _galat(http: int, kode: str, pesan: str) -> None:
    raise HTTPException(status_code=http, detail={"code": kode, "message": pesan})


def _cek_entitas(entity_id: Optional[str], entity_ids: Optional[List[str]]) -> None:
    if entity_ids is not None and entity_id and entity_id not in entity_ids:
        _galat(403, "DI_LUAR_ENTITAS", "Daftar kirim ini milik badan usaha di luar akses Anda.")


def _milik(plan: Optional[Dict[str, Any]], sid: str) -> bool:
    """Daftar masih aktif, `loading`, dan menunjuk sesi ini."""
    return bool(plan and plan.get("aktif") and plan.get("status") == "loading" and plan.get("session_id") == sid)


def _pesan_tidak_berlaku(plan: Optional[Dict[str, Any]]) -> str:
    if not plan:
        return "Daftar kirim sesi ini tidak ditemukan — sesi cek muat ditutup tanpa hasil."
    keadaan = {"cancelled": "sudah dibatalkan", "issued": "sudah dikirim"}.get(
        plan.get("status") or "", "sudah berubah sejak cek muat dimulai")
    return f"Daftar kirim {plan.get('nomor') or plan.get('id')} {keadaan} — sesi cek muat ini ditutup tanpa hasil. " \
           "Muat ulang daftar."


def _pesan_sesi_tutup(sess: Dict[str, Any]) -> str:
    if sess.get("status") == "completed":
        return "Sesi cek muat ini sudah selesai — muat ulang daftar kirim."
    alasan = f" ({sess['cancel_reason']})" if sess.get("cancel_reason") else ""
    return f"Sesi cek muat ini sudah dibatalkan{alasan} — muat ulang daftar kirim."


async def _harapan(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Roll daftar → EPC tag AKTIF saat ini (`handheld_tasks.epc_map`). Roll tanpa tag aktif → `untagged` (KP-8: tanpa
    pengecualian label; roll itu tidak bisa terbaca, jadi berakhir di `tidak_dimuat`)."""
    from services.handheld_tasks import epc_map
    rolls = plan.get("rolls") or []
    epcs = await epc_map([r["roll_id"] for r in rolls])
    prod = await db.products.find_one({"id": plan.get("product_id") or ""}, {"_id": 0, "sku": 1, "name": 1}) or {}
    sku, nama = prod.get("sku") or "", plan.get("product_name") or prod.get("name") or ""
    expected: List[Dict[str, Any]] = []
    untagged: List[Dict[str, Any]] = []
    for r in rolls:
        epc = epcs.get(r["roll_id"])
        if epc:
            expected.append({"epc": epc, "roll_id": r["roll_id"], "roll_no": r.get("roll_no") or "", "sku": sku,
                             "product_name": nama})
        else:
            untagged.append({"roll_id": r["roll_id"], "roll_no": r.get("roll_no") or "", "reason": "tanpa tag aktif"})
    return {"expected": expected, "untagged": untagged, "untagged_count": len(untagged)}


def _sesi_baru(plan: Dict[str, Any], harap: Dict[str, Any], by: str) -> Dict[str, Any]:
    now = now_iso()
    return {"id": new_id("rvs"), "kind": SESSION_KIND, "plan_id": plan["id"], "nomor": plan.get("nomor") or "",
            "mko_id": plan.get("mko_id") or "", "mko_number": plan.get("mko_number") or "",
            "step_seq": int(plan.get("step_seq") or 0), "owner_entity_id": plan.get("entity_id") or "",
            "warehouse_id": plan.get("warehouse_id") or "", "print_job_id": None, **harap, "untagged_resolved": [],
            "scanned_epcs": [], "scan_sources": [], "missing": [], "extra": [], "status": "open",
            "created_at": now, "created_by": by, "updated_at": now, "completed_at": None}


async def _tutup(sid: str, alasan: str, by: str, token: str = "") -> None:
    """Tutup sesi `open` → `cancelled`. Tanpa `token`: hanya bila belum diklaim. Dengan `token` (klaim milik pemanggil):
    tutup + cabut kunci; sesi yang sudah ditutup pihak lain (`_tutup_sesi` daftar) hanya dilepas kuncinya."""
    tutup = {"status": "cancelled", "cancel_reason": alasan, "cancelled_by": by, "completed_at": now_iso()}
    if not token:
        await db.rfid_verify_sessions.update_one({"id": sid, "status": "open", "saga_lock": {"$exists": False}},
                                                 {"$set": tutup})
        return
    res = await db.rfid_verify_sessions.update_one({"id": sid, "status": "open", "saga_lock.token": token},
                                                   _saga.finish_set(tutup))
    if not res.modified_count:
        await _saga.release(KOLEKSI_SESI, sid, token)


async def _progres(sid: str) -> Dict[str, Any]:
    from services.rfid_print_service import _verify_progress
    return await _verify_progress(sid)


async def _mulai_loading(plan: Dict[str, Any], sess: Dict[str, Any], by: str) -> bool:
    """Daftar `draft`/`checked` → `loading` (CAS `_cas`). Dari `checked`: hasil lama ke `checks_riwayat` (≤ 20),
    persetujuan dihapus (spec §7.2)."""
    n_tag, n_tanpa = len(sess["expected"]), sess["untagged_count"]
    catatan = f"{n_tag} roll diharapkan" + (f" · {n_tanpa} roll tanpa tag aktif" if n_tanpa else "")
    ubah: Dict[str, Any] = {"status": "loading", "session_id": sess["id"], "check": None, "updated_at": now_iso()}
    dorong: Dict[str, Any] = {"history": dk._riwayat("mulai_cek", by, catatan)}
    if plan.get("status") == "checked":
        ubah["approval"] = None
        if plan.get("check"):
            dorong["checks_riwayat"] = {"$each": [plan["check"]], "$slice": -dk.MAKS_RIWAYAT_CEK}
    res = await db.makloon_issue_plans.update_one(dk._cas(plan), {"$set": ubah, "$push": dorong})
    return bool(res.modified_count)


async def _pulihkan_draft(plan: Dict[str, Any]) -> None:
    """Daftar `loading` tanpa sesi terbuka (proses mati di tengah batal cek) → `draft`; sesi baru bisa dimulai."""
    await db.makloon_issue_plans.update_one(
        {"id": plan["id"], "aktif": True, "status": "loading", "session_id": plan.get("session_id")},
        {"$set": {"status": "draft", "session_id": None, "updated_at": now_iso()},
         "$push": {"history": dk._riwayat("batal_cek", dk.SISTEM, T_PULIH)}})


async def mulai(plan_id: str, *, actor_name: str, entity_ids: List[str]) -> Dict[str, Any]:
    """Mulai (atau lanjutkan) sesi cek muat daftar → progres sesi (`_verify_progress`: dokumen sesi + `matched_count`,
    `expected_count`, `missing`, `extra`, `simulated`). Idempoten: sesi terbuka yang ada dikembalikan."""
    by = actor_name or dk.SISTEM
    plan = await dk._baca(plan_id)
    if not plan:
        dk._tidak_ada()
    _cek_entitas(plan.get("entity_id"), entity_ids)
    mko_id, seq = plan.get("mko_id") or "", int(plan.get("step_seq") or 0)
    for _ in range(3):
        plan = await dk.sinkron(plan, oleh=by)   # langkah sudah dikirim / SPK batal → daftar mati, tidak dihidupkan
        if (plan or {}).get("status") not in dk.AKTIF:
            await dk._galat_tidak_aktif(mko_id, seq)
        if plan["status"] == "loading":
            buka = await db.rfid_verify_sessions.find_one(
                {"id": plan.get("session_id") or "", "kind": SESSION_KIND, "status": "open"}, {"_id": 0, "id": 1})
            if buka:
                return await _progres(buka["id"])
            await _pulihkan_draft(plan)
        else:
            sess = _sesi_baru(plan, await _harapan(plan), by)
            await db.rfid_verify_sessions.insert_one(dict(sess))
            if await _mulai_loading(plan, sess, by):
                await audit(by, "makloon_issue_plan_check_started", dk.SUMBER_AUDIT, plan["id"], {
                    "nomor": plan.get("nomor"), "session_id": sess["id"], "status_sebelum": plan.get("status"),
                    "expected": len(sess["expected"]), "untagged": sess["untagged_count"]},
                    scope_entity_id=plan.get("entity_id") or "")
                return await _progres(sess["id"])
            await _tutup(sess["id"], T_KALAH_MULAI, by)   # kalah CAS: sesi sendiri tidak boleh tertinggal `open`
        plan = await dk._baca(plan_id)
    dk._berubah()


def hitung_hasil(plan: Dict[str, Any], sess: Dict[str, Any], rolls_now: Dict[str, Dict[str, Any]], *, pct: float,
                 target: float, nomor_epc: Optional[Dict[str, str]] = None, waktu: str = "", oleh: str = "",
                 alat: str = "") -> Dict[str, Any]:
    """MURNI (tanpa I/O) → `check` spec §8.1. `sess` = sesi dengan `expected` terkini; `rolls_now` = roll daftar
    terkini per id (`length_remaining`, `roll_no`); `nomor_epc` = EPC asing → nomor roll (tampilan `kembalikan`);
    `waktu`/`oleh`/`alat` = `checked_at`/`checked_by`/`device`."""
    from services.loading_check_service import _rejected_open
    from services.rfid_print_service import evidence_result
    nomor_epc = nomor_epc or {}
    harap = {e["epc"]: e for e in sess.get("expected") or [] if e.get("epc")}
    epc_roll = {e.get("roll_id"): epc for epc, e in harap.items()}
    scanned = set(sess.get("scanned_epcs") or [])
    proof, sim = set(sess.get("proof_epcs") or []), set(sess.get("simulated_epcs") or [])
    manual_only = set(sess.get("manual_epcs") or []) - proof - sim
    bukti = (proof | sim) - manual_only
    shipped: List[str] = []
    tidak: List[Dict[str, Any]] = []
    manifest: List[Dict[str, Any]] = []
    total = 0.0
    for r in plan.get("rolls") or []:
        rid = r.get("roll_id")
        kini = rolls_now.get(rid) or {}
        panjang = round(float(kini.get("length_remaining", r.get("length")) or 0), 2)
        epc = epc_roll.get(rid)
        if epc and epc in bukti:
            shipped.append(rid)
            manifest.append({"roll_id": rid, "length": panjang})
            total += panjang
        else:
            tidak.append({"roll_id": rid, "roll_no": kini.get("roll_no") or r.get("roll_no") or "", "length": panjang,
                          "alasan": "tanpa_tag" if not epc else ("manual" if epc in manual_only else "tidak_terbaca")})
    kembali = [{"epc": e, "roll_no": nomor_epc.get(e, ""), "sumber": "asing"}
               for e in sorted(scanned - set(harap) - manual_only)]
    pos = {k["epc"]: i for i, k in enumerate(kembali)}
    for x in _rejected_open(sess, set(harap)):   # DS-FR4 — pengecualian ditolak ERP yang masih terbuka = roll asing
        row = {"epc": x["epc"], "roll_no": x.get("roll_no") or nomor_epc.get(x["epc"], ""), "sumber": "ditolak",
               "alasan": x.get("reason") or "", "catatan": x.get("note") or "", "galat": x.get("error") or ""}
        if x["epc"] in pos:
            kembali[pos[x["epc"]]] = row
        else:
            pos[x["epc"]] = len(kembali)
            kembali.append(row)
    qty = round(total, 2)
    clean = not kembali and not sess.get("rejected_exclusions_overflow") and bool(shipped)
    bawah, atas = _tol.batas(target, pct)
    sel_qty, sel_pct = _tol.selisih(qty, target)
    return {"session_id": sess.get("id"), "result": evidence_result(sess, clean), "shipped_roll_ids": shipped,
            "shipped_qty": qty, "shipped_count": len(shipped), "tidak_dimuat": tidak, "kembalikan": kembali,
            "excluded_count": len(sess.get("excluded_reads") or []),
            "nearby_count": len(sess.get("nearby_reads") or []),
            "manifest": manifest, "dalam_toleransi": float(target) <= 0 or _tol.dalam_batas(qty, bawah, atas),
            "selisih_qty": sel_qty, "selisih_pct": sel_pct, "checked_at": waktu, "checked_by": oleh, "device": alat}


def _catatan(check: Dict[str, Any], unit: str) -> str:
    c = check
    teks = (f"{LABEL_HASIL.get(c['result'], c['result'])} · {c['shipped_count']} roll · "
            f"{qty_num_id(c['shipped_qty'])} {unit}").strip()
    if c["kembalikan"]:
        teks += f" · {len(c['kembalikan'])} roll dikembalikan"
    if c["tidak_dimuat"]:
        teks += f" · {len(c['tidak_dimuat'])} roll tidak dimuat"
    return teks


async def _hitung(plan: Dict[str, Any], sid: str, token: str, pct: float, by: str,
                  device_name: str) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Harapan dihitung ulang dari roll daftar (ditulis ke sesi yang diklaim), lalu `hitung_hasil`
    → (check, harapan)."""
    from services.handheld_range import _roll_nos
    harap = await _harapan(plan)
    now = now_iso()
    await db.rfid_verify_sessions.update_one({"id": sid, "saga_lock.token": token}, {"$set": {
        **harap, "expected_refreshed_at": now}})
    raw = await db.rfid_verify_sessions.find_one({"id": sid}, {"_id": 0, "scan_log": 0}) or {}
    sess = {**raw, **harap}   # harapan = roll daftar yang sama dengan yang di-CAS (bukan tulisan segarkan lain)
    ids = [r["roll_id"] for r in plan.get("rolls") or []]
    rolls_now = {r["id"]: r async for r in db.inventory_rolls.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "roll_no": 1, "length_remaining": 1, "status": 1})}
    nomor = await _roll_nos(sorted(set(sess.get("scanned_epcs") or []) - {e["epc"] for e in harap["expected"]}))
    order = await db.makloon_orders.find_one({"id": plan.get("mko_id")}, {"_id": 0, "steps": 1})
    target = dk._target(dk._langkah(order, plan.get("step_seq")) or {})
    return hitung_hasil(plan, sess, rolls_now, pct=pct, target=target, nomor_epc=nomor, waktu=now, oleh=by,
                        alat=device_name), harap["expected"]


async def selesai(session_id: str, *, entity_ids: List[str], actor_name: str, device_name: str = "") -> Dict[str, Any]:
    """Selesaikan sesi → `{session: {id, status, result, expected, matched, missing, extra}, result,
    makloon: {shipped_qty, shipped_count, dalam_toleransi, selisih_pct, kembalikan_count}}`; daftar → `checked`."""
    by = actor_name or dk.SISTEM
    sess = await db.rfid_verify_sessions.find_one({"id": session_id, "kind": SESSION_KIND}, {"_id": 0, "scan_log": 0})
    if not sess:
        _galat(404, "SESI_CEK_TIDAK_ADA", "Sesi cek muat makloon tidak ditemukan.")
    _cek_entitas(sess.get("owner_entity_id"), entity_ids)
    if sess.get("status") != "open":
        _galat(409, "CEK_MUAT_TIDAK_BERLAKU", _pesan_sesi_tutup(sess))
    plan = await dk._baca(sess.get("plan_id") or "")
    plan = await dk.sinkron(plan, oleh=by) if plan else None   # SPK batal / langkah terkirim → daftar & sesi ditutup
    if not _milik(plan, session_id):
        pesan = _pesan_tidak_berlaku(plan)
        await _tutup(session_id, pesan, by)
        _galat(409, "CEK_MUAT_TIDAK_BERLAKU", pesan)
    # INV-ATOMIC-01 — klaim sesi SESUDAH validasi; pindaian terlambat ditolak (`scan_session` menolak `saga_lock`).
    token = (await _saga.claim(KOLEKSI_SESI, session_id, AKSI_KLAIM, precondition={"status": "open"},
                               actor=by))["saga_lock"]["token"]
    pct = await _tol.toleransi_pct(plan.get("entity_id") or "")
    for _ in range(3):
        check, harap = await _hitung(plan, session_id, token, pct, by, device_name)
        res = await db.makloon_issue_plans.update_one(
            {"id": plan["id"], "aktif": True, "status": "loading", "session_id": session_id, "rev": plan.get("rev")},
            {"$set": {"status": "checked", "check": check, "updated_at": check["checked_at"]},
             "$push": {"history": dk._riwayat("cek_muat", by, _catatan(check, plan.get("unit") or ""))}})
        if res.modified_count:
            break
        plan = await dk._baca(plan["id"])
        if not _milik(plan, session_id):   # daftar dibatalkan / dikirim / berubah sesudah klaim → tanpa `checked`
            pesan = _pesan_tidak_berlaku(plan)
            await _tutup(session_id, pesan, by, token)
            _galat(409, "CEK_MUAT_TIDAK_BERLAKU", pesan)
    else:   # roll daftar terus berubah (rev) — kunci dilepas, sesi tetap terbuka untuk dicoba lagi
        await _saga.release(KOLEKSI_SESI, session_id, token)
        dk._berubah()
    shipped = set(check["shipped_roll_ids"])
    res = await db.rfid_verify_sessions.update_one(
        {"id": session_id, "status": "open", "saga_lock.token": token}, _saga.finish_set({
            "status": "completed", "result": check["result"], "completed_at": check["checked_at"],
            "completed_by": by, "device_name": device_name,
            "missing": [e["epc"] for e in harap if e.get("roll_id") not in shipped],
            "extra": [k["epc"] for k in check["kembalikan"]]}))
    status = "completed"
    if not res.modified_count:   # sesi ditutup pihak lain (daftar dibatalkan) sesudah daftar `checked`
        await _saga.release(KOLEKSI_SESI, session_id, token)
        status = ((await db.rfid_verify_sessions.find_one({"id": session_id}, {"_id": 0, "status": 1})) or {}).get(
            "status") or status
    await audit(by, "makloon_issue_plan_checked", dk.SUMBER_AUDIT, plan["id"], {
        "nomor": plan.get("nomor"), "session_id": session_id, "result": check["result"],
        "shipped_count": check["shipped_count"], "shipped_qty": check["shipped_qty"],
        "kembalikan_count": len(check["kembalikan"]), "tidak_dimuat_count": len(check["tidak_dimuat"]),
        "dalam_toleransi": check["dalam_toleransi"], "device": device_name},
        scope_entity_id=plan.get("entity_id") or "")
    return {"session": {"id": session_id, "status": status, "result": check["result"], "expected": len(harap),
                        "matched": check["shipped_count"], "missing": len(check["tidak_dimuat"]),
                        "extra": len(check["kembalikan"])},
            "result": check["result"],
            "makloon": {"shipped_qty": check["shipped_qty"], "shipped_count": check["shipped_count"],
                        "dalam_toleransi": check["dalam_toleransi"], "selisih_pct": check["selisih_pct"],
                        "kembalikan_count": len(check["kembalikan"])}}


async def batal_cek(mko_id: str, seq: int, *, alasan: str, actor_name: str) -> Dict[str, Any]:
    """Batalkan cek muat yang berjalan (alasan wajib): sesi `cancelled`, daftar `loading` → `draft` → `tampilan`."""
    alasan = require_reason(alasan, label="Alasan batal cek muat")
    by, seq = actor_name or dk.SISTEM, int(seq)
    plan = await dk._aktif_tersinkron(mko_id, seq, by)
    if plan.get("status") != "loading":
        _galat(409, "CEK_MUAT_TIDAK_BERJALAN", T_TIDAK_BERJALAN)
    sid, now = plan.get("session_id") or "", now_iso()
    # INV-ATOMIC-01 (CAS) — sesi `open` yang belum diklaim `selesai` → `cancelled`; kalah dari `selesai` → 409.
    ditutup = await db.rfid_verify_sessions.find_one_and_update(
        {"id": sid, "status": "open", "saga_lock": {"$exists": False}},
        {"$set": {"status": "cancelled", "cancel_reason": alasan, "cancelled_by": by, "completed_at": now}},
        projection={"_id": 0, "id": 1})
    if not ditutup:
        cur = await db.rfid_verify_sessions.find_one({"id": sid}, {"_id": 0, "status": 1}) if sid else None
        if (cur or {}).get("status") == "open":   # diklaim `selesai` (sedang diselesaikan)
            _galat(409, "CEK_MUAT_SEDANG_DISELESAIKAN", T_SEDANG_SELESAI)
    for _ in range(2):
        upd = await db.makloon_issue_plans.update_one(
            {"id": plan["id"], "aktif": True, "status": "loading", "session_id": plan.get("session_id")},
            {"$set": {"status": "draft", "session_id": None, "updated_at": now},
             "$push": {"history": dk._riwayat("batal_cek", by, alasan)}})
        if upd.modified_count:
            break
        kini = await dk._baca(plan["id"])
        if (kini or {}).get("status") not in dk.AKTIF:
            await dk._galat_tidak_aktif(mko_id, seq)
        # GRG-T5 — CAS meleset, daftar masih aktif tetapi bukan `loading` dengan sesi ini (C5 baru saja
        # menyelesaikan cek, atau klik ganda): tidak ada cek muat yang dibatalkan → 409 tanpa audit.
        if not _milik(kini, plan.get("session_id") or ""):
            _galat(409, "CEK_MUAT_TIDAK_BERJALAN", T_TIDAK_BERJALAN)
    else:
        _galat(409, "CEK_MUAT_TIDAK_BERJALAN", T_TIDAK_BERJALAN)
    await audit(by, "makloon_issue_plan_check_cancelled", dk.SUMBER_AUDIT, plan["id"], {
        "nomor": plan.get("nomor"), "session_id": sid, "alasan": alasan},
        reason=alasan, scope_entity_id=plan.get("entity_id") or "")
    return await dk.tampilan(await dk._baca(plan["id"]))


async def segarkan_harapan(plan: Dict[str, Any]) -> None:
    """Roll daftar berubah saat `loading` → `expected`/`untagged` sesi terbuka ikut berubah (CAS `status: open`, tanpa
    syarat `saga_lock`: `selesai` yang sedang berjalan menilai ulang lewat CAS `rev` daftar)."""
    if not plan or plan.get("status") != "loading" or not plan.get("session_id"):
        return None
    harap = await _harapan(plan)
    now = now_iso()
    await db.rfid_verify_sessions.update_one(
        {"id": plan["session_id"], "kind": SESSION_KIND, "status": "open"},
        {"$set": {**harap, "expected_refreshed_at": now, "updated_at": now}})
    return None
