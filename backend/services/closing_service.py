"""FINANCE — Tutup Buku (Period Closing) bulanan & tahunan.

Alur: hitung Laba-Rugi OPERASIONAL periode (mengecualikan jurnal penutup) →
buat jurnal penutup otomatis yang me-nol-kan akun pendapatan & beban dan
memindahkan Laba/Rugi Bersih ke **Laba Ditahan (3-2000)** → simpan record
`period_closings` dan tandai periode tertutup.

Prinsip:
- Neraca (balance_sheet) MENYERTAKAN jurnal penutup → Laba Ditahan bertambah,
  "Laba Tahun Berjalan" berkurang (benar secara akuntansi, tetap seimbang).
- Laba-Rugi (income_statement) MENGECUALIKAN jurnal penutup → angka operasional
  periode tetap stabil walau sudah ditutup.
- Gelombang 3 F-9(a): **closing TAHUNAN diperbolehkan di atas closing bulanan**.
  Jurnal tahunan hanya menutup **SISA** yang belum ditutup bulanan (residual per
  akun = operasional − yang sudah ditutup). Blokir hanya bila TAHUN vs TAHUN
  (atau menutup bulan yang tahunnya sudah ditutup).
- Gelombang 3 F-9(b): posting/void jurnal backdate ke periode tertutup menandai
  closing **STALE** (via `gl_service._mark_stale_closings`) → owner dapat
  **Tutup Ulang** (reclose) untuk menghitung ulang snapshot.
- Locking bersifat SOFT (peringatan di UI), tidak memblokir posting jurnal.

Scope: per-entitas (buku terpisah per PT, F0-E). Caller (router) menyuntik
`entity_id` konkret.
"""
import calendar
import uuid
from datetime import date as _date, timedelta
from typing import Any, Dict, List, Optional

from db import db
from core_utils import now_iso, new_id, safe_doc, rupiah
from services import analytics_time
from services import financial_statement_service as fs
from services import gl_service

RETAINED_EARNINGS = "3-2000"  # Laba Ditahan
EPS = 0.005
# Keputusan pemilik K-15 (26 Okt) — tutup buku DIBLOKIR selama saldo Suspense (1-9999) ≠ 0; hanya admin yang boleh
# menembus, wajib dengan alasan (panjang minimum seragam K-14 = 5 huruf) yang tersimpan di record & jejak audit.
# KF-T7 (#65) — panjang minimumnya pengaturan `periode.suspense_reason_min_chars` (bawaan 5, grup).


async def suspense_reason_min_chars() -> int:
    """KF-T7 — panjang minimum alasan menembus blokir Suspense saat tutup buku."""
    from services.nilai_pengaturan import nilai
    return int(await nilai("periode.suspense_reason_min_chars"))


class SuspenseNotZero(ValueError):
    """Tutup buku ditolak karena saldo Suspense belum nol (tanpa alasan tembus admin)."""

    def __init__(self, balance: float, message: str):
        super().__init__(message)
        self.balance = balance


class SuspenseOverrideForbidden(PermissionError):
    """Alasan tembus dikirim oleh peran selain admin."""


# ─── Util periode ─────────────────────────────────────────────────────────────

def _period_bounds(period_type: str, period_key: str, fy_end_month: int = 12):
    """Kembalikan (start_date, end_date) 'YYYY-MM-DD' untuk periode.

    FASE G-0 — `fy_end_month` berasal dari setting `finance.fiscal_year_end_month`
    (dulu tombol palsu tanpa consumer). Untuk `period_type="year"`, batas tahun buku
    mengikuti bulan tutup: mis. bulan tutup 3 ⇒ tahun buku 2026 = 2025-04-01 s/d 2026-03-31.
    """
    if period_type == "year":
        y = int(period_key)
        fy_end_month = max(1, min(12, int(fy_end_month or 12)))
        if fy_end_month == 12:
            return f"{y}-01-01", f"{y}-12-31"
        start_month = fy_end_month + 1
        last = calendar.monthrange(y, fy_end_month)[1]
        return f"{y - 1}-{start_month:02d}-01", f"{y}-{fy_end_month:02d}-{last:02d}"
    # month: "YYYY-MM"
    parts = period_key.split("-")
    y, m = int(parts[0]), int(parts[1])
    last = calendar.monthrange(y, m)[1]
    return f"{y}-{m:02d}-01", f"{y}-{m:02d}-{last:02d}"


