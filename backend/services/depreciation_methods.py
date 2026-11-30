"""G3-E2 (AT-1, keputusan pemilik O6-1/O6-3) — mesin hitung penyusutan lima metode. Murni: tanpa database, tanpa jam.

Satu-satunya tempat rumus penyusutan; dipakai `fixed_asset_service` (jalankan penyusutan, jadwal, pratinjau, ubah
estimasi), `fixed_asset_transfer_service`, `closing_checklist`, dan pengingat. Dulu rumus garis lurus tersalin di
`run_depreciation` dan `depreciation_schedule` (audit 14 §2.3).

RUAS. Penyusutan aset dihitung per ruas. Ruas pertama = data perolehan (basis = harga perolehan). Tiap "Ubah estimasi"
menambah ruas baru yang mulai di periode berikutnya dengan basis = nilai buku saat itu, residu & umur & metode baru
(prospektif — periode lalu tidak dihitung ulang). Satu ruas: `offset` (jumlah bulan aset sebelum ruas), `basis` B,
`salvage` S, `life` L (bulan ruas), `method`, `rate_pct` (saldo menurun), `units` (kapasitas ruas, unit produksi).

RUMUS per bulan ke-j ruas (D = B − S, tahun ruas k = j // 12, panjang tahun n_k = min(12, L − 12k)):
  garis lurus          round(D / L, 2)
  saldo menurun        awal tiap tahun: nb = B − Σ sebelumnya; sm = nb × r / 12; gl = (nb − S) / (L − 12k);
  (ganda: r = 24 / L)  bila gl ≥ sm → pindah garis lurus (tetap); per bulan = round(max(sm, gl), 2)
  jumlah angka tahun   w_k = (L − 12k)/12; Σ = Σ w_k × n_k/12; tahun = D × w_k × (n_k/12) / Σ; per bulan round(tahun/n_k)
  unit produksi        round(D / U × pemakaian, 2); kumulatif ≥ U → seluruh sisa; pemakaian belum dicatat → NeedsUsage
Semua metode: nominal ≤ sisa (nilai buku − S); bulan terakhir umur aset = seluruh sisa (PK-23 · FY-20).

BULAN PERTAMA (pengaturan `aset.bulan_pertama`, dipotret ke aset saat dibuat): `bulan_perolehan` (bawaan, perilaku
lama) · `bulan_berikutnya` · `batas_tanggal` (bulan perolehan bila tanggal ≤ batas, selain itu bulan berikutnya).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

EPS = 0.01

METHODS = ("straight_line", "declining_balance", "double_declining", "sum_of_years", "units_of_production")
METHOD_LABEL = {
    "straight_line": "Garis lurus",
    "declining_balance": "Saldo menurun",
    "double_declining": "Saldo menurun ganda",
    "sum_of_years": "Jumlah angka tahun",
    "units_of_production": "Unit produksi",
}
FIRST_MONTH_RULES = ("bulan_perolehan", "bulan_berikutnya", "batas_tanggal")
#: Field estimasi yang dipotret di riwayat ubah estimasi (`before`/`after`).
ESTIMATE_FIELDS = ("method", "useful_life_months", "salvage_value", "declining_rate_pct", "units_total")


class NeedsUsage(ValueError):
    """Unit produksi: pemakaian periode itu belum dicatat (periode dilewati beralasan, bukan dijurnal nol)."""


# ── periode ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def add_months(period: str, n: int) -> str:
    y, m = int(period[:4]), int(period[5:7])
    idx = (y * 12 + (m - 1)) + n
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def start_period(acq_date: str, rule: str = "bulan_perolehan", cutoff: int = 15) -> str:
    """Periode pertama penyusutan dari tanggal perolehan (tanggal buku WIB) menurut aturan bulan pertama."""
    from services.book_date import tanggal_buku
    try:
        d = tanggal_buku(acq_date or None)
    except ValueError:
        d = str(acq_date)[:10]
    p = d[:7]
    if rule == "bulan_berikutnya":
        return add_months(p, 1)
    if rule == "batas_tanggal":
        try:
            hari = int(d[8:10])
        except ValueError:
            return p
        return p if hari <= int(cutoff or 0) else add_months(p, 1)
    return p


def asset_start(asset: Dict[str, Any]) -> str:
    """Periode mulai yang dipotret aset; aset lama tanpa potret = bulan perolehan (perilaku lama)."""
    p = str(asset.get("depreciation_start_period") or "")[:7]
    return p or start_period(asset.get("acquisition_date", ""), "bulan_perolehan")


# ── kebijakan ───────────────────────────────────────────────────────────────────────────────────────────────────────
def method_of(x: Dict[str, Any]) -> str:
    m = (x.get("method") or "straight_line")
    return m if m in METHODS else "straight_line"


def policy_error(method: str, rate_pct: Any, units_total: Any, life: Any) -> str:
    """Pesan siap tampil bila kombinasi metode + isian tidak sah; "" = sah."""
    if method not in METHODS:
        return "Metode penyusutan tidak dikenal. Pilih: " + ", ".join(METHOD_LABEL[m] for m in METHODS) + "."
    try:
        if int(life or 0) <= 0:
            return "Masa manfaat (bulan) harus > 0."
    except (TypeError, ValueError):
        return "Masa manfaat (bulan) harus angka bulat."
    if method == "declining_balance":
        try:
            r = float(rate_pct or 0)
        except (TypeError, ValueError):
            r = 0.0
        if not 1 <= r <= 100:
            return "Isi tarif saldo menurun (1–100% per tahun)."
    if method == "units_of_production":
        try:
            u = float(units_total or 0)
        except (TypeError, ValueError):
            u = 0.0
        if u <= 0:
            return "Isi kapasitas total untuk metode unit produksi."
    return ""


# ── ruas ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _seg(fields: Dict[str, Any], *, offset: int, basis: float, life: int, units_used: float = 0.0) -> Dict[str, Any]:
    return {"offset": int(offset), "basis": round(float(basis or 0), 2),
            "salvage": round(float(fields.get("salvage_value") or 0), 2), "life": max(int(life), 0),
            "method": method_of(fields), "rate_pct": float(fields.get("declining_rate_pct") or 0),
            "units": max(round(float(fields.get("units_total") or 0) - float(units_used or 0), 6), 0.0)}


def biaya_awal(asset: Dict[str, Any]) -> float:
    """Biaya perolehan SEBELUM pelepasan sebagian (G6-C): biaya register + porsi biaya tiap pelepasan sebagian
    (`disposals[].cost`). Aset tanpa pelepasan sebagian = biaya register."""
    return round(float(asset.get("acquisition_cost") or 0)
                 + sum(float(d.get("cost") or 0) for d in asset.get("disposals") or []), 2)


def _lompatan_lepas(asset: Dict[str, Any]) -> Dict[int, Tuple[float, float]]:
    """G6-C putaran perbaikan 1 (T10) — bulan ke-n (sesudah pelepasan sebagian) → (biaya, akumulasi) register sesudah
    pelepasan itu (ruas `sebab: lepas_sebagian` menyimpan nilai buku & akumulasi sisanya)."""
    out: Dict[int, Tuple[float, float]] = {}
    for c in asset.get("estimate_changes") or []:
        if c.get("sebab") == "lepas_sebagian" and c.get("accumulated") is not None:
            acc = round(float(c.get("accumulated") or 0), 2)
            out[int(c.get("months_done") or 0)] = (round(float(c.get("book_value") or 0) + acc, 2), acc)
    return out


def segments(asset: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Ruas aset, urut `offset`. Tanpa riwayat ubah estimasi: satu ruas dari field aset (aset lama = garis lurus).
    Ruas pertama berbasis biaya SEBELUM pelepasan sebagian (`biaya_awal`)."""
    cost = biaya_awal(asset)
    changes = [c for c in asset.get("estimate_changes") or [] if c.get("after")]
    if not changes:
        return [_seg(asset, offset=0, basis=cost, life=int(asset.get("useful_life_months") or 0))]
    first = changes[0].get("before") or asset
    out = [_seg(first, offset=0, basis=cost, life=int(first.get("useful_life_months") or 0))]
    for c in changes:
        after, n = c["after"], int(c.get("months_done") or 0)
        out.append(_seg(after, offset=n, basis=float(c.get("book_value") or 0),
                        life=int(after.get("useful_life_months") or 0) - n, units_used=float(c.get("units_used") or 0)))
    return out


