/**
 * ReturnStepper — peta alur retur jual dalam satu baris (2026-06; 23 Okt: 5 langkah).
 *
 * Aturan alurnya (dari `services/return_service.py` + `return_state.py`):
 *   draft → pending_approval → approved → inspecting → inspected
 *         → settle (refund / saldo pelanggan / nego)  |  rejected / cancelled.
 * 23 Okt (permintaan pemilik) — "Pengembalian barang" jadi langkah sendiri antara ACC dan QC: status dokumen
 * tetap `approved`/`inspecting`, tetapi langkahnya DIBACA dari data nyata (sudah dikirim/dijemput? berapa roll
 * sudah discan terima?). QC per roll dikerjakan di SPK (menu Kualitas).
 * G6-C — alur dua tahap (`flow: qc2`): uang dan barang berjalan sendiri-sendiri. Centang langkah barang dibaca dari tahap
 * barangnya (`goods_stage`, roll yang sudah diperiksa), langkah uang dari status dokumen.
 */
import { Check } from "lucide-react";
import { Kotak } from "../../components/Kotak";
import StatusBadge from "../../components/StatusBadge";
import { formatDate } from "../../utils/formatters";
import { receiptOf } from "./ReturnShipmentPanel";
import { MONEY_SETTLED, goodsStageText, isQc2, langkahBarang } from "./returns/qc2Labels";

const STEPS = [
  { key: "draft", label: "Draf", hint: "Lengkapi roll, alasan & foto per roll, lalu kirim untuk persetujuan." },
  { key: "approval", label: "Persetujuan", hint: "Terima/tolak per roll, lalu Manajer menyetujui." },
  { key: "return", label: "Pengembalian barang", hint: "Barang dikirim/dijemput dari pelanggan lalu discan terima gudang per roll." },
  { key: "inspection", label: "QC per roll", hint: "Petugas QC memeriksa tiap roll di SPK (menu Kualitas)." },
  { key: "settlement", label: "Penyelesaian", hint: "Pilih penyelesaian: refund, saldo pelanggan, atau nego." },
];

export function returnStage(ret) {
  const status = ret?.status;
  if (status === "draft") return 0;
  if (status === "pending_approval") return 1;
  if (status === "approved" || status === "inspecting") return receiptOf(ret).complete ? 3 : 2;
  if (status === "inspected") return 4;
  if (["refund_settled", "credit_settled", "nego_settled", "settled"].includes(status)) return 5;
  return 0;
}

const STEPS_QC2 = [
  STEPS[0], STEPS[1],
  { key: "settlement", label: "Uang pelanggan", hint: "Finance memproses refund, saldo toko, atau tukar barang sesudah retur disetujui." },
  { key: "return", label: "Barang kembali", hint: "Barang dijemput, dikirim toko, atau diantar sales, lalu dipindai Terima di gudang." },
  { key: "inspection", label: "QC per roll", hint: "Petugas QC memeriksa tiap roll di Rancamalang." },
  { key: "fate", label: "Nasib barang", hint: "Tiap roll ditentukan: masuk stok, potong bagian cacat, atau dibuang." },
];

/** Alur dua tahap → langkah + sudah selesai atau belum. Yang disorot = semua yang sedang ditunggu (uang dan barang). */
export function langkahQc2(ret) {
  const b = langkahBarang(ret);
  const disetujui = !["draft", "pending_approval"].includes(ret.status);
  const selesai = [ret.status !== "draft", disetujui, MONEY_SETTLED.includes(ret.status),
    disetujui && b.tiba, disetujui && b.qc, disetujui && b.nasib];
  const barang = selesai.findIndex((x, i) => i !== 2 && !x);
  return STEPS_QC2.map((s, i) => ({ ...s, done: selesai[i], now: !selesai[i] && (i === barang || (i === 2 && disetujui)) }));
}

