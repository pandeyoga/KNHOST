/**
 * EkatalogDetail (G8-A) — rincian satu katalog: bagikan (WhatsApp, salin tautan, PDF), jejak dibuka (kapan, berapa kali,
 * barang yang dilihat dan dipilih), isi, perbarui isi, dan cabut tautan.
 */
import { useCallback, useEffect, useState } from "react";
import { Copy, ExternalLink, FileDown, MessageCircle } from "lucide-react";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import { askConfirm } from "../../../services/confirmService";
import { notifySuccess } from "../../../utils/feedback";
import { formatDate, formatDateTime } from "../../../utils/formatters";
import { ambilKatalog, cabutKatalog, perbaruiKatalog, tautanBagikan, teksGalat, unduhPdf } from "./ekatalogApi";

const daftar = (a, maks = 6) => (a.length > maks ? `${a.slice(0, maks).join(", ")}, dan ${a.length - maks} lagi` : a.join(", "));

const KOLOM_ISI = [
  { key: "nama", header: "Barang", mobile: "title" },
  { key: "kategori", header: "Kategori", mobile: "subtitle" },
  { key: "warna", header: "Warna", render: (b) => `${b.warna.length} warna`, priority: 1 },
  { key: "tersedia", header: "Tersedia", render: (b) => `${b.warna.filter((w) => w.stok === "Tersedia").length} warna`, priority: 2 },
  { key: "dilihat", header: "Dilihat", align: "right", render: (b) => `${b.dilihat} orang`, mobile: "amount" },
  { key: "dipilih", header: "Dipilih", align: "right", render: (b) => `${b.dipilih} orang`, priority: 3 },
];
const KOLOM_HARGA = { key: "harga", header: "Harga", align: "right", priority: 0 };

function Kunjungan({ k }) {
  return (
    <li className="py-2 text-fs-13" data-testid="ekatalog-kunjungan">
      <p>{formatDateTime(k.terakhir)}{k.kali > 1 ? `, sudah ${k.kali} kali dibuka sejak ${formatDate(k.pertama)}` : ""}</p>
      {k.dipilih.length > 0 && <p>{k.tanya ? "Menanyakan lewat WhatsApp" : "Memilih"}: {daftar(k.dipilih)}</p>}
      {!k.dipilih.length && k.tanya && <p>Menekan tombol WhatsApp</p>}
      {k.dilihat.length > 0 && <p className="text-kn-text-2">Melihat {daftar(k.dilihat)}</p>}
    </li>
  );
}

