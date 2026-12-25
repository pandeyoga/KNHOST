import { useCallback, useEffect, useState } from "react";
import { PackagePlus } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { askReason } from "../../services/confirmService";
import { can } from "../../config/roles";
import { apiErrorText } from "../../utils/apiError";
import { diffMoney, formatCurrency, formatDate, formatQty, formatDecimal } from "../../utils/formatters";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { alasanSetuju, getStatusBadge } from "../admin/po/poUtils";
import CallOffModal from "./CallOffModal";
import { Bagian, DaftarNilai, Samping } from "./daftarBagian";

const KOLOM_BARANG = [
  { key: "barang", header: "Barang", mobile: "title", lebar: 300, render: (it) => <><b>{it.product_name || it.sku}</b>{it.product_name && <Samping>{it.sku}</Samping>}</> },
  { key: "harga", header: "Harga", align: "right", render: (it) => `${formatCurrency(it.contract_price)} / ${it.unit}` },
  { key: "kontrak", header: "Kontrak", align: "right", render: (it) => `${formatQty(it.contract_qty || 0)} ${it.unit}` },
  { key: "ditarik", header: "Ditarik", align: "right", render: (it) => `${formatQty(it.called_qty || 0)} ${it.unit}` },
  { key: "sisa", header: "Sisa", align: "right", mobile: "amount",
    render: (it) => <b>{formatQty(it.remaining_qty ?? Math.max(Number(it.contract_qty || 0) - Number(it.called_qty || 0), 0))} {it.unit}</b> },
];
const KOLOM_PENARIKAN = [
  { key: "po_number", header: "PO", mobile: "title", render: (c) => <span className="font-semibold">{c.po_number}</span> },
  { key: "created_at", header: "Tanggal", mobile: "subtitle", render: (c) => formatDate(c.created_at) },
  { key: "total_amount", header: "Nilai", align: "right", mobile: "amount", render: (c) => formatCurrency(c.total_amount) },
  { key: "approval_reason", header: "Alasan persetujuan", lebar: 240, render: (c) => alasanSetuju(c) || "—" },
  { key: "status", header: "Status", mobile: "badge", render: (c) => getStatusBadge(c.status) },
];

