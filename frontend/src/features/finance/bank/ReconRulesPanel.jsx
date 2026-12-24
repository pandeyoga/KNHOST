/**
 * ReconRulesPanel (FASE G-8) — aturan pencocokan yang dipelajari sistem dari kebiasaan, tetapi baru berlaku sesudah disetujui
 * orang (`POST …/rules/{id}/decide`). Sistem hanya menawarkan sesudah pola yang sama dicocokkan manual beberapa kali
 * (ambangnya di Aturan Keuangan).
 *
 * G7-L6 — sebelum menyetujui, mutasi yang akan kena bisa dilihat dulu (`GET …/rules/{id}/matches`, hanya membaca).
 */
import { useEffect, useMemo, useState } from "react";
import { Check, Eye, PauseCircle, X } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import FilterSelect from "../../../components/FilterSelect";
import { HelpTip } from "../../../components/ListPageParts";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import useListSearch from "../../../hooks/useListSearch";
import { formatCurrency, formatDate } from "../../../utils/formatters";
import Rincian from "../../settings/Rincian";

const STATUS = { suggested: ["Menunggu persetujuan", "warning"], active: ["Aktif", "success"], rejected: ["Ditolak", "neutral"] };
const statusDari = (r) => STATUS[r.status] || STATUS.suggested;
const Status = ({ r }) => <StatusBadge testId={`recon-rule-status-${r.id}`} tone={statusDari(r)[1]} label={statusDari(r)[0]} />;
const arah = (r) => (r.direction === "in" ? "Uang masuk" : "Uang keluar");
const pola = (r) => r.sample_desc || r.desc_key;
const BANTUAN = "Bila pola berita transfer yang sama dicocokkan beberapa kali, sistem menawarkan aturan. Sesudah disetujui, mutasi berikutnya "
  + "dari pola itu lebih mudah tercocok sendiri. Aturan tidak pernah aktif tanpa persetujuan.";

function ContohMutasi({ rule }) {
  const [d, setD] = useState(null);
  const [error, setError] = useState(null);
  const muat = () => {
    setD(null); setError(null);
    axios.get(`${API}/bank-reconciliation/rules/${rule.id}/matches`).then((r) => setD(r.data)).catch(setError);
  };
  useEffect(muat, [rule.id]);
  const rows = d?.rows || [];
  return (
    <section className="mt-4" data-testid="recon-rule-contoh">
      <h4 className="cfg-section-title">Mutasi yang akan kena aturan ini</h4>
      {d ? (
        <p className="mb-2 text-fs-13" data-testid="recon-rule-contoh-jumlah">
          {d.waiting > 0 ? `${d.waiting} mutasi menunggu dicocokkan` : "Tidak ada mutasi yang menunggu dicocokkan"}{d.account_name ? ` di ${d.account_name}` : ""}.
          {d.matched > 0 ? ` ${d.matched} mutasi berpola sama sudah dicocokkan.` : ""}{d.waiting > rows.length ? ` Tampil ${rows.length} terbaru.` : ""}
        </p>
      ) : null}
      <ResponsiveTable testId="recon-rule-contoh-tabel" rows={rows} loading={!d && !error} error={error} onRetry={muat} what="mutasi" columns={[
        { key: "stmt_date", header: "Tanggal", mobile: "subtitle", render: (x) => formatDate(x.stmt_date) },
        { key: "description", header: "Berita transfer", mobile: "title", wrap: true },
        { key: "amount", header: "Nilai", align: "right", mobile: "amount", render: (x) => formatCurrency(x.amount) },
      ]} empty="Belum ada mutasi baru berpola ini. Aturan akan dipakai untuk mutasi berikutnya." />
    </section>
  );
}

