/**
 * APBySupplierView (S5, pelatihan keuangan 18 Nov) — Keuangan › Hutang › **Per Pemasok** (view `ap-by-supplier`).
 *
 * Permintaan pemilik (kata asli): "untuk hutang piutang saya ingin tambahkan pengelompokan berdasarkan subject yang
 * dibayar atau membayar … ui interface di finance yang viewnya per orang atau suplier di klik muncul semua hutang atau
 * piutangnya dan bisa aksi bayar juga". Sisi piutang = Piutang › Per Pelanggan (`ARAgingView`); layar ini kembarannya
 * untuk hutang (U-17): kartu angka, bilah, kolom, dan tombol utama di tempat yang sama, dengan kata yang sama.
 *
 * Pola UI §2.A: kartu angka = saringan cepat · bilah daftar (cari · saringan · urutan · jumlah) · tabel baku berhalaman. Satu baris = satu pemasok di satu PT: tagihan terbuka, kelompok umur (sama dengan Hutang ›
 * Tagihan), sisa hutang, jatuh tempo terdekat, potongan belum dipakai. Klik baris / [Rincian] → pop-up rincian
 * (`APSupplierDetail`) dengan aksi Bayar per tagihan/kontrabon (`PaySupplierModal`) dan Bayar terpilih
 * (`PayManyBillsModal`). Sumber: `GET /vendor-bills/payables/by-supplier` (izin `vendor_bill.view`).
 *
 * G5 perbaikan akhir (I-3, E7 "uang muka tanpa PO/tagihan") — pemasok tanpa tagihan terbuka yang punya Uang Muka Pemasok
 * dalam proses / bersisa ikut sebagai baris (hutang 0, "n uang muka dalam proses"); tombol bilah **Beri uang muka**
 * (izin buat UMP jenis hutang mana pun) memilih pemasok mana pun yang boleh dilihat (`GET /suppliers?jenis=semua`) lalu
 * membuka rinciannya — panel Uang Muka di sana: buat, ajukan, bayar yang disetujui, catat pengembalian.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Banknote, HandCoins, Loader2, Plus, RefreshCw, Truck } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { useSinyalMuatUlang } from "../../../hooks/useMuatUlang";
import ErrorNotice from "../../../components/ErrorNotice";
import Button, { IconButton } from "../../../components/Button";
import FilterSelect from "../../../components/FilterSelect";
import DetailModal from "../../../components/DetailModal";
import FormModal from "../../../components/FormModal";
import KNSelect from "../../../components/KNSelect";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../../components/ListPageParts";
import { formatCurrency, formatDate } from "../../../utils/formatters";
import { apiErrorText } from "../../../utils/apiError";
import { useEntityScope } from "../../../context/EntityScopeContext";
import { entityShortById } from "../../../utils/entityLabel";
import { can } from "../../../config/roles";
import { persenLewat } from "../agingBuckets";
import { SupplierCardLink } from "../cards/partyCards";
import { Angka, KakiTotal, useHalaman } from "../tabelUang";
import PaySupplierModal from "../payments/PaySupplierModal";
import { TEKS_PILIH_PT } from "../payments/ReceivePaymentModal";
import APSupplierDetail from "./APSupplierDetail";
import { BIAYA, USAHA, bolehUmp } from "./supplierPrepaymentShared";
import PayManyBillsModal from "./PayManyBillsModal";
import { CSV_PEMASOK, URUTAN, apBucketColumns, filterSupplierRows, potonganOf, saringanUntuk, sumSupplierRows } from "./apPartyApi";

const NADA_UMUR = { "1-30": "perhatian", "31-60": "perhatian", "61-90": "bahaya", ">90": "bahaya" };
const kunci = (r) => `${r.supplier_id}:${r.entity_id}`;
/** "2 tagihan · 1 di kontrabon · 1 uang muka dalam proses" */
const ringkas = (r) => [r.bill_count ? `${r.bill_count} tagihan` : "tanpa tagihan terbuka", r.held_count > 0 && `${r.held_count} di kontrabon`,
  r.ump_proses > 0 && `${r.ump_proses} uang muka dalam proses`].filter(Boolean).join(" · ");

