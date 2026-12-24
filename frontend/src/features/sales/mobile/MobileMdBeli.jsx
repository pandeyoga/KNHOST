/**
 * MobileMdBeli — pembelian di HP MD: **Permintaan pembelian** (terbaru di atas, satu tombol Saring) dan **Pantau PO bahan**
 * (PO dari permintaan sendiri). Ketuk kartu membuka jendela rincian yang SAMA dengan komputer. Daftar & pencarian berhalaman
 * di server.
 */
import { useEffect, useMemo, useState } from "react";
import { Plus } from "lucide-react";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import FilterSelect from "../../../components/FilterSelect";
import { ListToolbar, SearchInput } from "../../../components/ListPageParts";
import PaginationBar, { propHalaman } from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SaringHp from "../../../components/SaringHp";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import { usePagedList } from "../../../hooks/usePagedList";
import axios, { API } from "../../../services/apiClient";
import { formatCurrency } from "../../../utils/formatters";
import { getStatusBadge } from "../../admin/po/poUtils";
import PODetailPanel from "../../admin/po/PODetailPanel";
import PrCreateModal from "../../purchasing/PrCreateModal";
import PrDetailPanel from "../../purchasing/PurchaseRequisitionDetailPanel";
import { cakupan } from "../../purchasing/daftarBagian";
import { KOLOM_UNDUH_PO, KOLOM_UNDUH_PR } from "../../purchasing/kolomUnduh";
import { errText } from "./MobileSalesFlows";
import { fmtDate, fmtTgl, list, Notice } from "./mdMobileParts";

// Fase 4 · R1 — form HP ringkas `PrCreate` (barang, jumlah, est. harga, alasan, tanggal, catatan; selalu langsung
// diajukan) DIGANTI form desktop `purchasing/PrCreateModal` (keputusan pemilik: form input HP tidak diringkas): pemilih
// artikel → warna (nama KN / supplier), pemenuhan beli/makloon, roll, lokasi kirim, supplier preferensi (disaring ke yang
// berkontrak / terdaftar, bisa "Tampilkan semua"), alasan jalur restock, "Langsung ajukan" opsional, total estimasi.
// Data master dimuat SAMA dengan desktop (`PurchaseRequisitions.loadMasters`: /products, /warehouses, /suppliers;
// gagal = daftar kosong) — bedanya hanya waktunya: saat "Buat PR bahan" pertama diketuk (hemat kuota HP).
const PR_STATUS_TEXT = { approved: "diajukan & langsung disetujui", pending_approval: "diajukan — menunggu persetujuan", draft: "tersimpan sebagai draf" };
export const prCreatedText = (pr) => `${pr?.number || "PR"} ${PR_STATUS_TEXT[pr?.status] || "tersimpan"}.`;

// Fase 4 · R1 (permintaan koordinator, temuan R7) — PR bisa terealisasi ke PO ATAU Order Makloon (mis. PR-00005 Kanda →
// Order Makloon). Nomor dokumen diambil dari data realisasi baris yang dikirim server (`items[].realizations[]`: jenis +
// `ref_number`; realisasi PO batal diabaikan — sama dengan panel Pemenuhan & Realisasi desktop). "Belum tercatat" hanya
// bila memang tidak ada nomor (dulu HP selalu menulis "nomor PO belum tercatat" walau realisasinya Order Makloon).
export function prRealizationDocs(pr) {
  const docs = [];
  (pr?.items || []).forEach((it) => (it.realizations || []).forEach((x) => {
    if (x.voided || !x.ref_number) return;
    const label = `${x.type === "makloon_order" ? "Order Makloon" : "PO"} ${x.ref_number}`;
    if (!docs.includes(label)) docs.push(label);
  }));
  if (!docs.length && pr?.po_number) docs.push(`PO ${pr.po_number}`);
  return docs;
}
export function prRealizationText(pr) {
  const docs = prRealizationDocs(pr);
  if (docs.length) return ` · ${docs.join(", ")}`;
  if (pr?.status !== "converted") return "";
  const makloonOnly = (pr.makloon_order_ids || []).length > 0 && !(pr.po_ids || []).length;
  return makloonOnly ? " · nomor Order Makloon belum tercatat" : " · nomor PO belum tercatat";
}

