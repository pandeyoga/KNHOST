/**
 * AmendmentReasonsPanel (FASE G-1) — Pengaturan › Penjualan › Alasan Koreksi.
 *
 * Daftar alasan sengaja tidak ditulis di kode: tiap perusahaan punya daftarnya sendiri. Alasan yang dinonaktifkan tidak
 * hilang dari koreksi lama, hanya tidak bisa dipilih lagi. Tulis = izin `finance_amendment.admin`
 * (`PUT /amendment-reasons`, satu baris per simpan).
 *
 * G7-L6 — tiap alasan satu baris yang dibaca dulu; diubah lewat jendela (dulu 36 kotak isian terbuka sekaligus dan form
 * tambah selalu tampil di bawah daftar).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Pencil, Plus, RefreshCw } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import FormModal from "../../../components/FormModal";
import KNSelect from "../../../components/KNSelect";
import ListToolbar from "../../../components/ListToolbar";
import OkNotice from "../../../components/OkNotice";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import useListSearch from "../../../hooks/useListSearch";
import { can } from "../../../config/roles";
import Rincian from "../../settings/Rincian";
import { errText, listReasons, upsertReason } from "./amendmentApi";

const BLANK = { code: "", label: "", help: "", affects_master: false, status: "active" };
const aktif = (r) => (r.status || "active") === "active";
const Status = ({ r }) => <StatusBadge tone={aktif(r) ? "success" : "neutral"} label={aktif(r) ? "Aktif" : "Nonaktif"} />;

export default function AmendmentReasonsPanel({ currentUser }) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [ok, setOk] = useState("");
  const [status, setStatus] = useState("");
  const [buka, setBuka] = useState(null);     // alasan yang sedang dibaca
  const [form, setForm] = useState(null);     // { baru, ...isian }
  const [formErr, setFormErr] = useState("");
  const [saving, setSaving] = useState(false);

  const isAdmin = can(currentUser?.permissions, "finance_amendment", "admin");   // Sisir gerbang peran (2026-10-20) — PUT /amendment-reasons
  const tersaring = useMemo(() => (status ? rows.filter((r) => (status === "active") === aktif(r)) : rows), [rows, status]);
  const srch = useListSearch(tersaring, ["label", "help", "code"], { testId: "amd-reasons", pageSize: 20 });

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setRows(await listReasons("", true));
      setError("");
    } catch (e) {
      setError(errText(e, "Gagal memuat daftar alasan."));
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  const bukaForm = (r) => { setFormErr(""); setBuka(null); setForm(r ? { ...BLANK, ...r, baru: false } : { ...BLANK, baru: true }); };
  const isi = (patch) => setForm((f) => ({ ...f, ...patch }));

  async function simpan() {
    const code = form.baru ? form.code.trim().toLowerCase().replace(/\s+/g, "_") : form.code;
    if (!code || !form.label.trim()) { setFormErr("Kode dan nama wajib diisi."); return; }
    if (form.baru && rows.some((r) => r.code === code)) { setFormErr(`Kode “${code}” sudah dipakai alasan lain.`); return; }
    setSaving(true); setFormErr(""); setOk("");
    try {
      await upsertReason({
        code, label: form.label, help: form.help || "",
        applies_to: form.applies_to && form.applies_to.length ? form.applies_to : ["sales_order"],
        affects_master: !!form.affects_master, status: form.status || "active",
      });
      setOk(`Alasan “${form.label}” tersimpan.`);
      setForm(null);
      await load();
    } catch (e) {
      setFormErr(errText(e, "Gagal menyimpan alasan."));
    } finally {
      setSaving(false);
    }
  }

  const kolom = [
    { key: "label", header: "Alasan", mobile: "title", render: (r) => <span className="font-semibold">{r.label}</span> },
    { key: "help", header: "Penjelasan", mobile: "subtitle", wrap: true, render: (r) => r.help || "" },
    { key: "affects_master", header: "Data master", mobile: "field", render: (r) => (r.affects_master ? "Ikut berubah" : "Tidak") },
    { key: "status", header: "Status", mobile: "badge", render: (r) => <Status r={r} /> },
  ];

  return (
    <div data-testid="amd-reasons-panel">
      <OkNotice message={ok} onDismiss={() => setOk("")} testId="amd-reasons-ok" />
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="amd-reasons-error" />
      <ListToolbar testId="amd-reasons-bilah" count={loading ? "" : `${srch.shown.length} alasan`}
        actions={(
          <>
            <IconButton icon={RefreshCw} label="Muat ulang" testId="amd-reasons-refresh" onClick={load} disabled={loading} />
            {isAdmin && <Button jenis="utama" icon={Plus} testId="amd-reason-new" onClick={() => bukaForm(null)}>Tambah alasan</Button>}
          </>
        )}>
        <SearchInput value={srch.q} onChange={srch.setQ} placeholder="Cari alasan" testId="amd-reasons-search" />
        <FilterSelect testId="amd-reasons-status" ariaLabel="Status" value={status} onChange={setStatus}
          options={[{ key: "", label: "Semua status" }, { key: "active", label: "Aktif" }, { key: "inactive", label: "Nonaktif" }]} />
      </ListToolbar>
      <ResponsiveTable testId="amd-reasons" rows={srch.pageRows} rowKey="code" columns={kolom} loading={loading} what="alasan"
        rowTestId={(r) => `amd-reason-row-${r.code}`} onRowClick={setBuka} activeKey={buka?.code}
        actions={isAdmin ? (r) => <Button kecil icon={Pencil} testId={`amd-reason-edit-${r.code}`} onClick={() => bukaForm(r)}>Ubah</Button> : undefined}
        filtered={!!(srch.q.trim() || status)} onReset={() => { srch.setQ(""); setStatus(""); }} footer={srch.pager}
        empty={(srch.q.trim() || status) ? null : "Belum ada alasan koreksi. Tanpa alasan, koreksi dokumen tidak bisa diajukan."} />

      <DetailPopup open={!!buka} onClose={() => setBuka(null)} title={buka?.label || ""} testId="amd-reason-rincian"
        badges={buka ? <Status r={buka} /> : null} maxWidth="max-w-lg"
        footer={isAdmin && buka ? <Button jenis="utama" icon={Pencil} testId="amd-reason-rincian-ubah" onClick={() => bukaForm(buka)}>Ubah</Button>
          : <span className="text-fs-13 text-kn-text-2" data-testid="amd-reasons-readonly">Anda dapat melihat daftar ini, tetapi tidak dapat mengubahnya.</span>}>
        {buka ? (
          <Rincian isi={[["Penjelasan", buka.help || "Belum ditulis"], ["Data master", buka.affects_master ? "Ikut berubah" : "Tidak ikut berubah"],
            ["Kode", buka.code]]} />
        ) : null}
      </DetailPopup>

      <FormModal open={!!form} onClose={() => setForm(null)} testId="amd-reason-form" size="md" onSubmit={simpan} busy={saving}
        title={form?.baru ? "Tambah alasan koreksi" : `Ubah alasan “${form?.label || ""}”`} error={formErr}
        submitLabel="Simpan" submitTestId="amd-reason-save" cancelTestId="amd-reason-cancel">
        {form ? (
          <div className="grid gap-3">
            <label className="grid gap-1"><span className="form-label">Nama yang dilihat pengguna <span className="text-kn-danger-text">*</span></span>
              <input data-testid="amd-reason-label" className="field" placeholder="mis. Salah harga" value={form.label}
                onChange={(e) => isi({ label: e.target.value })} /></label>
            <label className="grid gap-1"><span className="form-label">Penjelasan</span>
              <input data-testid="amd-reason-help" className="field" placeholder="Kapan alasan ini dipakai" value={form.help || ""}
                onChange={(e) => isi({ help: e.target.value })} /></label>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <label className="grid content-start gap-1"><span className="form-label">Kode <span className="text-kn-danger-text">*</span></span>
                <input data-testid="amd-reason-code" className="field" placeholder="mis. salah_harga" value={form.code} disabled={!form.baru}
                  onChange={(e) => isi({ code: e.target.value })} />
                <span className="text-fs-12 text-kn-text-2">Tersimpan di dokumen koreksi dan tidak bisa diganti lagi.</span></label>
              <label className="grid content-start gap-1"><span className="form-label">Status</span>
                <KNSelect data-testid="amd-reason-status" className="field" value={form.status || "active"} onValueChange={(v) => isi({ status: v })}
                  options={[{ value: "active", label: "Aktif, bisa dipilih" }, { value: "inactive", label: "Nonaktif, tidak bisa dipilih lagi" }]} /></label>
            </div>
            <label className="flex min-h-[44px] items-center gap-2 text-fs-13">
              <input data-testid="amd-reason-master" type="checkbox" checked={!!form.affects_master}
                onChange={(e) => isi({ affects_master: e.target.checked })} />
              Koreksi dengan alasan ini menyangkut data master
            </label>
          </div>
        ) : null}
      </FormModal>
    </div>
  );
}
