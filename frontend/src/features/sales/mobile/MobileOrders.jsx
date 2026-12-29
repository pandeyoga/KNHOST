import MobilePendingQueue from "./MobilePendingQueue";
import PermintaanPerubahan from "../../orders/perubahan/PermintaanPerubahan";   // G6-B — jendela yang sama dengan komputer
import { bolehAjukanPerubahan } from "../../orders/perubahan/perubahanApi";
import AmendmentTrailPanel from "../../finance/amendments/AmendmentTrailPanel";
import MobileOrderJourney from "./MobileOrderJourney";
import MobileArReceipt from "./MobileArReceipt";
import SoApprovalsPanel from "../../orders/SoApprovalsPanel";
import DocumentActionsBar from "../../documents/DocumentActionsBar";
import OrderVersiWarna from "../../orders/OrderVersiWarna";   // VP-3
import OrderLotApproval from "../../orders/OrderLotApproval";   // G1-D — sama dengan detail SO desktop
import PasokanPesanan from "../../orders/PasokanPesanan";   // G5-B — sama dengan detail SO desktop
import { useTempatPesanan } from "../../../components/KotaSelect";
import OrderCreditHold from "../../orders/OrderCreditHold";   // C5 — sebab ditahan dan jalannya, sama dengan komputer
import DispatchPaymentGatePanel from "../../orders/DispatchPaymentGatePanel";   // LB-T8 — Bayar sebelum gudang + Lapor bayar di HP
import VerifyOrderDialog from "../../sales_admin/VerifyOrderDialog";
import TombolPeriksa from "../../orders/TombolPeriksa";
import TombolRoll, { CatatanDilepas } from "../../orders/TombolRoll";   // PP-28 — sama dengan detail SO desktop
import ReleaseToWarehouseDialog from "../../sales_admin/ReleaseToWarehouseDialog";
import FulfillmentDecisionDialog from "../../sales_admin/FulfillmentDecisionDialog";
import { releaseMessage, releaseOrder } from "../../sales_admin/workDeskApi";
import { useEffect, useState } from "react";
import { BarChart3, ChevronDown, FileEdit, ClipboardCheck, CheckCircle2, PackageSearch, Wallet, RotateCcw } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import EmptyState from "../../../components/EmptyState";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import SearchInput from "../../../components/SearchInput";
import { useDaftarLanjut } from "../../../hooks/useKatalog";
import { formatCurrency, formatDateShort, formatQty } from "../../../utils/formatters";
import { StagePill, SubStatusChips } from "../../../components/SoStatusBadges";
import { kabarQcPesanan } from "../../../components/QcStatusBadge";
import { bisaDiretur, hasPartialBackorder, isBackorderSo, isClosedSo, namaKekurangan, visibleSubs } from "../../orders/soStatusView";
import { can } from "../../../config/roles";
import KirimanPesanan, { bisaAturKiriman } from "../../orders/kiriman/KirimanPesanan";   // G4-A — status tiap kiriman
import { TandaKirim, bertandaKirim } from "../../orders/kiriman/PosisiPesanan";
import QcPesanan from "../../orders/qc/QcPesanan";   // GQ-1 — QC yang diminta sales
import { KEADAAN } from "../../../utils/keepPending";
import { isSalesAdminLayout } from "../../mobile/mobileLayout";
import { teksAlamat } from "../../../utils/alamatPelanggan";

// Saringan status dikerjakan server (`GET /sales-orders?status=`), sama dengan daftar di komputer.
const ACTIVE = ["reserved", "waiting_stock", "waiting_approval", "approved", "confirmed", "partially_picked", "picked", "partially_shipped", "shipped", "dispatched"];
const FILTERS = [
  { key: "", label: "Semua" },
  { key: ACTIVE.join(","), label: "Berjalan" },
  { key: "done,delivered", label: "Selesai" },
  { key: "cancelled,expired", label: "Batal" },
];

// Admin Sales: verifikasi & konfirmasi hanya relevan sebelum barang diproses gudang.
const PRE_CONFIRM = ["reserved", "waiting_approval", "approved", "waiting_stock"];

// Cek UI UAT v3 (S11) — sample gratis dulu tampil "Belum bayar · Rp 0" + tombol Catat bayar.
const isFreeSample = (o) => o.sample_billing === "free" || (o.order_type === "sample" && !Number(o.grand_total || 0));

