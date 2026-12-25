"""FASE G-2 — **RENCANA PEMBAYARAN FLEKSIBEL** (`payment_plans`).

MASALAH NYATA PEMILIK
---------------------
Term pembayaran di sistem hanya kode kaku (`NET30`). Kenyataan lapangan jauh lebih cair:

  * "DP 15% + 6× cicilan bulanan"
  * "DP 30% + pelunasan 45 hari"
  * milestone: 30% saat PO, 40% saat kirim, 30% saat terima barang

Karena tidak ada tempat menyimpan jadwal itu, penagihan mengandalkan ingatan orang dan
laporan Umur Piutang tidak pernah tahu kapan sebenarnya uang dijanjikan masuk.

DESAIN
------
Satu dokumen **Rencana Pembayaran** per dokumen sumber (SO), bernomor (`<ENT>/RPB-#####`)
sehingga bisa dicetak, ditelusuri (FASE G-4 `refs[]`), dan diaudit. Template hanya
**titik awal** — barisnya bisa diubah bebas.

Baris (`lines[]`):
    seq · kind (dp|installment|retention|milestone) · label · basis (percent|amount) ·
    percent · amount · due_rule (net_days|monthly|weekly|fixed_date) · due_date ·
    status (open|partial|paid) · paid_amount

INVARIAN
--------
* **INV-PAY-01** Σ `lines[].amount` == nilai dokumen (toleransi `payment.plan_tolerance_rupiah`).
* **INV-PAY-02** `paid_amount` per baris tidak melebihi nominal baris, dan Σ terbayar pada
  rencana == pembayaran yang benar-benar tercatat di dokumen sumber (tidak ada uang hantu).

Pembayaran TIDAK dicatat dua kali: SSOT tetap `sales_orders.payments[]`. Rencana pembayaran
hanya **mengalokasikan** total terbayar itu ke barisnya secara berurutan (waterfall), sehingga
angka di jadwal tidak mungkin berbeda dari kas yang benar-benar masuk.
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from core_utils import new_id, next_doc_number, now_iso, safe_doc, rupiah
from db import db
from services import pintu_status
from services.book_date import tanggal_buku
from services.config_resolver import resolve

COLL = "payment_plans"
EPS = 0.01

MODES = ("dp_installment", "milestone", "net", "custom", "term")
#: CR-T2 — mode yang boleh dipilih orang (`term` = jadwal tagihan mesin, `billing_schedule_service`).
MANUAL_MODES = ("dp_installment", "milestone", "net", "custom")
KINDS = ("dp", "installment", "retention", "milestone")
#: CR-T2 — jenis baris jadwal tagihan mesin (`origin: "term"`): `shipment` (per surat jalan), `debit_note` (nota debit).
TERM_KINDS = ("dp", "shipment", "debit_note")
ORIGIN_TERM = "term"
PESAN_JADWAL_MESIN = ("Jadwal tagihan ini mengikuti termin pesanan dan diperbarui otomatis dari surat jalan. "
                      "Buat rencana cicilan bila jadwalnya perlu diubah.")
DUE_RULES = ("net_days", "monthly", "weekly", "fixed_date")
LINE_STATUSES = ("open", "partial", "paid")
PLAN_STATUSES = ("active", "closed", "void")

MODE_LABEL = {
    "dp_installment": "DP + Cicilan",
    "milestone": "Milestone (tahap pekerjaan)",
    "net": "Sekali bayar (NET)",
    "custom": "Bebas / campuran",
    "term": "Mengikuti termin",
}
KIND_LABEL = {
    "dp": "Uang Muka (DP)",
    "installment": "Cicilan",
    "retention": "Retensi",
    "milestone": "Milestone",
    "shipment": "Surat jalan",
    "debit_note": "Nota debit",
}


class PlanError(ValueError):
    """Kesalahan rencana pembayaran dengan pesan siap tampil (Bahasa Indonesia)."""


#: CR-T4 — pilihan perlakuan denda per rencana ("" = ikut aturan pelanggan atau PT).
PENALTY_PLAN_MODES = ("", "off", "draft", "auto")


def penalty_override(raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """CR-T4 — aturan denda khusus SATU rencana (`plan.penalty`), dibaca `penalty_service.penalty_policy` paling akhir
    (paling khusus). Unsur kosong = mengikuti aturan pelanggan atau PT. Batas angka dari registry kunci yang sama:
    tarif & batas atas 0–100 %, tenggang bulat 0–batas `ar.grace_days`, dasar dari pilihan `payment.penalty_base`."""
    import config_registry as registry
    p = raw or {}
    mode = str(p.get("mode") or "")
    if mode not in PENALTY_PLAN_MODES:
        raise PlanError("Perlakuan denda rencana tidak dikenal.")
    out: Dict[str, Any] = {"mode": mode, "grace_days": None, "rate_pct_per_month": None, "base": "", "cap_pct": None}
    for k, kunci, pesan in (
            ("rate_pct_per_month", "ar.denda_rate_pct_per_month", "Tarif denda harus antara {a} dan {b} % per bulan."),
            ("cap_pct", "payment.penalty_cap_pct", "Batas atas denda harus antara {a} dan {b} % dari dasar.")):
        v = p.get(k)
        if v in (None, ""):
            continue
        e = registry.require(kunci)
        try:
            f = float(v)
        except (TypeError, ValueError):
            f = -1.0
        if not float(e["min"]) <= f <= float(e["max"]) or isinstance(v, bool):
            raise PlanError(pesan.format(a=f"{e['min']:g}", b=f"{e['max']:g}"))
        out[k] = f
    g = p.get("grace_days")
    if g not in (None, ""):
        maks = int(registry.require("ar.grace_days")["max"])
        try:
            gi = int(g) if float(g) == int(float(g)) and not isinstance(g, bool) else -1
        except (TypeError, ValueError):
            gi = -1
        if not 0 <= gi <= maks:
            raise PlanError(f"Hari tenggang denda harus bilangan bulat 0–{maks}.")
        out["grace_days"] = gi
    base = p.get("base") or ""
    if base and base not in {o["value"] for o in (registry.require("payment.penalty_base").get("options") or [])}:
        raise PlanError("Dasar hitung denda tidak dikenal.")
    out["base"] = base
    return out


# ── Kebijakan (registry FASE G-0 — tidak ada angka hardcode) ───────────────
def _float_or_default(v: Any, key: str) -> float:
    """KF-T3 — nilai kosong/0 → bawaan registry (standar §2.2), bukan cadangan kode sendiri."""
    from config_registry import default_of
    return float(v) if v else float(default_of(key))


async def plan_policy(entity_id: str = "", customer_id: str = "") -> Dict[str, Any]:
    ctx = {"entity_id": entity_id or "", "customer_id": customer_id or ""}

    async def val(key: str) -> Any:
        return (await resolve(key, ctx))["value"]

    return {
        "required_above_amount": float(await val("payment.plan_required_above_amount") or 0),
        # KF-T3 (KF-10) — registry `min=1`: 0 tidak bisa disimpan; cadangan = bawaan registry (bukan angka sendiri).
        "tolerance": _float_or_default(await val("payment.plan_tolerance_rupiah"), "payment.plan_tolerance_rupiah"),
        "dp_percent": float(await val("payment.default_dp_percent") or 0),
        "installments": int(await val("payment.default_installments") or 1),
        "interval": str(await val("payment.default_installment_interval") or "monthly"),
    }


# ── Util tanggal ───────────────────────────────────────────────────────────
def _d(value: Any) -> datetime:
    """Tanggal buku WIB `value` (tengah malam). Dulu 19 huruf pertama dibaca sebagai jam UTC: pesanan yang dibuat
    pukul 00.00–07.00 WIB (`created_at` masih tanggal UTC kemarin) mendapat jatuh tempo uang muka, cicilan, dan
    termin SEHARI LEBIH AWAL (denda ikut maju sehari). Nilai yang tidak dikenali → hari ini WIB (dulu: sekarang)."""
    try:
        tgl = tanggal_buku(value if value not in (None, "") else None)
    except ValueError:
        tgl = tanggal_buku()
    return datetime.fromisoformat(tgl).replace(tzinfo=timezone.utc)


def _hari_buku(today: Optional[str] = None) -> str:
    """"Hari ini" untuk jatuh tempo = tanggal buku WIB. Dulu `now_iso()[:10]` (tanggal UTC): pukul 00.00–07.00 WIB
    baris yang jatuh tempo hari ini dinilai belum jatuh tempo dan baris kemarin belum terlambat."""
    try:
        return tanggal_buku(today or None)
    except ValueError:
        return str(today)[:10]


def _add_months(base: datetime, months: int) -> datetime:
    """Tambah bulan tanpa dependensi eksternal; tanggal 31 diaman-kan ke akhir bulan."""
    y = base.year + (base.month - 1 + months) // 12
    m = (base.month - 1 + months) % 12 + 1
    last = [31, 29 if (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) else 28,
            31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return base.replace(year=y, month=m, day=min(base.day, last))


def due_from_rule(base_date: Any, rule: str, seq_index: int = 0, net_days: int = 0,
                  fixed_date: str = "", interval: str = "monthly") -> str:
    """Hitung tanggal jatuh tempo satu baris (deterministik & bisa diaudit)."""
    base = _d(base_date)
    if rule == "fixed_date" and fixed_date:
        return str(fixed_date)[:10]
    if rule == "net_days":
        return (base + timedelta(days=int(net_days or 0))).date().isoformat()
    if rule == "weekly":
        return (base + timedelta(weeks=max(1, seq_index))).date().isoformat()
    if rule == "monthly":
        return _add_months(base, max(1, seq_index)).date().isoformat()
    return base.date().isoformat()


# ── Pembentuk baris dari template (titik AWAL, bukan penjara) ─────────────
def build_lines(mode: str, total: float, *, base_date: Any, policy: Dict[str, Any],
                dp_percent: Optional[float] = None, installments: Optional[int] = None,
                interval: Optional[str] = None, net_days: int = 30,
                milestones: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Hasilkan `lines[]` yang Σ-nya PASTI sama dengan `total` (sisa pembulatan ke baris akhir)."""
    total = round(float(total or 0), 2)
    if total <= 0:
        raise PlanError("Nilai dokumen belum ada — rencana pembayaran tidak bisa dibentuk.")
    itv = (interval or policy["interval"] or "monthly").lower()
    lines: List[Dict[str, Any]] = []

    def add(kind: str, label: str, amount: float, rule: str, seq_index: int,
            percent: float = 0.0, fixed: str = "", basis: str = "amount") -> None:
        lines.append({
            "seq": len(lines) + 1, "kind": kind, "label": label,
            "basis": basis, "percent": round(float(percent or 0), 4),
            "amount": round(float(amount or 0), 2),
            "due_rule": rule,
            "due_date": due_from_rule(base_date, rule, seq_index, net_days, fixed, itv),
            "status": "open", "paid_amount": 0.0,
        })

    if mode == "net":
        add("installment", f"Pelunasan NET {int(net_days)} hari", total, "net_days", 0,
            percent=100.0, basis="percent")
    elif mode == "dp_installment":
        pct = float(dp_percent if dp_percent is not None else policy["dp_percent"])
        n = int(installments if installments is not None else policy["installments"])
        n = max(1, n)
        dp_amount = round(total * pct / 100.0, 2)
        if dp_amount > 0:
            add("dp", f"Uang Muka (DP) {pct:g}%", dp_amount, "net_days", 0,
                percent=pct, basis="percent")
        rest = round(total - dp_amount, 2)
        each = round(rest / n, 2)
        for i in range(n):
            amt = each if i < n - 1 else round(rest - each * (n - 1), 2)
            add("installment", f"Cicilan {i + 1}/{n}", amt,
                "monthly" if itv == "monthly" else "weekly", i + 1)
    elif mode == "milestone":
        ms = milestones or [{"label": "Saat pesanan disetujui", "percent": 30, "offset_days": 0},
                            {"label": "Saat barang dikirim", "percent": 40, "offset_days": 14},
                            {"label": "Saat barang diterima", "percent": 30, "offset_days": 30}]
        acc = 0.0
        for i, m in enumerate(ms):
            pct = float(m.get("percent") or 0)
            amt = round(total * pct / 100.0, 2) if i < len(ms) - 1 else round(total - acc, 2)
            acc = round(acc + amt, 2)
            add("milestone", str(m.get("label") or f"Milestone {i + 1}"), amt, "net_days",
                i, percent=pct, basis="percent")
            lines[-1]["due_date"] = due_from_rule(
                base_date, "net_days", i, int(m.get("offset_days") or 0))
    else:  # custom → satu baris penuh sebagai titik awal untuk diubah user
        add("installment", "Pembayaran 1", total, "net_days", 0, percent=100.0, basis="percent")

    # Kunci: Σ baris HARUS = total. Sisa pembulatan dibebankan ke baris terakhir.
    diff = round(total - sum(l["amount"] for l in lines), 2)
    if abs(diff) > 0 and lines:
        lines[-1]["amount"] = round(lines[-1]["amount"] + diff, 2)
    return lines


