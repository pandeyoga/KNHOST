/**
 * DocNumberingView — KP-T5: Pengaturan › Dokumen & Notifikasi › **Penomoran Dokumen** (`docs/blueprint/unit/KP-T5.md`).
 *
 * Satu tabel untuk semua jenis nomor dokumen, per lapisan (Semua PT = aturan grup / satu PT): contoh nomor berikutnya
 * (dihitung server dari penghitung nyata), sisipan tanggal, kapan angka mulai lagi dari 1, deret per PT atau bersama, dan
 * sumber nilainya; awalan dan lebar angka ada di rincian. Nilai bawaan = bentuk nomor yang terbit sebelum layar ini ada.
 * G7-L6 — yang tampil dulu hanya jenis yang berbeda dari bawaan; mencari selalu mencakup semua jenis.
 *
 * Baca `GET /api/doc-numbering?entity_id=` (izin `settings.view`). Ubah lewat pop-up: pratinjau tiga nomor
 * `POST /api/doc-numbering/preview` saat mengetik, simpan `PUT /api/doc-numbering/{kind}` (alasan wajib), kembalikan
 * `DELETE /api/doc-numbering/{kind}` — tombol hanya untuk pemegang `settings.manage` (`can(...)`).
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Pencil, RotateCcw } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { askReason } from "../../../services/confirmService";
import { can } from "../../../config/roles";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import FormModal from "../../../components/FormModal";
import KNSelect from "../../../components/KNSelect";
import { HelpTip } from "../../../components/ListPageParts";
import ListToolbar from "../../../components/ListToolbar";
import OkNotice from "../../../components/OkNotice";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import usePagedRows from "../../../hooks/usePagedRows";
import { apiErrorText } from "../../../utils/apiError";
import Rincian from "../Rincian";
import { entityOptions, entityShortById } from "../../../utils/entityLabel";

export const SEMUA_PT = "all";
export const TOKEN_OPTIONS = [
  { value: "", label: "Tanpa sisipan" },
  { value: "YY", label: "Tahun 2 angka (26)" },
  { value: "YYYY", label: "Tahun 4 angka (2026)" },
  { value: "YYMM", label: "Tahun dan bulan (2611)" },
  { value: "YYYYMM", label: "Tahun dan bulan (202611)" },
  { value: "YYMMDD", label: "Tanggal (261114)" },
];
export const RESET_OPTIONS = [
  { value: "tidak", label: "Tidak pernah" },
  { value: "tahunan", label: "Tiap tahun" },
  { value: "bulanan", label: "Tiap bulan" },
  { value: "harian", label: "Tiap hari" },
];
export const SCOPE_OPTIONS = [
  { value: "per_pt", label: "Per PT" },
  { value: "bersama", label: "Bersama semua PT" },
];
const label = (opts, v) => (opts.find((o) => o.value === (v || "")) || {}).label || "Tidak diketahui";
export const tokenLabel = (v) => label(TOKEN_OPTIONS, v);
export const resetLabel = (v) => label(RESET_OPTIONS, v);
export const scopeLabel = (v) => label(SCOPE_OPTIONS, v);
/** Berbeda dari bawaan = nilainya datang dari aturan semua PT atau khusus PT. */
export const berbeda = (r) => r.source !== "bawaan";
const NADA_SUMBER = { bawaan: "neutral", grup: "info", pt: "special" };
export const HEAD_NOTE = "Perubahan hanya berlaku untuk dokumen baru. Nomor yang sudah terbit tidak berubah.";

/** Isi `PUT`/`preview` dari draf pop-up (lebar sebagai angka; Deret hanya pada baris grup). */
export function bodyFromDraft(draft, layerAll) {
  const out = { prefix: (draft.prefix || "").trim().toUpperCase(), width: Number(draft.width),
    date_token: draft.date_token || "", reset: draft.reset || "tidak" };
  if (layerAll && draft.scope) out.scope = draft.scope;
  return out;
}

