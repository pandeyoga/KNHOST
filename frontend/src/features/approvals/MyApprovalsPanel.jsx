/**
 * MyApprovalsPanel (PS-20 / D-14) — antrean **matriks persetujuan divisi** yang bisa langsung ditindak.
 *
 * Fase 3 · P3 (D-06, keputusan pemilik): layar "Persetujuan Saya" (`my-approvals`) digabung ke **Pusat
 * Persetujuan** sebagai tab "Matriks divisi" (digerbang `canSeeMatrix` = peran yang dulu membuka `my-approvals`).
 * `MyApprovalsView` tetap ada sebagai pembungkus tipis (rute cadangan alias, P8).
 *
 * Menjawab keputusan pemilik: matriks persetujuan divisi MENGIKAT, dan approver butuh SATU antrean:
 *   • tahap: ACC Desain · ACC Sample · PO Custom (2 tingkat) · Permintaan Pembelian · Klaim selisih makloon.
 *   • Setiap baris jujur: bila tidak boleh diputuskan, alasannya ditulis (peran salah, pemisahan tugas, atau sample
 *     belum punya round ACC) — tombol tidak disembunyikan.
 *   • Jejak persetujuan (siapa memutus apa, termasuk percobaan yang ditolak sistem).
 * ACC Sample sengaja TIDAK diputuskan dari sini (butuh pemenang supplier + harga → layar Permintaan Sample).
 * PO Custom diputus lewat dialog BERSAMA `services/approvalDecisions.js` (D-07) — sama dengan Pesanan Khusus & HP.
 *
 * Props: `currentUser` · `selectedEntity` (bawaan PT header) · `onNavigate(view)` (bawaan `useAppNav().go`)
 *   · `embedded` (di dalam tab inbox: judul "Matriks divisi").
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Check, ExternalLink, X } from "lucide-react";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import HelpTip from "../../components/HelpTip";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import { MUAT_ULANG_EVENT } from "../../utils/refreshSignal";
import { lamaTunggu, nadaTunggu } from "./queueActions";
import { formatCurrency, formatDate, formatDesimalInText } from "../../utils/formatters";
import { actorLabel } from "../../utils/actorLabel";
import { can } from "../../config/roles";
import axios, { API } from "../../services/apiClient";
import { useAppNav } from "../../context/AppNavContext";
import { useEntityScope } from "../../context/EntityScopeContext";
import { approveSpecialOrder, rejectSpecialOrder, decisionErrorText } from "../../services/approvalDecisions";
import { apiErr, approvalMatrixLog, myApprovalQueue } from "./approvalsMatrixApi";
import { STAGE_META, ChainPills, EnforcementPills, ApprovalLogSection } from "./myApprovalsParts";
import MyApprovalDecisionModal from "./MyApprovalDecisionModal";

/** Baris PO Custom matriks → bentuk pesanan yang dipakai dialog bersama. */
const asOrder = (it) => ({ id: it.id, number: it.number, customer_name: it.customer_name,
  total_amount: it.amount, custom_item: { description: it.title } });

