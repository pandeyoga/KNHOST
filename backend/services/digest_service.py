"""R6.6 — RINGKASAN HARIAN (Daily Digest) untuk kanal WhatsApp.

MASALAH yang diselesaikan: pada mode `instant`, setiap alert dikirim sebagai 1 pesan
WhatsApp ke setiap penerima → 1 hari bisa puluhan pesan (mis. 52 pesan/hari di data demo)
→ staf kebanjiran notifikasi dan alert penting jadi tenggelam.

SOLUSI: satu pesan RINGKAS per penerima per hari yang MENGGABUNGKAN alert sejenis
(dikelompokkan per tipe, diurut tingkat kepentingan) + contoh 1 judul per kelompok.

DESAIN
- Digest dibangun dari koleksi `notifications` (SSOT alert in-app) SEJAK RINGKASAN TERAKHIR nomor itu terkirim
  (G1-I, X1-14: dulu sejak tanggal UTC hari ini = pukul 07.00 WIB, sehingga alert sesudah ringkasan kemarin hilang),
  di-scope sesuai penerima (recipient_role ∈ {role, "all"} ATAU recipient_user == user.id)
  — identik dengan aturan scoping bell di `routers/notifications.py`.
- Dedupe: `digest:<YYYY-MM-DD>|<nomor>` → maksimal **1 digest per nomor per hari**
  (job boleh dijalankan berulang tanpa spam). Yang GAGAL terkirim dihitung `gagal` dan boleh dikirim ulang pada hari
  yang sama: baris kotak keluarnya diperbarui, bukan ditambah (G1-I putaran 2).
- Digest TIDAK membuat notifikasi in-app baru: bell tetap menampilkan item individual
  (di sana detail & aksi inline berada). Digest murni kanal WhatsApp.
- Mode `digest` (pengaturan `wa.delivery_mode`) menekan pengiriman per-alert; alert
  severity `critical` tetap dikirim langsung bila `wa.critical_bypass` aktif.
"""
from __future__ import annotations

import logging
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from pymongo.errors import DuplicateKeyError

from db import db
from core_utils import new_id, now_iso
from services.book_date import WIB, tanggal_buku
from services import wa_alert_service as wa

logger = logging.getLogger("alerts.digest")

MAX_GROUPS = 8          # maksimal kelompok yang ditulis di pesan (sisanya diringkas)
JAM_PERTAMA = 24        # nomor yang belum pernah menerima ringkasan: alert 24 jam terakhir
HARI_MUNDUR = 7         # ringkasan terakhir lebih lama dari ini (mis. baru kembali ke mode ringkasan) → 7 hari terakhir
SEV_ICON = {"critical": "\U0001F534", "warning": "\U0001F7E0", "info": "\u2139\uFE0F"}

# Label ramah-manusia per tipe notifikasi (fallback: tipe mentah dirapikan).
GROUP_LABEL = {
    "ar_overdue": "Piutang jatuh tempo",
    "ap_due": "Hutang supplier jatuh tempo",
    "depreciation_due": "Reminder penyusutan aset",
    "budget_alert": "Anggaran over/mendekati batas",
    "production_stalled": "Work Order produksi tertunda",
    "ops_stalled": "Tugas gudang tertunda",
    "low_stock": "Stok menipis",
    "reservation_expiring": "Reservasi mendekati kedaluwarsa",
    "pay_due_soon": "Batas bayar pesanan segera habis",              # LB-T5
    "lapor_bayar_lewat_batas": "Lapor bayar menunggu melewati batas",  # LB-T5
    "bayar_masuk_mutasi": "Pembayaran masuk lewat mutasi bank",       # F1
    "ringkasan_mutasi_otomatis": "Kwitansi otomatis dari mutasi bank",  # F1
    "kas_keluar_diajukan": "Kas keluar manual menunggu persetujuan",   # KB-2 T3
    "kas_keluar_diputus": "Putusan pengajuan kas keluar manual",       # KB-2 T3
    "lpj_uang_muka_tenggat": "Tenggat LPJ uang muka",                  # KB-4 T2
    "order_approval": "Order menunggu persetujuan",
    "po_approval": "PO menunggu persetujuan",
    "order_split": "Order split antar gudang",
    "escalation": "ESKALASI belum ditindak",
    "wa_test": "Tes kanal WhatsApp",
}


def group_label(notif_type: str) -> str:
    if notif_type in GROUP_LABEL:
        return GROUP_LABEL[notif_type]
    return (notif_type or "lainnya").replace("_", " ").capitalize()


