/**
 * IntercoChargesPanel — KM-T4 (K-26) · **Tagihan insentif antar-PT** (bagian tab Antar-PT › Pinjaman Antar-PT).
 *
 * Sales yang menjual di PT lain dibayar gaji PT induknya. Saat gaji PT induk diposting, insentif dari Lembar Insentif PT
 * lain menjadi tagihan: PT penagih (yang menggaji) menagih PT tertagih (pemilik lembar). Tagihan lahir dari posting gaji,
 * bukan dari layar ini; di sini tagihan dibaca dan pelunasannya dicatat (`interco.settle`, pelaku bertugas di PT tertagih).
 *
 * Angka uang di tabel tanpa "Rp" (keterangannya di judul kolom). Pelunasan:
 * pop-up baku `FormModal` (nominal, tanggal `KNDatePicker`, rekening kedua PT) + konfirmasi yang menyebut nominal dan kedua
 * PT (N5); kirim lewat `moneyPost` + `useIntentKey` (N4).
 */
import { useCallback, useEffect, useState } from "react";
import { HandCoins } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import BatalkanUang from "../../../components/BatalkanUang";   // PP-41
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import HelpTip from "../../../components/HelpTip";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import KNSelect from "../../../components/KNSelect";
import KNDatePicker from "../../../components/KNDatePicker";
import KNPager from "../../../components/KNPager";
import MoneyInput from "../../../components/MoneyInput";
import useIntentKey from "../../../hooks/useIntentKey";
import { moneyPost } from "../../../utils/moneyRequest";
import { askConfirm } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { canCurrent } from "../../../config/roles";
import { formatCurrency, todayWib } from "../../../utils/formatters";
import StatusBadge from "../../../components/StatusBadge";

/** Status tagihan = ikon + teks + warna lewat `StatusBadge`. */
export const STATUS_TAGIHAN = {
  pending: { tone: "warning", icon: "clock", label: "Menunggu jurnal gaji" },
  open: { tone: "info", icon: "dot", label: "Belum lunas" },
  settled: { tone: "success", icon: "check", label: "Lunas" },
  cancelled: { tone: "danger", icon: "x", label: "Dibatalkan" },
};
const PILIHAN_STATUS = [{ value: "", label: "Semua status" },
  ...Object.entries(STATUS_TAGIHAN).map(([value, m]) => ({ value, label: m.label }))];
const UKURAN = 25;

export const angkaRp = (v) => Math.round(Number(v || 0)).toLocaleString("id-ID");

/** Kalimat konfirmasi pelunasan (N5): nominal dan kedua PT. */
export function teksKonfirmasiLunas(c, nominal) {
  return `Catat pelunasan ${formatCurrency(nominal)} untuk tagihan ${c?.number || ""}: kas keluar dari `
    + `${c?.to_entity_name || "PT tertagih"} dan masuk ke ${c?.from_entity_name || "PT penagih"}. Jurnal terbit di buku kedua PT.`;
}

/** Alasan tombol "Catat pelunasan" mati (ditulis di samping, bukan tooltip). "" = boleh. */
export function alasanLunas(c, { canSettle, allowed }) {
  if (c?.status !== "open") return "";
  if (!canSettle) return "Butuh akses Catat pelunasan antar-PT.";
  if (allowed && !allowed.includes(c.to_entity_id)) return `Dicatat oleh ${c.to_entity_name || "PT tertagih"}.`;
  return "";
}

export function StatusTagihan({ status, testId }) {
  const m = STATUS_TAGIHAN[status] || STATUS_TAGIHAN.open;
  return <StatusBadge testId={testId} status={status} tone={m.tone} icon={m.icon} label={m.label} />;
}

