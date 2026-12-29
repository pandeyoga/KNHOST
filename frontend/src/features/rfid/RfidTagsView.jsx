/** Tag RFID: roll bertag dan belum bertag, cetak & verifikasi, antrean printer, ganti tag. Memasang tag tidak mengubah stok. */
import { useEffect, useRef, useState } from "react";
import { Printer, Tag, Trash2, Zap } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import ExportMenu from "../../components/ExportMenu";   // FIX-4: tombol baku Unduh (Excel/CSV, Pusat Export)
import ListToolbar from "../../components/ListToolbar";
import PageTabs from "../../components/PageTabs";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import SearchInput from "../../components/SearchInput";
import SaringanGudang from "../../components/SaringanGudang";
import SaringanPt from "../../components/SaringanPt";
import { canCurrent } from "../../config/roles";
import usePagedRows from "../../hooks/usePagedRows";
import { LIVE_HEAVY_MIN_MS } from "../../hooks/useLive";
import { liveLimit } from "../../hooks/useLiveList";
import axios, { API } from "../../services/apiClient";
import { askConfirm } from "../../services/confirmService";
import { docStatusLabel } from "../../utils/docStatus";
import { notifySuccess } from "../../utils/feedback";
import { formatQty } from "../../utils/formatters";
import { reprintRollLabel } from "../../utils/rollLabels";
import ListLimitNote from "../wms/ListLimitNote";   // FIX-5 (B3b LST-01)
import { useTunda } from "../mobile/bersama/bagian";
import PrinterQueuePanel from "./PrinterQueuePanel";
import { RollTagActionModal } from "./PrinterModals";
import RetagRollsPanel from "./RetagRollsPanel";   // KODE Task 8: ganti tag massal roll bertag
import RfidPrintVerifyPanel from "./RfidPrintVerifyPanel";
import { fmtTime, RfidHeader, useWarehouses } from "./rfidShared";
import { RFID_TOPICS, useRfidLive, useTurnLoader } from "./useRfidLive";   // DS-T17: data seketika

