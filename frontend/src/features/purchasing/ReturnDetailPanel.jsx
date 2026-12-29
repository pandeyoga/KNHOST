import { AskKnButton } from "../../components/AskKnButton";
import { useState, useEffect } from "react";
import { Send, CheckCircle2, XCircle, RotateCcw, Trash2, Truck, PackageCheck, Undo2 } from "lucide-react";
import QtyDual from "../../components/QtyDual";
import StatusBadge from "../../components/StatusBadge";
import { formatCurrency } from "../../utils/formatters";
import axios, { API } from "../../services/apiClient";
import DocumentActionsBar from "../documents/DocumentActionsBar";
import PosisiRetur from "../../components/PosisiRetur";
import ReturnTimeline from "../../components/ReturnTimeline";
import ReturnChainPanel from "../sales/ReturnChainPanel";
import KNSelect from "../../components/KNSelect";
import useGrades, { GradeLoadNote } from "../../hooks/useGrades";
import ReturnRollsPanel from "../sales/ReturnRollsPanel";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import { Bagian, DaftarNilai } from "./daftarBagian";
import FormModal from "../../components/FormModal";
import CashAccountField from "../../components/CashAccountField";   // PK-20 — rekening penerima refund pemasok
import ReturnBookValue from "./ReturnBookValue";
import IsiHargaRetur from "./IsiHargaRetur";
import { nilaiRetur } from "./hargaRetur";
import { useEntityScope } from "../../context/EntityScopeContext";
import { shipFacts } from "./shipToSupplier";
import { REASON_MIN_LENGTH } from "../../services/confirmService";   // 23 Okt — detail & keputusan PER ROLL (sama dgn retur jual)

// Status retur dan jalannya klaim ke pemasok: label tetap di sini, warna dari StatusBadge.
const STATUS_RETUR = {
  draft: ["neutral", "Draf"], pending_approval: ["warning", "Menunggu persetujuan"], approved: ["success", "Disetujui"],
  rejected: ["danger", "Ditolak"], cancelled: ["danger", "Dibatalkan"],
};
const STATUS_PEMASOK = {
  requested_supplier: ["warning", "Diajukan ke pemasok"], shipped_supplier: ["warning", "Dikirim ke pemasok"],
  accepted_supplier: ["success", "Diterima pemasok"], rejected_supplier: ["danger", "Ditolak pemasok"],
  goods_back: ["neutral", "Barang kembali ke gudang"],
};
const TETAP = "TETAP";

/** Grade tiap roll saat barang kembali: pilihannya dari Master Grade; bawaan = grade tidak diubah (SSOT-15). */
function GradeKembali({ roll, value, onChange, grades, testId }) {
  return (
    <KNSelect data-testid={testId} className="field !py-1 !w-[150px] shrink-0" value={value || TETAP} onValueChange={onChange}
      aria-label={`Grade roll ${roll.roll_no || roll.roll_id}`}
      options={[{ value: TETAP, label: roll.grade ? `Tetap ${roll.grade}` : "Grade tetap" },
        ...grades.filter((g) => g.code !== roll.grade).map((g) => ({ value: g.code, label: `Grade ${g.code}` }))]} />
  );
}

/** Alasan retur beli, dipakai juga form pembuatannya (`PurchaseReturns`). */
export const ALASAN_RETUR_BELI = [
  { value: "cacat", label: "Barang Cacat" },
  { value: "salah_kirim", label: "Salah Kirim" },
  { value: "kelebihan", label: "Kelebihan Kirim" },
  { value: "lain", label: "Lain-lain" },
];
const REASON_LABEL = Object.fromEntries(ALASAN_RETUR_BELI.map((r) => [r.value, r.label]));

