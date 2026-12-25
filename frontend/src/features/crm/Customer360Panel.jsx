import { AskKnButton } from "../../components/AskKnButton";
import KNDatePicker from "@/components/KNDatePicker";
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { useSinyalMuatUlang } from "../../hooks/useMuatUlang";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import FormModal from "../../components/FormModal";
import { Kotak } from "../../components/Kotak";
import OkNotice from "../../components/OkNotice";
import { DetailBack } from "../../components/DetailParts";   // satu tombol kembali (gabung dengan layar asal)
import KNSelect from "../../components/KNSelect";
import { CreditStatusPill, SegmentBadge, paymentMethodLabel, lotPolicyLabel } from "./crmUtils";
import { apiErrorText } from "../../utils/apiError";
import AssignSalesDialog from "../sales_admin/AssignSalesDialog";   // PLB-T7 — satu dialog pindah sales/PT (meja & kartu)
import OwnerHistoryList from "./OwnerHistoryList";
import CustomerFormModal from "./CustomerFormModal";
import AlamatPelanggan from "./alamat/AlamatPelanggan";   // G2-A
import CustomerColorsSection from "./CustomerColorsSection";
import CustomerMergeSection from "./CustomerMergeSection";
import AuditHistoryPanel from "../../components/AuditHistoryPanel";
import { can } from "../../config/roles";
import ScopedRulesSection from "../settings/config/ScopedRulesSection";   // KF-T5
import CustomerCreditTab from "./CustomerCreditTab";   // CR-T1
import CreditOverrideModal from "./CreditOverrideModal";   // CR-T3 — pop-up izin kredit baku
// CR-T5 — kotak Eksposur, tab Tagihan & Rekening Koran, bagian Izin kredit, janji bayar
import CustomerExposureBox from "./CustomerExposureBox";
import { CustomerOverrideSection } from "./CustomerBillingTab";
import { PromiseFields, promiseError } from "./promiseUi";
// MN-T3 — kartu pelanggan: kepala empat angka, enam bagian per `sections_allowed`, satu form terima pembayaran.
import { CustomerCardHead } from "./CustomerCardSections";
import BagianRincian from "./rincian/BagianRincian";   // G5-C — bagian rincian, sama dengan HP
import RingkasanBelanja from "./rincian/RingkasanBelanja";
import { useAppNav } from "../../context/AppNavContext";
import ReceivePaymentModal, { TEKS_PILIH_PT } from "../finance/payments/ReceivePaymentModal";
import LaporBayarDialog from "../orders/payReport/LaporBayarDialog";   // G5-A T7 — Lapor titipan (E6 + B3)
import { useEntityScope } from "../../context/EntityScopeContext";
import DormancyBadge from "./dormancy/DormancyBadge";
import VerificationCardSlot from "./verification/VerificationCardSlot";   // PLB-T10
import { entityShortById } from "../../utils/entityLabel";
import CustomerReturnFindings from "./CustomerReturnFindings";
import { formatDecimal } from "../../utils/formatters";   // RQC-T12 — temuan QC retur

/**
 * Kartu pelanggan (dulu "Detail pelanggan 360") — MN-T3.
 *  · `variant="card"`: dibuka dari baris mana pun lewat `openCustomerCard(id)` (pop-up rincian `PartyCardHost`).
 *  · `variant="page"` (bawaan): daftar pelanggan CRM & meja Kredit & Plafon — komponen sama, ditambah kolom kiri
 *    (Eksposur, aturan khusus, profil) dan dua bagian pengelolaan yang sudah ada: "Kredit" (CR-T1) dan
 *    "Riwayat Perubahan" (audit).
 * Kepala: nama, PT, empat angka (bagian `ringkasan`), tombol "Terima pembayaran" (`ar_receipt.create`; Semua PT → mati
 * + alasan tertulis di bilah sendiri). Bagian di luar `sections_allowed` tidak ditampilkan dan tidak dimuat.
 * G5-A T7 (keputusan pemilik E6) — tombol "Terima titipan" di samping "Terima pembayaran" (`ar_receipt.create`, atau
 * `payment_report.create` saja → langsung Lapor titipan); Semua PT → mati dengan `TEKS_PILIH_PT`. Kartu angka "Posisi
 * bersih" membuka bagian Rekening Koran (tampilan Gabungan).
 */
