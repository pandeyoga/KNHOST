/**
 * DesignRequestCreateModal — **Buat Permintaan Desain** (pop-up, 3 bagian).
 *
 * Sinkron dengan Design Studio: yang diminta dinyatakan dengan **Kategori Pattern** +
 * **Kategori Design** (master yang SAMA dengan form "Desain Baru"), sehingga saat desainer
 * menekan "Buat desain dari permintaan" kode desain terbentuk otomatis tanpa input ulang.
 *
 * Fase 3 · P6 (API untuk P7 / D-27) — form ini juga dipakai aplikasi HP (MD) menggantikan form HP ringkas:
 *  · `meta` OPSIONAL: bila tidak dikirim, dimuat sendiri (`/design-requests/meta`); pesanan selalu dicari sendiri ke
 *    server (`/sales-orders?q=`) saat sumber = pesanan — pemanggil HP cukup `<DesignRequestCreateModal open onClose onCreated />`;
 *  · sumber "Permintaan pelanggan" kini punya pemilih pelanggan (`customer_id`; dulu hanya di form HP);
 *  · `prefill` ({ source, so_id, customer_id, brief, due_date }) untuk membuka dari pesanan/pelanggan;
 *  · `testId` (bawaan `dsr-create-modal`). Di layar ≤640 px FormModal otomatis layar penuh 1 kolom; isian
 *    TIDAK diringkas (keputusan pemilik).
 */
import { useEffect, useMemo, useState } from "react";
import { X } from "lucide-react";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import KNDatePicker from "../../components/KNDatePicker";
import PantoneFinder from "../../components/PantoneFinder";
import TitikWarna from "../../components/TitikWarna";
import { IconButton } from "../../components/Button";
import { Bagian, Isian } from "../purchasing/daftarBagian";
import ReferenceGallery from "./ReferenceGallery";
import axios, { API } from "../../services/apiClient";
import { apiText, createDesignRequest, dsrMeta, uploadReference } from "./designRequestsApi";
import PelangganSelect from "../crm/picker/PelangganSelect";

const EMPTY = {
  source: "internal", so_id: "", customer_id: "", category_code: "", design_category_code: "", brief: "",
  due_date: "", assigned_to: "", line_code: "",
};
const listOf = (d) => (Array.isArray(d) ? d : (d?.items || []));

