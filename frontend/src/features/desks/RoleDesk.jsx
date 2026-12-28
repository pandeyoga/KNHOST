/**
 * RoleDesk — Sesi #087 · MEJA MD & MEJA ADMIN GUDANG (pola Meja Finance/Admin Sales) + Kotak Kerja (U-2, G8-B).
 * Satu komponen untuk tiga meja: konfigurasi per `desk` (judul, pemuat, penjelasan).
 * Baris antrean melompat ke layar penanganannya lewat `onOpenDocument` (navigasi + auto-buka);
 * aksi `create_delivery` (Admin Gudang) membuka Logistik dengan SJ terpilih — jembatan WMS→Logistik.
 *
 * Meja MD dan Meja Gudang memakai susunan Meja Peran (`meja/MejaKerja`, T-08/U12/U13): semua antrean, isinya, rincian dan tombolnya. Tab Pantau:
 * Pelacak SO bila berizin `order.view`; Meja Gudang + kartu retur internal. Kotak Kerja menggambar daftarnya sendiri (`gambar`).
 *
 * Meja gelombang 3 — aksi di tempat ditukar menurut izin di SATU sumber (`roleDeskActions.js`); `onAction` di sini
 * memilih penangannya per `action_kind` (satu switch).
 */
import { useRef, useState } from "react";
import { ClipboardCheck, PackageSearch, Palette, ShoppingCart, Truck, Boxes } from "lucide-react";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import { lokasiDipilih } from "../../components/LocationScopeBar";
import { can } from "../../config/roles";
import axios, { API } from "../../services/apiClient";
import DetailModal from "../../components/DetailModal";
import { useAppNav } from "../../context/AppNavContext";
import { apiErrorText } from "../../utils/apiError";
import { toast } from "@/hooks/use-toast";
import { rememberDocEntities } from "../../services/docEntityRegistry";
import ApprovalDecisionModal from "../approvals/ApprovalDecisionModal";
import MyApprovalDecisionModal from "../approvals/MyApprovalDecisionModal";
import DesignRequestDetailPanel from "../design/DesignRequestDetailPanel";
import { dsrMeta, getDesignRequest } from "../design/designRequestsApi";
import SampleDetailPanel from "../rnd/SampleDetailPanel";
import { sampleTypes } from "../rnd/rndApi";
import InspectionFormModal from "../inspections/InspectionFormModal";
import InspectionDetailPanel from "../inspections/InspectionDetailPanel";
import { getInspection, inspectionsMeta } from "../inspections/inspectionsApi";
import DeliveryCreateModal from "../logistics/DeliveryCreateModal";
import DeliveryDetailModal from "../logistics/DeliveryDetailModal";
import {
  JUDUL_TRANSFER_DISETUJUI, JUDUL_TRANSFER_DITOLAK, perluAlasanAturan, setujuiTransfer, tolakTransfer,
} from "../wms/transfer/transferDecision";
import { askReason } from "../../services/confirmService";
import SoTrackerCard from "../sales_admin/SoTrackerCard";
import ReturnDeskSummaryCard, { returnSummaryHasContent, useReturnDeskSummary } from "../home/ReturnDeskSummaryCard";
import { splitPantau } from "../sales_admin/deskQueueOrder";
import { mdDesk, warehouseAdminDesk, myDesk, rowLink, soTrackerLink } from "../sales_admin/workDeskApi";
import { resolveView } from "../../utils/viewAlias";
import { humanizeQueueRows } from "./deskText";
import { dedupeTurnQueue } from "./deskDedupe";
import { openLogistics } from "../logistics/logisticsDeepLink";
import DeskFrame from "./DeskFrame";
import { IsiRincian } from "./DeskRowDetail";
import { markDeskReturn } from "./deskSession";
import MejaKerja from "./meja/MejaKerja";
import MejaMemuat from "./meja/MejaMemuat";
import { susunAksi } from "./meja/aksiMeja";
import { Blok } from "./meja/bagianKerja";
import useMeja from "./meja/useMeja";
import { permsOf } from "./deskPerms";
import { approvalItemOf, approvalMetaOf, inPlaceRoleDesk, prApprovalItemOf, roleDeskQueues } from "./roleDeskActions";

