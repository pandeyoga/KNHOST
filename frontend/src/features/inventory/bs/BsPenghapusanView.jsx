/**
 * BsPenghapusanView (BSK-T11, spec §9) — Barang BS › **Penghapusan**: daftar pengajuan hapus `HBS-` dan keputusannya.
 *
 * Sumber `GET /api/bs/penghapusan` (amplop halaman, `PaginationBar` + Unduh CSV `penghapusan-bs-{tanggal}`), saringan status
 * (chip). Rincian dokumen = pop-up baku (`GET /bs/penghapusan/{id}`) berisi barangnya. `Setujui` / `Tolak` hanya untuk
 * pemegang `bs.approve` dan hanya pengajuan `menunggu`; Tolak meminta alasan. Kontrol dua orang dan "barang berubah" dijaga
 * server — galatnya (mis. 409 `PENGHAPUSAN_SUDAH_DIPUTUS`) tampil apa adanya lalu daftar dimuat ulang. Kolom `Total nilai`
 * hanya untuk pemegang `costing.view` (server juga tidak mengirimnya).
 * `awal` = `{status, nonce}` dari antrean persetujuan (`bs_hapus`); `fokus` = `{id, number, nonce}` dari tautan dokumen.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { Check, Trash2, X } from "lucide-react";
import usePagedList from "../../../hooks/usePagedList";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import StatusBadge from "../../../components/StatusBadge";
import FormModal from "../../../components/FormModal";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import ErrorNotice from "../../../components/ErrorNotice";
import { askConfirm, askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { formatCurrency, formatQty, formatStamp, todayWib } from "../../../utils/formatters";
import { can } from "../../../config/roles";
import { HAPUS_ENDPOINT, HAPUS_STATUS_LABEL, HAPUS_STATUS_OPSI, putuskanHapus, rincianHapus } from "./bsApi";
import Button from "../../../components/Button";
import SaringanPt from "../../../components/SaringanPt";

export const TEKS_KOSONG_HAPUS = "Belum ada pengajuan hapus barang BS. Ajukan dari Stok BS: pilih barang, lalu Ajukan hapus.";
const tanggalDok = (r) => r.tanggal || formatStamp(r.diajukan_pada).slice(0, 10);

/** Kolom Unduh CSV (judul persis spec §9); `Total nilai` hanya untuk pemegang `costing.view`. */
export const hapusCsvKolom = (lihatNilai) => [
  { header: "Nomor", key: "number" },
  { header: "Tanggal", get: tanggalDok },
  { header: "PT", key: "pt" },
  { header: "Barang (jumlah)", key: "jumlah_barang", type: "int" },
  ...(lihatNilai ? [{ header: "Total nilai", key: "total_nilai", type: "num" }] : []),
  { header: "Status", get: (r) => HAPUS_STATUS_LABEL[r.status] || r.status },
  { header: "Diajukan oleh", get: (r) => r.diajukan_oleh?.name || "" },
  { header: "Diputus oleh", get: (r) => r.diputus_oleh?.name || "" },
  { header: "Alasan", key: "alasan" },
];

