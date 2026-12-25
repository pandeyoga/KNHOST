/**
 * Special Order Detail View
 * Shows status timeline, custom item details, approval actions
 */
import { useEffect, useState } from "react";
import { can } from "../../config/roles";
import axios, { API } from "../../services/apiClient";
import SpecialOrderChainPanel from "./SpecialOrderChainPanel";
import SpecialOrderCustomerApprovalPanel from "./SpecialOrderCustomerApprovalPanel";
import SpecialOrderPricingPanel from "./SpecialOrderPricingPanel";
import SpecialOrderShippingPanel from "./SpecialOrderShippingPanel";
import SpecialOrderFulfillmentPanel from "./SpecialOrderFulfillmentPanel";
import SpecialOrderItemsPanel from "./SpecialOrderItemsPanel";
import {
  AlertCircle, Check, CheckCircle2, ClipboardList, Loader2,
  ShoppingCart, Tag, X, XCircle
} from "lucide-react";
import StatusBadge from "../../components/StatusBadge";
import { DetailBack } from "../../components/DetailParts";   // satu tombol kembali (gabung dengan layar asal)
import { StatusPill, STATUS_STYLE, fmtDate, docStatus, odPhaseOf } from "./SpecialOrderShared";
import { RingkasLacak, useLacak } from "./LacakPesanan";   // G6-A
import { SpecialOrderInfoPanels } from "./SpecialOrderInfoPanels";
import DocumentActionsBar from "../documents/DocumentActionsBar";
import { askConfirm } from "@/services/confirmService";
import { approveSpecialOrder, rejectSpecialOrder, decisionErrorText } from "../../services/approvalDecisions";
import { formatCurrency } from "../../utils/formatters";
import { useCanDecideMap } from "../../hooks/useCanDecide";   // KP-T4


// KP-T4 — jenjang berjalan pesanan khusus (rantai tersimpan) → pertanyaan "boleh memutus?".
const odDecideParams = (od) => {
  if (od.status !== "pending_approval") return null;
  const cur = (od.approval_chain || []).find((l) => l.status !== "approved");
  return { docKind: "special_order", entityId: od.entity_id, amount: od.total_amount || 0, level: cur?.level || 1 };
};

