/**
 * ARAgingView (EPIC7-A) — Piutang / Accounts Receivable Aging.
 * Akses admin/manager. Sumber: GET /api/ar/aging (+ /ar/aging/{customer_id}).
 * PK-41 — kolom umur dari `bucket_labels` server (batas `ar.aging_buckets` PT; kolom pertama "Belum jatuh tempo"),
 * umur per surat jalan, dan baris pencocokan "Piutang tercatat · Saldo akun piutang · Selisih" di bawah total.
 *
 * FASE G-3 (permintaan #2 pemilik) — kolom denda **tidak lagi angka mati**:
 *   • estimasi tetap ditampilkan (informasional, dari kebijakan bunga & tenggang);
 *   • di sampingnya muncul **nota denda NYATA** (FASE G-2) yang bisa diklik ke dokumennya
 *     — lengkap status usulan / terbit / dibebaskan / dibayar;
 *   • yang belum pernah dibuatkan nota ditandai jelas, dan bisa **dibuatkan sekarang**
 *     lewat tombol “Buat Nota Denda” (nota lahir sebagai usulan, belum menyentuh buku besar).
 *
 * PK-43 (UX-15) — dari rincian pelanggan orang langsung mencatat pembayaran (form kwitansi baku `ARReceiptModal`, sama
 * dengan Penagihan & Meja Finance); sesudah tersimpan: pemberitahuan sukses dari form, lalu daftar dan rincian dimuat
 * ulang (sisa piutang pelanggan langsung turun).
 */
import { apiErrorText } from "../../utils/apiError";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Loader2, Plus, RefreshCw, Scale } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { useSinyalMuatUlang } from "../../hooks/useMuatUlang";
import Button, { IconButton } from "../../components/Button";
import DetailModal from "../../components/DetailModal";
import DetailPopup from "../../components/DetailPopup";
import FilterSelect from "../../components/FilterSelect";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import useIsMobile from "../../hooks/useIsMobile";
import { formatCurrency, formatDecimal } from "../../utils/formatters";
import ARAgingDetail from "./ARAgingDetail";
// Fase 3 · P4 (D-12 B) — kelompok umur dari util bersama (sama dengan Uang Muka Pelanggan). PK-41 — judul dari server.
import { bucketColumns, persenLewat } from "./agingBuckets";
import { Angka, KakiTotal, useHalaman } from "./tabelUang";
// INV-ROLE-01 — wewenang dibaca dari IZIN, bukan dari daftar nama peran.
import { can } from "../../config/roles";
import ReceivePaymentModal, { TEKS_PILIH_PT } from "./payments/ReceivePaymentModal";   // MN-T3 — satu form terima pembayaran
import { CustomerCardLink } from "./cards/partyCards";   // MN-T3 — nama pelanggan → kartu pelanggan

// PK-41 — nada sel per kolom umur (kunci tetap; judul kolom dari server).
const NADA_UMUR = { b1_30: "perhatian", b31_60: "perhatian", b61_90: "bahaya", b90_plus: "bahaya" };
const KREDIT = { active: ["Sehat", "success"], warning: ["Perhatian", "warning"], blocked: ["Terblokir", "danger"] };
const KARTU = {
  semua: () => true,
  lewat: (c) => (c.overdue || 0) > 0.01,
  belum: (c) => (c.current || 0) > 0.01,
  denda: (c) => (c.penalty_docs || 0) > 0 || (c.denda || 0) > 0.01,
};

const BASE_LABEL = {   // CR-T4 — kata sama dengan form aturan denda (`payments/penaltyRuleUi`)
  installment: "sisa tagihan yang telat",
  outstanding: "seluruh sisa pesanan",
};

