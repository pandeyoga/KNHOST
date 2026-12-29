import BarangKeluar from "./outbound/BarangKeluar";

/** Operasi Gudang › Barang Keluar: picking list gudang penyimpanan dan barang yang dibawa ke Transit. */
export default function OutboundView({ user, focusDoc, onClearFocus }) {
  return (
    <div data-testid="wms-outbound-view">
      <BarangKeluar user={user} focusTaskId={focusDoc?.focus_type === "wms_task" ? focusDoc.focus_id : ""} onFocusConsumed={onClearFocus} />
    </div>
  );
}