/** Baris retur supplier → bentuk baris panel roll (sama dengan retur pelanggan). */
const toPanelItems = (ret) => (ret.items || []).map((it) => ({
  ...it, quantity_returned: it.quantity, unit_price_est: it.price, line_total_est: it.subtotal,
  roll_nos: Object.fromEntries((it.rolls || []).map((r) => [r.roll_id, r.roll_no || r.roll_id])),
  roll_qtys: it.roll_qtys || Object.fromEntries((it.rolls || []).map((r) => [r.roll_id, r.length_remaining])),
  reason: REASON_LABEL[it.reason] || it.reason,
}));

// G3-A — `currentUser` diteruskan ke bar dokumen retur (tombol cetak/WA menurut izin).
export default function ReturnDetailPanel({ ret, supName, canApprove, canDelete, canDecideRolls, onClose, onChanged,
  currentUser, bolehIsiHarga = false, bolehKirim = false, error = "", onDismissError,
  onSubmit, onApprove, onReject, onDelete,
  onShip, onSupplierAccept, onSupplierReject, onGoodsBack, onPartialGoodsBack, onReverse }) {
  const { lingkupGudang } = useEntityScope() || {};
  const [outcome, setOutcome] = useState("ap_credit");
  // 23 Okt — supplier menerima SEBAGIAN: roll yang ia tolak (+ alasan) tidak ikut Nota Debit.
  const [supRejected, setSupRejected] = useState({});   // roll_id -> alasan
  useEffect(() => { setSupRejected({}); }, [ret?.id]);
  const [rejectReason, setRejectReason] = useState("");
  const [regradeMap, setRegradeMap] = useState({});   // roll_id -> grade (kosong = tetap)
  const { grades, error: gradesError } = useGrades();
  const pilihGrade = (id) => (v) => setRegradeMap((m) => ({ ...m, [id]: v === TETAP ? "" : v }));
  const gradeDipilih = (rolls) => rolls.filter((r) => regradeMap[r.roll_id]).map((r) => ({ roll_id: r.roll_id, grade: regradeMap[r.roll_id] }));
  const [cashAccounts, setCashAccounts] = useState([]);
  const [refundAccount, setRefundAccount] = useState("");
  const [refundAccountId, setRefundAccountId] = useState("");   // PK-20
  // R5.4b — reversal/koreksi retur beli terfinalisasi
  const [showReverse, setShowReverse] = useState(false);
  const [reverseReason, setReverseReason] = useState("");
  const [reversing, setReversing] = useState(false);
  const [reverseErr, setReverseErr] = useState(null);
  async function doReverse() {
    if (reverseReason.trim().length < REASON_MIN_LENGTH) return;
    setReversing(true); setReverseErr(null);
    try {
      const res = await axios.post(`${API}/purchase-returns/${ret.id}/reverse`, { notes: reverseReason.trim() });
      setShowReverse(false); setReverseReason("");
      onReverse && onReverse(res.data);
    } catch (e) {
      setReverseErr(e.response?.data?.detail || "Gagal reversal");
    } finally { setReversing(false); }
  }
  // R5.3 — akun Kas/Bank untuk outcome refund (supplier kembalikan dana tunai)
  // AUDIT PERAN (2026-08-15): hanya diambil bila pemakainya memang boleh memakainya.
  // Pemilih akun refund hanya dirender untuk `canApprove`; sebelumnya panggilan ini
  // jalan untuk SEMUA peran yang membuka detail retur beli — peran Gudang (yang
  // sengaja tanpa `sales_return.view`) selalu menabrak 403 yang lalu ditelan `catch`.
  useEffect(() => {
    if (!canApprove) { setCashAccounts([]); return undefined; }
    let active = true;
    (async () => {
      try {
        const res = await axios.get(`${API}/gl/cash-accounts`);
        if (active) setCashAccounts(Array.isArray(res.data) ? res.data : []);
      } catch { if (active) setCashAccounts([]); }
    })();
    return () => { active = false; };
  }, [canApprove]);
  // PP-12 — ditolak sesudah ditekan: kotak jawabannya digulir ke atas kalimat galatnya, jadi tombol dan sebabnya terbaca bersama. Isi di atasnya
  // (linimasa, rantai retur) memuat ulang sesudah itu dan mendorongnya turun, jadi digulir lagi setiap tingginya berubah.
  useEffect(() => {
    const kotak = error ? document.querySelector('[data-testid="rma-actions"]') : null;
    if (!kotak) return undefined;
    const gulir = () => kotak.scrollIntoView?.({ block: "nearest" });
    gulir();
    if (typeof ResizeObserver === "undefined") return undefined;
    const amati = new ResizeObserver(gulir);
    amati.observe(kotak.parentElement);
    return () => amati.disconnect();
  }, [error, ret?.id]);
  if (!ret) return null;
  const [nada, label] = STATUS_RETUR[ret.status] || ["neutral", ret.status];
  const sup = ret.supplier_flow ? (STATUS_PEMASOK[ret.supplier_status] || ["neutral", ret.supplier_status || "—"]) : null;
  const ss = ret.supplier_status;
  const allRolls = (ret.items || []).flatMap((it) => (it.rolls || []).map((r) => ({ ...r, unit: it.unit })));
  const pendingBack = (ret.supplier_rejected_rolls || []).filter((r) => !r.goods_back_at);
  const supRejList = Object.entries(supRejected).map(([roll_id, reason]) => ({ roll_id, reason: (reason || "").trim() }));
  const supRejBad = supRejList.some((r) => r.reason.length < 5) || (allRolls.length > 0 && supRejList.length >= allRolls.length);
  // R5.4b — kelayakan reversal
  const isReversed = ret.reversed === true || ret.status === "cancelled";
  const isFinalized = ret.stock_adjusted && ret.supplier_status === "accepted_supplier";
  const belumDikirim = Boolean(ret.supplier_flow) && ret.status === "approved" && ss === "requested_supplier";   // P2-A
  const canReverse = canApprove && (isFinalized || belumDikirim) && !isReversed;

  // Rincian = DetailPopup; pop-up pembalikan = FormModal SAUDARA (bukan bersarang) supaya Esc menutup lapisan teratas saja.
  const kaki = ret.status === "draft" ? (
    <>
      {canDelete && onDelete && <Button jenis="bahaya" icon={Trash2} testId="return-detail-delete" onClick={() => onDelete(ret)}>Hapus</Button>}
      <Button jenis="utama" icon={Send} testId="return-detail-submit" onClick={() => onSubmit(ret)}>Ajukan persetujuan</Button>
    </>
  ) : ret.status === "pending_approval" && canApprove ? (
    <>
      <Button jenis="bahaya" icon={XCircle} testId="return-detail-reject" onClick={() => onReject(ret)}>Tolak</Button>
      {!ret.harga_belum_diisi && <Button jenis="utama" icon={CheckCircle2} testId="return-detail-approve" onClick={() => onApprove(ret)}>
        {ret.supplier_flow ? "Setujui, lanjut kirim ke pemasok" : "Setujui dan terbitkan nota"}</Button>}
    </>
  ) : canReverse ? (
    <Button jenis="bahaya" icon={RotateCcw} testId="pr-reverse-btn" onClick={() => { setReverseErr(null); setShowReverse(true); }}>Batalkan retur</Button>
  ) : null;
  return (
    <>
    <DetailPopup open onClose={onClose} error={error} onDismissError={onDismissError} testId="return-detail-panel" maxWidth="max-w-4xl"
      title={<span data-testid="return-detail-number">{ret.number || "Retur beli"}</span>}
      subtitle={[ret.supplier_name || supName?.(ret.supplier_id), ret.po_number ? `dari ${ret.po_number}` : "tanpa PO"].filter(Boolean).join(", ")}
      badges={<>
        <StatusBadge tone={nada} label={label} />
        {sup && <StatusBadge tone={sup[0]} label={sup[1]} testId="supplier-status-pill" />}
      </>}
      actions={<AskKnButton type="purchase_return" id={ret.id} label={ret.number} />} footer={kaki}>
      <div className="space-y-4">
      <PosisiRetur posisi={ret.posisi} />
      <DaftarNilai testId="return-detail-cells" isi={[
        ["Pemasok", ret.supplier_name || supName?.(ret.supplier_id)],
        ["Nilai retur", nilaiRetur(ret, lingkupGudang), "return-detail-value"],
        // PP-12 — nilai yang memotong hutang, dan yang dibandingkan saat disetujui atau diterima pemasoknya.
        !ret.harga_belum_diisi && Number(ret.ppn_amount) > 0 && ["Nilai dengan PPN", nilaiRetur(ret, lingkupGudang, ret.grand_total), "return-detail-grand"],
        ret.nilai_belum_ditagih > 0 && ["Belum ditagih, tidak ikut nota debit", formatCurrency(ret.nilai_belum_ditagih)],
        ["Nota debit", ret.debit_note_number],
        ["Alasan", REASON_LABEL[ret.reason] || ret.reason],
        ret.supplier_flow && ["Alur", `Lewat pemasok${ret.origin_type === "import" ? ", barang impor" : ""}`],
        ret.origin_sales_return_number && ["Asal retur jual", ret.origin_sales_return_number],
        ret.origin_interco_return_number && ["Asal retur antar-PT", ret.origin_interco_return_number],
        ret.notes && ["Catatan", ret.notes],
        ret.panjang_disesuaikan?.length > 0 && ["Panjang berubah", `${ret.panjang_disesuaikan.join(", ")}. Jumlah dan nilainya sudah mengikuti.`],
      ]} />
      <IsiHargaRetur ret={ret} bolehIsi={bolehIsiHarga} onSaved={onChanged} />
      {/* PK-27 (IV-06) — nilai buku roll yang keluar dari persediaan vs nilai nota debit (retur yang sudah disetujui). */}
      <ReturnBookValue ret={ret} />

      {/* G1-G — barangnya di mana: cara kirim, kurir, resi, tanggal (kosong bila belum dikirim). */}
      {shipFacts(ret).length > 0 && (
        <Bagian judul="Kiriman ke pemasok">
          <DaftarNilai testId="return-shipping" isi={shipFacts(ret).map((x) => [x.label, x.value, `return-shipping-${x.key}`])} />
        </Bagian>
      )}

      <DocumentActionsBar docType="purchase_return" sourceId={ret.id} entityId={ret.entity_id}
        number={ret.number} label="Nota Retur Beli" esignable={false} currentUser={currentUser} />

      {/* Items — 23 Okt: detail & keputusan PER ROLL (panel yang sama dengan retur pelanggan) */}
      <div>
        <ReturnRollsPanel ret={ret} items={toPanelItems(ret)} fullView title="Item & roll retur" testId="return-detail-items"
          estimatedValue={ret.total_amount}
          // UAT 24 Okt (audit UI tahap 2) — G4-27: keputusan per roll hanya bila retur memang punya roll
          // (dulu "Simpan keputusan roll (0)" tampil di draf tanpa roll).
          canDecide={["draft", "pending_approval"].includes(ret.status) && !!canDecideRolls && allRolls.length > 0}
          decideUrl={`${API}/purchase-returns/${ret.id}/roll-decisions`}
          attachmentHref={(a) => `${API}/purchase-returns/${ret.id}/attachments/${a.id}/download`}
          hint="Roll yang ditolak keluar dari retur (tetap stok KN). Roll tanpa keputusan ikut disetujui."
          // G4-27 — SATU dasar nilai berlabel (dulu label ini + catatan "Basis nilai retur = WAC…" berdampingan).
          valueLabel={`Nilai retur sebelum PPN = HPP rata-rata (WAC) per roll termasuk biaya masuk${ret.origin_type === "import" ? " (barang impor)" : ""}, bukan harga PO — angka resmi di Nota Debit`}
          onChanged={onChanged} />
      </div>

      {/* FASE E-9 (E9.6 · US29) — jejak rantai retur. Dipasang di SINI juga supaya
          dokumen ketiga dalam rantai bukan jalan buntu: dari retur beli pun
          pengguna melihat rantai yang sama (retur pelanggan → antar-PT → supplier). */}
      <ReturnChainPanel docId={ret.id} />

      {/* G4-B — satu linimasa retur (sama dengan retur pelanggan), dihitung server. */}
      <ReturnTimeline ret={ret} jenis="beli" posisi={false} />

      {/* R4 — Supplier RMA lifecycle actions */}
      {ret.supplier_flow && (canApprove || (bolehKirim && ss === "requested_supplier")) && ret.status === "approved" && !["accepted_supplier", "goods_back"].includes(ss) && (
        <Bagian garis judul={ss === "requested_supplier" ? "Barang siap dikirim ke pemasok" : "Jawaban pemasok"} testId="rma-actions">

          {ss === "requested_supplier" && (
            <Button jenis="utama" icon={Truck} testId="rma-ship-btn" onClick={() => onShip && onShip(ret)}>Kirim ke pemasok</Button>
          )}

          {ss === "shipped_supplier" && (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-fs-13">
                <span className="font-semibold">Penggantiannya:</span>
                <label className="inline-flex items-center gap-1.5 max-sm:min-h-touch"><input type="radio" name="rma-outcome" data-testid="rma-outcome-ap_credit" checked={outcome === "ap_credit"} onChange={() => setOutcome("ap_credit")} /> Potong hutang</label>
                <label className="inline-flex items-center gap-1.5 max-sm:min-h-touch"><input type="radio" name="rma-outcome" data-testid="rma-outcome-refund" checked={outcome === "refund"} onChange={() => setOutcome("refund")} /> Uang dikembalikan</label>
              </div>
              {outcome === "refund" && (
                <div data-testid="rma-refund-account-box">
                  <span className="field-label">Akun kas atau bank yang menerima uangnya</span>
                  <KNSelect data-testid="rma-refund-account" className="field w-full"
                    value={refundAccount} onValueChange={setRefundAccount}
                    aria-label="Akun kas/bank untuk pengembalian dana"
                    placeholder="Default — 1-1100 Kas Besar / Bank"
                    options={[
                      { value: "", label: "Default — 1-1100 Kas Besar / Bank" },
                      ...cashAccounts.map((a) => ({ value: a.code, label: `${a.code} — ${a.name}` })),
                    ]} />
                  <CashAccountField entityId={ret.entity_id} cashType={refundAccount === "1-1110" ? "kas_kecil" : "kas_besar"}
                    value={refundAccountId} onChange={setRefundAccountId} label="Rekening penerima"
                    testId="rma-refund-bank-account" className="mt-1.5" />
                  <p className="mt-1 text-fs-12 text-kn-text-2">Dicatat sebagai kas masuk (Dr Kas/Bank, Cr Persediaan). Hutang ke pemasok tidak berubah.</p>
                </div>
              )}
              {allRolls.length > 1 && (
                <div data-testid="rma-partial-box">
                  <p className="field-label">Pemasok menerima sebagian? Centang roll yang ditolak pemasok.</p>
                  {allRolls.map((r) => {
                    const on = r.roll_id in supRejected;
                    return (
                      <div key={r.roll_id} className="flex flex-wrap items-center gap-2 py-0.5 text-fs-13">
                        <label className="inline-flex items-center gap-1.5 max-sm:min-h-touch">
                          <input type="checkbox" checked={on} data-testid={`rma-partial-${r.roll_id}`}
                            onChange={() => setSupRejected((m) => { const n = { ...m }; if (on) delete n[r.roll_id]; else n[r.roll_id] = ""; return n; })} />
                          <span className="font-semibold">{r.roll_no || r.roll_id}</span>
                          <span className="text-kn-text-2">· <QtyDual measure={r.length_remaining} unit={r.unit} /></span>
                        </label>
                        {on && <input className="field flex-1" placeholder="Alasan pemasok menolak roll ini, minimal 5 huruf"
                          data-testid={`rma-partial-reason-${r.roll_id}`} value={supRejected[r.roll_id]}
                          onChange={(e) => setSupRejected((m) => ({ ...m, [r.roll_id]: e.target.value }))} />}
                      </div>
                    );
                  })}
                  {supRejList.length > 0 && allRolls.length > 0 && supRejList.length >= allRolls.length && (
                    <p className="mt-1 text-fs-12 text-kn-danger-text">Semua roll ditolak: pakai tombol "Pemasok menolak".</p>
                  )}
                </div>
              )}
              <div className="flex flex-wrap items-center gap-2">
                <input data-testid="rma-reject-reason" aria-label="Alasan pemasok menolak" value={rejectReason} onChange={(e) => setRejectReason(e.target.value)} placeholder="Alasan pemasok menolak (boleh kosong)" className="field min-w-[180px] flex-1" />
                <Button jenis="bahaya" icon={XCircle} testId="rma-reject-btn" onClick={() => onSupplierReject && onSupplierReject(ret, rejectReason)}>Pemasok menolak</Button>
                <Button jenis="utama" icon={PackageCheck} testId="rma-accept-btn" disabled={supRejBad}
                  onClick={() => onSupplierAccept && onSupplierAccept(ret, outcome, refundAccount, supRejList,
                    outcome === "refund" ? refundAccountId : "")}>
                  {supRejList.length ? `Pemasok menerima ${allRolls.length - supRejList.length} roll, terbitkan nota debit` : "Pemasok menerima, terbitkan nota debit"}
                </Button>
              </div>
            </div>
          )}

          {ss === "rejected_supplier" && (
            <div className="space-y-2" data-testid="goods-back-block">
              <p className="text-fs-13">Pemasok menolak. Kembalikan barang ke gudang dan pilih grade tiap roll.</p>
              {allRolls.map((r) => (
                <div key={r.roll_id} className="flex items-center justify-between gap-2 text-fs-13">
                  <span className="font-semibold">{r.roll_no || r.roll_id} <span className="text-kn-text-2">· <QtyDual measure={r.length_remaining} unit={r.unit} /></span></span>
                  <GradeKembali testId={`goods-back-grade-${r.roll_id}`} roll={r} grades={grades}
                    value={regradeMap[r.roll_id]} onChange={pilihGrade(r.roll_id)} />
                </div>
              ))}
              <GradeLoadNote error={gradesError} testId="goods-back-grade-error" />
              <Button jenis="utama" icon={Undo2} testId="rma-goods-back-btn"
                onClick={() => onGoodsBack && onGoodsBack(ret, gradeDipilih(allRolls))}>Barang kembali ke gudang</Button>
            </div>
          )}
        </Bagian>
      )}

      {/* 23 Okt — roll yang ditolak supplier pada penerimaan sebagian: menunggu kembali ke gudang KN */}
      {canApprove && pendingBack.length > 0 && (
        <Bagian garis judul={`${pendingBack.length} roll ditolak pemasok`} ket="catat saat barangnya kembali, lalu pilih grade" testId="partial-goods-back-block">
          <div className="space-y-2">
          {pendingBack.map((r) => (
            <div key={r.roll_id} className="flex items-center justify-between gap-2 text-fs-13">
              <span className="min-w-0"><span className="font-semibold">{r.roll_no || r.roll_id}</span>
                <span className="text-kn-text-2"> · <QtyDual measure={r.qty} unit={r.unit} /> · {r.reason}</span></span>
              <GradeKembali testId={`partial-back-grade-${r.roll_id}`} roll={r} grades={grades}
                value={regradeMap[r.roll_id]} onChange={pilihGrade(r.roll_id)} />
            </div>
          ))}
          <Button jenis="utama" icon={Undo2} testId="partial-goods-back-btn"
            onClick={() => onPartialGoodsBack && onPartialGoodsBack(ret, gradeDipilih(pendingBack))}>Roll tolakan sudah kembali</Button>
          </div>
        </Bagian>
      )}

      {/* R5.4b — pembatalan retur yang sudah selesai: keterangannya di sini, tombolnya di kaki jendela. */}
      {(canReverse || (isReversed && ret.reversed)) && (
        <Bagian garis testId="pr-reversal-box">
          {isReversed && ret.reversed ? (
            <p className="text-fs-13 text-kn-danger-text" data-testid="pr-reversed-chip">
              Retur ini sudah <b>dibatalkan</b>{ret.reversed_by ? ` oleh ${ret.reversed_by}` : ""}. {ret.debit_note_voided
                ? "Jurnal dibalik, barang kembali ke stok, nota debit batal." : "Barangnya belum dikirim, jadi rollnya kembali seperti semula."}
              {ret.reversal_reason ? ` Alasan: ${ret.reversal_reason}` : ""}</p>
          ) : (
            <p className="text-fs-13 text-kn-text-2">{belumDikirim ? "Rollnya sedang ditahan untuk retur ini. Membatalkannya sebelum dikirim melepas roll itu." : <>Retur sudah selesai: barang keluar, nota debit terbit, dan jurnalnya tercatat. Membatalkannya mengembalikan barang ke stok dan membalik jurnalnya.</>}</p>
          )}
        </Bagian>
      )}
      </div>
    </DetailPopup>

    {/* R5.4b — modal konfirmasi reversal retur beli (Fase 4 · R3: FormModal; alasan ≥ 5 huruf, K-14) */}
    <FormModal open={showReverse} onClose={() => { setShowReverse(false); setReverseReason(""); }} size="sm"
      icon={RotateCcw} testId="pr-reverse-modal" title={`Batalkan retur beli ${ret.number}?`}
      busy={reversing} error={reverseErr || ""}
      footer={({ tutup }) => (
        <>
          <Button testId="pr-reverse-cancel" disabled={reversing} onClick={tutup}>Batal</Button>
          <Button jenis="bahaya" icon={RotateCcw} testId="pr-reverse-submit" sibuk={reversing}
            disabled={reverseReason.trim().length < REASON_MIN_LENGTH} onClick={doReverse}>Batalkan retur</Button>
        </>
      )}>
      <p className="mb-3 text-fs-13">{belumDikirim ? "Barangnya belum dikirim. Rollnya kembali seperti semula, dan dokumennya tetap tersimpan." : <>Jurnal dibalik ({ret.supplier_outcome === "refund" ? "uang kembalian dibatalkan" : "potongan hutang dipulihkan"}),
        barang kembali ke stok, dan nota debit{ret.debit_note_number ? ` ${ret.debit_note_number}` : ""} batal. Dokumennya tetap tersimpan.{ret.source === "qc_reject" ? " Rollnya masuk karantina dan tugas QC-nya dibuka lagi." : ""}</>}</p>
      <label className="field-label" htmlFor="pr-reverse-alasan">Alasan pembatalan</label>
      <textarea id="pr-reverse-alasan" data-testid="pr-reverse-reason" className="textarea w-full" rows={3}
        placeholder="mis. salah input retur / barang tidak jadi diretur..."
        value={reverseReason} onChange={(e) => setReverseReason(e.target.value)} />
      <p className="mt-1 text-fs-12 text-kn-text-2">Minimal {REASON_MIN_LENGTH} huruf.</p>
    </FormModal>
    </>
  );
}
