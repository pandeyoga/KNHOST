/**
 * ApprovalInbox — "Pusat Persetujuan": semua yang menunggu keputusan di satu tempat.
 *
 * Kiri: daftar jenis + jumlahnya. Kanan: isinya.
 *  · "Diputus di sini" — pesanan (nilai/kredit/harga), PO, harga khusus, retur, opname, izin kredit, pembatalan: jendela
 *    Setujui/Tolak, lalu lanjut sendiri ke dokumen berikutnya.
 *  · "Jenis lain" — setiap antrean lain yang dihitung server (`GET /approvals/backlog`): isinya terbaca di sini
 *    (`ApprovalQueuePanel`), bisa langsung diputus bila server mengirim tombolnya, dan "Buka layarnya" pindah ke layar kerjanya.
 *  · Amandemen diputus hanya di Pusat Amandemen (D-06): isinya terbaca di sini + tautannya.
 *  · Matriks divisi — panel "Persetujuan Saya" (alias `my-approvals` → `{ tab: "matrix" }`), sesuai `canSeeMatrix`.
 *  · preset `{ tab }` (kartu beranda, alias) membuka jenis yang dituju.
 */
import { useEffect, useMemo, useState } from "react";
import { FileEdit } from "lucide-react";
import { formatCurrency } from "../../utils/formatters";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import LinkCard from "../../components/LinkCard";
import ListToolbar from "../../components/ListToolbar";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import { PageHeader } from "../../components/ListPageParts";
import { resolveDeepLinkTarget } from "../../config/navigationConfig";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import useViewPreset from "../../hooks/useViewPreset";
import { notifySuccess } from "../../utils/feedback";
import { actorLabel } from "../../utils/actorLabel";
import { MUAT_ULANG_EVENT } from "../../utils/refreshSignal";
import ApprovalDecisionModal from "./ApprovalDecisionModal";
import ApprovalQueuePanel, { kolomAntrean } from "./ApprovalQueuePanel";
import { Bagian, Kotak } from "../../components/Kotak";
import ApprovalTypeList from "./ApprovalTypeList";
import MyApprovalsPanel from "./MyApprovalsPanel";
import { KIND_META, loadInbox, butuhLabel } from "./approvalInboxData";
import { INBOX_TABS, LISTED_IN_INBOX, canSeeMatrix } from "./inboxTabs";
import { hariSejak, lamaTunggu, nadaTunggu, namaAntrean } from "./queueActions";

// INV-UI-07 — daftar berhalaman wajib bisa diunduh (kolom = yang dilihat di baris).
const INBOX_CSV_COLUMNS = [
  { header: "Jenis", get: (it) => KIND_META[it.kind]?.label || it.kind || "" },
  { key: "title", header: "Dokumen" },
  { key: "subtitle", header: "Keterangan" },
  { key: "meta", header: "Info" },
  { key: "amount", header: "Nilai", type: "num" },
  { header: "Diajukan oleh", get: (it) => actorLabel(it.requester, "") },
  { header: "Butuh peran", get: (it) => butuhLabel(it) },
  { key: "at", header: "Diajukan pada", type: "date" },
];
const LAIN = "antrean:";                       // awalan kunci jenis yang isinya dari antrean server
const CUPLIKAN = 5;

const HARGA_SATUAN = new Set(["so_special_price", "price"]); // nilainya harga per satuan yang diminta, bukan nilai dokumen
const keterangan = (it) => [it.subtitle, it.meta].filter(Boolean).join(" · ");
const kolomInbox = (semua) => [
  { key: "title", header: "Dokumen", mobile: "title", lebar: 180, render: (it) => <span className="font-semibold">{it.title}</span> },
  semua && { key: "kind", header: "Jenis", mobile: "badge", lebar: 130, render: (it) => KIND_META[it.kind]?.label || it.kind },
  { key: "ket", header: "Pihak dan alasan", mobile: "subtitle", lebar: semua ? 240 : 220, render: keterangan },
  { key: "amount", header: "Nilai", align: "right", mobile: "amount",
    render: (it) => (it.amount == null ? null
      : <>{formatCurrency(it.amount)}{HARGA_SATUAN.has(it.kind) && <span className="text-fs-12 text-kn-text-2"> /satuan</span>}
        {it.amountNote && <span className="block text-fs-12 text-kn-text-2">{it.amountNote}</span>}</>) },
  // Pengaju dan pemutus tampil saat satu jenis dipilih dan di jendela putusannya; di "Semua" tempatnya untuk jenis dan alasan.
  !semua && { key: "requester", header: "Pengaju", priority: 1, lebar: 120, render: (it) => actorLabel(it.requester) },
  !semua && { key: "butuh", header: "Pemutus", priority: 2, lebar: 110, render: (it) => butuhLabel(it) },
  { key: "at", header: "Menunggu", align: "right", priority: 0,
    render: (it) => { const h = hariSejak(it.at); return h === null ? null : <span className={nadaTunggu(h)}>{lamaTunggu(h)}</span>; } },
];

