"""GRG-T5 — jenis tugas handheld C5 `outbound_makloon` ("Keluar · Makloon"): cek muat daftar kirim bahan makloon
(`docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md` §8.1, §11).

* Dokumen = daftar kirim (`makloon_issue_plans`, `doc_id = plan.id`). Sesi = `rfid_verify_sessions` kind
  `makloon_loading` (`makloon_cek_muat`: `mulai`, `selesai`).
* Pindai dan radio memakai jalur cek muat yang SUDAH ADA (`handheld_sync._batch_session` → `rfid_print_service.
  scan_session`, `handheld_range` K-RFID-12/13): tidak ada logika pindai kembar di sini. Label (roll tanpa tag) tidak
  dipakai jenis ini (KP-8).
* Daftar disinkronkan (`makloon_daftar_kirim.sinkron`) setiap kali dibaca C5 — daftar tugas, snapshot, batch,
  Selesaikan — jadi SPK yang dibatalkan / langkah yang dikirim lewat jalur lain menutup daftar & sesinya SEBELUM bukti
  dinilai (Review Focus 4: batch berikutnya = konflik `DOC_CLOSED`, tidak ada stok bergerak).
* Tugas ini hanya merekam bukti; kirim bahan tetap dari web (`makloon_order.issue`).
* APK lama (spec §11): daftar `kinds` yang dikirim ke klien yang versinya DIKETAHUI < `MAKLOON_MIN_APP` tidak memuat
  jenis ini (`saring`) — APK 0.2.0-lab memilih tab Tugas dari ringkasan tanpa memeriksa jenis yang dikenalnya.
"""
import re
from typing import Any, Dict, List, Optional, Tuple

from core_utils import qty_num_id, safe_doc
from db import db
from dependencies import audit
from services import makloon_cek_muat as cm
from services import makloon_daftar_kirim as dk
from services import makloon_kirim_toleransi as _tol
from services.handheld_core import HandheldCtx, err

KIND = "outbound_makloon"
STATUS_LABEL = {"draft": "Siap muat", "loading": "Sedang dicek", "checked": "Sudah dicek · tunggu kirim di ERP",
                "issued": "Sudah dikirim", "cancelled": "Dibatalkan"}
TUGAS = ("draft", "loading")   # `checked` tinggal menunggu Kirim bahan di ERP — bukan pekerjaan C5 lagi
_PROYEKSI = {"_id": 0, "history": 0, "checks_riwayat": 0, "saran": 0}
MAKLOON_MIN_APP = "0.3.0"   # APK pertama yang mengenal jenis ini (Task 7: versionName 0.3.0-lab)
_VERSI = re.compile(r"^\s*[vV]?(\d+)(?:\.(\d+))?(?:\.(\d+))?")


# ─── Kompatibilitas APK lama ──────────────────────────────────────────────────
def versi(v: Any) -> Optional[Tuple[int, int, int]]:
    """Awalan angka versi ("0.2.0-lab" → (0, 2, 0), "0.3" → (0, 3, 0)); tak terbaca / kosong → None (tidak
    diketahui)."""
    m = _VERSI.match(str(v or ""))
    return tuple(int(x or 0) for x in m.groups()) if m else None   # type: ignore[return-value]


def apk_lama(app_version: Any) -> bool:
    """True hanya bila versi DIKETAHUI dan < `MAKLOON_MIN_APP`; versi tidak diketahui (klien non-APK, uji) → False."""
    v = versi(app_version)
    return v is not None and v < versi(MAKLOON_MIN_APP)


async def versi_app(ctx: HandheldCtx, op: Optional[Dict[str, Any]] = None) -> str:
    """Versi APK klien: yang dilaporkan permintaan ini (`op` dari /session/start) → laporan terakhir alat
    (`handheld_app_version`, ditulis /device/config yang dipanggil APK setiap aplikasi mulai — tetap benar sesudah APK
    diperbarui tanpa login ulang) → sesi operator terbuka alat + pengguna ini."""
    if op and op.get("app_version"):
        return str(op["app_version"])
    if ctx.device.get("handheld_app_version"):
        return str(ctx.device["handheld_app_version"])
    from services.handheld_core import OPS
    s = await db[OPS].find({"device_id": ctx.device["id"], "user_id": ctx.user["id"], "ended_at": None},
                           {"_id": 0, "app_version": 1}).sort("started_at", -1).limit(1).to_list(1)
    return str((s[0] if s else {}).get("app_version") or "")