async def period_bounds(period_type: str, period_key: str,
                        entity_id: Optional[str] = None):
    """Batas periode dengan bulan tutup tahun buku dari konfigurasi entitas."""
    from services.config_resolver import value_of
    try:
        fy_end = int(await value_of("finance.fiscal_year_end_month",
                                    {"entity_id": entity_id}) or 12)
    except (TypeError, ValueError):
        fy_end = 12
    return _period_bounds(period_type, period_key, fy_end)


_MONTHS_ID = ["", "Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
              "Agustus", "September", "Oktober", "November", "Desember"]


def _period_label(period_type: str, period_key: str) -> str:
    if period_type == "year":
        return f"Tahun {period_key}"
    try:
        y, m = period_key.split("-")
        return f"{_MONTHS_ID[int(m)]} {y}"
    except Exception:
        return period_key


def _today_wib() -> str:
    """PK-11 — "hari ini" = tanggal WIB server (dipanggil lewat nama modul supaya bisa diganti di tes)."""
    return analytics_time.now_wib().date().isoformat()


def _earliest_close_date(end: str) -> str:
    """Sehari sesudah akhir periode — tanggal paling awal periode boleh ditutup."""
    return (_date.fromisoformat(end) + timedelta(days=1)).isoformat()


def _not_ended_message(period_type: str, period_key: str, end: str) -> str:
    d = _date.fromisoformat(_earliest_close_date(end))
    tgl = f"{d.day} {_MONTHS_ID[d.month]} {d.year}"   # bulan ditulis penuh, sama dengan label periode
    return (f"Periode {_period_label(period_type, period_key)} belum berakhir — tutup buku baru bisa dilakukan "
            f"mulai {tgl}.")


def _overlaps(a_start: str, a_end: str, b_start: str, b_end: str) -> bool:
    return not (a_end < b_start or a_start > b_end)


# ─── Jurnal penutup (residual-aware — F-9a) ──────────────────────────────────

def _close_line(code: str, name: str, is_revenue: bool, amt: float,
                ac: Dict[str, Any]):
    """Bangun 1 baris jurnal penutup RESIDUAL untuk 1 akun.

    `amt` = saldo OPERASIONAL akun pada periode (income_statement). `ac` = jumlah
    yang SUDAH ditutup (debit/kredit) oleh closing lain dalam periode. Baris yang
    dihasilkan hanya menutup SISA-nya. Return (line|None, debit, credit)."""
    amt = round(float(amt or 0), 2)
    acd = round(float(ac.get("debit", 0) or 0), 2)
    acc = round(float(ac.get("credit", 0) or 0), 2)
    if is_revenue:
        # pendapatan (normal kredit): ditutup dgn DEBIT. Sudah ditutup net = acd − acc.
        residual = round(amt - (acd - acc), 2)
        if residual > EPS:
            return {"account_code": code, "debit": residual, "credit": 0.0,
                    "description": f"Tutup {name}"}, residual, 0.0
        if residual < -EPS:
            return {"account_code": code, "debit": 0.0, "credit": -residual,
                    "description": f"Tutup {name}"}, 0.0, -residual
    else:
        # beban (normal debit): ditutup dgn KREDIT. Sudah ditutup net = acc − acd.
        residual = round(amt - (acc - acd), 2)
        if residual > EPS:
            return {"account_code": code, "debit": 0.0, "credit": residual,
                    "description": f"Tutup {name}"}, 0.0, residual
        if residual < -EPS:
            return {"account_code": code, "debit": -residual, "credit": 0.0,
                    "description": f"Tutup {name}"}, -residual, 0.0
    return None, 0.0, 0.0


