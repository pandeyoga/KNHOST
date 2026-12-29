/**
 * UAT 24 Okt (P1 + P6) — Kepemilikan desain (white label / customer label), klaim pelanggan, data pemakaian
 * (siapa membeli, berapa SO, qty, repeat) dan tautan desain → induk/SKU.
 * Keputusan klaim oleh Manajer (P1-K1); pembeli lama tetap boleh repeat dari stok yang ada.
 */
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import KNSelect from "../../components/KNSelect";
import { can } from "../../config/roles";
import Button from "../../components/Button";
import FormModal from "../../components/FormModal";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { askReason, REASON_MIN_LENGTH } from "../../services/confirmService";
import { formatDate, formatCurrency, formatQty } from "../../utils/formatters";
import { Bagian, Isian } from "../purchasing/daftarBagian";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import PelangganSelect from "../crm/picker/PelangganSelect";

const errText = (e, fb) => e?.response?.data?.detail || fb;

/** Lencana kepemilikan: bebas dijual ("White label") atau khusus satu pelanggan ("Customer label"). */
export function OwnershipBadge({ d, testId }) {
  const customer = d?.ownership === "customer";
  return (
    <span data-testid={testId} title={customer ? `Hanya untuk ${d.owner_customer_name}` : "Boleh dijual ke siapa saja"}>
      <StatusBadge tone={customer || d?.claim_pending ? "warning" : "neutral"}
        label={`${customer ? `Customer label · ${d.owner_customer_name || "pelanggan"}` : "White label"}${d?.claim_pending ? " · klaim menunggu" : ""}`} />
    </span>
  );
}

const KOSONG = { mode: "", customer_id: "", reason: "", template_id: "" };

