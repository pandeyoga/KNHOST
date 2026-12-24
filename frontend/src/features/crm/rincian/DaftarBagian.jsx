/**
 * DaftarBagian (G5-C, S15) — isi bagian rincian pelanggan yang dulu hanya ada di layar lain: barang yang sering dibeli,
 * faktur, harga khusus, retur, kunjungan, alamat dan kontak, tindak lanjut, dan riwayat lain. Satu isi untuk komputer dan
 * HP: `ResponsiveTable` menjadi tabel di layar lebar dan kartu di HP. Daftarnya berhalaman di server lewat pintu kartu
 * (`GET /customers/{id}/card/…`), izinnya diperiksa di sana.
 */
import { useState } from "react";
import { Phone, RotateCcw } from "lucide-react";
import Button from "../../../components/Button";
import FilterChips from "../../../components/FilterChips";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import useDaftarLokal from "../../../hooks/useDaftarLokal";
import { docStatusLabel } from "../../../utils/docStatus";
import { entityShortById } from "../../../utils/entityLabel";
import { formatCurrency, formatDate, formatQty } from "../../../utils/formatters";
import { useEntityScope } from "../../../context/EntityScopeContext";
import DocumentActionsBar from "../../documents/DocumentActionsBar";
import DocLink from "../../documents/preview/DocLink";
import { CardListBar, CardListFoot, useCardList } from "../../finance/cards/cardListParts";
import { VisitOutcomePill } from "../../hr/VisitResultFields";
import { ReturnStatusPill } from "../../sales/ReturnShared";
import AlamatPelanggan from "../alamat/AlamatPelanggan";
import { OutcomePill } from "../crmUtils";
import { PromiseStatusPill, promiseText } from "../promiseUi";

const semuaPt = (pt) => !pt || pt === "all";
const kunciPt = (pt) => (semuaPt(pt) ? {} : { entity_id: pt });

/** Daftar baku satu bagian: bilah cari + tabel/kartu + halaman. */
function Daftar({ list, testId, label, placeholder, columns, kosong, kosongTerbuka, saring = false, actions, rowKey = "id", cardFields }) {
  return (
    <div data-testid={testId}>
      <CardListBar testId={testId} label={label} total={list.total} q={list.q} onQ={list.setQ} placeholder={placeholder}
        tampil={saring ? list.tampil : undefined} onTampil={saring ? list.setTampil : undefined} />
      <ResponsiveTable testId={`${testId}-tabel`} rowTestId={(r) => `${testId}-${r[rowKey]}`} rowKey={rowKey} rows={list.items}
        columns={columns} actions={actions} loading={list.loading && !list.items.length} error={list.error || null} onRetry={list.refresh}
        what={label} cardFields={cardFields} filtered={Boolean(list.q)} onReset={() => list.setQ("")}
        empty={list.tampil === "open" && kosongTerbuka ? kosongTerbuka : kosong} />
      <CardListFoot list={list} testId={testId} label={label} />
    </div>
  );
}

const Barang = ({ r }) => (
  <span className="block min-w-0"><span className="block truncate font-semibold">{r.product_name || "Tanpa nama"}</span>
    {r.sku && <span className="block truncate text-fs-12 text-kn-text-2">{r.sku}</span>}</span>
);

/** Keterangan pendek di bawah isi sel; tabel bagian hanya ±690 px di halaman pelanggan, jadi kolomnya dihemat. */
const Bawah = ({ children }) => <span className="block text-fs-12 font-normal text-kn-text-2">{children}</span>;

export function BagianBarang({ customerId, selectedEntity, onPesanLagi }) {
  const list = useCardList(`/customers/${customerId}/card/products`, { params: kunciPt(selectedEntity) });
  return (
    <Daftar list={list} testId="customer-card-products" label="barang" placeholder="Cari barang" rowKey="product_id"
      kosong="Belum ada barang yang dibeli."
      columns={[
        { key: "product_name", header: "Barang", mobile: "title", render: (r) => <Barang r={r} /> },
        { key: "kali", header: "Pesanan", align: "right", render: (r) => `${formatQty(r.kali)} kali` },
        { key: "jumlah", header: "Jumlah", align: "right", render: (r) => `${formatQty(r.jumlah)} ${r.satuan}` },
        { key: "terakhir", header: "Terakhir beli", render: (r) => formatDate(r.terakhir) },
        { key: "harga_terakhir", header: "Harga terakhir", align: "right",
          render: (r) => `${formatCurrency(r.harga_terakhir)}${r.satuan_terakhir ? `/${r.satuan_terakhir}` : ""}` },
      ]}
      actions={onPesanLagi ? (r) => (r.bisa_dipesan
        ? <Button kecil icon={RotateCcw} testId={`customer-card-products-pesan-${r.product_id}`} onClick={() => onPesanLagi(r)}>Pesan lagi</Button>
        : <span className="text-fs-12 text-kn-text-2">Sudah tidak dijual</span>) : undefined} />
  );
}

