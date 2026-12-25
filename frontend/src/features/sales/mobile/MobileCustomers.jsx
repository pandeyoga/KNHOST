import { useEffect, useState } from "react";
import { ArrowLeft, MapPin, MessageCircle, Pencil, Phone, ShoppingCart, UserPlus, Wallet } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import EmptyState from "../../../components/EmptyState";
import ErrorNotice from "../../../components/ErrorNotice";
import ListToolbar from "../../../components/ListToolbar";
import SearchInput from "../../../components/SearchInput";
import { waUrl } from "../../logistics/logisticsApi";
import { Kotak, Pesan } from "../../../components/Kotak";
import { can } from "../../../config/roles";
import { apiErrorText } from "../../../utils/apiError";
import { formatCurrency, formatDate, sumMoney } from "../../../utils/formatters";
import { CustomerCardHead } from "../../crm/CustomerCardSections";
import { CreditStatusPill, payStatusLabel } from "../../crm/crmUtils";
import BagianRincian from "../../crm/rincian/BagianRincian";
import RingkasanBelanja from "../../crm/rincian/RingkasanBelanja";
import { CustomerContactBar, CustomerFollowupSheet } from "./MobileSalesFlows";
import MobileArReceipt from "./MobileArReceipt";
import MobileCustomerForm from "./MobileCustomerForm";
import { useDaftarLanjut } from "../../../hooks/useKatalog";
import { useSubpageBack } from "./subpageBack";
import { pisahTagihan, sisaPesanan } from "./tagihanPelanggan";

//: Tagihan yang tampil sebelum "Lihat lainnya" (ringkas dulu; seluruhnya di bagian Tagihan & Jadwal).
const TAGIHAN_AWAL = 5;

/** Pelanggan versi HP: daftar kartu, lalu rincian pelanggan (`MobileCustomerDetail`). */
export default function MobileCustomers({ selectedEntity, user, onRefresh, onStartOrder }) {
  const [q, setQ] = useState("");
  const [sel, setSel] = useState(null);
  const [adding, setAdding] = useState(false);
  const [saved, setSaved] = useState("");
  // G5-D — cari di server, bertahap 20 toko beserta sisa tagihannya (dulu 500 toko pertama lalu disaring di HP).
  const daftar = useDaftarLanjut({ jalur: "/customers", pageSize: 20, params: { q: q.trim(),
    entity_id: selectedEntity && selectedEntity !== "all" ? selectedEntity : "" } });
  const list = daftar.items;
  const awal = daftar.loading && list.length === 0;
  const onCreated = (c) => { setAdding(false); daftar.muatUlang(); setSaved(`Pelanggan "${c.name}" tersimpan.`); onRefresh?.(); };
  if (sel) return <MobileCustomerDetail customer={sel} onStartOrder={onStartOrder} user={user} selectedEntity={selectedEntity}
    onBack={() => setSel(null)} onUpdated={(c) => { setSel((cur) => ({ ...cur, ...c })); daftar.muatUlang(); onRefresh?.(); }} />;
  return (
    <div className="space-y-2 p-3" data-testid="m-customers">
      <ListToolbar testId="m-customers-bilah" count={awal ? "" : `${daftar.total.toLocaleString("id-ID")} pelanggan`} actions={<Button jenis="utama" icon={UserPlus} onClick={() => setAdding(true)} testId="m-customers-add">Tambah</Button>}>
        <SearchInput testId="m-customers-search" value={q} onChange={setQ} placeholder="Cari nama, kota, atau telepon" />
      </ListToolbar>
      {saved && <div className="notice-bar success text-xs" data-testid="m-customers-saved">{saved}</div>}
      {/* D-05 HP — form LENGKAP yang sama dengan CRM desktop (CustomerFormModal), layar penuh di HP. */}
      {adding && <MobileCustomerForm user={user} selectedEntity={selectedEntity} onClose={() => setAdding(false)} onCreated={onCreated} />}
      <ErrorNotice message={daftar.error} onRetry={daftar.muatUlang} testId="m-customers-error" />
      {awal && <EmptyState kind="loading" what="pelanggan" testId="m-customers-loading" />}
      {!awal && !daftar.error && list.length === 0 && <EmptyState kind={q ? "filtered" : "empty"} what="pelanggan" onReset={() => setQ("")} testId="m-customers-empty" />}
      <div className="divide-y divide-kn-divider">
      {list.map((c) => (
        <div key={c.id} className="flex items-center gap-1">
          <button type="button" className="m-press min-h-touch min-w-0 flex-1 py-2.5 text-left" onClick={() => setSel(c)} data-testid={`m-customer-${c.id}`}>
            <span className="flex items-baseline justify-between gap-3">
              <b className="min-w-0 truncate text-fs-16">{c.name}</b>
              {c.credit?.ar_outstanding != null && <b className="shrink-0 text-fs-14 tabular-nums">{formatCurrency(c.credit.ar_outstanding)}</b>}
            </span>
            <span className="block truncate text-fs-14 text-kn-text-2">{[c.city, c.phone, c.assigned_sales_name].filter(Boolean).join(" · ") || "Kota dan telepon belum diisi"}</span>
            {Number(c.credit?.overdue_amount) > 0 && <span className="block text-fs-14 text-kn-danger-text">Lewat tempo {formatCurrency(c.credit.overdue_amount)}</span>}
          </button>
          {c.phone && <a className="icon-button" href={waUrl(c.phone)} target="_blank" rel="noreferrer" aria-label={`WhatsApp ${c.name}`} data-testid={`m-customer-wa-${c.id}`}><MessageCircle size={18} aria-hidden="true" /></a>}
        </div>
      ))}
      </div>
      {daftar.hasMore && (
        <Button className="w-full" testId="m-customers-more" sibuk={daftar.loading} onClick={daftar.muatLagi}>{`Muat lagi (${list.length.toLocaleString("id-ID")} dari ${daftar.total.toLocaleString("id-ID")} pelanggan)`}</Button>
      )}
    </div>
  );
}