def _build_closing_lines(stmt: Dict[str, Any],
                         already_closed: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Bangun baris jurnal penutup dari Laba-Rugi periode, kurangi yang sudah ditutup.

    - Akun pendapatan (normal kredit) → DEBIT sisa.
    - Akun beban (normal debit) → KREDIT sisa.
    - Selisih (Laba/Rugi Bersih residual) → Laba Ditahan (3-2000).
    """
    already_closed = already_closed or {}
    lines: List[Dict[str, Any]] = []
    total_debit = 0.0
    total_credit = 0.0
    for sec in stmt.get("sections", []):
        is_revenue = sec.get("key") == "revenue"
        for ln in sec.get("lines", []):
            code = ln.get("code")
            if not code:
                continue
            name = ln.get("name", code)
            amt = float(ln.get("amount", 0) or 0)
            line, d, c = _close_line(code, name, is_revenue, amt, already_closed.get(code, {}))
            if line:
                lines.append(line)
                total_debit += d
                total_credit += c

    diff = round(total_debit - total_credit, 2)  # >0 → laba (butuh kredit ke RE)
    if abs(diff) > EPS:
        if diff > 0:
            lines.append({"account_code": RETAINED_EARNINGS, "debit": 0.0, "credit": diff,
                          "description": "Laba Bersih → Laba Ditahan"})
        else:
            lines.append({"account_code": RETAINED_EARNINGS, "debit": -diff, "credit": 0.0,
                          "description": "Rugi Bersih → Laba Ditahan"})
    return lines


def _residual_net(lines: List[Dict[str, Any]]) -> float:
    """Laba/rugi bersih yang benar-benar ditutup oleh baris (dari baris Laba Ditahan)."""
    for ln in lines:
        if ln.get("account_code") == RETAINED_EARNINGS:
            return round(float(ln.get("credit", 0) or 0) - float(ln.get("debit", 0) or 0), 2)
    return 0.0


# ─── Query / list ──────────────────────────────────────────────────────────────

async def list_closings(entity_id: str) -> List[Dict[str, Any]]:
    rows = await db.period_closings.find({"entity_id": entity_id}, {"_id": 0}) \
        .sort("end_date", -1).to_list(None)
    return rows


async def _already_closed_amounts(entity_id: str, start: str, end: str,
                                  exclude_closing_id: Optional[str] = None) -> Dict[str, Dict[str, float]]:
    """Σ baris jurnal PENUTUP (source_type='closing', non-void) dalam [start,end] per akun.

    Dipakai untuk closing TAHUNAN di atas closing bulanan: tahunan hanya menutup
    sisa yang belum ditutup. `exclude_closing_id` = jangan hitung JE milik closing
    yang sedang di-tutup-ulang (reclose)."""
    q = {"entity_id": entity_id, "source_type": "closing", "status": {"$ne": "void"}}
    out: Dict[str, Dict[str, float]] = {}
    async for je in db.journal_entries.find(q, {"_id": 0, "lines": 1, "date": 1, "source_id": 1}):
        d = (je.get("date", "") or "")[:10]
        if not d or not (start <= d <= end):
            continue
        if exclude_closing_id and je.get("source_id") == exclude_closing_id:
            continue
        for l in je.get("lines", []):
            code = l.get("account_code", "")
            if not code or code == RETAINED_EARNINGS:
                continue
            acc = out.setdefault(code, {"debit": 0.0, "credit": 0.0})
            acc["debit"] += float(l.get("debit", 0) or 0)
            acc["credit"] += float(l.get("credit", 0) or 0)
    return out


async def _blocking_closing(entity_id: str, period_type: str, start: str, end: str,
                            exclude_closing_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Cari penutupan AKTIF (status closed) yang MEMBLOKIR penutupan periode ini.

    - Menutup TAHUN → hanya diblokir TAHUN lain yang overlap (bulanan di dalamnya
      DIPERBOLEHKAN, di-net-kan sebagai residual — F-9a).
    - Menutup BULAN → diblokir bulan yang sama ATAU tahun yang sudah menutupinya.
    """
    rows = await db.period_closings.find(
        {"entity_id": entity_id, "status": "closed"}, {"_id": 0}).to_list(500)
    for r in rows:
        if exclude_closing_id and r.get("id") == exclude_closing_id:
            continue
        if not _overlaps(start, end, r.get("start_date", ""), r.get("end_date", "")):
            continue
        if period_type == "year":
            if r.get("period_type") == "year":
                return r
            continue  # closing bulanan di dalam tahun → boleh (residual)
        return r  # menutup bulan → diblokir oleh bulan sama / tahun yang menutupinya
    return None


async def _bulan_terbuka_sebelum(entity_id: str, start: str) -> Optional[str]:
    """P1-A (C1) — bulan ("TTTT-BB") paling awal sebelum `start` yang berisi jurnal dan belum tercakup penutupan mana pun
    (bulanan atau tahunan). Bulan tanpa jurnal tidak dihitung. Jurnal batal dan jurnal penutup tidak dihitung."""
    tutup = await db.period_closings.find(
        {"entity_id": entity_id, "status": "closed", "start_date": {"$lt": start}},
        {"_id": 0, "start_date": 1, "end_date": 1}).to_list(500)
    q: Dict[str, Any] = {"entity_id": entity_id, "status": {"$ne": "void"}, "source_type": {"$ne": "closing"},
                         "date": {"$gt": "", "$lt": start}}
    if tutup:
        q["$nor"] = [{"date": {"$gte": r["start_date"], "$lt": _earliest_close_date(r["end_date"])}} for r in tutup]
    je = await db.journal_entries.find_one(q, {"_id": 0, "date": 1}, sort=[("date", 1)])
    return je["date"][:7] if je else None


async def periksa_urutan(entity_id: str, period_type: str, period_key: str, start: str) -> Optional[Dict[str, Any]]:
    """P1-A (C1) — bulan sebelumnya yang masih terbuka → `{period_key, period_label, message, blocks}`; `blocks` mengikuti
    pengaturan `periode.tutup_berurutan`. None = urut. Pintu ini dipakai pratinjau, daftar periksa, dan tutup buku."""
    from services.config_resolver import value_of
    bulan = await _bulan_terbuka_sebelum(entity_id, start)
    if not bulan:
        return None
    label = _period_label("month", bulan)
    pesan = (f"{label} belum ditutup dan ada jurnalnya. Tutup {label} dulu, baru {_period_label(period_type, period_key)}.")
    y, m = int(bulan[:4]), int(bulan[5:7])
    for tahun in (y, y + 1):   # tahun buku yang memuat bulan itu; ditawarkan bila seluruhnya sebelum periode ini
        a, z = await period_bounds("year", str(tahun), entity_id)
        if a <= f"{y}-{m:02d}-01" <= z:
            pesan += f" Bisa juga sekaligus: tutup Tahun {tahun}." if z < start else ""
            break
    return {"period_key": bulan, "period_label": label, "message": pesan,
            "blocks": bool(await value_of("periode.tutup_berurutan", {"entity_id": entity_id}))}


async def _tolak_bila_melompat(entity_id: str, period_type: str, period_key: str, start: str) -> None:
    lama = await periksa_urutan(entity_id, period_type, period_key, start)
    if lama and lama["blocks"]:
        raise ValueError(lama["message"])


async def preview(period_type: str, period_key: str, entity_id: str) -> Dict[str, Any]:
    start, end = await period_bounds(period_type, period_key, entity_id)
    scope = {"entity_id": entity_id}
    stmt = await fs.income_statement(start=start, end=end, scope=scope)
    already = await _already_closed_amounts(entity_id, start, end)
    lines = _build_closing_lines(stmt, already)
    blocking = await _blocking_closing(entity_id, period_type, start, end)
    suspense = await gl_service.suspense_balance(entity_id, as_of=end)
    period_ended = end < _today_wib()   # PK-11 — periode yang belum lewat tidak bisa ditutup
    lama = await periksa_urutan(entity_id, period_type, period_key, start)   # P1-A (C1)
    return {
        "period_type": period_type,
        "period_key": period_key,
        "period_label": _period_label(period_type, period_key),
        "start_date": start,
        "end_date": end,
        "entity_id": entity_id,
        "revenue_total": stmt.get("revenue_total", 0),
        "expense_total": round(stmt.get("cogs_total", 0) + stmt.get("opex_total", 0), 2),
        "net_income": stmt.get("net_income", 0),
        "residual_net_income": _residual_net(lines),
        "closing_lines": lines,
        "retained_earnings_account": RETAINED_EARNINGS,
        "can_close": blocking is None and period_ended and not (lama and lama["blocks"]),
        "period_ended": period_ended,
        "earliest_close_date": _earliest_close_date(end),
        "blocking_closing": blocking,
        "earlier_open": lama,
        "suspense_balance": suspense,
        "suspense_warning": abs(suspense) > EPS,
        # K-15 — suspense ≠ 0 MEMBLOKIR tutup buku (bukan sekadar peringatan); admin dapat menembus dengan alasan.
        "suspense_blocks_close": abs(suspense) > EPS,
        "suspense_override_min_len": await suspense_reason_min_chars(),
    }


def _suspense_message(balance: float) -> str:
    return (f"Tutup buku diblokir: saldo Suspense (1-9999) belum nol ({rupiah(balance)}). "
            "Reklasifikasi dulu di Tutup Buku › seksi Akun sementara, atau admin menembus blokir dengan alasan.")


async def check_suspense_gate(entity_id: str, end: str, override_reason: str = "",
                              can_override: bool = False,
                              actor_name: str = "") -> Optional[Dict[str, Any]]:
    """K-15 — gerbang suspense untuk tutup buku.

    Saldo 0 → None (lolos). Saldo ≠ 0 tanpa alasan → `SuspenseNotZero`. Alasan dari non-admin →
    `SuspenseOverrideForbidden`. Alasan lebih pendek dari `suspense_reason_min_chars()` (bawaan 5 huruf) → ValueError.
    Lolos dengan alasan → dict catatan tembus.
    """
    balance = await gl_service.suspense_balance(entity_id, as_of=end)
    if abs(balance) <= EPS:
        return None
    reason = (override_reason or "").strip()
    if not reason:
        raise SuspenseNotZero(balance, _suspense_message(balance))
    if not can_override:
        raise SuspenseOverrideForbidden("Hanya admin yang dapat menembus blokir Suspense saat tutup buku.")
    minimal = await suspense_reason_min_chars()
    if len(reason) < minimal:
        raise ValueError(f"Alasan menembus blokir Suspense minimal {minimal} huruf.")
    return {"reason": reason, "suspense_balance": balance, "by": actor_name or "system", "at": now_iso()}


# ─── Aksi close / reopen / reclose ───────────────────────────────────────────────

async def close_period(period_type: str, period_key: str, actor: Dict[str, Any],
                       entity_id: str, note: str = "", suspense_override_reason: str = "",
                       can_override_suspense: bool = False) -> Dict[str, Any]:
    if period_type not in ("month", "year"):
        raise ValueError("period_type harus 'month' atau 'year'.")
    start, end = await period_bounds(period_type, period_key, entity_id)
    # PK-11 (GL-04) — akhir periode harus sudah lewat (tanggal WIB), diperiksa sebelum kunci diambil.
    if end >= _today_wib():
        raise ValueError(_not_ended_message(period_type, period_key, end))
    # FN-13 — klaim atomik per entitas: close (bulan/tahun) tidak boleh berjalan bersamaan.
    token = await _acquire_close_lock(entity_id, f"{period_type}:{period_key}", actor.get("name", ""))
    try:
        return await _close_period_locked(period_type, period_key, actor, entity_id, note, start, end,
                                          suspense_override_reason, can_override_suspense)
    finally:
        await _release_close_lock(entity_id, token)


CLOSE_LOCK_STALE_SECONDS = 600


async def _acquire_close_lock(entity_id: str, period: str, actor: str) -> str:
    """Kunci per PT berpemilik (PK-11): mengembalikan `token` acak yang disimpan di dokumen kunci — juga saat
    mengambil alih kunci basi — sehingga hanya pemiliknya yang bisa melepas."""
    from datetime import datetime, timedelta as _td, timezone
    from pymongo.errors import DuplicateKeyError
    now = datetime.now(timezone.utc)
    token = uuid.uuid4().hex
    try:
        await db.period_close_locks.insert_one(
            {"_id": entity_id, "token": token, "period": period, "by": actor, "started_at": now.isoformat()})
        return token
    except DuplicateKeyError:
        pass
    stale_before = (now - _td(seconds=CLOSE_LOCK_STALE_SECONDS)).isoformat()
    taken = await db.period_close_locks.find_one_and_update(
        {"_id": entity_id, "started_at": {"$lt": stale_before}},
        {"$set": {"token": token, "period": period, "by": actor, "started_at": now.isoformat()}})
    if not taken:
        raise ValueError("Tutup buku badan usaha ini sedang diproses — tunggu lalu muat ulang.")
    return token


async def _release_close_lock(entity_id: str, token: str) -> None:
    """Lepas kunci hanya bila masih milik `token` ini (proses lama yang kuncinya diambil alih tidak menghapus kunci
    proses baru)."""
    await db.period_close_locks.delete_one({"_id": entity_id, "token": token})


INTERRUPTED_REASON = "Proses tutup buku sebelumnya terputus — periksa lalu tutup ulang."


async def _settle_interrupted(entity_id: str) -> None:
    """PK-11 — bereskan catatan `closing` sisa proses terputus milik PT ini (dipanggil di dalam kunci): jurnal penutupnya
    sudah terbit → `closed` + perlu tutup ulang; belum → catatan dihapus."""
    async for rec in db.period_closings.find({"entity_id": entity_id, "status": "closing"}, {"_id": 0}):
        je = await db.journal_entries.find_one(
            {"source_type": "closing", "source_id": rec["id"], "status": {"$ne": "void"}},
            {"_id": 0, "id": 1, "number": 1})
        if je:
            await db.period_closings.update_one({"id": rec["id"], "status": "closing"}, {"$set": {
                "status": "closed", "journal_entry_id": je["id"], "journal_entry_number": je.get("number"),
                "stale": True, "stale_at": now_iso(), "stale_reason": INTERRUPTED_REASON,
                "updated_at": now_iso()}})
        else:
            await db.period_closings.delete_one({"id": rec["id"], "status": "closing"})


async def _close_period_locked(period_type: str, period_key: str, actor: Dict[str, Any],
                               entity_id: str, note: str, start: str, end: str,
                               suspense_override_reason: str = "",
                               can_override_suspense: bool = False) -> Dict[str, Any]:
    await _settle_interrupted(entity_id)   # PK-11 langkah 1
    blocking = await _blocking_closing(entity_id, period_type, start, end)
    if blocking:
        raise ValueError(
            f"Periode tumpang tindih dengan penutupan aktif ({_period_label(blocking['period_type'], blocking['period_key'])}). "
            "Buka kembali (reopen) periode tersebut lebih dulu.")
    await _tolak_bila_melompat(entity_id, period_type, period_key, start)
    # K-15 — Suspense ≠ 0 memblokir; tembus hanya admin + alasan (dicek sebelum jurnal penutup dibuat).
    override = await check_suspense_gate(entity_id, end, suspense_override_reason, can_override_suspense,
                                         actor.get("name", ""))

    # PK-11 — catatan `closing` (sedang ditutup) DULU: jurnal yang masuk selama laba-rugi dihitung menandainya basi
    # (`gl_service._mark_stale_closings`); catatan ini tidak mengunci posting (hanya `closed` yang mengunci).
    closing_id = new_id("close")
    rec = {
        "id": closing_id,
        "entity_id": entity_id,
        "period_type": period_type,
        "period_key": period_key,
        "period_label": _period_label(period_type, period_key),
        "start_date": start,
        "end_date": end,
        "status": "closing",
        "note": (note or "").strip(),
        # K-15 — jejak tembus blokir suspense (None bila suspense nol saat ditutup).
        "suspense_override": override,
        "stale": False,
        "stale_at": None,
        "stale_reason": "",
        "closed_by": actor.get("name", "system"),
        "reopened_by": None,
        "reopened_at": None,
        "reclosed_by": None,
        "reclosed_at": None,
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    await db.period_closings.insert_one(dict(rec))
    try:
        # Diperiksa lagi sesudah catatannya ada: jurnal bulan lalu yang masuk di antaranya terlihat di sini, dan yang masuk
        # sesudah ini menandai catatan itu.
        await _tolak_bila_melompat(entity_id, period_type, period_key, start)
        scope = {"entity_id": entity_id}
        stmt = await fs.income_statement(start=start, end=end, scope=scope)
        already = await _already_closed_amounts(entity_id, start, end)
        lines = _build_closing_lines(stmt, already)
        je = None
        if lines:
            je = await gl_service._insert_entry(
                lines=lines,
                description=f"Jurnal Penutup — {_period_label(period_type, period_key)}",
                date=f"{end}T23:59:59",
                source_type="closing",
                source_id=closing_id,
                entity_id=entity_id,
                created_by=actor.get("name", "system"),
                source_label=f"Tutup Buku {period_key}",
            )
    except BaseException:
        await db.period_closings.delete_one({"id": closing_id, "status": "closing"})
        raise
    # Selesai: angka & jurnal ditulis TANPA menyentuh stale/stale_at/stale_reason (penanda jurnal yang menyusup).
    done = {
        "status": "closed",
        "net_income": stmt.get("net_income", 0),
        "residual_net_income": _residual_net(lines),
        "revenue_total": stmt.get("revenue_total", 0),
        "expense_total": round(stmt.get("cogs_total", 0) + stmt.get("opex_total", 0), 2),
        "journal_entry_id": je["id"] if je else None,
        "journal_entry_number": je["number"] if je else None,
        "closed_at": now_iso(),
        "updated_at": now_iso(),
    }
    await db.period_closings.update_one({"id": closing_id, "status": "closing"}, {"$set": done})
    return await db.period_closings.find_one({"id": closing_id}, {"_id": 0})


async def reopen_period(closing_id: str, actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    rec = await db.period_closings.find_one({"id": closing_id}, {"_id": 0})
    if not rec:
        return None
    if rec.get("status") != "closed":
        raise ValueError("Periode ini tidak dalam status tertutup.")
    # INV-ATOMIC-01 — klaim periode (masih closed) sebelum jurnal penutup di-void.
    from services import atomic_claim as _saga
    from services import niat
    await _saga.claim("period_closings", closing_id, "closing_reopen",
                      precondition={"status": "closed"}, actor=actor.get("name", "system"),
                      niat={"pelaku": niat.pelaku(actor)})
    if rec.get("journal_entry_id"):
        await db.journal_entries.update_one(
            {"id": rec["journal_entry_id"]},
            {"$set": {"status": "void", "voided_by": actor.get("name", "system"),
                      "voided_at": now_iso(), "updated_at": now_iso()}},
        )
    # G3 D4-CLOSE-01 — jurnal penutup periode ini dianulir → penutupan yang MEMUATNYA (mis. tahunan)
    # residualnya basi: tandai STALE supaya aksi Tutup Ulang tersedia (sama dengan reclose).
    await db.period_closings.update_many(
        {"entity_id": rec.get("entity_id"), "status": "closed", "id": {"$ne": closing_id},
         "stale": {"$ne": True}, "start_date": {"$lte": rec.get("start_date")},
         "end_date": {"$gte": rec.get("end_date")}},
        {"$set": {"stale": True, "stale_at": now_iso(),
                  "stale_reason": f"Closing periode di dalamnya dibuka kembali ({rec.get('period_label', '')})",
                  "updated_at": now_iso()}})
    # G7-T3 — paling akhir, sekaligus melepas kuncinya: proses yang mati sebelumnya dilanjutkan dari awal.
    await db.period_closings.update_one(
        {"id": closing_id},
        _saga.finish_set({"status": "reopened", "stale": False, "stale_reason": "",
                          "reopened_by": actor.get("name", "system"),
                          "reopened_at": now_iso(), "updated_at": now_iso()}),
    )
    return await db.period_closings.find_one({"id": closing_id}, {"_id": 0})


async def lanjutkan(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """G7-T3 — pelanjut Buka Kembali dan Tutup Ulang; jurnal penutup baru yang sudah terbit dipakai, tidak dibuat lagi."""
    from services import atomic_claim as _saga
    from services import niat
    aksi = doc[_saga.LOCK]["action"]
    pintu = reopen_period if aksi == "closing_reopen" else reclose_period
    return await niat.teruskan("period_closings", doc, aksi, lambda d, n: pintu(d["id"], n["pelaku"]))


async def sapu_terputus(sebelum: str) -> int:
    """G7-T3 — catatan "sedang ditutup" dari proses yang mati, dibereskan tanpa menunggu tutup buku berikutnya: jurnal
    penutupnya sudah terbit → tertutup dan perlu tutup ulang; belum → catatannya dihapus. → jumlah PT yang dibereskan."""
    n = 0
    for eid in await db.period_closings.distinct("entity_id", {"status": "closing", "created_at": {"$lt": sebelum}}):
        try:
            token = await _acquire_close_lock(eid, "sapu", "System")
        except ValueError:   # sedang ditutup orang; dibereskan proses itu
            continue
        try:
            await _settle_interrupted(eid)
            n += 1
        finally:
            await _release_close_lock(eid, token)
    return n


async def reclose_period(closing_id: str, actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """F-9b — Tutup Ulang periode yang STALE (angka berubah karena posting backdate):
    void jurnal penutup lama → hitung ulang residual (kecuali JE closing ini sendiri)
    → buat jurnal penutup baru → bersihkan flag stale."""
    rec = await db.period_closings.find_one({"id": closing_id}, {"_id": 0})
    if not rec:
        return None
    if rec.get("status") != "closed":
        raise ValueError("Hanya periode berstatus tertutup yang dapat ditutup ulang.")
    # INV-ATOMIC-01 — klaim periode sebelum JE lama di-void & JE baru dibuat (dua tutup-ulang
    # bersamaan tidak boleh melahirkan dua jurnal penutup).
    from services import atomic_claim as _saga
    from services import niat
    await _saga.claim("period_closings", closing_id, "closing_reclose",
                      precondition={"status": "closed"}, actor=actor.get("name", "system"),
                      niat={"pelaku": niat.pelaku(actor)})
    entity_id = rec["entity_id"]
    start, end = rec["start_date"], rec["end_date"]
    period_type = rec["period_type"]
    try:
        return await _reclose_locked(closing_id, rec, entity_id, start, end, period_type, actor, _saga)
    except BaseException:
        await _saga.release("period_closings", closing_id)   # G3 D4-CLOSE-02 — retry sah tidak terkunci
        raise


async def _reclose_locked(closing_id, rec, entity_id, start, end, period_type, actor, _saga):
    # G3 D4-CLOSE-02 — percobaan sebelumnya sudah melahirkan JE penutup aktif baru tapi parent belum
    # menunjuknya (ack hilang / update parent gagal) → ADOPSI, jangan void/insert ulang.
    orphan = await db.journal_entries.find_one(
        {"source_type": "closing", "source_id": closing_id, "status": {"$ne": "void"},
         "id": {"$ne": rec.get("journal_entry_id")}}, {"_id": 0})
    if orphan:
        stmt = await fs.income_statement(start=start, end=end, scope={"entity_id": entity_id})
        if rec.get("journal_entry_id"):
            await db.journal_entries.update_one({"id": rec["journal_entry_id"], "status": {"$ne": "void"}},
                                                {"$set": {"status": "void", "voided_at": now_iso()}})
        await _finish_reclose(closing_id, rec, entity_id, start, end, stmt, orphan,
                              _residual_net(orphan.get("lines") or []), actor, _saga)
        return await db.period_closings.find_one({"id": closing_id}, {"_id": 0})

    if rec.get("journal_entry_id"):
        await db.journal_entries.update_one(
            {"id": rec["journal_entry_id"], "status": {"$ne": "void"}},
            {"$set": {"status": "void", "voided_by": actor.get("name", "system"),
                      "voided_at": now_iso(), "updated_at": now_iso()}},
        )

    scope = {"entity_id": entity_id}
    stmt = await fs.income_statement(start=start, end=end, scope=scope)
    already = await _already_closed_amounts(entity_id, start, end, exclude_closing_id=closing_id)
    lines = _build_closing_lines(stmt, already)
    je = None
    if lines:
        je = await gl_service._insert_entry(
            lines=lines,
            description=f"Jurnal Penutup (Ulang) — {_period_label(period_type, rec['period_key'])}",
            date=f"{end}T23:59:59",
            source_type="closing",
            source_id=closing_id,
            entity_id=entity_id,
            created_by=actor.get("name", "system"),
            source_label=f"Tutup Ulang {rec['period_key']}",
        )
    await _finish_reclose(closing_id, rec, entity_id, start, end, stmt, je, _residual_net(lines), actor, _saga)
    return await db.period_closings.find_one({"id": closing_id}, {"_id": 0})


async def _finish_reclose(closing_id, rec, entity_id, start, end, stmt, je, residual, actor, _saga) -> None:
    # Re-close periode ini mengubah angka → periode yang MEMUAT-nya (mis. tahunan
    # yang memuat bulan ini) residualnya jadi basi → tandai STALE agar di-close ulang.
    await db.period_closings.update_many(
        {"entity_id": entity_id, "status": "closed", "id": {"$ne": closing_id},
         "stale": {"$ne": True}, "start_date": {"$lte": start}, "end_date": {"$gte": end}},
        {"$set": {"stale": True, "stale_at": now_iso(),
                  "stale_reason": f"Closing periode di dalamnya ditutup ulang ({rec.get('period_label', '')})",
                  "updated_at": now_iso()}})
    await db.period_closings.update_one(
        {"id": closing_id},
        _saga.finish_set({
            "net_income": stmt.get("net_income", 0),
            "residual_net_income": residual,
            "journal_entry_id": je["id"] if je else None,
            "journal_entry_number": je["number"] if je else None,
            "stale": False, "stale_at": None, "stale_reason": "",
            "reclosed_by": actor.get("name", "system"), "reclosed_at": now_iso(),
            "updated_at": now_iso()}),
    )


async def status_for_date(date_iso: str, entity_id: str) -> Dict[str, Any]:
    """Cek apakah `date_iso` berada dalam periode tertutup (untuk warning soft)."""
    if not date_iso:
        return {"closed": False}
    from services.book_date import tanggal_buku   # PK-37 (GL-05) — tanggal buku WIB, bukan potong 10 huruf
    try:
        d = tanggal_buku(date_iso)
    except ValueError:   # isian tak dikenal di endpoint peringatan: perilaku lama (potong 10 huruf)
        d = str(date_iso)[:10]
    rows = await db.period_closings.find(
        {"entity_id": entity_id, "status": "closed"}, {"_id": 0}).to_list(500)
    for r in rows:
        if r.get("start_date", "") <= d <= r.get("end_date", ""):
            return {
                "closed": True,
                "period_type": r["period_type"],
                "period_key": r["period_key"],
                "period_label": r.get("period_label", r["period_key"]),
                "stale": bool(r.get("stale")),
                "closed_at": r.get("closed_at"),
            }
    return {"closed": False}