const FAKTUR_PAJAK_KOSONG = "Belum ada";
const teksPajak = (fp) => (fp || []).map((f) => f.nsfp || f.number).filter(Boolean).join(", ") || FAKTUR_PAJAK_KOSONG;

export function BagianFaktur({ customerId, selectedEntity, currentUser }) {
  const { entities } = useEntityScope();
  const list = useCardList(`/customers/${customerId}/card/invoices`, { tampilKey: "faktur", params: kunciPt(selectedEntity) });
  return (
    <Daftar list={list} testId="customer-card-invoices" label="faktur" placeholder="Cari nomor pesanan" saring cardFields={5}
      kosong="Belum ada faktur. Faktur terbit setelah barang dikirim." kosongTerbuka="Tidak ada faktur yang belum lunas."
      columns={[
        { key: "number", header: "Faktur pesanan", mobile: "title", render: (r) => (
          <span><DocLink docType="sales_order" docId={r.id} number={r.number} entityId={r.entity_id} perms={currentUser?.permissions}
            className="font-semibold" testId={`customer-card-invoices-doc-${r.id}`} />
            <Bawah>{formatDate(r.created_at)}{semuaPt(selectedEntity) ? ` · PT ${entityShortById(entities, r.entity_id, "")}` : ""}</Bawah></span>) },
        { key: "grand_total", header: "Nilai", align: "right", mobile: "amount", render: (r) => formatCurrency(r.grand_total) },
        { key: "outstanding", header: "Sisa", align: "right", render: (r) => <span className="block">{formatCurrency(r.outstanding)}
          {r.due_date && <Bawah>tempo {formatDate(r.due_date)}</Bawah>}</span> },
        { key: "payment_status", header: "Pembayaran", mobile: "badge", render: (r) => <StatusBadge domain="payment" status={r.payment_status} /> },
        { key: "faktur_pajak", header: "Faktur pajak", mobileWrap: true, lebar: 150, render: (r) => teksPajak(r.faktur_pajak) },
      ]}
      actions={(r) => <DocumentActionsBar docType="invoice" sourceId={r.id} entityId={r.entity_id} number={r.number} label="Faktur Komersial"
        esignable currentUser={currentUser} compact autoCheckSignature={false} />} />
  );
}

export function BagianHarga({ customerId, selectedEntity }) {
  const list = useCardList(`/customers/${customerId}/card/prices`, { tampilKey: "harga", params: kunciPt(selectedEntity) });
  const masa = (r) => [r.valid_from && `mulai ${formatDate(r.valid_from)}`, r.valid_until && `sampai ${formatDate(r.valid_until)}`]
    .filter(Boolean).join(", ") || "Tanpa batas waktu";
  return (
    <Daftar list={list} testId="customer-card-prices" label="harga" placeholder="Cari barang" saring
      kosong="Belum ada harga khusus. Toko ini memakai harga umum." kosongTerbuka="Tidak ada harga khusus yang sedang berlaku."
      columns={[
        { key: "product_name", header: "Barang", mobile: "title", render: (r) => <Barang r={r} /> },
        { key: "jenis", header: "Jenis", mobile: "subtitle" },
        { key: "price", header: "Harga", align: "right", mobile: "amount", render: (r) => <span className="block">{formatCurrency(r.price)}{r.unit ? `/${r.unit}` : ""}
          {r.normal_price ? <Bawah>biasa {formatCurrency(r.normal_price)}</Bawah> : null}</span> },
        { key: "masa", header: "Masa berlaku", render: masa },
        { key: "berlaku", header: "Status", mobile: "badge", render: (r) => (
          <StatusBadge tone={r.berlaku ? "success" : r.status === "pending" ? "warning" : "neutral"}
            label={r.berlaku ? "Berlaku" : r.status === "approved" ? "Disetujui" : r.status_label || docStatusLabel(r.status)} />) },
      ]} />
  );
}

