/**
 * LotDetailPanel (FASE C · D-10) — jendela rincian lot dengan 4 tab:
 * Ringkasan (identitas + status) · Roll (label) · Asal dan turunan · Tarik kembali.
 * Dipisah dari view utama agar tiap file di bawah batas guardrail (<500 baris).
 */
import { useEffect, useState } from "react";
import { Printer } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { formatDateTime, formatQty } from "../../../utils/formatters";
import { entityShortFromCtx } from "../../../utils/entityLabel";
import { RollStatusBadge } from "../../wms/inventory/inventoryConstants";
import { reprintRollLabel, printRollLabelsBulk } from "../../../utils/rollLabels";
import KirimLabelQrButton from "../../rfid/KirimLabelQr";
import { CetakUlangButton } from "../../rfid/CetakUlangDialog";
import { PrintRfidButton } from "../../rfid/PrintRfidDialog";   // Paket B — cetak label RFID dari lot
import LotGenealogyTree from "./LotGenealogyTree";
import LotRecallPanel from "./LotRecallPanel";
import { LotStatusPill } from "./LotParts";
import Button, { IconButton } from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import LoadingLine from "../../../components/LoadingLine";
import PageTabs from "../../../components/PageTabs";
import ResponsiveTable from "../../../components/ResponsiveTable";
import RowMenu from "../../../components/RowMenu";
import { shortDateTime } from "./lotApi";

// UAT 24 Okt (audit UI tahap 2) — dulu "Dokumen sumber: cycle_count_found" (kode mentah) bila lot tanpa nomor dokumen.
const SOURCE_REF_LABEL = {
  cycle_count_found: "Temuan opname",
  initial: "Stok awal",
  legacy_roll: "Roll lama",
  makloon_order: "Order makloon",
  manual: "Diketik",
  sales_return: "Retur penjualan",
  transfer: "Pindah gudang",
  wms_task: "Tugas penerimaan gudang",
  purchase_order: "Pesanan pembelian",
  grn: "Kedatangan barang",
  production: "Produksi",
};
const sourceRefText = (ref) => {
  const r = ref || {};
  return r.number || SOURCE_REF_LABEL[r.type] || "dokumen lain";
};
// Roll terikat: nomor dokumen bila ada; id teknis (so_…) hanya di tooltip.
const BOUND_TYPE = { sales_order: "Pesanan penjualan", sample_order: "Pesanan sample", transfer: "Pindah gudang", makloon_order: "Order makloon" };
const boundText = (r) => {
  const ref = (r.reserved_ref && r.reserved_ref.id) ? r.reserved_ref : (r.earmarked_for || {});
  if (!ref.id && !ref.number) return "—";
  return ref.number || BOUND_TYPE[ref.type] || "Terikat dokumen";
};
// Peringatan server menyebut nama kolom ("Nomor lot supplier (supplier_lot) belum diisi") — buang nama kolomnya.
const cleanWarning = (w) => String(w || "").replace(/\s*\((?:supplier_lot|dye_lot|shade_ref)\)/g, "");

const TABS = [
  { id: "ringkasan", label: "Ringkasan" },
  { id: "rolls", label: "Roll" },
  { id: "silsilah", label: "Asal dan turunan" },
  { id: "recall", label: "Tarik kembali" },
];

