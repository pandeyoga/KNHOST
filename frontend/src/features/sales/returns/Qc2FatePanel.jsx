/** RQC-T13 — panel "Nasib barang" di detail retur qc2 (spec §5.4, §5.5(5)(7), §10.2): per roll lokasi/pemegang, hasil QC
 *  SPK, usulan, status nasib; "Terapkan nasib" (`sales_return.treat_cutloss`, konfirmasi menyebut nasib & roll) dan "Tandai
 *  hilang" (`sales_return.post`, alasan ≥ 5 huruf; hanya roll yang nilai perjalanannya masih terbuka = uang pelanggan sudah
 *  diproses, roll belum tiba di gudang). Data = `GET /sales-returns/{id}/qc2/fates`; nasib "hilang" tidak ada di daftar itu,
 *  jadi syarat transit `open` dibaca dari status retur (uang selesai) + lokasi roll (`location.stage`), server tetap
 *  menjawab 409 `HILANG_BELUM_BISA` bila keliru. "Batalkan hilang" (P2-C, izin sama) untuk roll yang ternyata ketemu. Tanpa isi untuk
 *  retur lama. */
import { useCallback, useEffect, useRef, useState } from "react";
import { PackageSearch } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import { Kotak } from "../../../components/Kotak";
import OkNotice from "../../../components/OkNotice";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { formatQty } from "../../../utils/formatters";
import { can } from "../../../config/roles";
import useIntentKey from "../../../hooks/useIntentKey";
import { moneyPost } from "../../../utils/moneyRequest";
import { apiErrorText } from "../../../utils/apiError";
import { askConfirm, askReason } from "../../../services/confirmService";
import { CAUSE_LABEL, FATE_LABEL, MONEY_SETTLED, isQc2, rollLocationText } from "./qc2Labels";

const TAHAN = {
  UANG_PELANGGAN_BELUM_DIPROSES: "Menunggu Finance memproses uang pelanggan untuk roll ini.",
  HASIL_QC_BELUM_ADA: "Belum diperiksa di SPK QC retur.",
  NASIB_SUDAH_DITERAPKAN: "Sudah diterapkan.",
  NILAI_BELUM_MASUK: "Nilainya belum masuk persediaan: tekan Lanjutkan di Posting Gagal.",
  // RQC-FIX T4 — pindai diterima tercatat tetapi stok karantina retur gagal dibuat
  PENERIMAAN_STOK_GAGAL: "Tercatat diterima tetapi belum masuk stok karantina: pindai terima ulang roll ini di gudang yang sama.",
};
/** Teks status nasib satu roll. `UANG_PELANGGAN_BELUM_DIPROSES` dari server berarti "belum ada roll karantina bernilai";
 *  sesudah uang pelanggan selesai artinya roll BELUM TIBA (atau hilang), bukan menunggu Finance. Nasib `failed`/`pending`
 *  bisa dilanjutkan dengan menekan Terapkan nasib lagi. */
function statusText(it, ret) {
  if (it.fate_status === "done") return `Diterapkan: ${FATE_LABEL[it.fate?.fate] || it.fate?.fate || ""}`;
  if (["rejected", "cancelled"].includes(ret?.status) && !it.fate_status) {   // G4-B — barang pelanggan, tidak pernah masuk stok kita
    const di = it.location?.stage || "at_customer";
    return di === "at_customer" ? "Tetap di pelanggan" : di === "returned_to_customer" ? "Sudah kembali ke pelanggan" : "Harus dikembalikan ke pelanggan";
  }
  if (it.fate_status) return "Belum tuntas, tekan Terapkan nasib lagi untuk meneruskan";
  if (it.blocked === "UANG_PELANGGAN_BELUM_DIPROSES" && MONEY_SETTLED.includes(ret?.status)) {
    return it.location?.stage === "lost" ? "Hilang di perjalanan" : "Belum tiba di gudang KN";
  }
  return TAHAN[it.blocked] || "Siap diterapkan";
}
const SUDAH_DI_GUDANG = ["received", "arrived", "lost", "returned_to_customer"];