export default function ARAgingView({ selectedEntity, currentUser, focusDoc, onClearFocus }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const [kartu, setKartu] = useState("semua");      // kartu angka yang sedang menyaring daftar
  const [umur, setUmur] = useState("");
  const [sales, setSales] = useState("");
  const [cocok, setCocok] = useState(false);        // jendela "Cocokkan buku besar"
  const hp = useIsMobile(640);
  const [selected, setSelected] = useState(null);   // customer_id
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");   // CR-T2 — galat muat rincian dibedakan dari "kosong"
  const [accruing, setAccruing] = useState("");
  const [flash, setFlash] = useState("");
  // M34 (pemilik 16 Nov) — hasil "Buat Nota Denda" tampil di DALAM pop-up rincian (dulu ditulis ke halaman di
  // belakang pop-up sehingga klik terasa "tidak terjadi apa-apa").
  const [accrueMsg, setAccrueMsg] = useState(null);   // { tone: "success"|"info"|"danger", text }
  const [payFor, setPayFor] = useState(null);   // PK-43 — { orderId } form kwitansi yang sedang dibuka
  const [rowPay, setRowPay] = useState(null);   // MN-T3 — { id, name } dari tombol baris; {} = pilih pelanggan di form
  const [paidMsg, setPaidMsg] = useState("");    // PK-43 — pemberitahuan sukses dari form kwitansi (di rincian)

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = {};
      if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
      const res = await axios.get(`${API}/ar/aging`, { params });
      setData(res.data || null);
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat data piutang (AR aging)."));
    } finally {
      setLoading(false);
    }
  }, [selectedEntity]);

  useEffect(() => { load(); }, [load]);

  // Deep-link dari Meja Finance (jatuh tempo): saring ke pelanggan + buka rinciannya.
  useEffect(() => {
    if (focusDoc?.focus_type !== "customer" || !focusDoc.focus_id) return;
    if (focusDoc.number) setQ(focusDoc.number);
    openDetail(focusDoc.focus_id);
    onClearFocus?.();
  }, [focusDoc?.focus_id]); // eslint-disable-line

  const openDetail = useCallback(async (cid, { diam = false } = {}) => {
    setSelected(cid);
    if (!diam) setDetail(null);
    setDetailError("");
    setDetailLoading(!diam);
    try {
      const res = await axios.get(`${API}/ar/aging/${cid}`);
      setDetail(res.data || null);
    } catch {
      setDetail(null);
      setDetailError("Rincian piutang pelanggan ini gagal dimuat. Periksa koneksi lalu coba lagi.");
    } finally {
      setDetailLoading(false);
    }
  }, []);

  // P1-E (K-3) — uang berubah → daftar piutang dan rincian yang terbuka ikut segar.
  useSinyalMuatUlang(() => { load(); if (selected) openDetail(selected, { diam: true }); });

  // FASE G-3 — ubah estimasi denda menjadi NOTA DENDA nyata (usulan, belum berjurnal).
  const accrue = useCallback(async (cid) => {
    setAccruing(cid);
    setFlash("");
    setAccrueMsg(null);
    setSelected(cid);   // rincian (pop-up) selalu terbuka → pesan hasil terlihat di sana
    try {
      const res = await axios.post(`${API}/ar/aging/${cid}/accrue-penalties`);
      const n = res.data?.count || 0;
      setDetail(res.data?.detail || null);
      setAccrueMsg(n > 0
        ? { tone: "success", text: `${n} nota denda siap: ${(res.data.penalties || []).map((p) => p.number).join(", ")}. Nota masih USULAN — belum menyentuh buku besar.` }
        : { tone: "info", text: "Tidak ada denda yang layak dibuatkan nota (masih dalam tenggang, di bawah minimum, atau kebijakan denda dimatikan)." });
      await load();
    } catch (e) {
      setAccrueMsg({ tone: "danger", text: apiErrorText(e, "Gagal membuat nota denda.") });
      if (!detail) openDetail(cid);
    } finally { setAccruing(""); }
  }, [load, detail, openDetail]);

  const totals = data?.totals || {};
  const cols = useMemo(() => bucketColumns(data?.bucket_labels), [data]);
  const dendaRate = data?.config?.denda_rate_pct_per_month || 0;
  const penaltyPolicy = data?.penalty_policy || {};

  const salesOpts = useMemo(() => [...new Set((data?.customers || []).map((c) => c.assigned_sales_name).filter(Boolean))]
    .sort((x, y) => x.localeCompare(y, "id")).map((n) => ({ key: n, label: n })), [data]);
  const rows = useMemo(() => {
    const term = q.trim().toLowerCase();
    return (data?.customers || []).filter((c) => KARTU[kartu](c)
      && (!umur || (c[umur] || 0) > 0.01) && (!sales || c.assigned_sales_name === sales)
      && (!term || `${c.customer_name} ${c.assigned_sales_name}`.toLowerCase().includes(term)));
  }, [data, q, kartu, umur, sales]);
  const h = useHalaman(rows);

  // UAT 24 Okt (audit UI tahap 2) — G1-01: baris TOTAL mengikuti cari/saringan.
  // Tanpa saringan → total server (semua pelanggan); dengan saringan → jumlah baris yang tampil + total semua di sampingnya.
  const filtered = !!q.trim() || kartu !== "semua" || !!umur || !!sales;
  const resetSaringan = () => { setQ(""); setKartu("semua"); setUmur(""); setSales(""); };
  const foot = useMemo(() => {
    if (!filtered) return totals;
    const sum = (k) => rows.reduce((a, c) => a + Number(c[k] || 0), 0);
    return { current: sum("current"), b1_30: sum("b1_30"), b31_60: sum("b31_60"), b61_90: sum("b61_90"),
      b90_plus: sum("b90_plus"), total: sum("outstanding"), penalty_actual: sum("penalty_actual"), denda: sum("denda") };
  }, [filtered, rows, totals]);

  /**
   * INV-ROLE-01 (AUDIT PERAN 2026-08-15) — dulu `["admin","manager"].includes(role)`.
   * Peran `finance` justru pemegang izin `penalty.issue` (E8.1b: "denda perlu
   * diterbitkan" ada di Meja Finance), tetapi daftar nama peran ini menyembunyikan
   * tombolnya — server mengizinkan, layar melarang. Wewenang dibaca dari IZIN.
   */
  const canAccrue = can(currentUser?.permissions || {}, "penalty", "issue");
  // MN-T3 — tombol "Terima pembayaran" per baris pelanggan (= POST /ar-receipts); Semua PT → mati + alasan di atas tabel.
  const canReceive = can(currentUser?.permissions || {}, "ar_receipt", "create");
  const allPt = !selectedEntity || selectedEntity === "all";

  const rec = data?.reconciliation;
  const beda = rec?.difference != null && Math.abs(Number(rec.difference)) >= 0.005;
  const pilih = (k) => () => setKartu((x) => (x === k ? "semua" : k));

  const kolom = [
    { key: "customer_name", header: "Pelanggan", lebar: 190, mobile: "title", render: (c) => (
      <span title={[c.customer_name, c.assigned_sales_name && `sales ${c.assigned_sales_name}`,
        c.oldest_days > 0 && `telat paling lama ${c.oldest_days} hari`].filter(Boolean).join(" · ")}>
        <CustomerCardLink id={c.customer_id} name={c.customer_name} perms={currentUser?.permissions}
          testId={`ar-aging-card-${c.customer_id}`} />
      </span>) },
    hp && { key: "info", header: "Sales", mobile: "subtitle",
      render: (c) => [c.oldest_days > 0 ? `Telat ${c.oldest_days} hari` : "", c.assigned_sales_name].filter(Boolean).join(" · ") },
    { key: "credit_status", header: "Kredit", mobile: "badge", render: (c) => {
      const [label, tone] = KREDIT[c.credit_status] || KREDIT.active;
      return <StatusBadge status={c.credit_status} label={label} tone={tone} testId={`ar-credit-${c.customer_id}`} />;
    } },
    ...cols.map((b, i) => ({ key: b.key, header: <span className="inline-block max-w-[84px] whitespace-normal leading-tight" data-testid={`ar-aging-col-${b.key}`}>{b.label}</span>, align: "right",
      priority: i, render: (c) => <Angka v={c[b.key]} nada={NADA_UMUR[b.key]} /> })),
    { key: "outstanding", header: "Belum lunas (Rp)", mobileLabel: "Belum lunas", align: "right", mobile: "amount", render: (c) => (<>
      <Angka v={c.outstanding} tebal />
      {c.tunai > 0.005 && <span className="block text-fs-12 text-kn-text-2" data-testid={`ar-aging-tunai-${c.customer_id}`}>tunai {formatCurrency(c.tunai)}</span>}
    </>) },
    { key: "denda", header: "Denda", align: "right", priority: 9, render: (c) => <DendaSel c={c} sibuk={accruing === c.customer_id} onBuat={canAccrue ? accrue : undefined} /> },
  ];

  return (
    <div className="[&>.kn-metrics]:mb-3" data-testid="ar-aging-view">
      {/* FASE E-0 (L9 · user story 10) — laporan piutang WAJIB menyebut entitasnya; mode gabungan diberi peringatan. */}
      {data?.is_consolidated && (
        <div data-testid="ar-aging-entity-banner" className="notice-bar warning mb-2 text-fs-13">
          <span><b data-testid="ar-aging-entity-name">Gabungan: {data.entity_name || "—"}</b>. Angka di bawah gabungan beberapa
            badan usaha, bukan piutang satu PT.</span>
        </div>
      )}
      <MetricRow testId="ar-kpi" items={[
        { label: "Belum lunas", value: formatCurrency(totals.total), hint: `${totals.customers || 0} pelanggan · ${totals.orders || 0} pesanan${totals.tunai > 0.005 ? ` · termasuk tunai ${formatCurrency(totals.tunai)}` : ""}`,
          testId: "ar-kpi-total", onClick: () => setKartu("semua"), active: kartu === "semua" },
        { label: "Lewat jatuh tempo", value: formatCurrency(totals.overdue), hint: `${persenLewat(totals.overdue, totals.total)}% dari belum lunas`,
          tone: "var(--kn-danger-text)", testId: "ar-kpi-overdue", onClick: pilih("lewat"), active: kartu === "lewat" },
        { label: "Belum jatuh tempo", value: formatCurrency(totals.current), hint: "termasuk pesanan belum dikirim",
          testId: "ar-kpi-current", onClick: pilih("belum"), active: kartu === "belum" },
        { label: "Nota denda", value: formatCurrency(totals.penalty_actual),
          hint: <span data-testid="ar-kpi-denda">{totals.penalty_docs || 0} nota · taksiran {formatCurrency(totals.denda)} ({formatDecimal(dendaRate)}%/bulan)</span>,
          testId: "ar-kpi-denda-doc", onClick: pilih("denda"), active: kartu === "denda" },
      ]} />

      <ListToolbar testId="ar-aging-toolbar"
        count={<span data-testid="ar-aging-customers">{rows.length} pelanggan{data?.entity_name && !data.is_consolidated ? ` · ${data.entity_name}` : ""}</span>}
        actions={<>
          <Button jenis="teks" icon={Scale} testId="ar-aging-reconcile" onClick={() => setCocok(true)}>
            Cocokkan buku besar{beda ? <b className="ml-1 text-kn-danger-text" data-testid="ar-aging-reconcile-diff">selisih {formatCurrency(rec.difference)}</b> : null}
          </Button>
          <IconButton icon={loading ? Loader2 : RefreshCw} label="Muat ulang" testId="ar-aging-refresh" onClick={load} />
          {canReceive && (
            <Button jenis="utama" icon={Plus} testId="ar-aging-receive" disabled={allPt} title={allPt ? TEKS_PILIH_PT : undefined}
              onClick={() => setRowPay({})}>Terima pembayaran</Button>
          )}
        </>}>
        <SearchInput testId="ar-aging-search" placeholder="Cari pelanggan atau sales" value={q} onChange={setQ} />
        <FilterSelect testId="ar-aging-umur" ariaLabel="Umur piutang" value={umur} onChange={setUmur}
          options={[{ key: "", label: "Semua umur" }, ...cols.map((b) => ({ key: b.key, label: b.label }))]} />
        {salesOpts.length > 1 && <FilterSelect testId="ar-aging-sales" ariaLabel="Sales" value={sales} onChange={setSales}
          options={[{ key: "", label: "Semua sales" }, ...salesOpts]} />}
      </ListToolbar>
      {flash && <div className="notice-bar success mb-2" role="status" data-testid="ar-aging-flash"><span>{flash}</span></div>}
      {canReceive && allPt && <p className="mb-2 text-fs-13 text-kn-text-2" data-testid="ar-aging-receive-scope-note">{TEKS_PILIH_PT}</p>}

      <ResponsiveTable testId="ar-aging-table" rowTestId={(c) => `ar-aging-row-${c.customer_id}`} rowKey="customer_id"
        rows={h.pageRows} columns={kolom} cardFields={2} onRowClick={(c) => openDetail(c.customer_id)} activeKey={selected}
        loading={loading} error={error} onRetry={load} what="piutang" filtered={filtered} onReset={resetSaringan}
        empty={filtered ? "Tidak ada pelanggan yang cocok dengan saringan ini." : "Semua pelanggan sudah lunas."} stickyActions
        actions={canReceive ? (c) => (
          <Button kecil disabled={allPt} testId={`ar-aging-receive-${c.customer_id}`} title="Terima pembayaran"
            aria-label={`Terima pembayaran ${c.customer_name || ""}`.trim()}
            onClick={() => setRowPay({ id: c.customer_id, name: c.customer_name })}>Terima</Button>
        ) : undefined}
        footer={rows.length > 0 ? (<>
          <KakiTotal testId="ar-aging-totals" labelTestId="ar-aging-total-label"
            label={filtered ? `Total yang tampil (${rows.length} pelanggan)` : "Total"} butir={[
              ...cols.map((b) => ({ label: b.label, nilai: foot[b.key] })),
              { label: "Belum lunas", nilai: foot.total, testId: "ar-aging-total" },
              { label: "Nota denda", nilai: foot.penalty_actual, testId: "ar-aging-denda-total" },
              { label: "Taksiran denda", nilai: foot.denda },
              filtered && { label: "Semua pelanggan", nilai: totals.total, testId: "ar-aging-total-all" },
            ]} />
          <PaginationBar {...h.bar} testId="ar-aging-pager" label="pelanggan"
            exportConfig={{ columns: [
              { key: "customer_name", header: "Pelanggan" }, { key: "assigned_sales_name", header: "Sales" },
              { header: "Kredit", get: (c) => (KREDIT[c.credit_status] || KREDIT.active)[0] },
              { header: "Telat terlama (hari)", get: (c) => c.oldest_days || 0, type: "num" },
              ...cols.map((b) => ({ key: b.key, header: b.label, type: "num" })),
              { key: "outstanding", header: "Belum lunas", type: "num" },
              { header: "Di antaranya tunai", get: (c) => c.tunai || 0, type: "num" }, { key: "penalty_actual", header: "Nota denda", type: "num" },
              { key: "denda", header: "Taksiran denda", type: "num" }],
            ...h.unduh, filename: "piutang-pelanggan" }} />
        </>) : null} />
      <p className="mt-2 text-fs-12 text-kn-text-2">Angka dalam rupiah. Umur dihitung per surat jalan: tanggal kirim ditambah termin. Pesanan tunai jatuh tempo pada hari surat jalannya.</p>

      {cocok && (
        <DetailPopup open onClose={() => setCocok(false)} title="Cocokkan buku besar" subtitle={data?.entity_name || ""} testId="ar-aging-reconcile-modal">
          <CocokkanBukuBesar rec={rec} totals={totals} cols={cols} dendaRate={dendaRate} policy={penaltyPolicy} />
        </DetailPopup>
      )}

      {/* FASE P7 — rincian tampil sebagai POP-UP. Dulu dirender sebagai saudara di bawah
          tabel: setelah mengklik baris tidak ada perubahan yang terlihat karena panelnya
          berada di bawah tabel ringkasan + catatan kaki (di luar pandangan). */}
      {selected && (
        <DetailModal onClose={() => { setSelected(null); setDetail(null); setPaidMsg(""); setAccrueMsg(null); }}
          label="Rincian piutang pelanggan" testId="ar-aging-detail-modal" framed tutupTestId="ar-aging-detail-close">
          <ARAgingDetail
            detail={detail}
            customerId={selected}
            loading={detailLoading}
            error={detailError}
            currentUser={currentUser}
            accruing={accruing === selected}
            onAccrue={() => accrue(selected)}
            onRefresh={() => openDetail(selected)}
            accrueNotice={accrueMsg}
            selectedEntity={selectedEntity}
            onPay={(orderId = "") => setPayFor({ orderId })}
            notice={paidMsg}
          />
        </DetailModal>
      )}
      {rowPay && (
        <ReceivePaymentModal customerId={rowPay.id || undefined} customerName={rowPay.name || undefined} onClose={() => setRowPay(null)}
          onDone={(m) => { setRowPay(null); setFlash(m || "Pembayaran dicatat."); load(); }} />
      )}
      {selected && payFor && (
        <ReceivePaymentModal customerId={selected} customerName={detail?.customer_name || ""}
          preselectOrderId={payFor.orderId || undefined} onClose={() => setPayFor(null)}
          onDone={(m) => { setPayFor(null); setPaidMsg(m || "Pembayaran dicatat."); setFlash(m || "Pembayaran dicatat.");
            load(); openDetail(selected); }} />
      )}
    </div>
  );
}

