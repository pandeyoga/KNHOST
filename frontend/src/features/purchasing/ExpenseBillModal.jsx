/**
 * ExpenseBillModal (G4-C VB-2, T10) — pop-up baku BUAT TAGIHAN BIAYA dari pemasok non-produk (ATK, sewa, listrik, jasa,
 * kurir): tanpa PO dan tanpa barang. Baris = uraian + akun beban + nilai; PPN masukan opsional (≤ DPP × tarif PPN PT
 * pada tanggal tagihan, aturan server). Isian dari `GET /expense-bills/meta` PT aktif: sakelar `tagihan_biaya.aktif`,
 * lampiran wajib, akun beban, tarif PPN hari ini, batas kontrol dua orang (`kontrol.tagihan_biaya.*`), pemasok.
 *
 * Simpan: `POST /expense-bills` ber-Idempotency-Key (satu niat = satu kunci) sesudah konfirmasi yang menyebut nominal
 * dan PT (N5). Tagihan tersimpan sebagai DRAF; mengajukannya (dan mencatat hutang) dari rincian tagihan. "Semua PT" →
 * tombol simpan mati (tagihan biaya dicatat per PT).
 */
import { useEffect, useMemo, useState } from "react";
import { Receipt } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import FormModal from "../../components/FormModal";
import KNDatePicker from "../../components/KNDatePicker";
import KNSelect from "../../components/KNSelect";
import apiErrorText from "../../utils/apiError";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPost } from "../../utils/moneyRequest";
import { confirmMoney, rupiahText } from "../../utils/moneyConfirm";
import { useEntityScope } from "../../context/EntityScopeContext";
import { formatCurrency, todayWib } from "../../utils/formatters";
import ExpenseBillLinesEditor, { BARIS_KOSONG, salahBarisAset } from "./ExpenseBillLinesEditor";
import MoneyInput from "../../components/MoneyInput";
import { parseMoney } from "../../utils/parseMoney";
import { teksBaku } from "../../utils/decimalInput";

const sen = (v) => Math.round((parseMoney(v) || 0) * 100);

/** Jumlah tagihan dalam SEN: harga = Σ baris, batas PPN = ⌈harga × tarif efektif⌉ dalam rupiah penuh (tarif × DPP nilai lain bila
 *  dipakai PT; aturan server `isi_tagihan.pajak`, `meta.ppn_efektif`). `dpp` = harga sebelum PPN. */
export function hitungTagihan(lines, taxMode, ppnAmount, ppnRate) {
  const dpp = (lines || []).reduce((s, l) => s + sen(l.amount), 0);
  const batasPpn = Math.ceil(Math.round(dpp * (Number(ppnRate) || 0)) / 10000) * 100;
  const ppn = taxMode === "ppn" ? sen(ppnAmount) : 0;
  return { dpp: dpp / 100, batasPpn: batasPpn / 100, ppn: ppn / 100, total: (dpp + ppn) / 100 };
}

/** Kalimat batas kontrol dua orang dari `meta.kontrol` (`{min_orang, batas_nominal}`). */
/** G6-C — pemeriksaan isian baris + PPN yang SAMA untuk form Hutang dan form dari mutasi. "" = lolos. */
export function periksaBaris(lines, taxMode, jumlah) {
  if (!lines || !lines.length) return "Isi minimal satu baris biaya.";
  for (const [i, l] of lines.entries()) {
    if (!String(l.description || "").trim()) return `Baris ${i + 1}: isi uraian biaya.`;
    if ((l.jenis || "biaya") !== "biaya") {   // G6-C (AT-2) — baris aset: akunnya diturunkan server
      const salahAset = salahBarisAset(l, i);
      if (salahAset) return salahAset;
    } else if (!l.expense_account_code) return `Baris ${i + 1}: pilih akun beban.`;
    if (sen(l.amount) <= 0) return `Baris ${i + 1}: nilai harus lebih dari 0.`;
  }
  if (taxMode === "ppn" && (jumlah.ppn <= 0 || jumlah.ppn > jumlah.batasPpn)) {
    return `PPN harus lebih dari 0 dan paling banyak ${rupiahText(jumlah.batasPpn)}.`;
  }
  return "";
}

/** G6-C — isian baris untuk server (nilai dalam rupiah dibulatkan sen); baris aset membawa isian asetnya (AT-2). */
export const barisKirim = (lines) => (lines || []).map((l) => {
  const dasar = { description: String(l.description || "").trim(), expense_account_code: l.expense_account_code || "",
    amount: sen(l.amount) / 100 };
  const jenis = l.jenis || "biaya";
  if (jenis === "biaya") return dasar;
  return { ...dasar, jenis, expense_account_code: "", category: l.category || "", adp_id: l.adp_id || "",
    asset_name: String(l.asset_name || "").trim(), serial_number: String(l.serial_number || "").trim(),
    location_id: l.location_id || "" };
});