export default function ReconRulesPanel({ rules, onReload, onError, onNotify }) {
  const [busy, setBusy] = useState("");
  const [status, setStatus] = useState("");
  const [bukaId, setBukaId] = useState("");
  const buka = (rules || []).find((r) => r.id === bukaId);

  async function decide(rule, action, label) {
    setBusy(rule.id + action);
    try {
      await axios.post(`${API}/bank-reconciliation/rules/${rule.id}/decide`, { action, dari: rule.status });
      onNotify(`Aturan “${rule.counterparty || pola(rule)}” ${label}.`);
      setBukaId("");
      await onReload();
    } catch (e) { setBukaId(""); onError(e); } finally { setBusy(""); }
  }
  const tersaring = useMemo(() => (rules || []).filter((r) => !status || r.status === status), [rules, status]);
  const srch = useListSearch(tersaring, ["sample_desc", "desc_key", "counterparty"], { testId: "recon-rules" });
  // Yang menunggu persetujuan hanya bisa disetujui sesudah contohnya dibuka: tombol di baris membuka jendela itu.
  const tombol = (r) => (
    <>
      {r.status !== "rejected" && <Button jenis="bahaya" icon={X} testId={`recon-rule-reject-${r.id}`} disabled={!!busy} onClick={() => decide(r, "reject", "ditolak")}>Tolak</Button>}
      {r.status === "active" && <Button icon={PauseCircle} testId={`recon-rule-suspend-${r.id}`} disabled={!!busy} onClick={() => decide(r, "suspend", "ditangguhkan")}>Tangguhkan</Button>}
      {r.status !== "active" && <Button jenis="utama" icon={Check} testId={`recon-rule-activate-${r.id}`} sibuk={busy === r.id + "activate"} onClick={() => decide(r, "activate", "disetujui")}>Setujui</Button>}
    </>
  );
  const kolom = [
    { key: "sample_desc", header: "Berita transfer", mobile: "title", render: (r) => <span title={pola(r)}>{pola(r)}</span> },
    { key: "counterparty", header: "Pihak", mobile: "subtitle", render: (r) => r.counterparty || "Tidak dikenali" },
    { key: "direction", header: "Arah", mobile: "field", render: arah },
    { key: "hits", header: "Kali dicocokkan", align: "right", mobile: "field", render: (r) => r.hits || 0 },
    { key: "status", header: "Status", mobile: "badge", render: (r) => <Status r={r} /> },
  ];
  return (
    <div data-testid="recon-rules-panel">
      <ListToolbar testId="recon-rules-bilah" count={rules ? `${srch.shown.length} aturan` : ""}>
        <SearchInput value={srch.q} onChange={srch.setQ} placeholder="Cari berita transfer atau pihak" testId="recon-rules-search" />
        <FilterSelect testId="recon-rules-status" ariaLabel="Status" value={status} onChange={setStatus}
          options={[{ key: "", label: "Semua status" }, ...Object.entries(STATUS).map(([key, [label]]) => ({ key, label }))]} />
        <HelpTip text={BANTUAN} testId="recon-rules-help" label="Tentang aturan pencocokan" />
      </ListToolbar>
      <ResponsiveTable testId="recon-rules-table" rows={srch.pageRows} columns={kolom} loading={!rules} what="aturan"
        rowTestId={(r) => `recon-rule-${r.id}`} onRowClick={(r) => setBukaId(r.id)} activeKey={bukaId} footer={srch.pager}
        actions={(r) => <Button kecil icon={Eye} testId={`recon-rule-open-${r.id}`} onClick={() => setBukaId(r.id)}>{r.status === "suggested" ? "Periksa" : "Lihat"}</Button>}
        filtered={!!(srch.q.trim() || status)} onReset={() => { srch.setQ(""); setStatus(""); }}
        empty={(srch.q.trim() || status) ? null : "Belum ada aturan. Aturan muncul sendiri sesudah pola yang sama dicocokkan beberapa kali di Rekonsiliasi Bank."} />
      <DetailPopup open={!!buka} onClose={() => setBukaId("")} title={buka?.counterparty || "Aturan pencocokan"} testId="recon-rule-rincian"
        maxWidth="max-w-3xl" badges={buka ? <Status r={buka} /> : null} footer={buka ? tombol(buka) : null}>
        {buka ? (
          <>
            <Rincian isi={[["Contoh berita transfer", pola(buka)], ["Pola yang dicari", buka.desc_key], ["Arah", arah(buka)],
              ["Sudah dicocokkan manual", `${buka.hits || 0} kali`],
              buka.decided_by ? ["Diputuskan oleh", `${buka.decided_by}, ${formatDate(buka.decided_at)}`] : null]} />
            <ContohMutasi rule={buka} />
          </>
        ) : null}
      </DetailPopup>
    </div>
  );
}
