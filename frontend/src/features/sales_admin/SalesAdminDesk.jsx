/**
 * SalesAdminDesk — MEJA ADMIN SALES (FASE E-8 · US15–US22), susunan Meja Peran (`desks/meja/MejaKerja`, T-08/U12/U13).
 *
 * Bukan menu tambahan, melainkan tempat kerja: semua antrean di kiri, isinya di tengah, rincian dan tombolnya di kanan. Mesinnya sudah
 * ada (papan pending SO · backorder · retur · permintaan internal · pengingat penagihan); layar ini menyatukannya, tidak membangun ulang.
 * Form kerjanya dialog yang sama dengan layar lain (`isiKerja`), digambar di panel. Batas wewenang (faktur pajak, uang masuk, keputusan
 * selisih bayar) disebut di ikon ?. Tab Pantau: Pelacak SO, Keep & Pending, aturan grade, dan antrean yang menunggu manajer.
 *
 * HP (`MobileSalesAdminDesk`) memakai layar ini juga; `bukaBaris` mengganti tujuan "pindah layar" ke layar HP-nya.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Clock, ListChecks, Plus, ShieldQuestion, Truck } from "lucide-react";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import { can } from "../../config/roles";
import { useAppNav } from "../../context/AppNavContext";
import axios, { API } from "../../services/apiClient";
import { toast } from "@/hooks/use-toast";
import { apiErrorText } from "../../utils/apiError";
import DeskQueueCard, { inPlaceOf, rowValueText } from "./DeskQueueCard";
import SoTrackerCard from "./SoTrackerCard";
import VerifyOrderDialog from "./VerifyOrderDialog";
import ReleaseToWarehouseDialog from "./ReleaseToWarehouseDialog";
import RelatedDocsPanel from "../documents/RelatedDocsPanel";
import { ORDER_PRINT_DOCS } from "../documents/orderPrintDocs";
import FulfillmentDecisionDialog from "./FulfillmentDecisionDialog";
import AssignSalesDialog from "./AssignSalesDialog";
import CatatDiingatkanDialog from "../crm/CatatDiingatkanDialog";
import DormancyDecisionDialog from "../crm/dormancy/DormancyDecisionDialog";
import ClaimDecisionDialog from "../crm/claims/ClaimDecisionDialog";
import VerificationDecisionDialog from "../crm/verification/VerificationDecisionDialog";
import PermintaanInternalKerja from "../internal_requests/PermintaanInternalKerja";
import { kotakKerja } from "../kerja/kerjaApi";
import { adminSalesQueues, inPlaceAdminSales, tolakPermintaanInternal } from "./deskRowActions";
import { unduhDokumenPesanan } from "./dokumenPesanan";
import KeepPendingPanel from "./KeepPendingPanel";
import CustomerGradeRulesCard from "./CustomerGradeRulesCard";
import DeskFrame from "../desks/DeskFrame";
import DeskQueueGrid from "../desks/DeskQueueGrid";
import { markDeskReturn, pageStateKey, writeDeskState } from "../desks/deskSession";
import MejaKerja from "../desks/meja/MejaKerja";
import MejaMemuat from "../desks/meja/MejaMemuat";
import { susunAksi } from "../desks/meja/aksiMeja";
import { Blok, Pasangan } from "../desks/meja/bagianKerja";
import useMeja from "../desks/meja/useMeja";
import PelangganRingkas from "../desks/PelangganRingkas";
import { splitPantau } from "./deskQueueOrder";
import { ageText, releaseMessage, releaseOrder, rowLink, salesAdminDesk, soTrackerLink } from "./workDeskApi";

const DESK_KEY = "sales_admin";
const P = "desk";
const IN_PLACE_LAMA = inPlaceOf(["verify", "fulfill", "release", "print"]);
const IN_PLACE = (row) => IN_PLACE_LAMA(row) || inPlaceAdminSales(row);

const TOPIK = ["sales-orders", "sales-returns", "internal-requests", "special-orders", "customers", "approvals"];

const HELP = (
  <>
    Alur pesanan dari ujung ke ujung: <b>periksa kelengkapan</b>, <b>putuskan pemenuhan</b> (stok sendiri, ambil dari
    PT lain, atau pesan ke pemasok), <b>lepas ke gudang</b>, dokumen, lalu proses retur. Nilai besar, kredit, dan harga
    khusus tetap keputusan manajer. <br />Panah atas dan bawah memindahkan pilihan. Enter menuju tombol kerjanya, Enter sekali lagi menekannya.
  </>
);

/** Izin `GET /sales/keep-pending` (sama dengan `KeepPendingPanel`). */
const bolehKeep = (perms) => can(perms, "order", "view") || can(perms, "order", "verify");

