/**
 * PaymentVarianceQueue — FASE G-3 · **Selisih pembayaran**: rincian satu baris selisih + keputusan & anulirnya.
 *
 *   1. **Perlu diputus** — kwitansi yang uangnya tidak pas dan belum ada keputusannya. Selama masih di sini, tidak ada
 *      yang "diam-diam dianggap lunas".
 *   2. **Riwayat keputusan** — apa yang diputus, oleh siapa, alasannya, jurnalnya, dan tombol anulir (jurnal pembalik).
 *
 * G7-L4 — daftarnya menyatu dengan denda & jadwal bayar di `PaymentPlansView` (satu tabel, saringan jenis); berkas ini
 * menyediakan `barisSelisih` (jawaban server → baris daftar), `useAnulirSelisih`, dan `VarianceDetail` (isi jendela rincian).
 */
import { useCallback, useState } from "react";
import { Route, Undo2 } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import { openTrace } from "../../documents/trace/traceDeepLink";
import DocLink from "../../documents/preview/DocLink";   // Meja gelombang 2 — nomor kwitansi membuka rincian
import PaymentVarianceDecideDialog from "./PaymentVarianceDecideDialog";
import { directionMeta, errText, money, reverseVariance, varianceKindMeta } from "./paymentApi";
import { askReason } from "@/services/confirmService";
import useIntentKey from "../../../hooks/useIntentKey";
import { formatDate } from "../../../utils/formatters";

const ARAH_NADA = { under: "danger", over: "warning", rounding: "neutral", none: "success" };

/** Jawaban `GET /payment-variances` → baris daftar gabungan (yang belum diputus lebih dulu, lalu keputusannya). */
export function barisSelisih(data) {
  const belum = (data?.pending || []).map((p) => ({
    id: `sp-${p.receipt_id}`, jenis: "selisih", aktif: true, belumPutus: true, nomor: p.number, docType: "ar_receipt",
    docId: p.receipt_id, entity_id: p.entity_id, pihak: p.customer_name || "", dasar: directionMeta(p.direction).label,
    tanggal: p.receipt_date, umur: p.age_days || 0, nilai: Math.abs(Number(p.delta || 0)),
    status: { label: "Perlu diputus", tone: ARAH_NADA[p.direction] || "warning" }, asal: p,
  }));
  const sudah = (data?.items || []).map((d) => ({
    id: `sk-${d.id}`, jenis: "selisih", aktif: false, belumPutus: false, nomor: d.number, docType: "payment_variance", docId: d.id,
    entity_id: d.entity_id, pihak: d.customer_name || d.supplier_name || "", dasar: d.receipt_number || d.bill_number || "",
    tanggal: d.decided_at || d.created_at, nilai: d.amount,
    status: d.status === "reversed" ? { label: "Dianulir", tone: "neutral" } : { label: varianceKindMeta(d.kind).label, tone: "success" },
    asal: d,
  }));
  return [...belum, ...sudah];
}

/** Anulir keputusan (jurnal pembalik) — alasan minimal 5 huruf, satu niat = satu Idempotency-Key (PK-12). */
export function useAnulirSelisih({ onDone, onError }) {
  const [sibuk, setSibuk] = useState("");
  const intent = useIntentKey("pv-anulir");
  const anulir = useCallback(async (d) => {
    const reason = await askReason({
      title: `Anulir keputusan ${d.number}?`,
      message: "Efek keputusan sebelumnya dibalik lewat jurnal pembalik. Jejak keputusan lama tetap tersimpan.",
      reasonLabel: "Alasan anulir (minimal 5 huruf)",
      reasonMinLength: 5,   // K-14 (26 Okt) — seragam 5 huruf (server juga)
      confirmLabel: "Anulir Keputusan",
      danger: true,
      testId: "pv-reverse-confirm",
    });
    if (reason === null) return;
    const why = reason.trim();
    if (why.length < 5) { onError?.("Alasan anulir minimal 5 huruf supaya jejaknya bisa dibaca ulang."); return; }
    setSibuk(d.id);
    try {
      await intent.send({ id: d.id, aksi: "reverse", reason: why }, (k) => reverseVariance(d.id, why, k));
      onDone?.();
    } catch (e) { onError?.(errText(e, "Gagal menganulir keputusan.")); } finally { setSibuk(""); }
  }, [intent, onDone, onError]);
  return { anulir, sibuk };
}