def saring_jenis(kinds: List[Dict[str, Any]], app_version: Any) -> List[Dict[str, Any]]:
    """Daftar `kinds` untuk klien: tanpa jenis ini bila APK lama; selain itu apa adanya (isi & urutan jenis lama
    tetap)."""
    return [k for k in kinds if k.get("code") != KIND] if apk_lama(app_version) else kinds


def saring(out: Dict[str, Any], app_version: Any) -> Dict[str, Any]:
    """Jawaban ber-`kinds` (`/device/config`, `/me`, `/session/start`) → `kinds` disaring `saring_jenis`."""
    if isinstance(out.get("kinds"), list):
        out["kinds"] = saring_jenis(out["kinds"], app_version)
    return out


def _judul(plan: Dict[str, Any]) -> str:
    return f"{plan.get('makloon_name') or 'Mitra makloon'} · {plan.get('product_name') or plan.get('product_id') or ''}"


def _aktif_di(order: Optional[Dict[str, Any]], plan: Dict[str, Any]) -> bool:
    """SPK tidak batal dan langkah masih `pending` (syarat `sinkron` membiarkan daftar apa adanya)."""
    step = dk._langkah(order, plan.get("step_seq"))
    return bool(order and step and order.get("status") != "cancelled" and step.get("status") == "pending")


async def _batas(plan: Dict[str, Any], order: Optional[Dict[str, Any]] = None,
                 pcts: Optional[Dict[str, float]] = None) -> Dict[str, float]:
    """Target SPK langkah + toleransi PT saat dibaca (tidak disimpan di daftar, spec §7.1). `pcts` = singgahan
    toleransi per PT selama satu daftar tugas."""
    if order is None:
        order = await db.makloon_orders.find_one({"id": plan.get("mko_id")}, {"_id": 0, "steps": 1})
    target = dk._target(dk._langkah(order, plan.get("step_seq")) or {})
    ent, pcts = plan.get("entity_id") or "", {} if pcts is None else pcts
    if ent not in pcts:
        pcts[ent] = await _tol.toleransi_pct(ent)
    pct = pcts[ent]
    bawah, atas = _tol.batas(target, pct)
    return {"target": target, "pct": pct, "bawah": bawah, "atas": atas}


# ─── Daftar tugas ─────────────────────────────────────────────────────────────
async def list_tasks(ctx: HandheldCtx, kind: str, limit: int) -> List[Dict[str, Any]]:
    """Daftar `draft`/`loading`/`checked` di gudang perangkat ∩ lokasi pengguna, PT pengguna (spec §8.1)."""
    plans = await db.makloon_issue_plans.find(
        {"aktif": True, "status": {"$in": list(dk.AKTIF)}, "warehouse_id": {"$in": ctx.warehouse_ids},
         "entity_id": {"$in": ctx.entity_ids}}, _PROYEKSI).sort("created_at", 1).to_list(limit)
    orders = {o["id"]: o async for o in db.makloon_orders.find(
        {"id": {"$in": list({p.get("mko_id") for p in plans})}}, {"_id": 0, "id": 1, "status": 1, "steps": 1})}
    out: List[Dict[str, Any]] = []
    pcts: Dict[str, float] = {}
    for p in plans:
        order = orders.get(p.get("mko_id"))
        if not _aktif_di(order, p):   # basi (SPK batal / langkah terkirim) → ditutup saat dibaca, tidak ditampilkan
            p = await dk.sinkron(p, oleh=ctx.actor_name)
            if (p or {}).get("status") not in dk.AKTIF:
                continue
            order = await db.makloon_orders.find_one({"id": p.get("mko_id")}, {"_id": 0, "id": 1, "status": 1,
                                                                               "steps": 1})
        out.append(await _baris(ctx, kind, p, order, pcts))
    out.sort(key=lambda r: (not r["counts_as_task"], r["status"] != "loading"))
    return out