/** Denda satu pelanggan dalam satu baris teks: nota yang sudah ada, atau taksiran yang belum jadi nota. */
function DendaSel({ c, sibuk, onBuat }) {
  if ((c.penalty_docs || 0) > 0) {
    const sisa = (c.denda_undocumented || 0) > 0.01 ? ` · taksiran ${formatCurrency(c.denda_undocumented)} belum jadi nota` : "";
    return <Angka v={c.penalty_actual} tebal testId={`ar-denda-cell-${c.customer_id}`} title={`${c.penalty_docs} nota denda${sisa}`} />;
  }
  if ((c.denda || 0) <= 0.01) return <Angka v={0} testId={`ar-denda-cell-${c.customer_id}`} />;
  if (onBuat) {
    return (
      <span className="inline-block" data-testid={`ar-denda-cell-${c.customer_id}`} onClick={(e) => e.stopPropagation()}>
        <Button kecil testId={`ar-denda-accrue-${c.customer_id}`} sibuk={sibuk} title={`Taksiran denda ${formatCurrency(c.denda)} belum jadi nota`}
          onClick={() => onBuat(c.customer_id)}>Buat nota <Angka v={c.denda} nada="perhatian" /></Button>
      </span>
    );
  }
  return (
    <span className="whitespace-nowrap text-kn-text-2" data-testid={`ar-denda-cell-${c.customer_id}`} title="Taksiran, belum jadi nota denda">
      taksiran <Angka v={c.denda} nada="perhatian" />
    </span>
  );
}

