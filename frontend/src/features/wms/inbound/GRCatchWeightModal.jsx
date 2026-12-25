import { X, CheckCircle, PackageCheck } from "lucide-react";
import FormModal from "../../../components/FormModal";
import KNSelect from "../../../components/KNSelect";
import { rollsText } from "../../../components/QtyDual";   // FASE U — satu aturan teks roll
import DecimalInput from "../../../components/DecimalInput";
import { formatQty } from "../inventory/inventoryConstants";
import { kgPerBaseUnit } from "../../../utils/uom";
import useDomainEnums from "../../../hooks/useDomainEnums";
import { parseDecimal } from "../../../utils/decimalInput";
import { formatDecimal } from "../../../utils/formatters";

const r2 = (n) => Math.round((Number(n) + Number.EPSILON) * 100) / 100;
// FASE B/C — berat per 1 BASE UNIT produk (yard ≠ meter!). Memakai util bersama agar
// prefill berat di form GR SAMA dengan perhitungan server (tanpa selisih ±9,4%).
function kgPerUnit(p) {
  return kgPerBaseUnit(p);
}

/**
 * GRCatchWeightModal (Fase 8) — entri roll saat Goods Receipt.
 * Operator mengisi panjang (m) + berat (kg) per roll; pasangan kg↔m diisi otomatis
 * dari faktor produk (gramasi×lebar / kg_per_meter) namun bisa di-override (catch-weight aktual).
 * Validasi Σ kontribusi (berat utk PO per-kg, panjang utk PO per-meter) ≈ qty diterima.
 *
 * Fase 4 · R3 (L-03) — lapisan `fixed inset-0` buatan sendiri → FormModal (layar penuh di HP, Esc berlapis, klik latar
 * tidak membuang isian roll). `error` (galat "Selesaikan Penerimaan" dari layar pemanggil) kini tampil DI pop-up — dulu
 * hanya di bilah halaman yang tertutup lapisan ini. Testid `gr-catchweight-modal`, `gr-submit-complete`, `gr-roll-*` tetap.
 */
