/**
 * UAT 24 Okt (P15) — gabung beberapa PR (supplier & lokasi tujuan sama) menjadi SATU PO.
 *  · MergeSuggestions — saran kelompok PR dari server (supplier preferensi / supplier layak untuk semua barang).
 *  · MergeModal — pratinjau baris hasil lebur (SKU kembar = satu baris, alokasi per PR) lalu buat PO.
 */
import { useEffect, useMemo, useState } from "react";
import { Merge } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import Button from "../../components/Button";
import KNSelect from "../../components/KNSelect";
import ResponsiveTable from "../../components/ResponsiveTable";
import { Isian, Samping } from "./daftarBagian";
import FormModal from "../../components/FormModal";
import { formatCurrency, formatDate, formatQty } from "../../utils/formatters";
import { isGroupEntityPartner } from "../../components/GroupEntityBadge";
import { AlasanPemasok } from "./PemasokPesananKhusus";
import { AlasanLebih, useAlasanLebih } from "./AlasanLebih";

const openLines = (pr) => (pr.items || []).filter((it) => it.fulfillment_mode !== "makloon" && it.product_id
  && Number(it.quantity || 0) - Number(it.realized_qty || 0) > 0.0005);
export const canMerge = (pr) => ["approved", "converted"].includes(pr.status) && openLines(pr).length > 0;

/** Saran kelompok yang memuat permintaan yang sedang dicentang (`untuk` = id-nya); satu tombol per kelompok. */
export function MergeSuggestions({ entityId, onPick, reloadKey, canAct = true, untuk = [] }) {
  const [groups, setGroups] = useState([]);
  useEffect(() => {
    axios.get(`${API}/purchase-requisitions/merge-suggestions`, { params: entityId && entityId !== "all" ? { entity_id: entityId } : {} })
      .then((r) => setGroups(r.data?.groups || [])).catch(() => setGroups([]));
  }, [entityId, reloadKey]);
  const cocok = groups.filter((g) => g.prs.some((p) => untuk.includes(p.pr_id)));
  if (!canAct || !cocok.length) return null;
  return (
    <div className="flex basis-full flex-wrap items-center gap-2" data-testid="pr-merge-suggestions">
      <span className="text-fs-14 text-kn-text-2">Saran gabung:</span>
      {cocok.slice(0, 6).map((g) => (
        // Kunci kelompok = pemasok + gudang tujuan (G4-10).
        <Button key={`${g.entity_id}-${g.supplier_id}-${g.warehouse_id}`} kecil icon={Merge} testId={`pr-merge-pick-${g.supplier_id}-${g.warehouse_id}`}
          title={`${g.prs.map((p) => p.number).join(", ")}${g.needed_from ? `. Dibutuhkan ${formatDate(g.needed_from)}` : ""}${g.shared_sku ? ". Barang yang sama dilebur satu baris" : ""}`}
          onClick={() => onPick?.(g)}>
          <span className="min-w-0 text-left max-sm:whitespace-normal">{g.supplier_name} ke {g.warehouse_name || g.site_name}: {g.pr_count} permintaan, {formatCurrency(g.est_value)}</span>
        </Button>
      ))}
    </div>
  );
}

