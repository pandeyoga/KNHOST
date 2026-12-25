/**
 * Susunan gudang: Zona, Lemari, Rak, Bin. ID tiap bagian dipertahankan saat ganti nama atau pindah.
 * Zona ditutup kecuali yang pertama, supaya gudang ratusan bin tetap ringan dibuka.
 */
import { useState } from "react";
import { ChevronDown, ChevronRight, Plus, Save, Trash2 } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import EmptyState from "../../../components/EmptyState";
import KNSelect from "../../../components/KNSelect";
import ListToolbar from "../../../components/ListToolbar";
import NodeRulesEditor from "./NodeRulesEditor";
import { TERMS, uid, fmtUnits } from "./locUtils";

const jumlahBin = (z) => (z.racks || []).reduce((s, r) => s + (r.levels || []).reduce((t, l) => t + (l.bins || []).length, 0), 0);

export default function StructureEditor({ zones, setZones, occByBin, canEdit, saving, onSave }) {
  const [ubah, setUbah] = useState({});
  const update = (fn) => setZones((prev) => { const n = JSON.parse(JSON.stringify(prev)); fn(n); return n; });
  const addZone = () => {
    const id = uid("zone");
    setUbah((u) => ({ ...u, [id]: true }));
    update((n) => n.push({ id, name: `${TERMS.zone} ${String.fromCharCode(65 + n.length)}`, racks: [] }));
  };
  // L10 LN-100-T03: pindah bin ke rak lain; ID bin tetap, bin yang berisi stok meminta alasan saat disimpan.
  const levels = zones.flatMap((z) => (z.racks || []).flatMap((r) => (r.levels || []).map((l) => ({
    value: l.id, label: `${z.name} › ${r.name} › ${l.name}` }))));
  const moveBin = (binId, toLevelId) => update((n) => {
    const all = n.flatMap((z) => (z.racks || []).flatMap((r) => r.levels || []));
    const from = all.find((l) => (l.bins || []).some((b) => b.id === binId));
    const to = all.find((l) => l.id === toLevelId);
    if (!from || !to || from === to) return;
    const idx = from.bins.findIndex((b) => b.id === binId);
    (to.bins = to.bins || []).push(from.bins.splice(idx, 1)[0]);
  });
  return (
    <div className="space-y-2" data-testid="lp-structure-editor">
      <ListToolbar testId="lp-structure-bar" count={canEdit ? "Kapasitas = jumlah roll per bin. Kosong berarti tanpa batas."
        : "Susunan ini hanya bisa diubah oleh yang berizin menyetujui di gudang."}
        actions={canEdit && (
          <>
            <Button icon={Plus} testId="lp-add-zone" onClick={addZone}>Tambah {TERMS.zone.toLowerCase()}</Button>
            <Button jenis="utama" icon={Save} testId="lp-save-structure" onClick={onSave} sibuk={saving}>Simpan susunan</Button>
          </>
        )} />
      {zones.length === 0 ? <EmptyState compact kind="empty" what="zona" title="Belum ada zona di gudang ini." testId="lp-structure-empty" />
        : zones.map((z, zi) => {
          const buka = ubah[z.id] ?? zi === 0;
          return (
            <section key={z.id} data-testid={`lp-zone-${zi}`} className="rounded-xl border border-kn-divider bg-white p-3">
              <NodeRow node={z} kind="zone" depthLabel={TERMS.zone} canEdit={canEdit} testId={`lp-zone-${zi}`}
                awalan={<IconButton kecil icon={buka ? ChevronDown : ChevronRight} label={buka ? "Tutup zona" : "Buka zona"} aria-expanded={buka}
                  testId={`lp-zone-${zi}-toggle`} onClick={() => setUbah((u) => ({ ...u, [z.id]: !buka }))} />}
                ringkas={`${(z.racks || []).length} ${TERMS.rack.toLowerCase()}, ${jumlahBin(z)} bin`}
                onChange={(v) => update((n) => { n[zi] = { ...n[zi], ...v }; })} onDelete={() => update((n) => n.splice(zi, 1))}
                onAdd={() => { setUbah((u) => ({ ...u, [z.id]: true })); update((n) => n[zi].racks.push({ id: uid("rack"), name: `${TERMS.rack} ${n[zi].racks.length + 1}`, levels: [] })); }}
                addLabel={TERMS.rack} />
              {buka && (z.racks || []).map((r, ri) => (
                <div key={r.id} className="mt-3 border-t border-kn-divider pt-3 sm:pl-6">
                  <NodeRow node={r} kind="rack" depthLabel={TERMS.rack} canEdit={canEdit} testId={`lp-rack-${zi}-${ri}`}
                    onChange={(v) => update((n) => { n[zi].racks[ri] = { ...n[zi].racks[ri], ...v }; })}
                    onDelete={() => update((n) => n[zi].racks.splice(ri, 1))}
                    onAdd={() => update((n) => n[zi].racks[ri].levels.push({ id: uid("level"), name: `${TERMS.level} ${n[zi].racks[ri].levels.length + 1}`, bins: [] }))} addLabel={TERMS.level} />
                  {(r.levels || []).map((l, li) => (
                    <LevelBlock key={l.id} level={l} path={[zi, ri, li]} update={update} occByBin={occByBin} canEdit={canEdit}
                      levels={levels} onMove={moveBin} />
                  ))}
                </div>
              ))}
            </section>
          );
        })}
    </div>
  );
}

