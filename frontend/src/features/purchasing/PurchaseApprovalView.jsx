/**
 * PurchaseApprovalView — Persetujuan Pembelian: antrean PO berjenjang, satu baris per PO.
 *  - Tombol Setujui/Tolak hanya menyala bila SERVER menjawab akun ini boleh memutus tingkat berjalan (`useCanDecideMap`) dan
 *    bukan pembuatnya (kontrol dua orang); selain itu alasannya ditulis di baris.
 *  - Klik baris = jendela rincian: alur tingkat, alasan butuh persetujuan, isi PO, riwayat.
 * Endpoint: /purchase-orders/{id}/approve | /reject.
 */
import { useEffect, useState } from "react";
import { Check, X } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { formatCurrency, formatDateShort } from "../../utils/formatters";
import { docDpp, docGrandTotal, docPpn } from "../../utils/taxBreakdown";
import { apiErrorText } from "../../utils/apiError";
import { actorLabel } from "../../utils/actorLabel";
import { MUAT_ULANG_EVENT } from "../../utils/refreshSignal";
import { askReason } from "../../services/confirmService";
import POTimeline from "../admin/po/POTimeline";
import PODeviationBanner from "../admin/po/PODeviationBanner";
import { alasanSetuju, lebihKontrak } from "../admin/po/poUtils";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import ListToolbar from "../../components/ListToolbar";
import OkNotice from "../../components/OkNotice";
import PaginationBar from "../../components/PaginationBar";
import QtyDual from "../../components/QtyDual";      // FASE U — dua satuan
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import StatusBadge from "../../components/StatusBadge";
import { PageHeader } from "../../components/ListPageParts";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import { roleLabel } from "../../config/roles";
import { useCanDecideMap } from "../../hooks/useCanDecide";   // KP-T4
// G2-C1 — rantai & pertanyaan "boleh memutus?" satu tempat dengan panel PO (poDecide.js).
import { getChain, ownBlocked, pendingLevelOf, poDecideParams } from "../admin/po/poDecide";
import POPenolakan, { akibatTolak, pernahDitolak } from "../admin/po/POPenolakan";   // G1-H
import { hariSejak, lamaTunggu, nadaTunggu } from "../approvals/queueActions";

const TABS = [
  { key: "waiting", label: "Menunggu" },
  { key: "approved", label: "Disetujui" },
  { key: "rejected", label: "Ditolak" },
];
const NADA_PO = { waiting: ["warning", "Menunggu"], approved: ["success", "Disetujui"], rejected: ["danger", "Ditolak"], perubahan: ["warning", "Perubahan ditolak"] };
const keadaan = (po) => (po.status === "waiting_approval" ? "waiting" : po.perubahan_ditolak ? "perubahan" : pernahDitolak(po) ? "rejected" : po.approval_status === "approved" ? "approved" : "");
const pengaju = (po) => actorLabel(po.created_by_name || po.created_by);
/** Tingkat yang sedang ditunggu: "Manajer (1 dari 2)". */
function tingkat(po) {
  const chain = getChain(po);
  const n = po.approval_levels_total || chain.length;
  if (po.status !== "waiting_approval") return po.approval_status === "approved" ? `Selesai, ${n} tingkat` : "";
  const p = pendingLevelOf(chain);
  return `${roleLabel(p?.required_role)}${n > 1 ? ` (${p?.level || 1} dari ${n})` : ""}`;
}

function matchTab(po, tab) {
  if (tab === "waiting") return po.status === "waiting_approval";
  if (tab === "approved") return po.approval_status === "approved";
  if (tab === "rejected") return po.status !== "waiting_approval" && pernahDitolak(po);
  return true;
}

