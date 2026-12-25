import { apiErrorText } from "../../utils/apiError";
import { useEffect, useMemo, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import { Printer, Hash, Copy, Ban, AlertTriangle, Eye, Send, Trash2 } from "lucide-react";
import { formatCurrency, formatDate, formatQty, formatDecimal } from "../../utils/formatters";
import { docDpp, usesDppNilaiLain, dppFactorText, taxRuleRows } from "../../utils/taxBreakdown";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import KNSelect from "../../components/KNSelect";
import ErrorNotice from "../../components/ErrorNotice";
import DocumentActionsBar from "../documents/DocumentActionsBar";
import EmptyState from "../../components/EmptyState";
import FormModal from "../../components/FormModal";
import FilterSelect from "../../components/FilterSelect";   // pola UI 16 Nov — saringan dropdown (dulu FilterChips)
import ListToolbar from "../../components/ListToolbar";
import PaginationBar, { propHalaman } from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import { angkaRp } from "./ReportTable";
import RowMenu from "../../components/RowMenu";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { PageHeader } from "../../components/ListPageParts";
import useIntentKey from "../../hooks/useIntentKey";
import { usePagedList } from "../../hooks/usePagedList";
import { moneyPatch, moneyPost } from "../../utils/moneyRequest";
import useFocusDoc from "../../hooks/useFocusDoc";
import FocusNotice from "../../components/FocusNotice";
import { useAppNav } from "../../context/AppNavContext";
import { ROW_TARGET } from "../sales_admin/workDeskApi";
import DocLink from "../documents/preview/DocLink";   // Meja gelombang 2 — nomor pesanan membuka rincian barang
import TaxIssueDialog from "./TaxIssueDialog";

/**
 * Faktur Pajak Jual (Sub-fase 1.9 — tax_invoices / fkt_).
 * List + kelola Faktur Pajak: isi NSFP resmi, terbitkan PENGGANTI, BATALKAN, cetak dokumen.
 * Penerbitan awal dilakukan dari Order detail (manual, opsional). Respons BE = bare object/array.
 *
 * Fase 4 · R2 — L-03: pop-up NSFP/Pengganti/Batal (`div fixed inset-0`) → `FormModal` baku, galat di dalam pop-up
 * (`fkt-modal-error`); L-01: saringan status (tab) → `FilterChips` (testid `fkt-filter-*` tetap).
 *
 * TX-T1 — pilihan kode transaksi = daftar kode PT faktur (`tax.kode_transaksi_diizinkan`, dibaca dari
 * `GET /settings/effective?entity_id=`); tombol Rincian menampilkan "Aturan pajak saat terbit" (potret `tax_snapshot`)
 * dan data pajak pembeli; lencana "Data pajak belum lengkap" bila `data_incomplete` terisi. Status = ikon + teks + warna.
 *
 * TX-T2 (TX-05, K-32) — status Draf/Diganti + sakelar jenis Faktur · Dokumen retur; kolom "Sumber" (pesanan, surat
 * jalan, nota kredit — bisa dibuka, L8); baris draf: Terbitkan (pop-up tanggal faktur, kode transaksi, NSFP boleh
 * menyusul; konfirmasi menyebut PT dan PPN) dan Buang draf (alasan wajib); lencana data pajak belum lengkap membuka
 * kartu pelanggan.
 *
 * G7-L5 — satu baris teks per faktur; klik baris = jendela rincian (barang, aturan pajak, pembeli, dokumen). Sembilan ikon per
 * baris jadi satu tombol + menu (`RowMenu`). Halaman, pencarian, dan jumlah per status dari server. Pencocokan PPN keluaran
 * (`TaxOutputRecon`) punya tab sendiri di hub Pajak.
 *
 * G6-B — faktur terbit yang harga pesanannya dikoreksi sesudahnya bertanda "Perlu diganti" (`perlu_diganti` dari server) beserta
 * selisih PPN-nya: di samping status, di pilihan saringan, dan di rincian. Tombol barisnya langsung Terbitkan pengganti.
 */
const FILTERS = [
  { id: "all", label: "Semua status" },
  { id: "draf", label: "Draf" },
  { id: "perlu_diganti", label: "Perlu diganti" },
  { id: "normal", label: "Normal" },
  { id: "pengganti", label: "Pengganti" },
  { id: "diganti", label: "Diganti" },
  { id: "batal", label: "Batal" },
];
const KINDS = [
  { key: "faktur", label: "Faktur" },
  { key: "retur", label: "Dokumen retur" },
];
const isRetur = (f) => f.doc_kind === "retur";

const KURANG_LABEL = { identitas_pajak: "Identitas pajak (NPWP/NIK) belum diisi", alamat_pajak: "Alamat pajak belum diisi" };
const ID_LABEL = { npwp: "NPWP", nik: "NIK" };

const StatusFaktur = ({ status }) => <StatusBadge domain="tax_invoice" status={status} testId="fkt-status" />;

/** G6-B — selisih PPN bertanda antara nilai pesanan sekarang dan faktur yang sudah terbit. */
const selisihPpn = (t) => `PPN ${Number(t.selisih_ppn) > 0 ? "kurang" : "lebih"} ${formatCurrency(Math.abs(Number(t.selisih_ppn) || 0))}`;

/** Status di daftar: "Perlu diganti" menggantikan Normal/Pengganti selama nilainya belum sama. P2-C — nota asalnya sudah batal
 *  (`perlu_diganti.batal`): "Perlu dibatalkan". */
function StatusBaris({ fkt }) {
  const t = fkt.perlu_diganti;
  if (!t) return <StatusFaktur status={fkt.status} />;
  if (t.batal) return <StatusBadge tone="warning" label="Perlu dibatalkan" testId="fkt-status" title={`${t.batal} sudah dibatalkan. Batalkan juga di Coretax.`} />;
  return (
    <span className="inline-flex flex-col items-start gap-0.5" data-testid={`fkt-ganti-${fkt.id}`}>
      <StatusBadge tone="warning" label="Perlu diganti" testId="fkt-status" title={`Seharusnya PPN ${formatCurrency(t.ppn_seharusnya)}`} />
      <span className="whitespace-nowrap text-fs-12 text-kn-warning-text">{selisihPpn(t)}</span>
    </span>
  );
}

/** Data pajak pembeli belum lengkap — teks oranye di samping nama; membuka kartu pelanggan (lengkapi di sana). */
function DataKurang({ fkt, onOpen, ringkas = false }) {
  if (!(fkt.data_incomplete || []).length) return null;
  const teks = `Data pajak belum lengkap: ${(fkt.data_incomplete || []).map((k) => KURANG_LABEL[k] || k).join(", ")}`;
  const isi = <><AlertTriangle size={12} aria-hidden="true" className="shrink-0" /><span className={ringkas ? "sr-only" : ""}>Data pajak belum lengkap</span></>;
  if (onOpen && fkt.customer_id) {
    return (
      <button type="button" className="kn-tanda-peringatan" data-testid={`fkt-incomplete-${fkt.id}`}
        title={`${teks}. Klik untuk membuka kartu pelanggan.`} onClick={(e) => { e.stopPropagation(); onOpen(fkt); }}>{isi}</button>
    );
  }
  return <span className="kn-tanda-peringatan" data-testid={`fkt-incomplete-${fkt.id}`} title={teks}>{isi}</span>;
}

/** TX-T2 — sumber faktur: pesanan (bisa dibuka) + surat jalan / nota kredit di belakangnya. */
function SumberFaktur({ fkt, perms }) {
  const ket = [fkt.trigger === "ongkir" && `ongkos kirim, nota ${fkt.credit_note_number || "—"}`, fkt.trigger === "surat_jalan" && fkt.shipment_no && `surat jalan ${fkt.shipment_no}`,
    isRetur(fkt) && `nota ${fkt.credit_note_number || "—"} atas ${fkt.ref_tax_invoice_number || "—"}`].filter(Boolean).join(" · ");
  return (
    <span title={ket || undefined}>
      <DocLink docType="sales_order" docId={fkt.order_id} number={fkt.order_number || "Pesanan"} entityId={fkt.entity_id}
        perms={perms} testId={`fkt-source-${fkt.id}`}>{fkt.order_number || (fkt.order_id ? "Pesanan" : "—")}</DocLink>
      {ket && <span className="text-kn-text-2"> · {ket}</span>}
    </span>
  );
}

const CSV_FAKTUR = [
  { key: "number", header: "Nomor" }, { key: "status", header: "Status" }, { key: "nsfp", header: "NSFP" },
  { key: "faktur_date", header: "Tanggal faktur", type: "date" }, { key: "order_number", header: "Pesanan" },
  { key: "customer_name", header: "Pembeli" }, { header: "NPWP/NIK", get: (f) => buyerId(f) },
  { header: "Perlu diganti, selisih PPN", type: "num", get: (f) => f.perlu_diganti?.selisih_ppn ?? "" },
  { header: "DPP", type: "num", get: (f) => docDpp(f) }, { key: "ppn_amount", header: "PPN", type: "num" },
  { key: "grand_total", header: "Total", type: "num" },
];

function buyerId(f) {
  const ct = f.customer_tax;
  if (ct && ct.id_number) return `${ID_LABEL[ct.id_type] || "NPWP"} ${ct.id_number}`;
  return f.customer_npwp ? `NPWP ${f.customer_npwp}` : "tanpa NPWP/NIK";
}

export default function TaxInvoices({ currentUser = {}, focusDoc, onClearFocus }) {
  // FASE E-8 (E8.10b#2) — pajak keluaran adalah wilayah peran `finance`. Daftar peran
  // lama (`["manager","admin"]`) membuat Kasir/Finance melihat layarnya tetapi TANPA
  // satu pun tombol, padahal server sudah mengizinkan. Sekarang tiap tombol memakai
  // izin aksinya sendiri: batal TETAP manajer, sisanya boleh Finance.
  const perms = currentUser?.permissions || {};
  const canSetNsfp = can(perms, "tax_invoice", "update");
  const canReplace = can(perms, "tax_invoice", "replace");
  const canCancel = can(perms, "tax_invoice", "cancel");
  const canIssue = can(perms, "tax_invoice", "create");   // TX-T2 — terbitkan draf / bangun ulang draf
  const nav = useAppNav();
  const openCustomer = (f) => nav?.openDocument && nav.openDocument({ ...ROW_TARGET.customer, focus_id: f.customer_id,
    number: f.customer_name });

  const [filter, setFilter] = useState("all");
  const [kind, setKind] = useState("faktur");   // TX-T2 — sakelar jenis dokumen
  const [search, setSearch] = useState("");
  const [busyId, setBusyId] = useState("");
  // PK-12 — satu kunci idempotensi per aksi faktur (NSFP / pengganti / batal).
  const nsfpIntent = useIntentKey("fktn");
  const replaceIntent = useIntentKey("fktr");
  const cancelIntent = useIntentKey("fktc");
  const issueIntent = useIntentKey("fkti");     // TX-T2 — terbitkan draf
  const discardIntent = useIntentKey("fktd");   // TX-T2 — buang draf

  // modal: { type: 'nsfp'|'replace'|'cancel'|'issue'|'discard', fkt }
  const [modal, setModal] = useState(null);
  const [nsfpVal, setNsfpVal] = useState("");
  const [kodeVal, setKodeVal] = useState("01");
  const [reasonVal, setReasonVal] = useState("");
  const [modalErr, setModalErr] = useState("");
  const [detail, setDetail] = useState(null);       // TX-T1 — faktur yang rinciannya dibuka
  const [kodeByPt, setKodeByPt] = useState({});     // TX-T1 — {entity_id: [kode transaksi PT]}

  // TX-T1 — daftar kode transaksi PT faktur (pengaturan per PT). Belum termuat → hanya kode faktur itu sendiri.
  const loadKode = async (entityId) => {
    if (!entityId || kodeByPt[entityId]) return;
    try {
      const r = await axios.get(`${API}/settings/effective`, { params: { entity_id: entityId } });
      const list = r.data?.tax?.kode_transaksi_diizinkan;
      if (Array.isArray(list)) setKodeByPt((m) => ({ ...m, [entityId]: list }));
    } catch {
      /* pilihan tetap kode faktur; server menolak kode di luar daftar PT */
    }
  };
  const kodeOptions = (fkt) => {
    const list = kodeByPt[fkt.entity_id] || [];
    const all = list.includes(fkt.kode_transaksi) || !fkt.kode_transaksi ? list : [fkt.kode_transaksi, ...list];
    return (all.length ? all : [fkt.kode_transaksi || kodeVal]).map((k) => ({ value: k, label: k }));
  };

  const params = useMemo(() => ({ doc_kind: kind, ...(filter === "all" ? {} : { status: filter }) }), [kind, filter]);
  const daftar = usePagedList("/tax-invoices", { params, search, pageSize: 20 });
  const load = daftar.refresh;
  const counts = daftar.raw?.counts || {};
  // "Perlu diganti" bukan status dokumen: fakturnya sudah terhitung di Normal atau Pengganti.
  const semua = Object.entries(counts).reduce((n, [k, x]) => n + (k === "perlu_diganti" ? 0 : Number(x || 0)), 0);
  // Rincian yang sedang terbuka mengikuti data terbaru sesudah aksi (NSFP terisi, status berganti).
  useEffect(() => {
    setDetail((d) => (d ? daftar.items.find((x) => x.id === d.id) || d : d));
  }, [daftar.items]);

  // PK-44 (IA-04) — tautan dokumen: saring ke nomor faktur dan buka rinciannya.
  const fokus = useFocusDoc(focusDoc, "tax_invoice", async (id) => {
    const r = await axios.get(`${API}/tax-invoices/${id}`);
    setFilter("all"); setKind(r.data?.doc_kind === "retur" ? "retur" : "faktur");
    setSearch(r.data?.number || ""); setDetail(r.data || null);
  }, onClearFocus);

  const openDoc = (id) => window.open(`/api/tax-invoices/${id}/document`, "_blank", "noopener,noreferrer");

  const openModal = (type, fkt) => {
    setModal({ type, fkt });
    if (type !== "cancel" && type !== "discard") loadKode(fkt.entity_id);
    setNsfpVal(fkt.nsfp || "");
    setKodeVal(fkt.kode_transaksi || "");
    setReasonVal("");
    setModalErr("");
  };
  const closeModal = () => setModal(null);

  const submitModal = async () => {
    if (!modal) return;
    const { type, fkt } = modal;
    setBusyId(fkt.id);
    setModalErr("");
    try {
      if (type === "nsfp") {
        if (!nsfpVal.trim()) { setModalErr("NSFP wajib diisi."); setBusyId(""); return; }
        const body = { nsfp: nsfpVal.trim(), kode_transaksi: kodeVal };
        await nsfpIntent.send({ id: fkt.id, ...body }, (k) => moneyPatch(`${API}/tax-invoices/${fkt.id}/nsfp`, body, k));
      } else if (type === "replace") {
        const body = { reason: reasonVal.trim(), kode_transaksi: kodeVal };
        await replaceIntent.send({ id: fkt.id, aksi: "replace", ...body },
          (k) => moneyPost(`${API}/tax-invoices/${fkt.id}/replace`, body, k));
      } else if (type === "cancel") {
        if (!reasonVal.trim()) { setModalErr("Alasan pembatalan wajib diisi."); setBusyId(""); return; }
        const body = { reason: reasonVal.trim() };
        await cancelIntent.send({ id: fkt.id, aksi: "cancel", ...body },
          (k) => moneyPost(`${API}/tax-invoices/${fkt.id}/cancel`, body, k));
      } else if (type === "discard") {
        if (!reasonVal.trim()) { setModalErr("Alasan membuang draf wajib diisi."); setBusyId(""); return; }
        const body = { reason: reasonVal.trim() };
        await discardIntent.send({ id: fkt.id, aksi: "discard", ...body },
          (k) => moneyPost(`${API}/tax-invoices/${fkt.id}/discard`, body, k));
      }
      closeModal();
      await load();
    } catch (e) {
      setModalErr(apiErrorText(e, "Operasi gagal."));
    } finally {
      setBusyId("");
    }
  };

  /** Aksi satu faktur menurut status & izin; yang pertama dipakai sebagai tombol di baris, sisanya di menu. */
  const aksiFaktur = (f) => {
    const draf = f.status === "draf";
    const aktif = !["batal", "diganti", "draf"].includes(f.status) && !f.replaced_by_id;
    const buka = (type) => () => openModal(type, f);
    const ganti = aktif && !isRetur(f) && canReplace && { key: "replace", label: "Terbitkan pengganti", labelBaris: "Ganti faktur", icon: Copy, onClick: buka("replace") };
    return [
      f.perlu_diganti && ganti,
      draf && canIssue && { key: "issue", label: "Terbitkan", icon: Send, onClick: buka("issue") },
      !draf && f.status !== "batal" && canSetNsfp && { key: "nsfp", label: f.nsfp ? "Ubah NSFP" : "Isi NSFP", icon: Hash, onClick: buka("nsfp") },
      !f.perlu_diganti && ganti,
      draf && canCancel && { key: "discard", label: "Buang draf", icon: Trash2, bahaya: true, onClick: buka("discard") },
      !draf && f.status !== "batal" && !f.replaced_by_id && canCancel && { key: "cancel", label: "Batalkan faktur", icon: Ban, bahaya: true, onClick: buka("cancel") },
    ].filter(Boolean).sort((a, b) => (f.perlu_diganti?.batal ? (b.key === "cancel") - (a.key === "cancel") : 0)).map((a) => ({ ...a, testId: `fkt-${a.key}-${f.id}` }));
  };
  // Tombol di baris hanya untuk pekerjaan yang menunggu: ganti faktur yang nilainya berubah, terbitkan draf, isi NSFP kosong.
  const aksiBaris = (f) => {
    const semuaAksi = aksiFaktur(f);
    const utama = semuaAksi[0] && (["issue", "replace"].includes(semuaAksi[0].key) || (semuaAksi[0].key === "cancel" && f.perlu_diganti?.batal) || (semuaAksi[0].key === "nsfp" && !f.nsfp)) ? semuaAksi[0] : null;
    return (
      <>
        {utama && <Button kecil onClick={utama.onClick} testId={utama.testId}>{utama.labelBaris || utama.label}</Button>}
        <RowMenu label={`Aksi lain ${f.number}`} testId={`fkt-menu-${f.id}`} items={[
          { key: "detail", label: "Lihat rincian", icon: Eye, onClick: () => setDetail(f), testId: `fkt-detail-${f.id}` },
          ...semuaAksi.filter((a) => a !== utama),
          { key: "cetak", label: "Cetak (format lama)", icon: Printer, onClick: () => openDoc(f.id), testId: `fkt-print-${f.id}` },
        ]} />
      </>
    );
  };

  const columns = [
    { key: "number", header: "Nomor", mobile: "subtitle", render: (f) => <b className="text-kn-action">{f.number}</b> },
    { key: "customer_name", header: "Pembeli", mobile: "title", lebar: 170,
      render: (f) => <span className="flex min-w-0 items-center gap-1.5"><span className="min-w-0 truncate" title={f.customer_name}>{f.customer_name || "—"}</span><DataKurang fkt={f} onOpen={openCustomer} ringkas /></span> },
    { key: "source", header: "Sumber", priority: 2, lebar: 150, render: (f) => <SumberFaktur fkt={f} perms={perms} /> },
    { key: "nsfp", header: "NSFP", priority: 1,
      render: (f) => <span data-testid={`fkt-nsfp-text-${f.id}`} className={f.nsfp ? "tabular-nums" : "text-kn-warning-text"}>{f.nsfp || "Belum diisi"}</span> },
    // Keputusan pemilik K-03 (26 Okt) — DPP = harga sebelum PPN; DPP nilai lain (11/12) dibaca di rincian faktur.
    { key: "dpp", header: "DPP (Rp)", align: "right", priority: 3, render: (f) => <span data-testid={`fkt-dpp-${f.id}`}>{angkaRp(docDpp(f))}</span> },
    { key: "ppn", header: "PPN (Rp)", align: "right", priority: 4, render: (f) => <span data-testid={`fkt-ppn-${f.id}`}>{angkaRp(f.ppn_amount)}</span> },
    { key: "total", header: "Total (Rp)", align: "right", mobile: "amount", render: (f) => <b data-testid={`fkt-total-${f.id}`}>{angkaRp(f.grand_total)}</b> },
    { key: "status", header: "Status", mobile: "badge", render: (f) => <StatusBaris fkt={f} /> },
  ];
  const disaring = Boolean(search || filter !== "all");
  const bersihkan = () => { setSearch(""); setFilter("all"); };
  const benda = kind === "retur" ? "dokumen retur" : "faktur";

  return (
    <div data-testid="tax-invoices-view">
      <PageHeader title="Faktur Pajak Keluaran" testId="fkt-header"
        help={"PT yang menerbitkan faktur per pesanan: faktur diterbitkan dari rincian Pesanan (hanya PT PKP dan transaksi ber-PPN). "
          + "PT yang memilih per surat jalan: draf muncul sendiri tiap barang keluar, periksa lalu Terbitkan di sini. "
          + "Di sini juga NSFP resmi diisi, faktur pengganti diterbitkan, dan faktur dibatalkan."} />
      <FocusNotice {...fokus} testId="fkt-focus-notice" />
      <ListToolbar testId="fkt-bilah" count={`${daftar.total} ${benda}`}>
        <SearchInput testId="fkt-search" value={search} onChange={setSearch} placeholder="Cari nomor, pesanan, pembeli, atau NSFP" />
        <FilterSelect testId="fkt-kind" ariaLabel="Jenis dokumen pajak" value={kind} onChange={(k) => k && setKind(k)} options={KINDS} />
        <FilterSelect testId="fkt-filter" ariaLabel="Saring status faktur" value={filter} onChange={setFilter}
          options={FILTERS.map((f) => ({ key: f.id, label: f.label, count: daftar.raw ? (f.id === "all" ? semua : counts[f.id] || 0) : undefined }))} />
      </ListToolbar>
      <ResponsiveTable testId="fkt-table" stickyActions columns={columns} rows={daftar.items} loading={daftar.loading} error={daftar.error}
        onRetry={load} filtered={disaring} onReset={bersihkan} what={benda} onRowClick={setDetail} activeKey={detail?.id}
        rowTestId={(f) => `fkt-row-${f.id}`} actions={aksiBaris}
        empty={filter === "draf" && !search ? "Tidak ada draf faktur." : disaring ? `Tidak ada ${benda} yang cocok.` : (
          <EmptyState title={`Belum ada ${benda}.`} testId="fkt-kosong"
            text={kind === "retur" ? "Dokumen retur dibuat dari nota kredit pelanggan." : "Faktur diterbitkan dari rincian Pesanan, atau muncul sebagai draf tiap surat jalan."} />
        )}
        footer={<PaginationBar {...propHalaman(daftar)} label={benda} testId="tax-invoices-pager"
          exportConfig={{ columns: CSV_FAKTUR, rows: daftar.items, fetchAll: daftar.fetchAll, filename: "faktur-keluaran" }} />} />

      <DetailPopup open={Boolean(detail)} onClose={() => setDetail(null)} testId="fkt-detail"
        title={detail?.number || ""} subtitle={[detail?.customer_name, detail?.order_number].filter(Boolean).join(" · ")}
        badges={detail && <><StatusFaktur status={detail.status} />{detail.perlu_diganti && <StatusBadge tone="warning" label={detail.perlu_diganti.batal ? "Perlu dibatalkan" : "Perlu diganti"} />}</>}
        footer={detail && (
          <div className="flex flex-wrap items-center justify-end gap-2">
            <RowMenu label={`Aksi lain ${detail.number}`} testId="fkt-detail-menu" items={[
              ...aksiFaktur(detail).slice(1).map((a) => ({ ...a, testId: `fkt-detail-aksi-${a.key}` })),
              { key: "cetak", label: "Cetak (format lama)", icon: Printer, onClick: () => openDoc(detail.id), testId: "fkt-detail-cetak" }]} />
            {aksiFaktur(detail).slice(0, 1).map((a) => (
              <Button key={a.key} jenis={a.bahaya ? "bahaya" : "utama"} icon={a.icon} onClick={a.onClick} testId={`fkt-detail-aksi-${a.key}`}>{a.label}</Button>
            ))}
          </div>
        )}>
        {detail && <IsiFaktur fkt={detail} currentUser={currentUser} perms={perms} onOpenCustomer={openCustomer} />}
      </DetailPopup>

      {modal && modal.type === "issue" && (
        <TaxIssueDialog
          target={{ kind: "draft", id: modal.fkt.id, number: modal.fkt.number, orderNumber: modal.fkt.order_number || "",
            customerName: modal.fkt.customer_name || "", npwp: modal.fkt.customer_npwp || "", entityId: modal.fkt.entity_id,
            dpp: modal.fkt.dpp ?? null, ppnAmount: modal.fkt.ppn_amount, total: modal.fkt.total ?? null,
            kodeTransaksi: modal.fkt.kode_transaksi || "", fakturDate: modal.fkt.faktur_date || "", nsfp: modal.fkt.nsfp || "",
            isRetur: isRetur(modal.fkt) }}
          submit={(body) => issueIntent.send({ id: modal.fkt.id, aksi: "issue", ...body },
            (k) => moneyPost(`${API}/tax-invoices/${modal.fkt.id}/issue`, body, k))}
          onClose={closeModal}
          onDone={() => { closeModal(); load(); }} />
      )}

      {modal && modal.type !== "issue" && (
        <FormModal open onClose={closeModal} size="sm"
          icon={{ cancel: Ban, replace: Copy, discard: Trash2 }[modal.type] || Hash}
          title={{ nsfp: "Isi NSFP resmi", replace: "Terbitkan faktur pengganti", cancel: "Batalkan faktur pajak",
            discard: "Buang draf" }[modal.type]}
          subtitle={`${modal.fkt.number} · ${modal.fkt.order_number || "—"}`}
          testId="fkt-modal" busy={busyId === modal.fkt.id}
          footer={({ tutup }) => (
            <div className="kn-modal-actions">
              <Button onClick={tutup} disabled={busyId === modal.fkt.id}>Batal</Button>
              <Button jenis={["cancel", "discard"].includes(modal.type) ? "bahaya" : "utama"} testId="fkt-modal-submit"
                sibuk={busyId === modal.fkt.id} onClick={submitModal}>
                {{ nsfp: "Simpan NSFP", replace: "Terbitkan pengganti", cancel: "Batalkan faktur", discard: "Buang draf" }[modal.type]}
              </Button>
            </div>
          )}>
          <ErrorNotice message={modalErr} onDismiss={() => setModalErr("")} testId="fkt-modal-error" />
          {modal.type === "nsfp" && (
            <div className="space-y-2">
              <label className="field-label">Nomor Seri Faktur Pajak (16 digit)</label>
              <input data-testid="fkt-nsfp-input" value={nsfpVal} onChange={(e) => setNsfpVal(e.target.value)}
                placeholder="0100123456789012"
                className="field w-full tabular-nums" />
              <label className="field-label mt-2">Kode Transaksi</label>
              <KNSelect
                data-testid="fkt-kode-select"
                value={kodeVal}
                onValueChange={setKodeVal}
                className="field w-full"
                options={kodeOptions(modal.fkt)}
              />
              <p className="text-fs-12 text-kn-text-2">Pilihan = kode transaksi yang dipakai PT ini (Pengaturan › Keuangan & Pajak › Aturan Keuangan & Pajak).</p>
            </div>
          )}

          {modal.type === "replace" && (
            <div className="space-y-2">
              {modal.fkt.perlu_diganti && <GantiKarena fkt={modal.fkt} testId="fkt-ganti-angka" />}
              <label className="field-label">Alasan Pengganti (opsional)</label>
              <input data-testid="fkt-reason-input" value={reasonVal} onChange={(e) => setReasonVal(e.target.value)}
                placeholder="mis. Koreksi alamat / nilai"
                className="field w-full" />
              <label className="field-label mt-2">Kode Transaksi</label>
              <KNSelect
                data-testid="fkt-kode-select"
                value={kodeVal}
                onValueChange={setKodeVal}
                className="field w-full"
                options={kodeOptions(modal.fkt)}
              />
              <p className="text-fs-12 text-kn-text-2">Pilihan = kode transaksi yang dipakai PT ini (Pengaturan › Keuangan & Pajak › Aturan Keuangan & Pajak).</p>
              <p className="text-fs-12 text-kn-warning-text">Faktur lama ditandai diganti; faktur baru berstatus PENGGANTI.</p>
            </div>
          )}

          {modal.type === "discard" && (
            <div className="space-y-2">
              <label className="field-label" htmlFor="fkt-discard-reason">Alasan membuang draf (wajib)</label>
              <input id="fkt-discard-reason" data-testid="fkt-reason-input" value={reasonVal}
                onChange={(e) => setReasonVal(e.target.value)} placeholder="mis. Pelanggan minta faktur digabung"
                className="field w-full" />
              <p className="text-fs-12 text-kn-text-2">Draf yang dibuang tidak dibuat ulang otomatis; sumbernya tetap tampil di Pencocokan PPN keluaran.</p>
            </div>
          )}

          {modal.type === "cancel" && (
            <div className="space-y-2">
              <label className="field-label">Alasan Pembatalan (wajib)</label>
              <input data-testid="fkt-reason-input" value={reasonVal} onChange={(e) => setReasonVal(e.target.value)}
                placeholder="mis. Transaksi dibatalkan pelanggan"
                className="field w-full" />
            </div>
          )}
        </FormModal>
      )}
    </div>
  );
}


const Fakta = ({ label, children, testId }) => (
  <div className="contents" data-testid={testId}><dt className="text-kn-text-2">{label}</dt><dd className="min-w-0 break-words">{children}</dd></div>
);
const DAFTAR_FAKTA = "grid grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)] gap-x-3 gap-y-1 text-fs-13";
const JudulBagian = ({ children }) => <h4 className="mb-1 text-fs-13 font-bold text-kn-text">{children}</h4>;

/** G6-B — kenapa faktur ini perlu diganti, dan angka PPN sebelum dan sesudahnya. */
function GantiKarena({ fkt, testId }) {
  const t = fkt.perlu_diganti;
  if (t.batal) return <div className="notice-bar warning" data-testid={testId}><span>{t.batal} sudah dibatalkan. Batalkan dokumen pajak ini di sini dan di Coretax.</span></div>;
  return (
    <div className="notice-bar warning" data-testid={testId}>
      <span>Nilai pesanan sudah berubah, faktur ini masih memuat nilai lama{(t.nota || []).length > 0 ? ` (${t.nota.join(", ")})` : ""}. PPN di faktur{" "}
        {formatCurrency(fkt.ppn_amount)}, seharusnya <b>{formatCurrency(t.ppn_seharusnya)}</b>: {selisihPpn(t).replace("PPN ", "")}. Faktur
        pengganti memuat nilai sesudah koreksi.</span>
    </div>
  );
}

/** Isi jendela rincian: dokumen, angka, barang, aturan pajak saat terbit (potret), data pajak pembeli + kekurangannya. */
function IsiFaktur({ fkt, currentUser, perms, onOpenCustomer }) {
  const aturan = taxRuleRows(fkt);
  const ct = fkt.customer_tax || {};
  const kurang = fkt.data_incomplete || [];
  return (
    <div className="space-y-4">
      <DocumentActionsBar docType="tax_invoice" sourceId={fkt.id} entityId={fkt.entity_id} number={fkt.number}
        label="Faktur Pajak" currentUser={currentUser} status={fkt.status === "batal" ? "cancelled" : ""} />
      {fkt.perlu_diganti && <GantiKarena fkt={fkt} testId="fkt-detail-ganti" />}
      <dl className={DAFTAR_FAKTA}>
        <Fakta label="Sumber"><SumberFaktur fkt={{ ...fkt, id: `rincian-${fkt.id}` }} perms={perms} /></Fakta>
        <Fakta label="NSFP">{fkt.nsfp ? <span className="tabular-nums">{fkt.nsfp}</span> : <span className="text-kn-warning-text">Belum diisi</span>}</Fakta>
        <Fakta label="Kode transaksi">{fkt.kode_transaksi || "—"}</Fakta>
        <Fakta label="Tanggal faktur">{formatDate(fkt.faktur_date)}</Fakta>
        <Fakta label="DPP"><span className="tabular-nums">{formatCurrency(docDpp(fkt))}</span></Fakta>
        {usesDppNilaiLain(fkt) && <Fakta label={`DPP nilai lain (${dppFactorText(fkt)})`}><span className="tabular-nums">{formatCurrency(fkt.dpp)}</span></Fakta>}
        <Fakta label="PPN"><span className="tabular-nums">{formatCurrency(fkt.ppn_amount)}</span></Fakta>
        <Fakta label="Total"><b className="tabular-nums">{formatCurrency(fkt.grand_total)}</b></Fakta>
      </dl>
      <section data-testid="fkt-detail-items">
        <JudulBagian>Barang</JudulBagian>
        <ResponsiveTable testId="fkt-detail-lines" rows={fkt.items || []} rowKey={(r, i) => r.id || r.line_id || `${r.product_id || "baris"}-${i}`}
          empty="Faktur ini tidak membawa rincian barang."
          columns={[
            { key: "product_name", header: "Barang", mobile: "title", render: (r) => [r.product_name || "—", r.sku].filter(Boolean).join(" · ") },
            { key: "quantity", header: "Jumlah", align: "right", mobile: "subtitle", render: (r) => `${formatQty(r.quantity)} ${r.unit || ""}`.trim() },
            { key: "price", header: "Harga", align: "right", mobile: "subtitle", render: (r) => formatCurrency(r.price) },
            { key: "line_total", header: "Subtotal", align: "right", mobile: "amount", render: (r) => formatCurrency(r.line_total ?? r.subtotal) },
          ]} />
      </section>
      <section data-testid="fkt-detail-rules">
        <JudulBagian>Aturan pajak saat terbit</JudulBagian>
        {aturan ? (
          <dl className={DAFTAR_FAKTA}>
            {aturan.map((r) => <Fakta key={r.key} label={r.label} testId={`fkt-rule-${r.key}`}>{r.value}</Fakta>)}
          </dl>
        ) : (
          <p className="text-fs-13 text-kn-text-2" data-testid="fkt-detail-rules-lama">
            Faktur ini terbit sebelum aturan pajak disimpan bersama faktur: tarif {formatDecimal(fkt.ppn_rate || 0)}%,
            DPP nilai lain {fkt.dpp_nilai_lain ? "11/12" : "tidak dipakai"}, dua angka di belakang koma.
          </p>
        )}
        <p className="mt-1 text-fs-12 text-kn-text-2">Mengubah pengaturan pajak sesudahnya tidak mengubah faktur ini.</p>
      </section>
      <section data-testid="fkt-detail-buyer">
        <JudulBagian>Pembeli menurut data pajak</JudulBagian>
        <dl className={DAFTAR_FAKTA}>
          <Fakta label="Identitas">{buyerId(fkt)}</Fakta>
          <Fakta label="Nama">{ct.tax_name || fkt.customer_name || "—"}</Fakta>
          <Fakta label="Alamat">{ct.tax_address || fkt.customer_address || "—"}</Fakta>
          <Fakta label="Status PKP">{ct.is_pkp === true ? "PKP" : ct.is_pkp === false ? "Bukan PKP" : "Belum diisi"}</Fakta>
        </dl>
        {kurang.length > 0 && (
          <div className="mt-2 text-fs-13 text-kn-warning-text" data-testid="fkt-detail-incomplete">
            <ul className="list-disc pl-5">{kurang.map((k) => <li key={k}>{KURANG_LABEL[k] || k}</li>)}</ul>
            <p className="mt-1 text-fs-12 text-kn-text-2">Lengkapi di data pelanggan (bagian Data pajak) lalu terbitkan pengganti bila perlu.</p>
            {fkt.customer_id && <Button jenis="teks" kecil onClick={() => onOpenCustomer(fkt)}>Buka kartu pelanggan</Button>}
          </div>
        )}
      </section>
    </div>
  );
}
