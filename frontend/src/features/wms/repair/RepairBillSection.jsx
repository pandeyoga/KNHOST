/** P1-A — tagihan ongkos perbaikan di mitra: menunggu faktur → cocokkan (pop-up yang sama dengan jasa makloon) → dibayar di Hutang.
 *  Perbaikan lama yang ongkosnya sudah tercatat sebagai hutang tetapi belum bertagihan mendapat tombol "Buat tagihan". */
import { useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { askConfirm } from "@/services/confirmService";
import { can } from "../../../config/roles";
import Button from "../../../components/Button";
import StatusBadge from "../../../components/StatusBadge";
import { formatCurrency } from "../../../utils/formatters";
import MkoInvoiceMatchModal from "../../purchasing/makloon/MkoInvoiceMatchModal";
import MkoSelisihFakturPutus from "../../purchasing/makloon/MkoSelisihFakturPutus";

export default function RepairBillSection({ ro, currentUser, busy, run }) {
  const [cocokkan, setCocokkan] = useState(false);
  const perms = currentUser?.permissions;
  const bill = ro.service_bill;
  const url = `${API}/repair-orders/${ro.id}`;
  const segar = () => run(() => axios.get(url));
  const buat = async () => {
    if (await askConfirm({ title: `Buat tagihan ${ro.number}?`, confirmLabel: "Buat tagihan", testId: "repair-bill-confirm",
      message: `Ongkos ${formatCurrency(ro.actual_cost)} untuk ${ro.partner_name} sudah tercatat sebagai hutang tanpa tagihan. Kalau faktur mitranya sudah pernah dicatat sebagai tagihan lain, jangan dibuat lagi.` }))
      run(() => axios.post(`${url}/service-bill`));
  };
  if (!bill && !ro.perlu_tagihan) return null;
  const menunggu = bill?.status === "awaiting_invoice";
  const diajukan = bill?.invoice_variance_request?.status === "menunggu";
  return (
    <div data-testid="repair-bill">
      <h4 className="mb-1 text-fs-14 font-bold">Tagihan mitra</h4>
      <div className="flex flex-wrap items-center justify-between gap-3 text-fs-14">
        {bill ? (
          <span className="flex flex-wrap items-center gap-2">
            <b>{bill.bill_number}</b><StatusBadge domain="vendor_bill" status={bill.status} testId="repair-bill-status" />
            <span className="tabular-nums">{formatCurrency(menunggu ? bill.net_amount : bill.grand_total)}</span>
            {bill.supplier_invoice_no && <span className="text-kn-text-2">Faktur {bill.supplier_invoice_no}</span>}
          </span>
        ) : <span>Belum ada tagihan. Ongkosnya sudah tercatat sebagai hutang, tetapi belum bisa dibayar.</span>}
        {menunggu && !diajukan && can(perms, "vendor_bill", "create") && (
          <Button onClick={() => setCocokkan(true)} disabled={busy} testId="repair-bill-match">Cocokkan faktur</Button>)}
        {!bill && can(perms, "vendor_bill", "create") && <Button onClick={buat} sibuk={busy} testId="repair-bill-create">Buat tagihan</Button>}
      </div>
      {menunggu && <MkoSelisihFakturPutus url={`${url}/service-invoice`} bill={bill} entityId={ro.entity_id}
        canDecide={can(perms, "vendor_bill", "approve")} onDone={segar} />}
      {cocokkan && <MkoInvoiceMatchModal url={`${url}/service-invoice`} untuk="Ongkos perbaikan yang diterima" bill={bill} onClose={() => setCocokkan(false)}
        onDone={() => { setCocokkan(false); segar(); }} />}
    </div>
  );
}
