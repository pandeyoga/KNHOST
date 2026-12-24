/**
 * ADAPTASI P1c — rincian Barang Keluar Manual di `DetailModal` (spec §6.2, A-4, B-3, B-4; K-75).
 *
 * Draf: baris roll + tanda `tersedia` dari server (draf tidak memesan; roll yang keburu dipakai dokumen lain ditandai
 * beserta pemegangnya) · Ubah · **Posting** (`askConfirm`: jumlah roll, yang sebagian/dipotong, tujuan → status akhir;
 * nonaktif beralasan bila ada roll tak tersedia) · Batalkan (`askReason`). Kontrol dua orang (`barang_keluar_manual`
 * "2") ditegakkan server — penolakannya tampil sebagai kalimat. Posting terhenti: `petunjuk_posting` + "Posting lagi";
 * `POSTING_TERHENTI` = kalimat server + arahan hubungi admin gudang.
 * Sesudah posting: **Cetak surat jalan** (`GET /pdf/render/manual_issue/{id}?format=pdf`, templat Surat Jalan; hanya
 * dokumen `posted`) dan **Label sisa perlu dicetak ulang** — induk roll yang dipotong, cetak ulang per roll atau semua
 * (`POST /rfid/rolls/{id}/reprint-label`: roll ber-tag hidup → GANTI TAG, EPC baru & tag lama pensiun — KODE Task 8; alasan "Isi label berubah"). Keadaan "perlu cetak ulang" dibaca dari
 * server saat rincian dibuka (`GET /rfid/rolls/{id}/print-history` → `label_outdated`, tinjauan P1c 6): label yang sudah
 * dicetak ulang tidak ditawarkan lagi; selama "Cetak ulang semua" berjalan tombol per roll nonaktif. Catatan gate keluar
 * (spec §9: logika gate tidak diubah) selalu tampil.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { FileText, PackageCheck, Pencil, Printer, XCircle } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import DetailModal from "../../../components/DetailModal";
import ErrorNotice from "../../../components/ErrorNotice";
import OkNotice from "../../../components/OkNotice";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import useIntentKey from "../../../hooks/useIntentKey";
import { askConfirm, askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { formatDate, formatDateTime, formatQty } from "../../../utils/formatters";
import { statusMeta } from "../../../utils/statusVocab";
import { renderErrorText } from "../../documents/docTypesAccess";
import PilihPrinter, { usePrinterTujuan } from "../../rfid/PilihPrinter";
import { Bagian } from "./ManualReceiptDetail";
import { denganKunci, statusDokumen, teksGalat } from "./manualShared";

const URL_BKL = `${API}/inventory/manual-issues`;
export const CATATAN_GATE = "Gate keluar RFID belum mengenali dokumen ini — bila gate aktif, lapor ke admin.";

const sebagian = (ln) => ln.qty !== null && ln.qty !== undefined && Number(ln.qty) < (Number(ln.length_remaining) || 0) - 1e-9;
const labelStatusRoll = (kode) => statusMeta(kode, { domain: "roll" }).label;

/** Buka surat jalan + daftar kemasan (PDF) di tab baru. Tanpa `noopener` (blob milik sendiri): `window.open` yang
 *  diblokir peramban mengembalikan null → staf diberi tahu, bukan tombol yang "tidak melakukan apa-apa". */
async function bukaSuratJalan(id) {
  const r = await axios.get(`${API}/pdf/render/manual_issue/${id}`,
    { params: { format: "pdf", download: false }, responseType: "blob" });
  const url = URL.createObjectURL(r.data);
  const tab = window.open(url, "_blank");
  setTimeout(() => URL.revokeObjectURL(url), 60000);
  if (!tab) throw new Error("Peramban memblokir tab baru — izinkan pop-up untuk ERP ini, lalu klik Cetak surat jalan lagi.");
}

/** G3-B — printer tujuan label sisa roll; dimuat hanya bila memang ada label yang perlu dicetak. */
function PrinterSisa({ warehouseId = "", onPilih, disabled }) {
  const tujuan = usePrinterTujuan({ warehouseId });
  useEffect(() => { onPilih(tujuan.printerId); }, [tujuan.printerId, onPilih]);
  return <div className="mb-2 max-w-md"><PilihPrinter tujuan={tujuan} testId="bkl-printer" disabled={disabled} /></div>;
}

