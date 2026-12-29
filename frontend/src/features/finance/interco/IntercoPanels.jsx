/**
 * FASE G-6 / G-6b — Panel tabel layar **TRANSAKSI ANTAR ENTITAS**.
 *
 * Dipisah dari `IntercoView.jsx` supaya berkas layar tetap di bawah panduan panjang
 * (validate_compliance CHECK 1) dan tiap tabel bisa dibaca sendiri:
 *   * `TransactionsPanel` — daftar dokumen kembar + langkah berikutnya
 *   * `BalancesPanel`     — saldo pasangan PT + pengingat settlement (G-6b)
 *   * `SettlementsPanel`  — riwayat netting (+ refund antar-PT, PK-31)
 *
 * G7-L4 — tabel baku `ResponsiveTable`: satu transaksi satu baris, kolom Pajak tidak lagi tertutup kolom aksi, status
 * berbahasa Indonesia. Klik baris = rincian; di baris hanya langkah berikutnya, tindakan lain ada di rincian
 * (`AksiTransaksi`, dipakai baris dan rincian supaya syarat tampilnya satu).
 */
import { Plus } from "lucide-react";
import useListSearch from "@/hooks/useListSearch";
import BatalkanUang from "../../../components/BatalkanUang";   // PP-41
import Button from "../../../components/Button";
import FilterSelect from "../../../components/FilterSelect";
import { HelpTip } from "../../../components/ListPageParts";
import ListToolbar from "../../../components/ListToolbar";
import PaginationBar, { propHalaman } from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { usePaymentMethods } from "../../../config/paymentMethods";
import { Angka } from "../tabelUang";
import {
  STATUS_LABEL, STATUS_TONE, STATUS_FILTERS, ROLE_FILTERS,
  fmtDate, nextStep, canCancel, canReturn, taxState,
} from "./intercoApi";
import { formatDecimal } from "../../../utils/formatters";

/** Barang fisik: nomor tugas gudang ada di rincian; di daftar cukup keadaannya. */
function BarangFisik({ r }) {
  const s = r.warehouse_transfer_status;
  if (!r.warehouse_transfer_code) return <span className="text-kn-text-2">Belum dikirim</span>;
  return (
    <span title={r.warehouse_transfer_code} className={s === "completed" ? "text-kn-success-text" : s === "cancelled" ? "text-kn-text-2" : "text-kn-warning-text"}>
      {s === "completed" ? "Sudah berpindah" : s === "cancelled" ? "Tugas dibatalkan" : "Menunggu gudang"}
    </span>
  );
}

function KetPajak({ r }) {
  const tax = taxState(r);
  if (!r.tax_apply) return <span className="text-kn-text-2">Tanpa PPN</span>;
  if (!tax.issued) return <span className="text-kn-warning-text">Belum terbit</span>;
  return tax.needsReplacement
    ? <span className="text-kn-danger-text" title={tax.number}>Perlu pengganti</span>
    : <span className="text-kn-success-text" title={tax.number}>Terbit</span>;
}

/** Tulisan pendek di baris daftar; tulisan lengkapnya di rincian dan di keterangan tombol. */
const LABEL_RINGKAS = { "warehouse-task": "Tugas gudang", invoice: "Faktur internal" };

/** Tombol transaksi. `ringkas` (baris daftar) = hanya langkah berikutnya; rincian = semua yang boleh. */
export function AksiTransaksi({ r, ringkas = false, onAdvance, onCancel, onTax, onReturn, canWrite, canStep }) {
  const step = nextStep(r, r.role);
  const tax = taxState(r);
  const kecil = ringkas;
  const p = ringkas ? "interco" : "interco-rinci";
  const bolehLangkah = Boolean(step) && (canStep ? canStep(step) : canWrite);
  return (
    <>
      {bolehLangkah && step.action && !step.disabled && (
        <Button kecil={kecil} jenis={ringkas ? "biasa" : "utama"} testId={`${p}-advance-${r.id}`} title={step.hint || step.label}
          onClick={() => onAdvance?.(r, step.action)}>{(ringkas && LABEL_RINGKAS[step.action]) || step.label}</Button>
      )}
      {canWrite && tax.show && (!ringkas || (!bolehLangkah && (!tax.issued || tax.needsReplacement))) && (
        <Button kecil={kecil} jenis="biasa" testId={`${p}-tax-${r.id}`}
          title="Faktur pajak internal: keluaran penjual dan masukan pembeli" onClick={() => onTax?.(r)}>{!ringkas ? tax.label : tax.needsReplacement ? "Buat pengganti" : "Terbitkan faktur"}</Button>
      )}
      {!ringkas && canWrite && canReturn(r) && (
        <Button jenis="biasa" testId={`${p}-return-${r.id}`} onClick={() => onReturn?.(r)}>Retur</Button>
      )}
      {!ringkas && canWrite && canCancel(r) && (
        <Button jenis="bahaya" testId={`${p}-cancel-${r.id}`} onClick={() => onCancel?.(r)}>Batalkan transaksi</Button>
      )}
    </>
  );
}

