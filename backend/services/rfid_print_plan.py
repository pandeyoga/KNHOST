"""Paket RFID A–B (20 Des 2026, `docs/superpowers/specs/2026-12-20-paket-rfid-abcd-design.md`) — RENCANA cetak label RFID
SEBELUM job dibuat, dan konteks job untuk panel progres.

  · `classify`        keputusan per roll dalam URUTAN permintaan: cetak dengan EPC baru / tulis EPC yang sudah ada /
                      dilewati + alasan (bukan stok fisik, masih di antrean, chip sudah terbukti, EPC dari chip lain…).
  · `document_rolls`  roll satu dokumen (PO, penerimaan, lot, sesi pendaftaran awal, roll potong) dalam urutan dokumen.
  · `source_label`    asal dokumen yang terbaca manusia ("PO PO-2026-0456", "Penerimaan PO-…", "Opname REG-…").
  · `printer_readiness` / `queue_ahead` / `job_context`  printer gudang (tidak ada / connector mati / jeda / siap),
                      posisi antrean, progres verifikasi C5.
  · `preview`         simulasi TANPA efek (dialog konfirmasi): ringkasan, roll dilewati, printer, antrean, pratinjau
                      label pertama dengan profil printer yang paling mungkin mengambil.

PENGAMAN EPC (risiko R1 audit UX cetak, fakta pemilik): chip kedua ber-EPC sama TIDAK PERNAH dibuat. Roll dilewati bila
chip-nya sudah terbukti — item cetak RFID pernah terkonfirmasi, tag pernah diaktifkan oleh bukti (`activated_at`),
ditulis handheld, terbaca perangkat (`last_seen_at`, `rfid_reads` non-simulasi, bukti sesi verifikasi), atau roll sudah
terverifikasi tag ini — dan bila EPC-nya berasal dari chip lain (EPC diketik/dipindai `epc_source=manual`, EPC lama hasil
opname). Tag aktif lama tanpa catatan asal: EPC sistem HANYA bila tag lahir di jalur yang selalu membuat EPC sistem
(tanpa audit `rfid_tag_encoded`; endpoint yang bisa menerima EPC ketikan selalu mengaudit) — selain itu dilewati
("Ganti tag" = EPC baru). Tag otomatis saat penerimaan TIDAK diubah (keputusan pemilik terpisah).
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from db import db

OPEN_ITEM = ("pending", "started", "unknown")
MAX_DOC_ROLLS = 500                     # sama dengan batas `/rfid/labels` (cetak massal per dokumen)
ONLINE_S, HEALTH_FRESH_S = 300, 120     # sama dengan `/rfid/printer-status`: heartbeat ≤ 5 mnt, kesehatan ≤ 2 mnt
SKIP_LABEL = {
    "bukan_stok": "Bukan stok fisik", "di_antrean": "Masih di antrean / tinjauan cetak",
    "chip_terbukti": "Chip sudah terbukti", "epc_luar": "EPC dari chip lain",
    "asal_tidak_jelas": "Asal EPC tidak tercatat", "epc_tidak_sah": "EPC tag tidak sah",
}
ACTION_LABEL = {"new_epc": "EPC baru dibuat sistem", "write_epc": "EPC yang sudah ada ditulis ke chip"}
RETAG_HINT = "Label rusak/hilang → Ganti tag (EPC baru)."
PRINTER_STATE_LABEL = {
    "ready": "Siap", "printing": "Mencetak", "paused": "Jeda", "paper_out": "Kertas habis", "ribbon_out": "Ribbon habis",
    "head_open": "Kepala printer terbuka", "rfid_error": "Galat RFID", "error": "Galat printer",
    "offline": "Printer tidak terjangkau", "unknown": "Status tidak diketahui",
}
# Asal dokumen `source` → awalan label. Kode khusus tanpa dokumen.
SOURCE_PREFIX = {"po": "PO", "lot": "Lot", "grn": "Penerimaan", "inbound_scan": "Penerimaan", "inbound": "Penerimaan",
                 "reg": "Opname", "cut": "Potong"}
SOURCE_FIXED = {"retag": "Ganti tag", "reprint": "Cetak ulang", "text_reprint": "Cetak ulang teks", "stok_bs": "Stok BS",
                "rfid_screen": "Tag RFID › Cetak & Verifikasi"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def split_source(source: str) -> Tuple[str, str]:
    s = (source or "").strip()[:160]
    kind, _, ref = s.partition(":")
    return kind.strip(), ref.strip()


# ─── Asal dokumen ────────────────────────────────────────────────────────────
async def source_label(source: str) -> str:
    """Label asal job yang terbaca manusia (disimpan di job; tampil di Antrean Printer, rincian job, C5)."""
    kind, ref = split_source(source)
    if not kind:
        return ""
    if kind in SOURCE_FIXED and not ref:
        return SOURCE_FIXED[kind]
    head = SOURCE_PREFIX.get(kind)
    if not head:
        return ""
    name = ""
    if kind == "po" and ref:
        name = ((await db.purchase_orders.find_one({"id": ref}, {"_id": 0, "po_number": 1})) or {}).get("po_number", "")
    elif kind == "lot" and ref:
        name = ((await db.inventory_lots.find_one({"id": ref}, {"_id": 0, "lot_number": 1})) or {}).get("lot_number", "")
    elif kind in ("grn", "inbound_scan", "inbound") and ref:
        t = await db.wms_tasks.find_one({"id": ref}, {"_id": 0, "po_number": 1, "product_name": 1}) or {}
        name = " · ".join(x for x in (t.get("po_number") and f"PO {t['po_number']}", t.get("product_name")) if x)
    elif kind == "reg" and ref:
        name = ((await db.cycle_count_sessions.find_one({"id": ref}, {"_id": 0, "number": 1})) or {}).get("number", "")
    elif kind == "cut" and ref:
        name = ((await db.inventory_rolls.find_one({"id": ref}, {"_id": 0, "roll_no": 1})) or {}).get("roll_no", "")
    return f"{head} {name}".strip()


async def document_rolls(source: str, scope_ids: List[str]) -> List[Dict[str, Any]]:
    """Roll satu dokumen dalam URUTAN dokumen: penerimaan = urutan pindai, PO/lot = nomor roll, sesi pendaftaran awal =
    urutan baris sesi, potong = roll anak dari roll induk itu (urut waktu lahir)."""
    kind, ref = split_source(source)
    if not ref or kind not in SOURCE_PREFIX:
        raise HTTPException(status_code=400, detail="Sebutkan dokumen: po:<id>, lot:<id>, grn:<tugas>, reg:<sesi>, cut:<roll>")
    q: Dict[str, Any] = {"owner_entity_id": {"$in": scope_ids}} if scope_ids else {}
    sort: List[Tuple[str, int]] = [("roll_no", 1)]
    if kind == "po":
        q["po_id"] = ref
    elif kind == "lot":
        q["lot_id"] = ref
    elif kind in ("grn", "inbound_scan", "inbound"):
        q["$or"] = [{"grn_task_id": ref}, {"acquired.ref_id": ref}, {"inbound_task_id": ref}, {"qc_task_id": ref}]
        sort = [("created_at", 1), ("roll_no", 1)]
    elif kind == "reg":
        q["registration.session_id"] = ref
    elif kind == "cut":
        q["$or"] = [{"parent_roll_id": ref}, {"id": ref}]
        sort = [("created_at", 1), ("roll_no", 1)]
    rolls = await db.inventory_rolls.find(q, {"_id": 0}).sort(sort).to_list(MAX_DOC_ROLLS)
    if kind == "reg" and rolls:   # urutan baris sesi (berkas opname), bukan nomor roll
        order = {ln["id"]: i async for i, ln in _aenum(db.initial_registration_lines.find(
            {"session_id": ref}, {"_id": 0, "id": 1}).sort([("created_at", 1), ("id", 1)]))}
        rolls.sort(key=lambda r: order.get((r.get("registration") or {}).get("line_id"), 10 ** 9))
    return rolls


async def _aenum(cursor):
    i = 0
    async for x in cursor:
        yield i, x
        i += 1


async def rolls_in_order(roll_ids: List[str]) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Roll menurut URUTAN permintaan (duplikat dibuang). → (roll ditemukan, id yang tidak ditemukan)."""
    order = [x for x in dict.fromkeys(roll_ids or []) if x]
    found = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": order}}, {"_id": 0})}
    return [found[i] for i in order if i in found], [i for i in order if i not in found]