/** Isi jendela "Cocokkan buku besar": sebaran umur, piutang tercatat vs saldo akun, dan asal angka layar ini. */
function CocokkanBukuBesar({ rec, totals, cols, dendaRate, policy }) {
  return (
    <div className="grid gap-4">
      <ReconciliationLine rec={rec} />
      <LedgerExposureStrip totals={totals} />
      <div>
        <h4 className="mb-2 text-fs-13 font-semibold">Sebaran umur piutang</h4>
        <AgingBar totals={totals} cols={cols} />
      </div>
      {/* Keputusan pemilik K-01 (26 Okt) — label sumber: layar operasional = sub-buku; Neraca = buku besar Piutang Usaha. */}
      <div className="grid gap-2 text-fs-13 text-kn-text-2">
        <p data-testid="ar-source-label">
          Angka layar ini dari <b>dokumen penjualan yang belum lunas</b>, sama dengan Beranda dan Posisi Keuangan. Neraca memakai
          saldo akun piutang, yang baru bertambah saat barang dikirim.
        </p>
        <p>
          Umur dihitung per surat jalan: tanggal surat jalan ditambah termin. Bagian pesanan yang belum dikirim belum jatuh tempo.
          Taksiran denda {formatDecimal(dendaRate)}% per bulan dihitung harian dari {BASE_LABEL[policy.base] || "aturan PT"}
          {Number(policy.grace_days || 0) > 0 ? `, tenggang ${policy.grace_days} hari` : ""}; pelanggan atau rencana bayar dengan
          aturan denda sendiri memakai aturannya.
        </p>
      </div>
    </div>
  );
}