def segment_at(asset: Dict[str, Any], month_index: int) -> Dict[str, Any]:
    """Ruas yang berlaku untuk bulan ke-`month_index` aset (0 = bulan mulai)."""
    segs = segments(asset)
    cur = segs[0]
    for s in segs:
        if s["offset"] <= month_index:
            cur = s
    return cur


def _rate(seg: Dict[str, Any]) -> float:
    if seg["method"] == "double_declining":
        return 24.0 / seg["life"] if seg["life"] > 0 else 0.0
    return float(seg.get("rate_pct") or 0) / 100.0


def _syd_years(seg: Dict[str, Any]) -> List[float]:
    """Nominal tiap tahun ruas (jumlah angka tahun), sebelum pembulatan."""
    L = seg["life"]
    D = max(round(seg["basis"] - seg["salvage"], 2), 0.0)
    years = []
    k = 0
    while 12 * k < L:
        n = min(12, L - 12 * k)
        years.append((n, (L - 12 * k) / 12.0))
        k += 1
    total = sum(w * n / 12.0 for n, w in years)
    return [D * w * (n / 12.0) / total if total else 0.0 for n, w in years]


def segment_plan(seg: Dict[str, Any]) -> List[float]:
    """Deret nominal ruas metode tanpa pemakaian (panjang = umur ruas), sudah dibatasi sisa dan bulan terakhir = sisa.
    Unit produksi tidak punya deret tetap → []."""
    L = seg["life"]
    if L <= 0 or seg["method"] == "units_of_production":
        return []
    D = max(round(seg["basis"] - seg["salvage"], 2), 0.0)
    out: List[float] = []
    acc = 0.0
    m_year = 0.0
    switched = False
    syd = _syd_years(seg) if seg["method"] == "sum_of_years" else []
    for j in range(L):
        k = j // 12
        if seg["method"] == "straight_line":
            base = round(D / L, 2)
        elif seg["method"] == "sum_of_years":
            n_k = min(12, L - 12 * k)
            base = round(syd[k] / n_k, 2)
        else:   # saldo menurun (tarif tetap / ganda), pindah garis lurus bila lebih besar
            if j % 12 == 0 and not switched:   # sesudah pindah garis lurus, nominal bulanan tetap sampai akhir ruas
                nb = seg["basis"] - acc
                sl = (nb - seg["salvage"]) / (L - j)
                sm = nb * _rate(seg) / 12.0
                switched = sl >= sm
                m_year = round(max(sm, sl), 2)
            base = m_year
        rem = round(D - acc, 2)
        amt = rem if (j == L - 1 or rem <= base + EPS) else base
        amt = round(max(amt, 0.0), 2)
        out.append(amt)
        acc = round(acc + amt, 2)
    return out


