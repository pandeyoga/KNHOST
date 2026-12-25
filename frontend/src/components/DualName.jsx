/** Dualisme nama & warna: versi KN (ERP) + versi SUPPLIER — dipakai di baris PR/PO/GRN & R&D. */
export function supplierAliasText(it) {
  const name = it?.supplier_item_name || it?.supplier_alias?.name || "";
  const color = it?.supplier_color || it?.supplier_alias?.color || "";
  return [name, color && `warna ${color}`].filter(Boolean).join(" · ");
}

export function DualName({ item, name, testId, className = "" }) {
  const kn = name ?? (item?.product_name || item?.name || item?.description || "");
  const knColor = item?.kn_color || item?.color_name || "";
  const sup = supplierAliasText(item);
  return (
    <div className={`min-w-0 ${className}`} data-testid={testId}>
      <p className="truncate text-fs-12 font-semibold text-kn-text" title={kn}>
        <span className="mr-1 rounded bg-kn-action-soft px-1 text-fs-12 font-bold text-kn-action">KN</span>{kn}
        {knColor && !kn.includes(knColor) ? <span className="font-normal text-kn-text-2"> · warna {knColor}</span> : null}
      </p>
      <p className="truncate text-fs-12 text-kn-text-2" title={sup || "Nama versi supplier belum diisi"}>
        <span className="mr-1 rounded bg-kn-warning-soft px-1 text-fs-12 font-bold text-kn-warning-text">SUP</span>
        {sup || <span className="italic text-kn-text-2">nama versi supplier belum diisi</span>}
      </p>
    </div>
  );
}
