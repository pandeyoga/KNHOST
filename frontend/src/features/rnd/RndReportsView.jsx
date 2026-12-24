/**
 * RndReportsView (FASE F · PS-18) — **Laporan R&D**: ronde mana yang terlambat sekarang, dan barang mana yang belum boleh dijual.
 * G7-L2 — tabel ronde naik ke atas; panel "Desainer Teratas" (salinan KPI Desainer) menjadi tombol, panel "Tahap Produk"
 * hanya muncul bila memang ada barang yang belum boleh dijual.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../components/ListPageParts";
import ResponsiveTable from "../../components/ResponsiveTable";
import { can } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import usePagedRows from "../../hooks/usePagedRows";
import { formatCurrency, formatDate } from "../../utils/formatters";
import { cakupan } from "../purchasing/daftarBagian";
import { openConfig } from "../settings/config/configDeepLink";
import { lifecycleBoard, listSamples, performerReport, sampleTypes } from "./rndApi";
import { openRnd } from "./rndDeepLink";
import { errMsg, lifecycleMeta } from "./rndMeta";
import { roundTypeOf, typeLabel } from "./sampleTypeMeta";

const KEADAAN = { hasil: "Menunggu hasil pemasok", nilai: "Menunggu penilaian", telat: "Terlambat" };
/** Tenggat sudah lewat hari ini? (dipakai sebagai penanda terlambat di daftar ronde). */
const isPast = (due) => Boolean(due) && new Date(`${String(due).slice(0, 10)}T23:59:59`) < new Date();

