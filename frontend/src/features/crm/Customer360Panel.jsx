import { AskKnButton } from "../../components/AskKnButton";
import KNDatePicker from "@/components/KNDatePicker";
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { Edit3, UserCog, ShieldAlert, PhoneCall, MapPin, X, Wallet, PiggyBank } from "lucide-react";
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
import CustomerReturnFindings from "./CustomerReturnFindings";   // RQC-T12 — temuan QC retur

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

  if (loading && !data) return <div className="section-card section-pad text-center text-fs-12 text-kn-text-2" data-testid="customer-360-loading">Memuat kartu pelanggan…</div>;
  if (loadErr) return <div className="section-card section-pad text-fs-13 text-kn-danger-text" role="alert" data-testid="customer-360-error">{loadErr}</div>;
  if (!data) return null;

  const credit = data.credit || null;
  const allowed = new Set(data.sections_allowed || []);
  const ptLabel = entityShortById(entities, data.entity_id, "");
  const headEntity = allPt ? (ptLabel || "PT pelanggan") : entityShortById(entities, selectedEntity, "");
  const done = (msg) => { setModal(null); setNotice(msg || ""); onChanged?.(msg); load(); };

  const receiveBtn = canReceive && (
    <button type="button" data-testid="customer-360-receive" className="primary-button btn-sm whitespace-nowrap" disabled={allPt}
      onClick={() => setModal("receive")}><Wallet size={13} aria-hidden="true" /> Terima pembayaran</button>
  );
  const titipanBtn = (canReceive || canLapor) && (
    <button type="button" data-testid="customer-360-receive-deposit" className="secondary-button btn-sm whitespace-nowrap"
      disabled={allPt} onClick={() => setModal(canReceive ? "titipan" : "lapor_titipan")}>
      <PiggyBank size={13} aria-hidden="true" /> Terima titipan</button>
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
        canAudit && { key: "perubahan", label: "Riwayat Perubahan",
          render: () => <AuditHistoryPanel entityType="customer" entityId={customerId} testIdPrefix="customer-360-changes" /> },
      ].filter(Boolean)} />
  );

  return (
    <div data-testid={isCard ? "customer-card-panel" : "customer-360-panel"}>
      {!isCard && <DetailBack onBack={onBack} label="Kembali ke daftar" testId="customer-360-back" className="secondary-button btn-sm mb-3" iconSize={13} />}
      {notice && (
        <div className="notice-bar success mb-3" data-testid="customer-360-notice">
          <span>{notice}</span><button type="button" onClick={() => setNotice("")} aria-label="Tutup">×</button>
        </div>
      )}

      {/* Kepala kartu: nama · PT · status, tombol di sisi kanan; angka di bilah sendiri (tidak menjejali kepala). */}
      <div className="section-card mb-3">
        <div className="section-head max-sm:flex-col max-sm:items-stretch">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="truncate max-sm:whitespace-normal" data-testid="customer-360-name">{data.name}</h2>
              <SegmentBadge segment={data.segment} />
              {credit && <CreditStatusPill status={credit.status || "active"} testId="customer-360-credit-status" />}
              <DormancyBadge customerId={data.id} />
              <VerificationCardSlot customerId={data.id} entityId={data.entity_id || ""} canSend={can(perms, "customer", "update")} onSent={setNotice} />
            </div>
            <p className="mt-0.5 text-fs-12 text-kn-text-2">
              {[data.code, data.city].filter(Boolean).join(" · ")}{ptLabel ? ` · PT ${ptLabel}` : ""} · Sales: <b>{data.assigned_sales_name || "—"}</b>
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-end gap-1.5 max-sm:justify-start">
            {receiveBtn}
            {titipanBtn}
            {!isCard && <button data-testid="customer-360-edit" onClick={() => setShowEdit(true)} className="secondary-button btn-sm whitespace-nowrap"><Edit3 size={13} /> Ubah</button>}
            {!isCard && <AskKnButton type="customer" id={data.id} label={data.name} />}
            {!isCard && canReassign && <button data-testid="customer-360-reassign" onClick={() => setModal("reassign")} className="secondary-button btn-sm whitespace-nowrap"><UserCog size={13} /> Pindah Sales</button>}
          </div>
        </div>
        {(canReceive || canLapor) && allPt && (
          <p className="section-body pt-0 text-fs-12 text-kn-text-2" data-testid="customer-360-receive-reason">{TEKS_PILIH_PT}</p>
        )}
        {allowed.has("ringkasan") && (
          <div className="section-body pt-0">
            <CustomerCardHead customer={data} selectedEntity={selectedEntity} entityLabel={allPt ? headEntity : ""}
              onOpenStatement={allowed.has("rekening_koran") ? () => bukaBagian("rekening_koran") : undefined} />
          </div>
        )}
      </div>

      {can(perms, "customer", "view") && <CustomerReturnFindings customerId={data.id} />}
      <div className="mb-3">{belanja}</div>

      {isCard ? body : (
        /* CR-T5 — dua kolom mulai 1280 px; di 1024 px ditumpuk supaya tabel bagian memakai lebar penuh. */
        <div className="grid gap-3 xl:grid-cols-[320px_1fr]">
          <div className="space-y-3">
            {/* CR-T5 (K-31) — kotak Eksposur (nilai yang dipakai mesin = gerbang kredit). */}
            <CustomerExposureBox customerId={data.id} selectedEntity={selectedEntity}>
              {canAskCredit ? (
                <div className="px-3 pb-3">
                  <button data-testid="customer-360-override" onClick={() => setModal("override")} className="secondary-button btn-sm w-full justify-center whitespace-nowrap">
                    <ShieldAlert size={13} /> Ajukan izin kredit
                  </button>
                </div>
              ) : (
                <p className="px-3 pb-3 text-fs-12 text-kn-text-2" data-testid="customer-360-override-none">Izin kredit diajukan pemegang akses mengajukan izin kredit.</p>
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
      {modal === "followup" && <FollowupModal customer={data} onClose={() => setModal(null)}
        onDone={(msg) => done(msg)} onError={onError || ((m) => setNotice(m))} />}
    </div>
  );
}

function ProfileCard({ data, onAlamat }) {
  const pp = data.payment_profile || {};
  const ms = pp.allowed_methods || [];
  return (
    <div className="section-card">
      <div className="section-head"><h3 className="text-fs-13 font-bold">Profil & Kontak</h3></div>
      <div className="section-body space-y-2 text-fs-12">
        <p className="field-label">PIC Toko (pihak pelanggan)</p>
        {data.pic_name ? (
          <div className="flex items-center gap-2" data-testid="customer-360-pic"><PhoneCall size={12} className="text-kn-text-2" aria-hidden="true" />
            <span className="font-semibold">{data.pic_name}</span><span className="text-kn-text-2">PIC toko</span>
            <span className="ml-auto text-kn-text-2">{data.phone}</span></div>
        ) : (data.contacts || []).length > 0 ? (data.contacts || []).map((ct, i) => (
          <div key={i} className="flex items-center gap-2"><PhoneCall size={12} className="text-kn-text-2" aria-hidden="true" />
            <span className="font-semibold">{ct.name}</span><span className="text-kn-text-2">{ct.role === "PIC" ? "PIC toko" : ct.role}</span>
            <span className="ml-auto text-kn-text-2">{ct.phone}</span></div>
        )) : <p className="text-kn-text-2" data-testid="customer-360-pic">{data.phone}</p>}
        <div className="flex items-start gap-2" data-testid="customer-360-kota"><MapPin size={12} className="mt-0.5 text-kn-text-2" aria-hidden="true" />
          <span>{data.city || "Kota belum diisi"}</span></div>
        <div className="border-t border-kn-divider pt-2">
          <p className="field-label">Alamat</p>
          <AlamatPelanggan customer={data} onUbah={(_, pesan) => onAlamat?.(pesan)} testId="customer-360-alamat" />
        </div>
        <div className="border-t border-kn-divider pt-2">
          <p className="field-label">Profil Pembayaran</p>
          <p data-testid="customer-360-pay-default">Metode utama: <b>{pp.default_method ? paymentMethodLabel(pp.default_method) : "—"}</b>
            {ms.includes("tempo") && <> · Termin {pp.term_days ?? 0} hari</>}
            {ms.includes("dp") && <> · DP {pp.dp_percent ?? 0}%</>}</p>
          <p className="text-kn-text-2">Metode yang diizinkan: {ms.map(paymentMethodLabel).join(", ") || "—"}</p>
        </div>
        <div className="border-t border-kn-divider pt-2" data-testid="customer-360-sales-team">
          <p className="field-label">Tim Sales (Split Insentif)</p>
          {(data.sales_team || []).length > 0 ? (
            <div className="flex flex-wrap gap-1.5">
              {(data.sales_team || []).map((m, i) => (
                <span key={i} data-testid={`customer-360-team-${i}`} className={`status-pill ${m.role === "pic" ? "status-confirmed" : "status-draft"}`}>
                  {m.role === "pic" ? "Penanggung jawab · " : ""}{m.name || m.sales_id} · <b className="tabular-nums">{m.split_pct}%</b>
                </span>
              ))}
            </div>
          ) : (
            <p className="text-kn-text-2">Sales penanggung jawab tunggal: <b>{data.assigned_sales_name || "—"}</b> (100%)</p>
          )}
        </div>
        <div className="border-t border-kn-divider pt-2" data-testid="customer-360-lot-policy">
          <p className="field-label">Kebijakan Lot</p>
          <p className="text-kn-text-2">{lotPolicyLabel(data.lot_policy)}{data.enforce_single_dye_lot ? " · Paksa 1 dye lot" : ""}</p>
        </div>
        {(data.tags || []).length > 0 && (
          <div className="flex flex-wrap gap-1 pt-1">
            {data.tags.map((t) => <span key={t} className="status-pill status-draft">{t}</span>)}
          </div>
        )}
      </div>
    </div>
  );
}

// G2-10 — tombol aksi di KAKI pop-up (dulu menempel di badan tanpa pemisah).
function MiniModal({ title, icon, children, footer, onClose, testId }) {
  return (
    <div className="modal-overlay" data-testid={testId} onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal-card" style={{ maxWidth: 440, width: "92vw" }}>
        <div className="flex items-center justify-between px-4 py-3 border-b border-kn-divider">
          <div className="flex items-center gap-2">{icon}<h2 className="text-fs-14 font-bold">{title}</h2></div>
          <button onClick={onClose} className="icon-button" aria-label="Tutup"><X size={16} /></button>
        </div>
        <div className="p-4 space-y-3">{children}</div>
        {footer && <div className="flex justify-end gap-2 border-t border-kn-divider px-4 py-3">{footer}</div>}
      </div>
    </div>
  );
}

const MLabel = ({ children, req = false, optional = false }) => (
  <label className="mb-1 block text-fs-12 font-semibold text-kn-neutral">{children}{req && <span className="text-red-500"> *</span>}{optional && <span className="font-normal text-kn-text-2"> (opsional)</span>}</label>
);

function FollowupModal({ customer, onClose, onDone, onError }) {
  const [note, setNote] = useState("");
  const [outcome, setOutcome] = useState("contacted");
  const [next, setNext] = useState("");
  const [promiseDate, setPromiseDate] = useState("");   // CR-T5 — wajib bila "Dijanjikan bayar"
  const [promiseAmount, setPromiseAmount] = useState("");
  const [busy, setBusy] = useState(false);
  async function go() {
    if (!note.trim()) { onError?.("Catatan follow-up wajib diisi."); return; }
    const janji = outcome === "promised" ? promiseError(promiseDate, promiseAmount) : "";
    if (janji) { onError?.(janji); return; }
    setBusy(true);
    try {
      await axios.post(`${API}/customers/${customer.id}/followups`, {
        customer_id: customer.id, note, outcome, next_action_date: next,
        ...(outcome === "promised" ? { promise_date: promiseDate, promise_amount: Number(promiseAmount) } : {}) });
      onDone?.("Follow-up penagihan dicatat.");
    } catch (e) { onError?.(apiErrorText(e, "Gagal menyimpan tindak lanjut.")); } finally { setBusy(false); }
  }
  return (
    <MiniModal title="Catat Tindak Lanjut Penagihan" icon={<PhoneCall size={16} className="text-kn-action" />} onClose={onClose} testId="followup-modal"
      footer={<>
        <button onClick={onClose} className="secondary-button">Batal</button>
        <button data-testid="followup-submit" disabled={busy || !note.trim()} onClick={go} className="primary-button">{busy ? "Menyimpan…" : "Simpan"}</button>
      </>}>
      <div>
        <MLabel req>Hasil kontak / catatan</MLabel>
        <textarea data-testid="followup-note" value={note} onChange={(e) => setNote(e.target.value)} className="field" rows="2" placeholder="mis. janji transfer Jumat" />
      </div>
      <div>
        <MLabel>Hasil</MLabel>
        <KNSelect value={outcome} onValueChange={setOutcome} className="field" data-testid="followup-outcome"
          options={[{ value: "contacted", label: "Dihubungi" }, { value: "promised", label: "Dijanjikan bayar" },
            { value: "paid", label: "Sudah bayar" }, { value: "no_response", label: "Tak ada respon" }, { value: "escalated", label: "Eskalasi" }]} />
      </div>
      {outcome === "promised" && (
        <PromiseFields date={promiseDate} amount={promiseAmount} onDate={setPromiseDate} onAmount={setPromiseAmount}
          testIdPrefix="followup-promise" />
      )}
      <div>
        <MLabel optional>Tindak lanjut berikutnya</MLabel>
        <KNDatePicker data-testid="followup-next" value={next} onChange={setNext} />
      </div>
    </MiniModal>
  );
}
