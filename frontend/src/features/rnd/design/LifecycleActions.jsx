/** LifecycleActions — tombol aksi sesuai status & peran (desainer vs penilai) + dialog catatan/nilai/ACC/hold.
 *  Nilai HANYA diberikan sekali, di dialog ACC (keputusan pemilik 2026-09).
 *  Fase 3 · P6 (L-03) — dialog lapisan buatan sendiri → `FormModal` baku (Esc/latar lewat
 *  tumpukan lapisan, layar penuh di HP, galat di kaki dialog). */
import { useState } from "react";
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import { designLifecycle, designNewVersion, holdDesign, releaseDesignHold } from "../rndApi";
import { formatDateTime } from "../../../utils/formatters";
import { Isian } from "../../purchasing/daftarBagian";
import { errMsg, roundLabel } from "../rndMeta";
import ScoreInput from "./ScoreInput";
import ProductPicker from "./ProductPicker";
import { REASON_MIN_LENGTH } from "../../../services/confirmService";

const ACTIONS = {
  submit: { label: "Ajukan", side: "designer", utama: true },
  start_review: { label: "Mulai menilai", side: "assessor", utama: true },
  approve: { label: "Setujui dan beri nilai", side: "assessor", utama: true, needScore: true },
  request_revision: { label: "Minta revisi", side: "assessor", needNote: true, reason: true },
  submit_final: { label: "Serahkan berkas final", side: "designer", utama: true },
  return_final: { label: "Kembalikan berkas final", side: "assessor", needNote: true, reason: true },
  activate: { label: "Aktifkan untuk produksi", side: "assessor", utama: true },
  archive: { label: "Arsipkan", side: "assessor", needNote: true, reason: true },
  reopen: { label: "Buka kembali", side: "assessor" },
  new_version: { label: "Buat versi baru", side: "designer", needNote: true },
  hold: { label: "Tahan", side: "holder", needNote: true, reason: true },
  release_hold: { label: "Lepas penahanan", side: "holder", utama: true },
};

// 23 Okt — kalimat hasil yang manusiawi (dulu "<label tombol> berhasil." → "Ajukan untuk review berhasil.").
const DONE_MSG = {
  submit: "Desain diajukan, menunggu penilai.", start_review: "Penilaian dimulai.",
  approve: "Desain disetujui.", request_revision: "Revisi diminta. Desain kembali ke desainer.",
  submit_final: "Berkas final diserahkan.", return_final: "Berkas final dikembalikan ke desainer.",
  activate: "Desain aktif untuk produksi.", archive: "Desain diarsipkan.", reopen: "Desain dibuka kembali.",
  new_version: "Versi baru dibuat.", hold: "Desain ditahan.", release_hold: "Penahanan desain dilepas.",
};

// UAT 24 Okt (audit UI tahap 2) — G5-42: deskripsi singkat di kepala dialog (dulu dialog tanpa × & deskripsi).
const DLG_DESC = {
  submit: "Ronde ini masuk antrean penilai. Pastikan semua berkasnya sudah diunggah.",
  start_review: "Tandai bahwa penilaian desain ini sedang berjalan.",
  approve: "Nilai diberikan sekali dan dipakai di KPI desainer.",
  request_revision: "Desain kembali ke desainer bersama catatan Anda. Ronde baru dibuka otomatis, tanpa nilai.",
  submit_final: "Mockup dan file desain asli diserahkan ke penilai.",
  return_final: "Berkas final kembali ke desainer untuk dilengkapi.",
  activate: "Desain dipakai untuk produksi.",
  archive: "Desain disimpan sebagai arsip dan keluar dari daftar aktif.",
  reopen: "Desain arsip dibuka kembali.",
  new_version: "Desain kembali menjadi draf di ronde baru. Unggah berkas barunya lalu ajukan lagi.",
  hold: "Selama ditahan, desain tidak bisa masuk proofing dan tidak bisa diaktifkan.",
  release_hold: "Penahanan desain dilepas.",
};

const LABEL_CATATAN = {
  new_version: "Apa yang berubah pada versi ini?", request_revision: "Catatan revisi untuk desainer", return_final: "Apa yang kurang pada berkas final?",
  archive: "Alasan diarsipkan", hold: "Alasan ditahan",
};
const CONTOH_CATATAN = { request_revision: "Contoh: warna latar terlalu gelap, repeat belum rapi", hold: "Contoh: menunggu keputusan Merchandiser" };

const BY_STATUS = {
  draft: ["submit", "archive"],
  revision: ["submit", "archive"],
  pending_approval: ["start_review", "approve", "request_revision", "archive"],
  in_review: ["approve", "request_revision", "archive"],
  approved: ["submit_final", "hold", "archive"],
  final_submitted: ["activate", "return_final", "hold", "archive"],
  active: ["new_version", "hold", "archive"],
  archived: ["reopen"], retired: ["reopen"],
};