# ── Validasi ───────────────────────────────────────────────────────────────
def _normalize_lines(raw: List[Dict[str, Any]], total: float) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for i, r in enumerate(raw or []):
        kind = str(r.get("kind") or "installment")
        if kind not in KINDS:
            raise PlanError(f"Jenis baris '{kind}' tidak dikenal.")
        rule = str(r.get("due_rule") or "fixed_date")
        if rule not in DUE_RULES:
            raise PlanError(f"Aturan jatuh tempo '{rule}' tidak dikenal.")
        basis = "percent" if str(r.get("basis") or "amount") == "percent" else "amount"
        percent = round(float(r.get("percent") or 0), 4)
        amount = round(float(r.get("amount") or 0), 2)
        if basis == "percent" and percent > 0 and amount <= 0:
            amount = round(float(total) * percent / 100.0, 2)
        if amount <= 0:
            raise PlanError(f"Baris ke-{i + 1} ('{r.get('label') or kind}') bernilai 0 — "
                            "isi nominal atau persennya.")
        out.append({
            "seq": i + 1, "kind": kind, "label": str(r.get("label") or KIND_LABEL[kind]),
            "basis": basis, "percent": percent, "amount": amount,
            "due_rule": rule, "due_date": str(r.get("due_date") or "")[:10],
            "status": str(r.get("status") or "open"),
            "paid_amount": round(float(r.get("paid_amount") or 0), 2),
        })
    if not out:
        raise PlanError("Rencana pembayaran harus punya minimal satu baris.")
    return out


