/**
 * kasKecilDokumenParts (G5-C KK-1) — potongan bersama layar Kas Kecil › **Pengeluaran** (`PengeluaranKasKecilView`) dan
 * › **Reimbursement** (`ReimbursementView`):
 *
 *  · `PE_STATUS` / `RMB_STATUS` + `DokumenStatus` — lencana status baku (`StatusBadge`: ikon + teks + warna token).
 *  · `useKategori` — kategori pengeluaran efektif PT (`GET /expense-categories`, master yang sama dengan LPJ — O7-1);
 *    galat dimuat dibedakan dari daftar kosong.
 *  · `LampiranBagian` — bukti (foto nota / PDF): unggah & hapus selagi draf (`POST|DELETE {dasar}/lampiran[/{id}]`),
 *    pratinjau di halaman yang sama (`AttachmentThumb` + `MediaLightbox`; berkas dimuat lewat axios berheader PT).
 *  · `KasTerbit` — kas yang terbit dari dokumen: nomor kas, jurnal, status jurnal (`JournalStatusBar`), bukti kas.
 *  · `butuhOrangKedua(aturan, nominal)` — catatan form SEBELUM dikirim (keputusan tetap di server, `02` §2.3):
 *    jumlah orang "2", atau batas > 0 dan nominal di atasnya.
 *  · `Meta` — baris "label · nilai" rincian.
 */
import { useEffect, useRef, useState } from "react";
import { Paperclip, Trash2, Wallet } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import StatusBadge from "../../components/StatusBadge";
import { AttachmentThumb } from "../../components/AttachmentThumb";
import MediaLightbox from "../../components/MediaLightbox";
import { JournalStatusBar } from "../../components/JournalStatusBadge";
import { moneyDelete, moneyPost } from "../../utils/moneyRequest";
import { askConfirm } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { formatDate } from "../../utils/formatters";

/** Status pengeluaran kas kecil (kunci = `status` server, label sama dengan `petty_expense_service.STATUS_LABEL`). */
export const PE_STATUS = {
  draf: { label: "Draf", tone: "neutral", icon: "draft" },
  menunggu_persetujuan: { label: "Menunggu persetujuan", tone: "warning", icon: "clock" },
  dicatat: { label: "Dicatat", tone: "success", icon: "check" },
  ditolak: { label: "Ditolak", tone: "danger", icon: "x" },
  dibatalkan: { label: "Dibatalkan", tone: "neutral", icon: "ban" },
  dianulir: { label: "Dianulir", tone: "danger", icon: "ban" },
};
/** Status klaim reimbursement (label sama dengan `reimbursement_service.STATUS_LABEL`). */
export const RMB_STATUS = {
  draf: { label: "Draf", tone: "neutral", icon: "draft" },
  diajukan: { label: "Diajukan", tone: "info", icon: "clock" },
  disetujui: { label: "Disetujui", tone: "success", icon: "check" },
  ditolak: { label: "Ditolak", tone: "danger", icon: "x" },
  dibatalkan: { label: "Dibatalkan", tone: "neutral", icon: "ban" },
  dianulir: { label: "Dianulir", tone: "danger", icon: "ban" },
};

export function DokumenStatus({ status, map, testId }) {
  const m = map[status] || { label: status || "—", tone: "neutral", icon: "circle" };
  return <StatusBadge status={status} label={m.label} tone={m.tone} icon={m.icon} testId={testId} />;
}

/** Catatan form: apakah nominal ini akan menunggu orang kedua (jumlah orang 2, atau di atas batas). */
export function butuhOrangKedua(aturan, nominal) {
  if (!aturan) return false;
  if (String(aturan.min_orang || "").trim() === "2") return true;
  const batas = Number(aturan.batas_orang_kedua) || 0;
  return batas > 0 && (Number(nominal) || 0) > batas;
}

/** Kategori pengeluaran efektif PT aktif → `{ items, state: "memuat"|"siap"|"galat", error }`. */
export function useKategori(aktif = true, entityKey = "") {
  const [hasil, setHasil] = useState({ items: [], state: "memuat", error: "" });
  useEffect(() => {
    if (!aktif) return undefined;
    let hidup = true;
    setHasil((h) => ({ ...h, state: "memuat" }));
    axios.get(`${API}/expense-categories`)
      .then((r) => { if (hidup) setHasil({ items: Array.isArray(r.data) ? r.data : [], state: "siap", error: "" }); })
      .catch((e) => { if (hidup) setHasil({ items: [], state: "galat", error: apiErrorText(e, "Kategori pengeluaran tidak bisa dimuat.") }); });
    return () => { hidup = false; };
  }, [aktif, entityKey]);
  return hasil;
}

export const opsiKategori = (items) => items.filter((c) => c.active !== false).map((c) => ({ value: c.code, label: c.label }));

export function ukuranBerkas(n) {
  const b = Number(n) || 0;
  if (b >= 1024 * 1024) return `${(b / (1024 * 1024)).toLocaleString("id-ID", { maximumFractionDigits: 1 })} MB`;
  return `${Math.max(1, Math.round(b / 1024)).toLocaleString("id-ID")} KB`;
}

export function Meta({ k, v, testId }) {
  return (
    <div className="flex gap-2 text-fs-12">
      <span className="w-28 shrink-0 text-kn-text-2">{k}</span>
      <span className="min-w-0 break-words font-semibold text-kn-text" data-testid={testId}>{v}</span>
    </div>
  );
}

/**
 * Bukti dokumen. `dasar` = URL dokumen (`${API}/kas-kecil/pengeluaran/{id}`); `bolehUbah` = draf + pembuat; `wajib` =
 * aturan PT menuntut bukti sebelum dicatat/diajukan (kalimat saja — server yang menolak).
 */