export default function RndReportsView({ currentUser, selectedEntity }) {
  const { canOpen } = useAppNav();
  const [stats, setStats] = useState({});
  const [board, setBoard] = useState({});
  const [samples, setSamples] = useState([]);
  const [types, setTypes] = useState([]);   // FASE S — kosakata jenis dari MASTER
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [cari, setCari] = useState("");
  const [saring, setSaring] = useState("");
  const canManage = can(currentUser?.permissions, "rnd", "manage");   // PR-T7 — = izin ubah kunci rnd.* di Pusat Pengaturan

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = cakupan(selectedEntity);
      const [rep, brd, smp, typ] = await Promise.all([
        performerReport(params),
        lifecycleBoard(params).catch(() => ({})),
        listSamples({ ...params, limit: 500 }).catch(() => ({ items: [] })),
        sampleTypes(params).catch(() => []),
      ]);
      setStats(rep?.stats || {}); setBoard(brd || {}); setSamples(smp?.items || []); setTypes(Array.isArray(typ) ? typ : []);
      setError("");
    } catch (e) { setError(errMsg(e, "Laporan R&D belum bisa dimuat.")); }
    finally { setLoading(false); }
  }, [selectedEntity]);
  useEffect(() => { load(); }, [load]);

  /** Ronde yang masih berjalan; yang terlambat naik ke atas. */
  const ronde = useMemo(() => {
    const out = [];
    samples.forEach((s) => (s.rounds || []).forEach((r) => {
      if (r.status !== "open" && r.status !== "submitted") return;
      // FASE S — jenis RONDE: satu permintaan bisa menempuh labdip & handfeel, yang menunggu hanya salah satunya.
      out.push({ key: r.id, sampleId: s.id, number: s.number, title: s.title, type: roundTypeOf(r, s), supplier: r.supplier_name, round_no: r.round_no, due: r.due_date || "",
        keadaan: r.status === "open" ? "hasil" : "nilai", telat: Boolean(r.overdue) || isPast(r.due_date) });
    }));
    return out.sort((a, b) => (Number(b.telat) - Number(a.telat)) || String(a.due || "9").localeCompare(String(b.due || "9")));
  }, [samples]);
  const hitung = (k) => ronde.filter((r) => (k === "telat" ? r.telat : r.keadaan === k)).length;
  const cocok = ronde.filter((r) => (!saring || (saring === "telat" ? r.telat : r.keadaan === saring))
    && (!cari.trim() || [r.number, r.title, r.supplier].some((v) => String(v || "").toLowerCase().includes(cari.trim().toLowerCase()))));
  const { pageRows, pager } = usePagedRows(cocok, { pageSize: 20, testId: "rnd-sla-pager" });
  const belumJual = board?.not_orderable || [];
  const kartu = (k) => ({ label: KEADAAN[k], value: hitung(k), testId: `rnd-reports-kpi-${k}`, active: saring === k, tone: k === "telat" ? "var(--kn-danger-text)" : undefined, onClick: () => setSaring(saring === k ? "" : k) });

  const kolom = [
    { key: "number", header: "Permintaan", mobile: "title", render: (r) => <span className="font-semibold text-kn-action">{r.number}</span> },
    { key: "title", header: "Judul", mobile: "subtitle", lebar: 280 },
    { key: "type", header: "Jenis", priority: 2, render: (r) => typeLabel(r.type, types).split(" (")[0] },
    { key: "supplier", header: "Pemasok", priority: 3, lebar: 230 },
    { key: "round_no", header: "Ronde", align: "right", priority: 4 },
    { key: "due", header: "Tenggat", priority: 1, render: (r) => <span className={r.telat ? "font-semibold text-kn-danger-text" : ""}>{r.due ? formatDate(r.due) : "—"}{r.telat ? " terlambat" : ""}</span> },
    { key: "keadaan", header: "Keadaan", priority: 5, render: (r) => KEADAAN[r.keadaan] },
  ];

  return (
    <div data-testid="rnd-reports-view" className="view-container">
      <PageHeader title={<span data-testid="rnd-reports-title">Laporan R&D</span>} help="Ronde sample yang masih berjalan, yang paling terlambat di atas. Klik barisnya untuk membuka permintaannya."
        actions={<>
          {canOpen("designer-kpi") && <Button testId="rnd-reports-open-designer" onClick={() => openRnd({ view: "designer-kpi" })}>KPI Desainer</Button>}
          {canManage && <Button testId="rnd-reports-policy-button" onClick={() => openConfig({ group: "rnd", key: "rnd.round_sla_days" })}>Atur target hari</Button>}
        </>} />
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="rnd-reports-error" />
      <MetricRow testId="rnd-reports-kpi" items={[kartu("telat"), kartu("hasil"), kartu("nilai"),
        ...(stats.cost_total != null ? [{ label: "Biaya sample", value: formatCurrency(stats.cost_total), testId: "rnd-reports-biaya", hint: `${stats.total ?? 0} permintaan, ${stats.decided ?? 0} sudah diputus` }] : [])]} />
      <ListToolbar testId="rnd-sla-toolbar" count={`${cocok.length} ronde`}>
        <SearchInput testId="rnd-sla-search" placeholder="Cari nomor, judul, atau pemasok" value={cari} onChange={setCari} />
        <FilterSelect testId="rnd-sla-filter" ariaLabel="Keadaan" value={saring} onChange={(v) => setSaring(v || "")}
          options={[{ key: "", label: "Semua keadaan", count: ronde.length }, ...Object.entries(KEADAAN).map(([key, label]) => ({ key, label, count: hitung(key) }))]} />
      </ListToolbar>
      <ResponsiveTable testId="rnd-sla" what="ronde" rows={pageRows} columns={kolom} loading={loading} rowKey="key" rowTestId={(r) => `rnd-sla-row-${r.key}`}
        onRowClick={(r) => openRnd({ view: "rnd-samples", sampleId: r.sampleId, roundId: r.key })} filtered={Boolean(cari || saring)} onReset={() => { setCari(""); setSaring(""); }}
        empty="Tidak ada ronde yang sedang berjalan. Semua permintaan sudah dinilai atau diputus." footer={cocok.length > 20 ? pager : null} />

      {belumJual.length > 0 && (
        <section className="mt-6" data-testid="rnd-board-not-orderable">
          <h3 className="mb-2 text-fs-16 font-semibold">{belumJual.length} barang belum boleh dijual</h3>
          <ResponsiveTable testId="rnd-board" what="barang" rows={belumJual} rowKey="id" rowTestId={(p) => `rnd-board-blocked-${p.id}`}
            columns={[{ key: "name", header: "Barang", mobile: "title" }, { key: "sku", header: "SKU", mobile: "subtitle" }, { key: "tahap", header: "Tahap", mobile: "badge", render: (p) => lifecycleMeta(p.lifecycle).label }]} />
        </section>
      )}
    </div>
  );
}
