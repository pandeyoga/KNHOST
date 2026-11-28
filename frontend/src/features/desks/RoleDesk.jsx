/**
 * RoleDesk — Sesi #087 · MEJA MD & MEJA ADMIN GUDANG (pola Meja Finance/Admin Sales) + Meja Saya (U-2).
 * Satu komponen untuk tiga meja: konfigurasi per `desk` (judul, pemuat, penjelasan).
 * Baris antrean melompat ke layar penanganannya lewat `onOpenDocument` (navigasi + auto-buka);
 * aksi `create_delivery` (Admin Gudang) membuka Logistik dengan SJ terpilih — jembatan WMS→Logistik.
 *
 * Meja gelombang 1 (spek 2026-11-25 §5.1): kerangka bersama `DeskFrame` — satu kepala (judul halaman + ikon ? berisi
 * penjelasan meja & "Bukan wewenang meja ini"), tab Antrean (kartu ukuran tetap, berisi paling mendesak dulu) | Pantau
 * (Pelacak SO bila berizin `order.view`; Meja Gudang + kartu retur internal). Kartu angka & kotak "Paling lama
 * menunggu" dihapus — urutan kartu sudah menaruh antrean tertua di depan.
 *
 * Meja gelombang 3 — aksi di tempat ditukar menurut izin di SATU sumber (`roleDeskActions.js`); `onAction` di sini
 * memilih penangannya per `action_kind` (satu switch).
 */
import { useCallback, useEffect, useState } from "react";
import { Inbox } from "lucide-react";
import ErrorNotice from "../../components/ErrorNotice";
import { can } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import { apiErrorText } from "../../utils/apiError";
import { toast } from "@/hooks/use-toast";
import { rememberDocEntities } from "../../services/docEntityRegistry";
import ApprovalDecisionModal from "../approvals/ApprovalDecisionModal";
import DetailModal from "../../components/DetailModal";
import MyApprovalDecisionModal from "../approvals/MyApprovalDecisionModal";
import DesignRequestDetailPanel from "../design/DesignRequestDetailPanel";
import { dsrMeta, getDesignRequest } from "../design/designRequestsApi";
import SampleDetailPanel from "../rnd/SampleDetailPanel";
import { sampleTypes } from "../rnd/rndApi";
import InspectionFormModal from "../inspections/InspectionFormModal";
import { inspectionsMeta } from "../inspections/inspectionsApi";
import DeskQueueCard, { DeskQueueCardSkeleton } from "../sales_admin/DeskQueueCard";
import SoTrackerCard from "../sales_admin/SoTrackerCard";
import ReturnDeskSummaryCard, { returnSummaryHasContent, useReturnDeskSummary } from "../home/ReturnDeskSummaryCard";
import { orderDeskQueues, splitPantau } from "../sales_admin/deskQueueOrder";
import { mdDesk, warehouseAdminDesk, myDesk, rowLink, soTrackerLink } from "../sales_admin/workDeskApi";
import { resolveView } from "../../utils/viewAlias";
import { humanizeQueueRows } from "./deskText";
import { dedupeTurnQueue } from "./deskDedupe";
import { openLogistics } from "../logistics/logisticsDeepLink";
import DeskFrame, { DESK_GRID_CLASS } from "./DeskFrame";
import { markDeskReturn } from "./deskSession";
import { permsOf } from "./deskPerms";
import { approvalItemOf, approvalMetaOf, inPlaceRoleDesk, prApprovalItemOf, roleDeskQueues } from "./roleDeskActions";