const UNDUH_TRANSAKSI = [{ key: "number", header: "Nomor" }, { key: "doc_date", header: "Tanggal", type: "date" }, { key: "role", header: "Peran", get: (r) => (r.role === "seller" ? "Penjual" : "Pembeli") },
  { key: "lawan", header: "Lawan", get: (r) => (r.role === "seller" ? r.buyer_entity_name : r.seller_entity_name) || "" }, { key: "grand_total", header: "Nilai (Rp)", type: "num" },
  { key: "returned_amount", header: "Diretur (Rp)", type: "num" }, { key: "status", header: "Status", get: (r) => STATUS_LABEL[r.status] || "Lainnya" }];

/** Pola UI 16 Nov (04_POLA_UI §2.A · M35/M36): SATU bilah daftar — cari · Status ▾ · Peran ▾ · jumlah · + Transaksi Baru
 *  (satu-satunya tombol buat di layar ini). `onCreate` kosong (tanpa izin) → tombol tidak tampil. */
export function TransactionsPanel({
  daftar, cari, setCari, fStatus, fRole, setFStatus, setFRole, onView, onCreate, loading = false, error = "", onRetry, activeKey, ...aksi
}) {
  const tersaring = Boolean(cari.trim() || fStatus || fRole);
  return (
    <div className="space-y-2">
      <ListToolbar testId="interco-tx-toolbar" count={`${daftar.total} transaksi`}
        actions={onCreate && <Button jenis="utama" icon={Plus} testId="interco-create-btn" onClick={onCreate}>Transaksi baru</Button>}>
        <SearchInput value={cari} onChange={setCari} placeholder="Cari nomor, PT, atau barang" testId="interco-tx-search" />
        <FilterSelect testId="interco-filter-status" ariaLabel="Status" value={fStatus || ""} onChange={(v) => setFStatus(v || "")}
          options={STATUS_FILTERS.map((o) => ({ key: o.value, label: o.label }))} />
        <FilterSelect testId="interco-filter-role" ariaLabel="Peran" value={fRole || ""} onChange={(v) => setFRole(v || "")}
          options={ROLE_FILTERS.map((o) => ({ key: o.value, label: o.label }))} />
      </ListToolbar>
      <ResponsiveTable halaman={false} testId="interco-transactions-table" rows={daftar.items} rowTestId={(r) => `interco-row-${r.id}`}
        what="transaksi antar-PT" loading={loading} error={error} onRetry={onRetry} onRowClick={onView} activeKey={activeKey}
        filtered={tersaring} onReset={() => { setCari(""); setFStatus(""); setFRole(""); }}
        empty={tersaring ? "Tidak ada transaksi yang cocok dengan saringan." : "Belum ada transaksi antar-PT."}
        columns={[
          { key: "number", header: "Nomor", mobile: "title", render: (r) => (
            <button type="button" className="kn-tautan" data-testid={`interco-view-${r.id}`}
              aria-haspopup="dialog" title={`Pasangannya ${r.counterpart_number || "–"}`}
              onClick={(e) => { e.stopPropagation(); onView?.(r); }}>{r.number}</button>) },
          { key: "doc_date", header: "Tanggal", render: (r) => fmtDate(r.doc_date) },
          { key: "role", header: "Peran", render: (r) => (r.role === "seller" ? "Penjual" : "Pembeli") },
          { key: "lawan", header: "Lawan", mobile: "subtitle", lebar: 130,
            render: (r) => (r.role === "seller" ? r.buyer_entity_name : r.seller_entity_name) || "–" },
          { key: "grand_total", header: "Nilai (Rp)", align: "right", mobile: "amount", render: (r) => <Angka v={r.grand_total} tebal
            title={r.tax_apply ? `Termasuk PPN ${formatDecimal(r.tax_rate)}%` : undefined} /> },
          { key: "returned_amount", header: "Diretur (Rp)", align: "right",
            render: (r) => <Angka v={r.returned_amount} nada="perhatian" testId={`interco-returned-${r.id}`} /> },
          { key: "status", header: "Status", mobile: "badge",
            render: (r) => <StatusBadge status={r.status} tone={STATUS_TONE[r.status] || "neutral"} label={STATUS_LABEL[r.status] || "Lainnya"} /> },
          { key: "fisik", header: "Barang", render: (r) => <span data-testid={`interco-physical-${r.id}`}><BarangFisik r={r} /></span> },
          { key: "pajak", header: "Faktur pajak", render: (r) => <span data-testid={`interco-tax-cell-${r.id}`}><KetPajak r={r} /></span> },
        ]}
        actions={(r) => <AksiTransaksi r={r} ringkas {...aksi} />} />
      <PaginationBar {...propHalaman(daftar)} label="transaksi" testId="interco-tx-halaman" exportSpec={{ tabel: true }}
        exportConfig={{ columns: UNDUH_TRANSAKSI, rows: daftar.items, fetchAll: daftar.fetchAll, filename: "transaksi-antar-pt" }} />
    </div>
  );
}

