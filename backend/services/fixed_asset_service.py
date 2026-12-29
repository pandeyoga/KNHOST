"""R6.2 — Fixed Assets & Depresiasi (straight-line) + disposal gain/loss.

Koleksi:
- `fin_fixed_assets`       (prefix `fasset_`, number `FA-#####` per entitas) — master aset.
- `fin_depreciation_entries` (prefix `depe_`) — histori penyusutan per (asset, period).

Prinsip:
- Straight-line: penyusutan bulanan = (harga_perolehan − nilai_residu) / masa_manfaat_bulan; bulan terakhir umur
  mengambil SELURUH sisa (PK-23 · FY-20) sehingga Σ penyusutan = nilai yang disusutkan.
- Idempotent per (asset_id, period): rerun run_depreciation tidak menduplikasi.
- GL: Dr 6-6000 Beban Penyusutan / Cr 1-2900 Akumulasi Penyusutan (via gl_service.post_depreciation).
- Disposal: hitung book_value & gain/loss (proceeds − book_value), post JE self-balancing
  (via gl_service.post_asset_disposal). Aset → status 'disposed' (append-only, tak dihapus).

PK-23 (FY-01, FY-03, FY-05, FY-20; `02_STANDAR.md` §1) — tiap aksi berurutan PERIKSA (tanpa tulisan) → NIAT → EFEK →
JURNAL tahan-gagal (`gl_service.post_durable`):
- Perolehan: sumber dana wajib (`kas` · `hutang` · `saldo_awal`; `antar_pt` hanya dari pindah aset), akun kredit
  DITURUNKAN dari sumber dana (bukan isian klien), akun aset harus akun aset tetap aktif PT, periode diperiksa dulu;
  sumber `kas` → kas keluar lewat pembuat kas satu pintu (`cash_ledger.create_cash`, PK-20).
- Aset `transferred`/sedang diproses/belum berjurnal tidak bisa diubah, disusutkan, dilepas, atau dipindah.
- Entri penyusutan lahir `pending`; register baru diperbarui sesudah jurnalnya terbit (jenis `asset_depreciation`).
- Pelepasan berklaim (`disposing`); jurnal gagal → status dikembalikan, galat 409.
- Pindah antar-PT dan pembayarannya: `services/fixed_asset_transfer_service.py`.
"""
import hashlib
from datetime import datetime as _dt, timedelta as _td, timezone as _tz
from typing import Any, Dict, List, Optional

from db import db
from core_utils import new_id, now_iso, next_doc_number, safe_doc, DEFAULT_ENTITY_ID
from services import depreciation_methods as dm
from services import gl_service
from services.book_date import tanggal_buku

EPS = 0.01

# G3-E2 (AT-1, O6-1) — kategori aset = pengaturan `aset.kategori` per PT (`categories`); akun aset/akumulasi/beban per
# kelompok akun dari Pemetaan Akun (`group_accounts`). Dulu `CATEGORY_ACCOUNT` (4 kategori, akun tertanam).
#: Cadangan akun aset untuk aset LAMA tanpa `gl_account_asset` (dibaca pelepasan & pindah). Aset baru selalu menyimpan
#: akun dari kelompok kategorinya.
DEFAULT_ASSET_ACC = "1-2100"
#: G3-E2 — isian metode aset (selain umur & residu) yang boleh diubah langsung sebelum ada penyusutan.
ESTIMATE_EXTRA = ("method", "declining_rate_pct", "units_total", "unit_label")
#: G3-E2 putaran 1 (I-1) — isian yang menentukan NOMINAL penyusutan. Mengubahnya (PATCH sebelum penyusutan pertama)
#: menaikkan `estimate_rev`, jadi klaim penyusutan yang sudah membaca angka lama kalah dan aset diambil lagi di run
#: berikutnya dengan angka baru (klaim bersyarat revisi, `run_depreciation`).
AMOUNT_FIELDS = ("acquisition_cost", "useful_life_months", "salvage_value", "acquisition_date", "method",
                 "declining_rate_pct", "units_total")

# ── PK-23 — sumber dana perolehan (FY-03) ───────────────────────────────────────────────────────────────────────────
#: Urutan = urutan pilihan di form. `antar_pt` tidak ditawarkan di form: hanya diisi fungsi pindah aset.
FUNDING_SOURCES = ("kas", "hutang", "saldo_awal", "antar_pt")
FUNDING_LABEL = {"kas": "Dibayar dari kas/bank", "hutang": "Dibeli secara hutang",
                 "saldo_awal": "Saldo awal (aset lama)", "antar_pt": "Pindah antar-PT"}
#: Sumber dana yang akun lawannya dari Pemetaan Akun (kunci `remap=False`) — hidup hanya bila pemetaannya DISIMPAN.
FUNDING_KEY = {"hutang": "aset.sumber_hutang", "saldo_awal": "aset.sumber_saldo_awal"}
FUNDING_NOT_MAPPED = "Akun lawannya belum ditetapkan di Pemetaan Akun."
#: G1-A (09-CC-02, keputusan M22) — aset yang dibeli secara hutang tidak boleh menulis akun kontrol (mis. Hutang Usaha
#: 2-1100) tanpa tagihan pemasok: hutang itu tidak bisa dibayar lewat pintu baku dan rekonsiliasi hutang menjadi selisih.
FUNDING_CONTROL = ("Akun lawannya ({code}) adalah akun kontrol {label}. Aset yang dibeli secara hutang dicatat lewat "
                   "tagihan pemasok; sementara itu petakan ke akun kewajiban lain di Pemetaan Akun.")
#: G6-C (AT-2, 14-AT-12; M22) — aset yang lahir dari baris tagihan biaya: jurnal perolehannya = jurnal tagihan
#: (Dr akun aset kelompok / Cr Hutang Biaya), jadi aset ini tidak punya jurnal perolehan sendiri (`gl_status`
#: `not_required`) dan baru boleh disusutkan bila jurnal tagihannya terbit (`acquisition_posted`).
SUMBER_TAGIHAN = "tagihan"
#: G6-C — aset dalam penyelesaian (ADP): biaya dikumpulkan dari baris tagihan biaya (Dr akun `aset.dalam_penyelesaian`);
#: jurnal perolehannya (Dr aset kelompok / Cr ADP) terbit saat diselesaikan (`selesaikan_adp`).
SUMBER_ADP = "aset_dalam_penyelesaian"
FUNDING_LABEL.update({SUMBER_TAGIHAN: "Dari tagihan biaya", SUMBER_ADP: "Aset dalam penyelesaian"})
#: G6-C — status: ADP belum selesai; aset dari tagihan yang tagihannya dibatalkan.
STATUS_ADP, STATUS_BATAL = "in_progress", "cancelled"
#: G6-C (O6-5 = N7-Q5) — sumber dana "Dibeli secara hutang" ditutup (pengaturan `aset.sumber_hutang_tanpa_tagihan`).
HUTANG_DITUTUP = ("Aset yang dibeli secara hutang dicatat lewat tagihan biaya: buat tagihan biaya dengan baris \"Aset "
                  "tetap\" (Keuangan › Hutang › Tagihan › Buat tagihan biaya) — asetnya lahir saat tagihan diposting.")
KUNCI_ADP = "aset.dalam_penyelesaian"


async def hutang_tanpa_tagihan(entity_id: Optional[str]) -> bool:
    """G6-C (O6-5) — PT masih membuka sumber dana "Dibeli secara hutang" tanpa tagihan? (bawaan: tidak)."""
    from services.config_resolver import value_of
    return bool(await value_of("aset.sumber_hutang_tanpa_tagihan",
                               {"entity_id": entity_id if entity_id and entity_id != "all" else ""}))


async def _akun_kontrol(entity_id: Optional[str], code: str) -> str:
    """Label buku pembantu bila `code` akun kontrol PT itu (`gl_mapping_service.control_accounts`), selain itu ""."""
    from services import gl_mapping_registry as reg
    from services import gl_mapping_service as glm
    ledger = (await glm.control_accounts(entity_id)).get(code or "")
    return reg.CONTROL_LEDGERS[ledger]["label"] if ledger else ""

#: Status antara (klaim) dan status akhir yang menutup aksi lain atas aset.
BUSY_STATUSES = ("transferring", "disposing", "cancelling")   # G6-C — tagihan asal sedang dibatalkan
CLOSED_STATUSES = ("disposed", "transferred") + BUSY_STATUSES
#: Klaim yang macet lebih lama dari ini (proses mati di tengah) boleh diambil alih — batas teknis, sama dengan
#: klaim penyusutan G3 D4-ASSET-01; bukan aturan bisnis.
STALE_MINUTES = 10


class AssetError(ValueError):
    """PK-23 — penolakan berkode HTTP (router: `status_code`), pesan siap tampil."""

    def __init__(self, message: str, status_code: int = 409) -> None:
        super().__init__(message)
        self.status_code = status_code


def _stale_iso() -> str:
    return (_dt.now(_tz.utc) - _td(minutes=STALE_MINUTES)).isoformat()


async def _entity_name(entity_id: str) -> str:
    e = await db.business_entities.find_one({"id": entity_id}, {"_id": 0, "short_name": 1, "legal_name": 1,
                                                                "name": 1}) or {}
    return e.get("short_name") or e.get("legal_name") or e.get("name") or entity_id or "PT ini"


def _label(a: Dict[str, Any]) -> str:
    return f"{a.get('number', '')} {a.get('name', '')}".strip()


async def _preflight_period(entity_id: str, date: str) -> None:
    """Periode buku PT pada tanggal itu harus terbuka (P2) — sebelum tulisan apa pun. Pesan menyebut PT-nya."""
    try:
        await gl_service.preflight_posting(entity_id, date)
    except gl_service.ClosedPeriodError as exc:
        raise AssetError(f"{await _entity_name(entity_id)}: {exc}", 409) from exc


async def categories(entity_id: Optional[str], *, include_inactive: bool = False) -> List[Dict[str, Any]]:
    """G3-E2 — kategori aset PT (pengaturan `aset.kategori`, global → PT); bawaan registry = empat kategori lama."""
    from services.config_resolver import value_of
    eid = entity_id if entity_id and entity_id != "all" else ""
    rows = await value_of("aset.kategori", {"entity_id": eid})   # tanpa nilai tersimpan = bawaan registry
    return [dict(r) for r in (rows if isinstance(rows, list) else ())
            if isinstance(r, dict) and (include_inactive or r.get("aktif", True))]


async def group_accounts(entity_id: Optional[str], group: str) -> Dict[str, Any]:
    """G3-E2 — akun kelompok aset untuk PT: `asset` (`aset.akun.<k>`), `acc_dep`/`dep_exp` (`aset.akumulasi.<k>` /
    `aset.beban.<k>`). Akumulasi/beban yang TIDAK dipetakan sendiri = kode umum lama (1-2900 / 6-6000) yang dialihkan
    pemetaan umum saat jurnal dibuat — persis perilaku sebelum G3-E2. Yang dipetakan sendiri masuk `fixed`: baris jurnal
    akun itu tidak dialihkan pemetaan umum."""
    from services import gl_mapping_service as glm
    eid = entity_id if entity_id and entity_id != "all" else None
    out: Dict[str, Any] = {"asset": await glm.account_for(f"aset.akun.{group}", eid),
                           "acc_dep": gl_service.ACC_FA_ACCUM_DEP, "dep_exp": gl_service.ACC_DEP_EXPENSE, "fixed": []}
    for kind, key in (("acc_dep", f"aset.akumulasi.{group}"), ("dep_exp", f"aset.beban.{group}")):
        r = await glm.resolve(key, eid)
        if r["source"] in ("entity", "global"):
            out[kind] = r["account_code"]
            out["fixed"].append(r["account_code"])
    return out


async def category_options(entity_id: Optional[str]) -> List[Dict[str, Any]]:
    """Kategori aktif PT untuk form Tambah Aset: isian penyusutan bawaan + akun aset kelompoknya."""
    from services import depreciation_methods as dm
    from services.gl_mapping_registry import ASSET_GROUP_LABEL
    out = []
    for r in await categories(entity_id):
        g = r.get("kelompok") or ""
        out.append({"name": r["nama"], "group": g, "group_label": ASSET_GROUP_LABEL.get(g, g),
                    "method": r.get("metode") or "straight_line",
                    "method_label": dm.METHOD_LABEL.get(r.get("metode") or "straight_line", ""),
                    "life_months": int(r.get("masa_bulan") or 0), "salvage_pct": float(r.get("residu_pct") or 0),
                    "rate_pct": float(r.get("tarif_pct") or 0), "unit_label": r.get("satuan") or "",
                    "asset_account": (await group_accounts(entity_id, g))["asset"] if g else ""})
    return out


async def _category_for(entity_id: str, name: str) -> Dict[str, Any]:
    """Baris kategori aktif PT bernama `name` (tanpa beda huruf besar); tidak ada → 400 tanpa tulisan."""
    key = (name or "").strip().lower()
    for r in await categories(entity_id):
        if str(r.get("nama") or "").strip().lower() == key:
            return r
    raise AssetError(f'Kategori aset "{(name or "").strip()}" tidak ada di daftar kategori PT ini. Pilih kategori lain '
                     "atau tambahkan di Pengaturan › Pajak, pembukuan & antar-PT › Aset tetap.", 400)


async def first_month_rule(entity_id: Optional[str]) -> Dict[str, Any]:
    """O6-3 — aturan bulan pertama PT (`aset.bulan_pertama` + `aset.batas_tanggal_bulan_pertama`); dipotret ke aset."""
    from services.config_resolver import value_of
    ctx = {"entity_id": entity_id if entity_id and entity_id != "all" else ""}
    import config_registry as registry
    rule = str(await value_of("aset.bulan_pertama", ctx))
    return {"rule": rule if rule in dm.FIRST_MONTH_RULES else registry.default_of("aset.bulan_pertama"),
            "cutoff_day": int(await value_of("aset.batas_tanggal_bulan_pertama", ctx))}


def _resolve_policy(payload: Dict[str, Any], pol: Dict[str, Any], cost: float) -> Dict[str, Any]:
    """G3-E2 (O6-1) — isian penyusutan aset: isian form bila diisi, selain itu bawaan kategori. Tanpa tulisan; galat
    = ValueError/AssetError siap tampil (400)."""
    life = int(payload.get("useful_life_months") or 0) or int(pol.get("masa_bulan") or 0)
    if life <= 0:
        raise ValueError("Masa manfaat (bulan) harus > 0.")
    sv = payload.get("salvage_value")
    salvage = (round(float(sv), 2) if sv not in (None, "")
               else round(cost * float(pol.get("residu_pct") or 0) / 100.0, 2))
    if salvage < 0 or salvage >= cost:
        raise ValueError("Nilai residu harus ≥ 0 dan < harga perolehan.")
    method = (payload.get("method") or "").strip() or (pol.get("metode") or "straight_line")
    rate = payload.get("declining_rate_pct")
    if rate in (None, ""):
        rate = pol.get("tarif_pct") if method == "declining_balance" else 0
    units = payload.get("units_total") or 0
    err = dm.policy_error(method, rate, units, life)
    if err:
        raise AssetError(err, 400)
    rate = round(float(rate or 0), 4) if method == "declining_balance" else 0.0
    units = round(float(units or 0), 4) if method == "units_of_production" else 0.0
    unit_label = ((payload.get("unit_label") or "").strip() or (pol.get("satuan") or "")) \
        if method == "units_of_production" else ""
    sama = method == (pol.get("metode") or "straight_line") and (
        method != "declining_balance" or abs(rate - float(pol.get("tarif_pct") or 0)) < 1e-9)
    return {"method": method, "declining_rate_pct": rate, "units_total": units, "unit_label": unit_label[:20],
            "useful_life_months": life, "salvage_value": salvage, "method_source": "kategori" if sama else "aset"}


