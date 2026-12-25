/**
 * CategoryManager — EPIC2 Master Kategori Produk (admin).
 * CRUD kategori produk: list (dengan product_count) + form create/edit + soft-delete.
 * Self-contained: fetch & mutasi via axios + API (path literal). Memanggil `onChanged`
 * setelah mutasi agar form produk (AdminView) refresh opsi dropdown.
 *
 * Fase 3 · P2 (L-03) — form yang dulu panel tetap 360 px di kiri (selalu terbuka, mendesak daftar) → pop-up baku
 * `FormModal` lewat tombol "Kategori baru" / "Ubah" (di HP layar penuh; isian sama).
 *
 * KODE (22 Des, spec kode produk baru §5.1) — isian **Kode produk** (`kode2`, 2 huruf A–Z, mis. WV) = segmen kategori di
 * kode produk `KF-WV26000001-L-ABC`; wajib untuk kategori baru. Sesudah dipakai satu kode artikel, kodenya terkunci:
 * isian tampil non-aktif beserta alasannya (`kode2_kunci` dari server; server menolak 409 `KODE_SUDAH_DIPAKAI`).
 */
import { useCallback, useEffect, useState } from "react";
import { Lock, Power, Pencil, Plus, RefreshCw, Tag } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import KNSelect from "../../components/KNSelect";
import FormModal from "../../components/FormModal";
import Button, { IconButton } from "../../components/Button";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import useUomConversions from "../../hooks/useUomConversions";
import { uomSelectOptions } from "../../utils/uomCatalog";
import { askConfirm } from "@/services/confirmService";
import apiErrorText from "../../utils/apiError";
import { alasanKunci } from "../catalog/kodeProduk";

const EMPTY = { code: "", kode2: "", name: "", base_unit: "meter", description: "", sort_order: 0, status: "active" };
const KODE2_RE = /^[A-Z]{2}$/;