def _today() -> str:
    return tanggal_buku()   # G1-I (X1-13) — tanggal WIB


async def _sejak(phone: str, sampai: str) -> str:
    """Batas awal isi ringkasan untuk satu nomor: akhir isi ringkasan terakhir yang TERKIRIM ke nomor itu (yang gagal
    terkirim tidak dihitung, isinya ikut lagi)."""
    akhir = datetime.fromisoformat(sampai)
    q: Dict[str, Any] = {"notif_type": "daily_digest", "status": {"$in": ["sent", "simulated"]}}
    if phone:
        q["to"] = phone
    lalu = await db.sys_wa_outbox.find_one(q, {"_id": 0, "created_at": 1, "digest_until": 1}, sort=[("created_at", -1)])
    if not lalu:
        return (akhir - timedelta(hours=JAM_PERTAMA)).isoformat()
    return max(str(lalu.get("digest_until") or lalu.get("created_at") or ""),
               (akhir - timedelta(days=HARI_MUNDUR)).isoformat())


def _fmt_jam(stempel: str) -> str:
    """Stempel UTC → "23 Des 08.30" (WIB)."""
    try:
        t = datetime.fromisoformat(stempel).astimezone(WIB)
    except ValueError:
        return ""
    return f"{_fmt_tanggal(t.date().isoformat()).rsplit(' ', 1)[0]} {t:%H.%M}"


def _fmt_tanggal(day: str) -> str:
    bulan = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
             "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
    try:
        y, m, d = day.split("-")
        return f"{int(d)} {bulan[int(m) - 1]} {y}"
    except (ValueError, IndexError):
        return day


