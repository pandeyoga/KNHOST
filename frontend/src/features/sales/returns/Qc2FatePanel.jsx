/** RQC-T13 — panel "Nasib barang" di detail retur qc2 (spec §5.4, §5.5(5)(7), §10.2): per roll lokasi/pemegang, hasil QC
 *  SPK, usulan, status nasib; "Terapkan nasib" (`sales_return.treat_cutloss`, konfirmasi menyebut nasib & roll) dan "Tandai
 *  hilang" (`sales_return.post`, alasan ≥ 5 huruf; hanya roll yang nilai perjalanannya masih terbuka = uang pelanggan sudah
 *  diproses, roll belum tiba di gudang). Data = `GET /sales-returns/{id}/qc2/fates`; nasib "hilang" tidak ada di daftar itu,
 *  jadi syarat transit `open` dibaca dari status retur (uang selesai) + lokasi roll (`location.stage`), server tetap
 *  menjawab 409 `HILANG_BELUM_BISA` bila keliru. Tanpa isi untuk retur lama. */
import { useCallback, useEffect, useRef, useState } from "react";
import { PackageSearch } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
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
  // RQC-FIX T4 — pindai diterima tercatat tetapi stok karantina retur gagal dibuat
  PENERIMAAN_STOK_GAGAL: "Tercatat diterima tetapi belum masuk stok karantina — pindai terima ulang roll ini di gudang yang sama.",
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
  if (it.fate_status) return "Belum tuntas — tekan Terapkan nasib lagi untuk meneruskan";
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
    if (!(await askConfirm({ title: `Terapkan nasib "${nasib}" untuk roll ${it.roll_no}?`, confirmLabel: "Terapkan nasib",
      description: "Stok, nilai persediaan, dan draf klaim pemasok mengikuti nasib ini. Tidak mengubah uang pelanggan." }))) return "";
    await intent.send({ kind: "fate", roll: it.roll_id }, (k) => moneyPost(`${API}/sales-returns/${ret.id}/qc2/rolls/${it.roll_id}/fate`, {}, k));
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
  const bisaHilang = (it) => canPost && MONEY_SETTLED.includes(ret.status) && !it.fate_status && !SUDAH_DI_GUDANG.includes(it.location?.stage);

  return (
    <div className="section-notes" data-testid="qc2-fate-panel">
      <p className="mb-2 flex items-center gap-1.5 font-semibold"><PackageSearch size={14} /> Nasib barang</p>
      {err && <p className="mb-2 text-fs-12 text-kn-danger-text" role="alert" data-testid="qc2-fate-panel-error">{err}</p>}
      {note && <p className="mb-2 text-fs-12 text-kn-success-text" data-testid="qc2-fate-panel-note">{note}</p>}
      {items && items.length === 0 && <p className="text-fs-12 text-muted" data-testid="qc2-fate-empty">Tidak ada roll yang ditunggu.</p>}
      {items && items.length > 0 && (
        <div className="table-wrap">
          <table className="data-table" data-testid="qc2-fate-table">
            <thead><tr><th>Roll</th><th>Lokasi</th><th>Hasil QC</th><th>Usulan</th><th>Status nasib</th><th /></tr></thead>
            <tbody>
              {items.map((it) => {
                const done = it.fate_status === "done";
                return (
                  <tr key={it.roll_id} data-testid={`qc2-fate-row-${it.roll_no}`}>
                    <td className="font-mono font-semibold">{it.roll_no}</td>
                    <td>{rollLocationText(it.location, [], ret, it.roll_id)}</td>
                    <td>{it.qc ? `Grade ${it.qc.grade_after}${it.qc.actual_qty != null ? ` · ${it.qc.actual_qty} yd` : ""}` : "—"}</td>
                    <td>{it.proposal ? `${FATE_LABEL[it.proposal.fate] || it.proposal.fate} · ${CAUSE_LABEL[it.proposal.cause] || it.proposal.cause}` : "—"}</td>
                    <td data-testid={`qc2-fate-status-${it.roll_no}`}>{statusText(it, ret)}</td>
                    <td className="space-x-2 text-right">
                      {canTreat && !done && !it.blocked && (
                        <button type="button" className="primary-button !py-1" disabled={!!busy} data-testid={`qc2-fate-apply-${it.roll_no}`} onClick={() => terapkan(it)}>Terapkan nasib</button>)}
                      {bisaHilang(it) && (
                        <button type="button" className="secondary-button !py-1" disabled={!!busy} data-testid={`qc2-fate-lost-${it.roll_no}`} onClick={() => hilang(it)}>Tandai hilang</button>)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