export default function CategoryManager({ onChanged }) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [form, setForm] = useState(EMPTY);
  const [editingId, setEditingId] = useState(null);
  const [editingRow, setEditingRow] = useState(null);
  const [formOpen, setFormOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState("");
  // FASE U — satuan dasar kategori dari MASTER satuan (`uoms`). Dulu 5 nilai diketik
  // di berkas ini: kategori produk yang dijual per `panel` tidak bisa dibuat sama
  // sekali walau pemilik sudah menambah PANEL di Master Data → UOM.
  useUomConversions();
  const baseUnitOptions = uomSelectOptions({
    dimensions: ["length", "weight", "count"],
    extra: [form.base_unit].filter(Boolean),
  });

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await axios.get(`${API}/product-categories`);
      setRows(Array.isArray(res.data) ? res.data : []);
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat kategori. Coba lagi."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const resetForm = () => { setForm(EMPTY); setEditingId(null); setEditingRow(null); setFormError(""); setFormOpen(false); };
  const openCreate = () => { setForm({ ...EMPTY }); setEditingId(null); setEditingRow(null); setFormError(""); setFormOpen(true); };
  const kunci = alasanKunci(editingRow?.kode2_kunci);

  const startEdit = (row) => {
    setEditingId(row.id);
    setEditingRow(row);
    setForm({
      code: row.code || "", kode2: row.kode2 || "", name: row.name || "", base_unit: row.base_unit || "meter",
      description: row.description || "", sort_order: row.sort_order || 0, status: row.status || "active",
    });
    setFormError("");
    setFormOpen(true);
  };

  const save = async () => {
    if (!form.name.trim()) { setFormError("Nama kategori wajib diisi."); return; }
    // KODE — kategori baru wajib kode produk 2 huruf; kode yang sudah ada tidak boleh dikosongkan; terkunci = tidak dikirim.
    const kode2 = String(form.kode2 || "").trim().toUpperCase();
    if (!kunci && (kode2 || !editingId || editingRow?.kode2) && !KODE2_RE.test(kode2)) {
      setFormError("Kode produk kategori harus tepat 2 huruf A–Z (mis. WV untuk Woven).");
      return;
    }
    setSaving(true);
    setFormError("");
    try {
      if (editingId) {
        const data = { ...form, kode2 };
        if (kunci) delete data.kode2;   // kode terkunci tidak dikirim
        await axios.patch(`${API}/product-categories/${editingId}`, { data });
      } else {
        await axios.post(`${API}/product-categories`, { ...form, kode2 });
      }
      resetForm();
      await load();
      if (onChanged) onChanged();
    } catch (e) {
      setFormError(apiErrorText(e, "Gagal menyimpan kategori."));
    } finally {
      setSaving(false);
    }
  };

  const remove = async (row) => {
    const ok = await askConfirm({
      title: `Nonaktifkan kategori "${row.name}"?`,
      message: "Kategori tidak lagi bisa dipilih untuk produk baru. Produk yang sudah memakainya tetap utuh.",
      confirmLabel: "Nonaktifkan",
      danger: true,
      testId: "category-deactivate-confirm",
    });
    if (!ok) return;
    try {
      await axios.delete(`${API}/product-categories/${row.id}`);
      await load();
      if (onChanged) onChanged();
    } catch (e) {
      setError(apiErrorText(e, "Gagal menonaktifkan kategori."));
    }
  };

  const daftar = useDaftarLokal(rows, null, { pageSize: 25 });

  return (
    <section className="grid items-start gap-3" data-testid="category-manager">
      <FormModal open={formOpen} onClose={resetForm} testId="category-form" icon={Tag} size="md"
        title={editingId ? "Ubah kategori" : "Kategori baru"} subtitle="Kategori produk, kode produknya (mis. WV), dan satuan dasar bawaan untuk produk barunya."
        onSubmit={save} busy={saving} error={formError}
        submitLabel={saving ? "Menyimpan…" : editingId ? "Simpan perubahan" : "Simpan kategori"}
        submitTestId="category-save-button" cancelTestId="category-cancel-edit-button">
        <div className="grid gap-2">
          <label className="field-label" htmlFor="category-name-field">Nama kategori *</label>
          <input id="category-name-field" data-testid="category-name-input" className="field" placeholder="mis. Batik"
            value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />

          <label className="field-label" htmlFor="category-kode2-field">Kode produk (2 huruf) *</label>
          <input id="category-kode2-field" data-testid="category-kode2-input" className="field font-mono uppercase" placeholder="mis. WV"
            maxLength={2} disabled={!!kunci} title={kunci || undefined}
            value={form.kode2} onChange={(e) => setForm({ ...form, kode2: e.target.value.toUpperCase().replace(/[^A-Z]/g, "") })} />
          {kunci ? (
            <p data-testid="category-kode2-locked" className="flex items-start gap-1 text-fs-12 text-kn-warning-text">
              <Lock size={11} className="mt-0.5 shrink-0" aria-hidden="true" />{kunci}
            </p>
          ) : (
            <p data-testid="category-kode2-hint" className="text-fs-12 text-kn-text-2">
              Dipakai di kode produk, mis. <span className="font-mono">KF-<b>WV</b>26000001-L-ABC</span>. Terkunci sesudah dipakai satu kode artikel.
            </p>
          )}

          <label className="field-label" htmlFor="category-code-field">Kode (opsional)</label>
          <input id="category-code-field" data-testid="category-code-input" className="field" placeholder="otomatis dari nama (BATIK)"
            value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} />

          <label className="field-label">Satuan dasar bawaan</label>
          <KNSelect data-testid="category-base-unit-input" className="field" value={form.base_unit}
            onValueChange={(v) => setForm({ ...form, base_unit: v })} options={baseUnitOptions} />

          <label className="field-label" htmlFor="category-description-field">Deskripsi</label>
          <input id="category-description-field" data-testid="category-description-input" className="field" placeholder="Deskripsi singkat"
            value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />

          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <div>
              <label className="field-label" htmlFor="category-sort-field">Urutan tampil</label>
              <input id="category-sort-field" data-testid="category-sort-order-input" className="field" type="number"
                value={form.sort_order} onChange={(e) => setForm({ ...form, sort_order: Number(e.target.value) })} />
            </div>
            <div>
              <label className="field-label">Status</label>
              <KNSelect data-testid="category-status-input" className="field" value={form.status}
                onValueChange={(v) => setForm({ ...form, status: v })}
                options={[{ value: "active", label: "Aktif" }, { value: "inactive", label: "Nonaktif" }]} />
            </div>
          </div>
        </div>
      </FormModal>

      <div>
        <ListToolbar testId="category-toolbar" count={loading ? null : `${daftar.shown.length} kategori`} actions={(
          <>
            <IconButton icon={RefreshCw} label="Muat ulang" testId="category-refresh-button" onClick={load} />
            <Button jenis="utama" icon={Plus} testId="category-create-button" onClick={openCreate}>Buat kategori</Button>
          </>
        )}>
          <SearchInput testId="category-search" value={daftar.q} onChange={daftar.setQ} placeholder="Cari kode atau nama kategori" />
        </ListToolbar>
        <ResponsiveTable testId="category-table" what="kategori" rows={daftar.pageRows} rowTestId={(row) => `category-row-${row.id}`} loading={loading}
          error={error} onRetry={load} filtered={Boolean(daftar.q.trim())} onReset={() => daftar.setQ("")} empty="Belum ada kategori. Buat kategori pertama Anda."
          columns={KOLOM} actions={(row) => (
            <span className="inline-flex gap-1">
              <IconButton icon={Pencil} label={`Ubah ${row.name}`} testId={`category-edit-${row.id}`} onClick={() => startEdit(row)} />
              {/* G4-17 — ikon ⏻ (nonaktifkan) seperti master lain; tempat sampah = hapus. */}
              <IconButton icon={Power} className="text-kn-danger-text" label={`Nonaktifkan ${row.name}`} testId={`category-delete-${row.id}`} onClick={() => remove(row)} />
            </span>
          )}
          footer={daftar.shown.length > daftar.pager.pageSize ? (
            <PaginationBar {...daftar.pager} label="kategori" testId="category-pager" exportConfig={{ filename: "kategori-produk", rows: daftar.pageRows, fetchAll: async () => daftar.shown, columns: EKSPOR }} />
          ) : null} />
      </div>
    </section>
  );
}

