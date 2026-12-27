/**
 * PindahSaldoTables — Kas & Bank bagian 1 (Tugas 6): tabel pratinjau pindah saldo kas per PT (spesifikasi §5.3 butir 1).
 * Hanya-baca, dari `GET /api/kas-per-rekening/{entity_id}/pratinjau`: per rekening akun tujuan (sub-akun yang akan
 * dibuat atau akun bagan PT pilihan), saldo buku kas, akun asal saldo, selisih; kas lama tanpa rekening; akun kas lama
 * (saldo · dipindah · sisa); baris jurnal yang akan dibuat. Dipakai layar Akun per rekening dan pop-up Setujui.
 *
 * PT yang sudah aktif (`pv.aktif`, tinjauan akhir I1): keadaan SESUDAH pindah — per rekening saldo akun rekening vs
 * saldo buku kasnya (selisih = akun − buku kas, pemeriksa "saldo per rekening = buku kas"), angka yang dipindah saat
 * disetujui; akun kas lama = saldo sekarang. Kolom "Dipindah dari" / "Sisa" (hitungan pindah) tidak dipakai di sana.
 */
import ResponsiveTable from "../../../components/ResponsiveTable";
import EmptyState from "../../../components/EmptyState";
import { formatCurrency } from "../../../utils/formatters";
import { jenisKas } from "./cutoverShared";

const rp = (v) => formatCurrency(Number(v) || 0);

export function AkunTujuan({ r }) {
  return (
    <span className="whitespace-normal" data-testid={`ps-target-${r.id}`}>
      <span className="font-mono">{r.akun_tujuan}</span>{r.akun_tujuan_nama ? ` · ${r.akun_tujuan_nama}` : ""}
      {r.akun_tujuan_baru && <span className="block text-fs-12 text-kn-text-2">sub-akun baru, dibuat saat disiapkan</span>}
    </span>
  );
}

function DaftarAsal({ asal }) {
  if (!(asal || []).length) return <span className="text-kn-text-2">—</span>;
  return (
    <ul className="grid gap-0.5 whitespace-normal">
      {asal.map((a) => (
        <li key={a.akun} className="text-fs-12">
          <span className="font-mono">{a.akun}</span>{a.nama ? ` ${a.nama}` : ""} · <span className="tabular-nums">{rp(a.jumlah)}</span>
        </li>
      ))}
    </ul>
  );
}

function Selisih({ r, testId }) {
  const selisih = Number(r.selisih) || 0;
  const ada = Math.abs(selisih) >= 0.005;
  return (
    <span className={`tabular-nums ${ada ? "font-semibold text-kn-warning-text" : "text-kn-text-2"}`} data-testid={`${testId}-diff-${r.id}`}>
      {ada ? rp(selisih) : "—"}
    </span>
  );
}

export function TabelRekening({ pv, testId = "ps-accounts" }) {
  const rows = pv?.rekening || [];
  if (!rows.length) return <p className="text-fs-13 text-kn-text-2" data-testid={`${testId}-empty`}>PT ini belum punya rekening.</p>;
  const aktif = Boolean(pv?.aktif);
  return (
    <ResponsiveTable testId={testId} rows={rows} rowTestId={(r) => `${testId}-row-${r.id}`} what="rekening" columns={[
      { key: "nama", header: "Rekening", mobile: "title", lebar: 220, render: (r) => <span className="font-semibold">{r.nama}</span> },
      { key: "jenis", header: "Jenis", mobile: "subtitle", render: (r) => `${jenisKas(r.cash_type)}${r.aktif === false ? " · nonaktif" : ""}` },
      { key: "tujuan", header: aktif ? "Akun buku besar" : "Akun buku besar tujuan", wrap: true, render: (r) => (aktif && !r.akun_tujuan
        ? <span className="text-kn-text-2" data-testid={`ps-target-${r.id}`}>Belum punya akun rekening</span> : <AkunTujuan r={r} />) },
      aktif && { key: "saldo_akun", header: "Saldo akun", align: "right",
        render: (r) => <span className="tabular-nums" data-testid={`${testId}-gl-${r.id}`}>{rp(r.saldo_akun_tujuan)}</span> },
      { key: "saldo_buku", header: "Saldo buku kas", align: "right", mobile: "amount", render: (r) => <span className="tabular-nums">{rp(r.saldo_buku)}</span> },
      { key: "asal", header: aktif ? "Dipindah saat disetujui" : "Dipindah dari", wrap: true, render: (r) => <DaftarAsal asal={r.asal} /> },
      { key: "selisih", header: aktif ? "Selisih akun − buku kas" : "Selisih", align: "right", render: (r) => <Selisih r={r} testId={testId} /> },
    ]} />
  );
}

