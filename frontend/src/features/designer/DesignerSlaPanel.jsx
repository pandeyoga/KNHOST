/**
 * DesignerSlaPanel (PS-18) — ronde sample yang lewat tenggat: berapa hari terlambat dan siapa yang sudah diberi tahu.
 * Tombol "Kirim peringatan sekarang" mempercepat pemeriksaan harian; satu ronde hanya diperingatkan sekali per hari.
 * FASE S — nama jenis sampling datang dari server (`sample_type_label`) karena peran desainer tidak boleh membaca masternya.
 */
import { BellRing } from "lucide-react";
import Button from "../../components/Button";
import HelpTip from "../../components/HelpTip";
import { ListToolbar } from "../../components/ListPageParts";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { formatDate } from "../../utils/formatters";
import { actorLabel } from "../../utils/actorLabel";   // audit UI 24 Okt — akun teknis tidak tampil mentah
import { nadaPil } from "../rnd/rndMeta";
import { tierMeta } from "./designerMeta";

export default function DesignerSlaPanel({ board, loading = false, busy, canManage, onEscalate, runInfo }) {
  const items = board?.items || [];
  return (
    <div data-testid="designer-sla-panel">
      {runInfo && <div className={`notice-bar ${runInfo.ok ? "success" : "danger"}`} data-testid="designer-sla-run-result"><span>{runInfo.message}</span></div>}
      <ListToolbar testId="designer-sla-toolbar" count={<><span data-testid="designer-sla-count">{items.length}</span> ronde terlambat, <span data-testid="designer-sla-admin-count">{board?.admin_count ?? 0}</span> sudah sampai ke admin</>}
        actions={canManage && <Button icon={BellRing} testId="designer-sla-escalate-button" onClick={onEscalate} disabled={busy || items.length === 0}>{busy ? "Mengirim…" : "Kirim peringatan sekarang"}</Button>}>
        <HelpTip testId="designer-sla-policy-note" text={`Tiap hari pukul 07.35 ronde yang lewat tenggat diberitahukan ke manajer. Bila terlambat ${board?.escalate_admin_days ?? 3} hari atau lebih, admin ikut diberi tahu.`} />
      </ListToolbar>
      <ResponsiveTable testId="designer-sla" what="ronde" rows={items} rowKey="round_id" loading={loading}
        empty="Tidak ada ronde yang lewat tenggat."
        columns={[
          { key: "number", header: "Permintaan", mobile: "title", render: (r) => <span className="font-semibold">{r.number}</span> },
          { key: "title", header: "Judul", mobile: "subtitle", lebar: 230 },
          { key: "jenis", header: "Jenis", priority: 3, render: (r) => r.sample_type_label || r.sample_type || "—" },
          { key: "designer", header: "Desainer", priority: 1, render: (r) => actorLabel(r.designer) },
          { key: "supplier_name", header: "Pemasok", priority: 4, lebar: 170 },
          { key: "round_no", header: "Ronde", align: "right", priority: 5 },
          { key: "due_date", header: "Tenggat", priority: 2, render: (r) => formatDate(r.due_date) },
          { key: "days_late", header: "Terlambat", align: "right", mobile: "amount", render: (r) => <b className="text-kn-danger-text">{r.days_late} hari</b> },
          { key: "tier", header: "Diberitahukan ke", mobile: "badge", render: (r) => { const t = tierMeta(r.tier); return <StatusBadge status={r.tier} tone={nadaPil(t.cls)} label={t.label.replace(" + ", " dan ")} />; } },
        ]} />
    </div>
  );
}
