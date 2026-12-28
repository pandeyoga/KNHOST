/**
 * Pop-up form Log Perjalanan & Master Kendaraan (dipakai VehicleLogsView).
 *
 * Fase 4 · R2 (L-03) — diekstrak dari `VehicleLogsView.jsx`; `.modal-card` buatan sendiri (klik latar tanpa gestur
 * utuh, tanpa Esc, tombol × tanpa nama) → `FormModal` baku: Esc lewat tumpukan lapisan, kaki Simpan menempel, layar
 * penuh 1 kolom di HP (isian SAMA dengan desktop — keputusan pemilik). Galat tetap di DALAM pop-up. Testid tetap
 * (`veh-log-modal`, `veh-form-modal`, `veh-log-*`, `veh-form-*`, `veh-log-save`, `veh-form-save`).
 */
import { useState } from "react";
import { Car, Route } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import DecimalInput from "../../components/DecimalInput";
import FormModal from "../../components/FormModal";
import KNDatePicker from "../../components/KNDatePicker";
import KNSelect from "../../components/KNSelect";
import MoneyInput from "../../components/MoneyInput";
import { apiErrorText } from "../../utils/apiError";
import { parseDecimal } from "../../utils/decimalInput";
import { formatCurrency, formatQty } from "../../utils/formatters";
import PemilikBarang, { usePemilikBarang } from "../../components/PemilikBarang";

export const JENIS = [
  { value: "mobil", label: "Mobil" }, { value: "motor", label: "Motor" },
  { value: "truk", label: "Truk" }, { value: "lainnya", label: "Lainnya" },
];

function F({ label, req, children }) {
  return (<div><label className="field-label">{label}{req && <span className="req"> *</span>}</label>{children}</div>);
}

function Footer({ onClose, onSave, busy, testId }) {
  return (<><Button onClick={onClose} disabled={busy}>Batal</Button><Button jenis="utama" testId={testId} onClick={onSave} sibuk={busy}>Simpan</Button></>);
}

const km = (v) => parseDecimal(v) || 0;   // "120,5" → 120.5

/** PT catatan baru: PT kendaraannya, PT yang disebut di formulir (layar gudang tidak memilih PT di bilah atas), atau PT yang aktif. */
const ptBaru = (pemilik, selectedEntity, entities, kendaraan) => kendaraan?.entity_id
  || (pemilik.tampil ? pemilik.nilai : selectedEntity && selectedEntity !== "all" ? selectedEntity : entities[0]?.id || "");

// ─── Log form (modal) ────────────────────────────────────────────────────────
export function LogFormModal({ form, vehicles, entities, selectedEntity, onClose, onSaved }) {
  const [f, setF] = useState(form);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const isEdit = !!f.id;
  const pemilik = usePemilikBarang();
  const upd = (k, v) => setF({ ...f, [k]: v });
  const total = (Number(f.bbm) || 0) + (Number(f.tol) || 0) + (Number(f.parkir) || 0) + (Number(f.lain_lain) || 0);
  const jarak = Math.max(0, km(f.km_akhir) - km(f.km_awal));

  async function save() {
    setErr("");
    if (!f.vehicle_id && !f.no_polisi) { setErr("Pilih kendaraan atau isi nomor polisinya."); return; }
    setBusy(true);
    try {
      const body = {
        vehicle_id: f.vehicle_id || "", no_polisi: f.no_polisi || "", tanggal: f.tanggal,
        km_awal: km(f.km_awal), km_akhir: km(f.km_akhir),
        bbm: Number(f.bbm) || 0, tol: Number(f.tol) || 0, parkir: Number(f.parkir) || 0, lain_lain: Number(f.lain_lain) || 0,
        tujuan: f.tujuan || "", driver: f.driver || "", pemakai: f.pemakai || "", mengetahui: f.mengetahui || "",
      };
      if (isEdit) await axios.patch(`${API}/vehicle-usage-logs/${f.id}`, body);
      else {
        const pt = ptBaru(pemilik, selectedEntity, entities, vehicles.find((v) => v.id === f.vehicle_id));
        if (!pt) { setErr(pemilik.kurang); return; }
        body.entity_id = pt;
        await axios.post(`${API}/vehicle-usage-logs`, body);
      }
      onSaved(isEdit ? "Perjalanan diperbarui" : "Perjalanan dicatat");
    } catch (e) { setErr(apiErrorText(e, "Gagal menyimpan log.")); } finally { setBusy(false); }
  }

  return (
    <FormModal open onClose={onClose} icon={Route} testId="veh-log-modal" busy={busy}
      title={isEdit ? "Ubah perjalanan" : "Catat perjalanan"} error={err}
      footer={<Footer onClose={onClose} onSave={save} busy={busy} testId="veh-log-save" />}>
      <div className="grid gap-3 sm:grid-cols-2">
        {/* Audit UI 24 Okt (137): wajib = kendaraan dari master ATAU No. Polisi (salah satu). */}
        <F label="Kendaraan" req>
          <KNSelect data-testid="veh-log-vehicle" className="field w-full" value={f.vehicle_id} onValueChange={(v) => { const veh = vehicles.find((x) => x.id === v); setF({ ...f, vehicle_id: v, no_polisi: veh?.no_polisi || f.no_polisi }); }}
            placeholder="Pilih kendaraan" options={vehicles.map((v) => ({ value: v.id, label: [v.no_polisi, v.nama || v.jenis].filter(Boolean).join(", ") }))} />
        </F>
        <F label="Nomor polisi (bila tidak ada di data)"><input data-testid="veh-log-nopol" className="field w-full" value={f.no_polisi} onChange={(e) => upd("no_polisi", e.target.value)} placeholder="B 1234 XX" /></F>
        {!isEdit && !f.vehicle_id && <PemilikBarang pemilik={pemilik} label="PT kendaraan" testId="veh-log-pemilik" selectClassName="field w-full" />}
        <F label="Tanggal"><KNDatePicker data-testid="veh-log-tanggal" value={f.tanggal} onChange={(v) => upd("tanggal", v)} clearable={false} /></F>
        <F label="Tujuan"><input data-testid="veh-log-tujuan" className="field w-full" value={f.tujuan} onChange={(e) => upd("tujuan", e.target.value)} placeholder="mis. Kirim sample ke pelanggan" /></F>
        <F label="KM awal"><DecimalInput data-testid="veh-log-kmawal" className="field w-full text-right" value={f.km_awal} onChange={(v) => upd("km_awal", v)} /></F>
        <F label="KM akhir"><DecimalInput data-testid="veh-log-kmakhir" className="field w-full text-right" value={f.km_akhir} onChange={(v) => upd("km_akhir", v)} /></F>
        <F label="BBM (Rp)"><MoneyInput testId="veh-log-bbm" className="field w-full text-right" value={f.bbm} onChange={(v) => upd("bbm", v)} /></F>
        <F label="Tol (Rp)"><MoneyInput testId="veh-log-tol" className="field w-full text-right" value={f.tol} onChange={(v) => upd("tol", v)} /></F>
        <F label="Parkir (Rp)"><MoneyInput testId="veh-log-parkir" className="field w-full text-right" value={f.parkir} onChange={(v) => upd("parkir", v)} /></F>
        <F label="Lain-lain (Rp)"><MoneyInput testId="veh-log-lain" className="field w-full text-right" value={f.lain_lain} onChange={(v) => upd("lain_lain", v)} /></F>
        <F label="Sopir"><input data-testid="veh-log-driver" className="field w-full" value={f.driver} onChange={(e) => upd("driver", e.target.value)} /></F>
        <F label="Pemakai"><input data-testid="veh-log-pemakai" className="field w-full" value={f.pemakai} onChange={(e) => upd("pemakai", e.target.value)} /></F>
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-md border border-kn-divider bg-kn-neutral-soft px-3 py-2">
        <span className="text-fs-13 text-kn-text-2">Jarak: <b className="tabular-nums">{formatQty(jarak)} km</b></span>
        <span className="text-fs-13 font-bold">Jumlah biaya: <span data-testid="veh-log-total" className="tabular-nums">{formatCurrency(total)}</span></span>
      </div>
    </FormModal>
  );
}