export default function ApprovalInbox({ currentUser, onNavigate, onOpenDocument }) {
  const [items, setItems] = useState([]);
  const [amendments, setAmendments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const perms = currentUser?.permissions;
  const showMatrix = canSeeMatrix(currentUser?.role);
  const validTab = (t) => String(t || "").startsWith(LAIN) || (INBOX_TABS.some((x) => x.key === t) && (t !== "matrix" || showMatrix));
  const [tab, setTab] = useState("all");
  // Preset navigasi (alias `my-approvals` → matrix, kartu beranda → jenis) — juga saat layar sudah terbuka.
  useViewPreset("approval-inbox", (p) => { if (validTab(p.tab)) setTab(p.tab); });
  const [semuaLain, setSemuaLain] = useState(false);
  const [reviewItem, setReviewItem] = useState(null);
  // Ringkasan seluruh antrean (`GET /approvals/backlog`) = sumber yang sama dengan angka beranda.
  const [backlog, setBacklog] = useState(null);
  // Kategori yang GAGAL dibaca disebut di layar, bukan "tidak ada yang menunggu".
  const [unavailable, setUnavailable] = useState([]);

  async function load() {
    setLoading(true);
    try {
      const res = await loadInbox(perms);   // PR-T7 — kategori di luar izin tidak dipanggil
      setItems(res.items);
      setAmendments(res.amendments);
      setBacklog(res.backlog);
      setUnavailable(res.unavailable);
      setError("");
    } catch (e) {
      setError(e.response?.data?.detail || "Gagal memuat antrean persetujuan.");
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => {
    load();
    window.addEventListener(MUAT_ULANG_EVENT, load);
    return () => window.removeEventListener(MUAT_ULANG_EVENT, load);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const groupOf = (it) => KIND_META[it.kind]?.group;
  const hitung = (key) => (key === "all" ? items.length : items.filter((i) => groupOf(i) === key).length);
  const antreanLain = (backlog?.items || []).filter((q) => !LISTED_IN_INBOX.includes(q.key) && q.key !== "amendment");
  const elsewhere = (backlog?.all_items || []).filter((q) => !LISTED_IN_INBOX.includes(q.key)).reduce((s, q) => s + (q.count || 0), 0);
  const othersOldest = (backlog?.oldest || []).filter((o) => !LISTED_IN_INBOX.includes(o.key));
  const groups = [
    { title: "Diputus di sini", items: INBOX_TABS.filter((t) => t.key !== "matrix" && t.key !== "amendment")
      .map((t) => ({ key: t.key, label: t.label, count: hitung(t.key), testId: `approval-inbox-tab-${t.key}` })) },
    { title: "Jenis lain", items: [
      showMatrix && { key: "matrix", label: "Matriks divisi", testId: "approval-inbox-tab-matrix" },
      { key: "amendment", label: "Amandemen", count: amendments.length, testId: "approval-inbox-tab-amendment" },
      ...antreanLain.map((q) => ({ key: LAIN + q.key, label: namaAntrean(q.label), title: q.label, count: q.count,
        testId: `approval-inbox-backlog-${q.key}` })),
    ].filter(Boolean) },
  ];
  const antrean = tab === "amendment" ? { key: "amendment", label: "Amandemen", view: "amendments" }
    : tab.startsWith(LAIN) ? ((backlog?.all_items || []).concat(backlog?.items || []).filter((q) => LAIN + q.key === tab).at(-1)
      || { key: tab.slice(LAIN.length), label: "Dokumen" }) : null;
  const listTab = tab !== "matrix" && !antrean;

  const saring = useMemo(() => (listTab ? items.filter((i) => tab === "all" || groupOf(i) === tab) : []), [items, tab, listTab]);
  const d = useDaftarLokal(saring, null, { reset: tab });
  const filtered = d.shown;

  const layar = (view) => (view ? resolveDeepLinkTarget(view, currentUser?.role) : null);
  /** Baris antrean lain: dokumennya sendiri bila server menautkannya, selain itu layar antreannya (dengan saringannya). */
  const bukaLain = (o) => {
    if (o.link?.view && onOpenDocument && layar(o.link.view)) { onOpenDocument(o.link); return; }
    const t = layar(o.view);
    if (t) onNavigate?.(t.navId, t.view, t.tab, o.preset ? { preset: o.preset } : undefined);
  };
  const handleReview = (it) => {
    if ((it.isSO || it.openOrder) && onOpenDocument) {
      onOpenDocument({ nav_id: "orders", view: "orders", focus_type: "sales_order", focus_id: it.orderId });
      return;
    }
    onNavigate?.(it.target, it.targetView, it.targetTab);
  };
  const tinjau = (it) => (it.openOrder ? handleReview(it) : setReviewItem(it));
  /** Layar tujuan `handleReview` boleh dibuka? (pesanan → "orders"; lainnya `targetView`/`target`). */
  const bolehBukaPenuh = (it) => !!layar((it?.isSO || it?.openOrder) && onOpenDocument ? "orders" : (it?.targetView || it?.target));

  return (
    <div data-testid="approval-inbox-view" className="view-container">
      <PageHeader title="Pusat Persetujuan" testId="approval-inbox-title"
        help="Semua yang menunggu keputusan. Pilih jenisnya di kiri: yang bisa diputus di sini langsung punya tombol, selebihnya punya jalan ke layar kerjanya." />
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="approval-inbox-error" />
      {unavailable.length > 0 && (
        <div className="notice-bar warning mb-2" data-testid="approval-inbox-partial">
          <span className="text-fs-13">
            Daftar ini belum lengkap: {unavailable.length} kategori tidak bisa ditampilkan untuk peran Anda ({unavailable.join(", ")}).
            Jumlah di jenis itu karena itu bukan nol sungguhan.
          </span>
        </div>
      )}

      <div className="grid gap-x-5 gap-y-3 lg:grid-cols-[236px_minmax(0,1fr)]">
        <Kotak judul="Jenis persetujuan" tepi kelasIsi="p-2 lg:pb-3" className="self-start" testId="approval-inbox-jenis-kotak">
          {backlog && (
            <p className="mb-2 px-2 pt-1 text-fs-13 text-kn-text-2 lg:mb-3" data-testid="approval-inbox-backlog">
              <b className="text-kn-text tabular-nums" data-testid="approval-inbox-backlog-total">{backlog.total}</b> menunggu keputusan
              {elsewhere > 0 && (
                <span className="block" data-testid="approval-inbox-backlog-elsewhere">{items.length} diputus di sini, {elsewhere} dari jenis lain</span>
              )}
            </p>
          )}
          <ApprovalTypeList groups={groups} value={tab} onChange={setTab} testId="approval-inbox-tabs" />
          <FilterSelect className="!w-full lg:!hidden" testId="approval-inbox-jenis" ariaLabel="Jenis persetujuan" value={tab} onChange={setTab}
            options={groups.flatMap((g) => g.items.map(({ key, label, count }) => ({ key, label, count })))} />
        </Kotak>

        <div className="min-w-0">
          {tab === "matrix" && showMatrix && <MyApprovalsPanel currentUser={currentUser} embedded />}

          {tab === "amendment" && (
            <div className="mb-3" data-testid="approval-inbox-amendments">
              {/* D-06 — keputusan amandemen HANYA di Pusat Amandemen. */}
              <LinkCard testId="approval-inbox-amendments-link" icon={FileEdit}
                what="Keputusan amandemen dokumen" where="Penjualan › Pesanan › Koreksi & Amandemen" view="amendments"
                count={amendments.length} label="Buka Pusat Amandemen"
                summary={amendments.length ? `${amendments.length} usulan menunggu keputusan` : "tidak ada usulan yang menunggu"} />
            </div>
          )}

          {antrean && (
            <ApprovalQueuePanel queue={antrean} perms={perms} target={layar(antrean.view)}
              fallback={othersOldest.filter((o) => o.key === antrean.key)}
              onOpenQueue={() => bukaLain({ view: antrean.view, preset: antrean.preset })}
              onOpenRow={(r) => bukaLain({ view: antrean.view, preset: antrean.preset, link: r.link })}
              onDecided={load} />
          )}

          {listTab && (
            <>
              <ListToolbar testId="approval-inbox-bar" count={`${filtered.length} persetujuan`}>
                <SearchInput value={d.q} onChange={d.setQ} placeholder="Cari nomor, pihak, atau pengaju" testId="approval-inbox-search" />
              </ListToolbar>
              <ResponsiveTable testId="approval-inbox-table" columns={kolomInbox(tab === "all")} rows={d.pageRows} what="persetujuan"
                rowKey={(it) => `${it.kind}-${it.id}`} rowTestId={(it) => `approval-inbox-item-${it.id}`} loading={loading}
                activeKey={reviewItem ? `${reviewItem.kind}-${reviewItem.id}` : undefined} onRowClick={tinjau} cardFields={2} stickyActions
                actions={(it) => (
                  <Button kecil testId={`approval-inbox-review-${it.id}`} onClick={() => tinjau(it)}>{it.openOrder ? "Buka pesanan" : "Putuskan"}</Button>
                )}
                empty={(
                  <EmptyState testId="approval-inbox-empty" compact
                    title={unavailable.length > 0 ? "Tidak ada yang menunggu di kategori yang bisa Anda lihat."
                      : d.q || tab !== "all" ? "Tidak ada persetujuan yang cocok dengan pilihan ini." : "Tidak ada yang menunggu persetujuan."}
                    text={unavailable.length > 0 ? `Tidak bisa ditampilkan untuk peran Anda: ${unavailable.join(", ")}.`
                      : d.q || tab !== "all" ? "" : "Semua keputusan sudah ditindaklanjuti."}
                    actionLabel={d.q || tab !== "all" ? "Tampilkan semua" : undefined}
                    onAction={d.q || tab !== "all" ? () => { d.setQ(""); setTab("all"); } : undefined} />
                )}
                footer={filtered.length > 0 && (
                  <PaginationBar {...d.pager} testId="approval-inbox-pager" label="persetujuan"
                    exportConfig={{ columns: INBOX_CSV_COLUMNS, rows: d.pageRows, fetchAll: async () => filtered, filename: "antrean-persetujuan" }} />
                )} />
            </>
          )}

          {tab === "all" && othersOldest.length > 0 && (
            <Bagian judul="Paling lama menunggu di jenis lain" className="mt-3" testId="approval-inbox-others">
              <ResponsiveTable testId="approval-inbox-others-table" columns={kolomAntrean({ perms, jenis: true })} what="dokumen"
                rows={semuaLain ? othersOldest : othersOldest.slice(0, CUPLIKAN)} rowKey={(o) => `${o.key}-${o.id}`}
                rowTestId={(o) => `approval-inbox-other-${o.id}`} onRowClick={(o) => setTab(o.key === "amendment" ? "amendment" : LAIN + o.key)}
                actions={(o) => (
                  <Button kecil testId={`approval-inbox-other-open-${o.id}`} disabled={!layar(o.link?.view || o.view)}
                    title={layar(o.link?.view || o.view) ? undefined : "Layar ini tidak termasuk menu akun Anda"} onClick={() => bukaLain(o)}>Buka</Button>
                )}
                footer={othersOldest.length > CUPLIKAN && (
                  <div className="pt-2">
                    <Button jenis="teks" testId="approval-inbox-others-see-all" onClick={() => setSemuaLain((v) => !v)}>
                      {semuaLain ? "Ringkas" : `Tampilkan ${othersOldest.length} dokumen`}
                    </Button>
                  </div>
                )} />
            </Bagian>
          )}
        </div>
      </div>

      {reviewItem && (
        <ApprovalDecisionModal item={reviewItem} currentUser={currentUser}
          meta={KIND_META[reviewItem.kind]}
          queuePos={(() => {
            const i = filtered.findIndex((x) => x.kind === reviewItem.kind && x.id === reviewItem.id);
            return i >= 0 ? i + 1 : null;
          })()}
          queueTotal={filtered.length}
          onClose={() => setReviewItem(null)}
          // "Buka layar penuh" disembunyikan bila layar tujuannya tidak boleh dibuka peran ini.
          onOpenFull={bolehBukaPenuh(reviewItem)
            ? () => { const it = reviewItem; setReviewItem(null); handleReview(it); } : undefined}
          onDecided={(msg) => {
            // Keputusan beruntun: dokumen berikutnya dalam pilihan yang sama langsung dibuka.
            const cur = reviewItem;
            const sama = (x) => x.kind === cur.kind && x.id === cur.id;
            const idx = filtered.findIndex(sama);
            const next = filtered.slice(idx + 1).find((x) => !sama(x) && !x.openOrder)
              || filtered.slice(0, Math.max(idx, 0)).find((x) => !sama(x) && !x.openOrder) || null;
            setReviewItem(next);
            notifySuccess(msg, next ? `Lanjut ke ${next.title}, dokumen berikutnya.` : "Tidak ada lagi yang menunggu di pilihan ini.");
            load();
          }} />
      )}
    </div>
  );
}
