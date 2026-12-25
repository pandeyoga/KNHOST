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
import { Plus, Scale } from "lucide-react";
import { ListToolbar, PageHeader, SearchInput } from "../../../components/ListPageParts";
import { usePtBelumDipilih } from "../../../components/EntityGatedButton";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import ResponsiveTable from "../../../components/ResponsiveTable";
import usePagedRows from "../../../hooks/usePagedRows";
import StatusBadge from "../../../components/StatusBadge";
import { askReason } from "../../../services/confirmService";
import { can } from "../../../config/roles";
import { formatDate, formatQty } from "../../../utils/formatters";
import { cancelYieldRule, fetchStages, fetchYieldRules, STATUS_BERLAKU, TINGKAT_LABEL } from "./makloonApi";
import MakloonYieldRuleModal from "./MakloonYieldRuleModal";

const pct = (v) => (v == null ? "—" : `${formatQty(v)}%`);

function Pembanding({ p }) {
  if (!p) return <span className="text-kn-text-2">belum ada penerimaan</span>;
  if (p.susut_nyata_pct == null) {
    return <span>{(p.per_satuan || []).map((x) => `${pct(x.susut_nyata_pct)} (${x.satuan})`).join(", ")}</span>;
  }
  return <span title={`Dari ${p.langkah} langkah yang sudah diterima`}>{pct(p.susut_nyata_pct)}</span>;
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
  const { pageRows, pager } = usePagedRows(rows, { testId: "yield-rules-pager" });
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
    <Button jenis="utama" icon={Plus} testId="yield-rules-add" disabled={semuaPt}
      title={semuaPt ? "Pilih satu PT di bilah atas untuk menambah aturan" : undefined} onClick={() => setForm({ awal: null })}>Tambah aturan</Button>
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
        <FilterSelect testId="yield-rules-stage" ariaLabel="Tahap" value={tahap} onChange={(v) => setTahap(v || "")}
          options={[{ key: "", label: "Semua tahap" }, ...tahapOpsi.map((o) => ({ key: o.value, label: o.label }))]} />
        <FilterSelect testId="yield-rules-versi" ariaLabel="Versi" value={riwayat ? "semua" : "berlaku"} onChange={(v) => setRiwayat(v === "semua")}
          options={[{ key: "berlaku", label: "Berlaku dan mendatang" }, { key: "semua", label: "Semua versi" }]} />
      </ListToolbar>
      <ResponsiveTable testId="yield-rules-table" rows={pageRows} rowTestId={(r) => `yield-rule-row-${r.id}`} loading={loading && !data} what="aturan"
        footer={pager} empty={<span data-testid="yield-rules-empty">{cari || tahap ? "Tidak ada aturan yang cocok dengan saringan ini."
          : "Belum ada aturan hasil. Perkiraan memakai kontrak mitra, resep, atau susut standar PT."}</span>}
        columns={[
          { key: "stage_label", header: "Tahap", mobile: "title", render: (r) => <b>{r.stage_label}</b> },
          { key: "tingkat", header: "Berlaku untuk", mobile: "subtitle", lebar: 240, render: (r) => (
            <>
              <span data-testid={`yield-rule-tingkat-${r.id}`}>{[TINGKAT_LABEL[r.tingkat] || r.tingkat, r.artikel_nama, r.makloon_name].filter(Boolean).join(", ")}</span>
              {r.alasan && <span className="block truncate text-fs-12 text-kn-text-2" title={r.alasan}>{r.alasan}</span>}
            </>) },
          { key: "susut_pct", header: "Susut", align: "right", mobile: "amount", render: (r) => (r.aktif === false ? null : <b>{pct(r.susut_pct)}</b>) },
          { key: "sisa_pct", header: "Sisa", align: "right", render: (r) => (r.aktif === false ? null : pct(r.sisa_pct)) },
          { key: "yield_factor", header: "Hasil per satuan", align: "right", render: (r) => (r.yield_factor ? formatQty(r.yield_factor) : "gramasi × lebar") },
          { key: "berlaku_dari", header: "Mulai", render: (r) => <>
            {formatDate(r.berlaku_dari)}
            {r.created_by && <span className="block text-fs-12 text-kn-text-2">oleh {r.created_by}</span>}
          </> },
          { key: "status_berlaku", header: "Status", mobile: "badge", render: (r) => {
            const st = STATUS_BERLAKU[r.status_berlaku] || STATUS_BERLAKU.berlaku;
            return <StatusBadge tone={st.tone} testId={`yield-rule-status-${r.id}`}
              label={r.aktif === false && r.status_berlaku !== "dibatalkan" ? "Diakhiri" : st.label} />;
          } },
          { key: "nyata", header: "Hasil nyata", align: "right", render: (r) => <span data-testid={`yield-rule-nyata-${r.id}`}><Pembanding p={r.pembanding} /></span> },
        ]}
        actions={(r) => (bolehUbah && !semuaPt && r.status_berlaku === "berlaku"
          ? <Button kecil testId={`yield-rule-versi-${r.id}`} onClick={() => setForm({ awal: r })}>Versi baru</Button>
          : bolehUbah && r.status_berlaku === "mendatang"
            ? <Button kecil testId={`yield-rule-batal-${r.id}`} onClick={() => batal(r)}>Batalkan</Button> : null)} />
      {form && (
        <MakloonYieldRuleModal awal={form.awal} hariIni={data?.hari_ini} onClose={() => setForm(null)}
          onDone={() => { setForm(null); setMsg("Aturan hasil tersimpan."); load(); }} />
      )}
    </div>
  );
}
