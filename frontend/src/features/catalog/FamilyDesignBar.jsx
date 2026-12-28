/**
 * UAT 24 Okt (P6.1) — desain sebuah artikel: kode desain, kategori pattern, kategori design (+ kepemilikan). Dipilih dari Galeri Desain
 * (bukan ketik bebas); semua varian artikel ikut tersalin → saringan POS & Pusat Export.
 *
 * Tampil sebagai SATU nilai di kolom Asal (tab Informasi produk). "Pilih desain" hanya bagi yang bisa memperbaikinya, dan pilihannya di
 * jendela (`FormModal`) supaya tidak hilang saat pindah tab. Yang tidak bisa mengubah dan artikelnya belum bertaut desain tidak melihat
 * barisnya (`desainArtikel` → null).
 */
import { useEffect, useState } from "react";
import { Palette } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import FormModal from "../../components/FormModal";
import HelpTip from "../../components/HelpTip";
import KNSelect from "../../components/KNSelect";
import StatusBadge from "../../components/StatusBadge";
import { useKirim } from "../../hooks/useKirim";

const ACC = ["approved", "final_submitted", "active"];

/** Varian pertama yang bertaut desain mewakili artikelnya; null = tidak ada yang perlu ditampilkan. */
export function desainArtikel(family, canEdit) {
  const v = (family.variants || []).find((x) => x.design_id) || null;
  return v || canEdit ? { v } : null;
}

function PilihDesain({ family, v, onClose, onSelesai }) {
  const [designs, setDesigns] = useState(null);
  const [pick, setPick] = useState("");
  const [loadErr, setLoadErr] = useState("");
  const { busy, error, kirim } = useKirim();
  useEffect(() => {
    let hidup = true;
    axios.get(`${API}/design-gallery`).then((r) => { if (hidup) setDesigns((r.data || []).filter((d) => ACC.includes(d.status))); })
      .catch((e) => { if (hidup) { setDesigns([]); setLoadErr(e?.response?.data?.detail || "Gagal memuat daftar desain."); } });
    return () => { hidup = false; };
  }, []);
  const simpan = (fn) => kirim(fn, onSelesai, "Gagal menyimpan desain.");
  return (
    <FormModal open onClose={onClose} title={v ? "Ganti desain artikel" : "Pilih desain artikel"} subtitle="Berlaku untuk semua varian artikel ini." icon={Palette} testId="catalog-family-design-form" busy={busy} error={error}
      onSubmit={() => simpan(() => axios.post(`${API}/design-gallery/${pick}/products`, { template_id: family.id }))}
      footer={({ tutup }) => (
        <div className="kn-modal-actions">
          {v && <Button jenis="teks" className="mr-auto !text-kn-danger-text" disabled={busy} testId="catalog-family-design-unlink"
            onClick={() => simpan(() => axios.post(`${API}/design-gallery-products/unlink`, { template_id: family.id }))}>Lepas desain</Button>}
          <Button onClick={tutup} disabled={busy}>Batal</Button>
          <Button jenis="utama" type="submit" sibuk={busy} disabled={!pick} testId="catalog-family-design-save">Simpan desain</Button>
        </div>
      )}>
      <label className="field-label">Desain yang sudah disetujui
        <KNSelect data-testid="catalog-family-design-select" className="field mt-1" value={pick} searchable onValueChange={setPick}
          placeholder={designs ? "Pilih desain" : "Memuat desain…"} emptyText={loadErr || "Belum ada desain yang disetujui"}
          options={(designs || []).map((d) => ({ value: d.id, label: `${d.code} · ${d.title}${d.ownership === "customer" ? ` (milik ${d.owner_customer_name})` : ""}` }))} />
      </label>
    </FormModal>
  );
}

export default function FamilyDesignBar({ family, canEdit, onChanged }) {
  const { v = null } = desainArtikel(family, canEdit) || {};
  const [open, setOpen] = useState(false);
  if (!v && !canEdit) return null;
  return (
    <span className="inline-flex flex-wrap items-center gap-x-1.5 gap-y-1" data-testid="catalog-family-design">
      {v ? (
        <>
          <span><b className="font-semibold" data-testid="catalog-family-design-code">{v.design_code || "Tanpa kode"}</b>{v.design_title ? ` · ${v.design_title}` : ""}</span>
          {(v.pattern_category_name || v.design_category_name) && <span className="font-normal text-kn-text-2">{[v.pattern_category_name && `pattern ${v.pattern_category_name}`, v.design_category_name && `design ${v.design_category_name}`].filter(Boolean).join(", ")}</span>}
          {v.exclusive_source === "design" && <StatusBadge tone="warning" icon="lock" label={`Khusus ${v.exclusive_customer_name || "pelanggan"}`} testId="catalog-family-design-exclusive" />}
        </>
      ) : (
        <span className="inline-flex items-center gap-1 text-kn-warning-text" data-testid="catalog-family-design-missing">
          Belum bertaut desain
          <HelpTip testId="catalog-family-design-help" label="Kenapa desain perlu ditautkan"
            text="Tanpa desain, kode desain serta kategori pattern & design produk ini kosong di POS dan di Pusat Export, jadi tidak bisa disaring atau dilaporkan per desain." />
        </span>
      )}
      {canEdit && <button type="button" className="link-button -my-0.5" data-testid="catalog-family-design-edit" onClick={() => setOpen(true)}>{v ? "Ganti desain" : "Pilih desain"}</button>}
      {open && <PilihDesain family={family} v={v} onClose={() => setOpen(false)} onSelesai={() => { setOpen(false); onChanged?.(); }} />}
    </span>
  );
}