export function BagianRetur({ customerId, selectedEntity, currentUser }) {
  const list = useCardList(`/customers/${customerId}/card/returns`, { tampilKey: "retur", params: kunciPt(selectedEntity) });
  const perms = currentUser?.permissions;
  const isi = (r) => (r.items || []).map((it) => `${it.product_name || it.sku || "Barang"} ${formatQty(it.quantity)} ${it.unit || ""}`.trim()).join(", ");
  return (
    <Daftar list={list} testId="customer-card-returns" label="retur" placeholder="Cari nomor retur atau pesanan" saring
      kosong="Belum ada retur." kosongTerbuka="Tidak ada retur yang masih berjalan."
      columns={[
        { key: "number", header: "Nomor", mobile: "title", render: (r) => <span><DocLink docType="sales_return" docId={r.id} number={r.number}
          entityId={r.entity_id} perms={perms} className="font-semibold" testId={`customer-card-returns-doc-${r.id}`} />
          <Bawah>{formatDate(r.created_at)}</Bawah></span> },
        { key: "order_number", header: "Pesanan", render: (r) => <DocLink docType="sales_order" docId={r.order_id} number={r.order_number}
          entityId={r.entity_id} perms={perms} testId={`customer-card-returns-so-${r.id}`} /> },
        { key: "items", header: "Barang", mobileWrap: true, lebar: 200, render: isi },
        { key: "status", header: "Status", mobile: "badge", render: (r) => <ReturnStatusPill status={r.status} /> },
        { key: "nilai", header: "Nilai", align: "right", mobile: "amount", render: (r) => (r.credit_note_amount ? formatCurrency(r.credit_note_amount)
          : r.estimated_value ? `± ${formatCurrency(r.estimated_value)}` : "") },
      ]} />
  );
}

export function BagianKunjungan({ customerId, selectedEntity }) {
  const list = useCardList(`/customers/${customerId}/card/visits`, { params: kunciPt(selectedEntity) });
  return (
    <Daftar list={list} testId="customer-card-visits" label="kunjungan" placeholder="Cari sales atau catatan" kosong="Belum ada kunjungan."
      columns={[
        { key: "date", header: "Tanggal", mobile: "title", render: (r) => formatDate(r.date) },
        { key: "employee_name", header: "Sales", mobile: "subtitle" },
        { key: "outcome", header: "Hasil", mobile: "badge", render: (r) => (r.status === "done" ? <VisitOutcomePill visit={r} />
          : <StatusBadge tone="info" label="Sedang berjalan" />) },
        { key: "duration_min", header: "Lama", align: "right", render: (r) => (r.duration_min ? `${formatQty(r.duration_min)} menit` : "") },
        { key: "notes", header: "Catatan", wrap: true, mobileWrap: true },
      ]} />
  );
}

export function BagianAlamat({ customer, onAlamat }) {
  const kontak = customer.contacts?.length ? customer.contacts : customer.phone
    ? [{ name: customer.pic_name || customer.name, role: "PIC", phone: customer.phone, email: customer.email }] : [];
  return (
    <div className="grid gap-4 lg:grid-cols-2" data-testid="customer-card-address">
      <div className="min-w-0"><h4 className="mb-1 text-fs-13 font-bold">Alamat</h4>
        <AlamatPelanggan customer={customer} onUbah={(_, pesan) => onAlamat?.(pesan)} testId="customer-card-alamat" /></div>
      <div className="min-w-0"><h4 className="mb-1 text-fs-13 font-bold">Kontak</h4>
        {!kontak.length && <p className="py-3 text-fs-12 text-kn-text-2">Belum ada kontak.</p>}
        <ul className="divide-y divide-kn-divider">
          {kontak.map((c, i) => (
            <li key={`${c.phone}-${i}`} className="flex min-h-touch items-center gap-2 py-1.5 text-fs-13" data-testid={`customer-card-contact-${i}`}>
              <span className="min-w-0 flex-1"><span className="block truncate font-semibold">{c.name || "Tanpa nama"}</span>
                <span className="block truncate text-fs-12 text-kn-text-2">{[c.role === "PIC" ? "PIC toko" : c.role, c.email].filter(Boolean).join(" · ") || "Kontak"}</span></span>
              {c.phone && <a href={`tel:${c.phone}`} className="inline-flex min-h-touch items-center gap-1.5 font-semibold text-kn-action">
                <Phone size={14} aria-hidden="true" />{c.phone}</a>}
            </li>
          ))}
        </ul></div>
    </div>
  );
}

function DaftarLokal({ rows, columns, testId, kosong, label }) {
  const d = useDaftarLokal(rows, null, { pageSize: 10 });
  const unduh = columns.map(({ key, header, unduh: get }) => ({ key, header, get, type: /_(at|date)$/.test(key) && !get ? "date" : undefined }));
  return (
    <div data-testid={testId}>
      <ResponsiveTable testId={`${testId}-tabel`} rows={d.pageRows} columns={columns} empty={kosong}
        footer={d.shown.length > d.pager.pageSize ? <PaginationBar {...d.pager} label={label} testId={`${testId}-pager`}
          exportConfig={{ columns: unduh, rows: d.pageRows, fetchAll: async () => d.shown, filename: `pelanggan-${label}` }} /> : null} />
    </div>
  );
}

