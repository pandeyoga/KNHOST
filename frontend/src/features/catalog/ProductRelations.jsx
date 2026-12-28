/** Isi tab "R&D & asal desain" untuk satu varian: spesifikasi dan jumlah sample di kiri, asal desain dan artworknya di kanan, dalam satu kartu. */
import { useEffect, useState } from "react";
import { FlaskConical } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import { BarisKerja, Blok, Pasangan } from "../../components/Kotak";
import { mediaUrl } from "../../components/ProductGallery";
import StatusBadge from "../../components/StatusBadge";
import TitikWarna from "../../components/TitikWarna";
import { openRnd } from "../rnd/rndDeepLink";
import { catalogError } from "./catalogApi";
import { statusVarian } from "./varianBaris";

const NADA = { approved: "success", active: "success", review: "info", revision: "warning" };

export const ProductRelations = ({ product, caps, onCreate }) => {
  const [rows, setRows] = useState(null); const [error, setError] = useState("");
  useEffect(() => { let live = true; setRows(null); setError(""); axios.get(`${API}/products/${product.id}/catalog-relations`).then(r => { if (live) setRows(r.data); }).catch(e => { if (live) setError(catalogError(e)); }); return () => { live = false; }; }, [product.id]);
  const artworks = (product.media || []).filter(m => m.kind === "artwork" && m.status === "approved");
  const buat = caps.rnd_create && !product.spec_id && product.lifecycle && product.lifecycle !== "produksi";
  return (
    <div data-testid="catalog-relations" className="lg:grid lg:grid-cols-2">
      <Blok judul="Spesifikasi R&D" kanan={rows && <span className="text-fs-13 text-kn-text-2" data-testid="relations-sample-count">{rows.sample_count} permintaan sample di PT ini</span>}>
        <ErrorNotice message={error} testId="relations-error" />
        {!rows && !error && <EmptyState kind="loading" what="hubungan R&D" compact testId="relations-loading" />}
        {rows?.specs.map(s => <BarisKerja key={s.id} testId={`relations-spec-${s.id}`} nama={<b className="font-semibold text-kn-action">{s.number}</b>} ket={[s.title, s.lifecycle].filter(Boolean).join(", ")}
          nilai={<StatusBadge status={s.status} tone={NADA[s.status] || "neutral"} />} onClick={() => openRnd({ view: "rnd-specs", specId: s.id })} />)}
        {rows && !rows.specs.length && <EmptyState compact testId="relations-empty" title="Belum ada spesifikasi R&D untuk varian ini."
          actionLabel={buat ? "Buat spesifikasi" : undefined} onAction={buat ? onCreate : undefined} />}
        {rows?.specs.length > 0 && buat && <Button className="mt-3" icon={FlaskConical} testId="relations-create-spec" onClick={onCreate}>Buat spesifikasi untuk varian ini</Button>}
      </Blok>
      <Blok judul="Asal desain" className="lg:border-l lg:!border-t-0">
        <Pasangan kelas="gap-y-2" isi={[
          { nama: "Desain", nilai: product.design_id ? [product.design_code, product.design_title].filter(Boolean).join(" · ") || "Sudah bertaut" : <span className="font-normal text-kn-text-2">Belum bertaut desain</span> },
          { nama: "Motif", nilai: product.motif || "Belum diisi" },
          { nama: "Warna", nilai: <span className="inline-flex items-center gap-2"><TitikWarna barang={product} ukuran={14} />{product.color_name || product.color || "Tanpa warna"}{product.color_code && product.color_code !== product.color && <span className="font-normal text-kn-text-2">{product.color_code}</span>}</span> },
          { nama: "Status barang", nilai: statusVarian(product)[0] },
        ]} />
        {artworks.length > 0 && (
          <div className="mt-3 grid grid-cols-[repeat(auto-fill,minmax(110px,1fr))] gap-3" data-testid="relations-artworks">
            {artworks.map(a => <figure key={a.id} className="min-w-0"><img src={mediaUrl(a.url)} alt={a.filename} className="aspect-square w-full rounded-lg border border-kn-divider object-cover" /><figcaption className="mt-1 truncate text-fs-12 text-kn-text-2" title={a.filename}>{a.filename}</figcaption></figure>)}
          </div>
        )}
      </Blok>
    </div>
  );
};
