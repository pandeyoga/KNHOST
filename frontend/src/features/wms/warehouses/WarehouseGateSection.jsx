/**
 * Gerbang RFID per gudang (PREP-C, K-GDG-01, K-RFID-04): ada gerbang atau tidak, cara mencatat gerak, dan pasangan gerbang
 * masuk/keluar. Gudang tanpa gerbang memakai alat genggam.
 */
import { Plus, Trash2 } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import KNSelect from "../../../components/KNSelect";
import { Centang } from "../formParts";
import { CONFIRM_MODES, GATE_LAYOUTS, needsArbitration } from "./warehouseProfileUtils";

export default function WarehouseGateSection({ gate, setGate, devices = [], quantityMode = false }) {
  const devOpts = (rows) => [{ value: "", label: "Belum dipilih" }, ...rows.map((d) => ({ value: d.id, label: [d.code, d.name].filter(Boolean).join(", ") }))];
  const ins = devOpts(devices.filter((d) => d.direction !== "out"));
  const outs = devOpts(devices.filter((d) => d.direction !== "in"));
  const setPair = (i, patch) => setGate({ ...gate, pairs: gate.pairs.map((p, j) => (j === i ? { ...p, ...patch } : p)) });
  const addPair = () => setGate({ ...gate, pairs: [...gate.pairs, { id: "", name: `Gerbang ${gate.pairs.length + 1}`,
    in_device_id: "", out_device_id: "", layout: "", clear_zone_note: "" }] });
  return (
    <section data-testid="wh-profile-gate" className="space-y-3">
      <div>
        <span className="field-label">Gerbang RFID</span>
        {quantityMode && <p data-testid="wh-profile-gate-na" className="text-fs-13 text-kn-warning-text">Gudang ini mencatat jumlah tanpa tag, jadi gerbang dan alat genggam belum dipakai. Isian di bawah disimpan untuk nanti.</p>}
        <Centang testId="wh-profile-gate-toggle" checked={!!gate.has_gate} label="Gudang ini punya gerbang masuk dan keluar"
          onChange={() => setGate({ ...gate, has_gate: !gate.has_gate, confirm_mode: gate.has_gate ? "handheld" : "gate" })} />
        {!gate.has_gate && <p className="text-fs-13 text-kn-text-2">Gerak barang dicatat dengan alat genggam.</p>}
      </div>
      {gate.has_gate && (
        <>
          <label className="block"><span className="field-label">Cara mencatat gerak</span>
            <KNSelect data-testid="wh-profile-confirm-mode" value={gate.confirm_mode} options={CONFIRM_MODES} onValueChange={(v) => setGate({ ...gate, confirm_mode: v })} className="field w-full" />
          </label>
          {gate.pairs.map((p, i) => (
            <div key={p.id || `new-${i}`} data-testid={`wh-gate-pair-${i}`} className="grid grid-cols-1 gap-2 border-t border-kn-divider pt-3 sm:grid-cols-2">
              <label className="block"><span className="field-label">Nama gerbang</span>
                <input data-testid={`wh-gate-pair-name-${i}`} className="field w-full" value={p.name} onChange={(e) => setPair(i, { name: e.target.value })} />
              </label>
              <label className="block"><span className="field-label">Letak pintu</span>
                <KNSelect data-testid={`wh-gate-pair-layout-${i}`} value={p.layout} options={GATE_LAYOUTS} onValueChange={(v) => setPair(i, { layout: v })} className="field w-full" />
              </label>
              <label className="block"><span className="field-label">Alat pintu masuk</span>
                <KNSelect data-testid={`wh-gate-pair-in-${i}`} value={p.in_device_id} options={ins} onValueChange={(v) => setPair(i, { in_device_id: v })} className="field w-full" />
              </label>
              <label className="block"><span className="field-label">Alat pintu keluar</span>
                <KNSelect data-testid={`wh-gate-pair-out-${i}`} value={p.out_device_id} options={outs} onValueChange={(v) => setPair(i, { out_device_id: v })} className="field w-full" />
              </label>
              <label className="block sm:col-span-2"><span className="field-label">Catatan jarak rak terdekat</span>
                <span className="flex items-center gap-2">
                  <input data-testid={`wh-gate-pair-note-${i}`} className="field w-full" maxLength={300} value={p.clear_zone_note} onChange={(e) => setPair(i, { clear_zone_note: e.target.value })} />
                  <IconButton icon={Trash2} label={`Hapus ${p.name || "gerbang"}`} testId={`wh-gate-pair-del-${i}`} onClick={() => setGate({ ...gate, pairs: gate.pairs.filter((_, j) => j !== i) })} />
                </span>
              </label>
            </div>
          ))}
          <Button kecil icon={Plus} testId="wh-gate-pair-add" onClick={addPair}>Tambah gerbang</Button>
          {!devices.length && <p className="text-fs-13 text-kn-text-2">Belum ada alat gerbang yang terdaftar di gudang ini. Daftarkan di Pengaturan RFID, bagian Perangkat.</p>}
          {needsArbitration(gate) && (
            <p data-testid="wh-gate-arbitration" className="text-fs-13 text-kn-text-2">Pintu masuk dan keluar yang berdampingan perlu aturan penengah dan harus dicoba dulu di lapangan.</p>
          )}
        </>
      )}
    </section>
  );
}
