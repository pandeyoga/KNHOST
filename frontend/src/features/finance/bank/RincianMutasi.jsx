/**
 * RincianMutasi (G7-L4) — isi jendela rincian SATU mutasi bank di Rekonsiliasi: kiri mutasi bank, kanan catatan di buku, lalu
 * semua tindakan yang boleh untuk baris itu. Dulu semuanya bertumpuk di baris tabel (sampai tujuh tautan per baris); kini baris
 * tabel hanya memuat satu tindakan utama. Aturan tampil tiap tombol dan testid-nya tidak berubah (lihat kepala `ReconLinesTable`).
 *
 * Komponen tampilan saja: `l` baris mutasi, `aksi` fungsi dari `ReconLinesTable`, `izin` boleh/tidaknya tiap tindakan.
 */
import Button from "../../../components/Button";
import { AskKnButton } from "../../../components/AskKnButton";
import StatusBadge from "../../../components/StatusBadge";
import { formatCurrency, formatDate } from "../../../utils/formatters";
import { badgeLabel } from "../../sales_admin/workDeskApi";
import { kwitansiDariMutasi } from "./bankLineReceiptApi";
import { KIND_LABEL, STATUS_MUTASI, tertahanMutasi } from "./mutasiTampil";

const Bagian = ({ judul, children, testId }) => (
  <section className="min-w-0 rounded-xl border border-kn-divider p-3" data-testid={testId}>
    <h3 className="mb-2 text-fs-13 font-semibold text-kn-text-2">{judul}</h3>
    <div className="grid gap-2 text-fs-14">{children}</div>
  </section>
);
const Kalimat = ({ children, nada = "text-kn-warning-text", testId }) => (
  <p className={`break-words text-fs-13 ${nada}`} data-testid={testId}>{children}</p>
);

/** Skor pencocokan + alasannya: pengguna harus tahu KENAPA sistem menganggap sesuatu cocok. */
function Skor({ l }) {
  const s = Number(l.score || 0);
  return (
    <div data-testid={`recon-score-${l.id}`}>
      <p className="text-fs-13 text-kn-text-2">Skor kecocokan <b className="tabular-nums text-kn-text">{s ? s.toFixed(0) : "belum dihitung"}</b></p>
      {(l.score_explain || []).length > 0 && (
        <ul className="mt-1 grid gap-0.5 text-fs-13" data-testid={`recon-score-${l.id}-explain`}>
          {l.score_explain.map((e, i) => (
            <li key={i} className="flex justify-between gap-3"><span>{e.label}</span>
              <span className="tabular-nums text-kn-text-2">+{Number(e.points || 0).toFixed(0)}</span></li>))}
        </ul>
      )}
    </div>
  );
}

