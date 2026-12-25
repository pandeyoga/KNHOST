/**
 * InternalRequestCreateModal — FASE E-7 (E7d).
 *
 * Dipakai DUA tempat dengan satu bentuk yang sama:
 *   1. tombol “Minta dari PT lain” pada **Papan Stok** (isyarat E5.1), dan
 *   2. tombol “Permintaan Baru” pada layar Permintaan Internal.
 *
 * Yang disengaja di sini:
 *  - **Sales tidak memilih badan usaha sumber.** Rincian stok PT lain bukan
 *    wewenangnya (keputusan pemilik di E5.1); yang ditampilkan hanya ANGKA gabungan
 *    “tersedia di PT lain”. Admin/manajer yang memilih sumbernya nanti.
 *  - **Alasan wajib** (≥5 huruf): permintaan ini menggerakkan barang milik badan
 *    usaha lain, jadi sebabnya harus terbaca oleh yang menindak.
 *  - Nilai yang tampil ditandai **taksiran** — harga final memakai kontrak internal.
 */
import KNDatePicker from "@/components/KNDatePicker";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeftRight, Plus, Trash2 } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import FormModal from "../../components/FormModal";
import axios, { API } from "../../services/apiClient";
import KNSelect from "../../components/KNSelect";
import { formatCurrency, formatQty, mulMoney, sumMoney } from "../../utils/formatters";
import { apiText, createInternalRequest, productAvailability } from "./internalRequestsApi";
import ProductSelect from "../../components/ProductSelect";
import DecimalInput from "../../components/DecimalInput";
import { useBarangDikenal } from "../../hooks/useKatalog";