export default function PurchaseApprovalView({ currentUser, selectedEntity }) {
  const [pos, setPos] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [tab, setTab] = useState("waiting");
  const [busyId, setBusyId] = useState(null);
  const [bukaId, setBukaId] = useState("");

  // KP-T4 — boleh memutus tingkat berjalan = jawaban server (izin + Aturan Persetujuan untuk jenis, PT, nilai,
  // jenjang); dulu peringkat peran di layar. Pesan penolakannya dipakai sebagai petunjuk (`decide[po.id].message`).
  const decide = useCanDecideMap(pos, poDecideParams);
  function canApproveNow(po) {
    if (po.status !== "waiting_approval" || !pendingLevelOf(getChain(po))) return false;
    if (!decide[po.id]?.allowed) return false;
    // SoD — pembuat tidak boleh menyetujui PO sendiri.
    if (isOwnPo(po)) return false;
    return true;
  }
  // G2-C1 (M7 b, O0-1) — pembuat ≠ penyetuju dinilai server (`kontrol.ditolak`): pemegang izin putus sendiri
  // (bawaan Admin) atau satu-satunya pemegang izin boleh menyetujui PO-nya sendiri. Dulu `role !== "admin"`.
  function isOwnPo(po) {
    return ownBlocked(po, currentUser, decide[po.id]);
  }

  useEffect(() => {
    loadPOs();
    window.addEventListener(MUAT_ULANG_EVENT, loadPOs);
    return () => window.removeEventListener(MUAT_ULANG_EVENT, loadPOs);
  }, [selectedEntity]); // eslint-disable-line react-hooks/exhaustive-deps

  async function loadPOs() {
    setLoading(true);
    try {
      const params = (selectedEntity && selectedEntity !== "all") ? { entity_id: selectedEntity } : {};
      // PP-05 — yang menunggu selalu lengkap (PO lama yang direvisi tidak tersembunyi di belakang PO baru); riwayatnya 300 terbaru.
      const [tunggu, riwayat] = await Promise.all([{ ...params, status: "waiting_approval" }, params].map((p) => axios.get(`${API}/purchase-orders`, { params: p })));
      const isi = (r) => (Array.isArray(r.data) ? r.data : []);
      setPos([...isi(tunggu), ...isi(riwayat).filter((p) => p.status !== "waiting_approval")]);
      setError("");
    } catch (e) {
      setError(apiErrorText(e, "Gagal memuat pesanan pembelian."));
    } finally {
      setLoading(false);
    }
  }

  async function handleApprove(po) {
    setBusyId(po.id);
    try {
      const res = await axios.post(`${API}/purchase-orders/${po.id}/approve`, { expected_version: po.version || 1 });
      const updated = res.data || {};
      if (updated.status === "waiting_approval") {
        const next = pendingLevelOf(getChain(updated));
        setNotice(`PO ${po.po_number}: tingkat disetujui. Lanjut menunggu persetujuan ${roleLabel(next?.required_role)}.`);
      } else if (["completed", "partial"].includes(updated.status)) {
        // S2 (pelatihan 18 Nov) — revisi PO yang barangnya sudah diterima (mis. "Tutup sisa" ke qty diterima): tidak ada
        // tugas Barang Masuk baru; dulu pesannya tetap "Tugas Barang Masuk … otomatis dibuat".
        setNotice(`PO ${po.po_number} disetujui penuh. ${updated.status === "completed"
          ? "Barang sudah diterima seluruhnya — PO Selesai, tidak ada tugas Barang Masuk baru."
          : "Tugas Barang Masuk untuk sisa barang diperbarui."}`);
      } else {
        setNotice(`PO ${po.po_number} disetujui penuh. Tugas Barang Masuk untuk gudang otomatis dibuat.`);
      }
      await loadPOs();
    } catch (e) {
      setError(apiErrorText(e, "PO belum bisa disetujui."));
    } finally {
      setBusyId(null);
    }
  }

  async function handleReject(po) {
    const akibat = akibatTolak(po);
    const reason = await askReason({ title: `Tolak ${akibat.perubahan ? "perubahan " : ""}${po.po_number || "PO"}?`,
      message: [[po.supplier_name, formatCurrency(docGrandTotal(po))].filter(Boolean).join(", "), akibat.teks].filter(Boolean).join(". "),
      confirmLabel: akibat.perubahan ? "Tolak perubahan" : "Tolak PO", danger: true, reasonLabel: "Alasan penolakan", reasonRequired: true,
      reasonPlaceholder: "mis. harga di atas anggaran, pemasok belum disetujui", testId: "po-reject-modal" });
    if (reason === null) return;
    setBusyId(po.id);
    try {
      const r = await axios.post(`${API}/purchase-orders/${po.id}/reject`, { reason, expected_version: po.version || 1 });
      setNotice(r.data?.pesan || `PO ${po.po_number} ditolak.`);
      await loadPOs();
    } catch (e) {
      setError(apiErrorText(e, "PO belum bisa ditolak."));
    } finally {
      setBusyId(null);
    }
  }

  const counts = Object.fromEntries(TABS.map((t) => [t.key, pos.filter((p) => matchTab(p, t.key)).length]));
  const filtered = pos.filter((p) => matchTab(p, tab));
  const d = useDaftarLokal(filtered, ["po_number", "number", "supplier_name", "warehouse_name", "created_by"], { reset: tab });
  const dibuka = pos.find((p) => p.id === bukaId) || null;
  const menunggu = tab === "waiting";

  const kolom = [
    { key: "po_number", header: "Nomor", mobile: "subtitle", render: (po) => <span className="font-semibold text-kn-action">{po.po_number}</span> },
    { key: "supplier_name", header: "Pemasok", mobile: "title", lebar: 200 },
    { key: "warehouse_name", header: "Gudang", mobile: "hidden", lebar: 150 },
    { key: "created_by", header: "Pengaju", priority: 1, lebar: 130, render: pengaju },
    menunggu
      ? { key: "created_at", header: "Menunggu", align: "right", priority: 0,
          render: (po) => { const h = hariSejak(po.created_at); return h === null ? null : <span className={nadaTunggu(h)} title={formatDateShort(po.created_at)} data-testid={`po-approval-lama-${po.id}`}>{lamaTunggu(h)}</span>; } }
      : { key: "putusan", header: tab === "approved" ? "Disetujui oleh" : "Ditolak oleh", priority: 0, lebar: 140, render: (po) => actorLabel(tab === "approved" ? po.approved_by : po.rejected_by) },
    // Keputusan pemilik K-03 — Total = termasuk PPN (sama dengan Meja Saya & PDF PO); DPP ada di rincian.
    { key: "total", header: <span data-testid="po-approval-col-total" title="Termasuk PPN">Total + PPN</span>, mobileLabel: "Total", align: "right", mobile: "amount",
      render: (po) => <span className="font-semibold" data-testid={`po-approval-total-${po.id}`} title={docPpn(po) > 0 ? `DPP ${formatCurrency(docDpp(po))}` : undefined}>{formatCurrency(docGrandTotal(po))}</span> },
    menunggu
      ? { key: "tingkat", header: "Pemutus", priority: 2, lebar: 150, render: (po) => <span data-testid={`po-approval-levelcell-${po.id}`}>{tingkat(po)}</span> }
      : { key: "tingkat", header: "Tingkat", priority: 2, render: tingkat },
  ];
  const alasanKunci = (po) => (isOwnPo(po) ? "PO Anda — disetujui orang lain" : decide[po.id]?.message ? "Belum berwenang" : "Menunggu persetujuan");
  const aksi = (po) => {
    if (po.status !== "waiting_approval") return null;
    if (canApproveNow(po)) {
      return (
        <span className="inline-flex items-center gap-1.5">
          <Button kecil disabled={busyId === po.id} testId={`po-reject-${po.id}`} onClick={() => handleReject(po)}>Tolak</Button>
          <Button kecil sibuk={busyId === po.id} testId={`po-approve-${po.id}`} onClick={() => handleApprove(po)}>Setujui</Button>
        </span>
      );
    }
    return (
      <span data-testid={`po-approve-locked-${po.id}`} className="text-fs-12 text-kn-warning-text"
        title={isOwnPo(po) ? "Pembuat PO tidak boleh menyetujui PO-nya sendiri (kontrol dua orang)" : decide[po.id]?.message || undefined}>{alasanKunci(po)}</span>
    );
  };
  const CSV = [{ key: "po_number", header: "Nomor" }, { key: "supplier_name", header: "Pemasok" }, { key: "warehouse_name", header: "Gudang" },
    { header: "Pengaju", get: pengaju }, { key: "created_at", header: "Diajukan", type: "date" }, { header: "Total termasuk PPN", type: "num", get: docGrandTotal },
    { header: "DPP", type: "num", get: docDpp }, { header: "Tingkat", get: tingkat }, { header: "Status", get: (po) => NADA_PO[keadaan(po)]?.[1] || "" }];

  return (
    <div data-testid="purchase-approval-view" className="view-container">
      <PageHeader title="Persetujuan Pembelian" testId="purchase-approval-title"
        help="Pesanan pembelian yang butuh persetujuan berjenjang. Pembuat PO tidak menyetujui PO-nya sendiri." />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="po-approval-notice" />
      <ErrorNotice message={error} onRetry={loadPOs} onDismiss={() => setError("")} testId="po-approval-error" />

      <ListToolbar testId="po-approval-bar" count={`${d.shown.length} pesanan pembelian`}>
        <SearchInput value={d.q} onChange={d.setQ} placeholder="Cari nomor, pemasok, atau gudang" testId="po-approval-search" />
        <FilterSelect testId="po-approval-status" ariaLabel="Status persetujuan" value={tab} onChange={setTab}
          options={TABS.map((t) => ({ ...t, count: counts[t.key] }))} />
      </ListToolbar>
      <ResponsiveTable testId="po-approval-table" columns={kolom} rows={d.pageRows} what="pesanan pembelian" loading={loading && pos.length === 0}
        rowTestId={(po) => `po-approval-row-${po.id}`} activeKey={bukaId || undefined} onRowClick={(po) => setBukaId(po.id)} cardFields={3}
        actions={menunggu ? aksi : undefined}
        empty={(
          <EmptyState compact testId="po-approval-empty" title={d.q ? "Tidak ada PO yang cocok." : `Tidak ada PO ${TABS.find((t) => t.key === tab)?.label.toLowerCase()}.`}
            text={menunggu && !d.q ? "PO di atas batas nilai otomatis muncul di sini." : ""}
            actionLabel={d.q ? "Hapus pencarian" : undefined} onAction={d.q ? () => d.setQ("") : undefined} />
        )}
        footer={d.shown.length > 0 && (
          <PaginationBar {...d.pager} testId="po-approval-pager" label="PO"
            exportConfig={{ columns: CSV, rows: d.pageRows, fetchAll: async () => d.shown, filename: "persetujuan-pembelian" }} />
        )} />

      <DetailPopup open={!!dibuka} onClose={() => setBukaId("")} testId="po-approval-window" maxWidth="max-w-3xl"
        title={dibuka?.po_number} subtitle={dibuka ? `${dibuka.supplier_name || ""} · ${dibuka.warehouse_name || ""}` : ""}
        badges={dibuka && <StatusBadge status={keadaan(dibuka)} tone={NADA_PO[keadaan(dibuka)]?.[0]} label={NADA_PO[keadaan(dibuka)]?.[1] || "—"} testId={`po-approval-pill-${dibuka.id}`} />}
        footer={dibuka?.status === "waiting_approval" && canApproveNow(dibuka) && (
          <>
            <Button jenis="bahaya" icon={X} disabled={busyId === dibuka.id} testId={`po-reject-detail-${dibuka.id}`} onClick={() => handleReject(dibuka)}>Tolak PO</Button>
            <Button jenis="utama" icon={Check} sibuk={busyId === dibuka.id} testId={`po-approve-detail-${dibuka.id}`} onClick={() => handleApprove(dibuka)}>
              Setujui{(dibuka.approval_levels_total || getChain(dibuka).length) > 1 ? ` tingkat ${pendingLevelOf(getChain(dibuka))?.level || 1}` : ""}
            </Button>
          </>
        )}>
        {error && <ErrorNotice message={error} onDismiss={() => setError("")} testId="po-approval-window-error" />}
        {dibuka && <ApprovalDetail po={dibuka} isCreator={isOwnPo(dibuka)} approveOk={canApproveNow(dibuka)} decideHint={decide[dibuka.id]?.message || ""} />}
      </DetailPopup>
    </div>
  );
}

