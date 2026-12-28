/**
 * SelesaikanWO — PP-06: hasil produksi dicatat menurut yang sungguh terjadi. Panjang tiap roll jadi diisi satu per satu, bahan yang dipakai
 * ditandai rollnya (kosong = sistem mengambil roll tertua). Bila pemeriksaan barang datang menyala, hasilnya menunggu SPK Inspeksi dulu.
 */
import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import Button from "../../components/Button";
import DecimalInput from "../../components/DecimalInput";
import FormModal from "../../components/FormModal";
import { apiErrorText } from "../../utils/apiError";
import { parseDecimal, teksBaku } from "../../utils/decimalInput";
import { formatQty } from "../../utils/formatters";

const angka = (v) => parseDecimal(v) || 0;
const jumlah = (xs) => Math.round(xs.reduce((s, x) => s + x, 0) * 100) / 100;

/** Isian → badan permintaan. Bahan yang tidak diubah tidak dikirim, jadi server memakai resepnya. */
export function isianSelesai(wo, panjang, pakai) {
  const bahan = (wo.material_plan || []).map((b) => {
    const p = pakai[b.material_product_id] || {};
    const qty = p.qty === undefined || p.qty === "" ? null : angka(p.qty);
    return { material_product_id: b.material_product_id, qty: qty === null || Math.abs(qty - Number(b.required_qty || 0)) < 0.005 ? null : qty, roll_ids: p.roll_ids || [] };
  }).filter((b) => b.qty !== null || b.roll_ids.length);
  return { hasil: panjang.map(angka).filter((x) => x > 0), bahan };
}

export default function SelesaikanWO({ wo, onCancel, onSelesai }) {
  const sat = wo.output_unit || "";
  const [panjang, setPanjang] = useState([teksBaku(wo.planned_qty)]);
  const [pakai, setPakai] = useState({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const total = jumlah(panjang.map(angka));
  const beda = jumlah([total, -Number(wo.planned_qty || 0)]);
  const ubah = (pid, isi) => setPakai((p) => ({ ...p, [pid]: { ...(p[pid] || {}), ...isi } }));
  const kirim = async () => {
    setErr("");
    if (panjang.some((x) => !(angka(x) > 0))) { setErr("Isi panjang setiap roll hasil. Hapus baris yang tidak dipakai."); return; }
    setBusy(true);
    try { await onSelesai(isianSelesai(wo, panjang, pakai)); } catch (e) { setErr(apiErrorText(e, "Hasil produksi belum tersimpan.")); setBusy(false); }
  };
  return (
    <FormModal open onClose={onCancel} title={`Selesaikan ${wo.wo_number}`} subtitle={[wo.output_name, wo.warehouse_name].filter(Boolean).join(" · ")}
      testId="wo-complete-confirm" onSubmit={kirim} busy={busy} error={err} submitLabel="Selesaikan produksi" submitTestId="wo-complete-confirm-ok" submitDisabled={!(total > 0)}>
      <div className="grid gap-4 text-fs-14">
        <section>
          <h4 className="mb-1 font-bold">Hasil nyata per roll</h4>
          <ul className="grid gap-2">
            {panjang.map((x, i) => (
              <li key={i} className="flex items-center gap-2">
                <label className="flex min-w-0 flex-1 items-center gap-2"><span className="w-16 shrink-0 text-kn-text-2">Roll {i + 1}</span>
                  <DecimalInput data-testid={`wo-hasil-${i}`} className="field" value={x} onChange={(v) => setPanjang((p) => p.map((y, j) => (j === i ? v : y)))} />
                  <span className="shrink-0 text-kn-text-2">{sat}</span></label>
                {panjang.length > 1 && <Button jenis="teks" icon={Trash2} aria-label={`Hapus roll ${i + 1}`} testId={`wo-hasil-hapus-${i}`} onClick={() => setPanjang((p) => p.filter((_, j) => j !== i))} />}
              </li>
            ))}
          </ul>
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
            <Button kecil icon={Plus} testId="wo-hasil-tambah" onClick={() => setPanjang((p) => [...p, ""])}>Tambah roll</Button>
            <span data-testid="wo-hasil-total">Total <b>{formatQty(total)} {sat}</b>{Math.abs(beda) > 0.004 ? `, ${beda > 0 ? "lebih" : "kurang"} ${formatQty(Math.abs(beda))} dari rencana` : ", sesuai rencana"}</span>
          </div>
        </section>
        {(wo.material_plan || []).map((b) => {
          const pid = b.material_product_id, p = pakai[pid] || {}, dipilih = p.roll_ids || [];
          const rolls = (wo.roll_bahan || {})[pid] || [];
          const bebas = jumlah(rolls.filter((r) => dipilih.includes(r.id)).map((r) => Number(r.bebas || 0)));
          return (
            <section key={pid} data-testid={`wo-bahan-${pid}`}>
              <label className="grid grid-cols-1 gap-1 sm:grid-cols-[1fr_15rem] sm:items-center"><span><b>{b.name || "Bahan"}</b> <span className="text-kn-text-2">menurut resep {formatQty(b.required_qty)} {b.unit}</span></span>
                <span className="flex items-center gap-2 text-kn-text-2">Terpakai<DecimalInput data-testid={`wo-bahan-qty-${pid}`} className="field" value={p.qty ?? teksBaku(b.required_qty)} onChange={(v) => ubah(pid, { qty: v })} />{b.unit}</span></label>
              <p className="mt-1 text-fs-13 text-kn-text-2" data-testid={`wo-bahan-ket-${pid}`}>{dipilih.length ? `${dipilih.length} roll ditandai, ${formatQty(bebas)} ${b.unit || ""}.` : "Tandai roll yang dipakai. Bila tidak ditandai, sistem mengambil roll yang paling lama."}</p>
              {rolls.length > 0 && (
                <ul className="mt-1 max-h-44 divide-y divide-kn-divider overflow-y-auto rounded-md border border-kn-divider">
                  {rolls.map((r) => (
                    <li key={r.id}><label className="flex min-h-11 cursor-pointer items-center gap-2 px-2.5 py-1.5 text-fs-13">
                      <input type="checkbox" data-testid={`wo-bahan-roll-${r.id}`} checked={dipilih.includes(r.id)}
                        onChange={() => ubah(pid, { roll_ids: dipilih.includes(r.id) ? dipilih.filter((x) => x !== r.id) : [...dipilih, r.id] })} />
                      <b>{r.roll_no}</b><span className="truncate text-kn-text-2">{[r.lot && `lot ${r.lot}`, r.bin_code].filter(Boolean).join(" · ")}</span>
                      <span className="ml-auto shrink-0 tabular-nums">{formatQty(r.bebas)} {r.unit}</span></label></li>
                  ))}
                </ul>
              )}
            </section>
          );
        })}
        <p className="text-fs-13 text-kn-text-2">Langkah ini tidak bisa dibatalkan. Bila pemeriksaan barang datang menyala, hasilnya menunggu diputus di Inspeksi sebelum bisa dijual.</p>
      </div>
    </FormModal>
  );
}
