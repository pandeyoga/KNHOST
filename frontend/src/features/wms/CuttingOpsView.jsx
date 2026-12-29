/**
 * Operasi Gudang › **Cutting** — Trial 22 Okt 2026 (F1/A2, permintaan pemilik): operasi potong DIPISAH dari Barang
 * Keluar. Des 2026 — SATU daftar untuk dua jenis potong: contoh/katalog (satu paket per pesanan × gudang; "Potong semua"
 * memakai roll saran) dan roll pesanan (`usePotongRoll`, sama dengan tab Potong di Lokasi Rak). Dulu dua antrean dengan
 * bentuk berbeda bertumpuk di satu layar. Klik baris = jendela kerjanya.
 * Sesudah dipotong, contoh diserahkan ke Admin Cutting (Meja Cutting) lalu muncul di Barang Keluar untuk dikirim.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Printer, Scissors } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import ExportMenu from "../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)
import FilterSelect from "../../components/FilterSelect";
import SaringanGudang from "../../components/SaringanGudang";
import HelpTip from "../../components/HelpTip";
import ListToolbar from "../../components/ListToolbar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import SaringanPt from "../../components/SaringanPt";
import { useEntityScope } from "../../context/EntityScopeContext";
import StatusBadge from "../../components/StatusBadge";
import usePagedRows from "../../hooks/usePagedRows";
import useViewPreset from "../../hooks/useViewPreset";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { formatQty } from "../../utils/formatters";
import { printSampleLabel, printSampleLabels } from "../../utils/rollLabels";
import { rapatPotong, ringkasJenisPotong } from "../../utils/sampleOrder";
import SampleCutPanel from "./SampleCutPanel";
import ListLimitNote, { metaFromHeaders } from "./ListLimitNote";   // FIX-7 (B3b LST-01)
import usePotongRoll from "./cutting/usePotongRoll";
import { CekLabelRoll, CetakRollAnak, CetakSemuaAnak, FormPotong, LabelRollTerakhir } from "./cutting/PotongRollParts";

const TAHAP = {
  cut: { label: "Belum dipotong", tone: "warning", icon: "alert" },
  label: { label: "Label belum dicek", tone: "warning", icon: "tag" },
  handoff: { label: "Menunggu Admin Cutting", tone: "info", icon: "clock" },
  ready: { label: "Siap kirim", tone: "success", icon: "check" },
};
const JENIS = { sample: "Contoh atau katalog", so: "Roll pesanan" };

// FIX-7 (B3b LST-01) — tugas potong disaring di SERVER (`task_subtype` + `exclude_status`); dulu disaring dari 200
// tugas keluar TERBARU apa pun jenisnya, sehingga paket potong lama hilang begitu ada > 200 tugas SO.
const CUT_PARAMS = { task_subtype: "sample_cut", exclude_status: "dispatched,cancelled", limit: 500 };
const lineStage = (t) => (Number(t.picked_qty || 0) <= 0 ? "cut" : t.cutting_handoff?.received_at ? "ready" : "handoff");
const HELP = "Contoh: satu paket per pesanan. Potong semua memakai roll yang disarankan dan langsung mencetak label; baris yang perlu roll lain "
  + "dipotong manual di jendelanya. Sesudah itu serahkan ke Admin Cutting. Roll pesanan: catat panjang sebenarnya, tempel label, lalu cek labelnya.";

export default function CuttingOpsView() {
  const { saringPt } = useEntityScope() || {};
  const [tasks, setTasks] = useState([]);
  const [listMeta, setListMeta] = useState(null);
  const [moreBusy, setMoreBusy] = useState(false);
  const [warehouses, setWarehouses] = useState([]);
  const [wh, setWh] = useState("");
  const [kind, setKind] = useState("");      // jenis potong ("" = keduanya)
  const [q, setQ] = useState("");
  const [stage, setStage] = useState("cut");
  const potong = usePotongRoll(wh);
  // D-24 (a) — tautan dari Meja Cutting (Pesanan Sample) membawa preset `{ stage, q }`: tahap dan pencarian langsung terpasang.
  useViewPreset("wms-cutting", (p) => {
    if (p.stage === "all" || TAHAP[p.stage]) setStage(p.stage === "all" ? "" : p.stage);
    if (p.q !== undefined) setQ(p.q || "");
  });
  const [buka, setBuka] = useState("");       // kunci baris yang jendelanya terbuka
  const [loaded, setLoaded] = useState(false);
  const [loadErr, setLoadErr] = useState(null);   // galat muat daftar (403 ≠ "tidak ada paket")
  const [manual, setManual] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [t, w] = await Promise.all([axios.get(`${API}/outbound/tasks`, { params: CUT_PARAMS }), axios.get(`${API}/warehouses`)]);
      const rows = Array.isArray(t.data) ? t.data : t.data?.items || [];
      setTasks(rows.filter((x) => x.task_subtype === "sample_cut" && !["dispatched", "cancelled"].includes(x.status)));
      setListMeta(metaFromHeaders(t, rows.length));
      const ws = Array.isArray(w.data) ? w.data : w.data?.items || [];
      setWarehouses(ws);
      setError("");
      setLoadErr(null);
    } catch (e) { setLoadErr(e); } finally { setLoaded(true); }
  }, [saringPt]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [load]);

  const loadMore = async () => {
    setMoreBusy(true);
    try {
      const t = await axios.get(`${API}/outbound/tasks`, { params: { ...CUT_PARAMS, skip: tasks.length } });
      const seen = new Set(tasks.map((x) => x.id));
      const next = [...tasks, ...(Array.isArray(t.data) ? t.data : []).filter((x) => !seen.has(x.id))];
      setTasks(next);
      const m = metaFromHeaders(t, next.length);
      setListMeta(m ? { ...m, shown: next.length, skip: 0 } : null);
    } catch (e) { setError(apiErrorText(e, "Gagal memuat tugas potong berikutnya.")); } finally { setMoreBusy(false); }
  };

  // Semua paket (jendela tetap menampilkan paket terbuka walau tahapnya berpindah sesudah dipotong).
  const allPackages = useMemo(() => {
    const map = {};
    tasks.forEach((t) => {
      const key = `${t.order_id}|${t.warehouse_id}`;
      (map[key] = map[key] || { key, order_id: t.order_id, order_number: t.order_number, customer_name: t.customer_name,
        warehouse_id: t.warehouse_id, warehouse_name: t.warehouse_name, entity_id: t.work_entity_id || t.entity_id, lines: [] }).lines.push(t);
    });
    return Object.values(map);
  }, [tasks]);

  const namaGudang = useMemo(() => Object.fromEntries(warehouses.map((w) => [w.id, w.name || w.code || "Gudang tanpa nama"])), [warehouses]);
  // Satu bentuk baris untuk paket contoh, roll yang belum dipotong, dan roll hasil potong yang labelnya belum dicek.
  const semua = useMemo(() => [
    ...allPackages.map((p) => {
      const nama = [...new Set(p.lines.map((l) => l.product_name).filter(Boolean))];
      const belum = p.lines.filter((l) => lineStage(l) === "cut");
      const tahap = new Set(p.lines.map(lineStage));
      return { key: p.key, entity_id: p.entity_id, jenis: "sample", testId: `cutting-pkg-${p.order_id}`, nomor: p.order_number, pelanggan: p.customer_name,
        barang: nama.length > 1 ? `${nama[0]} dan ${nama.length - 1} kain lain` : nama[0], gudang_id: p.warehouse_id, gudang: p.warehouse_name,
        jumlah: `${p.lines.length} baris`, maju: `dipotong ${p.lines.length - belum.length}/${p.lines.length}`, tahap: tahap.has("cut") ? "cut" : tahap.has("handoff") ? "handoff" : "ready",
        tahaps: tahap, jenisTeks: ringkasJenisPotong(p.lines),
        cari: [p.order_number, p.customer_name, ...p.lines.flatMap((l) => [l.product_name, l.sku, l.suggested_roll_no, l.sample_potong?.label])], paket: p, belum };
    }),
    ...potong.items.map((it) => ({ key: it.reservation_id, entity_id: it.owner_entity_id, jenis: "so", testId: `cutting-roll-${it.reservation_id}`, nomor: it.order_number, pelanggan: `Roll ${it.roll_no}`,
      barang: it.product_name, gudang_id: it.warehouse_id, jumlah: `${formatQty(it.qty)} ${it.unit || ""}`, maju: `dari ${formatQty(it.parent_length)} ${it.unit || ""}`,
      tahap: "cut", tahaps: new Set(["cut"]), cari: [it.order_number, it.roll_no, it.product_name, it.lot], potong: it })),
    ...potong.kids.map((k) => ({ key: k.id, entity_id: k.owner_entity_id, jenis: "so", testId: `cutting-anak-${k.id}`, nomor: k.ref_number, pelanggan: `Roll ${k.roll_no}`, barang: k.product_name,
      gudang_id: k.warehouse_id, jumlah: `${formatQty(k.length_remaining)} ${k.unit || ""}`, maju: k.parent_roll_no ? `dari roll ${k.parent_roll_no}` : "",
      tahap: "label", tahaps: new Set(["label"]), cari: [k.ref_number, k.roll_no, k.product_name, k.lot, k.sku], anak: k })),
  ], [allPackages, potong.items, potong.kids]);
  const cocok = (r, tahap) => {
    const term = q.toLowerCase().trim();
    return (!wh || r.gudang_id === wh) && (!kind || r.jenis === kind) && (!tahap || r.tahaps.has(tahap))
      && (!term || r.cari.filter(Boolean).join(" ").toLowerCase().includes(term));
  };
  const baris = semua.filter((r) => cocok(r, stage));
  const { pageRows, pager } = usePagedRows(baris, { testId: "cutting-ops-pager" });
  const terbuka = buka ? semua.find((r) => r.key === buka) : null;

  const galat = error || potong.error;
  const tutupGalat = () => { setError(""); potong.setError(""); };
  const cutAll = async (p) => {
    setBusy(p.key); setError("");
    try {
      const { data } = await axios.post(`${API}/outbound/so/${p.order_id}/cut-samples`, { warehouse_id: p.warehouse_id });
      printSampleLabels(data.cut);
      if (data.cut.length) notifySuccess(`${p.order_number}: ${data.cut.length} baris dipotong`, "Labelnya dicetak. Serahkan potongannya ke Admin Cutting.");
      await load();   // muat ulang mengosongkan galat, jadi yang gagal dipotong disebut sesudahnya
      if (data.failed.length) setError(`${data.failed.length} baris belum dipotong, potong manual: ${data.failed.map((f) => `${f.product_name} (${f.error})`).join("; ")}`);
    } catch (e) { setError(apiErrorText(e, "Gagal memotong paket.")); } finally { setBusy(""); }
  };
  const tombolSemua = (r, testId, jenis = "biasa") => (
    <Button kecil={jenis === "biasa"} jenis={jenis} icon={Scissors} sibuk={busy === r.key} testId={testId} onClick={() => cutAll(r.paket)}>Potong semua ({r.belum.length})</Button>
  );
  const aksi = (r) => (r.paket ? (r.belum.length > 0 ? tombolSemua(r, `cutting-pkg-cut-all-${r.paket.order_id}`) : null)
    : <Button kecil testId={`cutting-aksi-${r.key}`} onClick={() => setBuka(r.key)}>{r.potong ? "Potong" : "Cek label"}</Button>);

  return (
    <div data-testid="wms-cutting-view">
      <ListToolbar testId="cutting-ops-toolbar" count={loaded ? `${formatQty(baris.length)} potongan` : "Memuat…"} actions={(
        <>
          <HelpTip testId="cutting-bantuan" text={HELP} />
          {stage === "label" && <CetakSemuaAnak potong={potong} />}
          <ExportMenu dataset="wms_tasks" label="tugas-potong-sample" scope="work" testId="cutting-ops-export" search={q}
            filters={[["task_subtype", "eq", "sample_cut"], ["status", "ne", "dispatched"], ["status", "ne", "cancelled"],
              wh && ["warehouse_id", "eq", wh]]} sort={[{ key: "created_at", dir: "desc" }]}
            unsupported={kind === "so" ? "Unduhan ini berisi potong contoh dan katalog." : stage ? "Pilih Semua tahap untuk mengunduh." : ""} />
        </>
      )}>
        <SearchInput testId="cutting-ops-search" value={q} onChange={setQ} placeholder="Cari pesanan, pelanggan, barang, atau roll" />
        <SaringanPt />
        <FilterSelect testId="cutting-ops-stage" ariaLabel="Tahap" value={stage} onChange={setStage}
          options={[{ key: "", label: "Semua tahap", count: semua.filter((r) => cocok(r, "")).length },
            ...Object.entries(TAHAP).map(([key, t]) => ({ key, label: t.label, count: semua.filter((r) => cocok(r, key)).length }))]} />
        <FilterSelect testId="cutting-ops-kind" ariaLabel="Jenis potong" value={kind} onChange={setKind}
          options={[{ key: "", label: "Semua jenis" }, ...Object.entries(JENIS).map(([key, label]) => ({ key, label }))]} />
        <SaringanGudang testId="cutting-ops-wh" value={wh} onChange={setWh} warehouses={warehouses} />
      </ListToolbar>
      <ErrorNotice message={terbuka ? "" : galat} onRetry={() => { load(); potong.muat(); }} onDismiss={tutupGalat} testId="cutting-ops-error" />
      <LabelRollTerakhir potong={potong} />

      <ResponsiveTable testId="cutting-ops" rows={pageRows} rowKey="key" rowTestId={(r) => r.testId} loading={!loaded} error={loadErr} onRetry={load} what="potongan"
        empty="Tidak ada yang perlu dipotong." filtered={Boolean(q.trim() || wh || kind || stage)} onReset={() => { setStage(""); setWh(""); setQ(""); setKind(""); }}
        onRowClick={(r) => { setBuka(r.key); setManual(null); }} activeKey={buka} actions={aksi}
        footer={<>{pager}<ListLimitNote meta={listMeta} noun="tugas potong" onMore={loadMore} loading={moreBusy} hint="saringan hanya atas tugas yang sudah dimuat." testId="cutting-ops-limit" /></>}
        columns={[
          { key: "nomor", header: "Pesanan", mobile: "subtitle", render: (r) => <b className="text-kn-action">{r.nomor || "Tanpa nomor"}</b> },
          { key: "barang", header: "Barang", mobile: "title", lebar: 180, render: (r) => <span title={r.barang}>{r.barang}</span> },
          { key: "pelanggan", header: "Pelanggan atau roll", lebar: 150 },
          { key: "jenis", header: "Jenis", lebar: 140, wrap: true, priority: 2, render: (r) => r.jenisTeks || JENIS[r.jenis] },
          { key: "gudang", header: "Gudang", lebar: 115, render: (r) => r.gudang || namaGudang[r.gudang_id] || "Gudang tanpa nama" },
          { key: "jumlah", header: "Jumlah", align: "right", mobile: "amount", render: (r) => <span title={r.maju}>{r.jumlah}</span> },
          { key: "tahap", header: "Tahap", mobile: "badge", render: (r) => <StatusBadge {...TAHAP[r.tahap]} /> },
        ]} />

      {terbuka && (
        <DetailPopup open onClose={() => { setBuka(""); setManual(null); }} error={galat} onDismissError={tutupGalat} title={terbuka.nomor || terbuka.barang} maxWidth={terbuka.paket ? "max-w-3xl" : "max-w-xl"}
          subtitle={[terbuka.pelanggan, terbuka.gudang || namaGudang[terbuka.gudang_id], terbuka.maju].filter(Boolean).join(" · ")} badges={<StatusBadge {...TAHAP[terbuka.tahap]} />}
          testId={terbuka.paket ? `cutting-detail-${terbuka.paket.order_id}` : "cutting-detail"}
          footer={terbuka.belum?.length > 0 ? tombolSemua(terbuka, `cutting-detail-cut-all-${terbuka.paket.order_id}`, "utama") : null}>
          {terbuka.paket && <BarisPaket p={terbuka.paket} manual={manual} setManual={setManual} onCut={() => { setManual(null); load(); }} />}
          {terbuka.potong && <FormPotong it={terbuka.potong} potong={potong} onSelesai={() => setBuka("")} />}
          {terbuka.anak && (
            <div className="grid gap-4 text-fs-14">
              <p>{terbuka.barang}, {terbuka.jumlah}. Cetak dan tempel labelnya, lalu pindai untuk memastikan.</p>
              <CetakRollAnak k={terbuka.anak} potong={potong} />
              <CekLabelRoll k={terbuka.anak} potong={potong} onSelesai={() => setBuka("")} />
            </div>
          )}
        </DetailPopup>
      )}
    </div>
  );
}

/** Baris potong satu paket contoh: yang belum dipotong bisa dipotong manual, yang sudah bisa dicetak labelnya. */
function BarisPaket({ p, manual, setManual, onCut }) {
  const terpilih = p.lines.find((l) => l.id === manual);
  return (
    <div className="grid gap-4">
      <ResponsiveTable testId="cutting-lines" rows={p.lines} rowKey="id" rowTestId={(l) => `cutting-line-${l.id}`} activeKey={manual}
        actions={(l) => (lineStage(l) === "cut"
          ? <Button kecil testId={`cutting-line-manual-${l.id}`} onClick={() => setManual(manual === l.id ? null : l.id)}>Potong manual</Button>
          : <IconButton kecil icon={Printer} label="Cetak label" onClick={() => printSampleLabel({ ...l, cut_roll_no: l.parent_roll_no, length: l.picked_qty, sales_order_number: l.order_number })} />)}
        columns={[
          { key: "product_name", header: "Barang", mobile: "title", lebar: 230, render: (l) => <b title={l.sku}>{l.product_name || l.sku}</b> },
          { key: "sample_potong", header: "Jenis dan ukuran", lebar: 190, wrap: true, mobile: "subtitle", render: (l) => rapatPotong(l.sample_potong?.teks) || `${formatQty(l.quantity)} ${l.unit || ""}` },
          { key: "roll", header: "Roll", render: (l) => (lineStage(l) === "cut" ? (l.suggested_roll_no ? `Saran ${l.suggested_roll_no}` : "Belum ada saran") : `${l.child_roll_no || ""} dari ${l.parent_roll_no || "roll lain"}`) },
          { key: "tahap", header: "Tahap", mobile: "badge", render: (l) => <StatusBadge {...TAHAP[lineStage(l)]} /> },
        ]} />
      {terpilih && <SampleCutPanel key={terpilih.id} task={terpilih} onCut={onCut} />}
    </div>
  );
}
