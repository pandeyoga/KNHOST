import CustomerList from "./CustomerList";

/**
 * CrmView — layar Pelanggan (KN_17). Row-level scoping ditegakkan backend (sales hanya melihat miliknya).
 *
 * G7-L1 — Prospek (`crm-leads`) dan Interaksi (`crm-interactions`) kini tab hub di atas layar, jadi tabnya satu lapis.
 * MN-T1 — sub-tab keuangan/insentif sudah lebih dulu pindah: Penagihan & Penerimaan (`collection-worklist`), Kredit &
 * Plafon (`credit-overrides`), Kinerja Sales (`sales-performance`).
 */
export default function CrmView({ currentUser, selectedEntity, focusDoc, onClearFocus }) {
  return (
    <div data-testid="crm-view">
      <CustomerList currentUser={currentUser} selectedEntity={selectedEntity} focusDoc={focusDoc} onClearFocus={onClearFocus} />
    </div>
  );
}