def check_total(lines: List[Dict[str, Any]], total: float, tolerance: float) -> Tuple[bool, float]:
    diff = round(float(total) - sum(float(l["amount"]) for l in lines), 2)
    return abs(diff) <= float(tolerance) + 0.0001, diff


# ── Dokumen sumber ─────────────────────────────────────────────────────────
async def _load_source(doc_type: str, doc_id: str) -> Dict[str, Any]:
    if doc_type != "sales_order":
        raise PlanError(f"Jenis dokumen '{doc_type}' belum didukung rencana pembayaran.")
    row = await db.sales_orders.find_one({"id": doc_id}, {"_id": 0})
    if not row:
        raise PlanError("Dokumen sumber tidak ditemukan.")
    return safe_doc(row)


def source_total(order: Dict[str, Any]) -> float:
    """Nilai tagihan dokumen sumber — PK-32: termasuk tagihan tambahan nota debit (`extra_billing_lines[].gross`)."""
    extra = sum(float(x.get("gross") or 0) for x in order.get("extra_billing_lines") or [] if isinstance(x, dict))
    for k in ("grand_total", "total_amount", "amount"):
        if order.get(k) not in (None, ""):
            return round(float(order[k]) + extra, 2)
    return round(extra, 2)


def source_paid(order: Dict[str, Any], *, tangguh: bool = True) -> float:
    """Σ baris bayar dokumen sumber. `tangguh=False` = tanpa nota kredit tertangguh (`nota_tangguh`)."""
    from services.report_basis import BUCKET_NOTA_TANGGUH
    pays = order.get("payments") or []
    if pays:
        return round(sum(float(p.get("amount") or 0) for p in pays
                         if tangguh or p.get("gl_bucket") != BUCKET_NOTA_TANGGUH), 2)
    return round(float(order.get("paid_total") or 0), 2)