export default function Qc2FatePanel({ ret, currentUser, onChanged }) {
  const perms = currentUser?.permissions;
  const canTreat = can(perms, "sales_return", "treat_cutloss");
  const canPost = can(perms, "sales_return", "post");
  const [items, setItems] = useState(null);
  const [err, setErr] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState("");
  const lock = useRef(false);
  const intent = useIntentKey("nasib");
  const active = isQc2(ret) && !!ret?.id;

  const load = useCallback(() => axios.get(`${API}/sales-returns/${ret.id}/qc2/fates`)
    .then((r) => { setItems(r.data?.items || []); setErr(""); }).catch((e) => setErr(apiErrorText(e))), [ret?.id]);
  useEffect(() => { if (active) load(); }, [active, load, ret?.goods_stage, ret?.status]);
  if (!active) return null;

  async function aksi(key, fn) {
    if (lock.current) return;
    lock.current = true; setBusy(key); setErr(""); setNote("");
    try { const msg = await fn(); if (msg) setNote(msg); await load(); onChanged?.(); }
    catch (e) { setErr(apiErrorText(e)); } finally { lock.current = false; setBusy(""); }
  }
  const terapkan = (it) => aksi(`fate-${it.roll_id}`, async () => {
    const nasib = FATE_LABEL[it.proposal?.fate] || "sesuai usulan QC";
    const tanya = { title: `Terapkan nasib "${nasib}" untuk roll ${it.roll_no}?`, confirmLabel: "Terapkan nasib",
      description: "Stok, nilai persediaan, dan draf klaim pemasok mengikuti nasib ini. Tidak mengubah uang pelanggan." };
    let isi = {};
    if (it.proposal?.fate === "buang") {   // PP-06 — membuang barang: alasan dan foto di semua layar
      const alasan = await askReason({ ...tanya, danger: true, reasonLabel: "Kenapa dibuang?" });
      if (!alasan) return "";
      isi = { alasan };
    } else if (!(await askConfirm(tanya))) return "";
    await intent.send({ kind: "fate", roll: it.roll_id, ...isi }, (k) => moneyPost(`${API}/sales-returns/${ret.id}/qc2/rolls/${it.roll_id}/fate`, isi, k));
    return `Nasib roll ${it.roll_no} diterapkan.`;
  });
  const hilang = async (it) => {
    const alasan = await askReason({ title: `Tandai roll ${it.roll_no} hilang di perjalanan?`, danger: true, reasonLabel: "Alasan (wajib)",
      reasonMinLength: 5, confirmLabel: "Tandai hilang",
      description: "Nilai dalam perjalanan roll ini dihapus ke beban sekali; SPK tidak lagi menunggu roll ini." });
    if (alasan === null) return;
    aksi(`lost-${it.roll_id}`, async () => {
      await intent.send({ kind: "lost", roll: it.roll_id, alasan }, (k) => moneyPost(`${API}/sales-returns/${ret.id}/qc2/rolls/${it.roll_id}/lost`, { reason: alasan }, k));
      return `Roll ${it.roll_no} ditandai hilang.`;
    });
  };
  /** P2-C — roll yang ditandai hilang ternyata ada: penghapusan nilainya dibalik, lalu dipindai terima seperti biasa. */
  const ketemu = async (it) => {
    const alasan = await askReason({ title: `Batalkan hilang roll ${it.roll_no}?`, reasonLabel: "Alasan (wajib)", reasonMinLength: 5,
      confirmLabel: "Batalkan hilang", description: "Penghapusan nilai roll ini dibalik. Sesudahnya pindai terima rollnya di gudang." });
    if (alasan === null) return;
    aksi(`found-${it.roll_id}`, async () => {
      await intent.send({ kind: "found", roll: it.roll_id, alasan }, (k) => moneyPost(`${API}/sales-returns/${ret.id}/qc2/rolls/${it.roll_id}/found`, { reason: alasan }, k));
      return `Roll ${it.roll_no} tidak lagi hilang. Pindai terima di gudang.`;
    });
  };
  // Roll yang sudah tercatat hilang lalu uangnya diproses ulang (`transit` terbuka lagi) masih harus ditandai hilang sekali lagi.
  const bisaHilang = (it) => canPost && MONEY_SETTLED.includes(ret.status) && !it.fate_status
    && (!SUDAH_DI_GUDANG.includes(it.location?.stage) || (it.location?.stage === "lost" && it.transit === "open"));
  const bisaKetemu = (it) => canPost && it.location?.stage === "lost" && !["rejected", "cancelled"].includes(ret.status);

  const bisaTerap = (it) => canTreat && it.fate_status !== "done" && !it.blocked;
  const KOLOM = [
    { key: "roll", header: "Roll", mobile: "title", render: (it) => <b>{it.roll_no}</b> },
    { key: "lokasi", header: "Lokasi", render: (it) => rollLocationText(it.location, [], ret, it.roll_id) },
    { key: "qc", header: "Hasil QC", render: (it) => (it.qc ? `Grade ${it.qc.grade_after}${it.qc.actual_qty != null ? `, ${formatQty(it.qc.actual_qty)} yard` : ""}` : "—") },
    { key: "usulan", header: "Usulan", wrap: true, render: (it) => (it.proposal ? `${FATE_LABEL[it.proposal.fate] || it.proposal.fate}, sebab ${String(CAUSE_LABEL[it.proposal.cause] || it.proposal.cause).toLowerCase()}` : "—") },
    { key: "status", header: "Status", wrap: true, mobileWrap: true, render: (it) => <span data-testid={`qc2-fate-status-${it.roll_no}`}>{statusText(it, ret)}</span> },
  ];
  const adaAksi = (items || []).some((it) => bisaTerap(it) || bisaHilang(it) || bisaKetemu(it));
  return (
    <Kotak testId="qc2-fate-panel" ikon={PackageSearch} judul="Nasib barang" kelasIsi="space-y-2">
      <ErrorNotice message={err} testId="qc2-fate-panel-error" />
      <OkNotice message={note} testId="qc2-fate-panel-note" />
      {items && items.length === 0 && <p className="text-fs-13 text-kn-text-2" data-testid="qc2-fate-empty">Tidak ada roll yang ditunggu.</p>}
      {items && items.length > 0 && (
        <ResponsiveTable testId="qc2-fate-table" columns={KOLOM} rows={items} rowKey="roll_id" rowTestId={(it) => `qc2-fate-row-${it.roll_no}`} what="roll"
          actions={adaAksi ? (it) => (
            <span className="inline-flex flex-wrap justify-end gap-2">
              {bisaHilang(it) && <Button kecil disabled={!!busy} testId={`qc2-fate-lost-${it.roll_no}`} onClick={() => hilang(it)}>Tandai hilang</Button>}
              {bisaKetemu(it) && <Button kecil disabled={!!busy} testId={`qc2-fate-found-${it.roll_no}`} onClick={() => ketemu(it)}>Batalkan hilang</Button>}
              {bisaTerap(it) && <Button kecil disabled={!!busy} testId={`qc2-fate-apply-${it.roll_no}`} onClick={() => terapkan(it)}>Terapkan nasib</Button>}
            </span>
          ) : undefined} />
      )}
    </Kotak>
  );
}
