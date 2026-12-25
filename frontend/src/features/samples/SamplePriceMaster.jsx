/**
 * SamplePriceMaster (§3-C) — harga sample per INDUK produk, terpisah dari harga daftar varian; kosong/0 = memakai harga daftar.
 * Dipasang di layar Harga per PT lewat pilihan "Harga sample" (`saringan` = pilihan jenis harga dari layar itu).
 */
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import FormModal from "../../components/FormModal";
import ListToolbar from "../../components/ListToolbar";
import MoneyInput from "../../components/MoneyInput";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import useSimpanUsang from "../../hooks/useSimpanUsang";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency } from "../../utils/formatters";
import { notifySuccess } from "../../utils/feedback";
import { BELUM_BERUBAH } from "../../utils/simpanUsang";
import { Field } from "../rnd/RndField";
import { parseDecimal, teksBaku } from "../../utils/decimalInput";

const KOLOM_UNDUH = [{ key: "template_name", header: "Induk produk" }, { key: "unit", header: "Satuan" },
  { key: "list_price", header: "Harga daftar", type: "money" }, { key: "price_per_unit", header: "Harga sample", type: "money" }];

const isiDari = (r) => ({ price_per_unit: teksBaku(r.price_per_unit || "") });
const badan = (f) => ({ price_per_unit: parseDecimal(f.price_per_unit) || 0 });

export default function SamplePriceMaster({ canEdit, saringan = null }) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");
  const [ubah, setUbah] = useState(null);            // { row, harga }
  const [busy, setBusy] = useState(false);
  const [gagal, setGagal] = useState("");
  const load = useCallback(() => {
    setLoading(true); setErr("");
    return axios.get(`${API}/sample-prices`).then((r) => setRows(r.data || []))
      .catch((e) => setErr(apiErrorText(e, "Gagal memuat harga sample."))).finally(() => setLoading(false));
  }, []);
  useEffect(() => { load(); }, [load]);
  const d = useDaftarLokal(rows, ["template_name", "unit"]);
  const usang = useSimpanUsang(ubah?.row || null, { isiDari, badan, kunci: ubah?.row?.template_id, terapkan: (p) => setUbah((u) => ({ ...u, harga: p.price_per_unit })) });   // P1-C
  const save = async () => {
    const { isi, dilihat, ada } = usang.susun({ price_per_unit: ubah.harga });
    if (!ada) { setGagal(BELUM_BERUBAH); return; }
    setBusy(true); setGagal(""); usang.lupakan();
    try {
      await axios.put(`${API}/sample-prices/${ubah.row.template_id}`, { ...isi, dilihat });
      notifySuccess(`Harga sample ${ubah.row.template_name} tersimpan.`); setUbah(null); load();
    } catch (e) { if (!usang.tangkap(e)) setGagal(apiErrorText(e, "Gagal menyimpan harga sample.")); } finally { setBusy(false); }
  };
  return (
    <>
      <div className="space-y-3" data-testid="sample-price-master">
        <ListToolbar testId="sample-price-bilah" count={`${d.shown.length} induk produk`}>
          {saringan}
          <SearchInput value={d.q} onChange={d.setQ} placeholder="Cari induk produk" testId="sample-price-cari" />
        </ListToolbar>
        <ResponsiveTable testId="sample-price" rows={d.pageRows} rowKey="template_id" what="induk produk" loading={loading} error={err} onRetry={load}
          filtered={Boolean(d.q)} onReset={() => d.setQ("")} empty="Belum ada induk produk."
          columns={[
            { key: "template_name", header: "Induk produk", wrap: true, mobile: "title", render: (r) => <b>{r.template_name}</b> },
            { key: "unit", header: "Satuan", mobile: "subtitle" },
            { key: "list_price", header: "Harga daftar", align: "right", render: (r) => formatCurrency(r.list_price) },
            { key: "price_per_unit", header: "Harga sample", align: "right", mobile: "amount", render: (r) => (r.price_per_unit > 0 ? formatCurrency(r.price_per_unit) : "Ikut harga daftar") },
          ]}
          actions={canEdit ? (r) => <Button kecil testId={`sample-price-edit-${r.template_id}`} onClick={() => { setGagal(""); setUbah({ row: r, harga: teksBaku(r.price_per_unit || "") }); }}>Ubah harga</Button> : undefined}
          footer={<PaginationBar {...d.pager} label="induk produk" testId="sample-price-halaman"
            exportConfig={{ columns: KOLOM_UNDUH, rows: d.pageRows, fetchAll: async () => d.shown, filename: "harga-sample" }} />} />
      </div>
      {ubah && (
        <FormModal open onClose={() => setUbah(null)} title="Ubah harga sample" subtitle={ubah.row.template_name} size="sm" testId="sample-price-form"
          onSubmit={save} submitTestId={`sample-price-save-${ubah.row.template_id}`} busy={busy} error={gagal} usang={usang}>
          <Field label={`Harga sample per ${ubah.row.unit}`}>
            <MoneyInput value={ubah.harga} onChange={(v) => setUbah((u) => ({ ...u, harga: v }))} testId={`sample-price-input-${ubah.row.template_id}`} autoFocus />
          </Field>
          <p className="mt-2 text-fs-12 text-kn-text-2">Kosongkan bila sample memakai harga daftar {formatCurrency(ubah.row.list_price)}.</p>
        </FormModal>
      )}
    </>
  );
}