const KOLOM = [
  { key: "name", header: "Nama" },
  { key: "code", header: "Kode", mobile: "subtitle" },
  { key: "kode2", header: "Kode produk", render: (row) => <span data-testid={`category-kode2-${row.id}`}><KodeProduk row={row} /></span> },
  { key: "base_unit", header: "Satuan dasar" },
  { key: "product_count", header: "Jumlah produk", align: "right", render: (row) => <span data-testid={`category-count-${row.id}`}>{row.product_count ?? 0}</span> },
  { key: "status", header: "Status", mobile: "badge", render: (row) => (row.status === "active" ? <StatusBadge tone="success" label="Aktif" /> : <StatusBadge tone="neutral" label="Nonaktif" />) },
];
const EKSPOR = [
  { key: "name", header: "Nama" }, { key: "code", header: "Kode" }, { key: "kode2", header: "Kode produk" }, { key: "base_unit", header: "Satuan dasar" },
  { key: "product_count", header: "Jumlah produk" }, { key: "status", header: "Status", get: (r) => (r.status === "active" ? "Aktif" : "Nonaktif") },
];

/** Kode produk kategori (`kode2`) di daftar: kosong = belum diisi (induk baru di kategori ini belum bisa dibuat). */
function KodeProduk({ row }) {
  const kunci = alasanKunci(row.kode2_kunci);
  if (!row.kode2) return <span className="text-kn-warning-text">belum diisi</span>;
  return (
    <span className="inline-flex items-center gap-1 font-mono font-semibold" title={kunci || undefined}>
      {row.kode2}{kunci && <Lock size={12} className="text-kn-warning-text" aria-label="terkunci" />}
    </span>
  );
}
