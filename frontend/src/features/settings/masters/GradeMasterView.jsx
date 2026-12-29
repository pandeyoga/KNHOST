/**
 * GradeMasterView (L01 LN-012) — Pengaturan › Gudang › Grade Mutu: tambah, ubah, aktif/nonaktif (hak terpisah), tanpa
 * hapus fisik. Endpoint `/master/grades`; izin `grade_master.create|update|activate`.
 *
 * G7-L6 — tabel baku; ubah dan tambah lewat jendela (dulu isian di sel tabel dan form tambah selalu terbuka);
 * konfirmasi menonaktifkan menyebut akibatnya: roll yang memakai, pelanggan yang mensyaratkannya, dan form yang terpengaruh.
 */
import { useCallback, useEffect, useState } from "react";
import { Pencil, Plus, Power } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import FormModal from "../../../components/FormModal";
import { HelpTip } from "../../../components/ListPageParts";
import ListToolbar from "../../../components/ListToolbar";
import OkNotice from "../../../components/OkNotice";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import DecimalInput from "../../../components/DecimalInput";
import { apiErrorText } from "../../../utils/apiError";
import { can } from "../../../config/roles";
import { invalidateDomainEnums } from "../../../hooks/useDomainEnums";
import { askReason } from "../../../services/confirmService";
import { formatPct, formatQty } from "../../../utils/formatters";   // FIX-2 (B1b UI-59) — pemisah ribuan
import Rincian from "../Rincian";

const EMPTY = { code: "", name: "", rank: "", description: "", max_points: "" };
const BANTUAN = "Urutan 1 adalah mutu terbaik. Grade nonaktif tidak bisa dipilih di form baru; roll dan dokumen lama tetap "
  + "terbaca. Batas poin hanya untuk pemeriksaan 4-point; bila kosong, dipakai ambang di Aturan Gudang & Mutu.";

/** Kalimat akibat sebelum sebuah grade dinonaktifkan/diaktifkan. */
export function akibatGrade(g) {
  if (!g.active) return `Grade ${g.code} kembali bisa dipilih di penerimaan, pemeriksaan mutu, dan form lain.`;
  const roll = Number(g.rolls_using || 0);
  return [
    `Grade ${g.code} tidak bisa dipilih lagi di penerimaan, pemeriksaan mutu, dan form lain.`,
    roll > 0 ? `${formatQty(roll)} roll yang sudah ber-grade ${g.code} tidak berubah dan tetap bisa dijual.` : "Belum ada roll yang memakainya.",
    g.customers_minimum > 0
      ? `${g.customers_minimum} pelanggan mensyaratkan mutu terendah ${g.code}; ubah dulu aturan pelanggan itu, kalau tidak permintaan ini ditolak.` : "",
  ].filter(Boolean).join(" ");
}

/** PP-17 — dasar nilai barang retur yang turun mutu; diisi di Pengaturan, Harga per grade. Tanpa ini barang retur tidak bisa turun ke grade itu. */
const PersenHarga = ({ g }) => (g.persen_harga == null
  ? <span className="text-kn-warning-text" data-testid={`grade-persen-${g.code}`}>Belum diisi</span>
  : <span data-testid={`grade-persen-${g.code}`}>{formatPct(g.persen_harga, 1, { trim: true })}</span>);

const Status = ({ g }) => (
  <StatusBadge testId={`grade-status-${g.code}`} tone={g.active ? "success" : "neutral"}
    label={g.active ? "Aktif" : g.historical ? "Nonaktif, hanya riwayat" : "Nonaktif"} />
);

