/**
 * MakloonYieldRulesView (G5-D, MK-5; tambahan pemilik 3 "rumus bisa di set, beda per artikel dan supplier"; O12-1) —
 * tab Master Pembelian › Aturan Hasil Makloon: susut, barang sisa, dan hasil per satuan per tahap, boleh dipersempit per
 * artikel hasil dan/atau per mitra, bertanggal mulai berlaku. Kontrak mitra tetap menimpa (urutan sumber diatur di
 * Pusat Pengaturan › Pembelian, makloon & tagihan pemasok › Makloon: susut & hasil). Kolom "Hasil nyata" = susut nyata
 * penerimaan N bulan terakhir (pembanding, tidak mengubah estimasi).
 *
 * Pola UI 04 §2.A: kepala satu baris + ?, bilah daftar (cari · tahap · tampilkan riwayat · jumlah · + Aturan), tabel
 * berhalaman. Lihat: `makloon.view` atau `makloon_order.view`; ubah: `makloon.configure`.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Loader2, Scale } from "lucide-react";
import { ListToolbar, PageHeader, SearchInput } from "../../../components/ListPageParts";
import { usePtBelumDipilih } from "../../../components/EntityGatedButton";
import KNSelect from "../../../components/KNSelect";
import ErrorNotice from "../../../components/ErrorNotice";
import PagedRows from "@/components/PagedRows";
import StatusBadge from "../../../components/StatusBadge";
import { askReason } from "../../../services/confirmService";
import { can } from "../../../config/roles";
import { formatDate, formatQty } from "../../../utils/formatters";
import { cancelYieldRule, fetchStages, fetchYieldRules, STATUS_BERLAKU, TINGKAT_LABEL } from "./makloonApi";
import MakloonYieldRuleModal from "./MakloonYieldRuleModal";

const pct = (v) => (v == null ? "—" : `${formatQty(v)}%`);

function Pembanding({ p }) {
  if (!p) return <span className="text-fs-12 text-kn-text-2">belum ada penerimaan</span>;
  if (p.susut_nyata_pct == null) {
    return <span className="text-fs-12">{(p.per_satuan || []).map((x) => `${pct(x.susut_nyata_pct)} (${x.satuan})`).join(" · ")}</span>;
  }
  return <span>{pct(p.susut_nyata_pct)} <span className="text-fs-12 text-kn-text-2">· {p.langkah} langkah</span></span>;
}

export default function MakloonYieldRulesView({ currentUser, selectedEntity }) {
  const bolehUbah = can(currentUser?.permissions, "makloon", "configure");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [cari, setCari] = useState("");
  const [tahap, setTahap] = useState("");
  const [riwayat, setRiwayat] = useState(false);
  const [tahapOpsi, setTahapOpsi] = useState([]);
  const [form, setForm] = useState(null);   // {awal} | null
  const [msg, setMsg] = useState("");
  useEffect(() => { const t = setTimeout(() => setCari(search.trim()), 300); return () => clearTimeout(t); }, [search]);
  useEffect(() => {
    fetchStages().then((rows) => setTahapOpsi((rows || []).filter((s) => (s.kind || "makloon") === "makloon"
      && s.changes_stage !== false).map((s) => ({ value: s.value, label: s.label || s.value })))).catch(() => {});
  }, []);
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = { page_size: 200 };
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
      if (cari) params.q = cari;
      if (tahap) params.stage_code = tahap;
      if (riwayat) params.semua_versi = true;
      setData(await fetchYieldRules(params));
      setError("");
    } catch (e) {
      setError(e.response?.data?.detail || "Aturan hasil gagal dimuat.");
    } finally { setLoading(false); }
  }, [selectedEntity, cari, tahap, riwayat]);
  useEffect(() => { load(); }, [load]);
  const rows = data?.items || [];
  const semuaPt = usePtBelumDipilih(selectedEntity || "all");   // akun gudang: PT utamanya
  const batal = async (r) => {
    const alasan = await askReason({
      title: "Batalkan versi aturan?",
      message: `Versi ${r.stage_label} · ${r.artikel_nama || "semua artikel"} · ${r.makloon_name || "semua mitra"} yang akan `
        + `berlaku ${formatDate(r.berlaku_dari)} dibatalkan. Versi yang sedang berlaku tetap dipakai.`,
      reasonLabel: "Alasan", confirmLabel: "Batalkan versi", cancelLabel: "Kembali",
    });
    if (alasan === null) return;
    try { await cancelYieldRule(r.id, alasan); setMsg("Versi mendatang dibatalkan."); load(); }
    catch (e) { setError(e.response?.data?.detail || "Versi gagal dibatalkan."); }
  };
  const tombolBuat = useMemo(() => (bolehUbah ? (
    <button type="button" className="primary-button btn-sm" data-testid="yield-rules-add" disabled={semuaPt}
      title={semuaPt ? "Pilih satu PT di bilah atas untuk menambah aturan" : undefined}
      onClick={() => setForm({ awal: null })}>+ Aturan</button>
  ) : null), [bolehUbah, semuaPt]);

  return (
    <div data-testid="makloon-yield-rules-view" className="view-container">
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="yield-rules-error" />
      <PageHeader icon={Scale} title={<span data-testid="yield-rules-title">Aturan Hasil Makloon</span>}
        help={"Susut, barang sisa, dan hasil per satuan bahan tiap tahap makloon. Aturan tahap berlaku untuk semua artikel dan "
          + "mitra; aturan artikel, mitra, atau artikel × mitra lebih spesifik dan menimpanya. Kontrak mitra yang mencantumkan "
          + "susut tetap menimpa (urutan sumber di Pusat Pengaturan › Makloon: susut & hasil). Perubahan berlaku sejak tanggal "
          + "mulai untuk SPK baru; SPK yang sudah dibuat tidak berubah. Hasil nyata = susut penerimaan beberapa bulan terakhir."} />
      {msg && <p className="mb-2 text-fs-12 text-kn-success-text" data-testid="yield-rules-msg">{msg}</p>}
      <ListToolbar testId="yield-rules-filters" count={`${data?.total ?? 0} aturan`} actions={tombolBuat}>
        <SearchInput testId="yield-rules-search" placeholder="Cari tahap / artikel / mitra…" value={search}
          onChange={setSearch} className="min-w-[220px] flex-1 sm:max-w-[320px]" />
        <KNSelect data-testid="yield-rules-stage" aria-label="Tahap" value={tahap} onValueChange={(v) => setTahap(v || "")}
          className="!h-auto !w-auto min-w-[180px] rounded-lg border border-kn-field-border bg-white !px-2 !py-1.5 text-fs-13"
          options={[{ value: "", label: "Semua tahap" }, ...tahapOpsi]} />
        <KNSelect data-testid="yield-rules-versi" aria-label="Versi" value={riwayat ? "semua" : "berlaku"}
          onValueChange={(v) => setRiwayat(v === "semua")}
          className="!h-auto !w-auto min-w-[200px] rounded-lg border border-kn-field-border bg-white !px-2 !py-1.5 text-fs-13"
          options={[{ value: "berlaku", label: "Berlaku & mendatang" }, { value: "semua", label: "Semua versi (riwayat)" }]} />
      </ListToolbar>
      {loading && !data ? (
        <div className="loading-state"><Loader2 size={22} className="spin" /><p>Memuat aturan hasil…</p></div>
      ) : rows.length === 0 ? (
        <div className="empty-state" data-testid="yield-rules-empty">
          <Scale size={30} style={{ opacity: 0.3 }} />
          <p className="font-semibold">{cari || tahap ? "Tidak ada aturan yang cocok dengan saringan ini."
            : "Belum ada aturan hasil. Estimasi memakai kontrak mitra, resep, atau susut standar PT."}</p>
        </div>
      ) : (
        <div className="table-container">
          <table className="data-table" style={{ minWidth: 980 }} data-testid="yield-rules-table">
            <thead>
              <tr><th>Tahap · berlaku untuk</th><th className="text-right">Susut</th><th className="text-right">Sisa</th>
                <th className="text-right">Hasil / satuan</th><th>Berlaku</th><th>Hasil nyata (pembanding)</th>
                <th className="text-right">Aksi</th></tr>
            </thead>
            <tbody>
              <PagedRows rows={rows} testId="yield-rules-pager">{(r) => {
                const st = STATUS_BERLAKU[r.status_berlaku] || STATUS_BERLAKU.berlaku;
                return (
                  <tr key={r.id} data-testid={`yield-rule-row-${r.id}`}>
                    <td className="max-w-[340px]">
                      <p className="truncate font-semibold">{r.stage_label}</p>
                      <p className="text-fs-12 text-kn-text-2" data-testid={`yield-rule-tingkat-${r.id}`}>
                        {TINGKAT_LABEL[r.tingkat] || r.tingkat}
                        {r.artikel_nama ? ` · ${r.artikel_nama}` : ""}{r.makloon_name ? ` · ${r.makloon_name}` : ""}</p>
                      {r.alasan && <p className="truncate text-fs-12 text-kn-text-2" title={r.alasan}>{r.alasan}</p>}
                    </td>
                    <td className="text-right tabular-nums font-semibold">{r.aktif === false ? "—" : pct(r.susut_pct)}</td>
                    <td className="text-right tabular-nums">{r.aktif === false ? "—" : pct(r.sisa_pct)}</td>
                    <td className="text-right tabular-nums">{r.yield_factor ? formatQty(r.yield_factor) : "gramasi × lebar"}</td>
                    <td className="whitespace-nowrap">
                      <StatusBadge tone={st.tone} label={r.aktif === false && r.status_berlaku !== "dibatalkan" ? "Diakhiri" : st.label}
                        testId={`yield-rule-status-${r.id}`} />
                      <p className="text-fs-12 text-kn-text-2">sejak {formatDate(r.berlaku_dari)}{r.created_by ? ` · ${r.created_by}` : ""}</p>
                    </td>
                    <td data-testid={`yield-rule-nyata-${r.id}`}><Pembanding p={r.pembanding} /></td>
                    <td className="text-right">
                      <div className="flex flex-wrap items-center justify-end gap-1.5">
                        {bolehUbah && !semuaPt && r.status_berlaku === "berlaku" && (
                          <button type="button" className="secondary-button btn-sm" data-testid={`yield-rule-versi-${r.id}`}
                            onClick={() => setForm({ awal: r })}>Versi baru</button>
                        )}
                        {bolehUbah && r.status_berlaku === "mendatang" && (
                          <button type="button" className="link-button" data-testid={`yield-rule-batal-${r.id}`}
                            onClick={() => batal(r)}>Batalkan</button>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              }}</PagedRows>
            </tbody>
          </table>
        </div>
      )}
      {form && (
        <MakloonYieldRuleModal awal={form.awal} hariIni={data?.hari_ini} onClose={() => setForm(null)}
          onDone={() => { setForm(null); setMsg("Aturan hasil tersimpan."); load(); }} />
      )}
    </div>
  );
}
