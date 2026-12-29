import { useEffect, useMemo, useState } from "react";
import KNDatePicker from "@/components/KNDatePicker";
import axios, { API } from "../../services/apiClient";
import { Plus, Trash2 } from "lucide-react";
import { apiErrorText } from "../../utils/apiError";
import Button, { IconButton } from "../../components/Button";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import { Isian } from "./daftarBagian";
import GroupEntityBadge, { isGroupEntityPartner } from "../../components/GroupEntityBadge";
import ProductSelect from "../../components/ProductSelect";
import PageTabs from "../../components/PageTabs";
import DecimalInput from "../../components/DecimalInput";
import SiteSelect from "../../components/SiteSelect";
import useIntentKey from "../../hooks/useIntentKey";
import { formatDate, formatQty } from "../../utils/formatters";

/**
 * RFQCreateModal (Fase 6.1) — buat RFQ dari PR approved atau manual,
 * lalu undang beberapa supplier untuk memberi penawaran.
 */
export default function RFQCreateModal({ open, selectedEntity, onClose, onCreated, onError }) {
  const [source, setSource] = useState("manual");
  const [title, setTitle] = useState("");
  const [siteId, setSiteId] = useState("");
  const [routeReason, setRouteReason] = useState("");
  const niat = useIntentKey("rfq");
  const [prId, setPrId] = useState("");
  const [neededBy, setNeededBy] = useState("");
  const [dueDate, setDueDate] = useState("");
  const [rows, setRows] = useState([{ product_id: "", quantity: "", unit: "" }]);
  const [supplierIds, setSupplierIds] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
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
        const [s, pr] = await Promise.all([
          axios.get(`${API}/suppliers`),
          axios.get(`${API}/purchase-requisitions`, { params: { status: "approved" } }).catch(() => ({ data: { items: [] } })),
        ]);
        setSuppliers((Array.isArray(s.data) ? s.data : []).filter((x) => x.status !== "inactive"));
        const prItems = Array.isArray(pr.data) ? pr.data : (pr.data?.items || []);
        setPrs(prItems.filter((x) => x.status === "approved" && !x.po_id));
      } catch (e) { setErr("Data pendukung tidak bisa dimuat."); onError?.("Data pendukung tidak bisa dimuat."); }
      finally { setMemuat(false); }
    })();
  }, [open]); // eslint-disable-line

  function reset() {
    setSource("manual"); setTitle(""); setSiteId(""); setRouteReason(""); setPrId(""); setNeededBy(""); setDueDate(""); setErr("");
    setRows([{ product_id: "", quantity: "", unit: "" }]); setSupplierIds([]);
  }

  const selectedPr = useMemo(() => prs.find((p) => p.id === prId), [prs, prId]);
  // PP-07 — lokasi dan tanggal butuh ikut permintaannya; masih bisa diganti, dan bedanya disebut.
  const pilihPr = (id) => { const p = prs.find((x) => x.id === id); setPrId(id); setSiteId(p?.ship_to_site_id || ""); setNeededBy(String(p?.needed_by_date || "").slice(0, 10)); };
  const beda = selectedPr ? [siteId && siteId !== (selectedPr.ship_to_site_id || "") && `lokasinya ${selectedPr.ship_to_site_name || selectedPr.warehouse_name}`,
    neededBy !== String(selectedPr.needed_by_date || "").slice(0, 10) && selectedPr.needed_by_date && `dibutuhkan ${formatDate(selectedPr.needed_by_date)}`].filter(Boolean) : [];
  const prOptions = useMemo(() => prs.map((p) => ({ value: p.id, label: `${p.number} · ${(p.items || []).length} barang` })), [prs]);

  function setRow(i, patch) { setRows((rs) => rs.map((r, idx) => (idx === i ? { ...r, ...patch } : r))); }
  function addRow() { setRows((rs) => [...rs, { product_id: "", quantity: "", unit: "" }]); }
  function delRow(i) { setRows((rs) => rs.filter((_, idx) => idx !== i)); }
  function toggleSupplier(id) {
    setSupplierIds((ids) => (ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]));
  }

  async function submit() {
    if (!siteId && !(source === "pr" && selectedPr?.warehouse_id)) { setErr("Pilih lokasi kirim."); return; }
    if (supplierIds.length === 0) { setErr("Undang paling sedikit satu pemasok."); return; }
    let items = [];
    if (source === "manual") {
      items = rows.filter((r) => r.product_id && Number(r.quantity) > 0)
        .map((r) => ({ product_id: r.product_id, quantity: Number(r.quantity), unit: r.unit || "" }));
      if (items.length === 0) { setErr("Isi paling sedikit satu barang dan jumlahnya."); return; }
    } else if (!prId) { setErr("Pilih permintaan asalnya."); return; }

    setBusy(true); setErr("");
    try {
      const body = {
        source, pr_id: source === "pr" ? prId : "", title,
        entity_id: (selectedEntity && selectedEntity !== "all") ? selectedEntity : "",
        ship_to_site_id: siteId, route_reason: routeReason.trim(), items, supplier_ids: supplierIds, needed_by_date: neededBy, due_date: dueDate,
      };
      const r = await niat.send(body, (kunci) => axios.post(`${API}/rfqs`, body, { headers: { "Idempotency-Key": kunci } }));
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
          <PageTabs value={source} onChange={setSource} ariaLabel="Asal barang RFQ" className="!mb-0" tabs={[
            { key: "manual", label: "Pilih barang", testId: "rfq-source-manual" },
            { key: "pr", label: "Dari permintaan disetujui", testId: "rfq-source-pr" },
          ]} />

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Isian label="Judul"><input data-testid="rfq-title-input" value={title} onChange={(e) => setTitle(e.target.value)} className="field" placeholder="Boleh kosong, contoh: kain triwulan 1" /></Isian>
            <SiteSelect testId="rfq-site" value={siteId} onChange={setSiteId} entityId={selectedEntity !== "all" ? selectedEntity : ""} />
          </div>

          {source === "pr" ? (
            <Isian label="Permintaan pembelian (disetujui) *">
              {prs.length === 0 ? (
                <p className="text-fs-14 text-kn-text-2" data-testid="rfq-no-pr">{memuat ? "Memuat permintaan…" : "Tidak ada permintaan disetujui yang belum jadi PO."}</p>
              ) : (
                <KNSelect value={prId} onValueChange={pilihPr} options={prOptions} className="field" placeholder="Pilih permintaan" data-testid="rfq-pr-select" />
              )}
              {selectedPr && (
                <div className="mt-2 text-fs-14" data-testid="rfq-pr-items">
                  {(selectedPr.items || []).map((it, i) => (
                    <div key={i} className="flex justify-between border-b border-kn-row py-1.5"><span>{it.sku || it.description}</span><span className="tabular-nums">{formatQty(it.quantity)} {it.unit}</span></div>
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
                      <ProductSelect value={r.product_id} label="Pilih barang" triggerTestId={`rfq-item-product-${i}`}
                        onSelect={(p) => setRow(i, { product_id: p.id, unit: p.base_unit || "meter" })} />
                    </div>
                    <DecimalInput min="0" value={r.quantity} onChange={(v) => setRow(i, { quantity: v })} className="field text-right" placeholder="0" aria-label={`Jumlah barang ${i + 1}`} data-testid={`rfq-item-qty-${i}`} />
                    <span className="flex items-center text-fs-14" data-testid={`rfq-item-unit-${i}`} title="Satuan mengikuti data barang">{r.unit || "—"}</span>
                    <IconButton icon={Trash2} label={`Hapus barang ${i + 1}`} disabled={rows.length === 1} onClick={() => delRow(i)} />
                  </div>
                ))}
              </div>
              <Button kecil className="mt-2" icon={Plus} testId="rfq-add-item" onClick={addRow}>Tambah barang</Button>
              <Isian label="Alasan membeli jadi" className="mt-3"><input data-testid="rfq-route-reason" className="field" value={routeReason} onChange={(e) => setRouteReason(e.target.value)} placeholder="Wajib bila barangnya juga bisa dibuat di makloon" /></Isian>
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Isian label="Batas waktu penawaran"><KNDatePicker data-testid="rfq-due-date" value={dueDate} onChange={setDueDate} /></Isian>
            <Isian label="Barang dibutuhkan sebelum"><KNDatePicker data-testid="rfq-needed-date" value={neededBy} onChange={setNeededBy} /></Isian>
          </div>

          {beda.length > 0 && <p className="notice-bar warning" data-testid="rfq-beda-permintaan"><span>Beda dari permintaannya: di {selectedPr.number} {beda.join(", ")}.</span></p>}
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
