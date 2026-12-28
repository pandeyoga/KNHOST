/**
 * ContractFormModal (FASE D/E) — buat/ubah kontrak mitra & supplier.
 * Basis tarif BEBAS (D-07) + biaya tambahan + susut standar (D-05) + toleransi (D-09).
 */
import { useEffect, useMemo, useState } from "react";
import KNDatePicker from "@/components/KNDatePicker";
import MoneyInput from "@/components/MoneyInput";
import { Trash2 } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import KNSelect from "../../../components/KNSelect";
import MakloonSelect from "../../../components/MakloonSelect";
import ProductSelect from "../../../components/ProductSelect";
import EntityBadge from "../../../components/EntityBadge";
import {
  AUX_BASIS_OPTIONS, createContract, FALLBACK_BASIS_LABELS, fetchEnum, patchContract, tariffPreview,
} from "../makloon/makloonApi";
import Button, { IconButton } from "../../../components/Button";
import { BELUM_BERUBAH } from "../../../utils/simpanUsang";
import useSimpanUsang from "../../../hooks/useSimpanUsang";
import FormModal from "../../../components/FormModal";
import apiErrorText from "../../../utils/apiError";
import { formatCurrency, isMasked } from "../../../utils/formatters";
import { adaNilai, angkaKirim } from "../../../utils/isianTertutup";
import { Angka, Bagian, Isian } from "../daftarBagian";
import { PILIHAN_PPN, teksPpn } from "../../admin/po/hargaBeli";
import { parseDecimal, teksBaku } from "../../../utils/decimalInput";

const TYPE_OPTS = [
  { value: "makloon", label: "Ongkos makloon" },
  { value: "purchase", label: "Harga beli barang" },
  // UAT 24 Okt (audit UI tahap 2) — G4-02: harga antar-PT hanya tampil saat UBAH; yang baru dibuat lewat isi massal.
  { value: "internal", label: "Harga antar-PT" },
];
const CREATE_TYPE_OPTS = TYPE_OPTS.filter((o) => o.value !== "internal");

// G4-07 — nama variabel rumus diberi label manusia; menekannya menyisipkan namanya.
const FORMULA_VARS = [
  { code: "basis_qty", label: "Jumlah yang dihitung" },
  { code: "rate", label: "Harga" },
  { code: "qty_base", label: "Jumlah satuan dasar" },
  { code: "gsm", label: "Gramasi" },
  { code: "lebar", label: "Lebar kain" },
  { code: "ppi", label: "PPI" },
  { code: "roll_count", label: "Jumlah roll" },
  { code: "colors", label: "Jumlah warna" },
  { code: "repeats", label: "Jumlah ulangan motif" },
];
const QTY_SOURCE_OPTS = [
  { value: "output", label: "Jumlah hasil" },
  { value: "input", label: "Jumlah bahan" },
];