const DESKS = {
  md: {
    title: "Meja MD", load: mdDesk, testPrefix: "md-desk",
    intro: <>Pengembangan produk dari satu meja: <b>permintaan desain</b> (setujui · tugaskan · putuskan), <b>sample &amp; labdip</b> per putaran, <b>PR &amp; PO bahan</b>, <b>SPK makloon</b> (berjalan &amp; menunggu faktur mitra), dan SPK inspeksi yang belum punya acuan sample.</>,
  },
  warehouse_admin: {
    title: "Meja Gudang", load: warehouseAdminDesk, testPrefix: "wh-desk", returns: true,
    intro: <>Memimpin operasi gudang: <b>SJ yang sudah diberangkatkan tetapi belum diangkut logistik</b>, tugas outbound, PO menunggu penerimaan, SPK belum ditugaskan, persetujuan opname/transfer, dan pengiriman gagal/belum ditutup.</>,
  },
  // U-2 (2026-09) — satu meja untuk 6 peran tersisa.
  me: {
    title: "Meja Saya", load: myDesk, testPrefix: "my-desk",
    intro: <>Semua yang menunggu tindakan Anda hari ini: <b>Giliran saya</b> (dokumen yang baru berpindah tahap ke Anda) dan antrean khas peran Anda. Buka baris untuk melompat ke layar penanganannya.</>,
  },
};

// MD · Gudang · Meja Saya: aksi pindah layar (pop-up rincian dulu), kecuali yang ditukar `roleDeskActions` (di tempat).

