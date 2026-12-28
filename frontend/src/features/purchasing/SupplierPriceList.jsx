import { useEffect, useState } from "react";
import KNDatePicker from "@/components/KNDatePicker";
import MoneyInput from "@/components/MoneyInput";
import axios, { API } from "../../services/apiClient";
import { Pencil, Power } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import ProductSelect from "../../components/ProductSelect";
import ErrorNotice from "../../components/ErrorNotice";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import { askConfirm } from "../../services/confirmService";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import { PILIHAN_PPN, teksPpn } from "../admin/po/hargaBeli";
import apiErrorText from "../../utils/apiError";
import { formatCurrency, formatDate, formatQty } from "../../utils/formatters";
import { adaNilai, angkaKirim } from "../../utils/isianTertutup";
import { BELUM_BERUBAH } from "../../utils/simpanUsang";
import useSimpanUsang from "../../hooks/useSimpanUsang";
import { Angka, Isian, Samping } from "./daftarBagian";
import { parseDecimal, teksBaku } from "../../utils/decimalInput";

/**
 * SupplierPriceList (Depth #3) — daftar harga beli per pemasok dan barang; dipakai mengisi harga PO/PR otomatis.
 */
const EMPTY = {
  product_id: "", price: "", unit: "", min_qty: "0", lead_time_days: "0",
  valid_from: "", valid_until: "", notes: "", ppn: "",
};
const isiDari = (en) => ({
  product_id: en.product_id, price: teksBaku(en.price ?? ""), unit: en.unit || "",
  min_qty: teksBaku(en.min_qty ?? "0"), lead_time_days: String(en.lead_time_days ?? "0"),
  valid_from: (en.valid_from || "").slice(0, 10), valid_until: (en.valid_until || "").slice(0, 10),
  notes: en.notes || "", ppn: teksPpn(en.price_includes_ppn),
});
const badan = (f) => ({
  price: angkaKirim(f.price), unit: f.unit || "meter",
  min_qty: parseDecimal(f.min_qty) || 0, lead_time_days: parseInt(f.lead_time_days, 10) || 0,
  valid_from: f.valid_from, valid_until: f.valid_until, notes: f.notes, ...(f.ppn ? { price_includes_ppn: f.ppn === "yes" } : {}),
});
const masa = (en) => (en.valid_from && en.valid_until ? `${formatDate(en.valid_from)} sampai ${formatDate(en.valid_until)}`
  : en.valid_until ? `sampai ${formatDate(en.valid_until)}` : en.valid_from ? `sejak ${formatDate(en.valid_from)}` : "Terus");

