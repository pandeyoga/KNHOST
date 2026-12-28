/**
 * DeskDocPanel (Meja gelombang 2) — panel pop-up meja yang memuat rincian dokumen dari registri pratinjau.
 *
 *  · Atas: SEMUA fakta baris dari pembangun yang sama dengan panel umum, kecuali yang sudah di judul/subjudul (lencana, PT, umur); tabel kurang stok tetap, tabel barang-per-gudang tidak diulang (ada di pratinjau).
 *  · Bawah: `Body` registri untuk dokumen itu, dimuat DI DALAM pop-up meja (`useDocStack`). Panel TIDAK membuka
 *    `DocPreviewModal`, jadi hanya ada satu `DetailModal`. `push` dari isi (mis. alokasi kwitansi → pesanan) menumpuk
 *    di panel ini dengan "‹ Kembali" sendiri.
 *  · Tanpa `docId`, jenis tak punya pratinjau, tanpa izin baca jenis itu, atau `row.can_preview === false` (server,
 *    G2-C2) → panel umum gelombang 1.
 *  · Galat muat → `ErrorNotice` di panel (fakta baris tetap tampil), dengan "Coba lagi".
 *  · `traceEnabled={false}` (cangkang HP: layar Jejak belum terpasang di sana) menyembunyikan "Jejak".
 *  · Kaki pop-up (aksi baris, "Buka layar penuh") digambar `DeskRowDetail`, bukan di sini; "Jejak" ada di panel.
 */
import ErrorNotice from "../../components/ErrorNotice";
import { openTrace } from "../documents/trace/traceDeepLink";
import { canPreview } from "../documents/preview/docPreviewRegistry";
import useDocStack from "../documents/preview/useDocStack";
import { GenericPanel } from "./GenericDeskPanel";
import { permsOf } from "./deskPerms";

// Sudah ada di judul/subjudul pop-up (lencana, PT, umur) → tidak diulang di panel.
const DI_JUDUL = ["badge", "entity_id", "age"];
/** Di panel Meja Peran dokumennya sudah menulis nilai, sales, kota, dan tanggalnya; yang tersisa keterangan antreannya atau jatuh temponya. */
const diDokumen = (row) => [...DI_JUDUL, "value", "sales_name", "customer_city", "booking_until", row.age_kind === "overdue" ? "subtitle" : "at", 
  ...(TERCAKUP.includes(row.ref_type) ? ["order_number", "revision_count", ...(row.payment_blocked ? [] : ["subtitle"])] : [])];   // "tertahan bayar" menyebut kekurangannya di keterangan
/** Jenis yang keterangan barisnya hanya ringkasan isi dokumennya (jumlah, gudang, pemasok, brief): dokumennya sudah tampil utuh di bawahnya. */
const TERCAKUP = ["purchase_requisition", "design_request", "md_sample", "inspection", "warehouse_transfer", "shipment", "wms_task", "logistics_delivery"];

function DocBody({ row, queue, currentUser, docType, docId, p, pt, traceEnabled, diPanel }) {
  const perms = permsOf(currentUser);
  // Id PT untuk cakupan GET pratinjau (bukan label): `doc_entity_id` = PT dokumen bila beda dari PT baris
  // (mis. Meja Cutting: PT pesanan ≠ PT pemilik roll), selain itu PT baris.
  const docEntity = [row.doc_entity_id, row.entity_id].find(Boolean);
  const { top, entry, doc, loading, error, push, back, canPush, depth, retry } =
    useDocStack({ docType, docId, number: row.number, ...(docEntity ? { entityId: docEntity } : {}) }, perms);
  const Body = entry?.Body;
  const nomor = doc?.number || top?.number || "";
  const jejak = entry?.trace !== undefined ? entry.trace : top?.docType;   // jenis dokumen di Jejak Dokumen; "" = tidak punya jejak
  const judul = [entry?.label || "Dokumen", nomor].filter(Boolean).join(" · ");
  return (
    <div className="grid gap-3" data-testid={`${p}-doc-panel`}>
      {depth === 1 && <GenericPanel row={row} queue={queue} p={p} pt={pt} except={diPanel && !error ? diDokumen(row) : DI_JUDUL} withOrderLines={false} />}
      {depth > 1 && (
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="link-button" data-testid={`${p}-doc-back`} onClick={back}>‹ Kembali</button>
          <h3 className="min-w-0 break-words text-fs-14 font-semibold text-kn-text" data-testid={`${p}-doc-title`}>{judul}</h3>
        </div>
      )}
      {error && <ErrorNotice message={error} onRetry={retry} testId="doc-preview-error" />}
      {loading && <p className="py-4 text-center text-fs-12 text-kn-text-2" role="status" data-testid="doc-preview-loading">Memuat…</p>}
      {doc && Body && <Body doc={doc} push={push} canPush={canPush} currentUser={currentUser} />}
      {traceEnabled && top?.docId && jejak && (
        <div>
          <button type="button" className="link-button" data-testid={`${p}-doc-trace`}
            onClick={() => openTrace({ docType: jejak, docId: top.docId, number: nomor })}>Jejak</button>
        </div>
      )}
    </div>
  );
}

export default function DeskDocPanel({ row, queue, currentUser, docType, docId, testPrefix = "desk", pt = "", traceEnabled = true, diPanel = false }) {
  // G2-C2 (12-IZ-06) — `can_preview === false` dari server (endpoint baca pratinjaunya menolak pelaku ini, mis. pesanan
  // orang lain bagi cakupan "milik sendiri") → panel umum, tanpa panggilan yang pasti 403.
  const dapat = row?.can_preview !== false && docId && docType && canPreview(permsOf(currentUser), docType);
  if (!dapat) return <GenericPanel row={row} queue={queue} p={testPrefix} pt={pt} except={diPanel ? ["badge", "age"] : []} />;
  return <DocBody row={row} queue={queue} currentUser={currentUser} docType={docType} docId={docId} p={testPrefix} pt={pt} traceEnabled={traceEnabled} diPanel={diPanel} />;
}
