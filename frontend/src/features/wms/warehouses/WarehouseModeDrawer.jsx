/**
 * Siapa yang boleh memakai gudang: semua PT, atau PT tertentu saja (keputusan pemilik #3). Isi gudang per PT ditampilkan sebelum
 * menyimpan, karena gudang yang dijadikan khusus sementara berisi barang PT lain ditolak server (409).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import LoadingLine from "../../../components/LoadingLine";
import { entityFull, entityShort } from "../../../utils/entityLabel";
import { formatQty } from "../../../utils/formatters";
import { KelompokCentang, Pilihan } from "../formParts";
import { errText, patchWarehouse, warehouseOccupancy } from "./warehouseApi";

const jumlah = (o) => [o.rolls ? `${formatQty(o.rolls)} roll` : "",
  ...Object.entries(o.qty_by_unit || {}).map(([u, v]) => `${formatQty(v)} ${u}`)].filter(Boolean).join(", ") || `${formatQty(o.balances || 0)} saldo stok`;

export default function WarehouseModeDrawer({ warehouse, entities = [], onClose, onSaved }) {
  const [mode, setMode] = useState(warehouse.sharing_mode === "dedicated" ? "dedicated" : "shared");
  const [picked, setPicked] = useState(warehouse.entity_ids || []);
  const [occupancy, setOccupancy] = useState(null);
  const [loadingOcc, setLoadingOcc] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const activeEntities = useMemo(
    () => (entities || []).filter((e) => e && e.status !== "archived" && e.status !== "inactive"),
    [entities]
  );

  const loadOccupancy = useCallback(async () => {
    setLoadingOcc(true);
    try {
      setOccupancy(await warehouseOccupancy(warehouse.id));
    } catch (e) {
      setError(errText(e, "Gagal membaca isi gudang."));
    } finally {
      setLoadingOcc(false);
    }
  }, [warehouse.id]);

  useEffect(() => { loadOccupancy(); }, [loadOccupancy]);

  const owners = occupancy?.owners || [];
  // Pemilik stok yang AKAN terkurung bila mode disimpan seperti sekarang.
  const stranded = mode === "dedicated"
    ? owners.filter((o) => o.entity_id && !picked.includes(o.entity_id))
    : [];

  const toggle = (id) =>
    setPicked((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  const includeStranded = () =>
    setPicked((prev) => Array.from(new Set([...prev, ...stranded.map((o) => o.entity_id)])));

  const save = async () => {
    setError("");
    if (mode === "dedicated" && picked.length === 0) {
      setError("Pilih paling sedikit satu PT.");
      return;
    }
    setSaving(true);
    try {
      const updated = await patchWarehouse(warehouse.id, {
        sharing_mode: mode,
        entity_ids: mode === "dedicated" ? picked : [],
      });
      onSaved(updated, mode === "shared"
        ? `${warehouse.name} sekarang bisa dipakai semua PT.`
        : `${warehouse.name} sekarang khusus ${picked.map((id) => entityShort(activeEntities.find((e) => e.id === id))).join(", ")}.`);
    } catch (e) {
      setError(errText(e, "Gagal menyimpan pemakaian gudang."));
      setSaving(false);
    }
  };

  return (
    <FormModal open onClose={onClose} title={`Pemakaian ${warehouse.name}`} size="md" testId="wh-mode-drawer" busy={saving}
      footer={({ tutup }) => (
        <>
          <Button testId="wh-mode-close" onClick={tutup} disabled={saving}>Batal</Button>
          <Button jenis="utama" testId="wh-mode-save" onClick={save} sibuk={saving}>Simpan</Button>
        </>
      )}>
      <div className="space-y-4">
        <ErrorNotice message={error} onDismiss={() => setError("")} testId="wh-mode-error" />
        <div className="grid gap-3">
          <Pilihan name="wh-mode-edit" testId="wh-mode-shared" checked={mode === "shared"} onChange={() => setMode("shared")}
            label="Semua PT" ket="Semua PT boleh menerima, menyimpan, dan mengirim barang dari gudang ini." />
          <Pilihan name="wh-mode-edit" testId="wh-mode-dedicated" checked={mode === "dedicated"} onChange={() => setMode("dedicated")}
            label="PT tertentu" ket="Hanya PT yang dicentang yang melihat dan memakai gudang ini." />
        </div>
        {mode === "dedicated" && (
          <KelompokCentang judul="PT yang boleh memakai" testId="wh-mode-entity-picker" nilai={picked} onToggle={toggle} testIdOf={(id) => `wh-mode-entity-${id}`}
            items={activeEntities.map((e) => ({ key: e.id, label: entityFull(e) }))} />
        )}
        <div data-testid="wh-occupancy-panel">
          <span className="field-label">Isi gudang sekarang</span>
          {loadingOcc ? <LoadingLine text="Menghitung" /> : owners.length === 0
            ? <p data-testid="wh-occupancy-empty" className="text-fs-13 text-kn-text-2">Gudang ini kosong.</p>
            : (
              <dl className="grid gap-1 text-fs-13">
                {owners.map((o) => (
                  <div key={o.entity_id || "none"} data-testid={`wh-occupancy-${o.entity_id}`} className="flex flex-wrap justify-between gap-x-4">
                    <dt>{o.entity_name}</dt><dd className="tabular-nums">{jumlah(o)}</dd>
                  </div>
                ))}
              </dl>
            )}
        </div>
        {stranded.length > 0 && (
          <ErrorNotice testId="wh-mode-warning" actionLabel="Sertakan pemilik barang ini" onAction={includeStranded}
            message={`Gudang ini berisi ${stranded.map((o) => `${formatQty(o.rolls)} roll milik ${o.entity_name}`).join(" dan ")}. Kalau pemiliknya tidak dicentang, mereka tidak bisa lagi mengirim atau menerima dari sini.`} />
        )}
      </div>
    </FormModal>
  );
}
