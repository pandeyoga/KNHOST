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
import { moneyPatch, moneyPost } from "../../utils/moneyRequest";
import { confirmMoney, rupiahText } from "../../utils/moneyConfirm";
import { useEntityScope } from "../../context/EntityScopeContext";
import { formatCurrency, formatDate, todayWib } from "../../utils/formatters";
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

/** PP-15 (PG-515) — isian formulir dari draf yang sudah ada. */
export const isianDraf = (bill) => ({
  form: { vendor_id: bill.supplier_id || "", supplier_invoice_no: bill.supplier_invoice_no || "", bill_date: String(bill.bill_date || "").slice(0, 10), due_date: String(bill.due_date || "").slice(0, 10),
    tax_mode: Number(bill.ppn_amount) > 0 ? "ppn" : "non_ppn", ppn_amount: teksBaku(bill.ppn_amount || ""), notes: bill.notes || "" },
  lines: (bill.items || []).map((it) => ({ ...BARIS_KOSONG, jenis: it.jenis_baris || "biaya", description: it.description || it.product_name || "",
    expense_account_code: it.jenis_baris && it.jenis_baris !== "biaya" ? "" : it.expense_account_code || "", amount: teksBaku(it.line_total ?? it.subtotal ?? ""),
    category: it.aset?.category || "", adp_id: it.aset?.adp_id || "", asset_name: it.aset?.name || "", serial_number: it.aset?.serial_number || "", location_id: it.aset?.location_id || "" })),
});