export default function LifecycleActions({ design, canAssess, canEdit, canHold = false, canRelease = false, minAcc = 1.5, onDone, onError }) {
  const [dlg, setDlg] = useState(null);
  const [note, setNote] = useState("");
  const [score, setScore] = useState(null);
  const [products, setProducts] = useState([]);
  const [busy, setBusy] = useState(false);
  // 23 Okt — galat dialog tampil DI DALAM dialog. Dulu dikirim ke bilah galat halaman yang tertutup lapisan gelap
  // dialog: "Catatan wajib diisi" / "Beri nilai akhir" tak terlihat → tombol terasa mati.
  const [dlgErr, setDlgErr] = useState("");
  const status = design.status || "draft";
  const fin = design.final || {};
  // G5-42: "Ajukan untuk review" tidak bisa dijalankan tanpa berkas di ronde berjalan (alasan terlihat).
  const roundFiles = design.rounds?.find((r) => r.version === design.version)?.file_count
    ?? (design.files || []).filter((f) => (f.kind || "artwork") === "artwork" && (f.version || 1) === (design.version || 1)).length;
  const submitBlocked = roundFiles === 0;

  const base = design.on_hold ? ["release_hold", "archive"] : (BY_STATUS[status] || []);
  const visible = base.filter((a) => {
    const m = ACTIONS[a];
    if (a === "release_hold") return canRelease;
    if (m.side === "holder") return canHold;
    return m.side === "assessor" ? canAssess : canEdit;
  });

  const open = (a) => {
    setDlg({ action: a }); setNote(""); setScore(null); setDlgErr("");
    setProducts(design.recommended_products || []);
  };

  const run = async () => {
    const a = dlg.action;
    const m = ACTIONS[a];
    if (m.needNote && !note.trim()) { setDlgErr("Catatan wajib diisi."); return; }
    // K-14 (26 Okt) — catatan yang berfungsi sebagai ALASAN (revisi, kembalikan, arsip, tahan) minimal 5 huruf (= server).
    if (m.reason && note.trim().length < REASON_MIN_LENGTH) { setDlgErr(`Alasan minimal ${REASON_MIN_LENGTH} huruf.`); return; }
    if (m.needScore && score === null) { setDlgErr("Pilih nilai akhir dulu."); return; }
    setBusy(true); setDlgErr("");
    try {
      if (a === "new_version") await designNewVersion(design.id, { note });
      else if (a === "hold") await holdDesign(design.id, note);
      else if (a === "release_hold") await releaseDesignHold(design.id, note);
      else {
        const body = { note, score: m.needScore ? score : undefined };
        if (a === "approve") { body.recommended_product_ids = products.map((p) => p.id); }
        await designLifecycle(design.id, a.replace(/_/g, "-"), body);
      }
      setDlg(null);
      onDone?.(DONE_MSG[a] || `${m.label} selesai.`);
    } catch (e) { setDlgErr(errMsg(e, "Belum tersimpan. Coba lagi.")); } finally { setBusy(false); }
  };

  if (!visible.length) return null;
  const A = dlg ? ACTIONS[dlg.action] : null;
  // G5-42: satu tombol utama saja; "Tahan" dan "Arsipkan" jadi tombol teks supaya tidak berebut perhatian.
  const firstPrimary = visible.find((a) => ACTIONS[a].utama);
  const jenis = (a) => (a === firstPrimary ? "utama" : ["archive", "hold"].includes(a) ? "teks" : undefined);
  const close = () => { if (!busy) setDlg(null); };
  return (
    <div className="flex flex-wrap items-center gap-2" data-testid="design-lifecycle-actions">
      {[...visible].sort((x, y) => (x === firstPrimary) - (y === firstPrimary)).map((a) => {
        const blocked = a === "submit" && submitBlocked;
        return <Button key={a} jenis={jenis(a)} disabled={blocked} title={blocked ? "Unggah berkas desain di ronde ini dulu" : undefined} testId={`design-action-${a}`} onClick={() => open(a)}>{ACTIONS[a].label}</Button>;
      })}
      {dlg && (
        <FormModal open onClose={close} busy={busy} error={dlgErr} size="md" testId="design-action-dialog"
          title={A.label} subtitle={<><span className="whitespace-nowrap font-semibold">{design.code}</span>, {roundLabel(design.version)}</>}
          footer={(
            <div className="kn-modal-actions">
              <Button disabled={busy} onClick={close}>Batal</Button>
              <Button jenis="utama" sibuk={busy} disabled={A.needScore && score === null} testId="design-action-confirm"
                title={A.needScore && score === null ? "Pilih nilai akhir dulu" : undefined} onClick={run}>{A.label}</Button>
            </div>
          )}>
          <div className="grid gap-4">
            {DLG_DESC[dlg.action] && <p className="text-fs-14 text-kn-text-2">{DLG_DESC[dlg.action]}</p>}
            {dlg.action === "submit_final" && (
              <p className={`notice-bar ${fin.complete ? "success" : "warning"}`} data-testid="design-submit-final-check"><span>{fin.complete ? "Mockup dan file desain asli sudah lengkap."
                : `Belum lengkap: ${[!fin.mockup_files && "mockup", !fin.source_files && "file desain asli"].filter(Boolean).join(" dan ") || "periksa tab Berkas final"}. Unggah dulu di tab Berkas final.`}</span></p>
            )}
            {dlg.action === "release_hold" && <p className="text-fs-14" data-testid="design-release-hold-hint">Ditahan {design.hold?.by} sejak {design.hold?.at ? formatDateTime(design.hold.at) : "—"}: {design.hold?.reason}</p>}
            {A.needScore && <div><span className="field-label">Nilai akhir</span><ScoreInput value={score} onChange={setScore} minAcc={minAcc} testId="design-action-score" /></div>}
            {dlg.action === "approve" && <div><span className="field-label">Peruntukan barang</span><ProductPicker value={products} onChange={setProducts} testId="design-approve-products" /></div>}
            <Isian label={LABEL_CATATAN[dlg.action] || "Catatan"}>
              <textarea className="field" rows={3} value={note} onChange={(e) => setNote(e.target.value)} data-testid="design-action-note" placeholder={CONTOH_CATATAN[dlg.action] || (A.needNote ? "" : "Boleh kosong")} />
            </Isian>
          </div>
        </FormModal>
      )}
    </div>
  );
}
