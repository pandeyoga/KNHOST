/** CustomerColorsSection — warna eksklusif pelanggan di profil CRM (Customer 360) + unduh Kartu Warna PDF. */
import { useEffect, useState } from "react";
import { FileDown } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import LoadingLine from "../../components/LoadingLine";
import { blobError, downloadColorCard } from "../sales/colorCard";

export default function CustomerColorsSection({ customerId, customerName }) {
  const [colors, setColors] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setColors(null);
    axios.get(`${API}/color-library/customer-colors`, { params: { customer_id: customerId } })
      .then((r) => setColors((r.data || [])[0]?.colors || []))
      .catch((e) => { setColors([]); setError(e.response?.status === 403 ? "" : (e.response?.data?.detail || "Gagal memuat warna pelanggan.")); });
  }, [customerId]);

  const download = async () => {
    setBusy(true); setError("");
    try { await downloadColorCard(customerId, customerName); } catch (e) { setError(await blobError(e, "Gagal membuat kartu warna.")); }
    setBusy(false);
  };

  return (
    <section className="mt-4" data-testid="customer-360-colors">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <h3 className="mr-auto text-fs-16 font-semibold">Warna eksklusif <span className="text-fs-14 font-normal text-kn-text-2" data-testid="customer-360-colors-count">{colors ? colors.length : ""}</span></h3>
        <Button kecil icon={FileDown} testId="customer-360-color-card-pdf" onClick={download} sibuk={busy} disabled={!colors?.length}>Kartu warna PDF</Button>
      </div>
      <ErrorNotice message={error} onDismiss={() => setError("")} testId="customer-360-colors-error" />
      {colors === null ? <LoadingLine testId="customer-360-colors-loading" /> : colors.length === 0 ? (
        <p className="py-3 text-fs-14 text-kn-text-2" data-testid="customer-360-colors-empty">Belum ada warna eksklusif untuk pelanggan ini.</p>
      ) : (
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-4">
          {colors.map((c) => <ColorTile key={c.id} c={c} />)}
        </div>
      )}
    </section>
  );
}

function ColorTile({ c }) {
  const ket = [
    c.owned && "Milik pelanggan, butuh izin untuk dipakai yang lain",
    c.exclusive_source?.kind === "auto" && `Ditandai otomatis dari ${c.exclusive_source.sample_number || "labdip"}`,
    c.products.length > 0 && `Produk ${c.products.map((p) => p.sku).join(", ")}`,
    ...(c.supplier_versions || []).map((s) => `${s.supplier_name}: ${s.supplier_color_name} ${s.supplier_color_code}`),
  ].filter(Boolean);
  return (
    <div className="flex overflow-hidden rounded-lg border border-kn-divider" data-testid={`customer-360-color-${c.id}`}>
      <div className="w-12 shrink-0" style={{ backgroundColor: c.hex }} aria-hidden="true" />
      <div className="min-w-0 flex-1 p-3 text-fs-14">
        <p className="font-semibold">{c.code} <span className="font-normal text-kn-text-2">{c.name}</span></p>
        {ket.map((t) => <p key={t} className="text-fs-12 text-kn-text-2">{t}</p>)}
      </div>
    </div>
  );
}
