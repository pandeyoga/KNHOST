/**
 * UangMukaTerbukaView — Kas & Bank bagian 4 (Tugas 4b) · Keuangan › Kas & Bank › Kas Kecil › bagian **Uang muka
 * terbuka** (chip; spesifikasi §5.5, §5.6). Baca saja, per PT: `GET /api/uang-muka/terbuka?entity_id=` (izin `cash.view`).
 *
 *  · **Saldo akun vs daftar** — per akun uang muka: saldo buku, jumlah daftar uang muka terbuka, selisih + keterangan
 *    server (1-1400 juga memuat biaya dibayar dimuka; PT yang belum memindah: 1-1400 masih memuat uang muka pemasok).
 *  · **Uang muka karyawan** — PD yang uangnya masih di tangan pemegang (dicairkan belum LPJ, atau sisa LPJ yang belum
 *    kembali): pemegang, nomor PD, keperluan, dicairkan, sudah di-LPJ, sisa di tangan, tenggat LPJ; jumlah per pemegang.
 *  · **Uang muka pemasok** — buku pembantu per pemasok (`TabelPemasok`, bentuk sama dengan alat pindah saldo) +
 *    keterangan kartu pemasok.
 *  · G5 perbaikan akhir (T4 M1) — **Uang muka & jaminan vendor biaya** (kolam biaya, akun 1-1420): buku pembantu per
 *    vendor non-produk, tampil bila server mengirim baris akunnya (PT memakai tagihan biaya atau saldonya tidak nol).
 *  · Tautan **Pindah saldo uang muka pemasok** (tab tersembunyi `uang-muka-pemasok`) untuk pemegang Akuntansi tingkat
 *    kelola — tempat Finance memisah uang muka pemasok PT ini dari 1-1400.
 * Nomor PD = `DocLink` jenis `cash_advance` (pola UI §1 butir 8; jenis itu belum di registri pratinjau → teks biasa).
 * "Semua PT" → petunjuk memilih PT (server menolak "Semua PT"). Muat bertumpuk: hanya jawaban permintaan terakhir.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { ExternalLink, HandCoins, RefreshCw } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import DocLink from "../documents/preview/DocLink";
import { can } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatDate } from "../../utils/formatters";
import { KeteranganKartu, TabelPemasok } from "../finance/cutover/PindahUangMukaParts";
import { TenggatBadge, tenggatLencana } from "./pettyCashShared";

const rp = (v) => formatCurrency(Number(v) || 0);
const ada = (v) => Math.abs(Number(v) || 0) >= 0.005;
/** Isi akun (`akun[].isi` server) → kata. */
const ISI = { karyawan: "uang muka karyawan", pemasok: "uang muka pemasok",
  vendor_biaya: "uang muka & jaminan vendor biaya" };   // G5 perbaikan akhir (T4 M1) — kolam biaya 1-1420
export const isiAkun = (isi) => (isi || []).map((x) => ISI[x] || x).join(" + ");

