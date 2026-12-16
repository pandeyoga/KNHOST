"""DS-T20 — radio C5 per batch (spec §14, K-RFID-12/13/14): jangkauan yang dipakai, roll asing lemah, bacaan dikeluarkan.

Berlaku untuk cek muat (`outbound_so` / `outbound_sample`, sesi `rfid_verify_sessions` kind `loading_check`):
  * **Asing kuat vs lemah.** Bacaan EPC asing (tidak ada di daftar yang diharapkan) ber-RSSI < `strong_rssi_dbm` profil
    alat PENGIRIM = "roll di sekitar": tidak dikirim ke sesi sebagai bacaan (tidak dihitung asing, tidak memblokir),
    dicatat di `nearby_reads`. Pengaman untuk aplikasi lama yang belum memilah sendiri. Bacaan tanpa RSSI = kuat (aman).
    EPC milik dokumen TIDAK PERNAH dipilah ulang, berapa pun sinyalnya.
  * **Dikeluarkan dengan alasan.** `excluded_reads` operator (bacaan merah dikeluarkan sebelum kirim) dicatat dengan alasan,
    nomor roll bila EPC dikenal, siapa & kapan; tidak dihitung asing. EPC milik dokumen tidak bisa dikeluarkan.
  * **Jangkauan.** `range_preset` + `power_dbm` yang dipakai tercatat di `scan_ranges` sesi (dan di jejak permintaan
    `handheld_requests` untuk semua jenis tugas).
Semua ini bukti, bukan efek bisnis: tidak masuk `_digest_body`. Kirim ulang / proses ulang tidak menggandakan catatan
(`scan_ranges` unik per batch, `nearby_reads` unik per EPC maks. 200, `excluded_reads` unik per EPC+alasan).

DS-FR3 (ulasan akhir I2/I3b): tiap pengecualian membawa alat (`device_name`) dan dicatat di audit
(`loading_check_read_excluded`: roll, alasan, catatan, operator, alat); butir bukti yang ditolak router
(`evidence_rejected`) ikut jejak permintaan, audit batch, dan jawaban batch.

DS-FR4 (K-RFID-12, gagal-tertutup): pengecualian (`excluded_reads`) yang DITOLAK router untuk EPC bukan milik dokumen
dicatat di sesi (`rejected_exclusions`: roll, alasan, catatan, galat, operator, kapan, alat) + audit
`loading_check_exclusion_rejected`. Pengecualian SAH untuk EPC itu yang tiba sesudahnya (batch ini atau berikutnya, juga
bila alasan sah itu sudah tercatat) menghapusnya. Yang tersisa saat Selesaikan = roll asing (`loading_check_service`).
Daftar penuh (`REJECTED_MAX`) → sesi ditandai `rejected_exclusions_overflow` (tidak hilang diam-diam).
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

from core_utils import now_iso
from db import db
from dependencies import audit
from services.handheld_core import profile_of

LOADING_KINDS = ("outbound_so", "outbound_sample")
LOADING_KINDS += ("outbound_makloon",)   # GRG — cek muat daftar kirim makloon (sesi `makloon_loading`, spec §8.1)
NEARBY_MAX = 200
EXCLUDED_MAX = 500
REJECTED_MAX = 500
RANGES_MAX = 200
# Label alasan spec §14 butir 3 (sama dengan C5 `ForeignReads.label` dan web `EXCLUDE_REASON`) — untuk kolom alasan audit.
REASON_LABEL = {"removed": "Sudah dikeluarkan dari truk", "nearby": "Bacaan nyasar — roll di sekitar, tidak dimuat",
                "other": "Lainnya"}


def _rssi(v: Any) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _sasaran_audit(sess: Dict[str, Any]) -> Tuple[str, str]:   # GRG
    """Sumber daya jejak audit radio: cek muat makloon (sesi tanpa `order_id`) → SPK; selain itu SO (perilaku lama)."""
    if sess.get("kind") == "makloon_loading":
        return "makloon_order", sess.get("mko_id") or ""
    return "sales_order", sess.get("order_id") or ""


def strong_threshold(device: Dict[str, Any], kind: str) -> Optional[float]:
    """Ambang "kuat" dari profil alat pengirim: baris jenis tugas → `default` → tanpa ambang (spec §14: jenis tanpa
    nilai sendiri memakai `default`; sama dengan resolusi C5 `RangeMode.of`, agar server tidak lebih longgar dari alat)."""
    rng = (profile_of(device).get("rfid") or {}).get("range") or {}
    for row in (kind, "default"):
        v = _rssi((rng.get(row) or {}).get("strong_rssi_dbm") if isinstance(rng.get(row), dict) else None)
        if v is not None:
            return v
    return None


def meta(body: Dict[str, Any]) -> Dict[str, Any]:
    """Kolom jejak permintaan — hanya bila batch membawa field radio (batch lama tidak berubah)."""
    out: Dict[str, Any] = {k: body[k] for k in ("range_preset", "power_dbm") if body.get(k) is not None}
    for k in ("excluded_reads", "nearby_reads"):
        if body.get(k):
            out[k.replace("_reads", "_count")] = len(body[k])
    return {**out, **rejected(body)}


def rejected(body: Dict[str, Any]) -> Dict[str, Any]:
    """I3b — butir bukti yang dibuang router (jawaban batch & jejak permintaan); kosong → tanpa kunci (jawaban lama)."""
    return {"evidence_rejected": body["evidence_rejected"]} if body.get("evidence_rejected") else {}


def audit_counts(body: Dict[str, Any], out: Dict[str, Any]) -> Dict[str, Any]:
    """I2 — kolom audit `handheld_batch`: jumlah dikeluarkan / di sekitar / bukti ditolak (hanya bila ada)."""
    rs = out.get("radio") or {}
    res: Dict[str, Any] = {"excluded": len(rs.get("excluded") or []), "nearby": len(rs.get("nearby") or [])} if rs else {}
    if body.get("evidence_rejected"):
        res["evidence_rejected"] = len(body["evidence_rejected"])
    return res


def split(device: Dict[str, Any], body: Dict[str, Any], reads: List[str], expected: Iterable[str],
          canon: Callable[[Any], str]) -> Dict[str, Any]:
    """Pilah bacaan batch cek muat → {reads (dikirim ke sesi), nearby, excluded, rejected, strong_rssi_dbm, scan_range}."""
    kind = body.get("kind")
    out: Dict[str, Any] = {"reads": reads, "nearby": [], "excluded": [], "rejected": [], "strong_rssi_dbm": None,
                           "scan_range": None}
    if kind not in LOADING_KINDS:
        return out
    own: Set[str] = set(expected)
    if body.get("range_preset") is not None or body.get("power_dbm") is not None:
        out["scan_range"] = {"preset": body.get("range_preset"), "power_dbm": body.get("power_dbm")}
    seen: Set[tuple] = set()
    for x in body.get("excluded_reads") or []:
        epc, reason = canon(x.get("epc")), x.get("reason")
        if not epc or epc in own or (epc, reason) in seen:
            continue
        seen.add((epc, reason))
        out["excluded"].append({"epc": epc, "rssi": _rssi(x.get("rssi")), "reason": reason,
                                "note": str(x.get("note") or "").strip()[:200]})
    gone = {e["epc"] for e in out["excluded"]}
    for r in body.get("evidence_rejected") or []:   # DS-FR4 — pengecualian ditolak (EPC asing, tanpa yang sah di batch ini)
        epc = canon(r.get("epc")) if r.get("field") == "excluded_reads" else ""
        if epc and epc not in own and epc not in gone and all(x["epc"] != epc for x in out["rejected"]):
            out["rejected"].append({"epc": epc, "reason": r.get("reason") or "", "note": r.get("note") or "",
                                    "error": r.get("message") or ""})
    thr = out["strong_rssi_dbm"] = strong_threshold(device, kind)
    best: Dict[str, Optional[float]] = {}   # RSSI terkuat per EPC; None = ada bacaan tanpa RSSI → kuat
    for r in body.get("reads") or []:
        epc, v = canon(r.get("epc")), _rssi(r.get("rssi"))
        if epc:
            best[epc] = None if v is None or (epc in best and best[epc] is None) else max(v, best.get(epc, v))
    kept: List[str] = []
    for c in reads:
        if c in gone:
            continue
        v = best.get(c)
        if thr is not None and c not in own and v is not None and v < thr:
            out["nearby"].append({"epc": c, "rssi": v})
        else:
            kept.append(c)
    have = set(kept) | gone | {n["epc"] for n in out["nearby"]}
    for x in body.get("nearby_reads") or []:
        epc = canon(x.get("epc"))
        if epc and epc not in own and epc not in have:
            have.add(epc)
            out["nearby"].append({"epc": epc, "rssi": _rssi(x.get("rssi"))})
    out["reads"] = kept
    return out


def summary(plan: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Ringkasan untuk jawaban batch; None bila batch tidak membawa/menghasilkan apa pun soal radio (jawaban lama)."""
    if not (plan["scan_range"] or plan["nearby"] or plan["excluded"]):
        return None
    sr = plan["scan_range"] or {}
    return {"range_preset": sr.get("preset"), "power_dbm": sr.get("power_dbm"), "strong_rssi_dbm": plan["strong_rssi_dbm"],
            "nearby": [n["epc"] for n in plan["nearby"]], "excluded": [e["epc"] for e in plan["excluded"]]}