export default function ManualIssueDetail({ id, user, onClose, onEdit, onChanged }) {
  const perms = user?.permissions;
  const bolehCetakDok = can(perms, "document", "print");
  const bolehCetakLabel = can(perms, "wms", "print");
  const [doc, setDoc] = useState(null);
  const [muatErr, setMuatErr] = useState(null);
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [sj, setSj] = useState({ sibuk: false, err: "" });
  const [label, setLabel] = useState({});   // roll_id → { sibuk, job, err } (job cetak ulang yang dibuat di sesi ini)
  const [riwayat, setRiwayat] = useState({});   // roll_id → { data } | { err } — `print-history` server
  const [semuaJalan, setSemuaJalan] = useState(false);
  const [printerId, setPrinterId] = useState("");   // G3-B — printer label sisa roll
  const intent = useIntentKey("bkl-post");

  const muat = useCallback(async () => {
    try {
      const r = await axios.get(`${URL_BKL}/${id}`);
      setDoc(r.data || null);
      setMuatErr(null);
    } catch (e) { setMuatErr(e); }
  }, [id]);
  useEffect(() => { muat(); }, [muat]);

  const kunciInduk = doc?.status === "posted" ? (doc.parents_needing_label || []).join(",") : "";
  useEffect(() => {
    if (!kunciInduk) return undefined;
    let hidup = true;
    kunciInduk.split(",").forEach((rid) => {
      axios.get(`${API}/rfid/rolls/${rid}/print-history`)
        .then((r) => { if (hidup) setRiwayat((x) => ({ ...x, [rid]: { data: r.data || {} } })); })
        .catch((e) => { if (hidup) setRiwayat((x) => ({ ...x, [rid]: { err: apiErrorText(e, "Status label tidak terbaca.") } })); });
    });
    return () => { hidup = false; };
  }, [kunciInduk]);

  async function posting() {
    const lines = doc.lines || [];
    const nSebagian = lines.filter(sebagian).length;
    const setuju = await askConfirm({
      title: `Posting ${doc.number}?`, confirmLabel: "Posting — barang keluar", testId: "bkl-post-confirm",
      message: `${formatQty(lines.length)} roll keluar dari ${doc.warehouse_name || "gudang ini"}`
        + `${nSebagian ? ` (${formatQty(nSebagian)} sebagian: roll dipotong, sisanya tetap di gudang dan labelnya perlu dicetak ulang)` : ""}`
        + ` — tujuan ${doc.tujuan_label || doc.tujuan}${doc.recipient_name ? ` (${doc.recipient_name})` : ""}, status roll menjadi `
        + `${labelStatusRoll(doc.status_akhir)}. Tanpa jurnal (mode adaptasi). Sesudah diposting dokumen tidak bisa dibatalkan.`,
    });
    if (!setuju) return;
    setSibuk(true); setErr(""); setOk("");
    try {
      const r = await intent.send({ id, aksi: "post" }, (k) => axios.post(`${URL_BKL}/${id}/post`, {}, denganKunci(k)));
      setDoc(r.data);
      setOk(`${r.data.number} diposting — ${formatQty(r.data.total_rolls)} roll keluar.`);
      onChanged?.();
    } catch (e) {
      setErr(teksGalat(e, "Posting Barang Keluar Manual belum berhasil."));
      await muat();
      onChanged?.();
    } finally { setSibuk(false); }
  }

  async function batalkan() {
    const alasan = await askReason({
      title: `Batalkan ${doc.number}?`, danger: true, confirmLabel: "Batalkan dokumen", testId: "bkl-cancel-reason",
      reasonLabel: "Alasan pembatalan",
      message: doc.status === "draft" ? "Draf ditandai batal; roll tidak berubah."
        : "Posting yang tertinggal diambil alih: potongan digabung lagi ke induknya dan roll dilepas.",
    });
    if (alasan === null || alasan === undefined) return;
    setSibuk(true); setErr(""); setOk("");
    try {
      const r = await axios.post(`${URL_BKL}/${id}/cancel`, { reason: alasan });
      setDoc(r.data);
      setOk(`${r.data.number} dibatalkan.`);
      onChanged?.();
    } catch (e) {
      setErr(teksGalat(e, "Pembatalan belum berhasil."));
      await muat();
    } finally { setSibuk(false); }
  }

  async function cetakSj() {
    setSj({ sibuk: true, err: "" });
    try {
      await bukaSuratJalan(id);
      setSj({ sibuk: false, err: "" });
    } catch (e) {
      setSj({ sibuk: false, err: await renderErrorText(e, "Surat jalan gagal dibuat.") });
    }
  }

  // tinjauan akhir m7 — klik ganda tidak membuat job kedua: penjaga sinkron (state React baru berlaku di render berikut)
  const jalanCetak = useRef(new Set());
  const jalanSemua = useRef(false);
  async function cetakUlang(rollId) {
    if (jalanCetak.current.has(rollId)) return;
    jalanCetak.current.add(rollId);
    setLabel((x) => ({ ...x, [rollId]: { sibuk: true } }));
    try {
      const r = await axios.post(`${API}/rfid/rolls/${rollId}/reprint-label`,
        { reason_code: "qty_changed", note: `Sisa roll sesudah Barang Keluar Manual ${doc.number}`,
          ...(printerId ? { printer_id: printerId } : {}) });
      setLabel((x) => ({ ...x, [rollId]: { job: r.data?.job_number || "dibuat" } }));
    } catch (e) {
      setLabel((x) => ({ ...x, [rollId]: { err: apiErrorText(e, "Cetak ulang label gagal.") } }));
    } finally { jalanCetak.current.delete(rollId); }
  }

  async function cetakUlangSemua(ids) {
    if (jalanSemua.current) return;
    jalanSemua.current = true;
    setSemuaJalan(true);
    try {
      for (const rid of ids) await cetakUlang(rid);   // berurutan: satu job cetak per roll, antrean printer tetap urut
    } finally { jalanSemua.current = false; setSemuaJalan(false); }
  }

  /** Roll induk yang masih perlu label baru: belum dibuatkan job di sesi ini, dan menurut server labelnya basi (qty cetak
   *  terakhir ≠ sisa) atau belum pernah tercetak. Riwayat tak terbaca → tetap ditawarkan (server yang memutuskan). */
  const perluCetak = (rid) => {
    const h = riwayat[rid];
    if (label[rid]?.job || !h) return false;   // sudah dibuatkan job / riwayat masih dimuat
    if (h.err) return true;
    return Boolean(h.data.label_outdated) || !Number(h.data.prints_count);
  };

  const judul = `Barang Keluar Manual ${doc?.number || ""}`.trim();
  if (!doc) {
    return (
      <DetailModal open onClose={onClose} framed size="lg" label={judul} testId="bkl-detail">
        {muatErr ? <ErrorNotice message={apiErrorText(muatErr, "Rincian Barang Keluar Manual gagal dimuat.")} onRetry={muat}
          testId="bkl-detail-load-error" />
          : <p className="text-fs-13 text-kn-text-2" role="status" data-testid="bkl-detail-loading">Memuat rincian…</p>}
      </DetailModal>
    );
  }
  const st = statusDokumen(doc);
  const lines = doc.lines || [];
  const lineById = Object.fromEntries(lines.map((ln) => [ln.roll_id, ln]));
  const takTersedia = doc.status === "draft" ? lines.filter((ln) => ln.tersedia === false).length : 0;
  const induk = doc.parents_needing_label || [];
  const sisaInduk = induk.filter(perluCetak);
  const adaSibuk = semuaJalan || induk.some((rid) => label[rid]?.sibuk);
  return (
    <DetailModal open onClose={onClose} framed size="lg" label={judul} testId="bkl-detail">
      <div className="grid gap-3">
        <div className="flex flex-wrap items-start justify-between gap-2 border-b border-kn-divider pb-2.5 pr-6">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-mono text-fs-16 font-bold text-kn-text" data-testid="bkl-detail-number">{doc.number}</h3>
              <StatusBadge status={doc.status} label={st.label} tone={st.tone} icon={st.icon} testId="bkl-detail-status" />
            </div>
            <p className="text-fs-12 text-kn-text-2">
              Barang Keluar Manual · {doc.warehouse_name || "—"} · {formatDate(doc.date)} · {doc.tujuan_label || doc.tujuan}
              {doc.recipient_name ? ` · ${doc.recipient_name}` : ""}
              {doc.vehicle || doc.driver ? ` · ${[doc.vehicle, doc.driver].filter(Boolean).join(" / ")}` : ""}
            </p>
            {doc.note && <p className="text-fs-12 text-kn-text-2">Keterangan: {doc.note}</p>}
          </div>
          <div className="flex flex-wrap items-start gap-2">
            {doc.status === "draft" && (
              <button type="button" className="secondary-button" disabled={sibuk} data-testid="bkl-edit" onClick={() => onEdit?.(doc)}>
                <Pencil size={14} aria-hidden="true" /> Ubah
              </button>
            )}
            {["draft", "posting"].includes(doc.status) && (
              <button type="button" className="primary-button" disabled={sibuk || takTersedia > 0} data-testid="bkl-post"
                title={takTersedia > 0 ? "Ada roll yang tidak tersedia" : undefined} onClick={posting}>
                <PackageCheck size={14} aria-hidden="true" /> {doc.status === "draft" ? "Posting — barang keluar" : "Posting lagi"}
              </button>
            )}
            {["draft", "posting"].includes(doc.status) && (
              <button type="button" className="secondary-button text-kn-danger-text" disabled={sibuk} data-testid="bkl-cancel"
                onClick={batalkan}>
                <XCircle size={14} aria-hidden="true" /> Batalkan
              </button>
            )}
            {doc.status === "posted" && (
              <button type="button" className="primary-button" data-testid="bkl-print-sj" disabled={!bolehCetakDok || sj.sibuk}
                title={bolehCetakDok ? "Surat jalan + daftar kemasan (templat Surat Jalan)" : "Anda belum berizin mencetak dokumen"}
                onClick={cetakSj}>
                <FileText size={14} aria-hidden="true" /> {sj.sibuk ? "Menyiapkan…" : "Cetak surat jalan"}
              </button>
            )}
          </div>
        </div>
        {takTersedia > 0 && (
          <p className="text-fs-12 font-semibold text-kn-danger-text" data-testid="bkl-post-blocked">
            {formatQty(takTersedia)} roll tidak tersedia — buka Ubah lalu hapus roll itu, atau lepas dulu dari dokumen pemegangnya.
          </p>
        )}
        {doc.status === "posted" && !bolehCetakDok && (
          <p className="text-fs-12 text-kn-text-2" data-testid="bkl-print-sj-note">Cetak surat jalan butuh izin cetak dokumen.</p>
        )}
        <ErrorNotice message={err} onDismiss={() => setErr("")} testId="bkl-detail-error" />
        <ErrorNotice message={sj.err} onDismiss={() => setSj({ sibuk: false, err: "" })} testId="bkl-print-sj-error" />
        <OkNotice message={ok} onDismiss={() => setOk("")} testId="bkl-detail-ok" />
        {doc.petunjuk_posting && (
          <p className="rounded-lg bg-kn-warning-soft px-3 py-2 text-fs-12 text-kn-warning-text" data-testid="bkl-detail-posting-hint">
            {doc.petunjuk_posting}{doc.posting_failed ? " Bila Posting lagi tetap ditolak, hubungi admin gudang." : ""}</p>
        )}
        {doc.peringatan_lot && (
          <p className="rounded-lg bg-kn-warning-soft px-3 py-2 text-fs-12 text-kn-warning-text" data-testid="bkl-peringatan-lot">
            {doc.peringatan_lot}</p>
        )}
        {doc.error && doc.status !== "posted" && !doc.petunjuk_posting && (
          <p className="rounded-lg bg-kn-danger-soft px-3 py-2 text-fs-12 text-kn-danger-text" data-testid="bkl-detail-last-error">
            Posting terakhir gagal: {String(doc.error)}</p>
        )}
        <p className="text-fs-12 text-kn-text-2" data-testid="bkl-gate-note">{CATATAN_GATE}</p>

        {doc.status === "posted" && induk.length > 0 && (
          <Bagian title="Label sisa perlu dicetak ulang" testId="bkl-label-sisa"
            right={(
              <button type="button" className="secondary-button" data-testid="bkl-reprint-all"
                disabled={!bolehCetakLabel || !sisaInduk.length || adaSibuk}
                onClick={() => cetakUlangSemua(sisaInduk)}>
                <Printer size={14} aria-hidden="true" /> {semuaJalan ? "Mencetak ulang…" : `Cetak ulang semua (${formatQty(sisaInduk.length)})`}
              </button>
            )}>
            <p className="mb-2 text-fs-12 text-kn-text-2">
              Roll ini dipotong: panjang di labelnya sudah tidak sama dengan sisa di gudang. Cetak ulang membuat label RFID baru
              (chip baru, chip lama dimatikan) — cabut label lama, lalu tempel label baru. Printer label RFID harus siap.{!bolehCetakLabel ? " Anda belum berizin mencetak label." : ""}
            </p>
            {bolehCetakLabel && sisaInduk.length > 0 && <PrinterSisa warehouseId={doc.warehouse_id} onPilih={setPrinterId} disabled={adaSibuk} />}
            <ul className="divide-y divide-kn-divider rounded-md border border-kn-divider">
              {induk.map((rid) => {
                const ln = lineById[rid] || {};
                const s = label[rid] || {};
                const h = riwayat[rid] || null;
                const d = h?.data || null;
                return (
                  <li key={rid} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2" data-testid={`bkl-label-sisa-${rid}`}>
                    <span className="min-w-[180px] flex-1">
                      <span className="font-mono font-semibold">{ln.roll_no || "Roll induk"}</span>
                      <span className="block text-fs-12 text-kn-text-2">
                        {ln.product_name || ln.sku || ""}{ln.length_remaining !== undefined ? ` · sisa ${formatQty(ln.length_remaining)} ${ln.unit || ""}` : ""}
                      </span>
                      <span className="block text-fs-12 text-kn-text-2" data-testid={`bkl-label-sisa-${rid}-state`}>
                        {!h ? "Memeriksa label…"
                          : h.err ? h.err
                            : !Number(d.prints_count) ? "Belum ada label tercetak untuk roll ini."
                              : d.label_outdated
                                ? `Label tercetak ${formatQty(d.last_printed_qty)} · sisa sekarang ${formatQty(d.current_qty)} ${d.unit || ln.unit || ""}`
                                : ""}
                      </span>
                    </span>
                    {d && Number(d.prints_count) > 0 && !d.label_outdated && !s.job && (
                      <StatusBadge tone="success" icon="check" label="Label sudah sesuai sisa" />
                    )}
                    {s.job && <StatusBadge tone="info" icon="clock" label={`Job ${s.job} dibuat — menunggu printer`} />}
                    {s.err && <span className="text-fs-12 font-semibold text-kn-danger-text" role="alert">{s.err}</span>}
                    {perluCetak(rid) && (
                      <button type="button" className="secondary-button btn-sm" data-testid={`bkl-reprint-${rid}`}
                        disabled={!bolehCetakLabel || Boolean(s.sibuk) || semuaJalan} onClick={() => cetakUlang(rid)}>
                        <Printer size={13} aria-hidden="true" /> {s.sibuk ? "Membuat job…" : "Cetak ulang label"}
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
          </Bagian>
        )}

        {doc.status === "posted" ? (
          <Bagian title={`Roll keluar (${(doc.issued || []).length})`} testId="bkl-detail-issued">
            <div className="table-container overflow-x-auto">
              <table className="data-table w-full">
                <thead><tr><th>Roll</th><th className="text-right">Qty keluar</th><th>Status</th><th>Asal</th></tr></thead>
                <tbody>
                  {(doc.issued || []).map((x) => (
                    <tr key={x.roll_id} data-testid={`bkl-issued-${x.roll_id}`}>
                      <td className="font-mono font-semibold">{x.roll_no}</td>
                      <td className="text-right tabular-nums">{formatQty(x.qty)} {x.unit}</td>
                      <td><StatusBadge status={x.status_akhir} domain="roll" /></td>
                      <td>{x.child_of ? `potongan dari ${lineById[x.child_of]?.roll_no || "roll induk"}` : "roll utuh"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {doc.posted_at && (
              <p className="mt-2 text-fs-12 text-kn-text-2">
                Diposting {formatDateTime(doc.posted_at)}{doc.posted_by?.name ? ` oleh ${doc.posted_by.name}` : ""}.</p>
            )}
          </Bagian>
        ) : (
          <Bagian title={`Roll (${lines.length})`} testId="bkl-detail-lines">
            <div className="table-container overflow-x-auto">
              <table className="data-table w-full">
                <thead><tr><th>Roll</th><th>Barang</th><th>Rak</th><th className="text-right">Panjang</th>
                  <th className="text-right">Keluar</th><th>Ketersediaan</th></tr></thead>
                <tbody>
                  {lines.map((ln) => (
                    <tr key={ln.line_id || ln.roll_id} data-testid={`bkl-detail-line-${ln.roll_id}`}>
                      <td className="font-mono font-semibold">{ln.roll_no}</td>
                      <td>{ln.sku || "—"}<span className="block text-fs-12 text-kn-text-2">{ln.product_name}{ln.lot ? ` · ${ln.lot}` : ""}</span></td>
                      <td>{ln.bin_code || "—"}</td>
                      <td className="text-right tabular-nums">{formatQty(ln.length_remaining)} {ln.unit}</td>
                      <td className="text-right tabular-nums">
                        {sebagian(ln) ? `${formatQty(ln.qty)} ${ln.unit} (sebagian)` : "utuh"}</td>
                      <td>{ln.tersedia === false
                        ? <span className="text-fs-12 font-semibold text-kn-danger-text">{ln.alasan_tidak_tersedia || "Tidak tersedia."}</span>
                        : <StatusBadge tone="success" icon="check" label="Tersedia" />}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Bagian>
        )}
      </div>
    </DetailModal>
  );
}