# ═══ Penerima digest ═════════════════════════════════════════════════════════
async def digest_recipients(wa_cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Daftar penerima unik per nomor: user aktif ber-nomor + nomor PIC (opsional).

    PIC menerima digest ber-scope `admin` (pandangan menyeluruh).
    """
    out: List[Dict[str, Any]] = []
    seen = set()

    def _add(name: str, role: str, phone: str, user_id: Optional[str]):
        p = wa.format_id_phone(phone)
        if not p or p in seen or not wa.valid_phone(p):
            return
        seen.add(p)
        out.append({"name": name, "role": role, "phone": p, "user_id": user_id})

    if wa_cfg.get("send_to_roles", True):
        users = await db.users.find(
            {"status": "active"},
            {"_id": 0, "id": 1, "name": 1, "role": 1, "phone": 1}).to_list(300)
        for u in users:
            phone = await wa._phone_for_user(u)  # noqa: SLF001 — helper internal modul kembar
            _add(u.get("name", ""), u.get("role", ""), phone, u.get("id"))
    if wa_cfg.get("pic_number"):
        _add("PIC Notifikasi", "admin", wa_cfg["pic_number"], None)
    return out


# ═══ Pengelompokan ═══════════════════════════════════════════════════════════
async def summarize_for(user_id: Optional[str], role: str, sejak: str,
                        min_rank: int, sampai: str = "") -> Dict[str, Any]:
    """Kelompokkan notifikasi pada rentang [`sejak`, `sampai`) yang terlihat oleh 1 penerima.

    Aturan scope SELARAS `wa_alert_service.resolve_recipients`:
    - `admin` menerima salinan SEMUA alert (admin selalu tahu kondisi kritikal),
    - peran lain hanya alert yang ditujukan ke perannya, ke \"all\", atau ke dirinya.
    Dengan begitu isi ringkasan == apa yang akan diterima orang itu pada mode instan.
    """
    q: Dict[str, Any] = {"created_at": {"$gte": sejak, **({"$lt": sampai} if sampai else {})}}
    user_doc = (await db.users.find_one({"id": user_id}, {"_id": 0, "password_hash": 0})
                if user_id else None) or {"id": user_id, "role": role}
    # P20 DOC-05 — admin pun TIDAK menerima notifikasi pribadi orang lain (mis. laporan AI terjadwal).
    from services.nominal import kabar_untuk
    from services.notification_scope import relevance_filter
    q = {"$and": [q, await relevance_filter(user_doc)]}
    if user_id:
        # GN-16 — digest hanya entitas penugasan penerima (+ notifikasi global tanpa entitas)
        from entity_scope import allowed_entities_for
        ents = await allowed_entities_for(user_doc)
        # G3-A — petugas gudang: sama dengan loncengnya, yaitu kabar gudangnya dari PT mana pun dan tanpa pekerjaan gudang lain
        from services.lingkup_gudang import kabar_gudang_lain, klausa_kabar
        gudang = await klausa_kabar(user_doc)
        q = {"$and": [q, {"$or": [{"entity_id": {"$in": list(ents) + [None, ""]}}, *([gudang] if gudang else [])]}]}
        luar = await kabar_gudang_lain(user_doc, q)
        q["$and"] += [{"id": {"$nin": luar}}] if luar else []
    if min_rank > 1:   # tingkat tak dikenal/kosong dianggap "info" (1)
        q["$and"].append({"severity": {"$in": [s for s, r in wa.SEVERITY_RANK.items() if r >= min_rank]}})
    # G1-I (K3) — dihitung di basis data, tanpa batas jumlah (dulu hanya 1.000 pertama yang terhitung). Baris hasil =
    # jenis × tingkat; contoh judul = alert terbaru pada tingkat tertinggi kelompoknya.
    rows = await db.notifications.aggregate([
        {"$match": q}, {"$sort": {"created_at": -1}},
        {"$group": {"_id": {"type": "$type", "severity": "$severity"}, "n": {"$sum": 1},
                    "title": {"$first": "$title"}}},
    ], allowDiskUse=True).to_list(None)
    unread = await db.notifications.count_documents(
        {"$and": [*q["$and"], {"read": {"$ne": True}}, *([{"read_by": {"$ne": user_id}}] if user_id else [])]})

    groups: Dict[str, Dict[str, Any]] = {}
    for r in sorted(rows, key=lambda x: -wa.SEVERITY_RANK.get(x["_id"].get("severity") or "info", 1)):
        key, sev = r["_id"].get("type") or "lainnya", r["_id"].get("severity") or "info"
        g = groups.setdefault(key, {"type": key, "label": group_label(key), "count": 0,
                                    "rank": wa.SEVERITY_RANK.get(sev, 1), "severity": sev, "sample": ""})
        g["count"] += r["n"]
        g["sample"] = g["sample"] or (await kabar_untuk(user_doc, {"title": r.get("title") or ""}))["title"]
    total = sum(g["count"] for g in groups.values())
    ordered = sorted(groups.values(), key=lambda g: (-g["rank"], -g["count"], g["label"]))
    return {"groups": ordered, "total": total, "unread": unread}


def compose_digest(recipient: Dict[str, Any], summary: Dict[str, Any], day: str, sejak: str = "") -> str:
    """Susun teks WhatsApp ringkas (satu pesan menggantikan puluhan pesan per-alert)."""
    lines = ["*KAIN NUSANTARA ERP* \u00b7 \U0001F4CB RINGKASAN HARIAN",
             f"{_fmt_tanggal(day)} \u00b7 {recipient['name']} ({recipient['role']})",
             *([f"Sejak {_fmt_jam(sejak)} WIB"] if _fmt_jam(sejak) else []), ""]
    shown = summary["groups"][:MAX_GROUPS]
    for g in shown:
        icon = SEV_ICON.get(g["severity"], SEV_ICON["info"])
        lines.append(f"{icon} *{g['label']}* \u2014 {g['count']}")
        if g["sample"]:
            lines.append(f"   \u2022 {g['sample'][:70]}")
    sisa = len(summary["groups"]) - len(shown)
    if sisa > 0:
        lines.append(f"\u2026 dan {sisa} kelompok alert lain.")
    lines += ["", f"Total {summary['total']} alert ({summary['unread']} belum dibaca).",
              "Detail & tindak lanjut ada di menu Notifikasi aplikasi."]
    return "\n".join(lines)


# ═══ Job ═════════════════════════════════════════════════════════════════════
async def _kirim_satu(cfg: Dict[str, Any], r: Dict[str, Any], day: str, min_rank: int) -> str:
    """Kirim ringkasan hari itu ke satu penerima → `terkirim` · `gagal` · `dilewati` (sudah terkirim / sedang dikirim
    proses lain) · `kosong`. Klaim per nomor per hari menjaga dua run bersamaan; klaim dilepas bila tidak jadi terkirim
    supaya run berikutnya pada hari itu mencoba lagi."""
    key = f"digest:{day}|{r['phone']}"
    # P20 DOC-05 — klaim unik: dua run bersamaan (jadwal + manual) tidak mengirim ganda.
    try:
        await db.sys_digest_claims.insert_one({"key": key, "created_at": now_iso()})
    except DuplicateKeyError:
        return "dilewati"
    lama = await db.sys_wa_outbox.find_one({"dedupe_key": key}, {"_id": 0, "status": 1})
    if lama and lama.get("status") != "failed":
        return "dilewati"
    dikirim = False
    try:
        sampai = datetime.now(timezone.utc).isoformat()
        sejak = await _sejak(r["phone"], sampai)
        summary = await summarize_for(r.get("user_id"), r.get("role", ""), sejak, min_rank, sampai)
        if summary["total"] == 0:
            await db.sys_digest_claims.delete_one({"key": key})
            return "kosong"
        text = compose_digest(r, summary, day, sejak)
        top_sev = summary["groups"][0]["severity"]
        notif = {"id": "", "type": "daily_digest", "severity": top_sev,
                 "title": f"Ringkasan harian {_fmt_tanggal(day)}", "body": text}
        res = await wa._dispatch(cfg, r["phone"], text, notif)  # noqa: SLF001
        dikirim = res["status"] in ("sent", "simulated")
        await db.sys_wa_outbox.update_one({"dedupe_key": key}, {"$set": {
            "to": r["phone"], "to_name": r["name"], "to_role": r.get("role", ""),
            "notification_id": "", "notif_type": "daily_digest", "severity": top_sev,
            "title": notif["title"], "text": text,
            "provider": res["provider"], "status": res["status"],
            "error": res["error"], "message_id": res["message_id"],
            "entity_id": None, "sent_at": now_iso() if dikirim else "",
            "digest_groups": len(summary["groups"]), "digest_alerts": summary["total"],
            "digest_since": sejak, "digest_until": sampai, **({"retried_at": now_iso()} if lama else {}),
        }, "$setOnInsert": {"id": new_id("waout"), "created_at": now_iso()}}, upsert=True)
    except Exception as exc:  # noqa: BLE001 — satu penerima gagal tidak menghentikan penerima lain
        logger.warning("[digest] ringkasan %s gagal: %s", key, exc)
    if dikirim:
        return "terkirim"
    await db.sys_digest_claims.delete_one({"key": key})
    return "gagal"


async def job_daily_digest() -> Dict[str, Any]:
    """Kirim 1 pesan ringkasan per penerima (dedupe harian). Yang gagal dihitung `gagal`; tidak satu pun terkirim →
    `semua_gagal` (status tugas "Gagal"). Dijalankan ulang hari itu: hanya yang gagal yang dikirim lagi."""
    st = await wa.raw_settings()
    cfg = st["wa"]
    if not cfg.get("enabled"):
        return {"created": 0, "scanned": 0,
                "detail": "kanal WhatsApp nonaktif — ringkasan tidak dikirim"}
    day = _today()
    min_rank = wa.SEVERITY_RANK.get(cfg.get("min_severity", "warning"), 2)
    recipients = await digest_recipients(cfg)
    await db.sys_digest_claims.create_index("key", unique=True, name="kn_digest_claim_key")
    n = Counter([await _kirim_satu(cfg, r, day, min_rank) for r in recipients])
    detail = (f"{n['terkirim']} ringkasan terkirim dari {len(recipients)} penerima "
              f"(dilewati: {n['dilewati']} sudah dikirim hari ini, {n['kosong']} tanpa alert)")
    if n["gagal"]:
        detail += f" · {n['gagal']} gagal terkirim, dikirim lagi bila tugas ini dijalankan ulang hari ini"
    out = {"created": n["terkirim"], "scanned": len(recipients), "gagal": n["gagal"], "detail": detail}
    if n["gagal"] and not n["terkirim"]:
        out["semua_gagal"] = f"{n['gagal']} ringkasan WhatsApp gagal terkirim, tidak ada yang berhasil."
    return out


async def preview_digest(role: str = "admin", user_id: Optional[str] = None) -> Dict[str, Any]:
    """Pratinjau isi ringkasan berikutnya: sejak ringkasan terakhir terkirim (dipakai UI sebelum mengaktifkan mode
    Ringkasan)."""
    st = await wa.raw_settings()
    cfg = st["wa"]
    day = _today()
    min_rank = wa.SEVERITY_RANK.get(cfg.get("min_severity", "warning"), 2)
    sampai = datetime.now(timezone.utc).isoformat()
    sejak = await _sejak("", sampai)
    summary = await summarize_for(user_id, role, sejak, min_rank, sampai)
    who = {"name": "Pratinjau", "role": role}
    return {"day": day, "role": role, "groups": summary["groups"],
            "total": summary["total"], "unread": summary["unread"],
            "text": compose_digest(who, summary, day, sejak) if summary["total"] else "", "since": sejak,
            "min_severity": cfg.get("min_severity", "warning"),
            "delivery_mode": cfg.get("delivery_mode", "instant"),
            "wa_enabled": bool(cfg.get("enabled"))}