def next_depreciation(a: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Periode & nominal penyusutan berikutnya menurut mesin (None bila aset tidak lagi disusutkan). Unit produksi
    tanpa pemakaian tercatat → `needs_usage` dan nominal None."""
    if a.get("status") != "active":
        return None
    if int(a.get("depreciated_months") or 0) >= int(a.get("useful_life_months") or 0):
        return None
    period = _expected_period(a, dm.asset_start(a))
    try:
        return {"period": period, "amount": dm.amount_for(a, period), "needs_usage": False}
    except dm.NeedsUsage:
        return {"period": period, "amount": None, "needs_usage": True}


def _first_amount(a: Dict[str, Any]) -> float:
    try:
        return dm.amount_for({**a, "depreciated_months": 0, "accumulated_depreciation": 0.0}, dm.asset_start(a))
    except dm.NeedsUsage:
        return 0.0


async def preview_schedule(payload: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    """Pratinjau jadwal form Tambah Aset (tanpa tulisan): kategori + isian → bulan mulai menurut aturan PT + jadwal
    mesin. Galat isian dikembalikan di `error` (layar menampilkannya di tempat)."""
    out: Dict[str, Any] = {"start_period": "", "method": "", "method_label": "", "first_amount": 0.0,
                           "first_year_total": 0.0, "rows": [], "error": "", "useful_life_months": 0,
                           "salvage_value": 0.0}
    try:
        cost = round(float(payload.get("acquisition_cost") or 0), 2)
        if cost <= 0:
            raise ValueError("Harga perolehan harus > 0.")
        pilihan = (payload.get("category") or "").strip() or ((await categories(entity_id)) or [{}])[0].get("nama", "")
        pol = await _category_for(entity_id, pilihan)
        p = _resolve_policy(payload, pol, cost)
    except ValueError as exc:
        out["error"] = str(exc)
        return out
    fm = await first_month_rule(entity_id)
    fake = {"acquisition_cost": cost, "depreciated_months": 0, "accumulated_depreciation": 0.0, **p,
            "depreciation_start_period": dm.start_period(payload.get("acquisition_date") or "", fm["rule"],
                                                         fm["cutoff_day"])}
    rows = dm.project(fake, [])
    out.update({"start_period": fake["depreciation_start_period"], "method": p["method"],
                "method_label": dm.METHOD_LABEL[p["method"]], "rows": rows,
                "first_amount": rows[0]["amount"] if rows else 0.0,
                "first_year_total": round(sum(r["amount"] for r in rows[:12]), 2),
                "useful_life_months": p["useful_life_months"], "salvage_value": p["salvage_value"],
                "estimated": any(r["estimated"] for r in rows)})
    return out


async def asset_accounts(entity_id: Optional[str]) -> List[Dict[str, str]]:
    """Akun aset tetap yang boleh dipakai PT: anak 1-2000 yang aktif dan boleh diposting, bukan akumulasi penyusutan
    (bawaan maupun hasil pemetaan `aset.akumulasi_penyusutan` / akumulasi kelompok G3-E2). Satu sumber untuk form
    (meta) dan PERIKSA."""
    from services import gl_mapping_service as glm
    from services.gl_mapping_registry import ASSET_GROUPS
    await gl_service.seed_default_coa()
    eid = entity_id if entity_id and entity_id != "all" else None
    akumulasi = {gl_service.ACC_FA_ACCUM_DEP, await glm.account_for("aset.akumulasi_penyusutan", eid),
                 await glm.account_for(KUNCI_ADP, eid)}   # G6-C — akun ADP bukan akun aset tetap pilihan form
    for g, _l, _k in ASSET_GROUPS:
        akumulasi.add(await glm.account_for(f"aset.akumulasi.{g}", eid))
    accs = await gl_service.effective_accounts(None, eid)
    out = [{"code": c, "name": a.get("name", "")} for c, a in accs.items()
           if c.startswith("1-2") and a.get("is_postable") and a.get("is_active") is not False and c not in akumulasi]
    return sorted(out, key=lambda x: x["code"])


async def _check_asset_account(entity_id: str, code: str) -> None:
    if code not in {a["code"] for a in await asset_accounts(entity_id)}:
        raise AssetError(f"Akun {code} bukan akun aset tetap yang aktif.", 400)


async def funding_options(entity_id: Optional[str]) -> List[Dict[str, Any]]:
    """Pilihan sumber dana form Tambah Aset untuk PT itu: `available` + `reason` (pilihan mati wajib beralasan)."""
    from services import gl_mapping_service as glm
    eid = entity_id if entity_id and entity_id != "all" else None
    out: List[Dict[str, Any]] = []
    for src in ("kas", "hutang", "saldo_awal"):
        row: Dict[str, Any] = {"value": src, "label": FUNDING_LABEL[src], "available": True, "reason": "",
                               "account_code": ""}
        if src == "hutang" and not await hutang_tanpa_tagihan(eid):   # G6-C (O6-5)
            row.update({"available": False, "reason": HUTANG_DITUTUP})
            out.append(row)
            continue
        if src in FUNDING_KEY:
            r = await glm.resolve(FUNDING_KEY[src], eid)
            row["available"] = r["source"] in ("entity", "global")
            row["reason"] = "" if row["available"] else FUNDING_NOT_MAPPED
            kontrol = await _akun_kontrol(eid, r["account_code"]) if row["available"] else ""
            if kontrol:   # G1-A (M22)
                row["available"] = False
                row["reason"] = FUNDING_CONTROL.format(code=r["account_code"], label=kontrol)
            row["account_code"] = r["account_code"] if row["available"] else ""
        out.append(row)
    return out


async def _resolve_funding(entity_id: str, source: str, account_id: str) -> Dict[str, Any]:
    """Sumber dana → akun kredit perolehan (+ rekening untuk `kas`). Tanpa tulisan. `antar_pt` tidak diterima di sini:
    aset pengganti pindah antar-PT dibuat `fixed_asset_transfer_service` (jurnalnya sisi penerima jurnal kembar)."""
    from services import cash_ledger, gl_mapping_service as glm
    source = (source or "").strip()
    if not source:
        raise AssetError("Pilih sumber dana perolehan aset.", 400)
    if source not in FUNDING_SOURCES:
        raise AssetError("Sumber dana tidak dikenal. Pilih kas/bank, hutang, atau saldo awal.", 400)
    if source == "antar_pt":
        raise AssetError("Sumber dana antar-PT hanya terbentuk dari Pindah PT.", 400)
    if source == "hutang" and not await hutang_tanpa_tagihan(entity_id):   # G6-C (O6-5) — tanpa tulisan
        raise AssetError(HUTANG_DITUTUP, 409)
    if source in FUNDING_KEY:
        r = await glm.resolve(FUNDING_KEY[source], entity_id)
        if r["source"] not in ("entity", "global"):
            raise AssetError(f'Sumber dana "{FUNDING_LABEL[source]}" belum bisa dipakai karena akun lawannya belum '
                             f"ditetapkan di Pemetaan Akun.", 409)
        kontrol = await _akun_kontrol(entity_id, r["account_code"])
        if kontrol:   # G1-A (09-CC-02, M22) — tanpa tulisan apa pun
            raise AssetError(f'Sumber dana "{FUNDING_LABEL[source]}" belum bisa dipakai. '
                             + FUNDING_CONTROL.format(code=r["account_code"], label=kontrol), 409)
        return {"funding_account": r["account_code"], "account_id": "", "cash_type": ""}
    # kas: rekening aktif milik PT; kosong → satu-satunya rekening aktif PT (jenis apa pun)
    acc_id = (account_id or "").strip()
    if not acc_id:
        from services.bank_service import _aktif
        aktif = [a async for a in db.bank_accounts.find({"entity_id": entity_id}, {"_id": 0, "id": 1, "is_active": 1,
                                                                                    "status": 1}) if _aktif(a)]
        if len(aktif) == 1:
            acc_id = aktif[0]["id"]
    rek = await cash_ledger.periksa_rekening(entity_id, acc_id, "")   # CashRejected 409 bila tidak bisa ditentukan
    # Akun kas mengikuti jenis rekening (1-1100 Bank / 1-1110 Kas Kecil); jurnal memetakannya lewat
    # `kas_bank.kas_besar` / `kas_bank.kas_kecil` (gl_mapping_service.remap_lines) seperti jurnal kas lain.
    return {"funding_account": rek["account_code"], "account_id": rek["account_id"], "cash_type": rek["cash_type"]}


async def acquisition_posted(a: Dict[str, Any]) -> bool:
    """Jurnal perolehan sudah ada? Aset lama tanpa `gl_status` dianggap berjurnal bila jurnal perolehannya ada.
    G6-C — aset dari tagihan biaya: jurnal perolehannya = jurnal tagihan (harus terbit, tagihan tidak batal)."""
    if a.get("funding_source") == SUMBER_TAGIHAN:
        b = await db.vendor_bills.find_one({"id": (a.get("acquisition_bill") or {}).get("bill_id") or "__none__"},
                                           {"_id": 0, "gl_status": 1, "status": 1}) or {}
        return b.get("gl_status") == "posted" and b.get("status") != "cancelled"
    st = a.get("gl_status")
    if st in ("posted", "not_required"):
        return True
    if st:
        return False
    return bool(await db.journal_entries.find_one(
        {"source_type": "fixed_asset_acquisition", "source_id": a.get("id"), "status": {"$ne": "void"}},
        {"_id": 0, "id": 1}))


async def _assert_usable(a: Dict[str, Any]) -> None:
    """FY-01/FY-05 — aset yang sudah pindah, sedang diproses, atau belum berjurnal tidak bisa diubah/disusutkan/
    dilepas/dipindah."""
    nomor = a.get("number") or a.get("id")
    if a.get("status") == STATUS_BATAL:   # G6-C
        if a.get("funding_source") == SUMBER_TAGIHAN:
            raise AssetError(f"Aset {nomor} dibatalkan bersama tagihan asalnya.")
        raise AssetError(f"Aset {nomor} sudah dibatalkan" + (f": {a['cancel_reason']}" if a.get("cancel_reason") else "") + ".")
    if a.get("status") == STATUS_ADP:     # G6-C
        raise AssetError(f"Aset {nomor} masih dalam penyelesaian — selesaikan dulu menjadi aset.")
    if a.get("status") == "transferred":
        tr = a.get("transfer") or {}
        nama = tr.get("to_entity_name") or await _entity_name(tr.get("to_entity_id", ""))
        raise AssetError(f"Aset {nomor} sudah dipindahkan ke {nama}, jadi tidak bisa diubah, disusutkan, atau "
                         f"dilepas di sini.")
    if a.get("status") in BUSY_STATUSES:
        raise AssetError(f"Aset {nomor} sedang diproses. Muat ulang.")
    if not await acquisition_posted(a):
        raise AssetError(f"Aset {nomor} belum punya jurnal perolehan. Ulangi posting di Posting Gagal dulu.")


async def _open_depreciation(asset_id: str, exclude_period: str = "") -> Optional[Dict[str, Any]]:
    """Entri penyusutan yang jurnalnya belum terbit (pending/failed) — menahan periode berikutnya, lepas, dan pindah."""
    q: Dict[str, Any] = {"asset_id": asset_id, "gl_status": {"$in": ["pending", "failed"]}}
    if exclude_period:
        q["period"] = {"$ne": exclude_period}
    return await db.fin_depreciation_entries.find_one(q, {"_id": 0, "id": 1, "period": 1}, sort=[("period", 1)])


async def _assert_no_open_depreciation(a: Dict[str, Any]) -> None:
    e = await _open_depreciation(a["id"])
    if e:
        raise AssetError(f"Aset {a.get('number') or a['id']} punya penyusutan {e['period']} yang belum berjurnal. "
                         f"Ulangi posting di Posting Gagal dulu.")


# ── Helpers periode (YYYY-MM) ────────────────────────────────────────────────
def _period_of(date_str: str) -> str:
    """Periode buku WIB. Dulu `(… or now_iso())[:7]`: tanggal perolehan berstempel UTC / kosong pukul 00.00–07.00 WIB
    tanggal 1 memulai penyusutan sebulan lebih awal."""
    try:
        return tanggal_buku(date_str or None)[:7]
    except ValueError:
        return str(date_str)[:7]


def _add_months(period: str, n: int) -> str:
    y, m = int(period[:4]), int(period[5:7])
    idx = (y * 12 + (m - 1)) + n
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def _monthly_amount(cost: float, salvage: float, life: int) -> float:
    depreciable = max(round(float(cost or 0) - float(salvage or 0), 2), 0.0)
    if life <= 0:
        return 0.0
    return round(depreciable / life, 2)


def _period_amount(remaining: float, monthly: float, months_done: int, life: int) -> float:
    """PK-23 (FY-20) — nominal satu periode: bulan terakhir umur (`months_done == life − 1`) = SELURUH sisa (sisa
    pembulatan ikut habis); selain itu bulanan, atau sisa bila sisa ≤ bulanan."""
    if life > 0 and months_done >= life - 1:
        amt = remaining
    else:
        amt = monthly if remaining > monthly + EPS else remaining
    return round(max(amt, 0.0), 2)


def _recompute(asset: Dict[str, Any]) -> Dict[str, Any]:
    """Derive book_value & status dari accumulated (dipakai saat create/patch). PK-23 (FY-05) — status akhir/antara
    (`disposed`, `transferred`, `transferring`, `disposing`) tidak pernah dikembalikan ke `active`."""
    cost = round(float(asset.get("acquisition_cost", 0) or 0), 2)
    acc = round(float(asset.get("accumulated_depreciation", 0) or 0), 2)
    salvage = round(float(asset.get("salvage_value", 0) or 0), 2)
    depreciable = max(round(cost - salvage, 2), 0.0)
    asset["book_value"] = round(cost - acc, 2)
    if asset.get("status") not in CLOSED_STATUSES + (STATUS_ADP, STATUS_BATAL):
        asset["status"] = "fully_depreciated" if acc >= depreciable - EPS and depreciable > 0 else "active"
    return asset


# ── CRUD ─────────────────────────────────────────────────────────────────────
async def list_assets(scope: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    q = dict(scope or {})
    rows = await db.fin_fixed_assets.find(q, {"_id": 0}).sort("created_at", -1).to_list(None)
    for r in rows:   # G3-E2 — metode & penyusutan berikutnya menurut mesin (perkiraan kartu Jalankan Penyusutan)
        r["method_label"] = dm.METHOD_LABEL[dm.method_of(r)]
        r["next_depreciation"] = next_depreciation(r)
    return [safe_doc(r) for r in rows]


async def get_asset(asset_id: str) -> Optional[Dict[str, Any]]:
    a = await db.fin_fixed_assets.find_one({"id": asset_id}, {"_id": 0})
    if not a:
        return None
    entries = await db.fin_depreciation_entries.find(
        {"asset_id": asset_id}, {"_id": 0}).sort("period", 1).to_list(None)
    a["depreciation_entries"] = [safe_doc(e) for e in entries]
    a["schedule"] = depreciation_schedule(a, entries)
    a["method_label"] = dm.METHOD_LABEL[dm.method_of(a)]
    a["next_depreciation"] = next_depreciation(a)
    return safe_doc(a)


def asset_id_for(entity_id: str, idem_key: str) -> str:
    """Id tetap aset dari kunci idempotensi (`02` §1 langkah 2): kirim ulang = aset yang sama, diteruskan."""
    return "fasset_" + hashlib.sha1(f"{entity_id}|{idem_key}".encode("utf-8")).hexdigest()[:24]


async def create_asset(payload: Dict[str, Any], actor: Dict[str, Any], *, entity_id: Optional[str] = None,
                       idem_key: str = "", sumber_tagihan: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """PK-23 (FY-01, FY-03) — perolehan aset: PERIKSA → NIAT (`gl_status: pending`) → EFEK (kas, sumber `kas`) →
    JURNAL (`post_durable`). `entity_id` = PT hasil `resolve_requested_entity` (router), bukan isi permintaan;
    `funding_account` klien diabaikan. G6-C — `sumber_tagihan` = {bill_id, bill_number, line_no}: aset lahir dari baris
    tagihan biaya (sumber dana `tagihan`, tanpa jurnal perolehan sendiri)."""
    # ── 1. PERIKSA (tanpa tulisan) ─────────────────────────────────────────────────────────────────────────────────
    name = (payload.get("name") or "").strip()
    if not name:
        raise ValueError("Nama aset wajib diisi.")
    cost = round(float(payload.get("acquisition_cost", 0) or 0), 2)
    if cost <= 0:
        raise ValueError("Harga perolehan harus > 0.")
    ent = entity_id or payload.get("entity_id") or DEFAULT_ENTITY_ID
    # G3-E2 (O6-1) — kategori dari pengaturan PT; akun dari kelompok akunnya (Pemetaan Akun). Kebijakan dipotret.
    pilihan = (payload.get("category") or "").strip() or ((await categories(ent)) or [{}])[0].get("nama", "")
    pol = await _category_for(ent, pilihan)
    category = pol["nama"]
    kebijakan = _resolve_policy(payload, pol, cost)   # metode/umur/residu: isian form, selain itu bawaan kategori
    life, salvage = kebijakan["useful_life_months"], kebijakan["salvage_value"]
    akun = await group_accounts(ent, pol.get("kelompok") or "")
    source = SUMBER_TAGIHAN if sumber_tagihan else (payload.get("funding_source") or "").strip()
    if not source:
        raise AssetError("Pilih sumber dana perolehan aset.", 400)
    asset_acc = (payload.get("gl_account_asset") or akun["asset"])
    await _check_asset_account(ent, asset_acc)
    fund = {"funding_account": "", "account_id": "", "cash_type": ""} if sumber_tagihan \
        else await _resolve_funding(ent, source, payload.get("account_id") or "")
    await lokasi_sah(payload.get("location_id") or "")   # G6-C (14-AT-13)
    acq_date = tanggal_buku(payload.get("acquisition_date") or "")
    await _preflight_period(ent, acq_date)
    fm = await first_month_rule(ent)   # O6-3 — dipotret: aturan PT yang berubah kemudian tidak menggeser aset ini
    mulai = dm.start_period(acq_date, fm["rule"], fm["cutoff_day"])
    # ── 2. NIAT ───────────────────────────────────────────────────────────────────────────────────────────────────
    aid = asset_id_for(ent, idem_key) if idem_key else new_id("fasset")
    doc = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    if doc is None and not sumber_tagihan:   # PP-15 (PG-1110) — barang yang sama mungkin sudah lahir dari tagihan biaya
        from services import mungkin_kembar
        await mungkin_kembar.tanya_aset(entity_id=ent, nama=name, nilai=cost, tanggal=acq_date, seri=str(payload.get("serial_number") or ""))
    if doc is None and source == "kas":   # PP-14 (PG-507) — uang keluar tanpa tagihan
        from services import uang_keluar
        await uang_keluar.periksa_langsung(actor, entity_id=ent, nominal=cost, dok={"entity_id": ent, "name": name},
                                           ganti="Catat lewat Tagihan Biaya dengan baris aset, supaya disetujui rekan Anda dan PPN-nya terpisah")
    if doc is None:
        number = await next_doc_number("fin_fixed_assets", "number", "FA-", entity_id=ent)
        doc = {
            "id": aid,
            "number": number,
            "name": name,
            "category": category,
            "acquisition_cost": cost,
            "acquisition_date": acq_date,
            "useful_life_months": life,
            "salvage_value": salvage,
            "method": kebijakan["method"],                       # G3-E2 (O6-1) — lima metode
            "declining_rate_pct": kebijakan["declining_rate_pct"],
            "units_total": kebijakan["units_total"],
            "unit_label": kebijakan["unit_label"],
            "method_source": kebijakan["method_source"],         # "kategori" = bawaan kategori · "aset" = ditimpa
            "depreciation_start_period": mulai,                  # O6-3 — bulan pertama, dipotret
            "first_month_rule": fm,
            "usage": {},                                          # unit produksi: pemakaian per periode
            "estimate_changes": [], "estimate_rev": 0,           # riwayat ubah estimasi (ruas)
            "entity_id": ent,
            "gl_account_asset": asset_acc,
            "gl_account_dep_exp": akun["dep_exp"],   # G3-E2 — akun kelompok kategori, dipotret
            "gl_account_acc_dep": akun["acc_dep"],
            "gl_accounts_fixed": akun["fixed"],      # akun kelompok yang dipetakan sendiri: tidak dialihkan
            "account_group": pol.get("kelompok") or "",
            "category_policy": dict(pol),
            "funding_source": source,
            "funding_account": fund["funding_account"],   # PK-23 — diturunkan dari sumber dana
            "account_id": fund["account_id"],
            "funding_cash_type": fund["cash_type"],
            "acquisition_cash_txn_id": "",
            "monthly_depreciation": 0.0,   # diisi nominal bulan pertama menurut mesin di bawah
            "accumulated_depreciation": 0.0,
            "book_value": cost,
            "depreciated_months": 0,
            "last_depreciation_period": "",
            "status": "active",
            "acquisition_je": "",
            # PK-18 — aset tersimpan, jurnal perolehan belum dicoba; G6-C — aset dari tagihan: jurnal milik tagihan
            "gl_status": "not_required" if sumber_tagihan else "pending",
            "gl_error": "",
            "disposal": None,
            "notes": (payload.get("notes") or "").strip(),
            # G6-C (AT-2, 14-AT-13) — nomor seri, lokasi kerja, pemegang (lokasi diperiksa `lokasi_sah`)
            "serial_number": str(payload.get("serial_number") or "").strip()[:60],
            "location_id": str(payload.get("location_id") or "").strip(),
            "holder_name": str(payload.get("holder_name") or "").strip()[:80],
            **({"acquisition_bill": dict(sumber_tagihan)} if sumber_tagihan else {}),
            "created_by": actor.get("name", "system"),
            "created_at": now_iso(),
            "updated_at": now_iso(),
        }
        doc["monthly_depreciation"] = _first_amount(doc)
        try:
            await db.fin_fixed_assets.update_one({"id": aid}, {"$setOnInsert": doc}, upsert=True)
        except Exception as exc:  # noqa: BLE001 — balapan sisip id tetap: yang kalah memakai dokumen pemenang
            if "E11000" not in str(exc) and "duplicate key" not in str(exc).lower():
                raise
        doc = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0}) or doc
    if doc.get("gl_status") in ("posted", "not_required"):
        return safe_doc(doc)   # kirim ulang sesudah selesai = hasil yang sama
    # ── 3. EFEK + 4. JURNAL ───────────────────────────────────────────────────────────────────────────────────────
    doc.update(await complete_acquisition(doc, actor))
    return safe_doc(doc)


async def _ensure_acquisition_cash(asset: Dict[str, Any], actor_name: str = "system") -> Optional[Dict[str, Any]]:
    """EFEK sumber `kas`: kas keluar SATU kali (id tetap dari rujukan `fixed_asset` · id aset) lewat pembuat kas PK-20.
    Jurnalnya milik dokumen induk (perolehan) → kas `not_required`."""
    if asset.get("funding_source") != "kas":
        return None
    from services import cash_ledger
    txn = await cash_ledger.create_cash(
        entity_id=asset.get("entity_id") or DEFAULT_ENTITY_ID, direction="out",
        amount=float(asset.get("acquisition_cost") or 0), ref_type="fixed_asset", ref_id=asset["id"],
        account_id=asset.get("account_id") or "", cash_type=asset.get("funding_cash_type") or "",
        txn_date=asset.get("acquisition_date") or "", category="aset tetap",
        description=f"Perolehan aset tetap {_label(asset)}", actor=actor_name or "system",
        contra_account_code=asset.get("gl_account_asset") or "",
        journal_by_parent=f"fixed_asset_acquisition:{asset['id']}")
    if txn.get("id") and asset.get("acquisition_cash_txn_id") != txn["id"]:
        await db.fin_fixed_assets.update_one({"id": asset["id"]}, {"$set": {"acquisition_cash_txn_id": txn["id"]}})
        asset["acquisition_cash_txn_id"] = txn["id"]
    return txn


async def complete_acquisition(asset: Dict[str, Any], actor: Optional[Dict[str, Any]] = None, *,
                               raise_on_fail: bool = False) -> Dict[str, Any]:
    """EFEK + JURNAL perolehan, idempoten (dipakai simpan aset DAN Ulang Posting). Kas gagal tercatat → aset `failed`
    dengan galatnya (bisa diulang dari panel)."""
    upd: Dict[str, Any] = {}
    try:
        await _ensure_acquisition_cash(asset, (actor or {}).get("name", "system"))
    except Exception as exc:  # noqa: BLE001 — aset sudah tersimpan: kegagalan kas dicatat, bukan ditelan
        pesan = getattr(exc, "detail", None) or str(exc) or exc.__class__.__name__
        upd = {"gl_status": "failed", "gl_error": f"Kas perolehan belum tercatat: {pesan}"[:300],
               "gl_failed_at": now_iso()}
        await db.fin_fixed_assets.update_one({"id": asset["id"]}, {"$set": {**upd, "updated_at": now_iso()}})
        if raise_on_fail:
            raise
        upd["acquisition_cash_txn_id"] = asset.get("acquisition_cash_txn_id", "")
        return upd
    upd = await post_acquisition_gl(asset, raise_on_fail=raise_on_fail)
    upd["acquisition_cash_txn_id"] = asset.get("acquisition_cash_txn_id", "")
    return upd


async def post_acquisition_gl(asset: Dict[str, Any], *, raise_on_fail: bool = False) -> Dict[str, Any]:
    """Posting perolehan → GL (Dr aset / Cr sumber dana), idempoten. PK-18 (GL-02) — lewat pintu tahan-gagal: jurnal
    gagal tercatat di `gl_status` aset. Akun dan tanggal dari yang tersimpan di aset. PK-23 — akun lawan sumber
    `hutang`/`saldo_awal` dipakai apa adanya (tidak dialihkan pemetaan lain); aset lama tanpa sumber dana = kas."""
    # G6-C — ADP yang diselesaikan: lawan = akun aset dalam penyelesaian yang dipotret (dipakai apa adanya)
    fixed = asset.get("funding_source") in FUNDING_KEY or asset.get("funding_source") == SUMBER_ADP
    eid = asset.get("entity_id") or DEFAULT_ENTITY_ID
    funding = asset.get("funding_account") or ""
    if not fixed:
        # Kas & Bank 1 — sumber kas: akun kas dihitung saat posting lewat `akun_kas` (rekening aset bersub-akun di PT
        # aktif → sub-akun; selain itu akun tersimpan / akun kas besar lama, seperti dulu).
        funding = await gl_service.akun_kas(eid, asset.get("account_id") or "", asset.get("funding_cash_type") or "",
                                            akun_lama=funding or await gl_service.akun_kas(eid, "", "kas_besar"))
    jr = await gl_service.post_durable(
        "fin_fixed_assets", asset["id"],
        lambda: gl_service.post_asset_acquisition(
            asset_id=asset["id"], entity_id=eid,
            amount=float(asset.get("acquisition_cost") or 0), asset_acc=asset.get("gl_account_asset") or DEFAULT_ASSET_ACC,
            funding_acc=funding, funding_fixed=fixed,
            label=_label(asset), date=asset.get("acquisition_date") or ""),
        source_type="fixed_asset_acquisition", source_id=asset["id"], raise_on_fail=raise_on_fail)
    upd = {"gl_status": jr["gl_status"], "gl_error": jr["gl_error"], "journal_entry_id": jr["journal_entry_id"]}
    if jr["journal_entry_id"]:
        je = await db.journal_entries.find_one({"id": jr["journal_entry_id"]}, {"_id": 0, "number": 1}) or {}
        upd["acquisition_je"] = je.get("number", "")
        await db.fin_fixed_assets.update_one({"id": asset["id"]}, {"$set": {"acquisition_je": upd["acquisition_je"]}})
        if asset.get("acquisition_cash_txn_id"):   # tautan kas perolehan → jurnal induknya (`02` L8)
            await db.cash_transactions.update_one(
                {"id": asset["acquisition_cash_txn_id"], "journal_entry_id": {"$in": ["", None]}},
                {"$set": {"journal_entry_id": jr["journal_entry_id"]}})
    return upd


async def retry_acquisition(asset: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Jalur Ulang Posting jenis `fixed_asset` (registri posting). Aset pengganti pindah antar-PT yang jurnal sisi
    penerimanya gagal → niat pindah aset asalnya diteruskan (dua buku sekaligus, `fixed_asset_transfer_service`)."""
    if asset.get("funding_source") == "antar_pt" and (asset.get("transfer_from") or {}).get("asset_id"):
        from services.fixed_asset_transfer_service import resume_transfer
        await resume_transfer(asset, actor)
        return
    await complete_acquisition(asset, actor, raise_on_fail=True)


async def update_asset(asset_id: str, patch: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    a = await db.fin_fixed_assets.find_one({"id": asset_id}, {"_id": 0})
    if not a:
        return None
    if a.get("status") == "disposed":
        raise ValueError("Aset sudah dilepas (disposed) — tidak bisa diubah.")
    if patch.get("location_id") is not None and patch.get("location_id") != (a.get("location_id") or ""):
        raise ValueError("Lokasi aset diubah lewat Pindah lokasi (riwayat perpindahannya tercatat).")
    if a.get("status") == STATUS_ADP:   # G6-C — ADP: hanya keterangan (biayanya dari tagihan, kebijakan saat selesai)
        return await _ubah_keterangan(a, patch)
    await _assert_usable(a)   # PK-23 (FY-05) — sudah pindah / sedang diproses / belum berjurnal
    status_lama = a.get("status")
    allowed = {"name", "category", "notes"}
    upd: Dict[str, Any] = {k: patch[k] for k in allowed if k in patch and patch[k] is not None}
    upd.update(_keterangan(patch))   # G6-C — nomor seri & pemegang
    # FN-12 — field finansial terkunci setelah kapitalisasi (jurnal perolehan ada): ubah lewat
    # reversal/amendment, bukan edit master yang membuat register ≠ GL.
    capitalized = bool(await db.journal_entries.find_one(
        {"source_type": "fixed_asset_acquisition", "source_id": asset_id, "status": {"$ne": "void"}},
        {"_id": 0, "id": 1}))
    locked_fin = ("acquisition_cost", "acquisition_date", "gl_account_asset")
    changed = [k for k in locked_fin if patch.get(k) is not None and patch.get(k) != a.get(k)]
    if a.get("funding_source") == SUMBER_TAGIHAN and changed:
        # G6-C putaran perbaikan 1 (T6) — aset dari tagihan biaya: jurnal perolehannya = jurnal tagihan (Dr akun aset
        # sebesar baris, tanggal tagihan). Kunci membaca jurnal tagihan itu (atau tagihan terposting): biaya, akun, dan
        # tanggal perolehan hanya berubah lewat pembatalan tagihan asalnya — register ≠ buku besar tidak terjadi.
        ref = a.get("acquisition_bill") or {}
        terbit = bool(await db.journal_entries.find_one(
            {"source_type": "vendor_bill", "source_id": ref.get("bill_id") or "__none__", "status": {"$ne": "void"}},
            {"_id": 0, "id": 1})) or await acquisition_posted(a)
        if terbit:
            raise ValueError(
                f"Aset ini lahir dari tagihan biaya {ref.get('bill_number') or ''} baris {ref.get('line_no') or ''} — "
                f"jurnal tagihan itu adalah jurnal perolehannya; {', '.join(changed)} tidak bisa diedit. Koreksi lewat "
                "pembatalan tagihan asalnya (Keuangan › Hutang › Tagihan), lalu buat tagihan yang benar.")
    if capitalized and changed:
        raise ValueError(f"Aset sudah dikapitalisasi (jurnal perolehan terposting) — {', '.join(changed)} "
                         "tidak bisa diedit. Batalkan/koreksi jurnal perolehan lewat Keuangan.")
    if patch.get("gl_account_asset") is not None:
        if patch["gl_account_asset"] != a.get("gl_account_asset"):   # PK-23 (FY-03) — akun aset diperiksa
            await _check_asset_account(a.get("entity_id") or DEFAULT_ENTITY_ID, patch["gl_account_asset"])
        upd["gl_account_asset"] = patch["gl_account_asset"]
    # Ubah parameter penyusutan hanya bila belum ada penyusutan terposting (G3-E2: termasuk metode & isiannya).
    if a.get("depreciated_months", 0) == 0:
        for k in ("acquisition_cost", "useful_life_months", "salvage_value", "acquisition_date",
                  *ESTIMATE_EXTRA):
            if patch.get(k) is not None:
                upd[k] = patch[k]
        if any(k in upd for k in ("useful_life_months", *ESTIMATE_EXTRA)):
            m = {**a, **upd}
            err = dm.policy_error(m.get("method") or "straight_line", m.get("declining_rate_pct"),
                                  m.get("units_total"), m.get("useful_life_months"))
            if err:
                raise AssetError(err, 400)
        if upd.get("acquisition_date") and a.get("first_month_rule"):   # bulan mulai mengikuti aturan yang dipotret
            fm = a["first_month_rule"]
            upd["depreciation_start_period"] = dm.start_period(upd["acquisition_date"], fm.get("rule", ""),
                                                               int(fm.get("cutoff_day") or 15))
        pol = a.get("category_policy") or {}
        if pol and any(k in upd for k in ("method", "declining_rate_pct")):   # asal metode ikut dihitung ulang
            m = {**a, **upd}
            metode = m.get("method") or "straight_line"
            upd["method_source"] = "kategori" if metode == (pol.get("metode") or "straight_line") and (
                metode != "declining_balance"
                or abs(float(m.get("declining_rate_pct") or 0) - float(pol.get("tarif_pct") or 0)) < 1e-9) else "aset"
    elif any(patch.get(k) is not None and patch.get(k) != a.get(k)
             for k in ("useful_life_months", "salvage_value", *ESTIMATE_EXTRA)):
        raise ValueError("Penyusutan sudah terposting — umur, nilai sisa, dan metode diubah lewat Ubah Estimasi "
                         "(berlaku mulai periode berikutnya).")
    if not upd:
        return safe_doc(a)
    nominal = [k for k in AMOUNT_FIELDS if k in upd and upd[k] != a.get(k)]
    # PK-23 (FY-05) — tulisan bersyarat status yang dibaca: klaim pindah/lepas di antaranya tidak tertimpa.
    syarat: Dict[str, Any] = {"id": asset_id, "status": status_lama}
    if nominal:
        # G3-E2 putaran 1 (I-1) — isian nominal: hanya bila belum ada penyusutan di antaranya dan periode pertama tidak
        # sedang diklaim (klaim yang sudah menang menghitung dengan angka lama); revisi naik → klaim yang membaca angka
        # lama kalah.
        harap = _expected_period(a, dm.asset_start(a))
        syarat.update({"depreciated_months": a.get("depreciated_months"),
                       "$or": [{"depreciation_periods": {"$ne": harap}},
                               {f"depreciation_claims.{harap}": {"$lt": _stale_iso()}}]})
    a.update(upd)
    a["monthly_depreciation"] = _first_amount(a)
    _recompute(a)
    a["updated_at"] = now_iso()
    fields = {k: a[k] for k in (*upd.keys(), "monthly_depreciation", "book_value", "status", "updated_at")}
    perubahan: Dict[str, Any] = {"$set": fields}
    if nominal:
        perubahan["$inc"] = {"estimate_rev": 1}
        a["estimate_rev"] = int(a.get("estimate_rev") or 0) + 1
    res = await db.fin_fixed_assets.update_one(syarat, perubahan)
    if not res.matched_count:
        raise AssetError(f"Aset {a.get('number') or asset_id} sedang diproses. Muat ulang.")
    return safe_doc(a)


# ── Jadwal penyusutan (preview straight-line) ────────────────────────────────
def depreciation_schedule(asset: Dict[str, Any],
                          entries: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """G3-E2 — jadwal seluruh umur dari mesin (`depreciation_methods.project`): periode yang punya entri = angka
    entrinya (riwayat), sisanya perkiraan menurut ruas estimasi yang berlaku."""
    posted = {e["period"]: e for e in (entries or [])}
    out = dm.project(asset, entries or [])
    for r in out:
        e = posted.get(r["period"]) or {}
        # PK-23 — "terposting" hanya bila jurnalnya terbit (entri lama tanpa penanda = terbit)
        r["posted"] = bool(e) and e.get("gl_status") in (None, "", "posted", "not_required")
        r["gl_status"] = e.get("gl_status") or ("posted" if e else "")
    return out


# ── Jalankan penyusutan periode (idempotent per asset+period) ────────────────
def _skip_reason(a: Dict[str, Any]) -> str:
    st = a.get("status")
    if st == "transferred":
        return f"sudah dipindahkan ke {(a.get('transfer') or {}).get('to_entity_name') or 'PT lain'}"
    if st == "disposed":
        return "sudah dilepas"
    if st in BUSY_STATUSES:
        return "sedang diproses"
    if st == "fully_depreciated":
        return "sudah habis disusutkan"
    return ""


async def _post_dep_entry(a: Dict[str, Any], entry: Dict[str, Any], *, raise_on_fail: bool = False) -> Dict[str, Any]:
    """JURNAL satu entri penyusutan lewat pintu tahan-gagal; register aset diperbarui HANYA bila jurnalnya terbit."""
    aid, period, amt = a["id"], entry["period"], round(float(entry.get("amount") or 0), 2)
    jr = await gl_service.post_durable(
        "fin_depreciation_entries", entry["id"],
        lambda: gl_service.post_depreciation(
            asset_id=aid, period=period, entity_id=a.get("entity_id", ""), amount=amt, asset_label=_label(a),
            dep_exp_acc=a.get("gl_account_dep_exp", gl_service.ACC_DEP_EXPENSE),
            acc_dep_acc=a.get("gl_account_acc_dep", gl_service.ACC_FA_ACCUM_DEP),
            fixed_codes=tuple(a.get("gl_accounts_fixed") or ()),   # G3-E2 — akun kelompok tidak dialihkan
            date=entry.get("journal_date") or ""),   # PK-22 (FY-02) — tanggal buku periodik yang dicatat di entri
        source_type="fixed_asset_depreciation", source_id=f"{aid}:{period}", raise_on_fail=raise_on_fail)
    if jr["gl_status"] != "posted":
        return {"status": jr["gl_status"], "error": jr["gl_error"]}
    je = await db.journal_entries.find_one({"id": jr["journal_entry_id"]}, {"_id": 0, "id": 1, "number": 1}) or {}
    await db.fin_depreciation_entries.update_one({"id": entry["id"]}, {"$set": {
        "je_id": je.get("id", ""), "je_number": je.get("number", "")}})
    cost = round(float(a.get("acquisition_cost", 0) or 0), 2)
    salvage = round(float(a.get("salvage_value", 0) or 0), 2)
    life = int(a.get("useful_life_months", 0) or 0)
    fresh = await _apply_dep_to_register(a, period, amt, max(round(cost - salvage, 2), 0.0), life)
    return {"status": "posted", "error": "", "fresh": fresh, "amount": amt}


async def repost_depreciation_entry(entry: Dict[str, Any], actor: Optional[Dict[str, Any]] = None) -> None:
    """Jalur Ulang Posting jenis `asset_depreciation`: jurnal entri yang gagal, lalu register diperbarui."""
    a = await db.fin_fixed_assets.find_one({"id": entry.get("asset_id")}, {"_id": 0})
    if not a:
        raise RuntimeError("Aset entri penyusutan ini tidak ditemukan.")
    if a.get("status") in ("transferred", "disposed"):
        raise RuntimeError(f"Aset {a.get('number', '')} {_skip_reason(a)}; penyusutan ini tidak bisa diterbitkan "
                           "lagi. Koreksi lewat jurnal.")
    await _post_dep_entry(a, entry, raise_on_fail=True)


def _estimate_of(a: Dict[str, Any]) -> Dict[str, Any]:
    """Isian estimasi aset saat ini (dipotret di riwayat ubah estimasi)."""
    return {"method": dm.method_of(a), "useful_life_months": int(a.get("useful_life_months") or 0),
            "salvage_value": round(float(a.get("salvage_value") or 0), 2),
            "declining_rate_pct": round(float(a.get("declining_rate_pct") or 0), 4),
            "units_total": round(float(a.get("units_total") or 0), 4)}


async def change_estimate(asset_id: str, payload: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """G3-E2 (14-AT-08) — ubah estimasi PROSPEKTIF: masa manfaat (total sejak mulai), nilai sisa, metode (+ tarif /
    kapasitas) baru berlaku mulai periode berikutnya. Ruas baru: basis = nilai buku sekarang, umur = umur baru − bulan
    yang sudah disusutkan; entri, jurnal, dan register periode lalu tidak disentuh.

    PERIKSA tanpa tulisan (aset bisa dipakai, sudah pernah disusutkan, tidak ada penyusutan belum berjurnal, alasan,
    isian sah) → tulisan bersyarat (status, jumlah bulan tersusut, revisi estimasi sama, periode berikutnya tidak sedang
    diklaim) supaya tidak bertabrakan dengan Jalankan Penyusutan. Isi sama dengan estimasi sekarang = tanpa ruas baru."""
    a = await db.fin_fixed_assets.find_one({"id": asset_id}, {"_id": 0})
    if not a:
        raise AssetError("Aset tidak ditemukan.", 404)
    await _assert_usable(a)
    if a.get("status") not in ("active", "fully_depreciated"):
        raise AssetError(f"Aset {a.get('number') or asset_id} {_skip_reason(a) or 'tidak aktif'}.")
    n = int(a.get("depreciated_months") or 0)
    if n == 0:
        raise AssetError("Aset ini belum pernah disusutkan — ubah masa manfaat, nilai sisa, atau metode langsung di "
                         "data aset.")
    await _assert_no_open_depreciation(a)
    reason = (payload.get("reason") or "").strip()
    if len(reason) < 5:
        raise AssetError("Alasan ubah estimasi wajib diisi (minimal 5 huruf).", 400)
    from core_utils import rupiah
    before = _estimate_of(a)
    cost = round(float(a.get("acquisition_cost") or 0), 2)
    acc = round(float(a.get("accumulated_depreciation") or 0), 2)
    bv = round(cost - acc, 2)
    life = int(payload.get("useful_life_months") or 0) or before["useful_life_months"]
    if life <= n:
        raise AssetError(f"Masa manfaat baru harus lebih dari {n} bulan yang sudah disusutkan.", 400)
    sv = payload.get("salvage_value")
    salvage = round(float(sv), 2) if sv not in (None, "") else before["salvage_value"]
    if salvage < 0 or salvage >= bv:
        raise AssetError(f"Nilai sisa harus ≥ 0 dan lebih kecil dari nilai buku sekarang ({rupiah(bv)}).", 400)
    method = (payload.get("method") or "").strip() or before["method"]
    rate = payload.get("declining_rate_pct")
    rate = (before["declining_rate_pct"] if method == before["method"] else 0) if rate in (None, "") else rate
    units = payload.get("units_total")
    units = (before["units_total"] if method == before["method"] else 0) if units in (None, "") else units
    expected = _expected_period(a, dm.asset_start(a))
    used = dm.used_in_segment(a, {"offset": 0}, expected) if method == "units_of_production" else 0.0
    err = dm.policy_error(method, rate, max(float(units or 0) - used, 0.0), life - n)
    if err:
        raise AssetError(err if method != "units_of_production" or float(units or 0) <= 0 else
                         f"Kapasitas total harus lebih dari pemakaian yang sudah disusutkan ({used:g}).", 400)
    after = {"method": method, "useful_life_months": life, "salvage_value": salvage,
             "declining_rate_pct": round(float(rate or 0), 4) if method == "declining_balance" else 0.0,
             "units_total": round(float(units or 0), 4) if method == "units_of_production" else 0.0}
    if after == before:   # kirim ulang isi yang sama: tidak ada ruas baru
        return await get_asset(asset_id) or {}
    rev = int(a.get("estimate_rev") or 0) + 1
    change = {"rev": rev, "effective_period": expected, "months_done": n, "book_value": bv, "accumulated": acc,
              "units_used": used, "before": before, "after": after, "reason": reason,
              "by": actor.get("name", ""), "at": now_iso()}
    merged = {**a, **after, "estimate_changes": [*(a.get("estimate_changes") or []), change], "estimate_rev": rev}
    if merged.get("status") == "fully_depreciated":
        merged["status"] = "active"   # nilai sisa diturunkan / umur diperpanjang: ada lagi yang disusutkan
    _recompute(merged)
    try:
        nominal = dm.amount_for(merged, expected)
    except dm.NeedsUsage:
        nominal = 0.0
    res = await db.fin_fixed_assets.update_one(
        {"id": asset_id, "status": a.get("status"), "depreciated_months": a.get("depreciated_months"),
         "estimate_rev": a.get("estimate_rev"),
         "$or": [{"depreciation_periods": {"$ne": expected}}, {f"depreciation_claims.{expected}": {"$lt": _stale_iso()}}]},
        {"$push": {"estimate_changes": change},
         "$set": {**after, "estimate_rev": rev, "status": merged["status"], "book_value": merged["book_value"],
                  "monthly_depreciation": nominal, "updated_at": now_iso()}})
    if not res.matched_count:
        raise AssetError(f"Aset {a.get('number') or asset_id} sedang disusutkan untuk {expected}. Muat ulang lalu "
                         "ulangi.")
    return await get_asset(asset_id) or {}


async def record_usage(asset_id: str, period: str, quantity: Any, actor: Dict[str, Any],
                       note: str = "") -> Dict[str, Any]:
    """G3-E2 (O6-1) — unit produksi: catat pemakaian satu periode (jam mesin, meter kain, …). Periode yang sudah
    diklaim/disusutkan terkunci (tulisan bersyarat `depreciation_periods ≠ periode`), jadi angka di entri penyusutan
    dan register tidak bisa bergeser sesudahnya. Tanpa jurnal; jurnalnya lahir saat penyusutan periode itu jalan."""
    from services import periodic_posting
    a = await db.fin_fixed_assets.find_one({"id": asset_id}, {"_id": 0})
    if not a:
        raise AssetError("Aset tidak ditemukan.", 404)
    await _assert_usable(a)
    if dm.method_of(a) != "units_of_production" and dm.segment_at(
            a, int(a.get("depreciated_months") or 0))["method"] != "units_of_production":
        raise AssetError("Aset ini tidak memakai metode unit produksi.", 409)
    period = str(period or "").strip()[:7]
    periodic_posting.assert_period_started(period)   # bentuk TTTT-BB + periode depan ditolak (ValueError → 400)
    mulai = dm.asset_start(a)
    if period < mulai:
        raise AssetError(f"Aset ini mulai disusutkan {mulai}; pemakaian sebelum itu tidak dicatat.", 400)
    try:
        qty = round(float(quantity), 4)
    except (TypeError, ValueError):
        qty = -1.0
    if isinstance(quantity, bool) or qty < 0:
        raise AssetError("Pemakaian harus angka ≥ 0.", 400)
    terkunci = AssetError(f"Pemakaian periode {period} sudah dipakai penyusutan dan tidak bisa diubah.", 409)
    if period in (a.get("depreciation_periods") or []) or period in (a.get("applied_periods") or []):
        raise terkunci
    row = {"quantity": qty, "note": (note or "").strip()[:200], "by": actor.get("name", ""), "at": now_iso()}
    res = await db.fin_fixed_assets.update_one(
        {"id": asset_id, "status": a.get("status"), "depreciation_periods": {"$ne": period},
         "applied_periods": {"$ne": period}},
        # G3-E2 putaran 1 (I-1) — pemakaian = masukan nominal: revisi naik, klaim yang membaca pemakaian lama kalah.
        {"$set": {f"usage.{period}": row, "updated_at": now_iso()}, "$inc": {"estimate_rev": 1}})
    if not res.matched_count:
        raise terkunci
    return await get_asset(asset_id) or {}


async def run_depreciation(period: str, actor: Dict[str, Any],
                           asset_id: Optional[str] = None,
                           scope: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """PK-23 — entri lahir `pending`, jurnal lewat `post_durable`, register sesudah `posted`. Aset yang belum
    berjurnal / sudah pindah / punya penyusutan sebelumnya yang belum berjurnal dilewati beserta alasannya
    (`skipped_assets`); jurnal gagal satu aset tidak menghentikan aset lain (`failed`)."""
    period = (period or tanggal_buku())[:7]
    from services import periodic_posting
    periodic_posting.assert_period_started(period)   # PK-22 (FY-02) — periode depan ditolak
    q: Dict[str, Any] = dict(scope or {})
    if asset_id:
        q["id"] = asset_id   # aset tertentu: status apa pun dibaca supaya alasan lewatnya bisa dilaporkan
    else:
        q["status"] = "active"
    assets = await db.fin_fixed_assets.find(q, {"_id": 0}).to_list(5000)
    # PK-22 (FY-02, K-13) — tanggal buku per PT (hari terakhir periode, atau hari ini menurut
    # `gl.tanggal_jurnal_periodik`); periode tertutup ditolak SEBELUM aset mana pun diklaim (`02` §1 P2).
    tgl_pt: Dict[str, str] = {}
    for eid in sorted({a.get("entity_id", "") for a in assets if a.get("status") == "active"}):
        tgl_pt[eid] = await periodic_posting.journal_date(eid, period)
        await gl_service.preflight_posting(eid, tgl_pt[eid])
    posted: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []
    skipped_assets: List[Dict[str, Any]] = []
    recorded_zero: List[Dict[str, Any]] = []   # G3-E2 — unit produksi berpemakaian 0 (tanpa jurnal)
    skipped = 0
    total = 0.0

    def lewati(a: Dict[str, Any], alasan: str = "") -> None:
        nonlocal skipped
        skipped += 1
        if alasan:
            skipped_assets.append({"asset_id": a["id"], "number": a.get("number", ""), "reason": alasan})

    for a in assets:
        if a.get("status") != "active":
            lewati(a, _skip_reason(a))
            continue
        start = dm.asset_start(a)   # G3-E2 (O6-3) — bulan mulai dipotret aset; aset lama = bulan perolehan
        if period < start:  # belum mulai disusutkan
            lewati(a)
            continue
        if not await acquisition_posted(a):   # PK-23 (FY-01) — aset tanpa jurnal perolehan tidak disusutkan
            lewati(a, "belum berjurnal perolehan — ulangi posting di Posting Gagal dulu")
            continue
        cost = round(float(a.get("acquisition_cost", 0) or 0), 2)
        salvage = round(float(a.get("salvage_value", 0) or 0), 2)
        life = int(a.get("useful_life_months", 0) or 0)
        acc = round(float(a.get("accumulated_depreciation", 0) or 0), 2)
        depreciable = max(round(cost - salvage, 2), 0.0)
        remaining = round(depreciable - acc, 2)
        if remaining <= EPS or a.get("depreciated_months", 0) >= life:
            lewati(a)
            continue
        # Idempotent: sudah ada entry utk periode ini? (G3 D4-ASSET-01: entri ada tapi register belum
        # menerapkannya → terapkan sekarang, jangan dilewati selamanya)
        done = await db.fin_depreciation_entries.find_one({"asset_id": a["id"], "period": period}, {"_id": 0})
        if done:
            st = done.get("gl_status")
            if st == "failed" or (st == "pending" and (done.get("created_at") or "") < _stale_iso()):
                res = await _post_dep_entry(a, done)   # PK-23 — jalankan ulang = ulangi jurnal entri yang gagal
                if res["status"] == "posted":
                    fresh = res["fresh"]
                    total = round(total + res["amount"], 2)
                    posted.append({"asset_id": a["id"], "number": a.get("number", ""), "name": a.get("name", ""),
                                   "amount": res["amount"], "accumulated": fresh.get("accumulated_depreciation"),
                                   "book_value": fresh.get("book_value"), "status": fresh.get("status")})
                else:
                    failed.append({"asset_id": a["id"], "number": a.get("number", ""), "error": res["error"]})
                continue
            if st in (None, "", "posted", "not_required") and period not in (a.get("applied_periods") or []) \
                    and (float(done.get("amount") or 0) > EPS or st == "not_required") \
                    and (a.get("applied_periods") is not None   # G3-E2 — entri nol unit produksi juga diterapkan
                         # G7-T (GJ-08) — penyusutan pertama yang prosesnya mati sebelum masuk register
                         or not (a.get("accumulated_depreciation") or a.get("depreciated_months"))):
                await _apply_dep_to_register(a, period, float(done["amount"]), depreciable, life)
            lewati(a)
            continue
        blocker = await _open_depreciation(a["id"], exclude_period=period)
        if blocker:   # urutan periode dijaga: periode sebelumnya yang belum berjurnal diulang dulu
            lewati(a, f"penyusutan {blocker['period']} belum berjurnal — ulangi di Posting Gagal dulu")
            continue
        # PK-22 (FY-02) — periode harus = periode terakhir disusutkan + 1 bulan (pertama kali: bulan perolehan); periode
        # yang melompat tidak dijurnal, aset masuk `skipped_assets` beserta alasannya.
        harap = _expected_period(a, start)
        if period != harap:
            lewati(a, f"periode melompat — periode berikutnya untuk aset ini {harap}")
            skipped_assets[-1].update({"name": a.get("name", ""), "expected_period": harap})
            continue
        # G3-E2 — nominal dari mesin (metode & ruas estimasi aset), dihitung SEBELUM klaim: unit produksi tanpa
        # pemakaian tercatat dilewati beralasan tanpa meninggalkan klaim.
        try:
            amt = dm.amount_for(a, period)
        except dm.NeedsUsage:
            lewati(a, f"pemakaian {a.get('unit_label') or 'unit'} periode {period} belum dicatat — catat pemakaian dulu")
            continue
        # INV-ATOMIC-01 — CAS per aset; G3 D4-ASSET-01 — klaim macet (>10 menit tanpa entri) boleh diambil alih.
        # G3-E2 — klaim juga bersyarat jumlah bulan tersusut & revisi estimasi yang dibaca: nominal di atas dihitung dari
        # keadaan itu, jadi ubah estimasi / penyusutan lain di antaranya membuat klaim ini kalah (dilewati).
        won = await db.fin_fixed_assets.find_one_and_update(
            {"id": a["id"], "status": a.get("status", "active"),
             "depreciated_months": a.get("depreciated_months"), "estimate_rev": a.get("estimate_rev"),
             "$or": [{"depreciation_periods": {"$ne": period}},
                     {f"depreciation_claims.{period}": {"$lt": _stale_iso()}}]},
            {"$addToSet": {"depreciation_periods": period},
             "$set": {f"depreciation_claims.{period}": now_iso()}},
            projection={"_id": 0, "id": 1})
        if not won:
            lewati(a)
            continue
        seg_method = dm.segment_at(a, int(a.get("depreciated_months") or 0))["method"]
        nol = amt <= EPS and seg_method == "units_of_production"   # pemakaian 0: periode maju tanpa jurnal
        if amt <= EPS and not nol:
            lewati(a)
            continue
        new_acc = round(acc + amt, 2)
        eid = f"depe_{a['id']}_{period}"
        await db.fin_depreciation_entries.update_one({"id": eid}, {"$setOnInsert": {
            "id": eid,
            "asset_id": a["id"], "asset_number": a.get("number", ""),
            "entity_id": a.get("entity_id", ""), "period": period, "amount": amt,
            "accumulated_after": new_acc, "book_value_after": round(cost - new_acc, 2),
            "method": seg_method, "estimate_rev": int(a.get("estimate_rev") or 0),   # G3-E2
            "units": dm.usage_of(a, period) if seg_method == "units_of_production" else None,
            "je_id": "", "je_number": "", "journal_date": tgl_pt.get(a.get("entity_id", ""), ""),   # PK-22
            "gl_status": "not_required" if nol else "pending", "gl_error": "",
            "gl_label": f"{a.get('number', '')} · {period}",
            "created_by": actor.get("name", "system"), "created_at": now_iso(),
        }}, upsert=True)
        if nol:   # entri nol: tidak ada jurnal; register maju satu periode (akumulasi tetap)
            await _apply_dep_to_register(a, period, 0.0, depreciable, life)
            recorded_zero.append({"asset_id": a["id"], "number": a.get("number", ""), "name": a.get("name", "")})
            continue
        entry = await db.fin_depreciation_entries.find_one({"id": eid}, {"_id": 0})
        res = await _post_dep_entry(a, entry)
        if res["status"] != "posted":
            failed.append({"asset_id": a["id"], "number": a.get("number", ""), "error": res["error"]})
            continue
        fresh = res["fresh"]
        total = round(total + res["amount"], 2)
        posted.append({"asset_id": a["id"], "number": a.get("number", ""),
                       "name": a.get("name", ""), "amount": res["amount"],
                       "accumulated": round(float(fresh.get("accumulated_depreciation") or new_acc), 2),
                       "book_value": round(float(fresh.get("book_value") or 0), 2),
                       "status": fresh.get("status", "active")})
    return {"period": period, "posted": len(posted), "skipped": skipped,
            "total_amount": total, "assets": posted, "failed": failed, "skipped_assets": skipped_assets,
            "recorded_zero": recorded_zero}


#: G3-E2 (O6-4) — pelaku entri & jurnal penyusutan otomatis (tampil di riwayat entri: "dibuat oleh").
AUTO_ACTOR = {"id": "system", "name": "Penyusutan otomatis"}


async def auto_status(entity_id: Optional[str]) -> Dict[str, Any]:
    """Status penyusutan otomatis yang berlaku untuk PT (kartu Jalankan Penyusutan menampilkannya)."""
    from services.config_resolver import value_of
    ctx = {"entity_id": entity_id if entity_id and entity_id != "all" else ""}
    return {"enabled": bool(await value_of("aset.penyusutan_otomatis", ctx)),
            "day": int(await value_of("aset.tanggal_penyusutan_otomatis", ctx))}


async def job_depreciation_auto() -> Dict[str, Any]:
    """G3-E2 (O6-4) — job penjadwal harian `depreciation_auto`: untuk tiap PT aktif yang menyalakan
    `aset.penyusutan_otomatis` (bawaan mati) dan hari ini (WIB) ≥ `aset.tanggal_penyusutan_otomatis` (bawaan 1),
    jalankan penyusutan BULAN LALU lewat `run_depreciation` yang sama dengan tombol: idempoten per aset × periode
    (dijalankan tiap hari = tidak ada jurnal kedua), bertanggal akhir periode (P8), periode tertutup ditolak sebelum
    klaim apa pun (P2) dan PT lain tetap jalan, jurnal gagal tercatat di Posting Gagal dan diulang di run berikutnya.
    Hanya bulan lalu: aset yang periodenya tertinggal dilewati beralasan "periode melompat" (dikejar manual)."""
    from core_utils import rupiah
    from services import alert_service
    from services.config_resolver import value_of
    hari_ini = tanggal_buku()
    period = dm.add_months(hari_ini[:7], -1)
    hari = int(hari_ini[8:10])
    bagian: List[str] = []
    dijurnal = gagal = 0
    for eid in sorted(await alert_service._active_entities()):
        ctx = {"entity_id": eid}
        if not await value_of("aset.penyusutan_otomatis", ctx):
            continue
        nama = await _entity_name(eid)
        tanggal = int(await value_of("aset.tanggal_penyusutan_otomatis", ctx))
        if hari < tanggal:
            bagian.append(f"{nama}: menunggu tanggal {tanggal}")
            continue
        try:
            res = await run_depreciation(period, AUTO_ACTOR, scope={"entity_id": {"$in": [eid]}})
        except gl_service.ClosedPeriodError:
            bagian.append(f"{nama}: periode {period} ditutup — tidak disusutkan")
            continue
        except ValueError as exc:
            bagian.append(f"{nama}: {exc}")
            gagal += 1   # G1-I (X1-15)
            continue
        dijurnal += res["posted"]
        gagal += len(res["failed"])
        teks = f"{nama}: {res['posted']} aset dijurnal ({rupiah(res['total_amount'])}), {res['skipped']} dilewati"
        if res["failed"]:
            teks += f", {len(res['failed'])} gagal (lihat Posting Gagal)"
        bagian.append(teks)
    if not bagian:
        return {"created": 0, "scanned": 0, "detail": "Tidak ada PT yang menyalakan penyusutan otomatis."}
    return {"created": dijurnal, "scanned": len(bagian), "gagal": gagal,
            "detail": f"Penyusutan {period} — " + " · ".join(bagian)}


def _expected_period(a: Dict[str, Any], start: str) -> str:
    """PK-22 — periode penyusutan berikutnya yang sah: `last_depreciation_period` + 1 bulan; aset lama tanpa field itu
    tetapi sudah disusutkan → bulan perolehan + jumlah bulan tersusut; belum pernah → bulan perolehan."""
    last = str(a.get("last_depreciation_period") or "")[:7]
    if last:
        return _add_months(last, 1)
    n = int(a.get("depreciated_months", 0) or 0)
    return _add_months(start, n) if n > 0 else start


# ── Disposal (gain/loss) ─────────────────────────────────────────────────────
async def _apply_dep_to_register(a: Dict[str, Any], period: str, amt: float, depreciable: float,
                                 life: int) -> Dict[str, Any]:
    """G3 D4-ASSET-01/02 — register diperbarui ATOMIK (pipeline $add) & tepat sekali per periode
    (`applied_periods`), sehingga run Jan/Feb bersamaan tidak saling menimpa akumulasi. PK-23 (FY-05) — status hanya
    berubah `active` → `fully_depreciated`; status lain (mis. klaim pindah) tidak ditimpa."""
    await db.fin_fixed_assets.update_one(
        {"id": a["id"], "applied_periods": {"$ne": period}},
        [{"$set": {"accumulated_depreciation": {"$round": [{"$add": [{"$ifNull": ["$accumulated_depreciation", 0]}, amt]}, 2]},
                   "depreciated_months": {"$add": [{"$ifNull": ["$depreciated_months", 0]}, 1]},
                   "applied_periods": {"$concatArrays": [{"$ifNull": ["$applied_periods", []]}, [period]]},
                   "last_depreciation_period": {"$max": [{"$ifNull": ["$last_depreciation_period", ""]}, period]},
                   "updated_at": now_iso()}},
         {"$set": {"book_value": {"$round": [{"$subtract": [{"$ifNull": ["$acquisition_cost", 0]}, "$accumulated_depreciation"]}, 2]},
                   "status": {"$cond": [{"$and": [{"$eq": ["$status", "active"]},
                                                  {"$or": [{"$gte": ["$accumulated_depreciation", depreciable - EPS]},
                                                           {"$gte": ["$depreciated_months", life]}]}]},
                                         "fully_depreciated", "$status"]}}}])
    return await db.fin_fixed_assets.find_one({"id": a["id"]}, {"_id": 0}) or {}


def _dasar_pelepasan(a: Dict[str, Any], intent: Dict[str, Any]) -> Dict[str, Any]:
    """Isian `gl_service.baris_pelepasan` dari aset + niat pelepasan (satu sumber untuk PERIKSA dan jurnal). G6-C —
    porsi sebagian (`intent.porsi`) memakai biaya & akumulasi yang dilepas, bukan seluruh aset."""
    porsi = intent.get("porsi") or {}
    cost = round(float(porsi.get("cost", a.get("acquisition_cost", 0)) or 0), 2)
    acc = round(float(porsi.get("accumulated", a.get("accumulated_depreciation", 0)) or 0), 2)
    return {"acquisition_cost": cost, "accumulated": acc, "proceeds": float(intent.get("proceeds") or 0),
            "asset_acc": a.get("gl_account_asset", DEFAULT_ASSET_ACC),
            "acc_dep_acc": a.get("gl_account_acc_dep", gl_service.ACC_FA_ACCUM_DEP),
            "fixed_codes": tuple(a.get("gl_accounts_fixed") or ()),   # G3-E2
            "label": _label(a), "ppn_amount": float(intent.get("ppn_amount") or 0),
            "cash_acc": intent.get("cash_account") or "", "receivable_acc": intent.get("receivable_account") or ""}


async def _durable_disposal(a: Dict[str, Any], intent: Dict[str, Any]) -> Dict[str, Any]:
    """JURNAL pelepasan lewat pintu tahan-gagal (status di `disposal_gl_status`); gagal → melempar."""
    sid = intent.get("source_id") or a["id"]
    return await gl_service.post_durable(
        "fin_fixed_assets", a["id"],
        lambda: gl_service.post_asset_disposal(asset_id=a["id"], entity_id=a.get("entity_id", ""),
                                               date=intent.get("date") or "", source_id=sid,
                                               **_dasar_pelepasan(a, intent)),
        source_type="fixed_asset_disposal", source_id=sid, field="disposal_gl_status", raise_on_fail=True)


async def _finish_disposal(a: Dict[str, Any], intent: Dict[str, Any], jr: Dict[str, Any]) -> Dict[str, Any]:
    dasar = _dasar_pelepasan(a, intent)
    book_value = round(dasar["acquisition_cost"] - dasar["accumulated"], 2)
    proceeds = round(float(intent.get("proceeds") or 0), 2)
    gain_loss = round(proceeds - book_value, 2)
    sid = intent.get("source_id") or a["id"]
    je = jr.get("journal") or await db.journal_entries.find_one(
        {"source_type": "fixed_asset_disposal", "source_id": sid, "status": {"$ne": "void"}},
        {"_id": 0, "id": 1, "number": 1}) or {}
    terima = round(proceeds + float(intent.get("ppn_amount") or 0), 2)
    piutang = terima if intent.get("payment") == "piutang" else 0.0
    disposal = {
        "date": intent.get("date") or tanggal_buku(), "proceeds": proceeds, "book_value": book_value,
        "gain_loss": gain_loss, "result": "gain" if gain_loss > EPS else ("loss" if gain_loss < -EPS else "impas"),
        "je_id": je.get("id", ""), "je_number": je.get("number", ""),
        "note": intent.get("note") or "", "by": intent.get("by") or "system", "at": now_iso(),
        # G6-C (AT-2, 14-AT-11) — dokumen pelepasan: pembeli, cara terima, kas berekening / piutang, PPN keluaran
        "buyer_name": intent.get("buyer_name") or "", "customer_id": intent.get("customer_id") or "",
        "payment": intent.get("payment") or ("tanpa" if proceeds <= EPS else "kas_lama"),
        "bank_account_id": intent.get("account_id") or "", "cash_txn_id": intent.get("cash_txn_id") or "",
        "tax_mode": intent.get("tax_mode") or "non_ppn", "ppn_amount": round(float(intent.get("ppn_amount") or 0), 2),
        "tax_snapshot": intent.get("tax_snapshot") or {}, "total_received": terima,
        "receivable_account": intent.get("receivable_account") or "", "receivable": piutang, "received": 0.0,
        "receivable_outstanding": piutang, "receipts": [], "source_id": sid,
        "susut_otomatis": list(intent.get("susut_otomatis") or []),   # G6-C (14-AT-16) — periode disusutkan dulu
    }
    if intent.get("cash_txn_id") and je.get("id"):   # tautan kas pelepasan → jurnal induknya (`02` L8)
        await db.cash_transactions.update_one({"id": intent["cash_txn_id"], "journal_entry_id": {"$in": ["", None]}},
                                              {"$set": {"journal_entry_id": je["id"]}})
    if intent.get("porsi"):   # G6-C — pelepasan sebagian: aset tetap dipakai dengan nilai sisanya
        return await _selesai_sebagian(a, intent, disposal)
    await db.fin_fixed_assets.update_one({"id": a["id"], "status": "disposing"}, {
        "$set": {"status": "disposed", "disposal": disposal, "updated_at": now_iso()},
        "$unset": {"disposal_intent": ""}})
    a = {**a, "status": "disposed", "disposal": disposal}
    a.pop("disposal_intent", None)
    return safe_doc(a)


async def _rencana_pelepasan(a: Dict[str, Any], proceeds: float, ddate: str, dok: Dict[str, Any]) -> Dict[str, Any]:
    """G6-C (AT-2, 14-AT-11) — PERIKSA dokumen pelepasan tanpa tulisan → isian niat: cara terima (`kas` berekening /
    `piutang` pelepasan / `tanpa` bila hasil 0), pembeli (wajib bila ada hasil), PPN keluaran (tarif PT pada tanggal
    lepas; PT bukan PKP → ditolak), rekening (`cash_ledger.periksa_rekening`), akun piutang (Pemetaan Akun, H4)."""
    from services import cash_ledger
    from services import gl_mapping_service as glm
    ent = a.get("entity_id") or DEFAULT_ENTITY_ID
    # G6-C putaran perbaikan 1 — bawaan brief: hasil > 0 tanpa pilihan = `kas` (rekening tetap wajib, diperiksa di bawah)
    payment = str(dok.get("payment") or "").strip() or "kas"
    if proceeds <= EPS:
        payment = "tanpa"
    elif payment not in ("kas", "piutang"):
        raise AssetError("Pilih cara terima hasil pelepasan: masuk ke rekening kas/bank, atau piutang pembeli.", 400)
    buyer = str(dok.get("buyer_name") or "").strip()[:120]
    cust = str(dok.get("customer_id") or "").strip()
    if cust:
        c = await db.customers.find_one({"id": cust}, {"_id": 0, "name": 1}) or {}
        if not c:
            raise AssetError("Pelanggan pembeli tidak ditemukan.", 400)
        buyer = buyer or c.get("name") or ""
    if proceeds > EPS and len(buyer) < 3:
        raise AssetError("Isi nama pembeli aset (minimal 3 huruf).", 400)
    tax_mode = str(dok.get("tax_mode") or "non_ppn").strip()
    if tax_mode not in ("non_ppn", "ppn"):
        raise AssetError("Jenis pajak pelepasan harus tanpa PPN atau dengan PPN.", 400)
    ppn, potret = 0.0, {}
    if tax_mode == "ppn":
        from services import tax_config_service as tcs
        from services.config_resolver import saat_tanggal
        from services.config_service import ppn_breakdown
        if proceeds <= EPS:
            raise AssetError("PPN pelepasan hanya untuk pelepasan yang ada hasilnya.", 400)
        potret = tcs.potret(await tcs.tax_settings(ent, saat_tanggal(ddate)))
        tarif = float(potret.get("ppn_rate") or 0)
        if tarif <= 0 or not potret.get("is_pkp", True):
            raise AssetError(f"PT ini bukan PKP pada {ddate} (tarif PPN 0) — pelepasan dicatat tanpa PPN.", 400)
        ppn = float(ppn_breakdown(proceeds, tarif, "excluded", True, bool(potret.get("dpp_nilai_lain")),
                                  aturan=potret)["ppn_amount"])
    out: Dict[str, Any] = {"payment": payment, "buyer_name": buyer, "customer_id": cust, "tax_mode": tax_mode,
                           "ppn_amount": round(ppn, 2), "tax_snapshot": potret, "cash_account": "", "account_id": "",
                           "cash_type": "", "receivable_account": ""}
    if payment == "kas":
        acc_id = str(dok.get("bank_account_id") or "").strip()
        if not acc_id:
            raise AssetError("Pilih rekening kas/bank penerima hasil pelepasan.", 400)
        try:
            rek = await cash_ledger.periksa_rekening(ent, acc_id, "")
        except cash_ledger.CashRejected as exc:
            raise AssetError(str(exc.detail), exc.status_code) from exc
        out.update({"cash_account": rek["account_code"], "account_id": rek["account_id"], "cash_type": rek["cash_type"]})
    elif payment == "piutang":
        r = await glm.resolve("aset.piutang_pelepasan", ent)
        if r["source"] not in ("entity", "global") or not r.get("account_code"):
            raise AssetError(f"Akun piutang pelepasan aset belum ditetapkan di Pemetaan Akun {await _entity_name(ent)}. "
                             "Minta Finance memetakannya di Pengaturan › Keuangan & Pajak › Pemetaan Akun.", 409)
        out["receivable_account"] = r["account_code"]
    return out


def _porsi_pelepasan(a: Dict[str, Any], dok: Dict[str, Any], rencana: Dict[str, Any]) -> Dict[str, Any]:
    # `rencana` = isian cara terima (`payment`) — diperiksa SEBELUM pemetaan akun piutang (isian salah → 400 dulu)
    """G6-C (AT-2, 14-AT-11) — porsi pelepasan sebagian (tanpa tulisan). `portion_pct` kosong/100 = seluruh aset ({}).
    0 < p < 100 → biaya, akumulasi, dan nilai sisa yang dilepas = p % (sen), kejadian ke-n (`<aset>:lepas:<n>`, P4)."""
    raw = dok.get("portion_pct")
    if raw in (None, ""):
        return {}
    try:
        p = round(float(raw), 4)
    except (TypeError, ValueError) as exc:
        raise AssetError("Porsi pelepasan harus angka persen.", 400) from exc
    if p <= 0 or p > 100:
        raise AssetError("Porsi pelepasan harus lebih dari 0 dan paling banyak 100 %.", 400)
    if p >= 100:
        return {}
    if rencana.get("payment") == "piutang":
        raise AssetError("Pelepasan sebagian secara piutang belum didukung — terima hasilnya ke rekening, atau lepas "
                         "seluruh aset.", 400)
    n = len(a.get("disposals") or []) + 1
    f = p / 100.0
    return {"pct": p, "no": n, "source_id": f"{a['id']}:lepas:{n}", "seq": str(n),
            "cost": round(float(a.get("acquisition_cost") or 0) * f, 2),
            "accumulated": round(float(a.get("accumulated_depreciation") or 0) * f, 2),
            "salvage": round(float(a.get("salvage_value") or 0) * f, 2)}


PESAN_LEPAS_TERTAHAN = ("Pelepasan aset {nomor} sudah berjalan sebagian (kas hasilnya sudah tercatat atau jurnalnya "
                        "gagal) — selesaikan di Keuangan › Posting Gagal › Pelepasan Aset dengan isian yang sama. "
                        "Lepas baru tidak mengambil alih pelepasan ini.")


REF_KAS_LEPAS = "fixed_asset_disposal"


def _id_kas_lepas(asset_id: str, seq: str = "") -> str:
    """Id TETAP kas hasil pelepasan (`cash_ledger.cash_id`). Tinjauan akhir G6 (kursi tutup M-1) — ditulis ke niat dalam
    tulisan klaim `disposing`, SEBELUM kas dibuat (niat sebelum efek), sehingga proses yang mati di antara kas tersimpan
    dan penanda tidak lagi meninggalkan kas yatim."""
    from services import cash_ledger
    return cash_ledger.cash_id(REF_KAS_LEPAS, asset_id, "in", seq or "")


def _id_kas_niat(a: Dict[str, Any]) -> str:
    """Id kas hasil menurut niat: penandanya, atau — niat lama yang penandanya ditulis SESUDAH kas — id tetap bila cara
    terimanya kas. Kosong = pelepasan tanpa kas masuk."""
    n = a.get("disposal_intent") or {}
    if n.get("cash_txn_id"):
        return str(n["cash_txn_id"])
    return _id_kas_lepas(a["id"], n.get("seq") or "") if n.get("payment") == "kas" else ""


async def _kas_tersimpan(kas_id: str) -> bool:
    return bool(kas_id) and bool(await db.cash_transactions.find_one({"id": kas_id, "status": {"$ne": "void"}},
                                                                     {"_id": 0, "id": 1}))


async def _lepas_berefek(a: Dict[str, Any]) -> bool:
    """Aset `disposing` yang niatnya sudah punya efek — kas hasil TERSIMPAN (tidak batal) di id kas niat — atau jurnalnya
    gagal. Tinjauan akhir G6 M-1 — id kas ditulis ke niat sebelum kas dibuat, jadi penanda saja belum berarti kas ada
    (klaim basi tanpa kas tersimpan tetap boleh diambil alih). Niat lama tanpa penanda yang kasnya tersimpan di id tetap
    ditandai di sini supaya tampil di Posting Gagal (`posting_registry` `fixed_asset_disposal`)."""
    if a.get("disposal_gl_status") == "failed":
        return True
    kid = _id_kas_niat(a)
    if not await _kas_tersimpan(kid):
        return False
    niat = a.get("disposal_intent") or {}
    if not niat.get("cash_txn_id"):
        await db.fin_fixed_assets.update_one({"id": a["id"], "status": "disposing", "disposal_intent.at": niat.get("at")},
                                             {"$set": {"disposal_intent.cash_txn_id": kid}})
    return True


async def _kas_pelepasan(a: Dict[str, Any], intent: Dict[str, Any], actor: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """EFEK kas masuk berekening hasil pelepasan DI id kas niat (satu kas per pelepasan; jurnalnya = jurnal pelepasan,
    `journal_by_parent`). Idempoten per id: Lepas dan Ulang dari Posting Gagal memakai kas yang SAMA. → dokumen kas;
    kas tersimpan tetapi jurnal kasnya gagal (`CashPostingError`) → dokumen kas itu (efek sudah ada)."""
    from services import cash_ledger
    try:
        return await cash_ledger.create_cash(
            entity_id=a.get("entity_id") or DEFAULT_ENTITY_ID, direction="in",
            amount=round(float(intent.get("proceeds") or 0) + float(intent.get("ppn_amount") or 0), 2),
            ref_type=REF_KAS_LEPAS, ref_id=a["id"], seq=intent.get("seq") or "", txn_id=intent["cash_txn_id"],
            account_id=intent["account_id"], cash_type=intent["cash_type"], txn_date=intent["date"],
            category="pelepasan aset tetap",
            description=f"Hasil pelepasan aset {_label(a)} — {intent.get('buyer_name') or ''}".strip(),
            actor=(actor or {}).get("name") or intent.get("by") or "system",
            journal_by_parent=f"fixed_asset_disposal:{intent['source_id']}")
    except cash_ledger.CashPostingError as exc:
        if not (exc.txn or {}).get("id"):
            raise
        return exc.txn


async def dispose_asset(asset_id: str, proceeds: float, actor: Dict[str, Any],
                        date: str = "", note: str = "", *, dokumen: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """PK-23 — PERIKSA (status, jurnal perolehan, penyusutan terbuka, periode) → klaim `disposing` bersyarat status
    lama → jurnal `post_asset_disposal` (pintu tahan-gagal) → `disposed`. Jurnal gagal → status dikembalikan, 409.
    G6-C (AT-2) — `dokumen` {payment, bank_account_id, buyer_name, customer_id, tax_mode}: hasil > 0 wajib berdokumen;
    kas masuk berekening lahir lewat pembuat kas satu pintu (jurnalnya = jurnal pelepasan). Bila kas sudah lahir dan
    jurnal pelepasan gagal, aset tetap `disposing` + `disposal_gl_status=failed` (Ulang dari Posting Gagal) — kas tidak
    pernah yatim."""
    a = await db.fin_fixed_assets.find_one({"id": asset_id}, {"_id": 0})
    if not a:
        raise ValueError("Aset tidak ditemukan.")
    if a.get("status") == "disposed":
        raise ValueError("Aset sudah dilepas (disposed).")
    proceeds = round(float(proceeds or 0), 2)
    if proceeds < 0:
        raise ValueError("Nilai jual/proceeds tidak boleh negatif.")
    status_lama = a.get("status")
    syarat: Dict[str, Any] = {"id": asset_id, "status": status_lama}
    lama = a.get("disposal_intent") or {}
    if status_lama == "disposing" and await _lepas_berefek(a):
        # G6-C putaran perbaikan 1 (T9) — niat yang sudah punya efek (kas hasil lahir) atau jurnalnya gagal TIDAK
        # diambil alih (dulu: niat ditimpa → kas yatim / jurnal tanpa kas); diselesaikan dengan niat yang sama.
        raise AssetError(PESAN_LEPAS_TERTAHAN.format(nomor=a.get("number") or asset_id), 409)
    if status_lama == "disposing" and (lama.get("at") or "") < _stale_iso():
        # klaim lepas yang macet TANPA efek (proses mati sebelum kas/jurnal/pengembalian) diambil alih
        status_lama = lama.get("prev_status") or "active"
        syarat = {"id": asset_id, "status": "disposing", "disposal_intent.at": lama.get("at")}
        a = {**a, "status": status_lama}
    await _assert_usable(a)
    await _assert_no_open_depreciation(a)
    ddate = tanggal_buku(date or "")
    await _preflight_period(a.get("entity_id") or DEFAULT_ENTITY_ID, ddate)
    dok = dict(dokumen or {})
    porsi = _porsi_pelepasan(a, dok, dok)                                     # G6-C — pelepasan sebagian
    rencana = await _rencana_pelepasan(a, proceeds, ddate, dok)               # G6-C — tanpa tulisan
    # G6-C (14-AT-16) — periode yang disusutkan dulu (s.d. bulan lepas); PERIKSA periodenya tanpa tulisan
    susut = await _rencana_susut_lepas(a, ddate) if syarat.get("status") == "active" else []

    def _niat() -> Dict[str, Any]:
        return {"prev_status": status_lama, "proceeds": proceeds, "date": ddate, "note": (note or "").strip(),
                "by": actor.get("name", "system"), "at": now_iso(), **rencana,
                "source_id": porsi.get("source_id") or asset_id, "seq": porsi.get("seq") or "",
                # tinjauan akhir G6 M-1 — id kas hasil ditetapkan di niat (klaim) SEBELUM kas dibuat
                "cash_txn_id": _id_kas_lepas(asset_id, porsi.get("seq") or "") if rencana["payment"] == "kas" else "",
                **({"porsi": porsi} if porsi else {}), **({"susut_otomatis": susut} if susut else {})}
    intent = _niat()
    try:   # G6-C — baris jurnal yang akan terbit diperiksa sebelum klaim (akun aktif, pemetaan, periode)
        await gl_service.preflight_pelepasan(entity_id=a.get("entity_id") or DEFAULT_ENTITY_ID, date=ddate,
                                             **_dasar_pelepasan(a, intent))   # baris kas hanya bila cara terima kas
    except gl_service.ClosedPeriodError as exc:
        raise AssetError(f"{await _entity_name(a.get('entity_id') or '')}: {exc}", 409) from exc
    except ValueError as exc:
        raise AssetError(f"Aset {a.get('number') or asset_id} belum bisa dilepas: {exc}. Tidak ada yang berubah.",
                         409) from exc
    if susut:   # semua PERIKSA lolos → penyusutan s.d. bulan lepas dulu, lalu nilai yang dilepas dihitung ulang
        await _jalankan_susut_lepas(a, susut, actor)
        a = await db.fin_fixed_assets.find_one({"id": asset_id}, {"_id": 0}) or a
        syarat = {"id": asset_id, "status": a.get("status")}
        porsi = _porsi_pelepasan(a, dok, dok)
        intent = _niat()
        try:   # putaran perbaikan 1 — baris jurnal dari nilai SESUDAH susut (laba ↔ rugi bisa bergeser) diperiksa lagi
            await gl_service.preflight_pelepasan(entity_id=a.get("entity_id") or DEFAULT_ENTITY_ID, date=ddate,
                                                 **_dasar_pelepasan(a, intent))
        except ValueError as exc:
            raise AssetError(f"Aset {a.get('number') or asset_id} belum bisa dilepas: {exc}. Penyusutan bulan lepas "
                             "sudah tercatat; pelepasan belum.", 409) from exc
    # G6-C — penyusutan / ubah estimasi di sela baca & klaim → klaim kalah (nilai yang dilepas dihitung dari bacaan ini)
    syarat.update({"depreciated_months": a.get("depreciated_months"), "estimate_rev": a.get("estimate_rev")})
    won = await db.fin_fixed_assets.find_one_and_update(
        syarat, {"$set": {"status": "disposing", "disposal_intent": intent, "disposal_gl_status": "pending",
                          "updated_at": now_iso()}}, projection={"_id": 0, "id": 1})
    if not won:
        raise AssetError(f"Aset {a.get('number') or asset_id} sedang diproses. Muat ulang.")
    if intent["payment"] == "kas":   # G6-C — EFEK: kas masuk berekening di id kas niat (tinjauan akhir G6 M-1)
        try:
            await _kas_pelepasan(a, intent, actor)
        except Exception as exc:  # noqa: BLE001 — kas ditolak/gagal sebelum tersimpan: pelepasan batal utuh
            if await _kas_tersimpan(intent["cash_txn_id"]):   # kas sempat tersimpan: efek ada, selesaikan dari Posting Gagal
                raise AssetError(PESAN_LEPAS_TERTAHAN.format(nomor=a.get("number") or asset_id), 409) from exc
            await db.fin_fixed_assets.update_one({"id": asset_id, "status": "disposing"}, {
                "$set": {"status": status_lama, "updated_at": now_iso()},
                "$unset": {"disposal_intent": "", "disposal_gl_status": ""}})
            raise AssetError(f"Kas hasil pelepasan belum bisa dicatat: {getattr(exc, 'detail', None) or exc}. Aset "
                             "tidak dilepas.", 409) from exc
    try:
        jr = await _durable_disposal(a, intent)
    except Exception as exc:  # noqa: BLE001 — jurnal gagal: pelepasan dibatalkan utuh (status lama kembali)
        if intent.get("cash_txn_id"):   # G6-C — kas sudah lahir: tetap `disposing`, ulang dari Posting Gagal
            raise AssetError(f"Jurnal pelepasan gagal: {str(exc)[:300]}. Kas hasilnya sudah tercatat; ulang posting "
                             "pelepasan ini di Posting Gagal.", 409) from exc
        await db.fin_fixed_assets.update_one({"id": asset_id, "status": "disposing"}, {
            "$set": {"status": status_lama, "updated_at": now_iso()},
            "$unset": {"disposal_intent": "", "disposal_gl_status": "", "disposal_gl_error": "",
                       "disposal_gl_failed_at": "", "disposal_journal_entry_id": ""}})
        raise AssetError(f"Jurnal pelepasan gagal: {str(exc)[:300]}. Aset tidak dilepas; perbaiki penyebabnya lalu "
                         f"ulangi.", 409) from exc
    return await _finish_disposal(a, intent, jr)


async def resume_disposal(a: Dict[str, Any], actor: Optional[Dict[str, Any]] = None) -> None:
    """Jalur Ulang Posting jenis `fixed_asset_disposal`: pelepasan yang macet di `disposing` dengan jurnal gagal
    (pengembalian status tidak sempat ditulis) diselesaikan dari niat yang tersimpan."""
    intent = a.get("disposal_intent") or {}
    if a.get("status") != "disposing" or not intent:
        raise RuntimeError("Aset ini tidak sedang dilepas.")
    if a.get("disposal_gl_status") != "failed" and (intent.get("at") or "") >= _stale_iso():
        # G6-C putaran perbaikan 1 — kas sudah lahir tetapi jurnal belum dicoba: proses Lepas mungkin masih menjurnal
        raise RuntimeError("Pelepasan ini sedang diproses (kas hasilnya baru tercatat). Coba lagi beberapa menit lagi.")
    if intent.get("payment") == "kas":
        # Tinjauan akhir G6 M-1 — kas yang SAMA (id kas niat) dipastikan ada sebelum jurnal: proses yang mati sebelum kas
        # tersimpan dilanjutkan dengan membuatnya; yang sudah tersimpan dipakai apa adanya (idempoten per id).
        from services import cash_ledger
        kid = _id_kas_niat(a)
        if kid != intent.get("cash_txn_id"):   # niat lama tanpa penanda
            intent = {**intent, "cash_txn_id": kid}
            await db.fin_fixed_assets.update_one({"id": a["id"], "status": "disposing"},
                                                 {"$set": {"disposal_intent.cash_txn_id": kid}})
        try:
            await _kas_pelepasan(a, intent, actor)
        except cash_ledger.CashRejected as exc:
            raise RuntimeError(f"Kas hasil pelepasan belum bisa dicatat: {exc.detail}") from exc
    await _finish_disposal(a, intent, await _durable_disposal(a, intent))


# ── Pindah antar-PT: `services/fixed_asset_transfer_service.py` (PK-23 · FY-04) ─────────────────────────────────────


# ── Ringkasan KPI ────────────────────────────────────────────────────────────
async def summary(scope: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    rows = await db.fin_fixed_assets.find(dict(scope or {}), {"_id": 0}).to_list(5000)
    # FASE E-7 (E7g) — aset yang SUDAH PINDAH ke badan usaha lain BUKAN milik badan usaha
    # ini lagi. Dulu hanya `disposed` yang dikeluarkan, sehingga buku penjual mengaku
    # masih memegang Rp 420 jt aset yang fisik & haknya sudah berpindah (dan nilai buku
    # barisnya sudah 0). Untuk urusan angka, mengaku punya yang tidak dipunya itu cacat.
    gone = {"disposed", "transferred", STATUS_BATAL, STATUS_ADP}   # G6-C — ADP dihitung terpisah, batal tidak
    owned = [r for r in rows if r.get("status") not in gone]
    adp = [r for r in rows if r.get("status") == STATUS_ADP]
    gross = round(sum(float(r.get("acquisition_cost", 0) or 0) for r in owned), 2)
    accum = round(sum(float(r.get("accumulated_depreciation", 0) or 0) for r in owned), 2)
    net = round(gross - accum, 2)
    disposed = [r for r in rows if r.get("status") == "disposed"]
    transferred = [r for r in rows if r.get("status") == "transferred"]
    disposal_gain = round(sum(float((r.get("disposal") or {}).get("gain_loss", 0) or 0) for r in disposed)
                          + sum(float(d.get("gain_loss") or 0) for r in rows for d in r.get("disposals") or []), 2)
    # Nilai buku saat berpindah + apakah pembayarannya sudah dicatat — supaya layar bisa
    # menagih "utang antar-PT atas aset yang belum dibayar" tanpa menghitung ulang.
    tr_book = round(sum(float((r.get("transfer") or {}).get("book_value", 0) or 0) for r in transferred), 2)
    tr_unsettled = [r for r in transferred if not (r.get("transfer") or {}).get("settled")]
    return {
        "count": len(rows), "active": len(owned),
        "fully_depreciated": sum(1 for r in owned if r.get("status") == "fully_depreciated"),
        "disposed": len(disposed),
        "transferred": len(transferred),
        "transferred_book_value": tr_book,
        "transferred_unsettled": len(tr_unsettled),
        "gross_cost": gross, "accumulated_depreciation": accum, "net_book_value": net,
        "disposal_gain_loss": disposal_gain, "generated_at": now_iso(),
        "in_progress": len(adp),   # G6-C — aset dalam penyelesaian (belum disusutkan)
        "in_progress_cost": round(sum(float(r.get("acquisition_cost", 0) or 0) for r in adp), 2),
    }


# ── G6-C (AT-2) — aset dari baris tagihan biaya & aset dalam penyelesaian ────────────────────────────────────────────
JENIS_BARIS_ASET = ("aset", "aset_dp")


async def akun_baris_tagihan(entity_id: str, it: Dict[str, Any]) -> Dict[str, Any]:
    """PERIKSA baris tagihan biaya berjenis `aset` / `aset_dp` tanpa tulisan → {account_code, aset}. `aset`: akun debit
    = akun aset kelompok kategori PT (kategori aktif wajib). `aset_dp`: akun debit = Pemetaan Akun
    `aset.dalam_penyelesaian` (tanpa bawaan, H4 → 409 berpesan sampai dipetakan); `adp_id` = ADP yang sudah ada di PT
    (masih dalam penyelesaian), kosong = ADP baru (kategori + nama)."""
    from services import gl_mapping_service as glm
    jenis = it.get("jenis")
    nama = str(it.get("asset_name") or it.get("description") or "").strip()[:120]
    if jenis == "aset":
        pol = await _category_for(entity_id, it.get("category") or "")
        akun = (await group_accounts(entity_id, pol.get("kelompok") or ""))["asset"]
        if not akun:
            raise AssetError(f'Akun aset kategori "{pol["nama"]}" belum ditetapkan di Pemetaan Akun.', 409)
        await _check_asset_account(entity_id, akun)
        await lokasi_sah(str(it.get("location_id") or "").strip())
        return {"account_code": akun, "aset": {"category": pol["nama"], "name": nama,
                                               "serial_number": str(it.get("serial_number") or "").strip()[:60],
                                               "location_id": str(it.get("location_id") or "").strip(),
                                               "holder_name": str(it.get("holder_name") or "").strip()[:80]}}
    r = await glm.resolve(KUNCI_ADP, entity_id)
    akun = r.get("account_code") or ""
    if r["source"] not in ("entity", "global") or not akun:
        raise AssetError(f"Akun aset dalam penyelesaian belum ditetapkan di Pemetaan Akun {await _entity_name(entity_id)}. "
                         "Minta Finance memetakannya di Pengaturan › Keuangan & Pajak › Pemetaan Akun.", 409)
    a = (await gl_service.effective_accounts([akun], entity_id)).get(akun) or {}
    if not a or a.get("is_active") is False or a.get("is_postable") is False:
        raise AssetError(f"Akun aset dalam penyelesaian {akun} tidak aktif atau tidak bisa diposting di PT ini.", 409)
    adp_id = str(it.get("adp_id") or "").strip()
    if adp_id:
        adp = await db.fin_fixed_assets.find_one({"id": adp_id}, {"_id": 0}) or {}
        if adp.get("entity_id") != entity_id or adp.get("status") != STATUS_ADP:
            raise AssetError("Aset dalam penyelesaian yang dipilih tidak ada di PT ini atau sudah diselesaikan.", 400)
        return {"account_code": akun, "aset": {"adp_id": adp_id, "category": adp.get("category", ""),
                                               "name": adp.get("name", "")}}
    pol = await _category_for(entity_id, it.get("category") or "")
    return {"account_code": akun, "aset": {"adp_id": "", "category": pol["nama"], "name": nama}}


def _ref_tagihan(bill: Dict[str, Any], it: Dict[str, Any]) -> Dict[str, Any]:
    return {"bill_id": bill["id"], "bill_number": bill.get("bill_number", ""), "line_no": int(it.get("line_no") or 0)}


async def _tambah_adp(bill: Dict[str, Any], it: Dict[str, Any], actor: Dict[str, Any]) -> str:
    """Kontribusi baris tagihan ke ADP (baru atau yang dipilih), tepat sekali per (tagihan, baris)."""
    ent = bill.get("entity_id") or DEFAULT_ENTITY_ID
    a = it.get("aset") or {}
    ref = _ref_tagihan(bill, it)
    kunci = f"tagihan:{bill['id']}:{ref['line_no']}"
    amount = round(float(it.get("line_total", it.get("subtotal", 0)) or 0), 2)
    target = a.get("adp_id") or ""
    if not target:
        target = asset_id_for(ent, kunci)
        if not await db.fin_fixed_assets.find_one({"id": target}, {"_id": 0, "id": 1}):
            pol = await _category_for(ent, a.get("category") or "")
            akun = await group_accounts(ent, pol.get("kelompok") or "")
            doc = {"id": target, "number": await next_doc_number("fin_fixed_assets", "number", "FA-", entity_id=ent),
                   "name": a.get("name") or it.get("description") or "Aset dalam penyelesaian",
                   "category": pol["nama"], "account_group": pol.get("kelompok") or "", "category_policy": dict(pol),
                   "acquisition_cost": 0.0, "acquisition_date": "", "entity_id": ent, "status": STATUS_ADP,
                   "funding_source": SUMBER_ADP, "funding_account": it.get("expense_account_code") or "",
                   "gl_account_asset": akun["asset"], "gl_account_dep_exp": akun["dep_exp"],
                   "gl_account_acc_dep": akun["acc_dep"], "gl_accounts_fixed": akun["fixed"],
                   "account_id": "", "funding_cash_type": "", "acquisition_cash_txn_id": "", "adp_contributions": [],
                   "accumulated_depreciation": 0.0, "book_value": 0.0, "depreciated_months": 0,
                   "last_depreciation_period": "", "monthly_depreciation": 0.0, "usage": {}, "estimate_changes": [],
                   "estimate_rev": 0, "acquisition_je": "", "gl_status": "not_required", "gl_error": "",
                   "disposal": None, "serial_number": "", "location_id": "", "holder_name": "",
                   "notes": f"Aset dalam penyelesaian dari tagihan biaya {ref['bill_number']}",
                   "created_by": actor.get("name", "system"), "created_at": now_iso(), "updated_at": now_iso()}
            try:
                await db.fin_fixed_assets.update_one({"id": target}, {"$setOnInsert": doc}, upsert=True)
            except Exception as exc:  # noqa: BLE001 — balapan id tetap: yang kalah memakai dokumen pemenang
                if "E11000" not in str(exc) and "duplicate key" not in str(exc).lower():
                    raise
    kontrib = {**ref, "key": kunci, "amount": amount, "date": bill.get("bill_date") or "",
               "description": it.get("description") or ""}
    await db.fin_fixed_assets.update_one(
        {"id": target, "status": STATUS_ADP, "adp_contributions.key": {"$ne": kunci}},
        [{"$set": {"adp_contributions": {"$concatArrays": [{"$ifNull": ["$adp_contributions", []]}, [kontrib]]},
                   "acquisition_cost": {"$round": [{"$add": [{"$ifNull": ["$acquisition_cost", 0]}, amount]}, 2]},
                   "book_value": {"$round": [{"$add": [{"$ifNull": ["$book_value", 0]}, amount]}, 2]},
                   "updated_at": now_iso()}}])
    return target


async def lahirkan_dari_tagihan(bill: Dict[str, Any], actor: Dict[str, Any]) -> List[str]:
    """Sesudah tagihan biaya terposting: tiap baris `aset` → satu aset (id tetap dari tagihan + baris; kirim ulang = aset
    yang sama), tiap baris `aset_dp` → kontribusi ADP. → id aset/ADP per baris aset (urutan baris); disimpan di
    `vendor_bills.aset_ids`."""
    ent = bill.get("entity_id") or DEFAULT_ENTITY_ID
    out: List[str] = []
    for it in bill.get("items") or []:
        jenis = it.get("jenis_baris") or "biaya"
        if jenis not in JENIS_BARIS_ASET:
            continue
        if jenis == "aset_dp":
            aid = await _tambah_adp(bill, it, actor)
        else:
            a = it.get("aset") or {}
            ref = _ref_tagihan(bill, it)
            doc = await create_asset({
                "name": a.get("name") or it.get("description") or "Aset", "category": a.get("category") or "",
                "acquisition_cost": round(float(it.get("line_total", it.get("subtotal", 0)) or 0), 2),
                "acquisition_date": bill.get("bill_date") or "", "gl_account_asset": it.get("expense_account_code"),
                "serial_number": a.get("serial_number") or "", "location_id": a.get("location_id") or "",
                "holder_name": a.get("holder_name") or "",
                "notes": f"Dari tagihan biaya {ref['bill_number']} baris {ref['line_no']}"},
                actor, entity_id=ent, idem_key=f"tagihan:{bill['id']}:{ref['line_no']}", sumber_tagihan=ref)
            aid = doc["id"]
        if aid not in out:
            out.append(aid)
    if out:
        await db.vendor_bills.update_one({"id": bill["id"]}, {"$set": {"aset_ids": out}})
    return out


async def _aset_tagihan(bill_id: str) -> List[Dict[str, Any]]:
    return await db.fin_fixed_assets.find({"$or": [{"acquisition_bill.bill_id": bill_id},
                                                   {"adp_contributions.bill_id": bill_id}]}, {"_id": 0}).to_list(500)


async def periksa_batal_tagihan(bill: Dict[str, Any]) -> None:
    """PERIKSA tanpa tulisan sebelum tagihan biaya dibatalkan: aset dari tagihan ini belum disusutkan/dilepas/dipindah
    (masih `active` tanpa penyusutan) dan ADP yang menerima biayanya belum diselesaikan. Selain itu → 409."""
    for a in await _aset_tagihan(bill["id"]):
        label = _label(a)
        if (a.get("acquisition_bill") or {}).get("bill_id") == bill["id"]:
            if a.get("status") == STATUS_BATAL:
                continue
            terbuka = await db.fin_depreciation_entries.find_one({"asset_id": a["id"]}, {"_id": 0, "id": 1})
            if a.get("status") != "active" or int(a.get("depreciated_months") or 0) > 0 or terbuka:
                raise AssetError(f"Aset {label} dari tagihan ini sudah disusutkan, dilepas, atau dipindah — tagihannya "
                                 "tidak bisa dibatalkan. Koreksi lewat pelepasan aset atau jurnal koreksi.", 409)
        elif a.get("status") != STATUS_ADP:
            raise AssetError(f"Aset dalam penyelesaian {label} sudah diselesaikan menjadi aset — tagihan yang menjadi "
                             "bagian biayanya tidak bisa dibatalkan.", 409)


async def tahan_aset_tagihan(bill: Dict[str, Any], *, lanjut: bool = False) -> bool:
    """Klaim aset langsung dari tagihan (`active` → `cancelling`, bersyarat belum disusutkan) supaya penyusutan/lepas/
    pindah tidak menyela pembatalan tagihan. → False bila ada yang tidak bisa diklaim (klaim yang sudah dipasang dilepas).
    `lanjut` = pembatalan yang sama diteruskan sesudah prosesnya mati: yang sudah tertahan tetap miliknya."""
    lewat = (STATUS_BATAL, "cancelling") if lanjut else (STATUS_BATAL,)
    ids = [a["id"] for a in await _aset_tagihan(bill["id"])
           if (a.get("acquisition_bill") or {}).get("bill_id") == bill["id"] and a.get("status") not in lewat]
    dapat: List[str] = []
    for aid in ids:
        res = await db.fin_fixed_assets.update_one({"id": aid, "status": "active", "depreciated_months": 0},
                                                   {"$set": {"status": "cancelling", "updated_at": now_iso()}})
        if not res.modified_count:
            await lepas_tahan_aset_tagihan(bill, dapat)
            return False
        dapat.append(aid)
    return True


async def lepas_tahan_aset_tagihan(bill: Dict[str, Any], ids: Optional[List[str]] = None) -> None:
    q: Dict[str, Any] = {"acquisition_bill.bill_id": bill["id"], "status": "cancelling"}
    if ids is not None:
        q["id"] = {"$in": ids}
    await db.fin_fixed_assets.update_many(q, {"$set": {"status": "active", "updated_at": now_iso()}})


async def batalkan_dari_tagihan(bill: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Sesudah tagihan biaya dibatalkan (jurnal balik terbit): aset langsungnya → `cancelled`; kontribusinya di ADP
    dicabut (ADP tanpa kontribusi tersisa → `cancelled`)."""
    alasan = f"Tagihan biaya {bill.get('bill_number') or ''} dibatalkan".strip()
    for a in await _aset_tagihan(bill["id"]):
        if (a.get("acquisition_bill") or {}).get("bill_id") == bill["id"]:
            await db.fin_fixed_assets.update_one(
                {"id": a["id"], "status": {"$in": ["cancelling", "active"]}, "depreciated_months": 0},
                {"$set": {"status": STATUS_BATAL, "book_value": 0.0, "cancelled_at": now_iso(),
                          "cancel_reason": alasan, "cancelled_by": actor.get("name", ""), "updated_at": now_iso()}})
            continue
        amt = round(sum(float(c.get("amount") or 0) for c in a.get("adp_contributions") or []
                        if c.get("bill_id") == bill["id"]), 2)
        await db.fin_fixed_assets.update_one(
            {"id": a["id"], "status": STATUS_ADP},
            {"$pull": {"adp_contributions": {"bill_id": bill["id"]}},
             "$inc": {"acquisition_cost": -amt, "book_value": -amt}, "$set": {"updated_at": now_iso()}})
        await db.fin_fixed_assets.update_one(
            {"id": a["id"], "status": STATUS_ADP, "adp_contributions": {"$size": 0}},
            {"$set": {"status": STATUS_BATAL, "acquisition_cost": 0.0, "book_value": 0.0, "cancelled_at": now_iso(),
                      "cancel_reason": alasan, "updated_at": now_iso()}})


async def selesaikan_adp(asset_id: str, payload: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """G6-C (AT-2) — ADP → aset. PERIKSA tanpa tulisan: status ADP, biaya > 0, tanggal selesai ≥ tanggal kontribusi
    terakhir, kebijakan penyusutan (isian, selain itu bawaan kategori), akun aset kelompok, periode tanggal selesai, baris
    jurnal Dr aset / Cr ADP. Lalu tulisan bersyarat (status ADP + biaya yang dibaca) → aset `active` bertanggal perolehan
    = tanggal selesai (bulan mulai menurut aturan PT, dipotret) → jurnal perolehan lewat pintu tahan-gagal
    (`post_acquisition_gl`; gagal → `gl_status=failed`, Ulang dari Posting Gagal, aset belum disusutkan)."""
    a = await db.fin_fixed_assets.find_one({"id": asset_id}, {"_id": 0})
    if not a:
        raise ValueError("Aset tidak ditemukan.")
    nomor = a.get("number") or asset_id
    if a.get("status") != STATUS_ADP:
        raise AssetError(f"Aset {nomor} bukan aset dalam penyelesaian (atau sudah diselesaikan).", 409)
    cost = round(float(a.get("acquisition_cost") or 0), 2)
    if cost <= EPS:
        raise AssetError(f"Aset dalam penyelesaian {nomor} belum punya biaya dari tagihan.", 409)
    ent = a.get("entity_id") or DEFAULT_ENTITY_ID
    try:
        tgl = tanggal_buku(payload.get("date") or "")
    except ValueError as exc:
        raise AssetError("Tanggal selesai tidak dikenali (YYYY-MM-DD).", 400) from exc
    terakhir = max((str(c.get("date") or "") for c in a.get("adp_contributions") or []), default="")
    if terakhir and tgl < terakhir:
        raise AssetError(f"Tanggal selesai tidak boleh sebelum biaya terakhirnya ({terakhir}).", 400)
    pol = a.get("category_policy") or await _category_for(ent, a.get("category") or "")
    kebijakan = _resolve_policy(payload, pol, cost)
    akun = await group_accounts(ent, pol.get("kelompok") or "")
    asset_acc = (payload.get("gl_account_asset") or a.get("gl_account_asset") or akun["asset"])
    await _check_asset_account(ent, asset_acc)
    adp_acc = a.get("funding_account") or ""
    await _preflight_period(ent, tgl)
    try:
        await gl_service.preflight_entry(lines=[
            {"account_code": asset_acc, "debit": cost, "credit": 0.0, "description": "preflight"},
            {"account_code": adp_acc, "debit": 0.0, "credit": cost, "description": "preflight", "fixed_account": True}],
            entity_id=ent, date=tgl, source_type="fixed_asset_acquisition")
    except gl_service.ClosedPeriodError as exc:
        raise AssetError(f"{await _entity_name(ent)}: {exc}", 409) from exc
    except ValueError as exc:
        raise AssetError(f"Aset {nomor} belum bisa diselesaikan: {exc}. Tidak ada yang berubah.", 409) from exc
    fm = await first_month_rule(ent)
    upd: Dict[str, Any] = {
        **kebijakan, "status": "active", "acquisition_date": tgl, "first_month_rule": fm,
        "depreciation_start_period": dm.start_period(tgl, fm["rule"], fm["cutoff_day"]),
        "gl_account_asset": asset_acc, "gl_account_dep_exp": akun["dep_exp"], "gl_account_acc_dep": akun["acc_dep"],
        "gl_accounts_fixed": akun["fixed"], "gl_status": "pending", "gl_error": "", "book_value": cost,
        "completed_at": now_iso(), "completed_by": actor.get("name", ""), "updated_at": now_iso()}
    upd["monthly_depreciation"] = _first_amount({**a, **upd})
    res = await db.fin_fixed_assets.update_one({"id": asset_id, "status": STATUS_ADP, "acquisition_cost": cost},
                                               {"$set": upd})
    if not res.modified_count:
        raise AssetError(f"Aset {nomor} baru saja berubah (biaya bertambah atau diproses orang lain). Muat ulang.", 409)
    doc = {**a, **upd}
    doc.update(await post_acquisition_gl(doc))
    return safe_doc(doc)


# ── G6-C (AT-2, 14-AT-13) — lokasi kerja, pemegang, nomor seri; pindah lokasi berriwayat ───────────────────────────────
def _site_aktif(s: Dict[str, Any]) -> bool:
    return s.get("is_active") is not False and str(s.get("status") or "active") not in ("inactive", "archived")


async def lokasi_options() -> List[Dict[str, Any]]:
    """Lokasi kerja aktif (`warehouse_sites`, lingkup lokasi G3-B) untuk isian lokasi aset."""
    out = [{"id": s["id"], "name": s.get("name") or s["id"]}
           async for s in db.warehouse_sites.find({}, {"_id": 0, "id": 1, "name": 1, "is_active": 1, "status": 1})
           if _site_aktif(s)]
    return sorted(out, key=lambda x: x["name"])


async def lokasi_sah(location_id: str) -> None:
    """Lokasi kosong boleh; selain itu harus lokasi kerja aktif (AssetError 400, tanpa tulisan)."""
    if not location_id:
        return
    s = await db.warehouse_sites.find_one({"id": location_id}, {"_id": 0})
    if not s or not _site_aktif(s):
        raise AssetError("Lokasi kerja tidak dikenal atau tidak aktif. Pilih lokasi dari daftar.", 400)


def _keterangan(patch: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if patch.get("serial_number") is not None:
        out["serial_number"] = str(patch["serial_number"]).strip()[:60]
    if patch.get("holder_name") is not None:
        out["holder_name"] = str(patch["holder_name"]).strip()[:80]
    return out


async def _ubah_keterangan(a: Dict[str, Any], patch: Dict[str, Any]) -> Dict[str, Any]:
    upd = {k: patch[k] for k in ("name", "notes") if patch.get(k) is not None}
    upd.update(_keterangan(patch))
    if upd:
        upd["updated_at"] = now_iso()
        res = await db.fin_fixed_assets.update_one({"id": a["id"], "status": a.get("status")}, {"$set": upd})
        if not res.matched_count:
            raise AssetError(f"Aset {a.get('number') or a['id']} sedang diproses. Muat ulang.")
    return safe_doc({**a, **upd})


async def pindah_lokasi(asset_id: str, payload: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Pindah lokasi kerja / pemegang dalam PT (tanpa jurnal). PERIKSA: aset masih dimiliki (bukan dilepas/dipindah
    PT/batal/sedang diproses), lokasi tujuan aktif, ada yang berubah. Tulisan bersyarat lokasi & status yang dibaca +
    riwayat `location_history`."""
    a = await db.fin_fixed_assets.find_one({"id": asset_id}, {"_id": 0})
    if not a:
        raise ValueError("Aset tidak ditemukan.")
    nomor = a.get("number") or asset_id
    if a.get("status") in ("disposed", "transferred", STATUS_BATAL) + BUSY_STATUSES:
        raise AssetError(f"Aset {nomor} sudah dilepas, dipindah ke PT lain, dibatalkan, atau sedang diproses — "
                         "lokasinya tidak bisa diubah.", 409)
    ke = str(payload.get("location_id") or "").strip()
    await lokasi_sah(ke)
    dari = a.get("location_id") or ""
    pemegang_baru = payload.get("holder_name")
    pemegang_baru = (a.get("holder_name") or "") if pemegang_baru is None else str(pemegang_baru).strip()[:80]
    if ke == dari and pemegang_baru == (a.get("holder_name") or ""):
        raise AssetError("Lokasi dan pemegang tidak berubah.", 400)
    try:
        tgl = tanggal_buku(payload.get("date") or "")
    except ValueError as exc:
        raise AssetError("Tanggal pindah tidak dikenali (YYYY-MM-DD).", 400) from exc
    riwayat = {"from": dari, "to": ke, "holder_from": a.get("holder_name") or "", "holder_to": pemegang_baru,
               "date": tgl, "note": str(payload.get("note") or "").strip()[:300], "by": actor.get("name", ""),
               "at": now_iso()}
    res = await db.fin_fixed_assets.update_one(
        {"id": asset_id, "status": a.get("status"), "location_id": a.get("location_id")},
        {"$set": {"location_id": ke, "holder_name": pemegang_baru, "updated_at": now_iso()},
         "$push": {"location_history": riwayat}})
    if not res.matched_count:
        raise AssetError(f"Aset {nomor} baru saja berubah. Muat ulang.", 409)
    return safe_doc(await db.fin_fixed_assets.find_one({"id": asset_id}, {"_id": 0}))


async def terima_pelunasan(asset_id: str, payload: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """G6-C (AT-2, 14-AT-11) — pelunasan piutang pelepasan aset (boleh sebagian): kas masuk berekening lewat pembuat kas
    satu pintu, lawan = akun piutang pelepasan yang dipotret (jurnal kas: Dr kas / Cr piutang pelepasan). PERIKSA tanpa
    tulisan: aset dilepas secara piutang, nominal > 0 dan ≤ sisa (dalam sen), rekening, tanggal ≥ tanggal lepas."""
    from services import cash_ledger
    from core_utils import rupiah
    a = await db.fin_fixed_assets.find_one({"id": asset_id}, {"_id": 0})
    if not a:
        raise ValueError("Aset tidak ditemukan.")
    d = a.get("disposal") or {}
    if a.get("status") != "disposed" or d.get("payment") != "piutang":
        raise AssetError(f"Aset {a.get('number') or asset_id} tidak dilepas secara piutang.", 409)
    sisa = round(float(d.get("receivable_outstanding") or 0), 2)
    amount = round(float(payload.get("amount") or 0), 2)
    if amount <= EPS:
        raise AssetError("Nominal pelunasan harus lebih dari 0.", 400)
    if round(amount * 100) > round(sisa * 100):
        raise AssetError(f"Nominal pelunasan {rupiah(amount)} melebihi sisa piutang {rupiah(sisa)}.", 400)
    try:
        tgl = tanggal_buku(payload.get("date") or "")
    except ValueError as exc:
        raise AssetError("Tanggal pelunasan tidak dikenali (YYYY-MM-DD).", 400) from exc
    if tgl < str(d.get("date") or ""):
        raise AssetError("Tanggal pelunasan tidak boleh sebelum tanggal pelepasan.", 400)
    acc_id = str(payload.get("bank_account_id") or "").strip()
    if not acc_id:
        raise AssetError("Pilih rekening kas/bank penerima pelunasan.", 400)
    ke = len(d.get("receipts") or []) + 1
    try:
        kas = await cash_ledger.create_cash(
            entity_id=a.get("entity_id") or DEFAULT_ENTITY_ID, direction="in", amount=amount,
            ref_type="fixed_asset_disposal_receipt", ref_id=asset_id, seq=str(ke), account_id=acc_id, txn_date=tgl,
            category="pelunasan pelepasan aset", description=f"Pelunasan pelepasan aset {_label(a)} — "
                                                             f"{d.get('buyer_name') or ''}".strip(),
            actor=actor.get("name", "system"), contra_account_code=d.get("receivable_account") or "")
    except cash_ledger.CashPostingError as exc:   # kas tercatat, jurnalnya di Posting Gagal: pelunasan tetap dicatat
        kas = exc.txn
    except cash_ledger.CashRejected as exc:
        raise AssetError(str(exc.detail), exc.status_code) from exc
    terima = {"no": ke, "cash_txn_id": kas.get("id", ""), "cash_number": kas.get("number", ""), "amount": amount,
              "date": tgl, "bank_account_id": acc_id, "by": actor.get("name", ""), "at": now_iso()}
    res = await db.fin_fixed_assets.update_one(
        {"id": asset_id, "disposal.receivable_outstanding": d.get("receivable_outstanding"),
         "disposal.receipts.no": {"$ne": ke}},
        {"$set": {"disposal.received": round(float(d.get("received") or 0) + amount, 2),
                  "disposal.receivable_outstanding": round(sisa - amount, 2), "updated_at": now_iso()},
         "$push": {"disposal.receipts": terima}})
    if not res.matched_count:
        raise AssetError("Piutang pelepasan ini baru saja berubah. Muat ulang.", 409)
    return safe_doc(await db.fin_fixed_assets.find_one({"id": asset_id}, {"_id": 0}))


async def _selesai_sebagian(a: Dict[str, Any], intent: Dict[str, Any], disposal: Dict[str, Any]) -> Dict[str, Any]:
    """G6-C — sesudah jurnal pelepasan sebagian terbit: biaya/akumulasi/nilai sisa aset dikurangi porsinya, ruas estimasi
    baru mulai periode berikutnya (basis = nilai buku sisa, umur sisa; `sebab: lepas_sebagian`), kejadian dicatat di
    `disposals`, status kembali ke status sebelum klaim."""
    p = intent["porsi"]
    disposal = {**disposal, "portion_pct": p["pct"], "no": p["no"], "cost": p["cost"], "accumulated": p["accumulated"]}
    cost = round(float(a.get("acquisition_cost") or 0) - p["cost"], 2)
    acc = round(float(a.get("accumulated_depreciation") or 0) - p["accumulated"], 2)
    salvage = round(float(a.get("salvage_value") or 0) - p["salvage"], 2)
    n = int(a.get("depreciated_months") or 0)
    before = _estimate_of(a)
    after = {**before, "salvage_value": salvage}
    rev = int(a.get("estimate_rev") or 0) + 1
    expected = _expected_period(a, dm.asset_start(a))
    used = dm.used_in_segment(a, {"offset": 0}, expected) if before["method"] == "units_of_production" else 0.0
    if before["method"] == "units_of_production":
        # G6-C putaran perbaikan 1 (T10) — kapasitas sisa ikut dilepas porsinya (tarif per unit tetap): kapasitas total
        # = pemakaian yang sudah disusutkan + sisa kapasitas × porsi yang tinggal.
        sisa_u = max(float(before["units_total"] or 0) - used, 0.0)
        after["units_total"] = round(used + sisa_u * (1 - p["pct"] / 100.0), 4)
    change = {"rev": rev, "effective_period": expected, "months_done": n, "book_value": round(cost - acc, 2),
              "accumulated": acc, "units_used": used, "before": before, "after": after,
              "reason": f"Pelepasan sebagian {p['pct']:g}%", "sebab": "lepas_sebagian", "by": intent.get("by") or "",
              "at": now_iso()}
    merged = {**a, "acquisition_cost": cost, "accumulated_depreciation": acc, "salvage_value": salvage,
              "units_total": after["units_total"], "status": intent.get("prev_status") or "active", "estimate_rev": rev,
              "estimate_changes": [*(a.get("estimate_changes") or []), change]}
    _recompute(merged)
    try:
        bulanan = dm.amount_for(merged, expected) if merged["status"] == "active" else 0.0
    except dm.NeedsUsage:
        bulanan = 0.0
    await db.fin_fixed_assets.update_one({"id": a["id"], "status": "disposing"}, {
        "$set": {"acquisition_cost": cost, "accumulated_depreciation": acc, "salvage_value": salvage,
                 "units_total": after["units_total"],
                 "book_value": merged["book_value"], "status": merged["status"], "estimate_rev": rev,
                 "monthly_depreciation": bulanan, "updated_at": now_iso()},
        "$push": {"disposals": disposal, "estimate_changes": change},
        "$unset": {"disposal_intent": ""}})
    return safe_doc(await db.fin_fixed_assets.find_one({"id": a["id"]}, {"_id": 0}) or merged)


# ── G6-C (AT-2, 14-AT-16) — penyusutan s.d. bulan pelepasan dijalankan otomatis sebelum aset dilepas ────────────────────
async def _rencana_susut_lepas(a: Dict[str, Any], ddate: str) -> List[str]:
    """PERIKSA tanpa tulisan. Pengaturan PT `aset.susutkan_bulan_pelepasan` menyala → bulan lepas itu sendiri disusutkan
    dulu bila periode harapan aset = periode tanggal lepas. G6-C putaran perbaikan 1 (keputusan AT-2 + brief T11) —
    periode tertinggal SEBELUM bulan lepas TIDAK dikejar: 409 "jalankan penyusutan bulan … dulu" (pintu penyusutan biasa,
    izin `fixed_asset.run`), jadi Lepas tidak pernah memposting tunggakan atau meninggalkan periode setengah tertulis.
    Bulan lepas belum dimulai, periode jurnal penyusutan tertutup, atau unit produksi tanpa pemakaian → AssetError 409.
    Mati / tidak ada yang tertinggal → []."""
    from services import periodic_posting
    from services.config_resolver import value_of
    ent = a.get("entity_id") or DEFAULT_ENTITY_ID
    if a.get("status") != "active" or not await value_of("aset.susutkan_bulan_pelepasan", {"entity_id": ent}):
        return []
    start = dm.asset_start(a)
    akhir = ddate[:7]
    if akhir < start:
        return []
    sisa = int(a.get("useful_life_months") or 0) - int(a.get("depreciated_months") or 0)
    periods: List[str] = []
    p = _expected_period(a, start)
    while p <= akhir and len(periods) < sisa:
        periods.append(p)
        p = _add_months(p, 1)
    if not periods:
        return []
    nomor = a.get("number") or a["id"]
    tertinggal = [p for p in periods if p < akhir]
    if tertinggal:
        rentang = tertinggal[0] + (f" s.d. {tertinggal[-1]}" if len(tertinggal) > 1 else "")
        raise AssetError(
            f"Aset {nomor} masih punya penyusutan tertinggal sebelum bulan lepas: jalankan penyusutan bulan {rentang} "
            "dulu (Keuangan › Aset Tetap › Jalankan penyusutan, pemegang izin jalankan penyusutan aset). Penyusutan "
            f"bulan lepas {akhir} dicatat otomatis saat Lepas. Tidak ada yang berubah.", 409)
    try:
        periodic_posting.assert_period_started(akhir)
    except ValueError as exc:
        raise AssetError(f"Tanggal lepas {ddate} jatuh di bulan yang belum dimulai — penyusutan bulan itu belum bisa "
                         "dijalankan. Pakai tanggal hari ini atau sebelumnya.", 409) from exc
    for per in periods:
        try:
            await gl_service.preflight_posting(ent, await periodic_posting.journal_date(ent, per))
        except gl_service.ClosedPeriodError as exc:
            raise AssetError(f"Aset {nomor} harus disusutkan sampai {per} sebelum dilepas, tetapi periodenya tertutup: "
                             f"{exc}", 409) from exc
        if dm.segment_at(a, int(a.get("depreciated_months") or 0))["method"] == "units_of_production" \
                and dm.usage_of(a, per) is None:
            raise AssetError(f"Catat pemakaian {a.get('unit_label') or 'unit'} aset {nomor} periode {per} dulu — "
                             "penyusutannya dijalankan sebelum aset dilepas.", 409)
    return periods


async def _jalankan_susut_lepas(a: Dict[str, Any], periods: List[str], actor: Dict[str, Any]) -> None:
    """Penyusutan bulan lepas (satu periode — `_rencana_susut_lepas`) lewat `run_depreciation` yang SAMA (idempoten per
    aset × periode, bertanggal akhir periode, jurnal gagal → Posting Gagal). Gagal / dilewati → 409 dan aset belum
    dilepas."""
    ent = a.get("entity_id") or DEFAULT_ENTITY_ID
    for per in periods:
        res = await run_depreciation(per, actor, asset_id=a["id"], scope={"entity_id": {"$in": [ent]}})
        if res["failed"]:
            raise AssetError(f"Penyusutan {per} gagal dijurnal: {res['failed'][0].get('error') or 'galat'}. Aset belum "
                             "dilepas; ulangi dari Posting Gagal lalu lepas lagi.", 409)
        if not res["posted"] and not res.get("recorded_zero"):
            alasan = next((x.get("reason") for x in res.get("skipped_assets") or [] if x.get("reason")), "")
            fresh = await db.fin_fixed_assets.find_one({"id": a["id"]}, {"_id": 0, "applied_periods": 1}) or {}
            if per not in (fresh.get("applied_periods") or []):
                raise AssetError(f"Penyusutan {per} belum bisa dijalankan{': ' + alasan if alasan else ''}. Aset "
                                 "belum dilepas.", 409)
