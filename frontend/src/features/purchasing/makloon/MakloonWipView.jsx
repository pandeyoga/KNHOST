/**
 * MakloonWipView (G2-F, tambahan pemilik 4 + N10) — "Stok di Mitra": kain yang sedang di mitra makloon per mitra × SPK ×
 * tahap. Berapa yard/kg/roll di mitra mana, sejak kapan, untuk SPK apa, tenggatnya (lead time kontrak/mitra), progres &
 * janji kirim, perkiraan tiba hasil akhir, dan nilainya (bahan + jasa yang sudah diterima — hanya untuk pemegang izin lihat
 * HPP; server tidak mengirim angkanya tanpa izin itu). Tab di Gudang › Stok & ATP (bukan halaman lepas).
 *
 * Pola UI 04 §2.A: kepala satu baris (+ ?), kartu angka = saringan cepat tenggat, bilah daftar (cari · lini · mitra ·
 * tenggat · urut · jumlah), tabel berhalaman; nomor SPK = DocLink; Catat progres = FormModal; Rantai = DetailPopup.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { AlarmClock, CalendarClock, CircleSlash, Factory, GitBranch, History, Layers, Loader2, Truck } from "lucide-react";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../../components/ListPageParts";
import KNSelect from "../../../components/KNSelect";
import LineFilter from "../../../components/LineFilter";
import EntityBadge from "../../../components/EntityBadge";
import ErrorNotice from "../../../components/ErrorNotice";
import PagedRows from "@/components/PagedRows";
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
  { value: "umur", label: "Urut: paling lama di mitra" },
  { value: "tenggat", label: "Urut: tenggat terdekat" },
  { value: "nilai", label: "Urut: nilai terbesar" },
  { value: "mitra", label: "Urut: nama mitra" },
];
const ETA_DASAR = { janji_mitra: "janji mitra", tenggat: "tenggat langkah akhir", dokumen: "tanggal dokumen",
  perkiraan_lead_time: "perkiraan lead time" };

function sisaTeks(r) {
  if (r.sisa_hari == null) return "";
  if (r.sisa_hari < 0) return `lewat ${-r.sisa_hari} hari`;
  return r.sisa_hari === 0 ? "hari ini" : `${r.sisa_hari} hari lagi`;
}

export default function MakloonWipView({ currentUser, selectedEntity }) {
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
    ? [{ value: presetAwal.mitra, label: presetAwal.mitraNama || "Mitra" }] : []);
  const [artikelOpsi, setArtikelOpsi] = useState([]);
  const [riwayat, setRiwayat] = useState(null);   // {mko_id, mko_number}
  const [rantaiArtikel, setRantaiArtikel] = useState(null);   // {id, label}
  const [progres, setProgres] = useState(null);   // baris yang dicatat progresnya
  const [rantai, setRantai] = useState(null);     // {mko_id, mko_number}

  useEffect(() => { const t = setTimeout(() => setCari(search.trim()), 300); return () => clearTimeout(t); }, [search]);
  useViewPreset("makloon-wip", (p) => {   // navigasi ber-preset baru saat layar sudah terbuka
    if (!p.mitra) return;
    setMitraOpsi((o) => (o.some((x) => x.value === p.mitra) ? o : [...o, { value: p.mitra, label: p.mitraNama || "Mitra" }]));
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
          .map((m) => ({ value: m.makloon_id, label: m.makloon_name || "Mitra tanpa nama" })));
      }
      if (!artikel) {
        setArtikelOpsi((j.per_artikel || []).filter((a) => a.artikel_id)
          .map((a) => ({ value: a.artikel_id, label: a.artikel_nama || "Artikel tanpa nama" })));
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
    { k: "", label: "Langkah di mitra", value: rk.baris ?? 0, icon: Truck, hint: "semua tenggat" },
    { k: "lewat", label: "Lewat tenggat", value: rk.lewat ?? 0, icon: AlarmClock, tone: "var(--kn-danger-text)" },
    { k: "mendekati", label: "Mendekati tenggat", value: rk.mendekati ?? 0, icon: CalendarClock, tone: "var(--kn-warning-text)" },
    { k: "tanpa", label: "Tanpa tenggat", value: rk.tanpa ?? 0, icon: CircleSlash, hint: "lead time kontrak/mitra kosong" },
  ].map(({ k, ...c }) => ({ ...c, testId: `wip-stat-${k || "all"}`, active: !!k && tenggat === k,
    onClick: () => setTenggat(k && tenggat !== k ? k : "") })), [rk, tenggat]);

  return (
    <div data-testid="makloon-wip-view" className="view-container">
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="wip-error" />
      <PageHeader icon={Factory} title={<span data-testid="makloon-wip-title">Stok di Mitra Makloon</span>}
        help={"Kain dan benang yang sedang dikerjakan mitra makloon: berapa di mitra mana, sejak kapan, untuk SPK dan tahap "
          + "apa. Tenggat = tanggal kirim + lead time kontrak atau mitra; pengingat dikirim sebelum tenggat (Pengaturan › "
          + "Pembelian, makloon & tagihan pemasok › Makloon) dan saat lewat. Nilai di mitra = nilai bahan yang dikirim + jasa "
          + "langkah sebelumnya yang sudah diterima (belum termasuk jasa langkah yang sedang dikerjakan)."} />
      <MetricRow testId="wip-stats" items={kartu} />
      <div className="mt-3">
        <ListToolbar testId="wip-filters" count={`${rows.length} langkah`}>
          <SearchInput testId="wip-search" placeholder="Cari no. SPK / mitra / bahan / hasil…" value={search}
            onChange={setSearch} className="min-w-[220px] flex-1 sm:max-w-[320px]" />
          <LineFilter value={line} onChange={setLine} storageKey="makloon-wip" allowed={currentUser?.allowed_line_codes}
            testId="wip-line-filter" />
          <KNSelect data-testid="wip-mitra-filter" aria-label="Mitra" value={mitra} onValueChange={(v) => setMitra(v || "")}
            className="!h-auto !w-auto min-w-[180px] rounded-lg border border-kn-field-border bg-white !px-2 !py-1.5 text-fs-13"
            options={[{ value: "", label: "Semua mitra" }, ...mitraOpsi]} />
          <KNSelect data-testid="wip-artikel-filter" aria-label="Artikel" value={artikel} onValueChange={(v) => setArtikel(v || "")}
            className="!h-auto !w-auto min-w-[180px] rounded-lg border border-kn-field-border bg-white !px-2 !py-1.5 text-fs-13"
            options={[{ value: "", label: "Semua artikel" }, ...artikelOpsi]} />
          <KNSelect data-testid="wip-tenggat-filter" aria-label="Tenggat" value={tenggat}
            onValueChange={(v) => setTenggat(v || "")}
            className="!h-auto !w-auto min-w-[170px] rounded-lg border border-kn-field-border bg-white !px-2 !py-1.5 text-fs-13"
            options={[{ value: "", label: "Semua tenggat" },
              ...Object.entries(TENGGAT_META).map(([value, m]) => ({ value, label: m.label }))]} />
          <KNSelect data-testid="wip-urut" aria-label="Urutan" value={urut} onValueChange={(v) => setUrut(v || "umur")}
            className="!h-auto !w-auto min-w-[200px] rounded-lg border border-kn-field-border bg-white !px-2 !py-1.5 text-fs-13"
            options={URUT.filter((o) => nilai || o.value !== "nilai")} />
        </ListToolbar>
      </div>

      {loading && !data ? (
        <div className="loading-state"><Loader2 size={22} className="spin" /><p>Memuat stok di mitra…</p></div>
      ) : rows.length === 0 ? (
        <div className="empty-state" data-testid="wip-empty">
          <Truck size={30} style={{ opacity: 0.3 }} />
          <p className="font-semibold">{cari || mitra || tenggat || line || artikel ? "Tidak ada langkah yang cocok dengan saringan ini."
            : "Tidak ada kain di mitra makloon saat ini."}</p>
        </div>
      ) : (
        <div className="table-container">
          <table className="data-table" style={{ minWidth: nilai ? 1180 : 1040 }} data-testid="wip-table">
            <thead>
              <tr>
                <th>Mitra · SPK</th><th>Di mitra</th><th>Kirim</th><th>Tenggat & perkiraan tiba</th><th>Progres</th>
                {nilai && <th className="text-right">Nilai di mitra</th>}
                <th className="text-right">Aksi</th>
              </tr>
            </thead>
            <tbody>
              <PagedRows rows={rows} testId="wip-pager">{(r) => {
                const tm = TENGGAT_META[r.status_tenggat] || TENGGAT_META.tanpa;
                const key = `${r.mko_id}-${r.seq}`;
                return (
                  <tr key={key} data-testid={`wip-row-${key}`}>
                    <td className="max-w-[320px]">
                      <p className="truncate font-semibold">{r.makloon_name || "—"}</p>
                      <p className="flex flex-wrap items-center gap-1 text-fs-12 text-kn-text-2">
                        <EntityBadge entityId={r.entity_id} />
                        <DocLink docType="makloon_order" docId={r.mko_id} number={r.mko_number} entityId={r.entity_id}
                          perms={perms} testId={`wip-doc-${key}`} className="font-mono" />
                        <span>· langkah {r.seq}/{r.step_count} · {r.stage_label}</span>
                      </p>
                      {r.artikel_nama && <p className="text-fs-12 text-kn-text-2" data-testid={`wip-artikel-${key}`}>
                        Artikel {r.artikel_nama}</p>}
                      {(r.rantai?.induk?.length > 0 || r.rantai?.anak?.length > 0) && (
                        <p className="text-fs-12 text-kn-text-2" data-testid={`wip-chain-${key}`}>
                          {r.rantai.induk.length > 0 && <>bahan dari {r.rantai.induk.map((x) => x.mko_number).join(", ")} </>}
                          {r.rantai.anak.length > 0 && <>hasil ke {r.rantai.anak.map((x) => x.mko_number).join(", ")}</>}
                        </p>
                      )}
                    </td>
                    <td>
                      <p className="font-semibold tabular-nums" data-testid={`wip-sisa-${key}`}>
                        {formatQty(r.sisa_qty)} {r.input_unit} · {r.sisa_roll} roll</p>
                      <p className="text-fs-12 text-kn-text-2">{r.input_name}</p>
                      <p className="text-fs-12 text-kn-text-2 tabular-nums">
                        dikirim {formatQty(r.dikirim_qty)} {r.input_unit}{r.dikirim_roll ? ` · ${r.dikirim_roll} roll` : ""}
                        {r.kembali_qty > 0 ? ` · kembali ${formatQty(r.kembali_qty)} ${r.output_unit} (${r.kembali_roll} roll, ditahan)` : ""}
                        {r.retur_qty > 0 ? ` · diretur ${formatQty(r.retur_qty)}` : ""}
                        {r.susut_qty > 0 ? ` · susut ${formatQty(r.susut_qty)}` : ""}
                      </p>
                    </td>
                    <td className="whitespace-nowrap">
                      <p>{r.kirim_tanggal ? formatDate(r.kirim_tanggal) : "—"}</p>
                      <p className="text-fs-12 text-kn-text-2" data-testid={`wip-umur-${key}`}>
                        {r.umur_hari != null ? `${r.umur_hari} hari di mitra` : ""}</p>
                    </td>
                    <td>
                      <StatusBadge tone={tm.tone} icon={tm.icon} label={tm.label} testId={`wip-tenggat-${key}`} />
                      <p className="mt-0.5 text-fs-12">
                        {r.due_date ? `${formatDate(r.due_date)} · ${sisaTeks(r)}` : "Isi lead time di kontrak/mitra"}</p>
                      {r.promised_date && <p className="text-fs-12 font-semibold">Janji kirim {formatDate(r.promised_date)}</p>}
                      <p className="text-fs-12 text-kn-text-2">
                        {r.spk_status === "cancelled" ? "SPK dibatalkan — menunggu retur bahan"
                          : `Hasil ${formatQty(r.estimasi_hasil)} ${r.output_unit}`
                            + (r.eta ? ` · jadi tiba ${formatDate(r.eta)} (${ETA_DASAR[r.eta_basis] || "perkiraan"})` : "")}
                      </p>
                    </td>
                    <td className="max-w-[220px]">
                      {r.progress_count > 0 ? (
                        <>
                          <p className="font-semibold">{r.progress_pct != null ? `${formatQty(r.progress_pct)}%` : "Catatan"}</p>
                          <p className="truncate text-fs-12 text-kn-text-2" title={r.progress_note}>
                            {r.progress_note || "—"}{r.progress_by ? ` · ${r.progress_by}` : ""}</p>
                        </>
                      ) : <p className="text-fs-12 text-kn-text-2">Belum ada catatan</p>}
                    </td>
                    {nilai && (
                      <td className="text-right tabular-nums">
                        <p className="font-semibold" data-testid={`wip-nilai-${key}`}>{formatCurrency(r.nilai_di_mitra)}</p>
                        {/* G2-fix (I3) — rincian porsi yang ada di mitra: bahan + jasa yang sudah melekat (akrual). */}
                        {r.jasa_diterima > 0 && (
                          <p className="text-fs-12 text-kn-text-2" data-testid={`wip-nilai-rinci-${key}`}>
                            bahan {formatCurrency(r.nilai_bahan_dikirim)} + jasa {formatCurrency(r.jasa_diterima)}</p>
                        )}
                      </td>
                    )}
                    <td className="text-right">
                      <div className="flex flex-wrap items-center justify-end gap-1.5">
                        {bolehCatat && r.spk_status !== "cancelled" && (
                          <button type="button" className="secondary-button btn-sm" data-testid={`wip-progress-${key}`}
                            onClick={() => setProgres(r)}>Catat progres</button>
                        )}
                        <button type="button" className="link-button" data-testid={`wip-riwayat-${key}`}
                          onClick={() => setRiwayat({ mko_id: r.mko_id, mko_number: r.mko_number })}>
                          <History size={12} /> Riwayat</button>
                        {(r.artikel_id || r.input_product_id) && (
                          <button type="button" className="link-button" data-testid={`wip-rantai-artikel-${key}`}
                            onClick={() => setRantaiArtikel({ id: r.artikel_id || r.input_product_id,
                              label: r.artikel_nama || r.input_name })}><Layers size={12} /> Rantai artikel</button>
                        )}
                        <button type="button" className="link-button" data-testid={`wip-rantai-${key}`}
                          onClick={() => setRantai({ mko_id: r.mko_id, mko_number: r.mko_number })}>
                          <GitBranch size={12} /> Rantai</button>
                      </div>
                    </td>
                  </tr>
                );
              }}</PagedRows>
            </tbody>
          </table>
        </div>
      )}

      {rows.length > 0 && (data?.per_mitra || []).length > 0 && (
        <div className="table-container mt-3">
          <table className="data-table" data-testid="wip-per-mitra">
            <thead>
              <tr><th>Per mitra</th><th className="text-right">SPK</th><th>Di mitra</th><th className="text-right">Roll</th>
                <th className="text-right">Lewat tenggat</th>{nilai && <th className="text-right">Nilai</th>}</tr>
            </thead>
            <tbody>
              {data.per_mitra.map((m) => (
                <tr key={m.makloon_id || m.makloon_name} data-testid={`wip-mitra-${m.makloon_id}`}>
                  <td className="font-semibold">{m.makloon_name || "—"}</td>
                  <td className="text-right tabular-nums">{m.spk}</td>
                  <td className="tabular-nums">{m.sisa.map((s) => `${formatQty(s.qty)} ${s.unit}`).join(" · ")}</td>
                  <td className="text-right tabular-nums">{m.sisa_roll}</td>
                  <td className="text-right tabular-nums">{m.lewat}</td>
                  {nilai && <td className="text-right tabular-nums">{formatCurrency(m.nilai_di_mitra)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {rows.length > 0 && (data?.per_artikel || []).length > 0 && (
        <div className="table-container mt-3">
          <table className="data-table" data-testid="wip-per-artikel">
            <thead>
              <tr><th>Per artikel</th><th className="text-right">SPK</th><th>Di mitra</th><th className="text-right">Roll</th>
                <th className="text-right">Lewat tenggat</th>{nilai && <th className="text-right">Nilai</th>}</tr>
            </thead>
            <tbody>
              {data.per_artikel.map((a) => (
                <tr key={a.artikel_id || "tanpa"} data-testid={`wip-artikel-row-${a.artikel_id || "tanpa"}`}>
                  <td className="font-semibold">{a.artikel_nama || "Tanpa artikel"}</td>
                  <td className="text-right tabular-nums">{a.spk}</td>
                  <td className="tabular-nums">{a.sisa.map((s) => `${formatQty(s.qty)} ${s.unit}`).join(" · ")}</td>
                  <td className="text-right tabular-nums">{a.sisa_roll}</td>
                  <td className="text-right tabular-nums">{a.lewat}</td>
                  {nilai && <td className="text-right tabular-nums">{formatCurrency(a.nilai_di_mitra)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {nilai && (data?.buku_besar || []).length > 0 && (
        <div className="mt-2 grid gap-0.5 text-fs-12 text-kn-text-2" data-testid="wip-buku-besar">
          {data.buku_besar.map((b) => (
            <p key={b.entity_id} data-testid={`wip-buku-besar-${b.entity_id}`}>
              <EntityBadge entityId={b.entity_id} /> Semua kain di mitra {formatCurrency(b.nilai_di_mitra)}
              {b.jasa_murni_tertunda > 0 ? ` + jasa tanpa kain ${formatCurrency(b.jasa_murni_tertunda)}` : ""} · saldo akun
              {" "}{b.akun || "WIP makloon"} {formatCurrency(b.saldo_akun)}
              {Math.abs(b.selisih) >= 0.01 ? ` · selisih ${formatCurrency(b.selisih)}` : " · sama"} — informasi; pencocokan
              penuh dilakukan saat tutup buku.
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