/** PK-31 (IC-07) — utang refund penjual (retur sesudah lunas) dari sudut pandang baris saldo. */
export function RefundCell({ a }) {
  const v = Number(a.refund_outstanding) || 0;
  if (v <= 0.005) return <span className="text-kn-text-2">–</span>;
  const penjual = a.role === "receivable";
  const ket = penjual ? `Harus dikembalikan ke ${a.to_entity_name}` : `Akan diterima dari ${a.to_entity_name}`;
  return (
    <span data-testid={`interco-refund-${a.id}`} title={ket}>
      <Angka v={v} nada="perhatian" tebal /> <span className="text-kn-text-2">{penjual ? "keluar" : "masuk"}</span>
      <span className="sr-only">{ket}</span>
    </span>
  );
}

export function BalancesPanel({ accounts, onNetting, onRemind, canWrite, netPairs, canRefund = false, onRefund, loading = false }) {
  const pairs = Array.isArray(netPairs) ? netPairs : null;
  return (
    <div className="space-y-4">
      {/* Keputusan pemilik K-07 (26 Okt) — ANGKA UTAMA = posisi bersih dua arah per pasangan PT (netting).
          Tabel per arah dagang di bawahnya & Jadwal Bayar (per dokumen) = rincian bruto. */}
      {pairs && (
        <section data-testid="interco-net-positions">
          <ListToolbar judul={<>Posisi bersih per pasangan PT <HelpTip testId="interco-net-help" label="Tentang posisi bersih"
            text="Angka utama utang dan piutang antar-PT: dua arah saling dikurangkan. Pembayaran tetap per dokumen (Jadwal Bayar)." /></>} />
          <ResponsiveTable testId="interco-net-table" rows={pairs} rowKey={(p) => `${p.debtor_entity_id}>${p.creditor_entity_id}`}
            rowTestId={(p) => `interco-net-${p.debtor_entity_id}-${p.creditor_entity_id}`}
            empty="Tidak ada posisi antar-PT terbuka."
            columns={[
              { key: "debtor_entity_name", header: "Berutang", mobile: "title" },
              { key: "creditor_entity_name", header: "Kepada", mobile: "subtitle" },
              { key: "gross_debtor_owes", header: "Utang arah ini (Rp)", align: "right", render: (p) => <Angka v={p.gross_debtor_owes} /> },
              { key: "gross_creditor_owes", header: "Arah sebaliknya (Rp)", align: "right", render: (p) => <Angka v={p.gross_creditor_owes} nada="redup" /> },
              { key: "net", header: "Posisi bersih (Rp)", align: "right", mobile: "amount", render: (p) => <Angka v={p.net} tebal /> },
            ]} />
        </section>
      )}
      <section>
        <ListToolbar judul={<>Rincian per arah dagang <HelpTip testId="interco-acc-help" label="Tentang rincian per arah dagang"
            text="Piutang di PT penjual, utang di PT pembeli; kedua sisi harus sama besar. Dua PT yang berdagang dua arah punya baris terpisah untuk tiap arah, karena dokumennya dibayar per arah. Umur dihitung dari aktivitas nyata terakhir (dokumen dan pelunasan)." /></>} />
        <ResponsiveTable testId="interco-accounts-table" rows={accounts} rowTestId={(a) => `interco-acc-${a.id}`} what="saldo antar-PT"
          loading={loading} empty="Belum ada saldo antar-PT."
          columns={[
            { key: "role", header: "Jenis", mobile: "badge", render: (a) => (
              <StatusBadge tone={a.role === "receivable" ? "success" : "warning"} icon="none" label={a.role === "receivable" ? "Piutang" : "Utang"} />) },
            { key: "from_entity_name", header: "PT", mobile: "title", lebar: 160 },
            { key: "to_entity_name", header: "Lawan", mobile: "subtitle", lebar: 160,
              render: (a) => <span data-testid={`interco-acc-dir-${a.id}`} title={a.seller_entity_name
                ? `${a.seller_entity_name} menjual ke ${a.buyer_entity_name}` : undefined}>{a.to_entity_name}</span> },
            { key: "gross_amount", header: "Nilai (Rp)", align: "right", render: (a) => <Angka v={a.gross_amount} /> },
            { key: "settled_amount", header: "Dilunasi (Rp)", align: "right", render: (a) => <Angka v={a.settled_amount} /> },
            { key: "returned_amount", header: "Diretur (Rp)", align: "right", render: (a) => <Angka v={a.returned_amount} nada="perhatian" /> },
            { key: "outstanding", header: "Sisa (Rp)", align: "right", mobile: "amount", render: (a) => <Angka v={a.outstanding} tebal /> },
            accounts.some((a) => Number(a.refund_outstanding) > 0.005)
              && { key: "refund_outstanding", header: "Dana kembali (Rp)", align: "right", render: (a) => <RefundCell a={a} /> },
            { key: "aging_days", header: "Diam", align: "right", render: (a) => (
              <span className={a.reminder_active ? "text-kn-warning-text" : ""}
                title={a.reminder_active ? `Melewati batas ${a.reminder_limit_days || 30} hari` : undefined}>{a.aging_days || 0} hari</span>) },
          ]}
          actions={(a) => (
            <>
              {canRefund && a.role === "receivable" && Number(a.refund_outstanding) > 0.005 && (
                <Button kecil jenis="biasa" testId={`interco-refund-btn-${a.id}`} onClick={() => onRefund?.(a)}>Catat dana kembali</Button>
              )}
              {canWrite && a.role === "payable" && a.outstanding > 0 && (
                <>
                  <Button kecil jenis="teks" testId={`interco-remind-${a.id}`} title="Kirim pengingat ke Keuangan"
                    onClick={() => onRemind?.(a)}>Ingatkan</Button>
                  {/* PK-43 — satu nama dengan pop-up "Pelunasan Antar-PT" (glosarium KN_32) */}
                  <Button kecil jenis="biasa" testId={`interco-settle-${a.id}`} onClick={() => onNetting?.(a)}>Buat pelunasan</Button>
                </>
              )}
            </>
          )} />
      </section>
    </div>
  );
}

