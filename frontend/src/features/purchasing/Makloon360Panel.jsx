/**
 * Makloon360Panel — jendela rincian mitra makloon: profil, barang kita di sana, hutang jasa, resep, order, tagihan, dokumen,
 * skor, dan uang mukanya.
 */
import { useEffect, useState } from "react";
import { BarChart3, ClipboardList, FileText, Receipt, Truck } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import useProcessTypes from "../../hooks/useProcessTypes";
import { apiErrorText } from "../../utils/apiError";
import { docStatusLabel } from "../../utils/docStatus";
import { formatCurrency, formatDate, formatPct, formatQty } from "../../utils/formatters";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import FilterChips from "../../components/FilterChips";
import LinkCard from "../../components/LinkCard";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import RecordDetailModal from "../documents/RecordDetailModal";
import SupplierPrepaymentsPanel from "../finance/ap/SupplierPrepaymentsPanel";   // G5-B (O9-3) — uang muka mitra makloon
import { fetchWip } from "./makloon/makloonApi";
import { Bagian, DaftarNilai } from "./daftarBagian";
import { labelPkp } from "./statusPkp";

const TABS = [
  { key: "orders", label: "Order makloon" }, { key: "bills", label: "Tagihan jasa" }, { key: "recipes", label: "Resep" },
  { key: "documents", label: "Dokumen" }, { key: "scorecard", label: "Skor mitra" },   // UAT 24 Okt — G4-28 (K-13)
  { key: "uang_muka", label: "Uang muka" },
];
const fmtDate = (s) => (s ? formatDate(s) : "—");
const pct = (v) => (v == null ? "—" : formatPct(Number(v) * 100));   // P-06 — koma desimal id-ID
const money = (v) => formatCurrency(Number(v || 0));
const STATUS_TONE = { completed: "success", posted: "success", paid: "success", in_process: "info", in_progress: "info", processing: "info", pending: "warning", draft: "muted", cancelled: "danger", rejected: "danger" };
const tone = (s) => STATUS_TONE[(s || "").toLowerCase()] || "muted";

const DASAR = [
  { key: "nomor", header: "Nomor", mobile: "title", render: (x) => <span className="font-semibold text-kn-action">{x.mko_number || x.bill_number || x.number || x.id}</span> },
  { key: "tanggal", header: "Tanggal", mobile: "subtitle", render: (x) => fmtDate(x.bill_date || x.date || x.created_at) },
];
const KOLOM = {
  orders: [...DASAR, { key: "langkah", header: "Langkah", align: "right", render: (o) => `${(o.steps || []).length} langkah` },
    { key: "status", header: "Status", mobile: "badge", render: (o) => <StatusBadge domain="makloon_order" status={o.status} /> }],
  bills: [...DASAR, { key: "nilai", header: "Nilai", align: "right", mobile: "amount", render: (b) => money(b.grand_total) },
    { key: "sisa", header: "Belum dibayar", align: "right", render: (b) => money(b.outstanding) },
    { key: "status", header: "Status", mobile: "badge", render: (b) => <StatusBadge status={b.status} label={docStatusLabel(b.status)} /> }],
  documents: [...DASAR, { key: "label", header: "Jenis" }, { key: "nilai", header: "Nilai", align: "right", mobile: "amount", render: (d) => money(d.amount) },
    { key: "status", header: "Status", mobile: "badge", render: (d) => docStatusLabel(d.status) }],
};
const KOSONG = { orders: "Belum ada order makloon.", bills: "Belum ada tagihan jasa.", documents: "Belum ada dokumen.", recipes: "Belum ada resep yang memakai mitra ini." };