export default function LotDetailPanel({
  lot, loading, genealogy, genealogyLoading, recall, recallLoading,
  tab, setTab, onClose, onOpenLot, canEdit, labelOf, warehouses = [],
  onSaveIdentity, onSplit, onMerge, onRework, onStatus, onLabel, savingIdentity,
  error = "", onDismissError,
}) {
  const [draft, setDraft] = useState({ supplier_lot: "", dye_lot: "", shade_ref: "", note: "", internal_alias: "", reason: "" });

  // UAT 24 Okt (audit UI tahap 2) — gudang/bin tampil sebagai id teknis ("wh_jakarta", "bin_sim_wh_jkt_w11_l1_01").
  // Nama gudang dari daftar yang sudah dimuat; kode bin dari peta lokasi gudang (dimuat sekali per gudang lot ini).
  const [binCodes, setBinCodes] = useState({});
  const whIds = [...new Set([lot?.warehouse_id, ...(lot?.rolls || []).flatMap((r) => [r.warehouse_id, r.last_scan?.warehouse_id])]
    .filter(Boolean))].sort().join(",");
  useEffect(() => {
    if (!whIds) return undefined;
    let alive = true;
    Promise.all(whIds.split(",").map((w) => axios.get(`${API}/warehouses/${w}/locations`)
      .then((r) => r.data?.bins || []).catch(() => [])))
      .then((lists) => {
        if (!alive) return;
        const map = {};
        lists.flat().forEach((b) => { if (b?.bin_id) map[b.bin_id] = b.code || b.path || "tanpa kode"; });
        setBinCodes(map);
      });
    return () => { alive = false; };
  }, [whIds]);
  // FIX-8 (G-OUT-02) — gudang/bin tak dikenal: teks, bukan id mentah.
  const whName = (id) => (id ? (warehouses.find((w) => w.id === id)?.name || "Gudang lain") : "—");
  const binName = (id) => (id ? (binCodes[id] || "tanpa kode") : "");

  useEffect(() => {
    setDraft({
      supplier_lot: lot?.supplier_lot || "", dye_lot: lot?.dye_lot || "",
      shade_ref: lot?.shade_ref || "", note: lot?.note || "", internal_alias: lot?.internal_alias || "", reason: "",
    });
  }, [lot?.id, lot?.supplier_lot, lot?.dye_lot, lot?.shade_ref, lot?.note, lot?.internal_alias]);

  if (!lot) {
    return (
      <DetailPopup open onClose={onClose} error={error} onDismissError={onDismissError} title="Lot" testId="lot-detail" maxWidth="max-w-5xl">
        {loading ? <LoadingLine text="Memuat lot…" testId="lot-detail-loading" /> : <p>Lot ini belum bisa dibuka. Tutup lalu coba lagi.</p>}
      </DetailPopup>
    );
  }
  const rolls = lot.rolls || [];
  const warnings = lot.warnings || [];

  const labelRoll = (r) => ({ ...r, product_name: lot.product_name, lot: lot.lot_number, supplier_lot: r.supplier_lot || lot.supplier_lot,
    supplier_dn_number: r.supplier_dn_number || (lot.supplier_dn_numbers || []).join(", ") });
  const aksi = (
    <>
      {canEdit && <Button kecil testId="lot-action-status" onClick={onStatus}>Ubah status</Button>}
      {canEdit && (
        <RowMenu testId="lot-aksi" label="Aksi lain" items={[
          { key: "split", label: "Pisahkan sebagian roll", testId: "lot-action-split", disabled: rolls.length < 2, title: rolls.length < 2 ? "Butuh paling sedikit 2 roll" : undefined, onClick: onSplit },
          { key: "merge", label: "Gabungkan dengan lot lain", testId: "lot-action-merge", onClick: onMerge },
          { key: "rework", label: "Buat lot hasil proses ulang", testId: "lot-action-rework", onClick: onRework },
        ]} />
      )}
    </>
  );
  return (
    <DetailPopup open onClose={onClose} error={error} onDismissError={onDismissError} testId="lot-detail" maxWidth="max-w-5xl" title={lot.lot_number}
      subtitle={[lot.product_name, labelOf("stage", lot.stage), `${lot.roll_count} roll, sisa ${formatQty(lot.qty_remaining)} ${lot.unit}`].filter(Boolean).join(" · ")}
      badges={<LotStatusPill value={lot.lot_status} label={labelOf("lot_status", lot.lot_status)} testId="lot-detail-status" />} actions={aksi}>
      <div data-testid="lot-detail-panel" className="grid gap-4 text-fs-14">
        <PageTabs value={tab} onChange={setTab} ariaLabel="Rincian lot" testId="lot-tabs"
          tabTestId={(k) => `lot-tab-${k}`} tabs={TABS.map((t) => ({ key: t.id, label: t.label }))} />
        {loading && <LoadingLine text="Memuat lot…" testId="lot-detail-loading" />}

        {!loading && tab === "ringkasan" && (
          <div className="grid gap-4" data-testid="lot-tabpanel-ringkasan">
            {warnings.length > 0 && <div data-testid="lot-detail-warnings" className="text-kn-warning-text">{warnings.map((w) => <p key={w}>{cleanWarning(w)}</p>)}</div>}
            <dl className="grid grid-cols-1 gap-x-6 gap-y-2 sm:grid-cols-2">
              {[["Pemilik", lot.owner_entity_name || entityShortFromCtx(lot.owner_entity_id, "Belum diisi")],
                ["Gudang", lot.warehouse_name || whName(lot.warehouse_id)],
                ["Pemasok", lot.supplier_name || "Belum diisi"],
                ["Asal", `${labelOf("lot_source", lot.source)}, ${sourceRefText(lot.source_ref)}`],
                ["Jumlah awal", `${formatQty(lot.qty_initial)} ${lot.unit}`],
                ["Sisa tersedia", `${formatQty(lot.qty_available)} ${lot.unit}`],
                ["Roll aktif", `${lot.active_roll_count ?? 0} dari ${lot.roll_count ?? 0}`],
                ["Dibuat", [shortDateTime(lot.created_at), lot.created_by_name || lot.created_by].filter(Boolean).join(", ")],
                ["Jenis kain", labelOf("fabric_type", lot.fabric_type)],
                (lot.legacy_lot_codes || []).length > 0 && ["Kode lot lama", <span key="l" data-testid="lot-detail-legacy">{lot.legacy_lot_codes.join(", ")}</span>],
                (lot.supplier_dn_numbers || []).length > 0 && ["Surat jalan pemasok", <span key="s" data-testid="lot-supplier-dn-view">{lot.supplier_dn_numbers.join(", ")}</span>],
                (lot.process || {}).process_type && ["Proses pembentuk", [labelOf("process_type", lot.process.process_type), lot.process.partner_name].filter(Boolean).join(", ")],
              ].filter(Boolean).map(([k, v]) => (
                <div key={k} className="flex justify-between gap-3 border-b border-kn-divider pb-1"><dt className="text-kn-text-2">{k}</dt><dd className="text-right font-semibold">{v}</dd></div>
              ))}
            </dl>
            <div data-testid="lot-direct-relations" className="grid gap-1">
              {[["Berasal dari", lot.parents, "lot-parent"], ["Menjadi", lot.children, "lot-child"]].map(([label, daftar, tid]) => (daftar || []).length > 0 && (
                <p key={tid} className="flex flex-wrap items-center gap-2">{label}
                  {daftar.map((p) => <Button key={p.id} kecil testId={`${tid}-${p.id}`} onClick={() => onOpenLot(p.id)}>{p.lot_number}</Button>)}</p>
              ))}
            </div>
            <form className="grid gap-3 border-t border-kn-divider pt-4" onSubmit={(e) => { e.preventDefault(); onSaveIdentity(draft); }}>
              <p data-testid="lot-canonical-number"><b>Identitas lot.</b> Nomor {lot.lot_number} tidak bisa diubah
                {lot.supplier_lot ? <>; lot pabrik <b data-testid="lot-supplier-lot-view">{lot.supplier_lot}</b></> : null}
                {lot.internal_alias ? <>; alias <b data-testid="lot-alias-view">{lot.internal_alias}</b></> : null}.</p>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {[["supplier_lot", "Lot pabrik (pemasok)", "Contoh: 234"],
                  ["dye_lot", "Dye lot", "Contoh: DL-RED-01"],
                  ["shade_ref", "Acuan warna", "Contoh: Pantone 18-1663"],
                  ["note", "Catatan", "Contoh: kiriman kedua"],
                  ["internal_alias", "Alias KN", "Contoh: KN A"],
                  ["reason", "Alasan perubahan", "Wajib bila lot sudah berisi roll"]].map(([k, label, ph]) => (
                  <label key={k} className="block">
                    <span className="mb-1 block text-fs-13 font-semibold">{label}</span>
                    <input data-testid={`lot-edit-${k}`} className="field" disabled={!canEdit} value={draft[k]} placeholder={ph}
                      onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} />
                  </label>
                ))}
              </div>
              {canEdit && <div><Button jenis="utama" type="submit" sibuk={savingIdentity} testId="lot-edit-save">Simpan identitas</Button></div>}
            </form>
            <LotIdentityHistory items={lot.identity_history || []} />
            <section className="grid gap-2">
              <h4 className="font-bold">Riwayat status mutu</h4>
              <ResponsiveTable testId="lot-status-history" rows={(lot.status_history || []).slice().reverse()} rowKey={(h, i) => `${h.timestamp}-${i}`} empty="Status belum pernah diubah."
                columns={[
                  { key: "status", header: "Status", mobile: "title", render: (h) => `${labelOf("lot_status", h.status)}${h.status_before ? `, dari ${labelOf("lot_status", h.status_before)}` : ""}` },
                  { key: "timestamp", header: "Waktu", mobile: "subtitle", render: (h) => shortDateTime(h.timestamp) },
                  { key: "user", header: "Oleh" },
                  { key: "reason", header: "Alasan", wrap: true, mobileWrap: true },
                ]} />
            </section>
          </div>
        )}

        {!loading && tab === "rolls" && (
          <div data-testid="lot-tabpanel-rolls" className="grid gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <Button kecil icon={Printer} testId="lot-action-label" onClick={onLabel}>Label lot</Button>
              <Button kecil icon={Printer} testId="lot-action-print-roll-labels" disabled={rolls.length === 0} onClick={() => printRollLabelsBulk(rolls.map(labelRoll))}>Label {rolls.length} roll</Button>
              <KirimLabelQrButton rolls={rolls} source={`lot:${lot.id}`} testId="lot-action-queue-roll-labels" infoTestId="lot-action-queue-info"
                className="secondary-button btn-sm" disabled={rolls.length === 0} label="Kirim ke printer" />
              {rolls.length > 0 && <PrintRfidButton source={`lot:${lot.id}`} testId="lot-action-print-rfid"
                className="secondary-button btn-sm" title={`Cetak label RFID lot ${lot.lot_number || ""}`.trim()} />}
              {rolls.length > 0 && <CetakUlangButton source={`lot:${lot.id}`} testId="lot-action-cetak-ulang" ikon={14} className="secondary-button btn-sm" />}
            </div>
            <ResponsiveTable testId="lot-rolls" rows={rolls} rowKey="id" rowTestId={(r) => `lot-roll-${r.id}`} empty="Rollnya sudah pindah ke lot turunan. Lihat tab Asal dan turunan."
              actions={(r) => <IconButton kecil icon={Printer} testId={`lot-roll-reprint-${r.id}`} label={`Cetak ulang label ${r.roll_no}`} onClick={() => reprintRollLabel(labelRoll(r))} />}
              columns={[
                { key: "roll_no", header: "Roll", mobile: "title", render: (r) => <b>{r.roll_no}</b> },
                { key: "tempat", header: "Gudang, rak", mobile: "subtitle", lebar: 200, render: (r) => `${whName(r.warehouse_id)}${r.bin_id ? `, ${binName(r.bin_id)}` : ""}` },
                { key: "grade", header: "Grade" },
                { key: "dye_lot", header: "Dye lot" },
                { key: "length_initial", header: "Awal", align: "right", render: (r) => formatQty(r.length_initial) },
                { key: "length_remaining", header: "Sisa", align: "right", mobile: "amount", render: (r) => `${formatQty(r.length_remaining)} ${r.unit || ""}` },
                { key: "terikat", header: "Disisihkan untuk", render: (r) => boundText(r) },
                { key: "last_scan", header: "Terakhir dipindai", lebar: 190, render: (r) => (r.last_scan ? <span data-testid={`lot-roll-last-scan-${r.id}`} title={[whName(r.last_scan.warehouse_id), r.last_scan.bin_id ? binName(r.last_scan.bin_id) : ""].filter(Boolean).join(", ")}>{formatDateTime(r.last_scan.at)}</span> : "") },
                { key: "status", header: "Status", mobile: "badge", render: (r) => <RollStatusBadge status={r.status} /> },
              ]} />
          </div>
        )}
        {!loading && tab === "silsilah" && (
          <div data-testid="lot-tabpanel-silsilah"><LotGenealogyTree data={genealogy} loading={genealogyLoading} onOpenLot={onOpenLot} labelOf={labelOf} /></div>
        )}
        {!loading && tab === "recall" && (
          <div data-testid="lot-tabpanel-recall"><LotRecallPanel data={recall} loading={recallLoading} /></div>
        )}
      </div>
    </DetailPopup>
  );
}

const FIELD_LABEL = { supplier_lot: "Lot pemasok", dye_lot: "Dye lot", supplier_id: "Pemasok", supplier_name: "Nama pemasok", internal_alias: "Alias KN" };

// LN-014 — riwayat pemetaan identitas lot (sebelum → sesudah, alasan, pengubah).
function LotIdentityHistory({ items }) {
  if (!items.length) return null;
  return (
    <section className="grid gap-2" data-testid="lot-identity-history">
      <h4 className="font-bold">Riwayat identitas</h4>
      <ResponsiveTable testId="lot-identitas" rows={items.slice().reverse()} rowKey={(h, i) => `${h.at}-${i}`} columns={[
        { key: "field", header: "Isian", mobile: "title", render: (h) => FIELD_LABEL[h.field] || h.field },
        { key: "before", header: "Sebelum", render: (h) => h.before || "Kosong" },
        { key: "after", header: "Sesudah", render: (h) => h.after || "Kosong" },
        { key: "by", header: "Oleh", mobile: "subtitle", render: (h) => [h.by, formatDateTime(h.at)].filter(Boolean).join(", ") },
        { key: "reason", header: "Alasan", wrap: true, mobileWrap: true },
      ]} />
    </section>
  );
}
