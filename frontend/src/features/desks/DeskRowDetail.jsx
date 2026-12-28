import { ExternalLink } from "lucide-react";
import Button from "../../components/Button";
import DetailModal from "../../components/DetailModal";
import { useEntityScope } from "../../context/EntityScopeContext";
import { entityShortById } from "../../utils/entityLabel";
import { ageText, badgeLabel } from "../sales_admin/workDeskApi";
import { GenericPanel } from "./GenericDeskPanel";
import { panelFor } from "./deskPanels";

const isi = (v) => v !== undefined && v !== null && v !== "";

/** Nama tombol pekerjaan baris: baris tanpa aksi sendiri memakai aksi antreannya. `view` ("Lihat") = rinciannya saja; `decide_payment_report`
 *  (LB-T8) = keputusannya ada di dalam panel. */
export const namaAksi = (row, queue) => (row?.action_kind === "view" || row?.action_kind === "decide_payment_report" ? "" : row?.action || queue?.action_label || "");

/** Sudah tertulis di kepala panel. */
const DI_KEPALA = ["badge", "age"];

/** Isi rincian baris (panel registri per jenis dokumen, atau panel umum): dipakai jendela ini dan panel Meja Peran. `diPanel` = nilai, sales, dan
 *  kota yang sudah ada di dokumennya tidak ditulis dua kali. */
export function IsiRincian({ row, queue = {}, testPrefix = "desk", currentUser, traceEnabled = true, diPanel = false, onAction, onClose, onOpenFull, onRowChanged }) {
  const { entities } = useEntityScope();
  const pt = row.entity_id ? entityShortById(entities, row.entity_id, "") : "";
  const Panel = panelFor(row, queue);
  return Panel
    ? <Panel row={row} queue={queue} currentUser={currentUser} traceEnabled={traceEnabled} diPanel={diPanel} testPrefix={testPrefix} pt={pt} onAction={onAction} onClose={onClose} onOpenFull={onOpenFull} onRowChanged={onRowChanged} />
    : <GenericPanel row={row} queue={queue} p={testPrefix} pt={pt} except={diPanel ? DI_KEPALA : []} />;
}

/** Pop-up rincian umum baris meja; jenis dokumen yang punya panel di registri memakai panelnya.
 *  G2-C2 (DP-03, keputusan pemilik M43 c) — `canOpenFull(row, queue)`: "Buka layar penuh" hanya digambar bila layar
 *  tujuannya boleh dibuka pelaku (meja menghitung tujuan + `useAppNav().canOpen`); tanpa prop = perilaku lama. */
export default function DeskRowDetail({ row, queue: queueProp, testPrefix = "desk", inPlace = () => false, currentUser, traceEnabled = true, onAction, onOpenFull, canOpenFull, onClose, onRowChanged }) {
  const queue = queueProp || {};
  const p = testPrefix;
  const { entities } = useEntityScope();
  const pt = entityShortById(entities, row.entity_id, "");
  const ptShown = row.entity_id ? pt : "";
  const sub = [ptShown, badgeLabel(row.badge), isi(row.age_days) || row.age_kind === "overdue" ? ageText(row) : ""].filter(Boolean).join(" · ");
  const run = (r) => { onClose && onClose(); onAction && onAction(r, queue); };
  // `row._openFullLabel` — nama tujuan "Buka layar penuh" bila meja tahu tempatnya (F1: "Buka Rekonsiliasi").
  const actionLabel = namaAksi(row, queue);
  const more = Array.isArray(row._moreActions) ? row._moreActions : [];

  return (
    <DetailModal framed size="md" testId={`${p}-detail`} label={`Rincian ${row.number || row.title || ""}`} onClose={onClose}
      judul={<span data-testid={`${p}-detail-title`}>{[row.number, row._judulUtuh || row.title].filter(Boolean).join(" · ")}</span>}
      ket={sub ? <span data-testid={`${p}-detail-subtitle`}>{sub}</span> : null}>
      <div className="grid gap-3">
        <IsiRincian row={row} queue={queue} testPrefix={p} currentUser={currentUser} traceEnabled={traceEnabled} onAction={onAction} onClose={onClose}
          onOpenFull={onOpenFull} onRowChanged={onRowChanged} />
        <div className="flex flex-wrap items-center gap-2 border-t border-kn-divider pt-3">
          {actionLabel && (
            <Button jenis="utama" testId={`${p}-detail-action`} onClick={() => run(row)}>
              {actionLabel}
              {!inPlace(row) && <ExternalLink size={14} className="ml-1" data-testid={`${p}-detail-action-nav`} title="Pindah ke layar lain" aria-hidden="true" />}
            </Button>
          )}
          {more.length > 0 && more.map((a, i) => (
            <Button key={i} testId={`${p}-detail-action-${i}`} onClick={() => run(a.row)}>{a.label}</Button>
          ))}
          {onOpenFull && (!canOpenFull || canOpenFull(row, queue)) && (
            <Button jenis="teks" testId={`${p}-detail-open-full`}
              onClick={() => { onClose && onClose(); onOpenFull(row, queue); }}>{row._openFullLabel || "Buka layar penuh"}</Button>
          )}
        </div>
      </div>
    </DetailModal>
  );
}