# ─── Keputusan per roll (pengaman EPC) ───────────────────────────────────────
def _open_item(it: Dict[str, Any]) -> bool:
    s = it.get("status")
    return s in OPEN_ITEM or (s == "failed" and not it.get("resolution")) or bool(it.get("conflict"))


async def _busy_rolls(roll_ids: List[str]) -> Dict[str, str]:
    from services.rfid_print_service import RFID_WRITE_KINDS
    out: Dict[str, str] = {}
    want = set(roll_ids)
    async for j in db.rfid_print_jobs.find(
            {"kind": {"$in": list(RFID_WRITE_KINDS)},
             "items": {"$elemMatch": {"roll_id": {"$in": roll_ids}, "status": {"$in": [*OPEN_ITEM, "failed"]}}}},
            {"_id": 0, "id": 1, "job_number": 1, "items.roll_id": 1, "items.status": 1, "items.resolution": 1,
             "items.conflict": 1}):
        for it in j.get("items") or []:
            if it.get("roll_id") in want and _open_item(it):
                out.setdefault(it["roll_id"], j.get("job_number") or j["id"])
    return out


async def _chip_proofs(tags: Dict[str, Dict[str, Any]]) -> Tuple[Dict[str, str], set, set]:
    """→ ({tag_id: bukti chip}, {tag_id EPC dari chip lain (opname)}, {tag_id lama yang lahir lewat endpoint ber-EPC
    ketikan (asal tidak tercatat)})."""
    from services.rfid_print_service import RFID_WRITE_KINDS
    proven: Dict[str, str] = {}
    ids = list(tags)
    if not ids:
        return proven, set(), set()
    for t in tags.values():
        if t.get("activated_at") or t.get("activated_by_job"):
            proven[t["id"]] = "tag pernah diaktifkan oleh bukti cetak/chip"
        elif t.get("written_via") or t.get("written_by_device_id"):
            proven[t["id"]] = "chip ditulis handheld"
        elif t.get("last_seen_at"):
            proven[t["id"]] = f"EPC terbaca {t.get('last_seen_device_name') or 'perangkat'}"
    async for j in db.rfid_print_jobs.find(
            {"kind": {"$in": list(RFID_WRITE_KINDS)},
             "items": {"$elemMatch": {"tag_id": {"$in": ids}, "status": "confirmed"}}},
            {"_id": 0, "id": 1, "job_number": 1, "items.tag_id": 1, "items.status": 1}):
        for it in j.get("items") or []:
            if it.get("tag_id") in tags and it.get("status") == "confirmed":
                proven.setdefault(it["tag_id"], f"label RFID pernah terkonfirmasi tercetak ({j.get('job_number') or j['id']})")
    by_epc = {t["epc"]: t["id"] for t in tags.values() if t.get("epc")}
    if by_epc:
        epcs = list(by_epc)
        async for r in db.rfid_reads.find({"epc": {"$in": epcs}, "source": {"$ne": "simulated"},
                                           "simulated": {"$ne": True}}, {"_id": 0, "epc": 1, "device_name": 1}):
            proven.setdefault(by_epc[r["epc"]], f"EPC terbaca {r.get('device_name') or 'perangkat'}")
        async for s in db.rfid_verify_sessions.find({"proof_epcs": {"$in": epcs}}, {"_id": 0, "proof_epcs": 1}):
            for e in set(s.get("proof_epcs") or []) & set(epcs):
                proven.setdefault(by_epc[e], "EPC terbaca C5/reader di sesi verifikasi")
    reg_read = {(ln.get("result") or {}).get("tag_id") async for ln in db.initial_registration_lines.find(
        {"result.tag_id": {"$in": ids}, "tag_state": {"$ne": "pending_write"}}, {"_id": 0, "result.tag_id": 1})}
    legacy = [t["id"] for t in tags.values() if t.get("status") == "active" and not t.get("epc_source")]
    audited = {a["entity_id"] async for a in db.audit_logs.find(
        {"action": "rfid_tag_encoded", "entity_id": {"$in": legacy}}, {"_id": 0, "entity_id": 1})} if legacy else set()
    return proven, reg_read, audited


