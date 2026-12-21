/**
 * ADAPTASI P1c — formulir draf Barang Keluar Manual (`FormModal`; spec §6.2, B-4, A-4; Review Focus 3).
 *
 * Langkah 1 — **pindai roll** (isian pertama = fokus otomatis; pemindai USB di PC mengetik nomor roll / isi QR lalu
 * Enter, atau ketik manual / EPC): `GET /inventory/manual-issues/roll-lookup?code=&warehouse_id=` →
 *   · roll `tersedia=false` TIDAK ditambah; alasannya (mis. "dicadangkan pesanan KND/SO-…") tampil di bawah isian;
 *   · roll yang sudah ada di daftar tidak ditambah lagi ("Roll sudah ada di daftar");
 *   · roll pertama menentukan gudang bila gudang belum dipilih (gudang terkunci selama daftar berisi roll).
 * Qty keluar per roll: kosong = utuh; koma desimal ("20,5" → 20.5); ≥ panjang roll = utuh (server); ≤ 0 ditolak.
 * Langkah 2 — kepala: gudang · tanggal · tujuan (pengaturan) · penerima · kendaraan/sopir (surat jalan) · keterangan
 * (wajib bila tujuannya mewajibkan). Simpan = draf (tidak memesan roll); posting dari rinciannya.
 */
import { useMemo, useRef, useState } from "react";
import { PackageMinus, ScanLine, Trash2 } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import DecimalInput from "../../../components/DecimalInput";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "../../../components/KNDatePicker";
import KNSelect from "../../../components/KNSelect";
import useIntentKey from "../../../hooks/useIntentKey";
import { apiErrorText } from "../../../utils/apiError";
import { parseDecimal } from "../../../utils/decimalInput";
import { formatQty, todayWib } from "../../../utils/formatters";
import { denganKunci, teksGalat } from "./manualShared";

const PESAN_NADA = { ok: "text-kn-success-text", warn: "text-kn-warning-text", bad: "text-kn-danger-text" };

/** Qty keluar satu baris → {qty: number|null, error, hint}. */
export function qtyKeluar(teks, panjang, unit) {
  const t = String(teks ?? "").trim();
  if (!t) return { qty: null, error: "", sebagian: false, hint: "Keluar utuh" };
  const n = parseDecimal(t);
  if (Number.isNaN(n) || !(n > 0)) {
    return { qty: null, error: "Qty keluar harus lebih dari 0 — kosongkan untuk roll utuh.", sebagian: false, hint: "" };
  }
  const p = Number(panjang) || 0;
  if (p > 0 && n >= p - 1e-9) return { qty: n, error: "", sebagian: false, hint: "Sama/lebih dari panjang roll → keluar utuh" };
  const sisa = `${formatQty(p - n)}${unit ? ` ${unit}` : ""}`;
  return { qty: n, error: "", sebagian: true, hint: `Keluar sebagian — sisa ${sisa} tetap di gudang; labelnya dicetak ulang` };
}

const dariDokumen = (ln) => ({ line_id: ln.line_id || "", roll_id: ln.roll_id, roll_no: ln.roll_no || "",
  product_name: ln.product_name || "", sku: ln.sku || "", lot: ln.lot || "", bin_code: ln.bin_code || "",
  panjang: ln.length_remaining, unit: ln.unit || "", qty: ln.qty === null || ln.qty === undefined ? "" : String(ln.qty).replace(".", ","),
  tersedia: ln.tersedia !== false, alasan: ln.alasan_tidak_tersedia || "" });