async def _baris(ctx: HandheldCtx, kind: str, p: Dict[str, Any], order: Optional[Dict[str, Any]],
                 pcts: Dict[str, float]) -> Dict[str, Any]:
    from services.handheld_tasks import _task
    st, rolls, unit = p.get("status"), p.get("rolls") or [], p.get("unit") or ""
    b = await _batas(p, order, pcts)
    done = 0
    if st == "loading" and p.get("session_id"):
        s = await db.rfid_verify_sessions.find_one({"id": p["session_id"], "status": "open"},
                                                   {"_id": 0, "expected": 1, "scanned_epcs": 1}) or {}
        done = len({e.get("epc") for e in s.get("expected") or []} & set(s.get("scanned_epcs") or []))
    elif st == "checked":
        done = int((p.get("check") or {}).get("shipped_count") or 0)
    target = f"target {qty_num_id(b['target'])} {unit}".strip()
    return _task(kind, p["id"], p.get("nomor"), _judul(p), p.get("warehouse_id"), st, ctx, len(rolls), done,
                 subtitle=f"{len(rolls)} roll · {target} (±{qty_num_id(b['pct'])}%)",
                 status_label=STATUS_LABEL.get(st, st), counts_as_task=st in TUGAS,
                 order={"mko_id": p.get("mko_id"), "step_seq": p.get("step_seq")}, mko_number=p.get("mko_number"),
                 makloon_name=p.get("makloon_name"), product_name=p.get("product_name"), target_qty=b["target"],
                 unit=unit, toleransi_pct=b["pct"], session_id=p.get("session_id"))


# ─── Dokumen, snapshot, sesi ──────────────────────────────────────────────────
async def _dokumen(ctx: HandheldCtx, doc_id: str) -> Dict[str, Any]:
    """Daftar dalam cakupan PT & gudang, sudah disinkronkan (SPK batal → `cancelled`, sesi terbuka ikut ditutup)."""
    plan = await dk._baca(doc_id or "")
    if not plan or plan.get("entity_id") not in ctx.entity_ids:
        raise err(404, "DOC_NOT_FOUND", "Daftar kirim makloon tidak ditemukan.")
    ctx.assert_warehouse(plan.get("warehouse_id"), "gudang daftar kirim ini")
    return await dk.sinkron(plan, oleh=ctx.actor_name) or plan


