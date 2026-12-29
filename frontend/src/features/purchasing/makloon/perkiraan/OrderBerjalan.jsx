/**
 * Order makloon yang sedang berjalan (T-37): bahan yang sudah dikirim, perkiraan hasilnya, yang sudah kembali, dan sisanya atau selisihnya. Angkanya dari
 * langkah order itu sendiri (perkiraan memakai Aturan Hasil saat ordernya dibuat). Kartu angka = saringan.
 */
import { useMemo, useState } from "react";
import EntityBadge from "../../../../components/EntityBadge";
import ListToolbar from "../../../../components/ListToolbar";
import MetricRow from "../../../../components/MetricRow";
import PaginationBar from "../../../../components/PaginationBar";
import ResponsiveTable from "../../../../components/ResponsiveTable";
import SearchInput from "../../../../components/SearchInput";
import usePagedList from "../../../../hooks/usePagedList";
import { formatDate, formatPct, formatQty } from "../../../../utils/formatters";
import DocLink from "../../../documents/preview/DocLink";

const kecil = "block text-fs-12 font-normal text-kn-text-2";
export const useOrderBerjalan = ({ entityId, aktif }) => {
  const [saring, setSaring] = useState("");
  const [cari, setCari] = useState("");
  const params = useMemo(() => ({ ...(saring ? { saring } : {}), ...(entityId && entityId !== "all" ? { entity_id: entityId } : {}) }), [saring, entityId]);
  const daftar = usePagedList("/makloon-perkiraan/berjalan", { pageSize: 20, params, search: cari, enabled: aktif });
  return { daftar, saring, setSaring, cari, setCari };
};

export function AngkaOrder({ o }) {
  const j = o.daftar.raw?.jumlah;
  const kartu = [
    { k: "", label: "Order berjalan", value: j?.semua, hint: "bahannya sudah dikirim" },
    { k: "di_mitra", label: "Masih di mitra", value: j?.di_mitra, hint: "hasilnya ditunggu" },
    { k: "lewat", label: "Lewat tenggat", value: j?.lewat, tone: "var(--kn-danger-text)" },
    { k: "kurang", label: "Hasilnya kurang", value: j?.kurang, hint: "di luar toleransi", tone: "var(--kn-warning-text)" },
  ];
  return <MetricRow testId="estimate-angka" items={kartu.map(({ k, ...x }) => ({ ...x, value: x.value ?? "…", active: o.saring === k, onClick: () => o.setSaring(o.saring === k ? "" : k), testId: `estimate-angka-${k || "semua"}` }))} />;
}

/** Yang sudah kembali; di bawahnya yang masih ditunggu, atau selisihnya dari perkiraan. Satu kolom, supaya nama barangnya tidak terjepit di laptop. */
function Kembali({ r }) {
  const s = Number(r.selisih) || 0, u = r.satuan_hasil;
  const ditunggu = r.keadaan === "di_mitra", kurang = r.keadaan === "kurang";
  return (
    <>
      <b>{formatQty(r.kembali)} {u}</b>
      {ditunggu ? (
        <>
          <span className={kecil}>sisa <b className="text-kn-text">{formatQty(r.sisa)} {u}</b></span>
          <span className={`${kecil} ${r.lewat ? "!text-kn-danger-text" : ""}`}>{[r.lewat ? "lewat tenggat" : "ditunggu", r.umur_hari != null && `${r.umur_hari} hari di mitra`].filter(Boolean).join(", ")}</span>
        </>
      ) : (
        <span className={`${kecil} ${kurang ? "!font-semibold !text-kn-warning-text" : ""}`}>
          {Math.abs(s) < 0.005 ? "sesuai perkiraan" : `${s < 0 ? "kurang" : "lebih"} ${formatQty(Math.abs(s))} ${u}${r.selisih_pct != null ? ` (${formatPct(Math.abs(r.selisih_pct))})` : ""}`}
        </span>)}
      {!ditunggu && r.berikut && <span className={kecil}>berikutnya {r.berikut}</span>}
    </>
  );
}