export default function RoleDesk({ desk = "md", currentUser, selectedEntity = "all", onOpenDocument }) {
  const cfg = DESKS[desk] || DESKS.md;
  const deskKey = DESKS[desk] ? desk : "md";
  const p = cfg.testPrefix;
  const perms = permsOf(currentUser);
  const { go } = useAppNav();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [tick, setTick] = useState(0);
  const [spk, setSpk] = useState(null);   // { row, meta } — pembuatan SPK QC dari baris "Pesanan minta QC"
  const [decide, setDecide] = useState(null);   // { item, row, queue } — keputusan persetujuan di tempat
  // Meja MD & desainer (Tugas 6): panel desain / sample R&D di DetailModal, keputusan PR lewat MyApprovalDecisionModal.
  const [design, setDesign] = useState(null);     // { doc, meta }
  const [sample, setSample] = useState(null);     // { id, types }
  const [prDecide, setPrDecide] = useState(null); // { item, action: "approve" | "reject" }

  const load = useCallback(async ({ quiet = false } = {}) => {
    if (!quiet) setLoading(true);
    try {
      const params = {};
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
      setData(await cfg.load(params)); setError("");
    } catch (e) { setError(apiErrorText(e, `Gagal memuat ${cfg.title}.`)); }
    finally { if (!quiet) setLoading(false); }
  }, [selectedEntity, cfg]);

  useEffect(() => { load(); }, [load]);

  const open = (link) => { markDeskReturn(deskKey); onOpenDocument?.(link); };

  async function startSpk(shown) {
    const row = shown?._raw || shown;
    try {
      const meta = await inspectionsMeta(selectedEntity);
      setSpk({ row, meta });
    } catch (e) {
      setError(apiErrorText(e, "Gagal membuka pembuatan SPK QC."));
    }
  }

  /** Persetujuan di tempat (`decide_approval`): dialog keputusan Pusat Persetujuan atas nama PT dokumennya. */
  function startDecide(shown, queue) {
    const row = shown?._raw || shown;
    const item = approvalItemOf(shown, queue?.id);
    if (!item) { navigate(shown, queue); return; }
    // Mode "Semua PT": GET rincian & POST keputusan dikirim atas nama PT dokumen (interseptor `apiClient`).
    if (row.entity_id) rememberDocEntities([{ id: row.ref_id, entity_id: row.entity_id }]);
    setDecide({ item, row: shown, queue });
  }

  /** Mode "Semua PT": GET rincian & POST keputusan dikirim atas nama PT dokumen (interseptor `apiClient`). */
  const rememberRowEntity = (row) => { if (row.entity_id) rememberDocEntities([{ id: row.ref_id, entity_id: row.entity_id }]); };

  /** `work_design`: permintaan desain di `DetailModal` (pemuat sama dengan `DesignRequestsView`). */
  async function startDesign(shown) {
    const row = shown?._raw || shown;
    rememberRowEntity(row);
    try {
      const [doc, meta] = await Promise.all([getDesignRequest(row.ref_id), dsrMeta()]);
      setDesign({ doc, meta });
    } catch (e) { setError(apiErrorText(e, "Gagal membuka permintaan desain.")); }
  }

  /** `work_sample`: sample R&D di `DetailModal` (jenis sample dimuat seperti `RndSamplesView`). */
  async function startSample(shown) {
    const row = shown?._raw || shown;
    rememberRowEntity(row);
    const params = selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {};
    let types = [];
    try { const r = await sampleTypes(params); types = Array.isArray(r) ? r : []; } catch (e) { /* jenis opsional; panel tetap terbuka */ }
    setSample({ id: row.ref_id, types });
  }

  /** `approve_pr` / `reject_pr`: dialog keputusan Matriks Persetujuan (tahap `purchase_request`). */
  function startPrDecide(shown, action) {
    const row = shown?._raw || shown;
    rememberRowEntity(row);
    setPrDecide({ item: prApprovalItemOf(row), action });
  }
  const reloadQuiet = () => load({ quiet: true });

  /** Aksi baris: satu pilihan per `action_kind` (jenisnya ditukar `roleDeskActions`); selain itu pindah layar. */
  function onAction(shown, queue) {
    switch ((shown?._raw || shown)?.action_kind) {
      case "create_qc_spk": startSpk(shown); break;
      case "decide_approval": startDecide(shown, queue); break;
      case "work_design": startDesign(shown); break;
      case "work_sample": startSample(shown); break;
      case "approve_pr": startPrDecide(shown, "approve"); break;
      case "reject_pr": startPrDecide(shown, "reject"); break;
      default: navigate(shown, queue);
    }
  }

  /** Layar penanganan baris. `full` = "Buka layar penuh" (dokumennya), bukan jalan pintas aksinya. */
  function navigate(shown, queue, { full = false } = {}) {
    const row = shown?._raw || shown;   // aksi memakai baris ASLI dari server (nomor/id apa adanya), bukan teks tampilan
    if (!full && row.action_kind === "create_delivery") {
      // Jembatan Gudang → Logistik: buka Logistik dengan SJ ini terpilih untuk dibuat pengiriman.
      openLogistics({ createFromShipmentId: row.ref_id });
      open({ view: "logistics", nav_id: "logistics" });
      return;
    }
    if (row.ref_type === "logistics_delivery") {
      openLogistics({ deliveryId: row.ref_id });
      open({ view: "logistics", nav_id: "logistics" });
      return;
    }
    if (row.ref_type === "shipment") {
      openLogistics({ search: row.number || "" });
      open({ view: "logistics", nav_id: "logistics" });
      return;
    }
    const turnLink = resolveView(row.link || row.extra?.link);
    if (queue?.id === "giliran_saya" && turnLink) {
      open({ view: turnLink, nav_id: turnLink, focus_id: row.ref_id, focus_type: row.ref_type, number: row.number || "" });
      return;
    }
    open(rowLink(row, queue?.id, desk));
  }

  // Audit UI tahap 2 (G5-10) — notifikasi LAMA di "Giliran saya" masih berteks "tahap: cancelled" (notifikasi baru
  // sudah berlabel dari server). Fase 4 · R6: berlaku untuk SEMUA antrean (subjudul "waiting_approval · Budi",
  // "outbound", nomor id teknis) lewat `deskText.js`; baris asli disimpan di `_raw` untuk aksi.
  const queues = humanizeQueueRows(roleDeskQueues(dedupeTurnQueue(Array.isArray(data?.queues) ? data.queues : []), deskKey, perms));
  const split = splitPantau(queues, deskKey);

  const antrean = loading && !data ? (
    <div data-testid={`${p}-loading`} className={DESK_GRID_CLASS}>
      {[0, 1, 2, 3].map((i) => <DeskQueueCardSkeleton key={i} testPrefix={p} index={i} />)}
    </div>
  ) : split.antrean.length === 0 ? (
    <div className="section-card section-pad text-center text-fs-13 text-kn-text-2" data-testid={`${p}-empty`}>
      <Inbox size={24} className="mx-auto mb-2 text-kn-neutral" aria-hidden="true" />
      Belum ada antrean untuk PT yang sedang Anda lihat.
    </div>
  ) : (
    <div className={DESK_GRID_CLASS}>
      {orderDeskQueues(split.antrean).map((q) => (
        <DeskQueueCard key={q.id} queue={q} loading={loading} testPrefix={p} stateKey={`${deskKey}:${q.id}`}
          inPlace={inPlaceRoleDesk} currentUser={currentUser} onAction={onAction}
          onOpenFull={(row, queue) => navigate(row, queue, { full: true })} />
      ))}
    </div>
  );

  // FIX-1 (audit B1b UI-56) — pelacak SO (nilai Rupiah) hanya untuk pemegang izin pesanan; sopir/desainer tidak.
  const tracker = can(perms, "order", "view") && (
    <SoTrackerCard key="tracker" desk={desk} selectedEntity={selectedEntity} testPrefix={p} refreshKey={tick}
      showRefresh={false} currentUser={currentUser}
      onOpen={(r) => open(soTrackerLink(r))} onOpenFull={(r) => open(soTrackerLink(r))} />
  );
  // Kartu retur internal (Meja Gudang) hanya dimuat untuk pemegang izin endpoint-nya dan hanya digambar bila ada isinya —
  // Pantau "kosong" diputuskan dari yang benar-benar tampil, bukan dari daftar komponen.
  const retSummary = useReturnDeskSummary(selectedEntity, {
    enabled: Boolean(cfg.returns) && (can(perms, "sales_return", "view") || can(perms, "interco", "view")),
    refreshKey: tick,
  });
  const returns = returnSummaryHasContent(retSummary) && (
    <ReturnDeskSummaryCard key="returns" selectedEntity={selectedEntity} summary={retSummary}
      onNavigate={(t) => { markDeskReturn(deskKey); go(t); }} />
  );
  const pantau = tracker || returns ? (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-3">{returns}{tracker}</div>
  ) : null;

  return (
    <div data-testid={`${p}`} className="grid grid-cols-[minmax(0,1fr)] gap-3">
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId={`${p}-error`} />
      <DeskFrame deskKey={deskKey} testPrefix={p} help={cfg.intro} notMine={data?.not_my_desk || []}
        antrean={antrean} pantau={pantau} pantauLoading={retSummary === undefined} ready={!loading}
        onReload={() => { load(); setTick((t) => t + 1); }} />
      {spk && (
        <InspectionFormModal open meta={spk.meta} initialKind="sales_order" initialRefId={spk.row.ref_id}
          onClose={() => setSpk(null)}
          onCreated={(doc) => {
            const r = spk.row;
            setSpk(null);
            toast({ title: `SPK QC ${doc?.number || ""} untuk ${r.number} diterbitkan.` });
            load({ quiet: true });
          }} />
      )}
      {decide && (
        <ApprovalDecisionModal item={decide.item} meta={approvalMetaOf(decide.item)} currentUser={currentUser}
          onClose={() => setDecide(null)}
          onOpenFull={() => { const d = decide; setDecide(null); navigate(d.row, d.queue); }}
          onDecided={(msg) => { setDecide(null); toast({ title: msg }); load({ quiet: true }); }}
          // Sudah diputus orang lain / ditolak server: pesannya tetap di dialog, antrean meja dimuat ulang.
          onDecideFailed={() => load({ quiet: true })} />
      )}
      {design && (
        <DetailModal framed onClose={() => { setDesign(null); reloadQuiet(); }} label="Rincian permintaan desain"
          testId="desk-design-modal">
          <DesignRequestDetailPanel doc={design.doc} meta={design.meta}
            onChanged={(fresh) => { if (fresh) setDesign((d) => ({ ...d, doc: fresh })); reloadQuiet(); }}
            onClose={() => { setDesign(null); reloadQuiet(); }} />
        </DetailModal>
      )}
      {sample && (
        <DetailModal framed onClose={() => { setSample(null); reloadQuiet(); }} label="Rincian sample"
          testId="desk-sample-modal">
          <SampleDetailPanel key={sample.id} sampleId={sample.id} currentUser={currentUser} types={sample.types}
            onClose={() => { setSample(null); reloadQuiet(); }} onChanged={reloadQuiet} />
        </DetailModal>
      )}
      {prDecide && (
        <MyApprovalDecisionModal modal={prDecide} onClose={() => setPrDecide(null)}
          onDone={(msg) => { setPrDecide(null); toast({ title: msg }); reloadQuiet(); }}
          onFailed={reloadQuiet} />
      )}
    </div>
  );
}