// ─── Vehicle master form (modal) ─────────────────────────────────────────────
export function VehicleFormModal({ form, entities, selectedEntity, onClose, onSaved }) {
  const [f, setF] = useState(form);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const isEdit = !!f.id;
  const pemilik = usePemilikBarang();
  const upd = (k, v) => setF({ ...f, [k]: v });

  async function save() {
    setErr("");
    if (!f.no_polisi?.trim()) { setErr("Nomor polisi wajib diisi."); return; }
    setBusy(true);
    try {
      const body = { no_polisi: f.no_polisi, nama: f.nama || "", jenis: f.jenis || "mobil", active: f.active !== false };
      if (isEdit) await axios.patch(`${API}/vehicles/${f.id}`, body);
      else {
        const pt = ptBaru(pemilik, selectedEntity, entities);
        if (!pt) { setErr("Pilih dulu kendaraan ini milik PT mana."); return; }
        await axios.post(`${API}/vehicles`, { ...body, entity_id: pt });
      }
      onSaved(isEdit ? "Kendaraan diperbarui" : "Kendaraan ditambahkan");
    } catch (e) { setErr(apiErrorText(e, "Gagal menyimpan kendaraan.")); } finally { setBusy(false); }
  }

  return (
    <FormModal open onClose={onClose} size="sm" icon={Car} testId="veh-form-modal" busy={busy}
      title={isEdit ? "Ubah kendaraan" : "Tambah kendaraan"} error={err}
      footer={<Footer onClose={onClose} onSave={save} busy={busy} testId="veh-form-save" />}>
      <div className="grid gap-3">
        <F label="Nomor polisi" req><input data-testid="veh-form-nopol" className="field w-full" value={f.no_polisi} onChange={(e) => upd("no_polisi", e.target.value)} placeholder="B 1234 XX" /></F>
        {!isEdit && <PemilikBarang pemilik={pemilik} label="Milik PT" testId="veh-form-pemilik" selectClassName="field w-full" />}
        <F label="Nama atau merek"><input data-testid="veh-form-nama" className="field w-full" value={f.nama} onChange={(e) => upd("nama", e.target.value)} placeholder="mis. Toyota Avanza" /></F>
        <F label="Jenis"><KNSelect data-testid="veh-form-jenis" className="field w-full" value={f.jenis} onValueChange={(v) => upd("jenis", v)} options={JENIS} /></F>
        <label className="flex items-center gap-2 text-fs-13"><input type="checkbox" data-testid="veh-form-active" checked={f.active !== false} onChange={(e) => upd("active", e.target.checked)} /> Aktif</label>
      </div>
    </FormModal>
  );
}
