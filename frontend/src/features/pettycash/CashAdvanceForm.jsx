import { apiErrorText } from "../../utils/apiError";
import MoneyInput from "../../components/MoneyInput";
import KNDatePicker from "@/components/KNDatePicker";
import { useEffect, useMemo, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { Plus, Trash2, Wallet } from "lucide-react";
import { formatCurrency, todayWib } from "../../utils/formatters";
import KNSelect from "../../components/KNSelect";
import FormModal from "../../components/FormModal";
import DecimalInput from "../../components/DecimalInput";
import { SATUAN_OPTIONS } from "./pettyCashShared";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPatch, moneyPost } from "../../utils/moneyRequest";
import { canonicalMethod, usePaymentMethods } from "../../config/paymentMethods";
import { can } from "../../config/roles";

/**
 * CashAdvanceForm — Buat / ubah Form Pengajuan Dana (PD).
 * FIX BUG EXCEL: satu kuantitas AKTIF per baris; amount = qty × harga (dihitung BE juga).
 *
 * Fase 3 · P4 (L-03) — dulu halaman penuh (daftar PD hilang); kini FormModal ukuran lg (layar penuh di HP).
 * Isian tidak berubah. Kaki memakai `footer` (bukan <form>): Enter di baris rincian tidak menyimpan PD.
 *
 * Kas & Bank 4 (§7.9.3) — **Pemegang uang**: bawaan pembuat PD ("Saya sendiri"; saat mengubah PD orang lain "Pembuat PD
 * (nama)"); pemegang izin `cash_advance.create` boleh memilih karyawan HR aktif PT dokumen (`GET /cash-advances/karyawan`,
 * izin yang sama di server) — Finance/Admin mengetik PD untuk sopir/gudang; batas PD terbuka dihitung per pemegang.
 * Kiriman `pemegang` = `{jenis: "pengguna"}` | `{jenis: "karyawan", id}` (nama dari master di server). Tanpa izin buat
 * (hanya ubah) pilihan mati beralasan dan `pemegang` tidak dikirim (server mempertahankan yang tersimpan). Ganti PT →
 * karyawan PT lama tidak berlaku, kembali ke pembuat. Batas PD terbuka tidak diperiksa di sini: draf selalu boleh
 * disimpan; tombol Ajukan di rincian yang mati beralasan.
 */
const emptyLine = () => ({ description: "", qty: "", satuan: "unit", unit_price: "", catatan: "" });
/** Nilai pilihan "pemegang = pembuat PD" (bukan "" — KNSelect menyembunyikan opsi kosong selama terpilih). */
export const PEMEGANG_PEMBUAT = "pengguna";
/** Batas daftar yang dikirim server (`limit` bawaan 50) dan jeda ketik sebelum mencari ke server. */
export const BATAS_DAFTAR_KARYAWAN = 50;
const JEDA_CARI_MS = 250;
export const TEKS_PEMEGANG_TANPA_IZIN = "Memilih karyawan lain sebagai pemegang uang butuh izin membuat pengajuan dana.";

