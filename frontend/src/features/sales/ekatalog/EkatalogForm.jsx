/**
 * EkatalogForm (G8-A) — "Buat katalog": pelanggan tujuan, dengan/tanpa harga, isi (sorotan · kategori · barang satu per
 * satu), judul, catatan, dan nomor WhatsApp sales. Harga selalu harga yang berlaku untuk pelanggan tujuan, dihitung server.
 */
import { useEffect, useState } from "react";
import { UserPlus } from "lucide-react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import KNSelect from "../../../components/KNSelect";
import TokoPicker from "../../crm/picker/TokoPicker";
import { formatDate } from "../../../utils/formatters";
import EkatalogPilihBarang from "./EkatalogPilihBarang";
import { ambilPilihan, buatKatalog, teksGalat } from "./ekatalogApi";

const HARGA = [{ value: "tanpa", label: "Tanpa harga" }, { value: "dengan", label: "Dengan harga pelanggan ini" }];

function Centang({ pilihan, nilai, onUbah, testId }) {
  return (
    <div className="grid gap-x-4 sm:grid-cols-2">
      {pilihan.map((p) => (
        <label key={p.kode} className="flex min-h-[44px] items-center gap-2.5 text-fs-13 sm:min-h-[32px]">
          <input type="checkbox" className="h-5 w-5 shrink-0 sm:h-4 sm:w-4" data-testid={`${testId}-${p.kode}`} disabled={!p.jumlah}
            checked={nilai.includes(p.kode)}
            onChange={() => onUbah(nilai.includes(p.kode) ? nilai.filter((x) => x !== p.kode) : [...nilai, p.kode])} />
          <span className="min-w-0 truncate">{p.label}</span>
          <span className="ml-auto shrink-0 text-fs-12 text-kn-text-2">{p.jumlah} artikel</span>
        </label>
      ))}
    </div>
  );
}