/** Jendela rincian satu kontrak: sisa per barang, daftar penarikan, tarik barang, dan tutup kontrak. */
export default function BlanketPODetailPanel({ blanketId, currentUser, onClose, onChanged }) {
  const [po, setPo] = useState(null);
  const [galat, setGalat] = useState("");
  const [tarik, setTarik] = useState(false);

  const muat = useCallback(async () => {
    try { setPo((await axios.get(`${API}/purchase-orders/${blanketId}`)).data); setGalat(""); }
    catch (e) { setGalat(apiErrorText(e, "Rincian kontrak tidak bisa dimuat.")); }
  }, [blanketId]);
  useEffect(() => { setPo(null); setGalat(""); if (blanketId) muat(); }, [blanketId, muat]);

  if (!blanketId) return null;
  const perms = currentUser?.permissions;
  const status = po?.contract_status || "active";
  const aktif = po && status === "active";
  const bolehTarik = can(perms, "purchase_order", "create");   // POST …/call-off
  const bolehTutup = can(perms, "purchase_order", "update");   // POST …/close-contract
  const t = po?.payment_term;

  function sesudahTarik(anak) {
    setTarik(false);
    muat();
    onChanged?.(anak.approval_required ? `${anak.po_number} dibuat dan menunggu persetujuan.` : `${anak.po_number} dibuat. Tugas barang masuknya sudah ada di gudang.`);
  }
  async function tutup() {
    const reason = await askReason({ title: `Tutup kontrak ${po.po_number}?`, message: "Sesudah ditutup, barang tidak bisa ditarik lagi dari kontrak ini. PO yang sudah dibuat tetap berjalan.",
      reasonLabel: "Alasan ditutup", confirmLabel: "Tutup kontrak", danger: true });
    if (reason === null) return;
    try {
      await axios.post(`${API}/purchase-orders/${blanketId}/close-contract`, { reason });
      muat();
      onChanged?.(`Kontrak ${po.po_number} ditutup.`);
    } catch (e) { setGalat(apiErrorText(e, "Kontrak tidak bisa ditutup.")); }
  }

  return (
    <DetailPopup open onClose={onClose} testId="blanket-detail-panel" maxWidth="max-w-4xl" title={po?.po_number || "Kontrak pembelian"} subtitle={po?.supplier_name}
      badges={po && <StatusBadge domain="kontrak_po" status={status} />}
      footer={aktif && (bolehTarik || bolehTutup) ? (<>
        {bolehTutup && <Button testId="blanket-close-button" onClick={tutup}>Tutup kontrak</Button>}
        {bolehTarik && <Button jenis="utama" icon={PackagePlus} testId="blanket-calloff-button" onClick={() => setTarik(true)}>Tarik barang</Button>}
      </>) : null}>
      <ErrorNotice message={galat} onRetry={po ? undefined : muat} onDismiss={() => setGalat("")} testId="blanket-detail-error" />
      {!po && !galat && <p className="py-8 text-center text-fs-14 text-kn-text-2" data-testid="blanket-detail-loading">Memuat…</p>}
      {po && (
        <div className="space-y-4">
          {!aktif && <p className="notice-bar warning" data-testid="blanket-inactive-banner"><span>Kontrak ini tidak aktif lagi, jadi barang tidak bisa ditarik.
            {po.close_reason ? ` Alasan ditutup: ${po.close_reason}` : ""}</span></p>}
          <DaftarNilai testId="blanket-value-summary" isi={[
            ["Nilai kontrak", formatCurrency(po.contract_value_cap || 0)],
            ["Terpakai", formatCurrency(po.value_called || 0), "blanket-value-called"],
            ["Sisa", formatCurrency(po.value_remaining ?? diffMoney(po.contract_value_cap, po.value_called)), "blanket-value-remaining"],
            ["Berlaku", po.valid_from || po.valid_until ? `${po.valid_from ? `${formatDate(po.valid_from)} ` : ""}sampai ${po.valid_until ? formatDate(po.valid_until) : "tanpa batas"}` : "Tanpa batas waktu"],
            ["Gudang", [po.warehouse_name, po.warehouse_city].filter(Boolean).join(", ")],
            ["Kontak pemasok", po.supplier_contact],
            ["Termin", t?.code ? [t.code, t.net_days && `${t.net_days} hari`, t.dp_percent && `uang muka ${formatDecimal(t.dp_percent)}%`].filter(Boolean).join(", ") : "Ikut termin pemasok", "blanket-terms-payment"],
            ["PPN", { non_ppn: "Tanpa PPN", ppn: "Kena PPN" }[po.tax_mode] || "Ikut pengaturan badan usaha", "blanket-terms-tax"],
            ["Harga", po.price_includes_ppn === true ? "Sudah termasuk PPN" : po.price_includes_ppn === false ? "Belum termasuk PPN" : "Ikut pengaturan badan usaha", "blanket-terms-incl"],
            po.notes && ["Catatan", po.notes],
          ]} />
          <Bagian judul="Barang kontrak">
            <ResponsiveTable testId="blanket-items" rows={po.contract_items || []} rowKey={(_, i) => `b${i}`} columns={KOLOM_BARANG} rowTestId={(_, i) => `blanket-item-${i}`} />
          </Bagian>
          <Bagian judul={`Penarikan (${(po.call_offs || []).length})`}>
            <ResponsiveTable testId="blanket-calloffs" rows={po.call_offs || []} columns={KOLOM_PENARIKAN} rowTestId={(c) => `blanket-calloff-${c.id}`}
              empty="Belum ada barang yang ditarik dari kontrak ini." />
          </Bagian>
        </div>
      )}
      <CallOffModal open={tarik} blanket={po} onClose={() => setTarik(false)} onCreated={sesudahTarik} />
    </DetailPopup>
  );
}
