/**
 * EtalaseView (G5-B, S5) — Penjualan › Sorotan Etalase: deretan barang yang ditonjolkan di layar kasir dan katalog HP.
 * Tiap bagian punya nama, isi, urutan, masa tayang, dan nyala/mati, per PT. "Produk Terlaris" bawaan dan otomatis.
 * Melihat = izin `etalase.view`; mengubah = `etalase.update`.
 */
import { useCallback, useEffect, useState } from "react";
import { ChevronDown, ChevronUp, Plus, Trash2 } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import EntityScopeBanner from "../../../components/EntityScopeBanner";
import ErrorNotice from "../../../components/ErrorNotice";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import { askConfirm } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatDate } from "../../../utils/formatters";
import BagianForm from "./BagianForm";
import { ambilBagian, geser, hapusBagian, susunUrutan } from "./etalaseApi";

export function masaTayang(b) {
  if (b.mulai && b.selesai) return `${formatDate(b.mulai)} sampai ${formatDate(b.selesai)}`;
  if (b.mulai) return `Mulai ${formatDate(b.mulai)}`;
  return b.selesai ? `Sampai ${formatDate(b.selesai)}` : "Selalu";
}

export default function EtalaseView({ currentUser, selectedEntity }) {
  const boleh = can(currentUser?.permissions, "etalase", "update");
  const [data, setData] = useState(null);
  const [memuat, setMemuat] = useState(true);
  const [galat, setGalat] = useState("");
  const [form, setForm] = useState(null);   // null | { bagian: null | baris }
  const [gagal, setGagal] = useState("");   // naik/turun atau hapus yang ditolak
  const semuaPt = selectedEntity === "all";

  const muat = useCallback(async () => {
    if (semuaPt) { setData(null); setMemuat(false); setGalat(""); return; }
    setMemuat(true); setGalat("");
    try { setData(await ambilBagian(selectedEntity)); } catch (e) { setGalat(apiErrorText(e, "Susunan etalase tidak bisa dimuat.")); }
    setMemuat(false);
  }, [selectedEntity, semuaPt]);
  useEffect(() => { muat(); }, [muat]);

  const rows = data?.bagian || [];
  const tampil = rows.filter((b) => b.keadaan === "tampil").length;

  const pindah = async (b, arah) => {
    setGagal("");
    const baru = geser(rows, rows.findIndex((x) => x.id === b.id), arah);
    setData((d) => ({ ...d, bagian: baru }));   // langsung terlihat; gagal → dimuat ulang dari server
    try { await susunUrutan(selectedEntity, baru.map((x) => x.id)); } catch (e) { setGagal(apiErrorText(e, "Urutan tidak tersimpan.")); muat(); }
  };
  const hapus = async (b) => {
    if (!(await askConfirm({ title: `Hapus bagian “${b.nama}”?`, message: "Barangnya tidak ikut terhapus, hanya deretannya.", confirmLabel: "Hapus", danger: true, testId: "etalase-hapus" }))) return;
    setGagal("");
    try { await hapusBagian(b.id); notifySuccess(`Bagian ${b.nama} dihapus.`); muat(); } catch (e) { setGagal(apiErrorText(e, "Bagian tidak terhapus.")); }
  };

  const kolom = [
    { key: "nama", header: "Bagian", mobile: "title", render: (b) => <b className="font-medium">{b.nama}</b> },
    { key: "jumlah", header: "Isi", mobile: "subtitle", render: (b) => (b.jenis === "terlaris" ? "Otomatis dari pesanan" : `${b.jumlah} barang`) },
    { key: "masa", header: "Masa tampil", render: masaTayang },
    { key: "keadaan", header: "Keadaan", mobile: "badge", render: (b) => <StatusBadge domain="etalase" status={b.keadaan} /> },
  ];
  if (boleh) {
    kolom.push({ key: "urutan", header: "Urutan", mobileLabel: "Urutan", render: (b) => {
      const i = rows.findIndex((x) => x.id === b.id);
      return (
        <span className="inline-flex" onClick={(e) => e.stopPropagation()} role="presentation">
          <IconButton icon={ChevronUp} label={`Naikkan ${b.nama}`} kecil disabled={i === 0} onClick={() => pindah(b, -1)} testId={`etalase-naik-${b.id}`} />
          <IconButton icon={ChevronDown} label={`Turunkan ${b.nama}`} kecil disabled={i === rows.length - 1} onClick={() => pindah(b, 1)} testId={`etalase-turun-${b.id}`} />
        </span>
      );
    } });
  }

  return (
    <>
      <div className="space-y-3" data-testid="etalase-view">
        <EntityScopeBanner testId="etalase-scope" />
        <ListToolbar testId="etalase-bilah" count={data ? `${tampil} dari ${rows.length} bagian tampil di etalase` : ""}
          actions={boleh && !semuaPt && <Button jenis="utama" icon={Plus} onClick={() => setForm({ bagian: null })} testId="etalase-buat">Bagian baru</Button>} />
        <ErrorNotice message={gagal} onDismiss={() => setGagal("")} testId="etalase-gagal" />
        {data && data.bagian_nyala === false && (
          <p className="text-fs-13 text-kn-warning-text" data-testid="etalase-dimatikan">
            Bagian sorotan sedang dimatikan untuk PT ini di Pengaturan › Penjualan, jadi yang tampil di etalase hanya Produk Terlaris.
          </p>
        )}
        <ResponsiveTable testId="etalase" columns={kolom} rows={rows} rowKey="id" what="bagian" loading={memuat} error={galat} onRetry={muat}
          onRowClick={boleh ? (b) => setForm({ bagian: b }) : undefined}
          actions={boleh ? (b) => (b.jenis === "bagian" ? <IconButton icon={Trash2} label={`Hapus ${b.nama}`} kecil onClick={() => hapus(b)} testId={`etalase-hapus-${b.id}`} /> : null) : undefined}
          empty={semuaPt ? "Sorotan disusun per PT. Pilih satu PT dulu di bagian atas layar." : "Belum ada bagian sorotan."} />
      </div>
      {form && boleh && (
        <BagianForm key={form.bagian?.id || "baru"} bagian={form.bagian} entityId={selectedEntity} maksBarang={data?.maks_barang} onClose={() => setForm(null)}
          onSaved={(b) => { setForm(null); notifySuccess(`Bagian ${b.nama} tersimpan.`); muat(); }} />
      )}
    </>
  );
}