export default function SpecialOrderDetail({
  order,
  token,
  currentUser,
  onBack,
  onUpdate
}) {
  const lacak = useLacak(order);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [okMsg, setOkMsg] = useState(null);
  const [dataKurang, setDataKurang] = useState(false);   // G1-H — rute makloon atau bahannya belum ada: PR menunggu datanya lengkap
  const refreshFull = async () => {
    try { const r = await axios.get(`${API}/special-orders/${order.id}`); onUpdate && onUpdate(r.data); } catch { /* biarkan tampilan lama */ }
  };
  useEffect(() => { if (order?.id && !order.chain) refreshFull(); }, [order?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // FE-04 — izin efektif per aksi (server tetap memeriksa tingkat persetujuan & scope).
  const perms = currentUser?.permissions;
  // KP-T4 — selain izin, jenjang berjalan harus mencantumkan peran pengguna di Aturan Persetujuan (jawaban server).
  const odDec = useCanDecideMap([order], odDecideParams)[order.id];
  const canApprove = order.status === "pending_approval" && can(perms, "order", "approve") && !!odDec?.allowed;
  const odHint = order.status === "pending_approval" && can(perms, "order", "approve") && odDec && !odDec.allowed
    ? odDec.message : "";
  const canTransition = can(perms, "order", "update");          // POST /status

  // F3 MTO — gating tombol SKU & konversi
  const skuStages = ["confirmed", "in_production", "ready"];
  const structured = (order.request_types || []).length > 0;
  const priceLocked = !!(order.pricing || {}).locked;
  // OD terstruktur (Fase 1+): SKU lahir dari R&D, PR/SO hanya setelah harga final dikunci.
  const canCreateSku = canTransition && skuStages.includes(order.status) && !order.linked_product_id && !structured;
  // UAT 24 Okt (P2.1) — pengadaan = hak pembelian; OD multi-item (jenis uji per item) juga menunggu harga terkunci.
  const canCreatePr = !dataKurang && ["confirmed", "in_production"].includes(order.status) && !order.linked_pr_id
    && (!(structured || (order.items || []).length > 0) || priceLocked) && can(perms, "purchase_requisition", "create");
  const odProductId = order.linked_product_id || (order.pricing || {}).product_id;
  const canConvert = canTransition && !!odProductId && !order.linked_sales_order_id
    && (structured ? ["in_production", "ready"].includes(order.status) && priceLocked : skuStages.includes(order.status));

  async function handleCreateSku() {
    const ok = await askConfirm({
      title: `Buat SKU produk katalog dari ${order.number}?`,
      message: "Spesifikasi pesanan khusus ini disalin menjadi produk katalog sehingga bisa "
        + "dipesan ulang tanpa mengisi spesifikasi dari awal.",
      confirmLabel: "Buat SKU",
      testId: "so-create-sku-confirm",
    });
    if (!ok) return;
    setLoading(true);
    try {
      const res = await axios.post(
        `${API}/special-orders/${order.id}/create-sku`,
        {},
        { headers: { Authorization: `Bearer ${token}` } }
      );
      onUpdate(res.data.special_order); refreshFull();
      setOkMsg(`SKU produk dibuat: ${res.data.product?.sku} — ${res.data.product?.name}`);
      setError(null);
    } catch (e) {
      setError("Gagal membuat SKU: " + (e.response?.data?.detail || e.message));
    } finally {
      setLoading(false);
    }
  }

  async function handleConvertToSo() {
    const ok = await askConfirm({
      title: `Konversi ${order.number} menjadi Pesanan Penjualan?`,
      message: "Pesanan penjualan standar dibuat dari pesanan khusus ini dengan HARGA FINAL TERKUNCI (margin & harga kontrak tercatat), lalu masuk alur "
        + "pemenuhan biasa (reservasi stok → gudang → kirim).",
      confirmLabel: "Konversi ke SO",
      testId: "so-convert-confirm",
    });
    if (!ok) return;
    setLoading(true);
    try {
      const res = await axios.post(
        `${API}/special-orders/${order.id}/convert-to-so`,
        {},
        { headers: { Authorization: `Bearer ${token}` } }
      );
      onUpdate(res.data.special_order); refreshFull();
      setOkMsg(`Berhasil dikonversi ke Pesanan Penjualan ${res.data.sales_order?.number} (status: ${docStatus(res.data.sales_order?.status)}).`);
      setError(null);
    } catch (e) {
      setError("Gagal konversi ke SO: " + (e.response?.data?.detail || e.message));
    } finally {
      setLoading(false);
    }
  }

  // Fase 3 · P3 (D-07) — Setujui/Tolak lewat SATU dialog bersama `services/approvalDecisions.js` (sama dengan HP
  // Persetujuan & Matriks divisi): setuju = catatan opsional, tolak = alasan wajib ≥5 huruf (K-14), pesan hasil
  // berantai (23 Okt — dokumen yang lahir otomatis disebut). Dulu: askConfirm tanpa catatan + pop-up tolak sendiri.
  async function decide(fn, failText) {
    setLoading(true);
    try {
      const res = await fn(order);
      if (res === null) return;            // dialog dibatalkan
      onUpdate(res.data);
      setError(null);
      setOkMsg(res.message);
    } catch (e) {
      setError(`${failText}: ${decisionErrorText(e)}`);
    } finally {
      setLoading(false);
    }
  }
  const handleApprove = () => decide(approveSpecialOrder, "Gagal menyetujui");
  const handleReject = () => decide(rejectSpecialOrder, "Gagal menolak");

  async function handleStatusTransition(newStatus) {
    const ok = await askConfirm({
      title: `Ubah status menjadi "${STATUS_STYLE[newStatus]?.label || newStatus}"?`,
      message: "Perubahan status tercatat pada riwayat pesanan khusus ini.",
      confirmLabel: "Ubah Status",
      testId: "so-status-confirm",
    });
    if (!ok) return;

    setLoading(true);
    try {
      const res = await axios.post(
        `${API}/special-orders/${order.id}/status`,
        { status: newStatus, notes: "" },
        { headers: { Authorization: `Bearer ${token}` } }
      );
      onUpdate(res.data);
    } catch (e) {
      setError("Gagal mengubah status: " + (e.response?.data?.detail || e.message));
    } finally {
      setLoading(false);
    }
  }

  async function handleCreatePR() {
    const ok = await askConfirm({
      title: "Buat Permintaan Pembelian (PR) untuk pesanan khusus ini?",
      message: "PR langsung diajukan supaya bagian pembelian bisa mencari supplier untuk "
        + "bahan yang dibutuhkan.",
      confirmLabel: "Buat & Ajukan PR",
      testId: "so-create-pr-confirm",
    });
    if (!ok) return;
    setLoading(true);
    try {
      const res = await axios.post(
        `${API}/special-orders/${order.id}/create-pr`,
        { submit_now: true },
        { headers: { Authorization: `Bearer ${token}` } }
      );
      onUpdate(res.data.special_order); refreshFull();
      setError(null);
    } catch (e) {
      setError("Gagal membuat PR: " + (e.response?.data?.detail || e.message));
    } finally {
      setLoading(false);
    }
  }

  // Status transition buttons based on current status
  const statusActions = {
    confirmed: { next: "in_production", label: "Mulai Produksi" },
    in_production: { next: "ready", label: "Tandai Siap" },
    ready: { next: "shipped", label: "Kirim ke Pelanggan" },
    shipped: { next: "done", label: "Tandai Selesai" },
  };

  // Cek UI UAT v3 (S13) — OD terstruktur: [Mulai Produksi] baru masuk akal setelah harga dikunci (server juga menolak).
  // 23 Okt — OD terstruktur: Produksi/Siap/Dikirim/Selesai digerakkan OTOMATIS (realisasi pengadaan, semua PO/MKO
  // diterima, Surat Jalan berangkat/terkirim). Tombol manual "Tandai Siap" dulu muncul padahal barang belum datang.
  const action = structured ? null
    : order.status === "confirmed" && (order.items || []).length > 1 && !priceLocked ? null : statusActions[order.status];

  return (
    <div data-testid="special-order-detail-view" className="view-container">
      {/* Back */}
      <DetailBack onBack={onBack} label="Kembali ke daftar pesanan khusus" testId="special-order-back-btn" />

      {/* F3 success notice (lokal) */}
      {okMsg && (
        <div className="notice-bar success" data-testid="special-order-ok-notice">
          <CheckCircle2 size={14} /> {okMsg}
          <button onClick={() => setOkMsg(null)}><X size={12} /></button>
        </div>
      )}

      {/* Error */}
      {error && (
        <div className="notice-bar danger">
          <AlertCircle size={14} /> {error}
          <button onClick={() => setError(null)}><X size={12} /></button>
        </div>
      )}

      {/* Header */}
      <div className="detail-header">
        <div>
          <div className="flex items-center gap-3 flex-wrap">
            <h2 className="detail-title" data-testid="special-order-number">{order.number}</h2>
            <StatusPill status={order.status} phase={odPhaseOf(order)} />
            {order.origin === "redesign" && (
              <StatusBadge tone="neutral" icon="tag" label="Ubah motif" testId="special-order-origin-badge" />
            )}
          </div>
          <p className="detail-subtitle">
            <strong>{order.customer_name}</strong>, dibuat {fmtDate(order.created_at)} oleh {order.created_by_name || order.created_by}
          </p>
        </div>

        {/* Actions */}
        <div className="detail-actions">
          {order.status === "draft" && can(perms, "order", "create") && (
            <button data-testid="submit-special-order-btn" className="primary-button" disabled={loading}
              onClick={async () => { setLoading(true); try { const r = await axios.post(`${API}/special-orders/${order.id}/submit`); onUpdate(r.data); } catch (e) { setError("Gagal mengajukan: " + (e.response?.data?.detail || e.message)); } finally { setLoading(false); } }}>
              <Check size={13} /> Ajukan persetujuan
            </button>
          )}
          {odHint && (
            <span className="text-fs-12 text-kn-text-2" data-testid="od-decide-hint">{odHint}</span>
          )}
          {canApprove && (
            <>
              <button
                data-testid="approve-special-order-btn"
                className="primary-button"
                onClick={handleApprove}
                disabled={loading}
              >
                <Check size={13} /> Setujui
              </button>
              <button
                data-testid="reject-special-order-btn"
                className="danger-button"
                onClick={handleReject}
                disabled={loading}
              >
                <X size={13} /> Tolak
              </button>
            </>
          )}

          {action && canTransition && (
            <button
              data-testid="status-transition-btn"
              className="secondary-button"
              onClick={() => handleStatusTransition(action.next)}
              disabled={loading}
            >
              {loading ? <Loader2 size={13} className="spin" /> : <Check size={13} />}
              {action.label}
            </button>
          )}

          {canCreatePr && (
            <button
              data-testid="special-order-create-pr-btn"
              className="primary-button"
              onClick={handleCreatePR}
              disabled={loading}
              title="Jembatan ke pengadaan (Permintaan Pembelian)"
            >
              {loading ? <Loader2 size={13} className="spin" /> : <ClipboardList size={13} />}
              Buat PR Pengadaan
            </button>
          )}

          {order.linked_pr_number && (order.chain?.prs || []).length <= 1 && (
            <div className="info-chip success" data-testid="special-order-linked-pr">
              <ClipboardList size={13} />
              PR: {order.linked_pr_number}
            </div>
          )}

          {/* F3 MTO — Buat SKU produk katalog dari item custom */}
          {canCreateSku && (
            <button
              data-testid="special-order-create-sku-btn"
              className="primary-button"
              onClick={handleCreateSku}
              disabled={loading}
              title="Materialisasi item custom menjadi SKU produk di katalog"
            >
              {loading ? <Loader2 size={13} className="spin" /> : <Tag size={13} />}
              Buat SKU Produk
            </button>
          )}

          {/* F3 MTO — Konversi ke Sales Order standar */}
          {canConvert && (
            <button
              data-testid="special-order-convert-btn"
              className="primary-button"
              onClick={handleConvertToSo}
              disabled={loading}
              title="Ubah pesanan khusus menjadi Pesanan Penjualan standar"
            >
              {loading ? <Loader2 size={13} className="spin" /> : <ShoppingCart size={13} />}
              Ubah ke Pesanan Penjualan
            </button>
          )}

          {/* F3 MTO — chip SKU tertaut. 23 Okt — OD multi-item: SKU per item ada di Rantai dokumen; chip tunggal
              dulu menyebut satu SKU saja (item terakhir) seolah SKU pesanan. */}
          {order.linked_product_id && (order.items || []).filter((i) => i.status !== "cancelled").length <= 1 && (
            <div className="info-chip success" data-testid="special-order-linked-sku">
              <Tag size={13} />
              SKU: {order.linked_product_sku || order.linked_product_id}
            </div>
          )}

          {/* F3 MTO — chip Sales Order hasil konversi */}
          {order.linked_sales_order_number && (
            <div className="info-chip success" data-testid="special-order-linked-so">
              <ShoppingCart size={13} />
              SO: {order.linked_sales_order_number}
            </div>
          )}

          {order.status === "approved" && (
            <div className="info-chip success">
              <CheckCircle2 size={13} />
              Disetujui oleh {order.approved_by_name || order.approved_by} pada {fmtDate(order.approved_at)}
            </div>
          )}

          {order.status === "cancelled" && (
            <div className="info-chip danger">
              <XCircle size={13} />
              {order.rejected_by ? (
                <>Ditolak: {order.reject_reason}</>
              ) : (
                <>Dibatalkan</>
              )}
            </div>
          )}
        </div>
      </div>

      {/* G6-A — layar lacak: kapan selesai, sedang di siapa, lalu tahap tiap barang di bawahnya.
          PS-20 — di bawahnya: sampai tingkat mana pesanan ini sudah disetujui (Manager → Direksi bila nilainya besar). */}
      {(lacak || (order.approval_chain || []).length > 0) && (
        <section className="section-card mb-3 !p-4">
          <RingkasLacak lacak={lacak} status={order.status} />
          {(order.approval_chain || []).length > 0 && (
            <div className={`flex flex-wrap items-center gap-1.5 ${lacak ? "mt-3" : ""}`} data-testid="special-order-approval-chain">
              <span className="text-fs-12 text-kn-text-2">Persetujuan</span>
              {order.approval_chain.map((lv) => (
                <StatusBadge key={lv.level} testId={`special-order-chain-level-${lv.level}`} tone={lv.status === "approved" ? "success" : "warning"} icon={lv.status === "approved" ? "check" : "clock"}
                  label={`${lv.level}. ${lv.label}${lv.status === "approved" && lv.approved_by ? ` · ${lv.approved_by}` : ""}`} />
              ))}
            </div>
          )}
        </section>
      )}
      {/* Dokumen: pratinjau / unduh PDF / e-sign / kirim WA */}
      <DocumentActionsBar docType="special_order" sourceId={order.id} entityId={order.entity_id}
        number={order.number} label="Pesanan Khusus" esignable currentUser={currentUser}
        onChanged={() => onUpdate && onUpdate(order)}
        className="mb-3 rounded-lg border border-[#EDEEF1] bg-[#FAFBFC] px-2.5 py-2" />

      {/* Main content */}
      <SpecialOrderItemsPanel order={order} lacak={lacak} canEdit={can(perms, "order", "create")}
        onCreated={(o) => { setOkMsg(`Pesanan ubah motif ${o.number} dibuat sebagai draf dari ${order.number}.`); onUpdate && onUpdate(o); }}
        canCancelItem={can(perms, "order", "update")}
        onItemCancelled={(res) => {
          const extra = [...(res.cancelled_docs || []), ...(res.cancelled_samples || [])];
          const so = res.sales_order_line;
          setOkMsg(`Barang dibatalkan.${extra.length ? ` Ikut dibatalkan: ${extra.join(", ")}.` : ""}`
            + (so ? ` Barisnya di pesanan penjualan ikut dibatalkan, totalnya kini ${formatCurrency(so.grand_total_after || 0)}.` : "")
            + (so?.returned_to_rack ? ` ${so.returned_to_rack} roll yang sudah diambil gudang masuk antrean Penempatan Rak.` : "")
            + ((res.left_docs || []).length ? ` Perlu tindak lanjut (sudah berjalan): ${res.left_docs.join(", ")}.` : "")
            + " MD sudah diberi tahu.");
          onUpdate && onUpdate(res.special_order);
        }} />
      {(order.redesigns || []).length > 0 && (
        <div className="mb-3 flex flex-wrap gap-1.5 text-[11px]" data-testid="special-order-redesign-links">
          {(order.redesigns || []).map((r) => (
            <button key={r.id} className="secondary-button !py-1 text-[11px]" data-testid={`special-order-open-redesign-${r.id}`}
              onClick={async () => { try { const x = await axios.get(`${API}/special-orders/${r.id}`); onUpdate && onUpdate(x.data); } catch { /* tetap */ } }}>
              Buka {r.number} (ubah motif)
            </button>
          ))}
        </div>
      )}
      <SpecialOrderChainPanel order={order} canEdit={can(perms, "order", "create")} canRoute={can(perms, "order", "approve")} ringkas={Boolean(lacak)} onChanged={refreshFull} />
      {!["draft", "pending_approval"].includes(order.status) && (
        <div className="mt-3 grid gap-3">
          {/* G6-A — yang belum gilirannya tidak ditampilkan; tahap di atas sudah menyebut sedang menunggu siapa. */}
          {(!lacak || order.chain?.review?.ready || order.customer_decision || (order.customer_decisions || []).length > 0) && <SpecialOrderCustomerApprovalPanel order={order} canEdit={can(perms, "order", "update")} onUpdated={(o) => onUpdate && onUpdate(o)} />}
          {(!lacak || order.customer_decision === "acc" || order.pricing?.locked || order.chain?.pricing?.locked) && <SpecialOrderPricingPanel order={order} currentUser={currentUser} onUpdated={(o) => onUpdate && onUpdate(o)} />}
          {(!lacak || priceLocked || order.status !== "confirmed" || Object.keys(order.fulfillment || {}).length > 0 || !(structured || (order.items || []).length)) && <SpecialOrderFulfillmentPanel order={order} onUpdated={(o) => onUpdate && onUpdate(o)} onKurang={setDataKurang} />}
          <SpecialOrderShippingPanel order={order} currentUser={currentUser} onUpdated={(o) => onUpdate && onUpdate(o)} />
        </div>
      )}
      <div className="mt-3" />
      <SpecialOrderInfoPanels order={order} />
    </div>
  );
}
