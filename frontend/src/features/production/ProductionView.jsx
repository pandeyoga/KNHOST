/**
 * ProductionView (R6.4 — Produksi In-House) — BOM (Resep) + Work Order board.
 * Sumber: /api/production/boms, /api/production/work-orders (+ release/complete/cancel),
 * /api/production/summary. Selesai = hasil nyata per roll dan bahan yang dipakai diisi (`SelesaikanWO`) → roll barang jadi
 * (Roll-as-SSOT), dinilai HPP produksi (bahan + overhead). GL-safe (akun Persediaan 1-1300).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { CheckCircle2, ClipboardList, Layers3, Plus, Wallet } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import HelpTip from "../../components/HelpTip";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import PageTabs from "../../components/PageTabs";
import SearchInput from "../../components/SearchInput";
import SaringanPt from "../../components/SaringanPt";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { formatQty } from "../../utils/formatters";
import { compactIDR, entityParam } from "../finance/financeShared";
import { BOMTable, BOMFormModal, prodPerms } from "./ProductionParts";
import SelesaikanWO from "./SelesaikanWO";
import { WOTable, WOCreateModal, WODetailPanel, WO_STATUS, WoStatus, woTombol } from "./ProductionWO";
import { askConfirm, askReason } from "@/services/confirmService";
import { useAppNav } from "../../context/AppNavContext";
import useViewPreset from "../../hooks/useViewPreset";

export default function ProductionView({ selectedEntity, entities, currentUser }) {
  const perms = useMemo(() => prodPerms(currentUser?.permissions), [currentUser]);   // PR-T7 — dari izin
  const [tab, setTab] = useState("wo");
  const { go, canOpen } = useAppNav();
  useViewPreset("production", (p) => { if (p.tab === "bom" || p.tab === "wo") setTab(p.tab); });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [boms, setBoms] = useState([]);
  const [wos, setWos] = useState([]);
  const [summary, setSummary] = useState(null);
  const [warehouses, setWarehouses] = useState([]);
  const [balances, setBalances] = useState([]);

  // modals
  const [bomModal, setBomModal] = useState(null); // {mode:'create'|'edit', bom}
  const [woModal, setWoModal] = useState(false);
  const [detailWo, setDetailWo] = useState(null);
  const [selesaikan, setSelesaikan] = useState(null);   // perintah kerja yang hasilnya sedang diisi
  const [busyId, setBusyId] = useState("");

  const eParam = useMemo(() => entityParam(selectedEntity), [selectedEntity]);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [b, w, s] = await Promise.all([
        axios.get(`${API}/production/boms`, { params: eParam }),
        axios.get(`${API}/production/work-orders`, { params: eParam }),
        axios.get(`${API}/production/summary`, { params: eParam }),
      ]);
      setBoms(b.data || []);
      setWos(w.data || []);
      setSummary(s.data || null);
    } catch (e) {
      setError(apiErrorText(e, "Data produksi gagal dimuat."));
    } finally {
      setLoading(false);
    }
  }, [eParam]);

  const loadRefs = useCallback(async () => {
    try {
      const [wh, bal] = await Promise.all([
        axios.get(`${API}/warehouses`),
        axios.get(`${API}/inventory/balances`, { params: { ...eParam, ringkas: 1 } }),
      ]);
      setWarehouses(Array.isArray(wh.data) ? wh.data : wh.data?.items || []);
      const bd = bal.data;
      setBalances(Array.isArray(bd) ? bd : bd?.items || bd?.balances || []);
    } catch {
      /* referensi opsional; abaikan */
    }
  }, [eParam]);

  useEffect(() => { load(); loadRefs(); }, [load, loadRefs]);

  // ── actions ───────────────────────────────────────────────────────────────
  const saveBom = async (payload, id) => {
    if (id) await axios.patch(`${API}/production/boms/${id}`, payload);
    else await axios.post(`${API}/production/boms`, { ...payload, entity_id: selectedEntity !== "all" ? selectedEntity : undefined });
    setBomModal(null);
    notifySuccess(id ? "BOM diperbarui" : "BOM baru dibuat");
    load();
  };
  // M27 — satu BOM utama per produk hasil (dipakai Rute Produk & perintah kerja).
  const primaryBom = async (bom) => {
    try {
      await axios.patch(`${API}/production/boms/${bom.id}`, { is_primary: true });
      notifySuccess("BOM utama diganti", `${bom.code || bom.name} dipakai untuk ${bom.output_name || "barang ini"}.`);
      load();
    } catch (e) { setError(apiErrorText(e, "Gagal menetapkan BOM utama.")); }
  };
  const deleteBom = async (bom) => {
    const ok = await askConfirm({
      title: `Hapus BOM "${bom.code || bom.name}"?`,
      message: "Resep ini tidak bisa dipakai lagi untuk perintah kerja baru. Perintah kerja yang sudah berjalan tetap memakai "
        + "resep yang tersimpan padanya.",
      confirmLabel: "Hapus BOM",
      danger: true,
      testId: "bom-delete-confirm",
    });
    if (!ok) return;
    try {
      await axios.delete(`${API}/production/boms/${bom.id}`);
      notifySuccess("BOM dihapus");
      load();
    } catch (e) { setError(apiErrorText(e, "Gagal menghapus BOM.")); }
  };
  const createWo = async (payload) => {
    await axios.post(`${API}/production/work-orders`, { ...payload, entity_id: selectedEntity !== "all" ? selectedEntity : undefined });
    setWoModal(false);
    notifySuccess("Perintah kerja dibuat", "Statusnya draf. Rilis bila sudah siap dikerjakan.");
    load();
  };
  // Setiap langkah menyebut akibatnya dulu: rilis membuka pengerjaan, selesai memotong stok bahan, batal menutup perintah.
  const woAction = async (wo, action) => {
    const isi = `${formatQty(wo.planned_qty)} ${wo.output_unit || ""} ${wo.output_name || "barang jadi"}`;
    let body = {};
    if (action === "cancel") {
      const reason = await askReason({ title: `Batalkan ${wo.wo_number}?`, message: `Rencana ${isi} tidak jadi dikerjakan. Stok bahan tidak berubah.`,
        reasonLabel: "Alasan pembatalan", confirmLabel: "Batalkan perintah", danger: true, testId: "wo-cancel-confirm" });
      if (reason === null) return;
      body = { reason };
    } else if (action === "release") {
      if (!(await askConfirm({ title: `Rilis ${wo.wo_number}?`, message: `${isi} siap dikerjakan. Stok bahan belum berubah.`,
        confirmLabel: "Rilis", testId: "wo-release-confirm" }))) return;
    } else {   // PP-06 — hasil nyata dan roll bahan yang dipakai diisi dulu; roll yang bisa dipilih dibaca segar
      setBusyId(wo.id); setError("");
      try { setSelesaikan((await axios.get(`${API}/production/work-orders/${wo.id}`)).data); }
      catch (e) { setError(apiErrorText(e, "Gagal membuka perintah kerja.")); } finally { setBusyId(""); }
      return;
    }
    setBusyId(wo.id);
    setError("");
    try {
      const { data } = await axios.post(`${API}/production/work-orders/${wo.id}/${action}`, body);
      const labels = { release: "dirilis", complete: "selesai", cancel: "dibatalkan" };
      notifySuccess(`${data.wo_number} ${labels[action]}`);
      if (detailWo && detailWo.id === wo.id) setDetailWo(data);
      load();
    } catch (e) {
      const verb = { release: "merilis", complete: "menyelesaikan", cancel: "membatalkan" }[action];
      setDetailWo(null);
      setError(apiErrorText(e, `Gagal ${verb} perintah kerja.`));
    } finally { setBusyId(""); }
  };
  const simpanSelesai = async (isian) => {
    const { data } = await axios.post(`${API}/production/work-orders/${selesaikan.id}/complete`, isian);
    setSelesaikan(null);
    notifySuccess(`${data.wo_number} selesai`, data.qc?.task_id ? "Hasilnya menunggu pemeriksaan di Inspeksi." : "Hasilnya masuk stok.");
    if (detailWo && detailWo.id === data.id) setDetailWo(data);
    load();
  };
  const openDetail = async (wo) => {
    try {
      const { data } = await axios.get(`${API}/production/work-orders/${wo.id}`);
      setDetailWo(data);
    } catch { setDetailWo(wo); }
  };

  const activeBoms = useMemo(() => boms.filter((b) => b.status === "active"), [boms]);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const match = (vals) => { const t = q.trim().toLowerCase(); return !t || vals.some((v) => String(v || "").toLowerCase().includes(t)); };
  const shownWos = wos.filter((w) => (!status || (status === "open" ? ["draft", "released"].includes(w.status) : w.status === status))
    && match([w.wo_number, w.output_name, w.bom_name, w.warehouse_name]));
  const shownBoms = boms.filter((b) => match([b.code, b.name, b.output_name, b.output_sku]));
  const bukaWo = (st) => { setTab("wo"); setStatus((s) => (tab === "wo" && s === st ? "" : st)); };
  const reset = () => { setQ(""); setStatus(""); };
  // G4-22: tanpa BOM aktif tombol dulu membuka jendela buntu; kini mati dengan alasan, dan "Buat BOM dulu" di sampingnya.
  const tanpaBom = !loading && activeBoms.length === 0;

  return (
    <div data-testid="production-view" className="space-y-3">
      <MetricRow testId="prod-angka" items={[
        { label: "Perintah berjalan", value: formatQty(summary?.open ?? 0), hint: "Draf dan dirilis", icon: ClipboardList, testId: "prod-kpi-open",
          onClick: () => bukaWo("open"), active: tab === "wo" && status === "open" },
        { label: "Perintah selesai", value: formatQty(summary?.completed ?? 0), icon: CheckCircle2, testId: "prod-kpi-done",
          onClick: () => bukaWo("completed"), active: tab === "wo" && status === "completed" },
        { label: "Nilai produksi", value: `Rp ${compactIDR(summary?.produced_value || 0)}`, hint: `${formatQty(summary?.produced_qty ?? 0)} unit jadi`,
          icon: Wallet, testId: "prod-kpi-value" },
        { label: "BOM", value: formatQty(summary?.boms ?? boms.length), hint: `${formatQty(activeBoms.length)} aktif`, icon: Layers3,
          testId: "prod-kpi-boms", onClick: () => setTab("bom"), active: tab === "bom" },
      ]} />
      <PageTabs testId="prod-tab" value={tab} onChange={setTab} ariaLabel="Isi produksi" tabs={[
        { key: "wo", label: "Perintah kerja", count: wos.length }, { key: "bom", label: "BOM produksi", count: boms.length }]} />
      <ListToolbar testId="prod-bilah"
        count={loading ? "Memuat…" : tab === "wo" ? `${formatQty(shownWos.length)} perintah kerja` : `${formatQty(shownBoms.length)} BOM`}
        actions={(
          <>
            <span data-testid="production-crosslink">
              {canOpen("process-recipes")
                ? <Button jenis="teks" testId="production-open-recipes" onClick={() => go("process-recipes")}>Resep makloon</Button>
                : <HelpTip text="Celup, cetak, dan finishing di mitra memakai Resep makloon, bukan BOM di sini." />}
            </span>
            {tab === "wo" && perms.createWo && tanpaBom && perms.manageBom && (
              <Button testId="wo-need-bom" onClick={() => { setTab("bom"); setBomModal({ mode: "create" }); }}>Buat BOM dulu</Button>
            )}
            {tab === "wo" && perms.createWo && (
              <Button jenis="utama" icon={Plus} testId="wo-add-button" onClick={() => setWoModal(true)} disabled={tanpaBom}
                title={tanpaBom ? "Belum ada BOM aktif. Perintah kerja dibuat dari BOM." : undefined}>Buat perintah kerja</Button>
            )}
            {tab === "bom" && perms.manageBom && (
              <Button jenis="utama" icon={Plus} testId="bom-add-button" onClick={() => setBomModal({ mode: "create" })}>Tambah BOM</Button>
            )}
          </>
        )}>
        <SearchInput value={q} onChange={setQ} testId="prod-search" placeholder={tab === "wo" ? "Cari nomor, barang, atau gudang" : "Cari kode BOM atau barang"} />
        <SaringanPt />
        {tab === "wo" && (
          <FilterSelect testId="wo-status-filter" ariaLabel="Status" value={status} onChange={setStatus}
            options={[{ key: "", label: "Semua status", count: wos.length },
              { key: "open", label: "Masih berjalan", count: wos.filter((w) => ["draft", "released"].includes(w.status)).length },
              ...Object.entries(WO_STATUS).map(([key, v]) => ({ key, label: v.label, count: wos.filter((w) => w.status === key).length }))]} />
        )}
      </ListToolbar>
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="production-notice" />

      {tab === "wo"
        ? <WOTable wos={shownWos} loading={loading} filtered={Boolean(q.trim() || status)} onReset={reset} perms={perms} busyId={busyId}
            onDetail={openDetail} onAction={woAction} activeKey={detailWo?.id} />
        : <BOMTable boms={shownBoms} loading={loading} filtered={Boolean(q.trim())} onReset={reset} perms={perms}
            onEdit={(b) => setBomModal({ mode: "edit", bom: b })} onDelete={deleteBom} onPrimary={primaryBom} />}

      {bomModal && <BOMFormModal bom={bomModal.bom} onCancel={() => setBomModal(null)} onSave={saveBom} />}
      {woModal && <WOCreateModal boms={activeBoms} warehouses={warehouses} balances={balances} onCancel={() => setWoModal(false)} onCreate={createWo} />}
      {selesaikan && <SelesaikanWO wo={selesaikan} onCancel={() => setSelesaikan(null)} onSelesai={simpanSelesai} />}
      {detailWo && (
        <DetailPopup open onClose={() => setDetailWo(null)} title={detailWo.wo_number} testId="wo-rinci" maxWidth="max-w-2xl"
          subtitle={`${formatQty(detailWo.planned_qty)} ${detailWo.output_unit || ""} ${detailWo.output_name || ""} · ${detailWo.warehouse_name || "gudang tanpa nama"}`}
          badges={<WoStatus status={detailWo.status} />}
          footer={woTombol({ wo: detailWo, perms, busy: busyId === detailWo.id, onAction: (a) => woAction(detailWo, a), awalan: "wo-detail", besar: true })}>
          <WODetailPanel wo={detailWo} />
        </DetailPopup>
      )}
    </div>
  );
}