export default function Customer360Panel({ customerId, currentUser, salesUsers, selectedEntity, onBack, onChanged, onError,
  variant = "page" }) {
  const isCard = variant === "card";
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadErr, setLoadErr] = useState("");
  const [minta, setMinta] = useState(null);   // bagian yang diminta dibuka dari ringkasan
  const nav = useAppNav();
  const [showEdit, setShowEdit] = useState(false);
  const [modal, setModal] = useState(null); // 'reassign' | 'override' | 'followup' | 'receive'
  const [notice, setNotice] = useState("");
  const { entities } = useEntityScope();
  const perms = currentUser?.permissions;

  const canReassign = can(perms, "sales_force", "assign");   // PR-T7 (#13) — = POST /customers/{id}/reassign
  const canAudit = can(perms, "audit", "view");
  const canCredit = can(perms, "credit_profile", "view");   // CR-T1 — bagian Kredit (halaman CRM)
  const canAskCredit = can(perms, "credit_override", "create");   // CR-T3 — = POST …/credit-override
  const canReceive = can(perms, "ar_receipt", "create");   // MN-T3 — = POST /ar-receipts
  const canLapor = can(perms, "payment_report", "create");   // G5-A T7 — = POST /customers/{id}/payment-reports
  const canPutus = can(perms, "payment_report", "decide");   // G5-A T7 — transfer titipan langsung jadi kwitansi
  const allPt = !selectedEntity || selectedEntity === "all";

  useEffect(() => { load(); }, [customerId]); // eslint-disable-line
  useSinyalMuatUlang(() => load());   // P1-E (K-3) — uang berubah → kartu ikut segar

  async function load() {
    setLoading(true);
    try {
      const r = await axios.get(`${API}/customers/${customerId}/360`);
      setData(r.data); setLoadErr("");
    } catch (e) {
      const msg = apiErrorText(e, "Kartu pelanggan belum bisa dimuat.");
      if (isCard) setLoadErr(msg);
      else { onError?.(msg); onBack?.(); }
    } finally { setLoading(false); }
  }

  if (loading && !data) return <EmptyState kind="loading" what="kartu pelanggan" testId="customer-360-loading" />;
  if (loadErr) return <EmptyState kind="error" what="kartu pelanggan" text={loadErr} onRetry={load} testId="customer-360-error" />;
  if (!data) return null;

  const credit = data.credit || null;
  const allowed = new Set(data.sections_allowed || []);
  const ptLabel = entityShortById(entities, data.entity_id, "");
  const headEntity = allPt ? (ptLabel || "PT pelanggan") : entityShortById(entities, selectedEntity, "");
  const done = (msg) => { setModal(null); setNotice(msg || ""); onChanged?.(msg); load(); };

  const receiveBtn = canReceive && <Button jenis="utama" testId="customer-360-receive" disabled={allPt} onClick={() => setModal("receive")}>Terima pembayaran</Button>;
  const titipanBtn = (canReceive || canLapor) && (
    <Button testId="customer-360-receive-deposit" disabled={allPt} onClick={() => setModal(canReceive ? "titipan" : "lapor_titipan")}>Terima titipan</Button>
  );

  // G5-C (S15) — ringkasan belanja dan bagian-bagiannya satu komponen dengan HP (`crm/rincian/`).
  const bukaBagian = (key) => setMinta((m) => ({ key, n: (m?.n || 0) + 1 }));
  const pesanLagi = can(perms, "order", "create") && nav.pesanLagi ? (barang) => nav.pesanLagi(data, barang) : undefined;
  const belanja = <RingkasanBelanja customerId={data.id} selectedEntity={selectedEntity} onPesanLagi={pesanLagi}
    onLihatBarang={allowed.has("barang") ? () => bukaBagian("barang") : undefined} />;
  const body = (
    <BagianRincian customer={data} currentUser={currentUser} selectedEntity={selectedEntity} minta={minta} tanpa={isCard ? [] : ["alamat"]}
      onPesanLagi={pesanLagi} onTindakLanjut={() => setModal("followup")} onAlamat={done}
      tambahan={isCard ? [] : [
        canCredit && { key: "kredit", label: "Kredit", ket: "plafon, termin, izin kredit", render: () => (
          <><CustomerCreditTab customer={data} currentUser={currentUser} selectedEntity={selectedEntity} onChanged={load} />
            <CustomerOverrideSection rows={data.credit_overrides || []} /></>) },
        canAudit && { key: "perubahan", label: "Riwayat perubahan",
          render: () => <AuditHistoryPanel entityType="customer" entityId={customerId} testIdPrefix="customer-360-changes" /> },
      ].filter(Boolean)} />
  );

  return (
    <div data-testid={isCard ? "customer-card-panel" : "customer-360-panel"}>
      {!isCard && <DetailBack onBack={onBack} label="Kembali ke daftar" testId="customer-360-back" className="secondary-button btn-sm mb-3" iconSize={13} />}
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="customer-360-notice" />

      {/* Kepala kartu: nama · PT · status, tombol di sisi kanan; angka di bilah sendiri (tidak menjejali kepala). */}
      <Kotak className="mb-3" kelasIsi="space-y-3">
        <div className="flex items-start justify-between gap-3 max-sm:flex-col max-sm:items-stretch">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="truncate text-fs-16 font-semibold max-sm:whitespace-normal" data-testid="customer-360-name">{data.name}</h2>
              <SegmentBadge segment={data.segment} />
              {credit && <CreditStatusPill status={credit.status || "active"} testId="customer-360-credit-status" />}
              <DormancyBadge customerId={data.id} />
              <VerificationCardSlot customerId={data.id} entityId={data.entity_id || ""} canSend={can(perms, "customer", "update")} onSent={setNotice} />
            </div>
            <p className="mt-0.5 text-fs-13 text-kn-text-2">
              {[data.code, data.city, ptLabel && `PT ${ptLabel}`, `sales ${data.assigned_sales_name || "belum ada"}`].filter(Boolean).join(", ")}
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-end gap-1.5 max-sm:justify-start">
            {receiveBtn}
            {titipanBtn}
            {!isCard && <Button testId="customer-360-edit" onClick={() => setShowEdit(true)}>Ubah</Button>}
            {!isCard && <AskKnButton type="customer" id={data.id} label={data.name} />}
            {!isCard && canReassign && <Button testId="customer-360-reassign" onClick={() => setModal("reassign")}>Pindah sales</Button>}
          </div>
        </div>
        {(canReceive || canLapor) && allPt && (
          <p className="text-fs-12 text-kn-text-2" data-testid="customer-360-receive-reason">{TEKS_PILIH_PT}</p>
        )}
        {allowed.has("ringkasan") && (
          <CustomerCardHead customer={data} selectedEntity={selectedEntity} entityLabel={allPt ? headEntity : ""}
            onOpenStatement={allowed.has("rekening_koran") ? () => bukaBagian("rekening_koran") : undefined} />
        )}
      </Kotak>

      {can(perms, "customer", "view") && <CustomerReturnFindings customerId={data.id} />}
      <div className="mb-3">{belanja}</div>

      {isCard ? body : (
        /* CR-T5 — dua kolom mulai 1280 px; di 1024 px ditumpuk supaya tabel bagian memakai lebar penuh. */
        <div className="grid grid-cols-1 gap-3 xl:grid-cols-[320px_1fr]">
          <div className="space-y-3">
            {/* CR-T5 (K-31) — kotak Eksposur (nilai yang dipakai mesin = gerbang kredit). */}
            <CustomerExposureBox customerId={data.id} selectedEntity={selectedEntity}>
              {canAskCredit ? (
                <Button className="mt-3 w-full" testId="customer-360-override" onClick={() => setModal("override")}>Ajukan izin kredit</Button>
              ) : (
                <p className="mt-3 text-fs-12 text-kn-text-2" data-testid="customer-360-override-none">Izin kredit diajukan oleh yang punya akses mengajukan izin kredit.</p>
              )}
            </CustomerExposureBox>
            {/* KF-T5 — aturan Pusat Pengaturan yang bisa dibedakan per pelanggan (denda, masa tenggang, selisih bayar); hanya
                untuk pemegang izin lihat pengaturan, yang lain tidak memanggil halaman aturannya (dulu ditolak tiap kartu dibuka). */}
            {can(perms, "settings", "view") && (
              <ScopedRulesSection scopeType="customer" scopeId={data.id} scopeLabel={data.name} entityId={data.entity_id || ""} />
            )}
            <ProfileCard data={data} onAlamat={done} />
          </div>
          {body}
        </div>
      )}

      {!isCard && <OwnerHistoryList key={`${data.assigned_sales_id}|${data.entity_id}`} customerId={data.id} />}

      {!isCard && can(perms, "color", "view") && <CustomerColorsSection customerId={customerId} customerName={data.name} />}

      {!isCard && can(perms, "customer", "delete") && data.status !== "merged" && (
        <CustomerMergeSection customer={data} onDone={(msg) => { onChanged?.(msg); load(); }} onError={onError} />
      )}

      {!isCard && (
        <CustomerFormModal open={showEdit} editTarget={data} currentUser={currentUser} salesUsers={salesUsers}
          onClose={() => setShowEdit(false)}
          onSaved={(c) => { setShowEdit(false); onChanged?.(`Pelanggan ${c.name} diperbarui.`); load(); }}
          onError={onError} />
      )}

      {modal === "receive" && (
        <ReceivePaymentModal customerId={data.id} customerName={data.name} onClose={() => setModal(null)} onDone={(m) => done(m)} />
      )}
      {modal === "titipan" && (
        <ReceivePaymentModal customerId={data.id} customerName={data.name} titipanMode canDecide={canPutus}
          testId="ar-receipt-titipan-modal" onLaporTitipan={canLapor ? () => setModal("lapor_titipan") : null}
          onClose={() => setModal(null)} onDone={(m) => done(m)} />
      )}
      {modal === "lapor_titipan" && (
        <LaporBayarDialog titipan={{ customerId: data.id, customerName: data.name, entityId: allPt ? "" : selectedEntity }}
          onClose={() => setModal(null)} onDone={(rep) => done(`Laporan titipan ${rep?.number || ""} dikirim ke Finance.`)} />
      )}
      {modal === "reassign" && <AssignSalesDialog customer={data} onClose={() => setModal(null)} onDone={(msg) => done(msg)} />}
      <CreditOverrideModal open={modal === "override"} customer={data}
        entityId={selectedEntity && selectedEntity !== "all" ? selectedEntity : data.entity_id || ""}
        onClose={() => setModal(null)} onSaved={(msg) => done(msg)} />
      {modal === "followup" && <FollowupModal customer={data} onClose={() => setModal(null)} onDone={done} />}
    </div>
  );
}