const KOSONG = [];
export default function MobileOrders({ orders = KOSONG, loading, onBrowse, onRefresh, role, user, focusId, onReturn, onDashboard }) {
  const [q, setQ] = useState("");
  const tempatPesanan = useTempatPesanan();   // G1-D — nama kota & tempat ambil
  const [filter, setFilter] = useState("");
  const [fokus, setFokus] = useState(null);
  const [open, setOpen] = useState(focusId || null);
  const [amend, setAmend] = useState(null);
  const [putaranJejak, setPutaranJejak] = useState(0);
  const [verify, setVerify] = useState(null);
  const [fulfill, setFulfill] = useState(null);
  const [pay, setPay] = useState(null);
  const [msg, setMsg] = useState(null);
  // PR-T7 — judul daftar = tata letak Admin Sales (halaman awal peran); tombol verifikasi/lepas/pemenuhan = izin
  // endpoint-nya: `order.confirm` (release, fulfillment-plan; review-release juga `order.verify`, lihat `TombolPeriksa`) +
  // `internal_request.convert` (pilih PT sumber).
  const isAdminLayout = isSalesAdminLayout(role);
  const canConfirm = can(user?.permissions, "order", "confirm");
  const canChooseSource = canConfirm && can(user?.permissions, "internal_request", "convert");
  // Cari dan saringan ke server (dulu hanya 20 pesanan terbaru yang sudah dimuat). `orders` = 20 terbaru dari beranda: tampil
  // selama jawaban pertama belum datang atau saat sinyal putus.
  const daftar = useDaftarLanjut({ jalur: "/sales-orders", pageSize: 20, params: { q: q.trim(), status: filter }, segar: orders });
  const menyaring = Boolean(q.trim() || filter);
  const isi = daftar.items.length || menyaring ? daftar.items : orders;
  const list = fokus && !menyaring ? [fokus, ...isi.filter((o) => o.id !== fokus.id)] : isi;
  const total = Math.max(daftar.total, list.length);
  useEffect(() => {
    if (!focusId) return undefined;
    let hidup = true;
    setOpen(focusId); setFilter(""); setQ("");
    // Pesanan yang dituju bisa lebih lama daripada halaman pertama → diminta per nomornya dan ditaruh paling atas.
    if (!orders.some((o) => o.id === focusId)) {
      axios.get(`${API}/sales-orders/${focusId}`).then((r) => { if (hidup && r?.data?.id === focusId) setFokus(r.data); }).catch(() => {});
    }
    setTimeout(() => document.querySelector(`[data-testid="mobile-order-${focusId}"]`)?.scrollIntoView({ block: "center" }), 250);
    return () => { hidup = false; };
  }, [focusId]); // eslint-disable-line react-hooks/exhaustive-deps
  const flash = (ok, text) => { setMsg({ ok, text }); if (ok) onRefresh?.(); };
  // Trial 22 Okt (E8) — pesanan yang ditahan Admin Sales dilepas ke gudang.
  const [release, setRelease] = useState(null);
  const doRelease = (o) => { setMsg(null); setRelease(o); };

  return (
    <div data-testid="mobile-orders">
      <MobilePendingQueue />
      {msg && <div className={`notice-bar ${msg.ok ? "success" : "danger"} mb-2`} data-testid="mobile-orders-msg">{msg.text}</div>}
      {/* Audit UI 24 Okt — Admin Sales melihat semua SO PT */}
      <ListToolbar testId="mobile-orders-bilah" count={daftar.loading && !list.length ? "" : `${total.toLocaleString("id-ID")} ${isAdminLayout ? "pesanan PT" : "pesanan saya"}`}
        actions={onDashboard && <Button icon={BarChart3} onClick={onDashboard} testId="mobile-orders-dashboard-btn">Dasbor</Button>}>
        <SearchInput testId="mobile-orders-search" value={q} onChange={setQ} placeholder="Cari nomor, pelanggan, atau barang" />
        <FilterSelect testId="mobile-orders-filter" ariaLabel="Status pesanan" value={filter} onChange={setFilter} options={FILTERS} />
      </ListToolbar>
      {menyaring && <ErrorNotice message={daftar.error} onRetry={daftar.muatUlang} testId="mobile-orders-error" />}

      {(loading || daftar.loading) && list.length === 0 ? <EmptyState kind="loading" what="pesanan" testId="mobile-orders-loading" /> : list.length === 0 ? (
        !(menyaring && daftar.error) && <EmptyState testId="mobile-orders-empty" kind={menyaring ? "filtered" : "empty"} what="pesanan" onReset={() => { setQ(""); setFilter(""); }}
          actionLabel="Buat pesanan" onAction={onBrowse} />
      ) : (
        <div className="kn-daftar mt-3">
          {list.map((o) => {
            const nilai = o.grand_total ?? o.total_amount ?? 0;
            const isOpen = open === o.id;
            return (
              <div key={o.id} data-testid={`mobile-order-${o.id}`}>
                <button type="button" aria-expanded={isOpen} className="flex min-h-touch w-full items-start gap-2 py-3 text-left" onClick={() => setOpen(isOpen ? null : o.id)}>
                  <span className="min-w-0 flex-1">
                    <span className="flex items-baseline justify-between gap-3">
                      <b className="min-w-0 truncate text-fs-16">{o.customer_name || "Tanpa pelanggan"}</b>
                      <b className="shrink-0 text-fs-16 tabular-nums">{formatCurrency(nilai)}</b>
                    </span>
                    <span className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-fs-14 text-kn-text-2">
                      <span>{o.number}</span><span>{formatDateShort(o.created_at)}</span>
                      <StagePill order={o} testId={`mobile-order-stage-${o.id}`} />
                    </span>
                    {/* UAT 24 Okt (audit UI tahap 2) — G2-20: SO batal tidak lagi "Dibatalkan" dua kali + "Belum bayar". */}
                    <span className="mt-0.5 flex flex-wrap gap-x-2 text-fs-14 text-kn-text-2" data-testid={`mobile-order-meta-${o.id}`}>
                      {(o.items || []).length} barang
                      {!isClosedSo(o) && <span>{isFreeSample(o) ? "Gratis" : o.payment_status === "paid" ? "Lunas" : o.payment_status === "partial" ? "Bayar sebagian" : "Belum bayar"}</span>}
                      {/* Fase 4 · R1 — "Pending" = status Menunggu stok SAJA; SO di tahap lain yang bersisa kurang stok = "Sebagian Pending". */}
                      {isBackorderSo(o) && <span className="text-kn-warning-text" data-testid={`mobile-order-backorder-chip-${o.id}`}>{KEADAAN.pending}</span>}
                      {hasPartialBackorder(o) && <span className="text-kn-warning-text" data-testid={`mobile-order-partial-stock-chip-${o.id}`}>{namaKekurangan(o)}</span>}
                      {kabarQcPesanan(o) && <span className={kabarQcPesanan(o).kelas} data-testid={`mobile-order-qc-${o.id}`}>{kabarQcPesanan(o).teks}</span>}
                    </span>
                    <SubStatusChips order={o} subs={visibleSubs(o).filter((k) => k !== "sebagian_dikirim" || !bertandaKirim(o.posisi))} testIdPrefix={`mobile-order-sub-${o.id}`} className="mt-0.5" />
                    {bertandaKirim(o.posisi) && <span className="mt-1 block text-fs-14"><TandaKirim posisi={o.posisi} testId={`mobile-order-kirim-${o.id}`} /></span>}
                  </span>
                  <ChevronDown size={18} aria-hidden="true" className={`mt-1 shrink-0 text-kn-text-2 ${isOpen ? "rotate-180" : ""}`} />
                </button>
                {isOpen && (
                  <div data-testid={`mobile-order-detail-${o.id}`} className="pb-4">
                    <div className="mb-3 empty:hidden"><KirimanPesanan order={o} bolehUbah={bisaAturKiriman(user?.permissions, can, o)} onChanged={onRefresh} testId={`mobile-order-kiriman-${o.id}`} /></div>
                    {(o.items || []).map((it, i) => (
                      <div key={i} className="flex items-center justify-between py-1 text-fs-14">
                        {/* G2-33 — qty berformat id-ID + satuan (dulu "× 24.78"). */}
                        <span className="min-w-0 flex-1 truncate text-kn-neutral">{it.product_name || it.name}{it.versi_warna ? `, versi ${it.versi_warna}` : ""} <span className="m-muted">× {formatQty(it.quantity)} {it.unit || ""}</span></span>
                        <span className="tabular-nums font-semibold">{formatCurrency((it.price || it.unit_price || 0) * (it.quantity || 0))}</span>
                      </div>
                    ))}
                    <div className="mt-1.5 flex items-center justify-between border-t border-kn-divider pt-1.5 text-fs-16 font-bold">
                      <span>Total</span>
                      <span className="tabular-nums">{formatCurrency(nilai)}</span>
                    </div>
                    {o.fulfillment_method === "ambil"
                      ? <p className="mt-1.5 text-fs-14 text-kn-text-2" data-testid={`mobile-order-pickup-${o.id}`}>Diambil di {tempatPesanan(o).lokasi || "gudang"}{o.pickup_date ? ` · ${o.pickup_date}` : ""}</p>
                      : o.shipping_address && !((o.rencana_kirim || []).length > 1) && <p className="mt-1.5 text-fs-14 text-kn-text-2">{teksAlamat(o.shipping_address) ? `Kirim ke: ${[o.shipping_address.recipient_name, teksAlamat(o.shipping_address)].filter(Boolean).join(" · ")}` : "Alamat kirim belum diisi"}</p>}
                    {tempatPesanan(o).kota && <p className="text-fs-14 text-kn-text-2" data-testid={`mobile-order-city-${o.id}`}>Lokasi: {tempatPesanan(o).kota}</p>}
                    <div className="mt-2 empty:hidden"><QcPesanan order={o} onChanged={onRefresh} testId={`mobile-order-qc-kartu-${o.id}`} /></div>
                    {o.payment_term_name && <p className="text-fs-14 text-kn-text-2">Termin: {o.payment_term_name}</p>}
                    <div className="mt-2 empty:hidden"><CatatanDilepas order={o} /></div>
                    {(isBackorderSo(o) || hasPartialBackorder(o)) && (
                      <div className="mt-2 rounded-md bg-kn-warning-soft p-2"><PasokanPesanan order={o} testId={`mobile-order-pasokan-${o.id}`} /></div>
                    )}
                    {user && <div className="mt-2"><OrderLotApproval order={o} user={user} onChanged={onRefresh} testPrefix={`mobile-order-lot-${o.id}`} /></div>}
                    {user && <div className="mt-2 empty:hidden"><OrderVersiWarna order={o} user={user} onChanged={onRefresh} testPrefix={`mobile-order-versi-${o.id}`} /></div>}
                    {o.order_type !== "sample" && PRE_CONFIRM.includes(o.status) && !o.release?.requested && (
                      <div className="mt-2 grid empty:hidden">
                        <TombolPeriksa order={o} perms={user?.permissions} testId={`mobile-order-periksa-${o.id}`}>
                          <Button jenis="utama" icon={ClipboardCheck} onClick={() => setVerify(o)} testId={`mobile-order-verify-${o.id}`}>Periksa dan lepas ke gudang</Button>
                        </TombolPeriksa>
                      </div>
                    )}
                    {canConfirm && PRE_CONFIRM.includes(o.status) && (
                      <div className="mt-2 grid grid-cols-2 gap-2 empty:hidden" data-testid={`mobile-order-admin-actions-${o.id}`}>
                        {o.release?.requested && o.release?.hold && (
                          <Button jenis="utama" icon={CheckCircle2} className="col-span-2" onClick={() => doRelease(o)} testId={`mobile-order-release-${o.id}`}>Lepas ke gudang</Button>
                        )}
                        {/* Fase 4 · R1 (keputusan pemilik R5) — helper yang sama dengan layar Pesanan desktop, bukan `has_backorder` mentah. */}
                        {canChooseSource && (isBackorderSo(o) || hasPartialBackorder(o)) && (
                          <Button icon={PackageSearch} className="col-span-2" onClick={() => setFulfill(o)} testId={`mobile-order-fulfill-${o.id}`}>Keputusan pemenuhan</Button>
                        )}
                      </div>
                    )}
                    <div className="mt-2 grid grid-cols-2 gap-2">
                      {bolehAjukanPerubahan(user?.permissions, o) && (o.items || []).length > 0 && (
                        <Button icon={FileEdit} onClick={() => setAmend(o)} testId={`mobile-order-amend-${o.id}`}>Ubah pesanan</Button>
                      )}
                      {o.payment_status !== "paid" && !isFreeSample(o) && !["cancelled", "expired"].includes(o.status) && (
                        <Button icon={Wallet} onClick={() => setPay({ id: o.customer_id, name: o.customer_name, focus_order_id: o.id, order: o })} testId={`mobile-order-pay-${o.id}`}>Catat bayar</Button>
                      )}
                      <TombolRoll order={o} perms={user?.permissions} onDone={onRefresh} />
                      {bisaDiretur(o) && onReturn && (
                        <Button icon={RotateCcw} onClick={() => onReturn(o)} testId={`mobile-order-return-${o.id}`}>Ajukan retur</Button>
                      )}
                    </div>
                    {/* P1-E (S-17) — sales di toko mengirim bukti pesanan langsung dari kartunya: pratinjau, PDF, WhatsApp. */}
                    <DocumentActionsBar docType="sales_order" sourceId={o.id} entityId={o.entity_id} number={o.number} label="Pesanan Penjualan" status={o.status}
                      currentUser={user} hideEsign autoCheckSignature={false} className="mt-2" />
                    {/* Cek UI UAT v3 (2026-10-22) — sama dengan detail SO desktop: status persetujuan (harga khusus /
                        kredit / nilai) + [Ajukan Harga Khusus] per SO + [Minta Persetujuan Kredit]. Dulu HP sales tidak
                        punya jalur ini, sehingga harga khusus yang ditolak tidak bisa diajukan ulang dari HP. */}
                    {user && (
                      <div className="mt-2" data-testid={`mobile-order-approvals-${o.id}`}>
                        <SoApprovalsPanel order={o} user={user} onRefresh={onRefresh} />
                      </div>
                    )}
                    {!["cancelled", "expired"].includes(o.status) && <div className="mt-2 empty:hidden"><OrderCreditHold order={o} user={user} onRefresh={onRefresh} /></div>}
                    {/* LB-T8 — sama dengan detail SO desktop: "Bayar sebelum gudang", Lapor bayar (kamera HP), daftar laporan. */}
                    {!["cancelled", "expired"].includes(o.status) && (
                      <div className="mt-2" data-testid={`mobile-order-gate-${o.id}`}>
                        <DispatchPaymentGatePanel orderId={o.id} currentUser={user} order={o} customerId={o.customer_id}
                          customerName={o.customer_name} testPrefix={`m-gate-${o.id}`} camera onChanged={onRefresh} />
                      </div>
                    )}
                    {bolehAjukanPerubahan(user?.permissions, o) && (
                      <div className="mt-2"><AmendmentTrailPanel key={`${o.id}-${putaranJejak}`} order={o} currentUser={user} onRefresh={onRefresh} /></div>
                    )}
                    <MobileOrderJourney orderId={o.id} versi={[o.updated_at, o.status, o.payment_status].join("|")} />
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
      {daftar.hasMore && <Button className="mt-3 w-full" sibuk={daftar.loading} onClick={daftar.muatLagi} testId="mobile-orders-more">{`Muat lagi (${daftar.items.length.toLocaleString("id-ID")} dari ${daftar.total.toLocaleString("id-ID")})`}</Button>}
      {amend && <PermintaanPerubahan order={amend} onClose={() => setAmend(null)}
        onDone={() => { setPutaranJejak((n) => n + 1); onRefresh?.(); }} />}
      {verify && <VerifyOrderDialog orderId={verify.id} orderNumber={verify.number} customerName={verify.customer_name}
        onClose={() => setVerify(null)} onVerified={(m) => { setVerify(null); flash(true, m); }} />}
      {release && <ReleaseToWarehouseDialog
        order={{ id: release.id, number: release.number, title: release.customer_name, entity_id: release.entity_id, items: release.items }}
        run={() => releaseOrder(release.id)} onClose={() => setRelease(null)}
        onDone={(res) => { const o = release; setRelease(null); flash(true, releaseMessage(res, o.number)); }} />}
      {fulfill && <FulfillmentDecisionDialog orderId={fulfill.id} orderNumber={fulfill.number} customerName={fulfill.customer_name}
        onClose={() => setFulfill(null)} onDecided={(m) => { setFulfill(null); flash(true, m); }} />}
      {pay && <MobileArReceipt customer={pay} order={pay.order} user={user} onClose={() => setPay(null)} onDone={(m) => { setPay(null); flash(true, m || "Kwitansi tersimpan."); }} />}
    </div>
  );
}