/** `bill` = draf yang diubah (PP-15); tanpa itu formulirnya membuat tagihan baru. */
export default function ExpenseBillModal({ open, selectedEntity, vendorId = "", bill = null, onClose, onCreated }) {
  const { entities } = useEntityScope();
  const satuPt = !!selectedEntity && selectedEntity !== "all";
  const [meta, setMeta] = useState(null);
  const [metaErr, setMetaErr] = useState("");
  const [form, setForm] = useState({});
  const [lines, setLines] = useState([{ ...BARIS_KOSONG }]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const niat = useIntentKey(bill ? "ebubah" : "ebnew");
  const billId = bill?.id || "";
  // PP-15 (PG-366, 1001) — ongkir ekspedisi ini yang belum dibayar; satu faktur boleh menagih beberapa perjalanan.
  const [ongkir, setOngkir] = useState([]);
  const [dipilih, setDipilih] = useState([]);

  useEffect(() => {
    if (!open) return;
    setErr(""); setMetaErr("");
    setForm({ vendor_id: vendorId, supplier_invoice_no: "", bill_date: todayWib(), due_date: "", tax_mode: "non_ppn",
      ppn_amount: "", notes: "" });
    setLines([{ ...BARIS_KOSONG }]);
    setDipilih([]);
    if (bill) { const x = isianDraf(bill); setForm(x.form); setLines(x.lines.length ? x.lines : [{ ...BARIS_KOSONG }]); }
    if (!satuPt) { setMeta(null); return; }
    axios.get(`${API}/expense-bills/meta`).then((r) => setMeta(r.data || {}))
      .catch((e) => { setMeta(null); setMetaErr(apiErrorText(e, "Isian tagihan biaya belum bisa dimuat.")); });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- draf yang sama dimuat sekali saat formulirnya dibuka
  }, [open, vendorId, satuPt, selectedEntity, billId]);
  useEffect(() => {
    setOngkir([]); setDipilih([]);
    if (!open || billId || !form.vendor_id || !satuPt) return undefined;
    let hidup = true;
    Promise.resolve(axios.get(`${API}/expense-bills/ongkir-belum-dibayar`, { params: { vendor_id: form.vendor_id } }))
      .then((r) => { if (hidup) setOngkir(Array.isArray(r?.data) ? r.data : []); }).catch(() => {});
    return () => { hidup = false; };
  }, [open, billId, form.vendor_id, satuPt]);
  /** Ongkir yang dicentang mengisi nilai baris pertama; barisnya bertambah sendiri tidak pernah. */
  function pilihOngkir(id) {
    const kini = dipilih.includes(id) ? dipilih.filter((x) => x !== id) : [...dipilih, id];
    const baris = ongkir.filter((x) => kini.includes(x.id));
    setDipilih(kini);
    setLines((ls) => ls.map((l, i) => (i ? l : { ...l, amount: teksBaku(baris.reduce((s, x) => s + Math.round(Number(x.amount) * 100), 0) / 100 || ""),
      description: baris.length ? `Ongkir ${baris.map((x) => x.number).join(", ")}`.slice(0, 200) : "" })));
  }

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
      title: bill ? "Simpan perubahan draf?" : "Simpan tagihan biaya?",
      effect: `Tagihan biaya dari ${vendor?.name || bill?.supplier_name || "pemasok"} disimpan sebagai draf. Ajukan dari rinciannya supaya `
        + "dicatat sebagai hutang.",
      amount: jumlah.total, entityId: selectedEntity, entities, confirmLabel: "Simpan tagihan", testId: "eb-confirm",
    });
    if (!ok) return;
    const payload = {
      vendor_id: form.vendor_id, supplier_invoice_no: form.supplier_invoice_no.trim(), bill_date: form.bill_date,
      due_date: form.due_date, tax_mode: form.tax_mode, ppn_amount: form.tax_mode === "ppn" ? jumlah.ppn : 0,
      notes: form.notes, lines: barisKirim(lines), ...(dipilih.length ? { ongkir_ids: dipilih } : {}),
    };
    setBusy(true); setErr("");
    try {
      const r = await niat.send({ ...payload, id: bill?.id || "" }, (k) => (bill ? moneyPatch(`${API}/expense-bills/${bill.id}`, payload, k) : moneyPost(`${API}/expense-bills`, payload, k)));
      onCreated?.(r.data, bill ? `Draf ${r.data?.bill_number || bill.bill_number} diperbarui.` : `Tagihan biaya ${r.data?.bill_number || ""} disimpan sebagai draf.`);
    } catch (e) {
      setErr(apiErrorText(e, "Tagihan biaya belum bisa disimpan."));
    } finally { setBusy(false); }
  }

  const batas = catatanBatas(meta?.kontrol);
  return (
    <FormModal open={open} onClose={onClose} title={bill ? `Ubah draf ${bill.bill_number || "tagihan biaya"}` : "Buat tagihan biaya"} icon={Receipt} size="lg" testId="expense-bill-form"
      subtitle="Biaya dari pemasok non-produk (tanpa PO dan barang); hutangnya dicatat di Hutang Biaya."
      onSubmit={simpan} submitLabel={bill ? "Simpan perubahan" : "Simpan tagihan"} busy={busy} error={err} submitDisabled={!!mati || !meta}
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

      {ongkir.length > 0 && (
        <fieldset className="mt-3 rounded-md border border-kn-divider p-3" data-testid="expense-bill-ongkir">
          <legend className="px-1 text-fs-12 font-semibold text-kn-text-2">Ongkir yang belum dibayar ke pemasok ini</legend>
          <p className="mb-2 text-fs-12 text-kn-text-2">Centang perjalanan yang ditagih faktur ini, supaya ongkirnya tercatat sudah ditagih dan tidak dibayar dua kali.</p>
          <div className="max-h-44 space-y-1 overflow-auto">
            {ongkir.map((x) => (
              <label key={x.id} className="flex cursor-pointer items-center gap-2 text-fs-13">
                <input type="checkbox" checked={dipilih.includes(x.id)} onChange={() => pilihOngkir(x.id)} data-testid={`expense-bill-ongkir-${x.id}`} />
                <span className="min-w-0 flex-1">{x.number}<span className="text-kn-text-2"> · {formatDate(x.tanggal)}</span></span>
                <span className="tabular-nums">{formatCurrency(x.amount)}</span>
              </label>
            ))}
          </div>
        </fieldset>
      )}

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