/** M35 — "Buat Pelunasan" (dulu di kepala layar bersama tiga tombol lain) = tombol buat daftar pelunasan ini. */
export function SettlementsPanel({ rows, focusId = "", onCreate, onChanged, loading = false }) {
  const { labelOf } = usePaymentMethods("keluar");
  // Pelunasan yang dituju tautan dokumen ditaruh paling atas supaya selalu ada di halaman pertama.
  const urut = focusId ? [...rows].sort((a, b) => (b.id === focusId) - (a.id === focusId)) : rows;
  const srch = useListSearch(urut, null, { testId: "interco-set", placeholder: "Cari nomor atau PT" });
  return (
    <div className="space-y-2">
      <ListToolbar testId="interco-set-toolbar" count={`${srch.shown.length} pelunasan`}
        actions={onCreate && <Button jenis="utama" icon={Plus} testId="interco-open-settle-btn" onClick={onCreate}>Buat pelunasan</Button>}>
        {srch.searchBox}
      </ListToolbar>
      <ResponsiveTable halaman={false} testId="interco-settlements-table" rows={srch.pageRows} rowTestId={(s) => `interco-set-${s.id}`}
        rowClassName={(s) => (s.id === focusId ? "row-focus" : "")} what="pelunasan" loading={loading}
        filtered={Boolean(srch.q.trim())} onReset={() => srch.setQ("")}
        empty={srch.q.trim() ? "Tidak ada pelunasan yang cocok dengan pencarian." : "Belum ada pelunasan antar-PT."}
        columns={[
          { key: "number", header: "Nomor", mobile: "title" },
          { key: "settle_date", header: "Tanggal", render: (s) => fmtDate(s.settle_date) },
          { key: "payer_entity_name", header: "Pembayar", mobile: "subtitle" },
          { key: "payee_entity_name", header: "Penerima" },
          { key: "kind", header: "Jenis", mobile: "badge", render: (s) => (s.kind === "refund"
            ? <StatusBadge tone="warning" icon="none" label="Dana kembali" testId={`interco-set-refund-${s.id}`} /> : "Pelunasan") },
          { key: "method", header: "Cara bayar", render: (s) => (s.method === "netting" ? "Saling hapus" : labelOf(s.method)) },
          { key: "status", header: "Keadaan", render: (s) => (s.status === "cancelled" ? <StatusBadge status="cancelled" label="Dibatalkan" testId={`interco-set-batal-${s.id}`} /> : s.status === "posted" ? "Tercatat" : "Belum selesai") },
          { key: "total_applied", header: "Nilai (Rp)", align: "right", mobile: "amount", render: (s) => <Angka v={s.total_applied} tebal /> },
        ]}
        actions={(s) => (s.status === "posted" ? <BatalkanUang jenis="pelunasan_antar_pt" docId={s.id} label={s.kind === "refund" ? "Batalkan pengembalian" : "Batalkan pelunasan"} onDone={onChanged} /> : null)} />
      {srch.pager}
    </div>
  );
}
