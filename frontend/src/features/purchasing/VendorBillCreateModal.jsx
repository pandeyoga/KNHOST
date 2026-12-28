/**
 * VendorBillCreateModal — buat tagihan pemasok dari satu PO atau beberapa PO pemasok yang sama (PP-12).
 * Diskon, cara PPN, dan termin terisi dari PO. Dicocokkan dengan barang yang SUDAH DITERIMA: yang melebihinya disimpan sebagai draf dan
 * dikirim sesudah barangnya datang. Perkiraan di sini memakai batas dan aturan yang dikirim server (`tagihanPo.js`); keputusan di server.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Paperclip, Plus, Receipt, Trash2 } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import DecimalInput from "../../components/DecimalInput";
import FormModal from "@/components/FormModal";
import KNDatePicker from "@/components/KNDatePicker";
import KNSelect from "../../components/KNSelect";
import MoneyInput from "@/components/MoneyInput";
import ResponsiveTable from "../../components/ResponsiveTable";
import useIntentKey from "../../hooks/useIntentKey";
import axios, { API } from "../../services/apiClient";
import apiErrorText from "../../utils/apiError";
import { teksBaku } from "../../utils/decimalInput";
import { formatCurrency, formatDecimal, formatQty } from "../../utils/formatters";
import { moneyPost } from "../../utils/moneyRequest";
import { aksiTagihan, niatBerkas, unggahBukti } from "./aksiTagihan";
import POReceiptVariancePanel from "../admin/po/POReceiptVariancePanel";
import GrnDocVariance from "./GrnDocVariance";
import { Isian } from "./daftarBagian";
import { barisDariPo, diskonBaris, diskonDikirim, hitungTagihanPo } from "./tagihanPo";

const KEADAAN = { ok: ["pill-success", "Cocok"], warning: ["pill-warning", "Selisih"], blocked: ["pill-danger", "Lebih tagih"] };
const HASIL = {
  matched: ["pill-success", "Cocok bersih", CheckCircle2, "text-kn-success-text"],
  warning: ["pill-warning", "Ada selisih (perlu persetujuan)", AlertTriangle, "text-kn-warning-text"],
  blocked: ["pill-danger", "Lebih tagih (simpan sebagai draf dulu)", AlertTriangle, "text-kn-danger"],
};
const KEPALA = { invNo: "", billDate: "", dueDate: "", notes: "", pajak: "", ppn: "" };

export default function VendorBillCreateModal({ open, pos, selectedEntity, poAwal = "", onClose, onCreated, onError }) {
  const [ctxs, setCtxs] = useState([]);   // isian per PO; yang pertama = PO utama
  const [items, setItems] = useState([]);
  const [kepala, setKepala] = useState(KEPALA);
  const [berkas, setBerkas] = useState([]);
  const [memuat, setMemuat] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const pilihBerkas = useRef(null);
  const fail = (m) => { setErr(m); onError?.(m); };
  const set = (k) => (v) => setKepala((s) => ({ ...s, [k]: v?.target ? v.target.value : v || "" }));
  // PK-12 — satu isi tagihan = satu Idempotency-Key: klik ganda / kirim ulang setelah koneksi putus = satu tagihan.
  const intent = useIntentKey("vbnew");
  const kirimDraf = useIntentKey("vbnew-kirim");
  const kirimBukti = useIntentKey("vb-bukti");

  const reset = () => { setCtxs([]); setItems([]); setKepala(KEPALA); setBerkas([]); setErr(""); };
  const dibuka = useRef("");
  useEffect(() => {
    if (!open) { reset(); dibuka.current = ""; return; }
    if (poAwal && dibuka.current !== poAwal) { dibuka.current = poAwal; ambil(poAwal, true); }
  }, [open, poAwal]); // eslint-disable-line react-hooks/exhaustive-deps

  async function ambil(id, utama) {
    setErr("");
    if (!id) { setCtxs([]); setItems([]); return; }
    setMemuat(true);
    try {
      const { data } = await axios.get(`${API}/purchase-orders/${id}/billing-context`);
      const baru = { ...data, po_id: data.po_id || id };
      const baris = (baru.items || []).map((it) => barisDariPo(baru, it, teksBaku));
      setCtxs((c) => (utama ? [baru] : [...c, baru]));
      setItems((a) => (utama ? baris : [...a, ...baris]));
    } catch (e) {
      fail(apiErrorText(e, "Isi PO belum bisa dimuat."));
    } finally { setMemuat(false); }
  }
  const lepasPo = (id) => { setCtxs((c) => c.filter((x) => x.po_id !== id)); setItems((a) => a.filter((r) => r.po_id !== id)); };
  const ubah = (i, patch) => setItems((a) => a.map((it, k) => (k === i ? { ...it, ...patch } : it)));
  // PG-1352 — sebagian barang berharga lain: baris PO yang sama ditulis lagi dengan jumlah dan harganya sendiri.
  const pecah = (i) => setItems((a) => [...a.slice(0, i + 1), { ...a[i], kunci: `${a[i].kunci}#${a.length}`, billed_qty: "", include: true, pecahan: true }, ...a.slice(i + 1)]);

  const ctx = ctxs[0];
  const samaDiskon = new Set(ctxs.map((c) => Number(c.order_discount_percent || 0))).size <= 1;
  const diskonPesanan = samaDiskon ? Number(ctx?.order_discount_percent || 0) : 0;
  const tanpaPpn = kepala.pajak === "non_ppn";
  const ppnAturan = tanpaPpn ? { ...ctx?.ppn, efektif: 0 } : ctx?.ppn;
  const h = useMemo(() => hitungTagihanPo(samaDiskon ? items : items.map((it) => {
    const d = Number(ctxs.find((c) => c.po_id === it.po_id)?.order_discount_percent || 0);
    return { ...it, discount_percent: (1 - (1 - diskonBaris(it) / 100) * (1 - d / 100)) * 100 };
  }), { tol: ctx?.tolerances, diskonPesanan, ppn: ppnAturan, ppnFaktur: kepala.ppn,
    sebelumnya: Object.fromEntries(ctxs.map((c) => [c.po_id, c.selisih_sebelumnya])) }), [items, ctx, ctxs, samaDiskon, diskonPesanan, ppnAturan, kepala.ppn]);
  const [kelas, label, Ikon, warna] = HASIL[h.overall];
  const belumDatang = h.active.length > 0 && h.active.filter((r) => r.status === "blocked").every((r) => r.belumDatang) && h.overall === "blocked";
  const ppnLewat = h.batasPpn > 0 && kepala.ppn !== "" && Number(kepala.ppn) > h.batasPpn;
  const butuhBukti = !!ctx?.wajib_lampiran && berkas.length === 0;
  const tol = ctx?.tolerances || {};

  async function simpan(kirim) {
    if (!ctx) { fail("Pilih PO yang ditagih dulu."); return; }
    if (h.active.length === 0) { fail("Isi jumlah yang ditagih minimal di satu baris."); return; }
    if (ppnLewat) { fail(`PPN paling banyak ${formatCurrency(h.batasPpn)} untuk nilai ini. Periksa angka di fakturnya.`); return; }
    if (kirim && h.overall === "blocked") { fail("Ada yang ditagih melebihi barang yang diterima. Simpan sebagai draf, atau betulkan jumlahnya."); return; }
    if (kirim && butuhBukti) { fail("PT ini mewajibkan bukti. Lampirkan foto atau berkas fakturnya dulu."); return; }
    setBusy(true); setErr("");
    // Bukti menempel pada tagihan yang sudah tersimpan: disimpan sebagai draf, diunggah, lalu dikirim.
    const bertahap = kirim && berkas.length > 0;
    let tersimpan = null;
    try {
      const body = {
        po_id: ctx.po_id, supplier_invoice_no: kepala.invNo, bill_date: kepala.billDate || undefined, due_date: kepala.dueDate || undefined,
        tax_mode: kepala.pajak || undefined, ppn_amount: h.batasPpn > 0 && kepala.ppn !== "" ? Number(kepala.ppn) : undefined,
        notes: kepala.notes, submit_now: kirim && !bertahap, entity_id: ctx.entity_id || (selectedEntity !== "all" ? selectedEntity : undefined),
        items: h.active.map((r) => ({
          product_id: r.product_id, po_id: r.po_id, po_line_id: r.po_line_id || undefined, billed_qty: r.billed, price: r.price,
          unit: r.satuan_faktur || undefined, discount_percent: diskonDikirim(items.find((x) => x.kunci === r.kunci) || {}),
        })),
      };
      const r = await intent.send(body, (k) => moneyPost(`${API}/vendor-bills`, body, k));
      tersimpan = r.data;
      for (const f of berkas) await kirimBukti.send(niatBerkas(tersimpan.id, f), (k) => unggahBukti(tersimpan.id, f, k));
      if (bertahap) tersimpan = (await kirimDraf.send({ id: tersimpan.id }, (k) => aksiTagihan("submit", tersimpan.id, {}, k))).data;
      onCreated?.(tersimpan, kirim);
      reset();
    } catch (e) {
      const pesan = apiErrorText(e, "Tagihan belum bisa disimpan.");
      if (tersimpan) { onError?.(`Tersimpan sebagai draf ${tersimpan.bill_number}, belum terkirim: ${pesan}`); onCreated?.(tersimpan, false); reset(); } else fail(pesan);
    } finally { setBusy(false); }
  }

  if (!open) return null;
  const bisa = !!ctx && !memuat && h.active.length > 0;
  const lain = ctx ? pos.filter((p) => p.supplier_id === ctx.supplier_id && (!p.entity_id || p.entity_id === ctx.entity_id) && !ctxs.some((c) => c.po_id === p.id)) : [];
  const opsiPo = (rows) => rows.map((p) => ({ value: p.id, label: `${p.po_number} · ${p.supplier_name}` }));
  // PO dari tautan "Catat tagihan" bisa di luar daftar yang dimuat layar.
  const daftarPo = ctx && !pos.some((p) => p.id === ctx.po_id) ? [...pos, { id: ctx.po_id, po_number: ctx.po_number, supplier_name: ctx.supplier_name }] : pos;

  const kolom = [
    { key: "barang", header: "Barang", mobile: "title", lebar: 260, tetap: true, render: (r, i) => (
      <label className="flex min-w-0 items-start gap-2">
        <input type="checkbox" className="mt-1 h-4 w-4 shrink-0 accent-kn-action" data-testid={`vb-item-include-${i}`} aria-label={`Tagih ${r.product_name}`}
          checked={!!r.include} onChange={(e) => ubah(i, { include: e.target.checked })} />
        <span className="min-w-0"><span className="block truncate font-semibold">{r.product_name}</span>
          <span className="block truncate text-fs-12 text-kn-text-2" data-testid={`vb-item-line-${i}`}>
            {[ctxs.length > 1 && r.po_number, `Baris ${r.line_no}`, r.sku].filter(Boolean).join(" · ")}</span></span>
      </label>) },
    { key: "received_qty", header: "Diterima", align: "right", priority: 2, render: (r) => `${formatQty(r.received_qty)} ${r.unit || ""}` },
    { key: "remaining", header: "Sisa tagih", align: "right", priority: 1, render: (r, i) => <span data-testid={`vb-item-remaining-${i}`} className="font-semibold">{formatQty(Math.max(0, r.remaining))}</span> },
    { key: "billed", header: "Ditagih", align: "right", mobile: "field", tetap: true, render: (r, i) => (
      <DecimalInput data-testid={`vb-item-billed-${i}`} aria-label={`Jumlah ditagih ${r.product_name}`} value={items[i].billed_qty} disabled={!r.include}
        onChange={(v) => ubah(i, { billed_qty: v })} className="field !w-24 text-right tabular-nums" placeholder="0" />) },
    { key: "satuan", header: "Satuan", priority: 3, render: (r, i) => ((r.satuan || []).length > 1 ? (
      <KNSelect data-testid={`vb-item-unit-${i}`} value={r.satuan_faktur} onValueChange={(v) => ubah(i, { satuan_faktur: v })} className="field !w-24"
        options={r.satuan.map((s) => ({ value: s.unit, label: s.unit }))} />) : r.unit || "") },
    { key: "price", header: "Harga (Rp)", align: "right", mobile: "field", tetap: true, render: (r, i) => (
      <MoneyInput testId={`vb-item-price-${i}`} value={items[i].price} disabled={!r.include} onChange={(v) => ubah(i, { price: v })} className="field !w-32 text-right" placeholder="harga" />) },
    { key: "discount", header: "Diskon %", align: "right", priority: 4, render: (r, i) => (
      <DecimalInput data-testid={`vb-item-disc-${i}`} aria-label={`Diskon ${r.product_name}`} value={items[i].discount_percent} disabled={!r.include}
        onChange={(v) => ubah(i, { discount_percent: v })} className="field !w-16 text-right tabular-nums" placeholder={String(items[i].diskon_po || 0)} />) },
    { key: "subtotal", header: "Jumlah (Rp)", align: "right", mobile: "amount", render: (r) => <b className="tabular-nums">{formatDecimal(r.include ? r.subtotal : 0, 0)}</b> },
    { key: "cocok", header: "Cocok?", mobile: "badge", render: (r) => {
      const [k, t] = KEADAAN[r.include && r.billed > 0 ? r.status : "ok"];
      return (<span className="flex flex-col items-start gap-0.5"><span className={`status-pill ${k}`} data-testid="vb-row-match">{t}</span>
        {r.include && r.priceVar && <span className="text-fs-12 tabular-nums text-kn-warning-text">{r.gratisDiPo ? "di PO Rp 0" : `${r.pvar > 0 ? "+" : ""}${formatDecimal(r.pvar, 1)}%`}</span>}</span>);
    } },
  ];

  return (
    <FormModal open={open} onClose={onClose} size="xl" icon={Receipt} busy={busy} testId="vendor-bill-create-modal" title="Buat tagihan pemasok"
      subtitle="Dicocokkan dengan PO dan barang yang sudah diterima sebelum menjadi hutang." error={err}
      footer={<div className="kn-modal-actions">
        {!ctx && <span className="mr-auto text-fs-12 text-kn-text-2">Pilih PO dulu untuk memuat barangnya.</span>}
        <Button testId="vb-create-close" onClick={onClose} disabled={busy}>Batal</Button>
        <Button testId="vb-save-draft" onClick={() => simpan(false)} disabled={busy || !bisa}>Simpan Draf</Button>
        <Button jenis="utama" testId="vb-submit-now" onClick={() => simpan(true)} sibuk={busy} disabled={!bisa || h.overall === "blocked"}>
          {h.overall === "warning" ? "Kirim (minta persetujuan)" : "Kirim & Posting"}</Button>
      </div>}>
      <div className="space-y-3">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <Isian label="Pesanan pembelian *">
            <KNSelect data-testid="vb-po-select" value={ctx?.po_id || ""} onValueChange={(v) => ambil(v, true)} className="field" searchable
              placeholder="Pilih PO yang ditagih" options={opsiPo(daftarPo)} /></Isian>
          <Isian label="No. faktur pemasok"><input data-testid="vb-invoice-input" value={kepala.invNo} onChange={set("invNo")} className="field w-full" placeholder="Seperti tertulis di fakturnya" /></Isian>
          <Isian label="Tanggal faktur"><KNDatePicker data-testid="vb-bill-date" value={kepala.billDate} onChange={set("billDate")} /></Isian>
          <Isian label={`Jatuh tempo (kosong = ${ctx?.payment_term?.code ? `termin PO: ${ctx.payment_term.name || ctx.payment_term.code}` : "ikut termin pemasok"})`}>
            <KNDatePicker data-testid="vb-due-date" value={kepala.dueDate} onChange={set("dueDate")} /></Isian>
          <Isian label="Pajak">
            <KNSelect data-testid="vb-tax-mode" value={kepala.pajak} onValueChange={(v) => setKepala((s) => ({ ...s, pajak: v || "", ppn: "" }))} className="field"
              options={[{ value: "", label: ctx?.ppn?.sebab ? `Tanpa PPN (${ctx.ppn.sebab})` : "Sesuai PO" }, { value: "non_ppn", label: "Fakturnya tanpa PPN" }]} /></Isian>
          <Isian label="Catatan"><input value={kepala.notes} onChange={set("notes")} className="field w-full" data-testid="vb-notes" /></Isian>
        </div>
        {memuat && <p className="py-4 text-center text-fs-14 text-kn-text-2">Memuat isi PO…</p>}

        {ctx && (<>
          {ctxs.map((c) => <POReceiptVariancePanel key={c.po_id} variances={c.receipt_variances} testId="vb-receipt-variances" />)}
          {ctxs.map((c, i) => <GrnDocVariance key={c.po_id} poId={c.po_id} testId={`vb-create-grn-variance${i ? `-${i}` : ""}`} />)}
          <ResponsiveTable testId="vb-items" rows={h.rows} rowKey="kunci" rowTestId={(r) => `vb-item-row-${h.rows.indexOf(r)}`} columns={kolom} cardFields={6} halaman={false} what="barang PO"
            empty="PO ini tidak punya barang." rowClassName={(r) => (r.include ? "" : "opacity-60")} actionsHeader=""
            actions={(r) => { const i = h.rows.indexOf(r); return r.pecahan
              ? <IconButton icon={Trash2} label="Hapus baris ini" testId={`vb-item-remove-${i}`} onClick={() => setItems((a) => a.filter((_, k) => k !== i))} />
              : <IconButton icon={Plus} label="Sebagian berharga lain: tambah baris" testId={`vb-item-split-${i}`} onClick={() => pecah(i)} />; }} />
          {(lain.length > 0 || ctxs.length > 1) && (
            <div className="flex flex-wrap items-center gap-2 text-fs-14">
              {ctxs.slice(1).map((c) => (
                <Button key={c.po_id} kecil icon={Trash2} testId={`vb-po-lepas-${c.po_id}`} onClick={() => lepasPo(c.po_id)}>Lepas {c.po_number}</Button>))}
              {lain.length > 0 && (
                <div className="w-full sm:w-80"><KNSelect data-testid="vb-po-tambah" value="" onValueChange={(v) => v && ambil(v, false)} className="field" searchable
                  placeholder="Faktur ini juga untuk PO lain…" options={[{ value: "", label: "Faktur ini juga untuk PO lain…" }, ...opsiPo(lain)]} /></div>)}
            </div>)}

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-2 text-fs-14" data-testid="vb-overall-match">
              <p className="flex flex-wrap items-center gap-2"><Ikon size={16} className={warna} /><span className={`status-pill ${kelas}`}>{label}</span></p>
              {h.overall === "blocked" && <p className="text-kn-text-2" data-testid="vb-belum-datang">{belumDatang
                ? "Barangnya belum diterima gudang. Simpan sebagai draf, lalu kirim sesudah barangnya datang. Uang di muka dicatat lewat Uang Muka Pemasok."
                : "Yang ditagih melebihi barang yang diterima. Betulkan jumlahnya, atau simpan sebagai draf sampai sisanya datang."}</p>}
              {h.lewatMaks && <p className="text-kn-warning-text">Selisih harga seluruhnya {formatCurrency(h.selisihTotal)}{ctxs.some((c) => c.selisih_sebelumnya > 0) ? " bersama faktur PO ini yang sebelumnya" : ""}, di atas {formatCurrency(tol.max_rp)}.</p>}
              <p className="text-fs-12 text-kn-text-2" data-testid="vb-tolerance-note">Batas: harga ±{formatDecimal(tol.price_pct || 0)}%, jumlah {formatDecimal(tol.qty_pct || 0)}%
                {Number(tol.value_rp) > 0 ? `, selisih ≤ ${formatCurrency(tol.value_rp)} diabaikan` : ""}</p>
              <input ref={pilihBerkas} type="file" multiple accept="image/*,.pdf" className="hidden" data-testid="vb-bukti"
                onChange={(e) => { const f = Array.from(e.target.files || []); e.target.value = ""; setBerkas((b) => [...b, ...f]); }} />
              <div className="flex flex-wrap items-center gap-2">
                <Button kecil icon={Paperclip} testId="vb-bukti-pilih" onClick={() => pilihBerkas.current?.click()}>Lampirkan faktur</Button>
                {berkas.map((f, i) => <button type="button" key={`${f.name}${i}`} className="kn-tautan max-w-[200px] truncate" title={`Lepas ${f.name}`} onClick={() => setBerkas((b) => b.filter((_, k) => k !== i))}>{f.name} ×</button>)}
                {butuhBukti && <span className="text-fs-12 text-kn-warning-text">Wajib sebelum dikirim</span>}
              </div>
            </div>
            <dl className="space-y-1 text-fs-14 tabular-nums" data-testid="vb-totals">
              <Nilai label="Jumlah barang" nilai={h.gross} testId="vb-gross-total" />
              {h.diskon > 0 && <Nilai label={`Diskon${diskonPesanan ? ` (pesanan ${formatDecimal(diskonPesanan)}%)` : ""}`} nilai={-h.diskon} testId="vb-discount-total" />}
              {h.batasPpn > 0 && (
                <div className="flex items-center justify-between gap-3"><dt className="text-kn-text-2">PPN{ctx.ppn?.mode === "included" ? " (sudah termasuk di harga)" : ""}</dt>
                  <dd><MoneyInput testId="vb-ppn" value={kepala.ppn === "" ? teksBaku(h.ppnHitungan) : kepala.ppn} onChange={set("ppn")} className={`field !w-36 text-right ${ppnLewat ? "border-kn-danger" : ""}`} /></dd></div>)}
              {ppnLewat && <p className="text-right text-fs-12 text-kn-danger-text" data-testid="vb-ppn-lewat">Paling banyak {formatCurrency(h.batasPpn)}</p>}
              <div className="flex justify-between gap-3 border-t border-kn-divider pt-1 text-fs-16 font-bold"><dt>Total tagihan</dt><dd data-testid="vb-grand-total">{formatCurrency(h.total)}</dd></div>
            </dl>
          </div>
        </>)}
      </div>
    </FormModal>
  );
}

const Nilai = ({ label, nilai, testId }) => (
  <div className="flex justify-between gap-3"><dt className="text-kn-text-2">{label}</dt><dd className="font-semibold" data-testid={testId}>{formatCurrency(nilai)}</dd></div>
);