export default function ManualIssueForm({ doc = null, warehouses = [], tujuan = [], selectedEntity, onClose, onSaved }) {
  const intent = useIntentKey("bkl");
  const [kepala, setKepala] = useState(() => ({
    warehouse_id: doc?.warehouse_id || "", date: doc?.date || todayWib(), tujuan: doc?.tujuan || "",
    recipient_name: doc?.recipient_name || "", vehicle: doc?.vehicle || "", driver: doc?.driver || "", note: doc?.note || "",
  }));
  const [baris, setBaris] = useState(() => (doc?.lines || []).map(dariDokumen));
  const [kode, setKode] = useState("");
  const [pesan, setPesan] = useState(null);   // { nada: ok|warn|bad, teks }
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const scanRef = useRef(null);
  const barisRef = useRef(baris);
  barisRef.current = baris;
  const gudangRef = useRef(kepala.warehouse_id);   // pindai cepat beruntun: gudang terbaru, bukan nilai saat Enter
  gudangRef.current = kepala.warehouse_id;

  const opsiGudang = useMemo(() => warehouses.map((w) => ({ value: w.id, label: w.name || w.code || "Gudang tanpa nama" })),
    [warehouses]);
  const opsiTujuan = tujuan.map((t) => ({ value: t.kode, label: t.label || t.kode }));
  const tujuanDipilih = tujuan.find((t) => t.kode === kepala.tujuan) || null;
  const ubahKepala = (k, v) => setKepala((x) => ({ ...x, [k]: v }));
  const fokusPindai = () => scanRef.current?.focus();

  async function pindai() {
    const k = kode.trim();
    if (!k) return;
    setKode("");
    if (barisRef.current.some((b) => b.roll_no === k || b.roll_id === k)) {
      setPesan({ nada: "warn", teks: `Roll sudah ada di daftar (${k}).` });
      fokusPindai();
      return;
    }
    try {
      const r = await axios.get(`${API}/inventory/manual-issues/roll-lookup`, {
        params: { code: k, ...(kepala.warehouse_id ? { warehouse_id: kepala.warehouse_id } : {}) },
      });
      const x = r.data || {};
      if (barisRef.current.some((b) => b.roll_id === x.roll_id)) {
        setPesan({ nada: "warn", teks: `Roll sudah ada di daftar (${x.roll_no || k}).` });
      } else if (selectedEntity && selectedEntity !== "all" && x.owner_entity_id && x.owner_entity_id !== selectedEntity) {
        setPesan({ nada: "bad", teks: `Roll ${x.roll_no || k} milik PT lain — tidak bisa dikeluarkan dari PT ini.` });
      } else if (gudangRef.current && x.warehouse_id && x.warehouse_id !== gudangRef.current) {
        setPesan({ nada: "bad", teks: `Roll ${x.roll_no || k} ada di gudang lain — satu dokumen untuk satu gudang.` });
      } else if (!x.tersedia) {
        setPesan({ nada: "bad", teks: `Roll ${x.roll_no || k} tidak bisa dikeluarkan: ${x.alasan || "tidak tersedia."}` });
      } else {
        const row = { line_id: "", roll_id: x.roll_id, roll_no: x.roll_no || k, product_name: x.product_name || "",
          sku: x.sku || "", lot: x.lot || "", bin_code: x.bin_code || "", panjang: x.qty, unit: x.unit || "", qty: "",
          tersedia: true, alasan: "" };
        setBaris((xs) => (xs.some((b) => b.roll_id === row.roll_id) ? xs : [...xs, row]));
        if (!gudangRef.current && x.warehouse_id) {
          gudangRef.current = x.warehouse_id;
          ubahKepala("warehouse_id", x.warehouse_id);
        }
        setPesan({ nada: "ok", teks: `Roll ${row.roll_no} ditambahkan — ${row.product_name || row.sku} · ${formatQty(row.panjang)} ${row.unit}.` });
      }
    } catch (e) {
      setPesan({ nada: "bad", teks: apiErrorText(e, `Roll '${k}' tidak ditemukan.`) });
    } finally { fokusPindai(); }
  }

  const hitung = baris.map((b) => qtyKeluar(b.qty, b.panjang, b.unit));

  function periksa() {
    if (!baris.length) return "Pindai minimal satu roll yang keluar.";
    const salah = baris.findIndex((b, i) => hitung[i].error);
    if (salah >= 0) return `Roll ${baris[salah].roll_no}: ${hitung[salah].error}`;
    if (!kepala.warehouse_id) return "Pilih gudang asal barang keluar.";
    if (!kepala.date) return "Isi tanggal barang keluar.";
    if (kepala.date > todayWib()) return "Tanggal barang keluar tidak boleh sesudah hari ini.";
    if (!tujuanDipilih) return "Pilih tujuan barang keluar.";
    if (tujuanDipilih.keterangan_wajib && !kepala.note.trim()) {
      return `Keterangan wajib diisi untuk tujuan ${tujuanDipilih.label || tujuanDipilih.kode}.`;
    }
    return "";
  }

  async function simpan() {
    const salah = periksa();
    if (salah) { setErr(salah); return; }
    const body = {
      ...kepala, recipient_name: kepala.recipient_name.trim(), vehicle: kepala.vehicle.trim(),
      driver: kepala.driver.trim(), note: kepala.note.trim(), customer_id: doc?.customer_id || "",
      lines: baris.map((b, i) => ({ line_id: b.line_id, roll_id: b.roll_id, qty: hitung[i].qty })),
    };
    setBusy(true); setErr("");
    try {
      const url = `${API}/inventory/manual-issues${doc ? `/${doc.id}` : ""}`;
      const r = await intent.send({ id: doc?.id || "", ...body },
        (k) => (doc ? axios.put(url, body, denganKunci(k)) : axios.post(url, body, denganKunci(k))));
      onSaved?.(r.data);
    } catch (e) {
      setErr(teksGalat(e, "Draf Barang Keluar Manual belum tersimpan."));
    } finally { setBusy(false); }
  }

  return (
    <FormModal open onClose={onClose} size="lg" icon={PackageMinus} testId="bkl-form"
      title={doc ? `Ubah draf ${doc.number}` : "Barang Keluar Manual baru"}
      subtitle="Roll keluar tanpa SO · draf tidak memesan roll · stok keluar saat diposting (tanpa jurnal)"
      onSubmit={simpan} submitLabel="Simpan draf" submitTestId="bkl-form-submit" busy={busy} error={err}>
      <div className="grid gap-3">
        <section className="rounded-lg border border-kn-divider p-2.5" data-testid="bkl-scan-box">
          <label className="block">
            <span className="field-label flex items-center gap-1"><ScanLine size={14} aria-hidden="true" /> 1. Pindai / ketik nomor roll, lalu Enter</span>
            <input ref={scanRef} autoFocus className="field w-full font-mono" data-testid="bkl-scan" value={kode}
              placeholder="nomor roll, isi QR label, atau EPC" autoComplete="off" maxLength={200}
              onChange={(e) => setKode(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); pindai(); } }} />
          </label>
          {pesan && (
            <p className={`mt-1 text-fs-12 font-semibold ${PESAN_NADA[pesan.nada]}`} role="status" data-testid="bkl-scan-msg">
              {pesan.teks}</p>
          )}
          {baris.length > 0 ? (
            <div className="table-container mt-2 overflow-x-auto">
              <table className="data-table w-full">
                <thead><tr><th>Roll</th><th>Barang</th><th>Rak</th><th className="text-right">Panjang</th>
                  <th>Qty keluar</th><th aria-label="Hapus" /></tr></thead>
                <tbody>
                  {baris.map((b, i) => {
                    const h = hitung[i];
                    return (
                      <tr key={b.roll_id} data-testid={`bkl-line-${b.roll_id}`}>
                        <td className="font-mono font-semibold">{b.roll_no}</td>
                        <td>{b.sku || "—"}<span className="block text-fs-12 text-kn-text-2">{b.product_name}{b.lot ? ` · ${b.lot}` : ""}</span>
                          {!b.tersedia && (
                            <span className="block text-fs-12 font-semibold text-kn-danger-text" data-testid={`bkl-line-${b.roll_id}-alasan`}>
                              {b.alasan || "Roll tidak tersedia."}</span>
                          )}</td>
                        <td>{b.bin_code || "—"}</td>
                        <td className="text-right tabular-nums">{formatQty(b.panjang)} {b.unit}</td>
                        <td className="min-w-[160px]">
                          <DecimalInput data-testid={`bkl-line-${b.roll_id}-qty`} value={b.qty} placeholder="kosong = utuh"
                            suffix={b.unit} invalid={Boolean(h.error)}
                            onChange={(v) => setBaris((xs) => xs.map((x) => (x.roll_id === b.roll_id ? { ...x, qty: v } : x)))} />
                          <span data-testid={`bkl-line-${b.roll_id}-hint`}
                            className={`mt-0.5 block text-fs-12 ${h.error ? "text-kn-danger-text" : "text-kn-text-2"}`}>
                            {h.error || h.hint}</span>
                        </td>
                        <td className="text-right">
                          <button type="button" className="icon-button" aria-label={`Hapus roll ${b.roll_no} dari daftar`}
                            data-testid={`bkl-line-${b.roll_id}-remove`}
                            onClick={() => { setBaris((xs) => xs.filter((x) => x.roll_id !== b.roll_id)); fokusPindai(); }}>
                            <Trash2 size={14} />
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="mt-2 text-fs-12 text-kn-text-2" data-testid="bkl-lines-empty">Belum ada roll di daftar keluar.</p>
          )}
          {baris.length > 0 && (
            <p className="mt-1 text-fs-12 font-semibold text-kn-text" data-testid="bkl-form-total">
              {formatQty(baris.length)} roll · {formatQty(hitung.filter((h) => h.sebagian).length)} sebagian (dipotong)</p>
          )}
        </section>

        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          <label className="col-span-2 sm:col-span-1"><span className="field-label">Gudang asal <span className="req">*</span></span>
            <KNSelect data-testid="bkl-form-warehouse" value={kepala.warehouse_id} options={opsiGudang}
              placeholder="ikut roll pertama" disabled={baris.length > 0}
              onValueChange={(v) => ubahKepala("warehouse_id", v || "")} />
            {baris.length > 0 && <span className="mt-0.5 block text-fs-12 text-kn-text-2">Hapus semua roll untuk mengganti gudang.</span>}
          </label>
          <label><span className="field-label">Tanggal keluar <span className="req">*</span></span>
            <KNDatePicker data-testid="bkl-form-date" value={kepala.date} max={todayWib()} clearable={false}
              onChange={(v) => ubahKepala("date", v || "")} />
          </label>
          <label><span className="field-label">2. Tujuan <span className="req">*</span></span>
            <KNSelect data-testid="bkl-form-tujuan" value={kepala.tujuan} options={opsiTujuan} searchable={false}
              placeholder="Pilih tujuan…" onValueChange={(v) => ubahKepala("tujuan", v || "")} />
          </label>
          <label><span className="field-label">Penerima</span>
            <input className="field" data-testid="bkl-form-recipient" value={kepala.recipient_name} maxLength={160}
              placeholder="nama toko / orang (opsional)" onChange={(e) => ubahKepala("recipient_name", e.target.value)} />
          </label>
          <label><span className="field-label">Kendaraan</span>
            <input className="field" data-testid="bkl-form-vehicle" value={kepala.vehicle} maxLength={80}
              placeholder="no. polisi (opsional)" onChange={(e) => ubahKepala("vehicle", e.target.value)} />
          </label>
          <label><span className="field-label">Sopir</span>
            <input className="field" data-testid="bkl-form-driver" value={kepala.driver} maxLength={120}
              placeholder="opsional" onChange={(e) => ubahKepala("driver", e.target.value)} />
          </label>
          <label className="col-span-2 sm:col-span-3">
            <span className="field-label">Keterangan {tujuanDipilih?.keterangan_wajib && <span className="req">*</span>}</span>
            <input className="field" data-testid="bkl-form-note" value={kepala.note} maxLength={500}
              placeholder={tujuanDipilih?.keterangan_wajib ? "wajib untuk tujuan ini" : "opsional"}
              onChange={(e) => ubahKepala("note", e.target.value)} />
          </label>
        </div>
      </div>
    </FormModal>
  );
}