export function MergeModal({ prs, suppliers, presetSupplier = "", presetSupplierLabel = "", onClose, onDone }) {
  const prefs = [...new Set(prs.map((p) => p.preferred_supplier_id).filter(Boolean))];
  const [supplierId, setSupplierId] = useState(presetSupplier || (prefs.length === 1 ? prefs[0] : ""));
  // G4-10 — opsi "SUP-xxxx · Nama", tanpa badan usaha grup (PO ke PT grup ditolak server) & supplier nonaktif.
  // Supplier saran yang tidak ada di daftar termuat tetap ditampilkan (dulu pop-up terbuka dengan supplier kosong).
  const supplierOptions = useMemo(() => {
    const opts = (suppliers || []).filter((s) => !isGroupEntityPartner(s) && s.status !== "inactive")
      .map((s) => ({ value: s.id, label: s.code ? `${s.code} · ${s.name}` : s.name }));
    if (presetSupplier && !opts.some((o) => o.value === presetSupplier)) {
      opts.unshift({ value: presetSupplier, label: presetSupplierLabel || presetSupplier });
    }
    return opts;
  }, [suppliers, presetSupplier, presetSupplierLabel]);
  const [busy, setBusy] = useState(false);
  const lebih = useAlasanLebih();
  const [alasan, setAlasan] = useState("");   // G1-H — pemasok bukan pemenang sample pesanan khusus
  const [err, setErr] = useState("");
  const rows = useMemo(() => {
    const m = new Map();
    prs.forEach((pr) => openLines(pr).forEach((it) => {
      const k = it.product_id;
      const r = m.get(k) || { product_id: k, sku: it.sku, name: it.product_name, unit: it.unit, qty: 0, from: [] };
      const q = Number(it.quantity || 0) - Number(it.realized_qty || 0);
      r.qty += q;
      r.from.push(`${pr.number} (${formatQty(q)})`);
      if (r.unit !== it.unit) r.unitMismatch = true;
      m.set(k, r);
    }));
    return [...m.values()];
  }, [prs]);
  const sites = [...new Set(prs.map((p) => p.ship_to_site_name || p.warehouse_name || "—"))];
  const submit = async () => {
    setBusy(true); setErr("");
    try {
      const r = await axios.post(`${API}/purchase-requisitions/realize-many`, {
        pr_refs: prs.map((p) => ({ pr_id: p.id, line_nos: [] })), supplier_id: supplierId, supplier_reason: alasan.trim(), over_reason: lebih.kirim });
      onDone?.(r.data);
    } catch (e) { setErr(lebih.galat(e, "PO gabungan tidak bisa dibuat.")); }
    finally { setBusy(false); }
  };
  // Fase 4 · R3 (L-03) — `.modal-card` buatan sendiri → FormModal (layar penuh di HP, Esc berlapis, latar tidak
  // membuang pilihan supplier, galat di kaki pop-up). Testid `pr-merge-modal/-supplier/-preview/-submit` tetap.
  return (
    <FormModal open onClose={onClose} size="md" icon={Merge} testId="pr-merge-modal"
      title={`Gabung ${prs.length} permintaan jadi 1 PO`} subtitle={`${prs.map((p) => p.number).join(", ")} ke ${sites.join(" / ")}`}
      onSubmit={submit} busy={busy} error={err} submitTestId="pr-merge-submit" submitLabel="Buat 1 PO"
      submitDisabled={!supplierId || rows.some((r) => r.unitMismatch)}>
      {sites.length > 1 && <div className="notice-bar warning" data-testid="pr-merge-site-warn">Lokasi kirimnya berbeda. Satu PO hanya untuk satu lokasi.</div>}
      <Isian label="Pemasok *" className="mb-3">
        <KNSelect data-testid="pr-merge-supplier" className="field" value={supplierId} searchable onValueChange={setSupplierId}
          options={supplierOptions} placeholder="Pilih pemasok" />
      </Isian>
      <AlasanPemasok prs={prs} value={alasan} onChange={setAlasan} testId="pr-merge-supplier-reason" className="mb-3" />
      <AlasanLebih lebih={lebih} testId="pr-merge-over-reason" className="mb-3" />
      <ResponsiveTable testId="pr-merge-preview" rows={rows} rowKey="product_id" rowTestId={(r) => `pr-merge-row-${r.product_id}`} empty="Tidak ada barang yang bisa digabung."
        columns={[
          { key: "name", header: "Barang", render: (r) => <>{r.name}{r.unitMismatch && <Samping perlu>satuannya beda</Samping>}</> },
          { key: "sku", header: "Kode", mobile: "subtitle" },
          { key: "qty", header: "Jumlah PO", align: "right", mobile: "amount", render: (r) => `${formatQty(r.qty)} ${r.unit}` },
          { key: "from", header: "Dari permintaan", render: (r) => r.from.join(", ") },
        ]} />
    </FormModal>
  );
}
