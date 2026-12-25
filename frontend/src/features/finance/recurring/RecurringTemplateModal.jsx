/**
 * RecurringTemplateModal (G6-A, VB-3) — pop-up baku BUAT / UBAH templat berulang.
 *
 * `kind="tagihan"`: pemasok non-produk + baris (uraian · akun beban · nilai) + pajak, isian dari `GET /expense-bills/meta`
 * (pemasok aktif, akun beban PT, tarif PPN). `kind="jurnal"`: baris debit/kredit dari bagan akun PT (`GET /gl/accounts`).
 * Keduanya: tanggal terbit tiap bulan (1–28), nominal tetap/perkiraan, bulan mulai (≥ bulan ini; tidak bisa diubah sesudah
 * dibuat), tanggal berakhir (wajib untuk tagihan). Server memeriksa ulang semuanya (akun, PPN, periode).
 * Simpan ber-Idempotency-Key; "Semua PT" → simpan mati (templat milik satu PT).
 */
import { useMemo, useState } from "react";
import { Plus, Repeat, Trash2 } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "../../../components/KNDatePicker";
import KNMonthPicker from "../../../components/KNMonthPicker";
import KNSelect from "../../../components/KNSelect";
import MoneyInput from "../../../components/MoneyInput";
import apiErrorText from "../../../utils/apiError";
import useIntentKey from "../../../hooks/useIntentKey";
import { moneyPatch, moneyPost } from "../../../utils/moneyRequest";
import { formatCurrency, todayWib } from "../../../utils/formatters";
import { useSaatBuka } from "../../../hooks/useSaatBuka";
import { JENIS_TEMPLAT, totalJurnal, totalTagihan } from "./recurringShared";
import { teksBaku } from "../../../utils/decimalInput";

const BARIS = { tagihan: { description: "", expense_account_code: "", amount: "" },
  jurnal: { account_code: "", debit: "", credit: "", description: "" } };

function Field({ label, children, className = "" }) {
  return (
    <label className={`block text-fs-12 ${className}`}>
      <span className="mb-1 block font-semibold text-kn-text-2">{label}</span>
      {children}
    </label>
  );
}