def period_amount(seg: Dict[str, Any], j: int, remaining: float, *, last: bool,
                  usage: Optional[float] = None, used: float = 0.0, plan: Optional[List[float]] = None) -> float:
    """Nominal bulan ke-`j` ruas. `remaining` = nilai buku − residu ruas (sisa yang boleh disusutkan); `last` = bulan
    terakhir umur aset. Unit produksi: `usage` = pemakaian periode (None = belum dicatat → `NeedsUsage`), `used` =
    pemakaian ruas sebelum periode ini."""
    remaining = round(max(float(remaining or 0), 0.0), 2)
    if seg["method"] == "units_of_production":
        if usage is None:
            raise NeedsUsage("pemakaian belum dicatat")
        q = max(float(usage or 0), 0.0)
        if last or (seg["units"] > 0 and used + q >= seg["units"] - 1e-9):
            return remaining
        D = max(round(seg["basis"] - seg["salvage"], 2), 0.0)
        amt = round(D / seg["units"] * q, 2) if seg["units"] > 0 else 0.0
        return round(min(amt, remaining), 2)
    if last:
        return remaining
    pl = plan if plan is not None else segment_plan(seg)
    base = pl[j] if 0 <= j < len(pl) else remaining
    amt = remaining if remaining <= base + EPS else base
    return round(max(amt, 0.0), 2)


# ── pemakaian (unit produksi) ───────────────────────────────────────────────────────────────────────────────────────
def usage_of(asset: Dict[str, Any], period: str) -> Optional[float]:
    row = (asset.get("usage") or {}).get(period)
    if row is None:
        return None
    try:
        return float(row.get("quantity") if isinstance(row, dict) else row)
    except (TypeError, ValueError):
        return None


