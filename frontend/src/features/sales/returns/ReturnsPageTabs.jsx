/** RQC-T13 — tab layar Retur: "Retur" · "Kiriman ke Rancamalang" · "Klaim pemasok" (spec §10.2). Tab menurut izin;
 *  hanya satu tab tampak (pengguna lama tanpa izin kiriman/klaim) → bilah tidak digambar sama sekali.
 *  Dipisah dari `SalesReturns.jsx` (berkas besar: hanya baris pemasangan). */
import PageTabs from "../../../components/PageTabs";
import { can } from "../../../config/roles";

export const RETURNS_TAB_RETUR = "retur";
export const RETURNS_TAB_KIRIMAN = "kiriman";
export const RETURNS_TAB_KLAIM = "klaim";

/** Kiriman: `wms.scan` ATAU `sales_return.update` (izin endpoint); klaim: `sales_return.view` (tulis butuh `post`). */
export function returnsTabs(perms) {
  return [
    { key: RETURNS_TAB_RETUR, label: "Retur" },
    { key: RETURNS_TAB_KIRIMAN, label: "Kiriman ke Rancamalang",
      hidden: !(can(perms, "wms", "scan") || can(perms, "sales_return", "update")) },
    { key: RETURNS_TAB_KLAIM, label: "Klaim pemasok", hidden: !can(perms, "sales_return", "view") },
  ];
}

export default function ReturnsPageTabs({ currentUser, value, onChange }) {
  const tabs = returnsTabs(currentUser?.permissions);
  if (tabs.filter((t) => !t.hidden).length < 2) return null;
  return <PageTabs testId="returns-tabs" ariaLabel="Bagian layar retur" value={value} onChange={onChange} tabs={tabs} className="mb-3" />;
}