export default function GRCatchWeightModal({ task, product, rolls, setRolls, onSubmit, onClose,
                                            submitting, lotFields, setLotFields, lotSettings, tolPct = 2,
                                            sjMode = "warn", sjKnown = [], error = "" }) {
  const { options } = useDomainEnums();   // GRN Fase 0.4 — grade dari SSOT
  if (!task) return null;
  const isKg = (task.unit || "").toLowerCase() === "kg";
  const kgm = kgPerUnit(product);
  const baseUnit = product?.base_unit || "meter";
  const sumLen = r2(rolls.reduce((a, x) => a + (Number(x.length) || 0), 0));
  const sumWt = r2(rolls.reduce((a, x) => a + (Number(x.weight) || 0), 0));
  const expected = Number(task.received_qty) || 0;
  const taskTotal = isKg ? sumWt : sumLen;
  // GRN Fase 0.3 — toleransi dari konfigurasi `receiving.line_qty_tolerance_pct` (via uom-options).
  const tol = Math.max(0.5, r2(expected * (Number(tolPct) || 0) / 100));
  const matched = Math.abs(taskTotal - expected) <= tol;
  // FASE C (D-10/D-27) — kelengkapan lot: wajib di form, penegakan server warn/block
  const lf = { supplier_dn: "", ...(lotFields || { supplier_lot: "", lot_number: "", shade_ref: "" }) };
  const needSj = !!task.po_id && sjMode !== "off" && !sjKnown.length && !lf.supplier_dn.trim();
  const blocking = (lotSettings?.enforcement_mode || "warn") === "block";
  const needSupplierLot = (lotSettings?.require_supplier_lot !== false) && !lf.supplier_lot.trim();
  const needDyeLot = (lotSettings?.require_dye_lot !== false)
    && rolls.some((r) => !(r.dye_lot || "").trim());
  const lotIncomplete = needSupplierLot || needDyeLot;

  const setField = (i, k, v) => setRolls(rolls.map((x, idx) => (idx === i ? { ...x, [k]: v } : x)));

  // FASE U — jumlah roll yang DIRENCANAKAN baris PO (dibawa ke tugas gudang sebagai
  // `expected_rolls`). `null` = PO lama/tanpa rencana roll → panel rencana tidak muncul
  // sama sekali (bukan "0 roll", yang berarti "tidak ada gulungan").
  const planRolls = (task.expected_rolls === null || task.expected_rolls === undefined
                     || task.expected_rolls === "") ? null : Number(task.expected_rolls);

  /** Buat N baris roll dengan panjang dibagi rata; baris terakhir menyerap pembulatan
      supaya Σ tetap SAMA dengan qty yang sudah diterima (validasi tidak jadi merah). */
  const fillPlanRolls = () => {
    if (!planRolls || planRolls < 1) return;
    const per = r2(expected / planRolls);
    const rows = Array.from({ length: planRolls }, (_, i) => {
      const len = i === planRolls - 1 ? r2(expected - per * (planRolls - 1)) : per;
      const src = rolls[i] || {};
      return {
        length: isKg && kgm > 0 ? r2(len / kgm) : len,
        weight: isKg ? len : (kgm > 0 ? r2(len * kgm) : Number(src.weight) || 0),
        dye_lot: src.dye_lot || "",
        grade: src.grade || "A",
      };
    });
    setRolls(rows);
  };
  // S2 (pelatihan 18 Nov) — pasangan panjang↔berat yang masih SESUAI faktor produk (mis. baris pertama yang diisi
  // otomatis dari qty diterima) ikut dihitung ulang. Dulu baris pertama 500 yard = 75,44 kg; panjangnya diubah ke 100
  // (dipecah per roll) tetapi beratnya tetap 75,44 → "Aktual lebih besar 80%" dan penerimaan diblokir.
  const sepadan = (x) => {
    const w = Number(x.weight) || 0;
    return w > 0 && Math.abs(w - r2((Number(x.length) || 0) * kgm)) <= Math.max(0.011, w * 0.002);
  };
  const updateDerived = (i, k, v) => {
    const row = { ...rolls[i], [k]: v };
    if (kgm > 0) {
      // Hanya isian UTAMA (panjang untuk tugas bersatuan panjang, berat untuk tugas kg) yang menyeret pasangannya yang
      // masih sepadan; berat aktual (catch-weight) yang diketik tidak pernah mengubah panjang.
      const auto = sepadan(rolls[i]) && k === (isKg ? "weight" : "length");
      if (k === "weight" && (!Number(rolls[i].length) || rolls[i]._autoLen || auto)) { row.length = r2((Number(v) || 0) / kgm); row._autoLen = true; }
      if (k === "length" && (!Number(rolls[i].weight) || rolls[i]._autoWt || auto)) { row.weight = r2((Number(v) || 0) * kgm); row._autoWt = true; }
      if (k === "length") row._autoLen = false;
      if (k === "weight") row._autoWt = false;
    }
    setRolls(rolls.map((x, idx) => (idx === i ? row : x)));
  };

  return (
    <FormModal open onClose={onClose} size="md" icon={PackageCheck} testId="gr-catchweight-modal" busy={submitting}
      error={error} title="Goods Receipt — Rincian Roll"
      subtitle={(
        <>
          {task.sku} · {task.product_name} — diterima <b>{formatQty(expected)} {task.unit}</b>
          {kgm > 0
            ? <span className="ml-1 text-kn-action">· catch-weight aktif: 1 {baseUnit} ≈ {formatDecimal(kgm, 3, 3)} kg</span>
            : <span className="ml-1 text-kn-warning-text">· tanpa faktor kg/m (isi panjang & berat manual)</span>}
        </>
      )}
      footer={(
        <div className="flex gap-2">
          <button type="button" data-testid="gr-submit-complete" onClick={onSubmit} disabled={submitting || !matched || (needSj && sjMode === "block")}
            className="primary-button flex-1 justify-center">
            <CheckCircle size={13} /> {submitting ? "Memproses…" : "Selesaikan Penerimaan"}
          </button>
          <button type="button" onClick={onClose} disabled={submitting} className="secondary-button">Batal</button>
        </div>
      )}>
        {/* FASE U — RENCANA ROLL dari baris PO dibawa ke layar tempat roll benar-benar
            LAHIR. Tanpa ini, PO "12 roll" bisa diselesaikan sebagai 1 roll dan papan PO
            akan mengumumkan "1 roll · 540 yard diterima" tanpa satu pun peringatan —
            angka yang benar (dihitung dari roll nyata) menyangkal rencana secara diam-diam.
            Jumlah roll TIDAK dipaksa sama: kenyataan gudang boleh berbeda (supplier
            menggabung/memecah gulungan), jadi ini PERINGATAN + tombol bantu, bukan blokir. */}
        {planRolls !== null && (
          <div data-testid="gr-plan-rolls"
            className={`mb-3 flex flex-wrap items-center gap-2 rounded-md border px-2.5 py-2 text-fs-12 ${
              rolls.length === planRolls
                ? "border-kn-divider bg-kn-success-soft text-kn-success-text"
                : "border-kn-divider bg-kn-warning-soft text-kn-warning-text"}`}>
            <span>
              Rencana PO: <b>{rollsText(planRolls)}</b> · form ini berisi <b>{rollsText(rolls.length)}</b>
              {rolls.length === planRolls ? " ✓" : " — pastikan sesuai gulungan fisik yang datang."}
            </span>
            {rolls.length !== planRolls && expected > 0 && (
              <button type="button" data-testid="gr-fill-plan-rolls" onClick={fillPlanRolls}
                className="secondary-button btn-sm ml-auto">
                Buat {rollsText(planRolls)} (bagi rata {formatQty(expected)} {task.unit})
              </button>
            )}
          </div>
        )}

        <div className="rounded-md border border-kn-divider overflow-hidden mb-3" data-testid="gr-lot-section">
          <div className="flex items-center gap-1.5 px-2 py-1.5 bg-kn-neutral-soft border-b border-kn-divider">
            <span className="text-fs-12 font-bold text-kn-text-2">
              Identitas Lot (1 batch penerimaan = 1 lot per dye lot)
            </span>
            <span className={`ml-auto text-fs-12 font-semibold ${blocking ? "text-kn-danger-text" : "text-kn-warning-text"}`}>
              {blocking ? "Mode blokir: wajib diisi" : "Mode peringatan: sangat disarankan"}
            </span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-2 px-2 py-2">
            <label className="grid gap-1">
              <span className="text-fs-12 font-bold text-kn-text-2">
                Nomor lot supplier {needSupplierLot && <span className="text-kn-danger-text">*</span>}
              </span>
              <input data-testid="gr-supplier-lot" type="text" value={lf.supplier_lot}
                placeholder="mis. SUP-2024-118"
                onChange={(e) => setLotFields({ ...lf, supplier_lot: e.target.value })}
                className={`border rounded px-2 py-1 text-fs-12 ${needSupplierLot ? "border-kn-warning-text bg-kn-warning-soft" : "border-kn-divider"}`} />
            </label>
            <label className="grid gap-1">
              <span className="text-fs-12 font-bold text-kn-text-2">
                Nomor SJ supplier {needSj && <span className="text-kn-danger-text">*</span>}
              </span>
              <input data-testid="gr-supplier-dn" type="text" value={sjKnown.length ? sjKnown.join(", ") : lf.supplier_dn}
                disabled={!!sjKnown.length} placeholder="mis. SJ/2610/0458"
                onChange={(e) => setLotFields({ ...lf, supplier_dn: e.target.value })}
                className={`border rounded px-2 py-1 text-fs-12 ${needSj ? "border-kn-warning-text bg-kn-warning-soft" : "border-kn-divider"}`} />
              {needSj && <span className="text-fs-12 text-kn-warning-text" data-testid="gr-supplier-dn-warning">
                {sjMode === "block" ? "Wajib diisi." : "Belum diisi — lot baru tidak akan membawa SJ asal."}</span>}
              {!!sjKnown.length && <span className="text-fs-12 text-kn-text-2">Sudah tercatat dari Kedatangan Barang.</span>}
            </label>
            <label className="grid gap-1">
              <span className="text-fs-12 font-bold text-kn-text-2">
                Referensi shade (opsional)
              </span>
              <input data-testid="gr-shade-ref" type="text" value={lf.shade_ref}
                placeholder="mis. SHADE-A"
                onChange={(e) => setLotFields({ ...lf, shade_ref: e.target.value })}
                className="field" />
            </label>
            <label className="grid gap-1">
              <span className="text-fs-12 font-bold text-kn-text-2">
                Tempel ke lot yang ada (opsional)
              </span>
              <input data-testid="gr-lot-number" type="text" value={lf.lot_number}
                placeholder="mis. KSC/LOT-2607-0012"
                onChange={(e) => setLotFields({ ...lf, lot_number: e.target.value })}
                className="field" />
            </label>
          </div>
          {lotIncomplete && (
            <p data-testid="gr-lot-warning" className="px-2 pb-2 text-fs-12 text-kn-warning-text">
              Data lot belum lengkap{needSupplierLot ? " · nomor lot supplier kosong" : ""}
              {needDyeLot ? " · ada roll tanpa dye lot" : ""}. Traceability & recall tidak akan
              lengkap{blocking ? " — penerimaan akan DITOLAK server." : "."}
            </p>
          )}
        </div>

        <div className="rounded-md border border-kn-divider overflow-hidden mb-3">
          <div className="hidden sm:grid grid-cols-[1fr_1fr_1fr_90px_36px] gap-1 px-2 py-1.5 bg-kn-neutral-soft text-fs-12 font-bold text-kn-text-2 border-b border-kn-divider">
            <span>Panjang ({baseUnit})</span><span>Berat (kg)</span><span>Dye Lot</span><span>Grade</span><span></span>
          </div>
          {rolls.map((row, i) => (
            <div key={i} data-testid={`gr-roll-row-${i}`} className="grid grid-cols-2 sm:grid-cols-[1fr_1fr_1fr_90px_36px] gap-1 px-2 py-1.5 border-b border-kn-divider last:border-0 items-center">
              <DecimalInput data-testid={`gr-roll-length-${i}`} value={row.length} placeholder="m"
                onChange={(v) => updateDerived(i, "length", parseDecimal(v) || 0)}
                className="field" />
              <DecimalInput data-testid={`gr-roll-weight-${i}`} value={row.weight} placeholder="kg"
                onChange={(v) => updateDerived(i, "weight", parseDecimal(v) || 0)}
                className="field" />
              <input data-testid={`gr-roll-dyelot-${i}`} type="text" value={row.dye_lot} placeholder="DL-…"
                onChange={(e) => setField(i, "dye_lot", e.target.value)}
                className={`border rounded px-2 py-1 text-fs-12 ${!(row.dye_lot || "").trim() && (lotSettings?.require_dye_lot !== false) ? "border-kn-warning-text bg-kn-warning-soft" : "border-kn-divider"}`} />
              <KNSelect className="field"
                value={row.grade} onValueChange={(v) => setField(i, "grade", v)} options={options("grade")} />
              <button type="button" aria-label="Hapus roll" data-testid={`gr-roll-remove-${i}`} onClick={() => setRolls(rolls.filter((_, idx) => idx !== i))}
                disabled={rolls.length <= 1} className="text-kn-danger-text hover:text-kn-danger-text disabled:opacity-30 justify-self-center">
                <X size={14} />
              </button>
            </div>
          ))}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <button type="button" data-testid="gr-add-roll" onClick={() => setRolls([...rolls, { length: 0, weight: 0, dye_lot: "", grade: "A" }])}
            className="ghost-button btn-sm">+ Tambah Roll</button>
          <div data-testid="gr-roll-totals" className={`text-fs-12 font-semibold ${matched ? "text-kn-success-text" : "text-kn-warning-text"}`}>
            Σ {rolls.length} roll: {sumLen} {baseUnit} · {sumWt} kg
            <span className="ml-2 font-normal text-kn-text-2">
              (validasi {isKg ? "berat" : "panjang"}: {taskTotal}/{r2(expected)} {task.unit}{matched ? " ✓" : ` — selisih > ±${tol}`})
            </span>
            {planRolls !== null && rolls.length !== planRolls && (
              <span className="ml-2 font-semibold text-kn-warning-text">
                · jumlah roll ≠ rencana PO ({rollsText(planRolls)})
              </span>
            )}
          </div>
        </div>

    </FormModal>
  );
}
