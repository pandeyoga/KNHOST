/**
 * StockCostView (GUDANG-1, U08) — Akuntansi & Pajak › Buku Besar › **Harga Pokok Stok** (view `stock-cost`).
 *
 * Roll stok awal dan Barang Masuk Manual yang belum punya harga pokok, milik PT yang sedang dibuka, dikumpulkan per artikel dan warna.
 * Satu harga berlaku untuk semua rollnya. Harga yang sudah diketik tetap diingat waktu pindah halaman, lalu disimpan sekaligus.
 * Melihat = `costing.view`; mengisi dan membatalkan = `costing.set` (bawaan Finance dan Admin). Server: `/finance/harga-pokok`.
 */
import { useMemo, useState } from "react";
import { Check, Sparkles } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import EmptyState from "../../../components/EmptyState";
import EntityRequiredNotice from "../../../components/EntityRequiredNotice";
import ErrorNotice from "../../../components/ErrorNotice";
import ListToolbar from "../../../components/ListToolbar";
import MoneyInput from "../../../components/MoneyInput";
import OkNotice from "../../../components/OkNotice";
import PageTabs from "../../../components/PageTabs";
import PaginationBar, { propHalaman } from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import { PageHeader } from "../../../components/ListPageParts";
import { can } from "../../../config/roles";
import { useEntityScope } from "../../../context/EntityScopeContext";
import useFocusDoc from "../../../hooks/useFocusDoc";
import useIntentKey from "../../../hooks/useIntentKey";
import { usePagedList } from "../../../hooks/usePagedList";
import { teksBaku } from "../../../utils/decimalInput";
import { formatCurrency, formatDate, formatQty } from "../../../utils/formatters";
import RollKelompok from "./RollKelompok";
import RiwayatIsian from "./RiwayatIsian";
import TanyaSimpan from "./TanyaSimpan";
import { namaKelompok, uang } from "./kelompok";

const BANTUAN = "Harga pokok roll stok awal dan Barang Masuk Manual yang belum diisi. Roll dari pembelian, makloon, dan retur mendapat "
  + "harga pokok dari dokumennya sendiri, jadi tidak ada di sini.";
const MAKS = 200;   // sama dengan batas satu kiriman di server

const terisi = (h) => Number(h) > 0;