const Butir = ({ label, testId, children }) => (
  <div data-testid={testId}><p className="text-fs-12 text-kn-text-2">{label}</p>{children}</div>
);

function ProfileCard({ data, onAlamat }) {
  const pp = data.payment_profile || {};
  const ms = pp.allowed_methods || [];
  const kontak = data.pic_name ? [{ name: data.pic_name, phone: data.phone, role: "PIC" }] : data.contacts || [];
  const syarat = [pp.default_method ? paymentMethodLabel(pp.default_method) : "Belum diisi", ms.includes("tempo") && `termin ${pp.term_days ?? 0} hari`,
    ms.includes("dp") && `DP ${formatDecimal(pp.dp_percent ?? 0)}%`].filter(Boolean).join(", ");
  const tim = data.sales_team || [];
  return (
    <Kotak judul="Profil dan kontak" kelasIsi="space-y-3 text-fs-13">
      <Butir label="Orang yang dihubungi" testId="customer-360-pic">
        {kontak.length > 0 ? kontak.map((ct, i) => (
          <p key={i}>{[ct.name, ct.role === "PIC" ? "PIC toko" : ct.role, ct.phone].filter(Boolean).join(", ")}</p>
        )) : <p>{data.phone || "Belum diisi"}</p>}
      </Butir>
      <Butir label="Kota" testId="customer-360-kota"><p>{data.city || "Kota belum diisi"}</p></Butir>
      <Butir label="Alamat"><AlamatPelanggan customer={data} onUbah={(_, pesan) => onAlamat?.(pesan)} testId="customer-360-alamat" /></Butir>
      <Butir label="Pembayaran" testId="customer-360-pay-default">
        <p>{syarat}</p>
        <p className="text-fs-12 text-kn-text-2">Boleh memakai: {ms.map(paymentMethodLabel).join(", ") || "belum diatur"}</p>
      </Butir>
      <Butir label="Tim sales" testId="customer-360-sales-team">
        {tim.length > 0 ? tim.map((m, i) => (
          <p key={i} data-testid={`customer-360-team-${i}`}>{m.name || m.sales_id} <span className="tabular-nums">{formatDecimal(m.split_pct)}%</span>{m.role === "pic" ? ", penanggung jawab" : ""}</p>
        )) : <p>{data.assigned_sales_name || "Belum ada"} 100%</p>}
      </Butir>
      <Butir label="Aturan lot" testId="customer-360-lot-policy"><p>{lotPolicyLabel(data.lot_policy)}{data.enforce_single_dye_lot ? ", wajib satu lot celup" : ""}</p></Butir>
      {(data.tags || []).length > 0 && <Butir label="Tanda"><p>{data.tags.join(", ")}</p></Butir>}
    </Kotak>
  );
}