export function BagianTindakLanjut({ customer, onTambah }) {
  return (
    <div className="grid gap-2">
      {onTambah && <Button kecil className="justify-self-start" testId="customer-360-followup" onClick={onTambah}>Catat tindak lanjut</Button>}
      <DaftarLokal testId="customer-360-history-followups" label="catatan" kosong="Belum ada catatan tindak lanjut." rows={customer.collection_followups || []}
        columns={[
          { key: "created_at", header: "Tanggal", mobile: "title", render: (r) => formatDate(r.created_at) },
          { key: "created_by", header: "Oleh", mobile: "subtitle" },
          { key: "outcome", header: "Hasil", mobile: "badge", render: (r) => <OutcomePill outcome={r.outcome} /> },
          { key: "note", header: "Catatan", wrap: true, mobileWrap: true },
          { key: "promise_date", header: "Janji bayar", mobileWrap: true, unduh: (r) => promiseText(r, formatDate), render: (r) => (r.promise_date
            ? <span className="inline-flex flex-wrap items-center gap-1"><span data-testid={`customer-360-promise-${r.id}`}>{promiseText(r, formatDate)}</span>
              {r.promise_status && <PromiseStatusPill status={r.promise_status} testId={`customer-360-promise-status-${r.id}`} />}</span> : "") },
          { key: "next_action_date", header: "Berikutnya", render: (r) => (r.next_action_date ? formatDate(r.next_action_date) : "") },
        ]} />
    </div>
  );
}

const RIWAYAT = [{ key: "documents", label: "Dokumen" }, { key: "samples", label: "Sample" }];
const teksSample = (r) => (r.status === "done" ? `dipotong ${formatDate(r.cut_at)} (${r.child_roll_no})` : r.status === "cancelled" ? "dibatalkan" : "menunggu potong");

export function BagianRiwayat({ customer }) {
  const [pilih, setPilih] = useState("documents");
  const isi = { documents: customer.document_history || [], samples: customer.sample_history || [] };
  const s = customer.stats || {};
  return (
    <div className="grid gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <FilterChips className="max-sm:[&>button]:min-h-touch" testId="customer-360-hist" ariaLabel="Riwayat lain" value={pilih} onChange={setPilih}
          options={RIWAYAT.map((t) => ({ ...t, count: isi[t.key].length }))} chipTestId={(k) => `customer-360-hist-${k}`} />
        <span className="text-fs-12 text-kn-text-2" data-testid="customer-360-ltv">
          {s.total_orders || 0} pesanan · nilai seluruh pesanan tanpa PPN {formatCurrency(s.lifetime_value)}
          {/* PLG-AKHIR (M2) — `cancelled_orders` = semua pesanan bukan belanja (definisi belanja §5.4) */}
          {Number(s.cancelled_orders) > 0 ? ` · ${s.cancelled_orders} pesanan tidak dihitung (batal/draf/sampel/pengganti)` : ""}
        </span>
      </div>
      {pilih === "documents" ? (
        <DaftarLokal key="documents" testId="customer-360-history-documents" label="dokumen" kosong="Belum ada dokumen." rows={isi.documents}
          columns={[
            { key: "document_type", header: "Dokumen", mobile: "title", unduh: (r) => r.document_type || r.type || "", render: (r) => r.document_type || r.type || r.number || "Dokumen" },
            { key: "number", header: "Nomor", mobile: "subtitle" },
            { key: "created_at", header: "Tanggal", render: (r) => formatDate(r.created_at) },
          ]} />
      ) : (
        <DaftarLokal key="samples" testId="customer-360-history-samples" label="sample" kosong="Belum ada sample." rows={isi.samples}
          columns={[
            { key: "number", header: "Nomor", mobile: "subtitle" },
            { key: "product_name", header: "Barang", mobile: "title", render: (r) => <Barang r={r} /> },
            { key: "length", header: "Panjang", align: "right", render: (r) => `${formatQty(r.length)} ${r.unit || ""}`.trim() },
            { key: "status", header: "Keadaan", unduh: teksSample, render: teksSample },
            { key: "amount", header: "Nilai", align: "right", mobile: "amount", render: (r) => formatCurrency(r.amount) },
          ]} />
      )}
    </div>
  );
}