export default function Makloon360Panel({ makloonId, reloadKey = 0, currentUser, onBack, onEdit }) {
  const { labelOf: processLabel } = useProcessTypes();   // FASE T (4a)
  const [data, setData] = useState(null);
  const [galat, setGalat] = useState("");
  const [tab, setTab] = useState("orders");
  const [record, setRecord] = useState(null);

  // G4-16 — `reloadKey` naik setelah profil diubah dari rincian → data dimuat ulang tanpa menutup jendelanya.
  useEffect(() => { load(); }, [makloonId, reloadKey]); // eslint-disable-line react-hooks/exhaustive-deps
  async function load() {
    try { const r = await axios.get(`${API}/makloons/${makloonId}`); setData(r.data); setGalat(""); }
    catch (e) { setGalat(apiErrorText(e, "Rincian mitra tidak bisa dimuat.")); }
  }
  const sc = data?.scorecard?.metrics || {};
  const fin = data?.finance || {};
  const entityId = data?.entity_id;
  const isi = { orders: data?.orders || [], bills: data?.service_bills || [], recipes: data?.recipes || [], documents: data?.documents || [] };

  function openOrder(o) {
    setRecord({
      icon: <ClipboardList size={17} className="text-kn-action" />, title: o.mko_number || o.id, code: o.mko_number,
      statusText: docStatusLabel(o.status), statusTone: tone(o.status),
      docType: "makloon_spk", sourceId: o.id, number: o.mko_number, entityId, esignable: true,
      meta: [
        { label: "Tanggal", value: fmtDate(o.created_at) },
        { label: "Status", value: docStatusLabel(o.status) },
        { label: "Jumlah langkah", value: (o.steps || []).length },
      ],
      items: o.steps || [],
      itemColumns: [
        { label: "Proses", render: (s) => processLabel(s.process_type) },
        { label: "Bahan", align: "right", render: (s) => formatQty(s.input_qty) },
        { label: "Perkiraan hasil", align: "right", render: (s) => formatQty(s.expected_output_qty) },
        { label: "Ongkos", align: "right", render: (s) => money(s.tariff) },
        { label: "Status", render: (s) => docStatusLabel(s.status) || "—" },
      ],
    });
  }
  function openBill(b) {
    setRecord({
      icon: <Receipt size={17} className="text-kn-action" />, title: b.bill_number || b.id, code: b.bill_number,
      statusText: docStatusLabel(b.status), statusTone: tone(b.status),
      docType: "vendor_bill", sourceId: b.id, number: b.bill_number, entityId, esignable: true,
      meta: [
        { label: "Tanggal", value: fmtDate(b.created_at || b.bill_date) },
        { label: "Status", value: docStatusLabel(b.status) },
        { label: "Jatuh tempo", value: fmtDate(b.due_date) },
        { label: "Tarif", value: money(b.tariff) },
        { label: "Total", value: money(b.grand_total), tone: "text-kn-action" },
        { label: "Belum dibayar", value: money(b.outstanding), tone: Number(b.outstanding) > 0 ? "text-kn-danger-text" : "" },
      ],
      totals: [
        { label: "Sebelum PPN", value: money(b.net_amount) },
        ...(b.ppn_amount ? [{ label: "PPN", value: money(b.ppn_amount) }] : []),
        { label: "Total", value: money(b.grand_total), bold: true, tone: "text-kn-action" },
      ],
      note: "Tagihan jasa makloon.",
    });
  }
  function openDoc(d) {
    setRecord({
      icon: <FileText size={17} className="text-kn-action" />, title: d.number, code: d.number,
      statusText: docStatusLabel(d.status), statusTone: tone(d.status),
      docType: d.doc_type, sourceId: d.source_id, number: d.number, entityId, label: d.label,
      esignable: ["makloon_spk", "vendor_bill"].includes(d.doc_type),
      meta: [
        { label: "Jenis", value: d.label }, { label: "Tanggal", value: fmtDate(d.date) },
        { label: "Status", value: docStatusLabel(d.status) }, { label: "Nilai", value: money(d.amount), tone: "text-kn-action" },
      ],
    });
  }

  const buka = { orders: openOrder, bills: openBill, documents: openDoc }[tab];
  const kolomResep = [
    { key: "name", header: "Resep", mobile: "title", lebar: 320, render: (r) => <b>{r.name}</b> },
    { key: "process_type", header: "Proses", mobile: "subtitle", render: (r) => processLabel(r.process_type) },
    { key: "yield_factor", header: "Hasil per satuan bahan", align: "right", mobile: "amount", render: (r) => formatQty(r.yield_factor) },
  ];

  return (
    <DetailPopup open onClose={onBack} testId="makloon-360-panel" maxWidth="max-w-5xl" title={<span data-testid="makloon-360-name">{data?.name || "Mitra makloon"}</span>}
      subtitle={data ? [data.code, (data.process_types || []).map(processLabel).join(", ")].filter(Boolean).join(" · ") : ""}
      badges={data && <StatusBadge domain="mitra" status={data.status} />}
      actions={data && onEdit && <Button testId="makloon-360-edit" onClick={() => onEdit(data)}>Ubah</Button>}>
      <ErrorNotice message={galat} onRetry={load} testId="makloon-360-error" />
      {!data && !galat && <p className="py-10 text-center text-fs-14 text-kn-text-2" data-testid="makloon-360-loading">Memuat…</p>}
      {data && (
        <div className="space-y-4">
          <MitraWip makloonId={makloonId} makloonName={data.name} perms={currentUser?.permissions} />
          <DaftarNilai isi={[
            ["Hutang jasa", money(fin.service_ap_outstanding), "makloon-360-ap"],
            ["Lewat jatuh tempo", <span key="l" className={Number(fin.overdue_amount) > 0 ? "text-kn-danger-text" : ""}>{money(fin.overdue_amount)}{fin.overdue_days ? `, ${fin.overdue_days} hari` : ""}</span>, "makloon-360-overdue"],
            ["Total tagihan jasa", money(fin.service_bill_total)], ["Order yang masih berjalan", `${fin.open_order_count || 0} order`],
            ["Kapasitas per bulan", data.capacity_per_month ? `${formatQty(data.capacity_per_month)} ${data.capacity_unit || ""}` : ""],
            ["Ongkos biasanya", data.default_tariff ? `${money(data.default_tariff)} per ${{ input: "satuan bahan", roll: "roll" }[data.tariff_unit] || "satuan hasil"}` : ""],
            ["Lama kerja", data.lead_time_days ? `${data.lead_time_days} hari` : ""], ["Kontak", [data.pic_name, data.phone].filter(Boolean).join(", ")],
            ["Email", data.email], ["Alamat", [data.address, data.city].filter(Boolean).join(", ")], ["NPWP", [data.npwp, labelPkp(data.status_pkp)].filter(Boolean).join(" · ")],
            (data.notes || data.capacity_note) && ["Catatan", [data.notes, data.capacity_note].filter(Boolean).join(". ")],
          ]} />
          <FilterChips testId="makloon-360-tabs" ariaLabel="Bagian rincian mitra" value={tab} onChange={setTab} chipTestId={(k) => `makloon-360-tab-${k}`}
            options={TABS.map((t) => ({ ...t, count: isi[t.key]?.length }))} />
          {tab === "scorecard" ? (
            <div data-testid="makloon-360-scorecard">
              {/* Fase 3 · P5 — D-22: skor mitra satu layar (Kinerja Mitra Makloon); di sini tautan yang langsung membuka skor mitra ini. */}
              <LinkCard testId="makloon-360-score-link" icon={BarChart3} what="Skor mitra" where="Pesanan Pembelian › Kinerja Mitra Makloon" view="makloon-claim-recap"
                preset={{ partner: makloonId }} label="Lihat skor mitra ini"
                summary={data.scorecard?.has_data ? `Hasil nyata ${pct(sc.realized_yield)} dari ${sc.received_steps ?? 0} langkah yang sudah diterima` : "Belum ada hasil yang diterima"} />
            </div>
          ) : tab === "uang_muka" ? (
            <SupplierPrepaymentsPanel pihakJenis="makloon" pihakId={makloonId} pihakNama={data.name} currentUser={currentUser} testId="makloon-360-ump" />
          ) : (
            <ResponsiveTable testId={`makloon-360-list-${tab}`} rows={isi[tab]} rowKey={(x, i) => x.id || x.source_id || `r${i}`} columns={KOLOM[tab] || kolomResep}
              onRowClick={buka} empty={KOSONG[tab]} />
          )}
        </div>
      )}
      <RecordDetailModal open={!!record} onClose={() => setRecord(null)} currentUser={currentUser} onChanged={load} {...(record || {})} />
    </DetailPopup>
  );
}

