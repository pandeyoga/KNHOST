/**
 * OrderWindow — jendela rincian satu pesanan: dibuka dari baris daftar, di komputer maupun HP (rancangan Des 2026: klik baris =
 * jendela rincian yang sama di semua daftar). Menggantikan panel samping ringkas (`SOCompactPanel`) yang menuntut dua klik.
 * Tab: Rincian & aksi · Perjalanan pesanan. Kepala: salin tautan, bagikan, dan Rencana pemenuhan bila stoknya kurang,
 * Ajukan retur bila barangnya sudah dikirim (form yang sama dengan daftar retur dan HP).
 */
import { useState } from "react";
import { Link2, RotateCcw, Share2, Wand2 } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import PageTabs from "../../components/PageTabs";
import { can } from "../../config/roles";
import { copyDocLink, waShareLink } from "../../utils/docLink";
import { notifySuccess } from "../../utils/feedback";
import FulfillmentDecisionDialog from "../sales_admin/FulfillmentDecisionDialog";
import AjukanRetur from "../sales/retur/AjukanRetur";
import OrderJourneyPanel from "./OrderJourneyPanel";
import { OrderDetailPanel } from "./OrderDetailPanel";
import { bisaDiretur, hasPartialBackorder, isBackorderSo } from "./soStatusView";

export default function OrderWindow({ order, user, onClose, onRefresh, ...aksi }) {
  const [tab, setTab] = useState("detail");
  const [rencana, setRencana] = useState(false);
  const [retur, setRetur] = useState(false);
  const [galat, setGalat] = useState("");
  if (!order) return null;
  const salin = async () => {
    if (await copyDocLink(order.number)) notifySuccess(`Tautan ${order.number} disalin`, "Tempel di WhatsApp atau chat.");
    else setGalat("Tautan tidak bisa disalin di peramban ini. Pakai tombol Bagikan.");
  };
  return (
    <>
      <DetailPopup open onClose={onClose} title={order.number} subtitle={order.customer_name} testId="so-detail-popup" maxWidth="max-w-4xl"
        actions={(
          <>
            {/* Trial 22 Okt (E5) — SATU mekanisme pemenuhan dengan Meja Admin Sales (pilih roll, keputusan tercatat di pesanan). */}
            {(isBackorderSo(order) || hasPartialBackorder(order)) && (
              <Button icon={Wand2} onClick={() => setRencana(true)} testId="so-open-wizard">Rencana pemenuhan</Button>
            )}
            {bisaDiretur(order) && can(user?.permissions, "sales_return", "create") && (
              <Button icon={RotateCcw} onClick={() => setRetur(true)} testId="so-ajukan-retur">Ajukan retur</Button>
            )}
            <IconButton icon={Link2} label="Salin tautan pesanan" onClick={salin} testId="so-detail-copy-link" />
            <a className="icon-button" title="Bagikan lewat WhatsApp" aria-label="Bagikan lewat WhatsApp" data-testid="so-detail-share-wa"
              href={waShareLink(order.number, "Pesanan")} target="_blank" rel="noreferrer"><Share2 size={16} aria-hidden="true" /></a>
          </>
        )}>
        <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="so-detail-error" className="mb-3" />
        <PageTabs testId="order-pane-switch" value={tab} onChange={setTab} ariaLabel="Isi jendela pesanan" className="mb-3"
          tabs={[
            { key: "detail", label: "Rincian & aksi", testId: "order-pane-detail" },
            { key: "journey", label: "Perjalanan pesanan", testId: "order-pane-journey" },
          ]} />
        {tab === "journey"
          ? <OrderJourneyPanel orderId={order.id} orderNumber={order.number} currentUser={user} />
          : <OrderDetailPanel order={order} user={user} onRefresh={onRefresh} onClose={onClose} embedded {...aksi} />}
      </DetailPopup>
      {retur && (
        <AjukanRetur orderAwal={order} onClose={() => setRetur(false)}
          onSaved={({ doc }) => { setRetur(false); notifySuccess(`Retur ${doc.number} diajukan`, "Menunggu persetujuan."); onRefresh?.(); }} />
      )}
      {rencana && (
        <FulfillmentDecisionDialog orderId={order.id} orderNumber={order.number} customerName={order.customer_name}
          onClose={() => setRencana(false)}
          onDecided={(pesan) => { setRencana(false); notifySuccess("Rencana pemenuhan", pesan); onRefresh?.(); }} />
      )}
    </>
  );
}