export default function GradeMasterView({ currentUser }) {
  const perms = currentUser?.permissions || {};
  const [rows, setRows] = useState([]);
  const [form, setForm] = useState(null);      // { baru, ...isian }
  const [formErr, setFormErr] = useState("");
  const [buka, setBuka] = useState(null);
  const [status, setStatus] = useState("");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const load = useCallback(async () => {
    setLoading(true);
    try { setRows((await axios.get(`${API}/master/grades`)).data || []); setErr(""); } catch (e) { setErr(apiErrorText(e, "Gagal memuat daftar grade.")); } finally { setLoading(false); }
  }, []);
  useEffect(() => { load(); }, [load]);
  const saved = (teks) => { invalidateDomainEnums(); setMsg(teks); setForm(null); setBuka(null); return load(); };
  const isi = (k) => (e) => setForm((f) => ({ ...f, [k]: k === "code" ? e.target.value.toUpperCase() : e.target.value }));

  const simpan = async () => {
    setBusy(true); setFormErr("");
    const body = { name: form.name, rank: Number(form.rank), description: form.description,
      max_points: form.max_points === "" || form.max_points === null ? null : Number(form.max_points) };
    try {
      if (form.baru) await axios.post(`${API}/master/grades`, { ...body, code: form.code });
      else await axios.patch(`${API}/master/grades/${form.code}`, body);
      await saved(`Grade ${form.code} tersimpan. Semua form memakai daftar terbaru.${form.baru ? " Isi juga persen harganya di Pengaturan, Harga per grade." : ""}`);
    } catch (e) { setFormErr(apiErrorText(e, "Gagal menyimpan grade.")); } finally { setBusy(false); }
  };
  // UAT 24 Okt (G5-27) — alasan diminta saat aksi; G7-L6 — akibatnya disebut di dialog yang sama.
  const toggle = async (g) => {
    const reason = await askReason({
      title: `${g.active ? "Nonaktifkan" : "Aktifkan"} grade ${g.code}?`, message: akibatGrade(g),
      confirmLabel: g.active ? "Nonaktifkan" : "Aktifkan", danger: g.active, testId: "grade-toggle-confirm",
      reasonLabel: "Alasan", reasonMinLength: 5, reasonPlaceholder: "mis. digabung ke grade A2",
    });
    if (reason === null) return;
    setBusy(true);
    try {
      await axios.post(`${API}/master/grades/${g.code}/active`, { active: !g.active, reason });
      await saved(`Grade ${g.code} ${g.active ? "dinonaktifkan" : "diaktifkan"}.`);
    } catch (e) { setBuka(null); setErr(apiErrorText(e, "Gagal mengubah status grade.")); } finally { setBusy(false); }
  };
  const bukaUbah = (g) => { setFormErr(""); setBuka(null); setForm({ baru: false, code: g.code, name: g.name, rank: g.rank, description: g.description || "", max_points: g.max_points ?? "" }); };
  const bolehUbah = can(perms, "grade_master", "update");
  const bolehStatus = can(perms, "grade_master", "activate");
  const tombol = (g, di = "") => (
    <>
      {bolehUbah && <Button kecil={!di} icon={Pencil} testId={`grade-edit-${g.code}${di}`} onClick={() => bukaUbah(g)}>Ubah</Button>}
      {bolehStatus && (
        <Button jenis={di && g.active ? "bahaya" : di ? "biasa" : "teks"} kecil={!di} icon={Power} disabled={busy} testId={`grade-toggle-${g.code}${di}`}
          onClick={() => toggle(g)}>{g.active ? "Nonaktifkan" : "Aktifkan"}</Button>
      )}
    </>
  );
  const tampil = status ? rows.filter((g) => (status === "aktif") === !!g.active) : rows;
  const kolom = [
    { key: "code", header: "Kode", mobile: "title", render: (g) => <span className="font-semibold">{g.code}</span> },
    { key: "name", header: "Nama", mobile: "subtitle" },
    { key: "rank", header: "Urutan mutu", align: "right", mobile: "field" },
    { key: "max_points", header: "Batas poin", align: "right", mobile: "field", render: (g) => g.max_points ?? "Ikut aturan mutu" },
    ...(bolehUbah ? [{ key: "persen_harga", header: "Persen harga", align: "right", mobile: "field", render: (g) => <PersenHarga g={g} /> }] : []),
    { key: "rolls_using", header: "Roll memakai", align: "right", mobile: "amount",
      render: (g) => <span data-testid={`grade-usage-${g.code}`}>{formatQty(g.rolls_using ?? 0)}</span> },
    { key: "active", header: "Status", mobile: "badge", render: (g) => <Status g={g} /> },
  ];

  return (
    <div data-testid="grade-master-view">
      <OkNotice message={msg} onDismiss={() => setMsg("")} testId="grade-master-msg" />
      <ErrorNotice message={err} onRetry={load} onDismiss={() => setErr("")} testId="grade-master-error" />
      <ListToolbar testId="grade-bilah" count={loading ? "" : `${tampil.length} grade`}
        actions={can(perms, "grade_master", "create")
          ? <Button jenis="utama" icon={Plus} testId="grade-new" onClick={() => { setFormErr(""); setForm({ ...EMPTY, baru: true }); }}>Tambah grade</Button> : null}>
        <FilterSelect testId="grade-status-filter" ariaLabel="Status" value={status} onChange={setStatus}
          options={[{ key: "", label: "Semua status" }, { key: "aktif", label: "Aktif" }, { key: "nonaktif", label: "Nonaktif" }]} />
        <HelpTip text={BANTUAN} testId="grade-help" label="Tentang grade mutu" />
      </ListToolbar>
      <ResponsiveTable testId="grade-master-table" rows={tampil} rowKey="code" columns={kolom} loading={loading} what="grade"
        rowTestId={(g) => `grade-row-${g.code}`} onRowClick={setBuka} activeKey={buka?.code}
        actions={bolehUbah || bolehStatus ? (g) => tombol(g) : undefined} filtered={!!status} onReset={() => setStatus("")}
        empty={status ? null : "Belum ada grade mutu."} />

      <DetailPopup open={!!buka} onClose={() => setBuka(null)} title={buka ? `Grade ${buka.code}` : ""} subtitle={buka?.name}
        badges={buka ? <Status g={buka} /> : null} testId="grade-rincian" maxWidth="max-w-lg"
        footer={buka && (bolehUbah || bolehStatus) ? tombol(buka, "-rincian") : null}>
        {buka ? (
          <Rincian isi={[["Urutan mutu", buka.rank === 1 ? "1, terbaik" : buka.rank], ["Batas poin", buka.max_points ?? "Ikut Aturan Gudang & Mutu"],
            bolehUbah && ["Persen harga", buka.persen_harga == null ? "Belum diisi. Isi di Pengaturan, Harga per grade, supaya barang retur bisa turun ke grade ini." : formatPct(buka.persen_harga, 1, { trim: true })],
            ["Roll memakai", formatQty(buka.rolls_using ?? 0)],
            ["Syarat pelanggan", buka.customers_minimum > 0 ? `Mutu terendah untuk ${buka.customers_minimum} pelanggan` : "Tidak ada"],
            ["Keterangan", buka.description], [buka.active ? "Kalau dinonaktifkan" : "Kalau diaktifkan", akibatGrade(buka)]]} />
        ) : null}
      </DetailPopup>

      <FormModal open={!!form} onClose={() => setForm(null)} testId="grade-form" size="md" onSubmit={simpan} busy={busy} error={formErr}
        title={form?.baru ? "Tambah grade mutu" : `Ubah grade ${form?.code || ""}`} submitLabel="Simpan" submitTestId="grade-save"
        cancelTestId="grade-cancel" submitDisabled={!form?.code || !form?.name || !form?.rank}>
        {form ? (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="grid content-start gap-1"><span className="form-label">Kode <span className="text-kn-danger-text">*</span></span>
              <input className="field" placeholder="mis. A3" maxLength={2} disabled={!form.baru} data-testid="grade-new-code" value={form.code} onChange={isi("code")} />
              <span className="text-fs-12 text-kn-text-2">Ikut tertulis di kode barang dan tidak bisa diganti lagi.</span></label>
            <label className="grid content-start gap-1"><span className="form-label">Nama <span className="text-kn-danger-text">*</span></span>
              <input className="field" placeholder="mis. A3, baik dengan catatan" data-testid="grade-new-name" value={form.name} onChange={isi("name")} /></label>
            <label className="grid content-start gap-1"><span className="form-label">Urutan mutu <span className="text-kn-danger-text">*</span></span>
              <input className="field" type="number" min="1" placeholder="1 = terbaik" data-testid="grade-new-rank" value={form.rank} onChange={isi("rank")} /></label>
            <label className="grid content-start gap-1"><span className="form-label">Batas poin</span>
              <DecimalInput className="field" min="0" placeholder="Kosong = ikut aturan mutu" data-testid="grade-new-points" value={form.max_points ?? ""} onChange={(v) => setForm((f) => ({ ...f, max_points: v }))} /></label>
            <label className="grid gap-1 sm:col-span-2"><span className="form-label">Keterangan</span>
              <input className="field" maxLength={200} data-testid="grade-new-description" value={form.description || ""} onChange={isi("description")} /></label>
          </div>
        ) : null}
      </FormModal>
    </div>
  );
}
