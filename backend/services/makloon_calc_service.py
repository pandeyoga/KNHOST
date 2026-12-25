"""FASE D — ESTIMASI OUTPUT MAKLOON BERBASIS GSM (PS-03) + EVALUASI SELISIH (PS-11).

Rujukan rumus baku: KN_18 §3.3 (kg kain = meter × GSM × lebar ÷ 1000) · §3.2 (woven vs knit).

Keputusan pemilik:
  * **D-03/PS-03** — estimasi output WAJIB berasal dari **GSM + lebar + susut**, bukan
    `yield_factor` yang diketik tanpa dasar. `yield_factor` hanya **override sadar**
    yang WAJIB disertai alasan (dicatat di langkah + audit log).
  * **D-04** — output rajut boleh **kg saja atau kg + meter**: modul ini tidak memaksa
    satuan; ia memakai `base_unit` produk output dan mengonversi lewat `uom_service`
    (“konversi harus universal” — permintaan pemilik).
  * **D-05** — susut standar datang dari **kontrak mitra** (`supplier_contracts`),
    fallback kebijakan global; tidak pernah dikarang.

Semua hasil membawa `explain[]` (angka antara) supaya bisa **diaudit** di UI.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from core_utils import parse_decimal, qty_num_id, rupiah
from services import uom_service
from services import uom_rules_service as uomr

#: G5-D (O12-3, menunggu MD) — cara konversi berat ↔ panjang bila keduanya tersedia: gramasi × lebar dulu (bawaan =
#: perilaku sebelum paket ini) atau angka "yard per kg" artikel dulu. Pengaturan `makloon.konversi_berat_utama`.
KONVERSI = ("gsm_lebar", "yard_per_kg")
_M_PER_YARD = uom_service.METER_PER_YARD


def kg_per_satuan(product: Dict[str, Any], fixed: Dict[str, Any], konversi: str = "gsm_lebar") -> tuple:
    """(kg per 1 satuan dasar produk, sumber) — sumber `berat` (satuan berat), `gsm` (gramasi × lebar atau kg/m
    eksplisit, `uom_service`), `yard_per_kg` (angka artikel: kg/satuan = 1 ÷ yard per kg × meter per satuan ÷ 0,9144),
    atau `""` (tidak bisa). Yard per kg hanya untuk satuan panjang."""
    unit = uomr.normalize_unit(product.get("base_unit") or "meter")
    if unit == "kg":
        return 1.0, "berat"
    gsm = uom_service.kg_per_base_unit(product, fixed)
    weights = uom_service.weight_factors()
    if unit in weights:
        return gsm, "berat"
    ypk = parse_decimal(product.get("yard_per_kg"))
    factors = dict(uom_service.CANONICAL_LENGTH_FACTORS)
    factors.update({k: v for k, v in (fixed or {}).items() if v})
    m_per_unit = float(factors.get(unit) or (1.0 if unit in ("meter", "m", "mtr", "") else 0.0))
    kg_ypk = (1.0 / ypk) * (m_per_unit / _M_PER_YARD) if ypk > 0 and m_per_unit > 0 else 0.0
    urut = (("yard_per_kg", kg_ypk), ("gsm", gsm)) if konversi == "yard_per_kg" else (("gsm", gsm),
                                                                                    ("yard_per_kg", kg_ypk))
    for sumber, v in urut:
        if v > 0:
            return v, sumber
    return 0.0, ""


def _teks_konversi(product: Dict[str, Any], unit: str, kg: float, sumber: str) -> str:
    if sumber == "yard_per_kg":
        return f"{qty_num_id(parse_decimal(product.get('yard_per_kg')), 4)} yard per kg artikel"
    return (f"GSM {qty_num_id(parse_decimal(product.get('gramasi')))} × lebar {qty_num_id(parse_decimal(product.get('lebar')))} m")


async def estimate_output(*, input_product: Dict[str, Any], output_product: Dict[str, Any],
                          input_qty: Any, shrinkage_pct: Any = 0,
                          shrinkage_source: str = "kebijakan",
                          yield_factor: Any = 0, yield_reason: str = "",
                          byproduct_pct: Any = 0, process_type: str = "",
                          engine: Optional[Dict[str, Any]] = None,
                          changes_stage: bool = True,
                          stage_code: str = "", stage_label: str = "",
                          material_flow: str = "moves",
                          material_flow_source: str = "", konversi: str = "gsm_lebar") -> Dict[str, Any]:
    """Perkirakan output 1 langkah makloon + rincian angka antara (auditable).

    Metode:
      * `gsm`            — kg efektif ÷ (GSM × lebar ÷ 1000, disesuaikan base unit output)
      * `yield_override` — pengguna memaksa yield (wajib alasan)
      * `same_unit`      — satuan input == satuan output & data GSM tidak lengkap
      * `no_transform`   — **FASE T**: tahap tidak mengubah kain (`changes_stage=False`)

    FASE T — `changes_stage=False` (mis. pembuatan kasa/screen) dihitung LEBIH DULU
    dan memotong seluruh rumus GSM. Alasannya bukan efisiensi: kalau rumus GSM tetap
    dijalankan, susut & konversi berat akan mengecilkan "hasil" sebuah langkah yang
    sebenarnya tidak menyentuh kain, sehingga estimasi printing menanggung kerugian
    yang tidak pernah terjadi.
    """
    eng = engine or await uomr.load_engine()
    fixed = eng["fixed"]
    qty_in = parse_decimal(input_qty)
    shrink = max(0.0, min(parse_decimal(shrinkage_pct), 100.0))
    yf = parse_decimal(yield_factor)
    in_unit = uomr.normalize_unit(input_product.get("base_unit") or "meter")
    out_unit = uomr.normalize_unit(output_product.get("base_unit") or "meter")
    explain: List[str] = []
    warnings: List[str] = []
    flow = str(material_flow or "moves").strip().lower() or "moves"
    label = stage_label or stage_code or process_type or "tahap ini"

    # ── FASE T — tahap yang TIDAK mengubah kain (qty keluar = qty masuk) ──────
    if not changes_stage:
        expected = round(qty_in, 3)
        explain.append(
            f"Tahap {label} TIDAK mengubah kain — hanya biaya jasanya yang dibayar. "
            f"Susut dipaksa 0% dan yield 1, jadi qty keluar = qty masuk "
            f"({qty_num_id(qty_in)} {in_unit}).")
        if flow == "service_only":
            explain.append(
                "Aliran kain: JASA MURNI — tidak ada bahan yang keluar gudang"
                + (f" ({material_flow_source})" if material_flow_source else "") + ".")
        else:
            explain.append(
                "Aliran kain: kain dikirim ke mitra lalu kembali utuh"
                + (f" ({material_flow_source})" if material_flow_source else "") + ".")
        if yf > 0:
            warnings.append(
                f"Yield {qty_num_id(yf, 4)} diisi pada tahap {label} yang tidak mengubah kain — "
                "diabaikan supaya qty keluar tetap sama dengan qty masuk.")
        if shrink > 0:
            warnings.append(
                f"Susut {qty_num_id(shrink)}% diisi pada tahap {label} yang tidak mengubah kain — "
                "diabaikan (kainnya tidak diproses).")
        if parse_decimal(byproduct_pct) > 0:
            warnings.append(
                f"Barang sisa {qty_num_id(parse_decimal(byproduct_pct))}% diabaikan: tahap {label} "
                "tidak memotong/memproses kain sehingga tidak melahirkan sisa.")
        return {
            "method": "no_transform", "process_type": process_type,
            "stage_code": stage_code, "changes_stage": False,
            "material_flow": flow, "material_flow_source": material_flow_source,
            "input_qty": qty_in, "input_unit": in_unit,
            "input_kg": 0.0, "kg_per_input_unit": 0.0,
            "shrinkage_pct": 0.0, "shrinkage_source": "tahap tidak mengubah kain",
            "kg_effective": 0.0, "kg_per_output_unit": 0.0,
            "gsm_output": parse_decimal(output_product.get("gramasi")),
            "width_output": parse_decimal(output_product.get("lebar")),
            "fabric_type": output_product.get("fabric_type") or input_product.get("fabric_type") or "",
            "yield_factor": 0.0, "yield_reason": yield_reason,
            "expected_output_qty": expected, "output_unit": out_unit or in_unit,
            "expected_byproduct_qty": 0.0,
            # G1-D MK-0 (N12-02) — hasil per 1 satuan bahan; rencana mundur membagi dengan angka ini.
            "factor": 1.0,
            "explain": explain, "warnings": warnings,
        }

    # 1) Berat bahan masuk (kg) — dasar semua rumus tekstil (KN_18 §3.3)
    # G5-D (O12-3) — kg per satuan: gramasi × lebar atau "yard per kg" artikel menurut `konversi`.
    kg_per_in, src_in = kg_per_satuan(input_product, fixed, konversi)
    input_kg = round(qty_in * kg_per_in, 3) if kg_per_in > 0 else 0.0
    if in_unit == "kg":
        explain.append(f"Bahan masuk {qty_num_id(qty_in)} kg.")
    elif kg_per_in > 0:
        explain.append(f"Bahan masuk {qty_num_id(qty_in)} {in_unit} × {qty_num_id(kg_per_in, 4)} kg/{in_unit} "
                       f"({_teks_konversi(input_product, in_unit, kg_per_in, src_in)}) = {qty_num_id(input_kg)} kg.")
    else:
        warnings.append(
            f"Produk bahan '{input_product.get('sku') or input_product.get('name') or '-'}' "
            "belum punya gramasi/lebar — berat bahan tidak bisa dihitung.")

    # 2) Susut proses (dari kontrak mitra — D-05)
    kg_eff = round(input_kg * (1 - shrink / 100.0), 3)
    if input_kg > 0:
        explain.append(f"Susut {qty_num_id(shrink)}% ({shrinkage_source}) → berat efektif {qty_num_id(kg_eff)} kg.")

    # 3) Konversi berat efektif → satuan output
    kg_per_out, src_out = kg_per_satuan(output_product, fixed, konversi)
    method = "gsm"
    expected = 0.0
    if yf > 0:
        method = "yield_override"
        expected = round(qty_in * yf * (1 - shrink / 100.0), 3)
        explain.append(f"OVERRIDE yield {qty_num_id(yf, 4)} {out_unit}/{in_unit} dipakai → "
                       f"{qty_num_id(qty_in)} × {qty_num_id(yf, 4)} − susut {qty_num_id(shrink)}% = {qty_num_id(expected)} {out_unit}"
                       + (f" · alasan: {yield_reason}" if yield_reason else ""))
        if not yield_reason:
            warnings.append("Override yield tanpa alasan — wajib diisi agar bisa diaudit (PS-03).")
    elif kg_per_out > 0 and kg_eff > 0:
        expected = round(kg_eff / kg_per_out, 3) if out_unit != "kg" else kg_eff
        if out_unit == "kg":
            explain.append(f"Output rajut/berat → {qty_num_id(expected)} kg (D-04: kg sebagai satuan dasar).")
        else:
            explain.append(
                f"Output {out_unit}: {qty_num_id(kg_eff)} kg ÷ {qty_num_id(kg_per_out, 4)} kg/{out_unit} "
                f"({_teks_konversi(output_product, out_unit, kg_per_out, src_out)}) = {qty_num_id(expected)} {out_unit}.")
        if "yard_per_kg" in (src_in, src_out):
            method = "yard_per_kg"
    elif in_unit == out_unit:
        method = "same_unit"
        expected = round(qty_in * (1 - shrink / 100.0), 3)
        warnings.append("GSM/lebar produk belum lengkap — estimasi memakai satuan yang sama "
                        "dikurangi susut. Lengkapi gramasi & lebar agar akurat (PS-03).")
        explain.append(f"Estimasi satuan sama: {qty_num_id(qty_in)} {in_unit} − susut {qty_num_id(shrink)}% "
                       f"= {qty_num_id(expected)} {out_unit}.")
    else:
        method = "unknown"
        warnings.append(
            "Estimasi tidak dapat dihitung: produk output belum punya gramasi & lebar, "
            "dan satuan input≠output. Isi GSM/lebar produk atau pakai override yield + alasan.")

    # G1-D MK-0 (N12-02) — FAKTOR MAJU: hasil per 1 satuan bahan dari rumus yang sama (tanpa pembulatan antara).
    # Rencana mundur (`product_route_service.plan_makloon`) membagi target dengan faktor ini, sehingga qty bahan dan
    # estimasi SPK sepakat; 0 = tidak bisa dihitung (jangan dibalik menjadi 1:1).
    keep = 1 - shrink / 100.0
    if method == "yield_override":
        factor = yf * keep
    elif method in ("gsm", "yard_per_kg"):
        factor = kg_per_in * keep / kg_per_out   # hasil kg: kg_per_out = 1
    elif method == "same_unit":
        factor = keep
    else:
        factor = 0.0

    byp = round(qty_in * parse_decimal(byproduct_pct) / 100.0, 3)
    if byp:
        explain.append(f"Barang sisa diperkirakan {qty_num_id(byp)} {in_unit} "
                       f"({qty_num_id(parse_decimal(byproduct_pct))}% dari bahan).")

    return {
        "method": method, "process_type": process_type,
        "input_qty": qty_in, "input_unit": in_unit,
        "input_kg": input_kg, "kg_per_input_unit": round(kg_per_in, 6),
        "shrinkage_pct": shrink, "shrinkage_source": shrinkage_source,
        "kg_effective": kg_eff,
        "kg_per_output_unit": round(kg_per_out, 6),
        "gsm_output": parse_decimal(output_product.get("gramasi")),
        "width_output": parse_decimal(output_product.get("lebar")),
        "fabric_type": output_product.get("fabric_type") or input_product.get("fabric_type") or "",
        "yield_factor": yf, "yield_reason": yield_reason,
        "expected_output_qty": expected, "output_unit": out_unit,
        "expected_byproduct_qty": byp,
        "factor": round(factor, 9),
        # G5-D (O12-3) — asal konversi berat ↔ panjang bahan & hasil (`berat` | `gsm` | `yard_per_kg` | "").
        "konversi": {"bahan": src_in, "hasil": src_out, "utama": konversi},
        "explain": explain, "warnings": warnings,
    }


def evaluate_variance(*, expected_qty: Any, actual_qty: Any, tolerance_pct: Any,
                      unit: str = "", unit_value: Any = 0) -> Dict[str, Any]:
    """Bandingkan estimasi vs aktual + tentukan apakah klaim wajib (PS-11/D-09).

    Kekurangan (aktual < estimasi) di luar toleransi → `claim_required=True`.
    Kelebihan di luar toleransi → hanya `over_delivery` (peringatan, tidak menagih mitra).
    """
    exp = parse_decimal(expected_qty)
    act = parse_decimal(actual_qty)
    tol = max(parse_decimal(tolerance_pct), 0.0)
    diff = round(act - exp, 3)
    pct = round(diff / exp * 100.0, 3) if exp > 0 else None
    shortfall = round(max(exp - act, 0.0), 3)
    level, claim_required, over = "ok", False, False
    if pct is not None:
        if pct < -tol:
            level, claim_required = "shortfall", True
        elif pct > tol:
            level, over = "over_delivery", True
    value = round(shortfall * parse_decimal(unit_value), 2)
    msg = ""
    if level == "shortfall":
        msg = (f"Hasil kurang {qty_num_id(abs(pct))}% dari estimasi "
               f"({qty_num_id(act)} vs {qty_num_id(exp)} {unit}) — melewati toleransi {qty_num_id(tol)}%. "
               f"Kekurangan {qty_num_id(shortfall)} {unit} ≈ {rupiah(value)}.")
    elif level == "over_delivery":
        msg = (f"Hasil lebih {qty_num_id(pct)}% dari estimasi ({qty_num_id(act)} vs {qty_num_id(exp)} {unit}) — "
               f"periksa timbangan/ukuran atau perbarui standar susut kontrak.")
    return {
        "expected_qty": exp, "actual_qty": act, "unit": unit,
        "variance_qty": diff, "variance_pct": pct, "tolerance_pct": tol,
        "shortfall_qty": shortfall, "unit_value": parse_decimal(unit_value, 2),
        "shortfall_value": value, "level": level,
        "claim_required": claim_required, "over_delivery": over, "message": msg,
    }
