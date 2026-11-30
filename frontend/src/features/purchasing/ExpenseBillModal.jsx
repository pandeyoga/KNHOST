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
import { Plus, Receipt, Trash2 } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import apiErrorText from "../../utils/apiError";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPost } from "../../utils/moneyRequest";
import { confirmMoney, rupiahText } from "../../utils/moneyConfirm";
import { useEntityScope } from "../../context/EntityScopeContext";
import { formatCurrency, todayWib } from "../../utils/formatters";

const BARIS_KOSONG = { description: "", expense_account_code: "", amount: "" };
const sen = (v) => Math.round((Number(String(v ?? "").replace(",", ".")) || 0) * 100);

/** Jumlah tagihan dalam SEN: harga = Σ baris, saran/batas PPN = ⌈harga × tarif efektif⌉ (tarif × DPP nilai lain bila
 *  dipakai PT; aturan server `expense_bill_service._pajak`, `meta.ppn_efektif`). `dpp` = harga sebelum PPN. */
export function hitungTagihan(lines, taxMode, ppnAmount, ppnRate) {
  const dpp = (lines || []).reduce((s, l) => s + sen(l.amount), 0);
  const batasPpn = Math.ceil((dpp * (Number(ppnRate) || 0)) / 100);
  const ppn = taxMode === "ppn" ? sen(ppnAmount) : 0;
  return { dpp: dpp / 100, batasPpn: batasPpn / 100, ppn: ppn / 100, total: (dpp + ppn) / 100 };
}

/** Kalimat batas kontrol dua orang dari `meta.kontrol` (`{min_orang, batas_nominal}`). */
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
  const setBaris = (i, k, v) => setLines((ls) => ls.map((l, j) => (j === i ? { ...l, [k]: v } : l)));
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
      ppn_amount: v === "ppn" && !f.ppn_amount ? String(jumlah.batasPpn || "") : f.ppn_amount }));
  }

  function periksa() {
    if (!form.vendor_id) return "Pilih pemasok non-produk.";
    if (!lines.length) return "Isi minimal satu baris biaya.";
    for (const [i, l] of lines.entries()) {
      if (!l.description.trim()) return `Baris ${i + 1}: isi uraian biaya.`;
      if (!l.expense_account_code) return `Baris ${i + 1}: pilih akun beban.`;
      if (sen(l.amount) <= 0) return `Baris ${i + 1}: nilai harus lebih dari 0.`;
    }
    if (form.tax_mode === "ppn" && (jumlah.ppn <= 0 || jumlah.ppn > jumlah.batasPpn)) {
      return `PPN harus lebih dari 0 dan paling banyak ${rupiahText(jumlah.batasPpn)}.`;
    }
    return "";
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
      notes: form.notes, lines: lines.map((l) => ({ description: l.description.trim(),
        expense_account_code: l.expense_account_code, amount: sen(l.amount) / 100 })),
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
          <input type="date" className="field" data-testid="expense-bill-date" value={form.bill_date || ""} onChange={set("bill_date")} />
        </Field>
        <Field label="Jatuh tempo (kosong = ikut termin pemasok)">
          <input type="date" className="field" data-testid="expense-bill-due" value={form.due_date || ""} onChange={set("due_date")} />
        </Field>
      </div>

      <div className="mt-3 rounded-md border border-kn-divider" data-testid="expense-bill-lines">
        <div className="grid grid-cols-[1.4fr_1.2fr_140px_32px] gap-2 border-b border-kn-divider bg-kn-neutral-soft px-2.5 py-1.5 text-fs-11 font-bold uppercase text-kn-text-2">
          <span>Uraian</span><span>Akun beban</span><span className="text-right">Nilai (Rp)</span><span />
        </div>
        {lines.map((l, i) => (
          <div key={i} className="grid grid-cols-[1.4fr_1.2fr_140px_32px] items-center gap-2 px-2.5 py-1.5" data-testid={`expense-bill-line-${i}`}>
            <input className="field" data-testid={`expense-bill-line-desc-${i}`} value={l.description}
              onChange={(e) => setBaris(i, "description", e.target.value)} placeholder="mis. Sewa ruang November" />
            <KNSelect data-testid={`expense-bill-line-akun-${i}`} value={l.expense_account_code} className="field"
              onValueChange={(v) => setBaris(i, "expense_account_code", v || "")} placeholder="Pilih akun"
              options={[{ value: "", label: "— Pilih akun —" }, ...akun.map((a) => ({ value: a.code, label: `${a.code} · ${a.name}` }))]} />
            <input className="field text-right tabular-nums" inputMode="decimal" data-testid={`expense-bill-line-amount-${i}`}
              value={l.amount} onChange={(e) => setBaris(i, "amount", e.target.value)} />
            <button type="button" className="icon-button" aria-label={`Hapus baris ${i + 1}`} disabled={lines.length === 1}
              data-testid={`expense-bill-line-remove-${i}`} onClick={() => setLines((ls) => ls.filter((_, j) => j !== i))}>
              <Trash2 size={13} />
            </button>
          </div>
        ))}
        <div className="px-2.5 py-1.5">
          <button type="button" className="link-button" data-testid="expense-bill-line-add"
            onClick={() => setLines((ls) => [...ls, { ...BARIS_KOSONG,
              expense_account_code: vendor?.default_expense_account_code || "" }])}>
            <Plus size={12} /> Tambah baris
          </button>
        </div>
      </div>

      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <Field label="Pajak">
          <KNSelect data-testid="expense-bill-tax" value={form.tax_mode || "non_ppn"} className="field" onValueChange={pilihPajak}
            options={[{ value: "non_ppn", label: "Tanpa PPN" }, { value: "ppn", label: "Dengan PPN masukan" }]} />
        </Field>
        {form.tax_mode === "ppn" && (
          <Field label={`PPN sesuai faktur (paling banyak ${rupiahText(jumlah.batasPpn)})`}>
            <input className="field text-right tabular-nums" inputMode="decimal" data-testid="expense-bill-ppn"
              value={form.ppn_amount} onChange={set("ppn_amount")} />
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
          <textarea className="field min-h-[56px]" data-testid="expense-bill-notes" value={form.notes || ""} onChange={set("notes")} />
        </Field>
      </div>
    </FormModal>
  );
}