async def _sesi_terbuka(plan: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    from services.handheld_tasks import OPEN_SESSION_FIELDS
    if plan.get("status") != "loading" or not plan.get("session_id"):
        return None
    return await db.rfid_verify_sessions.find_one({"id": plan["session_id"], "kind": cm.SESSION_KIND, "status": "open"},
                                                  OPEN_SESSION_FIELDS)


def _ringkas_cek(c: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Hasil cek yang berlaku (`plan.check`) untuk layar C5 — tanpa daftar per roll."""
    if not c:
        return None
    return {"session_id": c.get("session_id"), "result": c.get("result"), "shipped_qty": c.get("shipped_qty"),
            "shipped_count": c.get("shipped_count"), "kembalikan_count": len(c.get("kembalikan") or []),
            "tidak_dimuat_count": len(c.get("tidak_dimuat") or []), "dalam_toleransi": c.get("dalam_toleransi"),
            "selisih_pct": c.get("selisih_pct"), "checked_at": c.get("checked_at")}


async def _blok(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Blok `makloon` snapshot (spec §8.1) — kartu target C5 & pengingat gerbang."""
    from services.loading_check_service import gate_out_state
    b = await _batas(plan)
    gate = await gate_out_state(plan.get("warehouse_id"))
    return {"target_qty": b["target"], "unit": plan.get("unit") or "", "toleransi_pct": b["pct"],
            "batas_bawah": b["bawah"], "batas_atas": b["atas"], "mitra": plan.get("makloon_name") or "",
            "mko_number": plan.get("mko_number") or "", "step_seq": plan.get("step_seq"),
            "plan_status": plan.get("status"), "gerbang_out": bool(gate.get("configured")),
            "last_check": _ringkas_cek(plan.get("check"))}


async def _lengkapi(rows: List[Dict[str, Any]], plan: Dict[str, Any]) -> None:
    """qty/satuan/lot/rak per baris: panjang & rak TERKINI roll (angka yang sama dengan `selesai`), cadangan potret
    daftar."""
    potret = {r.get("roll_id"): r for r in plan.get("rolls") or []}
    kini = {r["id"]: r async for r in db.inventory_rolls.find(
        {"id": {"$in": [r["roll_id"] for r in rows if r.get("roll_id")]}},
        {"_id": 0, "id": 1, "length_remaining": 1, "unit": 1, "lot": 1, "bin_code": 1})}
    for r in rows:
        x, p = kini.get(r.get("roll_id")) or {}, potret.get(r.get("roll_id")) or {}
        qty = x.get("length_remaining", p.get("length"))
        r.update({"qty": round(float(qty), 2) if isinstance(qty, (int, float)) else None,
                  "unit": x.get("unit") or plan.get("unit") or "", "lot": x.get("lot") or p.get("lot") or "",
                  "bin_code": x.get("bin_code") or p.get("bin_code") or ""})


async def expected_snapshot(ctx: HandheldCtx, doc_id: str, start: bool) -> Dict[str, Any]:
    """Bentuk `_exp_session` + blok `makloon`. Sesi belum mulai → roll daftar ber-tag aktif `pending` + `needs_start`;
    `start=True` → `makloon_cek_muat.mulai` (idempoten). Daftar `issued`/`cancelled` → `closed`, tanpa baris."""
    from services.handheld_tasks import _row, _session_rows
    plan = await _dokumen(ctx, doc_id)
    closed = plan.get("status") not in dk.AKTIF
    sess = None if closed else await _sesi_terbuka(plan)
    if not closed and not sess and start:
        await cm.mulai(plan["id"], actor_name=ctx.actor_name, entity_ids=ctx.entity_ids)
        plan = await dk._baca(plan["id"]) or plan
        sess = await _sesi_terbuka(plan)
    untagged: List[Dict[str, Any]] = []
    if closed:
        rows: List[Dict[str, Any]] = []
        status, label = plan.get("status"), STATUS_LABEL.get(plan.get("status") or "", plan.get("status") or "-")
    elif sess:
        rows = _session_rows(sess)
        untagged = [{**u, "resolved": False} for u in sess.get("untagged") or []]
        status, label = "open", "Sesi terbuka"
    else:
        harap = await cm._harapan(plan)   # roll daftar → tag AKTIF saat ini (sama dengan sesi yang akan dimulai)
        rows = [_row(e["roll_id"], e.get("roll_no"), e["epc"], "pending", sku=e.get("sku"),
                     product_name=e.get("product_name")) for e in harap["expected"]]
        untagged = [{**u, "resolved": False} for u in harap["untagged"]]
        status = "not_started"
        label = STATUS_LABEL["checked"] if plan.get("status") == "checked" else "Sesi belum dimulai"
    await _lengkapi(rows, plan)
    return {"rows": rows, "number": plan.get("nomor"), "title": _judul(plan), "warehouse_id": plan.get("warehouse_id"),
            "status": status, "status_label": label, "session_id": (sess or {}).get("id"),
            "needs_start": not closed and not sess, "closed": closed, "untagged": untagged,
            "untagged_total": len(untagged), "labels_allowed": False,
            "version_extra": [(sess or {}).get("id"), plan.get("rev")], "makloon": await _blok(plan)}


async def session_for(ctx: HandheldCtx, doc_id: str, session_id: Optional[str]) -> Dict[str, Any]:
    """Sesi yang DIPAKAI perangkat (dari snapshot), pola `handheld_sync._session_for`. Daftar disinkronkan lebih dulu:
    SPK batal / langkah terkirim → sesi sudah `cancelled` saat dibaca di sini (batch → `DOC_CLOSED`)."""
    await _dokumen(ctx, doc_id)
    if not session_id:
        raise err(400, "SESSION_REQUIRED", "Batch sesi wajib membawa session_id dari snapshot dokumen.")
    sess = await db.rfid_verify_sessions.find_one({"id": session_id}, {"_id": 0, "scan_log": 0})
    if not sess or sess.get("kind") != cm.SESSION_KIND:
        raise err(404, "SESSION_NOT_FOUND", "Sesi tidak ditemukan untuk dokumen ini.")
    if sess.get("plan_id") != doc_id:
        raise err(409, "SESSION_MISMATCH", "Sesi ini milik dokumen lain.")
    return sess


# ─── Selesaikan ───────────────────────────────────────────────────────────────
def _hasil_makloon(c: Dict[str, Any]) -> Dict[str, Any]:
    return {"shipped_qty": c.get("shipped_qty"), "shipped_count": c.get("shipped_count"),
            "dalam_toleransi": c.get("dalam_toleransi"), "selisih_pct": c.get("selisih_pct"),
            "kembalikan_count": len(c.get("kembalikan") or [])}


async def complete(ctx: HandheldCtx, sess: Dict[str, Any]) -> Dict[str, Any]:
    """Sesi `completed` → putar ulang (`already_completed`, pola SO) + blok `makloon` dari hasil cek sesi itu; sesi
    `cancelled` → konflik `DOC_CLOSED`; sesi `open` → `makloon_cek_muat.selesai` (daftar → `checked`)."""
    from services import rfid_print_service as rps
    from services.handheld_sync import _brief
    if sess.get("status") == "completed":
        prog = safe_doc(await rps._verify_progress(sess["id"]))
        out = {"status": "accepted", "already_completed": True, "result": prog.get("result"), "session": _brief(prog)}
        c = ((await dk._baca(sess.get("plan_id") or "")) or {}).get("check") or {}
        if c.get("session_id") == sess["id"]:   # hasil cek sesi ini masih berlaku → angka sama dengan jawaban `selesai`
            out["session"].update({"matched": c.get("shipped_count"), "missing": len(c.get("tidak_dimuat") or []),
                                   "extra": len(c.get("kembalikan") or [])})
            out["makloon"] = _hasil_makloon(c)
        return out
    if sess.get("status") != "open":
        return {"status": "conflict", "error": {"code": "DOC_CLOSED", "http_status": 409,
                                                "message": cm._pesan_sesi_tutup(sess)},
                "items": [], "summary": {}, "doc": {"status": sess.get("status"),
                                                    "status_label": STATUS_LABEL.get(sess.get("status") or "", "-")}}
    res = await cm.selesai(sess["id"], entity_ids=ctx.entity_ids, actor_name=ctx.actor_name,
                           device_name=ctx.device.get("name") or ctx.device.get("code") or "")
    mk = res["makloon"]
    await audit(ctx.actor_name, "makloon_issue_check_completed", "makloon_order", sess.get("mko_id") or "",
                {"plan_id": sess.get("plan_id"), "nomor": sess.get("nomor"), "step_seq": sess.get("step_seq"),
                 "check_id": sess["id"], "result": res["result"], "shipped_count": mk["shipped_count"],
                 "shipped_qty": mk["shipped_qty"], "kembalikan_count": mk["kembalikan_count"],
                 "dalam_toleransi": mk["dalam_toleransi"], "device": ctx.device.get("code"), "via": "handheld_c72"},
                scope_entity_id=sess.get("owner_entity_id") or "", source=ctx.source)
    return {"status": "accepted", "result": res["result"], "session": res["session"], "makloon": mk}


# ─── PT pemilik dokumen (sinyal data seketika) ───────────────────────────────
async def doc_entities(doc_id: str) -> List[str]:
    """PT daftar kirim (tanda sinyal handheld, DS-T5). Tidak melempar: daftar tidak ada → []."""
    p = await db.makloon_issue_plans.find_one({"id": doc_id}, {"_id": 0, "entity_id": 1}) if doc_id else None
    e = (p or {}).get("entity_id")
    return [e] if isinstance(e, str) and e else []