def used_in_segment(asset: Dict[str, Any], seg: Dict[str, Any], before_period: str) -> float:
    """Pemakaian periode yang sudah disusutkan (`applied_periods`) di ruas `seg`, sebelum `before_period`."""
    seg_start = add_months(asset_start(asset), seg["offset"])
    total = 0.0
    for p in asset.get("applied_periods") or []:
        if seg_start <= p < before_period:
            total += usage_of(asset, p) or 0.0
    return round(total, 6)


# ── pemakaian mesin oleh layanan ────────────────────────────────────────────────────────────────────────────────────
def amount_for(asset: Dict[str, Any], period: str) -> float:
    """Nominal penyusutan `period` = periode berikutnya aset (bulan ke-`depreciated_months`), dari register aset.
    Unit produksi tanpa pemakaian → `NeedsUsage`."""
    n = int(asset.get("depreciated_months") or 0)
    life = int(asset.get("useful_life_months") or 0)
    seg = segment_at(asset, n)
    cost = round(float(asset.get("acquisition_cost") or 0), 2)
    acc = round(float(asset.get("accumulated_depreciation") or 0), 2)
    remaining = round(cost - acc - seg["salvage"], 2)
    usage = usage_of(asset, period) if seg["method"] == "units_of_production" else None
    used = used_in_segment(asset, seg, period) if seg["method"] == "units_of_production" else 0.0
    return period_amount(seg, n - seg["offset"], remaining, last=life > 0 and n >= life - 1, usage=usage, used=used)


def project(asset: Dict[str, Any], entries: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Jadwal seluruh umur: periode yang punya entri = angka entri (riwayat); sisanya = perkiraan mesin. Unit produksi
    tanpa pemakaian tercatat diperkirakan merata dari sisa kapasitas (`estimated`).

    G6-C putaran perbaikan 1 (T10) — aset yang dilepas sebagian: bulan sebelum pelepasan memakai biaya awal (riwayat
    dihitung dari biaya itu); mulai bulan sesudahnya biaya & akumulasi melompat ke nilai register sisa (`_lompatan_lepas`),
    jadi nilai buku jadwal = register dan sisa umur menyebar nilai buku sisa sampai akhir."""
    cost = biaya_awal(asset)
    lompat = _lompatan_lepas(asset)
    life = int(asset.get("useful_life_months") or 0)
    start = asset_start(asset)
    by_period = {e.get("period"): e for e in entries or []}
    plans: Dict[int, List[float]] = {}
    out: List[Dict[str, Any]] = []
    acc = 0.0
    used: Dict[int, float] = {}
    for i in range(life):
        if i in lompat:
            cost, acc = lompat[i]
        period = add_months(start, i)
        seg = segment_at(asset, i)
        j = i - seg["offset"]
        e = by_period.get(period)
        estimated = False
        qty = None
        if e is not None and e.get("amount") is not None:
            amt = round(float(e.get("amount") or 0), 2)
            qty = e.get("units")
        else:
            remaining = round(cost - acc - seg["salvage"], 2)
            last = i >= life - 1
            if seg["method"] == "units_of_production":
                qty = usage_of(asset, period)
                if qty is None:
                    estimated = True
                    sisa_u = max(seg["units"] - used.get(seg["offset"], 0.0), 0.0)
                    qty = sisa_u / max(life - i, 1)
                amt = period_amount(seg, j, remaining, last=last, usage=qty, used=used.get(seg["offset"], 0.0))
            else:
                if seg["offset"] not in plans:
                    plans[seg["offset"]] = segment_plan(seg)
                amt = period_amount(seg, j, remaining, last=last, plan=plans[seg["offset"]])
        if seg["method"] == "units_of_production" and qty is not None:
            used[seg["offset"]] = used.get(seg["offset"], 0.0) + float(qty or 0)
        acc = round(acc + amt, 2)
        out.append({"period": period, "amount": amt, "accumulated": acc, "book_value": round(cost - acc, 2),
                    "method": seg["method"], "segment": seg["offset"], "estimated": estimated,
                    "units": round(float(qty), 4) if qty is not None else None})
    return out