const Butir = ({ label, children }) => (
  <div><p className="text-fs-12 text-kn-text-2">{label}</p><div className="text-fs-14 text-kn-text">{children}</div></div>
);

/** Isi jendela rincian satu selisih (belum diputus maupun sudah). */
export default function VarianceDetail({ row, perms, canDecide, onDecide, onReverse, reversing }) {
  const a = row.asal;
  const kwitansi = row.belumPutus ? { id: a.receipt_id, no: a.number } : { id: a.receipt_id, no: a.receipt_number };
  return (
    <div className="grid gap-4" data-testid="payment-variance-detail">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <Butir label="Kwitansi">
          {kwitansi.id ? (
            <span className="inline-flex items-center gap-1">
              <DocLink docType="ar_receipt" docId={kwitansi.id} number={kwitansi.no} entityId={row.entity_id} perms={perms}
                testId={row.belumPutus ? `pv-pending-doc-${kwitansi.id}` : `pv-decision-doc-${a.id}`} />
              <IconButton kecil icon={Route} label={`Jejak dokumen ${kwitansi.no}`}
                testId={row.belumPutus ? `pv-pending-trace-${kwitansi.id}` : `pv-decision-src-${a.id}`}
                onClick={() => openTrace({ docType: "ar_receipt", docId: kwitansi.id, number: kwitansi.no })} />
            </span>
          ) : (a.bill_number || "—")}
        </Butir>
        <Butir label={a.supplier_name ? "Pemasok" : "Pelanggan"}>{row.pihak || "—"}</Butir>
        <Butir label="Tanggal">{formatDate(row.tanggal) || "—"}</Butir>
        {row.belumPutus ? (<>
          <Butir label="Uang masuk"><b className="tabular-nums">{money(a.funds)}</b></Butir>
          <Butir label="Seharusnya"><b className="tabular-nums">{money(a.expected)}</b></Butir>
          <Butir label={directionMeta(a.direction).label}><b className="tabular-nums">{money(row.nilai)}</b> · {a.age_days || 0} hari</Butir>
        </>) : (<>
          <Butir label="Keputusan">{varianceKindMeta(a.kind).label}</Butir>
          <Butir label="Nominal"><b className="tabular-nums">{money(a.amount)}</b></Butir>
          <Butir label="Alasan">{a.reason_label || "—"}{a.note ? ` · ${a.note}` : ""}</Butir>
          <Butir label="Pemutus">{a.decided_by || "—"}{a.auto ? " (otomatis)" : ""}</Butir>
          <Butir label="Jurnal">{a.je_number || "—"}</Butir>
        </>)}
      </div>
      {row.belumPutus && (
        <p className="text-fs-13 text-kn-text-2">Uang masuk jarang pas. Nominalnya tidak harus persis, tapi setiap selisih wajib punya
          keputusan beralasan.</p>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        {!row.belumPutus && (
          <Button icon={Route} testId={`pv-decision-trace-${a.id}`}
            onClick={() => openTrace({ docType: "payment_variance", docId: a.id, number: a.number })}>Jejak dokumen</Button>
        )}
        {row.belumPutus && canDecide && (
          <Button jenis="utama" testId={`pv-decide-${a.receipt_id}`} onClick={() => onDecide(a)}>Putuskan</Button>
        )}
        {!row.belumPutus && canDecide && a.status !== "reversed" && (
          <Button jenis="bahaya" icon={Undo2} testId={`pv-reverse-${a.id}`} sibuk={reversing === a.id} onClick={() => onReverse(a)}>
            Anulir keputusan</Button>
        )}
      </div>
    </div>
  );
}

export { PaymentVarianceDecideDialog };