function hintQc2(ret) {
  const b = langkahBarang(ret);
  const r = ret.return_plan || {};
  const rencana = [r.cara_label?.toLowerCase(), r.date && formatDate(r.date)].filter(Boolean).join(" ");
  const barang = {
    at_customer: `Barang masih di pelanggan${rencana ? `, rencananya ${rencana}` : ""}. Pindai Terima saat tiba di gudang.`,
    with_holder: `${goodsStageText(ret)}. Pindai Terima saat tiba di gudang.`,
    at_warehouse: `${goodsStageText(ret)}. Kirim ke Rancamalang lewat Kiriman Retur untuk diperiksa.`,
    in_transit: "Barang dalam kiriman ke Rancamalang.",
    at_qc: `QC memeriksa tiap roll di SPK ${ret.inspection_number || "QC retur"} (${b.sudahQc} dari ${b.n} sudah).`,
    qc_done: "Semua roll sudah diperiksa. Tentukan nasibnya di panel Nasib barang.",
  }[b.tahap];
  const uang = MONEY_SETTLED.includes(ret.status) ? "" : "Uang pelanggan menunggu diproses Finance.";
  return [uang, barang].filter(Boolean).join(" ");
}

function nextHint(ret) {
  const st = ret.status;
  if (isQc2(ret) && !["draft", "pending_approval"].includes(st)) return hintQc2(ret);
  if (st === "draft") return "Langkah berikutnya: kirim untuk persetujuan.";
  if (st === "pending_approval") return "Langkah berikutnya: putuskan per roll (terima atau tolak), lalu setujui atau tolak returnya.";
  if (st === "approved" || st === "inspecting") {
    const r = receiptOf(ret);
    if (!r.complete) {
      if (!ret.shipped_to_store_at) return "Langkah berikutnya: catat cara barang kembali dan tandai saat dikirim atau dijemput (panel Pengembalian barang).";
      return `Barang dalam perjalanan. Gudang memindai terima tiap roll saat tiba${r.rolls.length ? ` (${r.received}/${r.rolls.length} diterima)` : ""}.`;
    }
    if (!ret.inspection_id) return "Langkah berikutnya: terbitkan SPK QC (kartu QC retur) lalu tugaskan petugas QC.";
    return `Langkah berikutnya: QC per roll di SPK ${ret.inspection_number || ""}, menu Kualitas › SPK Inspeksi.`;
  }
  if (st === "inspected") return "Langkah berikutnya: pilih penyelesaian (refund, saldo pelanggan, atau nego) lewat tombol \"Selesaikan\".";
  return "";
}

export default function ReturnStepper({ ret, status, draftDiscarded = false }) {
  const doc = ret || { status };
  const dead = doc.status === "rejected" || doc.status === "cancelled";
  const stage = returnStage(doc);
  const langkah = isQc2(doc) ? langkahQc2(doc) : STEPS.map((s, i) => ({ ...s, done: stage > i, now: stage === i }));
  const hint = dead ? "" : nextHint(doc);

  return (
    <Kotak testId="return-stepper" className="mb-3">
      <div className="flex flex-wrap items-center gap-1.5">
        {langkah.map((s, i) => {
          const { done } = s;
          const now = !dead && s.now;
          return (
            <div key={s.key} className="flex items-center gap-1.5" title={s.hint}>
              <span data-testid={`return-step-${s.key}`} data-done={done || undefined} data-now={now || undefined}
                className={`flex items-center gap-1.5 text-fs-13 ${done ? "text-kn-success-text" : now ? "font-semibold text-kn-action" : "text-kn-text-2"}`}>
                <span className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-fs-12 font-semibold tabular-nums ${done ? "bg-kn-success-soft" : now ? "bg-kn-action text-white" : "bg-kn-neutral-soft"}`}>
                  {done ? <Check size={13} aria-hidden="true" /> : i + 1}
                </span>
                {s.label}
              </span>
              {i < langkah.length - 1 && <span aria-hidden="true" className="mx-0.5 h-px w-5 bg-kn-divider max-sm:hidden" />}
            </div>
          );
        })}
        {dead && (
          <StatusBadge testId="return-step-dead" status={doc.status} tone="danger" label={doc.status === "rejected" ? "Ditolak" : draftDiscarded ? "Draf dibuang" : "Dibatalkan"} />
        )}
      </div>
      {hint && (
        <p className="mt-2 text-fs-13 text-kn-text-2" data-testid="return-stepper-hint">{hint}</p>
      )}
    </Kotak>
  );
}