/**
 * Rincian pelanggan di HP. G5-C (S15) — isinya sama dengan kartu pelanggan di komputer: kepala angka (`CustomerCardHead`),
 * ringkasan belanja, dan bagian-bagian yang dibuka satu per satu (`crm/rincian/`). Yang khusus HP hanya kepala dengan tombol
 * jempol dan daftar tagihan yang belum lunas, karena itu yang ditagih sales di toko.
 */
export function MobileCustomerDetail({ customer: base, onBack, onUpdated, onStartOrder, user, selectedEntity }) {
  const headerBack = useSubpageBack(onBack);   // satu tombol kembali (kepala subhalaman)
  const [d, setD] = useState(null);
  const [pay, setPay] = useState(false);
  const [err, setErr] = useState("");
  const [sheet, setSheet] = useState("");
  const [note, setNote] = useState("");
  const [minta, setMinta] = useState(null);
  const [semuaTagihan, setSemuaTagihan] = useState(false);
  const customer = d ? { ...base, ...d } : base;
  const load = () => axios.get(`${API}/customers/${base.id}/360`).then((r) => { setD(r.data); setErr(""); })
    .catch((e) => setErr(apiErrorText(e, "Rincian pelanggan belum bisa dimuat.")));
  useEffect(() => { load(); }, [base.id]); // eslint-disable-line
  const saved = (text) => { setSheet(""); setNote(text); load(); };
  const bukaBagian = (key) => setMinta((m) => ({ key, n: (m?.n || 0) + 1 }));
  const boleh = new Set(d?.sections_allowed || []);
  // G1-C — "Belum lunas" = sisa piutang resmi pelanggan (`credit.ar_outstanding`, sama dengan kartu di komputer): tanpa
  // pesanan batal dan tanpa pesanan tunai. Pesanan tunai yang belum dibayar ditulis terpisah, tetap bisa dicatat bayar.
  // Tinjauan akhir G3 (M-7) — sisa tersamar ("••••") tetap terdaftar dan totalnya "Rp ••••".
  const { piutang, tunai } = pisahTagihan(d?.order_history);
  const open = [...piutang, ...tunai];
  const outstanding = d?.credit?.ar_outstanding ?? sumMoney(piutang.map(sisaPesanan));
  // Angka resmi = PT pengelola toko; pesanan PT lain (toko yang pernah pindah PT) ditulis terpisah, tidak dijumlahkan.
  const milikPt = (o) => !o.entity_id || !customer.entity_id || o.entity_id === customer.entity_id;
  const piutangLain = piutang.filter((o) => !milikPt(o));
  const telat = Number(d?.credit?.max_overdue_days || 0);
  const tampil = semuaTagihan ? open : open.slice(0, TAGIHAN_AWAL);
  const bisaPesan = onStartOrder && can(user?.permissions, "order", "create");
  const barisTagihan = (o) => {
    const late = o.payment_status === "overdue";
    return (
      <div key={o.id || o.order_id} className="flex min-h-touch items-center gap-3 border-b border-kn-divider py-1.5 last:border-b-0" data-testid={`m-customer-ar-${o.id || o.order_id}`}>
        <span className="min-w-0 flex-1"><span className="block truncate text-fs-14 font-semibold text-kn-text">{o.number}</span>
          <span className={`block text-fs-12 ${late ? "text-kn-danger-text" : "text-kn-text-2"}`}>{formatDate(o.created_at)} · {late ? "Lewat tempo" : payStatusLabel(o.payment_status)}
            {tunai.includes(o) ? " · pesanan tunai" : ""}</span></span>
        <span className="shrink-0 text-fs-14 font-semibold tabular-nums text-kn-text">sisa {formatCurrency(sisaPesanan(o))}</span>
      </div>);
  };
  return (
    <div className="space-y-3 p-3" data-testid="m-customer-detail">
      {!headerBack && <Button jenis="teks" icon={ArrowLeft} onClick={onBack} testId="m-customer-back">Pelanggan</Button>}
      <div className="m-card p-4">
        <div className="flex items-start justify-between gap-2">
          <p className="min-w-0 text-fs-16 font-bold" data-testid="m-customer-name">{customer.name}</p>
          <Button jenis="teks" kecil icon={Pencil} onClick={() => setSheet("edit")} testId="m-customer-edit-btn">Ubah</Button>
        </div>
        {d?.credit?.status === "blocked" && <p className="mb-1 flex items-center gap-1.5 text-fs-12 text-kn-danger-text"><CreditStatusPill status="blocked" testId="m-customer-credit-status" />
          Pesanan baru tertahan sampai tunggakan dibayar atau izin kredit diberikan.</p>}
        <p className="text-fs-12 text-kn-text-2">{[customer.pic_name && `PIC ${customer.pic_name}`, customer.assigned_sales_name && `Sales ${customer.assigned_sales_name}`].filter(Boolean).join(" · ")}</p>
        <p className="flex items-center gap-1 text-fs-12 text-kn-text-2"><MapPin size={12} aria-hidden="true" /> {customer.city || "Kota belum diisi"} · <Phone size={12} aria-hidden="true" /> {customer.phone || "belum ada nomor"}</p>
        <div className="mt-3" data-testid="m-customer-outstanding">
          <p className="text-fs-12 text-kn-text-2">Belum lunas</p><p className="text-fs-20 font-bold tabular-nums text-kn-text">{formatCurrency(outstanding)}</p>
          <p className={`text-fs-12 ${telat > 0 ? "text-kn-danger-text" : "text-kn-text-2"}`}>{piutang.length - piutangLain.length} pesanan{telat > 0 ? ` · lewat tempo ${telat} hari` : ""}</p>
          {piutangLain.length > 0 && <p className="text-fs-12 text-kn-text-2" data-testid="m-customer-other-pt">Di PT lain {formatCurrency(sumMoney(piutangLain.map(sisaPesanan)))} · {piutangLain.length} pesanan</p>}
          {tunai.length > 0 && <p className="text-fs-12 text-kn-text-2" data-testid="m-customer-cash-open">Tunai belum dibayar {formatCurrency(sumMoney(tunai.map(sisaPesanan)))}</p>}
          {d?.credit && <p className="text-fs-12 text-kn-text-2" data-testid="m-customer-ar-split">Tercatat {formatCurrency(d.credit.ar_ledger || 0)} · belum dikirim {formatCurrency(d.credit.exposure || 0)}</p>}
        </div>
        <div className="mt-3 grid grid-cols-2 gap-2">
          <Button jenis="utama" icon={Wallet} disabled={!open.length} onClick={() => setPay(true)} testId="m-customer-receipt-btn">Catat bayar</Button>
          {onStartOrder && <Button icon={ShoppingCart} onClick={() => onStartOrder(customer)} testId="m-customer-new-order">Buat pesanan</Button>}
        </div>
        <div className="mt-2"><CustomerContactBar customer={customer} /></div>
      </div>
      {note && <div className="notice-bar success text-fs-13" role="status" data-testid="m-customer-note">{note}</div>}
      {err && <ErrorNotice message={err} onRetry={load} testId="m-customer-galat" />}
      {!d && !err && <p className="text-fs-13 text-kn-text-2">Memuat rincian pelanggan…</p>}
      {d && (
        <Kotak judul="Tagihan belum lunas" jumlah={open.length || undefined} testId="m-customer-tagihan">
          {!open.length && <Pesan testId="m-customer-ar-empty">Tidak ada tagihan yang belum lunas.</Pesan>}
          {tampil.map(barisTagihan)}
          {open.length > tampil.length && <Button jenis="teks" onClick={() => setSemuaTagihan(true)} testId="m-customer-ar-semua">Lihat {open.length - tampil.length} lainnya</Button>}
        </Kotak>
      )}
      {d && boleh.has("ringkasan") && (
        <Kotak judul="Batas kredit" testId="m-customer-kredit">
          <CustomerCardHead customer={customer} selectedEntity={selectedEntity} onOpenStatement={boleh.has("rekening_koran") ? () => bukaBagian("rekening_koran") : undefined} />
        </Kotak>
      )}
      {boleh.size > 0 && (
        <>
          <RingkasanBelanja customerId={base.id} selectedEntity={selectedEntity} onPesanLagi={bisaPesan ? (barang) => onStartOrder(customer, barang) : undefined}
            onLihatBarang={boleh.has("barang") ? () => bukaBagian("barang") : undefined} />
          <BagianRincian customer={customer} currentUser={user} selectedEntity={selectedEntity} bukaAwal={false} minta={minta}
            onPesanLagi={bisaPesan ? (barang) => onStartOrder(customer, barang) : undefined}
            onTindakLanjut={() => setSheet("followup")} onAlamat={saved} />
        </>
      )}
      {pay && <MobileArReceipt customer={customer} onClose={() => setPay(false)} onDone={(m) => { setPay(false); setNote(m || "Kwitansi tersimpan."); load(); }} />}
      {/* D-05 HP — "Ubah" memakai form LENGKAP desktop (dulu lembar 5 isian: nama, PIC, HP, email, kota). */}
      {sheet === "edit" && <MobileCustomerForm user={user} selectedEntity={selectedEntity} customer={customer} onClose={() => setSheet("")}
        onSaved={(c) => { saved("Data pelanggan diperbarui."); onUpdated?.(c); }} />}
      {sheet === "followup" && <CustomerFollowupSheet customer={customer} orders={open} onClose={() => setSheet("")} onSaved={() => { saved("Tindak lanjut tercatat."); bukaBagian("tindak_lanjut"); }} />}
    </div>
  );
}