export default function OrderBerjalan({ o, perms, semuaPt }) {
  const { daftar, saring, setSaring, cari, setCari } = o;
  const satuan = (n, s) => `${formatQty(n)} ${s}`;
  return (
    <div className="min-w-0" data-testid="estimate-order">
      <ListToolbar testId="estimate-order-bilah" judul="Order makloon yang sedang berjalan">
        <SearchInput value={cari} onChange={setCari} placeholder="Cari order, mitra, atau barang" testId="estimate-order-cari" />
      </ListToolbar>
      <ResponsiveTable testId="estimate-order-tabel" rows={daftar.items} rowKey="mko_id" rowTestId={(r) => `estimate-order-${r.mko_id}`} what="order makloon"
        loading={daftar.loading && !daftar.items.length} error={daftar.error || null} onRetry={daftar.refresh} filtered={Boolean(saring || cari)} onReset={() => { setSaring(""); setCari(""); }}
        empty="Belum ada bahan di mitra makloon. Order yang bahannya sudah dikirim tampil di sini beserta perkiraan hasilnya."
        columns={[
          { key: "order", header: "Order dan mitra", mobile: "subtitle", wrap: true, lebar: 190, tetap: true, render: (r) => (
            <>
              <DocLink docType="makloon_order" docId={r.mko_id} number={r.mko_number} entityId={r.entity_id} perms={perms} />{semuaPt && <EntityBadge entityId={r.entity_id} />}
              <span className={kecil}>{r.mitra || "Mitra belum diisi"}</span>
              <span className={kecil} title={r.tahap}>{String(r.tahap || "").split(" — ")[0]}{r.jumlah_langkah > 1 ? `, langkah ${r.seq} dari ${r.jumlah_langkah}` : ""}</span>
            </>) },
          { key: "hasil", header: "Hasilnya", mobile: "title", wrap: true, lebar: 260, tetap: true, className: "rt-nama", render: (r) => (
            <><b>{r.hasil}</b><span className={kecil}>dari {r.bahan}</span>{r.jumlah_langkah > 1 && r.akhir !== r.hasil && <span className={kecil}>nanti jadi {r.akhir}</span>}</>) },
          { key: "dikirim", header: "Bahan dikirim", align: "right", render: (r) => satuan(r.dikirim, r.satuan_bahan) },
          { key: "perkiraan", header: "Perkiraan hasil", align: "right", mobile: "amount", tetap: true, render: (r) => (
            <><b>{satuan(r.perkiraan, r.satuan_hasil)}</b>{r.eta && r.keadaan === "di_mitra" && <span className={kecil}>tiba {formatDate(r.eta)}</span>}</>) },
          { key: "kembali", header: "Kembali dan sisanya", align: "right", mobileWrap: true, tetap: true, render: (r) => <Kembali r={r} /> },
        ]}
        footer={daftar.total > daftar.pageSize && (
          <PaginationBar testId="estimate-order-pager" label="order" page={daftar.page} pageSize={daftar.pageSize} total={daftar.total} hasMore={daftar.hasMore} loading={daftar.loading}
            onPrev={daftar.prev} onNext={daftar.next} exportSpec={{ tabel: true }} exportConfig={{ filename: "order-makloon-berjalan", rows: daftar.items, fetchAll: daftar.fetchAll, columns: [
              { header: "Order", key: "mko_number" }, { header: "Mitra", key: "mitra" }, { header: "Proses", key: "tahap" }, { header: "Hasil", key: "hasil" }, { header: "Bahan", key: "bahan" },
              { header: "Bahan dikirim", key: "dikirim", type: "num" }, { header: "Satuan bahan", key: "satuan_bahan" }, { header: "Perkiraan hasil", key: "perkiraan", type: "num" },
              { header: "Sudah kembali", key: "kembali", type: "num" }, { header: "Sisa", key: "sisa", type: "num" }, { header: "Selisih", key: "selisih", type: "num" }, { header: "Satuan hasil", key: "satuan_hasil" }] }} />)} />
    </div>
  );
}