async def _roll_nos(epcs: List[str]) -> Dict[str, str]:
    if not epcs:
        return {}
    tags: Dict[str, Dict[str, Any]] = {}
    async for t in db.rfid_tags.find({"epc": {"$in": epcs}}, {"_id": 0, "epc": 1, "status": 1, "roll_id": 1, "roll_no": 1}):
        if t["epc"] not in tags or t.get("status") == "active":
            tags[t["epc"]] = t
    rolls = {r["id"]: r.get("roll_no") or "" async for r in db.inventory_rolls.find(
        {"id": {"$in": [t.get("roll_id") for t in tags.values() if t.get("roll_id")]}}, {"_id": 0, "id": 1, "roll_no": 1})}
    return {e: rolls.get(t.get("roll_id")) or t.get("roll_no") or "" for e, t in tags.items()}


async def record(sess: Dict[str, Any], plan: Dict[str, Any], body: Dict[str, Any], by: str, device_name: str,
                 source: str = "") -> None:
    """Simpan bukti radio di sesi. Ditulis SESUDAH bacaan batch diterima sesi; tiap butir bersyarat agar tidak ganda.
    Pengecualian yang BARU tercatat → satu baris audit masing-masing (kirim ulang / proses ulang tidak menggandakan)."""
    coll, sid, now = db.rfid_verify_sessions, sess["id"], now_iso()
    key = str(body.get("client_batch_id") or "")
    if plan["scan_range"]:
        await coll.update_one({"id": sid, "scan_ranges.batch_id": {"$ne": key}}, {"$push": {"scan_ranges": {
            "$each": [{**plan["scan_range"], "at": now, "by": by, "device_name": device_name, "batch_id": key}],
            "$slice": -RANGES_MAX}}})
    known = {(x.get("epc"), x.get("reason")) for x in sess.get("excluded_reads") or []}
    todo = [e for e in plan["excluded"] if (e["epc"], e["reason"]) not in known]
    rolls = await _roll_nos([e["epc"] for e in todo])
    for e in todo:
        row = {**e, "roll_no": rolls.get(e["epc"], ""), "by": by, "at": now, "device_name": device_name}
        res = await coll.update_one({"id": sid, "$nor": [{"excluded_reads": {"$elemMatch": {"epc": e["epc"], "reason": e["reason"]}}}]},
                                    {"$push": {"excluded_reads": {"$each": [row], "$slice": EXCLUDED_MAX}}})
        if res.modified_count:
            await audit(by, "loading_check_read_excluded", *_sasaran_audit(sess),   # GRG
                        {"check_id": sid, "epc": e["epc"], "roll_no": row["roll_no"], "rssi": e.get("rssi"),
                         "reason": e["reason"], "note": e.get("note") or "", "device": device_name, "via": "handheld_c72"},
                        reason=REASON_LABEL.get(e["reason"], e["reason"]) + (f": {e['note']}" if e.get("note") else ""),
                        source=source)
    await _rejected(sess, plan, by, device_name, now, source)
    have = {x.get("epc") for x in sess.get("nearby_reads") or []}
    for n in plan["nearby"]:
        if len(have) >= NEARBY_MAX:
            break
        if n["epc"] in have:
            continue
        have.add(n["epc"])
        await coll.update_one({"id": sid, "nearby_reads.epc": {"$ne": n["epc"]}},
                              {"$push": {"nearby_reads": {"$each": [{**n, "at": now}], "$slice": NEARBY_MAX}}})