export default function EkatalogForm({ selectedEntity, customerAwal = null, onClose, onSaved }) {
  const [f, setF] = useState({ judul: "", catatan: "", harga: "tanpa", nama: "", wa: "", bagian: [], kategori: [], barang: [] });
  const [toko, setToko] = useState(customerAwal);
  const [pilihToko, setPilihToko] = useState(false);
  const [pilihan, setPilihan] = useState(null);
  const [gagalMuat, setGagalMuat] = useState("");
  const [ulang, setUlang] = useState(0);
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [disentuh, setDisentuh] = useState(false);
  const ubah = (isi) => { setDisentuh(true); setF((s) => ({ ...s, ...isi })); };

  useEffect(() => {
    let batal = false;
    setGagalMuat("");
    ambilPilihan(toko?.id).then((p) => {
      if (batal) return;
      setPilihan(p);
      setF((s) => ({ ...s, nama: s.nama || p.kontak.nama, wa: s.wa || p.kontak.wa }));
    }).catch(async (e) => { const t = await teksGalat(e, "Pilihan barang gagal dimuat."); if (!batal) setGagalMuat(t); });
    return () => { batal = true; };
  }, [toko?.id, ulang]);

  const pakaiToko = (row) => {
    setDisentuh(true); setToko(row); setPilihToko(false);
    if (!row) setF((s) => ({ ...s, harga: "tanpa" }));
  };
  const terisi = f.bagian.length + f.kategori.length + f.barang.length > 0;

  async function simpan() {
    setSibuk(true); setGalat("");
    try {
      onSaved(await buatKatalog({
        judul: f.judul, catatan: f.catatan, customer_id: toko?.id || "", dengan_harga: f.harga === "dengan",
        kontak_nama: f.nama, kontak_wa: f.wa, bagian: f.bagian, kategori: f.kategori,
        barang: f.barang.map(({ artikel, warna }) => ({ artikel, warna })),
        ...(selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}),
      }));
    } catch (e) {
      setGalat(await teksGalat(e, "Katalog belum tersimpan. Periksa sambungan, lalu coba lagi."));
      setSibuk(false);
    }
  }

  return (
    <FormModal open title="Buat katalog" size="lg" testId="ekatalog-form" onClose={onClose} onSubmit={simpan} busy={sibuk} error={galat}
      dirty={disentuh} submitLabel="Buat katalog" submitDisabled={!pilihan || !terisi || f.judul.trim().length < 3}
      subtitle={pilihan ? `Berlaku ${pilihan.berlaku_hari} hari, sampai ${formatDate(pilihan.berlaku_sampai)}. Paling banyak ${pilihan.maks_artikel} artikel.` : ""}>
      <div className="space-y-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="block sm:col-span-2">
            <span className="field-label">Judul</span>
            <input className="field" value={f.judul} maxLength={80} data-testid="ekatalog-judul" placeholder="Misalnya: Kain kemeja untuk musim ini"
              onChange={(e) => ubah({ judul: e.target.value })} />
          </label>
          <div>
            <span className="field-label">Pelanggan tujuan</span>
            {pilihToko || toko ? (
              <TokoPicker testId="ekatalog-toko" entityId={selectedEntity} value={toko} onPick={pakaiToko} onClear={() => pakaiToko(null)} />
            ) : (
              <Button icon={UserPlus} onClick={() => setPilihToko(true)} testId="ekatalog-pilih-toko">Pilih pelanggan</Button>
            )}
            {!toko && <p className="mt-1 text-fs-12 text-kn-text-2">Kosongkan bila katalog dibagikan ke siapa saja.</p>}
          </div>
          <div>
            <span className="field-label">Harga</span>
            <KNSelect className="field" value={f.harga} onValueChange={(v) => ubah({ harga: v })} data-testid="ekatalog-harga" aria-label="Harga"
              options={HARGA.map((o) => ({ ...o, disabled: o.value === "dengan" && (!toko || pilihan?.boleh_harga === false) }))} />
            <p className="mt-1 text-fs-12 text-kn-text-2">
              {pilihan?.boleh_harga === false ? "Akun Anda tidak bisa melihat harga jual."
                : toko ? "Harga mengikuti harga yang berlaku untuk pelanggan ini." : "Pilih pelanggan dulu untuk menampilkan harga."}
            </p>
          </div>
        </div>

        <section className="border-t border-kn-divider pt-3">
          <h4 className="text-fs-14 font-semibold">Isi katalog</h4>
          <p className="text-fs-12 text-kn-text-2">Pilih sorotan, kategori, atau barangnya satu per satu. Boleh digabung; barang yang sama hanya tampil sekali.</p>
          <ErrorNotice message={gagalMuat} onRetry={() => setUlang((n) => n + 1)} testId="ekatalog-form-muat" />
          {pilihan && (
            <div className="mt-2 grid gap-3 sm:grid-cols-2">
              <div><p className="field-label">Sorotan</p>
                <Centang pilihan={pilihan.bagian} nilai={f.bagian} onUbah={(bagian) => ubah({ bagian })} testId="ekatalog-bagian" /></div>
              <div><p className="field-label">Kategori</p>
                <Centang pilihan={pilihan.kategori} nilai={f.kategori} onUbah={(kategori) => ubah({ kategori })} testId="ekatalog-kategori" /></div>
            </div>
          )}
          {pilihan && (
            <EkatalogPilihBarang customerId={toko?.id || ""} kategori={pilihan.kategori} dipilih={f.barang} onUbah={(barang) => ubah({ barang })} />
          )}
        </section>

        <div className="grid grid-cols-1 gap-3 border-t border-kn-divider pt-3 sm:grid-cols-2">
          <label className="block">
            <span className="field-label">Nama Anda di katalog</span>
            <input className="field" value={f.nama} maxLength={60} data-testid="ekatalog-nama" onChange={(e) => ubah({ nama: e.target.value })} />
          </label>
          <label className="block">
            <span className="field-label">Nomor WhatsApp Anda</span>
            <input className="field" type="tel" inputMode="tel" value={f.wa} maxLength={30} data-testid="ekatalog-wa" placeholder="0812 3456 7890"
              onChange={(e) => ubah({ wa: e.target.value })} />
          </label>
          <label className="block sm:col-span-2">
            <span className="field-label">Catatan untuk pelanggan</span>
            <textarea className="textarea" rows={2} value={f.catatan} maxLength={500} data-testid="ekatalog-catatan" onChange={(e) => ubah({ catatan: e.target.value })} />
          </label>
        </div>
      </div>
    </FormModal>
  );
}