export default function EkatalogDetail({ id, currentUser, onClose, onChanged }) {
  const bolehUbah = can(currentUser?.permissions, "ekatalog", "update");
  const [d, setD] = useState(null);
  const [gagalMuat, setGagalMuat] = useState("");
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState("");

  const muat = useCallback(async () => {
    setGagalMuat("");
    try { setD(await ambilKatalog(id)); }
    catch (e) { setGagalMuat(await teksGalat(e, "Katalog gagal dimuat.")); }
  }, [id]);
  useEffect(() => { muat(); }, [muat]);

  const jalankan = async (nama, kerja, cadangan) => {
    setSibuk(nama); setGalat("");
    try { await kerja(); }
    catch (e) { setGalat(await teksGalat(e, cadangan)); }
    finally { setSibuk(""); }
  };
  const salin = () => jalankan("salin", async () => {
    await navigator.clipboard.writeText(d.tautan);
    notifySuccess("Tautan disalin.");
  }, "Tautan belum tersalin. Tekan lama tautannya untuk menyalin.");
  const pdf = () => jalankan("pdf", () => unduhPdf(d), "PDF belum bisa dibuat. Coba lagi sebentar.");
  const perbarui = async () => {
    if (!(await askConfirm({ title: "Perbarui isi katalog?", confirmLabel: "Perbarui isi",
      message: `Stok${d.dengan_harga ? " dan harga" : ""} disesuaikan dengan keadaan sekarang, dan masa berlakunya mulai lagi dari hari ini. Tautannya tetap sama.` }))) return;
    jalankan("perbarui", async () => { setD(await perbaruiKatalog(id)); onChanged?.(); notifySuccess("Isi katalog diperbarui."); }, "Isi katalog belum diperbarui.");
  };
  const cabut = async () => {
    if (!(await askConfirm({ title: "Cabut tautan katalog?", danger: true, confirmLabel: "Cabut tautan",
      message: "Pelanggan tidak bisa membuka katalog ini lagi, dan tautannya tidak bisa dihidupkan kembali." }))) return;
    jalankan("cabut", async () => { setD(await cabutKatalog(id)); onChanged?.(); notifySuccess("Tautan katalog dicabut."); }, "Tautan belum dicabut.");
  };

  const aktif = d?.status === "aktif";
  const berbagi = aktif && d.tautan;
  const terkunci = d && !d.tautan;   // katalog berharga, akun tanpa izin harga jual
  return (
    <DetailPopup open onClose={onClose} testId="ekatalog-rincian" maxWidth="max-w-4xl" title={d?.judul || "Katalog"}
      subtitle={d ? `${d.customer_name || "Umum"}, oleh ${d.sales_name}` : ""}
      badges={d && <StatusBadge domain="ekatalog" status={d.status} />}
      footer={d && (
        <>
          {bolehUbah && d.status !== "dicabut" && <Button jenis="bahaya" onClick={cabut} sibuk={sibuk === "cabut"} testId="ekatalog-cabut">Cabut tautan</Button>}
          {bolehUbah && d.status !== "dicabut" && !terkunci && <Button onClick={perbarui} sibuk={sibuk === "perbarui"} testId="ekatalog-perbarui">Perbarui isi</Button>}
          {!terkunci && <Button icon={FileDown} onClick={pdf} sibuk={sibuk === "pdf"} testId="ekatalog-pdf">Unduh PDF</Button>}
          {berbagi && (
            <Button jenis="utama" icon={MessageCircle} testId="ekatalog-bagikan"
              onClick={() => window.open(tautanBagikan(d, formatDate(d.berlaku_sampai)), "_blank", "noopener")}>Bagikan lewat WhatsApp</Button>
          )}
        </>
      )}>
      <ErrorNotice message={gagalMuat} onRetry={muat} testId="ekatalog-rincian-muat" />
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="ekatalog-rincian-galat" />
      {!d && !gagalMuat && <p className="text-fs-13 text-kn-text-2">Memuat katalog…</p>}
      {d && (
        <div className="space-y-4">
          <div>
            {berbagi ? (
              <div className="flex flex-wrap items-center gap-2">
                <a href={d.tautan} target="_blank" rel="noopener noreferrer" data-testid="ekatalog-tautan"
                  className="inline-flex min-h-[44px] min-w-0 flex-1 items-center gap-1.5 text-fs-13 text-kn-action sm:min-h-[32px]">
                  <ExternalLink size={14} className="shrink-0" aria-hidden="true" /><span className="truncate">{d.tautan}</span>
                </a>
                <Button kecil icon={Copy} onClick={salin} testId="ekatalog-salin">Salin tautan</Button>
              </div>
            ) : (
              <p className="text-fs-13 text-kn-text-2" data-testid="ekatalog-tanpa-tautan">
                {d.status === "dicabut" ? `Tautan dicabut ${formatDateTime(d.dicabut_at)} oleh ${d.dicabut_oleh}.`
                  : terkunci ? "Tautan dan PDF katalog ini memuat harga jual, jadi hanya untuk akun yang bisa melihat harga jual."
                    : `Masa berlakunya habis ${formatDate(d.berlaku_sampai)}, jadi pelanggan tidak bisa membukanya. Perbarui isi untuk memakainya lagi.`}
              </p>
            )}
            <p className="text-fs-12 text-kn-text-2">
              {d.dengan_harga ? "Dengan harga" : "Tanpa harga"}. Isi per {formatDateTime(d.keadaan_per)}, berlaku sampai {formatDate(d.berlaku_sampai)}.
              {" "}Pertanyaan pelanggan masuk ke WhatsApp +{d.kontak_wa}.
            </p>
            {d.catatan && <p className="mt-1 whitespace-pre-line text-fs-13">{d.catatan}</p>}
          </div>

          <section className="border-t border-kn-divider pt-3" data-testid="ekatalog-jejak">
            <h4 className="text-fs-14 font-semibold">
              {d.dibuka?.kali ? `Dibuka ${d.dibuka.kali} kali oleh ${d.dibuka.pengunjung} orang` : "Belum dibuka pelanggan"}
            </h4>
            {d.kunjungan.length > 0 && <ul className="divide-y divide-kn-divider">{d.kunjungan.map((k) => <Kunjungan key={`${k.pertama}${k.terakhir}`} k={k} />)}</ul>}
          </section>

          <section className="border-t border-kn-divider pt-3">
            <h4 className="mb-2 text-fs-14 font-semibold">Isi katalog ({d.jumlah_artikel} artikel, {d.jumlah_warna} warna)</h4>
            <ResponsiveTable testId="ekatalog-isi" rows={d.barang} rowKey="kunci" what="barang" empty="Belum ada barang."
              columns={d.dengan_harga && !terkunci ? [...KOLOM_ISI.slice(0, 4), KOLOM_HARGA, ...KOLOM_ISI.slice(4)] : KOLOM_ISI} />
          </section>
        </div>
      )}
    </DetailPopup>
  );
}