export default function BsPenghapusanView({ entityId = "", perms = {}, refreshKey = 0, awal = null, fokus = null }) {
  const lihatNilai = can(perms, "costing", "view");
  const bolehSetuju = can(perms, "bs", "approve");
  const [status, setStatus] = useState(awal?.status || "");
  const [detail, setDetail] = useState(null);
  const [galat, setGalat] = useState("");
  const [fokusGalat, setFokusGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const jalan = useRef(false);

  const params = useMemo(() => {
    const p = {};
    if (status) p.status = status;
    if (entityId && entityId !== "all") p.entity_id = entityId;
    return p;
  }, [status, entityId]);
  const paged = usePagedList(HAPUS_ENDPOINT, { pageSize: 50, params });
  const { refresh } = paged;
  useEffect(() => { if (refreshKey) refresh(); }, [refreshKey]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (awal) setStatus(awal.status || ""); }, [awal]);

  async function buka(id, dariFokus = false) {
    setGalat(""); setFokusGalat("");
    try { setDetail(await rincianHapus(id)); }
    catch (e) {
      if (dariFokus) setFokusGalat(`Dokumen ${fokus?.number || "penghapusan"} tidak ditemukan di PT ini.`);
      else setGalat(apiErrorText(e, "Rincian pengajuan belum bisa dimuat."));
    }
  }
  useEffect(() => { if (fokus?.id) buka(fokus.id, true); }, [fokus?.nonce, fokus?.id]);   // eslint-disable-line react-hooks/exhaustive-deps

  const pt = detail?.pt || "PT aktif";
  async function putuskan(setuju) {
    if (jalan.current || !detail) return;
    let alasan = "";
    const sisihan = (detail.items || []).filter((it) => it.disisihkan_untuk);
    if (setuju) {
      const nilai = lihatNilai ? `Nilai buku Rp ${formatQty(detail.total_nilai)} dicatat sebagai beban penghapusan di ${pt}.` : `Dicatat di pembukuan ${pt}.`;
      const ya = await askConfirm({ title: `Setujui penghapusan ${detail.number}?`, danger: true, confirmLabel: "Setujui hapus", testId: "bs-hapus-confirm",
        message: `${detail.jumlah_barang ?? (detail.items || []).length} barang BS dihapus dari stok. ${nilai}`
          + (sisihan.length ? ` Perhatikan: ${sisihan.map((it) => `${it.roll_no} disisihkan untuk ${it.disisihkan_untuk}`).join(", ")}. Kalau disetujui, sisihannya hilang dan salesnya dikabari.` : "") });
      if (!ya) return;
    } else {
      const teks = await askReason({ title: `Tolak penghapusan ${detail.number}?`, danger: true, confirmLabel: "Tolak", reasonLabel: "Alasan menolak",
        message: "Barang kembali ke stok seperti sebelum diajukan.", testId: "bs-hapus-tolak-alasan" });
      if (teks === null || teks === undefined) return;
      alasan = teks;
    }
    jalan.current = true; setSibuk(true); setGalat("");
    try {
      setDetail(await putuskanHapus(detail.id, { setuju, alasan, ...(setuju && sisihan.length ? { sisihan_dilihat: sisihan.map((it) => it.roll_id) } : {}) }));
      refresh();
    } catch (e) {
      setGalat(apiErrorText(e, "Pengajuan belum bisa diputuskan."));
      refresh();
      try { setDetail(await rincianHapus(detail.id)); } catch (_) { /* detail lama tetap tampil */ }
    } finally { jalan.current = false; setSibuk(false); }
  }

  const kolom = [
    { key: "number", header: "Nomor", mobile: "title", render: (r) => (
      <button type="button" className="link-button font-bold" onClick={() => buka(r.id)} data-testid={`bs-hapus-buka-${r.id}`}>{r.number}</button>) },
    { key: "tanggal", header: "Tanggal", mobile: "subtitle", render: tanggalDok },
    { key: "pt", header: "PT", render: (r) => r.pt || "—" },
    { key: "jumlah", header: "Barang (jumlah)", align: "right", priority: 1, render: (r) => r.jumlah_barang ?? 0 },
    ...(lihatNilai ? [{ key: "nilai", header: "Total nilai", align: "right", priority: 1, render: (r) => formatCurrency(r.total_nilai) }] : []),
    { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusBadge tone={{ menunggu: "warning", disetujui: "success", ditolak: "danger" }[r.status] || "neutral"} label={HAPUS_STATUS_LABEL[r.status] || r.status} /> },
    { key: "oleh", header: "Diajukan oleh", render: (r) => r.diajukan_oleh?.name || "—" },
    { key: "putus", header: "Diputus oleh", render: (r) => r.diputus_oleh?.name || "—" },
    { key: "alasan", header: "Alasan", render: (r) => <span className="line-clamp-2">{r.alasan || "—"}</span> },
  ];

  const aksiBisa = bolehSetuju && detail?.status === "menunggu";
  return (
    <section className="grid gap-3" data-testid="bs-hapus-list">
      {fokusGalat && <ErrorNotice message={fokusGalat} onDismiss={() => setFokusGalat("")} testId="bs-hapus-fokus-galat" />}
      {galat && !detail && <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="bs-hapus-galat" />}
      <ListToolbar testId="bs-hapus-bilah" count={paged.loading && !paged.items.length ? "" : `${formatQty(paged.total ?? paged.items.length)} pengajuan`}>
        <FilterSelect testId="bs-hapus-status" ariaLabel="Status pengajuan hapus" value={status} onChange={(k) => setStatus(k || "")}
          options={[{ key: "", label: "Semua status" }, ...HAPUS_STATUS_OPSI.filter((o) => o.key)]} />
        <SaringanPt />
      </ListToolbar>
      {paged.error ? (
        <ErrorNotice message={paged.error} onRetry={refresh} testId="bs-hapus-error" />
      ) : (
        <ResponsiveTable testId="bs-hapus-table" rows={paged.items} rowKey="id" rowTestId={(r) => `bs-hapus-row-${r.id}`} columns={kolom}
          loading={paged.loading && paged.items.length === 0}
          empty={<span data-testid="bs-hapus-empty">{status ? "Tidak ada pengajuan dengan status ini." : TEKS_KOSONG_HAPUS}</span>}
          footer={(
            <PaginationBar testId="bs-hapus-pager" label="pengajuan hapus" page={paged.page} pageSize={paged.pageSize} total={paged.total}
              hasMore={paged.hasMore} loading={paged.loading} onPrev={paged.prev} onNext={paged.next} onPageSize={paged.setPageSize}
              pageSizeOptions={[20, 50, 100]}
              exportConfig={{ columns: hapusCsvKolom(lihatNilai), rows: paged.items, fetchAll: paged.fetchAll, filename: `penghapusan-bs-${todayWib()}` }} />)} />
      )}
      <FormModal open={Boolean(detail)} onClose={() => { setDetail(null); setGalat(""); }} title={detail ? `Penghapusan ${detail.number}` : ""} icon={Trash2}
        testId="bs-hapus-detail" size="md" busy={sibuk} error={galat}
        subtitle={detail ? [HAPUS_STATUS_LABEL[detail.status] || detail.status, detail.pt].filter(Boolean).join(", ") : ""}
        footer={(
          <div className="flex flex-wrap items-center justify-end gap-2">
            {aksiBisa && (
              <>
                <Button icon={X} disabled={sibuk} onClick={() => putuskan(false)} testId="bs-hapus-tolak">Tolak</Button>
                <Button jenis="utama" icon={Check} disabled={sibuk} onClick={() => putuskan(true)} testId="bs-hapus-setujui">Setujui</Button>
              </>)}
            <Button onClick={() => { setDetail(null); setGalat(""); }} testId="bs-hapus-tutup">Tutup</Button>
          </div>)}>
        {detail && (
          <div className="grid gap-2 text-fs-13">
            <p><b>Alasan:</b> {detail.alasan || "—"}</p>
            <p className="text-fs-12 text-kn-text-2">Diajukan oleh {detail.diajukan_oleh?.name || "—"}{detail.diputus_oleh?.name ? `, diputus oleh ${detail.diputus_oleh.name}` : ""}
              {detail.alasan_putusan ? `. Alasan putusan: ${detail.alasan_putusan}` : ""}</p>
            {lihatNilai && <p>Total nilai buku: <b>{formatCurrency(detail.total_nilai)}</b></p>}
            <ul className="grid gap-1" data-testid="bs-hapus-detail-barang">
              {(detail.items || []).map((it) => (
                <li key={it.roll_id} data-testid={`bs-hapus-detail-${it.roll_id}`}>
                  <b>{it.roll_no}</b>{it.produk ? `, ${it.produk}` : ""}, {formatQty(it.qty)} {it.unit}{it.bentuk === "karung" ? " (karung)" : ""}
                  {lihatNilai && it.nilai !== undefined ? `, ${formatCurrency(it.nilai)}` : ""}
                  {it.disisihkan_untuk && <b className="text-kn-warning-text">, disisihkan untuk {it.disisihkan_untuk}</b>}
                </li>))}
            </ul>
          </div>)}
      </FormModal>
    </section>
  );
}
