/**
 * AkanDatang — Barang Masuk › Akan datang (G3-A): barang yang dipesan ke pemasok dan belum tiba di gudang, dari semua PT, yang
 * paling dekat di atas. Saringan tanggal datang, pemasok, gudang, dan kata cari dikerjakan server (sama dengan HP gudang).
 *
 * `onTerima(task)` = buka alur terima yang dipakai PT barang itu (kedatangan baru atau pindai per PO); tidak diisi bila akun
 * tidak boleh menerima barang.
 */
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import DocNumber, { docEntityId } from "../../../components/DocNumber";
import EntityBadge from "../../../components/EntityBadge";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { ListToolbar, SearchInput } from "../../../components/ListPageParts";
import { formatDate, formatQty } from "../../../utils/formatters";
import ListLimitNote, { metaFromHeaders } from "../ListLimitNote";
import { OpsCount } from "../OpsListParts";
import SaringanKerja, { useSaringanKerja } from "../SaringanKerja";

const LEMBAR = 50;

export default function AkanDatang({ onTerima, testId = "akan-datang" }) {
  const kerja = useSaringanKerja("masuk");
  const [cari, setCari] = useState("");
  const [rows, setRows] = useState(null);
  const [meta, setMeta] = useState(null);
  const [galat, setGalat] = useState(null);
  const [sibuk, setSibuk] = useState(false);

  const ambil = useCallback(async (skip = 0) => {
    const r = await axios.get(`${API}/inbound/tasks`, {
      params: { terbuka: 1, urut: "tanggal", limit: LEMBAR, skip, ...kerja.param, ...(cari.trim() ? { cari: cari.trim() } : {}) } });
    return { isi: Array.isArray(r.data) ? r.data : [], r };
  }, [kerja.param, cari]);

  const muat = useCallback(() => {
    let hidup = true;
    setRows(null);
    ambil().then(({ isi, r }) => { if (hidup) { setRows(isi); setMeta(metaFromHeaders(r, isi.length, 0)); setGalat(null); } })
      .catch((e) => { if (hidup) { setGalat(e); setRows([]); } });
    return () => { hidup = false; };
  }, [ambil]);
  useEffect(() => { const jeda = setTimeout(muat, cari ? 250 : 0); return () => clearTimeout(jeda); }, [muat]);

  const lagi = async () => {
    setSibuk(true);
    try {
      const { isi, r } = await ambil((rows || []).length);
      const semua = [...(rows || []), ...isi];
      setRows(semua); setMeta(metaFromHeaders(r, semua.length, 0));
    } catch (e) { setGalat(e); } finally { setSibuk(false); }
  };

  const disaring = kerja.aktif || Boolean(cari.trim());
  return (
    <div className="grid gap-2" data-testid={testId}>
      <ListToolbar testId={`${testId}-bar`}>
        <SearchInput value={cari} onChange={setCari} placeholder="Nomor PO, pemasok, barang" testId={`${testId}-cari`}
          className="min-w-[220px] flex-1 sm:max-w-[320px]" />
        <SaringanKerja kerja={kerja} testId={`${testId}-saring`} />
        <OpsCount testId={`${testId}-jumlah`}>{rows ? `${meta?.total ?? rows.length} barang` : "Memuat…"}</OpsCount>
      </ListToolbar>
      <ResponsiveTable testId={`${testId}-tabel`} rows={rows || []} rowKey="id" loading={rows === null} error={galat} onRetry={muat}
        what="barang yang akan datang" filtered={disaring} onReset={() => { kerja.kosongkan(); setCari(""); }}
        empty="Tidak ada barang yang sedang ditunggu di gudang Anda."
        columns={[
          { key: "tanggal_datang", header: "Tanggal datang", mobile: "badge", render: (t) => (
            <span className="inline-flex flex-wrap items-center gap-1.5">
              {t.tanggal_datang ? formatDate(t.tanggal_datang) : "Belum ada tanggal"}
              {t.terlambat && <StatusBadge tone="danger" icon="clock" testId={`${testId}-terlambat-${t.id}`}>Terlambat</StatusBadge>}
            </span>) },
          { key: "product_name", header: "Barang", mobile: "title", render: (t) => (
            <span><span className="font-semibold">{t.product_name || t.sku}</span>{t.sku && t.product_name && <span className="block text-fs-12 text-kn-text-2">{t.sku}</span>}</span>) },
          { key: "supplier_name", header: "Pemasok", mobile: "subtitle" },
          { key: "sisa", header: "Belum diterima", align: "right", mobile: "amount",
            render: (t) => `${formatQty(Math.max(0, Number(t.expected_qty || t.quantity || 0) - Number(t.received_qty || 0)))} ${t.unit || ""}` },
          { key: "po_number", header: "Nomor PO", render: (t) => (
            <span className="inline-flex flex-wrap items-center gap-1.5"><DocNumber number={t.po_number} entityId={docEntityId(t)} className="font-mono" />
              <EntityBadge entityId={t.work_entity_id || t.entity_id} /></span>) },
          { key: "warehouse_name", header: "Gudang" },
        ]}
        actions={onTerima ? (t) => <Button kecil testId={`${testId}-terima-${t.id}`} onClick={() => onTerima(t)}>Terima</Button> : undefined}
        footer={<ListLimitNote meta={meta} noun="barang" onMore={lagi} loading={sibuk} testId={`${testId}-batas`} />} />
    </div>
  );
}
