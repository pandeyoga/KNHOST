/**
 * ADAPTASI P1c — formulir draf Barang Masuk Manual (`FormModal`; spec §6.2, B-1, B-2, B-5).
 *
 * Kepala: gudang · tanggal barang datang (≤ hari ini) · asal (nama pemasok, opsional) · no. surat jalan pemasok · catatan.
 * Baris: produk (master) · lot (teks persis di kain/Excel, B-2) · grade (kosong = master produk) · satuan input (dari
 * produk + master satuan; konversi oleh server) · rak (opsional) · HPP per satuan (hanya pemegang izin lihat HPP; kosong =
 * HPP master, B-5) · **panjang per roll** (`parseLengths`: "55, 52,5" per baris atau input cepat "3 x 55").
 * Petunjuk B-1 tampil di atas isian (bagian yang dibuka, pola UI §1.4). Simpan = draf (`POST`/`PUT
 * /inventory/manual-receipts`, ber-`Idempotency-Key`); posting dari rinciannya. Galat server tampil di pop-up ini.
 */
import { useMemo, useState } from "react";
import { PackagePlus, Plus, Trash2 } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import BinSelect from "../../../components/BinSelect";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "../../../components/KNDatePicker";
import KNSelect from "../../../components/KNSelect";
import MoneyInput from "../../../components/MoneyInput";
import PemilikBarang, { usePemilikBarang } from "../../../components/PemilikBarang";   // G3-A
import { can } from "../../../config/roles";
import useDomainEnums from "../../../hooks/useDomainEnums";
import useIntentKey from "../../../hooks/useIntentKey";
import useUomConversions from "../../../hooks/useUomConversions";
import { formatQty, todayWib } from "../../../utils/formatters";
import { unitOptions } from "../../../utils/uom";
import { denganKunci, ringkasPanjang, teksGalat, useIsianBerubah } from "./manualShared";
import { lengthsText, parseLengths } from "./parseLengths";
import ProductSelect from "../../../components/ProductSelect";
import { useBarangDikenal } from "../../../hooks/useKatalog";
import { teksBaku } from "../../../utils/decimalInput";

let nomorBaris = 0;
const barisBaru = () => ({ key: `b${(nomorBaris += 1)}`, line_id: "", product_id: "", lot: "", grade: "", unit: "",
  unit_cost: "", bin_id: "", panjang: "" });
const dariDokumen = (ln) => ({ ...barisBaru(), line_id: ln.line_id || "", product_id: ln.product_id || "",
  lot: ln.lot || "", grade: ln.grade || "", unit: ln.unit || "", bin_id: ln.bin_id || "",
  // MoneyInput memegang teks KANONIK ("45000", "1250.5"): "45.000" yang diketik = Rp 45.000, bukan 45 (tinjauan P1c 3)
  unit_cost: ln.unit_cost === null || ln.unit_cost === undefined ? "" : teksBaku(ln.unit_cost),
  panjang: lengthsText(ln.lengths) });