export default function StockCostView({ currentUser, focusDoc = null, onClearFocus }) {
  const { canWrite } = useEntityScope();
  const bolehIsi = can(currentUser?.permissions, "costing", "set");
  const [tab, setTab] = useState("isi");
  const [cari, setCari] = useState("");
  const [isian, setIsian] = useState({});       // id kelompok → { harga, k }: tetap ada waktu pindah halaman
  const [lihat, setLihat] = useState(null);
  const [tanya, setTanya] = useState(false);    // jendela "Simpan harga pokok?"
  const [ok, setOk] = useState("");
  const [err, setErr] = useState("");
  useFocusDoc(focusDoc, "pengisian_harga_pokok", () => setTab("riwayat"), onClearFocus);   // tautan dari jurnal dan Posting Gagal
  const niat = useIntentKey("hpk");
  const paged = usePagedList("/finance/harga-pokok", { pageSize: 25, search: cari, enabled: canWrite });
  const info = paged.raw || {};
  const siap = useMemo(() => Object.values(isian).filter((x) => terisi(x.harga)), [isian]);
  const ubah = (k, harga) => setIsian((x) => ({ ...x, [k.id]: { harga, k } }));
  const bisaUsulan = paged.items.filter((k) => k.usulan?.harga > 0 && !terisi(isian[k.id]?.harga));

  /** Dipanggil jendela `TanyaSimpan`: gagal → galatnya tampil di sana dan jendelanya tetap terbuka. */
  async function simpan() {
    setErr(""); setOk("");
    const body = { dilihat_pada: info.dilihat_pada || "",
      kelompok: siap.map(({ harga, k }) => ({ product_ids: k.product_ids, satuan: k.satuan, ...(k.mutu ? { mutu: k.mutu } : {}), nama: namaKelompok(k), harga: Number(harga) })) };
    const { data } = await niat.send(body, (kunci) => axios.post(`${API}/finance/harga-pokok`, body, { headers: { "Idempotency-Key": kunci } }));
    setTanya(false);
    setIsian({});
    setOk(`Harga pokok ${formatQty(data.roll)} roll tersimpan, nilainya ${formatCurrency(data.nilai)}.`);
    const lewat = (data.dilewati || []).map((d) => `${d.nama}: ${d.sebab}`);
    const gagal = (data.dokumen || []).filter((d) => d.galat).map((d) => `${d.nama}: jurnalnya belum terbit, ulangi di Tutup Buku, Posting Gagal.`);
    if (lewat.length || gagal.length) setErr([...lewat, ...gagal].join(" "));
    if (paged.page > 1) paged.setPage(1); else paged.refresh();   // yang tersimpan hilang dari daftar: halaman terakhir bisa sudah tidak ada
  }

  if (!canWrite) {
    return <EntityRequiredNotice what="harga pokok stok" testId="stock-cost-entity-required"
      reason="Harga pokok diisi per PT. Pilihan Anda mengganti PT di kepala aplikasi." />;
  }
  return (
    <div data-testid="stock-cost-view">
      <PageHeader title="Harga Pokok Stok" testId="stock-cost-header" help={BANTUAN} />
      <PageTabs testId="stock-cost-tabs" value={tab} onChange={setTab} tabs={[
        { key: "isi", label: "Belum diisi", count: info.roll_total || 0 }, { key: "riwayat", label: "Riwayat isian" }]} />
      <OkNotice message={ok} onDismiss={() => setOk("")} testId="stock-cost-ok" />
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="stock-cost-error" />
      {tab === "riwayat" ? <RiwayatIsian bolehBatal={bolehIsi} onBerubah={paged.refresh} /> : (
        <>
          <ListToolbar testId="stock-cost-toolbar" count={`${formatQty(paged.total)} barang, ${formatQty(info.roll_total || 0)} roll`}
            actions={bolehIsi && (<>
              <Button icon={Sparkles} disabled={!bisaUsulan.length} testId="stock-cost-usulan-semua"
                onClick={() => setIsian((x) => ({ ...x, ...Object.fromEntries(bisaUsulan.map((k) => [k.id, { harga: teksBaku(k.usulan.harga), k }])) }))}>
                Pakai usulan di halaman ini</Button>
              <Button jenis="utama" icon={Check} disabled={!siap.length} testId="stock-cost-simpan"
                onClick={() => (siap.length > MAKS ? setErr(`Paling banyak ${MAKS} barang sekali simpan. Kosongkan sebagian, simpan, lalu lanjutkan sisanya.`) : setTanya(true))}>
                {siap.length ? `Simpan ${siap.length} harga` : "Simpan harga"}</Button>
            </>)}>
            <SearchInput value={cari} onChange={setCari} placeholder="Cari barang atau nomor roll" testId="stock-cost-cari" />
          </ListToolbar>
          <ResponsiveTable testId="stock-cost-table" rows={paged.items} loading={paged.loading && !paged.items.length} error={paged.error}
            onRetry={paged.refresh} what="barang tanpa harga pokok" filtered={Boolean(cari)} onReset={() => setCari("")} rowTestId={(k) => `stock-cost-row-${k.id}`}
            onRowClick={setLihat} activeKey={lihat?.id}
            empty={cari ? undefined : <EmptyState testId="stock-cost-empty" title="Semua roll sudah punya harga pokok."
              text="Roll stok awal atau Barang Masuk Manual yang dicatat tanpa harga akan muncul di sini." />}
            columns={[
              { key: "nama", header: "Barang", mobile: "title", lebar: 300, value: namaKelompok, tetap: true,
                render: (k) => <b className="text-kn-action">{namaKelompok(k)}</b> },
              { key: "roll", header: "Roll", align: "right", priority: 2, tetap: true, render: (k) => formatQty(k.roll) },
              { key: "panjang", header: "Sisa", align: "right", priority: 0, tetap: true, render: (k) => `${formatQty(k.panjang)} ${k.satuan}` },
              { key: "keluar", header: "Sudah keluar", align: "right", priority: 4, render: (k) => (k.keluar > 0 ? `${formatQty(k.keluar)} ${k.satuan}` : "—") },
              { key: "asal", header: "Asal", priority: 5, render: (k) => k.asal.join(", ") },
              { key: "usulan", header: "Usulan", priority: 1, className: "rt-utuh",
                render: (k) => (k.usulan?.harga > 0 ? (
                  <>{uang(k.usulan.harga)}<span className="block text-fs-12 text-kn-text-2">{[k.usulan.asal, k.usulan.tanggal && formatDate(k.usulan.tanggal)].filter(Boolean).join(", ")}</span></>
                ) : k.mutu === "BS" ? "Barang BS, isi sendiri" : "Belum ada") },
              ...(bolehIsi ? [{ key: "harga", header: "Harga pokok per satuan", mobile: "field", mobileWrap: true, priority: 0, tetap: true, className: "rt-utuh",
                render: (k) => (
                  <div className="w-[170px] max-sm:w-full" onClick={(e) => e.stopPropagation()} role="presentation">
                    <MoneyInput ribuan showPreview={false} value={isian[k.id]?.harga ?? ""} onChange={(v) => ubah(k, v)}
                      aria-label={`Harga pokok ${namaKelompok(k)} per ${k.satuan}`} placeholder={k.usulan?.harga > 0 ? "" : "Rp per satuan"}
                      testId={`stock-cost-input-${k.id}`} />
                  </div>) },
              { key: "nilai", header: "Nilai", align: "right", mobile: "amount",
                render: (k) => (
                  <>{terisi(isian[k.id]?.harga) ? formatCurrency(k.panjang * Number(isian[k.id].harga) + (k.ongkos || 0)) : "—"}
                    {k.ongkos > 0 && <span className="ml-auto block max-w-[130px] whitespace-normal text-fs-12 font-normal text-kn-text-2" data-testid={`stock-cost-ongkos-${k.id}`}>termasuk ongkos perbaikan {formatCurrency(k.ongkos)}</span>}</>) }] : []),
            ]}
            actions={bolehIsi ? (k) => (
              <Button kecil disabled={!(k.usulan?.harga > 0)} testId={`stock-cost-usulan-${k.id}`} onClick={() => ubah(k, teksBaku(k.usulan.harga))}>
                Pakai usulan</Button>) : undefined}
            footer={<PaginationBar {...propHalaman(paged)} pageSizeOptions={[25, 50, 100]} testId="stock-cost-pager" label="barang"
              catatan={siap.length ? `${siap.length} harga siap disimpan` : ""}
              exportConfig={{ rows: paged.items, fetchAll: paged.fetchAll, filename: "harga-pokok-belum-diisi", columns: [
                { header: "Barang", get: namaKelompok }, { key: "roll", header: "Roll", type: "num" }, { key: "panjang", header: "Sisa", type: "num" },
                { key: "satuan", header: "Satuan" }, { key: "keluar", header: "Sudah keluar", type: "num" },
                { header: "Asal", get: (k) => k.asal.join(", ") }, { header: "Usulan harga", type: "num", get: (k) => k.usulan?.harga || "" },
                { header: "Asal usulan", get: (k) => k.usulan?.asal || "" }] }} exportSpec={{ tabel: true }} />} />
          <TanyaSimpan open={tanya} pilihan={siap} dijurnal={info.dijurnal} onSimpan={simpan} onClose={() => setTanya(false)} />
          <RollKelompok kelompok={lihat} onClose={() => setLihat(null)} />
        </>
      )}
    </div>
  );
}