function usePrMasters(wanted, onGalat) {
  const [masters, setMasters] = useState(null);
  useEffect(() => {
    if (!wanted || masters) return;
    let gagal = false;   // 403 = memang bukan haknya; selain itu orangnya diberi tahu, bukan disuguhi pilihan kosong
    const ambil = (p) => axios.get(`${API}/${p}`).then((r) => list(r.data)).catch((e) => { gagal = gagal || e?.response?.status !== 403; return []; });
    Promise.all(["products", "warehouses", "suppliers"].map(ambil)).then(([products, warehouses, suppliers]) => {
      setMasters({ products, warehouses, suppliers });
      if (gagal) onGalat("Sebagian pilihan barang, gudang, atau pemasok belum bisa dimuat. Buka lagi halaman ini.");
    });
  }, [wanted, masters]);   // eslint-disable-line react-hooks/exhaustive-deps
  return masters;
}

const STATUS_PR = [["", "Semua status"], ["draft", "Draf"], ["pending_approval", "Menunggu persetujuan"], ["approved", "Disetujui"], ["converted", "Jadi PO"], ["rejected", "Ditolak"], ["cancelled", "Dibatalkan"]];

export function MobilePurchaseRequisitions({ focusId, selectedEntity, user }) {
  const [status, setStatus] = useState("");
  const [cari, setCari] = useState("");
  const [rinci, setRinci] = useState(null);
  const [buka, setBuka] = useState(false);
  const [msg, setMsg] = useState(null);
  const params = useMemo(() => ({ ...cakupan(selectedEntity), ...(status ? { status } : {}) }), [selectedEntity, status]);
  const h = usePagedList("/purchase-requisitions", { params, search: cari, pageSize: 20 });
  const per = h.raw?.by_status || {};
  const masters = usePrMasters(buka || !!rinci, (text) => setMsg({ ok: false, text }));
  const muatRinci = (id) => axios.get(`${API}/purchase-requisitions/${id}`).then((r) => setRinci(r.data))
    .catch((e) => setMsg({ ok: false, text: errText(e, "Rincian permintaan belum bisa dimuat.") }));
  useEffect(() => { if (focusId) muatRinci(focusId); }, [focusId]);
  const kosongkan = () => { setStatus(""); setCari(""); };

  return (
    <div className="space-y-3" data-testid="m-purchase-requisitions">
      <Notice msg={msg} testId="m-pr-msg" onDismiss={() => setMsg(null)} />
      <ListToolbar testId="m-pr-toolbar" count={`${h.total} permintaan`}
        actions={<Button jenis="utama" icon={Plus} testId="m-pr-new" sibuk={buka && !masters} onClick={() => setBuka(true)}>Buat permintaan</Button>}>
        <SearchInput testId="m-pr-cari" placeholder="Cari nomor atau barang" value={cari} onChange={setCari} />
        <SaringHp testId="m-pr-saring" aktif={status ? 1 : 0} onReset={() => setStatus("")}>
          <FilterSelect testId="m-pr-filter" ariaLabel="Status permintaan" value={status} onChange={(v) => setStatus(v || "")}
            options={STATUS_PR.map(([key, label]) => ({ key, label, count: key ? per[key] || 0 : undefined }))} />
        </SaringHp>
      </ListToolbar>
      <ResponsiveTable testId="m-pr" what="permintaan pembelian" rows={h.items} rowTestId={(r) => `m-pr-${r.id}`} loading={h.loading} error={h.error} onRetry={h.refresh}
        filtered={Boolean(status || cari)} onReset={kosongkan} onRowClick={(r) => muatRinci(r.id)} empty="Belum ada permintaan pembelian."
        columns={[
          { key: "barang", header: "Barang", mobile: "title", render: (r) => `${r.items?.[0]?.product_name || r.items?.[0]?.description || r.reason || "Permintaan"}${(r.items || []).length > 1 ? ` +${r.items.length - 1} barang` : ""}` },
          { key: "nilai", header: "Perkiraan", mobile: "amount", align: "right", render: (r) => formatCurrency(r.total_est_amount) },
          { key: "nomor", header: "Nomor", mobile: "subtitle", render: (r) => <span data-testid={`m-pr-meta-${r.id}`}>{r.number}, {fmtTgl(r.created_at)}</span> },
          { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusBadge status={r.status} domain="purchase_requisition" /> },
        ]}
        footer={h.total > 20 && <PaginationBar testId="m-pr-halaman" label="permintaan" {...propHalaman(h)}
          exportConfig={{ filename: "permintaan-pembelian", columns: KOLOM_UNDUH_PR, rows: h.items, fetchAll: h.fetchAll }} />} />
      {buka && masters && (
        <PrCreateModal products={masters.products} warehouses={masters.warehouses} suppliers={masters.suppliers} selectedEntity={selectedEntity}
          onCancel={() => setBuka(false)} onCreated={(pr) => { setBuka(false); setMsg({ ok: true, text: prCreatedText(pr) }); h.refresh(); }} />
      )}
      {rinci && (
        <PrDetailPanel key={rinci.id} pr={rinci} canApprove={can(user?.permissions, "purchase_requisition", "approve")} currentUser={user}
          suppliers={masters?.suppliers || []} warehouses={masters?.warehouses || []}
          onBack={() => setRinci(null)} reload={muatRinci} onChanged={(text) => { setMsg({ ok: true, text }); h.refresh(); }} />
      )}
    </div>
  );
}

