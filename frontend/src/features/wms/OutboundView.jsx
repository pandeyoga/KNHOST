import OutboundScanInterface from "./OutboundScanInterface";

/** Operasi Gudang › Barang Keluar: daftar tugas ambil & kirim (penjelasannya di "?" pada bilah). */
export default function OutboundView({ user, focusDoc, onClearFocus }) {
  return (
    <div data-testid="wms-outbound-view">
      <OutboundScanInterface user={user}
        focusTaskId={focusDoc?.focus_type === "wms_task" ? focusDoc.focus_id : ""}
        onFocusConsumed={onClearFocus} />
    </div>
  );
}
