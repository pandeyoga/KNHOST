/**
 * MakloonWipView (G2-F, tambahan pemilik 4 + N10) — "Stok di Mitra": kain yang sedang di mitra makloon per mitra × SPK ×
 * tahap. Berapa yard/kg/roll di mitra mana, sejak kapan, untuk SPK apa, tenggatnya (lead time kontrak/mitra), progres &
 * janji kirim, perkiraan tiba hasil akhir, dan nilainya (bahan + jasa yang sudah diterima — hanya untuk pemegang izin lihat
 * HPP; server tidak mengirim angkanya tanpa izin itu). Tab di Gudang › Stok Barang (bukan halaman lepas).
 *
 * Kartu angka = saringan tenggat; satu baris = satu langkah di mitra. Aksi utama "Catat progres", selebihnya di titik tiga.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { GitBranch, History, Layers } from "lucide-react";
import Button from "../../../components/Button";
import FilterSelect from "../../../components/FilterSelect";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../../components/ListPageParts";
import SaringanPt from "../../../components/SaringanPt";
import { useEntityScope } from "../../../context/EntityScopeContext";
import ResponsiveTable from "../../../components/ResponsiveTable";
import RowMenu from "../../../components/RowMenu";
import usePagedRows from "../../../hooks/usePagedRows";
import LineFilter from "../../../components/LineFilter";
import EntityBadge from "../../../components/EntityBadge";
import ErrorNotice from "../../../components/ErrorNotice";
import DocLink from "../../documents/preview/DocLink";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import useViewPreset from "../../../hooks/useViewPreset";
import { formatCurrency, formatDate, formatQty } from "../../../utils/formatters";
import { fetchWip, TENGGAT_META } from "./makloonApi";
import MkoProgressHistory from "./MkoProgressHistory";
import MkoArticleChainPopup from "./MkoArticleChainPopup";
import MkoProgressModal from "./MkoProgressModal";
import MkoChainPopup from "./MkoChainPopup";

const URUT = [
  { key: "umur", label: "Paling lama di mitra" },
  { key: "tenggat", label: "Tenggat terdekat" },
  { key: "nilai", label: "Nilai terbesar" },
  { key: "mitra", label: "Nama mitra" },
];
const ETA_DASAR = { janji_mitra: "janji mitra", tenggat: "tenggat langkah akhir", dokumen: "tanggal dokumen",
  perkiraan_lead_time: "perkiraan lama kerja" };

function sisaTeks(r) {
  if (r.sisa_hari == null) return "";
  if (r.sisa_hari < 0) return `lewat ${-r.sisa_hari} hari`;
  return r.sisa_hari === 0 ? "hari ini" : `${r.sisa_hari} hari lagi`;
}

export default function MakloonWipView({ currentUser, selectedEntity }) {
  const { menuGudang } = useEntityScope() || {};
  const perms = currentUser?.permissions;
  const bolehCatat = can(perms, "makloon_order", "update");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [cari, setCari] = useState("");          // nilai cari yang dikirim (ditunda 300 ms)
  const [line, setLine] = useState("");
  // Tinjauan akhir G4 R-1 — dibuka dari kartu mitra ("Barang kita di mitra ini"): preset `{ mitra, mitraNama }` menjadi
  // saringan mitra SEJAK muatan pertama (tanpa muatan tak tersaring yang bisa datang belakangan).
  const presetAwal = useViewPreset("makloon-wip");
  const [mitra, setMitra] = useState(presetAwal?.mitra || "");
  const [tenggat, setTenggat] = useState("");
  const [urut, setUrut] = useState("umur");
  const [artikel, setArtikel] = useState("");
  const [mitraOpsi, setMitraOpsi] = useState(presetAwal?.mitra
    ? [{ key: presetAwal.mitra, label: presetAwal.mitraNama || "Mitra" }] : []);
  const [artikelOpsi, setArtikelOpsi] = useState([]);
  const [riwayat, setRiwayat] = useState(null);   // {mko_id, mko_number}
  const [rantaiArtikel, setRantaiArtikel] = useState(null);   // {id, label}
  const [progres, setProgres] = useState(null);   // baris yang dicatat progresnya
  const [rantai, setRantai] = useState(null);     // {mko_id, mko_number}

  useEffect(() => { const t = setTimeout(() => setCari(search.trim()), 300); return () => clearTimeout(t); }, [search]);
  useViewPreset("makloon-wip", (p) => {   // navigasi ber-preset baru saat layar sudah terbuka
    if (!p.mitra) return;
    setMitraOpsi((o) => (o.some((x) => x.key === p.mitra) ? o : [...o, { key: p.mitra, label: p.mitraNama || "Mitra" }]));
    setMitra(p.mitra);
  });

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = { sort: urut };
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;   // "Semua PT" = cakupan sesi
      if (line) params.line = line;
      if (cari) params.q = cari;
      if (mitra) params.makloon_id = mitra;
      if (tenggat) params.tenggat = tenggat;
      if (artikel) params.artikel = artikel;
      const j = await fetchWip(params);
      setData(j);
      if (!mitra) {
        setMitraOpsi((j.per_mitra || []).filter((m) => m.makloon_id)
          .map((m) => ({ key: m.makloon_id, label: m.makloon_name || "Mitra tanpa nama" })));
      }
      if (!artikel) {
        setArtikelOpsi((j.per_artikel || []).filter((a) => a.artikel_id)
          .map((a) => ({ key: a.artikel_id, label: a.artikel_nama || "Artikel tanpa nama" })));
      }
      setError("");
    } catch (e) {
      setError(e.response?.data?.detail || "Stok di mitra gagal dimuat.");
    } finally { setLoading(false); }
  }, [selectedEntity, line, cari, mitra, tenggat, urut, artikel]);
  useEffect(() => { load(); }, [load]);

  const rows = data?.items || [];
  const nilai = !!data?.nilai_terlihat;
  const rk = data?.ringkasan || {};
  const kartu = useMemo(() => [
    { k: "lewat", label: "Lewat tenggat", value: rk.lewat ?? 0, tone: "var(--kn-danger-text)" },
    { k: "mendekati", label: "Mendekati tenggat", value: rk.mendekati ?? 0, tone: "var(--kn-warning-text)" },
    { k: "aman", label: "Dalam tenggat", value: rk.aman ?? 0 },
    { k: "tanpa", label: "Tanpa tenggat", value: rk.tanpa ?? 0 },
  ].map(({ k, ...c }) => ({ ...c, testId: `wip-stat-${k}`, active: tenggat === k,
    onClick: () => setTenggat(tenggat !== k ? k : "") })), [rk, tenggat]);
  const disaring = !!(cari || mitra || tenggat || line || artikel);
  const kosongkan = () => { setSearch(""); setMitra(""); setTenggat(""); setLine(""); setArtikel(""); };
  const kunci = (r) => `${r.mko_id}-${r.seq}`;
  const hal = usePagedRows(rows, { testId: "wip-pager" });
  const jumlah = (list) => list.map((x) => `${formatQty(x.qty)} ${x.unit}`).join(", ");
  // Dua ringkasan bersusunan sama: per mitra dan per artikel.
  const ringkas = (nama, judul, list, id, label, barisId) => rows.length > 0 && list.length > 0 && (
    <section className="mt-5 space-y-2">
      <ListToolbar judul={judul} />
      <ResponsiveTable testId={nama} rows={list} rowKey={(m) => m[id] || label(m)} rowTestId={barisId} what="ringkasan" columns={[
        { key: "nama", header: judul, mobile: "title", render: (m) => <b>{label(m)}</b> },
        { key: "spk", header: "SPK", align: "right" },
        { key: "sisa", header: "Di mitra", align: "right", mobile: "amount", render: (m) => jumlah(m.sisa) },
        { key: "sisa_roll", header: "Roll", align: "right" },
        { key: "lewat", header: "Lewat tenggat", align: "right" },
        ...(nilai ? [{ key: "nilai_di_mitra", header: "Nilai", align: "right", render: (m) => formatCurrency(m.nilai_di_mitra) }] : []),
      ]} />
    </section>
  );

  return (
    <div data-testid="makloon-wip-view" className="view-container">
      {rows.length > 0 && <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="wip-error" />}
      <PageHeader title={<span data-testid="makloon-wip-title">Stok di Mitra Makloon</span>}
        help={"Kain dan benang yang sedang dikerjakan mitra makloon. Tenggat dihitung dari tanggal kirim ditambah lama kerja di "
          + "kontrak atau data mitra; pengingat dikirim sebelum tenggat dan saat lewat. Nilai di mitra adalah nilai bahan yang "
          + "dikirim ditambah jasa langkah sebelumnya yang sudah diterima, belum termasuk jasa langkah yang sedang dikerjakan."} />
      <MetricRow testId="wip-stats" items={kartu} />
      <div className="mt-3 space-y-2">
        <ListToolbar testId="wip-filters" count={loading && !data ? "" : `${rows.length} langkah di mitra`}>
          <SearchInput testId="wip-search" placeholder="Cari SPK, mitra, bahan, atau hasil" value={search} onChange={setSearch} />
          <SaringanPt />
          <LineFilter value={line} onChange={setLine} storageKey="makloon-wip" allowed={currentUser?.allowed_line_codes} testId="wip-line-filter" />
          <FilterSelect testId="wip-mitra-filter" ariaLabel="Mitra" value={mitra} onChange={(v) => setMitra(v || "")} options={[{ key: "", label: "Semua mitra" }, ...mitraOpsi]} />
          <FilterSelect testId="wip-artikel-filter" ariaLabel="Artikel" value={artikel} onChange={(v) => setArtikel(v || "")} options={[{ key: "", label: "Semua artikel" }, ...artikelOpsi]} />
          <FilterSelect testId="wip-urut" ariaLabel="Urutan" value={urut} onChange={(v) => setUrut(v || "umur")} options={URUT.filter((o) => nilai || o.key !== "nilai")} />
        </ListToolbar>
        <ResponsiveTable testId="wip-table" rows={hal.pageRows} rowKey={kunci} rowTestId={(r) => `wip-row-${kunci(r)}`} footer={hal.pager} what="stok di mitra" loading={loading && !data} error={rows.length ? null : error} onRetry={load}
          filtered={disaring} onReset={kosongkan} empty="Tidak ada kain di mitra makloon saat ini." columns={[
            { key: "makloon_name", header: "Mitra dan SPK", mobile: "title", wrap: true, mobileWrap: true, lebar: 230, render: (r) => (
              <>
                <b>{r.makloon_name || "Mitra belum diisi"}</b>
                <span className="flex flex-wrap items-center gap-1 text-fs-12 font-normal text-kn-text-2">
                  {!menuGudang && <EntityBadge entityId={r.entity_id} />}
                  <DocLink docType="makloon_order" docId={r.mko_id} number={r.mko_number} entityId={r.entity_id} perms={perms} testId={`wip-doc-${kunci(r)}`} />
                  <span>langkah {r.seq}/{r.step_count}, {r.stage_label}</span>
                </span>
                {r.artikel_nama && <span className="block text-fs-12 font-normal text-kn-text-2" data-testid={`wip-artikel-${kunci(r)}`}>Untuk {r.artikel_nama}</span>}
                {(r.rantai?.induk?.length > 0 || r.rantai?.anak?.length > 0) && (
                  <span className="block text-fs-12 font-normal text-kn-text-2" data-testid={`wip-chain-${kunci(r)}`}>
                    {r.rantai.induk.length > 0 && <>bahan dari {r.rantai.induk.map((x) => x.mko_number).join(", ")} </>}
                    {r.rantai.anak.length > 0 && <>hasil ke {r.rantai.anak.map((x) => x.mko_number).join(", ")}</>}
                  </span>)}
              </>) },
            { key: "sisa", header: "Di mitra", wrap: true, mobileWrap: true, lebar: 200, render: (r) => (
              <>
                <b data-testid={`wip-sisa-${kunci(r)}`}>{formatQty(r.sisa_qty)} {r.input_unit}, {r.sisa_roll} roll</b>
                <span className="block text-fs-12 text-kn-text-2">{r.input_name}</span>
                <span className="block text-fs-12 text-kn-text-2">
                  {[r.kirim_tanggal && `dikirim ${formatDate(r.kirim_tanggal)}`, r.dikirim_qty !== r.sisa_qty && `${formatQty(r.dikirim_qty)} ${r.input_unit}${r.dikirim_roll ? ` (${r.dikirim_roll} roll)` : ""}`,
                    r.kembali_qty > 0 && `kembali ${formatQty(r.kembali_qty)} ${r.output_unit} (${r.kembali_roll} roll, ditahan)`,
                    r.retur_qty > 0 && `diretur ${formatQty(r.retur_qty)}`, r.susut_qty > 0 && `susut ${formatQty(r.susut_qty)}`].filter(Boolean).join(", ")}</span>
                <span className="block text-fs-12 text-kn-text-2" data-testid={`wip-umur-${kunci(r)}`}>{r.umur_hari != null ? `${r.umur_hari} hari di mitra` : ""}</span>
              </>) },
            { key: "due_date", header: "Tenggat", wrap: true, mobileWrap: true, lebar: 200, render: (r) => { const tm = TENGGAT_META[r.status_tenggat] || TENGGAT_META.tanpa; return (
              <>
                <StatusBadge tone={tm.tone} icon={tm.icon} label={tm.label} testId={`wip-tenggat-${kunci(r)}`} />
                <span className="mt-0.5 block text-fs-12">{r.due_date ? `${formatDate(r.due_date)}, ${sisaTeks(r)}` : "Isi lama kerja di kontrak atau data mitra"}</span>
                {r.promised_date && <span className="block text-fs-12 font-semibold">Janji kirim {formatDate(r.promised_date)}</span>}
                <span className="block text-fs-12 text-kn-text-2">{r.spk_status === "cancelled" ? "SPK dibatalkan, menunggu retur bahan"
                  : `Hasil ${formatQty(r.estimasi_hasil)} ${r.output_unit}${r.eta ? `, tiba ${formatDate(r.eta)} (${ETA_DASAR[r.eta_basis] || "perkiraan"})` : ""}`}</span>
              </>); } },
            { key: "progress", header: "Progres", wrap: true, mobileWrap: true, lebar: 150, render: (r) => (r.progress_count > 0 ? (
              <>
                <b>{r.progress_pct != null ? `${formatQty(r.progress_pct)}%` : "Catatan"}</b>
                <span className="block text-fs-12 text-kn-text-2">{[r.progress_note, r.progress_by].filter(Boolean).join(", ")}</span>
              </>) : <span className="text-kn-text-2">Belum ada</span>) },
            ...(nilai ? [{ key: "nilai", header: "Nilai di mitra", align: "right", render: (r) => (
              <>
                <b data-testid={`wip-nilai-${kunci(r)}`}>{formatCurrency(r.nilai_di_mitra)}</b>
                {/* G2-fix (I3): rincian porsi yang ada di mitra: bahan + jasa yang sudah melekat (akrual). */}
                {r.jasa_diterima > 0 && <span className="block text-fs-12 text-kn-text-2" data-testid={`wip-nilai-rinci-${kunci(r)}`}>
                  bahan {formatCurrency(r.nilai_bahan_dikirim)} + jasa {formatCurrency(r.jasa_diterima)}</span>}
              </>) }] : []),
          ]} actions={(r) => (
            <div className="flex items-center justify-end gap-1">
              {bolehCatat && r.spk_status !== "cancelled" && <Button kecil testId={`wip-progress-${kunci(r)}`} onClick={() => setProgres(r)}>Catat progres</Button>}
              <RowMenu label={`Aksi lain ${r.mko_number || ""}`} testId={`wip-menu-${kunci(r)}`} items={[
                { key: "riwayat", label: "Riwayat progres", icon: History, testId: `wip-riwayat-${kunci(r)}`, onClick: () => setRiwayat({ mko_id: r.mko_id, mko_number: r.mko_number }) },
                { key: "rantai", label: "Rantai SPK", icon: GitBranch, testId: `wip-rantai-${kunci(r)}`, onClick: () => setRantai({ mko_id: r.mko_id, mko_number: r.mko_number }) },
                (r.artikel_id || r.input_product_id) && { key: "artikel", label: "Rantai artikel", icon: Layers, testId: `wip-rantai-artikel-${kunci(r)}`,
                  onClick: () => setRantaiArtikel({ id: r.artikel_id || r.input_product_id, label: r.artikel_nama || r.input_name }) },
              ]} />
            </div>
          )} />
      </div>
      {ringkas("wip-per-mitra", "Per mitra", data?.per_mitra || [], "makloon_id", (m) => m.makloon_name || "Tanpa mitra", (m) => `wip-mitra-${m.makloon_id}`)}
      {ringkas("wip-per-artikel", "Per artikel", data?.per_artikel || [], "artikel_id", (m) => m.artikel_nama || "Tanpa artikel", (m) => `wip-artikel-row-${m.artikel_id || "tanpa"}`)}
      {nilai && (data?.buku_besar || []).length > 0 && (
        <div className="mt-3 space-y-1 text-fs-13 text-kn-text-2" data-testid="wip-buku-besar">
          {data.buku_besar.map((b) => (
            <p key={b.entity_id} data-testid={`wip-buku-besar-${b.entity_id}`}>
              <EntityBadge entityId={b.entity_id} /> Semua kain di mitra {formatCurrency(b.nilai_di_mitra)}
              {b.jasa_murni_tertunda > 0 ? ` ditambah jasa tanpa kain ${formatCurrency(b.jasa_murni_tertunda)}` : ""}, saldo buku {formatCurrency(b.saldo_akun)}
              {Math.abs(b.selisih) >= 0.01 ? `, selisih ${formatCurrency(b.selisih)}` : ", sama"}. Dicocokkan penuh saat tutup buku.
            </p>
          ))}
        </div>
      )}

      {progres && <MkoProgressModal row={progres} onClose={() => setProgres(null)}
        onDone={() => { setProgres(null); load(); }} />}
      {riwayat && <MkoProgressHistory mkoId={riwayat.mko_id} mkoNumber={riwayat.mko_number} canAttach={bolehCatat}
        onClose={() => setRiwayat(null)} onChanged={load} />}
      {rantaiArtikel && <MkoArticleChainPopup productId={rantaiArtikel.id} productLabel={rantaiArtikel.label}
        entityId={selectedEntity && selectedEntity !== "all" ? selectedEntity : ""} onClose={() => setRantaiArtikel(null)} />}
      {rantai && <MkoChainPopup mkoId={rantai.mko_id} mkoNumber={rantai.mko_number} perms={perms}
        onClose={() => setRantai(null)} />}
    </div>
  );
}