/** Pekerjaan lain saat semua antrean kosong; angkanya dibaca dari layarnya masing-masing, dan yang gagal dibaca tidak ditulis. */
function useLanjut(aktif, entity, perms) {
  const [jumlah, setJumlah] = useState({});
  useEffect(() => {
    if (!aktif) return undefined;
    let hidup = true;
    const params = entity && entity !== "all" ? { entity_id: entity } : {};
    const isi = (kunci, janji, baca) => janji.then((d) => { if (hidup) setJumlah((x) => ({ ...x, [kunci]: baca(d) })); }).catch(() => {});
    if (can(perms, "order", "view")) isi("jalan", axios.get(`${API}/desks/so-tracker`, { params: { ...params, desk: DESK_KEY } }), (r) => r.data?.count);
    if (bolehKeep(perms)) isi("keep", axios.get(`${API}/sales/keep-pending`, { params }), (r) => r.data?.counts);
    isi("tugas", kotakKerja({ ...params, tab: "giliran" }), (d) => (d?.queues || []).filter((q) => !String(q.id).startsWith("meja:")).reduce((n, q) => n + (Number(q.count) || 0), 0));
    return () => { hidup = false; };
  }, [aktif, entity, perms]);
  return jumlah;
}

export default function SalesAdminDesk({ currentUser, selectedEntity = "all", onOpenDocument, bukaBaris, onBuatPesanan }) {
  const perms = currentUser?.permissions;
  // G2-C2 (DP-03, M43 c) — "Buka layar penuh" hanya ke layar yang boleh dibuka (di luar penyedia navigasi: selalu).
  const nav = useAppNav();
  const bolehBuka = (link) => !nav.previewsEnabled || !link?.view || nav.canOpen(link.view);
  const bolehBukaBaris = (row, queue) => !!bukaBaris || bolehBuka(rowLink(row, queue?.id || row?._qid, DESK_KEY));
  const { data: desk, loading, error, setError, muat, muatDiam, selesai, proses, pakai, onAktif, tick } = useMeja({ ambil: salesAdminDesk, selectedEntity, galatMuat: "Gagal memuat Meja Admin Sales.", topik: TOPIK });
  const [busyRef, setBusyRef] = useState("");
  const [tabKe, setTabKe] = useState(0);   // membuka tab Pantau dari keadaan kosong
  // Pelacak pesanan (tab Pantau) memakai dialog yang sama sebagai jendela.
  const [verifyRow, setVerifyRow] = useState(null);
  const [fulfillRow, setFulfillRow] = useState(null);
  const [releaseRow, setReleaseRow] = useState(null);

  // Baris ditukar aksinya menurut izin; tanpa izin pekerjaannya tetap tampil dan menyebut siapa yang berhak (`_butuh`).
  const queues = useMemo(() => adminSalesQueues(desk?.queues, perms || {}), [desk, perms]);
  const split = splitPantau(queues);
  const totalAntrean = split.antrean.reduce((n, q) => n + (Number(q.count) || 0), 0);
  const jumlah = useLanjut(!!desk && totalAntrean === 0, selectedEntity, perms);

  const open = (link) => { markDeskReturn(DESK_KEY); onOpenDocument?.(link); };
  const openFull = (row, queue) => {
    if (bukaBaris) { markDeskReturn(DESK_KEY); bukaBaris(row, queue); return; }
    open(rowLink(row, queue?.id || row?._qid, DESK_KEY));
  };

  /** Aksi satu langkah: sukses → kabar di panel dan pindah ke berikutnya; galat → bilah galat meja. */
  async function aksiLangsung(row, queue, fn) {
    setError(""); setBusyRef(row.ref_id);
    try {
      const pesan = await fn(row);
      if (pesan) await selesai(pesan, row, queue);
    } catch (e) {
      const teks = apiErrorText(e, e?.message || "Aksi gagal.");
      await muatDiam();
      setError(teks);
    } finally { setBusyRef(""); }
  }
  function jalankan(row, queue) {
    if (row.action_kind === "reject_internal") return aksiLangsung(row, queue, tolakPermintaanInternal);
    if (row.action_kind === "print") return aksiLangsung(row, queue, (r) => unduhDokumenPesanan(r, currentUser));
    return openFull(row, queue);
  }

  /** Dialog kerja baris ini, digambar di panel kanan. `null` = rincian baris biasa. */
  const isiKerja = useCallback((row, queue) => {
    const beres = (pesan) => selesai(pesan, row, queue);
    const basi = () => muatDiam();
    const umum = { onClose: () => {} };
    switch (row.action_kind) {
      case "verify": return <VerifyOrderDialog {...umum} key={row.ref_id} orderId={row.ref_id} orderNumber={row.number} customerName={row.title} onVerified={beres} onGagal={basi} />;
      case "fulfill": return <FulfillmentDecisionDialog {...umum} key={row.ref_id} orderId={row.ref_id} orderNumber={row.number} customerName={row.title} onDecided={beres} onGagal={basi} />;
      case "release": return <ReleaseToWarehouseDialog {...umum} key={row.ref_id} order={{ id: row.ref_id, number: row.number, title: row.title, entity_id: row.entity_id || "", order_lines: row.order_lines }}
        run={() => releaseOrder(row.ref_id)} onDone={(res) => beres(releaseMessage(res, row.number))} onGagal={basi} />;
      case "decide_internal": return <PermintaanInternalKerja key={row.ref_id} id={row.ref_id} canDecide currentUser={currentUser} onDone={beres} onGagal={basi} />;
      case "mark_reminded": return <CatatDiingatkanDialog {...umum} key={row.ref_id} onDone={beres} onGagal={basi}
        tagihan={{ customer_id: row.customer_id, order_id: row.order_id || row.ref_id, number: row.number, nama: row.title, sisa: row.value, keadaan: ageText(row) }} />;
      case "assign_sales": return (
        <>
          <Blok><PelangganRingkas id={row.ref_id} nama={row.title} kota={row.subtitle} perms={currentUser?.permissions} testPrefix={P} /></Blok>
          <AssignSalesDialog {...umum} key={row.ref_id} customer={{ id: row.ref_id, name: row.title, entity_id: row.entity_id || "" }} onDone={beres} />
        </>
      );
      case "dormancy_decide": return <DormancyDecisionDialog {...umum} key={row.ref_id} onStale={basi} onDone={beres}
        kasus={{ id: row.ref_id, customer_name: row.title, entity_id: row.entity_id, owner_sales_id: row.sales_id, owner_sales_name: row.sales_name,
          days_without_order: row.days_without_order, batas: row.batas }} />;
      case "claim_decide": return <ClaimDecisionDialog {...umum} key={row.ref_id} onStale={basi} onDone={beres}
        permintaan={{ id: row.ref_id, customer_name: row.title, requested_by_name: row.requested_by_name, reason: row.reason }} />;
      case "verify_decide": return <VerificationDecisionDialog {...umum} key={row.ref_id} customerId={row.extra?.customer_id || row.customer_id || row.ref_id} customerName={row.title}
        onStale={basi} onDone={beres} />;
      case "print": return (
        <>
          <Blok><RelatedDocsPanel title="Dokumen" docs={ORDER_PRINT_DOCS} sourceId={row.ref_id} entityId={row.entity_id} number={row.number} currentUser={currentUser} /></Blok>
          <Blok judul="Pesanan">
            <Pasangan isi={[{ nama: "Pelanggan", nilai: <b>{row.title}</b> }, { nama: "Kota", nilai: row.customer_city }, { nama: "Sales", nilai: row.sales_name },
              { nama: "Total", nilai: <b className="tabular-nums">{rowValueText(row, "money")}</b> }]} />
          </Blok>
        </>
      );
      default: return null;
    }
  }, [selesai, muatDiam, currentUser]);

  const RAPAT = ["verify", "mark_reminded", "print"];
  const aksiBaris = (row, queue) => susunAksi({ row: row.action_kind === "print" ? { ...row, action: "Unduh semuanya" } : row, queue, inPlace: IN_PLACE, bolehBuka: bolehBukaBaris(row, queue),
    sibukRef: busyRef, pemegang: desk?.pemegang, jalankan, rapat: RAPAT.includes(row.action_kind), selalu: row.action_kind === "print" });

  const kePantau = () => { writeDeskState(pageStateKey(DESK_KEY), { tab: "pantau" }); setTabKe((n) => n + 1); };
  const menunggu = split.pantau.find((q) => q.id === "menunggu_manajer");
  const keView = (view) => (nav.canOpen(view) ? () => nav.go(view) : null);
  const kosong = {
    teks: "Tidak ada pesanan, tagihan, atau retur yang menunggu Anda. Pekerjaan baru muncul di sini sendiri.",
    utama: onBuatPesanan ? { label: "Buat pesanan", icon: Plus, onClick: onBuatPesanan }
      : keView("sales") && can(perms, "order", "create") ? { label: "Buat pesanan", icon: Plus, onClick: keView("sales") } : null,
    lanjut: [
      can(perms, "order", "view") && { id: "jalan", ikon: Truck, nama: "Pesanan yang sedang berjalan", ket: "Lihat tahap tiap pesanan dan yang terlambat", jumlah: jumlah.jalan, onClick: kePantau },
      bolehKeep(perms) && { id: "keep", ikon: Clock, nama: "Barang yang ditahan untuk pelanggan", ket: jumlah.keep?.keep_segera_habis > 0 ? `${jumlah.keep.keep_segera_habis} di antaranya lepas sendiri dalam 24 jam` : "Perpanjang atau lepas sebelum batas waktunya",
        jumlah: jumlah.keep?.keep, onClick: kePantau },
      menunggu && { id: "manajer", ikon: ShieldQuestion, nama: "Menunggu keputusan manajer", ket: "Ingatkan manajernya bila sudah lama", jumlah: Number(menunggu.count) || 0, onClick: kePantau },
      keView("my-desk") && { id: "tugas", ikon: ListChecks, nama: "Tugas untuk Anda di Kotak Kerja", ket: "Titipan dari rekan kerja", jumlah: jumlah.tugas, onClick: keView("my-desk") },
    ].filter(Boolean),
  };

  const antrean = loading && !desk ? <MejaMemuat testId={`${P}-loading`} />
    : !desk ? null
      : split.antrean.length === 0 ? <EmptyState testId={`${P}-empty`} title="Belum ada antrean untuk akun Anda." text="Peran Anda belum diberi izin untuk pekerjaan di meja ini. Minta Admin menambahkannya." />
        : (
          <MejaKerja key={selectedEntity} pt={selectedEntity} deskKey={DESK_KEY} testPrefix={P} queues={split.antrean} kelompok={desk.kelompok} proses={proses} onPakai={pakai} isiKerja={isiKerja} aksiBaris={aksiBaris} currentUser={currentUser}
            onAction={jalankan} onOpenFull={openFull} canOpenFull={bolehBukaBaris} onAktif={onAktif} kosong={kosong} />
        );

  // Trial 22 Okt (B9) — aksi Pelacak SO dikerjakan di meja, lewat jendela dialog yang sama.
  const dariPelacak = (r) => {
    const row = { ref_id: r.id, number: r.number, title: r.customer_name, ref_type: "sales_order", entity_id: r.entity_id || "" };
    if (r.action === "Atur pemenuhan") return setFulfillRow(row);
    if (r.action === "Periksa & lepas") return setVerifyRow(row);
    if (r.action === "Lepas ke gudang") return setReleaseRow({ id: r.id, number: r.number, title: r.customer_name, entity_id: r.entity_id || "",
      order_lines: queues.find((q) => q.id === "siap_dikonfirmasi")?.rows?.find((x) => x.ref_id === r.id)?.order_lines });
    return bukaBaris ? bukaBaris(row) : open(soTrackerLink(r));
  };
  const beresJendela = (tutup) => (pesan) => { tutup(null); toast({ title: pesan }); muatDiam(); };
  const pantau = (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-3">
      {can(perms, "order", "view") && (
        <SoTrackerCard desk="sales_admin" selectedEntity={selectedEntity} testPrefix={P} refreshKey={tick} showRefresh={false} currentUser={currentUser}
          inPlaceActions={["Atur pemenuhan", "Periksa & lepas", "Lepas ke gudang"]} onOpenFull={(r) => (bukaBaris ? bukaBaris({ ref_type: "sales_order", ref_id: r.id }) : open(soTrackerLink(r)))} onOpen={dariPelacak} />
      )}
      {/* Pola UI (M4, pemilik 16 Nov) — Keep & Pending butuh ruang: satu baris penuh, tidak berdampingan. */}
      <KeepPendingPanel selectedEntity={selectedEntity} onOpenDocument={bukaBaris ? (l) => bukaBaris({ ref_type: "sales_order", ref_id: l.focus_id }) : open} refreshKey={tick} showRefresh={false} />
      <CustomerGradeRulesCard selectedEntity={selectedEntity} />
      {split.pantau.length > 0 && <DeskQueueGrid queues={split.pantau} testPrefix={P} kartu={(q) => (
        <DeskQueueCard key={q.id} queue={q} loading={loading} testPrefix={P} stateKey={`${DESK_KEY}:${q.id}`} inPlace={IN_PLACE} currentUser={currentUser}
          onAction={jalankan} onOpenFull={openFull} canOpenFull={bolehBukaBaris} />)} />}
    </div>
  );

  return (
    <div data-testid="sales-admin-desk" className="grid grid-cols-[minmax(0,1fr)] gap-3">
      <ErrorNotice message={error} onRetry={() => muat()} onDismiss={() => setError("")} testId={`${P}-error`} />
      <DeskFrame key={tabKe} deskKey={DESK_KEY} testPrefix={P} help={HELP} notMine={desk?.not_my_desk || []} jumlah={totalAntrean}
        antrean={antrean} pantau={pantau} ready={!loading} onReload={muatDiam} />

      {verifyRow && <VerifyOrderDialog orderId={verifyRow.ref_id} orderNumber={verifyRow.number} customerName={verifyRow.title} onClose={() => setVerifyRow(null)}
        onVerified={beresJendela(setVerifyRow)} onOpenFull={bolehBukaBaris(verifyRow) ? () => { setVerifyRow(null); openFull(verifyRow); } : undefined} />}
      {releaseRow && <ReleaseToWarehouseDialog order={releaseRow} run={() => releaseOrder(releaseRow.id)} onClose={() => setReleaseRow(null)}
        onDone={(res) => beresJendela(setReleaseRow)(releaseMessage(res, releaseRow.number))} />}
      {fulfillRow && <FulfillmentDecisionDialog orderId={fulfillRow.ref_id} orderNumber={fulfillRow.number} customerName={fulfillRow.title} onClose={() => setFulfillRow(null)}
        onDecided={beresJendela(setFulfillRow)} onOpenFull={bolehBukaBaris(fulfillRow) ? () => { setFulfillRow(null); openFull(fulfillRow); } : undefined} />}
    </div>
  );
}
