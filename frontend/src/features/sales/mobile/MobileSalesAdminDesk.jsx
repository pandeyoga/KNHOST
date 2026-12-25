/**
 * MobileSalesAdminDesk — Meja Admin Sales versi HP (cermin SalesAdminDesk desktop).
 *
 * Mesin & wewenang SAMA dengan desktop (workDeskApi): antrean dari `/sales-admin/desk`,
 * Verifikasi & Keputusan Pemenuhan memakai dialog yang sama (tampil sebagai lembar bawah
 * di HP), Konfirmasi langsung dari baris. Baris "Buka" diarahkan ke layar HP yang
 * menanganinya (pesanan / retur / permintaan internal / pesanan khusus); jenis lain
 * dibuka tampilan penuh.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { ChevronDown, RefreshCw } from "lucide-react";
import { toast } from "@/hooks/use-toast";
import { HelpTip } from "../../../components/ListPageParts";
import Button, { IconButton } from "../../../components/Button";
import EmptyState from "../../../components/EmptyState";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterChips from "../../../components/FilterChips";
import { splitDeskQueues } from "../../sales_admin/deskQueueOrder";
import DeskRowDetail from "../../desks/DeskRowDetail";
import { formatCurrency, formatQty, isMasked } from "../../../utils/formatters";
import { apiErrorText } from "../../../utils/apiError";
import { formatUnitTotals } from "../../../utils/qtyByUnit";
import VerifyOrderDialog from "../../sales_admin/VerifyOrderDialog";
import FulfillmentDecisionDialog from "../../sales_admin/FulfillmentDecisionDialog";
import KeepPendingPanel from "../../sales_admin/KeepPendingPanel";
import ReleaseToWarehouseDialog from "../../sales_admin/ReleaseToWarehouseDialog";
import AssignSalesDialog from "../../sales_admin/AssignSalesDialog";
import DormancyDecisionDialog from "../../crm/dormancy/DormancyDecisionDialog";
import ClaimDecisionDialog from "../../crm/claims/ClaimDecisionDialog";
import VerificationDecisionDialog from "../../crm/verification/VerificationDecisionDialog";
import { inPlaceOf } from "../../sales_admin/DeskQueueCard";
import { adminSalesQueues, catatDiingatkan, inPlaceAdminSales, tolakPermintaanInternal } from "../../sales_admin/deskRowActions";
import { ageTone, badgeClass, badgeLabel, queueMeta, releaseMessage, releaseOrder, rowLink, salesAdminDesk } from "../../sales_admin/workDeskApi";

const PREVIEW = 10;
// Meja HP dibuka pada pekerjaan utamanya: periksa, penuhi stok, dan keep. Antrean selain itu ada di pilihan "Lainnya".
const KELOMPOK = { periksa: ["perlu_verifikasi", "siap_dikonfirmasi"], penuhi: ["perlu_dipenuhi"] };
const kelompokDari = (id) => Object.keys(KELOMPOK).find((k) => KELOMPOK[k].includes(id)) || "lain";
const jumlahIsi = (list) => list.reduce((n, q) => n + (q.count || 0), 0);
// ref_type → sub-halaman HP (menu Lainnya) atau tab Pesanan.
// Aksi Meja gelombang 2 (Task 8) — tetapkan sales, catat diingatkan, tolak PIN — sama dengan desktop (`deskRowActions`).
const IN_PLACE_LAMA = inPlaceOf(["verify", "fulfill", "release"]);
const IN_PLACE = (row) => IN_PLACE_LAMA(row) || inPlaceAdminSales(row);
const HELP_ALUR = "Periksa kelengkapan, putuskan pemenuhan, konfirmasi, dokumen, lalu retur. Nilai besar, kredit, dan harga khusus tetap keputusan manajer.";
const MOBILE_TARGET = { sales_return: "returns", internal_request: "internal", special_order: "special" };

function DeskRow({ row, queue, busy, onAction, onOpen }) {
  const age = ageTone(row.age_days);
  const isQty = queue.value_kind === "qty";
  // 12-CC-03 — nilai kosong (null) tidak ditulis "Rp 0".
  const kosong = row.value === null || row.value === undefined || row.value === "";
  const value = kosong ? "" : isQty ? `${formatQty(row.value)} ${row.unit || ""}`.trim() : queue.value_kind === "count" ? "" : formatCurrency(isMasked(row.value) ? row.value : Number(row.value) || 0);
  const rk = row.row_key || row.ref_id;
  // R18: baris BUKAN kontrol (berisi tombol sungguhan) — sentuh di mana saja membuka rincian, tap pada tombol/tautan
  // di dalamnya diabaikan; jalur papan ketik = tombol nomor dokumen.
  const onClick = (e) => {
    const hit = e.target.closest?.("button, a, input, select, textarea");
    if (hit && hit !== e.currentTarget && e.currentTarget.contains(hit)) return;
    onOpen(row, queue);
  };
  return (
    <div className="m-list-row items-start" onClick={onClick} data-testid={`m-desk-row-${queue.id}-${rk}`}>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <button type="button" className="link-button -mx-1 min-h-touch" aria-haspopup="dialog" onClick={() => onOpen(row, queue)} data-testid={`m-desk-number-${queue.id}-${rk}`}>
            <span className="text-fs-14 font-semibold text-kn-action">{row.number}</span>
          </button>
          {row.badge && <span className={`rounded-full border px-1.5 py-0.5 text-fs-12 font-medium ${badgeClass(row.badge)}`}>{badgeLabel(row.badge)}</span>}
          <span className={`rounded-full border px-1.5 py-0.5 text-fs-12 font-medium ${age.cls}`}>{age.label}</span>
        </div>
        <p className="truncate text-fs-14 text-kn-text">{row.title}</p>
        {row.subtitle && <p className="truncate text-fs-12 m-muted">{row.subtitle}</p>}
        {value && <p className="text-fs-14 font-semibold tabular-nums text-kn-text">{value}</p>}
      </div>
      <Button className="shrink-0" jenis={["verify", "release", "fulfill"].includes(row.action_kind) ? "utama" : "biasa"} sibuk={busy}
        testId={`m-desk-action-${queue.id}-${rk}`} onClick={(e) => { e?.stopPropagation?.(); onAction(row, queue); }}>
        {row.action || queue.action_label || "Buka"}
      </Button>
    </div>
  );
}

function DeskQueue({ queue, busyRef, onAction, onOpen, terbuka }) {
  const [open, setOpen] = useState(terbuka);
  const [all, setAll] = useState(false);
  const meta = queueMeta(queue.id);
  const Icon = meta.icon;
  const rows = Array.isArray(queue.rows) ? queue.rows : [];
  const shown = all ? rows : rows.slice(0, PREVIEW);
  const oldest = ageTone(queue.oldest_age_days);
  // Audit UI 24 Okt (HP Meja Admin Sales) — total qty PER SATUAN (dulu 60 kg + 1.000 yard + 60 kg tertulis
  // "1.120 kg" memakai satuan baris pertama). Sama dengan DeskQueueCard desktop.
  const unitTotals = queue.value_kind === "qty"
    ? rows.reduce((m, r) => { const u = r.unit || ""; m[u] = (m[u] || 0) + (Number(r.value) || 0); return m; }, {})
    : null;
  // 12-CC-02 — `total_value: null` = antrean tanpa total (angka tak sebanding): hanya jumlah dokumen.
  const total = queue.value_kind === "count" || (queue.value_kind !== "qty" && (queue.total_value === null || queue.total_value === undefined))
    ? `${rows.length} dok`
    : queue.value_kind === "qty" ? (rows.length ? formatUnitTotals(unitTotals, queue.total_value) : formatQty(queue.total_value))
      : formatCurrency(isMasked(queue.total_value) ? queue.total_value : Number(queue.total_value) || 0);   // G3-C
  return (
    <div className="m-card overflow-hidden" data-testid={`m-desk-queue-${queue.id}`}>
      <button type="button" className="m-press flex w-full items-start gap-2.5 p-3 text-left" onClick={() => setOpen((v) => !v)} aria-expanded={open} data-testid={`m-desk-queue-toggle-${queue.id}`}>
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg" style={{ background: meta.bg }}><Icon size={17} style={{ color: meta.tone }} /></span>
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-1.5">
            <span className="text-fs-14 font-semibold leading-tight">{queue.label}</span>
            <span className="rounded-full px-2 py-0.5 text-fs-12 font-medium tabular-nums" style={{ background: meta.bg, color: meta.tone }} data-testid={`m-desk-count-${queue.id}`}>{queue.count || 0}</span>
          </span>
          <span className="mt-0.5 flex flex-wrap items-center gap-1.5 text-fs-12 m-muted">
            <span className="font-semibold tabular-nums text-kn-text">{total}</span>
            {(queue.count || 0) > 0 && <span className={`rounded-full border px-1.5 py-0.5 text-fs-12 font-medium ${oldest.cls}`}>tertua {oldest.label}</span>}
          </span>
        </span>
        <ChevronDown size={16} className={`mt-1 shrink-0 text-kn-text-2 transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && (
        <div className="border-t border-kn-divider px-3">
          {queue.hint && <p className="pt-2 text-fs-12 leading-relaxed m-muted">{queue.hint}</p>}
          {rows.length === 0 ? (
            <EmptyState compact title="Tidak ada yang perlu ditindak" testId={`m-desk-empty-${queue.id}`} />
          ) : shown.map((row, i) => (
            <DeskRow key={`${row.ref_type}-${row.ref_id}-${row.number || i}`} row={row} queue={queue} busy={busyRef === row.ref_id} onAction={onAction} onOpen={onOpen} />
          ))}
          {rows.length > PREVIEW && (
            <Button jenis="teks" testId={`m-desk-see-all-${queue.id}`} onClick={() => setAll((v) => !v)}>
              {all ? "Tampilkan sepuluh teratas" : `Lihat semua ${rows.length}`}
            </Button>
          )}
        </div>
      )}
    </div>
  );
}

export default function MobileSalesAdminDesk({ selectedEntity, onOpenOrder, onOpenSub, onOpenFull, currentUser }) {
  const [desk, setDesk] = useState(null);
  const [pilih, setPilih] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
    const [detail, setDetail] = useState(null);
  const [busyRef, setBusyRef] = useState("");
  const [verifyRow, setVerifyRow] = useState(null);
  const [fulfillRow, setFulfillRow] = useState(null);
  const [releaseRow, setReleaseRow] = useState(null);
  const [assignRow, setAssignRow] = useState(null);
  const [dormancyRow, setDormancyRow] = useState(null);   // PLB-T6
  const [verifRow, setVerifRow] = useState(null);   // PLB-T10
  const [claimRow, setClaimRow] = useState(null);   // PLB-T8

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {};
      setDesk(await salesAdminDesk(params));
      setError("");
    } catch (e) { setError(apiErrorText(e, "Gagal memuat Meja Admin Sales.")); }
    finally { setLoading(false); }
  }, [selectedEntity]);
  useEffect(() => { load(); }, [load]);

  const flash = (m) => toast({ title: m });

  // Trial 22 Okt (E8) — antrean "Ditahan": lepas ke gudang.
  const doRelease = (row) => { setError(""); setReleaseRow(row); };

  function openRow(row, queue) {
    const sub = MOBILE_TARGET[row.ref_type];
    if (sub) { onOpenSub?.(sub, row.ref_id); return; }
    if (row.ref_type === "sales_order" || row.order_id) { onOpenOrder?.(row.order_id || row.ref_id); return; }
    const link = rowLink(row, queue?.id, "sales_admin");
    onOpenFull?.(link.nav_id, link.view);
  }

  // R20: tombol aksi di baris langsung bertindak bila aksinya di tempat atau tujuannya layar HP; tujuan layar desktop
  // dibuka lewat pop-up rincian dulu (aksi di pop-up bertanda "pindah layar" + "Buka layar penuh").
  const isMobileTarget = (row) => Boolean(MOBILE_TARGET[row.ref_type]) || row.ref_type === "sales_order" || Boolean(row.order_id);
  function onRowAction(row, queue) {
    if (row.action_kind === "view") return setDetail({ row, queue });   // "Lihat" = pop-up rincian saja
    if (IN_PLACE(row) || isMobileTarget(row)) return handleAction(row, queue);
    setDetail({ row, queue });
  }

  /** Aksi satu langkah: sukses → toast + muat ulang; galat → kotak galat meja. */
  async function aksiLangsung(row, fn) {
    setError(""); setBusyRef(row.ref_id);
    try {
      const pesan = await fn(row);
      if (pesan) { flash(pesan); load(); }
    } catch (e) { setError(apiErrorText(e, "Aksi gagal.")); }
    finally { setBusyRef(""); }
  }

  function handleAction(row, queue) {
    if (row.action_kind === "view") return setDetail({ row, queue });
    if (row.action_kind === "assign_sales") return setAssignRow({ id: row.ref_id, name: row.title, entity_id: row.entity_id || "" });
    if (row.action_kind === "dormancy_decide") return setDormancyRow(row);
    if (row.action_kind === "claim_decide") return setClaimRow(row);
    if (row.action_kind === "verify_decide") return setVerifRow(row);
    if (row.action_kind === "mark_reminded") return aksiLangsung(row, catatDiingatkan);
    if (row.action_kind === "reject_internal") return aksiLangsung(row, tolakPermintaanInternal);
    if (row.action_kind === "verify") return setVerifyRow(row);
    if (row.action_kind === "fulfill") return setFulfillRow(row);
    if (row.action_kind === "release") return doRelease(row);
    return openRow(row, queue);
  }

  const notMine = (desk?.not_my_desk || []).filter(Boolean);
  const perms = currentUser?.permissions;
  const queues = useMemo(() => adminSalesQueues(desk?.queues, perms || {}), [desk, perms]);
  const openItems = desk?.totals?.open_items || 0;
  const oldest = Math.max(0, ...queues.map((q) => q.oldest_age_days || 0));
  const perKelompok = { periksa: [], penuhi: [], lain: [] };
  queues.forEach((q) => perKelompok[kelompokDari(q.id)].push(q));
  const { filled: lainIsi, empty: lainKosong } = splitDeskQueues(perKelompok.lain);
  // Dibuka pada kelompok pertama yang berisi; sesudah itu tetap di pilihan pengguna walau antreannya habis.
  const bawaan = ["periksa", "penuhi", "lain"].find((k) => jumlahIsi(perKelompok[k]) > 0) || "periksa";
  const adaDesk = Boolean(desk);
  useEffect(() => { if (adaDesk) setPilih((v) => v || bawaan); }, [adaDesk, bawaan]);
  const kelompok = pilih || bawaan;
  const tampil = kelompok === "lain" ? lainIsi : perKelompok[kelompok] || [];

  return (
    <div className="space-y-3" data-testid="m-sales-admin-desk">
      <div className="flex items-center justify-between gap-2 px-0.5">
        <h2 className="sr-only" data-testid="m-desk-title">Meja Admin Sales</h2>
        <p className="text-fs-14 text-kn-text-2" data-testid="m-desk-metrics">
          <b className="tabular-nums text-kn-text" data-testid="m-desk-metric-open">{openItems}</b> perlu ditindak, tertua <b className="tabular-nums text-kn-text" data-testid="m-desk-metric-oldest">{oldest > 0 ? `${oldest} hari` : "hari ini"}</b>
        </p>
        <span className="flex items-center gap-1">
          <HelpTip testId="m-desk-help" label="Penjelasan Meja Admin Sales" text={<>{HELP_ALUR}{notMine.length > 0 && <><br /><b>Bukan wewenang meja ini:</b> {notMine.join(", ")} (ada di Meja Keuangan)</>}</>} />
          <IconButton icon={RefreshCw} label="Muat ulang" testId="m-desk-refresh" onClick={load} disabled={loading} />
        </span>
      </div>
      <ErrorNotice message={error} onRetry={desk ? undefined : load} onDismiss={desk ? () => setError("") : undefined} testId="m-desk-error" />
      {/* 12-CC-02 — tanpa ubin "Nilai antrean" (ia menjumlah total SO, piutang SO yang sama, retur, dan lintas PT).
          Nilai ada per antrean di kepala kartunya: satu angka, satu arti. */}
      <FilterChips testId="m-desk-kelompok" ariaLabel="Kelompok antrean" value={kelompok} onChange={setPilih} className="[&>button]:min-h-touch" options={[
        { key: "periksa", label: "Periksa", count: jumlahIsi(perKelompok.periksa) },
        { key: "penuhi", label: "Penuhi stok", count: jumlahIsi(perKelompok.penuhi) },
        { key: "keep", label: "Keep" },
        { key: "lain", label: "Lainnya", count: jumlahIsi(perKelompok.lain) },
      ]} />
      {kelompok === "keep" ? <KeepPendingPanel selectedEntity={selectedEntity} testPrefix="m-kp" onOpenDocument={(l) => onOpenOrder?.(l.focus_id)} />
        : loading && !desk ? <EmptyState kind="loading" what="antrean" testId="m-desk-loading" />
          : tampil.length === 0 ? <EmptyState title="Tidak ada yang perlu ditindak di sini" testId="m-desk-empty" />
            : tampil.map((q) => <DeskQueue key={q.id} queue={q} terbuka={kelompok !== "lain" ? (q.count || 0) > 0 : tampil.length === 1} busyRef={busyRef} onAction={onRowAction} onOpen={(row, queue) => setDetail({ row, queue })} />)}
      {kelompok === "lain" && lainKosong.length > 0 && (
        <p className="px-0.5 text-fs-12 text-kn-text-2" data-testid="m-desk-kosong">Yang kosong: {lainKosong.map((q) => q.label).join(", ")}.</p>
      )}

      {detail && (
        <DeskRowDetail row={detail.row} queue={detail.queue} testPrefix="m-desk" inPlace={IN_PLACE} currentUser={currentUser} traceEnabled={false} onAction={handleAction}
          onOpenFull={(row, queue) => openRow(row, queue)} onClose={() => setDetail(null)} />
      )}
      {verifyRow && (
        <VerifyOrderDialog orderId={verifyRow.ref_id} orderNumber={verifyRow.number} customerName={verifyRow.title}
          onClose={() => setVerifyRow(null)}
          onVerified={(msg) => { setVerifyRow(null); flash(msg); load(); }}
          onOpenFull={() => { const r = verifyRow; setVerifyRow(null); onOpenOrder?.(r.ref_id); }} />
      )}
      {assignRow && (
        <AssignSalesDialog customer={assignRow} onClose={() => setAssignRow(null)}
          onDone={(msg) => { setAssignRow(null); flash(msg); load(); }} />
      )}
      {dormancyRow && (
        <DormancyDecisionDialog onClose={() => setDormancyRow(null)} onStale={load}
          kasus={{ id: dormancyRow.ref_id, customer_name: dormancyRow.title, entity_id: dormancyRow.entity_id,
            owner_sales_id: dormancyRow.sales_id, owner_sales_name: dormancyRow.sales_name,
            days_without_order: dormancyRow.days_without_order, batas: dormancyRow.batas }}
          onDone={(msg) => { setDormancyRow(null); flash(msg); load(); }} />
      )}
      {claimRow && (
        <ClaimDecisionDialog onClose={() => setClaimRow(null)}
          permintaan={{ id: claimRow.ref_id, customer_name: claimRow.title, requested_by_name: claimRow.requested_by_name,
            reason: claimRow.reason }}
          onStale={() => load()}
          onDone={(msg) => { setClaimRow(null); flash(msg); load(); }} />
      )}
      {verifRow && (
        <VerificationDecisionDialog customerId={verifRow.extra?.customer_id || verifRow.customer_id || verifRow.ref_id}
          customerName={verifRow.title} onClose={() => setVerifRow(null)} onStale={() => load()}
          onDone={(msg) => { setVerifRow(null); flash(msg); load(); }} />
      )}
      {releaseRow && (
        <ReleaseToWarehouseDialog
          order={{ id: releaseRow.ref_id, number: releaseRow.number, title: releaseRow.title, entity_id: releaseRow.entity_id,
            order_lines: releaseRow.order_lines }}
          run={() => releaseOrder(releaseRow.ref_id)} onClose={() => setReleaseRow(null)}
          onDone={(res) => { const r = releaseRow; setReleaseRow(null); flash(releaseMessage(res, r.number)); load(); }} />
      )}
      {fulfillRow && (
        <FulfillmentDecisionDialog orderId={fulfillRow.ref_id} orderNumber={fulfillRow.number} customerName={fulfillRow.title}
          onClose={() => setFulfillRow(null)}
          onDecided={(msg) => { setFulfillRow(null); flash(msg); load(); }}
          onOpenFull={() => { const r = fulfillRow; setFulfillRow(null); onOpenOrder?.(r.ref_id); }} />
      )}
    </div>
  );
}
