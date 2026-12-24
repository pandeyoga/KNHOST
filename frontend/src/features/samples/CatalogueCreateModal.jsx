import { useEffect, useState } from "react";
import FormModal from "../../components/FormModal";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { KNSelect } from "../../components/KNSelect";
import TokoPicker from "../crm/picker/TokoPicker";
import PilihAlamatKirim from "../crm/alamat/PilihAlamatKirim";
import { alamatSiapKirim } from "../../utils/alamatPelanggan";
import { formatQty } from "../../utils/formatters";
import { cataloguePreview, catalogueTemplates, createCatalogueOrder } from "./sampleApi";

const SATUAN = "yard";   // sample katalog selalu dihitung per yard (aturan L06), bukan satuan dokumen
const rows = (d) => (Array.isArray(d) ? d : d?.items || []);

/** L06 LN-060 — Pesanan Sample Katalog: 1 yd tiap warna TERSEDIA + 2 yd satu warna soft (komponen terpisah).
 *  UAT 24 Okt (audit UI tahap 2) — G2-19: satu istilah "Katalog" (dulu tombol "Sample Katalog" membuka pop-up
 *  "Sample Catalogue" bertombol "Buat Pesanan Catalogue"); * pada Pelanggan/Artikel; pilihan skema standar. */
export default function CatalogueCreateModal({ open, onClose, entityId, onCreated, initialTemplateId = "", initialCustomerId = "" }) {
  const [customer, setCustomer] = useState(null);   // PLB-T3 — baris pemilih toko (server)
  const [alamat, setAlamat] = useState("");         // G2-A — alamat kirim sample
  const [templates, setTemplates] = useState([]);
  const [form, setForm] = useState({ customer_id: "", template_id: "", soft: "", billing: "free" });
  const [preview, setPreview] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));

  useEffect(() => {
    if (!open) return;
    setErr(""); setPreview(null);
    if (initialTemplateId || initialCustomerId) setForm((f) => ({ ...f, template_id: initialTemplateId || f.template_id, customer_id: initialCustomerId || f.customer_id, soft: "" }));
    // G7-L2 — toko dari keranjang dibaca lewat pemilih toko (dulu alamat yang tidak ada: gagal diam-diam, pelanggan kosong).
    if (initialCustomerId) {
      axios.get(`${API}/customer-picker`, { params: { id: initialCustomerId, page: 1, page_size: 1, ...(entityId && entityId !== "all" ? { entity_id: entityId } : {}) } })
        .then((r) => { const toko = rows(r.data)[0]; if (toko?.bisa_pilih) setCustomer(toko); else { setForm((f) => ({ ...f, customer_id: "" })); setErr("Pelanggan dari keranjang tidak bisa dipakai di PT ini. Pilih pelanggan."); } })
        .catch((e) => setErr(apiErrorText(e, "Pelanggan dari keranjang belum bisa dimuat. Pilih pelanggan.")));
    }
    catalogueTemplates(entityId ? { entity_id: entityId } : {}).then((r) => setTemplates(rows(r))).catch(() => setTemplates([]));
  }, [open, entityId, initialTemplateId, initialCustomerId]);
  useEffect(() => {
    if (!form.template_id) { setPreview(null); return undefined; }
    let live = true;
    cataloguePreview({ template_id: form.template_id, soft_product_id: form.soft || undefined, ...(entityId ? { entity_id: entityId } : {}) })
      .then((p) => { if (live) { setPreview(p); setErr(""); } })
      .catch((e) => { if (live) { setPreview(null); setErr(apiErrorText(e, "Komposisi katalog tidak bisa disusun.")); } });
    return () => { live = false; };
  }, [form.template_id, form.soft, entityId]);

  const submit = async () => {
    const cust = customer;
    if (!cust || !preview?.soft) { setErr("Pilih pelanggan, artikel, dan warna soft."); return; }
    if (!alamatSiapKirim(cust, alamat)) { setErr("Lengkapi alamat kirim pelanggan dulu."); return; }
    setBusy(true);
    try {
      const so = await createCatalogueOrder({
        customer_id: cust.id, shipping_address_id: alamat, entity_id: entityId,
        order_type: "sample", sample_billing: form.billing, items: [],
        catalogue: { template_id: form.template_id, soft_product_id: form.soft } });
      onCreated?.(so); onClose();
    } catch (e) { setErr(apiErrorText(e, "Pesanan katalog belum terbuat. Coba lagi.")); } finally { setBusy(false); }
  };

  return (
    <FormModal open={open} onClose={onClose} title="Buat sample katalog" subtitle="1 yard tiap warna yang ada, ditambah 2 yard untuk satu warna soft"
      testId="catalogue-create" onSubmit={submit} submitLabel="Buat pesanan katalog" busy={busy} error={err}>
      <div className="grid gap-4 text-fs-14">
        <div className="grid gap-1"><span className="field-label">Pelanggan</span>
          <TokoPicker testId="catalogue-customer" entityId={entityId} value={customer}
            onPick={(row) => { setCustomer(row); set("customer_id", row.id); }} /></div>
        {customer && (
          <div className="grid gap-1"><span className="field-label">Alamat kirim</span>
            <PilihAlamatKirim customer={customer} value={alamat} onChange={setAlamat} onCustomer={setCustomer} testId="catalogue-alamat" /></div>)}
        <label className="grid gap-1"><span className="field-label">Artikel woven</span>
          <KNSelect data-testid="catalogue-template" aria-label="Artikel" placeholder={templates.length ? "Pilih artikel" : "Tidak ada artikel yang punya stok di PT ini"}
            value={form.template_id} onValueChange={(v) => { if (v) setForm((f) => ({ ...f, template_id: v, soft: "" })); }}
            options={templates.map((t) => ({ value: t.id, label: t.name || t.code || t.id }))} /></label>
        <div className="grid gap-1">
          <span className="field-label">Biaya</span>
          <div className="flex flex-wrap gap-x-5" role="radiogroup" aria-label="Biaya">
            {["free", "paid"].map((b) => (
              <label key={b} className="inline-flex min-h-touch cursor-pointer items-center gap-2 sm:min-h-0">
                <input type="radio" name="catalogue-billing" className="h-4 w-4 accent-kn-action" checked={form.billing === b} onChange={() => set("billing", b)} data-testid={`catalogue-billing-${b}`} />
                {b === "free" ? "Gratis" : "Berbayar"}
              </label>
            ))}
          </div>
        </div>
        {preview && <CataloguePreview preview={preview} soft={form.soft} onSoft={(v) => set("soft", v)} />}
      </div>
    </FormModal>
  );
}

