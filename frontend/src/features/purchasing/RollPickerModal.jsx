/**
 * RollPickerModal (S#2026-07-21) — pilih roll/lot SPESIFIK untuk retur PRESISI.
 * Menampilkan roll available yang bisa diretur (difilter asal supplier/PO),
 * lengkap dengan lot, PO, no. invoice, sisa qty & harga.
 * Sumber: GET /api/purchase-returns/source-rolls
 */
import { useEffect, useState } from "react";
import { Check, Layers } from "lucide-react";
import FormModal from "../../components/FormModal";
import TandaJanjiRoll from "../../components/TandaJanjiRoll";
import axios, { API } from "../../services/apiClient";
import { formatQty } from "../../utils/formatters";

export default function RollPickerModal({
  open, productId, productLabel, supplierId, poId, warehouseId, entityId,
  initialSelected = [], onClose, onConfirm,
}) {
  const [rolls, setRolls] = useState([]);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");
  const [sel, setSel] = useState(new Set(initialSelected));
  const [diReturLain, setDiReturLain] = useState([]);

  useEffect(() => {
    if (!open || !productId) return;
    let alive = true;
    (async () => {
      setLoading(true); setErr("");
      try {
        const params = { product_id: productId };
        if (supplierId) params.supplier_id = supplierId;
        if (poId) params.po_id = poId;
        if (warehouseId) params.warehouse_id = warehouseId;
        if (entityId && entityId !== "all") params.entity_id = entityId;
        const r = await axios.get(`${API}/purchase-returns/source-rolls`, { params });
        if (alive) { setRolls(r.data?.rolls || []); setDiReturLain(r.data?.di_retur_lain || []); setSel(new Set(initialSelected)); }
      } catch (e) {
        if (alive) setErr(e.response?.data?.detail || "Gagal memuat roll asal.");
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => { alive = false; };
  }, [open, productId, supplierId, poId, warehouseId, entityId]); // eslint-disable-line

  if (!open) return null;

  const toggle = (id) => setSel((s) => {
    const n = new Set(s);
    n.has(id) ? n.delete(id) : n.add(id);
    return n;
  });
  const selected = rolls.filter((r) => sel.has(r.roll_id));
  const varianLain = (r) => Boolean(r.product_id) && r.product_id !== productId;   // G1-I (X1-20)
  const totalQty = selected.reduce((a, r) => a + Number(r.qty_remaining || 0), 0);

  // Fase 4 · R3 (L-03) — lapisan `fixed inset-0` buatan sendiri → FormModal (layar penuh di HP, Esc berlapis — dibuka
  // di atas form retur dan hanya menutup dirinya; latar `overlayDismiss`). Aksen ungu → biru baku. Testid
  // `roll-picker-modal`, `roll-pick-<id>`, `roll-picker-empty/-summary/-confirm` tetap.
  return (
    <FormModal open onClose={onClose} size="md" icon={Layers} testId="roll-picker-modal"
      title="Pilih Roll / Lot untuk Retur Presisi"
      subtitle={`${productLabel || productId} · pilih roll spesifik yang akan diretur (harga & qty otomatis dari roll asal).`}
      footer={(
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-fs-12 text-kn-neutral" data-testid="roll-picker-summary">
            {selected.length} roll dipilih · total <b className="tabular-nums">{formatQty(totalQty)}</b>
          </span>
          <div className="flex gap-2">
            <button type="button" className="secondary-button" onClick={onClose}>Batal</button>
            <button type="button" data-testid="roll-picker-confirm" className="primary-button" onClick={() => onConfirm(selected)}>
              Gunakan {selected.length} Roll
            </button>
          </div>
        </div>
      )}>
      {!loading && !err && diReturLain.length > 0 && (
        <p className="mb-2 text-fs-12 text-kn-text-2" data-testid="roll-picker-di-retur-lain">
          Tidak ditampilkan karena sudah ada di retur lain: {diReturLain.map((r) => `${r.roll_no} (${r.retur})`).join(", ")}.</p>
      )}
      {loading ? (
        <p className="py-8 text-center text-fs-12 text-kn-text-2">Memuat roll…</p>
      ) : err ? (
        <p className="py-8 text-center text-fs-12 text-kn-danger-text" data-testid="roll-picker-modal-load-error">{err}</p>
      ) : rolls.length === 0 ? (
        <p className="py-8 text-center text-fs-12 text-kn-text-2" data-testid="roll-picker-empty">
          Tidak ada roll tersedia dari asal ini. Pastikan supplier/PO sesuai.
        </p>
      ) : (
        <div className="space-y-1.5">
          {rolls.some(varianLain) && (
            <p className="text-fs-12 text-kn-text-2" data-testid="roll-picker-varian-note">
              Roll yang grade-nya turun tercatat di varian lain. Bila dipilih, roll itu menjadi baris retur sendiri.</p>
          )}
          {rolls.map((r) => {
            const on = sel.has(r.roll_id);
            return (
              <button
                type="button"
                key={r.roll_id}
                data-testid={`roll-pick-${r.roll_id}`}
                onClick={() => toggle(r.roll_id)}
                aria-pressed={on}
                className={`flex w-full items-center gap-3 rounded-lg border px-3 py-2 text-left transition ${on ? "border-kn-action bg-kn-action-soft" : "border-kn-divider bg-white hover:bg-kn-neutral-soft"}`}
              >
                <span className={`flex h-4 w-4 shrink-0 items-center justify-center rounded border ${on ? "bg-kn-action border-kn-action text-white" : "border-kn-divider"}`}>
                  {on && <Check size={11} />}
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-x-2">
                    <span className="font-mono text-fs-12 font-bold text-kn-action">{r.roll_no || r.roll_id}</span>
                    <span className="text-fs-12 text-kn-text-2">Lot {r.lot || "—"}</span>
                    {r.grade && <span className="rounded bg-kn-neutral-soft px-1 text-fs-12 text-kn-text-2">{r.grade}</span>}
                    {varianLain(r) && (
                      <span className="break-all font-mono text-fs-12 text-kn-text-2"
                        data-testid={`roll-pick-${r.roll_id}-varian`}>{r.sku}</span>
                    )}
                    <TandaJanjiRoll nomor={r.dijanjikan_ke} testId={`roll-pick-${r.roll_id}-janji`} />
                  </div>
                  <div className="text-fs-12 text-kn-text-2 truncate">
                    {r.po_number || "—"} · {r.supplier_invoice_no ? `Inv ${r.supplier_invoice_no}` : "belum ditagih"} · {r.supplier_name || "—"}
                  </div>
                </div>
                <span className="shrink-0 text-right tabular-nums text-fs-12 font-semibold">{formatQty(r.qty_remaining)} {r.unit}</span>
              </button>
            );
          })}
        </div>
      )}
    </FormModal>
  );
}