const DESKS = {
  md: {
    title: "Meja MD", load: mdDesk, testPrefix: "md-desk",
    topik: ["design-requests", "rnd", "purchase-requisitions", "purchase-orders", "makloon-orders", "special-orders", "inspections", "approvals"],
    kosong: {
      teks: "Tidak ada permintaan, bahan, atau order makloon yang menunggu Anda. Pekerjaan baru muncul di sini sendiri.",
      lanjut: [
        { id: "desain", view: "design-requests", ikon: Palette, nama: "Permintaan desain", ket: "Buat permintaan baru atau lihat yang sudah selesai" },
        { id: "saran-beli", view: "reorder", ikon: ShoppingCart, nama: "Saran beli", ket: "Bahan yang stoknya menipis" },
        { id: "mitra", view: "makloon-wip", ikon: PackageSearch, nama: "Stok di mitra", ket: "Kain yang sedang dikerjakan mitra makloon" },
        { id: "sample", view: "rnd-samples", ikon: ClipboardCheck, nama: "Sample R&D", ket: "Putaran sample dan labdip" },
      ],
    },
    intro: <>Pengembangan produk dari satu meja: <b>permintaan desain</b> (setujui · tugaskan · putuskan), <b>sample &amp; labdip</b> per putaran, <b>PR &amp; PO bahan</b>, <b>SPK makloon</b> (berjalan &amp; menunggu faktur mitra), dan SPK inspeksi yang belum punya acuan sample.</>,
  },
  warehouse_admin: {
    title: "Meja Gudang", load: warehouseAdminDesk, testPrefix: "wh-desk", returns: true, lintasPt: true,
    topik: ["wms", "transfers", "cycle-count", "logistics", "sales-returns", "inspections", "inbound"],
    kosong: {
      teks: "Tidak ada barang yang menunggu dikirim, diterima, atau diperiksa. Pekerjaan baru muncul di sini sendiri.",
      lanjut: [
        { id: "datang", view: "goods-receipts", ikon: PackageSearch, nama: "Barang masuk", ket: "Lihat kedatangan dan PO yang akan tiba" },
        { id: "keluar", view: "wms-outbound", ikon: Truck, nama: "Barang keluar", ket: "Lihat pengambilan dan muatan hari ini" },
        { id: "opname", view: "operations", ikon: ClipboardCheck, nama: "Opname dan pindah gudang", ket: "Hitung stok atau susun perpindahan" },
        { id: "stok", view: "inventory-board", ikon: Boxes, nama: "Status stok", ket: "Periksa stok per gudang" },
      ],
    },
    intro: <>Memimpin operasi gudang: <b>SJ yang sudah diberangkatkan tetapi belum diangkut logistik</b>, tugas outbound, PO menunggu penerimaan, SPK belum ditugaskan, persetujuan opname/transfer, dan pengiriman gagal/belum ditutup.</>,
  },
  // U-2 (2026-09) — satu meja untuk 6 peran tersisa; G8-B — layarnya `features/kerja/KotakKerjaView` (prop `gambar`).
  me: {
    title: "Kotak Kerja", load: myDesk, testPrefix: "my-desk",
    intro: <>Semua yang menunggu tindakan Anda hari ini: <b>Giliran saya</b> (dokumen yang baru berpindah tahap ke Anda) dan antrean khas peran Anda. Buka baris untuk melompat ke layar penanganannya.</>,
  },
};

/** Aksi yang membuka jendela kerja bertahap: satu jendela bisa berisi beberapa simpanan. */
const BERTAHAP = ["work_design", "work_sample", "open_delivery", "assign_inspection"];

/**
 * `bukaBaris(row, queue)` = aplikasi HP: tujuan "pindah layar" diganti layar HP-nya, juga desain dan sample yang di komputer berupa jendela.
 * G8-B — `muat(params)` mengganti pemuat datanya (gandaan sudah digabung servernya) dan `gambar({ data, queues, loading, onAction, navigate, bolehBukaPenuh, tracker,
 * reload })` mengganti kerangka kartunya; seluruh dialog dan aksi baris di bawah tetap satu (dipakai Kotak Kerja).
 */