export default function RecurringTemplateModal({ open, kind = "tagihan", template = null, selectedEntity, onClose,
  onSaved }) {
  const jenis = JENIS_TEMPLAT[kind];
  const satuPt = !!selectedEntity && selectedEntity !== "all";
  const [form, setForm] = useState({});
  const [lines, setLines] = useState([]);
  const [pilihan, setPilihan] = useState({ pemasok: [], akun: [], aktif: true });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const niat = useIntentKey(kind === "tagihan" ? "rtb" : "rtj");

  useSaatBuka(open && `${kind}|${selectedEntity || ""}|${template?.id || "baru"}`, () => {
    setErr("");
    const t = template || {};
    setForm({ name: t.name || "", vendor_id: t.vendor_id || "", description: t.description || "",
      tax_mode: t.tax_mode || "non_ppn", ppn_amount: t.ppn_amount ? teksBaku(t.ppn_amount) : "",
      nominal_mode: t.nominal_mode || "tetap", hari_terbit: String(t.hari_terbit || 1),
      jatuh_tempo_hari: String(t.jatuh_tempo_hari || 0), mulai: t.mulai || todayWib().slice(0, 7), berakhir: t.berakhir || "" });
    setLines((t.lines || []).length ? t.lines.map((l) => ({ ...BARIS[kind], ...l,
      ...(kind === "tagihan" ? { amount: teksBaku(l.amount ?? "") } : { debit: String(l.debit || ""), credit: String(l.credit || "") }) }))
      : [{ ...BARIS[kind] }, ...(kind === "jurnal" ? [{ ...BARIS.jurnal }] : [])]);
    if (!satuPt) return;
    if (kind === "tagihan") {
      axios.get(`${API}/expense-bills/meta`).then((r) => setPilihan({ pemasok: r.data?.pemasok || [],
        akun: (r.data?.akun_beban || []).map((a) => ({ code: a.code, name: a.name })), aktif: r.data?.aktif !== false }))
        .catch((e) => setErr(apiErrorText(e, "Isian templat belum bisa dimuat.")));
    } else {
      axios.get(`${API}/gl/accounts`, { params: { entity_id: selectedEntity } })
        .then((r) => setPilihan({ pemasok: [], aktif: true, akun: (Array.isArray(r.data) ? r.data : [])
          .filter((a) => a.is_postable !== false && a.is_active !== false).map((a) => ({ code: a.code, name: a.name })) }))
        .catch((e) => setErr(apiErrorText(e, "Bagan akun belum bisa dimuat.")));
    }
  });

  const total = useMemo(() => (kind === "tagihan" ? totalTagihan(lines) : totalJurnal(lines).debit), [kind, lines]);
  const seimbang = kind === "jurnal" ? totalJurnal(lines).seimbang : true;
  const mati = !satuPt ? "Pilih satu PT dulu — templat berulang milik satu PT."
    : kind === "tagihan" && !pilihan.aktif ? "Tagihan biaya belum dipakai di PT ini (Pengaturan › Pembelian › Tagihan biaya)."
      : "";
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e?.target ? e.target.value : e }));
  const setBaris = (i, k, v) => setLines((ls) => ls.map((l, j) => (j === i ? { ...l, [k]: v } : l)));
  const opsiAkun = [{ value: "", label: "— Pilih akun —" }, ...pilihan.akun.map((a) => ({ value: a.code, label: `${a.code} · ${a.name}` }))];

  async function simpan() {
    if (mati) return;
    if (kind === "jurnal" && !seimbang) { setErr("Total debit harus sama dengan total kredit dan lebih dari 0."); return; }
    const isi = { name: form.name.trim(), nominal_mode: form.nominal_mode, hari_terbit: Number(form.hari_terbit) || 0,
      berakhir: form.berakhir,
      lines: lines.map((l) => (kind === "tagihan"
        ? { description: l.description.trim(), expense_account_code: l.expense_account_code, amount: Number(l.amount) || 0 }
        : { account_code: l.account_code, debit: Number(l.debit) || 0, credit: Number(l.credit) || 0,
          description: (l.description || "").trim() })) };
    if (kind === "tagihan") {
      Object.assign(isi, { vendor_id: form.vendor_id, tax_mode: form.tax_mode,
        ppn_amount: form.tax_mode === "ppn" ? Number(form.ppn_amount) || 0 : 0,
        jatuh_tempo_hari: Number(form.jatuh_tempo_hari) || 0 });
    } else {
      isi.description = form.description.trim();
    }
    if (!template) isi.mulai = form.mulai;
    setBusy(true); setErr("");
    try {
      const r = template
        ? await niat.send(isi, (k) => moneyPatch(`${API}${jenis.endpoint}/${template.id}`, isi, k))
        : await niat.send(isi, (k) => moneyPost(`${API}${jenis.endpoint}`, isi, k));
      onSaved?.(r.data, template ? `Templat ${r.data?.name || ""} diubah — berlaku untuk draf berikutnya.`
        : `Templat ${r.data?.name || ""} dibuat. Draf pertama lahir pada tanggal terbitnya.`);
    } catch (e) {
      setErr(apiErrorText(e, "Templat belum bisa disimpan."));
    } finally { setBusy(false); }
  }

  const kolom = kind === "tagihan" ? "grid-cols-[1.4fr_1.2fr_140px_32px]" : "grid-cols-[1.3fr_140px_140px_1fr_32px]";
  return (
    <FormModal open={open} onClose={onClose} title={template ? `Ubah ${jenis.what}` : `Buat ${jenis.what}`} icon={Repeat}
      size="lg" testId={`recurring-form-${kind}`} onSubmit={simpan} busy={busy} error={err}
      submitLabel={template ? "Simpan perubahan" : "Buat templat"} submitDisabled={!!mati}
      submitTestId={`recurring-save-${kind}`}
      subtitle={kind === "tagihan" ? "Tiap bulan lahir draf tagihan biaya — tidak tercatat sebagai hutang sebelum diajukan."
        : "Tiap bulan lahir draf usulan jurnal bertanggal akhir bulan — tidak terposting sebelum disetujui."}>
      {mati && <p className="mb-2 text-fs-12 text-kn-warning-text" data-testid={`recurring-mati-${kind}`}>{mati}</p>}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Nama templat *">
          <input className="field" data-testid="recurring-name" value={form.name || ""} onChange={set("name")}
            placeholder={kind === "tagihan" ? "mis. Sewa gudang Soreang" : "mis. Amortisasi sewa kantor"} />
        </Field>
        {kind === "tagihan" ? (
          <Field label="Pemasok non-produk *">
            <KNSelect data-testid="recurring-vendor" value={form.vendor_id || ""} className="field" searchable
              onValueChange={(v) => setForm((f) => ({ ...f, vendor_id: v || "" }))} placeholder="Pilih pemasok"
              options={[{ value: "", label: "— Pilih pemasok —" },
                ...pilihan.pemasok.map((p) => ({ value: p.id, label: p.code ? `${p.code} · ${p.name}` : p.name }))]} />
          </Field>
        ) : (
          <Field label="Uraian jurnal">
            <input className="field" data-testid="recurring-description" value={form.description || ""} onChange={set("description")} />
          </Field>
        )}
        <Field label="Terbit tiap tanggal (1–28) *">
          <input type="number" min={1} max={28} className="field" data-testid="recurring-hari" value={form.hari_terbit || ""}
            onChange={set("hari_terbit")} />
        </Field>
        <Field label="Nominal">
          <KNSelect data-testid="recurring-mode" value={form.nominal_mode || "tetap"} className="field"
            onValueChange={(v) => setForm((f) => ({ ...f, nominal_mode: v || "tetap" }))}
            options={[{ value: "tetap", label: "Tetap tiap bulan" },
              { value: "perkiraan", label: "Perkiraan — sesuaikan dengan tagihan nyata" }]} />
        </Field>
        <Field label="Mulai bulan *">
          <KNMonthPicker data-testid="recurring-mulai" value={form.mulai || ""} disabled={!!template} onChange={set("mulai")} />
        </Field>
        <Field label={kind === "tagihan" ? "Berakhir (akhir kontrak) *" : "Berakhir (kosong = tanpa batas)"}>
          <KNDatePicker data-testid="recurring-berakhir" value={form.berakhir || ""} onChange={set("berakhir")} />
        </Field>
        {kind === "tagihan" && (
          <Field label="Jatuh tempo (hari sesudah tanggal tagihan; 0 = ikut termin pemasok)">
            <input type="number" min={0} max={365} className="field" data-testid="recurring-jatuh-tempo"
              value={form.jatuh_tempo_hari || "0"} onChange={set("jatuh_tempo_hari")} />
          </Field>
        )}
      </div>

      <div className="mt-3 rounded-md border border-kn-divider" data-testid="recurring-lines">
        <div className={`grid ${kolom} gap-2 border-b border-kn-divider bg-kn-neutral-soft px-2.5 py-1.5 text-fs-11 font-semibold text-kn-text-2`}>
          {kind === "tagihan" ? (<><span>Uraian</span><span>Akun beban</span><span className="text-right">Nilai (Rp)</span><span /></>)
            : (<><span>Akun</span><span className="text-right">Debit</span><span className="text-right">Kredit</span><span>Keterangan</span><span /></>)}
        </div>
        {lines.map((l, i) => (
          <div key={i} className={`grid ${kolom} items-center gap-2 px-2.5 py-1.5`} data-testid={`recurring-line-${i}`}>
            {kind === "tagihan" ? (
              <>
                <input className="field" data-testid={`recurring-line-desc-${i}`} value={l.description}
                  onChange={(e) => setBaris(i, "description", e.target.value)} />
                <KNSelect data-testid={`recurring-line-akun-${i}`} value={l.expense_account_code} className="field"
                  onValueChange={(v) => setBaris(i, "expense_account_code", v || "")} options={opsiAkun} />
                <MoneyInput className="field text-right" showPreview={false} testId={`recurring-line-amount-${i}`}
                  value={l.amount} onChange={(v) => setBaris(i, "amount", v)} />
              </>
            ) : (
              <>
                <KNSelect data-testid={`recurring-line-akun-${i}`} value={l.account_code} className="field" searchable
                  onValueChange={(v) => setBaris(i, "account_code", v || "")} options={opsiAkun} />
                <MoneyInput className="field text-right" showPreview={false} testId={`recurring-line-debit-${i}`}
                  value={l.debit} onChange={(v) => setBaris(i, "debit", v)} />
                <MoneyInput className="field text-right" showPreview={false} testId={`recurring-line-credit-${i}`}
                  value={l.credit} onChange={(v) => setBaris(i, "credit", v)} />
                <input className="field" data-testid={`recurring-line-desc-${i}`} value={l.description || ""}
                  onChange={(e) => setBaris(i, "description", e.target.value)} />
              </>
            )}
            <button type="button" className="icon-button" aria-label={`Hapus baris ${i + 1}`} disabled={lines.length <= (kind === "jurnal" ? 2 : 1)}
              data-testid={`recurring-line-remove-${i}`} onClick={() => setLines((ls) => ls.filter((_, j) => j !== i))}>
              <Trash2 size={13} />
            </button>
          </div>
        ))}
        <div className="px-2.5 py-1.5">
          <button type="button" className="link-button" data-testid="recurring-line-add"
            onClick={() => setLines((ls) => [...ls, { ...BARIS[kind] }])}><Plus size={12} /> Tambah baris</button>
        </div>
      </div>
      {kind === "tagihan" && (
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <Field label="Pajak">
            <KNSelect data-testid="recurring-tax" value={form.tax_mode || "non_ppn"} className="field"
              onValueChange={(v) => setForm((f) => ({ ...f, tax_mode: v || "non_ppn" }))}
              options={[{ value: "non_ppn", label: "Tanpa PPN" }, { value: "ppn", label: "Dengan PPN masukan" }]} />
          </Field>
          {form.tax_mode === "ppn" && (
            <Field label="PPN tiap bulan (sesuai faktur)">
              <MoneyInput className="field text-right" testId="recurring-ppn" value={form.ppn_amount || ""} onChange={set("ppn_amount")} />
            </Field>
          )}
        </div>
      )}
      <p className="mt-3 rounded-md bg-kn-neutral-soft px-3 py-2 text-fs-12" data-testid="recurring-total">
        {kind === "tagihan" ? "Nilai tiap bulan (sebelum PPN)" : "Total debit = kredit"}: <b className="tabular-nums">{formatCurrency(total)}</b>
        {kind === "jurnal" && !seimbang && <span className="ml-2 text-kn-danger-text">belum seimbang</span>}
      </p>
    </FormModal>
  );
}
