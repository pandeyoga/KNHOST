/**
 * ADAPTASI P1c — rincian Barang Masuk Manual di `DetailModal` (spec §6.2; pola UI §1.6).
 *
 * Draf: Ubah · **Posting — stok masuk** (`askConfirm` menyebut total roll/qty & gudang; `POST …/post` ber-
 * `Idempotency-Key`, klik ganda/kirim ulang ditolak server 409) · Batalkan (`askReason`). Posting tertinggal/terhenti
 * (`status=posting`): `petunjuk_posting` server + "Posting lagi" (server memutuskan boleh diambil alih atau 409).
 * Sesudah posting layar langsung menawarkan **"Cetak N label RFID"** (`PrintRfidButton`, sumber `manual_receipt:<id>`,
 * urutan dokumen) + daftar roll yang lahir. Galat aksi tampil di pop-up ini (`apiErrorText`), lalu rincian dimuat ulang.
 */
import { useCallback, useEffect, useState } from "react";
import { Pencil, PackageCheck, XCircle } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import DetailModal from "../../../components/DetailModal";
import ErrorNotice from "../../../components/ErrorNotice";
import OkNotice from "../../../components/OkNotice";
import StatusBadge from "../../../components/StatusBadge";
import { can, canCurrent } from "../../../config/roles";
import useIntentKey from "../../../hooks/useIntentKey";
import { askConfirm, askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { formatCurrency, formatDate, formatDateTime, formatQty } from "../../../utils/formatters";
import { PrintRfidButton } from "../../rfid/PrintRfidDialog";
import { CetakUlangButton } from "../../rfid/CetakUlangDialog";   // G1-B — centang roll lalu cetak ulang
import { denganKunci, perluLabelRfid, ringkasPanjang, statusDokumen, teksGalat } from "./manualShared";

const URL_BMM = `${API}/inventory/manual-receipts`;

/** Panjang semua baris dalam satuan input (yang diketik staf), mis. "157,5 yard". */
const panjangDokumen = (doc) => ringkasPanjang((doc?.lines || [])
  .flatMap((ln) => (ln.lengths || []).map((qty) => ({ qty, unit: ln.unit }))));

export function Bagian({ title, right, testId, children }) {
  return (
    <section className="rounded-lg border border-kn-divider p-3" data-testid={testId}>
      {(title || right) && (
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h4 className="text-fs-13 font-bold text-kn-text">{title}</h4>
          {right}
        </div>
      )}
      {children}
    </section>
  );
}

/** Uji pakai T3 — keadaan label RFID dari server (`label_state`, keputusan cetak yang sama dengan rencana cetak): tag
 *  yang baru dibuat job cetak BUKAN "sudah ada tag" sampai labelnya tercetak. Server lama tanpa `label_state` →
 *  ada-tidaknya tag. */
function LabelRoll({ roll: r }) {
  const st = r.label_state || (r.rfid_tag_id ? "tagged" : "none");
  if (st === "queued") return <StatusBadge tone="info" icon="clock" label={`Label menunggu cetak${r.label_job ? ` (${r.label_job})` : ""}`} />;
  if (st === "unprinted") return <StatusBadge tone="warning" icon="alert" label="Tag ada, label belum tercetak" />;
  if (st === "tagged") return <StatusBadge tone="success" icon="check" label="Sudah ada tag" />;
  return <StatusBadge tone="warning" icon="clock" label="Belum dicetak" />;
}

export default function ManualReceiptDetail({ id, user, onClose, onEdit, onChanged }) {
  const lihatHpp = can(user?.permissions, "costing", "view");
  const [doc, setDoc] = useState(null);
  const [muatErr, setMuatErr] = useState(null);
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const intent = useIntentKey("bmm-post");

  const muat = useCallback(async () => {
    try {
      const r = await axios.get(`${URL_BMM}/${id}`);
      setDoc(r.data || null);
      setMuatErr(null);
    } catch (e) { setMuatErr(e); }
  }, [id]);
  useEffect(() => { muat(); }, [muat]);

  async function posting() {
    const n = Number(doc.total_rolls) || 0;
    const setuju = await askConfirm({
      title: `Posting ${doc.number}?`, confirmLabel: "Posting — stok masuk", testId: "bmm-post-confirm",
      message: `${formatQty(n)} roll · ${panjangDokumen(doc)} masuk ke ${doc.warehouse_name || "gudang ini"}. Stok langsung `
        + "bertambah tanpa jurnal (mode adaptasi). Sesudah diposting dokumen tidak bisa dibatalkan — salah ketik "
        + "dikoreksi lewat Ubah data roll atau Barang Keluar Manual.",
    });
    if (!setuju) return;
    setSibuk(true); setErr(""); setOk("");
    try {
      const r = await intent.send({ id, aksi: "post" }, (k) => axios.post(`${URL_BMM}/${id}/post`, {}, denganKunci(k)));
      setDoc(r.data);
      setOk(`${r.data.number} diposting — ${formatQty(r.data.total_rolls)} roll masuk stok.`);
      onChanged?.();
    } catch (e) {
      setErr(teksGalat(e, "Posting Barang Masuk Manual belum berhasil."));
      await muat();
      onChanged?.();
    } finally { setSibuk(false); }
  }

  async function batalkan() {
    const alasan = await askReason({
      title: `Batalkan ${doc.number}?`, danger: true, confirmLabel: "Batalkan dokumen", testId: "bmm-cancel-reason",
      reasonLabel: "Alasan pembatalan",
      message: doc.status === "draft" ? "Draf ditandai batal; stok tidak berubah."
        : "Posting yang tertinggal diambil alih: roll yang sempat dibuat dan belum dipakai dihapus lagi.",
    });
    if (alasan === null || alasan === undefined) return;
    setSibuk(true); setErr(""); setOk("");
    try {
      const r = await axios.post(`${URL_BMM}/${id}/cancel`, { reason: alasan });
      setDoc(r.data);
      setOk(`${r.data.number} dibatalkan.`);
      onChanged?.();
    } catch (e) {
      setErr(teksGalat(e, "Pembatalan belum berhasil."));
      await muat();
    } finally { setSibuk(false); }
  }

  const label = `Barang Masuk Manual ${doc?.number || ""}`.trim();
  if (!doc) {
    return (
      <DetailModal open onClose={onClose} framed size="lg" label={label} testId="bmm-detail">
        {muatErr ? <ErrorNotice message={apiErrorText(muatErr, "Rincian Barang Masuk Manual gagal dimuat.")} onRetry={muat}
          testId="bmm-detail-load-error" />
          : <p className="text-fs-13 text-kn-text-2" role="status" data-testid="bmm-detail-loading">Memuat rincian…</p>}
      </DetailModal>
    );
  }
  const st = statusDokumen(doc);
  const rolls = doc.rolls || [];
  // tinjauan P1c 4 — hanya roll yang masih fisik di gudang, panjang > 0, belum ber-tag (aturan kandidat cetak server)
  const nLabel = rolls.length ? rolls.filter(perluLabelRfid).length : Number(doc.total_rolls) || 0;
  // tinjauan P1c 5 — `PrintRfidButton` hilang tanpa `wms.scan`; layar memberi tombol nonaktif beralasan (pola UI §1.6)
  const bolehCetak = canCurrent("wms", "scan");
  const labelTombol = nLabel > 0 ? `Cetak ${formatQty(nLabel)} label RFID` : "Cetak label RFID";
  return (
    <DetailModal open onClose={onClose} framed size="lg" label={label} testId="bmm-detail">
      <div className="grid gap-3">
        <div className="flex flex-wrap items-start justify-between gap-2 border-b border-kn-divider pb-2.5 pr-6">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-mono text-fs-16 font-bold text-kn-text" data-testid="bmm-detail-number">{doc.number}</h3>
              <StatusBadge status={doc.status} label={st.label} tone={st.tone} icon={st.icon} testId="bmm-detail-status" />
            </div>
            <p className="text-fs-12 text-kn-text-2">
              Barang Masuk Manual · {doc.warehouse_name || "—"} · datang {formatDate(doc.date)}
              {doc.supplier_name ? ` · dari ${doc.supplier_name}` : ""}{doc.supplier_dn_number ? ` · SJ ${doc.supplier_dn_number}` : ""}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {doc.status === "draft" && (
              <button type="button" className="secondary-button" disabled={sibuk} data-testid="bmm-edit" onClick={() => onEdit?.(doc)}>
                <Pencil size={14} aria-hidden="true" /> Ubah
              </button>
            )}
            {["draft", "posting"].includes(doc.status) && (
              <button type="button" className="primary-button" disabled={sibuk} data-testid="bmm-post" onClick={posting}>
                <PackageCheck size={14} aria-hidden="true" /> {doc.status === "draft" ? "Posting — stok masuk" : "Posting lagi"}
              </button>
            )}
            {["draft", "posting"].includes(doc.status) && (
              <button type="button" className="secondary-button text-kn-danger-text" disabled={sibuk} data-testid="bmm-cancel"
                onClick={batalkan}>
                <XCircle size={14} aria-hidden="true" /> Batalkan
              </button>
            )}
          </div>
        </div>
        <ErrorNotice message={err} onDismiss={() => setErr("")} testId="bmm-detail-error" />
        <OkNotice message={ok} onDismiss={() => setOk("")} testId="bmm-detail-ok" />
        {doc.petunjuk_posting && (
          <p className="rounded-lg bg-kn-warning-soft px-3 py-2 text-fs-12 text-kn-warning-text" data-testid="bmm-detail-posting-hint">
            {doc.petunjuk_posting}</p>
        )}
        {doc.error && doc.status !== "posted" && !doc.petunjuk_posting && (
          <p className="rounded-lg bg-kn-danger-soft px-3 py-2 text-fs-12 text-kn-danger-text" data-testid="bmm-detail-last-error">
            Posting terakhir gagal: {String(doc.error)}</p>
        )}
        {doc.status === "posted" && (
          <Bagian title="Label RFID" testId="bmm-posted">
            <p className="mb-2 text-fs-13 text-kn-text" data-testid="bmm-posted-note">
              Stok sudah masuk: {formatQty(doc.total_rolls)} roll · {panjangDokumen(doc)}
              {doc.posted_at ? ` (${formatDateTime(doc.posted_at)}${doc.posted_by?.name ? `, ${doc.posted_by.name}` : ""})` : ""}.
              {" "}{nLabel > 0 ? "Cetak labelnya lalu tempel di roll." : "Semua roll yang masih di gudang sudah ber-tag RFID."}
            </p>
            {bolehCetak ? (
              <PrintRfidButton source={`manual_receipt:${doc.id}`} className="primary-button" onCreated={muat} label={labelTombol} />
            ) : (
              <>
                <button type="button" className="primary-button" disabled data-testid="print-rfid-disabled"
                  title="Butuh izin pindai gudang">{labelTombol}</button>
                <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="print-rfid-disabled-reason">
                  Cetak label RFID butuh izin pindai gudang — minta petugas gudang yang berizin mencetaknya dari dokumen ini.</p>
              </>
            )}
            <span className="ml-2"><CetakUlangButton source={`manual_receipt:${doc.id}`} testId="bmm-cetak-ulang" className="secondary-button" onDone={muat} /></span>
          </Bagian>
        )}
        <Bagian title={`Barang (${(doc.lines || []).length})`} testId="bmm-detail-lines">
          <div className="table-container overflow-x-auto">
            <table className="data-table w-full">
              <thead><tr>
                <th>Produk</th><th>Lot · grade</th><th>Rak</th><th className="text-right">Roll</th><th>Panjang per roll</th>
                {lihatHpp && <th className="text-right">HPP</th>}
              </tr></thead>
              <tbody>
                {(doc.lines || []).map((ln) => (
                  <tr key={ln.line_id} data-testid={`bmm-detail-line-${ln.line_id}`}>
                    <td>{ln.sku || "—"}<span className="block text-fs-12 text-kn-text-2">{ln.product_name}</span></td>
                    <td>{ln.lot}{ln.grade ? ` · ${ln.grade}` : ""}</td>
                    <td>{ln.bin_code || "—"}</td>
                    <td className="text-right tabular-nums">{formatQty(ln.total_rolls ?? (ln.lengths || []).length)}</td>
                    <td className="tabular-nums">{(ln.lengths || []).map((x) => formatQty(x)).join(" · ")} {ln.unit}</td>
                    {lihatHpp && (
                      <td className="text-right tabular-nums">
                        {ln.unit_cost ? `${formatCurrency(ln.unit_cost)}/${ln.unit}` : "HPP master"}</td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {doc.note && <p className="mt-2 text-fs-12 text-kn-text-2">Catatan: {doc.note}</p>}
        </Bagian>
        {doc.status === "posted" && (
          <Bagian title={`Roll yang lahir (${rolls.length})`} testId="bmm-detail-rolls">
            <div className="table-container overflow-x-auto">
              <table className="data-table w-full">
                <thead><tr><th>Roll</th><th>Lot</th><th className="text-right">Panjang</th><th>Rak</th><th>Label RFID</th></tr></thead>
                <tbody>
                  {rolls.map((r) => (
                    <tr key={r.id} data-testid={`bmm-detail-roll-${r.id}`}>
                      <td className="font-mono font-semibold">{r.roll_no}</td>
                      <td>{r.dye_lot || r.lot || "—"}</td>
                      <td className="text-right tabular-nums">{formatQty(r.length_remaining)} {r.unit}</td>
                      <td>{r.bin_code || "—"}</td>
                      <td data-testid={`bmm-detail-roll-label-${r.id}`}><LabelRoll roll={r} /></td>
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
