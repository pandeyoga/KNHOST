/**
 * PREP-B — layar desktop "Pendaftaran awal gedung" (tab Opname · metode Pendaftaran awal).
 *
 * Kenapa ada: klien tidak yakin isi & jumlah stoknya (KEPUTUSAN_GATE_RFID §8) — stok lama tidak ditautkan ke data
 * lama, tetapi DIDAFTARKAN ULANG dari fisik per gedung (roll + tag lahir bersamaan). Layar ini: daftar sesi, buat sesi
 * (gedung, cakupan zona/rak, mode pembekuan K-OPN-03, mode EPC K-OPN-05), lalu rincian sesi di jendela (progres per
 * rak, rekonsiliasi per produk, persetujuan massal). Isian lapangan dilakukan di HP (Pindai › Daftar Awal).
 */
import { useEffect, useState } from "react";
import { Plus } from "lucide-react";
import Button from "../../../components/Button";
import HelpTip from "../../../components/HelpTip";
import KNSelect from "../../../components/KNSelect";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import FormModal from "../../../components/FormModal";
import ErrorNotice from "../../../components/ErrorNotice";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { EPC_OPTIONS, FREEZE_OPTIONS, STATUS_LABEL, regApi, scopeOptions } from "./registrationApi";
import StatusBadge from "../../../components/StatusBadge";   // FIX-8 — lencana baku
import { formatDate } from "../../../utils/formatters";   // FIX-8 (G-OUT-01) — tanggal WIB
import RegistrationDetailModal from "./RegistrationDetail";
import ExportMenu from "../../../components/ExportMenu";   // FIX-4 — tombol baku Unduh (Excel/CSV, Pusat Export)
import ListLimitNote from "../../wms/ListLimitNote";   // FIX-7 (B3b LST-01)
import { freshClass, liveLimit, useFreshIds, useLive, useLoadTurn } from "../../../hooks/useLiveList";   // DS-T9
import { LIVE_TOPICS_REGISTRATION } from "../../wms/liveWmsTopics";

const EMPTY = { warehouse_id: "", name: "", notes: "", freeze_mode: "zone", epc_mode: "read", node_ids: [] };

const Isian = ({ label, children }) => <label className="grid gap-1"><span className="text-fs-13 font-semibold">{label}</span>{children}</label>;