function LevelBlock({ level, path: [zi, ri, li], update, occByBin, canEdit, levels, onMove }) {
  const lv = (n) => n[zi].racks[ri].levels[li];
  return (
    <div className="mt-2 sm:pl-6">
      <NodeRow node={level} kind="level" depthLabel={TERMS.level} canEdit={canEdit} testId={`lp-level-${zi}-${ri}-${li}`}
        onChange={(v) => update((n) => { n[zi].racks[ri].levels[li] = { ...lv(n), ...v }; })}
        onDelete={() => update((n) => n[zi].racks[ri].levels.splice(li, 1))}
        onAdd={() => update((n) => lv(n).bins.push({ id: uid("bin"), code: `BIN-${uid("").slice(-4).toUpperCase()}`, capacity_rolls: null }))} addLabel={TERMS.bin} />
      <div className="sm:pl-6">
        {(level.bins || []).map((b, bi) => (
          <BinRow key={b.id} bin={b} occ={occByBin[b.id]} canEdit={canEdit} testId={`lp-bin-${b.id}`}
            onChange={(v) => update((n) => { lv(n).bins[bi] = { ...lv(n).bins[bi], ...v }; })}
            onDelete={() => update((n) => lv(n).bins.splice(bi, 1))}
            moveOptions={levels.filter((o) => o.value !== level.id)} onMove={(to) => onMove(b.id, to)} />
        ))}
      </div>
    </div>
  );
}

function NodeRow({ node, kind, depthLabel, canEdit, testId, onChange, onDelete, onAdd, addLabel, awalan = null, ringkas = "" }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      {awalan}
      <label className="flex items-center gap-2 text-fs-13">
        <span className="w-14 text-kn-text-2">{depthLabel}</span>
        <input value={node.name || ""} disabled={!canEdit} onChange={(e) => onChange({ name: e.target.value })} data-testid={`${testId}-name`}
          className="field w-44 font-semibold" />
      </label>
      {ringkas && <span className="text-fs-13 text-kn-text-2">{ringkas}</span>}
      <NodeRulesEditor node={node} kind={kind} canEdit={canEdit} testId={testId} judul={`${depthLabel} ${node.name || ""}`} onChange={(v) => canEdit && onChange({
        function: v.function, rules: v.rules, ...(kind === "zone" ? { storage_form: v.storage_form || "" } : {}) })} />
      {canEdit && (
        <span className="ml-auto inline-flex gap-1.5">
          <Button kecil icon={Plus} testId={`${testId}-add`} onClick={onAdd}>{addLabel}</Button>
          <IconButton kecil icon={Trash2} label={`Hapus ${node.name || depthLabel}`} testId={`${testId}-delete`} onClick={onDelete} />
        </span>
      )}
    </div>
  );
}

function BinRow({ bin, occ, canEdit, testId, onChange, onDelete, moveOptions, onMove }) {
  return (
    <div data-testid={testId} className="flex flex-wrap items-center gap-2 border-t border-kn-divider py-1.5 text-fs-13 first:border-t-0">
      <input value={bin.code || ""} disabled={!canEdit} onChange={(e) => onChange({ code: e.target.value })} data-testid={`${testId}-code`}
        aria-label="Kode bin" placeholder="Kode bin" className="field w-32 font-mono" />
      <label className="flex items-center gap-1.5 text-kn-text-2">Kapasitas
        <input type="number" min="0" disabled={!canEdit} value={bin.capacity_rolls || ""} data-testid={`${testId}-capacity`}
          onChange={(e) => onChange({ capacity_rolls: e.target.value === "" ? null : Math.max(0, parseInt(e.target.value, 10) || 0) })}
          className="field !w-20 text-right" /> roll
      </label>
      <span className="text-kn-text-2" data-testid={`${testId}-occupied`}>
        {occ?.roll_count ? `Isi ${occ.roll_count} roll, ${fmtUnits(occ.occupied_by_unit)}` : "Kosong"}
      </span>
      <NodeRulesEditor node={bin} canEdit={canEdit} testId={testId} judul={`Bin ${bin.code || ""}`} onChange={(v) => canEdit && onChange({ function: v.function, rules: v.rules })} />
      {canEdit && (
        <span className="ml-auto inline-flex items-center gap-1.5">
          {moveOptions.length > 0 && (
            <KNSelect data-testid={`${testId}-move`} value="" placeholder="Pindah ke rak" aria-label={`Pindahkan bin ${bin.code || ""} ke rak lain`}
              className="field !w-44" options={moveOptions} searchable={moveOptions.length > 9} onValueChange={(v) => v && onMove(v)} />
          )}
          <IconButton kecil icon={Trash2} label={`Hapus bin ${bin.code || ""}`} testId={`${testId}-delete`} onClick={onDelete} />
        </span>
      )}
    </div>
  );
}