export default function DesignOwnershipPanel({ d, currentUser, onChanged }) {
  const perms = currentUser?.permissions;
  const canClaim = can(perms, "design_ownership", "claim");
  const canDecide = can(perms, "design_ownership", "decide");
  const canLink = can(perms, "product", "update");
  const [usage, setUsage] = useState(null);
  const [galatPakai, setGalatPakai] = useState("");
  const [templates, setTemplates] = useState([]);
  const [form, setForm] = useState(KOSONG);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const loadUsage = useCallback(() => {
    axios.get(`${API}/design-gallery/${d.id}/usage`).then((r) => { setUsage(r.data); setGalatPakai(""); }).catch((e) => setGalatPakai(apiErrorText(e, "Pemakaian desain ini belum bisa dimuat.")));
  }, [d.id]);
  useEffect(() => { loadUsage(); }, [loadUsage]);
  useEffect(() => {
    if (!form.mode) return;
    if (form.mode === "link" && !templates.length) {
      axios.get(`${API}/product-templates`, { params: { ringkas: true } }).then((r) => setTemplates(Array.isArray(r.data) ? r.data : r.data?.items || [])).catch(() => {});
    }
  }, [form.mode, templates.length]);

  async function run(fn, msg) {
    setBusy(true); setErr("");
    try {
      const fresh = await fn();
      notifySuccess(msg);
      setForm(KOSONG);
      loadUsage();
      if (fresh && fresh.id) onChanged?.(fresh);
    } catch (e) {
      setErr(errText(e, "Belum tersimpan. Coba lagi."));
      if (e?.response?.status === 409) axios.get(`${API}/design-gallery/${d.id}`).then((r) => r.data?.id && onChanged?.(r.data)).catch(() => {});
    }
    finally { setBusy(false); }
  }
  const post = (path, body) => axios.post(`${API}/design-gallery/${d.id}${path}`, body).then((r) => r.data);
  const pending = d.pending_claims || [];
  const dilihat_pemilik = d.ownership === "customer" ? d.owner_customer_id || "" : "";   // server menolak (409) bila sudah berubah

  const tutup = () => { if (!busy) { setForm(KOSONG); setErr(""); } };
  const putuskan = async (c, setuju) => {
    const alasan = await askReason({
      title: setuju ? `Setujui klaim ${c.customer_name}?` : `Tolak klaim ${c.customer_name}?`,
      message: setuju ? "Desain ini hanya boleh dijual ke pelanggan itu." : undefined,
      reasonLabel: setuju ? "Catatan (boleh kosong)" : "Alasan ditolak", reasonRequired: !setuju, reasonMinLength: setuju ? 0 : REASON_MIN_LENGTH, confirmLabel: setuju ? "Setujui" : "Tolak",
    });
    if (alasan === null) return;
    run(() => post(`/claims/${c.id}/decide`, { approve: setuju, reason: alasan, dilihat_pemilik }), setuju ? "Klaim disetujui. Desain kini milik satu pelanggan." : "Klaim ditolak.");
  };
  const JENDELA = {
    claim: { judul: "Ajukan klaim pelanggan", alasan: "Alasan klaim (dibaca manajer)", tombol: "Kirim klaim", kirim: () => run(() => post("/claims", { customer_id: form.customer_id, reason: form.reason }), "Klaim terkirim ke manajer.") },
    customer: { judul: "Khususkan untuk satu pelanggan", alasan: "Alasan", tombol: "Simpan", kirim: () => run(() => post("/ownership/customer", { customer_id: form.customer_id, reason: form.reason, dilihat_pemilik }), "Desain kini khusus satu pelanggan.") },
    white: { judul: "Lepas untuk semua pelanggan", alasan: "Alasan", tombol: "Simpan", kirim: () => run(() => post("/ownership/white", { reason: form.reason, dilihat_pemilik }), "Desain kini boleh dijual ke siapa saja.") },
  };
  const jendela = JENDELA[form.mode];
  const kurang = (form.mode !== "white" && !form.customer_id) || form.reason.trim().length < REASON_MIN_LENGTH;
  const u = usage;
  return (
    <div className="grid gap-5" data-testid="design-ownership-panel">
      {err && !form.mode && <ErrorNotice message={err} onDismiss={() => setErr("")} testId="design-ownership-error" />}
      <Bagian judul="Boleh dijual ke siapa" kanan={(
        <span className="flex flex-wrap justify-end gap-2">
          {canClaim && d.ownership !== "customer" && !pending.length && <Button kecil testId="design-claim-open" onClick={() => setForm({ ...form, mode: "claim" })}>Ajukan klaim pelanggan</Button>}
          {canDecide && d.ownership !== "customer" && <Button kecil testId="design-set-customer-open" onClick={() => setForm({ ...form, mode: "customer" })}>Khususkan untuk pelanggan</Button>}
          {canDecide && d.ownership === "customer" && <Button kecil testId="design-release-open" onClick={() => setForm({ ...form, mode: "white" })}>Lepas untuk semua</Button>}
          {canLink && <Button kecil testId="design-link-open" onClick={() => setForm({ ...form, mode: "link" })}>Tautkan induk barang</Button>}
        </span>)}>
        <p className="flex flex-wrap items-center gap-2 text-fs-14">
          <OwnershipBadge d={d} testId="design-ownership-badge" />
          <span className="text-kn-text-2" data-testid="design-produced-badge">{d.produced_label || (d.produced ? "Sudah diproduksi" : "Belum diproduksi")}</span>
          {d.ownership === "customer" && d.ownership_source_label && <span className="text-kn-text-2">dari {d.ownership_source_label}</span>}
        </p>
        {pending.map((c) => (
          <div key={c.id} data-testid={`design-claim-${c.id}`} className="mt-3 flex flex-wrap items-center justify-between gap-2 border-y border-kn-divider py-2 text-fs-14">
            <span className="min-w-0"><b>{c.customer_name}</b> mengajukan klaim: {c.reason}<span className="block text-fs-12 text-kn-text-2">{c.by}, {formatDate(c.at)}</span></span>
            {canDecide && (
              <span className="flex gap-2">
                <Button disabled={busy} testId={`design-claim-reject-${c.id}`} onClick={() => putuskan(c, false)}>Tolak</Button>
                <Button jenis="utama" disabled={busy} testId={`design-claim-approve-${c.id}`} onClick={() => putuskan(c, true)}>Setujui</Button>
              </span>
            )}
          </div>
        ))}
      </Bagian>

      <Bagian judul="Pemakaian" testId="design-usage">
        <ErrorNotice message={galatPakai} onRetry={loadUsage} testId="design-usage-galat" />
        {!u ? !galatPakai && <p className="text-fs-14 text-kn-text-2">Memuat</p> : (
          <div className="grid gap-2">
            <p className="text-fs-14 text-kn-text-2" data-testid="design-usage-summary">
              {u.products.length === 0 ? "Belum ada barang yang memakai desain ini."
                : `${u.products.length} barang (${u.products.slice(0, 8).map((p) => p.sku).join(", ")}${u.products.length > 8 ? `, dan ${u.products.length - 8} lagi` : ""}), ${u.orders} pesanan, ${u.customers.length} pelanggan${Number(u.repeat_customers) > 0 ? `, ${u.repeat_customers} beli ulang` : ""}.`}
            </p>
            {u.customers.length > 0 && (
              <ResponsiveTable testId="design-usage-table" what="pelanggan" rows={u.customers} rowKey={(c) => c.customer_id || c.customer_name} rowTestId={(c) => `design-usage-row-${c.customer_id}`} columns={[
                { key: "customer_name", header: "Pelanggan", mobile: "title", lebar: 240 },
                { key: "repeat", header: "Beli ulang", mobile: "badge", render: (c) => (c.repeat ? "Ya" : "") },
                { key: "orders", header: "Pesanan", align: "right" },
                { key: "qty", header: "Jumlah", align: "right", render: (c) => Object.entries(c.qty_by_unit || {}).map(([unit, q]) => `${formatQty(q)} ${unit}`).join(" + ") },
                { key: "value", header: "Nilai", align: "right", render: (c) => formatCurrency(c.value) },
                { key: "last", header: "Pesanan terakhir", render: (c) => [c.last_order_number, c.last_order_at && formatDate(c.last_order_at)].filter(Boolean).join(", ") },
              ]} />
            )}
          </div>
        )}
      </Bagian>

      {jendela && (
        <FormModal open size="sm" testId="design-ownership-form" title={jendela.judul} subtitle={d.code} busy={busy} error={err} onClose={tutup}
          footer={<div className="kn-modal-actions"><Button disabled={busy} onClick={tutup}>Batal</Button><Button jenis="utama" sibuk={busy} disabled={kurang} testId="design-ownership-submit" onClick={jendela.kirim}>{jendela.tombol}</Button></div>}>
          <div className="grid gap-4">
            {form.mode !== "white" && (
              <div className="min-w-0">
                <span className="field-label">Pelanggan</span>
                <PelangganSelect testId="design-ownership-customer" value={form.customer_id} label="Pilih pelanggan" wajib
                  daftar={{ for_order: true, ...(d.entity_id ? { entity_id: d.entity_id } : {}) }} onSelect={(c) => setForm({ ...form, customer_id: c.id })} />
              </div>
            )}
            <Isian label={jendela.alasan}><textarea className="field" rows={3} data-testid="design-ownership-reason" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></Isian>
          </div>
        </FormModal>
      )}
      {form.mode === "link" && (
        <FormModal open size="sm" testId="design-link-form" title="Tautkan induk barang" subtitle={d.code} busy={busy} error={err} onClose={tutup}
          footer={<div className="kn-modal-actions"><Button disabled={busy} onClick={tutup}>Batal</Button><Button jenis="utama" sibuk={busy} disabled={!form.template_id} testId="design-link-submit"
            onClick={() => run(() => post("/products", { template_id: form.template_id }), "Induk barang ditautkan ke desain.")}>Tautkan</Button></div>}>
          <div className="grid gap-4">
            <Isian label="Induk barang"><KNSelect data-testid="design-link-template" className="field" value={form.template_id} searchable onValueChange={(v) => setForm({ ...form, template_id: v })}
              options={templates.map((t) => ({ value: t.id, label: t.name, hint: t.sku_prefix }))} placeholder="Pilih induk barang" /></Isian>
            <p className="text-fs-14 text-kn-text-2">Semua varian induk ini ikut memakai kode desain, kategori, dan tagnya.</p>
          </div>
        </FormModal>
      )}
    </div>
  );
}