export default function RincianMutasi({ l, busy, izin, aksi, userId = "", recordBlockReason = "" }) {
  const { canEdit, canApprove, canPaySupplier, bolehCatatLangsung, lihatBukti } = izin;
  const st = STATUS_MUTASI[l.status] || STATUS_MUTASI.unmatched;
  const sugs = l.suggestions || [];
  const f1 = l.f1 || {};
  const dm = l.dari_mutasi || {};
  const aj = l.ajuan_catat || {};
  const dariMutasi = kwitansiDariMutasi(l);
  const tertahan = tertahanMutasi(l);
  const belum = l.status === "unmatched";
  const hits = l.pay_code_hits || [];
  // MN-T3 — tiap mutasi MASUK belum cocok: "Catat sebagai kwitansi" (pelanggan & pesanan terisi dari kode bayar bila ada). PM-T3
  // tetap: bila semua pesanan berkode bayar di mutasi ini sudah punya kwitansi menunggu → cocokkan saja (tanpa tombol).
  const bisaKwitansi = belum && l.direction === "in" && aksi.kwitansi && !tertahan && !(hits.length && hits.every((h) => h.has_open_receipt));
  const mati = (a) => busy === l.id + a;

  return (
    <div className="grid gap-4" data-testid={`recon-rincian-${l.id}`}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Bagian judul="Mutasi bank" testId={`recon-sisi-bank-${l.id}`}>
          <p className="break-words font-semibold">{l.description || "Tanpa keterangan"}</p>
          <p className="tabular-nums"><b>{formatCurrency(l.amount)}</b> {l.direction === "in" ? "masuk" : "keluar"} · {formatDate(l.stmt_date)}</p>
          {l.counterparty && <p className="text-fs-13 text-kn-text-2">Pihak: {l.counterparty}</p>}
          {l.ref && <p className="text-fs-13 text-kn-text-2">Referensi: {l.ref}</p>}
          {/* PM-T3 — kode bayar pesanan di berita transfer */}
          {hits.length > 0 && (
            <div className="flex flex-wrap gap-1.5" data-testid={`recon-paycodes-${l.id}`}>
              {hits.map((h) => (
                <span key={h.code} data-testid={`recon-paycode-${l.id}-${h.code}`}
                  title={`Pesanan ${h.order_number || ""}${h.customer_name ? ` · ${h.customer_name}` : ""}`}>
                  <StatusBadge status="paycode" tone="special" icon="tag" label={`Kode bayar ${h.code}`} /></span>))}
            </div>
          )}
        </Bagian>

        <Bagian judul="Catatan di buku" testId={`recon-sisi-buku-${l.id}`}>
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={l.status} tone={st.tone} icon={st.icon} label={st.label} />
            {l.status === "matched" && l.match_type === "dokumen" && dm.doc_number && (
              <StatusBadge status="dokumen" tone="info" icon="check" testId={`recon-dok-${l.id}`} label={`${dm.label} ${dm.doc_number}`} />)}
            {l.status === "matched" && dariMutasi && (l.match_type === "auto_receipt"
              ? <StatusBadge status="auto" tone="success" icon="check" label="Kwitansi otomatis" testId={`recon-f1-auto-${l.id}`} />
              : <StatusBadge status="manual" tone="info" icon="check" label="Kwitansi dari mutasi" testId={`recon-f1-manual-${l.id}`} />)}
          </div>
          {l.match_kind && (
            <p className="text-fs-13 text-kn-text-2">{l.match_type === "charge" ? `${l.charge?.label || "Biaya bank"} · akun ${l.charge?.account_code || ""}`
              : `${KIND_LABEL[l.match_kind] || l.match_kind}${l.match_type === "auto" ? ", otomatis" : ""}`}</p>
          )}
          {(l.matched_txns || []).map((t) => <p key={t.id} className="tabular-nums">{t.number} · {formatCurrency(t.allocated)}</p>)}
          {l.status === "holding" && <p>{l.holding?.cash_number || "Titipan"} · sisa {formatCurrency(l.holding_remaining || 0)}</p>}
          {/* F1 — mutasi berkode yang tidak cocok sempurna: alasan kartunya (antrean "Mutasi berkode perlu dicek"). */}
          {belum && f1.status === "kartu" && (
            <Kalimat testId={`recon-f1-reason-${l.id}`}><b>{badgeLabel(f1.alasan_kode) || "Perlu dicek"}:</b> {f1.alasan || "belum bisa menjadi kwitansi otomatis."}</Kalimat>)}
          {f1.status === "dibatalkan" && (
            <Kalimat nada="text-kn-text-2" testId={`recon-f1-voided-${l.id}`}>{f1.alasan || "Kwitansi dari mutasi ini dibatalkan."} Tidak diproses otomatis lagi.</Kalimat>)}
          {belum && l.kas_tertinggal && aj.status !== "menunggu" && (
            <Kalimat testId={`recon-kas-tertinggal-${l.id}`}>Kas {l.kas_tertinggal.number} dari Catat dari mutasi belum selesai
              {l.kas_tertinggal.gl_status === "failed" ? " (jurnalnya gagal)" : ""}. Buka Catat dari mutasi untuk mengulang atau membatalkannya.</Kalimat>)}
          {belum && dm.status === "menunggu_persetujuan" && (
            <Kalimat testId={`recon-dok-menunggu-${l.id}`}>{dm.label} {dm.doc_number} menunggu persetujuan; mutasi tertaut otomatis sesudah disetujui.</Kalimat>)}
          {/* G6-C putaran perbaikan 1 — disetujui, pengajunya tanpa izin bayar: pemegang izin menyelesaikan di sini. */}
          {belum && dm.status === "proses" && dm.menunggu_bayar && (
            <Kalimat testId={`recon-dok-tunggu-bayar-${l.id}`}>{dm.label} {dm.doc_number} sudah disetujui dan menunggu dibayar dari mutasi ini oleh
              pemegang izin bayar tagihan biaya. Tekan Catat dari mutasi untuk membayarnya.</Kalimat>)}
          <Skor l={l} />
        </Bagian>
      </div>

      {/* G3-E1 — pengajuan catat dari mutasi yang menunggu orang kedua */}
      {belum && aj.status === "menunggu" && (
        <div className="rounded-xl border border-kn-divider p-3" data-testid={`recon-ajuan-${l.id}`}>
          <StatusBadge status="waiting" tone="warning" icon="clock" label="Menunggu persetujuan" />
          <p className="mt-2 text-fs-14">{aj.label} {aj.account_code} · {formatCurrency(aj.nominal)} · diajukan {aj.diajukan_oleh}</p>
          {/* Tinjauan akhir G3 (U-I3) — Setujui sudah melahirkan kas (jurnal gagal): selesaikan atau batalkan kasnya. */}
          {l.kas_tertinggal && (
            <Kalimat testId={`recon-ajuan-kas-${l.id}`}>Kas {l.kas_tertinggal.number} dari persetujuan sudah tercatat
              {l.kas_tertinggal.gl_status === "failed" ? " (jurnalnya gagal)" : ""}. Tekan Setujui lagi atau ulang dari Posting Gagal untuk
              menyelesaikannya; selama kas ini hidup pengajuan tidak bisa ditolak atau dibatalkan.</Kalimat>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            {canApprove && <Button jenis="utama" testId={`recon-ajuan-setujui-${l.id}`} disabled={mati("catat/setujui")} onClick={() => aksi.setujuiAjuan(l)}>Setujui</Button>}
            {canApprove && !l.kas_tertinggal && (
              <Button testId={`recon-ajuan-tolak-${l.id}`} disabled={mati("catat/tolak")} onClick={() => aksi.tolakAjuan(l)}>Tolak</Button>)}
            {!l.kas_tertinggal && userId && userId === aj.diajukan_oleh_id && (
              <Button testId={`recon-ajuan-batal-${l.id}`} onClick={() => aksi.batalAjuan(l)}>Batalkan pengajuan</Button>)}
            {l.kas_tertinggal && aksi.catat && (
              <Button jenis="bahaya" testId={`recon-ajuan-kas-batal-${l.id}`} disabled={mati("catat/batal")} onClick={() => aksi.batalKasAjuan(l)}>Batalkan pencatatan</Button>)}
          </div>
        </div>
      )}

      {canEdit && belum && !tertahan && sugs.length > 0 && (
        <Bagian judul="Usulan dari buku" testId={`recon-suggestions-${l.id}`}>
          {sugs.map((s) => (
            <div key={s.id} className="flex flex-wrap items-center justify-between gap-2">
              <span className="min-w-0">{s.number} · <span className="tabular-nums">{formatCurrency(s.amount)}</span>
                <span className="text-fs-13 text-kn-text-2"> · skor {Number(s.score).toFixed(0)}</span></span>
              <Button kecil testId={`recon-accept-${l.id}-${s.id}`} disabled={mati("match")} onClick={() => aksi.terima(l, s)}>Terima usulan</Button>
            </div>))}
        </Bagian>
      )}

      <div className="flex flex-wrap items-center gap-2" data-testid={`recon-tindakan-${l.id}`}>
        {belum && canEdit && !tertahan && <Button jenis="utama" testId={`recon-matchbtn-${l.id}`} onClick={() => aksi.cocokkan(l)}>Cocokkan</Button>}
        {bisaKwitansi && (
          <Button testId={`recon-record-receipt-${l.id}`} disabled={Boolean(recordBlockReason)}
            onClick={() => aksi.kwitansi(l, hits.find((h) => !h.has_open_receipt) || null)}>Catat sebagai kwitansi</Button>)}
        {belum && aksi.catat && aj.status !== "menunggu" && dm.status !== "menunggu_persetujuan" && (
          <Button testId={`recon-catat-${l.id}`} onClick={() => aksi.catat(l)}>Catat dari mutasi</Button>)}
        {belum && !tertahan && canEdit && l.direction === "in" && (
          <Button testId={`recon-holding-${l.id}`} disabled={mati("holding")} onClick={() => aksi.jurnal(l, "holding")}>Titipkan</Button>)}
        {/* Baris yang MEMANG tidak ada di buku: biaya adm bank & bunga/jasa giro. Tanpa jalur ini satu-satunya pilihan adalah
            "Abaikan", sehingga bebannya hilang dari laba rugi dan selisih rekening dengan buku tidak pernah bisa nol. */}
        {belum && !tertahan && canEdit && bolehCatatLangsung && l.direction === "out" && (
          <Button testId={`recon-charge-${l.id}`} disabled={mati("book-charge")} onClick={() => aksi.jurnal(l, "charge")}>Catat biaya bank</Button>)}
        {/* FASE G-7 US8 + MN-T3 — uang keluar untuk pemasok: tunjuk kontrabon/tagihannya, lalu satu form Bayar pemasok. */}
        {belum && !tertahan && canPaySupplier && l.direction === "out" && (
          <Button testId={`recon-contrabon-${l.id}`} onClick={() => aksi.bayarPemasok(l)}>Bayar pemasok</Button>)}
        {belum && !tertahan && canEdit && bolehCatatLangsung && l.direction !== "out" && (
          <Button testId={`recon-interest-${l.id}`} disabled={mati("book-charge")} onClick={() => aksi.jurnal(l, "interest")}>Catat bunga bank</Button>)}
        {belum && !tertahan && canEdit && (
          <Button testId={`recon-ignore-${l.id}`} disabled={mati("ignore")} onClick={() => aksi.abaikan(l)}>Abaikan</Button>)}
        {canEdit && l.status === "ignored" && (
          <Button testId={`recon-unignore-${l.id}`} disabled={mati("unignore")} onClick={() => aksi.batalAbaikan(l)}>Batal abaikan</Button>)}
        {/* G5-fix M-1 — baris titipan dana punya kas masuk sungguhan (BKM) seperti baris tercocok. */}
        {lihatBukti && (l.status === "matched" || (l.status === "holding" && !!l.holding?.cash_txn_id)) && (
          <Button testId={`recon-bukti-${l.id}`} onClick={() => aksi.bukti(l)}>Bukti kas</Button>)}
        {canEdit && l.status === "matched" && (l.match_type !== "charge" || bolehCatatLangsung) && (
          <Button jenis="bahaya" testId={`recon-unmatch-${l.id}`} disabled={mati("unmatch")} onClick={() => aksi.lepas(l)}>Lepas</Button>)}
        {/* G3-E1 — dokumen yang dicatat dari mutasi ini: lepas + batalkan dokumennya (alasan wajib). */}
        {aksi.catat && dm.doc_id && ((l.status === "matched" && l.match_type === "dokumen") || (belum && dm.status === "proses")) && (
          <Button jenis="bahaya" testId={`recon-catat-batal-${l.id}`} disabled={mati("catat/batal")} onClick={() => aksi.batalCatat(l)}>Batalkan pencatatan</Button>)}
        {/* F1 §5.6 — kwitansi yang lahir dari mutasi ini: lepas + batal dalam satu permintaan (alasan wajib). */}
        {aksi.batalKwitansi && dariMutasi && (
          <Button jenis="bahaya" testId={`recon-f1-void-${l.id}`} disabled={mati("void-receipt")} onClick={() => aksi.batalKwitansi(l)}>Batalkan kwitansi</Button>)}
        {/* AG-T3 — tanya asisten soal mutasi ini (Asisten Keuangan; tampil menurut izin). */}
        {belum && <AskKnButton type="bank_line" id={l.id} label={`${formatDate(l.stmt_date)} · ${l.description || ""}`} buttonLabel="Tanya asisten" className="link-button" />}
      </div>
      {bisaKwitansi && recordBlockReason && (
        <p className="text-fs-13 text-kn-text-2" data-testid={`recon-record-receipt-reason-${l.id}`}>{recordBlockReason}</p>)}
    </div>
  );
}
