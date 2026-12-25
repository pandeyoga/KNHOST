/**
 * ADAPTASI P1c — rincian Barang Masuk Manual di `DetailPopup` (spec §6.2; pola UI §1.6).
 *
 * Draf: Ubah · **Posting, stok masuk** (`askConfirm` menyebut total roll/qty & gudang; `POST …/post` ber-
 * `Idempotency-Key`, klik ganda/kirim ulang ditolak server 409) · Batalkan (`askReason`). Posting tertinggal/terhenti
 * (`status=posting`): `petunjuk_posting` server + "Posting lagi" (server memutuskan boleh diambil alih atau 409).
 * Sesudah posting layar langsung menawarkan **"Cetak N label RFID"** (`PrintRfidButton`, sumber `manual_receipt:<id>`,
 * urutan dokumen) + daftar roll yang lahir. Galat aksi tampil di pop-up ini (`apiErrorText`), lalu rincian dimuat ulang.
 */
import { useCallback, useEffect, useState } from "react";
import { Pencil, PackageCheck, XCircle } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import EmptyState from "../../../components/EmptyState";
import ErrorNotice from "../../../components/ErrorNotice";
import { Bagian } from "../../../components/Kotak";
import OkNotice from "../../../components/OkNotice";
import ResponsiveTable from "../../../components/ResponsiveTable";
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
      title: `Posting ${doc.number}?`, confirmLabel: "Posting, stok masuk", testId: "bmm-post-confirm",
      message: `${formatQty(n)} roll, ${panjangDokumen(doc)} masuk ke ${doc.warehouse_name || "gudang ini"}. Stok langsung `
        + "bertambah tanpa jurnal (mode adaptasi). Sesudah diposting dokumen tidak bisa dibatalkan; salah ketik "
        + "dikoreksi lewat Ubah data roll atau Barang Keluar Manual.",
    });
    if (!setuju) return;
    setSibuk(true); setErr(""); setOk("");
    try {
      const r = await intent.send({ id, aksi: "post" }, (k) => axios.post(`${URL_BMM}/${id}/post`, {}, denganKunci(k)));
      setDoc(r.data);
      setOk(`${r.data.number} diposting, ${formatQty(r.data.total_rolls)} roll masuk stok.`);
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
      <DetailPopup open onClose={onClose} title={label} testId="bmm-detail" maxWidth="max-w-4xl">
        {muatErr ? <ErrorNotice message={apiErrorText(muatErr, "Rincian Barang Masuk Manual gagal dimuat.")} onRetry={muat}
          testId="bmm-detail-load-error" />
          : <EmptyState kind="loading" what="rincian" testId="bmm-detail-loading" />}
      </DetailPopup>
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
    <DetailPopup open onClose={onClose} testId="bmm-detail" maxWidth="max-w-4xl"
      title={<span data-testid="bmm-detail-number">{doc.number}</span>}
      subtitle={`Barang masuk manual, ${[doc.warehouse_name, `datang ${formatDate(doc.date)}`, doc.supplier_name && `dari ${doc.supplier_name}`,
        doc.supplier_dn_number && `surat jalan ${doc.supplier_dn_number}`].filter(Boolean).join(", ")}`}
      badges={<StatusBadge status={doc.status} label={st.label} tone={st.tone} icon={st.icon} testId="bmm-detail-status" />}
      footer={["draft", "posting"].includes(doc.status) && (
        <>
          <Button jenis="bahaya" icon={XCircle} testId="bmm-cancel" disabled={sibuk} onClick={batalkan}>Batalkan</Button>
          {doc.status === "draft" && <Button icon={Pencil} testId="bmm-edit" disabled={sibuk} onClick={() => onEdit?.(doc)}>Ubah</Button>}
          <Button jenis="utama" icon={PackageCheck} testId="bmm-post" disabled={sibuk} onClick={posting}>
            {doc.status === "draft" ? "Posting, stok masuk" : "Posting lagi"}</Button>
        </>
      )}>
      <div className="grid gap-4">
        <ErrorNotice message={err} onDismiss={() => setErr("")} testId="bmm-detail-error" />
        <OkNotice message={ok} onDismiss={() => setOk("")} testId="bmm-detail-ok" />
        {doc.petunjuk_posting && (
          <p className="text-fs-13 text-kn-warning-text" data-testid="bmm-detail-posting-hint">
            {doc.petunjuk_posting}</p>
        )}
        {doc.error && doc.status !== "posted" && !doc.petunjuk_posting && (
          <p className="text-fs-13 text-kn-danger-text" data-testid="bmm-detail-last-error">
            Posting terakhir gagal: {String(doc.error)}</p>
        )}
        {doc.status === "posted" && (
          <Bagian garis judul="Label RFID" testId="bmm-posted">
            <p className="mb-2 text-fs-13 text-kn-text" data-testid="bmm-posted-note">
              Stok sudah masuk: {formatQty(doc.total_rolls)} roll, {panjangDokumen(doc)}
              {doc.posted_at ? ` (${formatDateTime(doc.posted_at)}${doc.posted_by?.name ? `, ${doc.posted_by.name}` : ""})` : ""}.
              {" "}{nLabel > 0 ? "Cetak labelnya lalu tempel di roll." : "Semua roll yang masih di gudang sudah ber-tag RFID."}
            </p>
            {bolehCetak ? (
              <PrintRfidButton source={`manual_receipt:${doc.id}`} className="primary-button" onCreated={muat} label={labelTombol} />
            ) : (
              <>
                <Button jenis="utama" disabled testId="print-rfid-disabled" title="Butuh izin pindai gudang">{labelTombol}</Button>
                <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="print-rfid-disabled-reason">
                  Cetak label RFID butuh izin pindai gudang. Minta petugas gudang yang berizin mencetaknya dari dokumen ini.</p>
              </>
            )}
            <span className="ml-2"><CetakUlangButton source={`manual_receipt:${doc.id}`} testId="bmm-cetak-ulang" className="secondary-button" onDone={muat} /></span>
          </Bagian>
        )}
        <Bagian garis judul={`Barang (${(doc.lines || []).length})`} testId="bmm-detail-lines">
          <ResponsiveTable testId="bmm-detail-lines-table" rows={doc.lines || []} rowKey="line_id" rowTestId={(ln) => `bmm-detail-line-${ln.line_id}`} what="barang"
            columns={[
              { key: "sku", header: "Kode", mobile: "subtitle" },
              { key: "product_name", header: "Barang", mobile: "title", lebar: 240 },
              { key: "lot", header: "Lot" },
              { key: "grade", header: "Grade" },
              { key: "bin_code", header: "Rak" },
              { key: "total_rolls", header: "Roll", align: "right", render: (ln) => formatQty(ln.total_rolls ?? (ln.lengths || []).length) },
              { key: "lengths", header: "Panjang per roll", wrap: true, mobileWrap: true, render: (ln) => (
                <span className="tabular-nums">{(ln.lengths || []).map((x) => formatQty(x)).join("; ")} {ln.unit}</span>) },
              lihatHpp && { key: "unit_cost", header: "HPP", align: "right", mobile: "amount",
                render: (ln) => (ln.unit_cost ? `${formatCurrency(ln.unit_cost)}/${ln.unit}` : "HPP master") },
            ]} />
          {doc.note && <p className="mt-2 text-fs-12 text-kn-text-2">Catatan: {doc.note}</p>}
        </Bagian>
        {doc.status === "posted" && (
          <Bagian garis judul={`Roll yang lahir (${rolls.length})`} testId="bmm-detail-rolls">
            <ResponsiveTable testId="bmm-detail-rolls-table" rows={rolls} rowTestId={(r) => `bmm-detail-roll-${r.id}`} what="roll"
              columns={[
                { key: "roll_no", header: "Roll", mobile: "title", render: (r) => <b>{r.roll_no}</b> },
                { key: "lot", header: "Lot", mobile: "subtitle", render: (r) => r.dye_lot || r.lot },
                { key: "length_remaining", header: "Panjang", align: "right", mobile: "amount", render: (r) => `${formatQty(r.length_remaining)} ${r.unit}` },
                { key: "bin_code", header: "Rak" },
                { key: "label", header: "Label RFID", mobile: "badge", render: (r) => <span data-testid={`bmm-detail-roll-label-${r.id}`}><LabelRoll roll={r} /></span> },
              ]} />
          </Bagian>
        )}
      </div>
    </DetailPopup>
  );
}
