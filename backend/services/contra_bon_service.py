"""FASE G-7 — KONTRABON ADVANCED (siklus tukar faktur supplier).

MASALAH NYATA
-------------
Supplier tekstil tidak ditagih per surat jalan. Mereka datang **sekali per siklus**
(mis. tiap Selasa) membawa setumpuk faktur, lalu terjadi ritual **tukar faktur**: faktur
supplier ditukar dengan **tanda terima** dari kami dan pembayarannya dijadwalkan.
Sebelum fase ini sistem hanya bisa membayar **per `vendor_bill`** (12 faktur = 12 transaksi
kas), tidak bisa menjawab *"penerimaan barang mana yang belum ditagih?"*, dan seluruh
potongan (retur beli, uang muka, denda supplier, selisih 3-way) hidup di luar sistem.

DESAIN
------
Satu dokumen **kontrabon** bernomor `<ENT>/CB-#####` per supplier per siklus:

    draft ──submit──> submitted ──verify──> verified ──approve──> approved
                                                                      │
                              disputed <──dispute──┘        schedule ─┘
                                                                      ↓
                                                            scheduled_payment ──pay──> paid

* **3-way match diverifikasi ulang** memakai mesin yang sudah ada
  (`vendor_bill_service.evaluate_match`) plus **dua ambang toleransi dari Pusat
  Pengaturan** (persen DAN rupiah — lihat `config_catalog_contrabon.py`).
* Selisih di luar toleransi **wajib keputusan berlabel** (terima / potong / sengketakan)
  dengan `reason_code` dari taksonomi G-1 → tidak ada selisih yang diterima diam-diam.
* **Potongan menunjuk dokumen NYATA.** Yang jurnalnya sudah ada (retur beli `ap_credit`)
  TIDAK dijurnal ulang; ia diterapkan sebagai **pelunasan non-kas** pada faktur sehingga
  subledger `vendor_bills` menyusul buku besar yang sudah lebih dulu berkurang.
* Potongan klaim makloon (`potong_bon`) **sudah** memotong `vendor_bills.grand_total` di
  Fase D → di sini ia hanya **ditampilkan** dan ditolak bila dicoba dipotong lagi.
* Pembayaran = **satu** `cash_transactions` (`ref_type="contra_bon"`) → otomatis jadi
  kandidat di Rekonsiliasi Bank G-8; tersedia juga jalur balik "bayar dari baris mutasi".

INVARIAN (dijaga `scripts/verify_data_integrity.py` lapisan `contrabon`)
-----------------------------------------------------------------------
* **INV-CB-01** satu faktur hanya boleh di satu kontrabon belum `cancelled`; Σ
  `applied_amount` atas satu faktur ≤ `grand_total`-nya.
* **INV-CB-02** `net_payable == Σ bills.applied_amount − Σ deductions.amount` (≥ 0) dan
  kontrabon `paid` → `Σ payments.amount == net_payable`.
* **INV-CB-03** pengecualian 3-way di luar toleransi wajib punya keputusan berlabel
  sebelum status melewati `verified`.
* **INV-CB-04** satu dokumen potongan hanya boleh dipakai di satu kontrabon belum
  `cancelled`; potongan makloon yang sudah menempel di faktur tidak boleh jadi potongan.
"""
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple, Union

from core_utils import DEFAULT_ENTITY_ID, new_id, next_doc_number, now_iso, qty_num_id, rupiah, safe_doc
from pymongo import ReturnDocument
from db import db
from pagination import search_pattern
from services import gl_service
from services.book_date import tanggal_buku
from services.config_resolver import value_of
from services.isi_tagihan import kalimat_selisih, po_tagihan
from services.vendor_bill_service import already_billed_many, bill_financials, po_line_id

COLL = "contra_bons"
REASON_DOC_TYPE = "contra_bon"          # `amendment_reasons.applies_to` (taksonomi G-1)
EPS = 0.01

STATUSES = ("draft", "submitted", "verified", "approved", "scheduled_payment",
            "paid", "disputed", "cancelled")
STATUS_LABEL = {
    "draft": "Draf",
    "submitted": "Diajukan",
    "verified": "Terverifikasi",
    "approved": "Disetujui",
    "scheduled_payment": "Dijadwalkan bayar",
    "paid": "Sudah dibayar",
    "disputed": "Sengketa",
    "cancelled": "Dibatalkan",
}
# Status yang masih "memegang" faktur & dokumen potongan (INV-CB-01/04).
HOLDING_STATUSES = tuple(s for s in STATUSES if s != "cancelled")
# Status yang masih menunggu tindakan manusia (dipakai SLA & pengingat).
PENDING_STATUSES = ("draft", "submitted", "verified", "approved", "scheduled_payment")

# KF-T2 — `contra_bon.qty_tolerance_percent` tidak dimuat lagi (status `not_used`; persen 3-way dari `three_way_policy`).
# KP-T4 — `contra_bon.approval_threshold_rupiah|approval_role|high_value_approval_role` pindah ke Aturan Persetujuan
# (jenis `contra_bon_approve`); `policy()` mengisi tiga field tampilannya dari tabel.
CFG_KEYS = (
    "contra_bon.value_tolerance_rupiah",
    "contra_bon.require_reason_out_of_tolerance",
    "contra_bon.reminder_days_before", "contra_bon.unbilled_gr_age_days",
    "contra_bon.verify_sla_days", "contra_bon.block_pay_before_approval",
)

# ── Jenis potongan (SATU sumber kebenaran; dipakai backend & layar) ───────────
#   posts_gl=False → jurnalnya SUDAH ada di dokumen sumber, jangan dijurnal ulang.
DEDUCTION_KINDS: Tuple[Dict[str, Any], ...] = (
    {"kind": "purchase_return", "label": "Retur beli (nota debit)",
     "help": "Barang dikembalikan ke supplier dan supplier setuju memotong tagihan. "
             "Jurnalnya sudah dibuat saat retur disetujui, jadi di sini hanya diterapkan "
             "sebagai pelunasan non-kas pada faktur.",
     "needs_ref": True, "ref_type": "purchase_return", "posts_gl": False,
     "reason_required": False, "default_reason": "cb_return_credit"},
    {"kind": "supplier_advance", "label": "Uang muka / titipan ke supplier",
     "help": "Uang muka yang pernah dibayarkan (mis. kelebihan bayar Fase G-3) dipakai "
             "memotong tagihan siklus ini.",
     "needs_ref": True, "ref_type": "cash_transaction", "posts_gl": True,
     "reason_required": False, "default_reason": "supplier_advance"},
    {"kind": "supplier_penalty", "label": "Denda keterlambatan supplier",
     "help": "Supplier terlambat mengirim dan kesepakatannya dipotong dari tagihan.",
     "needs_ref": False, "ref_type": "", "posts_gl": True,
     "reason_required": True, "default_reason": "cb_supplier_late"},
    {"kind": "match_variance", "label": "Selisih 3-way match (barang tak diterima)",
     "help": "Faktur menagih lebih dari barang yang benar-benar diterima dan supplier "
             "setuju dipotong. Mengurangi akun GR/IR (barang diterima belum ditagih).",
     "needs_ref": False, "ref_type": "", "posts_gl": True,
     "reason_required": True, "default_reason": "cb_qty_shortfall"},
    {"kind": "other_agreed", "label": "Potongan lain (disepakati)",
     "help": "Potongan di luar empat jenis di atas yang disepakati bersama supplier. "
             "Wajib alasan supaya bisa dibaca auditor.",
     "needs_ref": False, "ref_type": "", "posts_gl": True,
     "reason_required": True, "default_reason": "cb_other_agreed"},
)
KIND_MAP = {d["kind"]: d for d in DEDUCTION_KINDS}

EXCEPTION_ACTIONS = (
    {"action": "accept", "label": "Terima selisihnya (tetap dibayar)",
     "help": "Selisih diakui benar (mis. harga naik sudah disepakati) sehingga tagihan "
             "dibayar penuh."},
    {"action": "deduct", "label": "Potong dari tagihan",
     "help": "Selisih dipotong dari nilai yang dibayarkan; sistem membuat potongan "
             "'Selisih 3-way match' berikut jurnalnya."},
    {"action": "dispute", "label": "Sengketakan ke supplier",
     "help": "Kontrabon ditahan berstatus Sengketa sampai supplier mengoreksi fakturnya."},
)


class ContraBonError(ValueError):
    """Kesalahan kontrabon dengan pesan SIAP TAMPIL ke pengguna (Bahasa Indonesia)."""


class ContraBonConflict(ContraBonError):
    """PK-05 (SL-12) — simpan kalah versi: dokumen sudah diubah proses lain sejak dibaca. Router → 409. G2-C — juga bila tahapnya
    sudah lewat saat dibaca: yang kalah selalu mendapat 409, tidak tergantung seberapa tipis selisihnya."""


def _round(n: Any) -> float:
    return round(float(n or 0), 2)


def _rp(v: Any) -> str:
    """Alias tipis ke `core_utils.rupiah` — satu sumber format uang untuk seluruh backend."""
    return rupiah(v)


def _hari_ini() -> date:
    """Hari ini = tanggal buku WIB. Dulu `date.today()` (zona MESIN): di mesin ber-zona UTC kontrabon yang dibuat pukul
    00.00–07.00 WIB bertanggal siklus kemarin dan jatuh temponya sehari lebih awal (deploy memasang TZ=Asia/Jakarta,
    lingkungan uji/dev tidak)."""
    return date.fromisoformat(tanggal_buku())


# ═════════════════════════════════════════════════════════════════════════════
#  KONFIGURASI (Pusat Pengaturan — tidak ada angka sihir di kode)
# ═════════════════════════════════════════════════════════════════════════════
async def policy(entity_id: str = "") -> Dict[str, Any]:
    ctx = {"entity_id": entity_id or ""}
    raw = {k.split(".", 1)[1]: await value_of(k, ctx) for k in CFG_KEYS}
    # KN-D16 — ambang 3-way dari SATU sumber (three_way_policy): qty% & harga% = purchasing.*,
    # rupiah = contra_bon.value_tolerance_rupiah; `contra_bon.qty_tolerance_percent` lama tak dipakai lagi.
    from services.three_way_policy import tolerances as _tw
    tw = await _tw(entity_id or "")
    from services import approval_policy_service as _aps   # KP-T4 — ambang & peran tampilan dari Aturan Persetujuan
    tiers = sorted([r for r in (await _aps.rows_for("contra_bon_approve", entity_id or None))["rows"]
                    if int(r.get("level") or 1) == 1 and (r.get("roles") or r.get("any_holder"))],
                   key=lambda r: float(r.get("min_amount") or 0))

    def _who(t):
        return ", ".join(_aps.role_label(x) for x in (t.get("roles") or [])) or "semua pemegang akses"
    raw["approval_threshold_rupiah"] = float(tiers[1].get("min_amount") or 0) if len(tiers) > 1 else 0
    raw["approval_role"] = _who(tiers[0]) if tiers else ""
    raw["high_value_approval_role"] = _who(tiers[1]) if len(tiers) > 1 else raw["approval_role"]
    return {
        "qty_tolerance_percent": tw["qty_pct"],
        "price_tolerance_percent": tw["price_pct"],
        "value_tolerance_rupiah": tw["value_rp"],
        "require_reason": bool(raw.get("require_reason_out_of_tolerance")),
        "approval_threshold": float(raw.get("approval_threshold_rupiah") or 0),
        "approval_role": str(raw.get("approval_role") or ""),
        "high_value_role": str(raw.get("high_value_approval_role") or ""),
        "reminder_days_before": int(raw.get("reminder_days_before") or 0),
        "unbilled_gr_age_days": int(raw.get("unbilled_gr_age_days") or 0),
        "verify_sla_days": int(raw.get("verify_sla_days") or 2),
        "block_pay_before_approval": bool(raw.get("block_pay_before_approval")),
    }


# ═════════════════════════════════════════════════════════════════════════════
#  LABEL ALASAN (taksonomi G-1 — bisa ditambah admin, bukan enum keras)
# ═════════════════════════════════════════════════════════════════════════════
async def reasons() -> List[Dict[str, Any]]:
    from services.amendment_service import ensure_reasons
    await ensure_reasons()
    rows = await db.amendment_reasons.find(
        {"applies_to": REASON_DOC_TYPE, "status": {"$ne": "inactive"}}, {"_id": 0}
    ).sort("label", 1).to_list(100)
    return [safe_doc(r) for r in rows]


async def _reason_or_fail(code: str, what: str = "keputusan") -> Dict[str, Any]:
    """Label alasan WAJIB ada, aktif, dan memang untuk kontrabon.

    Pesan penolakan menyebut **nama label**, bukan kode mentah — pelajaran
    `KN-G9-REASON-MISMATCH`: kode teknis di layar membuat petugas memilih sembarang.
    """
    code = (code or "").strip()
    if not code:
        valid = ", ".join(f"\u201c{r['label']}\u201d" for r in (await reasons())[:6])
        raise ContraBonError(
            f"Alasan {what} wajib dipilih — keputusan atas uang harus berlabel supaya bisa "
            f"dibaca auditor. Pilihan yang berlaku: {valid}.")
    row = await db.amendment_reasons.find_one({"code": code}, {"_id": 0})
    if not row or row.get("status") == "inactive":
        raise ContraBonError(f"Label alasan '{code}' tidak ada / tidak aktif.")
    if REASON_DOC_TYPE not in (row.get("applies_to") or []):
        valid = ", ".join(f"\u201c{r['label']}\u201d" for r in (await reasons())[:6])
        raise ContraBonError(
            f"Label alasan \u201c{row.get('label', code)}\u201d bukan untuk kontrabon. "
            f"Pilihan yang berlaku: {valid}.")
    return safe_doc(row)