export default function InitialRegistration({ warehouses = [] }) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");
  const [loadErr, setLoadErr] = useState(null);   // galat muat daftar tampil di dalam tabel
  const [selectedId, setSelectedId] = useState("");
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState(EMPTY);
  const [zones, setZones] = useState([]);
  const [formErr, setFormErr] = useState("");
  const [busy, setBusy] = useState(false);

  const [listMeta, setListMeta] = useState(null);   // FIX-7 — jumlah sungguhan (header server)
  const [moreBusy, setMoreBusy] = useState(false);
  const metaOf = (r, shown) => (Number.isFinite(r.total) ? { total: r.total, truncated: shown < r.total, shown, skip: 0 } : null);
  // DS-T9 — `{quiet}` (sinyal seketika `registration`): tanpa spinner, "Muat berikutnya" tetap (limit = yang sudah
  // dimuat), gagal diam, sesi baru disorot. Form "Sesi baru" & rincian di kanan tidak disentuh.
  const loadTurn = useLoadTurn();
  const { freshIds, markFrom } = useFreshIds();
  const load = async (opts) => {
    const turn = loadTurn(opts);
    if (!turn.quiet) setLoading(true);
    try {
      const lim = turn.quiet ? liveLimit(rows.length, 200) : {};   // server: bawaan 200
      const r = await regApi.listPage(lim.limit ? lim : undefined);
      if (!turn.current()) return;
      if (turn.quiet) markFrom(rows, r.rows);
      setRows(r.rows); setListMeta(metaOf(r, r.rows.length)); setLoadErr(null);
    } catch (e) { if (turn.current() && !turn.quiet) setLoadErr(e); }
    finally { if (turn.end()) setLoading(false); }
  };
  useLive(LIVE_TOPICS_REGISTRATION.list, (o) => load(o), { anyEntity: true });   // daftar lintas PT
  const loadMore = async () => {   // FIX-7 (B3b LST-01) — dulu 200 sesi terbaru tanpa tanda
    setMoreBusy(true);
    try {
      const r = await regApi.listPage({ skip: rows.length });
      const seen = new Set(rows.map((x) => x.id));
      const next = [...rows, ...r.rows.filter((x) => !seen.has(x.id))];
      setRows(next); setListMeta(metaOf(r, next.length));
    } catch (e) { setErr(apiErrorText(e, "Sesi berikutnya gagal dimuat.")); }
    setMoreBusy(false);
  };
  useEffect(() => { load(); }, []);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!form.warehouse_id) { setZones([]); return; }
    axios.get(`${API}/warehouses/${form.warehouse_id}/locations`)
      .then((r) => setZones(r.data?.zones || []))
      .catch((e) => setFormErr(apiErrorText(e, "Susunan rak gudang gagal dimuat.")));
  }, [form.warehouse_id]);

  const toggleNode = (id) => setForm((f) => ({ ...f, node_ids: f.node_ids.includes(id) ? f.node_ids.filter((x) => x !== id) : [...f.node_ids, id] }));

  const create = async () => {
    setBusy(true); setFormErr("");
    try {
      const s = await regApi.create(form);
      setCreating(false); setForm(EMPTY);
      await load();
      setSelectedId(s.id);
    } catch (e) { setFormErr(apiErrorText(e, "Sesi belum terbuat.")); }
    setBusy(false);
  };

  const zoneMode = form.freeze_mode === "zone";
  const options = scopeOptions(zones);
  return (
    <section data-testid="reg-panel">
      <ListToolbar testId="reg-bilah" count={`${rows.length} sesi`} actions={(
        <>
          <HelpTip testId="reg-bantuan" text="Seluruh stok satu gudang didaftarkan ulang dari barang yang ada; data lama hanya pembanding. Petugas menempel label dan mengisi panjangnya di HP lewat Pindai, Daftar Awal. Kemajuan, perbandingan, dan persetujuannya di sini." />
          <ExportMenu dataset="cycle_count_sessions" label="pendaftaran-awal" scope="work" testId="reg-export"
            filters={[["mode", "eq", "registration"]]} sort={[{ key: "created_at", dir: "desc" }]} />
          <Button jenis="utama" icon={Plus} testId="reg-new" onClick={() => { setCreating(true); setFormErr(""); }}>Buat sesi</Button>
        </>
      )} />
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="reg-error" />
      <ResponsiveTable testId="reg-list" rows={rows} rowKey="id" rowTestId={(x) => `reg-session-${x.id}`} loading={loading && !rows.length} error={loadErr} onRetry={load}
        what="pendaftaran awal" empty="Belum ada pendaftaran awal. Buat satu sesi untuk tiap gudang." activeKey={selectedId} rowClassName={(x) => freshClass(freshIds, x.id)}
        onRowClick={(x) => setSelectedId(x.id)}
        columns={[
          { key: "number", header: "Nomor", mobile: "title", render: (x) => <b>{x.number || x.name}</b> },
          { key: "warehouse_name", header: "Gudang", mobile: "subtitle" },
          { key: "node_labels", header: "Bagian yang didaftarkan", lebar: 260, render: (x) => (x.registration?.node_labels || []).join(", ") },
          { key: "freeze", header: "Barang dibekukan", render: (x) => (x.freeze?.active ? "Ya" : "Tidak") },
          { key: "created_at", header: "Tanggal", render: (x) => formatDate(x.created_at) },
          { key: "status", header: "Status", mobile: "badge", render: (x) => <StatusBadge status={x.status} domain="registration" label={STATUS_LABEL[x.status] || x.status_label} /> },
        ]} />
      <ListLimitNote meta={listMeta} noun="sesi" onMore={loadMore} loading={moreBusy} testId="reg-limit" />
      {selectedId && <RegistrationDetailModal key={selectedId} sessionId={selectedId} onChanged={load} onClose={() => setSelectedId("")} />}

      <FormModal open={creating} onClose={() => setCreating(false)} title="Buat pendaftaran awal"
        subtitle="Barangnya baru dibekukan saat sesi dimulai"
        testId="reg-create-modal" onSubmit={create} submitLabel="Buat sesi" submitTestId="reg-create-submit" busy={busy}
        error={formErr} submitDisabled={!form.warehouse_id || (zoneMode && !form.node_ids.length)}>
        <div className="grid gap-3">
          <Isian label="Gudang *"><KNSelect data-testid="reg-create-wh" className="field" value={form.warehouse_id} placeholder="Pilih gudang"
            onValueChange={(v) => setForm({ ...form, warehouse_id: v, node_ids: [] })}
            options={warehouses.map((w) => ({ value: w.id, label: [w.name, w.city].filter(Boolean).join(", ") }))} /></Isian>
          <Isian label="Barang yang dibekukan selama pendaftaran"><KNSelect data-testid="reg-create-freeze" className="field" value={form.freeze_mode}
            onValueChange={(v) => setForm({ ...form, freeze_mode: v })} options={FREEZE_OPTIONS} /></Isian>
          <Isian label="Kode label RFID"><KNSelect data-testid="reg-create-epc" className="field" value={form.epc_mode}
            onValueChange={(v) => setForm({ ...form, epc_mode: v })} options={EPC_OPTIONS} /></Isian>
          {form.warehouse_id && (
            <fieldset data-testid="reg-create-scope">
              <legend className="mb-1 text-fs-13 font-semibold">{zoneMode ? "Zona atau rak yang didaftarkan *" : "Zona atau rak yang didaftarkan; kosong berarti seluruh gudang"}</legend>
              {options.length === 0 && <p className="text-kn-text-2">Gudang ini belum punya zona dan rak.</p>}
              <div className="grid max-h-56 grid-cols-1 gap-1 overflow-auto sm:grid-cols-2">
                {options.map((o) => (
                  <label key={o.id} className={`flex min-h-[32px] items-center gap-2 ${o.kind === "rak" ? "pl-4" : "font-semibold"}`}>
                    <input type="checkbox" checked={form.node_ids.includes(o.id)} onChange={() => toggleNode(o.id)} data-testid={`reg-scope-${o.id}`} />
                    {o.label}
                  </label>
                ))}
              </div>
            </fieldset>
          )}
          <Isian label="Nama, boleh kosong"><input className="field" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} data-testid="reg-create-name" /></Isian>
          <Isian label="Catatan, boleh kosong"><textarea className="field" rows={2} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></Isian>
        </div>
      </FormModal>
    </section>
  );
}