function FollowupModal({ customer, onClose, onDone }) {
  const [note, setNote] = useState("");
  const [outcome, setOutcome] = useState("contacted");
  const [next, setNext] = useState("");
  const [promiseDate, setPromiseDate] = useState("");   // CR-T5 — wajib bila "Dijanjikan bayar"
  const [promiseAmount, setPromiseAmount] = useState("");
  const [busy, setBusy] = useState(false);
  const [galat, setGalat] = useState("");
  async function go() {
    const janji = outcome === "promised" ? promiseError(promiseDate, promiseAmount) : "";
    if (janji) { setGalat(janji); return; }
    setBusy(true); setGalat("");
    try {
      await axios.post(`${API}/customers/${customer.id}/followups`, {
        customer_id: customer.id, note, outcome, next_action_date: next,
        ...(outcome === "promised" ? { promise_date: promiseDate, promise_amount: Number(promiseAmount) } : {}) });
      onDone?.("Tindak lanjut penagihan dicatat.");
    } catch (e) { setGalat(apiErrorText(e, "Tindak lanjut gagal disimpan.")); } finally { setBusy(false); }
  }
  return (
    <FormModal open onClose={onClose} testId="followup-modal" size="sm" title="Catat tindak lanjut penagihan" subtitle={customer.name} error={galat}
      onSubmit={go} submitLabel="Simpan" submitTestId="followup-submit" busy={busy} submitDisabled={!note.trim()}>
      <div className="space-y-3">
        <label className="block"><span className="field-label">Hasil kontak atau catatan *</span>
          <textarea data-testid="followup-note" value={note} onChange={(e) => setNote(e.target.value)} className="textarea w-full" rows="2" placeholder="Contoh: berjanji transfer hari Jumat" /></label>
        <label className="block"><span className="field-label">Hasil</span>
          <KNSelect value={outcome} onValueChange={setOutcome} className="field w-full" data-testid="followup-outcome"
            options={[{ value: "contacted", label: "Dihubungi" }, { value: "promised", label: "Dijanjikan bayar" },
              { value: "paid", label: "Sudah bayar" }, { value: "no_response", label: "Tidak ada respons" }, { value: "escalated", label: "Eskalasi" }]} /></label>
        {outcome === "promised" && (
          <PromiseFields date={promiseDate} amount={promiseAmount} onDate={setPromiseDate} onAmount={setPromiseAmount}
            testIdPrefix="followup-promise" />
        )}
        <label className="block"><span className="field-label">Tindak lanjut berikutnya (opsional)</span>
          <KNDatePicker data-testid="followup-next" value={next} onChange={setNext} /></label>
      </div>
    </FormModal>
  );
}