async def _kode_bayar_aman(doc_type: str, doc_id: str, actor: Optional[Dict[str, Any]], alasan: str) -> None:
    """G2-A T2 (10-CC-02) — jadwal diubah orang: kode bayar pesanan dibetulkan (kode baris jadwal yang di-void → batal).
    Tidak melempar."""
    if doc_type != "sales_order" or not doc_id:
        return
    from services import payment_code_service as _pcs
    await _pcs.segarkan_aman(doc_id, actor=actor, alasan=alasan)


# ── CRUD ───────────────────────────────────────────────────────────────────
async def get_active(doc_type: str, doc_id: str) -> Optional[Dict[str, Any]]:
    """Jadwal HIDUP dokumen (apa pun asalnya). CR-T2 — rencana buatan orang menang atas jadwal mesin bila keduanya
    sempat hidup bersamaan (data lama sebelum indeks `uq_plan_live_doc`)."""
    rows = await db[COLL].find({"doc_type": doc_type, "doc_id": doc_id, "status": {"$ne": "void"}},
                               {"_id": 0}).sort("created_at", -1).to_list(10)
    if not rows:
        return None
    manual = [r for r in rows if r.get("origin") != ORIGIN_TERM]
    return safe_doc((manual or rows)[0])


async def get_manual(doc_type: str, doc_id: str) -> Optional[Dict[str, Any]]:
    """CR-T2 — rencana pembayaran buatan ORANG yang hidup (tanpa jadwal tagihan mesin `origin: "term"`). Dipakai
    pembaca lama yang perilakunya belum dialihkan (denda, selisih bayar, panel rencana, kebijakan wajib rencana)."""
    row = await db[COLL].find_one({"doc_type": doc_type, "doc_id": doc_id, "status": {"$ne": "void"},
                                   "origin": {"$ne": ORIGIN_TERM}}, {"_id": 0}, sort=[("created_at", -1)])
    return safe_doc(row) if row else None