export default function UangMukaTerbukaView({ currentUser, selectedEntity }) {
  const perms = currentUser?.permissions;
  const { go, canOpen } = useAppNav();
  const scoped = Boolean(selectedEntity) && selectedEntity !== "all";
  const bolehPindah = can(perms, "accounting", "manage") && canOpen("uang-muka-pemasok");
  const [data, setData] = useState(null);
  const [state, setState] = useState("memuat");   // memuat | siap | galat
  const [err, setErr] = useState("");
  const muatKe = useRef(0);

  const load = useCallback(async () => {
    if (!scoped) return;
    const ke = ++muatKe.current;
    setState("memuat");
    try {
      const r = await axios.get(`${API}/uang-muka/terbuka`, { params: { entity_id: selectedEntity } });
      if (ke !== muatKe.current) return;
      setData(r.data || null);
      setErr("");
      setState("siap");
    } catch (e) {
      if (ke !== muatKe.current) return;
      setData(null);
      setErr(apiErrorText(e, "Uang muka terbuka belum bisa dimuat."));
      setState("galat");
    }
  }, [scoped, selectedEntity]);
  useEffect(() => { setData(null); }, [selectedEntity]);
  useEffect(() => { load(); }, [load]);

  const kepala = (
    <div className="section-head">
      <div className="flex min-w-0 items-center gap-2">
        <HandCoins size={15} aria-hidden="true" className="text-kn-action" />
        <h2 data-testid="umt-title">Uang muka terbuka</h2>
      </div>
      {scoped && (
        <div className="flex items-center gap-2">
          {bolehPindah && (
            <button type="button" className="link-button whitespace-nowrap text-fs-13" data-testid="umt-open-cutover"
              onClick={() => go("uang-muka-pemasok")}>
              Pindah saldo uang muka pemasok <ExternalLink size={12} aria-hidden="true" className="inline" />
            </button>
          )}
          <button type="button" className="icon-button" aria-label="Muat ulang" title="Muat ulang" data-testid="umt-refresh"
            onClick={load}><RefreshCw size={14} className={state === "memuat" ? "animate-spin" : ""} /></button>
        </div>
      )}
    </div>
  );
  if (!scoped) {
    return (
      <section className="section-card" data-testid="umt-view">
        {kepala}
        <p className="section-body text-fs-13 text-kn-text-2" data-testid="umt-pick-entity">
          Pilih satu PT di kanan atas untuk melihat uang muka terbuka dan saldo akunnya.
        </p>
      </section>
    );
  }

  return (
    <div className="grid gap-3" data-testid="umt-view">
      <section className="section-card">
        {kepala}
        <div className="section-body grid gap-2">
          {state === "galat" && <ErrorNotice testId="umt-error" message={err} onRetry={load} />}
          {state === "memuat" && !data && <p className="text-fs-13 text-kn-text-2" role="status" data-testid="umt-loading">Memuat uang muka terbuka…</p>}
          {data && (
            <>
              <p className="text-fs-13 text-kn-text" data-testid="umt-mode">
                {data.pemasok_pindah
                  ? `${data.pt} memakai akun uang muka pemasok ${data.pemasok.akun} sejak ${formatDate(data.aktif_sejak)}.`
                  : `${data.pt} belum memisah uang muka pemasok — akun ${data.karyawan.akun} memuat uang muka karyawan dan pemasok.`}
              </p>
              <TabelAkunDaftar akun={data.akun || []} />
            </>
          )}
        </div>
      </section>
      {data && (
        <>
          <section className="section-card" data-testid="umt-sec-employee">
            <div className="section-head"><h2>Uang muka karyawan</h2>
              <span className="text-fs-12 text-kn-text-2">akun {data.karyawan.akun}</span></div>
            <div className="section-body"><TabelKaryawan kelompok={data.karyawan.pemegang || []} total={data.karyawan.total}
              perms={perms} /></div>
          </section>
          <section className="section-card" data-testid="umt-sec-supplier">
            <div className="section-head"><h2>Uang muka pemasok</h2>
              <span className="text-fs-12 text-kn-text-2">akun {data.pemasok.akun}</span></div>
            <div className="section-body grid gap-2">
              <TabelPemasok baris={data.pemasok.baris || []} total={data.pemasok.total} perms={perms} testId="umt-supplier"
                kosong="Tidak ada uang muka pemasok yang terbuka di PT ini." />
              <KeteranganKartu info={data.pemasok.advance_balance_info || []} testId="umt-card-info" />
            </div>
          </section>
          {(data.akun || []).some((a) => (a.isi || []).includes("vendor_biaya")) && data.vendor_biaya && (
            <section className="section-card" data-testid="umt-sec-vendor-biaya">
              <div className="section-head"><h2>Uang muka &amp; jaminan vendor biaya</h2>
                <span className="text-fs-12 text-kn-text-2">akun {data.vendor_biaya.akun}</span></div>
              <div className="section-body">
                <TabelPemasok baris={data.vendor_biaya.baris || []} total={data.vendor_biaya.total} perms={perms}
                  testId="umt-vendor-biaya" kosong="Tidak ada uang muka atau jaminan vendor biaya yang terbuka di PT ini." />
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}

/** Per akun: saldo buku vs daftar uang muka terbuka; selisih ditonjolkan + keterangan server di bawahnya. */
function TabelAkunDaftar({ akun }) {
  if (!akun.length) return null;
  return (
    <div className="overflow-x-auto">
      <table className="data-table head-wrap w-full" data-testid="umt-accounts">
        <thead><tr><th>Akun</th><th className="text-right">Saldo buku</th><th className="text-right">Daftar uang muka terbuka</th>
          <th className="text-right">Selisih</th></tr></thead>
        <tbody>
          {akun.map((a) => (
            <tr key={a.akun} data-testid={`umt-account-${a.akun}`}>
              <td className="min-w-[220px]">
                <span className="font-mono">{a.akun}</span>{a.nama ? ` · ${a.nama}` : ""}
                <span className="block text-fs-12 text-kn-text-2">{isiAkun(a.isi)}</span>
                {a.keterangan && <span className="block text-fs-12 text-kn-text-2" data-testid={`umt-account-note-${a.akun}`}>{a.keterangan}</span>}
              </td>
              <td className="text-right tabular-nums">{rp(a.saldo)}</td>
              <td className="text-right tabular-nums">{rp(a.daftar)}</td>
              <td className={`text-right tabular-nums ${ada(a.selisih) ? "font-semibold text-kn-warning-text" : "text-kn-text-2"}`}
                data-testid={`umt-account-diff-${a.akun}`}>{ada(a.selisih) ? rp(a.selisih) : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** PD terbuka per pemegang; pemegang dengan lebih dari satu PD mendapat baris jumlah. */
function TabelKaryawan({ kelompok, total, perms }) {
  if (!kelompok.length) return <p className="text-fs-13 text-kn-text-2" data-testid="umt-employee-empty">Tidak ada uang muka karyawan yang terbuka di PT ini.</p>;
  const jumlahPd = kelompok.reduce((n, g) => n + (g.pd || []).length, 0);
  return (
    <div className="overflow-x-auto">
      <table className="data-table head-wrap w-full" data-testid="umt-employee">
        <thead><tr><th>Pemegang</th><th>PD</th><th>Keperluan</th><th className="text-right">Dicairkan</th>
          <th className="text-right">Sudah di-LPJ</th><th className="text-right">Sisa di tangan</th><th>Tenggat LPJ</th></tr></thead>
        <tbody>
          {kelompok.map((g) => (
            <GrupPemegang key={`${g.pemegang?.jenis}-${g.pemegang?.id || g.pemegang?.nama}`} g={g} perms={perms} />
          ))}
        </tbody>
        <tfoot><tr>
          <td className="font-semibold" colSpan={5}>Jumlah ({jumlahPd} PD, {kelompok.length} pemegang)</td>
          <td className="text-right font-semibold tabular-nums" data-testid="umt-employee-total">{rp(total)}</td><td />
        </tr></tfoot>
      </table>
    </div>
  );
}

function GrupPemegang({ g, perms }) {
  const pd = g.pd || [];
  const nama = g.pemegang?.nama || "—";
  return (
    <>
      {pd.map((p, i) => (
        <tr key={p.id} data-testid={`umt-pd-${p.id}`}>
          <td className="min-w-[140px] font-semibold">{i === 0 ? nama : ""}</td>
          <td className="whitespace-nowrap">
            <DocLink docType="cash_advance" docId={p.id} number={p.number} perms={perms} testId={`umt-pd-number-${p.id}`} />
            {p.lpj_number && <span className="block text-fs-12 text-kn-text-2">{p.lpj_number}</span>}
          </td>
          <td className="max-w-[200px] truncate" title={p.kegiatan}>{p.kegiatan || "—"}</td>
          <td className="text-right tabular-nums">{rp(p.dicairkan)}</td>
          <td className="text-right tabular-nums">{ada(p.dipertanggungjawabkan) ? rp(p.dipertanggungjawabkan) : "—"}</td>
          <td className="text-right font-semibold tabular-nums" data-testid={`umt-pd-sisa-${p.id}`}>{rp(p.sisa)}</td>
          <td className="whitespace-nowrap" data-testid={`umt-pd-tenggat-${p.id}`}>
            {/* Lencana tenggat = pembaca yang sama dengan daftar Kas Kecil (`tenggat_status` server); tanpa status → tanggal. */}
            {p.lpj_number ? "LPJ terjurnal — sisa belum kembali"
              : tenggatLencana(p) ? <TenggatBadge row={p} />
                : (p.lpj_jatuh_tempo ? formatDate(p.lpj_jatuh_tempo) : "—")}
          </td>
        </tr>
      ))}
      {pd.length > 1 && (
        <tr data-testid={`umt-holder-total-${g.pemegang?.id || nama}`}>
          <td className="text-fs-12 text-kn-text-2" colSpan={5}>Jumlah {nama}</td>
          <td className="text-right font-semibold tabular-nums">{rp(g.total)}</td><td />
        </tr>
      )}
    </>
  );
}
