import { useEffect, useMemo, useState } from "react";
import KNDatePicker from "@/components/KNDatePicker";
import MoneyInput from "@/components/MoneyInput";
import axios, { API } from "../../services/apiClient";
import { PackagePlus } from "lucide-react";
import useIntentKey from "../../hooks/useIntentKey";
import FormModal from "../../components/FormModal";
import { formatCurrency, formatQty, isMasked, NOMINAL_MASK } from "../../utils/formatters";
import KNSelect from "../../components/KNSelect";
import ResponsiveTable from "../../components/ResponsiveTable";
import { Angka, DaftarNilai, Isian, Samping } from "./daftarBagian";
import { AlasanPO, useAlasanPO } from "./AlasanLebih";

/** Tarik sebagian barang dari kontrak → menjadi PO biasa. Harga boleh beda dari kontrak asal beralasan; menarik lebih dari sisanya
 *  boleh, tetapi PO-nya wajib disetujui dulu (server yang menegakkan). */
export default function CallOffModal({ open, blanket, onClose, onCreated }) {
  const [rows, setRows] = useState({});           // product_id -> { qty, price }
  const [warehouseId, setWarehouseId] = useState("");
  const [eta, setEta] = useState("");
  const [notes, setNotes] = useState("");
  const [overrideReason, setOverrideReason] = useState("");
  const [routeReason, setRouteReason] = useState("");
  const [warehouses, setWarehouses] = useState([]);
  const [busy, setBusy] = useState(false);
  const alasan = useAlasanPO();
  // Fase 3 · P5 (L-03) — galat validasi/simpan tampil DI pop-up (dulu ke bilah halaman di belakang lapisan).
  const [err, setErr] = useState("");

  const items = useMemo(() => (blanket?.contract_items || []), [blanket]);

  useEffect(() => {
    if (!open) { reset(); return; }
    setWarehouseId(blanket?.warehouse_id || "");
    (async () => {
      try {
        const w = await axios.get(`${API}/warehouses`);
        setWarehouses(Array.isArray(w.data) ? w.data : []);
      } catch (e) { /* warehouse opsional; default ikut kontrak */ }
    })();
  }, [open]); // eslint-disable-line

  function reset() {
    setRows({}); setWarehouseId(""); setEta(""); setNotes(""); setOverrideReason(""); setRouteReason(""); setErr(""); alasan.kosongkan();
  }

  const warehouseOptions = useMemo(
    () => warehouses.map((w) => ({ value: w.id, label: `${w.name}${w.code ? ` (${w.code})` : ""}` })), [warehouses]);

  function setRow(pid, patch) {
    setRows((rs) => ({ ...rs, [pid]: { ...(rs[pid] || {}), ...patch } }));
  }

  // G2-D — harga kontrak disamarkan untuk akun ini: nilainya tidak dihitung di layar (server memakai harga kontraknya).
  const tertutup = items.some((it) => isMasked(it.contract_price)) || isMasked(blanket?.value_remaining);
  // Baris terisi, harga yang berbeda dari kontrak, dan penarikan yang melebihi sisa.
  const analysis = useMemo(() => {
    const picked = [];
    let hasOverride = false;
    let qtyOverItems = [];
    let totalValue = 0;
    for (const it of items) {
      const r = rows[it.product_id];
      const qty = Number(r?.qty) || 0;
      if (qty <= 0) continue;
      const cprice = Number(it.contract_price) || 0;
      const price = r?.price === "" || r?.price === undefined ? cprice : Number(r.price) || 0;
      if (Math.abs(price - cprice) > 0.01) hasOverride = true;
      const rem = Number(it.remaining_qty ?? 0);
      if (qty > rem + 1e-6) qtyOverItems.push(`${it.sku} (minta ${formatQty(qty)}, sisa ${formatQty(rem)})`);
      totalValue += qty * price;
      picked.push({ product_id: it.product_id, quantity: qty, price, unit: it.unit || "" });
    }
    const valueRemaining = Number(blanket?.value_remaining ?? 0);
    const cap = Number(blanket?.contract_value_cap ?? 0);
    const valueOver = cap > 0 && totalValue > valueRemaining + 1e-6;
    const overCall = qtyOverItems.length > 0 || valueOver;
    return { picked, hasOverride, qtyOverItems, valueOver, overCall, totalValue, valueRemaining };
  }, [items, rows, blanket]);

  const niat = useIntentKey("tarik-kontrak");   // tekan lagi sesudah jaringan putus = tarikan yang sama
  async function submit() {
    if (analysis.picked.length === 0) { setErr("Isi jumlah yang ditarik, minimal satu barang."); return; }
    if (analysis.hasOverride && !overrideReason.trim()) {
      setErr("Isi alasan harga berbeda dari kontrak."); return;
    }
    setBusy(true); setErr("");
    try {
      const body = {
        items: analysis.picked.map((b) => ({
          product_id: b.product_id, quantity: b.quantity, unit: b.unit, price: b.price, discount_percent: 0,
        })),
        warehouse_id: warehouseId || "",
        expected_delivery_date: eta,
        notes,
        price_override_reason: overrideReason.trim(),
        route_reason: routeReason.trim(), ...alasan.kirim,
      };
      const r = await niat.send(body, (kunci) => axios.post(`${API}/purchase-orders/${blanket.id}/call-off`, body, { headers: { "Idempotency-Key": kunci } }));
      onCreated?.(r.data);
    } catch (e) {
      setErr(alasan.galat(e, "PO penarikan tidak bisa dibuat."));
    } finally { setBusy(false); }
  }

  if (!open || !blanket) return null;

  const kolom = [
    { key: "barang", header: "Barang", mobile: "title", lebar: 240, render: (it) => <><b>{it.product_name || it.sku}</b>{it.product_name && <Samping>{it.sku}</Samping>}</> },
    { key: "sisa", header: "Sisa", align: "right", render: (it) => <span className={Number(it.remaining_qty ?? 0) <= 0 ? "text-kn-warning-text" : ""}>{formatQty(it.remaining_qty ?? 0)} {it.unit}</span> },
    { key: "qty", header: "Ditarik", align: "right",
      render: (it) => <span className="inline-flex items-center gap-1.5"><Angka testId={`calloff-qty-${it.product_id}`} label={`Jumlah ditarik ${it.sku || ""}`} placeholder="0"
        value={rows[it.product_id]?.qty ?? ""} onChange={(v) => setRow(it.product_id, { qty: v })} />{it.unit}</span> },
    { key: "harga", header: "Harga", align: "right",
      render: (it) => <MoneyInput value={rows[it.product_id]?.price ?? it.contract_price} onChange={(v) => setRow(it.product_id, { price: v })}
        className="field !w-32 text-right" placeholder={`${it.contract_price}`} testId={`calloff-price-${it.product_id}`} /> },
  ];

  return (
    <FormModal open={open} onClose={onClose} title="Tarik barang dari kontrak" icon={PackagePlus} size="lg"
      subtitle={`${blanket.po_number}, ${blanket.supplier_name}`} testId="calloff-modal" onSubmit={submit} submitTestId="calloff-submit" cancelTestId="calloff-close"
      submitLabel={busy ? "Menyimpan…" : "Buat PO penarikan"} busy={busy} error={err}>
      <div className="space-y-4">
        <ResponsiveTable testId="calloff-items" rows={items} rowKey="product_id" columns={kolom} rowTestId={(it) => `calloff-row-${it.product_id}`} />
        {analysis.overCall && (
          <div data-testid="calloff-overcall-warning" className="notice-bar warning"><span>
            Penarikan ini melebihi sisa kontrak, jadi PO-nya wajib disetujui dulu.
            {analysis.qtyOverItems.length > 0 && ` Jumlah: ${analysis.qtyOverItems.join("; ")}.`}
            {analysis.valueOver && ` Nilai: diminta ${formatCurrency(analysis.totalValue)}, sisa ${formatCurrency(analysis.valueRemaining)}.`}
          </span></div>
        )}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {analysis.hasOverride && (
            <Isian label="Alasan harga berbeda dari kontrak *" className="sm:col-span-2">
              <input data-testid="calloff-override-reason" value={overrideReason} onChange={(e) => setOverrideReason(e.target.value)} className="field w-full"
                placeholder="Contoh: harga pasar naik, sudah dinego ulang" /></Isian>
          )}
          <Isian label="Gudang penerima"><KNSelect value={warehouseId} onValueChange={setWarehouseId} options={warehouseOptions} className="field w-full"
            placeholder="Sama dengan kontrak" data-testid="calloff-warehouse-select" /></Isian>
          <Isian label="Perkiraan datang"><KNDatePicker data-testid="calloff-eta" value={eta} onChange={setEta} /></Isian>
          <Isian label="Alasan membeli jadi" className="sm:col-span-2"><input data-testid="calloff-route-reason" value={routeReason} className="field w-full"
            onChange={(e) => setRouteReason(e.target.value)} placeholder="Wajib bila barangnya biasa dibuat di makloon" /></Isian>
          <Isian label="Catatan" className="sm:col-span-2"><textarea data-testid="calloff-notes" value={notes} onChange={(e) => setNotes(e.target.value)} className="field w-full" rows="2" /></Isian>
        </div>
        <AlasanPO alasan={alasan} testId="calloff" />
        <DaftarNilai testId="calloff-summary" isi={[["Nilai penarikan", formatCurrency(tertutup ? NOMINAL_MASK : analysis.totalValue), "calloff-total"], ["Sisa nilai kontrak", formatCurrency(tertutup ? NOMINAL_MASK : analysis.valueRemaining)]]} />
      </div>
    </FormModal>
  );
}
