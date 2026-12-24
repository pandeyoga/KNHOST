/** ProcessRecipesView (M1) — Resep Makloon: bahan apa menjadi hasil apa, siapa yang biasa mengerjakan, dan berapa susutnya. */
import { useEffect, useState } from "react";
import { Plus } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import useProcessTypes from "../../hooks/useProcessTypes";
import { askConfirm } from "../../services/confirmService";
import apiErrorText from "../../utils/apiError";
import { formatCurrency, formatQty } from "../../utils/formatters";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { ListToolbar, PageHeader, SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import RecipeFormModal, { TARIFF_UNITS } from "./RecipeFormModal";
import { DaftarNilai, cakupan, useDaftarBerstatus } from "./daftarBagian";

export default function ProcessRecipesView({ currentUser, selectedEntity }) {
  const { go, canOpen } = useAppNav();
  const { options: pilihanProses, labelOf: namaProses } = useProcessTypes();   // FASE T (4a)
  const [makloons, setMakloons] = useState([]);
  const [cari, setCari] = useState("");
  const [proses, setProses] = useState("");
  const [status, setStatus] = useState("");
  const [rinci, setRinci] = useState(null);
  const [form, setForm] = useState(null);     // null = tertutup · {resep}
  const [notice, setNotice] = useState("");
  const [galat, setGalat] = useState("");
  const h = useDaftarBerstatus("/process-recipes", { params: { ...cakupan(selectedEntity), ...(proses ? { process_type: proses } : {}) }, status, search: cari });

  // Sisir gerbang peran (2026-10-20): buat/ubah/nonaktif = process_recipe.create/update/delete.
  const boleh = (aksi) => can(currentUser?.permissions, "process_recipe", aksi);
  useEffect(() => {
    axios.get(`${API}/makloons`, { params: { ...cakupan(selectedEntity), status: "active" } }).then((r) => setMakloons(Array.isArray(r.data) ? r.data : [])).catch(() => {});
  }, [selectedEntity]);

  async function nonaktifkan(r) {
    if (!(await askConfirm({ title: `Nonaktifkan ${r.name}?`, message: "Resep ini tidak muncul lagi saat membuat order makloon. Order yang sudah berjalan tidak berubah.", confirmLabel: "Nonaktifkan", danger: true }))) return;
    try { await axios.delete(`${API}/process-recipes/${r.id}`); setRinci(null); setNotice(`${r.name} dinonaktifkan.`); h.refresh(); }
    catch (e) { setGalat(apiErrorText(e, "Resep tidak bisa dinonaktifkan.")); }
  }

  const bahan = (r) => r.input_name || r.input_sku || "—";
  const hasil = (r) => r.output_name || r.output_sku || "—";
  const jadi = (r) => `1 ${r.input_unit || "satuan"} jadi ${formatQty(r.yield_factor || 0)} ${r.output_unit || ""}`.trim();
  const persen = (v) => `${formatQty(v || 0)}%`;
  const kolom = [
    { key: "name", header: "Resep", mobile: "title", lebar: 190, render: (r) => <span className="font-semibold">{r.name}</span> },
    { key: "process_type", header: "Proses", mobile: "subtitle", lebar: 150, render: (r) => namaProses(r.process_type) },
    { key: "bahan", header: "Bahan", priority: 1, lebar: 155, render: bahan },
    { key: "hasil", header: "Hasil", priority: 2, lebar: 155, render: hasil },
    { key: "jadi", header: "Hasil per satuan", priority: 3, render: jadi },
    { key: "waste_pct", header: "Susut", align: "right", priority: 4, render: (r) => persen(r.waste_pct) },
    { key: "default_makloon_name", header: "Biasa dikerjakan", priority: 5, lebar: 140 },
    { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusBadge domain="mitra" status={r.status} /> },
  ];
  const CSV = [
    { key: "name", header: "Resep" }, { header: "Proses", get: (r) => namaProses(r.process_type) }, { key: "input_sku", header: "SKU Bahan" }, { header: "Bahan", get: bahan }, { key: "input_unit", header: "Satuan Bahan" },
    { key: "output_sku", header: "SKU Hasil" }, { header: "Hasil", get: hasil }, { key: "output_unit", header: "Satuan Hasil" }, { header: "Rendemen", type: "num", get: (r) => r.yield_factor || 0 },
    { header: "Susut (%)", type: "num", get: (r) => r.waste_pct || 0 }, { header: "Barang Sisa (%)", type: "num", get: (r) => r.byproduct_pct || 0 }, { key: "default_makloon_name", header: "Mitra" },
    { header: "Status", get: (r) => (r.status === "active" ? "Aktif" : "Nonaktif") },
  ];
  const buat = boleh("create") && <Button jenis="utama" icon={Plus} testId="create-recipe-button" onClick={() => setForm({ resep: null })}>Buat resep</Button>;
  const saring = Boolean(cari || proses || status);
  const semua = h.jumlah("active,inactive");
  const kosong = !h.loading && !h.error && h.total === 0 && !saring;

  return (
    <div data-testid="process-recipes-view" className="view-container">
      <PageHeader title={<span data-testid="recipes-title">Resep Makloon</span>}
        help="Bahan apa menjadi hasil apa di mitra makloon, beserta susutnya. Dipakai mengisi order makloon."
        // D-25 (B) — dua "resep" berbeda arti: makloon di sini, produksi di pabrik sendiri di layar Produksi.
        actions={canOpen("production") && <Button testId="recipes-open-bom" onClick={() => go("production", { preset: { tab: "bom" } })}>Resep produksi sendiri</Button>} />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="recipe-notice" />
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="recipe-error" />
      {kosong ? (
        <div className="rounded-lg border border-kn-row bg-white px-4 py-10 text-center" data-testid="recipe-empty">
          <p className="text-fs-14 font-semibold">Belum ada resep</p>
          <p className="mx-auto mb-4 mt-1 max-w-md text-fs-14 text-kn-text-2">Dengan resep, order makloon cukup diisi bahannya: hasil, perkiraan jumlah jadi, dan mitranya terisi sendiri. Tanpa resep, semua isian itu diketik tiap kali.</p>
          <div className="flex justify-center">{buat}</div>
        </div>
      ) : (
        <>
          <ListToolbar testId="recipe-toolbar" count={`${h.total} resep`} actions={buat}>
            <SearchInput testId="recipe-search" placeholder="Cari resep, SKU, atau mitra" value={cari} onChange={setCari} />
            <FilterSelect testId="recipe-proc-filter" ariaLabel="Proses" value={proses} onChange={(v) => setProses(v || "")}
              options={[{ key: "", label: "Semua proses" }, ...pilihanProses([]).map((o) => ({ key: o.value, label: o.label }))]} />
            <FilterSelect testId="recipe-status-filter" ariaLabel="Status" value={status} onChange={(v) => setStatus(v || "")}
              options={[{ key: "", label: "Semua status", count: semua }, { key: "active", label: "Aktif", count: h.jumlah("active") }, { key: "inactive", label: "Nonaktif", count: h.jumlah("inactive") }]} />
          </ListToolbar>
          <ResponsiveTable testId="recipe-list" what="resep" rows={h.items} columns={kolom} loading={h.loading} error={h.error} onRetry={h.refresh} onRowClick={setRinci} activeKey={rinci?.id}
            rowTestId={(r) => `recipe-row-${r.id}`} filtered={saring} onReset={() => { setCari(""); setProses(""); setStatus(""); }}
            footer={<PaginationBar testId="recipe-pager" label="resep" {...propHalaman(h)} exportConfig={{ filename: "resep-makloon", columns: CSV, rows: h.items, fetchAll: h.fetchAll }} />} />
        </>
      )}

      {rinci && (
        <DetailPopup open testId="recipe-detail" onClose={() => setRinci(null)} title={rinci.name} subtitle={namaProses(rinci.process_type)} badges={<StatusBadge domain="mitra" status={rinci.status} />}
          footer={(boleh("update") || boleh("delete")) && <div className="kn-modal-actions">
            {boleh("delete") && rinci.status === "active" && <Button jenis="teks" testId={`deactivate-recipe-${rinci.id}`} onClick={() => nonaktifkan(rinci)}>Nonaktifkan</Button>}
            {boleh("update") && <Button jenis="utama" testId={`edit-recipe-${rinci.id}`} onClick={() => setForm({ resep: rinci })}>Ubah</Button>}
          </div>}>
          <DaftarNilai isi={[
            ["Bahan", bahan(rinci)], ["SKU bahan", rinci.input_sku], ["Hasil", hasil(rinci)], ["SKU hasil", rinci.output_sku], ["Hasil per satuan bahan", jadi(rinci)], ["Susut", persen(rinci.waste_pct)],
            ["Barang sisa", `${persen(rinci.byproduct_pct)}${rinci.byproduct_name ? `, ${rinci.byproduct_name}` : ""}`], ["Biasa dikerjakan", rinci.default_makloon_name],
            Number(rinci.default_tariff) > 0 && ["Tarif biasa", `${formatCurrency(rinci.default_tariff)}${rinci.tariff_unit ? ` ${(TARIFF_UNITS.find((t) => t.value === rinci.tariff_unit)?.label || rinci.tariff_unit).toLowerCase()}` : ""}`], Number(rinci.aux_cost_default) > 0 && ["Biaya tambahan", formatCurrency(rinci.aux_cost_default)],
            rinci.formula && ["Rumus hasil", rinci.formula], rinci.notes && ["Catatan", rinci.notes],
          ]} />
        </DetailPopup>
      )}
      {form && <RecipeFormModal editTarget={form.resep} makloons={makloons} selectedEntity={selectedEntity} onClose={() => setForm(null)} onError={setGalat}
        onSaved={() => { setNotice(form.resep ? `${form.resep.name} disimpan.` : "Resep dibuat."); setForm(null); setRinci(null); h.refresh(); }} />}
    </div>
  );
}