export function LampiranBagian({ dasar, lampiran = [], bolehUbah = false, bolehHapus = bolehUbah, wajib = false, onChanged, flash, testId }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [lihat, setLihat] = useState(-1);
  const fileRef = useRef(null);
  const items = lampiran.map((a) => ({ url: `${dasar}/lampiran/${a.id}`, filename: a.filename, content_type: a.content_type }));

  async function unggah(file) {
    if (!file) return;
    setBusy(true); setErr("");
    try {
      const fd = new FormData();
      fd.append("file", file);
      // Lampiran bukan aksi uang: tanpa Idempotency-Key (isi multipart berbeda tiap unggah).
      await moneyPost(`${dasar}/lampiran`, fd, "");
      flash?.(`Bukti ${file.name} dilampirkan.`);
      await onChanged?.();
    } catch (e) { setErr(apiErrorText(e, "Bukti gagal diunggah.")); } finally { setBusy(false); }
  }

  async function hapus(a) {
    const ok = await askConfirm({ title: `Hapus bukti ${a.filename}?`, message: "Berkas bukti ini dihapus dari dokumen.",
      danger: true, confirmLabel: "Hapus Bukti", testId: `${testId}-hapus-konfirmasi` });
    if (!ok) return;
    setBusy(true); setErr("");
    try {
      await moneyDelete(`${dasar}/lampiran/${a.id}`, "");
      flash?.(`Bukti ${a.filename} dihapus.`);
      await onChanged?.();
    } catch (e) { setErr(apiErrorText(e, "Bukti gagal dihapus.")); } finally { setBusy(false); }
  }

  const kalimatKosong = bolehUbah
    ? (wajib ? "Bukti wajib dilampirkan sebelum dokumen ini dicatat. Unggah foto nota atau PDF (paling besar 10 MB)."
      : "Belum ada bukti. Unggah foto nota atau PDF (paling besar 10 MB).")
    : "Tidak ada lampiran bukti.";
  return (
    <div className="grid gap-2" data-testid={testId}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-fs-13 font-semibold text-kn-text">Bukti ({lampiran.length})</h3>
        {bolehUbah && (
          <>
            <input ref={fileRef} type="file" accept="image/*,application/pdf" className="hidden" data-testid={`${testId}-input`}
              onChange={(e) => { unggah(e.target.files?.[0]); e.target.value = ""; }} />
            <button type="button" data-testid={`${testId}-unggah`} className="secondary-button btn-sm whitespace-nowrap"
              disabled={busy} onClick={() => fileRef.current?.click()}><Paperclip size={13} aria-hidden="true" /> Unggah bukti</button>
          </>
        )}
      </div>
      {err && <p className="text-fs-12 text-kn-danger-text" data-testid={`${testId}-error`}>{err}</p>}
      {lampiran.length ? (
        <ul className="grid gap-2 sm:grid-cols-2">
          {lampiran.map((a, i) => (
            <li key={a.id} data-testid={`${testId}-${a.id}`} className="flex items-center gap-2 rounded-md border border-kn-divider px-2 py-1.5">
              <AttachmentThumb size={36} item={items[i]} onOpen={() => setLihat(i)} testId={`${testId}-thumb-${a.id}`} />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-fs-13 text-kn-text">{a.filename}</span>
                <span className="block truncate text-fs-12 text-kn-text-2">
                  {ukuranBerkas(a.size)} · {a.uploaded_by || "—"} · {formatDate(a.uploaded_at)}</span>
              </span>
              {bolehHapus && (
                <button type="button" className="icon-button" aria-label={`Hapus bukti ${a.filename}`} disabled={busy}
                  data-testid={`${testId}-hapus-${a.id}`} onClick={() => hapus(a)}><Trash2 size={14} /></button>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p className={`text-fs-12 ${wajib && bolehUbah ? "text-kn-warning-text" : "text-kn-text-2"}`} data-testid={`${testId}-kosong`}>
          {kalimatKosong}</p>
      )}
      {lihat >= 0 && <MediaLightbox items={items} index={lihat} onClose={() => setLihat(-1)} testId={`${testId}-lightbox`} />}
    </div>
  );
}

/**
 * Kas yang terbit dari dokumen (`doc.kas` rincian server): nomor kas, jurnal, status jurnal, bukti kas. `children` =
 * tombol tambahan (mis. Bukti kas, Tugas 7).
 */
export function KasTerbit({ kas, judul = "Kas keluar", testId, children }) {
  if (!kas?.id) return null;
  return (
    <div className="grid gap-2 rounded-md border border-kn-divider px-3 py-2" data-testid={testId}>
      <div className="flex flex-wrap items-center gap-2">
        <Wallet size={14} aria-hidden="true" className="text-kn-text-2" />
        <span className="text-fs-13 font-semibold text-kn-text">{judul} <span data-testid={`${testId}-number`}>{kas.number || "—"}</span></span>
        {kas.status === "void" && <StatusBadge status="void" label="Kas dibatalkan" tone="danger" icon="ban" testId={`${testId}-void`} />}
        {kas.journal_entry_number && (
          <span className="text-fs-12 text-kn-text-2" data-testid={`${testId}-journal`}>Jurnal {kas.journal_entry_number}</span>)}
        {kas.bukti_kas_number && (
          <span className="text-fs-12 text-kn-text-2" data-testid={`${testId}-bukti`}>Bukti kas {kas.bukti_kas_number}</span>)}
        {children && <span className="ml-auto flex flex-wrap items-center gap-2">{children}</span>}
      </div>
      <JournalStatusBar doc={{ gl_status: kas.gl_status, gl_error: kas.gl_error, journal_entry_id: kas.journal_entry_id }}
        testId={`${testId}-gl`} />
    </div>
  );
}