export default function InternalRequestCreateModal({
  open, prefillProductId = "", prefillQty = "", onClose, onCreated,
}) {
  const [lines, setLines] = useState([]);
  const [pick, setPick] = useState("");
  const [products, ingatBarang] = useBarangDikenal(lines.map((l) => l.product_id));   // G5-D — barang dicari di server
  const [reason, setReason] = useState("");
  const [neededDate, setNeededDate] = useState("");
  const [notes, setNotes] = useState("");
  const [orders, setOrders] = useState([]);
  const [orderId, setOrderId] = useState("");
  const [avail, setAvail] = useState({});          // product_id -> ketersediaan
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const loadAvail = useCallback(async (pid) => {
    if (!pid || avail[pid]) return;
    try {
      const a = await productAvailability(pid);
      setAvail((prev) => ({ ...prev, [pid]: a }));
    } catch { /* isyarat opsional — jangan mematikan formulir */ }
  }, [avail]);

  useEffect(() => {
    if (!open) return;
    (async () => {
      try {
        const so = await axios.get(`${API}/sales-orders`, { params: { limit: 50 } }).catch(() => ({ data: [] }));
        const soRows = Array.isArray(so.data) ? so.data : (so.data?.items || []);
        setOrders(soRows.filter((s) => !["cancelled", "completed"].includes(s.status)));
      } catch (e) { setErr(apiText(e, "Gagal memuat data master.")); }
    })();
  }, [open]);

  // Prefill dari papan stok: produknya sudah jelas, tinggal jumlah & alasan.
  useEffect(() => {
    if (!open) return;
    if (prefillProductId) {
      setLines([{ product_id: prefillProductId, quantity: prefillQty || "", notes: "" }]);
      loadAvail(prefillProductId);
    } else {
      setLines([]);
    }
    setReason(""); setNeededDate(""); setNotes(""); setOrderId(""); setErr("");
  }, [open, prefillProductId, prefillQty]); // eslint-disable-line

  const orderOptions = useMemo(() => [
    { value: "", label: "Tanpa pesanan (stok sendiri)" },
    ...orders.map((s) => ({ value: s.id, label: `${s.number} · ${s.customer_name || ""}` })),
  ], [orders]);

  const prodOf = (pid) => products.find((p) => p.id === pid) || {};

  function addLine() {
    if (!pick) return;
    if (lines.some((l) => l.product_id === pick)) { setErr("Barang itu sudah ada di daftar."); return; }
    setLines([...lines, { product_id: pick, quantity: "", notes: "" }]);
    loadAvail(pick);
    setPick(""); setErr("");
  }

  const estTotal = sumMoney(lines.map((l) => {
    const p = prodOf(l.product_id);
    return mulMoney(p.price, l.quantity);   // harga jual, sama dengan taksiran di dokumennya (server)
  }));

  async function submit() {
    if (lines.length === 0) { setErr("Tambahkan minimal satu barang."); return; }
    if (lines.some((l) => !(Number(l.quantity) > 0))) { setErr("Isi jumlah setiap barang (lebih dari 0)."); return; }
    if (reason.trim().length < 5) { setErr("Alasan wajib diisi minimal 5 huruf, supaya yang memutuskan tahu sebabnya."); return; }
    setBusy(true); setErr("");
    try {
      const doc = await createInternalRequest({
        items: lines.map((l) => ({ product_id: l.product_id, quantity: Number(l.quantity), notes: l.notes })),
        reason: reason.trim(),
        needed_date: neededDate,
        notes,
        source_order_id: orderId,
      });
      onCreated?.(doc);
    } catch (e) {
      setErr(apiText(e, "Gagal mengajukan permintaan internal."));
    } finally { setBusy(false); }
  }

  if (!open) return null;

  // Fase 3 · P3 (L-03, prasyarat D-27 P7) — `.modal-card` buatan sendiri → FormModal baku: layar penuh 1 kolom di HP,
  // Esc/latar aman (INV-UI-01/10), galat di kaki pop-up dekat tombol Ajukan. Isian & aturan tidak berubah.
  return (
    <FormModal open onClose={onClose} size="md" icon={ArrowLeftRight} testId="pin-create-modal"
      title="Minta barang dari PT lain" busy={busy} error={err} onSubmit={submit}
      footer={(
        <div className="flex items-center justify-end gap-2">
          <Button onClick={onClose} disabled={busy} testId="pin-create-cancel">Batal</Button>
          <Button jenis="utama" type="submit" sibuk={busy} testId="pin-create-submit">Ajukan permintaan</Button>
        </div>
      )}>
        <div className="space-y-3">
          <p className="text-fs-14 text-kn-text-2">Permintaan ini diputuskan Admin Sales atau manajer. Mereka memilih PT sumbernya, dan Anda dikabari hasilnya.</p>

          <div>
            <label className="field-label">Tambah barang <span className="text-kn-danger-text">*</span> <span className="font-normal text-kn-text-2">(min. 1 barang)</span></label>
            <div className="flex gap-2">
              <div className="min-w-0 flex-1">
                <ProductSelect triggerTestId="pin-product-pick" value={pick} label="Pilih barang…"
                  onSelect={(p) => { ingatBarang(p); setPick(p.id); loadAvail(p.id); }} />
              </div>
              <Button testId="pin-add-line" icon={Plus} onClick={addLine}>Tambah</Button>
            </div>
          </div>

          {lines.length > 0 && (
            <div className="rounded-lg border border-kn-divider overflow-hidden" data-testid="pin-lines">
              {/* UAT 24 Okt (audit UI tahap 2) — di HP grid 4 kolom memotong nama & SKU; < 640px baris jadi dua tingkat
                  (nama penuh di atas; jumlah + satuan · catatan · hapus di bawah), kepala kolom disembunyikan. */}
              <div className="hidden grid-cols-[1.6fr_130px_1fr_48px] bg-kn-neutral-soft px-2.5 py-1.5 text-fs-12 font-bold text-kn-text-2 sm:grid">
                <span>Barang</span><span className="text-right">Jumlah *</span><span>Catatan</span><span />
              </div>
              {lines.map((l, i) => {
                const p = prodOf(l.product_id);
                const a = avail[l.product_id];
                const other = a?.other_entities_available ?? null;
                const tooMuch = other !== null && Number(l.quantity) > Number(other);
                return (
                  <div key={l.product_id} data-testid={`pin-line-${l.product_id}`}
                       className="grid grid-cols-[1fr_1fr_48px] items-center gap-1 border-t border-kn-divider px-2.5 py-2 sm:grid-cols-[1.6fr_130px_1fr_48px]">
                    <div className="col-span-3 min-w-0 sm:col-span-1">
                      <p className="text-fs-12 font-semibold break-words sm:truncate">{p.name || l.product_id}</p>
                      <p className="text-fs-12 text-kn-text-2">
                        {p.sku}{a ? ` · tersedia di PT lain: ${formatQty(other)} ${p.base_unit || ""}` : ""}
                      </p>
                      {tooMuch && (
                        <p data-testid={`pin-line-warn-${l.product_id}`} className="text-fs-12 font-semibold text-kn-warning-text">
                          Jumlah melebihi yang tersedia di PT lain ({formatQty(other)}), sisanya perlu dibeli ke supplier.
                        </p>
                      )}
                    </div>
                    <div className="relative">
                      <DecimalInput data-testid={`pin-qty-${l.product_id}`} min="0" aria-label="Jumlah"
                        className={`field text-right ${p.base_unit ? "pr-12" : ""}`} value={l.quantity}
                        onChange={(v) => setLines(lines.map((x, ix) => ix === i ? { ...x, quantity: v } : x))} />
                      {p.base_unit && <span className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-fs-12 font-semibold text-kn-text-2">{p.base_unit}</span>}
                    </div>
                    <input data-testid={`pin-note-${l.product_id}`} className="field" value={l.notes} aria-label="Catatan"
                      placeholder="Catatan"
                      onChange={(e) => setLines(lines.map((x, ix) => ix === i ? { ...x, notes: e.target.value } : x))} />
                    <IconButton icon={Trash2} label="Hapus baris" testId={`pin-del-${l.product_id}`} onClick={() => setLines(lines.filter((_, ix) => ix !== i))} />
                  </div>
                );
              })}
              <div className="flex items-center justify-between border-t border-kn-divider bg-kn-neutral-soft px-2.5 py-2">
                <span className="text-fs-12 text-kn-text-2">
                  Perkiraan nilai. Harga akhir mengikuti kontrak antar-PT.
                </span>
                <span data-testid="pin-est-total" className="text-fs-14 font-bold tabular-nums">
                  {formatCurrency(estTotal)}
                </span>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="field-label">
                Alasan <span className="text-kn-danger-text">*</span>
              </label>
              <input data-testid="pin-reason" className="field" value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="mis. stok kosong, pesanan pelanggan menunggu…" />
            </div>
            <div>
              <label className="field-label">Dibutuhkan sebelum</label>
              <KNDatePicker data-testid="pin-needed-date" value={neededDate} onChange={setNeededDate} />
            </div>
            <div>
              <label className="field-label">Untuk pesanan</label>
              <KNSelect data-testid="pin-order" className="field" value={orderId}
                onValueChange={setOrderId} options={orderOptions} placeholder="Tanpa pesanan" />
            </div>
            <div>
              <label className="field-label">Catatan</label>
              <input data-testid="pin-notes" className="field" value={notes}
                onChange={(e) => setNotes(e.target.value)} placeholder="Boleh kosong" />
            </div>
          </div>
        </div>
    </FormModal>
  );
}
