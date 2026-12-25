/**
 * PricelistModals — pop-up "Set harga" & "Riwayat harga" layar Harga per Badan Usaha (`PricelistView`).
 * Fase 3 · P3: diekstrak dari `PricelistView.jsx` (berkas layar < 500 baris) dan dipindah ke cangkang baku
 * `FormModal` (L-03: Esc/latar aman INV-UI-01/10, layar penuh 1 kolom di HP). Isian & perilaku tidak berubah.
 */
import { useCallback, useEffect, useState } from "react";
import KNDatePicker from "@/components/KNDatePicker";
import MoneyInput from "@/components/MoneyInput";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import EntityBadge from "../../components/EntityBadge";
import FormModal from "../../components/FormModal";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatDate, todayWib } from "../../utils/formatters";
import useSimpanUsang from "../../hooks/useSimpanUsang";
import { Field } from "../rnd/RndField";
import { parseDecimal, teksBaku } from "../../utils/decimalInput";

const KOLOM_RIWAYAT = [
  { key: "sell_price", header: "Harga", type: "money" }, { key: "valid_from", header: "Mulai", type: "date" }, { key: "valid_until", header: "Sampai", type: "date" },
  { key: "effective_status", header: "Status", get: (r) => (STATUS_META[r.effective_status] || STATUS_META.inactive).label }, { key: "note", header: "Catatan" },
];

const STATUS_META = {
  current: { label: "Berlaku", tone: "success" }, scheduled: { label: "Terjadwal", tone: "info" },
  expired: { label: "Kedaluwarsa", tone: "neutral" }, inactive: { label: "Nonaktif", tone: "neutral" },
};

export function SetPriceModal({ row, entityId, entityName, onClose, onSaved }) {
  const today = todayWib();
  const [price, setPrice] = useState(row.entity_price != null ? teksBaku(row.entity_price) : "");
  const [validFrom, setValidFrom] = useState(today);
  const [validUntil, setValidUntil] = useState("");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [localError, setLocalError] = useState("");

  // P1-C — harga PT yang tampil saat layar ini dibuka ikut dikirim: sudah diganti orang lain → diberi tahu dulu.
  const [dilihat] = useState({ sell_price: row.entity_price ?? null });
  const usang = useSimpanUsang(dilihat, { terapkan: (p) => setPrice(p.sell_price != null ? teksBaku(p.sell_price) : "") });
  const numeric = parseDecimal(price);
  const diff = Number.isFinite(numeric) ? numeric - Number(row.global_price || 0) : 0;

  const save = async () => {
    setLocalError("");
    const p = parseDecimal(price);
    if (!p || p <= 0) { setLocalError("Harga jual harus lebih dari 0."); return; }
    setSaving(true); usang.lupakan();
    try {
      await axios.post(`${API}/pricelist`, {
        product_id: row.product_id, sell_price: p, entity_id: entityId,
        valid_from: validFrom, valid_until: validUntil, note, dilihat: usang.acuan(),
      });
      onSaved();
    } catch (e) {
      if (!usang.tangkap(e)) setLocalError(apiErrorText(e, "Gagal menyimpan harga."));
      setSaving(false);
    }
  };

  return (
    <FormModal open onClose={onClose} size="sm" title={`Harga ${entityName}`} subtitle={`${row.product_name} (${row.sku})`}
      testId="pl-setprice-modal" busy={saving} error={localError} usang={usang} onSubmit={save} submitLabel="Simpan harga" submitTestId="pl-setprice-save">
      <div className="space-y-3">
        <p className="text-fs-14 text-kn-text-2">
          Harga global {formatCurrency(row.global_price)} per {row.base_unit}{row.hpp_ref > 0 ? `, harga pokok ${formatCurrency(row.hpp_ref)}` : ""}
        </p>
        <Field label={`Harga jual ${entityName} per ${row.base_unit}`}>
          <MoneyInput testId="pl-input-price" value={price} onChange={(v) => setPrice(v)} autoFocus />
          {Number.isFinite(numeric) && numeric > 0 && (
            <span data-testid="pl-price-diff" className="mt-1 block text-fs-12 text-kn-text-2">
              {diff === 0 ? "Sama dengan harga global."
                : `${diff > 0 ? "Lebih tinggi" : "Lebih rendah"} ${formatCurrency(Math.abs(diff))} dari harga global.`}
              {row.hpp_ref > 0 && numeric < row.hpp_ref && <b className="text-kn-danger-text"> Di bawah harga pokok.</b>}
            </span>
          )}
        </Field>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div><span className="field-label">Berlaku mulai</span><KNDatePicker data-testid="pl-input-from" value={validFrom} onChange={setValidFrom} /></div>
          <div><span className="field-label">Berlaku sampai (boleh kosong)</span><KNDatePicker data-testid="pl-input-until" value={validUntil} onChange={setValidUntil} /></div>
        </div>
        <Field label="Catatan (boleh kosong)">
          <input data-testid="pl-input-note" className="field" placeholder="Contoh: penyesuaian harga triwulan 3" value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        <p className="text-fs-12 text-kn-text-2">Harga lama ditutup pada tanggal mulai harga baru dan tetap terlihat di riwayat.</p>
      </div>
    </FormModal>
  );
}