export default function RfidTagsView({ currentUser, selectedEntity }) {
  const [tab, setTab] = useState("tags");
  const { whId, setWhId, whOpts, warehouses } = useWarehouses();
  const [summary, setSummary] = useState(null);
  const [tags, setTags] = useState([]);
  // FIX-5 (B3b LST-01) — label tab dulu "(1000)" = panjang potongan server; kini jumlah sungguhan + "Muat berikutnya".
  const [tagMeta, setTagMeta] = useState(null);
  const [tagMoreBusy, setTagMoreBusy] = useState(false);
  // Kata carinya disaring server di semua tag dan roll, bukan di baris yang kebetulan sudah dimuat.
  const [cari, setCari] = useState({ tags: "", untagged: "" });
  const tunda = { tags: useTunda(cari.tags.trim()), untagged: useTunda(cari.untagged.trim()) };
  const ketik = (k) => (v) => setCari((x) => ({ ...x, [k]: v }));
  const halT = usePagedRows(tags, { pageSize: 25, testId: "rfid-tags-pager" });
  const [nSemua, setNSemua] = useState(null);       // jumlah tag tanpa kata cari, untuk label tab
  const [untagged, setUntagged] = useState([]);
  const [untagMeta, setUntagMeta] = useState(null);   // FIX-7 (B3b LST-01) — jumlah sungguhan roll belum ber-tag
  const [untagMoreBusy, setUntagMoreBusy] = useState(false);
  // UAT 24 Okt (audit UI tahap 2) — tab Belum Ber-tag dulu merender 500 kartu sekaligus tanpa paginasi.
  const halU = usePagedRows(untagged, { pageSize: 25, testId: "rfid-untagged-pager" });
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);   // galat MUAT (`useTurnLoader`): dihapus muat yang berhasil
  // Ulasan akhir I3 — galat AKSI (cetak label, encode, pensiun, muat berikutnya): tetap tampil sampai ditutup atau aksi
  // berikutnya; muat diam per sinyal tidak menghapusnya.
  const [aksiError, setAksiError] = useState(null);
  // PREP-F — cetak ulang teks (EPC tetap) vs ganti tag (EPC baru) untuk tag aktif; tombol mengikuti izin.
  const [tagAction, setTagAction] = useState(null);
  const canTagAction = canCurrent("wms", "print") || canCurrent("wms", "approve");
  // Cetak ulang label QR roll (rusak/hilang) — data roll segar dari /rfid/lookup.
  const reprintByCode = async (code) => {
    if (!code) return;
    setBusy(true); setAksiError(null);
    try {
      const { data } = await axios.get(`${API}/rfid/lookup`, { params: { code, record: false } });
      await reprintRollLabel(data.roll, data.product_name);
      const { data: p } = await axios.post(`${API}/rfid/rolls/${data.roll.id}/label-prints`, { channel: "browser" });
      notifySuccess(`Label ${data.roll?.roll_no} dicetak`, `Cetak ke-${p.print_seq}, isi ${formatQty(p.qty)} ${p.unit || ""}.`);
    }
    catch (e) { setAksiError(e); } finally { setBusy(false); }
  };

  // DS-T17 — sinyal seketika (`rfid`/`handheld`/`inventory`): muat ulang diam; daftar yang sudah diperpanjang "Muat berikutnya"
  // dimuat ulang sepanjang itu (maks. 2.000) supaya tidak menyusut.
  // Fix ronde 1 — muat diam peka tab (pemuat ringan): ringkasan + HANYA daftar yang terlihat (tab "print"/"printers": ringkasan
  // saja — panel anaknya punya pendengar sendiri); jarak minimum `LIVE_HEAVY_MIN_MS`. Daftar tab lain dimuat saat tab dibuka.
  const hanya = useRef("");      // kata carinya berganti: cukup daftar itu yang dimuat ulang
  const saring = (k) => ({ ...(whId ? { warehouse_id: whId } : {}), ...(tunda[k] ? { q: tunda[k] } : {}) });
  const ambil = async (turn) => {
    const satu = hanya.current;
    hanya.current = "";
    const params = whId ? { warehouse_id: whId } : {};
    const perlu = (k) => (satu ? satu === k : !turn.quiet || tab === k);
    const [s, t, u] = await Promise.all([
      axios.get(`${API}/rfid/summary`, { params }),
      perlu("tags") ? axios.get(`${API}/rfid/tags`, { params: { ...saring("tags"), status: "active", ...(turn.quiet ? liveLimit(tags.length, 1000, 2000) : {}) } }) : null,
      perlu("untagged") ? axios.get(`${API}/rfid/untagged-rolls`, { params: { ...saring("untagged"), ...(turn.quiet ? liveLimit(untagged.length, 500, 2000) : {}) } }) : null,
    ]);
    return { s, t, u };
  };
  const terapkan = ({ s, t, u }) => {
    setSummary(s.data);
    if (t) {
      setTags(t.data.tags || []);
      setTagMeta(t.data.total !== undefined ? { total: t.data.total, truncated: !!t.data.truncated,
        shown: (t.data.tags || []).length, skip: 0 } : null);
      if (!tunda.tags) setNSemua(t.data.total ?? null);
    }
    if (u) {
      setUntagged(u.data.rolls || []);
      setUntagMeta(u.data.total !== undefined ? { total: u.data.total, truncated: !!u.data.truncated,
        shown: (u.data.rolls || []).length, skip: 0 } : null);
    }
  };
  const load = useTurnLoader(ambil, terapkan, { setBusy: setLoading, setError });
  useEffect(() => { load(); }, [whId, selectedEntity]); // eslint-disable-line
  const cariLalu = useRef(tunda);
  useEffect(() => {
    const ganti = ["tags", "untagged"].find((k) => cariLalu.current[k] !== tunda[k]);
    cariLalu.current = tunda;
    if (ganti) { hanya.current = ganti; (ganti === "tags" ? halT : halU).setPage(1); load(); }
  }, [tunda.tags, tunda.untagged]); // eslint-disable-line react-hooks/exhaustive-deps
  useRfidLive(RFID_TOPICS.tags, load, { minIntervalMs: LIVE_HEAVY_MIN_MS });
  // Tab berganti ke daftar yang tadinya dilewati muat diam → segarkan diam sekali.
  const tabAwal = useRef(tab);
  useEffect(() => {
    if (tabAwal.current === tab) return;
    tabAwal.current = tab;
    if (tab === "tags" || tab === "untagged") load({ quiet: true });
  }, [tab]); // eslint-disable-line react-hooks/exhaustive-deps
  const loadMoreTags = async () => {
    setTagMoreBusy(true); setAksiError(null);
    try {
      const t = await axios.get(`${API}/rfid/tags`, { params: { ...saring("tags"), status: "active",
        skip: tags.length } });
      const next = [...tags, ...(t.data.tags || [])];
      setTags(next);
      setTagMeta({ total: t.data.total, truncated: !!t.data.truncated, shown: next.length, skip: 0 });
    } catch (e) { setAksiError(e.response?.data?.detail || e.message || "Gagal memuat tag"); } finally { setTagMoreBusy(false); }
  };

  const loadMoreUntagged = async () => {   // FIX-7 (B3b LST-01) — dulu 500 roll tanpa tanda
    setUntagMoreBusy(true); setAksiError(null);
    try {
      const u = await axios.get(`${API}/rfid/untagged-rolls`, { params: { ...saring("untagged"), skip: untagged.length } });
      const seen = new Set(untagged.map((r) => r.id));
      const next = [...untagged, ...(u.data.rolls || []).filter((r) => !seen.has(r.id))];
      setUntagged(next);
      setUntagMeta({ total: u.data.total, truncated: next.length < u.data.total, shown: next.length, skip: 0 });
    } catch (e) { setAksiError(e.response?.data?.detail || e.message || "Gagal memuat roll"); } finally { setUntagMoreBusy(false); }
  };

  const encode = async (rollId) => {
    setBusy(true); setAksiError(null);
    try { await axios.post(`${API}/rfid/tags/encode`, { roll_id: rollId }); notifySuccess("Tag dipasang", "Roll sudah punya tag."); await load(); }
    catch (e) { setAksiError(e.response?.data?.detail || "Gagal memasang tag"); } finally { setBusy(false); }
  };
  // UAT 24 Okt (audit UI tahap 2) — Auto-Encode & Pensiunkan dulu langsung POST/DELETE sekali klik (aksi massal
  // tak bisa dibatalkan). Server meng-encode paling banyak 200 roll per klik (rfid_service.auto_encode cap=200).
  const whName = whId ? (warehouses.find((w) => w.id === whId)?.name || "gudang terpilih") : "semua gudang";
  const autoEncode = async () => {
    const total = Math.max(summary?.untagged_rolls ?? 0, untagged.length);
    const n = Math.min(total, 200);
    const totalTxt = total.toLocaleString("id-ID");
    if (!(await askConfirm({
      title: `Pasang tag otomatis untuk ${n.toLocaleString("id-ID")} roll di ${whName}?`,
      message: `Tag baru dibuat untuk roll yang belum punya, paling banyak 200 roll sekali klik (${totalTxt} roll belum bertag). Pembatalannya hanya satu per satu.`,
      danger: true, confirmLabel: "Pasang tag",
    }))) return;
    setBusy(true); setAksiError(null);
    try { const r = await axios.post(`${API}/rfid/tags/auto-encode`, { warehouse_id: whId || null }); notifySuccess("Tag dipasang", `${r.data.encoded} roll sekarang punya tag.`); await load(); }
    catch (e) { setAksiError(e.response?.data?.detail || "Gagal memasang tag otomatis"); } finally { setBusy(false); }
  };
  const retire = async (t) => {
    if (!(await askConfirm({
      title: `Lepas tag roll ${t.roll_no || ""}?`,
      message: `Tag ${t.epc} tidak dipakai lagi. Roll${t.product_name ? ` ${t.product_name}` : ""} kembali ke daftar Belum bertag.`,
      danger: true, confirmLabel: "Lepas tag",
    }))) return;
    setBusy(true); setAksiError(null);
    try { await axios.delete(`${API}/rfid/tags/${t.id}`); notifySuccess("Tag dilepas", "Roll kembali tanpa tag."); await load(); }
    catch (e) { setAksiError(e.response?.data?.detail || "Gagal melepas tag"); } finally { setBusy(false); }
  };

  const nTag = tagMeta?.total ?? tags.length;
  const nCocok = untagMeta?.total ?? untagged.length;
  const nBelum = summary?.untagged_rolls ?? untagged.length;
  const teksBelum = formatQty(nBelum);   // PP-05 (PG-659) — server menghitung semuanya
  const gudang = whId && ["warehouse_id", "eq", whId];

  return (
    <div data-testid="rfid-tags-view" className="space-y-3">
      <RfidHeader icon={Tag} testId="rfid-tags-header" title="Tag RFID" subtitle="Memasang tag ke roll tidak mengubah stok." />
      {aksiError && <ErrorNotice message={aksiError} onDismiss={() => setAksiError(null)} testId="rfid-tags-action-error" />}

      {/* Fase 4 · R3 (L-01/L-02): tab baku; testid `rfid-tab-*` tetap. */}
      <PageTabs value={tab} onChange={setTab} testId="rfid-tab" ariaLabel="Tag RFID" tabs={[
        { key: "tags", label: "Sudah bertag", count: loading ? undefined : formatQty(nSemua ?? nTag) },
        { key: "untagged", label: "Belum bertag", count: loading ? undefined : teksBelum },
        { key: "print", label: "Cetak & Verifikasi" },
        { key: "printers", label: "Antrean Printer" },
        ...(canCurrent("wms", "approve") ? [{ key: "retag", label: "Ganti Tag" }] : []),
      ]} aksi={<SaringanGudang testId="rfid-tags-wh" value={whId} onChange={setWhId} options={whOpts} />} />

      {tab === "print" ? (
        <RfidPrintVerifyPanel whId={whId} selectedEntity={selectedEntity} onChanged={load} />
      ) : tab === "printers" ? (
        <PrinterQueuePanel whId={whId} />
      ) : tab === "retag" ? (
        <RetagRollsPanel whId={whId} />
      ) : tab === "tags" ? (
        <section className="space-y-2">
          <ListToolbar testId="rfid-tags-toolbar" count={loading ? "" : `${formatQty(nTag)} tag`} actions={(
            <ExportMenu dataset="rfid_tags" label="tag-rfid-aktif" testId="rfid-tags-export" search={cari.tags} filters={[["status", "eq", "active"], gudang]} sort={[{ key: "encoded_at", dir: "desc" }]} />
          )}>
            <SearchInput value={cari.tags} onChange={ketik("tags")} placeholder="Cari roll, barang, lot, atau kode tag" testId="rfid-tags-search" />
            <SaringanPt />
            {summary && <span className="text-fs-13 text-kn-text-2" data-testid="rfid-stat">{formatQty(summary.tags_total ?? 0)} tag pernah dibuat{summary.devices_total ? `, ${summary.devices_online ?? 0} dari ${summary.devices_total} pembaca hidup` : ""}</span>}
          </ListToolbar>
          <ListLimitNote meta={tagMeta} noun="tag" onMore={loadMoreTags} loading={tagMoreBusy} testId="rfid-tags-limit" />
          <ResponsiveTable testId="rfid-tag" rows={halT.pageRows} rowKey="id" footer={tags.length > 25 ? halT.pager : null} what="tag" loading={loading} error={error} onRetry={load} filtered={!!tunda.tags} onReset={() => ketik("tags")("")}
            empty="Belum ada tag aktif. Pasang tag di tab Belum bertag." columns={[
              { key: "roll_no", header: "Roll", render: (t) => <b>{t.roll_no}</b> },
              { key: "product_name", header: "Barang", mobile: "subtitle", lebar: 280, render: (t) => <span title={t.sku}>{t.product_name || t.sku}</span> },
              { key: "lot", header: "Lot" },
              { key: "last_seen", header: "Terakhir terbaca", render: (t) => (t.last_seen_at ? `${fmtTime(t.last_seen_at)}${t.last_seen_location ? `, ${t.last_seen_location}` : ""}` : <span className="text-kn-text-2">Belum terbaca</span>) },
              { key: "epc", header: "Kode tag", lebar: 230, render: (t) => <span className="font-mono">{t.epc}</span> },
            ]} actions={(t) => (
              <span className="inline-flex items-center gap-1">
                <Button kecil icon={Printer} testId={`rfid-reprint-${t.id}`} disabled={busy} onClick={() => reprintByCode(t.roll_id || t.roll_no)}>Cetak label</Button>
                <RowMenu testId={`rfid-tag-menu-${t.id}`} items={[
                  canTagAction && { key: "ganti", label: "Cetak ulang atau ganti tag RFID", icon: Tag, disabled: busy, testId: `rfid-tag-action-${t.id}`,
                    onClick: () => setTagAction({ roll_id: t.roll_id, roll_no: t.roll_no, epc: t.epc }) },
                  { key: "lepas", label: "Lepas tag", icon: Trash2, bahaya: true, disabled: busy, testId: `rfid-retire-${t.id}`, onClick: () => retire(t) },
                ]} />
              </span>
            )} />
        </section>
      ) : (
        <section className="space-y-2">
          <ListToolbar testId="rfid-untagged-toolbar" count={loading ? "" : `${tunda.untagged ? formatQty(nCocok) : teksBelum} roll`} actions={(
            <>
              <ExportMenu dataset="inventory_rolls" label="roll-belum-bertag" testId="rfid-untagged-export" search={cari.untagged}
                filters={[["rfid_tag_id", "empty"], ["length_remaining", "gt", 0], gudang,
                  ["status", "in", ["available", "reserved", "committed", "picked", "packed", "hold", "wip", "quarantine", "blocked", "damaged"]]]} />
              <Button jenis="utama" icon={Zap} testId="rfid-auto-encode" disabled={busy || nBelum === 0} onClick={autoEncode}>Pasang tag otomatis</Button>
            </>
          )}>
            <SearchInput value={cari.untagged} onChange={ketik("untagged")} placeholder="Cari roll, barang, atau lot" testId="rfid-untagged-search" />
          </ListToolbar>
          <ListLimitNote meta={untagMeta} noun="roll" onMore={loadMoreUntagged} loading={untagMoreBusy} testId="rfid-untagged-limit" />
          <ResponsiveTable testId="rfid-untagged-table" rows={halU.pageRows} rowKey="id" rowTestId={(r) => `rfid-untagged-${r.id}`} footer={untagged.length > 25 ? halU.pager : null} what="roll" loading={loading} error={error} onRetry={load}
            filtered={!!tunda.untagged} onReset={() => ketik("untagged")("")} empty="Semua roll sudah bertag." columns={[
              { key: "roll_no", header: "Roll", render: (r) => <b>{r.roll_no}</b> },
              { key: "product_name", header: "Barang", mobile: "subtitle", lebar: 300, render: (r) => <span title={r.sku}>{r.product_name || r.sku}</span> },
              { key: "lot", header: "Lot" },
              { key: "length_remaining", header: "Sisa", align: "right", mobile: "amount", render: (r) => `${formatQty(r.length_remaining)} ${r.unit}` },
              { key: "status", header: "Keadaan", mobile: "badge", render: (r) => docStatusLabel(r.status) },
            ]} actions={(r) => (
              <span className="inline-flex items-center gap-1">
                <Button kecil icon={Tag} testId={`rfid-encode-${r.id}`} disabled={busy} onClick={() => encode(r.id)}>Pasang tag</Button>
                <RowMenu testId={`rfid-untagged-menu-${r.id}`} items={[{ key: "label", label: "Cetak label QR", icon: Printer, disabled: busy, testId: `rfid-untagged-reprint-${r.id}`, onClick: () => reprintByCode(r.id) }]} />
              </span>
            )} />
        </section>
      )}
      {tagAction && <RollTagActionModal roll={tagAction} onClose={() => setTagAction(null)} onDone={() => load()} />}
    </div>
  );
}