async def get_manual_banyak(doc_type: str, doc_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    """G6-B — `get_manual` untuk banyak dokumen, sekali baca: `{id dokumen: rencana}` (yang terbaru menang)."""
    rows = db[COLL].find({"doc_type": doc_type, "doc_id": {"$in": doc_ids}, "status": {"$ne": "void"},
                          "origin": {"$ne": ORIGIN_TERM}}, {"_id": 0}).sort("created_at", 1)
    return {r["doc_id"]: safe_doc(r) async for r in rows}


def _isi_line_id(lines: List[Dict[str, Any]], old: Optional[List[Dict[str, Any]]] = None) -> None:
    """CR-T2 — `line_id` (`ppl_…`) identitas tetap tiap baris; baris lama ber-`seq` sama mempertahankan miliknya."""
    from core_utils import new_id as _nid
    lama = {int(l.get("seq") or 0): l.get("line_id") for l in (old or []) if l.get("line_id")}
    for ln in lines:
        if not ln.get("line_id"):
            ln["line_id"] = lama.get(int(ln.get("seq") or 0)) or _nid("ppl")
        ln.setdefault("source_type", "manual")
        ln.setdefault("source_id", "")


async def get(plan_id: str) -> Optional[Dict[str, Any]]:
    row = await db[COLL].find_one({"id": plan_id}, {"_id": 0})
    return safe_doc(row) if row else None


async def preview(doc_type: str, doc_id: str, mode: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """Pratinjau baris dari template TANPA menyimpan apa pun."""
    order = await _load_source(doc_type, doc_id)
    policy = await plan_policy(order.get("entity_id") or "", order.get("customer_id") or "")
    total = source_total(order)
    lines = build_lines(mode if mode in MODES else "custom", total,
                        base_date=order.get("created_at") or now_iso(), policy=policy,
                        dp_percent=params.get("dp_percent"),
                        installments=params.get("installments"),
                        interval=params.get("interval"),
                        net_days=int(params.get("net_days") or 30),
                        milestones=params.get("milestones"))
    okay, diff = check_total(lines, total, policy["tolerance"])
    return {"doc_type": doc_type, "doc_id": doc_id, "doc_number": order.get("number", ""),
            "mode": mode, "mode_label": MODE_LABEL.get(mode, mode), "total": total,
            "lines": lines, "balanced": okay, "difference": diff,
            "tolerance": policy["tolerance"], "policy": policy}


async def create_plan(doc_type: str, doc_id: str, payload: Dict[str, Any],
                      actor: Dict[str, Any]) -> Dict[str, Any]:
    order = await _load_source(doc_type, doc_id)
    entity_id = order.get("entity_id") or ""
    policy = await plan_policy(entity_id, order.get("customer_id") or "")
    total = source_total(order)
    mode = str(payload.get("mode") or "custom")
    if mode not in MANUAL_MODES:
        raise PlanError(f"Mode rencana '{mode}' tidak dikenal.")
    penalty_cfg = penalty_override(payload.get("penalty"))   # CR-T4 — diperiksa sebelum apa pun ditulis

    raw_lines = payload.get("lines")
    if raw_lines:
        lines = _normalize_lines(raw_lines, total)
    else:
        lines = build_lines(mode, total, base_date=order.get("created_at") or now_iso(),
                            policy=policy, dp_percent=payload.get("dp_percent"),
                            installments=payload.get("installments"),
                            interval=payload.get("interval"),
                            net_days=int(payload.get("net_days") or 30),
                            milestones=payload.get("milestones"))
    okay, diff = check_total(lines, total, policy["tolerance"])
    if not okay:
        raise PlanError(
            f"Jumlah seluruh baris belum sama dengan nilai dokumen (selisih {rupiah(diff)}). "
            f"Toleransi yang berlaku {rupiah(policy['tolerance'])}.")
    _isi_line_id(lines)

    # Satu rencana aktif per dokumen: yang lama di-void (jejaknya tetap ada). CR-T2 — termasuk jadwal tagihan mesin
    # (`origin: "term"`): rencana cicilan menggantikannya dan pembuatan otomatis berhenti untuk dokumen ini.
    old = await get_active(doc_type, doc_id)
    if old:
        await db[COLL].update_one({"id": old["id"], "status": {"$ne": "void"}}, {"$set": {
            "status": "void", "void_reason": "diganti rencana baru", "rev": int(old.get("rev") or 0) + 1,
            "voided_by": actor.get("name", ""), "updated_at": now_iso()}})

    now = now_iso()
    number = await next_doc_number(COLL, "number", "RPB-", entity_id=entity_id or None)
    plan = {
        "id": new_id("pyp"), "number": number, "entity_id": entity_id,
        "doc_type": doc_type, "doc_id": doc_id, "doc_number": order.get("number", ""),
        "customer_id": order.get("customer_id", ""), "customer_name": order.get("customer_name", ""),
        "origin": "manual", "rev": 0,   # CR-T2
        "mode": mode, "mode_label": MODE_LABEL.get(mode, mode),
        "total_amount": total, "lines": lines,
        "penalty": penalty_cfg,   # kosong = ikut aturan pelanggan atau PT (CR-T4)
        "note": str(payload.get("note") or ""),
        "status": "active",
        "created_by": actor.get("name", ""), "created_at": now, "updated_at": now,
        "replaces_plan_id": old["id"] if old else "",
        "refs": [],
        "explain": [
            f"Nilai dokumen {order.get('number', '')} = {rupiah(total)}",
            f"Mode {MODE_LABEL.get(mode, mode)} · {len(lines)} baris",
            f"Toleransi pembulatan {rupiah(policy['tolerance'])} (Pusat Pengaturan)",
        ],
    }
    try:
        await db[COLL].insert_one(dict(plan))
    except Exception as exc:  # noqa: BLE001
        from indexes import is_duplicate_on
        if is_duplicate_on(exc, "doc_type", "doc_id"):   # PK-14 (W7) — rencana aktif lain lahir bersamaan
            raise PlanError("Dokumen ini sudah punya rencana pembayaran aktif. "
                            "Muat ulang lalu ubah rencana itu.") from exc
        raise
    # FASE G-4 — rencana pembayaran adalah DOKUMEN: menaut dokumen sumbernya dua arah.
    from services import doc_refs_service as _refs
    await _refs.safe_link(("payment_plan", plan["id"]), (doc_type, doc_id), "parent",
                          note="jadwal pembayaran dokumen ini")
    out = await recompute_paid(plan["id"])
    try:   # CR-T2 — rencana cicilan kini menentukan telat: saldo piutang tersimpan pasangan ini dihitung ulang
        from services import customer_balance_service as _cbs
        await _cbs.refresh_safe(plan["customer_id"], entity_id)
    except Exception:  # noqa: BLE001
        pass
    await _kode_bayar_aman(doc_type, doc_id, actor, "rencana pembayaran baru menggantikan jadwal")
    return out


async def update_plan(plan_id: str, payload: Dict[str, Any],
                      actor: Dict[str, Any]) -> Dict[str, Any]:
    plan = await get(plan_id)
    if not plan:
        raise PlanError("Rencana pembayaran tidak ditemukan.")
    if plan["status"] == "void":
        raise PlanError("Rencana pembayaran sudah dibatalkan — buat rencana baru.")
    if plan.get("origin") == ORIGIN_TERM:
        raise PlanError(PESAN_JADWAL_MESIN)
    order = await _load_source(plan["doc_type"], plan["doc_id"])
    policy = await plan_policy(plan.get("entity_id") or "", plan.get("customer_id") or "")
    total = source_total(order)

    set_doc: Dict[str, Any] = {"updated_at": now_iso(), "total_amount": total, "rev": int(plan.get("rev") or 0) + 1,
                               "updated_by": actor.get("name", "")}
    if payload.get("mode"):
        if payload["mode"] not in MANUAL_MODES:
            raise PlanError(f"Mode rencana '{payload['mode']}' tidak dikenal.")
        set_doc["mode"] = payload["mode"]
        set_doc["mode_label"] = MODE_LABEL.get(payload["mode"], payload["mode"])
    push_doc: Dict[str, Any] = {}
    if payload.get("lines") is not None:
        lines = _normalize_lines(payload["lines"], total)
        okay, diff = check_total(lines, total, policy["tolerance"])
        if not okay:
            raise PlanError(
                f"Jumlah seluruh baris belum sama dengan nilai dokumen (selisih {rupiah(diff)})."
                .replace(",", "."))
        # PK-09 E14 — status & terbayar baris BUKAN dari klien: diambil dari baris tersimpan ber-`seq` sama (baris baru:
        # open, 0); baris lama disimpan ke riwayat beserta alasan dan pelaku.
        old = {int(l.get("seq") or 0): l for l in (plan.get("lines") or [])}
        for ln in lines:
            prev = old.get(int(ln["seq"]))
            ln["status"] = (prev or {}).get("status") or "open"
            ln["paid_amount"] = round(float((prev or {}).get("paid_amount") or 0), 2)
        _isi_line_id(lines, plan.get("lines") or [])   # CR-T2
        set_doc["lines"] = lines
        push_doc["schedule_history"] = {"at": now_iso(), "by": actor.get("name", ""),
                                        "reason": str(payload.get("reason") or "").strip(),
                                        "lines_before": plan.get("lines") or []}
    if payload.get("penalty") is not None:
        set_doc["penalty"] = penalty_override(payload["penalty"])   # CR-T4
    if payload.get("note") is not None:
        set_doc["note"] = str(payload["note"])
    res = await db[COLL].update_one({"id": plan_id, "status": {"$ne": "void"}, "rev": plan.get("rev")},   # G2-C
                                    {"$set": set_doc, **({"$push": push_doc} if push_doc else {})})
    if not res.matched_count:
        raise PlanError("Rencana pembayaran ini baru saja diubah atau dibatalkan orang lain, jadi perubahan Anda belum "
                        "disimpan. Muat ulang lalu ubah lagi.")
    out = await recompute_paid(plan_id)
    await _kode_bayar_aman(plan["doc_type"], plan["doc_id"], actor, "rencana pembayaran diubah")
    return out


async def void_plan(plan_id: str, reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    plan = await get(plan_id)
    if not plan:
        raise PlanError("Rencana pembayaran tidak ditemukan.")
    if plan.get("origin") == ORIGIN_TERM:
        raise PlanError(PESAN_JADWAL_MESIN)
    if not (reason or "").strip():
        raise PlanError("Alasan pembatalan rencana wajib diisi.")
    await pintu_status.tulis(COLL, {"id": plan_id}, {"$inc": {"rev": 1}, "$set": {
        "status": "void", "void_reason": reason.strip(),
        "voided_by": actor.get("name", ""), "voided_at": now_iso(),
        "updated_at": now_iso()}}, hanya_dari={"status": {"$ne": "void"}})
    await _kode_bayar_aman(plan["doc_type"], plan["doc_id"], actor, "rencana pembayaran dibatalkan")
    return await get(plan_id)


# ── Alokasi pembayaran (derivasi, bukan pembukuan kedua) ──────────────────
async def _receipt_line_targets(doc_type: str, doc_id: str) -> Dict[int, float]:
    """FASE G-3 — pembayaran yang SENGAJA ditujukan ke baris jadwal tertentu.

    Kwitansi bisa menyebut `allocations[].plan_line_seq` (mis. pelanggan bilang
    "ini untuk cicilan ke-3"). Nominal itu dipasang lebih dulu ke barisnya, sisanya
    baru mengalir berurutan (waterfall). Karena angkanya tetap DITURUNKAN dari
    kwitansi yang benar-benar ada, jadwal tidak bisa bercerita beda dengan kas.
    """
    if doc_type != "sales_order":
        return {}
    out: Dict[int, float] = {}
    async for r in db.ar_receipts.find(
            {"status": {"$ne": "void"}, "allocations.order_id": doc_id},
            {"_id": 0, "allocations": 1}):
        for al in r.get("allocations") or []:
            if al.get("order_id") != doc_id:
                continue
            seq = al.get("plan_line_seq")
            try:
                seq = int(seq or 0)
            except (TypeError, ValueError):
                seq = 0
            if seq <= 0:
                continue
            out[seq] = round(out.get(seq, 0.0) + float(al.get("applied") or 0), 2)
    return out


async def recompute_paid(plan_id: str) -> Dict[str, Any]:
    """Alokasikan total pembayaran dokumen sumber ke baris.

    Urutan: (1) pembayaran yang MENYEBUT baris tujuan (`plan_line_seq` pada kwitansi),
    (2) sisanya berurutan (waterfall) ke baris terlama. Disebut ulang setiap kali
    kwitansi masuk/void. Karena angkanya DITURUNKAN dari `payments[]`, jadwal tidak
    mungkin bercerita beda dengan kas yang benar-benar masuk.
    """
    for _coba in range(6):   # CR-T2 — tulis bersyarat `rev` (jadwal tagihan mesin menambah baris bersamaan)
        out = await _recompute_once(plan_id)
        if out is not None:
            return out
    raise PlanError("Rencana pembayaran terus berubah bersamaan — ulangi.")


async def _recompute_once(plan_id: str) -> Optional[Dict[str, Any]]:
    plan = await get(plan_id)
    if not plan:
        raise PlanError("Rencana pembayaran tidak ditemukan.")
    order = await _load_source(plan["doc_type"], plan["doc_id"])
    plan_total = round(float(plan["total_amount"] or 0), 2)
    # G6-B — jadwal mesin menagih per surat jalan memakai nilai JURNAL-nya, dan nota kredit tertangguh sudah mengurangi jurnal
    # surat jalan berikutnya. Menghitungnya lagi sebagai baris bayar mengurangi tagihan dua kali (sisa jadwal < sisa buku).
    # Cicilan buatan orang bernilai penuh, jadi di sana nota tertangguh tetap mengurangi sisanya.
    budget = min(round(source_paid(order, tangguh=plan.get("origin") != ORIGIN_TERM), 2), plan_total)
    targets = await _receipt_line_targets(plan["doc_type"], plan["doc_id"])

    lines = [dict(l) for l in (plan.get("lines") or [])]
    for line in lines:
        line["paid_amount"] = 0.0
        line["targeted_amount"] = 0.0

    remaining = budget
    # (1) pembayaran yang menunjuk baris tertentu
    for line in lines:
        want = round(float(targets.get(int(line.get("seq") or 0), 0.0)), 2)
        if want <= 0 or remaining <= EPS:
            continue
        take = min(want, round(float(line.get("amount") or 0), 2), remaining)
        if take <= 0:
            continue
        line["paid_amount"] = round(take, 2)
        line["targeted_amount"] = round(take, 2)
        remaining = round(remaining - take, 2)
    # (2) sisanya waterfall ke kapasitas yang masih terbuka
    for line in lines:
        if remaining <= EPS:
            break
        cap = round(float(line.get("amount") or 0) - float(line.get("paid_amount") or 0), 2)
        if cap <= 0:
            continue
        take = min(cap, remaining)
        line["paid_amount"] = round(float(line["paid_amount"]) + take, 2)
        remaining = round(remaining - take, 2)
    for line in lines:
        amt = round(float(line.get("amount") or 0), 2)
        paid = round(float(line.get("paid_amount") or 0), 2)
        line["status"] = "paid" if paid >= amt - EPS else ("partial" if paid > EPS else "open")

    total_paid = round(sum(l["paid_amount"] for l in lines), 2)
    status = plan["status"]
    if status != "void":
        status = "closed" if total_paid >= plan_total - EPS else "active"
        if plan.get("origin") == ORIGIN_TERM and not (plan.get("billed_complete") and plan_total > EPS):
            status = "active"   # CR-T2 — jadwal mesin masih akan bertambah baris (bagian belum dikirim)
    res = await db[COLL].update_one({"id": plan_id, "rev": plan.get("rev")}, {"$set": {
        "lines": lines, "paid_total": total_paid,
        "outstanding": round(plan_total - total_paid, 2),
        "status": status, "rev": int(plan.get("rev") or 0) + 1, "updated_at": now_iso()}})
    if not res.matched_count:
        return None
    return await get(plan_id)


async def reschedule_line(plan_id: str, seq: int, amount: float, new_due_date: str,
                          *, reason_label: str = "", note: str = "",
                          actor: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """FASE G-3 — sisa KURANG bayar dijadikan tempo baru (tanpa mengubah Σ rencana).

    Dua perilaku, dipilih otomatis supaya jadwalnya tetap jujur:
      * seluruh baris belum dibayar → cukup **geser tanggal** baris itu;
      * baris sudah terbayar sebagian → baris dipecah: bagian yang sudah dibayar tetap
        di baris asal, sisanya menjadi **baris baru** dengan tempo baru.

    Σ `lines[].amount` TIDAK berubah, jadi INV-PAY-01 tetap hijau.
    """
    plan = await get(plan_id)
    if not plan:
        raise PlanError("Rencana pembayaran tidak ditemukan.")
    if plan.get("status") == "void":
        raise PlanError("Rencana pembayaran sudah dibatalkan — buat rencana baru.")
    if plan.get("origin") == ORIGIN_TERM:
        raise PlanError(PESAN_JADWAL_MESIN)
    day = str(new_due_date or "")[:10]
    if not day:
        raise PlanError("Tanggal jatuh tempo baru wajib diisi.")
    amt = round(float(amount or 0), 2)
    if amt <= 0:
        raise PlanError("Nominal yang dijadwalkan ulang harus lebih dari nol.")

    lines = [dict(l) for l in (plan.get("lines") or [])]
    idx = next((i for i, l in enumerate(lines) if int(l.get("seq") or 0) == int(seq)), -1)
    if idx < 0:
        raise PlanError(f"Baris jadwal ke-{seq} tidak ditemukan pada rencana ini.")
    target = lines[idx]
    line_amount = round(float(target.get("amount") or 0), 2)
    line_paid = round(float(target.get("paid_amount") or 0), 2)
    unpaid = round(line_amount - line_paid, 2)
    if amt > unpaid + EPS:
        raise PlanError(
            f"Nominal {rupiah(amt)} melebihi sisa baris '{target.get('label')}' "
            f"({rupiah(unpaid)}).")

    old_due = str(target.get("due_date") or "")[:10]
    if line_paid <= EPS and abs(amt - line_amount) <= EPS:
        target["due_rule"] = "fixed_date"
        target["due_date"] = day
        moved_label = target.get("label", "")
        action = "digeser"
    else:
        target["amount"] = round(line_amount - amt, 2)
        base_label = str(target.get("label") or "Cicilan")
        # CX-08 — `seq` adalah IDENTITAS baris (dirujuk kwitansi `plan_line_seq`), bukan nomor tampil:
        # baris baru mendapat seq berikutnya + tautan induk; seq baris lama TIDAK dinomori ulang.
        new_line = {
            "seq": max(int(l.get("seq") or 0) for l in lines) + 1,
            "parent_seq": int(target.get("seq") or 0), "line_id": new_id("ppl"),
            "kind": target.get("kind") or "installment",
            "label": f"Sisa {base_label} (tempo baru)",
            "basis": "amount", "percent": 0.0, "amount": amt,
            "due_rule": "fixed_date", "due_date": day,
            "status": "open", "paid_amount": 0.0,
        }
        lines.insert(idx + 1, new_line)
        moved_label = new_line["label"]
        action = "dipecah"
    for i, l in enumerate(lines):
        l["display_no"] = i + 1

    policy = await plan_policy(plan.get("entity_id") or "", plan.get("customer_id") or "")
    order = await _load_source(plan["doc_type"], plan["doc_id"])
    okay, diff = check_total(lines, source_total(order), policy["tolerance"])
    if not okay:
        raise PlanError(
            f"Penjadwalan ulang membuat jumlah baris tidak lagi pas (selisih {rupiah(diff)})."
            .replace(",", "."))

    history = list(plan.get("history") or [])
    history.append({
        "at": now_iso(), "by": (actor or {}).get("name", "system"),
        "action": f"reschedule:{action}", "line_seq": int(seq),
        "amount": amt, "from_due": old_due, "to_due": day,
        "reason_label": reason_label, "note": note,
    })
    await db[COLL].update_one({"id": plan_id}, {"$set": {
        "lines": lines, "history": history, "updated_at": now_iso(), "rev": int(plan.get("rev") or 0) + 1,
        "updated_by": (actor or {}).get("name", "")}})
    await db[COLL].update_one({"id": plan_id}, {"$push": {"explain": (
        f"Sisa {rupiah(amt)} pada '{moved_label}' {action} ke tempo {day}"
        + (f" · alasan: {reason_label}" if reason_label else "")).replace(",", ".")}})
    out = await recompute_paid(plan_id)
    await _kode_bayar_aman(plan["doc_type"], plan["doc_id"], actor, "jadwal baris tagihan digeser/dipecah")
    return out


async def recompute_for_doc(doc_type: str, doc_id: str) -> Optional[Dict[str, Any]]:
    """Dipanggil dari jalur kwitansi (`ar_receipt_service`) — best-effort. CR-T2 — jadwal hidup apa pun asalnya."""
    plan = await get_active(doc_type, doc_id)
    if not plan:
        return None
    return await recompute_paid(plan["id"])


# ── Pembacaan untuk UI & job ──────────────────────────────────────────────
def overdue_lines(plan: Dict[str, Any], today: Optional[str] = None) -> List[Dict[str, Any]]:
    day = _hari_buku(today)
    out = []
    for line in plan.get("lines") or []:
        if line.get("status") == "paid":
            continue
        due = str(line.get("due_date") or "")[:10]
        if due and due < day:
            out.append(line)
    return out


def next_due(plan: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    open_lines = [l for l in (plan.get("lines") or []) if l.get("status") != "paid"]
    open_lines.sort(key=lambda l: str(l.get("due_date") or "9999"))
    return open_lines[0] if open_lines else None


def due_lines(plan: Dict[str, Any], today: Optional[str] = None) -> List[Dict[str, Any]]:
    """FASE G-3 — baris yang SUDAH jatuh tempo (termasuk hari ini) & belum lunas.

    Inilah "alokasi jatuh tempo" yang dipakai menghitung selisih pembayaran:
    `delta = uang masuk − Σ sisa baris yang sudah jatuh tempo`.
    """
    day = _hari_buku(today)
    out = []
    for line in plan.get("lines") or []:
        if line.get("status") == "paid":
            continue
        due = str(line.get("due_date") or "")[:10]
        if due and due <= day:
            out.append(line)
    out.sort(key=lambda l: (str(l.get("due_date") or "9999"), int(l.get("seq") or 0)))
    return out


def due_now_amount(plan: Dict[str, Any], today: Optional[str] = None) -> float:
    """Σ sisa baris yang sudah jatuh tempo (0 bila belum ada yang jatuh tempo)."""
    return round(sum(round(float(l.get("amount") or 0) - float(l.get("paid_amount") or 0), 2)
                     for l in due_lines(plan, today)), 2)


async def list_plans(entity_id: str = "", status: str = "", q: str = "",
                     limit: int = 100, pemilik: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """`pemilik` = klausa cakupan pemilik pemanggil (`owner_scope.klausa_pemilik`; `None` = tanpa saringan)."""
    flt: Dict[str, Any] = {"origin": {"$ne": ORIGIN_TERM}}   # CR-T2 — jadwal tagihan mesin punya layarnya sendiri
    # FASE E-0 (L2) — `entity_id` boleh berupa dict `{"$in": [...]}` dari
    # `entity_scope.scope_value()` sehingga isolasi ditegakkan di lapisan query.
    if isinstance(entity_id, dict):
        flt["entity_id"] = entity_id
    elif entity_id and entity_id != "all":
        flt["entity_id"] = entity_id
    if status:
        flt["status"] = status
    if q:
        import re as _re
        rx = _re.compile(_re.escape(q), _re.I)
        flt["$or"] = [{"number": rx}, {"doc_number": rx}, {"customer_name": rx}]
    if pemilik:
        flt["$and"] = [pemilik]
    rows = await db[COLL].find(flt, {"_id": 0}).sort("created_at", -1).to_list(int(limit))
    out = []
    for r in rows:
        r = safe_doc(r)
        nd = next_due(r)
        r["next_due_date"] = (nd or {}).get("due_date", "")
        r["next_due_amount"] = round(float((nd or {}).get("amount", 0) or 0)
                                     - float((nd or {}).get("paid_amount", 0) or 0), 2)
        r["overdue_count"] = len(overdue_lines(r))
        out.append(r)
    return out


async def needs_plan(order: Dict[str, Any]) -> bool:
    """Apakah pesanan ini WAJIB punya rencana pembayaran menurut kebijakan admin?"""
    policy = await plan_policy(order.get("entity_id") or "", order.get("customer_id") or "")
    limit = float(policy["required_above_amount"] or 0)
    if limit <= 0:
        return False
    if source_total(order) < limit:
        return False
    return not await get_manual("sales_order", order.get("id", ""))   # CR-T2 — jadwal mesin bukan rencana cicilan