export function MobilePoWatch({ selectedEntity, user }) {
  const [milik, setMilik] = useState("saya");
  const [cari, setCari] = useState("");
  const [rinci, setRinci] = useState(null);
  const [msg, setMsg] = useState(null);
  const params = useMemo(() => ({ ...cakupan(selectedEntity), ...(milik ? { permintaan: milik } : {}) }), [selectedEntity, milik]);
  const h = usePagedList("/purchase-orders", { params, search: cari, pageSize: 20 });
  const muatRinci = (id) => axios.get(`${API}/purchase-orders/${id}`).then((r) => setRinci(r.data))
    .catch((e) => setMsg({ ok: false, text: errText(e, "Rincian PO belum bisa dimuat.") }));
  return (
    <div className="space-y-3" data-testid="m-po-watch">
      <Notice msg={msg} testId="m-po-msg" onDismiss={() => setMsg(null)} />
      <ListToolbar testId="m-po-toolbar" count={`${h.total} PO`}>
        <SearchInput testId="m-po-cari" placeholder="Cari nomor atau pemasok" value={cari} onChange={setCari} />
        <SaringHp testId="m-po-saring" aktif={milik ? 0 : 1} onReset={() => setMilik("saya")}>
          <FilterSelect testId="m-po-milik" ariaLabel="PO yang ditampilkan" value={milik} onChange={(v) => setMilik(v || "")}
            options={[{ key: "saya", label: "Dari permintaan saya" }, { key: "", label: "Semua PO" }]} />
        </SaringHp>
      </ListToolbar>
      <ResponsiveTable testId="m-po" what="PO" rows={h.items} rowTestId={(p) => `m-po-${p.id}`} loading={h.loading} error={h.error} onRetry={h.refresh}
        filtered={Boolean(cari)} onReset={() => setCari("")} onRowClick={(p) => muatRinci(p.id)}
        empty={milik ? <p className="py-8 text-center text-fs-14 text-kn-text-2">Belum ada PO dari permintaan Anda.{" "}
          <button type="button" className="link-button" data-testid="m-po-semua" onClick={() => setMilik("")}>Lihat semua PO</button></p> : "Belum ada PO."}
        columns={[
          { key: "pemasok", header: "Pemasok", mobile: "title", render: (p) => p.supplier_name || "—" },
          { key: "nilai", header: "Total", mobile: "amount", align: "right", render: (p) => formatCurrency(p.grand_total) },
          { key: "nomor", header: "Nomor", mobile: "subtitle", render: (p) => p.po_number },
          { key: "status", header: "Status", mobile: "badge", render: (p) => getStatusBadge(p.status) },
          { key: "barang", header: "Barang", render: (p) => (p.items?.[0]?.product_name || "—") + ((p.items || []).length > 1 ? ` +${p.items.length - 1}` : "") },
          { key: "tiba", header: "Perkiraan tiba", render: (p) => (p.expected_delivery_date ? fmtDate(p.expected_delivery_date) : "Belum ada") },
        ]}
        footer={h.total > 20 && <PaginationBar testId="m-po-halaman" label="PO" {...propHalaman(h)}
          exportConfig={{ filename: "pesanan-pembelian", columns: KOLOM_UNDUH_PO, rows: h.items, fetchAll: h.fetchAll }} />} />
      {rinci && (
        <DetailPopup open onClose={() => setRinci(null)} title={rinci.po_number} subtitle={rinci.supplier_name} testId="m-po-detail" maxWidth="max-w-5xl"
          badges={getStatusBadge(rinci.status)}>
          <PODetailPanel po={rinci} currentUser={user} onChanged={() => { h.refresh(); muatRinci(rinci.id); }} />
        </DetailPopup>
      )}
    </div>
  );
}