const KOLOM_ITEM = [
  { key: "product_name", header: "Barang", mobile: "title", lebar: 320, render: (it) => <span title={it.sku}>{it.product_name || it.sku}</span> },
  { key: "quantity", header: "Jumlah", align: "right",
    render: (it) => <QtyDual rolls={it.qty_rolls} measure={it.quantity} unit={it.unit} factor={it.unit_factor} factorTo={it.unit_factor_to} /> },
  { key: "price", header: "Harga", align: "right", render: (it) => (it.price ? formatCurrency(it.price) : null) },
  { key: "subtotal", header: "Subtotal", align: "right", mobile: "amount",
    render: (it) => <span className="font-semibold">{formatCurrency(it.subtotal || (it.quantity || 0) * (it.price || 0))}</span> },
];

/** Isi jendela rincian: angka utama, alur tingkat, alasan butuh persetujuan, isi PO, riwayat. */
function ApprovalDetail({ po, isCreator = false, approveOk, decideHint = "" }) {
  const chain = getChain(po);
  const pending = pendingLevelOf(chain);
  const total = po.approval_levels_total || chain.length;
  const waiting = po.status === "waiting_approval";
  return (
    <div data-testid={`po-approval-detail-${po.id}`} className="grid gap-4">
      <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-4">
        {[["Total termasuk PPN", formatCurrency(docGrandTotal(po))], ["DPP", formatCurrency(docDpp(po))], ["Pengaju", pengaju(po)], ["Diajukan", formatDateShort(po.created_at)]].map(([k, v]) => (
          <div key={k}><dt className="text-fs-12 text-kn-text-2">{k}</dt><dd className="text-fs-13 font-semibold text-kn-text">{v}</dd></div>
        ))}
      </dl>
      {waiting && !approveOk && (
        <p data-testid={`po-approval-blocked-${po.id}`} className="notice-bar warning">
          {isCreator ? <span>Anda pembuat PO ini, jadi persetujuannya oleh orang lain.</span>
            : <span data-testid={`po-decide-hint-${po.id}`}>{decideHint || "Menunggu penyetuju yang tercantum di Aturan Persetujuan."}</span>}
        </p>
      )}
      {!waiting && <POPenolakan po={po} />}
      {po.status !== "rejected" && chain.length > 0 && (
        <section data-testid={`po-approval-chain-${po.id}`}>
          <h4 className="mb-1.5 text-fs-13 font-semibold text-kn-text">Alur persetujuan</h4>
          <ol className="grid gap-1">
            {chain.map((lv) => {
              const kini = waiting && pending && lv.level === pending.level;
              const [tone, teks] = lv.status === "approved" ? ["success", "Disetujui"] : lv.status === "rejected" ? ["danger", "Ditolak"] : kini ? ["warning", "Menunggu"] : ["neutral", "Berikutnya"];
              return (
                <li key={lv.level} data-testid={`po-approval-step-${po.id}-${lv.level}`} className="flex flex-wrap items-center gap-2 text-fs-13">
                  <span className="text-kn-text-2 tabular-nums">{lv.level}.</span><span>{roleLabel(lv.required_role)}</span>
                  <StatusBadge tone={tone} label={teks} />
                  {lv.status === "approved" && <span className="text-kn-text-2">{actorLabel(lv.approved_by)}{lv.approved_at ? `, ${formatDateShort(lv.approved_at)}` : ""}</span>}
                </li>
              );
            })}
          </ol>
        </section>
      )}
      {waiting && alasanSetuju(po) && (
        <p className="text-fs-13 text-kn-text" data-testid={`po-approval-reason-${po.id}`}><b>Kenapa perlu disetujui:</b> {alasanSetuju(po)}{lebihKontrak(po) ? `: ${lebihKontrak(po)}` : ""}.</p>
      )}
      {po.price_deviation?.flagged ? <PODeviationBanner deviation={po.price_deviation} /> : waiting ? (
        // K-03 — ambang persetujuan dihitung dari nilai SEBELUM PPN (server `build_approval_chain(total_amount)`).
        <p className="text-fs-13 text-kn-text-2">
          Nilai sebelum diskon dan PPN {formatCurrency(po.total_amount)} (dasar batas persetujuan) butuh persetujuan {roleLabel(pending?.required_role)}{total > 1 ? `, tingkat ${pending?.level || 1} dari ${total}` : ""}.
        </p>
      ) : null}
      <section>
        <h4 className="mb-1.5 text-fs-13 font-semibold text-kn-text">Isi PO</h4>
        <ResponsiveTable testId={`po-approval-items-${po.id}`} rowTestId={(_, i) => `po-approval-item-${po.id}-${i}`} rowKey={(_, i) => i}
          columns={KOLOM_ITEM} rows={po.items || []} empty="Tidak ada barang." />
      </section>
      <POTimeline po={po} />
    </div>
  );
}