export default function CashAdvanceForm({ record, entities, selectedEntity, currentUser, onCancel, onSaved }) {
  const isEdit = !!record;
  const [entityId, setEntityId] = useState(
    record?.entity_id || (selectedEntity && selectedEntity !== "all" ? selectedEntity : (entities[0]?.id || ""))
  );
  // Kas & Bank 4 — pemegang uang (lihat kepala berkas).
  const bolehPilihKaryawan = can(currentUser?.permissions, "cash_advance", "create");
  const tersimpan = record?.pemegang?.jenis === "karyawan" && record.pemegang.id ? record.pemegang : null;
  const [pemegang, setPemegang] = useState(tersimpan ? tersimpan.id : PEMEGANG_PEMBUAT);
  const [karyawan, setKaryawan] = useState(null);   // null = belum dimuat / tidak dimuat
  const [karyawanErr, setKaryawanErr] = useState("");
  const [cari, setCari] = useState("");              // teks di kolom cari pemilih (diketik)
  const [qKaryawan, setQKaryawan] = useState("");    // teks cari yang dikirim ke server (sesudah jeda)
  const [dipilih, setDipilih] = useState(tersimpan ? { id: tersimpan.id, label: tersimpan.nama || "" } : null);
  useEffect(() => {
    const t = setTimeout(() => setQKaryawan(cari.trim()), cari.trim() ? JEDA_CARI_MS : 0);
    return () => clearTimeout(t);
  }, [cari]);
  useEffect(() => {
    if (!bolehPilihKaryawan || !entityId) { setKaryawan([]); return undefined; }
    let hidup = true;
    setKaryawanErr("");
    axios.get(`${API}/cash-advances/karyawan`, { params: { entity_id: entityId, ...(qKaryawan ? { q: qKaryawan } : {}) } })
      .then((r) => { if (hidup) setKaryawan(Array.isArray(r.data) ? r.data : []); })
      .catch((e) => {
        if (!hidup) return;
        setKaryawan([]);
        setKaryawanErr(`Daftar karyawan belum bisa dimuat: ${apiErrorText(e, "coba buka ulang form ini.")}`);
      });
    return () => { hidup = false; };
  }, [bolehPilihKaryawan, entityId, qKaryawan]);
  const pembuatSendiri = !isEdit || !record?.created_by_id || record.created_by_id === currentUser?.id;
  const opsiPemegang = useMemo(() => {
    const opsi = [{ value: PEMEGANG_PEMBUAT,
      label: pembuatSendiri ? "Saya sendiri" : `Pembuat PD (${record?.created_by || "pembuatnya"})` }];
    for (const k of karyawan || []) opsi.push({ value: k.id, label: k.code ? `${k.name} · ${k.code}` : k.name });
    // Pemegang terpilih / tersimpan yang tidak ada di daftar (hasil cari lain, tidak dimuat, PT lain, atau sudah tidak
    // aktif) tetap terbaca.
    if (pemegang !== PEMEGANG_PEMBUAT && !opsi.some((o) => o.value === pemegang)) {
      const nama = dipilih?.id === pemegang ? dipilih.label : "";
      opsi.push({ value: pemegang, label: nama || (tersimpan?.id === pemegang && tersimpan.nama) || "Karyawan tersimpan" });
    }
    return opsi;
  }, [karyawan, pembuatSendiri, record?.created_by, tersimpan, pemegang, dipilih]);
  const terpotong = bolehPilihKaryawan && Array.isArray(karyawan) && karyawan.length >= BATAS_DAFTAR_KARYAWAN;
  function pilihPemegang(v) {
    const id = v || PEMEGANG_PEMBUAT;
    const k = (karyawan || []).find((x) => x.id === id);
    setDipilih(k ? { id, label: k.code ? `${k.name} · ${k.code}` : k.name } : null);
    setPemegang(id);
  }
  function gantiPT(v) {
    if (v !== entityId) {
      if (pemegang !== PEMEGANG_PEMBUAT) setPemegang(PEMEGANG_PEMBUAT);
      setDipilih(null); setCari(""); setQKaryawan(""); setKaryawan(null);
    }
    setEntityId(v);
  }
  const [divisi, setDivisi] = useState(record?.divisi || "");
  const [kegiatan, setKegiatan] = useState(record?.kegiatan || "");
  const [tanggal, setTanggal] = useState((record?.tanggal_pengajuan || "").slice(0, 10) || todayWib());
  const [periodFrom, setPeriodFrom] = useState((record?.period_from || "").slice(0, 10));
  const [periodTo, setPeriodTo] = useState((record?.period_to || "").slice(0, 10));
  const [accountLabel, setAccountLabel] = useState(record?.account_label || "");
  const [paymentMethod, setPaymentMethod] = useState(canonicalMethod(record?.payment_method, "cash"));
  const payMethods = usePaymentMethods("keluar", entityId);   // PM-T1 — daftar induk cara bayar (arah keluar)
  const methodOptions = useMemo(() => payMethods.methods.filter((m) => m.needs_account !== "tidak")
    .map((m) => ({ value: m.code, label: m.name })), [payMethods.methods]);
  const [bank, setBank] = useState({
    bank: record?.bank_detail?.bank || "", no_account: record?.bank_detail?.no_account || "",
    nama: record?.bank_detail?.nama || "", cabang: record?.bank_detail?.cabang || "",
  });
  const [catatan, setCatatan] = useState(record?.catatan || "");
  const [lines, setLines] = useState(record?.lines?.length ? record.lines.map((l) => ({ ...l })) : [emptyLine()]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  // PK-12 — simpan PD ber-Idempotency-Key (kirim ulang isi sama setelah koneksi putus tidak membuat PD kedua).
  const intent = useIntentKey(isEdit ? "cae" : "ca");

  const total = useMemo(
    () => lines.reduce((s, l) => s + (Number(l.qty) || 0) * (Number(l.unit_price) || 0), 0),
    [lines]
  );

  function updLine(i, k, v) { setLines(lines.map((l, idx) => (idx === i ? { ...l, [k]: v } : l))); }
  function addLine() { setLines([...lines, emptyLine()]); }
  function rmLine(i) { setLines(lines.length > 1 ? lines.filter((_, idx) => idx !== i) : lines); }

  async function submit() {
    setErr("");
    if (!entityId) { setErr("Pilih entitas."); return; }
    const clean = lines
      .filter((l) => (Number(l.qty) || 0) > 0 && (Number(l.unit_price) || 0) > 0)
      .map((l) => ({
        description: l.description || "", qty: Number(l.qty) || 0, satuan: l.satuan || "unit",
        unit_price: Number(l.unit_price) || 0, catatan: l.catatan || "",
      }));
    if (clean.length === 0) { setErr("Minimal 1 baris dengan qty & harga > 0."); return; }
    setBusy(true);
    try {
      const payload = {
        entity_id: entityId, divisi, kegiatan, tanggal_pengajuan: tanggal,
        period_from: periodFrom, period_to: periodTo, account_label: accountLabel,
        payment_method: paymentMethod,
        bank_detail: paymentMethod === "transfer" ? bank : null,
        lines: clean, catatan,
        ...(bolehPilihKaryawan ? { pemegang: pemegang === PEMEGANG_PEMBUAT ? { jenis: "pengguna" }
          : { jenis: "karyawan", id: pemegang } } : {}),
      };
      const res = isEdit
        ? await intent.send({ id: record.id, ...payload },
          (k) => moneyPatch(`${API}/cash-advances/${record.id}`, payload, k))
        : await intent.send(payload, (k) => moneyPost(`${API}/cash-advances`, payload, k));
      onSaved(res.data, isEdit);
    } catch (e) {
      setErr(apiErrorText(e, "Gagal menyimpan Pengajuan Dana."));
    } finally { setBusy(false); }
  }

  const footer = (
    <div className="flex justify-end gap-2">
      <button type="button" className="btn-secondary" onClick={onCancel} disabled={busy}>Batal</button>
      <button type="button" data-testid="ca-submit" className="btn-primary" onClick={submit} disabled={busy}>{busy ? "Menyimpan…" : (isEdit ? "Simpan Perubahan" : "Simpan PD")}</button>
    </div>
  );

  return (
    <FormModal open onClose={onCancel} size="lg" icon={Wallet} testId="ca-form" busy={busy} footer={footer}
      title={isEdit ? `Ubah ${record.number}` : "Buat Pengajuan Dana (PD)"}>
        <div className="grid gap-3">
          {err && <div className="notice-bar danger" data-testid="ca-form-error"><span>{err}</span><button type="button" onClick={() => setErr("")}>×</button></div>}

          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Entitas" req>
              <KNSelect data-testid="ca-entity" className="form-input" value={entityId} onValueChange={gantiPT}
                placeholder="Pilih entitas"
                options={entities.map((e) => ({ value: e.id, label: e.short_name || e.legal_name }))} />
            </Field>
            <Field label="Pemegang uang">
              <KNSelect data-testid="ca-pemegang" className="form-input" value={pemegang}
                onValueChange={pilihPemegang} options={opsiPemegang}
                searchable={bolehPilihKaryawan} onSearchChange={setCari}
                disabled={!bolehPilihKaryawan} aria-label="Pemegang uang" />
              {terpotong && (
                <p className="text-fs-12 text-kn-text-2" data-testid="ca-pemegang-terpotong">
                  {qKaryawan ? `Menampilkan ${BATAS_DAFTAR_KARYAWAN} pertama — persempit kata cari.`
                    : `Menampilkan ${BATAS_DAFTAR_KARYAWAN} pertama — ketik nama untuk mencari.`}</p>
              )}
              {!bolehPilihKaryawan && (
                <p className="text-fs-12 text-kn-text-2" data-testid="ca-pemegang-reason">
                  {TEKS_PEMEGANG_TANPA_IZIN}</p>
              )}
              {karyawanErr && <p className="text-fs-12 text-kn-danger-text" data-testid="ca-pemegang-error">{karyawanErr}</p>}
            </Field>
            <Field label="Divisi">
              <input data-testid="ca-divisi" className="form-input" value={divisi} onChange={(e) => setDivisi(e.target.value)} placeholder="mis. Marketing" />
            </Field>
            <Field label="Kegiatan / Keperluan">
              <input data-testid="ca-kegiatan" className="form-input" value={kegiatan} onChange={(e) => setKegiatan(e.target.value)} placeholder="mis. Operasional pameran" />
            </Field>
            <Field label="Tanggal Pengajuan">
              <KNDatePicker data-testid="ca-tanggal" value={tanggal} onChange={setTanggal} clearable={false} />
            </Field>
            <Field label="Periode Dari">
              <KNDatePicker data-testid="ca-period-from" value={periodFrom} onChange={setPeriodFrom} />
            </Field>
            <Field label="Periode Sampai">
              <KNDatePicker data-testid="ca-period-to" value={periodTo} onChange={setPeriodTo} />
            </Field>
          </div>

          {/* Lines — Audit UI 24 Okt (063): rincian biaya wajib (≥1 baris) ditandai *, HP digulir di dalam kotak. */}
          <p className="text-fs-12 font-bold text-kn-text-2 -mb-1">Rincian Biaya <span className="req">*</span></p>
          <div className="rounded-md border border-kn-divider overflow-x-auto">
           <div className="min-w-[640px]">
            <div className="grid grid-cols-[1.6fr_90px_110px_130px_120px_36px] whitespace-nowrap bg-kn-neutral-soft px-3 py-1.5 text-fs-12 font-bold text-kn-text-2">
              <span>Uraian</span><span className="text-right">Qty</span><span>Satuan</span><span className="text-right">Harga</span><span className="text-right">Jumlah</span><span></span>
            </div>
            {lines.map((l, i) => (
              <div key={i} data-testid={`ca-line-${i}`} className="grid grid-cols-[1.6fr_90px_110px_130px_120px_36px] items-center gap-1 px-3 py-2 border-t border-kn-divider">
                <input data-testid={`ca-line-desc-${i}`} className="form-input" value={l.description} onChange={(e) => updLine(i, "description", e.target.value)} placeholder="Uraian item / biaya" />
                <DecimalInput data-testid={`ca-line-qty-${i}`} className="form-input text-right" value={l.qty} onChange={(v) => updLine(i, "qty", v)} placeholder="0" />
                <KNSelect data-testid={`ca-line-satuan-${i}`} className="form-input" value={l.satuan} onValueChange={(v) => updLine(i, "satuan", v)} options={SATUAN_OPTIONS} searchable={false} />
                <MoneyInput testId={`ca-line-price-${i}`} className="form-input text-right" value={l.unit_price} placeholder="0" onChange={(v) => updLine(i, "unit_price", v)} />
                <span className="text-fs-12 tabular-nums text-right font-semibold">{formatCurrency((Number(l.qty) || 0) * (Number(l.unit_price) || 0))}</span>
                <button type="button" className="icon-button text-red-500" onClick={() => rmLine(i)} aria-label="Hapus baris"><Trash2 size={14} /></button>
              </div>
            ))}
            <div className="flex items-center justify-between px-3 py-2 border-t border-kn-divider bg-kn-neutral-soft">
              <button type="button" data-testid="ca-add-line" className="btn-secondary btn-xs" onClick={addLine}><Plus size={13} /> Tambah Baris</button>
              <div className="flex items-center gap-2">
                <span className="text-fs-12 font-bold text-kn-text-2">Total</span>
                <span data-testid="ca-form-total" className="text-fs-16 font-bold tabular-nums text-kn-action">{formatCurrency(total)}</span>
              </div>
            </div>
           </div>
          </div>

          {/* Payment */}
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Cara bayar">
              <KNSelect data-testid="ca-payment-method" className="form-input" value={paymentMethod} onValueChange={setPaymentMethod}
                options={methodOptions} />
            </Field>
            <Field label="Rekening Sumber / Label">
              <input data-testid="ca-account-label" className="form-input" value={accountLabel} onChange={(e) => setAccountLabel(e.target.value)} placeholder="mis. BCA 3999-988-858" />
            </Field>
          </div>

          {paymentMethod === "transfer" && (
            <div data-testid="ca-bank-detail" className="grid gap-3 sm:grid-cols-2 rounded-md border border-kn-divider p-3 bg-kn-neutral-soft">
              <Field label="Bank Tujuan"><input data-testid="ca-bank-name" className="form-input" value={bank.bank} onChange={(e) => setBank({ ...bank, bank: e.target.value })} placeholder="mis. BCA" /></Field>
              <Field label="No. Rekening"><input data-testid="ca-bank-no" className="form-input" value={bank.no_account} onChange={(e) => setBank({ ...bank, no_account: e.target.value })} placeholder="1234567890" /></Field>
              <Field label="Atas Nama"><input data-testid="ca-bank-nama" className="form-input" value={bank.nama} onChange={(e) => setBank({ ...bank, nama: e.target.value })} placeholder="Nama penerima" /></Field>
              <Field label="Cabang"><input data-testid="ca-bank-cabang" className="form-input" value={bank.cabang} onChange={(e) => setBank({ ...bank, cabang: e.target.value })} placeholder="Cabang" /></Field>
            </div>
          )}

          <Field label="Catatan">
            <textarea data-testid="ca-catatan" className="form-input" rows="2" value={catatan} onChange={(e) => setCatatan(e.target.value)} placeholder="Keterangan tambahan..." />
          </Field>
        </div>
    </FormModal>
  );
}

function Field({ label, req, children }) {
  return (
    <div className="grid gap-1.5">
      <label className="text-fs-12 font-bold text-kn-text-2">{label}{req && <span className="req"> *</span>}</label>
      {children}
    </div>
  );
}