/** U-17 — pintu "Bayar pemasok" di bilah, kembaran "Terima pembayaran" di Piutang: pilih pemasok yang masih punya tagihan,
 * lalu rinciannya terbuka dengan tagihan siap dicentang dan dibayar. */
export function PilihPemasokBayar({ rows, allPt, onClose, onPilih }) {
  const [pilih, setPilih] = useState("");
  const opsi = (rows || []).filter((r) => Number(r.outstanding || 0) > 0.005).map((r) => ({ value: kunci(r),
    label: `${r.supplier_name}${allPt && r.entity_label ? ` · ${r.entity_label}` : ""} · ${formatCurrency(r.outstanding)}` }));
  const dipilih = (rows || []).find((r) => kunci(r) === pilih);
  return (
    <FormModal open onClose={onClose} title="Bayar pemasok" icon={Banknote} size="sm" testId="ap-party-pay-pick"
      submitTestId="ap-party-pay-pick-submit" submitLabel="Lanjut" submitDisabled={!dipilih} onSubmit={() => dipilih && onPilih(dipilih)}>
      <label className="block text-fs-12">
        <span className="mb-1 block font-semibold text-kn-text-2">Pemasok</span>
        <KNSelect data-testid="ap-party-pay-supplier" aria-label="Pemasok" value={pilih} onValueChange={(v) => setPilih(v || "")}
          options={opsi} searchable className="field" placeholder={opsi.length ? "Pilih pemasok" : "Tidak ada hutang yang belum lunas"} />
        <span className="mt-1 block text-kn-text-2">Tagihan pemasok itu terbuka. Pilih yang akan dibayar, satu atau beberapa.</span>
      </label>
    </FormModal>
  );
}

/** G5 perbaikan akhir (I-3) — pilih pemasok (produk atau non-produk yang boleh dilihat) untuk membuka panel Uang Muka. */
export function PilihPemasokUmp({ onClose, onPilih }) {
  const [daftar, setDaftar] = useState(null);
  const [err, setErr] = useState("");
  const [pilih, setPilih] = useState("");
  useEffect(() => {
    let alive = true;
    axios.get(`${API}/suppliers`, { params: { jenis: "semua" } })
      .then((r) => { if (alive) setDaftar(Array.isArray(r.data) ? r.data : (r.data?.items || [])); })
      .catch((e) => { if (alive) { setDaftar([]); setErr(apiErrorText(e, "Daftar pemasok belum bisa dimuat.")); } });
    return () => { alive = false; };
  }, []);
  const aktif = (daftar || []).filter((s) => s.status !== "inactive");
  const opsi = aktif.map((s) => ({ value: s.id, label: `${s.name}${s.vendor_kind === "non_produk" ? " (non-produk)" : ""}` }));
  const dipilih = aktif.find((s) => s.id === pilih);
  return (
    <FormModal open onClose={onClose} title="Beri uang muka" icon={HandCoins} size="sm" testId="ap-party-ump-pick"
      subtitle="Uang muka ke pemasok tanpa PO atau tagihan" submitTestId="ap-party-ump-pick-submit" submitLabel="Lanjut"
      submitDisabled={!dipilih} error={err} onSubmit={() => dipilih && onPilih(dipilih)}>
      <label className="block text-fs-12">
        <span className="mb-1 block font-semibold text-kn-text-2">Pemasok</span>
        <KNSelect data-testid="ap-party-ump-supplier" aria-label="Pemasok" value={pilih} onValueChange={(v) => setPilih(v || "")}
          options={opsi} searchable className="field" placeholder={daftar ? "Pilih pemasok" : "Memuat pemasok…"} />
        <span className="mt-1 block text-kn-text-2">Rincian pemasok terbuka; buat uang muka di bagian Uang muka ke pemasok.</span>
      </label>
    </FormModal>
  );
}

