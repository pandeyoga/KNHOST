/**
 * BagianForm (G5-B) — buat atau ubah satu bagian sorotan: nama, masa tayang, nyala/mati, isi dan urutannya.
 * Banyak barang dipilih sekaligus lewat satu kotak cari; urutan di daftar = urutan di etalase.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronUp, X } from "lucide-react";
import { IconButton } from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "../../../components/KNDatePicker";
import KNMultiSelect from "../../../components/KNMultiSelect";
import TitikWarna from "../../../components/TitikWarna";
import { apiErrorText } from "../../../utils/apiError";
import { buatBagian, cariBarang, geser, ubahBagian } from "./etalaseApi";

const KOSONG = { nama: "", mulai: "", selesai: "", aktif: true, barang: [] };
const opsi = (p) => ({ value: p.id, label: p.name, ket: [p.sku, p.color].filter(Boolean).join(", ") });
/** Isi yang dikirim ke server; dipakai juga untuk tahu ada perubahan atau tidak. */
const kiriman = (f) => ({ nama: f.nama.trim(), mulai: f.mulai || "", selesai: f.selesai || "", aktif: f.aktif,
  barang: f.barang.map((x) => ({ product_id: x.product_id, catatan: x.catatan || "", sampai: x.sampai || "" })) });