export default function ContractFormModal({ contract, selectedEntity, onClose, onSaved, onError }) {
  const isEdit = Boolean(contract?.id);
  const [processOptions, setProcessOptions] = useState([]);
  const [basisOptions, setBasisOptions] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  const [sim, setSim] = useState(null);
  const [simQty, setSimQty] = useState("100");

  const isiDari = (k) => ({
    contract_type: k?.contract_type || "makloon",
    partner_id: k?.partner_id || "",
    partner_name: k?.partner_name || "",
    title: k?.title || "",
    process_type: k?.process_type || "tenun",
    product_id: k?.product_id || "",
    product_name: k?.product_name || "",
    input_product_id: k?.input_product_id || "",
    tariff_basis: k?.tariff_basis || "meter",
    tariff_rate: teksBaku(k?.tariff_rate ?? ""),
    ppn: teksPpn(k?.price_includes_ppn),
    tariff_formula: k?.tariff_formula || "",
    tariff_qty_source: k?.tariff_qty_source || "output",
    ppi: teksBaku(k?.ppi ?? ""),
    min_charge: teksBaku(k?.min_charge ?? ""),
    shrinkage_pct: teksBaku(k?.shrinkage_pct ?? ""),
    tolerance_pct: k?.tolerance_pct == null ? "" : teksBaku(k.tolerance_pct),
    yield_factor: teksBaku(k?.yield_factor ?? ""),
    byproduct_pct: teksBaku(k?.byproduct_pct ?? ""),
    moq: teksBaku(k?.moq ?? ""),
    lead_time_days: String(k?.lead_time_days ?? ""),
    valid_from: k?.valid_from || "",
    valid_to: k?.valid_to || "",
    status: k?.status || "active",
    notes: k?.notes || "",
    aux_fees: (k?.aux_fees || []).map((a) => ({ ...a, amount: teksBaku(a.amount ?? "") })),
  });
  const [f, setF] = useState(() => isiDari(contract));
  const badan = (f) => {
    const body = {
      contract_type: f.contract_type, partner_id: f.partner_id, partner_name: f.partner_name,
      title: f.title, process_type: f.contract_type === "makloon" ? f.process_type : "",
      product_id: f.product_id, input_product_id: f.input_product_id,
      tariff_basis: f.tariff_basis, tariff_rate: angkaKirim(f.tariff_rate),
      ...(f.contract_type === "purchase" && f.ppn ? { price_includes_ppn: f.ppn === "yes" } : {}),
      tariff_formula: f.tariff_formula, tariff_qty_source: f.tariff_qty_source,
      ppi: parseDecimal(f.ppi) || 0, min_charge: angkaKirim(f.min_charge),
      shrinkage_pct: parseDecimal(f.shrinkage_pct) || 0,
      yield_factor: parseDecimal(f.yield_factor) || 0,
      byproduct_pct: parseDecimal(f.byproduct_pct) || 0,
      moq: parseDecimal(f.moq) || 0, lead_time_days: parseInt(f.lead_time_days, 10) || 0,
      valid_from: f.valid_from, valid_to: f.valid_to, status: f.status, notes: f.notes,
      // Baris yang jumlahnya tidak tampil tetap ikut (tanpa jumlah); `line_id` = pengenal baris dari server.
      aux_fees: (f.aux_fees || []).filter((a) => adaNilai(a.amount))
        .map((a) => ({ line_id: a.line_id || "", code: a.code || a.label || "biaya", label: a.label || a.code || "Biaya",
                       basis: a.basis || "lumpsum", amount: angkaKirim(a.amount) })),
      entity_id: selectedEntity && selectedEntity !== "all" ? selectedEntity : "",
    };
    if (f.tolerance_pct !== "") body.tolerance_pct = parseDecimal(f.tolerance_pct);
    return body;
  };
  const usang = useSimpanUsang(contract, { isiDari, badan, terapkan: (p) => setF((x) => ({ ...x, ...p })) });   // P1-C
  const set = (patch) => setF((p) => ({ ...p, ...patch }));

  useEffect(() => {
    (async () => {
      const [pe, be, sup] = await Promise.all([
        fetchEnum("process_type").catch(() => null),
        fetchEnum("tariff_basis").catch(() => null),
        axios.get(`${API}/suppliers`).catch(() => ({ data: [] })),
      ]);
      setProcessOptions((pe?.values || []).map((v) => ({ value: v.value, label: v.label })));
      setBasisOptions((be?.values || Object.entries(FALLBACK_BASIS_LABELS).map(([value, label]) => ({ value, label })))
        .map((v) => ({ value: v.value, label: v.label })));
      setSuppliers(Array.isArray(sup.data) ? sup.data : []);
    })();
  }, []);

  const supOpts = useMemo(
    () => [{ value: "", label: "Pilih pemasok" }, ...suppliers.map((s) => ({ value: s.id, label: s.name }))],
    [suppliers]);

  const runSim = async () => {
    setErr("");
    if (!f.product_id) { setErr("Pilih barangnya dulu untuk mencoba hitungannya."); return; }
    if ([f.tariff_rate, f.min_charge, ...(f.aux_fees || []).map((a) => a.amount)].some(isMasked)) {
      setErr("Harga kontrak ini tidak tampil untuk akun Anda, jadi hitungannya tidak bisa dicoba di sini."); return;
    }
    try {
      const res = await tariffPreview({
        product_id: f.product_id, qty: parseDecimal(simQty) || 0,
        tariff_basis: f.tariff_basis, tariff_rate: parseDecimal(f.tariff_rate) || 0,
        tariff_formula: f.tariff_formula, min_charge: parseDecimal(f.min_charge) || 0,
        ppi: parseDecimal(f.ppi) || 0, colors: 1, repeats: 1,
        aux_fees: (f.aux_fees || []).filter((a) => adaNilai(a.amount))
          .map((a) => ({ ...a, amount: parseDecimal(a.amount) || 0 })),
      });
      setSim(res);
    } catch (e) { setErr(apiErrorText(e, "Hitungan belum bisa dicoba.")); }
  };

  const save = async () => {
    setErr("");
    if (!f.partner_id) { setErr(f.contract_type === "makloon" ? "Pilih mitranya dulu." : "Pilih pemasoknya dulu."); return; }
    if (f.contract_type === "makloon" && !f.process_type) { setErr("Pilih jenis prosesnya dulu."); return; }
    const { isi, dilihat, ada } = usang.susun(f);
    if (isEdit && !ada) { setErr(BELUM_BERUBAH); return; }
    setSaving(true); usang.lupakan();
    try {
      if (isEdit) await patchContract(contract.id, { ...isi, dilihat });
      else await createContract(badan(f));
      onSaved?.();
    } catch (e) {
      if (!usang.tangkap(e)) setErr(apiErrorText(e, "Kontrak belum tersimpan. Coba lagi."));
      setSaving(false);
    }
  };

  const addAux = () => set({ aux_fees: [...(f.aux_fees || []), { code: "", label: "", basis: "lumpsum", amount: "" }] });
  const updAux = (i, k, v) => set({ aux_fees: f.aux_fees.map((a, idx) => (idx === i ? { ...a, [k]: v } : a)) });

  const makloon = f.contract_type === "makloon";
  const internal = f.contract_type === "internal";
  const angka = (key, label, testId, sisa = {}) => (
    <Isian label={label}><Angka penuh label={label} testId={testId} value={f[key]} onChange={(v) => set({ [key]: v })} {...sisa} /></Isian>
  );
  const proses = (
    <Isian label="Jenis proses *">
      <KNSelect data-testid="contract-process" className="field" value={f.process_type} onValueChange={(v) => set({ process_type: v })} options={processOptions} />
    </Isian>
  );
  return (
    <FormModal open onClose={onClose} size="lg" testId="contract-form-modal" busy={saving} error={err} usang={usang}
      title={isEdit ? `Ubah kontrak ${contract.contract_number}` : "Buat kontrak harga"}
      footer={<div className="kn-modal-actions">
        <Button onClick={onClose} disabled={saving}>Batal</Button>
        <Button jenis="utama" testId="contract-save" sibuk={saving} onClick={save}>Simpan kontrak</Button>
      </div>}>
      <div className="grid gap-5">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 md:grid-cols-3">
          <Isian label="Jenis kontrak">
            <KNSelect data-testid="contract-type" className="field" value={f.contract_type}
              onValueChange={(v) => set({ contract_type: v, partner_id: "", partner_name: "" })}
              options={isEdit ? TYPE_OPTS : CREATE_TYPE_OPTS} disabled={isEdit} />
          </Isian>
          {isEdit ? (
            // G4-02 — mitra tidak bisa diganti setelah kontrak dibuat (server mengabaikan partner_id saat ubah): hanya dibaca.
            <Isian label={internal ? "Penjual dan pembeli" : makloon ? "Mitra makloon" : "Pemasok"}>
              <div className="flex min-h-[38px] items-center gap-1.5 text-fs-14" data-testid="contract-partner-readonly" title="Untuk mitra lain, buat kontrak baru.">
                {internal && <><EntityBadge entityId={contract.entity_id} /><span className="text-kn-text-2">ke</span></>}
                <span className="truncate font-semibold">{f.partner_name || "—"}</span>
              </div>
            </Isian>
          ) : makloon ? (
            <Isian label="Mitra makloon *">
              <MakloonSelect value={f.partner_id} valueName={f.partner_name} processType={f.process_type}
                triggerTestId="contract-partner" onSelect={(m) => set({ partner_id: m.id, partner_name: m.name })} />
            </Isian>
          ) : (
            <Isian label="Pemasok *">
              <KNSelect data-testid="contract-supplier" className="field" value={f.partner_id} searchable
                onValueChange={(v) => set({ partner_id: v, partner_name: suppliers.find((s) => s.id === v)?.name || "" })}
                options={supOpts} />
            </Isian>
          )}
          {makloon && proses}
          <Isian label="Barang">
            <ProductSelect value={f.product_id} valueName={f.product_name} triggerTestId="contract-product" label="Semua barang"
              onSelect={(p) => set({ product_id: p.id, product_name: p.name })} />
          </Isian>
          <Isian label="Judul">
            <input data-testid={makloon && !isEdit ? "contract-title-mk" : "contract-title"} className="field" value={f.title} onChange={(e) => set({ title: e.target.value })} placeholder="Boleh kosong" />
          </Isian>
          <Isian label="Berlaku dari"><KNDatePicker data-testid="contract-valid-from" value={f.valid_from} onChange={(v) => set({ valid_from: v })} /></Isian>
          <Isian label="Berlaku sampai"><KNDatePicker data-testid="contract-valid-to" value={f.valid_to} onChange={(v) => set({ valid_to: v })} /></Isian>
        </div>
        {!isEdit && <p className="text-fs-12 text-kn-text-2" data-testid="contract-internal-hint">Harga antar-PT diisi lewat tombol Isi massal harga internal atau menu Antar PT.</p>}
        {internal && <p className="text-fs-14 text-kn-text-2" data-testid="contract-internal-note">Harga per satuan untuk kiriman ke {f.partner_name || "PT pembeli"}.</p>}

        <Bagian judul="Harga">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 md:grid-cols-4">
            <Isian label="Harga, Rp"><MoneyInput testId="contract-rate" className="field" value={f.tariff_rate} onChange={(v) => set({ tariff_rate: v })} /></Isian>
            {f.contract_type === "purchase" && <Isian label="Harga itu"><KNSelect data-testid="contract-price-incl" className="field" value={f.ppn} placeholder="Ikut pengaturan PPN" onValueChange={(v) => set({ ppn: v })} options={PILIHAN_PPN} /></Isian>}
            <Isian label="Dihitung per">
              <KNSelect data-testid="contract-basis" className="field" value={f.tariff_basis} onValueChange={(v) => set({ tariff_basis: v })} options={basisOptions} />
            </Isian>
            <Isian label="Dikalikan dengan">
              <KNSelect data-testid="contract-qty-source" className="field" value={f.tariff_qty_source} onValueChange={(v) => set({ tariff_qty_source: v })} options={QTY_SOURCE_OPTS} />
            </Isian>
            <Isian label="Tagihan paling sedikit, Rp"><MoneyInput testId="contract-min-charge" className="field" value={f.min_charge} onChange={(v) => set({ min_charge: v })} /></Isian>
          </div>

          <div className="mt-4">
            <div className="mb-1 flex items-center justify-between gap-3">
              <span className="field-label !mb-0">Biaya tambahan, misalnya screen</span>
              <Button jenis="teks" kecil testId="contract-add-aux" onClick={addAux}>Tambah biaya</Button>
            </div>
            {(f.aux_fees || []).map((a, i) => (
              <div key={i} className="mb-2 grid grid-cols-[1fr_auto] items-start gap-2 sm:grid-cols-[1.4fr_1fr_1fr_auto]">
                <input className="field col-span-2 sm:col-span-1" aria-label="Nama biaya" placeholder="Nama biaya" value={a.label} data-testid={`contract-aux-label-${i}`} onChange={(e) => updAux(i, "label", e.target.value)} />
                <span className="col-span-2 sm:col-span-1"><KNSelect className="field" value={a.basis} onValueChange={(v) => updAux(i, "basis", v)} options={AUX_BASIS_OPTIONS} /></span>
                <MoneyInput className="field" testId={`contract-aux-amount-${i}`} value={a.amount} placeholder="Rp" onChange={(v) => updAux(i, "amount", v)} />
                <IconButton icon={Trash2} label="Hapus biaya" testId={`contract-aux-hapus-${i}`} onClick={() => set({ aux_fees: f.aux_fees.filter((_, x) => x !== i) })} />
              </div>
            ))}
          </div>
        </Bagian>

        <Bagian judul="Perkiraan">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 md:grid-cols-4">
            {angka("shrinkage_pct", "Susut biasa, %", "contract-shrinkage")}
            {angka("tolerance_pct", "Batas selisih wajar, %", "contract-tolerance", { placeholder: "Ikut pengaturan" })}
            {angka("yield_factor", "Hasil per 1 bahan", "contract-yield", { placeholder: "Dihitung dari gramasi" })}
            {angka("byproduct_pct", "Barang sisa, %", "contract-byproduct")}
            {angka("moq", "Pesan paling sedikit", "contract-moq")}
            {angka("lead_time_days", "Lama kerja, hari", "contract-lead-time")}
            {angka("ppi", "PPI", "contract-ppi", { placeholder: "Ikut data barang" })}
          </div>
        </Bagian>

        <details open={Boolean(f.tariff_formula)}>
          <summary className="cursor-pointer text-fs-14 font-semibold text-kn-action">Rumus harga khusus</summary>
          <div className="mt-2 grid gap-2">
            <input data-testid="contract-formula" aria-label="Rumus harga" className="field font-mono" value={f.tariff_formula} onChange={(e) => set({ tariff_formula: e.target.value })} placeholder="Kosong = harga × jumlah" />
            {/* UAT 24 Okt (audit UI tahap 2) — G4-07: variabel rumus berlabel manusia; klik untuk menyisipkan. */}
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-fs-12" data-testid="contract-formula-vars">
              <span className="text-kn-text-2">Sisipkan</span>
              {FORMULA_VARS.map((v) => (
                <button key={v.code} type="button" className="link-button" title={`Nama di rumus: ${v.code}`} data-testid={`contract-formula-var-${v.code}`}
                  onClick={() => set({ tariff_formula: `${(f.tariff_formula || "").trimEnd()}${f.tariff_formula?.trim() ? " " : ""}${v.code}` })}>{v.label}</button>
              ))}
            </div>
            <p className="text-fs-12 text-kn-text-2">Contoh: <span className="font-mono">basis_qty * rate + colors * 150000</span></p>
          </div>
        </details>

        <Bagian judul="Coba hitung">
          <div className="flex flex-wrap items-end gap-2">
            <Isian label="Jumlah" className="w-32"><Angka penuh label="Jumlah untuk dicoba" testId="contract-sim-qty" value={simQty} onChange={setSimQty} /></Isian>
            <Button testId="contract-simulate" onClick={runSim}>Hitung</Button>
            </div>
          {sim && (
            <div className="mt-2 text-fs-14" data-testid="contract-sim-result">
              <p className="font-semibold tabular-nums">{formatCurrency(sim.amount || 0)}</p>
              <ul className="text-fs-12 text-kn-text-2">{(sim.explain || []).map((l, i) => <li key={i}>{l}</li>)}</ul>
            </div>
          )}
        </Bagian>

        <Isian label="Catatan"><input data-testid="contract-notes" className="field" value={f.notes} onChange={(e) => set({ notes: e.target.value })} placeholder="Boleh kosong" /></Isian>
      </div>
    </FormModal>
  );
}