export default function APBySupplierView({ currentUser, selectedEntity }) {
  const { entities } = useEntityScope();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const [saring, setSaring] = useState("semua");
  const [urut, setUrut] = useState("telat");
  const [open, setOpen] = useState(null);          // { supplier_id, entity_id, supplier_name }
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [notice, setNotice] = useState("");
  const [payOne, setPayOne] = useState(null);      // { type, id }
  const [payMany, setPayMany] = useState(null);    // [bill rows]
  const [pilihUmp, setPilihUmp] = useState(false);  // G5 perbaikan akhir (I-3)
  const [pilihBayar, setPilihBayar] = useState(false);   // U-17
  const perms = currentUser?.permissions;
  const bisaBayar = can(perms, "vendor_bill", "pay") || can(perms, "contra_bon", "pay");
  const bisaBeriUmp = bolehUmp(perms, USAHA, "create") || bolehUmp(perms, BIAYA, "create");
  const allPt = !selectedEntity || selectedEntity === "all";
  const ptName = entityShortById(entities, selectedEntity, "PT");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = {};
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
      const r = await axios.get(`${API}/vendor-bills/payables/by-supplier`, { params });
      setData(r.data || null); setError("");
    } catch (e) {
      setError(apiErrorText(e, "Hutang per pemasok belum bisa dimuat."));
    } finally { setLoading(false); }
  }, [selectedEntity]);
  useEffect(() => { load(); }, [load]);

  const loadDetail = useCallback(async (row) => {
    if (!row) return;
    setDetailLoading(true); setDetailError("");
    try {
      const params = row.entity_id && allPt ? { entity_id: row.entity_id } : {};
      const r = await axios.get(`${API}/vendor-bills/payables/by-supplier/${row.supplier_id}`, { params });
      setDetail(r.data || null);
    } catch (e) {
      setDetail(null);
      setDetailError(apiErrorText(e, "Rincian hutang pemasok ini gagal dimuat. Periksa koneksi lalu coba lagi."));
    } finally { setDetailLoading(false); }
  }, [allPt]);

  function buka(row) { setOpen(row); setDetail(null); setNotice(""); loadDetail(row); }
  function tutup() { setOpen(null); setDetail(null); setNotice(""); setDetailError(""); }
  useSinyalMuatUlang(() => { load(); if (open) loadDetail(open); });   // P1-E (K-3)
  function sesudahBayar(msg) { setNotice(msg); }

  const cols = useMemo(() => apBucketColumns(data?.aging_labels), [data]);
  const rows = useMemo(() => filterSupplierRows(data?.rows, { q, saring, urut }), [data, q, saring, urut]);
  const foot = useMemo(() => sumSupplierRows(rows), [rows]);
  const tot = data?.totals || {};
  const disaring = Boolean(q.trim()) || saring !== "semua";
  const h = useHalaman(rows);
  const bersihkan = () => { setQ(""); setSaring("semua"); };

  const kartu = [
    { k: "semua", label: "Belum lunas", value: formatCurrency(tot.outstanding), hint: `${tot.supplier_count || 0} pemasok · ${tot.bill_count || 0} tagihan`, testId: "ap-party-kpi-total" },
    { k: "lewat", label: "Lewat jatuh tempo", value: formatCurrency(tot.overdue), hint: `${persenLewat(tot.overdue, tot.outstanding)}% dari belum lunas`, tone: "var(--kn-danger-text)", testId: "ap-party-kpi-overdue" },
    { k: "belum", label: "Belum jatuh tempo", value: formatCurrency(tot.aging?.not_due), testId: "ap-party-kpi-current" },
    { k: "potongan", label: "Potongan belum dipakai", value: formatCurrency(Number(tot.advance || 0) + Number(tot.debit_notes || 0)), hint: "nota debit + uang muka", testId: "ap-party-kpi-credit" },
  ].map(({ k, ...c }) => ({ ...c, active: saring === k, onClick: () => setSaring(saring === k ? "semua" : k) }));

  return (
    <div data-testid="ap-party-view" className="view-container">
      <PageHeader icon={Truck} title={<span data-testid="ap-party-title">Hutang per Pemasok</span>} testId="ap-party-header"
        help="Semua tagihan pemasok yang belum lunas dikelompokkan per pemasok. Klik baris untuk melihat tagihan, kontrabon, dan potongan pemasok itu, lalu bayar satu tagihan atau beberapa sekaligus. Umur = hari lewat jatuh tempo (sama dengan Hutang › Tagihan)." />
      {data?.combined && (
        <p className="mb-2 text-fs-13 text-kn-warning-text" data-testid="ap-party-entity">
          Semua PT: satu baris per pemasok per PT. Pilih satu PT untuk membayar.</p>
      )}
      <MetricRow testId="ap-party-kpi" items={kartu} />
      <ErrorNotice message={data ? error : ""} onRetry={load} onDismiss={() => setError("")} testId="ap-party-error" />

      <ListToolbar testId="ap-party-toolbar" count={`${rows.length} pemasok`} actions={(<>
        <IconButton icon={loading ? Loader2 : RefreshCw} label="Muat ulang" testId="ap-party-refresh" onClick={load} />
        {bisaBeriUmp && <Button icon={HandCoins} testId="ap-party-ump-new" onClick={() => setPilihUmp(true)}>Beri uang muka</Button>}
        {bisaBayar && <Button jenis="utama" icon={Plus} testId="ap-party-pay-new" disabled={allPt} title={allPt ? TEKS_PILIH_PT : undefined}
          onClick={() => setPilihBayar(true)}>Bayar pemasok</Button>}
      </>)}>
        <SearchInput testId="ap-party-search" placeholder="Cari pemasok atau PT" value={q} onChange={setQ} />
        <FilterSelect testId="ap-party-filter" ariaLabel="Saringan" value={saring} onChange={(v) => setSaring(v || "semua")}
          options={saringanUntuk(data?.aging_batas).map((o) => ({ key: o.value, label: o.label }))} />
        <FilterSelect testId="ap-party-sort" ariaLabel="Urutan" value={urut} onChange={(v) => setUrut(v || "telat")}
          options={URUTAN.map((o) => ({ key: o.value, label: o.label }))} />
      </ListToolbar>

      <ResponsiveTable testId="ap-party-table" rows={h.pageRows} rowKey={kunci} rowTestId={(r) => `ap-party-row-${r.supplier_id}`}
        loading={loading && !data} error={data ? null : error} onRetry={load} what="hutang pemasok" onRowClick={buka}
        activeKey={open ? kunci(open) : undefined} filtered={disaring} onReset={bersihkan} cardFields={3}
        empty={disaring ? "Tidak ada pemasok yang cocok dengan saringan ini." : "Tidak ada hutang pemasok yang belum lunas."}
        columns={[
          { key: "supplier_name", header: "Pemasok", mobile: "title", lebar: 190, render: (r) => (
            <SupplierCardLink id={r.supplier_id} name={r.supplier_name} perms={perms} testId={`ap-party-card-${r.supplier_id}`} />) },
          allPt && { key: "entity_label", header: "PT", priority: 2 },
          { key: "bill_count", header: "Tagihan", mobile: "subtitle", align: "right", priority: 3, render: (r) => (<>
            <span className="sm:hidden">{ringkas(r)}</span><span className="hidden sm:inline" title={ringkas(r)}>{r.bill_count || "–"}</span></>) },
          ...cols.map((b) => ({ key: b.key, header: <span className="inline-block min-w-[42px] max-w-[84px] whitespace-normal leading-tight" data-testid={`ap-party-col-${b.key}`}>{b.label}</span>, align: "right", mobileLabel: b.label,
            priority: b.key === "31-60" || b.key === "61-90" ? 1 : undefined,
            render: (r) => <Angka v={r.aging?.[b.key]} nada={NADA_UMUR[b.key]} /> })),
          { key: "outstanding", header: "Belum lunas (Rp)", mobileLabel: "Belum lunas", align: "right", mobile: "amount",
            render: (r) => <Angka v={r.outstanding} tebal testId={`ap-party-total-${r.supplier_id}`} /> },
          { key: "nearest_due", header: "Jatuh tempo", priority: 1, render: (r) => (r.nearest_due ? (
            <span className={r.max_days_past_due > 0 ? "text-kn-danger-text" : ""} title={r.max_days_past_due > 0 ? `Terlama lewat ${r.max_days_past_due} hari` : undefined}>
              {formatDate(r.nearest_due)}</span>) : null) },
          { key: "potongan", header: "Potongan (Rp)", align: "right", priority: 4, render: (r) => <Angka v={potonganOf(r)} title="Nota debit dan uang muka yang belum dipotong" /> },
        ]}
        actions={(r) => <Button kecil testId={`ap-party-open-${r.supplier_id}`} onClick={() => buka(r)}>{r.bill_count ? "Bayar" : "Buka"}</Button>}
        footer={rows.length > 0 ? (<>
          <KakiTotal testId="ap-party-foot" labelTestId="ap-party-foot-label" label={disaring ? `Total yang tampil (${rows.length} pemasok)` : "Total"} butir={[
            ...cols.map((b) => ({ label: b.label, nilai: foot.aging[b.key] })),
            { label: "Potongan", nilai: foot.potongan }, { label: "Belum lunas", nilai: foot.outstanding, testId: "ap-party-foot-total" }]} />
          <PaginationBar {...h.bar} testId="ap-party-pager" label="pemasok" exportConfig={{ columns: CSV_PEMASOK, ...h.unduh, filename: "hutang-per-pemasok" }} />
        </>) : null} />

      {open && (
        <DetailModal onClose={tutup} label="Rincian hutang pemasok" testId="ap-party-detail-modal" framed tutupTestId="ap-detail-close">
          <APSupplierDetail detail={detail} loading={detailLoading} error={detailError} onRetry={() => loadDetail(open)}
            currentUser={currentUser} allPt={allPt} ptName={allPt ? "" : ptName} notice={notice}
            vendorKind={open?.vendor_kind || ""}
            onPayOne={(t) => setPayOne(t)} onPayMany={(bills) => setPayMany(bills)} />
        </DetailModal>
      )}
      {pilihBayar && (
        <PilihPemasokBayar rows={data?.rows} allPt={allPt} onClose={() => setPilihBayar(false)}
          onPilih={(r) => { setPilihBayar(false); buka(r); }} />
      )}
      {pilihUmp && (
        <PilihPemasokUmp onClose={() => setPilihUmp(false)}
          onPilih={(s) => {
            setPilihUmp(false);
            buka({ supplier_id: s.id, supplier_name: s.name, vendor_kind: s.vendor_kind || "produk",
              entity_id: allPt ? "" : selectedEntity });
          }} />
      )}
      {payOne && (
        <PaySupplierModal target={payOne} onClose={() => setPayOne(null)}
          onPaid={(_, msg) => { setPayOne(null); sesudahBayar(msg || "Pembayaran dicatat."); }} />
      )}
      {payMany && (
        <PayManyBillsModal supplierId={open?.supplier_id} supplierName={detail?.supplier?.name || open?.supplier_name || ""} entityId={payMany[0]?.entity_id || selectedEntity}
          ptName={ptName} bills={payMany} allPt={allPt} onClose={() => setPayMany(null)}
          onDone={(_, msg) => sesudahBayar(msg)} />
      )}
    </div>
  );
}