async def classify(rolls: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Keputusan cetak label RFID per roll, URUTAN masukan dipertahankan. `action`: new_epc | write_epc | skip."""
    from services import rfid_service
    from services.epc import canonical_epc
    ids = [r["id"] for r in rolls]
    busy = await _busy_rolls(ids) if ids else {}
    tag_ids = [r["rfid_tag_id"] for r in rolls if r.get("rfid_tag_id")]
    tags = {t["id"]: t async for t in db.rfid_tags.find(
        {"id": {"$in": tag_ids}, "status": {"$in": list(rfid_service.LIVE_TAG_STATUSES)}}, {"_id": 0})} if tag_ids else {}
    proven, reg_read, audited = await _chip_proofs(tags)
    out: List[Dict[str, Any]] = []
    for r in rolls:
        row = {"roll_id": r["id"], "roll_no": r.get("roll_no", ""), "tag_id": None, "epc": None}
        tag = tags.get(r.get("rfid_tag_id") or "")

        def skip(code: str, reason: str) -> None:
            row.update(action="skip", code=code, reason=reason)
        if r.get("status") not in rfid_service.PHYSICAL_STATUSES or (r.get("length_remaining") or 0) <= 0:
            skip("bukan_stok", f"Roll tidak lagi stok fisik (status {r.get('status') or '-'}) — tidak dicetak.")
        elif r["id"] in busy:
            skip("di_antrean", f"Masih di antrean / tinjauan cetak {busy[r['id']]} — selesaikan job itu dulu.")
        elif not r.get("rfid_tag_id"):
            row.update(action="new_epc", code="tanpa_tag", reason=ACTION_LABEL["new_epc"])
        elif not tag:
            skip("epc_tidak_sah", "Tag roll tercatat tetapi tidak hidup — muat ulang; bila tetap, pakai Ganti tag.")
        else:
            row.update(tag_id=tag["id"], epc=tag.get("epc"))
            try:
                canonical_epc(tag.get("epc") or "")
                valid = True
            except ValueError:
                valid = False
            if not valid:
                skip("epc_tidak_sah", "EPC tag tidak sah — pakai Ganti tag (EPC baru).")
            elif tag["id"] in proven:
                skip("chip_terbukti", f"Chip sudah terbukti: {proven[tag['id']]} — chip kedua ber-EPC sama tidak "
                                      f"boleh dibuat. {RETAG_HINT}")
            elif tag.get("epc_source") == "manual" or tag["id"] in reg_read:
                skip("epc_luar", "EPC tag ini berasal dari chip lain (dipindai/diketik atau EPC lama hasil opname) — "
                                 f"chip kedua ber-EPC sama tidak boleh dibuat. {RETAG_HINT}")
            elif tag["id"] in audited:
                skip("asal_tidak_jelas", "Tag lama dibuat lewat jalur yang bisa memakai EPC ketikan; asal EPC tidak "
                                         f"tercatat — bisa EPC chip pabrik. {RETAG_HINT}")
            else:
                row.update(action="write_epc", code="tag_belum_chip", reason=ACTION_LABEL["write_epc"])
        out.append(row)
    return out


def skip_groups(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    groups: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        if r.get("action") != "skip":
            continue
        g = groups.setdefault(r["code"], {"code": r["code"], "label": SKIP_LABEL.get(r["code"], r["code"]), "count": 0,
                                          "roll_nos": [], "reason": r["reason"]})
        g["count"] += 1
        if len(g["roll_nos"]) < 12:
            g["roll_nos"].append(r["roll_no"])
    return list(groups.values())


def nothing_to_print(rows: List[Dict[str, Any]]) -> str:
    sk = [r for r in rows if r.get("action") == "skip"]
    head = "; ".join(f"{r['roll_no']}: {r['reason']}" for r in sk[:3])
    more = f" (+{len(sk) - 3} roll lain)" if len(sk) > 3 else ""
    return f"Tidak ada label RFID yang bisa dicetak — {head}{more}"


# ─── Printer & antrean ───────────────────────────────────────────────────────
def printer_row(d: Dict[str, Any], now: Optional[datetime] = None) -> Dict[str, Any]:
    """Satu printer untuk layar (sama dengan `/rfid/printer-status`): connector online = heartbeat ≤ 5 mnt; printer siap
    = laporan kesehatan ≤ 2 mnt berstatus siap/mencetak."""
    from services.rfid_printer_protocol import _caps
    now = now or _now()
    hb = d.get("last_heartbeat") or ""
    ph = d.get("printer_health") or {}
    fresh = bool(ph.get("at")) and ph["at"] >= (now - timedelta(seconds=HEALTH_FRESH_S)).isoformat()
    return {"id": d["id"], "code": d.get("code"), "name": d.get("name"), "last_heartbeat": hb or None,
            "online": bool(hb) and hb >= (now - timedelta(seconds=ONLINE_S)).isoformat(),
            "connector": {k: (d.get("connector_health") or {}).get(k) for k in
                          ("at", "version", "host", "instance_id", "last_error", "ledger")},
            "printer_state": ph.get("state") if fresh else ("unknown" if ph else None),
            "printer_checked_at": ph.get("checked_at"), "printer_detail": ph.get("detail"),
            "printer_ready": fresh and ph.get("state") in ("ready", "printing"),
            "last_confirmed_output_at": ph.get("last_confirmed_output_at"),
            "connector_conflict": d.get("connector_conflict"), "capabilities": _caps(d),
            "enabled": d.get("enabled") is not False}


async def printer_readiness(warehouse_id: Optional[str], kind: str = "rfid_tag") -> Dict[str, Any]:
    """Printer gudang untuk jenis label ini → `state`: no_printer | offline | not_ready | ready, + `warning` (kalimat)."""
    from services.rfid_printer_protocol import KIND_CAPABILITY
    from services.rfid_service import DEVICE_SECRET_PROJECTION
    cap = KIND_CAPABILITY.get(kind, "rfid")
    what = "Label QR 58 × 40" if cap == "qr" else "RFID 70 × 22"
    now = _now()
    rows = [printer_row(d, now) async for d in db.rfid_devices.find(
        {"type": "printer", "warehouse_id": warehouse_id}, DEVICE_SECRET_PROJECTION)] if warehouse_id else []
    capable = [p for p in rows if p["enabled"] and cap in p["capabilities"]]
    online = [p for p in capable if p["online"]]
    ready = [p for p in online if p["printer_ready"]]
    if not capable:
        state = "no_printer"
        warning = (f"Belum ada printer {what} aktif di gudang ini — label menunggu sampai printer didaftarkan dan "
                   "connector di PC gudang menyala." if cap == "rfid" else
                   "Belum ada printer di gudang ini yang dinyalakan untuk Label QR 58 × 40 — label menunggu sampai "
                   "admin mencentang 'Label QR 58 × 40' di Profil printer (media 58 × 40 tanpa inlay), atau cetak lewat "
                   "browser.")
    elif not online:
        last = max((p["last_heartbeat"] or "" for p in capable), default="")
        state = "offline"
        warning = ("Connector printer tidak aktif" + (f" (terakhir terlihat {last[:16].replace('T', ' ')} UTC)" if last
                                                      else " (belum pernah terlihat)")
                   + " — label menunggu sampai connector di PC gudang menyala.")
    elif not ready:
        p = online[0]
        st = PRINTER_STATE_LABEL.get(p.get("printer_state") or "unknown", p.get("printer_state") or "")
        state = "not_ready"
        warning = f"Printer {p.get('name') or p.get('code')}: {st} — label berikut menunggu sampai printer siap."
    else:
        state, warning = "ready", ""
    best = (ready or online or capable or [None])[0]
    return {"kind": kind, "capability": cap, "state": state, "warning": warning, "printers": capable,
            "online": len(online), "ready": len(ready), "best_printer_id": (best or {}).get("id")}


async def queue_ahead(warehouse_id: Optional[str], kind: str = "rfid_tag",
                      before: Optional[str] = None, exclude_id: Optional[str] = None) -> Dict[str, int]:
    """Job yang akan diambil printer LEBIH DULU (klaim FIFO `created_at`, jenis label berkemampuan sama)."""
    from services.rfid_printer_protocol import KIND_CAPABILITY
    cap = KIND_CAPABILITY.get(kind, "rfid")
    kinds = [k for k, c in KIND_CAPABILITY.items() if c == cap]
    q: Dict[str, Any] = {"warehouse_id": warehouse_id, "status": {"$in": ["queued", "printing"]}, "kind": {"$in": kinds}}
    if before:
        q["created_at"] = {"$lt": before}
    if exclude_id:
        q["id"] = {"$ne": exclude_id}
    jobs = labels = 0
    async for j in db.rfid_print_jobs.find(q, {"_id": 0, "counts": 1, "item_count": 1}):
        c = j.get("counts") or {}
        jobs += 1
        labels += int(c.get("pending", j.get("item_count") or 0) or 0) + int(c.get("started") or 0)
    return {"ahead_jobs": jobs, "ahead_labels": labels}


async def manual_mark(job: Dict[str, Any]) -> Dict[str, Any]:
    """"Tandai Tercetak" (pemilik 20 Des): job tag RFID hanya bila TIDAK ada printer RFID ber-connector aktif di gudang
    (printer yang aktif harus mencetak & membaca balik chip); izin persetujuan. Job QR/teks: izin pindai (tetap)."""
    from services.rfid_print_service import RFID_WRITE_KINDS
    rfid = job.get("kind") in RFID_WRITE_KINDS
    if job.get("status") != "queued":
        return {"allowed": False, "permission": "approve" if rfid else "scan", "reason": "Hanya job yang masih antre."}
    if not rfid:
        return {"allowed": True, "permission": "scan", "reason": ""}
    pr = await printer_readiness(job.get("warehouse_id"), job.get("kind") or "rfid_tag")
    if pr["online"]:
        return {"allowed": False, "permission": "approve", "reason": (
            "Printer RFID gudang ini aktif — biarkan printer mencetak (chip ditulis & dibaca balik). Untuk menghentikan "
            "label, pakai 'Batalkan label menunggu'.")}
    return {"allowed": True, "permission": "approve", "reason": ""}


async def job_context(job: Dict[str, Any]) -> Dict[str, Any]:
    """Tambahan rincian job untuk panel progres: printer gudang + peringatan, posisi antrean, izin Tandai Tercetak,
    progres pindai C5 (sesi verifikasi terbuka), label sedang dicetak."""
    kind = job.get("kind") or "rfid_tag"
    out: Dict[str, Any] = {}
    open_phase = job.get("status") in ("queued", "printing")
    pr = await printer_readiness(job.get("warehouse_id"), kind)
    out["printer"] = {k: pr[k] for k in ("state", "warning", "online", "ready", "capability")}
    out["printer"]["printers"] = [{k: p.get(k) for k in ("id", "name", "code", "online", "printer_state", "printer_ready",
                                                         "last_heartbeat", "printer_detail")} for p in pr["printers"]]
    if open_phase and pr["warning"]:
        out["printer_warning"] = pr["warning"]
    if job.get("status") == "queued" and not job.get("lease_live"):
        out.update(await queue_ahead(job.get("warehouse_id"), kind, job.get("created_at"), job.get("id")))
    out["manual_mark"] = await manual_mark(job)
    sess = await db.rfid_verify_sessions.find_one({"print_job_id": job.get("id"), "status": "open"},
                                                  {"_id": 0, "id": 1, "expected": 1, "proof_epcs": 1})
    if sess:
        main = {e["epc"] for e in sess.get("expected") or [] if not e.get("check")}
        out["verify_open"] = {"session_id": sess["id"], "expected": len(main),
                              "read": len(main & set(sess.get("proof_epcs") or []))}
    now_item = next((i for i in job.get("items") or [] if i.get("status") == "started"), None)
    if now_item:
        out["now_printing"] = {k: now_item.get(k) for k in ("item_id", "seq", "roll_no")}
    return out


# ─── Simulasi tanpa efek (dialog konfirmasi) ─────────────────────────────────
async def preview(roll_ids: List[str], source: str, scope_ids: List[str]) -> Dict[str, Any]:
    from services import rfid_label_template as tpl
    from services import rfid_print_service as rps
    from services import rfid_printer_protocol as prn
    if roll_ids:
        rolls, missing = await rolls_in_order(roll_ids)
    else:
        rolls, missing = await document_rolls(source, scope_ids), []
    out: Dict[str, Any] = {"kind": "rfid_tag", "source": (source or "")[:160], "source_label": await source_label(source),
                           "requested": len(rolls) + len(missing), "missing": missing, "blocked": None}
    outside = [r for r in rolls if r.get("owner_entity_id") not in scope_ids]
    if missing:
        out["blocked"] = f"{len(missing)} roll tidak ditemukan — muat ulang dokumen."
    elif outside:
        out["blocked"] = f"Roll {outside[0].get('roll_no')} di luar entitas Anda."
    elif len({r.get("owner_entity_id") for r in rolls}) > 1:
        out["blocked"] = "Roll milik lebih dari satu badan usaha — satu job = satu badan usaha. Pilih per PT."
    elif len({r.get("warehouse_id") for r in rolls}) > 1:
        out["blocked"] = "Roll berada di lebih dari satu gudang — satu job = satu gudang. Pilih per gudang."
    elif not rolls:
        out["blocked"] = "Dokumen ini belum punya roll."
    rows = await classify(rolls) if rolls else []
    meta = {r["id"]: r for r in rolls}
    prods, _pts = await rps.label_context(rolls) if rolls else ({}, {})
    for row in rows:
        r = meta[row["roll_id"]]
        p = prods.get(r.get("product_id")) or {}
        row.update(product_name=p.get("name", ""), sku=r.get("sku") or p.get("sku", ""),
                   qty=float(r.get("length_remaining") or 0), unit=r.get("unit", ""), lot=rps.roll_lot_text(r),
                   epc_tail=(row.get("epc") or "")[-8:])
    printable = [r for r in rows if r["action"] != "skip"]
    wh_id = rolls[0].get("warehouse_id") if rolls else None
    wh = await db.warehouses.find_one({"id": wh_id}, {"_id": 0, "id": 1, "name": 1, "code": 1}) if wh_id else None
    pr = await printer_readiness(wh_id, "rfid_tag")
    out.update(rows=rows, print_roll_ids=[r["roll_id"] for r in printable], print_count=len(printable),
               new_epc=sum(1 for r in printable if r["action"] == "new_epc"),
               write_epc=sum(1 for r in printable if r["action"] == "write_epc"),
               skipped=[{k: r[k] for k in ("roll_id", "roll_no", "code", "reason")} for r in rows if r["action"] == "skip"],
               skip_groups=skip_groups(rows), warehouse=wh, printer=pr, queue=await queue_ahead(wh_id, "rfid_tag"),
               note=("EPC baru dibuat sistem saat job dibuat lalu DITULIS ke chip oleh printer; chip dibaca balik (^HV). "
                     "Label yang hasilnya tidak pasti masuk 'Perlu tindak lanjut' — tidak ada cetak ulang otomatis."))
    if not out["blocked"] and not printable and rows:
        out["blocked"] = nothing_to_print(rows)
    out["can_create"] = not out["blocked"] and bool(printable)
    if printable:
        first = meta[printable[0]["roll_id"]]
        dev = await db.rfid_devices.find_one({"id": pr.get("best_printer_id")}, {"_id": 0, "api_key": 0, "api_key_hash": 0}) \
            if pr.get("best_printer_id") else None
        profile = prn.device_profile(dev) if dev else tpl.normalize_profile(None)
        p = prods.get(first.get("product_id"))
        snap = rps._snapshot(first, (p or {}).get("name", ""), first.get("sku") or (p or {}).get("sku", ""),
                             printable[0].get("epc") or "", p, _pts.get(first.get("owner_entity_id"), ""))
        out["label_preview"] = {"roll_no": first.get("roll_no"), "layout": tpl.layout(snap, profile, rfid=True),
                                "profile_key": tpl.profile_key(profile), "dpi": profile["dpi"],
                                "printer_name": (dev or {}).get("name") or (dev or {}).get("code"),
                                "epc_pending": not printable[0].get("epc")}
    return out


async def tagged_candidates(scope_ids: List[str], warehouse_id: Optional[str], limit: int = 500) -> Dict[str, Any]:
    """Tag RFID › Cetak & Verifikasi — roll ber-tag yang LABEL RFID-nya belum pernah dicetak (tag `pending_print`, atau
    tag aktif ber-EPC sistem tanpa bukti chip). Daftar `untagged-rolls` (roll tanpa tag) tidak berubah."""
    from services import rfid_service
    q: Dict[str, Any] = {"owner_entity_id": {"$in": scope_ids}, "status": {"$in": list(rfid_service.LIVE_TAG_STATUSES)},
                         "activated_at": {"$in": [None, ""]}, "activated_by_job": {"$exists": False},
                         "written_via": {"$exists": False}, "last_seen_at": {"$in": [None, ""]}}
    if warehouse_id:
        q["warehouse_id"] = warehouse_id
    scan = max(1, min(int(limit or 500), 2000))
    tags = await db.rfid_tags.find(q, {"_id": 0, "id": 1, "roll_id": 1}).sort("encoded_at", 1).to_list(scan * 2)
    by_roll = {t["roll_id"]: t["id"] for t in tags if t.get("roll_id")}
    rq: Dict[str, Any] = {"id": {"$in": list(by_roll)}, "status": {"$in": rfid_service.PHYSICAL_STATUSES},
                          "length_remaining": {"$gt": 0}}
    if warehouse_id:
        rq["warehouse_id"] = warehouse_id
    rolls = [r async for r in db.inventory_rolls.find(rq, {"_id": 0}) if by_roll.get(r["id"]) == r.get("rfid_tag_id")]
    rolls.sort(key=lambda r: r.get("roll_no") or "")
    rows = await classify(rolls) if rolls else []
    keep = {r["roll_id"]: r for r in rows if r["action"] == "write_epc"}
    pm = await rfid_service._product_map([r.get("product_id") for r in rolls if r["id"] in keep])
    out = []
    for r in rolls:
        if r["id"] not in keep or len(out) >= scan:
            continue
        p = pm.get(r.get("product_id"), {})
        out.append({"id": r["id"], "roll_no": r.get("roll_no"), "product_id": r.get("product_id"),
                    "warehouse_id": r.get("warehouse_id"), "lot": r.get("lot"), "length_remaining": r.get("length_remaining"),
                    "unit": r.get("unit"), "status": r.get("status"), "sku": p.get("sku", ""),
                    "product_name": p.get("name", ""), "print_state": "tag_belum_chip", "epc": keep[r["id"]].get("epc")})
    return {"count": len(out), "rolls": out, "truncated": len(tags) >= scan * 2}
