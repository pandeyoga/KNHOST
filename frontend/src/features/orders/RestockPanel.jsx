/**
 * RestockPanel (PS-21a) — barang Pending pada satu pesanan + minta restock sekali klik.
 *
 * Masalah yang dijawab (KN_18 §A.3 PS-21): sales tahu barang tidak ready tetapi
 * harus pindah modul & mengetik ulang untuk minta pengadaan, dan status pendingan
 * tidak terlihat. Panel ini menyatukan ketiganya di layar order:
 *   1) daftar PENDINGAN (backorder) + stok yang sudah tersedia,
 *   2) pilih item → 1 klik → **PR** dibuat (jalur PR → PO) + MD dinotifikasi,
 *   3) riwayat permintaan (nomor PR + status) supaya tidak minta dua kali.
 *
 * Props: order, currentUser, onNavigate(view), onChanged()
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { PackagePlus, RefreshCw } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FormModal from "../../components/FormModal";
import { Kotak, Pesan } from "../../components/Kotak";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { statusMeta } from "../../utils/statusVocab";
import { apiErrorText } from "../../utils/apiError";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import DecimalInput from "../../components/DecimalInput";
import { parseDecimal, toDecimalText } from "../../utils/decimalInput";
import { formatCurrency, formatDateTime, formatQty, mulMoney, sumMoney } from "../../utils/formatters";

const BO_LABEL = {
  waiting_stock: "Menunggu barang",
  partial: "Terpenuhi sebagian",
  fulfilled: "Sudah terpenuhi",
};

export default function RestockPanel({ order, currentUser, onNavigate, onChanged }) {
  const orderId = order?.id;
  // FASE E-8 (E8.1) — wewenang dari IZIN, bukan daftar peran. `sales_admin` adalah
  // pemilik keputusan pemenuhan (E8.10b#4) sehingga dia WAJIB punya tombol ini;
  // dengan daftar peran lama dia justru satu-satunya yang tidak punya.
  const perms = currentUser?.permissions || {};
  // Endpoint `repeat-restock` dipagari `order.update` di server — jadi itulah izin
  // yang harus dipakai layar. (Memakai `purchase_requisition.create` di sini akan
  // MENYEMBUNYIKAN tombol dari sales yang justru berhak memakainya.)
  const canRequest = can(perms, "order", "update");
  // Layar PR hanya bisa dibuka oleh yang menu-nya memuatnya; kalau tidak, nomor PR
  // ditampilkan sebagai teks agar tidak mengarahkan ke layar yang gagal dibuka.
  const canOpenPR = can(perms, "purchase_requisition", "view");

  const [state, setState] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [okMsg, setOkMsg] = useState("");
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [reason, setReason] = useState("");
  const [picked, setPicked] = useState({});   // product_id → { on, qty }

  const load = useCallback(async () => {
    if (!orderId) return;
    setLoading(true); setError("");
    try {
      const res = await axios.get(`${API}/sales-orders/${orderId}/restock-state`);
      setState(res.data || null);
    } catch (e) {
      setError(apiErrorText(e, "Barang Pending gagal dimuat."));
    } finally { setLoading(false); }
  }, [orderId]);

  useEffect(() => { load(); }, [load]);

  const candidates = useMemo(
    () => (Array.isArray(state?.candidates) ? state.candidates : []), [state]);
  const pendingan = useMemo(
    () => (Array.isArray(state?.pendingan) ? state.pendingan : []), [state]);
  const riwayat = useMemo(
    () => (Array.isArray(state?.restock_requests) ? state.restock_requests : []), [state]);
  const prMap = useMemo(() => {
    const m = {};
    (state?.purchase_requisitions || []).forEach((p) => { m[p.number] = p.status; });
    return m;
  }, [state]);
  const lockedRows = useMemo(
    () => candidates.filter((c) => Boolean(c.open_pr_number)), [candidates]);
  const allLocked = candidates.length > 0 && lockedRows.length === candidates.length;

  function openModal() {
    const next = {};
    candidates.forEach((c) => {
      if (!c.open_pr_number) {
        next[c.product_id] = {
          on: Number(c.backorder_qty) > 0,
          qty: toDecimalText(c.suggest_qty || c.backorder_qty || c.ordered_qty || 0),
        };
      }
    });
    setPicked(next);
    setReason("");
    setError("");
    setOpen(true);
  }

  const chosen = Object.entries(picked)
    .filter(([, v]) => v?.on && parseDecimal(v.qty) > 0)
    .map(([pid, v]) => ({ product_id: pid, quantity: v.qty }));

  const estimasi = sumMoney(chosen.map((it) => mulMoney(
    candidates.find((x) => x.product_id === it.product_id)?.est_price, parseDecimal(it.quantity))));

  async function submit() {
    setBusy(true); setError(""); setOkMsg("");
    try {
      const res = await axios.post(`${API}/sales-orders/${orderId}/repeat-restock`, {
        items: chosen.map((it) => ({ ...it, note: "" })),
        reason,
      });
      setOkMsg(res.data?.message || "Permintaan restock terkirim.");
      setOpen(false);
      await load();
      if (onChanged) onChanged();
    } catch (e) {
      setError(apiErrorText(e, "Permintaan restock gagal dibuat."));
    } finally { setBusy(false); }
  }

  if (!orderId) return null;

  const labelPr = (st) => statusMeta(st, { domain: "purchase_requisition" }).label;
  const pilih = (c, ubah) => setPicked((p) => ({ ...p, [c.product_id]: { on: false, qty: toDecimalText(c.suggest_qty || 0), ...p[c.product_id], ...ubah } }));
  const KOLOM = [
    { key: "barang", header: "Barang", mobile: "title", wrap: true, render: (c) => (
      <label className="flex items-start gap-2 font-normal">
        <input type="checkbox" data-testid={`restock-check-${c.product_id}`} className="mt-0.5" checked={Boolean(picked[c.product_id]?.on)} disabled={Boolean(c.open_pr_number)}
          title={c.open_pr_number ? `Sudah ada permintaan terbuka ${c.open_pr_number}` : "Pilih untuk diminta"} onChange={(e) => pilih(c, { on: e.target.checked })} />
        <span className="min-w-0">
          <span className="font-semibold">{c.product_name || c.sku}</span>
          <span className="block text-fs-12 text-kn-text-2">{c.sku}{c.est_price ? ` · perkiraan ${formatCurrency(c.est_price)}/${c.unit}` : ""}</span>
          {c.open_pr_number && <span className="block text-fs-12 text-kn-danger-text">Sudah ada {c.open_pr_number} ({labelPr(c.open_pr_status)})</span>}
        </span>
      </label>
    ) },
    { key: "stok", header: "Stok gudang", align: "right", render: (c) => `${formatQty(c.available_qty)} ${c.unit}` },
    { key: "pending", header: "Pending", align: "right", render: (c) => `${formatQty(c.backorder_qty)} ${c.unit}` },
    { key: "beli", header: "Jumlah dibeli", align: "right", mobileWrap: true, lebar: 170, render: (c) => (
      <DecimalInput data-testid={`restock-qty-${c.product_id}`} aria-label={`Jumlah dibeli ${c.product_name || c.sku}`} className="field w-full" suffix={c.unit} min={0}
        disabled={Boolean(c.open_pr_number) || !picked[c.product_id]?.on} value={picked[c.product_id]?.qty || ""} onChange={(v) => pilih(c, { on: true, qty: v })} />
    ) },
  ];

  return (
    <Kotak testId="restock-panel" ikon={PackagePlus} judul="Pending dan restock"
      kanan={<span className="flex items-center gap-1">
        <IconButton icon={RefreshCw} label="Muat ulang barang Pending" kecil testId="restock-refresh" onClick={load} />
        {canRequest && <Button kecil testId="restock-open" onClick={openModal} disabled={loading || candidates.length === 0}>Minta restock</Button>}
      </span>}>
      {!open && <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="restock-error" />}
      <OkNotice message={okMsg} onDismiss={() => setOkMsg("")} testId="restock-success" />
      {loading && <Pesan testId="restock-loading">Memuat barang Pending…</Pesan>}
      {!loading && pendingan.length === 0 && (
        <p data-testid="restock-no-pendingan" className="text-fs-13 text-kn-text-2">
          Tidak ada barang Pending pada pesanan ini. Restock tetap bisa diminta bila pelanggan ingin pesan ulang.
        </p>
      )}
      {pendingan.length > 0 && (
        <ResponsiveTable testId="restock-pendingan" rows={pendingan} rowKey="product_id" rowTestId={(b) => `restock-pendingan-${b.product_id}`} what="barang" columns={[
          { key: "nama", header: "Barang", mobile: "title", lebar: 230, render: (b) => b.product_name || b.sku },
          { key: "minta", header: "Dipesan", align: "right", render: (b) => formatQty(b.requested_qty) },
          { key: "tahan", header: "Ditahan", align: "right", render: (b) => formatQty(b.reserved_qty) },
          { key: "kurang", header: "Pending", align: "right", render: (b) => <span className="text-kn-warning-text">{formatQty(b.backorder_qty)}</span> },
          { key: "stok", header: "Stok gudang", align: "right", render: (b) => formatQty(b.available_qty) },
          { key: "keadaan", header: "Keadaan", mobile: "badge", render: (b) => (Number(b.available_qty) > 0 && Number(b.backorder_qty) > 0
            ? <StatusBadge status="available" label="Stok tersedia" title="Stok sudah ada dan siap dialokasikan" />
            : <StatusBadge status={b.status} tone={b.status === "fulfilled" ? "success" : "warning"} label={BO_LABEL[b.status] || "Menunggu barang"} />) },
        ]} />
      )}

      {riwayat.length > 0 && (
        <div data-testid="restock-history" className="mt-3 border-t border-kn-divider pt-2.5">
          <p className="text-fs-13 font-semibold">Riwayat permintaan pembelian</p>
          <div className="divide-y divide-kn-divider">
            {riwayat.slice().reverse().map((r, i) => (
              <div key={r.pr_id || i} data-testid={`restock-history-${r.pr_number}`} className="py-1.5 text-fs-13">
                <div className="flex flex-wrap items-center gap-2">
                  {canOpenPR ? (
                    <button type="button" className="link-button !px-0" data-testid={`restock-open-pr-${r.pr_number}`}
                      onClick={() => onNavigate && onNavigate({ view: "purchase-requisitions" })}>{r.pr_number}</button>
                  ) : <b data-testid={`restock-pr-${r.pr_number}`}>{r.pr_number}</b>}
                  <StatusBadge domain="purchase_requisition" status={prMap[r.pr_number] || r.status} />
                  <span className="ml-auto text-fs-12 text-kn-text-2">{r.requested_at ? formatDateTime(r.requested_at) : ""}</span>
                </div>
                <p className="text-fs-12 text-kn-text-2">
                  {(r.items || []).map((it) => `${it.product_name} ${formatQty(it.quantity)} ${it.unit}`).join(", ")}
                  {" · perkiraan "}{formatCurrency(r.total_est_amount)}
                  {r.requested_by ? ` · oleh ${r.requested_by}` : ""}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}
      {!canRequest && !loading && (
        <p data-testid="restock-readonly" className="mt-2 text-fs-12 text-kn-text-2">Permintaan restock dibuat pemegang akses mengubah pesanan.</p>
      )}

      <FormModal open={open} onClose={() => setOpen(false)} size="lg" testId="restock-modal" icon={PackagePlus}
        title={`Minta restock untuk ${state?.number || order.number}`}
        subtitle="Menjadi Permintaan Pembelian dan diberitahukan ke MD. Barang yang belum tersedia tetap tercatat sebagai Pending."
        onSubmit={submit} submitLabel="Buat permintaan pembelian" submitTestId="restock-submit" busy={busy} error={error} submitDisabled={chosen.length === 0}>
        <div className="grid gap-3 text-fs-13">
          {lockedRows.length > 0 && (
            <div data-testid="restock-locked-note" className="notice-bar warning !mb-0">
              <span><b>{lockedRows.length} barang terkunci</b> karena sudah punya permintaan pembelian terbuka:{" "}
                {lockedRows.map((c) => `${c.product_name || c.sku} (${c.open_pr_number})`).join(", ")}.
                {" "}Selesaikan atau batalkan permintaan itu dulu supaya tidak dobel.</span>
            </div>
          )}
          {allLocked && (
            <div data-testid="restock-all-locked" className="notice-bar info !mb-0">
              <span>Semua barang pesanan ini sudah diminta. Buka layar <b>Permintaan Pembelian</b> untuk memantau atau membatalkannya.</span>
            </div>
          )}
          <ResponsiveTable testId="restock-barang" terpilih={(c) => Boolean(picked[c.product_id]?.on)} columns={KOLOM} rows={candidates} rowKey="product_id" rowTestId={(c) => `restock-row-${c.product_id}`} what="barang"
            empty={<span data-testid="restock-no-candidate">Tidak ada barang yang bisa diminta dari pesanan ini.</span>} />
          <label className="grid gap-1.5">
            <span className="field-label !mb-0">Catatan untuk MD (boleh kosong)</span>
            <input data-testid="restock-reason" className="field" placeholder="Contoh: pelanggan minta pesan ulang 2 roll"
              value={reason} onChange={(e) => setReason(e.target.value)} />
          </label>
          <p className="text-kn-text-2">{chosen.length} barang dipilih, perkiraan nilai <b className="text-kn-text">{formatCurrency(estimasi)}</b>. Langsung diajukan sesuai aturan persetujuan.</p>
        </div>
      </FormModal>
    </Kotak>
  );
}