# ═════════════════════════════════════════════════════════════════════════════
#  3-WAY MATCH BERTOLERANSI (PO ↔ penerimaan ↔ faktur supplier)
# ═════════════════════════════════════════════════════════════════════════════
def evaluate_bill_exceptions(bill: Dict[str, Any], po: Optional[Dict[str, Any]],
                             pol: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Pengecualian satu faktur terhadap SATU PO, tanpa database. Hitungannya `vendor_bill_service.evaluate_match`, sama dengan saat
    tagihannya dibuat (PP-12, PG-533); dulu ditulis dua kali dan bisa berbeda. Pemeriksaan sesungguhnya lewat `_bill_match`."""
    if not po:
        return []
    from services.vendor_bill_service import evaluate_match
    # `po_price` = harga PO di salinan lama; baris tanpa `quantity` tetap terbaca harganya.
    po = {**po, "items": [{**it, "price": it.get("po_price", it.get("price", 0))} for it in po.get("items") or []]}
    m = evaluate_match(po, bill.get("items") or [], "received", {}, float(pol.get("qty_tolerance_percent") or 0),
                       float(pol.get("price_tolerance_percent", pol.get("qty_tolerance_percent")) or 0),   # KN-D16 — ambang HARGA
                       value_tol=float(pol.get("value_tolerance_rupiah") or 0))
    return _pengecualian(bill, m["exceptions"])


def _pengecualian(bill: Dict[str, Any], daftar: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Selisih dari pemeriksa isi tagihan → pengecualian kontrabon yang harus diputus. Kuncinya tetap `{tagihan}:{barang}:{jenis}` supaya
    keputusan di kontrabon lama masih dikenali; barang yang sama di baris berikutnya ditambahi barisnya."""
    singkat, dipakai, out = {"qty_over_billed": "qty", "price_variance": "price"}, set(), []
    for e in daftar:
        if e["type"] == "qty_within_tolerance":   # sudah diputus saat tagihannya disetujui
            continue
        key = f"{bill['id']}:{e.get('product_id') or 'total'}:{singkat.get(e['type'], e['type'])}"
        if key in dipakai:
            key += f":{e.get('po_line_id') or len(out)}"
        dipakai.add(key)
        out.append({**e, "key": key, "bill_id": bill["id"], "bill_number": bill.get("bill_number", ""), "amount": _round(e.get("amount"))})
    return out


def recompute(cb: Dict[str, Any]) -> Dict[str, Any]:
    """Hitung ulang total & ringkasan match dari isi dokumen. PURE."""
    bills_total = _round(sum(_round(b.get("applied_amount")) for b in (cb.get("bills") or [])))
    ded_total = _round(sum(_round(d.get("amount")) for d in (cb.get("deductions") or [])))
    # Perbaikan G4 (X-1) — pembayaran yang dibatalkan di tingkat kontrabon (`void_payment`) tidak dihitung.
    paid_total = _round(sum(_round(p.get("amount")) for p in (cb.get("payments") or []) if not p.get("voided")))
    net = _round(bills_total - ded_total)
    ditutup = _round(sum(_round(p.get("amount")) for p in (cb.get("pembulatan") or [])))   # PP-13 — sisa receh yang ditutup keputusan selisih
    decided = {d.get("exception_key") for d in (cb.get("decisions") or []) if d.get("exception_key")}
    exceptions = [e for b in (cb.get("bills") or [])
                  for e in ((b.get("match") or {}).get("exceptions") or [])]
    pending = [e for e in exceptions if e.get("key") not in decided]
    cb["totals"] = {
        "bills_total": bills_total, "deductions_total": ded_total,
        "net_payable": net, "paid_total": paid_total,
        "outstanding": _round(max(net - paid_total - ditutup, 0.0)),
        **({"pembulatan": ditutup} if ditutup else {}),
    }
    cb["match_summary"] = {
        "status": "needs_decision" if pending else "matched",
        "exceptions_count": len(exceptions),
        "pending_count": len(pending),
        "pending_keys": [e.get("key") for e in pending],
        "exceptions_value": _round(sum(_round(e.get("amount")) for e in exceptions)),
    }
    return cb


def _sla(cb: Dict[str, Any], pol: Dict[str, Any]) -> Dict[str, Any]:
    """Umur & keterlambatan (SLA verifikasi) — kalimat manusia dibuat di layar."""
    if cb.get("status") not in PENDING_STATUSES:
        return {"age_days": 0.0, "overdue": False, "sla_days": pol.get("verify_sla_days", 2)}
    base = cb.get("submitted_at") or cb.get("created_at") or now_iso()
    try:
        started = datetime.fromisoformat(str(base).replace("Z", "+00:00"))
    except ValueError:
        started = datetime.now(timezone.utc)
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    age = round((datetime.now(timezone.utc) - started).total_seconds() / 86400.0, 2)
    sla = int(pol.get("verify_sla_days") or 2)
    return {"age_days": age, "sla_days": sla, "overdue": age > sla}


async def decorate(cb: Dict[str, Any], pol: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cb = recompute(dict(cb))
    pol = pol or await policy(cb.get("entity_id", ""))
    cb["status_label"] = STATUS_LABEL.get(cb.get("status", ""), cb.get("status", ""))
    cb["sla"] = _sla(cb, pol)
    cb["policy_snapshot_live"] = {
        "qty_tolerance_percent": pol["qty_tolerance_percent"],
        "value_tolerance_rupiah": pol["value_tolerance_rupiah"],
        "approval_threshold": pol["approval_threshold"],
        "approval_role": pol["approval_role"],
        "high_value_role": pol["high_value_role"],
    }
    return safe_doc(cb)


# ═════════════════════════════════════════════════════════════════════════════
#  NOMINAL PER PEMBACA — PK-17 (IA-09) + G4-C R1/R2: SATU aturan untuk semua pintu baca kontrabon
#  (daftar/rincian/tanda terima `routers/contra_bons.py` dan kartu pemasok › Kontrabon `supplier_card_lists`)
# ═════════════════════════════════════════════════════════════════════════════
# Kontrabon adalah kumpulan tagihan pemasok; `contra_bon.view` (dipegang gudang untuk "GR belum ditagih") tidak membuka
# nilai uangnya. Nomor, status, pemasok, tanggal, dan hitungan tetap tampil.
#: Kolom bernilai uang di baris tagihan, potongan, keputusan, pembayaran, pengecualian 3-way, dan GR belum ditagih.
KOLOM_NILAI = frozenset({"amount", "applied_amount", "grand_total", "outstanding_at_pick", "settled_amount",
                         "claim_deduction_info", "bill_price", "po_price", "price", "unbilled_value", "approved_net", "net_sekarang"})
#: Teks bebas yang ditulis mesin dengan nominal di dalamnya (catatan linimasa, rincian pengecualian).
TEKS_BERNILAI = ("detail", "note", "notes")
NILAI_DISEMBUNYIKAN = "Nilai disembunyikan"


def _kosongkan_nilai(obj: Any, penanda: Any = None) -> Any:
    if isinstance(obj, list):
        return [_kosongkan_nilai(x, penanda) for x in obj]
    if not isinstance(obj, dict):
        return obj
    out: Dict[str, Any] = {}
    for k, v in obj.items():
        if k in KOLOM_NILAI and isinstance(v, (int, float)) and not isinstance(v, bool):
            out[k] = penanda
        elif k in TEKS_BERNILAI and isinstance(v, str) and "Rp" in v:
            out[k] = NILAI_DISEMBUNYIKAN
        else:
            out[k] = _kosongkan_nilai(v, penanda)
    return out


def redact_contra_bon(cb: Dict[str, Any], penanda: Any = None) -> Dict[str, Any]:
    """Kontrabon tanpa nominal: seluruh isi `totals`, nilai di baris tagihan/potongan/keputusan/pembayaran, dan
    `match_summary.exceptions_value` menjadi `penanda`; `amount_hidden: true`. `penanda` = `None` di pintu Kontrabon
    (perilaku PK-17); kartu pemasok memakai penanda registri "••••" (konvensi kartu 12-NM-07 — `formatCurrency(null)`
    menulis "Rp 0" palsu)."""
    out = dict(cb)
    out["totals"] = {k: penanda for k in (cb.get("totals") or {})}
    if out.get("approved_net") is not None:
        out["approved_net"] = penanda
    for key in ("bills", "deductions", "deductions_ditarik", "decisions", "payments", "timeline", "naik_sesudah_disetujui"):
        if key in out:
            out[key] = _kosongkan_nilai(out[key], penanda)
    if isinstance(out.get("match_summary"), dict):
        out["match_summary"] = {**out["match_summary"], "exceptions_value": penanda}
    out["amount_hidden"] = True
    return out


async def boleh_nominal(actor: Dict[str, Any], cb: Optional[Dict[str, Any]] = None, ledger: str = "",
                        terlihat: Optional[Sequence[str]] = None) -> bool:
    """Nominal kontrabon = izin lihat JENIS hutangnya (`vendor_kind.jenis_terlihat`): kontrabon berjenis Hutang Biaya →
    `expense_bill.view`, lainnya `vendor_bill.view` (G4-C R1/R2, I8-2). `ledger` = jenis data tanpa dokumen kontrabon
    (mis. GR belum ditagih = Hutang Usaha). `terlihat` = hasil `jenis_terlihat(actor)` yang sudah dibaca (daftar
    berhalaman: sekali per halaman)."""
    from services import vendor_kind as vk
    jenis = ledger or (vk.BIAYA if (cb or {}).get("ap_ledger") == vk.BIAYA else vk.USAHA)
    if terlihat is None:
        terlihat = await vk.jenis_terlihat(actor)
    return jenis in terlihat


async def untuk_pembaca(actor: Dict[str, Any], cb: Dict[str, Any], *, penanda: Any = None,
                        terlihat: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """Kontrabon (sudah `decorate`) apa adanya bila pelaku boleh melihat nominalnya, selain itu `redact_contra_bon`."""
    if await boleh_nominal(actor, cb, terlihat=terlihat):
        return cb
    return redact_contra_bon(cb, penanda)


# ═════════════════════════════════════════════════════════════════════════════
#  KETERSEDIAAN: faktur & dokumen potongan yang belum terpakai
# ═════════════════════════════════════════════════════════════════════════════
async def occupied_bills(exclude_cb_id: str = "") -> Dict[str, str]:
    """{bill_id: nomor kontrabon} untuk faktur yang sudah dipegang kontrabon lain."""
    q: Dict[str, Any] = {"status": {"$in": list(HOLDING_STATUSES)}}
    if exclude_cb_id:
        q["id"] = {"$ne": exclude_cb_id}
    out: Dict[str, str] = {}
    async for cb in db[COLL].find(q, {"_id": 0, "number": 1, "bills": 1}):
        for b in (cb.get("bills") or []):
            out[b.get("bill_id")] = cb.get("number", "")
    return out


async def active_holder_of(bill_id: str) -> Optional[Dict[str, Any]]:
    """PK-05 — kontrabon AKTIF (belum `paid`, belum `cancelled`) yang memegang faktur ini, atau None.
    Faktur yang dipegang kontrabon aktif tidak boleh dibayar langsung."""
    cb = await db[COLL].find_one({"bills.bill_id": bill_id, "status": {"$nin": ["paid", "cancelled"]}},
                                 {"_id": 0, "id": 1, "number": 1, "status": 1})
    return cb


async def _scope_q(entity_ids: Optional[List[str]], field: str = "entity_id") -> Dict[str, Any]:
    if entity_ids is None:
        return {}
    return {field: {"$in": list(entity_ids)}}


async def billable_bills(supplier_id: str, entity_id: str,
                         exclude_cb_id: str = "") -> List[Dict[str, Any]]:
    """Faktur supplier yang sudah diakui (posted) & masih ada sisa hutang."""
    from services.vendor_bill_service import open_payables
    taken = await occupied_bills(exclude_cb_id)
    q = {"supplier_id": supplier_id}
    if entity_id and entity_id != "all":
        q["entity_id"] = entity_id
    # PP-22 — calonnya dari satu daftar hutang; biaya masuk dibayar di voucher-nya sendiri, bukan lewat kontrabon.
    rows = sorted(await open_payables(q, biaya_masuk=False), key=lambda x: str(x["bill"].get("bill_date") or ""))
    out = []
    for x in rows:
        b, fin = x["bill"], x["fin"]
        if fin["outstanding"] <= EPS or b["id"] in taken or b.get("status") != "posted":
            continue
        out.append({
            "bill_id": b["id"], "bill_number": b.get("bill_number", ""),
            "supplier_invoice_no": b.get("supplier_invoice_no", ""),
            "po_id": b.get("po_id", ""), "po_number": b.get("po_number", ""),
            "bill_date": b.get("bill_date", ""), "due_date": x["due"] or "",
            "grand_total": fin["grand_total"], "amount_paid": fin["amount_paid"],
            "outstanding": fin["outstanding"],
            "match_status": b.get("match_status", ""),
            "claim_deduction": _round(b.get("claim_deduction")),
            "entity_id": b.get("entity_id", ""),
            # G4-C (VB-2) — jenis hutang potret tagihan: satu kontrabon hanya memuat satu jenis.
            "ap_ledger": _ledger(b),
        })
    return out


#: Perbaikan G4 putaran susulan (NB-1) — penanda eksplisit bahwa tahap potongan kontrabon sudah DITUTUP oleh pembayaran
#: pertama (potongan yang ada saat itu diterapkan ke faktur & jurnal). Ditulis `ap_payment_service._update_document`,
#: `void_payment`, dan `tarik_potongan`. Batal bayar mengembalikan `paid_total` ke 0, jadi `paid_total` bukan lagi tanda
#: "belum pernah dibayar". PP-13 — padam lagi bila tidak ada potongan dan tidak ada pembayaran yang berlaku: tidak ada yang bisa terpakai dua kali,
#: dan potongan yang ditambah sesudahnya diterapkan pembayaran berikutnya (`_plan_contra_bon` membaca penanda ini, bukan daftar pembayaran).
K_POTONGAN_DITERAPKAN = "potongan_diterapkan"
PESAN_POTONGAN_SENGKETA = ("Kontrabon ini belum bisa disengketakan karena potongannya sudah diterapkan oleh pembayaran sebelumnya. Tarik "
                           "potongannya dulu, atau bayar sisa bersihnya.")
PESAN_POTONGAN_BATAL = ("Kontrabon ini belum bisa dibatalkan karena potongannya sudah diterapkan oleh pembayaran sebelumnya. Tarik "
                        "potongannya dulu, atau bayar sisa bersihnya.")
PESAN_POTONGAN_UBAH = ("Potongan kontrabon ini sudah diterapkan oleh pembayaran sebelumnya. Yang salah bisa ditarik; potongan baru dipilih saat "
                       "membayar sisanya.")


def potongan_sudah_diterapkan(cb: Optional[Dict[str, Any]]) -> bool:
    """NB-1 — tahap potongan kontrabon sudah ditutup? Penanda `potongan_diterapkan`; kontrabon lama tanpa penanda
    diturunkan dari jejaknya: potongan ber-`applied_at`, daftar pembayaran yang tidak kosong (TERMASUK pembayaran yang
    dibatalkan), atau status lunas. Ragu = sudah diterapkan (gagal-tertutup). PP-13 — tanpa potongan dan tanpa pembayaran yang berlaku =
    tahapnya terbuka, juga untuk yang dibatalkan sebelum aturan ini."""
    c = cb or {}
    if c.get("status") != "paid" and not c.get("deductions") and not any(not p.get("voided") for p in c.get("payments") or []):
        return False
    if K_POTONGAN_DITERAPKAN in c:
        return bool(c[K_POTONGAN_DITERAPKAN])
    if any(d.get("applied_at") for d in c.get("deductions") or []):
        return True
    return bool(c.get("payments")) or c.get("status") == "paid"


def _ledger(doc: Dict[str, Any]) -> str:
    """G4-C (VB-2) — jenis hutang potret dokumen (`ap_ledger`): "biaya" atau "usaha" (kosong = usaha, dokumen lama)."""
    return "biaya" if (doc or {}).get("ap_ledger") == "biaya" else "usaha"


#: G4-C (VB-2) — potongan yang tidak berlaku untuk kontrabon Hutang Biaya: retur beli (nota debit pemasok produk), selisih
#: 3-way (tanpa PO/GR/IR). G5-B (VB-4) — uang muka kini boleh: kolam uang muka vendor biaya (1-1420, rancangan §5.5).
POTONGAN_BUKAN_BIAYA = ("purchase_return", "match_variance")


async def _pt_uang_muka(supplier_id: str) -> List[str]:
    """G5-B — PT yang mungkin memegang uang muka pihak ini (tagihan, UMP dibayar, kasus) — untuk pembaca lintas PT."""
    ents = set(await db.vendor_bills.distinct("entity_id", {"supplier_id": supplier_id}))
    ents |= set(await db.supplier_prepayments.distinct("entity_id", {"pihak_id": supplier_id, "status": "paid"}))
    ents |= set(await db.finance_cases.distinct("entity_id", {"supplier_id": supplier_id}))
    return sorted(e for e in ents if e and e != "all")


LABEL_SUMBER = {"ap_advance": "Uang muka (lebih bayar)", "kasus": "Uang muka (kasus)", "ump": "Uang muka pemasok"}


async def available_credits(supplier_id: str, entity_id: str,
                            exclude_cb_id: str = "", ledger: str = "") -> Dict[str, List[Dict[str, Any]]]:
    """Dokumen potongan yang BOLEH dipakai: retur beli `ap_credit` + uang muka supplier.

    G5-B (E7 + VB-4) — uang muka dibaca dari SATU pembaca `supplier_advance_service.uang_muka_tersedia` per (PT, pemasok,
    jenis hutang): lebih bayar, kasus, dan Uang Muka Pemasok (UMP) yang terjurnal, tanpa jaminan, dikurangi potongan
    kontrabon lain, potongan bayar tagihan, dan pengembalian kasus (dulu hanya kas lebih bayar, tanpa jenis hutang).
    `ledger` = jenis hutang kontrabon (`usaha`/`biaya`); kosong = keduanya (tiap butir membawa `ap_ledger`)."""
    # (1) Retur beli yang disetujui dengan konsekuensi potong hutang (nota debit), dikurangi yang sudah dipakai kontrabon lain atau dipotong
    #     langsung saat tagihannya dibayar: satu pembaca dengan form Bayar (`nota_debit_service.tersedia`, PP-13).
    from services import nota_debit_service as nds
    returns: List[Dict[str, Any]] = [{
        "kind": "purchase_return", "ref_id": r["id"], "ref_number": r["nomor"], "label": f"Nota debit {r['nomor']}", "po_number": r["po_number"],
        "date": r["tanggal"], "amount": r["sisa"], "total_amount": r["total"], "reason": r["reason"],
    } for r in (await nds.tersedia(supplier_id, entity_id, kecuali_cb=exclude_cb_id))["sumber"]]

    # (2) Uang muka supplier yang belum dipakai — per PT (ulasan 18 Nov R-S5-02: uang muka milik PT kas-nya) dan per
    #     jenis hutang (G5-B).
    from services import supplier_advance_service as sas
    advances: List[Dict[str, Any]] = []
    ents = [entity_id] if entity_id and entity_id != "all" else await _pt_uang_muka(supplier_id)
    for ent in ents:
        for lg in ([ledger] if ledger else ["usaha", "biaya"]):
            t = await sas.uang_muka_tersedia(ent, supplier_id, lg)
            for x in t["sumber"]:
                if _round(x["sisa"]) <= EPS:
                    continue
                advances.append({
                    "kind": "supplier_advance", "ref_id": x["id"], "ref_number": x.get("nomor", ""),
                    "label": f"{LABEL_SUMBER.get(x['jenis'], 'Uang muka')} {x.get('nomor', '')}".strip(),
                    "date": x.get("tanggal", ""), "amount": _round(x["sisa"]), "total_amount": _round(x["total"]),
                    "reason": "", "ap_ledger": lg, "entity_id": ent, "sumber_jenis": x["jenis"]})
    return {"purchase_returns": returns, "supplier_advances": advances}


# ═════════════════════════════════════════════════════════════════════════════
#  GR BELUM DITAGIH (barang sudah masuk, faktur supplier belum datang)
# ═════════════════════════════════════════════════════════════════════════════
async def unbilled_receipts(entity_ids: Optional[List[str]] = None, supplier_id: str = "",
                            entity_id: str = "") -> Dict[str, Any]:
    """Barang dan jasa makloon yang sudah diterima tetapi belum ditagih, per PO atau SPK (US3).

    PP-22 (PG-1121) — nilai dan umurnya dari satu hitungan dengan Hutang › Barang Belum Ditagih (`grir_service.semua_baris`, buku besar).
    Dulu dihitung sendiri dari harga PO sebelum diskon, tanpa mengurangi yang sudah diretur. `items` = rincian barangnya. PO yang barangnya
    diterima tanpa jurnal (PT yang masih memakai mode adaptasi) dinilai menurut harga bersih PO-nya (`tanpa_jurnal`)."""
    from services import grir_service
    from services.po_pricing import po_line_net_unit_price
    from services.vendor_bill_service import returned_unbilled_map
    pol = await policy(entity_id)
    if entity_id and entity_id != "all":
        pts = [entity_id]
    else:
        pts = list(entity_ids) if entity_ids is not None else await db.business_entities.distinct("id")
    buku = [await grir_service.semua_baris(pt) for pt in pts]
    berjurnal = {r["po_id"] for x in buku for r in x["rows"]}
    baris = [r for x in buku for r in x["rows"] if abs(r["balance"]) > grir_service.EPS and (not supplier_id or supplier_id in r["partner_ids"])]
    q: Dict[str, Any] = {"entity_id": {"$in": pts}, "status": {"$nin": ["draft", "rejected"]}, "items.received_qty": {"$gt": 0}}
    if supplier_id:
        q["supplier_id"] = supplier_id
    pos = {po["id"]: po async for po in db.purchase_orders.find(q, {"_id": 0, "timeline": 0})}
    ditagih, diretur = await already_billed_many(list(pos.values())), {}
    for pid in await db.purchase_returns.distinct("po_id", {"po_id": {"$in": list(pos)}}):
        diretur[pid] = await returned_unbilled_map(pid)

    def rincian(po: Dict[str, Any]) -> List[Dict[str, Any]]:
        out, billed, retur = [], ditagih.get(po["id"]) or {}, diretur.get(po["id"]) or {}
        for idx, it in enumerate(po.get("items") or []):
            lid = po_line_id(it, idx)   # FN-02 — kunci baris PO
            received, done = _round(it.get("received_qty")), _round(billed.get(lid, 0))
            pending = round(received - done - _round(retur.get(lid, 0)), 4)
            if pending <= 0.0001:
                continue
            price = _round(po_line_net_unit_price(po, product_id=it.get("product_id") or "", line_id=lid))
            out.append({"product_id": it.get("product_id"), "sku": it.get("sku", ""), "product_name": it.get("product_name", ""),
                        "unit": it.get("unit", ""), "received_qty": received, "billed_qty": done, "returned_qty": _round(retur.get(lid, 0)),
                        "unbilled_qty": pending, "price": price, "unbilled_value": _round(pending * price)})
        return out
    from services.po_board_service import waktu_terima
    from services.report_basis import hari_antara, tanggal_buku
    hari_ini = tanggal_buku()
    for pid, po in pos.items():
        if pid in berjurnal or po.get("status") in ("cancelled", "waiting_approval") or not (items := rincian(po)):
            continue
        tugas = await db.wms_tasks.find_one({"po_id": pid, "flow_type": "inbound"}, {
            "_id": 0, "id": 1, "completed_at": 1, "updated_at": 1, "created_at": 1, "scan_log.timestamp": 1}, sort=[("updated_at", -1)])
        saat = waktu_terima(tugas or {}) or po.get("updated_at") or po.get("created_at") or ""
        baris.append({"po_id": pid, "doc_id": pid, "doc_number": po.get("po_number") or pid, "kind": "po", "supplier_name": po.get("supplier_name") or "",
                      "partner_ids": [po["supplier_id"]] if po.get("supplier_id") else [], "entity_id": po.get("entity_id") or "", "po_status": po.get("status") or "",
                      "balance": _round(sum(i["unbilled_value"] for i in items)), "last_receipt_at": saat,
                      "age_days": max(hari_antara(tanggal_buku(saat), hari_ini), 0) if saat else 0, "tanpa_jurnal": True})
    # UAT 24 Okt (audit UI tahap 2) — G1-23: nomor dokumen penerimaan (KSC/GRN-…) untuk layar; dulu layar
    # hanya bisa menampilkan potongan id tugas gudang ("tugas gudang 245183").
    ids = [r["po_id"] for r in baris if r["po_id"]]
    grn: Dict[str, str] = {}
    async for g in db.goods_receipts.find({"source.po_ids": {"$in": ids}, "status": {"$ne": "cancelled"}},
                                          {"_id": 0, "number": 1, "source.po_ids": 1}).sort("created_at", 1):
        grn.update({p: g.get("number") or "" for p in (g.get("source") or {}).get("po_ids") or []})
    tugas_po = {t["po_id"]: t["id"] async for t in db.wms_tasks.find({"po_id": {"$in": ids}, "flow_type": "inbound"}, {"_id": 0, "id": 1, "po_id": 1}).sort("updated_at", 1)}
    batas = int(pol["unbilled_gr_age_days"] or 0)
    rows = [{
        "po_id": r["po_id"], "po_number": r["doc_number"], "doc_id": r["doc_id"], "kind": r["kind"], "grn_number": grn.get(r["po_id"], ""),
        "supplier_id": (r["partner_ids"] or [""])[0], "supplier_name": r["supplier_name"], "entity_id": r["entity_id"], "po_status": r["po_status"],
        "grn_task_id": tugas_po.get(r["po_id"], ""), "last_receipt_at": r["last_receipt_at"], "age_days": r["age_days"], "overdue": r["age_days"] > batas,
        "unbilled_value": _round(r["balance"]), "items": rincian(pos[r["po_id"]]) if r["po_id"] in pos else [], "tanpa_jurnal": bool(r.get("tanpa_jurnal")),
    } for r in baris]
    rows.sort(key=lambda r: (-r["age_days"], -r["unbilled_value"]))
    return {
        "rows": rows, "total_value": _round(sum(r["unbilled_value"] for r in rows)), "po_count": len(rows),
        "overdue_count": sum(1 for r in rows if r["overdue"]),
        "age_threshold_days": batas,
    }


# ═════════════════════════════════════════════════════════════════════════════
#  RAKIT KANDIDAT (layar "Buat Kontrabon")
# ═════════════════════════════════════════════════════════════════════════════
async def _term_days(supplier: Dict[str, Any], entity_id: str = "") -> int:
    code = supplier.get("payment_term_code") or ""
    if not code:
        return 0
    # FASE E-4 (E4.3) — syarat bayar berlapis: override badan usaha menang atas global.
    from services import entity_master_service as ems
    # G2-D — termin yang sudah dinonaktifkan tetap memberi jangka waktunya untuk pemasok dan tagihan yang memakainya.
    term = (await ems.resolve_row("payment-terms", code, entity_id)
            or await ems.resolve_row("payment-terms", code, entity_id, include_inactive=True))
    return int((term or {}).get("net_days", 0) or 0)


async def prepare(supplier_id: str, entity_id: str, exclude_cb_id: str = "") -> Dict[str, Any]:
    sup = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0})
    if not sup:
        raise ContraBonError("Supplier tidak ditemukan.")
    ent = entity_id or sup.get("entity_id") or DEFAULT_ENTITY_ID
    bills = await billable_bills(supplier_id, ent, exclude_cb_id)
    credits = await available_credits(supplier_id, ent, exclude_cb_id)
    gr = await unbilled_receipts(None, supplier_id=supplier_id, entity_id=ent)
    days = await _term_days(sup, ent)
    today = _hari_ini()
    attached = [
        {"bill_id": b["bill_id"], "bill_number": b["bill_number"],
         "amount": b["claim_deduction"],
         "note": "Potongan klaim makloon sudah menempel di faktur (Fase D) — tidak boleh "
                 "dipotong lagi di kontrabon."}
        for b in bills if b["claim_deduction"] > EPS
    ]
    return {
        "supplier": {"id": sup["id"], "code": sup.get("code", ""), "name": sup.get("name", ""),
                     "npwp": sup.get("npwp", ""),
                     "payment_term_code": sup.get("payment_term_code", ""),
                     "invoice_exchange": sup.get("invoice_exchange") or {"mode": "none"}},
        "entity_id": ent,
        "bills": bills,
        "bills_total": _round(sum(b["outstanding"] for b in bills)),
        "credits": credits,
        "credits_total": _round(sum(c["amount"] for c in
                                    credits["purchase_returns"] + credits["supplier_advances"])),
        "makloon_attached": attached,
        "unbilled_receipts": {"total_value": gr["total_value"], "po_count": gr["po_count"],
                              "overdue_count": gr["overdue_count"], "rows": gr["rows"][:20]},
        "suggested": {"cycle_date": today.isoformat(),
                      "due_date": (today + timedelta(days=days or 0)).isoformat(),
                      "term_days": days},
        "deduction_kinds": list(DEDUCTION_KINDS),
        "potong_otomatis": {"uang_muka": bool(await value_of("finance.potong_uang_muka_pemasok", {"entity_id": ent})),   # PP-13 (PG-519)
                            "nota_debit": bool(await value_of("finance.potong_nota_debit_pemasok", {"entity_id": ent}))},
        "policy": await policy(ent),
    }


# ═════════════════════════════════════════════════════════════════════════════
#  SIKLUS
# ═════════════════════════════════════════════════════════════════════════════
async def _get(cb_id: str, entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    cb = await db[COLL].find_one({"id": cb_id}, {"_id": 0})
    if not cb:
        raise ContraBonError("Kontrabon tidak ditemukan.")
    if entity_ids is not None:
        ent = cb.get("entity_id") or ""
        if ent and ent != "all" and ent not in entity_ids:
            from fastapi import HTTPException
            raise HTTPException(status_code=403,
                                detail="Kontrabon milik entitas (PT) lain — tidak berwenang.")
    return cb


def _tl(event: str, label: str, actor: str, note: str = "") -> Dict[str, Any]:
    return {"at": now_iso(), "event": event, "label": label, "actor": actor, "note": note}


_SAGA_LOCK = "saga_lock"   # = `atomic_claim.LOCK` (tidak diimpor di tingkat modul: hindari siklus impor)
#: G6-A T4 — sengketa/batal/potongan selama saga pembayaran (atau batal bayar) kontrabon berjalan.
PESAN_SEDANG_DIBAYAR = "Pembayaran kontrabon ini sedang diproses. Tunggu selesai, lalu ulangi."


def nilai_disetujui(cb: Dict[str, Any]) -> float:
    """PP-13 — nilai bersih yang terakhir disetujui (`approve`). Yang disetujui sebelum nilainya disimpan: nilai faktur dikurangi potongan yang
    sudah ada saat itu; potongan yang dipilih saat membayar tidak ikut, karena datangnya sesudah disetujui."""
    if cb.get("approved_net") is not None:
        return _round(cb["approved_net"])
    awal = [d for d in [*(cb.get("deductions") or []), *(cb.get("deductions_ditarik") or [])] if not d.get("payment_intent_id")]
    return _round(sum(_round(b.get("applied_amount")) for b in cb.get("bills") or []) - sum(_round(d.get("amount")) for d in awal))


def kembali_menunggu(cb: Dict[str, Any], sebab: str, actor: Dict[str, Any]) -> bool:
    """PP-13 — nilai bersihnya kini melebihi yang disetujui → kontrabonnya kembali menunggu persetujuan (`verified`), dengan nilai lama, nilai
    baru, dan yang menaikkannya. Dokumen diubah di tempat; pemanggil menyimpannya. → True bila kembali menunggu."""
    recompute(cb)
    lama, baru = nilai_disetujui(cb), cb["totals"]["net_payable"]
    if cb.get("status") not in ("approved", "scheduled_payment") or baru <= lama + EPS:
        return False
    cb["status"], cb["approved_net"] = "verified", lama
    cb["naik_sesudah_disetujui"] = {"approved_net": lama, "net_sekarang": baru, "sebab": sebab, "oleh": actor.get("name", ""), "oleh_id": actor.get("id", ""),
                                    "at": now_iso()}
    cb.setdefault("timeline", []).append(_tl("perlu_setuju_lagi", "Kembali menunggu persetujuan", actor.get("name", ""),
                                             f"{sebab}: nilai bersih naik dari {_rp(lama)} yang disetujui menjadi {_rp(baru)}"))
    return True


def _penaik_nilai(cb: Dict[str, Any], net: float) -> List[str]:
    """Yang membuat nilai bersihnya melebihi persetujuan sebelumnya: penarik potongan yang sudah dipakai, dan yang menghapus potongan selama sengketa."""
    if cb.get("approved_net") is None or net <= _round(cb["approved_net"]) + EPS:
        return []
    return [(cb.get("naik_sesudah_disetujui") or {}).get("oleh_id") or "", *(cb.get("pengubah_sesudah_setuju") or [])]


async def tolak_bila_kas_melewati_batas(cb: Dict[str, Any], kas: float, actor: Dict[str, Any]) -> None:
    """PP-13 — kelebihan receh membuat kas keluarnya melebihi nilai yang disetujui: tetap boleh selama jumlahnya masih wewenang satu orang, atau
    sudah ada orang kedua (penyetujunya, atau yang membayar) selain pembuatnya."""
    from services import dual_control as _dc
    if kas <= nilai_disetujui(cb) + EPS or cb.get("approved_by_id") and cb.get("approved_by_id") != cb.get("created_by_id"):
        return
    if (await _dc.periksa("kontrabon", cb, actor, cb.get("entity_id", ""), nominal=kas, pengaju=[cb.get("created_by_id")]))["ditolak"]:
        raise ContraBonConflict(f"Dengan kelebihan ini uang yang keluar menjadi {_rp(kas)}, di atas batas yang boleh dikeluarkan satu orang. Bayar persis "
                                f"sisanya, atau minta orang lain yang mencatat pembayaran ini.")


def _tolak_bila_dibayar(cb: Dict[str, Any]) -> None:
    """G6-A T4 (butir parkir tinjauan akhir G4) — pemeriksaan dini: kontrabon yang sedang dipegang saga (bayar / batal
    bayar) tidak boleh disengketakan, dibatalkan, atau diubah potongannya. Penutup jendela baca→tulis: `_save(...,
    tanpa_saga=True)`."""
    if cb.get(_SAGA_LOCK):
        raise ContraBonConflict(PESAN_SEDANG_DIBAYAR)


async def _save(cb: Dict[str, Any], *, tanpa_saga: bool = False) -> Dict[str, Any]:
    """Simpan utuh DENGAN syarat versi (PK-05/SL-12): salinan basi tidak boleh menimpa perubahan orang lain.

    G6-A T4 — `tanpa_saga=True`: tulisan juga bersyarat tidak ada kunci saga (klaim saga bayar tidak menaikkan versi,
    jadi syarat versi saja tidak menutup jendela antara baca dan tulis)."""
    recompute(cb)
    cb["updated_at"] = now_iso()
    ver = int(cb.get("version") or 0)
    flt: Dict[str, Any] = {"id": cb["id"]}
    flt["$or"] = [{"version": ver}] + ([{"version": {"$exists": False}}] if ver == 0 else [])
    if tanpa_saga:
        flt[_SAGA_LOCK] = {"$exists": False}
    res = await db[COLL].update_one(flt, {"$set": {k: v for k, v in cb.items()
                                                   if k not in ("id", "_id", "version", _SAGA_LOCK)},
                                          "$inc": {"version": 1}})
    if res.matched_count == 0:
        if tanpa_saga and (await db[COLL].find_one({"id": cb["id"]}, {"_id": 0, _SAGA_LOCK: 1}) or {}).get(_SAGA_LOCK):
            raise ContraBonConflict(PESAN_SEDANG_DIBAYAR)
        raise ContraBonConflict("Kontrabon ini baru saja diubah orang lain. Muat ulang lalu ulangi.")
    cb["version"] = ver + 1
    return cb


async def _bill_match(bill: Dict[str, Any], pol: Dict[str, Any]) -> Dict[str, Any]:
    from services import isi_tagihan as isi
    pos = [p async for p in db.purchase_orders.find({"id": {"$in": isi.po_tagihan(bill)}}, {"_id": 0})]
    exc = _pengecualian(bill, (await isi.cocokkan_po(bill, kecuali=bill["id"], sertakan_po={p["id"]: p for p in pos}, dibukukan=True))["exceptions"]) \
        if pos else []
    return {"status": "needs_decision" if exc else "matched", "exceptions": exc,
            "po_status": (pos[0] if pos else {}).get("status", ""),
            "evaluated_at": now_iso()}


#: Perbaikan G4 (M-5) — aksi saga pembatalan tagihan (`expense_bill_service.batalkan`, rute batal tagihan pemasok).
AKSI_BATAL_TAGIHAN = "vendor_bill_cancel"


def _sedang_dibatalkan(bill: Dict[str, Any]) -> bool:
    return ((bill or {}).get("saga_lock") or {}).get("action") == AKSI_BATAL_TAGIHAN


async def _sisa_berubah(cb: Dict[str, Any]) -> str:
    """P1-F (R1-16) — tagihan yang sisa hutangnya sekarang kurang dari nilai yang dikontrabonkan (mis. sudah dibayar langsung
    pada saat yang sama) → kalimat sebabnya, atau "". Bagian yang sudah dibayar lewat kontrabon ini sendiri tidak dihitung."""
    from services.vendor_bill_service import bill_financials
    baris = {b["bill_id"]: b for b in cb.get("bills") or []}
    async for bill in db.vendor_bills.find({"id": {"$in": list(baris)}}, {"_id": 0}):
        b = baris[bill["id"]]
        perlu, sisa = _round(_round(b.get("applied_amount")) - _round(b.get("settled_amount"))), bill_financials(bill)["outstanding"]
        if perlu > sisa + EPS:
            return (f"Sisa hutang tagihan {bill.get('bill_number') or b.get('bill_number')} sekarang {_rp(sisa)}, kurang dari nilai "
                    f"di kontrabon ({_rp(perlu)}).")
    return ""


async def _tolak_bila_sisa_berubah(cb: Dict[str, Any]) -> None:
    sebab = await _sisa_berubah(cb)
    if sebab:
        raise ContraBonConflict(f"{sebab} Batalkan kontrabon ini, lalu buat lagi dari tagihan yang masih terhutang.")


async def _mundurkan(doc: Dict[str, Any], actor: Dict[str, Any], alasan: str) -> None:
    """Kontrabon yang baru tersimpan dibatalkan otomatis (jejak & nomor tetap) — pola `_mundur_bila_bentrok`."""
    await db[COLL].update_one({"id": doc["id"], "status": "draft"}, {
        "$set": {"status": "cancelled", "cancelled_at": now_iso(), "cancel_note": alasan, "updated_at": now_iso()},
        "$push": {"timeline": _tl("dibatalkan", "Kontrabon dibatalkan otomatis", actor.get("name", ""), alasan)}})


async def _mundur_bila_bentrok(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Uji adversarial pelatihan 18 Nov (agen D) — dua kontrabon dibuat BERSAMAAN untuk tagihan yang sama (Finance +
    Manajer) sama-sama lolos `occupied_bills()` (baca-lalu-tulis) dan dulu sama-sama terbit. Diperiksa ulang SESUDAH
    tersimpan: bila kontrabon aktif lain memegang salah satu tagihannya, kontrabon INI mundur — dibatalkan otomatis
    (jejak & nomor tetap) lalu `ContraBonError`. Yang menyimpan belakangan selalu melihat yang lebih dulu, jadi paling
    banyak satu yang bertahan (bila keduanya saling melihat, keduanya mundur dan pengguna mengulang)."""
    ids = [b["bill_id"] for b in doc.get("bills") or []]
    # Perbaikan G4 (M-5) — tagihan yang SESUDAH diperiksa mulai dibatalkan (kunci `vendor_bill_cancel`) atau sudah tidak
    # terposting: kontrabon ini mundur. `batalkan` memeriksa pemegang SESUDAH klaimnya, jadi paling banyak satu bertahan.
    async for b in db.vendor_bills.find({"id": {"$in": ids}}, {"_id": 0, "bill_number": 1, "status": 1, "saga_lock": 1}):
        if _sedang_dibatalkan(b) or b.get("status") not in ("posted", "paid"):
            await _mundurkan(doc, actor, f"Dibatalkan otomatis: tagihan {b.get('bill_number', '')} sedang dibatalkan "
                                         "pada saat yang sama.")
            raise ContraBonError(f"Tagihan {b.get('bill_number', '')} sedang dibatalkan — kontrabon "
                                 f"{doc.get('number', '')} tidak diterbitkan; muat ulang daftar tagihan.")
        if b.get("saga_lock"):   # P1-F (R1-16) — sedang dibayar langsung: pembayar memeriksa pemegangnya lagi sesudah mengunci
            sebab = f"Tagihan {b.get('bill_number', '')} sedang diproses (misalnya dibayar langsung)."
            await _mundurkan(doc, actor, f"Dibatalkan otomatis: {sebab}")
            raise ContraBonConflict(f"{sebab} Kontrabon {doc.get('number', '')} tidak diterbitkan. Muat ulang daftar tagihan.")
    if sebab := await _sisa_berubah(doc):
        await _mundurkan(doc, actor, f"Dibatalkan otomatis: {sebab}")
        raise ContraBonConflict(f"{sebab} Kontrabon {doc.get('number', '')} tidak diterbitkan. Muat ulang daftar tagihan.")
    lawan = await db[COLL].find_one(
        {"id": {"$ne": doc["id"]}, "status": {"$in": list(HOLDING_STATUSES)}, "bills.bill_id": {"$in": ids}},
        {"_id": 0, "number": 1, "created_by": 1, "bills": 1})
    if not lawan:
        return
    sama = next((b.get("bill_number") or b.get("bill_id") for b in doc["bills"]
                 if b["bill_id"] in {x.get("bill_id") for x in lawan.get("bills") or []}), "")
    alasan = (f"Dibatalkan otomatis: tagihan {sama} pada saat yang sama dimasukkan ke kontrabon "
              f"{lawan.get('number', '')}{' oleh ' + lawan['created_by'] if lawan.get('created_by') else ''}.")
    await _mundurkan(doc, actor, alasan)
    raise ContraBonError(
        f"Tagihan {sama} baru saja dimasukkan ke kontrabon {lawan.get('number', '')}"
        f"{' oleh ' + lawan['created_by'] if lawan.get('created_by') else ''} — satu faktur tidak boleh masuk dua "
        f"kontrabon. Kontrabon {doc.get('number', '')} tidak diterbitkan; muat ulang daftar kontrabon.")


async def create(payload: Dict[str, Any], actor: Dict[str, Any],
                 entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    supplier_id = (payload.get("supplier_id") or "").strip()
    sup = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0})
    if not sup:
        raise ContraBonError("Supplier wajib dipilih.")
    picks = payload.get("bills") or []
    if not picks:
        raise ContraBonError(
            "Pilih minimal satu tagihan supplier — kontrabon adalah gabungan faktur satu siklus.")
    entity_id = payload.get("entity_id") or sup.get("entity_id") or DEFAULT_ENTITY_ID
    if entity_ids is not None and entity_id not in entity_ids and entity_id != "all":
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Tidak berwenang membuat kontrabon di PT ini.")
    pol = await policy(entity_id)
    taken = await occupied_bills()

    bills: List[Dict[str, Any]] = []
    po_ids: Set[str] = set()
    ledger = ""
    for p in picks:
        bid = p.get("bill_id") if isinstance(p, dict) else getattr(p, "bill_id", "")
        want = p.get("applied_amount") if isinstance(p, dict) else getattr(p, "applied_amount", None)
        bill = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
        if not bill:
            raise ContraBonError(f"Tagihan supplier '{bid}' tidak ditemukan.")
        if bill.get("supplier_id") != supplier_id:
            raise ContraBonError(
                f"Tagihan {bill.get('bill_number')} milik supplier lain — satu kontrabon hanya "
                "untuk satu supplier.")
        if (bill.get("entity_id") or "") != entity_id:
            raise ContraBonError(
                f"Tagihan {bill.get('bill_number')} milik PT lain — kontrabon tidak boleh "
                "mencampur buku dua entitas.")
        if bill.get("status") != "posted":
            raise ContraBonError(
                f"Tagihan {bill.get('bill_number')} berstatus "
                f"'{bill.get('status')}' — hanya tagihan yang sudah diakui (posted) bisa "
                "masuk kontrabon.")
        if bid in taken:
            raise ContraBonError(
                f"Tagihan {bill.get('bill_number')} sudah ada di kontrabon {taken[bid]} — "
                "satu faktur tidak boleh masuk dua kontrabon.")
        if _sedang_dibatalkan(bill):   # perbaikan G4 (M-5) — pembatalan tagihan sedang berjalan
            raise ContraBonError(f"Tagihan {bill.get('bill_number')} sedang dibatalkan — tidak bisa masuk kontrabon.")
        # G4-C (VB-2) — satu kontrabon satu jenis hutang (potret tagihan pertama): Hutang Biaya dan Hutang Usaha dibayar
        # dari akun berbeda, jadi tidak dicampur dalam satu dokumen bayar.
        ledger = ledger or _ledger(bill)
        if _ledger(bill) != ledger:
            raise ContraBonError(
                f"Tagihan {bill.get('bill_number')} berjenis {'Hutang Biaya' if _ledger(bill) == 'biaya' else 'Hutang Usaha'}, "
                "sedangkan tagihan lain di kontrabon ini tidak — buat kontrabon terpisah untuk tagihan biaya.")
        fin = bill_financials(bill)
        applied = _round(want) if want not in (None, "") else fin["outstanding"]
        if applied <= EPS:
            raise ContraBonError(f"Nilai yang dikontrabonkan untuk {bill.get('bill_number')} harus > 0.")
        if applied > fin["outstanding"] + EPS:
            raise ContraBonError(
                f"Nilai {_rp(applied)} melebihi sisa hutang {bill.get('bill_number')} "
                f"({_rp(fin['outstanding'])}).")
        match = await _bill_match(bill, pol)
        po_ids.update(po_tagihan(bill))
        bills.append({
            "bill_id": bill["id"], "bill_number": bill.get("bill_number", ""),
            "supplier_invoice_no": bill.get("supplier_invoice_no", ""),
            "po_id": bill.get("po_id", ""), "po_ids": po_tagihan(bill), "po_number": bill.get("po_number", ""),
            "bill_date": bill.get("bill_date", ""), "due_date": bill.get("due_date", ""),
            "grand_total": fin["grand_total"], "outstanding_at_pick": fin["outstanding"],
            "applied_amount": applied, "settled_amount": 0.0,
            "claim_deduction_info": _round(bill.get("claim_deduction")),
            "match": match,
        })

    today = _hari_ini()
    number = await next_doc_number(COLL, "number", "CB-", entity_id=entity_id)
    doc: Dict[str, Any] = {
        "id": new_id("cbn"), "number": number, "entity_id": entity_id, "ap_ledger": ledger or "usaha",
        "supplier_id": supplier_id, "supplier_name": sup.get("name", ""),
        "supplier_code": sup.get("code", ""), "supplier_npwp": sup.get("npwp", ""),
        "supplier_pic": payload.get("supplier_pic") or sup.get("pic_name", ""),
        "cycle_date": payload.get("cycle_date") or today.isoformat(),
        "due_date": payload.get("due_date")
        or (today + timedelta(days=await _term_days(sup, entity_id))).isoformat(),
        "payment_term_code": sup.get("payment_term_code", ""),
        "status": "draft",
        "bills": bills, "deductions": [], "decisions": [], "payments": [],
        "schedule": {"planned_payment_date": "", "method": "transfer",
                     "bank_account_id": "", "notes": ""},
        "policy_snapshot": {
            "qty_tolerance_percent": pol["qty_tolerance_percent"],
            "value_tolerance_rupiah": pol["value_tolerance_rupiah"],
            "approval_threshold": pol["approval_threshold"],
            "approval_role": pol["approval_role"],
            "high_value_role": pol["high_value_role"],
            "require_reason": pol["require_reason"],
        },
        "notes": payload.get("notes", ""),
        "created_by": actor.get("name", ""), "created_by_id": actor.get("id", ""),
        "created_at": now_iso(), "updated_at": now_iso(),
        "submitted_at": "", "submitted_by": "",
        "verified_at": "", "verified_by": "",
        "approved_at": "", "approved_by": "",
        "paid_at": "", "disputed_at": "", "dispute_reason_code": "",
        "cancelled_at": "", "cancel_note": "",
        "timeline": [_tl("dibuat", "Kontrabon dibuat", actor.get("name", ""),
                         f"{len(bills)} tagihan · {_rp(sum(b['applied_amount'] for b in bills))}")],
    }
    recompute(doc)
    await db[COLL].insert_one(dict(doc))
    await _mundur_bila_bentrok(doc, actor)

    # FASE G-4 — relasi dua arah: kontrabon ↔ tagihan ↔ PO.
    from services import doc_refs_service as refs
    for b in bills:
        await refs.safe_link(("contra_bon", doc["id"]), ("vendor_bill", b["bill_id"]),
                             "settles", note="digabung dalam kontrabon")
    for pid in po_ids:
        await refs.safe_link(("contra_bon", doc["id"]), ("purchase_order", pid),
                             "parent", note="PO yang ditagih di kontrabon")
    if payload.get("submit_now"):
        return await submit(doc["id"], actor, entity_ids)
    return await decorate(doc, pol)


def cara_lepas(cb: Dict[str, Any]) -> str:
    """PP-13 (PG-1129) — langkah yang BENAR untuk melepas tagihan dari kontrabon ini, menurut statusnya."""
    nomor = cb.get("number") or ""
    if cb.get("status") in ("approved", "scheduled_payment"):
        return f"sengketakan kontrabon {nomor} dulu, lalu batalkan"
    return f"batalkan kontrabon {nomor} dulu"


async def potongan_ditahan(supplier_id: str, entity_id: str, ledger: str = "usaha", kecuali: str = "") -> List[Dict[str, Any]]:
    """PP-13 (PG-1123) — uang muka dan nota debit pemasok yang sedang dipegang kontrabon yang belum dibayar: `[{jenis, nomor, amount,
    kontrabon, kontrabon_id, status_label}]`. Disebut di form Bayar, supaya draf yang ditinggal tidak diam-diam membuat pemasok dibayar penuh."""
    out = []
    async for cb in db[COLL].find({"supplier_id": supplier_id or "__none__", "entity_id": entity_id, "id": {"$ne": kecuali}, "status": {"$in": list(HOLDING_STATUSES)},
                                   "deductions.kind": {"$in": ["purchase_return", "supplier_advance"]}}, {"_id": 0}):
        if _ledger(cb) != ledger or potongan_sudah_diterapkan(cb):
            continue
        out += [{"jenis": "nota_debit" if d["kind"] == "purchase_return" else "uang_muka", "nomor": d.get("ref_number") or "", "amount": _round(d.get("amount")),
                 "kontrabon": cb.get("number", ""), "kontrabon_id": cb["id"], "status_label": STATUS_LABEL.get(cb.get("status", ""), cb.get("status", ""))}
                for d in cb.get("deductions") or [] if d.get("kind") in ("purchase_return", "supplier_advance")]
    return out


def potongan_bayar(jenis: str, sumber: Dict[str, Any], *, ded_id: str, actor: Dict[str, Any], sesudah: bool, intent_id: str) -> Dict[str, Any]:
    """Potongan yang dipilih saat kontrabonnya dibayar, bentuknya sama dengan potongan yang ditambah sebelum verifikasi."""
    spec = KIND_MAP["purchase_return" if jenis == "nota_debit" else "supplier_advance"]
    return {"id": ded_id, "kind": spec["kind"], "label": spec["label"], "ref_type": spec["ref_type"], "ref_id": sumber["id"], "ref_number": sumber.get("nomor", ""),
            "bill_id": "", "exception_key": "", "amount": _round(sumber["nominal"]), "reason_code": spec["default_reason"], "note": "Dipilih saat kontrabon dibayar",
            "posts_gl": bool(spec["posts_gl"]), "gl_journal_id": "", "applied_at": "", "added_by": actor.get("name", ""), "added_at": now_iso(),
            "sesudah_bayar": sesudah, "payment_intent_id": intent_id}


async def pesan_potongan_bayar(cb: Dict[str, Any], token: str, baru: List[Dict[str, Any]], versi_uang_muka: Optional[int], actor: Dict[str, Any]) -> None:
    """PP-13 — potongan yang dipilih saat bayar dicatat di kontrabonnya, di bawah kunci bayarnya dan SEBELUM uang bergerak. Nota debit dipesan
    di bawah kunci notanya, uang muka di bawah versi kunci kolamnya. Kalah dari pemakai lain → semuanya dicabut lagi, 409."""
    from fastapi import HTTPException

    from services import nota_debit_service as nds
    from services import supplier_advance_service as sas
    ids = [d["id"] for d in baru]
    nota = [{"id": d["ref_id"], "nominal": d["amount"]} for d in baru if d["kind"] == "purchase_return"]

    async def simpan() -> None:
        await nds.pastikan_cukup(nota, kecuali_cb=cb["id"])
        await db[COLL].update_one({"id": cb["id"], f"{_SAGA_LOCK}.token": token, "deductions.id": {"$nin": ids}}, {
            "$push": {"deductions": {"$each": baru}, "timeline": _tl("potongan", "Potongan ditambah saat bayar", actor.get("name", ""), " · ".join(
                f"{d['label']} {d['ref_number']} {_rp(d['amount'])}" for d in baru))}, "$inc": {"version": 1}, "$set": {"updated_at": now_iso()}})
    try:
        await nds.dengan_kunci([n["id"] for n in nota], actor.get("name", ""), simpan) if nota else await simpan()
        if any(d["kind"] == "supplier_advance" for d in baru) and not await sas.naikkan_versi(
                cb["entity_id"], cb["supplier_id"], _ledger(cb), int(versi_uang_muka or 0)):
            raise ContraBonConflict("Uang muka pemasok ini baru saja dipakai dokumen lain sejak dihitung. Muat ulang lalu ulangi. Tidak ada uang yang bergerak.")
    except (HTTPException, ContraBonError):
        await lepas_potongan_bayar(cb["id"], ids)
        raise
    await _hitung_ulang(cb["id"])


async def catat_pembulatan(cb_id: str, ditutup: List[Dict[str, Any]], actor: Dict[str, Any]) -> None:
    """PP-13 (PG-522) — sisa receh yang ditutup keputusan selisih ikut melunasi kontrabonnya."""
    cb = await db[COLL].find_one({"id": cb_id}, {"_id": 0}) or {}
    punya = {p["decision_id"] for p in cb.get("pembulatan") or []}
    baru = [p for p in ditutup if p["decision_id"] not in punya]
    if not cb or not baru:
        return
    cb.setdefault("pembulatan", []).extend(baru)
    for p in baru:
        for b in cb.get("bills") or []:
            if b["bill_id"] == p["bill_id"]:
                b["settled_amount"] = _round(_round(b.get("settled_amount")) + p["amount"])
    recompute(cb)
    if cb["totals"]["outstanding"] <= EPS and cb.get("status") != "paid":
        cb["status"], cb["paid_at"] = "paid", now_iso()
    cb.setdefault("timeline", []).append(_tl("selisih_ditutup", "Selisih receh diputus", actor.get("name", ""), ", ".join(p["decision_number"] for p in baru)))
    await _save(cb)


async def lepas_potongan_bayar(cb_id: str, ids: List[str]) -> None:
    """Pembayarannya tidak jadi: potongan yang baru dipilih dan belum diterapkan dicabut lagi (aman diulang)."""
    if ids and (await db[COLL].update_one({"id": cb_id}, {"$pull": {"deductions": {"id": {"$in": ids}, "applied_at": {"$in": ["", None]}}},
                                                          "$inc": {"version": 1}, "$set": {"updated_at": now_iso()}})).matched_count:
        await _hitung_ulang(cb_id)


async def _hitung_ulang(cb_id: str) -> None:
    for _ in range(3):
        kini = await db[COLL].find_one({"id": cb_id}, {"_id": 0})
        if not kini:
            return
        recompute(kini)
        if (await db[COLL].update_one({"id": cb_id, "version": kini.get("version")}, {"$set": {"totals": kini["totals"], "match_summary": kini["match_summary"]}})).matched_count:
            return


async def add_deduction(cb_id: str, payload: Dict[str, Any], actor: Dict[str, Any],
                        entity_ids: Optional[List[str]] = None, *, keputusan: Optional[tuple] = None) -> Dict[str, Any]:
    """Tambah potongan. G1-F (KB-01) — potongan nota retur memegang kunci NOTA RETURNYA selama pemeriksaan "belum
    dipakai" sampai kontrabon tersimpan: dua kontrabon yang memotong nota yang sama bersamaan → satu berhasil, sisanya
    409. Uang muka pemasok sudah dijaga kunci kolamnya sendiri."""
    ref_id = (payload.get("ref_id") or "").strip()
    spec = KIND_MAP.get((payload.get("kind") or "").strip()) or {}
    if not ref_id or spec.get("ref_type") != "purchase_return":
        return await _add_deduction(cb_id, payload, actor, entity_ids, keputusan)
    await _get(cb_id, entity_ids)   # kontrabon di luar jangkauan akun ditolak sebelum nota dikunci
    if not await db.purchase_returns.find_one({"id": ref_id}, {"_id": 0, "id": 1}):
        return await _add_deduction(cb_id, payload, actor, entity_ids)   # pesan "dokumen tidak tersedia"
    from services import atomic_claim as _saga
    nota = await _saga.claim("purchase_returns", ref_id, "contra_bon_deduction", actor=actor.get("name", ""))
    try:
        return await _add_deduction(cb_id, payload, actor, entity_ids)
    finally:
        await _saga.release("purchase_returns", ref_id, nota[_saga.LOCK]["token"])


async def _tolak_retur_sebelum_ditagih(ref_id: str) -> None:
    """P2-A — sebut sebabnya, supaya orang tidak mencari nota debit yang memang tidak boleh dipotong."""
    from services.vendor_bill_service import retur_sebelum_ditagih
    ret = await db.purchase_returns.find_one({"id": ref_id}, {"_id": 0, "id": 1, "po_id": 1, "ap_basis": 1, "number": 1, "po_number": 1})
    if ret and await retur_sebelum_ditagih([ret]):
        raise ContraBonError(
            f"Retur {ret.get('number', '')} terjadi sebelum tagihan {ret.get('po_number') or 'PO-nya'} dibuat, jadi jumlahnya sudah "
            "dikurangkan dari yang ditagih pemasok. Tidak perlu dipotong lagi di kontrabon.")


async def _add_deduction(cb_id: str, payload: Dict[str, Any], actor: Dict[str, Any],
                         entity_ids: Optional[List[str]] = None, keputusan: Optional[tuple] = None) -> Dict[str, Any]:
    """`keputusan` (G7-T, KB-13) = (keputusan selisih, baris riwayat) yang ikut di tulisan yang sama dengan potongannya."""
    cb = await _get(cb_id, entity_ids)
    if cb["status"] not in ("draft", "submitted", "disputed"):
        raise ContraBonConflict(
            f"Kontrabon berstatus '{STATUS_LABEL.get(cb['status'], cb['status'])}' tidak bisa "
            "ditambah potongan. Potongan hanya boleh sebelum verifikasi.")
    _tolak_bila_dibayar(cb)   # G6-A T4
    if potongan_sudah_diterapkan(cb):   # NB-1 — potongan sesudah pembayaran pertama tidak pernah diterapkan
        raise ContraBonConflict(PESAN_POTONGAN_UBAH)
    kind = (payload.get("kind") or "").strip()
    # Potongan klaim makloon SUDAH menempel di faktur (Fase D) → tolak, jangan dobel.
    # Diperiksa SEBELUM pencarian jenis supaya pesannya menjelaskan SEBABNYA, bukan
    # sekadar "jenis tidak dikenal".
    if kind in ("makloon_claim", "makloon_potong_bon"):
        raise ContraBonError(
            "Potongan klaim makloon sudah menempel di faktur jasanya (Fase D) sehingga tidak "
            "boleh dipotong lagi di kontrabon — nilainya sudah tampil sebagai informasi.")
    spec = KIND_MAP.get(kind)
    if not spec:
        valid = ", ".join(f"\u201c{d['label']}\u201d" for d in DEDUCTION_KINDS)
        raise ContraBonError(f"Jenis potongan tidak dikenal. Pilihan: {valid}.")
    if _ledger(cb) == "biaya" and kind in POTONGAN_BUKAN_BIAYA:
        raise ContraBonError(f"Potongan \u201c{spec['label']}\u201d tidak berlaku untuk kontrabon tagihan biaya "
                             "(pemasok non-produk). Yang bisa: denda keterlambatan dan potongan lain yang disepakati.")
    ref_id = (payload.get("ref_id") or "").strip()
    amount = payload.get("amount")
    note = payload.get("note", "")
    ref_number = ""
    reason_code = (payload.get("reason_code") or "").strip()
    if not reason_code:
        if spec.get("reason_required"):
            # Potongan bernominal bebas WAJIB berlabel: tanpa ini "potongan lain" jadi
            # pintu belakang untuk mengurangi tagihan tanpa jejak yang bisa dibaca auditor.
            await _reason_or_fail("", f"potongan \u201c{spec['label']}\u201d")
        reason_code = spec["default_reason"]
    # Label alasan diperiksa untuk SEMUA jenis potongan (juga yang berlabel otomatis) —
    # sekaligus memastikan taksonomi G-1 sudah terpasang di basis data.
    await _reason_or_fail(reason_code, "potongan")

    if spec["needs_ref"]:
        if not ref_id:
            raise ContraBonError(
                f"Potongan \u201c{spec['label']}\u201d wajib menunjuk dokumen sumbernya.")
        # Dokumen yang sama tidak boleh dipotong dua kali — TERMASUK di kontrabon ini
        # sendiri (celah yang ketemu saat POC pertama dijalankan: penjaga hanya melihat
        # kontrabon LAIN, sehingga satu nota debit bisa dipotong berulang di satu dokumen).
        mine = [d for d in (cb.get("deductions") or []) if d.get("ref_id") == ref_id]
        if mine:
            raise ContraBonError(
                f"Dokumen itu sudah menjadi potongan di kontrabon ini "
                f"({_rp(sum(_round(d.get('amount')) for d in mine))}) — satu nota/uang muka "
                "tidak boleh dipotong dua kali.")
        if kind == "supplier_advance":   # G5-B — versi kunci kolam dibaca SEBELUM menilai uang muka tersedia
            from services import supplier_advance_service as sas
            versi_kolam = await sas.versi_kolam(cb["entity_id"], cb["supplier_id"], _ledger(cb))
        avail = await available_credits(cb["supplier_id"], cb["entity_id"], exclude_cb_id=cb_id,
                                        ledger=_ledger(cb) if kind == "supplier_advance" else "")
        pool = {c["ref_id"]: c for c in avail["purchase_returns"] + avail["supplier_advances"]}
        src = pool.get(ref_id)
        if not src and kind == "purchase_return":
            await _tolak_retur_sebelum_ditagih(ref_id)
            # PP-13 — nota dijaga per NOMINAL seperti uang muka: sisanya boleh dipotong di dokumen lain, yang sudah habis disebut tempatnya.
            from services.nota_debit_service import di_mana, pakaian
            if di := (await pakaian([ref_id], kecuali_cb=cb_id)).get(ref_id):
                raise ContraBonError(f"Dokumen itu sudah dipakai sebagai potongan di {di_mana(di)}, jadi tidak ada sisa yang bisa dipotong lagi.")
        if not src:
            raise ContraBonError(
                "Dokumen potongan tidak tersedia untuk supplier/PT ini (mungkin sudah terpakai, "
                "belum disetujui, atau konsekuensinya bukan potong hutang).")
        if src["kind"] != kind:
            raise ContraBonError(
                f"Dokumen itu berjenis \u201c{KIND_MAP[src['kind']]['label']}\u201d, bukan "
                f"\u201c{spec['label']}\u201d.")
        ref_number = src["ref_number"]
        amount = _round(amount) if amount not in (None, "") else src["amount"]
        if amount > src["amount"] + EPS:
            raise ContraBonError(
                f"Potongan {_rp(amount)} melebihi sisa nilai dokumen {ref_number} "
                f"({_rp(src['amount'])}).")
    else:
        amount = _round(amount)

    amount = _round(amount)
    if amount <= EPS:
        raise ContraBonError("Nilai potongan harus lebih besar dari nol.")
    if kind == "match_variance":
        bill_id = (payload.get("bill_id") or "").strip()
        if not bill_id or bill_id not in {b["bill_id"] for b in cb.get("bills", [])}:
            raise ContraBonError(
                "Potongan selisih 3-way wajib menunjuk tagihan yang selisihnya dipotong.")

    recompute(cb)
    room = _round(cb["totals"]["bills_total"] - cb["totals"]["deductions_total"])
    if amount > room + EPS:
        raise ContraBonError(
            f"Total potongan {_rp(cb['totals']['deductions_total'] + amount)} melebihi nilai "
            f"tagihan {_rp(cb['totals']['bills_total'])} — nilai bersih kontrabon tidak boleh "
            "negatif. Sisa ruang potongan: " + _rp(room) + ".")

    ded = {
        "id": new_id("cbd"), "kind": kind, "label": spec["label"],
        "ref_type": spec["ref_type"], "ref_id": ref_id, "ref_number": ref_number,
        "bill_id": payload.get("bill_id", ""), "exception_key": payload.get("exception_key", ""),
        "amount": amount, "reason_code": reason_code, "note": note,
        "posts_gl": bool(spec["posts_gl"]), "gl_journal_id": "", "applied_at": "",
        "added_by": actor.get("name", ""), "added_at": now_iso(),
    }
    if keputusan:
        cb.setdefault("decisions", []).append(keputusan[0])
        cb.setdefault("timeline", []).append(keputusan[1])
    cb.setdefault("deductions", []).append(ded)
    cb.setdefault("timeline", []).append(_tl(
        "potongan", f"Potongan ditambah: {spec['label']}", actor.get("name", ""),
        f"{_rp(amount)}" + (f" · {ref_number}" if ref_number else "")))
    await _save(cb, tanpa_saga=True)   # G6-A T4
    if kind == "supplier_advance":
        # G5-B — potongan uang muka = pengurang kolam: tulisan bersyarat versi kunci kolam yang dibaca saat menilai. Kalah
        # (pemakaian lain di sela) → potongan dicabut lagi, 409; uang belum bergerak (potongan baru dijurnal saat bayar).
        if not await sas.naikkan_versi(cb["entity_id"], cb["supplier_id"], _ledger(cb), versi_kolam):
            await _cabut_potongan_kalah(cb["id"], ded["id"], actor)
            raise ContraBonConflict("Uang muka pemasok ini baru saja dipakai dokumen lain sejak dihitung. Muat ulang "
                                    "lalu pilih lagi.")
    if ref_id and spec["ref_type"] == "purchase_return":
        from services import doc_refs_service as refs
        await refs.safe_link(("contra_bon", cb["id"]), ("purchase_return", ref_id),
                             "related", note="potongan retur beli di kontrabon")
    return await decorate(cb)


async def _cabut_potongan_kalah(cb_id: str, ded_id: str, actor: Dict[str, Any]) -> None:
    """G5 perbaikan akhir (M6-2) — potongan uang muka yang KALAH kunci kolam dicabut dengan `$pull` terarah per id
    potongan + versi naik, TANPA syarat versi dokumen: kontrabon yang disimpan orang lain di sela tidak boleh membuat
    potongan tertinggal (dulu `_save` utuh bersyarat versi → `ContraBonConflict`, potongan tetap tersimpan, kolam
    terlampaui). Salinan basi penulis lain gagal di syarat versinya sendiri. Total dihitung ulang sesudahnya (upaya terbaik,
    bersyarat versi; penyimpanan berikut juga menghitung ulang)."""
    sesudah = await db[COLL].find_one_and_update(
        {"id": cb_id}, {"$pull": {"deductions": {"id": ded_id}}, "$inc": {"version": 1},
                        "$set": {"updated_at": now_iso()},
                        "$push": {"timeline": _tl("potongan", "Potongan uang muka dicabut", actor.get("name", ""),
                                                  "uang muka dipakai dokumen lain sejak dihitung")}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    for _ in range(3):
        if not sesudah:
            return
        recompute(sesudah)
        res = await db[COLL].update_one({"id": cb_id, "version": sesudah.get("version")},
                                        {"$set": {"totals": sesudah["totals"], "match_summary": sesudah.get("match_summary")}})
        if res.matched_count:
            return
        sesudah = await db[COLL].find_one({"id": cb_id}, {"_id": 0})


async def remove_deduction(cb_id: str, ded_id: str, actor: Dict[str, Any],
                           entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    cb = await _get(cb_id, entity_ids)
    if cb["status"] not in ("draft", "submitted", "disputed"):
        raise ContraBonConflict("Potongan hanya bisa dihapus sebelum kontrabon diverifikasi.")
    _tolak_bila_dibayar(cb)   # G6-A T4
    if potongan_sudah_diterapkan(cb):   # NB-1
        raise ContraBonConflict(PESAN_POTONGAN_UBAH)
    keep = [d for d in (cb.get("deductions") or []) if d.get("id") != ded_id]
    if len(keep) == len(cb.get("deductions") or []):
        raise ContraBonError("Potongan tidak ditemukan.")
    gone = next(d for d in cb["deductions"] if d.get("id") == ded_id)
    if gone.get("applied_at"):
        raise ContraBonError("Potongan sudah diterapkan ke pembukuan — tidak bisa dihapus.")
    if cb.get("approved_net") is not None and actor.get("id"):   # PP-13 — pernah disetujui: yang menaikkan nilainya tidak menyetujuinya sendiri
        cb["pengubah_sesudah_setuju"] = sorted({*(cb.get("pengubah_sesudah_setuju") or []), actor["id"]})
    cb["deductions"] = keep
    cb.setdefault("timeline", []).append(_tl(
        "potongan_hapus", f"Potongan dihapus: {gone.get('label', '')}", actor.get("name", ""),
        _rp(gone.get("amount"))))
    await _save(cb, tanpa_saga=True)   # G6-A T4
    return await decorate(cb)


async def decide(cb_id: str, payload: Dict[str, Any], actor: Dict[str, Any],
                 entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Keputusan BERLABEL atas satu pengecualian 3-way (INV-CB-03)."""
    cb = await _get(cb_id, entity_ids)
    if cb["status"] not in ("draft", "submitted", "disputed"):
        raise ContraBonConflict("Keputusan selisih hanya bisa diambil sebelum verifikasi.")
    key = (payload.get("exception_key") or "").strip()
    action = (payload.get("action") or "").strip()
    if action not in {a["action"] for a in EXCEPTION_ACTIONS}:
        valid = ", ".join(f"\u201c{a['label']}\u201d" for a in EXCEPTION_ACTIONS)
        raise ContraBonError(f"Tindakan tidak dikenal. Pilihan: {valid}.")
    exc = None
    for b in cb.get("bills", []):
        for e in ((b.get("match") or {}).get("exceptions") or []):
            if e.get("key") == key:
                exc = e
                break
    if not exc:
        raise ContraBonError("Pengecualian 3-way tidak ditemukan (mungkin sudah hilang setelah "
                            "toleransi diubah). Muat ulang kontrabonnya.")
    already = {d.get("exception_key") for d in (cb.get("decisions") or [])}
    if key in already:
        raise ContraBonError("Selisih ini sudah diputus. Hapus keputusannya dulu bila ingin ganti.")
    reason = await _reason_or_fail(payload.get("reason_code", ""), "keputusan selisih")
    amount = _round(payload.get("amount")) if payload.get("amount") not in (None, "") \
        else _round(exc.get("amount"))

    putusan = {
        "at": now_iso(), "by": actor.get("name", ""), "by_id": actor.get("id", ""),
        "exception_key": key, "bill_id": exc.get("bill_id", ""),
        "action": action, "reason_code": reason["code"], "reason_label": reason.get("label", ""),
        "amount": amount, "note": payload.get("note", ""),
        "exception_detail": exc.get("detail", ""),
    }
    label = next(a["label"] for a in EXCEPTION_ACTIONS if a["action"] == action)
    riwayat = _tl("keputusan", f"Selisih diputus: {label}", actor.get("name", ""),
                  f"{exc.get('detail', '')} · alasan: {reason.get('label', '')}")
    if action == "deduct":
        # G7-T (KB-13) — "Potong" tersimpan bersama potongannya: potongan ditolak = selisihnya belum diputus.
        return await add_deduction(cb["id"], {
            "kind": "match_variance", "bill_id": exc.get("bill_id", ""),
            "exception_key": key, "amount": amount, "reason_code": reason["code"],
            "note": payload.get("note") or exc.get("detail", ""),
        }, actor, entity_ids, keputusan=(putusan, riwayat))
    cb.setdefault("decisions", []).append(putusan)
    cb.setdefault("timeline", []).append(riwayat)
    await _save(cb)
    if action == "dispute":
        return await dispute(cb["id"], {"reason_code": reason["code"],
                                        "note": payload.get("note") or exc.get("detail", "")},
                             actor, entity_ids)
    return await decorate(cb)


async def submit(cb_id: str, actor: Dict[str, Any],
                 entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    cb = await _get(cb_id, entity_ids)
    if cb["status"] not in ("draft", "disputed"):
        raise ContraBonConflict(
            f"Kontrabon berstatus '{STATUS_LABEL.get(cb['status'], cb['status'])}' tidak bisa "
            "diajukan lagi.")
    if not cb.get("bills"):
        raise ContraBonError("Kontrabon tanpa tagihan tidak bisa diajukan.")
    await _tolak_bila_sisa_berubah(cb)
    cb["status"] = "submitted"
    cb["submitted_at"] = now_iso()
    cb["submitted_by"] = actor.get("name", "")
    cb.setdefault("timeline", []).append(_tl("diajukan", "Diajukan untuk verifikasi",
                                             actor.get("name", "")))
    await _save(cb)
    return await decorate(cb)


async def verify(cb_id: str, actor: Dict[str, Any],
                 entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Jalankan ulang 3-way match; selisih di luar toleransi wajib sudah diputus."""
    cb = await _get(cb_id, entity_ids)
    if cb["status"] != "submitted":
        raise ContraBonConflict(
            f"Verifikasi hanya untuk kontrabon berstatus 'Diajukan' (sekarang: "
            f"{STATUS_LABEL.get(cb['status'], cb['status'])}).")
    await _tolak_bila_sisa_berubah(cb)
    pol = await policy(cb.get("entity_id", ""))
    for b in cb.get("bills", []):
        bill = await db.vendor_bills.find_one({"id": b["bill_id"]}, {"_id": 0})
        if not bill:
            raise ContraBonError(f"Tagihan {b.get('bill_number')} sudah tidak ada.")
        if bill.get("status") not in ("posted", "paid"):
            raise ContraBonError(
                f"Tagihan {b.get('bill_number')} berubah status menjadi "
                f"'{bill.get('status')}' — keluarkan dari kontrabon lalu ulangi.")
        b["match"] = await _bill_match(bill, pol)
        b["claim_deduction_info"] = _round(bill.get("claim_deduction"))
    recompute(cb)
    pending = cb["match_summary"]["pending_count"]
    if pending and pol["require_reason"]:
        keys = cb["match_summary"]["pending_keys"]
        details = []
        for b in cb.get("bills", []):
            for e in ((b.get("match") or {}).get("exceptions") or []):
                if e.get("key") in keys:
                    details.append(f"{e.get('bill_number')}, {kalimat_selisih(e)}")
        raise ContraBonError(
            f"Masih ada {pending} selisih 3-way di luar toleransi yang belum diputus. "
            "Setiap selisih wajib diputus berlabel (terima / potong / sengketakan) sebelum "
            "kontrabon bisa diverifikasi. Rinciannya: " + " | ".join(details[:5]))
    cb["status"] = "verified"
    cb["verified_at"] = now_iso()
    cb["verified_by"] = actor.get("name", "")
    cb["verified_by_id"] = actor.get("id", "")
    cb.setdefault("timeline", []).append(_tl(
        "diverifikasi", "3-way match diverifikasi", actor.get("name", ""),
        f"{cb['match_summary']['exceptions_count']} selisih · "
        f"toleransi {qty_num_id(pol['qty_tolerance_percent'])}% / {_rp(pol['value_tolerance_rupiah'])}"))
    await _save(cb)
    return await decorate(cb, pol)


async def approve(cb_id: str, actor: Dict[str, Any],
                  entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    cb = await _get(cb_id, entity_ids)
    if cb["status"] != "verified":
        raise ContraBonConflict(
            f"Persetujuan hanya untuk kontrabon 'Terverifikasi' (sekarang: "
            f"{STATUS_LABEL.get(cb['status'], cb['status'])}).")
    await _tolak_bila_sisa_berubah(cb)
    pol = await policy(cb.get("entity_id", ""))
    recompute(cb)
    net = cb["totals"]["net_payable"]
    # KP-T4 — siapa yang boleh menyetujui dibaca dari Aturan Persetujuan (jenis `contra_bon_approve`, nilai bersih
    # terutang); dulu peringkat peran `contra_bon.approval_role|high_value_approval_role` di sekitar ambang.
    from services import approval_policy_service as _aps
    res = await _aps.can_decide("contra_bon_approve", cb.get("entity_id") or None, float(net or 0), actor,
                                check_permission=False)
    if not res["allowed"]:
        raise ContraBonError(res["message"])
    # KF-T6 — pembuat ≠ penyetuju dari `kontrol.kontrabon.*` (satu pembantu, 403). PP-13 — yang menaikkan nilainya sesudah disetujui juga
    # tidak menyetujui kenaikannya sendiri.
    from fastapi import HTTPException

    from services import dual_control as _dc
    penaik = [x for x in _penaik_nilai(cb, net) if x]
    try:
        await _dc.tolak_bila_pelaku_sama("kontrabon", cb, actor, cb.get("entity_id", ""), nominal=float(net or 0),
                                         pengaju=[x for x in (cb.get("created_by_id"), *penaik) if x])
    except HTTPException as exc:
        if actor.get("id") in penaik and actor.get("id") != cb.get("created_by_id"):
            raise HTTPException(status_code=403, detail=_dc.pesan_tolak("kontrabon", PESAN_PENAIK)) from exc
        raise
    cb["status"] = "approved"
    cb["approved_at"] = now_iso()
    cb["approved_by"] = actor.get("name", "")
    cb["approved_by_id"] = actor.get("id", "")
    cb["approved_role"] = actor.get("role", "")
    cb["approved_net"], cb["naik_sesudah_disetujui"], cb["pengubah_sesudah_setuju"] = net, None, []   # PP-13 — batas uang yang boleh keluar
    cb.setdefault("timeline", []).append(_tl(
        "disetujui", "Kontrabon disetujui", actor.get("name", ""),
        f"{_rp(net)} · peran {actor.get('role')}"))
    await _save(cb, tanpa_saga=True)
    return await decorate(cb, pol)


async def schedule(cb_id: str, payload: Dict[str, Any], actor: Dict[str, Any],
                   entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    cb = await _get(cb_id, entity_ids)
    if cb["status"] not in ("approved", "scheduled_payment"):
        raise ContraBonConflict("Penjadwalan pembayaran hanya untuk kontrabon yang sudah disetujui.")
    when = (payload.get("planned_payment_date") or "").strip()
    if not when:
        raise ContraBonError("Tanggal rencana pembayaran wajib diisi.")
    from services import payment_method_service as _pms   # PM-T1 — cara bayar dari daftar induk (arah keluar)
    try:
        method = (await _pms.wajib(cb.get("entity_id") or "", payload.get("method") or "transfer", arah="keluar"))["code"]
    except _pms.CaraBayarError as exc:
        raise ContraBonError(str(exc)) from exc
    cb["schedule"] = {
        "planned_payment_date": when,
        "method": method,
        "bank_account_id": payload.get("bank_account_id", ""),
        "notes": payload.get("notes", ""),
    }
    cb["status"] = "scheduled_payment"
    cb.setdefault("timeline", []).append(_tl(
        "dijadwalkan", "Pembayaran dijadwalkan", actor.get("name", ""),
        f"{when} · {method}"))
    await _save(cb, tanpa_saga=True)
    return await decorate(cb)


async def dispute(cb_id: str, payload: Dict[str, Any], actor: Dict[str, Any],
                  entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    cb = await _get(cb_id, entity_ids)
    if cb["status"] not in ("submitted", "verified", "approved", "scheduled_payment"):
        raise ContraBonConflict("Hanya kontrabon berjalan yang bisa disengketakan.")
    _tolak_bila_dibayar(cb)   # G6-A T4
    if _round(cb.get("totals", {}).get("paid_total")) > EPS:
        raise ContraBonError("Kontrabon yang sudah ada pembayaran tidak bisa disengketakan — "
                             "buat kasus keuangan bila uangnya perlu dikoreksi.")
    if potongan_sudah_diterapkan(cb):   # NB-1 — pembayaran dibatalkan: `paid_total` 0, potongan tetap diterapkan
        raise ContraBonConflict(PESAN_POTONGAN_SENGKETA)
    reason = await _reason_or_fail(payload.get("reason_code", ""), "sengketa")
    if cb["status"] in ("approved", "scheduled_payment"):
        cb["approved_net"] = nilai_disetujui(cb)
    cb["status"] = "disputed"
    cb["disputed_at"] = now_iso()
    cb["dispute_reason_code"] = reason["code"]
    cb["dispute_note"] = payload.get("note", "")
    cb.setdefault("timeline", []).append(_tl(
        "sengketa", "Kontrabon disengketakan", actor.get("name", ""),
        f"{reason.get('label', '')} · {payload.get('note', '')}"))
    await _save(cb, tanpa_saga=True)   # G6-A T4
    return await decorate(cb)


async def cancel(cb_id: str, payload: Dict[str, Any], actor: Dict[str, Any],
                 entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    cb = await _get(cb_id, entity_ids)
    _tolak_bila_dibayar(cb)   # G6-A T4
    if _round(cb.get("totals", {}).get("paid_total")) > EPS:
        raise ContraBonError("Kontrabon yang sudah dibayar tidak bisa dibatalkan.")
    if potongan_sudah_diterapkan(cb):   # NB-1 — batal kontrabon membebaskan nota/uang muka yang SUDAH dipakai
        raise ContraBonConflict(PESAN_POTONGAN_BATAL)
    if cb["status"] not in ("draft", "submitted", "verified", "disputed"):
        raise ContraBonConflict(
            f"Kontrabon berstatus '{STATUS_LABEL.get(cb['status'], cb['status'])}' tidak bisa "
            "dibatalkan.")
    cb["status"] = "cancelled"
    cb["cancelled_at"] = now_iso()
    cb["cancel_note"] = payload.get("note", "")
    cb.setdefault("timeline", []).append(_tl("dibatalkan", "Kontrabon dibatalkan",
                                             actor.get("name", ""), payload.get("note", "")))
    await _save(cb, tanpa_saga=True)   # G6-A T4
    return await decorate(cb)


# ═════════════════════════════════════════════════════════════════════════════
#  PEMBAYARAN (satu kas keluar untuk banyak faktur + potongan non-kas)
# ═════════════════════════════════════════════════════════════════════════════
async def pay(cb_id: str, payload: Dict[str, Any], actor: Dict[str, Any],
              entity_ids: Optional[List[str]] = None, idempotency_key: str = "") -> Dict[str, Any]:
    """PK-05 — pemanggil tipis: seluruh alur bayar (periksa → niat → faktur → kas → dokumen → jurnal) ada di
    `ap_payment_service.pay_payable`. Bentuk jawaban lama dipertahankan (+ `payment_intent`, `warning`).
    Galat `ApPaymentError` diteruskan ke router (400/409)."""
    cb = await _get(cb_id, entity_ids)       # pagar PT sebelum apa pun
    if _ledger(cb) == "biaya":
        # G4-C (M25 a) — kontrabon Hutang Biaya dibayar pemegang izin bayar tagihan biaya (di samping `contra_bon.pay`).
        from dependencies import has_permission
        if not await has_permission(actor, "expense_bill", "pay"):
            from fastapi import HTTPException
            raise HTTPException(status_code=403, detail=("Anda belum punya akses untuk membayar tagihan biaya. Minta "
                                                         "Admin menambahkan akses 'Pemasok Non-produk & Tagihan Biaya'."))
    # PK-38 (IA-12, K-17) — PERIKSA: bila `kontrol.bayar_hutang.*` menuntut orang kedua (bawaan satu orang), penyetuju
    # kontrabon tidak boleh membayarnya sendiri (403, teks KF-T6). Sebelum niat/kas/jurnal apa pun.
    from services import dual_control as _dc
    if not cb.get(_SAGA_LOCK) and kembali_menunggu(cb, "Potongannya berkurang", {}):   # PP-13 — jaring: nilainya naik tanpa lewat `tarik_potongan`
        await _save(cb, tanpa_saga=True)
        raise ContraBonConflict(PESAN_SETUJU_LAGI.format(nomor=cb.get("number") or "", baru=_rp(cb["totals"]["net_payable"]),
                                                         lama=_rp(cb["approved_net"])))
    _ent, _tot = cb.get("entity_id", ""), recompute(dict(cb))["totals"]
    _nominal = _round(_tot["paid_total"]) + (float(payload.get("amount") or 0) or float(_tot["outstanding"] or 0))   # PP-13 — cicilannya dijumlah
    if await _dc.butuh_orang_kedua("bayar_hutang", _ent, _nominal):
        await _dc.tolak_bila_pelaku_sama("bayar_hutang", cb, actor, _ent, nominal=_nominal,
                                         pengaju=[cb.get("approved_by_id") or cb.get("approved_by")])
    from services import ap_payment_service as aps
    res = await aps.pay_payable(
        kind="contra_bon", target_id=cb_id, actor=actor, amount=payload.get("amount"), potongan_uang_muka=payload.get("potongan_uang_muka"),
        potongan_nota_debit=payload.get("potongan_nota_debit"), alasan_potongan=payload.get("alasan_potongan") or "",
        paid_at=payload.get("paid_at") or "", bank_account_id=payload.get("bank_account_id") or "",
        method=payload.get("method") or "transfer", notes=payload.get("notes") or "",
        idempotency_key=idempotency_key, bank_line_id=payload.get("bank_line_id") or "")
    intent = res["intent"]
    if not res["replayed"]:
        await aps.putuskan_selisih(res, actor)
    out = await decorate(await _get(cb_id))
    alloc = [{"bill_id": a["bill_id"], "bill_number": a["bill_number"], "amount": a["amount"],
              "source": a["source"]} for a in intent.get("allocations", [])]
    out["payment_result"] = {
        "cash_transaction": res["cash_transaction"], "advance_cash": res["advance_cash"],
        "cash_allocations": [a for a in alloc if a["source"] == "cash"],
        "deduction_allocations": [a for a in alloc if a["source"] == "deduction"],
        "deductions_applied": _round(intent.get("deduction_total")),
    }
    out["payment_intent"] = aps.intent_summary(intent)
    out["warning"] = res["warning"]
    return out


async def pay_from_bank_line(cb_id: str, line_id: str, actor: Dict[str, Any],
                             entity_ids: Optional[List[str]] = None,
                             payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """FASE G-8 ↔ G-7 — bayar kontrabon LANGSUNG dari baris mutasi bank keluar.

    Alurnya sengaja dibalik dari kebiasaan: petugas melihat uang keluar di rekening,
    lalu menunjuk kontrabon mana yang dilunasinya. Sistem membuat transaksi kasnya,
    membayar kontrabon, lalu **menautkan** barisnya (rekonsiliasi langsung beres).

    Tinjauan akhir G3 (U-I2) — kunci baris diperiksa dan DIKLAIM sebelum uang bergerak
    (`bank_recon_service.klaim_bayar_dari_mutasi`: baris diabaikan / tertahan "catat dari mutasi" / sedang dipegang
    proses lain → ditolak tanpa tulisan). Dulu kontrabon dibayar dulu, baru tautannya ditolak → dua kas untuk satu
    mutasi dan pembayar menerima galat. Tautan yang gagal SESUDAH bayar tidak dilempar: jawaban membawa
    `bank_line_error` + `warning` yang menyebut pembayaran sudah tercatat (router tetap mencatat audit).
    """
    from services import bank_recon_service as bank
    payload = dict(payload or {})
    ln = await db.bank_statement_lines.find_one({"id": line_id}, {"_id": 0})
    if not ln:
        raise ContraBonError("Baris mutasi bank tidak ditemukan.")
    if entity_ids is not None:
        ent = ln.get("entity_id") or ""
        if ent and ent != "all" and ent not in entity_ids:
            from fastapi import HTTPException
            raise HTTPException(status_code=403, detail="Mutasi bank milik entitas (PT) lain.")
    await _get(cb_id, entity_ids)   # kontrabon ada & dalam cakupan sebelum baris diklaim
    try:
        ln, op = await bank.klaim_bayar_dari_mutasi(line_id, entity_ids, untuk="kontrabon")
    except bank.HoldingConflict as exc:
        raise ContraBonConflict(str(exc)) from exc
    except ValueError as exc:
        raise ContraBonError(str(exc)) from exc
    acc = await db.bank_accounts.find_one({"id": ln.get("bank_account_id")}, {"_id": 0}) or {}
    try:
        res = await pay(cb_id, {
            "amount": _round(ln.get("amount")),
            "method": payload.get("method") or "transfer",
            "cash_type": acc.get("cash_type") or "kas_besar",
            "bank_account_id": ln.get("bank_account_id", ""),
            "paid_at": ln.get("stmt_date") or now_iso(),
            "bank_line_id": line_id, **{k: payload.get(k) for k in ("potongan_uang_muka", "potongan_nota_debit", "alasan_potongan")},
            "notes": payload.get("notes") or f"Dari mutasi bank {ln.get('description', '')[:60]}",
        }, actor, entity_ids)
    except BaseException:
        await bank.lepas_klaim_bayar(line_id, op)
        raise
    txn = (res.get("payment_result") or {}).get("cash_transaction") or {}
    if not txn.get("id"):
        await bank.lepas_klaim_bayar(line_id, op)
        res.update({"bank_line": None, "bank_line_error": "Pembayaran sudah tercatat tanpa kas (seluruhnya potongan), "
                                                          "jadi mutasi bank tidak ditautkan."})
        return res
    lebih = (res.get("payment_result") or {}).get("advance_cash") or {}
    res.update(await bank.tautkan_bayar_dari_mutasi(line_id, txn["id"], actor.get("name", ""), op, entity_ids,
                                                    dokumen=f"kontrabon {res.get('number') or ''}".strip(), kas_lain=[lebih] if lebih.get("id") else []))
    if res["bank_line_error"]:
        res["warning"] = " ".join(x for x in (res.get("warning") or "", res["bank_line_error"]) if x)
    return res


def _status_bisa_dibayar(cb: Dict[str, Any]) -> str:
    """Status kontrabon sebelum lunas untuk pembayaran lama tanpa `status_sebelum`: dijadwalkan bila ada jadwal bayar,
    disetujui bila pernah disetujui, selain itu terverifikasi."""
    if (cb.get("schedule") or {}).get("planned_payment_date"):
        return "scheduled_payment"
    return "approved" if cb.get("approved_at") or cb.get("approved_by") else "verified"


async def _periksa_pembalik_kas(txn: Dict[str, Any], entity_id: str, tgl: str) -> None:
    """PERIKSA tanpa tulisan: periode tanggal pembalik + baris pembalik jurnal kas (Dr↔Cr) lolos `preflight_entry`.
    G6-A putaran perbaikan 1 — pemeriksaannya dipakai bersama pintu batal bayar per tagihan (`kas_void_klaim`)."""
    from services import kas_void_klaim as kvk
    try:
        await kvk.periksa_pembalik(txn, entity_id, tgl)
    except kvk.KasTidakDibatalkan as exc:
        raise ContraBonConflict(str(exc)) from exc


PESAN_SETUJU_LAGI = ("Nilai bersih kontrabon {nomor} sekarang {baru}, lebih besar dari yang disetujui ({lama}). Kontrabonnya kembali menunggu persetujuan; "
                     "bayar sesudah disetujui lagi.")
PESAN_PENAIK = "Anda yang menaikkan nilainya dengan melepas potongannya"
PESAN_TARIK = "Alasan menarik potongan wajib diisi (minimal 5 huruf)."


async def akibat_tarik(cb: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, str]:
    """PP-13 — untuk tiap potongan yang bisa ditarik: kalimat akibatnya sebelum tombolnya ditekan, "" bila tidak perlu disetujui lagi. Siapa yang
    boleh menyetujui dibaca dari Aturan Persetujuan dan aturan orang kedua yang sama dengan `approve`."""
    from services import approval_policy_service as _aps
    from services import dual_control as _dc
    kini, out = recompute(dict(cb)), {}
    for d in cb.get("deductions") or []:
        if not (d.get("applied_at") or (potongan_sudah_diterapkan(cb) and not d.get("sesudah_bayar"))):
            continue
        baru = _round(kini["totals"]["net_payable"] + _round(d.get("amount")))
        if cb.get("status") not in ("approved", "scheduled_payment", "paid", "verified") or baru <= nilai_disetujui(cb) + EPS:
            out[d["id"]] = ""
            continue
        siapa = await _aps.who_can_decide("contra_bon_approve", cb.get("entity_id") or None, baru)
        dc = await _dc.periksa("kontrabon", cb, actor, cb.get("entity_id", ""), nominal=baru, pengaju=[actor.get("id") or actor.get("name")])
        out[d["id"]] = (f"Bila ditarik, nilai bersihnya menjadi {_rp(baru)} dan sisanya baru bisa dibayar sesudah kontrabon ini disetujui lagi oleh "
                        f"{' atau '.join(siapa) or 'pemegang akses menyetujui kontrabon'}" + (", selain Anda dan pembuatnya." if dc["ditolak"] else "."))
    return out


async def tarik_potongan(cb_id: str, ded_id: str, payload: Dict[str, Any], actor: Dict[str, Any],
                         entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """PP-13 (PG-521, PG-816) — tarik SATU potongan yang sudah diterapkan: salah potong, atau pemasok menolak returnya sesudah nota debitnya
    dipakai. Pembayaran yang nyata tidak perlu dibatalkan.

    PERIKSA tanpa tulisan (izin bayar, alasan, potongan, bulan jurnal pembaliknya, uang muka dari kelebihan pelunasannya) → KLAIM kontrabon
    (kunci yang sama dengan bayar) → uang muka dari kelebihan itu ditahan (`uang_muka_mundur`; sudah dipakai = ditolak) → jurnal potongannya
    dibalik lewat pintu tahan-gagal (nota debit tidak berjurnal) → sisa tiap tagihan yang dilunasinya terbuka lagi → potongannya pindah ke
    `deductions_ditarik`, kontrabonnya bersisa lagi, dan sumbernya tersedia lagi. Nilai bersihnya melebihi yang disetujui → kembali menunggu
    persetujuan (`kembali_menunggu`). Semua potongan ditarik dan tidak ada pembayaran yang berlaku → tahap potongannya dibuka lagi: boleh
    diganti, disengketakan, atau dibatalkan. Mati di tengah diteruskan penyapu."""
    from services import atomic_claim as _saga
    from services import gl_service as gl
    from services import niat
    cb = await _get(cb_id, entity_ids)
    if _ledger(cb) == "biaya":
        from services import vendor_kind as _vk
        await _vk.periksa_izin_kontrabon(actor, cb, "pay")
    alasan, nama = str(payload.get("note") or "").strip(), actor.get("name", "")
    if len(alasan) < 5:
        raise ContraBonError(PESAN_TARIK)
    ded = next((d for d in cb.get("deductions") or [] if d.get("id") == ded_id), None)
    if not ded:
        raise ContraBonConflict("Potongan ini tidak ditemukan atau sudah ditarik. Muat ulang.")
    if not (ded.get("applied_at") or (potongan_sudah_diterapkan(cb) and not ded.get("sesudah_bayar"))):
        raise ContraBonConflict("Potongan ini belum diterapkan. Hapus saja dari kontrabonnya.")
    src = f"{cb_id}:{ded_id}"
    je = await db.journal_entries.find_one({"source_type": "contra_bon_deduction", "source_id": src, "status": {"$ne": "void"}}, {"_id": 0})
    tgl = gl.tanggal_pembalik_tagihan(je) if je else now_iso()
    from services.nota_debit_service import periksa_bulan_tarik
    await periksa_bulan_tarik(cb.get("entity_id") or "", tgl, ded.get("kind") == "supplier_advance")
    from services import uang_muka_mundur as umm
    await umm.periksa(_jumlah_turun((await _rencana_tarik(cb, ded))[1]), pemilik=ded_id)
    klaim = await _saga.claim(COLL, cb_id, "contra_bon_potongan_tarik", actor=nama, precondition={"deductions.id": ded_id},
                              niat={"ded_id": ded_id, "alasan": alasan, "pelaku": niat.pelaku(actor)})
    token = klaim[_saga.LOCK]["token"]

    async def balik_jurnal() -> None:
        if je:
            await gl.post_durable(COLL, cb_id, lambda: gl.reverse_document("contra_bon_deduction", src, reason=f"potongan kontrabon ditarik: {alasan}"[:200],
                                                                           actor_name=nama, date=tgl),
                                  source_type="contra_bon_deduction_reversal", source_id=src, field="tarik_gl_status", raise_on_fail=True)
    turun, ikut = await _buka_tagihan(cb, ded, alasan, actor, balik_jurnal, lambda: _saga.release(COLL, cb_id, token))
    cur = await db[COLL].find_one({"id": cb_id}, {"_id": 0}) or cb
    for b in cur.get("bills") or []:
        if b.get("bill_id") in turun:
            b["settled_amount"] = _round(max(_round(b.get("settled_amount")) - turun[b["bill_id"]], 0.0))
    cur["deductions"] = [d for d in cur.get("deductions") or [] if d.get("id") != ded_id]
    cur.setdefault("deductions_ditarik", []).append({**ded, "ditarik_at": now_iso(), "ditarik_by": nama, "ditarik_alasan": alasan})
    recompute(cur)
    if cur.get("status") == "paid" and cur["totals"]["outstanding"] > EPS:
        cur["status"] = next((p.get("status_sebelum") for p in reversed(cur.get("payments") or []) if p.get("status_sebelum")), "") or _status_bisa_dibayar(cur)
    berjalan = any(not p.get("voided") for p in cur.get("payments") or []) or bool(cur["deductions"])
    cur.setdefault("timeline", []).append(_tl("potongan_ditarik", f"Potongan ditarik: {ded.get('label', '')}", nama,
                                              f"{_rp(ded.get('amount'))}" + (f" · {ded['ref_number']}" if ded.get("ref_number") else "") + f" · {alasan}{ikut}"))
    kembali_menunggu(cur, " ".join(x for x in (ded.get("label") or "Potongan", ded.get("ref_number"), "ditarik") if x), actor)
    fields = {k: cur[k] for k in ("bills", "deductions", "deductions_ditarik", "totals", "match_summary", "status", "timeline", "approved_net",
                                  "naik_sesudah_disetujui") if k in cur}
    fields.update({K_POTONGAN_DITERAPKAN: berjalan, "updated_at": now_iso()})
    hasil = await db[COLL].update_one({"id": cb_id, f"{_saga.LOCK}.token": token}, {"$set": fields, "$inc": {"version": 1},
                                                                                    **({"$unset": {"paid_at": ""}} if cur["status"] != "paid" else {})})
    if not hasil.matched_count:
        raise ContraBonConflict("Kunci kontrabon ini dilepas di tengah penarikan. Muat ulang lalu ulangi.")
    await _sesudah_tarik(cb, ded)
    await _saga.release(COLL, cb_id, token)
    return await decorate(await _get(cb_id))


async def _rencana_tarik(cb: Dict[str, Any], ded: Dict[str, Any]) -> tuple:
    """Pelunasan non-kas milik potongan `ded` → (yang sudah dibuka proses yang mati di tengah `{tagihan: turun}`, yang belum
    `[(tagihan, pelunasan, nominal)]`). Kontrabon lama menggabungkan semua potongannya dalam satu pelunasan: diambil sebesar potongan ini."""
    ids = [r.get("bill_id") for r in cb.get("bills") or []]
    bills = {b["id"]: b async for b in db.vendor_bills.find({"id": {"$in": ids}}, {"_id": 0})}
    milik = [(bills[i], p) for i in reversed(ids) if i in bills for p in bills[i].get("payments") or []
             if p.get("contra_bon_id") == cb["id"] and p.get("method") == "kontrabon:deduction"]
    sudah: Dict[str, float] = {}
    for b, p in milik:
        if p.get("voided") and p.get("deduction_id") == ded["id"]:
            sudah[b["id"]] = _round(sudah.get(b["id"], 0.0) + _round(p.get("amount")))
    sisa, belum = _round(_round(ded.get("amount")) - sum(sudah.values())), []
    for b, p in sorted((x for x in milik if not x[1].get("voided") and x[1].get("deduction_id") in (ded["id"], None, "")),
                       key=lambda x: x[1].get("deduction_id") != ded["id"]):
        n = _round(min(_round(p.get("amount")), sisa))
        if n > EPS:
            belum.append((b, p, n))
            sisa = _round(sisa - n)
    return sudah, belum


async def _buka_tagihan(cb: Dict[str, Any], ded: Dict[str, Any], alasan: str, actor: Dict[str, Any], balik_jurnal: Any, lepas_kunci: Any) -> tuple:
    """Uang muka dari kelebihan pelunasannya ditahan (`uang_muka_mundur`) → jurnal potongannya dibalik (`balik_jurnal`) → pelunasan non-kas
    potongan `ded` di tiap tagihannya dibatalkan lewat pintu batal bayar (`bill_payment_void_service.jalankan`). Ditolak atau gagal di dua
    langkah pertama = belum ada yang berubah: kuncinya dilepas. → ({tagihan: turun}, potongan kalimat linimasa)."""
    from services import ap_payment_service as aps
    from services import bill_payment_void_service as bpv
    from services import uang_muka_mundur as umm
    turun, belum = await _rencana_tarik(cb, ded)
    try:
        mundur = await umm.tahan(_jumlah_turun(belum), pemilik=ded["id"], alasan=alasan, oleh=actor.get("name", ""))
    except Exception:
        await lepas_kunci()
        raise
    try:
        await balik_jurnal()
    except Exception as exc:  # noqa: BLE001 — belum ada yang berubah selain penanda gagalnya
        await umm.lepas(mundur)
        await lepas_kunci()
        raise ContraBonConflict(f"Jurnal pembalik potongannya gagal terbit: {str(exc)[:200]}. Tidak ada yang berubah; coba lagi.") from exc
    ikut = await umm.tuntaskan(mundur, alasan=alasan, oleh=actor.get("name", ""))
    for bill, pay, n in belum:
        kini = await db.vendor_bills.find_one({"id": bill["id"]}, {"_id": 0}) or bill
        if pay.get("deduction_id") != ded["id"]:
            pay = await aps.pisahkan_potongan(kini, pay, ded["id"], n)
        await bpv.jalankan(kini, {"jenis": "kontrabon", "pay": pay, "ikut": f" · {ded.get('label', '')} · {cb.get('number', '')}{ikut}"}, alasan, actor)
        turun[bill["id"]] = _round(turun.get(bill["id"], 0.0) + n)
    return turun, ikut


def _jumlah_turun(belum: List[tuple]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for bill, _p, n in belum:
        out[bill["id"]] = _round(out.get(bill["id"], 0.0) + n)
    return out


async def _sesudah_tarik(cb: Dict[str, Any], ded: Dict[str, Any]) -> None:
    """Uang mukanya kembali ke kolam (versi kunci naik, supaya penilai yang berjalan membaca ulang) dan ringkasan PO dihitung ulang; aman diulang."""
    from services import supplier_advance_service as sas
    from services.vendor_bill_service import sync_po_billing
    if ded.get("kind") == "supplier_advance":
        for _ in range(5):
            versi = await sas.versi_kolam(cb["entity_id"], cb["supplier_id"], _ledger(cb))
            if await sas.naikkan_versi(cb["entity_id"], cb["supplier_id"], _ledger(cb), versi):
                break
    ids = [b.get("bill_id") for b in cb.get("bills") or []]
    for pid in {p async for b in db.vendor_bills.find({"id": {"$in": ids}}, {"_id": 0, "po_id": 1, "po_ids": 1}) for p in po_tagihan(b)}:
        await sync_po_billing(pid)


async def lanjutkan_tarik_potongan(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """Pelanjut `contra_bon_potongan_tarik` (`niat.PELANJUT_KUNCI`): urutan yang sama; jurnal yang sudah dibalik dan tagihan yang sudah dibuka
    tidak diulang."""
    from services import niat

    async def kerja(cb: Dict[str, Any], n: Dict[str, Any]) -> Any:
        ditarik = next((d for d in cb.get("deductions_ditarik") or [] if d.get("id") == n["ded_id"]), None)
        if ditarik:
            return await _sesudah_tarik(cb, ditarik)
        return await tarik_potongan(cb["id"], n["ded_id"], {"note": n["alasan"]}, n["pelaku"])
    return await niat.teruskan(COLL, doc, "contra_bon_potongan_tarik", kerja)


async def void_payment(cb_id: str, payment_id: str, payload: Dict[str, Any], actor: Dict[str, Any],
                       entity_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Perbaikan tinjauan akhir G4 (X-1) — batalkan SATU pembayaran kontrabon di tingkat KONTRABON.

    Kas pembayaran kontrabon dipakai bersama semua tagihannya, jadi pembatalannya membuka kembali SEMUA tagihan yang
    dilunasi kas itu (buku besar = buku pembantu); batal per tagihan ditolak di `routers/vendor_bills`.

    PERIKSA tanpa tulisan: izin bayar per jenis (kontrabon Hutang Biaya → `expense_bill.pay`, sama dengan `pay`);
    alasan ≥ 5 huruf; pembayaran ada & belum batal; niat bayarnya selesai; kas ada dan belum dicocokkan dengan mutasi
    bank; periode & baris jurnal pembalik pada tanggal pembalik (`posting_registry.tanggal_pembalik`: kas bertanggal maju
    dibalik pada tanggalnya). KLAIM saga kontrabon berprasyarat pembayaran belum batal (pintu bayar memakai kunci yang
    sama). EFEK: pembalik kas lewat pintu tahan-gagal `post_durable(raise_on_fail)` — gagal → kunci dilepas, 409, tidak
    ada yang berubah — lalu kas `void`; pelunasan KAS tiap tagihan dari kas itu dibatalkan (`amount_paid` turun,
    tagihan kembali `posted`); kontrabon: pembayaran ditandai batal, `settled_amount` faktur turun, total dihitung
    ulang, status kembali ke status sebelum lunas, kunci dilepas. Potongan non-kas yang sudah diterapkan tetap (jurnal
    potongannya tetap); pembayaran berikutnya melunasi sisa kas.

    Kas yang SUDAH void (data yang terkena cacat lama X-1: kas kontrabon di-void dari satu tagihan) tidak dibalik lagi;
    tagihan lain & kontrabon dirapikan ke keadaan yang sama (buku pembantu kembali = buku besar)."""
    from fastapi import HTTPException
    from core_utils import rupiah, timeline_entry
    from services import atomic_claim as _saga
    from services import niat
    from services.posting_registry import tanggal_pembalik
    cb = await _get(cb_id, entity_ids)
    if _ledger(cb) == "biaya":
        from dependencies import has_permission
        if not await has_permission(actor, "expense_bill", "pay"):
            raise HTTPException(status_code=403, detail=("Anda belum punya akses untuk membatalkan pembayaran tagihan "
                                                         "biaya. Minta Admin menambahkan akses 'Pemasok Non-produk & "
                                                         "Tagihan Biaya'."))
    alasan = str(payload.get("note") or "").strip()
    if len(alasan) < 5:
        raise ContraBonError("Alasan pembatalan pembayaran wajib diisi (min. 5 karakter).")
    pay = next((p for p in cb.get("payments") or [] if p.get("id") == payment_id), None)
    if not pay or pay.get("voided"):
        raise ContraBonConflict("Pembayaran tidak ditemukan atau sudah dibatalkan.")
    if pay.get("payment_intent_id"):
        bayar = await db.ap_payment_intents.find_one({"id": pay["payment_intent_id"]}, {"_id": 0, "status": 1}) or {}
        if bayar and bayar.get("status") != "done":
            raise ContraBonConflict("Pembayaran ini masih diproses. Lanjutkan sampai selesai, lalu batalkan.")
    txn = await db.cash_transactions.find_one({"id": pay.get("cash_txn_id") or "__none__"}, {"_id": 0})
    if not txn:
        raise ContraBonConflict("Kas pembayaran ini tidak ditemukan, jadi pembayarannya tidak bisa dibatalkan di sini.")
    if float(txn.get("reconciled_amount") or 0) > 0:
        raise ContraBonConflict("Kas pembayaran ini sudah dicocokkan dengan mutasi bank — lepaskan dulu.")
    from services import kas_void_klaim as kvk
    from services import uang_muka_mundur as umm
    tgl = tanggal_pembalik(txn.get("txn_date"))
    # G6-A T3 — kas `void` + `void_klaim` = pembatalan yang terputus sesudah klaim kas: diteruskan (pembalik idempoten),
    # bukan dianggap kas void lama (data X-1) yang tidak dibalik lagi.
    kas_void = txn.get("status") == "void" and not kvk.terputus(txn)
    if not kas_void:
        await _periksa_pembalik_kas(txn, cb.get("entity_id") or "", tgl)
    name = actor.get("name", "")
    turun = await _pelunasan_kas(cb, txn["id"])
    receh = [p for p in cb.get("pembulatan") or [] if p.get("payment_intent_id") and p["payment_intent_id"] == pay.get("payment_intent_id")]
    asal = pay["payment_intent_id"] if receh else ""   # PP-13 — kas uang muka dari kelebihan receh ikut mundur bersama pembayarannya
    await umm.periksa(turun, pemilik=payment_id, intent_id=asal)   # P1-F — kelebihannya sudah menjadi uang muka yang dipakai → ditolak
    klaim = await _saga.claim(COLL, cb_id, "contra_bon_payment_void", actor=name,
                              precondition={"payments": {"$elemMatch": {"id": payment_id, "voided": {"$ne": True}}}},
                              niat={"payment_id": payment_id, "alasan": alasan, "pelaku": niat.pelaku(actor)})
    token = klaim[_saga.LOCK]["token"]
    try:
        mundur = await umm.tahan(turun, pemilik=payment_id, alasan=alasan, oleh=name, intent_id=asal)
    except HTTPException:
        await _saga.release(COLL, cb_id, token)
        raise
    rev: Dict[str, Any] = {"id": txn.get("void_journal_entry_id") or ""}   # kas yang sudah dibalik sebelum prosesnya mati
    if not kas_void:
        # Perbaikan G4 NB-3 + G6-A T3 — kas DIKLAIM bersyarat (belum tercocok, belum void) SEBELUM pembalik: pencocok
        # mutasi bank (CAS `status != void`, tanpa kunci saga kontrabon) yang datang sesudahnya gagal; yang tercocok di
        # sela pemeriksaan dan klaim, jurnal kas asal yang belum bisa dipastikan, atau pembalik yang gagal → kas tidak
        # berubah (dipulihkan), kunci dilepas, 409. Urutannya dipakai bersama batal bayar per tagihan (`kas_void_klaim`).
        try:
            rev = (await kvk.batalkan(txn, token, alasan=alasan, oleh=name, tgl=tgl))["jurnal"]
        except kvk.KasTidakDibatalkan as exc:
            await umm.lepas(mundur)
            await _saga.release(COLL, cb_id, token)
            raise ContraBonConflict(str(exc)) from exc
    ikut = await umm.tuntaskan(mundur, alasan=alasan, oleh=name)
    if receh:   # keputusan selisih receh pembayaran ini batal: sisa tagihannya terbuka lagi, jurnalnya dibalik (aman diulang)
        from services import payment_variance_service as pvs
        for p in receh:
            await pvs.reverse_decision(p["decision_id"], f"pembayaran kontrabon {cb.get('number') or ''} dibatalkan: {alasan}"[:200], actor)
    # Pelunasan KAS tiap tagihan dari kas ini (entri potongan non-kas tidak tersentuh).
    nomor = cb.get("number") or ""
    for ref in cb.get("bills") or []:
        bill = await db.vendor_bills.find_one({"id": ref.get("bill_id")}, {"_id": 0}) or {}
        for p in bill.get("payments") or []:
            if p.get("voided") or p.get("cash_txn_id") != txn["id"]:
                continue
            amt = _round(p.get("amount"))
            await db.vendor_bills.update_one(
                {"id": bill["id"], "payments": {"$elemMatch": {"id": p["id"], "voided": {"$ne": True}}}},
                {"$set": {"payments.$.voided": True, "payments.$.voided_at": now_iso(), "payments.$.voided_by": name,
                          "payments.$.void_reason": alasan, "status": "posted", "updated_at": now_iso()},
                 "$inc": {"amount_paid": -amt}, "$unset": umm.LEPAS_TAGIHAN,
                 "$push": {"timeline": timeline_entry("payment_voided", "Pembayaran kontrabon dibatalkan", name,
                                                      f"{rupiah(amt)} · {nomor} · {alasan}{ikut}")}})
    # Dokumen kontrabon (bersyarat kunci milik pembatalan ini).
    cur = await db[COLL].find_one({"id": cb_id}, {"_id": 0}) or cb
    per_bill: Dict[str, float] = {}
    for a in pay.get("allocations") or []:
        per_bill[a["bill_id"]] = _round(per_bill.get(a["bill_id"], 0) + _round(a.get("amount")))
    for b in cur.get("bills") or []:
        if b.get("bill_id") in per_bill:
            b["settled_amount"] = _round(max(_round(b.get("settled_amount")) - per_bill[b["bill_id"]], 0.0))
    for p in receh:
        for b in cur.get("bills") or []:
            if b.get("bill_id") == p["bill_id"]:
                b["settled_amount"] = _round(max(_round(b.get("settled_amount")) - _round(p.get("amount")), 0.0))
    cur["pembulatan"] = [p for p in cur.get("pembulatan") or [] if p["decision_id"] not in {x["decision_id"] for x in receh}]
    for p in cur.get("payments") or []:
        if p.get("id") == payment_id:
            p.update({"voided": True, "voided_at": now_iso(), "voided_by": name, "void_reason": alasan,
                      "void_journal_entry_id": rev.get("id", "")})
    recompute(cur)
    buka = cur.get("status") == "paid" and cur["totals"]["outstanding"] > EPS
    if buka:
        cur["status"] = pay.get("status_sebelum") or _status_bisa_dibayar(cur)
    cur.setdefault("timeline", []).append(_tl("pembayaran_dibatalkan", "Pembayaran dibatalkan", name,
                                              f"{rupiah(pay.get('amount'))} · kas {txn.get('number') or ''} · {alasan}"))
    fields = {k: cur[k] for k in ("bills", "payments", "totals", "status", "timeline", "pembulatan")}
    # NB-1 — tahap potongan tetap tertutup sesudah batal bayar (eksplisit juga untuk kontrabon lama tanpa penanda).
    # PP-13 — kecuali tidak ada potongan dan tidak ada pembayaran yang berlaku: kontrabonnya boleh disengketakan atau dibatalkan lagi.
    fields.update({K_POTONGAN_DITERAPKAN: bool(cur.get("deductions")) or any(not p.get("voided") for p in cur["payments"]),
                   "potongan_diterapkan_at": cur.get("potongan_diterapkan_at") or now_iso()})
    fields["updated_at"] = now_iso()
    hasil = await db[COLL].update_one({"id": cb_id, f"{_saga.LOCK}.token": token},
                                      {"$set": fields, "$inc": {"version": 1}, **({"$unset": {"paid_at": ""}} if buka else {})})
    if hasil.matched_count == 0:
        raise ContraBonConflict("Kunci kontrabon ini dilepas di tengah pembatalan. Muat ulang lalu ulangi.")
    await _turunan_batal_bayar(cb, pay, alasan, name)
    await _saga.release(COLL, cb_id, token)
    return await decorate(await _get(cb_id))


async def _pelunasan_kas(cb: Dict[str, Any], kas_id: str) -> Dict[str, float]:
    """{id tagihan: Σ pelunasannya dari kas `kas_id` yang belum batal}."""
    ids = [b.get("bill_id") for b in cb.get("bills") or []]
    return {b["id"]: _round(sum(_round(p.get("amount")) for p in b.get("payments") or []
                                if p.get("cash_txn_id") == kas_id and not p.get("voided")))
            async for b in db.vendor_bills.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "payments": 1})}


async def _turunan_batal_bayar(cb: Dict[str, Any], pay: Dict[str, Any], alasan: str, name: str) -> None:
    """Niat bayar ditandai batal dan ringkasan tagihan di tiap PO dihitung ulang; aman diulang."""
    from services.vendor_bill_service import sync_po_billing
    if pay.get("payment_intent_id"):
        await db.ap_payment_intents.update_one({"id": pay["payment_intent_id"]}, {"$set": {
            "voided_at": now_iso(), "voided_by": name, "void_reason": alasan, "updated_at": now_iso()}})
    ids = [b.get("bill_id") for b in cb.get("bills") or []]
    for pid in {p async for b in db.vendor_bills.find({"id": {"$in": ids}}, {"_id": 0, "po_id": 1, "po_ids": 1}) for p in po_tagihan(b)}:
        await sync_po_billing(pid)


async def lanjutkan_batal_bayar(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """G7-T3 — pelanjut `contra_bon_payment_void`: urutan yang sama dari awal; kas yang sudah dibalik tidak dibalik lagi."""
    from services import niat

    async def kerja(cb: Dict[str, Any], n: Dict[str, Any]) -> Any:
        pay = next((p for p in cb.get("payments") or [] if p.get("id") == n["payment_id"]), {})
        if pay.get("voided"):
            return await _turunan_batal_bayar(cb, pay, n["alasan"], n["pelaku"].get("name", ""))
        return await void_payment(cb["id"], n["payment_id"], {"note": n["alasan"]}, n["pelaku"])
    return await niat.teruskan(COLL, doc, "contra_bon_payment_void", kerja)


# ═════════════════════════════════════════════════════════════════════════════
#  DAFTAR, RINGKASAN, KANDIDAT BANK
# ═════════════════════════════════════════════════════════════════════════════
async def list_contra_bons(entity_ids: Optional[List[str]] = None, entity_id: str = "",
                           status: Union[str, Sequence[str]] = "", supplier_id: str = "",
                           q: str = "", limit: Optional[int] = 200) -> List[Dict[str, Any]]:
    """`status` boleh beberapa; `limit=None` = semuanya (untuk yang menghitung atau memutus)."""
    flt: Dict[str, Any] = {}
    if status and status != "all":
        flt["status"] = status if isinstance(status, str) else {"$in": list(status)}
    if supplier_id:
        flt["supplier_id"] = supplier_id
    if entity_id and entity_id != "all":
        flt["entity_id"] = entity_id
    elif entity_ids is not None:
        flt["entity_id"] = {"$in": list(entity_ids)}
    if q:
        flt["$or"] = [{"number": {"$regex": search_pattern(q), "$options": "i"}},
                      {"supplier_name": {"$regex": search_pattern(q), "$options": "i"}}]
    rows = await db[COLL].find(flt, {"_id": 0}).sort("created_at", -1).to_list(limit)
    pol = {e: await policy(e) for e in {r.get("entity_id", "") for r in rows}}   # sekali per PT, bukan sekali per kontrabon
    return [await decorate(r, pol[r.get("entity_id", "")]) for r in rows]


async def status_counts(entity_ids: Optional[List[str]] = None,
                        entity_id: str = "") -> Dict[str, int]:
    match: Dict[str, Any] = {}
    if entity_id and entity_id != "all":
        match["entity_id"] = entity_id
    elif entity_ids is not None:
        match["entity_id"] = {"$in": list(entity_ids)}
    agg = await db[COLL].aggregate([
        {"$match": match}, {"$group": {"_id": "$status", "n": {"$sum": 1}}}]).to_list(50)
    counts = {r["_id"]: int(r["n"]) for r in agg if r.get("_id")}
    counts["all"] = sum(counts.values())
    return counts


async def summary(entity_ids: Optional[List[str]] = None, entity_id: str = "",
                  ledgers: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """KPI layar Kontrabon — semuanya dihitung dari dokumen, bukan angka hafalan.
    G4-C R2 — `ledgers` = jenis hutang yang dihitung (None = semua): kontrabon disaring per `ap_ledger`; GR belum ditagih
    (Hutang Usaha) bernilai `None` bila jenis usaha tidak dihitung."""
    rows = await list_contra_bons(entity_ids, entity_id, status=tuple(s for s in STATUSES if s not in ("paid", "cancelled")), limit=None)
    if ledgers is not None:
        rows = [r for r in rows if _ledger(r) in ledgers]
    pol = await policy(entity_id)
    waiting = [r for r in rows if r["status"] in ("submitted", "verified")]
    scheduled = [r for r in rows if r["status"] == "scheduled_payment"]
    disputed = [r for r in rows if r["status"] == "disputed"]
    overdue = [r for r in rows if (r.get("sla") or {}).get("overdue")]
    gr = await unbilled_receipts(entity_ids, entity_id=entity_id)
    due_soon = []
    today = _hari_ini()
    for r in scheduled:
        when = (r.get("schedule") or {}).get("planned_payment_date") or ""
        try:
            d = date.fromisoformat(str(when)[:10])
        except ValueError:
            continue
        if (d - today).days <= 7:
            due_soon.append(r)
    return {
        "waiting_count": len(waiting),
        "waiting_value": _round(sum(r["totals"]["net_payable"] for r in waiting)),
        "scheduled_count": len(scheduled),
        "scheduled_value": _round(sum(r["totals"]["outstanding"] for r in scheduled)),
        "due_soon_count": len(due_soon),
        "due_soon_value": _round(sum(r["totals"]["outstanding"] for r in due_soon)),
        "disputed_count": len(disputed),
        "disputed_value": _round(sum(r["totals"]["net_payable"] for r in disputed)),
        "overdue_count": len(overdue),
        "unbilled_gr_value": gr["total_value"] if ledgers is None or "usaha" in ledgers else None,
        "unbilled_gr_po_count": gr["po_count"],
        "unbilled_gr_overdue": gr["overdue_count"],
        "sla_days": pol["verify_sla_days"],
    }


async def bank_line_candidates(line_id: str, entity_ids: Optional[List[str]] = None,
                               limit: int = 8) -> Dict[str, Any]:
    """Kontrabon yang PANTAS dilunasi oleh satu baris mutasi keluar (untuk modal G-8)."""
    ln = await db.bank_statement_lines.find_one({"id": line_id}, {"_id": 0})
    if not ln:
        raise ContraBonError("Baris mutasi bank tidak ditemukan.")
    amount = _round(ln.get("amount"))
    # PP-05 (PG-1357) — semua kontrabon yang siap dibayar; dulu 300 terbaru termasuk yang sudah lunas, jadi yang lama tidak ditawarkan.
    rows = await list_contra_bons(entity_ids, status=("approved", "scheduled_payment"), limit=None)
    cands = []
    for r in rows:
        out = r["totals"]["outstanding"]
        if out <= EPS:
            continue
        diff = _round(abs(out - amount))
        exact = diff <= EPS
        cands.append({
            "id": r["id"], "number": r["number"], "supplier_name": r.get("supplier_name", ""),
            "status": r["status"], "status_label": r["status_label"],
            "outstanding": out, "amount_diff": diff, "exact": exact,
            "planned_payment_date": (r.get("schedule") or {}).get("planned_payment_date", ""),
            "bills_count": len(r.get("bills") or []),
        })
    cands.sort(key=lambda c: (not c["exact"], c["amount_diff"]))
    return {"line": safe_doc(ln), "candidates": cands[:limit], "line_amount": amount}