export default function SupplierPriceList({ supplierId, canManage }) {
  const [entries, setEntries] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [ubahan, setUbahan] = useState(null);   // baris yang sedang diubah; null = harga baru
  const editId = ubahan?.id || null;
  const [form, setForm] = useState(EMPTY);
  const [showInactive, setShowInactive] = useState(false);
  const [formErr, setFormErr] = useState("");
  const [busy, setBusy] = useState(false);

  const usang = useSimpanUsang(ubahan, { isiDari, badan, kunci: showForm && (editId || "baru"), terapkan: (p) => setForm((f) => ({ ...f, ...p })) });   // P1-C

  useEffect(() => { load(); /* eslint-disable-next-line */ }, [supplierId, showInactive]);

  async function load() {
    setLoading(true);
    try {
      const eRes = await axios.get(`${API}/suppliers/${supplierId}/price-list`, { params: { include_inactive: showInactive } });
      setEntries(Array.isArray(eRes.data) ? eRes.data : []);
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Daftar harga tidak bisa dimuat."));
    } finally {
      setLoading(false);
    }
  }

  function openCreate() {
    setUbahan(null); setForm(EMPTY); setFormErr(""); setShowForm(true);
  }
  function openEdit(en) {
    setFormErr("");
    setUbahan(en);
    setForm(isiDari(en));
    setShowForm(true);
  }

  function onSelectProduct(p) {
    setForm((f) => ({ ...f, product_id: p.id, unit: f.unit || p.base_unit || "meter" }));
  }

  async function handleSubmit() {
    if (!form.product_id) { setFormErr("Pilih barangnya dulu."); return; }
    if (!adaNilai(form.price)) { setFormErr("Harganya belum diisi."); return; }
    const { isi, dilihat, ada } = usang.susun(form);
    if (editId && !ada) { setFormErr(BELUM_BERUBAH); return; }
    setBusy(true); setFormErr(""); usang.lupakan();
    try {
      if (editId) {
        await axios.patch(`${API}/supplier-price-list/${editId}`, { data: isi, dilihat });
        setNotice("Harga disimpan.");
      } else {
        await axios.post(`${API}/suppliers/${supplierId}/price-list`, {
          ...badan(form), product_id: form.product_id, unit: form.unit || "",
        });
        setNotice("Harga ditambahkan.");
      }
      setShowForm(false); setUbahan(null); setForm(EMPTY);
      await load();
    } catch (e) {
      if (!usang.tangkap(e)) setFormErr(apiErrorText(e, "Harga belum tersimpan. Coba lagi."));
    } finally {
      setBusy(false);
    }
  }

  async function handleDeactivate(en) {
    const ya = await askConfirm({ title: `Nonaktifkan harga ${en.sku || en.product_name || ""}?`,
      message: "Harga ini tidak lagi mengisi PO dan permintaan pembelian secara otomatis.", confirmLabel: "Nonaktifkan", danger: true });
    if (!ya) return;
    try {
      await axios.delete(`${API}/supplier-price-list/${en.id}`);
      setNotice("Harga dinonaktifkan.");
      await load();
    } catch (e) {
      setError(apiErrorText(e, "Harga belum bisa dinonaktifkan."));
    }
  }

  const ubah = (k) => (v) => setForm((f) => ({ ...f, [k]: v }));
  const columns = [
    { key: "product_name", header: "Barang", mobile: "title", render: (en) => <><b>{en.sku}</b> {en.product_name}{en.status === "inactive" && <Samping>tidak aktif</Samping>}</> },
    { key: "price", header: "Harga", mobile: "amount", align: "right", render: (en) => <><b className="tabular-nums" data-testid={`price-entry-amount-${en.id}`}>{formatCurrency(en.price)}</b><Samping>per {en.unit}{typeof en.price_includes_ppn === "boolean" ? `, ${en.price_includes_ppn ? "sudah" : "belum"} termasuk PPN` : ""}</Samping></> },
    { key: "min_qty", header: "Pesan paling sedikit", align: "right", render: (en) => (en.min_qty > 0 ? <>{formatQty(en.min_qty)}<Samping>{en.unit}</Samping></> : "—") },
    { key: "lead_time_days", header: "Lama kirim", align: "right", render: (en) => (en.lead_time_days > 0 ? `${en.lead_time_days} hari` : "—") },
    { key: "valid_until", header: "Berlaku", mobile: "subtitle", render: (en) => masa(en) },
    { key: "notes", header: "Catatan", render: (en) => en.notes || "—" },
  ];
  const aksi = canManage ? (en) => (
    <span className="flex justify-end gap-1">
      <IconButton kecil icon={Pencil} label="Ubah" testId={`edit-price-${en.id}`} onClick={() => openEdit(en)} />
      {en.status === "active" && <IconButton kecil icon={Power} label="Nonaktifkan" testId={`deactivate-price-${en.id}`} onClick={() => handleDeactivate(en)} />}
    </span>
  ) : undefined;

  return (
    <div data-testid="supplier-price-list" className="grid gap-3">
      {notice && <OkNotice message={notice} onDismiss={() => setNotice("")} testId="price-list-notice" />}
      {error && <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="price-list-error" />}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label className="flex min-h-touch cursor-pointer items-center gap-2 text-fs-14 sm:min-h-0">
          <input data-testid="price-list-show-inactive" type="checkbox" className="h-4 w-4 accent-kn-action" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} />
          Tampilkan yang tidak aktif
        </label>
        {canManage && <Button testId="add-price-entry-button" onClick={openCreate}>Tambah harga</Button>}
      </div>

      <FormModal open={showForm && canManage} onClose={() => { setShowForm(false); setUbahan(null); }} size="md" testId="price-entry-form"
        title={editId ? "Ubah harga beli" : "Tambah harga beli"} busy={busy} error={formErr}
        onSubmit={handleSubmit} submitLabel="Simpan" submitTestId="submit-price-entry-button" cancelTestId="cancel-price-entry-button">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Isian label="Barang *" className="sm:col-span-2">
            <ProductSelect triggerTestId="price-product-select" value={form.product_id} disabled={!!editId} label="Pilih barang" supplierId={supplierId} onSelect={onSelectProduct} />
          </Isian>
          <Isian label="Harga per satuan *"><MoneyInput testId="price-amount-input" value={form.price} onChange={ubah("price")} className="field" /></Isian>
          <Isian label="Harga itu"><KNSelect data-testid="price-incl-input" className="field" value={form.ppn} placeholder="Ikut pengaturan PPN" onValueChange={ubah("ppn")} options={PILIHAN_PPN} /></Isian>
          <Isian label="Satuan"><input data-testid="price-unit-input" value={form.unit} onChange={(e) => ubah("unit")(e.target.value)} className="field" placeholder="meter" /></Isian>
          <Isian label="Pesan paling sedikit"><Angka penuh label="Pesan paling sedikit" testId="price-minqty-input" value={form.min_qty} onChange={ubah("min_qty")} /></Isian>
          <Isian label="Lama kirim, hari"><Angka penuh label="Lama kirim" testId="price-leadtime-input" value={form.lead_time_days} onChange={ubah("lead_time_days")} /></Isian>
          <Isian label="Berlaku dari"><KNDatePicker data-testid="price-validfrom-input" value={form.valid_from} onChange={ubah("valid_from")} /></Isian>
          <Isian label="Berlaku sampai"><KNDatePicker data-testid="price-validuntil-input" value={form.valid_until} onChange={ubah("valid_until")} /></Isian>
        </div>
      </FormModal>

      <ResponsiveTable columns={columns} rows={entries} loading={loading} rowKey={(en) => en.id} rowTestId={(en) => `price-entry-${en.id}`} actions={aksi}
        empty={canManage ? "Belum ada harga beli. Tekan Tambah harga untuk mengisi yang pertama." : "Belum ada harga beli."} testId="price-list-table" />
    </div>
  );
}