export function catatanBatas(kontrol) {
  if (!kontrol) return "";
  if (String(kontrol.min_orang) === "2") return "Setiap tagihan biaya disetujui orang lain sebelum dicatat sebagai hutang.";
  if (kontrol.batas_nominal != null) {
    return `Sampai ${rupiahText(kontrol.batas_nominal)} langsung dicatat sebagai hutang saat diajukan; di atasnya `
      + "disetujui orang lain.";
  }
  return "";
}

function Field({ label, children, className = "" }) {
  return (
    <label className={`block text-fs-12 ${className}`}>
      <span className="mb-1 block font-semibold text-kn-text-2">{label}</span>
      {children}
    </label>
  );
}

export default function ExpenseBillModal({ open, selectedEntity, vendorId = "", onClose, onCreated }) {
  const { entities } = useEntityScope();
  const satuPt = !!selectedEntity && selectedEntity !== "all";
  const [meta, setMeta] = useState(null);
  const [metaErr, setMetaErr] = useState("");
  const [form, setForm] = useState({});
  const [lines, setLines] = useState([{ ...BARIS_KOSONG }]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const niat = useIntentKey("ebnew");

  useEffect(() => {
    if (!open) return;
    setErr(""); setMetaErr("");
    setForm({ vendor_id: vendorId, supplier_invoice_no: "", bill_date: todayWib(), due_date: "", tax_mode: "non_ppn",
      ppn_amount: "", notes: "" });
    setLines([{ ...BARIS_KOSONG }]);
    if (!satuPt) { setMeta(null); return; }
    axios.get(`${API}/expense-bills/meta`).then((r) => setMeta(r.data || {}))
      .catch((e) => { setMeta(null); setMetaErr(apiErrorText(e, "Isian tagihan biaya belum bisa dimuat.")); });
  }, [open, vendorId, satuPt, selectedEntity]);

  const pemasok = Array.isArray(meta?.pemasok) ? meta.pemasok : [];
  const akun = Array.isArray(meta?.akun_beban) ? meta.akun_beban : [];
  const jumlah = useMemo(() => hitungTagihan(lines, form.tax_mode, form.ppn_amount, meta?.ppn_efektif ?? meta?.ppn_rate),
    [lines, form.tax_mode, form.ppn_amount, meta]);
  const vendor = pemasok.find((p) => p.id === form.vendor_id);
  const mati = !satuPt ? "Pilih satu PT dulu — tagihan biaya dicatat per PT."
    : meta && meta.aktif === false ? "Tagihan biaya belum dipakai di PT ini (Pengaturan › Pembelian › Tagihan biaya)." : "";

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e?.target ? e.target.value : e }));
  function pilihPemasok(id) {
    const p = pemasok.find((x) => x.id === id);
    setForm((f) => ({ ...f, vendor_id: id || "" }));
    // akun beban bawaan pemasok mengisi baris yang akunnya masih kosong
    if (p?.default_expense_account_code) {
      setLines((ls) => ls.map((l) => (l.expense_account_code ? l : { ...l, expense_account_code: p.default_expense_account_code })));
    }
  }
  function pilihPajak(v) {
    setForm((f) => ({ ...f, tax_mode: v || "non_ppn",
      ppn_amount: v === "ppn" && !f.ppn_amount ? teksBaku(jumlah.batasPpn || "") : f.ppn_amount }));
  }

  function periksa() {
    if (!form.vendor_id) return "Pilih pemasok non-produk.";
    return periksaBaris(lines, form.tax_mode, jumlah);
  }

  async function simpan() {
    if (mati) return;
    const salah = periksa();
    if (salah) { setErr(salah); return; }
    const ok = await confirmMoney({
      title: "Simpan tagihan biaya?",
      effect: `Tagihan biaya dari ${vendor?.name || "pemasok"} disimpan sebagai draf. Ajukan dari rinciannya supaya `
        + "dicatat sebagai hutang.",
      amount: jumlah.total, entityId: selectedEntity, entities, confirmLabel: "Simpan tagihan", testId: "eb-confirm",
    });
    if (!ok) return;
    const payload = {
      vendor_id: form.vendor_id, supplier_invoice_no: form.supplier_invoice_no.trim(), bill_date: form.bill_date,
      due_date: form.due_date, tax_mode: form.tax_mode, ppn_amount: form.tax_mode === "ppn" ? jumlah.ppn : 0,
      notes: form.notes, lines: barisKirim(lines),
    };
    setBusy(true); setErr("");
    try {
      const r = await niat.send(payload, (k) => moneyPost(`${API}/expense-bills`, payload, k));
      onCreated?.(r.data, `Tagihan biaya ${r.data?.bill_number || ""} disimpan sebagai draf.`);
    } catch (e) {
      setErr(apiErrorText(e, "Tagihan biaya belum bisa disimpan."));
    } finally { setBusy(false); }
  }

  const batas = catatanBatas(meta?.kontrol);
  return (
    <FormModal open={open} onClose={onClose} title="Buat tagihan biaya" icon={Receipt} size="lg" testId="expense-bill-form"
      subtitle="Biaya dari pemasok non-produk (tanpa PO dan barang); hutangnya dicatat di Hutang Biaya."
      onSubmit={simpan} submitLabel="Simpan tagihan" busy={busy} error={err} submitDisabled={!!mati || !meta}
      submitTestId="expense-bill-save">
      {mati && <p className="mb-2 text-fs-12 text-kn-warning-text" data-testid="expense-bill-mati">{mati}</p>}
      {metaErr && <p className="mb-2 text-fs-12 text-kn-danger-text" data-testid="expense-bill-meta-error">{metaErr}</p>}
      {batas && <p className="mb-2 text-fs-12 text-kn-text-2" data-testid="expense-bill-batas">{batas}</p>}
      {meta?.wajib_lampiran && (
        <p className="mb-2 text-fs-12 text-kn-text-2" data-testid="expense-bill-lampiran-wajib">
          PT ini mewajibkan lampiran faktur: unggah dari rincian tagihan sebelum diajukan.</p>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Pemasok non-produk *">
          <KNSelect data-testid="expense-bill-vendor" value={form.vendor_id || ""} className="field" searchable
            onValueChange={pilihPemasok} placeholder="Pilih pemasok"
            options={[{ value: "", label: "— Pilih pemasok —" },
              ...pemasok.map((p) => ({ value: p.id, label: p.code ? `${p.code} · ${p.name}` : p.name }))]} />
        </Field>
        <Field label="No. faktur pemasok">
          <input className="field" data-testid="expense-bill-invoice" value={form.supplier_invoice_no || ""}
            onChange={set("supplier_invoice_no")} />
        </Field>
        <Field label="Tanggal tagihan">
          <KNDatePicker data-testid="expense-bill-date" value={form.bill_date || ""} onChange={(v) => set("bill_date")({ target: { value: v || "" } })} />
        </Field>
        <Field label="Jatuh tempo (kosong = ikut termin pemasok)">
          <KNDatePicker data-testid="expense-bill-due" value={form.due_date || ""} onChange={(v) => set("due_date")({ target: { value: v || "" } })} />
        </Field>
      </div>

      <ExpenseBillLinesEditor lines={lines} onChange={setLines} akun={akun}
        akunBawaan={vendor?.default_expense_account_code || ""} testId="expense-bill" opsiAset={meta} />

      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <Field label="Pajak">
          <KNSelect data-testid="expense-bill-tax" value={form.tax_mode || "non_ppn"} className="field" onValueChange={pilihPajak}
            options={[{ value: "non_ppn", label: "Tanpa PPN" }, { value: "ppn", label: "Dengan PPN masukan" }]} />
        </Field>
        {form.tax_mode === "ppn" && (
          <Field label={`PPN sesuai faktur (paling banyak ${rupiahText(jumlah.batasPpn)})`}>
            <MoneyInput className="field text-right tabular-nums" testId="expense-bill-ppn"
              value={form.ppn_amount} onChange={(v) => setForm((f) => ({ ...f, ppn_amount: v }))} />
          </Field>
        )}
      </div>
      <div className="mt-3 rounded-md bg-kn-neutral-soft px-3 py-2 text-fs-12" data-testid="expense-bill-totals">
        <p className="flex justify-between"><span>Harga sebelum PPN</span><b className="tabular-nums" data-testid="expense-bill-dpp">{formatCurrency(jumlah.dpp)}</b></p>
        <p className="flex justify-between"><span>PPN</span><b className="tabular-nums" data-testid="expense-bill-ppn-total">{formatCurrency(jumlah.ppn)}</b></p>
        <p className="flex justify-between text-fs-13"><span>Total tagihan</span><b className="tabular-nums" data-testid="expense-bill-total">{formatCurrency(jumlah.total)}</b></p>
      </div>
      <div className="mt-3">
        <Field label="Catatan">
          <textarea className="field" data-testid="expense-bill-notes" value={form.notes || ""} onChange={set("notes")} />
        </Field>
      </div>
    </FormModal>
  );
}