function FormLunas({ charge, onClose, onDone }) {
  const [amount, setAmount] = useState(String(charge?.outstanding || ""));
  const [date, setDate] = useState(todayWib());
  const [akunDari, setAkunDari] = useState({ list: [], id: "" });
  const [akunKe, setAkunKe] = useState({ list: [], id: "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const intent = useIntentKey("icc-lunas");
  useEffect(() => {
    let hidup = true;
    const muat = (eid, set) => axios.get(`${API}/bank-accounts`, { params: { entity_id: eid } }).then((b) => {
      if (!hidup) return;
      const list = (Array.isArray(b.data) ? b.data : []).filter((a) => a.entity_id === eid && a.is_active !== false
        && a.status !== "inactive" && a.cash_type !== "kas_kecil");
      set({ list, id: list[0]?.id || "" });
    }).catch(() => { if (hidup) set({ list: [], id: "" }); });
    muat(charge.to_entity_id, setAkunDari);
    muat(charge.from_entity_id, setAkunKe);
    return () => { hidup = false; };
  }, [charge]);
  const nominal = Number(amount || 0);
  const kirim = async () => {
    if (!(nominal > 0)) { setErr("Isi nominal pelunasan."); return; }
    if (nominal > Number(charge.outstanding || 0)) { setErr(`Nominal melebihi sisa tagihan (${formatCurrency(charge.outstanding)}).`); return; }
    const ok = await askConfirm({ title: `Catat pelunasan ${charge.number}?`, message: teksKonfirmasiLunas(charge, nominal),
      confirmLabel: "Catat pelunasan" });
    if (!ok) return;
    setBusy(true); setErr("");
    const body = { amount: nominal, date, account_id_from: akunDari.id, account_id_to: akunKe.id };
    try {
      const r = await intent.send({ id: charge.id, ...body }, (k) => moneyPost(`${API}/interco/charges/${charge.id}/settle`, body, k));
      onDone(r.data);
    } catch (e) { setErr(apiErrorText(e) || "Pelunasan gagal dicatat."); } finally { setBusy(false); }
  };
  const opsi = (list) => list.map((a) => ({ value: a.id, label: `${a.name}${a.account_number ? ` · ${a.account_number}` : ""}` }));
  return (
    <FormModal open onClose={onClose} title={`Catat pelunasan ${charge.number}`} icon={HandCoins} testId="icc-settle-form"
      subtitle={`${charge.to_entity_name} membayar ${charge.from_entity_name} · sisa ${formatCurrency(charge.outstanding)}`}
      onSubmit={kirim} submitLabel="Catat pelunasan" busy={busy} error={err}>
      <div className="grid gap-3 sm:grid-cols-2">
        <div><label className="field-label">Nominal (Rp) <span className="req">*</span></label>
          <MoneyInput testId="icc-settle-amount" className="field" value={amount} onChange={(v) => setAmount(String(v ?? ""))} /></div>
        <div><label className="field-label">Tanggal bayar <span className="req">*</span></label>
          <KNDatePicker value={date} onChange={setDate} clearable={false} data-testid="icc-settle-date" /></div>
        <div><label className="field-label">Rekening {charge.to_entity_name} (keluar)</label>
          {akunDari.list.length ? (
            <KNSelect data-testid="icc-settle-from" className="field" value={akunDari.id} options={opsi(akunDari.list)}
              onValueChange={(v) => setAkunDari((s) => ({ ...s, id: v }))} />
          ) : <p className="text-fs-12 text-kn-text-2" data-testid="icc-settle-from-auto">Rekening Bank utama PT ini dipakai.</p>}</div>
        <div><label className="field-label">Rekening {charge.from_entity_name} (masuk)</label>
          {akunKe.list.length ? (
            <KNSelect data-testid="icc-settle-to" className="field" value={akunKe.id} options={opsi(akunKe.list)}
              onValueChange={(v) => setAkunKe((s) => ({ ...s, id: v }))} />
          ) : <p className="text-fs-12 text-kn-text-2" data-testid="icc-settle-to-auto">Rekening Bank utama PT ini dipakai.</p>}</div>
      </div>
    </FormModal>
  );
}

const KOLOM_TAGIHAN = [
  { key: "number", header: "Nomor", render: (c) => <><b>{c.number}</b><span className="block text-fs-12 font-normal text-kn-text-2">Gaji {c.source?.run_number || "—"}</span></> },
  { key: "pt", header: "Dari PT ke PT", mobile: "subtitle", wrap: true, render: (c) => `${c.from_entity_name} ke ${c.to_entity_name}` },
  { key: "amount", header: "Nominal (Rp)", align: "right", render: (c) => angkaRp(c.amount) },
  { key: "outstanding", header: "Sisa (Rp)", align: "right", mobile: "amount", render: (c) => <b>{angkaRp(c.outstanding)}</b> },
  { key: "status", header: "Status", mobile: "badge", render: (c) => <StatusTagihan status={c.status} testId={`charge-status-${c.id}`} /> },
];

export default function IntercoChargesPanel({ entityId = "", allowedEntityIds = null, focusId = "" }) {
  const [data, setData] = useState({ items: [], total: 0, outstanding_total: 0 });
  const [state, setState] = useState("loading");
  const [err, setErr] = useState("");
  const [status, setStatus] = useState("");
  const [cari, setCari] = useState("");
  const [page, setPage] = useState(1);
  const [lunas, setLunas] = useState(null);
  const [msg, setMsg] = useState("");
  const canSettle = canCurrent("interco", "settle");

  const load = useCallback(async () => {
    setState("loading");
    try {
      const params = { page, page_size: UKURAN, ...(status ? { status } : {}), ...(cari.trim() ? { q: cari.trim() } : {}),
        ...(entityId && entityId !== "all" ? { entity_id: entityId } : {}) };
      const r = await axios.get(`${API}/interco/charges`, { params });
      setData(r.data || { items: [], total: 0 }); setErr(""); setState("ready");
    } catch (e) { setErr(apiErrorText(e) || ""); setState("error"); }
  }, [page, status, cari, entityId]);
  useEffect(() => { load(); }, [load]);

  const items = data.items || [];
  return (
    <section data-testid="icc-panel">
      <div>
        {msg && <div className="notice-bar success mb-3" role="status" data-testid="icc-msg"><span className="text-fs-12">{msg}</span></div>}
        <ListToolbar testId="icc-toolbar" judul={<>Tagihan insentif antar-PT <HelpTip label="Tentang tagihan insentif antar-PT"
          text="Insentif sales yang dibayar gaji PT induknya untuk Lembar Insentif PT lain. Tagihan lahir saat gaji PT induk diposting; PT pemilik lembar melunasinya. Sisanya termasuk saldo non-dagang dan dieliminasi di Konsolidasi Grup." /></>}
          count={<span data-testid="icc-count">{items.length} dari {data.total || 0} tagihan{data.outstanding_total ? `, sisa terbuka ${formatCurrency(data.outstanding_total)}` : ""}</span>}>
          <SearchInput testId="icc-search" value={cari} onChange={(v) => { setCari(v); setPage(1); }} placeholder="Cari nomor tagihan atau gaji" />
          <KNSelect data-testid="icc-status-filter" aria-label="Status" className="field sm:w-52" value={status} options={PILIHAN_STATUS} onValueChange={(v) => { setStatus(v); setPage(1); }} />
        </ListToolbar>
        <ResponsiveTable testId="icc-table" stickyActions what="tagihan antar-PT" loading={state === "loading"} error={state === "error" ? `Tagihan antar-PT gagal dimuat. ${err}`.trim() : null} onRetry={load}
          filtered={Boolean(status || cari.trim())} onReset={() => { setStatus(""); setCari(""); setPage(1); }} empty="Belum ada tagihan insentif antar-PT." activeKey={focusId || undefined}
          rows={items} rowTestId={(c) => `charge-row-${c.id}`} columns={KOLOM_TAGIHAN} stickyActions actions={(c) => {
            const alasan = alasanLunas(c, { canSettle, allowed: allowedEntityIds });
            const lunasnya = (c.settlements || []).filter((x) => !x.voided);
            const terakhir = lunasnya[lunasnya.length - 1];
            return (
              <>
                {alasan ? <span className="text-fs-12 text-kn-text-2" data-testid={`charge-why-${c.id}`}>{alasan}</span>
                  : c.status === "open" ? <Button kecil testId={`charge-settle-${c.id}`} onClick={() => setLunas(c)}>Catat pelunasan</Button> : null}
                {terakhir && <BatalkanUang jenis="bayar_tagihan_insentif" docId={c.id} butir={String(terakhir.seq)} label={`Batalkan pelunasan ${formatCurrency(terakhir.amount)}`}
                  onDone={() => { setMsg(`Pelunasan ${c.number} dibatalkan.`); load(); }} />}
              </>);
          }}
          footer={(data.total || 0) > UKURAN ? <KNPager page={page} pageSize={UKURAN} total={data.total} onChange={setPage} testId="icc-pager" /> : null} />
      </div>
      {lunas && (
        <FormLunas charge={lunas} onClose={() => setLunas(null)}
          onDone={(c) => { setLunas(null); setMsg(`Pelunasan ${c.number} dicatat, sisa ${formatCurrency(c.outstanding)}.`); load(); }} />
      )}
    </section>
  );
}