function AgingBar({ totals, cols }) {
  const total = totals.total || 0;
  return (
    <div data-testid="ar-aging-bar">
      <div className="flex h-3 w-full overflow-hidden rounded-full bg-kn-neutral-soft">
        {cols.map((b) => {
          const v = totals[b.key] || 0;
          const pct = total > 0 ? (v / total) * 100 : 0;
          if (pct <= 0) return null;
          return <div key={b.key} title={`${b.label}: ${formatCurrency(v)}`} style={{ width: `${pct}%`, background: b.tone }} />;
        })}
      </div>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
        {cols.map((b) => (
          <span key={b.key} className="flex items-center gap-1.5 text-fs-12 text-kn-text-2" data-testid={`ar-bucket-${b.key}`}>
            <span className="h-2.5 w-2.5 rounded-sm" style={{ background: b.tone }} />
            {b.label}: <b className="tabular-nums text-kn-text">{formatCurrency(totals[b.key])}</b>
          </span>
        ))}
      </div>
    </div>
  );
}

// Audit UI 24 Okt (128): definisi dari server memuat kode akun mentah ("saldo 1-1200") —
// layar memakai kalimat sendiri tanpa kode akun.
const AR_DEFS_UI = {
  ar_ledger: "Nilai surat jalan yang sudah dijurnal dikurangi pembayaran — dicocokkan dengan saldo akun piutang.",
  exposure: "Nilai pesanan yang belum dikirim/diakui; belum masuk buku besar piutang.",
};