export default function ManualReceiptForm({ doc = null, user, warehouses = [], petunjuk, onClose, onSaved }) {
  const lihatHpp = can(user?.permissions, "costing", "view");
  const { options: enumOptions } = useDomainEnums();
  useUomConversions();   // FASE U — satuan dari master ikut ditawarkan `unitOptions`
  const intent = useIntentKey("bmm");
  const [kepala, setKepala] = useState(() => ({
    warehouse_id: doc?.warehouse_id || (warehouses.length === 1 ? warehouses[0].id : ""),
    date: doc?.date || todayWib(), supplier_name: doc?.supplier_name || "",
    // tinjauan P1c 10 — draf yang terhubung ke pemasok master tetap terhubung selama namanya tidak diubah
    supplier_id: doc?.supplier_id || "",
    supplier_dn_number: doc?.supplier_dn_number || "", note: doc?.note || "",
  }));
  const [baris, setBaris] = useState(() => (doc?.lines?.length ? doc.lines.map(dariDokumen) : [barisBaru()]));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const pemilik = usePemilikBarang();   // draf baru saja: PT draf yang sudah ada tetap
  const berubah = useIsianBerubah({ kepala, baris });   // tinjauan akhir m6

  const [barang, ingatBarang] = useBarangDikenal(baris.map((b) => b.product_id));   // G5-D — dicari di server, bukan dari dasbor
  const produkById = useMemo(() => Object.fromEntries(barang.map((p) => [p.id, p])), [barang]);
  const opsiGudang = useMemo(() => warehouses.map((w) => ({ value: w.id, label: w.name || w.code || "Gudang tanpa nama" })),
    [warehouses]);
  const opsiGrade = [{ value: "", label: "Ikut master produk" }, ...enumOptions("grade")];
  const hasil = baris.map((b) => parseLengths(b.panjang, { unit: b.unit }));
  const total = hasil.reduce((s, h) => s + h.lengths.length, 0);
  const ringkasTotal = ringkasPanjang(baris.flatMap((b, i) => hasil[i].lengths.map((qty) => ({ qty, unit: b.unit }))));

  const ubahKepala = (k, v) => setKepala((x) => ({ ...x, [k]: v }));
  const ubahBaris = (key, patch) => setBaris((xs) => xs.map((b) => (b.key === key ? { ...b, ...patch } : b)));
  const pilihProduk = (b, p) => {
    ingatBarang(p);
    const sah = unitOptions(p).some((o) => o.value === b.unit);
    ubahBaris(b.key, { product_id: p.id, unit: sah && b.unit ? b.unit : (p.base_unit || "") });
  };

  function periksa() {
    if (!kepala.warehouse_id) return "Pilih gudang tujuan barang masuk.";
    if (!doc && pemilik.kurang) return pemilik.kurang;
    if (!kepala.date) return "Isi tanggal barang datang.";
    if (kepala.date > todayWib()) return "Tanggal barang datang tidak boleh sesudah hari ini.";
    for (let i = 0; i < baris.length; i += 1) {
      const b = baris[i];
      const pfx = `Baris ${i + 1}: `;
      if (!b.product_id) return `${pfx}pilih produk.`;
      if (!b.lot.trim()) return `${pfx}isi lot (teks persis seperti di kain/Excel, mis. LOT 7).`;
      if (hasil[i].error) return pfx + hasil[i].error;
      if (!hasil[i].lengths.length) return `${pfx}isi panjang per roll.`;
      if (lihatHpp && String(b.unit_cost).trim() !== "") {
        const n = Number(b.unit_cost);
        if (!Number.isFinite(n) || n < 0) return `${pfx}HPP harus angka 0 atau lebih (kosongkan untuk HPP master produk).`;
      }
    }
    return "";
  }

  async function simpan() {
    const salah = periksa();
    if (salah) { setErr(salah); return; }
    const body = {
      ...(doc ? {} : pemilik.isian()), ...kepala, supplier_name: kepala.supplier_name.trim(), supplier_dn_number: kepala.supplier_dn_number.trim(),
      note: kepala.note.trim(),
      lines: baris.map((b, i) => ({
        line_id: b.line_id, product_id: b.product_id, lot: b.lot.trim(), grade: b.grade, unit: b.unit,
        unit_cost: lihatHpp && String(b.unit_cost).trim() !== "" ? Number(b.unit_cost) || null : null,
        bin_id: b.bin_id || null, lengths: hasil[i].lengths,
      })),
    };
    setBusy(true); setErr("");
    try {
      const url = `${API}/inventory/manual-receipts${doc ? `/${doc.id}` : ""}`;
      const r = await intent.send({ id: doc?.id || "", ...body },
        (k) => (doc ? axios.put(url, body, denganKunci(k)) : axios.post(url, body, denganKunci(k))));
      onSaved?.(r.data);
    } catch (e) {
      setErr(teksGalat(e, "Draf Barang Masuk Manual belum tersimpan."));
    } finally { setBusy(false); }
  }

  return (
    <FormModal open onClose={onClose} dirty={berubah} size="lg" icon={PackagePlus} testId="bmm-form"
      title={doc ? `Ubah draf ${doc.number}` : "Barang Masuk Manual baru"}
      subtitle="Barang datang tanpa PO · stok masuk saat diposting (tanpa jurnal, mode adaptasi)"
      onSubmit={simpan} submitLabel="Simpan draf" submitTestId="bmm-form-submit" busy={busy} error={err}>
      <div className="grid gap-3">
        <p className="rounded-lg bg-kn-warning-soft px-3 py-2 text-fs-12 text-kn-warning-text" data-testid="bmm-form-petunjuk">
          {petunjuk}
        </p>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          <label className="col-span-2 sm:col-span-1"><span className="field-label">Gudang <span className="req">*</span></span>
            <KNSelect data-testid="bmm-form-warehouse" value={kepala.warehouse_id} options={opsiGudang}
              placeholder="Pilih gudang…" onValueChange={(v) => ubahKepala("warehouse_id", v || "")} />
          </label>
          {!doc && <PemilikBarang pemilik={pemilik} testId="bmm-form-pemilik" />}
          <label><span className="field-label">Tanggal datang <span className="req">*</span></span>
            <KNDatePicker data-testid="bmm-form-date" value={kepala.date} max={todayWib()} clearable={false}
              onChange={(v) => ubahKepala("date", v || "")} />
          </label>
          <label><span className="field-label">Asal / pemasok</span>
            <input className="field" data-testid="bmm-form-supplier" value={kepala.supplier_name} maxLength={160}
              placeholder="opsional"
              onChange={(e) => setKepala((x) => ({ ...x, supplier_name: e.target.value, supplier_id: "" }))} />
            {kepala.supplier_id && (
              <span className="mt-0.5 block text-fs-12 text-kn-text-2" data-testid="bmm-form-supplier-master">
                Terhubung ke pemasok master — ubah nama untuk melepasnya.</span>
            )}
          </label>
          <label><span className="field-label">No. surat jalan pemasok</span>
            <input className="field" data-testid="bmm-form-dn" value={kepala.supplier_dn_number} maxLength={80}
              placeholder="opsional" onChange={(e) => ubahKepala("supplier_dn_number", e.target.value)} />
          </label>
          <label className="col-span-2"><span className="field-label">Catatan</span>
            <input className="field" data-testid="bmm-form-note" value={kepala.note} maxLength={500} placeholder="opsional"
              onChange={(e) => ubahKepala("note", e.target.value)} />
          </label>
        </div>

        {baris.map((b, i) => {
          const h = hasil[i];
          const opsiSatuan = b.product_id ? unitOptions(produkById[b.product_id]) : [];
          return (
            <section key={b.key} className="rounded-lg border border-kn-divider p-2.5" data-testid={`bmm-line-${i}`}>
              <div className="mb-1.5 flex items-center justify-between gap-2">
                <h4 className="text-fs-13 font-semibold text-kn-text">Barang {i + 1}</h4>
                {baris.length > 1 && (
                  <button type="button" className="icon-button" aria-label={`Hapus barang ${i + 1}`}
                    data-testid={`bmm-line-${i}-remove`} onClick={() => setBaris((xs) => xs.filter((x) => x.key !== b.key))}>
                    <Trash2 size={14} />
                  </button>
                )}
              </div>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                <div className="col-span-2"><span className="field-label">Produk <span className="req">*</span></span>
                  <ProductSelect compact triggerTestId={`bmm-line-${i}-product`} value={b.product_id} label="Pilih produk…" onSelect={(p) => pilihProduk(b, p)} />
                </div>
                <label><span className="field-label">Lot <span className="req">*</span></span>
                  <input className="field" data-testid={`bmm-line-${i}-lot`} value={b.lot} maxLength={60}
                    placeholder="mis. LOT 7" onChange={(e) => ubahBaris(b.key, { lot: e.target.value })} />
                </label>
                <label><span className="field-label">Grade</span>
                  <KNSelect data-testid={`bmm-line-${i}-grade`} value={b.grade} options={opsiGrade} searchable={false}
                    onValueChange={(v) => ubahBaris(b.key, { grade: v || "" })} />
                </label>
                <label><span className="field-label">Satuan panjang</span>
                  <KNSelect data-testid={`bmm-line-${i}-unit`} value={b.unit} options={opsiSatuan} searchable={false}
                    disabled={!b.product_id} placeholder="pilih produk dulu"
                    onValueChange={(v) => ubahBaris(b.key, { unit: v || "" })} />
                </label>
                <label><span className="field-label">Rak</span>
                  <BinSelect data-testid={`bmm-line-${i}-bin`} warehouseId={kepala.warehouse_id} value={b.bin_id}
                    emptyLabel="Tanpa rak (tempatkan nanti)" onChange={(v) => ubahBaris(b.key, { bin_id: v || "" })} />
                </label>
                {lihatHpp && (
                  <label className="col-span-2"><span className="field-label">HPP per {b.unit || "satuan"}</span>
                    <MoneyInput testId={`bmm-line-${i}-cost`} value={b.unit_cost}
                      placeholder="kosong = HPP master produk" onChange={(v) => ubahBaris(b.key, { unit_cost: v })} />
                  </label>
                )}
                <label className="col-span-2 sm:col-span-4">
                  <span className="field-label">Panjang per roll{b.unit ? ` (${b.unit})` : ""} <span className="req">*</span></span>
                  <textarea className="field min-h-[64px] w-full" data-testid={`bmm-line-${i}-lengths`} value={b.panjang}
                    placeholder={"satu roll satu angka: 55, 52,5, 48 — atau cepat: 3 x 55"}
                    onChange={(e) => ubahBaris(b.key, { panjang: e.target.value })} />
                  <span data-testid={`bmm-line-${i}-summary`} role={h.error ? "alert" : undefined}
                    className={`mt-0.5 block text-fs-12 ${h.error ? "text-kn-danger-text" : "text-kn-text-2"}`}>
                    {h.error || (h.lengths.length
                      ? `${formatQty(h.lengths.length)} roll · ${ringkasPanjang(h.lengths.map((qty) => ({ qty, unit: b.unit })))}`
                      : "Satu angka = satu roll. Koma desimal boleh (52,5).")}
                  </span>
                </label>
              </div>
            </section>
          );
        })}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <button type="button" className="secondary-button" data-testid="bmm-line-add"
            onClick={() => setBaris((xs) => [...xs, barisBaru()])}>
            <Plus size={14} aria-hidden="true" /> Tambah barang
          </button>
          <span className="text-fs-13 font-semibold tabular-nums text-kn-text" data-testid="bmm-form-total">
            Total: {formatQty(total)} roll{ringkasTotal ? ` · ${ringkasTotal}` : ""}
          </span>
        </div>
      </div>
    </FormModal>
  );
}