export default function RoleDesk({ desk = "md", currentUser, selectedEntity = "all", onOpenDocument, muat, gambar, bukaBaris, atas }) {
  const cfg = DESKS[desk] || DESKS.md;
  const ambil = muat || cfg.load;
  const deskKey = DESKS[desk] ? desk : "md";
  const p = cfg.testPrefix;
  const perms = permsOf(currentUser);
  // Pilihan yang tersimpan milik PT ini, dan di Meja Gudang milik gudang yang dipilih: ganti gudang bukan "pekerjaannya sudah tidak ada".
  const lingkup = cfg.lintasPt ? `${selectedEntity}|${lokasiDipilih()}` : selectedEntity;
  const { go, canOpen, previewsEnabled } = useAppNav();
  const { data, loading, error, setError, muat: load, muatDiam, selesai, proses, pakai, onAktif, tick: tickMeja } = useMeja({ ambil, selectedEntity, galatMuat: `Gagal memuat ${cfg.title}.`, topik: cfg.topik, lintasPt: cfg.lintasPt });
  const [tickSendiri, setTick] = useState(0);
  const tick = tickMeja + tickSendiri;
  const [spk, setSpk] = useState(null);   // { row, meta } — pembuatan SPK QC dari baris "Pesanan minta QC"
  const [decide, setDecide] = useState(null);   // { item, row, queue } — keputusan persetujuan di tempat
  // Meja MD & desainer (Tugas 6): panel desain / sample R&D di DetailModal, keputusan PR lewat MyApprovalDecisionModal.
  const [design, setDesign] = useState(null);     // { doc, meta }
  const [sample, setSample] = useState(null);     // { id, types }
  const [prDecide, setPrDecide] = useState(null); // { item, action: "approve" | "reject" }
  // Meja Gudang (Tugas 5): dialog di tempat — { kind: "delivery_create", row } | { kind: "delivery_open", id } |
  // { kind: "spk_assign", doc, meta }. Satu dialog sekali; pop-up baris sudah tertutup sebelum aksi jalan.
  const [gudang, setGudang] = useState(null);
  // Perbaikan akhir G3 (M2) — transfer yang sedang diputus (GET → konfirmasi → POST): klik kedua pada baris yang sama
  // diabaikan selama yang pertama berjalan (dulu dua GET + dua konfirmasi mengantre; POST kedua berujung 400).
  const transferBerjalan = useRef(new Set());

  /** Pekerjaan selesai: di Meja Peran kabarnya di panel lalu yang berikutnya terbuka; di Kotak Kerja (`gambar`) sebuah toast. */
  const beres = (pesan, row, queue) => {
    if (!gambar && row) { selesai(pesan, row, queue); return; }
    toast({ title: pesan });
    load({ quiet: true });
  };

  const open = (link) => { markDeskReturn(deskKey); onOpenDocument?.(link); };

  async function startSpk(shown, queue) {
    const row = shown?._raw || shown;
    try {
      const meta = await inspectionsMeta(selectedEntity);
      setSpk({ row, meta, shown, queue });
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
  function startPrDecide(shown, action, queue) {
    const row = shown?._raw || shown;
    rememberRowEntity(row);
    setPrDecide({ item: prApprovalItemOf(row), action, shown, queue });
  }
  const reloadQuiet = () => load({ quiet: true });
  // Pekerjaan bertahap (desain, sample, pengiriman, SPK) dikerjakan di jendelanya. Ditutup sesudah ada yang berubah = simpanan orang ini: bila
  // barisnya sudah tidak ada, meja lanjut ke berikutnya; bila masih ada, tetap di sana dengan data baru.
  const jendela = useRef(null);
  const berubah = () => { if (jendela.current) jendela.current.berubah = true; reloadQuiet(); };
  const tutupJendela = () => {
    const j = jendela.current; jendela.current = null;
    const nama = j?.row?.number || j?.row?.title || "Pekerjaan";
    if (!gambar && j?.berubah) selesai(`${nama} selesai.`, j.row, j.queue, { tetap: true, teksTetap: `${nama} diperbarui.` });
    else reloadQuiet();
  };
  // ── Meja Gudang (Tugas 5) ───────────────────────────────────────────────────────────────────────────────────────
  /** Galat server → bilah galat meja + muat ulang (dokumen mungkin sudah diputus/berubah orang lain). */
  const gagalGudang = (e, fallback) => {
    const msg = apiErrorText(e, fallback);
    load({ quiet: true }).then(() => setError(msg));   // `load` menghapus galat saat sukses → pesan dipasang sesudahnya
  };

  /** Setujui/Tolak transfer: objek penuh dari `GET /transfers/{id}`, lalu fungsi yang sama dengan layar Transfer. */
  async function startTransfer(shown, tolak, queue) {
    const row = shown?._raw || shown;
    if (transferBerjalan.current.has(row.ref_id)) return;
    transferBerjalan.current.add(row.ref_id);
    rememberRowEntity(row);
    try {
      const { data: t } = await axios.get(`${API}/transfers/${row.ref_id}`);
      let msg;
      if (tolak) {
        msg = await tolakTransfer(t, currentUser);
      } else {
        let alasan = "";
        // Sama dengan isian alasan di `TransferDetailModal`: roll melanggar aturan gudang pemilik baru → supervisor beralasan.
        if (perluAlasanAturan(t)) {
          alasan = await askReason({
            title: `Setujui transfer ${t.code || ""} dengan pengecualian aturan?`.replace("  ", " "),
            message: `${t.dest_rule_check.length} roll melanggar aturan gudang untuk pemilik baru: ${t.dest_rule_check[0]?.violations?.[0] || ""}`.trim(),
            reasonLabel: "Alasan pengecualian (supervisor)",
            reasonMinLength: 5,
            confirmLabel: "Lanjut",
            testId: "transfer-approve-rule-reason",
          });
          if (alasan === null) return;
        }
        msg = await setujuiTransfer(t, currentUser, alasan);
      }
      if (msg === null) return;
      if (gambar) {
        toast({ title: tolak ? JUDUL_TRANSFER_DITOLAK : JUDUL_TRANSFER_DISETUJUI, description: msg });
        load({ quiet: true });
      } else beres(`${shown.number || t.code || "Transfer"} ${tolak ? "ditolak" : "disetujui"}.`, shown, queue);
    } catch (e) {
      // Galat tetap di bilah galat meja (konfirmasi/alasan sudah tertutup saat POST berjalan; `ErrorNotice` menggulir dirinya).
      gagalGudang(e, tolak ? "Gagal menolak transfer." : "Gagal menyetujui transfer.");
    } finally {
      transferBerjalan.current.delete(row.ref_id);
    }
  }

  /** Buat pengiriman: `DeliveryCreateModal` dengan SJ baris terpilih (PT dokumen lewat `entity_id`). */
  function startBuatPengiriman(shown, queue) {
    const row = shown?._raw || shown;
    rememberRowEntity(row);
    setGudang({ kind: "delivery_create", row, shown, queue });
  }

  /** Rincian pengiriman; `canManage`/`canUpdate`/`canOpenOrder` dari izin, rumus sama dengan `LogisticsView`. */
  function startBukaPengiriman(shown) {
    const row = shown?._raw || shown;
    rememberRowEntity(row);
    setGudang({ kind: "delivery_open", id: row.ref_id });
  }

  /** Tugaskan SPK: `InspectionDetailPanel` di `DetailModal` (bingkai seperti `InspectionsView.jsx:356-359`). */
  async function startTugaskanSpk(shown) {
    const row = shown?._raw || shown;
    rememberRowEntity(row);
    try {
      const [doc, meta] = await Promise.all([getInspection(row.inspection_id || row.ref_id), inspectionsMeta(row.entity_id || selectedEntity)]);
      if (!doc) throw new Error("SPK tidak ditemukan.");
      setGudang({ kind: "spk_assign", doc, meta });
    } catch (e) {
      gagalGudang(e, "Gagal membuka SPK inspeksi.");
    }
  }

  /** Aksi baris: satu pilihan per `action_kind` (jenisnya ditukar `roleDeskActions`); selain itu pindah layar. */
  function onAction(shown, queue) {
    const jenis = (shown?._raw || shown)?.action_kind;
    if (BERTAHAP.includes(jenis)) jendela.current = { row: shown, queue, berubah: false };
    if (bukaBaris && ["work_design", "work_sample"].includes(jenis)) { bukaBaris(shown?._raw || shown, queue); return; }
    switch (jenis) {
      case "create_qc_spk": startSpk(shown, queue); break;
      case "decide_approval": startDecide(shown, queue); break;
      case "work_design": startDesign(shown); break;
      case "work_sample": startSample(shown); break;
      case "approve_pr": startPrDecide(shown, "approve", queue); break;
      case "reject_pr": startPrDecide(shown, "reject", queue); break;
      case "approve_transfer": startTransfer(shown, false, queue); break;
      case "reject_transfer": startTransfer(shown, true, queue); break;
      case "create_delivery": startBuatPengiriman(shown, queue); break;
      case "open_delivery": startBukaPengiriman(shown); break;
      case "assign_inspection": startTugaskanSpk(shown); break;
      default: navigate(shown, queue);
    }
  }

  /** G2-C2 (DP-03, M43 c) — layar tujuan "Buka layar penuh" (cabang yang sama dengan `navigate(…, { full: true })`); tombol
   *  hanya digambar bila layar itu boleh dibuka pelaku (di luar penyedia navigasi: selalu). */
  function bolehBukaPenuh(shown, queue) {
    if (bukaBaris || !previewsEnabled) return true;
    const row = shown?._raw || shown || {};
    const turnLink = resolveView(row.link || row.extra?.link);
    const view = (row.ref_type === "logistics_delivery" || row.ref_type === "shipment") ? "logistics"
      : (queue?.id === "giliran_saya" && turnLink) ? turnLink : rowLink(row, queue?.id, desk).view;
    return !view || canOpen(view);
  }

  /** Layar penanganan baris. `full` = "Buka layar penuh" (dokumennya), bukan jalan pintas aksinya. */
  function navigate(shown, queue, { full = false } = {}) {
    const row = shown?._raw || shown;   // aksi memakai baris ASLI dari server (nomor/id apa adanya), bukan teks tampilan
    if (bukaBaris) { markDeskReturn(deskKey); bukaBaris(row, queue); return; }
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
  const mentah = Array.isArray(data?.queues) ? data.queues : [];
  const queues = humanizeQueueRows(roleDeskQueues(muat ? mentah : dedupeTurnQueue(mentah), deskKey, perms));
  const { antrean: daftar } = splitPantau(queues);
  const jumlah = daftar.reduce((n, q) => n + (Number(q.count) || 0), 0);

  /** Form yang muat di panel digambar di sana; pekerjaan bertahap (desain, sample, pengiriman, SPK) tetap di jendelanya. */
  const isiKerja = (shown, queue) => {
    if ((shown?._raw || shown)?.action_kind !== "approve_pr") return null;
    return (
      <>
        <Blok><IsiRincian row={shown} queue={queue} testPrefix={p} currentUser={currentUser} /></Blok>
        <Blok><MyApprovalDecisionModal modal={{ item: prApprovalItemOf(shown), action: "approve" }} onClose={() => {}} onDone={(msg) => beres(msg, shown, queue)} onFailed={muatDiam} /></Blok>
      </>
    );
  };
  const aksiBaris = (shown, queue) => susunAksi({ row: shown, queue, inPlace: inPlaceRoleDesk, bolehBuka: bolehBukaPenuh(shown, queue), pemegang: data?.pemegang, jalankan: onAction,
    rapat: (shown?._raw || shown)?.action_kind === "approve_pr" });
  const lanjut = (cfg.kosong?.lanjut || []).filter((x) => canOpen(x.view)).map((x) => ({ ...x, onClick: () => go(x.view) }));

  // `atas` (keputusan Meja Gudang di HP) tetap tampil walau antreannya belum termuat, gagal, atau tidak ada untuk akun ini.
  const diBawah = (isi) => (atas ? <div className="grid grid-cols-[minmax(0,1fr)] gap-4">{atas}{isi}</div> : isi);
  const antrean = gambar ? null : loading && !data ? diBawah(<MejaMemuat testId={`${p}-loading`} />)
    : !data ? atas
      : daftar.length === 0 ? diBawah(<EmptyState testId={`${p}-empty`} title="Belum ada antrean untuk akun Anda." text="Peran Anda belum diberi izin untuk pekerjaan di meja ini. Minta Admin menambahkannya." />)
        : (
          <MejaKerja key={selectedEntity} pt={lingkup} deskKey={deskKey} testPrefix={p} queues={daftar} kelompok={data.kelompok} proses={proses} onPakai={pakai} isiKerja={isiKerja} aksiBaris={aksiBaris} currentUser={currentUser}
            onAction={onAction} onOpenFull={(row, queue) => navigate(row, queue, { full: true })} canOpenFull={bolehBukaPenuh} onAktif={onAktif}
            kosong={{ teks: cfg.kosong?.teks, lanjut }} atas={atas} />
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
      {gambar ? gambar({ data, queues, loading, onAction, navigate, bolehBukaPenuh, tracker, reload: load, segarkanPelacak: () => setTick((t) => t + 1) }) : (
        <DeskFrame deskKey={deskKey} testPrefix={p} help={cfg.intro} notMine={data?.not_my_desk || []}
          antrean={antrean} pantau={pantau} pantauLoading={retSummary === undefined} ready={!loading} jumlah={jumlah} onReload={muatDiam} />
      )}
      {spk && (
        <InspectionFormModal open meta={spk.meta} initialKind="sales_order" initialRefId={spk.row.ref_id}
          onClose={() => setSpk(null)}
          onCreated={(doc) => {
            const { row: r, shown, queue } = spk;
            setSpk(null);
            beres(`SPK QC ${doc?.number || ""} untuk ${r.number} diterbitkan.`, shown, queue);
          }} />
      )}
      {decide && (
        <ApprovalDecisionModal item={decide.item} meta={approvalMetaOf(decide.item)} currentUser={currentUser}
          onClose={() => setDecide(null)}
          onOpenFull={bolehBukaPenuh(decide.row, decide.queue)
            ? () => { const d = decide; setDecide(null); navigate(d.row, d.queue); } : undefined}
          onDecided={(msg) => { const d = decide; setDecide(null); beres(msg, d.row, d.queue); }}
          // Sudah diputus orang lain / ditolak server: pesannya tetap di dialog, antrean meja dimuat ulang.
          onDecideFailed={() => load({ quiet: true })} />
      )}
      {design && (
        <DetailModal framed onClose={() => { setDesign(null); tutupJendela(); }} label="Rincian permintaan desain"
          testId="desk-design-modal">
          <DesignRequestDetailPanel doc={design.doc} meta={design.meta}
            onChanged={(fresh) => { if (fresh) setDesign((d) => ({ ...d, doc: fresh })); berubah(); }}
            onClose={() => { setDesign(null); tutupJendela(); }} />
        </DetailModal>
      )}
      {sample && (
        <DetailModal framed onClose={() => { setSample(null); tutupJendela(); }} label="Rincian sample"
          testId="desk-sample-modal">
          <SampleDetailPanel key={sample.id} sampleId={sample.id} currentUser={currentUser} types={sample.types}
            onOpenSample={(id) => setSample((s) => ({ ...s, id }))}
            onClose={() => { setSample(null); tutupJendela(); }} onChanged={berubah} />
        </DetailModal>
      )}
      {prDecide && (
        <MyApprovalDecisionModal modal={prDecide} testId={prDecide.action === "reject" ? "tolak-pr" : undefined} onClose={() => setPrDecide(null)}
          onDone={(msg) => { const d = prDecide; setPrDecide(null); beres(msg, d.shown, d.queue); }}
          onFailed={reloadQuiet} />
      )}
      {gudang?.kind === "delivery_create" && (
        <DeliveryCreateModal params={{ entity_id: gudang.row.entity_id }} preselectShipmentId={gudang.row.ref_id}
          onClose={() => setGudang(null)}
          onCreated={(id) => {
            beres(`Pengiriman ${gudang.row.number || ""} dibuat.`.replace("  ", " "), gudang.shown, gudang.queue);
            setGudang({ kind: "delivery_open", id });   // seperti Logistik: sesudah dibuat, rinciannya dibuka (bergantian, tak bertumpuk)
          }} />
      )}
      {gudang?.kind === "delivery_open" && (
        <DeliveryDetailModal id={gudang.id}
          // `logistics.manage` = kelola (backend/routers/logistics.py:236-238, 275, 343); `logistics.update` = ubah status,
          // foto, posisi, serah-terima (logistics.py:259, 289, 316, 329, 356). Izin, bukan nama/kategori peran.
          canManage={can(perms, "logistics", "manage")}
          canUpdate={can(perms, "logistics", "update")}
          canOpenOrder={can(perms, "order", "view")}
          // G1-fix (Z-I3) — bilah manifest menyaring tombol cetak/kirim/tanda tangan menurut izin pelaku.
          currentUser={currentUser}
          onClose={() => { setGudang(null); tutupJendela(); }} onChanged={berubah} />
      )}
      {gudang?.kind === "spk_assign" && (
        <DetailModal onClose={() => { setGudang(null); tutupJendela(); }} label="Rincian SPK inspeksi"
          size="xl" testId="desk-spk-assign-modal" framed>
          <InspectionDetailPanel doc={gudang.doc} meta={gudang.meta} currentUser={currentUser}
            onChanged={(fresh) => {
              if (fresh) setGudang((g) => (g?.kind === "spk_assign" ? { ...g, doc: fresh } : g));
              if (fresh?.id) {
                getInspection(fresh.id).then((d) => { if (d) setGudang((g) => (g?.kind === "spk_assign" ? { ...g, doc: d } : g)); }).catch(() => {});
              }
              berubah();
            }}
            onClose={() => { setGudang(null); tutupJendela(); }} />
        </DetailModal>
      )}
    </div>
  );
}