export default function BagianForm({ bagian = null, entityId, maksBarang = 60, onClose, onSaved }) {
  const [f, setF] = useState(() => ({ ...KOSONG, ...(bagian || {}), mulai: bagian?.mulai || "", selesai: bagian?.selesai || "" }));
  const [hasil, setHasil] = useState([]);
  const [memuat, setMemuat] = useState(false);
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const [cari, setCari] = useState(null);   // null = pemilih belum dibuka
  const terlihat = useRef(new Map());
  const terlaris = bagian?.jenis === "terlaris";
  const awal = useMemo(() => JSON.stringify(kiriman({ ...KOSONG, ...(bagian || {}) })), [bagian]);
  const set = (k, v) => setF((c) => ({ ...c, [k]: v }));

  useEffect(() => {
    if (cari === null) return undefined;
    let hidup = true;
    setMemuat(true);
    const t = setTimeout(() => cariBarang(cari.trim())
      .then((rows) => { if (!hidup) return; rows.forEach((p) => terlihat.current.set(p.id, p)); setHasil(rows.slice(0, 50).map(opsi)); })
      .catch((e) => { if (hidup) setGalat(apiErrorText(e, "Daftar barang tidak bisa dimuat.")); })
      .finally(() => { if (hidup) setMemuat(false); }), cari ? 250 : 0);
    return () => { hidup = false; clearTimeout(t); };
  }, [cari]);

  const pilih = (nilai) => setF((c) => {
    const lama = new Map(c.barang.map((x) => [x.product_id, x]));
    return { ...c, barang: nilai.map((v) => lama.get(v.value) || (() => {
      const p = terlihat.current.get(v.value) || {};
      return { product_id: v.value, nama: v.label, sku: p.sku, color: p.color, warna_hex: p.warna_hex, catatan: "", sampai: "" };
    })()) };
  });
  const ubahBarang = (id, k, v) => set("barang", f.barang.map((x) => (x.product_id === id ? { ...x, [k]: v } : x)));

  const simpan = async () => {
    setSibuk(true); setGalat("");
    try {
      const isi = terlaris ? { aktif: f.aktif } : kiriman(f);
      onSaved(bagian ? await ubahBagian(bagian.id, isi) : await buatBagian(entityId, isi));
    } catch (e) { setGalat(apiErrorText(e, "Bagian tidak tersimpan. Coba lagi.")); setSibuk(false); }
  };

  return (
    <FormModal open title={bagian ? bagian.nama : "Bagian baru"} onClose={onClose} onSubmit={simpan} busy={sibuk} error={galat}
      submitLabel="Simpan" testId="etalase-form" dirty={JSON.stringify(kiriman(f)) !== awal}>
      <label className="flex min-h-[44px] items-center gap-2.5 text-fs-13 sm:min-h-[32px]">
        <input type="checkbox" className="h-4 w-4" checked={f.aktif} onChange={(e) => set("aktif", e.target.checked)} data-testid="etalase-form-aktif" />
        Tampilkan di etalase
      </label>
      {terlaris ? (
        <p className="mt-2 text-fs-13 text-kn-text-2">
          Isinya dihitung sendiri dari pesanan {bagian.window_days || 30} hari terakhir, jadi tidak perlu diisi. Letaknya diatur dengan tombol naik dan turun di daftar.
        </p>
      ) : (
        <div className="mt-2 space-y-3">
          <label className="block"><span className="field-label">Nama bagian</span>
            <input className="field w-full" value={f.nama} maxLength={40} placeholder="mis. Produk fokus" onChange={(e) => set("nama", e.target.value)} data-testid="etalase-form-nama" /></label>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div><span className="field-label">Mulai tampil</span>
              <KNDatePicker value={f.mulai} onChange={(v) => set("mulai", v)} placeholder="Langsung" data-testid="etalase-form-mulai" /></div>
            <div><span className="field-label">Sampai</span>
              <KNDatePicker value={f.selesai} min={f.mulai || undefined} onChange={(v) => set("selesai", v)} placeholder="Tanpa batas" data-testid="etalase-form-selesai" /></div>
          </div>
          <div>
            <span className="field-label">Barang ({f.barang.length} dari paling banyak {maksBarang})</span>
            <KNMultiSelect label="Barang" semua="Tambah barang" value={f.barang.map((x) => ({ value: x.product_id, label: x.nama, ket: x.sku }))} onChange={pilih}
              options={hasil} loading={memuat} onOpen={() => setCari("")} onSearch={setCari} testId="etalase-form-barang" />
          </div>
          {f.barang.length > 0 && (
            <ol className="divide-y divide-kn-divider rounded-lg border border-kn-divider" data-testid="etalase-form-isi">
              {f.barang.map((x, i) => (
                <li key={x.product_id} className="flex flex-wrap items-center gap-x-2 gap-y-1 px-2.5 py-2" data-testid={`etalase-isi-${x.product_id}`}>
                  <span className="w-6 shrink-0 text-right text-fs-12 tabular-nums text-kn-text-2">{i + 1}</span>
                  <TitikWarna barang={x} />
                  <span className="min-w-0 flex-1 basis-40">
                    <span className="block truncate text-fs-13 font-medium" title={x.nama}>{x.nama}</span>
                    <span className={`block truncate text-fs-12 ${x.tidak_tampil ? "text-kn-warning-text" : "text-kn-text-2"}`}>{x.tidak_tampil || [x.sku, x.color].filter(Boolean).join(", ")}</span>
                  </span>
                  <input className="field w-full sm:w-44" value={x.catatan || ""} maxLength={60} placeholder="Catatan singkat" aria-label={`Catatan ${x.nama}`}
                    onChange={(e) => ubahBarang(x.product_id, "catatan", e.target.value)} data-testid={`etalase-isi-catatan-${x.product_id}`} />
                  <span className="ml-auto flex shrink-0">
                    <IconButton icon={ChevronUp} label={`Naikkan ${x.nama}`} kecil disabled={i === 0} onClick={() => set("barang", geser(f.barang, i, -1))} testId={`etalase-isi-naik-${x.product_id}`} />
                    <IconButton icon={ChevronDown} label={`Turunkan ${x.nama}`} kecil disabled={i === f.barang.length - 1} onClick={() => set("barang", geser(f.barang, i, 1))} testId={`etalase-isi-turun-${x.product_id}`} />
                    <IconButton icon={X} label={`Keluarkan ${x.nama}`} kecil onClick={() => set("barang", f.barang.filter((y) => y.product_id !== x.product_id))} testId={`etalase-isi-hapus-${x.product_id}`} />
                  </span>
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
    </FormModal>
  );
}
