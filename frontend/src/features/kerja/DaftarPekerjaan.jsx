// Daftar pekerjaan gabungan (tab "Giliran saya" & "Saya minta"): semua antrean dalam satu tabel. Aksi baris = aksi meja (`RoleDesk`).
import { useMemo, useState } from "react";
import EmptyState from "../../components/EmptyState";
import FilterSelect from "../../components/FilterSelect";
import ListToolbar from "../../components/ListToolbar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import Button from "../../components/Button";
import { useEntityScope } from "../../context/EntityScopeContext";
import useIsMobile from "../../hooks/useIsMobile";
import usePagedRows from "../../hooks/usePagedRows";
import { entityShortById } from "../../utils/entityLabel";
import DeskBadge from "../desks/DeskBadge";
import DeskRowDetail from "../desks/DeskRowDetail";
import { inPlaceRoleDesk } from "../desks/roleDeskActions";
import { ageClass, rowValueText } from "../sales_admin/DeskQueueCard";
import { ageText } from "../sales_admin/workDeskApi";
import { gabungBaris, jumlahAntrean, pilihanJenis, saringBaris } from "./kotakBaris";

const KOSONG = {
  giliran: ["Tidak ada yang menunggu Anda", "Pekerjaan baru muncul di sini begitu dokumennya sampai ke Anda."],
  minta: ["Tidak ada yang sedang Anda tunggu", "Tugas yang Anda berikan ke orang lain tampil di sini sampai selesai."],
};
/** Baris yang dibuka lewat jendelanya sendiri, bukan rincian baris meja. */
const jenisBaris = (r) => (r._raw || r).ref_type;

export default function DaftarPekerjaan({ tab, meja, currentUser, onBukaTugas, onBukaMeja, aksi }) {
  const { queues, loading, onAction, navigate, bolehBukaPenuh } = meja;
  const { selectedEntity, entities } = useEntityScope();
  const hp = useIsMobile(640);
  const [cari, setCari] = useState("");
  const [jenis, setJenis] = useState("");
  const [rinci, setRinci] = useState(null);
  const semua = useMemo(() => gabungBaris(queues), [queues]);
  const opsi = pilihanJenis(queues);
  const jenisAktif = opsi.some((o) => o.key === jenis) ? jenis : "";
  const tampil = saringBaris(semua, { jenis: jenisAktif, cari });
  const { pageRows, pager } = usePagedRows(tampil, { pageSize: 25, testId: `kotak-pager-${tab}` });
  const jumlah = jumlahAntrean(queues);

  function buka(r) {
    if (jenisBaris(r) === "todo_task") onBukaTugas(r.ref_id);
    else if (jenisBaris(r) === "meja") onBukaMeja((r._raw || r).link);
    else setRinci(r);
  }
  const kolom = [
    // 250 = batas supaya kolom Aksi tetap terlihat di layar 1366 juga saat kolom PT dan Nilai tampil; di layar lebih lebar kolomnya melar.
    { key: "_kerja", header: "Pekerjaan", mobile: "title", lebar: 250, render: (r) => <span className="font-semibold max-sm:whitespace-normal" title={r._kerja}>{r._kerja}</span> },
    { key: "_ket", header: "Keterangan", mobile: "subtitle", lebar: 250 },
    ...(selectedEntity === "all" ? [{ key: "entity_id", header: "PT", render: (r) => entityShortById(entities, r.entity_id, "") }] : []),
    { key: "badge", header: "Status", mobile: "badge", render: (r) => (r.badge ? <DeskBadge badge={r.badge} testId={`kotak-status-${r.ref_id}`} /> : null) },
    { key: "age", header: "Umur", render: (r) => <span className={ageClass(r)}>{ageText(r)}</span> },
    ...(semua.some((r) => rowValueText(r, r._queue.value_kind))
      ? [{ key: "value", header: "Nilai", align: "right", mobile: "amount", render: (r) => rowValueText(r, r._queue.value_kind) || <></> }] : []),
  ];
  const [judulKosong, teksKosong] = KOSONG[tab];
  if (!loading && semua.length === 0) {
    return (
      <div data-testid={`kotak-${tab}`}>
        <ListToolbar testId="kotak-toolbar" actions={aksi} />
        <EmptyState testId={`kotak-kosong-${tab}`} title={judulKosong} text={teksKosong} />
      </div>
    );
  }
  return (
    <div data-testid={`kotak-${tab}`}>
      <ListToolbar testId="kotak-toolbar" count={jumlah > 0 ? `${jumlah} pekerjaan` : null} actions={aksi}>
        <SearchInput testId="kotak-cari" placeholder="Cari nomor, nama, atau pekerjaan" value={cari} onChange={setCari} />
        {opsi.length > 1 && <FilterSelect testId="kotak-jenis" ariaLabel="Jenis pekerjaan" value={jenisAktif} onChange={(v) => setJenis(v || "")}
          options={[{ key: "", label: "Semua jenis" }, ...opsi]} />}
      </ListToolbar>
      <ResponsiveTable testId="kotak-table" what="pekerjaan" columns={kolom} rows={pageRows} rowKey="_kunci" loading={loading && semua.length === 0}
        rowTestId={(r) => `kotak-row-${r.ref_id}`} onRowClick={buka} filtered={!!cari.trim() || !!jenisAktif}
        onReset={() => { setCari(""); setJenis(""); }} empty="Tidak ada yang cocok dengan pencarian atau saringan."
        actions={hp ? undefined : (r) => {   // di HP seluruh kartu bisa ditekan; tombolnya ada di jendelanya
          const asli = r.action || r._queue.action_label || "Buka";
          const nama = asli === r._kerja || asli.length > 16 ? "Buka" : asli;   // nama panjang sudah tertulis di kolom Pekerjaan
          return <Button kecil testId={`kotak-aksi-${r.ref_id}`} onClick={() => (inPlaceRoleDesk(r) ? onAction(r, r._queue) : buka(r))}>{nama}</Button>;
        }}
        footer={tampil.length > 25 ? pager : null} />
      {jumlah > semua.length && (
        <p className="mt-2 text-fs-12 text-kn-text-2" data-testid="kotak-terpotong">Tampil {semua.length} dari {jumlah} pekerjaan. Sisanya muncul sesudah yang di atas selesai.</p>
      )}
      {rinci && (
        <DeskRowDetail row={rinci} queue={rinci._queue} testPrefix="kotak" inPlace={inPlaceRoleDesk} currentUser={currentUser}
          onAction={onAction} onOpenFull={(r, q) => navigate(r, q, { full: true })} canOpenFull={bolehBukaPenuh} onClose={() => setRinci(null)} />
      )}
    </div>
  );
}