export default function DesignRequestCreateModal({ open, onClose, onCreated, meta: metaProp,
  prefill = null, testId = "dsr-create-modal" }) {
  const [form, setForm] = useState(() => ({ ...EMPTY, ...(prefill || {}) }));
  const [ownMeta, setOwnMeta] = useState(null);
  const [orders, setOrders] = useState([]);
  const [cariPesanan, setCariPesanan] = useState("");
  const meta = metaProp || ownMeta;
  const [colors, setColors] = useState([]);
  const [refs, setRefs] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));

  // Pemanggil tanpa `meta` (aplikasi HP) → muat sendiri sekali saat dibuka.
  useEffect(() => {
    if (!open || metaProp || ownMeta) return;
    dsrMeta().then(setOwnMeta).catch((e) => setErr(apiText(e, "Pilihan isian tidak bisa dimuat.")));
  }, [open, metaProp, ownMeta]);
  // PP-05 (PG-195) — pesanan dicari ke server: pesanan lama tetap bisa dipilih, bukan hanya 50 terbaru. Yang sudah dipilih tidak hilang.
  useEffect(() => {
    if (!open || form.source !== "so") return undefined;
    let hidup = true;
    const jeda = setTimeout(() => {
      axios.get(`${API}/sales-orders`, { params: { page: 1, page_size: 50, ...(cariPesanan.trim() ? { q: cariPesanan.trim() } : {}) } })
        .then((r) => { if (hidup) setOrders((lama) => { const baru = listOf(r.data); return [...lama.filter((o) => o.id === form.so_id && !baru.some((x) => x.id === o.id)), ...baru]; }); })
        .catch(() => {});
    }, cariPesanan.trim() ? 300 : 0);
    return () => { hidup = false; clearTimeout(jeda); };
  }, [open, form.source, form.so_id, cariPesanan]);
  const designerOptions = [{ value: "", label: "Belum ditugaskan" }].concat(
    (meta?.designers || []).map((d) => ({ value: d.id, label: d.has_account ? d.name : `${d.name} (belum punya akun)` })));
  const sourceOptions = (meta?.sources || []).map((s) => ({ value: s.id, label: s.label }));
  const orderOptions = [{ value: "", label: "Pilih pesanan" }].concat(
    orders.map((o) => ({ value: o.id, label: [o.number || o.order_number, o.customer_name].filter(Boolean).join(", ") })));
  const patternOpts = useMemo(() => (meta?.categories?.pattern || []).map((c) => ({ value: c.code, label: `${c.code}, ${c.name}` })), [meta]);
  const designOpts = useMemo(() => (meta?.categories?.design || []).map((c) => ({ value: c.code, label: `${c.code}, ${c.name}` })), [meta]);

  const briefOk = (form.brief || "").trim().length >= 5;
  const catsOk = !!form.category_code && !!form.design_category_code;
  const soOk = form.source !== "so" || !!form.so_id;

  async function simpan() {
    setBusy(true); setErr("");
    try {
      const doc = await createDesignRequest({ ...form, target_type: "pattern", color_targets: colors, submit_now: true });
      let gagal = 0;
      for (const f of refs) {
        try { await uploadReference(doc.id, f); } catch { gagal += 1; }
      }
      if (gagal) setErr(`${gagal} gambar referensi belum terunggah. Tambahkan lagi dari rincian ${doc.number}.`);
      onCreated?.(doc);
      setForm({ ...EMPTY, ...(prefill || {}) }); setColors([]); setRefs([]);
    } catch (e) {
      setErr(apiText(e, "Permintaan belum tersimpan. Coba lagi."));
    } finally { setBusy(false); }
  }

  const tulis = (form.brief || "").trim();
  return (
    <FormModal open={open} onClose={onClose} title="Minta desain baru" size="lg" testId={testId}
      onSubmit={simpan} submitLabel={form.assigned_to ? "Ajukan dan tugaskan" : "Ajukan permintaan"} busy={busy} error={err}
      submitDisabled={!briefOk || !catsOk || !soOk} submitTestId="dsr-create-submit">
      <div className="grid gap-5">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2" data-testid="dsr-section-source">
          <Isian label="Asal permintaan">
            <KNSelect data-testid="dsr-source-select" value={form.source}
              onValueChange={(v) => set({ source: v, so_id: v === "so" ? form.so_id : "", customer_id: v === "customer" ? form.customer_id : "" })}
              options={sourceOptions} className="field" placeholder="Pilih asalnya" />
          </Isian>
          {form.source === "so" && (
            <Isian label="Pesanan pelanggan *">
              <KNSelect data-testid="dsr-so-select" value={form.so_id} onValueChange={(v) => { set({ so_id: v }); setCariPesanan(""); }} options={orderOptions} onSearchChange={setCariPesanan} className="field" placeholder="Pilih atau cari nomor pesanan" searchable />
            </Isian>
          )}
          {form.source === "customer" && (
            <div className="min-w-0">
              <span className="field-label">Pelanggan</span>
              <PelangganSelect testId="dsr-customer-select" value={form.customer_id} label="Pilih pelanggan" onSelect={(c) => set({ customer_id: c?.id || "" })} />
            </div>
          )}
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2" data-testid="dsr-section-what">
          <Isian label="Kategori motif *">
            <KNSelect data-testid="dsr-category-select" value={form.category_code} onValueChange={(v) => set({ category_code: v })} options={patternOpts} className="field" placeholder="Pilih, contoh batik" searchable />
          </Isian>
          <Isian label="Kategori desain *">
            <KNSelect data-testid="dsr-dcategory-select" value={form.design_category_code} onValueChange={(v) => set({ design_category_code: v })} options={designOpts} className="field" placeholder="Pilih, contoh allover" />
          </Isian>
          <div className="sm:col-span-2">
            <Isian label="Yang harus dibuat *">
              <textarea data-testid="dsr-brief-input" className="field" rows={3} value={form.brief} onChange={(e) => set({ brief: e.target.value })}
                placeholder="Contoh: motif batik pesisir untuk katalog Lebaran, 3 pilihan warna, ulangan 32 cm" />
            </Isian>
            {/* Audit UI 24 Okt (047) — merah hanya bila brief sudah diketik tapi masih terlalu pendek. */}
            {tulis && !briefOk && <p className="mt-1 text-fs-12 text-kn-danger-text">Paling sedikit 5 huruf.</p>}
          </div>
          <div className="sm:col-span-2">
            <span className="field-label">Warna yang diminta</span>
            <PantoneFinder triggerTestId="dsr-color-picker" label="Tambah dari Pustaka Warna"
              onSelect={(c) => setColors((prev) => (prev.some((p) => p.code === c.code) ? prev
                : prev.concat([{ color_id: c.id || "", code: c.code || "", name: c.name || "", hex: c.hex || "" }])))} />
            {colors.length > 0 && (
              <ul data-testid="dsr-color-chips" className="mt-2 divide-y divide-kn-row border-y border-kn-divider text-fs-14">
                {colors.map((c) => (
                  <li key={c.code} className="flex items-center gap-2 py-1">
                    <TitikWarna hex={c.hex} nama={c.name || c.code} ukuran={16} /><span className="min-w-0 flex-1 truncate"><b>{c.code}</b> {c.name}</span>
                    <IconButton kecil icon={X} label={`Buang warna ${c.code}`} testId={`dsr-color-remove-${c.code}`} onClick={() => setColors((prev) => prev.filter((p) => p.code !== c.code))} />
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        <Bagian judul="Gambar contoh">
          <ReferenceGallery testId="dsr-create-refs" localFiles={refs} canEdit
            onPick={(list) => setRefs((p) => p.concat(list.filter((f) => f.type.startsWith("image/"))))}
            onRemove={(_, i) => setRefs((p) => p.filter((__, j) => j !== i))} />
        </Bagian>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2" data-testid="dsr-section-who">
          <Isian label="Desainer">
            <KNSelect data-testid="dsr-assignee-select" value={form.assigned_to} onValueChange={(v) => set({ assigned_to: v })} options={designerOptions} className="field" placeholder="Belum ditugaskan" searchable />
          </Isian>
          <Isian label="Tenggat"><KNDatePicker data-testid="dsr-due-input" value={form.due_date} onChange={(v) => set({ due_date: v })} placeholder="Boleh kosong" /></Isian>
        </div>
      </div>
    </FormModal>
  );
}