async def _rejected(sess: Dict[str, Any], plan: Dict[str, Any], by: str, device_name: str, now: str, source: str) -> None:
    """DS-FR4 (K-RFID-12) — pengecualian SAH di batch ini menghapus penolakan EPC yang sama (juga bila alasan sah itu sudah
    tercatat sebelumnya); penolakan baru dicatat sekali per EPC+alasan+catatan dengan satu audit. Daftar penuh → tanda."""
    coll, sid = db.rfid_verify_sessions, sess["id"]
    ok = [e["epc"] for e in plan["excluded"]]
    if ok:
        await coll.update_one({"id": sid, "rejected_exclusions.epc": {"$in": ok}},
                              {"$pull": {"rejected_exclusions": {"epc": {"$in": ok}}}})
    have = sess.get("rejected_exclusions") or []
    known, room = {(x.get("epc"), x.get("reason"), x.get("note")) for x in have}, REJECTED_MAX - len(have)
    todo = [r for r in plan["rejected"] if (r["epc"], r["reason"], r["note"]) not in known]
    rolls = await _roll_nos([r["epc"] for r in todo])
    for r in todo:
        if room <= 0:
            await coll.update_one({"id": sid}, {"$set": {"rejected_exclusions_overflow": True}})
            break
        row = {**r, "roll_no": rolls.get(r["epc"], ""), "by": by, "at": now, "device_name": device_name}
        same = {k: r[k] for k in ("epc", "reason", "note")}
        res = await coll.update_one({"id": sid, "$nor": [{"rejected_exclusions": {"$elemMatch": same}}]},
                                    {"$push": {"rejected_exclusions": row}})
        if res.modified_count:
            room -= 1
            await audit(by, "loading_check_exclusion_rejected", *_sasaran_audit(sess),   # GRG
                        {"check_id": sid, "epc": r["epc"], "roll_no": row["roll_no"], "reason": r["reason"], "note": r["note"],
                         "error": r["error"], "device": device_name, "via": "handheld_c72"},
                        reason=f"Pengecualian ditolak ERP (dihitung roll asing): {r['error']}", source=source)