function LedgerExposureStrip({ totals }) {
  const d = AR_DEFS_UI;
  return (
    <div data-testid="ar-ledger-exposure">
      <div className="grid gap-3 text-fs-13 sm:grid-cols-2">
        <div title={d.ar_ledger}>
          <span className="font-bold text-kn-action">Piutang tercatat (buku besar): </span>
          <span className="tabular-nums font-bold" data-testid="ar-ledger-total">{formatCurrency(totals.ar_ledger || 0)}</span>
          <p className="text-fs-12 text-kn-text-2">{d.ar_ledger}</p>
        </div>
        <div title={d.exposure}>
          <span className="font-bold text-kn-text-2">Pesanan belum dikirim (eksposur): </span>
          <span className="tabular-nums font-bold" data-testid="ar-exposure-total">{formatCurrency(totals.exposure || 0)}</span>
          <p className="text-fs-12 text-kn-text-2">{d.exposure}</p>
        </div>
      </div>
    </div>
  );
}

/** PK-41 — pencocokan piutang tercatat dengan saldo akun piutang (angka utuh, tidak dipatah). */
function ReconciliationLine({ rec }) {
  if (!rec) return null;
  const money = (v, testId) => (
    <b className="whitespace-nowrap tabular-nums text-kn-text" data-testid={testId}>{formatCurrency(v || 0)}</b>
  );
  const beda = rec.difference != null && Math.abs(Number(rec.difference)) >= 0.005;
  return (
    <div className="rounded-md bg-kn-neutral-soft px-3 py-2 text-fs-13 text-kn-text-2"
      data-testid="ar-aging-reconciliation">
      <p className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
        <span>Piutang tercatat</span>{" "}{money(rec.ar_ledger_total, "ar-rec-ledger")}
        {rec.gl_balance != null && (
          <>
            {" "}<span aria-hidden="true">·</span>{" "}<span>Saldo akun piutang</span>{" "}{money(rec.gl_balance, "ar-rec-gl")}
            {" "}<span aria-hidden="true">·</span>{" "}<span>Selisih</span>{" "}
            <b className={`whitespace-nowrap tabular-nums ${beda ? "text-kn-danger-text" : "text-kn-success-text"}`}
              data-testid="ar-rec-diff">{formatCurrency(rec.difference || 0)}</b>
          </>
        )}
      </p>
      {rec.note && <p className="mt-0.5" data-testid="ar-rec-note">{rec.note}</p>}
    </div>
  );
}