export default function MyApprovalsPanel({ currentUser, selectedEntity: entityProp, onNavigate, embedded = false }) {
  const nav = useAppNav();
  const scope = useEntityScope();
  const selectedEntity = entityProp ?? scope.selectedEntity;
  const openView = (view) => { if (!view) return; if (onNavigate) onNavigate(view); else nav.go(view); };
  const [data, setData] = useState(null);
  const [logRows, setLogRows] = useState([]);
  const [onlyViolations, setOnlyViolations] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [stage, setStage] = useState("");
  const [msg, setMsg] = useState(null);
  const [modal, setModal] = useState(null);   // {item, action:'approve'|'reject'}
  const [busyId, setBusyId] = useState("");
  const [bukaId, setBukaId] = useState("");

  const params = useMemo(() => {
    const p = {};
    if (selectedEntity && selectedEntity !== "all") p.entity_id = selectedEntity;
    return p;
  }, [selectedEntity]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [q, lg] = await Promise.all([
        myApprovalQueue(params),
        approvalMatrixLog({ ...params, limit: 40, only_violations: onlyViolations }),
      ]);
      setData(q || null);
      setLogRows((lg && lg.items) || []);
      setError("");
    } catch (e) {
      setError(apiErr(e, "Gagal memuat antrean persetujuan."));
    } finally {
      setLoading(false);
    }
  }, [params, onlyViolations]);

  useEffect(() => {
    load();
    window.addEventListener(MUAT_ULANG_EVENT, load);
    return () => window.removeEventListener(MUAT_ULANG_EVENT, load);
  }, [load]);

  // G5-22 — pengaju dulu tampil sebagai email mentah ("admin@kainnusantara.id"); kini nama (email di tooltip).
  const [userNames, setUserNames] = useState({});
  useEffect(() => {
    if (!can(currentUser?.permissions, "user", "view")) return;
    axios.get(`${API}/users`).then((r) => {
      const m = {};
      (Array.isArray(r.data) ? r.data : r.data?.items || []).forEach((u) => { if (u.email) m[String(u.email).toLowerCase()] = u.name; });
      setUserNames(m);
    }).catch(() => {});
  }, [currentUser]);
  const personText = (v) => {
    const s = String(v || "");
    if (!s.includes("@")) return actorLabel(s);
    if (currentUser?.email && s.toLowerCase() === String(currentUser.email).toLowerCase()) return currentUser.name || s;
    return userNames[s.toLowerCase()] || s.split("@")[0].replace(/[._-]+/g, " ").replace(/(^|\s)\S/g, (c) => c.toUpperCase());
  };

  const items = (data?.items || []).filter((it) => !stage || it.stage === stage);
  const d = useDaftarLokal(items, (it) => [it.number, it.title, it.customer_name, it.doc_number, it.label, it.summary, it.requester_name, it.stage_label],
    { reset: stage });
  const kunci = (it) => `${it.stage}-${it.id}-${it.step_seq || 0}`;
  const dibuka = (data?.items || []).find((it) => kunci(it) === bukaId) || null;
  const counts = data?.counts || {};

  async function decide(item, action) {
    setMsg(null);
    if (item.stage !== "po_custom") { setModal({ item, action }); return; }
    // D-07 — PO Custom: dialog bersama (catatan opsional / alasan ≥5 huruf, pesan hasil berantai).
    setBusyId(item.id);
    try {
      const res = await (action === "approve" ? approveSpecialOrder : rejectSpecialOrder)(asOrder(item));
      if (res === null) return;
      setMsg({ ok: true, text: `${item.number} — ${res.message}` });
      await load();
    } catch (e) {
      setMsg({ ok: false, text: decisionErrorText(e) });
    } finally { setBusyId(""); }
  }

  const alasan = (it) => (!it.can_decide && (it.block_reasons || [])[0]) || "";
  const tombolPutusan = (it, sfx = "", kecil = true) => (
    <>
      <Button kecil={kecil} jenis={kecil ? "biasa" : "bahaya"} icon={kecil ? null : X} disabled={!it.can_decide || busyId === it.id} title={alasan(it) || undefined}
        testId={`my-approvals-reject-${sfx}${it.id}`} onClick={() => decide(it, "reject")}>Tolak</Button>
      <Button kecil={kecil} jenis={kecil ? "biasa" : "utama"} icon={kecil ? null : Check} sibuk={busyId === it.id} disabled={!it.can_decide} title={alasan(it) || undefined}
        testId={`my-approvals-approve-${sfx}${it.id}`} onClick={() => decide(it, "approve")}>Setujui</Button>
    </>
  );
  // ACC Sample memilih pemenang + harga → selalu di layar Permintaan Sample. Yang tidak boleh diputus menulis alasannya.
  const aksiBaris = (it) => (it.stage === "sample_acc" ? (
    <Button kecil testId={`my-approvals-open-${it.id}`} onClick={() => openView(it.view)}>Pilih pemenang</Button>
  ) : it.can_decide ? <span className="inline-flex items-center gap-1.5">{tombolPutusan(it)}</span> : (
    <span className="inline-block max-w-[190px] truncate align-middle text-fs-12 text-kn-danger-text" title={alasan(it)}
      data-testid={`my-approvals-blocked-${it.id}`}>{alasan(it) || "Belum bisa diputus"}</span>
  ));
  const pengaju = (it) => (
    <span title={it.requester_account || (String(it.requester || "").includes("@") ? it.requester : undefined)}
      data-testid={`my-approvals-requester-${it.id}`}>{personText(it.requester)}</span>
  );
  const tahap = (it) => (it.doc_type === "makloon_order" && it.doc_label) || STAGE_META[it.stage]?.label || it.stage_label || it.stage;
  const kolom = [
    { key: "number", header: "Dokumen", mobile: "title",
      render: (it) => <><span className="font-semibold">{it.number}</span>{it.step_seq ? <span className="ml-1 text-kn-text-2">langkah {it.step_seq}</span> : null}</> },
    { key: "stage", header: "Tahap", mobile: "badge", lebar: 130, render: (it) => <span title={tahap(it)}>{tahap(it)}</span> },
    { key: "title", header: "Keterangan", mobile: "subtitle", lebar: 180, render: (it) => { const t = formatDesimalInText([it.title, it.customer_name].filter(Boolean).join(" · ")); return <span title={t}>{t}</span>; } },
    { key: "requester", header: "Pengaju", lebar: 110, render: pengaju },
    { key: "amount", header: "Nilai", align: "right", mobile: "amount", render: (it) => (it.amount ? formatCurrency(it.amount) : null) },
    { key: "days_waiting", header: "Menunggu", align: "right",
      render: (it) => <span className={nadaTunggu(it.days_waiting)}>{lamaTunggu(it.days_waiting)}</span> },
  ];
  const CSV = [{ key: "number", header: "Dokumen" }, { header: "Tahap", get: tahap }, { key: "title", header: "Keterangan" },
    { key: "customer_name", header: "Pelanggan" }, { header: "Pengaju", get: (it) => personText(it.requester) },
    { key: "amount", header: "Nilai", type: "num" }, { key: "days_waiting", header: "Menunggu (hari)", type: "num" },
    { key: "required_roles_label", header: "Pemutus" }];

  return (
    <div data-testid="my-approvals-view">
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="my-approvals-error" />
      <div className="mb-1 flex items-center gap-1">
        <h2 className="text-fs-14 font-semibold text-kn-text" data-testid="my-approvals-title">{embedded ? "Matriks divisi" : "Persetujuan Saya"}</h2>
        <HelpTip text="Dokumen yang menunggu keputusan menurut matriks persetujuan divisi: ACC desain, ACC sample, PO custom, permintaan pembelian, dan klaim selisih makloon. Setiap keputusan tercatat di jejak persetujuan." />
      </div>
      <EnforcementPills cfg={data?.config || {}} actorRole={data?.actor?.role_label || currentUser?.role} />
      {msg && (
        <div data-testid="my-approvals-msg" role="status" className={`notice-bar mb-2 ${msg.ok ? "success" : "danger"}`}><span>{msg.text}</span></div>
      )}

      <ListToolbar testId="my-approvals-bar"
        count={<span data-testid="my-approvals-summary">{data?.total || 0} menunggu, {data?.actionable || 0} bisa Anda putuskan</span>}>
        <SearchInput value={d.q} onChange={d.setQ} placeholder="Cari nomor, judul, atau pengaju" testId="my-approvals-search" />
        <FilterSelect testId="my-approvals-stage" ariaLabel="Tahap" value={stage} onChange={setStage}
          options={[{ key: "", label: "Semua tahap", count: data?.total || 0 },
            ...(data?.stages || []).map((s) => ({ key: s.stage, label: STAGE_META[s.stage]?.label || s.stage, count: counts[s.stage] || 0 }))]} />
      </ListToolbar>
      <ResponsiveTable testId="my-approvals-list" columns={kolom} rows={d.pageRows} rowKey={kunci} rowTestId={(it) => `my-approvals-row-${it.id}`}
        loading={loading && !data} what="dokumen" activeKey={bukaId || undefined} onRowClick={(it) => setBukaId(kunci(it))} actions={aksiBaris} stickyActions
        empty={(
          <EmptyState compact testId="my-approvals-empty" title="Tidak ada yang menunggu keputusan di pilihan ini."
            actionLabel={stage || d.q ? "Tampilkan semua" : undefined} onAction={stage || d.q ? () => { setStage(""); d.setQ(""); } : undefined} />
        )}
        footer={d.shown.length > 0 && (
          <PaginationBar {...d.pager} testId="my-approvals-pager" label="dokumen"
            exportConfig={{ columns: CSV, rows: d.pageRows, fetchAll: async () => d.shown, filename: "matriks-divisi" }} />
        )} />

      <ApprovalLogSection rows={logRows} onlyViolations={onlyViolations} onToggleViolations={setOnlyViolations} />

      <DetailPopup open={!!dibuka && !modal} onClose={() => setBukaId("")} testId="my-approvals-detail" maxWidth="max-w-xl"
        title={dibuka?.number} subtitle={dibuka ? tahap(dibuka) : ""}
        footer={dibuka && (
          <>
            <Button icon={ExternalLink} testId={`my-approvals-open-d-${dibuka.id}`} onClick={() => openView(dibuka.view)}>Buka layarnya</Button>
            {dibuka.stage !== "sample_acc" && tombolPutusan(dibuka, "d-", false)}
          </>
        )}>
        {dibuka && (
          <div className="grid gap-3">
            <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-fs-13">
              {[["Keterangan", formatDesimalInText(dibuka.title)], ["Pelanggan", dibuka.customer_name], ["Pengaju", personText(dibuka.requester)], ["Diajukan", formatDate(dibuka.created_at)],
                ["Nilai", dibuka.amount ? formatCurrency(dibuka.amount) : ""], ["Menunggu", lamaTunggu(dibuka.days_waiting)],
                ["Tingkat", <ChainPills key="t" chain={dibuka.approval_chain} level={dibuka.level} total={dibuka.levels_total} label={dibuka.level_label} />],
                ["Pemutus", dibuka.required_roles_label]].filter(([, v]) => v).map(([k, v]) => (
                <div key={k}><dt className="text-fs-12 text-kn-text-2">{k}</dt><dd className="text-kn-text">{v}</dd></div>
              ))}
            </dl>
            {dibuka.stage === "sample_acc" && <p className="text-fs-13 text-kn-text-2">Keputusan sample memilih pemenang dan harga, dilakukan di layar Permintaan Sample.</p>}
            {!dibuka.can_decide && (dibuka.block_reasons || []).map((r) => <p key={r} className="notice-bar danger">{r}</p>)}
          </div>
        )}
      </DetailPopup>

      <MyApprovalDecisionModal modal={modal} requesterText={personText}
        onClose={() => setModal(null)}
        onDone={async (text) => { setModal(null); setBukaId(""); setMsg({ ok: true, text }); await load(); }} />
    </div>
  );
}
