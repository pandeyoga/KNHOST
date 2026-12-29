/**
 * LandedCostCreateModal — buat biaya masuk dari satu PO atau lebih.
 * Pembagian ke roll di sini hanya perkiraan; angka akhirnya dihitung server saat disetujui.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatQty } from "../../utils/formatters";
import Button, { IconButton } from "../../components/Button";
import SearchInput from "../../components/SearchInput";
import FormModal from "../../components/FormModal";
import KNDatePicker from "../../components/KNDatePicker";
import KNSelect from "../../components/KNSelect";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import useAcuan from "../../hooks/useAcuan";
import useIntentKey from "../../hooks/useIntentKey";
import MoneyInput from "../../components/MoneyInput";
import ResponsiveTable from "../../components/ResponsiveTable";
import { Bagian, Isian } from "./daftarBagian";

const BASIS_OPTIONS = [{ value: "value", label: "Menurut nilai barang" }, { value: "quantity", label: "Menurut panjang roll" }];
export const KATEGORI_BIAYA = { freight: "Ongkos angkut", duty: "Bea masuk", insurance: "Asuransi", handling: "Bongkar muat", other: "Lainnya" };
const CATEGORY_OPTIONS = Object.entries(KATEGORI_BIAYA).map(([value, label]) => ({ value, label }));

const KOLOM_ROLL = [
  { key: "roll_no", header: "Roll", mobile: "title" },
  { key: "product_name", header: "Barang", mobile: "subtitle", lebar: 240 },
  { key: "length", header: "Panjang", align: "right", render: (a) => `${formatQty(a.length)}${a.unit ? ` ${a.unit}` : ""}` },
  { key: "current_unit_cost", header: "Harga pokok kini", align: "right", render: (a) => formatCurrency(a.current_unit_cost) },
  { key: "per_unit", header: "Tambahan per satuan", align: "right", mobile: "amount", render: (a) => `+${formatCurrency(a.per_unit)}` },
  { key: "new_unit_cost", header: "Harga pokok baru", align: "right", render: (a) => <b>{formatCurrency(a.new_unit_cost)}</b> },
];

const round2 = (x) => Math.round((Number(x) || 0) * 100) / 100;

function previewAllocation(rolls, totalCost, basis) {
  const list = (rolls || []).filter((r) => Number(r.length || 0) > 0);
  const n = list.length;
  let eff = basis === "quantity" ? "quantity" : "value";
  const wf = (r, b) => (b === "value" ? Number(r.base_unit_cost || 0) * Number(r.length || 0) : Number(r.length || 0));
  let weights = list.map((r) => wf(r, eff));
  let tw = weights.reduce((s, w) => s + w, 0);
  if (eff === "value" && tw <= 0) { eff = "quantity"; weights = list.map((r) => wf(r, "quantity")); tw = weights.reduce((s, w) => s + w, 0); }
  if (tw <= 0) { weights = list.map(() => 1); tw = n || 1; }
  let running = 0;
  const allocations = list.map((r, i) => {
    const ln = Number(r.length || 0);
    let alloc;
    if (i === n - 1) alloc = round2(totalCost - running);
    else { alloc = round2(totalCost * (weights[i] / tw)); running = round2(running + alloc); }
    const perUnit = ln > 0 ? alloc / ln : 0;
    const cur = Number(r.current_unit_cost || 0);
    return { ...r, alloc_amount: alloc, per_unit: perUnit, new_unit_cost: cur + perUnit };
  });
  return { basis: eff, allocations };
}

export default function LandedCostCreateModal({ open, pos, galatPo = "", onMuatPo, selectedEntity, onClose, onCreated, onError }) {
  const [selectedPoIds, setSelectedPoIds] = useState([]);
  const [poQ, setPoQ] = useState("");   // G4-26 — cari PO (dulu daftar centang 140 px tanpa cari)
  const [rolls, setRolls] = useState([]);
  const [loadingCtx, setLoadingCtx] = useState(false);
  const [provider, setProvider] = useState("");
  const acuan = useAcuan({ penyedia: [open ? "/expense-vendors" : "", "Daftar penyedia jasa"] });      // pemasok non-produk (ekspedisi, bea cukai, asuransi)
  const { penyedia } = acuan.isi;
  const [supplierId, setSupplierId] = useState("");  // terpilih dari data: NPWP, status PKP, dan terminnya ikut
  const [ppn, setPpn] = useState("");                // PPN di faktur penyedia (PG-531): tidak masuk harga pokok barang
  const [invNo, setInvNo] = useState("");
  const [basis, setBasis] = useState("value");
  const [voucherDate, setVoucherDate] = useState("");
  const [dueDate, setDueDate] = useState("");
  const [notes, setNotes] = useState("");
  const [lines, setLines] = useState([{ category: "freight", description: "", amount: "" }]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [galatRoll, setGalatRoll] = useState("");
  const giliranRoll = useRef(0);
  // G4-26 — PO yang sudah dicentang selalu tampil walau tidak cocok dengan kata cari.
  const shownPos = useMemo(() => {
    const t = poQ.trim().toLowerCase();
    const list = pos || [];
    return t ? list.filter((p) => selectedPoIds.includes(p.id)
      || `${p.po_number} ${p.supplier_name || ""}`.toLowerCase().includes(t)) : list;
  }, [pos, poQ, selectedPoIds]);
  const fail = (m) => { setErr(m); onError?.(m); };

  useEffect(() => {
    if (!open) reset();
  }, [open]);

  function reset() {
    setSelectedPoIds([]); setPoQ(""); setRolls([]); setProvider(""); setSupplierId(""); setPpn(""); setInvNo("");
    setBasis("value"); setVoucherDate(""); setDueDate(""); setNotes("");
    setLines([{ category: "freight", description: "", amount: "" }]);
    setErr(""); setGalatRoll(""); giliranRoll.current += 1;
  }

  async function togglePo(id) {
    const next = selectedPoIds.includes(id) ? selectedPoIds.filter((x) => x !== id) : [...selectedPoIds, id];
    setSelectedPoIds(next);
    await loadRolls(next);
  }

  async function loadRolls(poIds) {
    const ini = (giliranRoll.current += 1);      // centang berikutnya mengalahkan muatan yang masih berjalan
    setGalatRoll(""); setRolls([]);      // roll pilihan sebelumnya tidak ikut dibagi selama yang baru dimuat, atau bila gagal
    if (!poIds.length) { setLoadingCtx(false); return; }
    setLoadingCtx(true);
    try {
      // Satu PO gagal = semuanya belum bisa dibagi. Dulu PO itu dilewati diam-diam, jadi biayanya jatuh ke roll PO yang lain saja.
      const results = await Promise.all(poIds.map((id) => axios.get(`${API}/purchase-orders/${id}/landed-cost-context`).then((r) => r.data)));
      if (ini !== giliranRoll.current) return;
      const merged = [];
      for (const ctx of results) {
        if (ctx && Array.isArray(ctx.rolls)) {
          for (const r of ctx.rolls) merged.push({ ...r, po_number: ctx.po_number });
        }
      }
      setRolls(merged);
    } catch (e) {
      if (ini === giliranRoll.current) setGalatRoll(apiErrorText(e, "Roll PO yang dipilih tidak bisa dimuat."));
    } finally { if (ini === giliranRoll.current) setLoadingCtx(false); }
  }

  const totalCost = useMemo(() => round2(lines.reduce((s, l) => s + (Number(l.amount) || 0), 0)), [lines]);
  const preview = useMemo(() => previewAllocation(rolls, totalCost, basis), [rolls, totalCost, basis]);
  const totalBaseValue = useMemo(() => round2(rolls.reduce((s, r) => s + Number(r.base_value || 0), 0)), [rolls]);

  function updateLine(i, patch) { setLines((arr) => arr.map((l, idx) => (idx === i ? { ...l, ...patch } : l))); }
  function addLine() { setLines((arr) => [...arr, { category: "other", description: "", amount: "" }]); }
  function removeLine(i) { setLines((arr) => (arr.length > 1 ? arr.filter((_, idx) => idx !== i) : arr)); }

  const niat = useIntentKey("biaya-masuk");   // tekan lagi sesudah jaringan putus = biaya masuk yang sama
  async function submit(now) {
    if (!selectedPoIds.length) { fail("Pilih dulu PO yang menanggung biaya ini."); return; }
    const costLines = lines.filter((l) => Number(l.amount) > 0)
      .map((l) => ({ category: l.category, description: l.description, amount: Number(l.amount) }));
    if (!costLines.length) { fail("Isi paling sedikit satu biaya dengan nilai lebih dari 0."); return; }
    if (loadingCtx) { fail("Roll PO yang dipilih masih dimuat. Tunggu sebentar."); return; }
    if (galatRoll) { fail(galatRoll); return; }
    if (!rolls.length) { fail("Barang PO yang dipilih belum diterima, jadi biayanya belum bisa dibagi."); return; }
    setErr("");
    setBusy(true);
    try {
      const body = {
        po_ids: selectedPoIds, provider_name: provider, supplier_id: supplierId || undefined, ppn_amount: Number(ppn) || 0, supplier_invoice_no: invNo,
        basis, cost_lines: costLines, voucher_date: voucherDate || undefined,
        due_date: dueDate || undefined, notes, submit_now: now,
        entity_id: (selectedEntity && selectedEntity !== "all") ? selectedEntity : undefined,
      };
      const r = await niat.send(body, (kunci) => axios.post(`${API}/landed-costs`, body, { headers: { "Idempotency-Key": kunci } }));
      onCreated?.(r.data);
      reset();
    } catch (e) {
      fail(apiErrorText(e, "Biaya masuk tidak bisa disimpan."));
    } finally { setBusy(false); }
  }

  if (!open) return null;

  const kolomBiaya = [
    { key: "category", header: "Jenis biaya", mobile: "title",
      render: (l, i) => <KNSelect data-testid={`lc-line-category-${i}`} value={l.category} onValueChange={(v) => updateLine(i, { category: v })} className="field" options={CATEGORY_OPTIONS} /> },
    { key: "description", header: "Keterangan", mobile: "field",
      render: (l, i) => <input data-testid={`lc-line-desc-${i}`} aria-label={`Keterangan biaya ${i + 1}`} value={l.description} onChange={(e) => updateLine(i, { description: e.target.value })} className="field w-full" /> },
    { key: "amount", header: "Nilai (Rp)", align: "right", mobile: "field",
      render: (l, i) => <MoneyInput testId={`lc-line-amount-${i}`} value={l.amount} onChange={(v) => updateLine(i, { amount: v })} className="field text-right" placeholder="0" /> },
    { key: "hapus", header: "", mobile: "amount",
      render: (_, i) => <IconButton icon={Trash2} label="Hapus baris biaya" testId={`lc-line-remove-${i}`} disabled={lines.length === 1} onClick={() => removeLine(i)} /> },
  ];

  return (
    <FormModal open={open} onClose={onClose} size="lg" busy={busy} testId="landed-cost-create-modal" title="Buat biaya masuk"
      subtitle="Dibebankan ke nilai roll sesudah disetujui." error={err}
      footer={<div className="kn-modal-actions">
        <Button testId="lc-create-close" onClick={onClose} disabled={busy}>Batal</Button>
        <Button testId="lc-save-draft" onClick={() => submit(false)} disabled={busy}>Simpan draf</Button>
        <Button jenis="utama" testId="lc-submit-now" onClick={() => submit(true)} sibuk={busy}>Kirim untuk disetujui</Button>
      </div>}>
      <div className="space-y-4">
        <ErrorNotice message={acuan.galat} onRetry={acuan.muat} testId="lc-acuan-galat" />
        <ErrorNotice message={galatPo} onRetry={onMuatPo} testId="lc-po-galat" />
        <ErrorNotice message={galatRoll} onRetry={() => loadRolls(selectedPoIds)} testId="lc-roll-galat" />
        <Bagian judul="PO yang menanggung biaya" kanan={selectedPoIds.length > 0 && <span className="text-fs-14 text-kn-text-2">{selectedPoIds.length} dipilih</span>}>
          {pos?.length > 6 && <SearchInput testId="lc-po-search" className="mb-1.5 w-full" value={poQ} onChange={setPoQ} placeholder="Cari nomor PO atau pemasok" ariaLabel="Cari PO" />}
          <div className="max-h-[220px] overflow-y-auto rounded-md border border-kn-row p-1" data-testid="lc-po-list">
            {!pos && !galatPo && <EmptyState compact kind="loading" what="PO" />}
            {pos && shownPos.length === 0 && <EmptyState compact kind={pos.length ? "filtered" : "empty"} title={pos.length ? `Tidak ada PO yang cocok dengan “${poQ.trim()}”.` : "Belum ada PO yang barangnya sudah diterima."} testId="lc-po-kosong" />}
            {shownPos.map((p) => (
              <label key={p.id} data-testid={`lc-po-option-${p.id}`} className="flex min-h-8 cursor-pointer items-center gap-2 rounded px-2 text-fs-14 hover:bg-kn-neutral-soft max-sm:min-h-11">
                <input type="checkbox" className="h-4 w-4 shrink-0 accent-kn-action" checked={selectedPoIds.includes(p.id)} onChange={() => togglePo(p.id)} />
                <span className="shrink-0 font-semibold">{p.po_number}</span><span className="truncate text-kn-text-2">{p.supplier_name}</span>
              </label>
            ))}
          </div>
        </Bagian>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          {penyedia.length > 0 && (
            <Isian label="Penyedia jasa terdaftar"><KNSelect data-testid="lc-provider-select" value={supplierId} searchable className="field"
              onValueChange={(v) => { setSupplierId(v || ""); setProvider(penyedia.find((x) => x.id === v)?.name || ""); }}
              options={[{ value: "", label: "Belum terdaftar: ketik namanya" }, ...penyedia.map((x) => ({ value: x.id, label: x.name }))]} /></Isian>)}
          {!supplierId && <Isian label="Penyedia jasa"><input data-testid="lc-provider-input" value={provider} onChange={(e) => setProvider(e.target.value)} className="field w-full" placeholder="Contoh: jasa angkut, bea cukai" /></Isian>}
          <Isian label="No. faktur penyedia"><input data-testid="lc-invoice-input" value={invNo} onChange={(e) => setInvNo(e.target.value)} className="field w-full" /></Isian>
          <Isian label="Dibagi ke roll"><KNSelect data-testid="lc-basis-select" value={basis} onValueChange={setBasis} className="field" options={BASIS_OPTIONS} /></Isian>
          <Isian label="Tanggal"><KNDatePicker data-testid="lc-voucher-date" value={voucherDate} onChange={setVoucherDate} /></Isian>
          <Isian label="Jatuh tempo"><KNDatePicker data-testid="lc-due-date" value={dueDate} onChange={setDueDate} /></Isian>
          <Isian label="Catatan"><input data-testid="lc-notes" value={notes} onChange={(e) => setNotes(e.target.value)} className="field w-full" /></Isian>
        </div>
        <Bagian judul="Biaya" kanan={<Button kecil icon={Plus} testId="lc-add-line" onClick={addLine}>Tambah biaya</Button>}>
          <ResponsiveTable testId="lc-lines" rows={lines} rowKey={(_, i) => `l${i}`} columns={kolomBiaya} rowTestId={(_, i) => `lc-line-${i}`} />
          <div className="mt-2 flex flex-wrap items-center justify-end gap-x-4 gap-y-2 text-fs-14">
            <span>Dibebankan ke barang <b className="ml-1 tabular-nums" data-testid="lc-total-cost">{formatCurrency(totalCost)}</b></span>
            <label className="flex items-center gap-2">PPN di faktur <MoneyInput testId="lc-ppn" value={ppn} onChange={setPpn} className="field !w-36 text-right" placeholder="0" /></label>
            <span>Dibayar <b className="ml-1 tabular-nums" data-testid="lc-grand-total">{formatCurrency(totalCost + (Number(ppn) || 0))}</b></span>
          </div>
        </Bagian>
        {loadingCtx && <p className="text-fs-14 text-kn-text-2">Memuat roll…</p>}
        {!loadingCtx && !galatRoll && selectedPoIds.length > 0 && (
          <Bagian testId="lc-alloc-preview" judul={`Perkiraan pembagian ke ${rolls.length} roll`}
            kanan={<span className="text-fs-14 text-kn-text-2">{preview.basis === "quantity" ? "Menurut panjang" : "Menurut nilai"}, nilai barang {formatCurrency(totalBaseValue)}</span>}>
            <ResponsiveTable testId="lc-alloc" rows={preview.allocations} rowKey="roll_id" columns={KOLOM_ROLL} rowTestId={(_, i) => `lc-alloc-row-${i}`}
              empty="Barang PO yang dipilih belum diterima." />
          </Bagian>
        )}
      </div>
    </FormModal>
  );
}