/** Kas lama tanpa rekening: ikut rekening tunggal jenisnya, atau tetap di akun kas lama (disebut terang-terangan). */
export function KasTanpaRekening({ pv }) {
  const k = pv?.kas_tanpa_rekening || {};
  const tunggal = k.tunggal || [];
  const tetap = Number(k.tetap) || 0;
  if (!tunggal.length && Math.abs(tetap) < 0.005) return null;
  return (
    <ul className="grid gap-1 text-fs-13" data-testid="ps-unlinked">
      {tunggal.map((t) => (
        <li key={t.cash_type} data-testid={`ps-unlinked-sole-${t.cash_type}`}>
          {t.jumlah_kas} kas lama {jenisKas(t.cash_type).toLowerCase()} tanpa rekening ({rp(t.jumlah)}) ikut rekening
          {" "}<b>{t.rekening_nama}</b> — satu-satunya rekening jenis itu; kasnya ditautkan ke rekening itu saat disetujui.
        </li>
      ))}
      {Math.abs(tetap) >= 0.005 && (
        <li data-testid="ps-unlinked-stay">
          <b className="tabular-nums">{rp(tetap)}</b> tetap di akun kas lama — kas lama tanpa rekening
          {(k.tetap_rincian || []).length > 0 && ` (${k.tetap_rincian.map((x) => `${jenisKas(x.cash_type).toLowerCase()} ${rp(x.jumlah)}, ${x.rekening_aktif} rekening aktif`).join("; ")})`}.
        </li>
      )}
    </ul>
  );
}

export function TabelAkunLama({ pv }) {
  const rows = pv?.akun_lama || [];
  if (!rows.length) return null;
  const aktif = Boolean(pv?.aktif);
  const uang = (key, header, mobile) => ({ key, header, mobile, align: "right", render: (a) => <span className="tabular-nums">{rp(a[key])}</span> });
  return (
    <div>
      <ResponsiveTable testId="ps-old-accounts" rows={rows} rowKey="akun" rowTestId={(a) => `ps-old-${a.akun}`} what="akun kas lama" columns={[
        { key: "akun", header: "Akun kas lama", mobile: "title", render: (a) => <><span className="font-mono">{a.akun}</span>{a.nama ? ` · ${a.nama}` : ""}</> },
        ...(aktif ? [uang("dipindah", "Dipindah saat disetujui"), uang("saldo", "Saldo sekarang", "amount")]
          : [uang("saldo", "Saldo", "amount"), uang("dipindah", "Dipindah"), uang("sisa", "Sisa")]),
      ]} />
      <p className="mt-1 text-fs-12 text-kn-text-2">{aktif
        ? "Saldo sekarang = kas yang dicatat tanpa dokumen kas rekening dan kas lama tanpa rekening; tetap di akun lama."
        : "Sisa = kas yang dicatat tanpa dokumen kas rekening; tetap di akun lama."}</p>
    </div>
  );
}

export function TabelJurnal({ pv }) {
  const rows = pv?.baris_jurnal || [];
  if (!rows.length) return <EmptyState compact testId="ps-journal-empty" title="Tidak ada saldo yang perlu dipindah." />;
  // Kas & Bank 4 — rencana jurnal pindah saldo uang muka pemasok tanpa keterangan per baris: kolomnya tidak dipasang kosong.
  const ket = rows.some((b) => b.description);
  return (
    <ResponsiveTable testId="ps-journal" rows={rows} rowKey={(b, i) => `${b.account_code}-${i}`} what="baris jurnal" columns={[
      { key: "akun", header: "Akun", mobile: "title", render: (b) => <><span className="font-mono">{b.account_code}</span>{b.account_name ? ` · ${b.account_name}` : ""}</> },
      ket && { key: "description", header: "Keterangan", mobile: "subtitle", wrap: true, render: (b) => b.description || "" },
      { key: "debit", header: "Debit", align: "right", render: (b) => (b.debit ? <span className="tabular-nums">{rp(b.debit)}</span> : "–") },
      { key: "credit", header: "Kredit", align: "right", render: (b) => (b.credit ? <span className="tabular-nums">{rp(b.credit)}</span> : "–") },
    ]} />
  );
}