function EditModal({ row, layer, layerAll, namaLapisan, onClose, onSaved }) {
  const [draft, setDraft] = useState(() => ({ ...row.format, width: String(row.format.width) }));
  const [pv, setPv] = useState({ samples: row.samples || [], warnings: [] });
  const [pvError, setPvError] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const timer = useRef(null);

  useEffect(() => {
    clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      try {
        const r = await axios.post(`${API}/doc-numbering/preview`,
          { kind: row.kind, entity_id: layer, ...bodyFromDraft(draft, layerAll) });
        setPv(r.data);
        setPvError("");
      } catch (e) {
        setPvError(apiErrorText(e, "Pratinjau gagal dimuat."));
      }
    }, 300);
    return () => clearTimeout(timer.current);
  }, [draft, row.kind, layer, layerAll]);

  const set = (patch) => setDraft((d) => ({ ...d, ...patch }));
  const simpan = async () => {
    const reason = await askReason({
      title: `Ubah format nomor ${row.label}`,
      message: `Format baru untuk ${namaLapisan}. ${HEAD_NOTE} Tulis alasan perubahan (tercatat di riwayat).`,
      confirmLabel: "Simpan format", testId: "docnum-save-confirm",
    });
    if (!reason) return;
    setBusy(true);
    setError("");
    try {
      const r = await axios.put(`${API}/doc-numbering/${row.kind}`,
        { entity_id: layer, ...bodyFromDraft(draft, layerAll), reason, expected_version: row.version });
      onSaved(r.data);
    } catch (e) {
      setError(apiErrorText(e, "Format nomor gagal disimpan."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <FormModal open onClose={onClose} title={`Ubah format nomor ${row.label}`} subtitle={`Berlaku untuk ${namaLapisan}`}
      testId="docnum-edit" onSubmit={simpan} submitLabel="Simpan" busy={busy} error={error}
      submitTestId="docnum-edit-save">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <label className="grid gap-1">
          <span className="form-label">Awalan</span>
          <input className="field" value={draft.prefix} maxLength={12} data-testid="docnum-edit-prefix"
            onChange={(e) => set({ prefix: e.target.value.toUpperCase() })} />
        </label>
        <label className="grid gap-1">
          <span className="form-label">Lebar angka</span>
          <input className="field" type="number" min="3" max="8" value={draft.width} data-testid="docnum-edit-width"
            onChange={(e) => set({ width: e.target.value })} />
        </label>
        <div className="grid gap-1">
          <span className="form-label">Sisipan tanggal</span>
          <KNSelect value={draft.date_token || ""} options={TOKEN_OPTIONS} onValueChange={(v) => set({ date_token: v || "" })}
            className="field" data-testid="docnum-edit-token" />
        </div>
        <div className="grid gap-1">
          <span className="form-label">Mulai lagi dari 1</span>
          <KNSelect value={draft.reset || "tidak"} options={RESET_OPTIONS} onValueChange={(v) => set({ reset: v || "tidak" })}
            className="field" data-testid="docnum-edit-reset" />
        </div>
        <div className="grid gap-1 sm:col-span-2">
          <span className="form-label">Deret</span>
          <KNSelect value={draft.scope} options={SCOPE_OPTIONS} disabled={!layerAll} onValueChange={(v) => set({ scope: v })}
            className="field" data-testid="docnum-edit-scope" />
          {!layerAll ? (
            <span className="text-fs-12 text-kn-text-2" data-testid="docnum-edit-scope-note">
              Pilihan per PT atau bersama diatur untuk seluruh grup (pilih "Semua PT").
            </span>
          ) : null}
        </div>
      </div>
      <div className="mt-3 rounded-md bg-kn-neutral-soft p-3" data-testid="docnum-edit-preview">
        <p className="form-label mb-1">Tiga nomor berikutnya</p>
        {pvError ? <p className="text-fs-12 text-kn-danger-text" data-testid="docnum-edit-preview-error">{pvError}</p> : (
          <p className="text-fs-14 text-kn-text">{(pv.samples || []).join(", ") || "Belum ada contoh"}</p>
        )}
        {(pv.warnings || []).map((w) => (
          <p key={w} className="mt-1 text-fs-12 text-kn-warning-text" data-testid="docnum-edit-warning">{w}</p>
        ))}
      </div>
    </FormModal>
  );
}

export default function DocNumberingView({ selectedEntity, entities = [], currentUser }) {
  const awal = selectedEntity && selectedEntity !== SEMUA_PT ? selectedEntity : SEMUA_PT;
  const [layer, setLayer] = useState(awal);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [edit, setEdit] = useState(null);
  const [cari, setCari] = useState("");
  const [kelompok, setKelompok] = useState("");
  const [semua, setSemua] = useState(false);
  const [bukaKind, setBukaKind] = useState("");
  const [ok, setOk] = useState("");
  const [warnings, setWarnings] = useState([]);

  const layerAll = layer === SEMUA_PT;
  const canEdit = can(currentUser?.permissions, "settings", "manage");
  const namaLapisan = layerAll ? "semua PT" : entityShortById(entities, layer, "PT terpilih");
  const opsiLapisan = useMemo(() => [{ value: SEMUA_PT, label: "Semua PT" },
    ...entityOptions(entities).filter((o) => o.value && o.value !== SEMUA_PT)], [entities]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const r = await axios.get(`${API}/doc-numbering`, { params: { entity_id: layer } });
      setData(r.data);
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  }, [layer]);

  useEffect(() => { load(); }, [load]);

  const kembalikan = async (row) => {
    const reason = await askReason({
      title: `Kembalikan format ${row.label}`,
      message: `${layerAll ? "Format grup dihapus; jenis ini kembali ke bawaan." : "Format khusus PT ini dihapus; PT mengikuti aturan grup."} ${HEAD_NOTE}`,
      confirmLabel: "Kembalikan", testId: "docnum-reset-confirm",
    });
    if (!reason) return;
    try {
      await axios.delete(`${API}/doc-numbering/${row.kind}`, { params: { entity_id: layer, reason } });
      setOk(`Format ${row.label} dikembalikan.`);
      setWarnings([]);
      await load();
    } catch (e) {
      setError(e);
    }
  };

  const rows = data?.rows || [];
  const kunciCari = cari.trim().toLowerCase();
  const hanyaBeda = !semua && !kunciCari;
  const tampil = rows.filter((r) => (!hanyaBeda || berbeda(r)) && (!kelompok || r.group === kelompok)
    && (!kunciCari || `${r.label} ${r.format?.prefix || ""}`.toLowerCase().includes(kunciCari)));
  const jumlahBeda = rows.filter(berbeda).length;
  const { pageRows, pager } = usePagedRows(tampil, { pageSize: 25, testId: "docnum" });
  const buka = rows.find((r) => r.kind === bukaKind);
  const bisaKembali = (r) => (layerAll ? r.source === "grup" : r.source === "pt");
  const Sumber = ({ r }) => <StatusBadge testId={`docnum-source-${r.kind}`} tone={NADA_SUMBER[r.source] || "neutral"} label={r.source_label} />;
  const kolom = [
    { key: "label", header: "Jenis dokumen", mobile: "title", render: (r) => <span className="font-semibold">{r.label}</span> },
    { key: "next_preview", header: "Contoh nomor berikutnya", mobile: "subtitle", render: (r) => <span data-testid={`docnum-next-${r.kind}`}>{r.next_preview}</span> },
    { key: "group", header: "Bagian", mobile: "field" },
    { key: "date_token", header: "Sisipan tanggal", mobile: "field", render: (r) => tokenLabel(r.format.date_token) },
    { key: "reset", header: "Mulai lagi dari 1", mobile: "field", render: (r) => resetLabel(r.format.reset) },
    { key: "scope", header: "Deret", mobile: "field", render: (r) => scopeLabel(r.format.scope) },
    { key: "source", header: "Sumber", mobile: "badge", render: (r) => <Sumber r={r} /> },
  ];
  const tombol = (r, di = "") => {
    if (!canEdit || r.locked) return null;
    return (
      <>
        {bisaKembali(r) ? <Button jenis={di ? "biasa" : "teks"} kecil={!di} icon={RotateCcw} testId={`docnum-reset-${r.kind}${di}`} onClick={() => { setBukaKind(""); kembalikan(r); }}>{layerAll ? "Kembali ke bawaan" : "Ikuti semua PT"}</Button> : null}
        <Button jenis={di ? "utama" : "biasa"} kecil={!di} icon={Pencil} testId={`docnum-edit-${r.kind}${di}`} onClick={() => { setOk(""); setBukaKind(""); setEdit(r); }}>Ubah</Button>
      </>
    );
  };
  return (
    <div data-testid="docnum-view">
      {error ? <ErrorNotice message={error} onRetry={load} testId="docnum-error" /> : null}
      {ok ? <OkNotice message={ok} onDismiss={() => setOk("")} testId="docnum-ok" /> : null}
      {warnings.map((w) => <p key={w} className="cfg-pita warn mb-2" data-testid="docnum-warning">{w}</p>)}
      <ListToolbar testId="docnum-bilah" count={data ? `${tampil.length} jenis` : ""}>
        <FilterSelect testId="docnum-scope" ariaLabel="Berlaku untuk" value={layer} options={opsiLapisan.map((o) => ({ key: o.value, label: o.label }))}
          onChange={(v) => { setOk(""); setWarnings([]); setLayer(v || SEMUA_PT); }} />
        <SearchInput value={cari} onChange={setCari} placeholder="Cari jenis dokumen atau awalan" testId="docnum-search" />
        <FilterSelect testId="docnum-tampil" ariaLabel="Tampilkan" value={semua ? "semua" : "beda"} onChange={(v) => setSemua(v === "semua")}
          options={[{ key: "beda", label: "Yang berbeda dari bawaan", count: jumlahBeda }, { key: "semua", label: "Semua jenis", count: rows.length }]} />
        <FilterSelect testId="docnum-kelompok" ariaLabel="Bagian" value={kelompok} onChange={setKelompok}
          options={[{ key: "", label: "Semua bagian" }, ...(data?.groups || []).map((g) => ({ key: g, label: g }))]} />
        <HelpTip testId="docnum-head-note" label="Tentang penomoran" text={HEAD_NOTE} />
      </ListToolbar>
      <ResponsiveTable testId="docnum" rows={pageRows} rowKey="kind" columns={kolom} loading={loading && !data} what="jenis dokumen"
        rowTestId={(r) => `docnum-row-${r.kind}`} onRowClick={(r) => setBukaKind(r.kind)} activeKey={bukaKind} actions={canEdit ? (r) => tombol(r) : undefined}
        footer={pager} filtered={!!(kunciCari || kelompok) && !(hanyaBeda && !jumlahBeda)} onReset={() => { setCari(""); setKelompok(""); }}
        empty={(kunciCari || kelompok) && !(hanyaBeda && !jumlahBeda) ? null : (
          <span data-testid="docnum-semua-bawaan">Semua nomor memakai bentuk bawaan.{" "}
            <Button jenis="teks" testId="docnum-lihat-semua" onClick={() => setSemua(true)}>Tampilkan semua jenis</Button>
          </span>
        )} />
      <DetailPopup open={!!buka} onClose={() => setBukaKind("")} title={buka?.label || ""} testId="docnum-rincian" maxWidth="max-w-xl"
        badges={buka ? <StatusBadge tone={NADA_SUMBER[buka.source] || "neutral"} label={buka.source_label} /> : null} footer={buka ? tombol(buka, "-rincian") : null}>
        {buka ? (
          <Rincian isi={[["Contoh nomor berikutnya", buka.next_preview], ["Awalan", buka.format.prefix], ["Lebar angka", `${buka.format.width} angka`],
            ["Sisipan tanggal", tokenLabel(buka.format.date_token)], ["Mulai lagi dari 1", resetLabel(buka.format.reset)], ["Deret", scopeLabel(buka.format.scope)],
            buka.locked ? ["Keterangan", <span key="k" data-testid={`docnum-locked-${buka.kind}`}>{buka.locked_note}</span>] : null]} />
        ) : null}
      </DetailPopup>
      {edit ? (
        <EditModal row={edit} layer={layer} layerAll={layerAll} namaLapisan={namaLapisan} onClose={() => setEdit(null)}
          onSaved={async (saved) => {
            setEdit(null);
            setOk(`Format ${saved.label} tersimpan.`);
            setWarnings(saved.warnings || []);
            await load();
          }} />
      ) : null}
    </div>
  );
}
