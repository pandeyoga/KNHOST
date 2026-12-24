/**
 * FASE G-8 — ReconHoldingPanel: antrean **Titipan Dana Belum Teridentifikasi**.
 *
 * Dana masuk yang belum ketahuan pemiliknya sudah diakui sebagai KEWAJIBAN
 * (Dr Bank / Cr 2-1950) saat dititipkan. Di sini dana itu dialokasikan ke pesanan
 * pelanggan begitu identitasnya ketemu — piutang berkurang, jurnal Dr Titipan /
 * Cr Piutang terbit, dan TIDAK ada kas dobel.
 *
 * Fase 4 · R2 (L-03) — pop-up alokasi `.modal-card` buatan sendiri → `FormModal` baku (kaki menempel, layar penuh
 * di HP). "Batalkan titipan" (membatalkan kas & jurnal) kini dikonfirmasi dulu (`askConfirm`). Testid tetap.
 *
 * G7-L4 — daftar memakai tabel baku; klik baris = rincian titipan (Buka kasus, Batalkan titipan, Alokasikan).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { PiggyBank } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { KNSelect } from "../../../components/KNSelect";
import { formatCurrency, formatDate } from "../../../utils/formatters";
import MoneyInput from "../../../components/MoneyInput";
import { parseDecimal } from "../../../utils/decimalInput";
import { apiErrorText } from "../../../utils/apiError";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { Angka, useHalaman } from "../tabelUang";
import FormModal from "../../../components/FormModal";
import { askConfirm } from "../../../services/confirmService";
import { openFinanceCase, caseNumberFromText } from "../cases/caseDeepLink";
import useIntentKey from "../../../hooks/useIntentKey";
import { moneyPost } from "../../../utils/moneyRequest";

// PK-42 (UX-18) — satu pemformat tanggal WIB bersama ("23 Okt 2026"); dulu zona perangkat & tahun dua angka.
const fmtDate = (s) => formatDate(s);
// PK-42 — nominal alokasi (teks `MoneyInput`, koma desimal boleh) → angka; kosong/tak sah → 0.
const amt = (v) => { const n = parseDecimal(v); return Number.isFinite(n) ? n : 0; };

const CSV = [
  { header: "Tanggal", type: "date", get: (x) => x.stmt_date }, { header: "Keterangan", get: (x) => x.description }, { header: "Pihak", get: (x) => x.counterparty },
  { header: "Dana masuk", type: "num", get: (x) => x.amount }, { header: "Sudah dialokasikan", type: "num", get: (x) => x.allocated },
  { header: "Sisa titipan", type: "num", get: (x) => x.remaining }, { header: "Umur (hari)", type: "num", get: (x) => x.age_days },
];

// Label alasan keputusan atas uang — wajib dipilih (tidak boleh alokasi tanpa alasan).
const REASONS = [
  { value: "identified_customer", label: "Pengirim akhirnya teridentifikasi" },
  { value: "customer_confirmation", label: "Dikonfirmasi pelanggan lewat bukti transfer" },
  { value: "sales_confirmation", label: "Dikonfirmasi sales/penagih" },
  { value: "partial_identification", label: "Sebagian teridentifikasi (sisanya masih ditelusuri)" },
];

export default function ReconHoldingPanel({ holding, busy, onAction, onReload, onError,
  onNotify, canEdit = true }) {   // uji peran kustom 18 Nov (agen A): alokasi & batal titipan = `cash.create`
  const [bukaId, setBukaId] = useState("");        // titipan yang rinciannya terbuka
  const [target, setTarget] = useState(null);      // baris titipan yang sedang dialokasikan
  const [customers, setCustomers] = useState([]);
  const [customerId, setCustomerId] = useState("");
  const [orders, setOrders] = useState([]);
  const [alloc, setAlloc] = useState({});
  const [reason, setReason] = useState("identified_customer");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [opening, setOpening] = useState("");   // baris yang sedang dibuatkan kasus
  // PK-12 — kunci idempotensi per aksi: buka kasus dari titipan / alokasi titipan.
  const caseIntent = useIntentKey("fcase");
  const allocIntent = useIntentKey("hold");
  // INV-UI-03 — modal WAJIB menampilkan penolakannya sendiri: bilah error layar
  // induk berada di belakang lapisan modal ini, jadi tak terlihat pengguna.
  const [mErr, setMErr] = useState("");

  const loadCustomers = useCallback(async () => {
    try {
      const r = await axios.get(`${API}/customers`);
      const list = Array.isArray(r.data) ? r.data : (r.data?.items || []);
      setCustomers(list);
    } catch (e) { setMErr(apiErrorText(e)); onError?.(e); }
  }, [onError]);

  useEffect(() => { if (target) loadCustomers(); }, [target, loadCustomers]);

  useEffect(() => {
    if (!customerId) { setOrders([]); return; }
    (async () => {
      try {
        const r = await axios.get(`${API}/ar-receipts/open-orders`,
          { params: { customer_id: customerId } });
        setOrders(Array.isArray(r.data) ? r.data : []);
      } catch (e) { setMErr(apiErrorText(e)); onError?.(e); }
    })();
  }, [customerId, onError]);

  const items = holding?.items || [];
  // KN-G8-ALLOC-CROSSPT: titipan pada rekening satu PT hanya boleh melunasi pesanan PT yang
  // sama (backend menolak 403). Daftar pelanggan disaring ke entitas baris titipannya supaya
  // pengguna tidak ditawari pilihan yang pasti gagal.
  const customerOptions = useMemo(() => customers
    .filter((c) => !target?.entity_id || !c.entity_id || c.entity_id === "all"
      || c.entity_id === target.entity_id)
    .map((c) => ({ value: c.id, label: c.name || c.id })), [customers, target]);
  const allocTotal = useMemo(
    () => Object.values(alloc).reduce((a, v) => a + amt(v), 0), [alloc]);
  const remaining = (Number(target?.remaining || 0) - allocTotal);

  function close() {
    setTarget(null); setCustomerId(""); setOrders([]); setAlloc({}); setNote("");
  }

  /**
   * FASE G-9 — serahkan titipan ini ke **Pusat Kasus Keuangan**.
   *
   * Kasus dibuat dengan sumber = baris titipan ini, sehingga layar kasus tahu dana mana
   * yang sedang diurus (dan penyelesaiannya memakai jalur `alokasi_titipan` yang sama —
   * tidak ada mesin uang kedua). Sesudah kasus lahir, petugas LANGSUNG DIANTAR ke
   * kasusnya (US8: "tanpa mengetik ulang") lewat deep-link global `kn-open-finance-case`.
   *
   * Bila kasusnya SUDAH ada, backend menolak dengan kalimat yang menyebut nomor kasusnya.
   * Kalimat itu kita pakai untuk mengantar pengguna ke kasus yang sudah ada — jadi jalan
   * buntu ("kok tidak bisa?") berubah jadi jalan terusan.
   */
  async function openCase(h) {
    setOpening(h.id);
    try {
      const body = {
        case_type: "dana_tak_dikenal",
        title: `Dana masuk tak dikenal ${formatCurrency(h.remaining)}`,
        description: `Titipan dari mutasi "${h.description || ""}" (pihak: `
          + `${h.counterparty || "tidak diketahui"}) belum ketemu pemiliknya.`,
        amount: Number(h.remaining) || 0,
        customer_id: h.customer_id || "",
        source: { kind: "bank_holding", id: h.id,
          label: `Mutasi ${h.stmt_date || ""} · ${(h.description || "").slice(0, 50)}` },
      };
      const r = await caseIntent.send(body, (k) => moneyPost(`${API}/finance-cases`, body, k));
      openFinanceCase({ caseId: r.data.id, number: r.data.number,
        note: `Kasus ${r.data.number} dibuat dari mutasi titipan ini (batas waktu `
          + `${r.data.sla_hours} jam) — sumber, nominal, dan dugaan pelanggan sudah terisi.` });
    } catch (e) {
      const text = apiErrorText(e);
      const number = caseNumberFromText(text);
      if (number) {
        // Bukan jalan buntu: antar pengguna ke kasus yang sudah ada.
        openFinanceCase({ number, note: text, noteKind: "warning" });
      } else {
        onError(e);
      }
    } finally { setOpening(""); }
  }

  async function submit() {
    const allocations = Object.entries(alloc)
      .filter(([, v]) => amt(v) > 0)
      .map(([order_id, v]) => ({ order_id, amount: amt(v) }));
    if (!allocations.length) return;
    setSaving(true);
    try {
      const body = { customer_id: customerId, reason_code: reason, note, allocations };
      const r = await allocIntent.send({ id: target.id, ...body },
        (k) => moneyPost(`${API}/bank-reconciliation/lines/${target.id}/holding/allocate`, body, k));
      onNotify(`Titipan dialokasikan ${formatCurrency(r.data.allocated_now)} · sisa titipan `
        + `${formatCurrency(r.data.holding_remaining)}.`);
      close();
      await onReload();
    } catch (e) {
      setMErr(apiErrorText(e)); onError?.(e);
      // PK-15 — 409 (sisa berubah / alokasi tertinggal dilanjutkan / jurnal gagal): pesan tetap di pop-up DAN daftar
      // titipan dimuat ulang supaya sisa yang tampil adalah sisa terbaru.
      if (e?.response?.status === 409) await onReload();
    } finally { setSaving(false); }
  }

  const alokasikan = (h) => { setBukaId(""); setMErr(""); setTarget(h); setAlloc({}); };
  async function batalkan(h) {
    if (!(await askConfirm({
      title: "Batalkan titipan ini?",
      message: `Dana ${formatCurrency(h.amount)} dikeluarkan dari titipan; transaksi kas & jurnal titipannya ikut dibatalkan.`,
      confirmLabel: "Batalkan titipan",
      danger: true,
    }))) return;
    onAction(h.id, "holding/cancel", {}, "Titipan dibatalkan (kas & jurnalnya dibatalkan).");
  }
  const h = useHalaman(items, { pageSize: 25 });
  const buka = items.find((x) => x.id === bukaId) || null;
  const jurnalGagal = (x) => (x.gl_failed || []).length > 0 && (
    <span title={x.gl_failed.map((g) => `${g.order_number}: ${g.gl_error}`).join(" · ")} data-testid={`recon-holding-gl-failed-${x.id}`}>
      <StatusBadge status="gagal" tone="danger" icon="alert" label="Jurnal belum terbit" /></span>);

  return (
    <div data-testid="recon-holding-panel" className="grid gap-2">
      <p className="text-fs-13 text-kn-text-2">
        Dana masuk yang belum diketahui pemiliknya ditampung di akun{" "}
        <b>{holding?.account_code || "2-1950"} Titipan Dana Belum Teridentifikasi</b>. Yang menganggur lebih dari{" "}
        {holding?.max_age_days || 7} hari ditandai.
      </p>

      <ResponsiveTable testId="recon-holding-table" rows={h.pageRows} rowTestId={(x) => `recon-holding-row-${x.id}`} what="titipan"
        onRowClick={(x) => setBukaId(x.id)} activeKey={bukaId || undefined}
        empty="Tidak ada dana titipan. Transfer masuk tanpa identitas dititipkan lewat Mutasi & Pencocokan: buka mutasinya, lalu Titipkan."
        columns={[
          { key: "stmt_date", header: "Tanggal", mobile: "subtitle", render: (x) => fmtDate(x.stmt_date) },
          { key: "description", header: "Keterangan", mobile: "title", lebar: 300 },
          { key: "amount", header: "Dana masuk (Rp)", align: "right", render: (x) => <Angka v={x.amount} /> },
          { key: "allocated", header: "Sudah dialokasikan (Rp)", align: "right", render: (x) => <Angka v={x.allocated} /> },
          { key: "remaining", header: "Sisa titipan (Rp)", align: "right", mobile: "amount", render: (x) => <Angka v={x.remaining} tebal /> },
          { key: "age_days", header: "Umur (hari)", align: "right", render: (x) => (
            <span className={x.needs_action ? "font-semibold text-kn-danger-text" : ""} title={x.needs_action ? "Perlu tindakan" : undefined}>{x.age_days}</span>) },
          { key: "status", header: "Status", mobile: "badge", render: (x) => jurnalGagal(x)
            || (x.needs_action ? <StatusBadge status="telat" tone="danger" icon="alert" label="Perlu tindakan" />
              : <StatusBadge status="titip" tone="info" icon="clock" label="Dititipkan" />) },
        ]}
        actions={canEdit ? (x) => (Number(x.remaining) > 0
          ? <Button kecil testId={`recon-allocate-${x.id}`} onClick={() => alokasikan(x)}>Alokasikan</Button> : null) : undefined}
        footer={items.length > 0 ? <PaginationBar {...h.bar} testId="recon-holding-pager" label="titipan" exportConfig={{ columns: CSV, ...h.unduh, filename: "dana-titipan" }} /> : null} />

      {buka && (
        <DetailPopup open onClose={() => setBukaId("")} testId="recon-holding-detail" title={buka.description || "Dana titipan"}
          subtitle={`${fmtDate(buka.stmt_date)}${buka.counterparty ? ` · pihak: ${buka.counterparty}` : ""}`} badges={jurnalGagal(buka)}
          footer={(
            <>
              {canEdit && Number(buka.allocated) <= 0 && (
                <Button jenis="bahaya" testId={`recon-holding-cancel-${buka.id}`} disabled={busy === buka.id + "holding/cancel"}
                  onClick={() => batalkan(buka)}>Batalkan titipan</Button>)}
              {/* FASE G-9 — titipan yang belum ketemu pemiliknya diserahkan ke Pusat Kasus Keuangan supaya punya penanggung
                  jawab & batas waktu. Kasusnya terisi otomatis dari mutasi bank ini (sumber, nominal, dugaan pelanggan). */}
              {Number(buka.remaining) > 0 && (
                <Button testId={`recon-open-case-${buka.id}`} sibuk={opening === buka.id} disabled={opening === buka.id} onClick={() => openCase(buka)}>
                  {opening === buka.id ? "Membuka…" : "Buka kasus"}</Button>)}
              {canEdit && Number(buka.remaining) > 0 && <Button jenis="utama" onClick={() => alokasikan(buka)}>Alokasikan</Button>}
            </>)}>
          <dl className="grid gap-3 text-fs-14 sm:grid-cols-3">
            {[["Dana masuk", buka.amount], ["Sudah dialokasikan", buka.allocated], ["Sisa titipan", buka.remaining]].map(([l, v]) => (
              <div key={l}><dt className="text-fs-13 text-kn-text-2">{l}</dt><dd className="font-semibold tabular-nums">{formatCurrency(v)}</dd></div>))}
            <div><dt className="text-fs-13 text-kn-text-2">Umur</dt><dd>{buka.age_days} hari{buka.needs_action ? ", perlu tindakan" : ""}</dd></div>
          </dl>
          {(buka.gl_failed || []).map((g, i) => (
            <p key={i} className="mt-3 text-fs-13 text-kn-danger-text">{g.order_number}: jurnal belum terbit. {g.gl_error}</p>))}
        </DetailPopup>
      )}

      {target && (
        <FormModal open onClose={close} icon={PiggyBank} title="Alokasikan dana titipan"
          subtitle={(
            <>
              {fmtDate(target.stmt_date)} · sisa titipan{" "}
              <b>{formatCurrency(target.remaining)}</b> — {target.description}
            </>
          )}
          testId="recon-allocate-modal" busy={saving}
          footer={(
            <div className="flex justify-end gap-2">
              <Button onClick={close} disabled={saving}>Batal</Button>
              <Button jenis="utama" testId="recon-allocate-submit" sibuk={saving}
                disabled={allocTotal <= 0 || remaining < -0.01 || saving} onClick={submit}>Alokasikan</Button>
            </div>
          )}>
          {mErr && (
            <ErrorNotice message={mErr} onDismiss={() => setMErr("")}
              testId="recon-allocate-error" />
          )}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="block text-fs-12 font-semibold text-kn-text-2 mb-1">
                Pelanggan <span className="font-normal text-kn-text-2">
                  (hanya pelanggan pada entitas rekening ini)</span>
              </label>
              <KNSelect data-testid="recon-allocate-customer" value={customerId}
                onValueChange={setCustomerId} placeholder="Pilih pelanggan"
                options={customerOptions} />
            </div>
            <div>
              <label className="block text-fs-12 font-semibold text-kn-text-2 mb-1">
                Alasan keputusan (wajib)
              </label>
              <KNSelect data-testid="recon-allocate-reason" value={reason}
                onValueChange={setReason} options={REASONS} />
            </div>
          </div>

          <div className="mt-3">
            <label className="block text-fs-12 font-semibold text-kn-text-2 mb-1">
              Pesanan yang dilunasi
            </label>
            <div className="rounded border border-kn-divider sm:max-h-[240px] sm:overflow-auto">
              {!customerId ? (
                <div className="p-4 text-center text-fs-12 text-kn-text-2">
                  Pilih pelanggan dulu untuk melihat pesanan yang masih punya sisa tagihan.
                </div>
              ) : orders.length === 0 ? (
                <div className="p-4 text-center text-fs-12 text-kn-text-2">
                  Pelanggan ini tidak punya pesanan bersisa tagihan.
                </div>
              ) : orders.map((o) => (
                <div key={o.id || o.order_id}
                  data-testid={`recon-allocate-order-${o.id || o.order_id}`}
                  className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5 px-3 py-2 border-b border-kn-divider last:border-0">
                  <div className="min-w-0">
                    <p className="text-fs-12">
                      <b>{o.number}</b> ·{" "}
                      {fmtDate(o.date || o.order_date || o.created_at)}
                    </p>
                    <p className="text-fs-12 text-kn-text-2">
                      Sisa tagihan {formatCurrency(o.outstanding ?? o.outstanding_amount ?? 0)}
                    </p>
                  </div>
                  <div className="w-[160px]">
                    <MoneyInput testId={`recon-allocate-amount-${o.id || o.order_id}`} className="input-field"
                      placeholder="Nominal" aria-label={`Nominal alokasi ${o.number || ""}`.trim()}
                      value={alloc[o.id || o.order_id] ?? ""}
                      onChange={(v) => setAlloc((cur) => ({ ...cur, [o.id || o.order_id]: v }))} />
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="mt-3">
            <label className="block text-fs-12 font-semibold text-kn-text-2 mb-1">
              Catatan (opsional)
            </label>
            <input data-testid="recon-allocate-note" className="input-field w-full" value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Contoh: bukti transfer dikirim via WhatsApp oleh pelanggan" />
          </div>

          <p className={`mt-2 text-fs-12 ${remaining < -0.01 ? "text-kn-danger-text" : "text-kn-text-2"}`}>
            Total alokasi <b>{formatCurrency(allocTotal)}</b> · sisa titipan setelah ini{" "}
            <b>{formatCurrency(remaining)}</b>
          </p>
        </FormModal>
      )}
    </div>
  );
}