/**
 * Tinjauan akhir G4 R-1 (permintaan pemilik 29 Nov: barang di mitra/pemasok bisa dilacak & dipantau) — "Barang kita di
 * mitra ini": ringkas agregat `mitra` server (`agregat_posisi`: sisa qty per satuan, roll, SPK, umur tertua, lewat tenggat)
 * dari pintu yang SAMA dengan layar Stok di Mitra (`GET /makloon-wip?makloon_id=…`, izin `makloon_order.view`, cakupan
 * PT & lini sesi). Nilai hanya bila server mengirimnya (izin lihat HPP; registri nominal jalur `/makloon-wip`). Tanpa
 * izin → bagian tidak tampil dan server tidak dipanggil. Tautan membuka Stok di Mitra tersaring mitra ini.
 */
function MitraWip({ makloonId, makloonName, perms }) {
  const boleh = can(perms, "makloon_order", "view");
  const [data, setData] = useState(null);
  const [gagal, setGagal] = useState("");
  useEffect(() => {
    if (!boleh) return undefined;
    let hidup = true;
    setData(null);
    setGagal("");
    fetchWip({ makloon_id: makloonId })
      .then((j) => { if (hidup) setData(j); })
      .catch((e) => { if (hidup) setGagal(e.response?.data?.detail || "Barang di mitra tidak bisa dimuat."); });
    return () => { hidup = false; };
  }, [boleh, makloonId]);
  if (!boleh) return null;
  const m = (data?.per_mitra || []).find((x) => x.makloon_id === makloonId);
  const sisa = (m?.sisa || []).map((x) => `${formatQty(x.qty)} ${x.unit || ""}`.trim()).join(" · ");
  return (
    <Bagian judul="Barang kita di mitra ini" testId="makloon-360-wip">
      {gagal ? <p className="text-fs-14 text-kn-danger-text" role="alert" data-testid="makloon-360-wip-error">{gagal}</p>
        : !data ? <p className="text-fs-14 text-kn-text-2" role="status">Memuat…</p>
        : !m ? <p className="text-fs-14 text-kn-text-2" data-testid="makloon-360-wip-empty">Tidak ada barang kita di mitra ini.</p>
        : (
          <DaftarNilai isi={[
            ["Sisa di mitra", `${sisa || "0"} (${m.sisa_roll || 0} roll · ${m.spk} SPK)`, "makloon-360-wip-sisa"],
            ["Paling lama di sana", m.umur_tertua == null ? "" : `${m.umur_tertua} hari`, "makloon-360-wip-umur"],
            ["Lewat tenggat", <span key="l" className={m.lewat > 0 ? "text-kn-danger-text" : ""}>{`${m.lewat || 0} langkah`}</span>, "makloon-360-wip-lewat"],
            data.nilai_terlihat && m.nilai_di_mitra != null && ["Nilai bahan dan jasa", formatCurrency(m.nilai_di_mitra), "makloon-360-wip-nilai"],
          ]} />)}
      <LinkCard testId="makloon-360-wip-link" icon={Truck} what="Rincian per SPK dan tenggat" where="Gudang › Stok & ATP › Stok di Mitra" view="makloon-wip"
        preset={{ mitra: makloonId, mitraNama: makloonName }} label="Lihat di Stok di Mitra" />
    </Bagian>
  );
}
