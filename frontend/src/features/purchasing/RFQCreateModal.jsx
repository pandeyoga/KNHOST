import { useEffect, useMemo, useState } from "react";
import KNDatePicker from "@/components/KNDatePicker";
import axios, { API } from "../../services/apiClient";
import { Plus, Trash2 } from "lucide-react";
import { apiErrorText } from "../../utils/apiError";
import Button, { IconButton } from "../../components/Button";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import { productColorText } from "../../components/ProductColorChip";
import { Isian } from "./daftarBagian";
import GroupEntityBadge, { isGroupEntityPartner } from "../../components/GroupEntityBadge";

/**
 * RFQCreateModal (Fase 6.1) — buat RFQ dari PR approved atau manual,
 * lalu undang beberapa supplier untuk memberi penawaran.
 */
export default function RFQCreateModal({ open, selectedEntity, onClose, onCreated, onError }) {
  const [source, setSource] = useState("manual");
  const [title, setTitle] = useState("");
  const [warehouseId, setWarehouseId] = useState("");
  const [prId, setPrId] = useState("");
  const [neededBy, setNeededBy] = useState("");
  const [dueDate, setDueDate] = useState("");
  const [rows, setRows] = useState([{ product_id: "", quantity: "", unit: "meter" }]);
  const [supplierIds, setSupplierIds] = useState([]);
  const [products, setProducts] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const [warehouses, setWarehouses] = useState([]);
  const [prs, setPrs] = useState([]);
  const [busy, setBusy] = useState(false);
  const [memuat, setMemuat] = useState(true);   // pilihan belum ada selama daftar dimuat: kotaknya dikunci, bukan terbuka kosong
  // Fase 3 · P5 (L-03) — galat validasi/simpan tampil DI pop-up (dulu dikirim ke bilah halaman di belakang lapisan).
  const [err, setErr] = useState("");

  useEffect(() => {
    if (!open) { reset(); return; }
    setMemuat(true);
    (async () => {
      try {
        const [p, s, w, pr] = await Promise.all([
          axios.get(`${API}/products`),
          axios.get(`${API}/suppliers`),
          axios.get(`${API}/warehouses`),
          axios.get(`${API}/purchase-requisitions`, { params: { status: "approved" } }).catch(() => ({ data: { items: [] } })),
        ]);
        setProducts(Array.isArray(p.data) ? p.data : []);
        setSuppliers(Array.isArray(s.data) ? s.data : []);
        setWarehouses(Array.isArray(w.data) ? w.data : []);
        const prItems = Array.isArray(pr.data) ? pr.data : (pr.data?.items || []);
        setPrs(prItems.filter((x) => x.status === "approved" && !x.po_id));
      } catch (e) { setErr("Data pendukung tidak bisa dimuat."); onError?.("Data pendukung tidak bisa dimuat."); }
      finally { setMemuat(false); }
    })();
  }, [open]); // eslint-disable-line

  function reset() {
    setSource("manual"); setTitle(""); setWarehouseId(""); setPrId(""); setNeededBy(""); setDueDate(""); setErr("");
    setRows([{ product_id: "", quantity: "", unit: "meter" }]); setSupplierIds([]);
  }

  const selectedPr = useMemo(() => prs.find((p) => p.id === prId), [prs, prId]);
  const productOptions = useMemo(() => products.map((p) => ({ value: p.id, label: `${p.sku} — ${p.name}${productColorText(p) ? ` · ${productColorText(p)}` : ""}` })), [products]);
  const warehouseOptions = useMemo(() => warehouses.map((w) => ({ value: w.id, label: w.name })), [warehouses]);
  const prOptions = useMemo(() => prs.map((p) => ({ value: p.id, label: `${p.number} · ${(p.items || []).length} barang` })), [prs]);

  function setRow(i, patch) { setRows((rs) => rs.map((r, idx) => (idx === i ? { ...r, ...patch } : r))); }
  function addRow() { setRows((rs) => [...rs, { product_id: "", quantity: "", unit: "meter" }]); }
  function delRow(i) { setRows((rs) => rs.filter((_, idx) => idx !== i)); }
  function toggleSupplier(id) {
    setSupplierIds((ids) => (ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]));
  }

  async function submit() {
    if (!warehouseId) { setErr("Pilih gudang tujuan."); return; }
    if (supplierIds.length === 0) { setErr("Undang paling sedikit satu pemasok."); return; }
    let items = [];
    if (source === "manual") {
      items = rows.filter((r) => r.product_id && Number(r.quantity) > 0)
        .map((r) => ({ product_id: r.product_id, quantity: Number(r.quantity), unit: r.unit || "meter" }));
      if (items.length === 0) { setErr("Isi paling sedikit satu barang dan jumlahnya."); return; }
    } else if (!prId) { setErr("Pilih permintaan asalnya."); return; }

    setBusy(true); setErr("");
    try {
      const body = {
        source, pr_id: source === "pr" ? prId : "", title,
        entity_id: (selectedEntity && selectedEntity !== "all") ? selectedEntity : "",
        warehouse_id: warehouseId, items, supplier_ids: supplierIds, needed_by_date: neededBy, due_date: dueDate,
      };
      const r = await axios.post(`${API}/rfqs`, body);
      onCreated?.(r.data);
    } catch (e) {
      setErr(apiErrorText(e, "RFQ tidak bisa dibuat."));
    } finally { setBusy(false); }
  }

  if (!open) return null;

  // Fase 3 · P5 (L-03) — dulu `modal-overlay`/`modal-card` buatan sendiri (latar menutup walau dropdown terbuka,
  // tanpa Esc berlapis); kini FormModal baku — layar penuh 1 kolom di HP, tombol Buat RFQ selalu terlihat.
  return (
    <FormModal open={open} onClose={onClose} title="Buat RFQ" size="lg"
      subtitle="Pilih barangnya, lalu undang beberapa pemasok untuk menawar"
      testId="rfq-create-modal" onSubmit={submit} submitLabel="Buat RFQ"
      submitTestId="rfq-submit" cancelTestId="rfq-create-close" busy={busy} error={err}>
        <div className="space-y-3">
          {/* UAT 24 Okt (audit UI tahap 2) — G4-06: pemilih sumber memakai tab standar (bukan
              segmented #0058CC buatan sendiri). G4-03: grid 1 kolom di HP. */}
          <div className="tab-bar !mb-0" role="tablist" aria-label="Asal barang RFQ">
            <button type="button" role="tab" aria-selected={source === "manual"} data-testid="rfq-source-manual"
              onClick={() => setSource("manual")} className={`tab-button ${source === "manual" ? "active" : ""}`}>Pilih barang</button>
            <button type="button" role="tab" aria-selected={source === "pr"} data-testid="rfq-source-pr"
              onClick={() => setSource("pr")} className={`tab-button ${source === "pr" ? "active" : ""}`}>Dari permintaan disetujui</button>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Isian label="Judul"><input data-testid="rfq-title-input" value={title} onChange={(e) => setTitle(e.target.value)} className="field" placeholder="Boleh kosong, contoh: kain triwulan 1" /></Isian>
            <Isian label="Gudang tujuan *"><KNSelect value={warehouseId} onValueChange={setWarehouseId} options={warehouseOptions} className="field" disabled={memuat} placeholder={memuat ? "Memuat…" : "Pilih gudang"} data-testid="rfq-warehouse-select" /></Isian>
          </div>

          {source === "pr" ? (
            <Isian label="Permintaan pembelian (disetujui) *">
              {prs.length === 0 ? (
                <p className="text-fs-14 text-kn-text-2" data-testid="rfq-no-pr">{memuat ? "Memuat permintaan…" : "Tidak ada permintaan disetujui yang belum jadi PO."}</p>
              ) : (
                <KNSelect value={prId} onValueChange={setPrId} options={prOptions} className="field" placeholder="Pilih permintaan" data-testid="rfq-pr-select" />
              )}
              {selectedPr && (
                <div className="mt-2 text-fs-14" data-testid="rfq-pr-items">
                  {(selectedPr.items || []).map((it, i) => (
                    <div key={i} className="flex justify-between border-b border-kn-row py-1.5"><span>{it.sku || it.description}</span><span className="tabular-nums">{it.quantity} {it.unit}</span></div>
                  ))}
                </div>
              )}
            </Isian>
          ) : (
            <div>
              <span className="field-label">Barang *</span>
              <div className="space-y-2">
                {rows.map((r, i) => (
                  <div key={i} className="grid grid-cols-[1fr_80px_44px] gap-2 max-sm:border-b max-sm:border-kn-row max-sm:pb-2 sm:grid-cols-[1fr_110px_60px_36px]" data-testid={`rfq-item-row-${i}`}>
                    <div className="col-span-3 min-w-0 sm:col-span-1">
                      <KNSelect value={r.product_id} onValueChange={(v) => { const p = products.find((x) => x.id === v); setRow(i, { product_id: v, unit: p?.base_unit || "meter" }); }} options={productOptions} className="field" disabled={memuat} placeholder={memuat ? "Memuat…" : "Pilih barang"} searchable aria-label={`Produk barang ${i + 1}`} data-testid={`rfq-item-product-${i}`} />
                    </div>
                    <input type="number" min="0" value={r.quantity} onChange={(e) => setRow(i, { quantity: e.target.value })} className="field text-right" placeholder="0" aria-label={`Jumlah barang ${i + 1}`} data-testid={`rfq-item-qty-${i}`} />
                    <span className="flex items-center text-fs-14" data-testid={`rfq-item-unit-${i}`} title="Satuan mengikuti data barang">{r.unit || "—"}</span>
                    <IconButton icon={Trash2} label={`Hapus barang ${i + 1}`} disabled={rows.length === 1} onClick={() => delRow(i)} />
                  </div>
                ))}
              </div>
              <Button kecil className="mt-2" icon={Plus} testId="rfq-add-item" onClick={addRow}>Tambah barang</Button>
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Isian label="Batas waktu penawaran"><KNDatePicker data-testid="rfq-due-date" value={dueDate} onChange={setDueDate} /></Isian>
            <Isian label="Barang dibutuhkan sebelum"><KNDatePicker data-testid="rfq-needed-date" value={neededBy} onChange={setNeededBy} /></Isian>
          </div>

          <div>
            <span className="field-label">Undang pemasok * ({supplierIds.length} dipilih)</span>
            {suppliers.some(isGroupEntityPartner) && (
              <p className="mb-1 text-fs-14 text-kn-text-2" data-testid="rfq-group-entity-hint">
                PT di dalam grup tidak ikut menawar; harganya diatur di menu Antar PT.
              </p>
            )}
            <div className="grid grid-cols-1 gap-1.5 max-h-[200px] overflow-y-auto sm:grid-cols-2 sm:max-h-[160px]" data-testid="rfq-supplier-list">
              {suppliers.map((sup) => {
                // FASE E-7 (E7.2) — badan usaha grup TIDAK menawar: harganya diatur
                // kontrak internal. Kotak centangnya dimatikan + diberi lencana supaya
                // alasannya terbaca, bukan sekadar tidak bisa diklik.
                const isGroup = isGroupEntityPartner(sup);
                return (
                  <label key={sup.id} data-testid={`rfq-supplier-${sup.id}`}
                    title={isGroup ? `${sup.name} adalah PT di dalam grup. Pakai menu Antar PT.` : undefined}
                    className={`flex min-h-[32px] items-center gap-2 rounded-md px-2 text-fs-14 max-sm:min-h-[44px] ${isGroup ? "cursor-not-allowed text-kn-text-2" : "cursor-pointer hover:bg-kn-side"}`}>
                    <input type="checkbox" className="h-4 w-4 accent-kn-action" disabled={isGroup} checked={supplierIds.includes(sup.id)}
                      onChange={() => !isGroup && toggleSupplier(sup.id)} />
                    <span className="min-w-0 flex-1 truncate" title={sup.name}>{sup.name}</span>
                    {isGroup && <GroupEntityBadge partner={sup} className="shrink-0" />}
                  </label>
                );
              })}
            </div>
          </div>
        </div>
    </FormModal>
  );
}