function CataloguePreview({ preview, soft, onSoft }) {
  return (
    <div data-testid="catalogue-preview" className="grid gap-1">
      <span className="field-label">Warna soft</span>
      <p className="text-fs-12 text-kn-text-2">{preview.colors_available} dari {preview.colors_total} warna ada stoknya{preview.unavailable?.length ? `. Tidak ada: ${preview.unavailable.join(", ")}` : ""}. Pilih satu warna untuk ditambah 2 yard.</p>
      <ul className="divide-y divide-kn-row border-y border-kn-divider">
        {preview.base.map((c) => (
          <li key={c.product_id}>
            <label className="flex min-h-touch cursor-pointer items-center gap-2 sm:min-h-0 sm:py-1.5">
              <input type="radio" name="catalogue-soft" className="h-4 w-4 accent-kn-action" checked={soft === c.product_id} onChange={() => onSoft(c.product_id)} data-testid={`catalogue-soft-${c.product_id}`} />
              <span className="min-w-0 flex-1 truncate">{c.color || c.product_name}</span>
              <span className="text-kn-text-2 tabular-nums">{soft === c.product_id ? 3 : 1} {SATUAN}</span>
            </label>
          </li>
        ))}
      </ul>
      <p data-testid="catalogue-total" className="text-right font-semibold tabular-nums">Total {formatQty(preview.soft ? preview.total_qty : preview.base.length)} {SATUAN}</p>
    </div>
  );
}