// ─── Riwayat Harga Modal ─────────────────────────────────────────────────────
export function HistoryModal({ row, entityId, entities, canManage, onClose, onChanged }) {
  const [records, setRecords] = useState([]);
  const d = useDaftarLokal(records, null, { pageSize: 25 });
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");
  const [gagal, setGagal] = useState("");

  const load = useCallback(async () => {
    setLoading(true); setErr("");
    try {
      const res = await axios.get(`${API}/pricelist/records`,
        { params: { product_id: row.product_id, entity_id: entityId } });
      setRecords(Array.isArray(res.data) ? res.data : []);
    } catch (e) {
      setErr(apiErrorText(e, "Gagal memuat riwayat."));
    } finally {
      setLoading(false);
    }
  }, [row.product_id, entityId]);

  useEffect(() => { load(); }, [load]);

  const deactivate = async (id) => {
    setGagal("");
    try {
      await axios.delete(`${API}/pricelist/${id}`);
      load(); onChanged();
    } catch (e) {
      setGagal(apiErrorText(e, "Gagal menonaktifkan harga."));
    }
  };

  return (
    <DetailPopup open onClose={onClose} title="Riwayat harga" subtitle={row.product_name} testId="pl-history-modal" maxWidth="max-w-3xl"
      badges={<EntityBadge entityId={entityId} entities={entities} />}>
      <ErrorNotice message={gagal} onDismiss={() => setGagal("")} testId="pl-history-gagal" />
      <ResponsiveTable testId="pl-history" rows={d.pageRows} rowTestId={(r) => `pl-hist-row-${r.id}`} what="riwayat harga" loading={loading} error={err} onRetry={load}
        empty={`Belum ada harga khusus badan usaha untuk produk ini. Harga yang dipakai: harga global ${formatCurrency(row.global_price)}.`}
        columns={[
          { key: "sell_price", header: "Harga", align: "right", mobile: "amount", render: (r) => <b>{formatCurrency(r.sell_price)}</b> },
          { key: "valid_from", header: "Mulai", mobile: "title", render: (r) => formatDate(r.valid_from) },
          { key: "valid_until", header: "Sampai", render: (r) => (r.valid_until ? formatDate(r.valid_until) : "Seterusnya") },
          { key: "effective_status", header: "Status", mobile: "badge", render: (r) => {
            const m = STATUS_META[r.effective_status] || STATUS_META.inactive;
            return <StatusBadge tone={m.tone} label={m.label} />;
          } },
          { key: "note", header: "Catatan", wrap: true, render: (r) => r.note || "—" },
        ]}
        actions={canManage ? (r) => r.status !== "inactive" && <Button jenis="teks" kecil testId={`pl-deactivate-${r.id}`} onClick={() => deactivate(r.id)}>Nonaktifkan</Button> : undefined}
        footer={records.length > 25 ? <PaginationBar {...d.pager} label="harga" testId="pricelist-records-pager"
          exportConfig={{ columns: KOLOM_RIWAYAT, rows: d.pageRows, fetchAll: async () => records, filename: `riwayat-harga-${row.sku}` }} /> : null} />
    </DetailPopup>
  );
}
