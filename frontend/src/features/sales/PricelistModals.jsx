/**
 * PricelistModals — pop-up "Set harga" & "Riwayat harga" layar Harga per Badan Usaha (`PricelistView`).
 * Fase 3 · P3: diekstrak dari `PricelistView.jsx` (berkas layar < 500 baris) dan dipindah ke cangkang baku
 * `FormModal` (L-03: Esc/latar aman INV-UI-01/10, layar penuh 1 kolom di HP). Isian & perilaku tidak berubah.
 */
import { useCallback, useEffect, useState } from "react";
import KNDatePicker from "@/components/KNDatePicker";
import MoneyInput from "@/components/MoneyInput";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import EntityBadge from "../../components/EntityBadge";
import FormModal from "../../components/FormModal";
import PaginationBar from "../../components/PaginationBar";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import FilterChips from "../../components/FilterChips";
import { notifySuccess } from "../../utils/feedback";
import useDaftarLokal from "../../hooks/useDaftarLokal";
import { askConfirm } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, formatDate, formatPct, todayWib } from "../../utils/formatters";
import useSimpanUsang from "../../hooks/useSimpanUsang";
import { Field } from "../rnd/RndField";
import { parseDecimal, teksBaku } from "../../utils/decimalInput";

const KOLOM_RIWAYAT = [
  { key: "sell_price", header: "Harga", type: "money" }, { key: "valid_from", header: "Mulai", type: "date" }, { key: "valid_until", header: "Sampai", type: "date" },
  { key: "effective_status", header: "Status", get: (r) => (STATUS_META[r.effective_status] || STATUS_META.inactive).label }, { key: "note", header: "Catatan" },
];

const STATUS_META = {
  current: { label: "Berlaku", tone: "success" }, scheduled: { label: "Terjadwal", tone: "info" },
  expired: { label: "Kedaluwarsa", tone: "neutral" }, inactive: { label: "Nonaktif", tone: "neutral" },
};

const LINGKUP = [{ key: "satu", label: "PT ini saja" }, { key: "semua", label: "Semua PT" }];

/** Harga barang ini di tiap PT dan pesanan berjalan yang memuatnya (PP-08/PP-09). `null` = belum terbaca. `ulang` berganti = dibaca lagi. */
function useHargaTiapPt(productId, ulang = 0) {
  const [info, setInfo] = useState(null);
  useEffect(() => {
    let hidup = true;
    axios.get(`${API}/pricelist/tiap-pt`, { params: { product_id: productId } })
      .then((r) => { if (hidup) setInfo(r.data || {}); }).catch(() => { if (hidup) setInfo({}); });
    return () => { hidup = false; };
  }, [productId, ulang]);
  return info;
}

/** Harga bertanggal akhir: sesudah tanggal itu yang dipakai harga terjadwal berikutnya atau harga global, BUKAN harga PT sebelumnya. */
export function HargaSesudah({ productId, mulai, sampai, entityId, semua, unit }) {
  const [pt, setPt] = useState([]);
  useEffect(() => {
    setPt([]);
    if (!sampai) return undefined;
    let hidup = true;
    axios.get(`${API}/pricelist/tiap-pt`, { params: { product_id: productId, mulai, sampai } })
      .then((r) => { if (hidup) setPt((r.data?.pt || []).filter((x) => x.sesudah)); }).catch(() => {});
    return () => { hidup = false; };
  }, [productId, mulai, sampai]);
  const dipakai = semua ? pt : pt.filter((x) => x.entity_id === entityId);
  if (!dipakai.length) return null;
  const kata = (x) => `${x.sesudah.source === "entity" ? "harga terjadwal berikutnya" : "harga global"} ${Number(x.sesudah.price) > 0 ? formatCurrency(x.sesudah.price) : "(belum ada)"}`;
  const sama = dipakai.every((x) => kata(x) === kata(dipakai[0]));
  return (
    <p className="text-fs-13 text-kn-warning-text" data-testid="pl-sesudah">
      Sesudah {formatDate(sampai)} dipakai {sama ? `${kata(dipakai[0])} per ${unit}` : dipakai.map((x) => `${kata(x)} di ${x.name}`).join(", ")}{dipakai.some((x) => x.source === "entity") ? ", bukan harga PT yang berlaku sekarang" : ""}.
    </p>
  );
}

/** Harga pesanan yang sudah disepakati tidak ikut berubah; daftarnya ditulis supaya yang perlu disesuaikan bisa diajukan di pesanannya. */
function PesananBerjalan({ data, unit }) {
  if (!data?.total) return null;
  return (
    <details data-testid="pl-pesanan-berjalan" className="text-fs-13">
      <summary className="cursor-pointer text-kn-text-2">{data.total} pesanan berjalan tetap memakai harga yang sudah disepakati</summary>
      <ul className="mt-1 max-h-40 space-y-0.5 overflow-y-auto">
        {data.items.map((o) => <li key={o.id} className="flex flex-wrap justify-between gap-x-3"><span>{o.number}, {o.customer_name}</span><span>{formatCurrency(o.price)} per {o.unit || unit}</span></li>)}
        {data.total > data.items.length && <li className="text-kn-text-2">dan {data.total - data.items.length} pesanan lain</li>}
      </ul>
      <p className="mt-1 text-kn-text-2">Bila ada yang memang harus ikut harga baru, ajukan lewat Ubah pesanan di pesanannya.</p>
    </details>
  );
}

export function SetPriceModal({ row, entityId, entityName, onClose, onSaved }) {
  const today = todayWib();
  const [price, setPrice] = useState(row.entity_price != null ? teksBaku(row.entity_price) : "");
  const [validFrom, setValidFrom] = useState(today);
  const [validUntil, setValidUntil] = useState("");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [localError, setLocalError] = useState("");
  const [lingkup, setLingkup] = useState("satu");
  const [alasan, setAlasan] = useState("");
  const [diBawahModal, setDiBawahModal] = useState(false);
  const [ulang, setUlang] = useState(0);
  const info = useHargaTiapPt(row.product_id, ulang);
  const pts = info?.pt || [];
  // penanda harga tiap PT dari saat layar dibuka: PT mana pun yang sudah diganti orang lain sesudahnya → diberi tahu, bukan ditimpa
  const [penanda, setPenanda] = useState(null);
  useEffect(() => { if (!penanda && info?.pt) setPenanda(Object.fromEntries(info.pt.map((x) => [x.entity_id, x.penanda || ""]))); }, [info, penanda]);

  // P1-C — harga PT yang tampil saat layar ini dibuka ikut dikirim: sudah diganti orang lain → diberi tahu dulu.
  const [dilihat] = useState({ sell_price: row.entity_price ?? null });
  const usang = useSimpanUsang(dilihat, { terapkan: (p) => { if ("sell_price" in p) setPrice(p.sell_price != null ? teksBaku(p.sell_price) : ""); } });
  const numeric = parseDecimal(price);
  const diff = Number.isFinite(numeric) ? numeric - Number(row.global_price || 0) : 0;

  const save = async () => {
    setLocalError("");
    const p = parseDecimal(price);
    if (!p || p <= 0) { setLocalError("Harga jual harus lebih dari 0."); return; }
    setSaving(true); usang.lupakan();
    try {
      await axios.post(`${API}/pricelist`, {
        product_id: row.product_id, sell_price: p, entity_id: entityId,
        valid_from: validFrom, valid_until: validUntil, note, dilihat: { ...(penanda ? { penanda } : {}), ...usang.acuan() }, semua_pt: lingkup === "semua", alasan,
      });
      onSaved(lingkup === "semua");
    } catch (e) {
      if (e?.response?.data?.detail?.code === "DI_BAWAH_MODAL") setDiBawahModal(true);
      if (usang.tangkap(e)) setUlang((n) => n + 1);   // harga tiap PT di layar ikut diperbarui
      else setLocalError(apiErrorText(e, "Gagal menyimpan harga."));
      setSaving(false);
    }
  };

  return (
    <FormModal open onClose={onClose} size="sm" title={lingkup === "semua" ? "Harga semua PT" : `Harga ${entityName}`} subtitle={`${row.product_name} (${row.sku})`}
      testId="pl-setprice-modal" busy={saving} error={localError} usang={usang} onSubmit={save} submitLabel="Simpan harga" submitTestId="pl-setprice-save">
      <div className="space-y-3">
        <p className="text-fs-14 text-kn-text-2">
          {Number(row.global_price) > 0 ? `Harga global ${formatCurrency(row.global_price)} per ${row.base_unit}` : "Belum ada harga global"}{row.hpp_ref > 0 ? `, harga pokok ${formatCurrency(row.hpp_ref)}` : ""}
        </p>
        {pts.length > 1 && <FilterChips testId="pl-lingkup" ariaLabel="Berlaku untuk" value={lingkup} onChange={(k) => setLingkup(k || "satu")} options={LINGKUP} />}
        {pts.length > 1 && (
          <dl data-testid="pl-tiap-pt" className="grid grid-cols-1 gap-x-4 gap-y-0.5 text-fs-13 sm:grid-cols-2">
            {pts.map((x) => <div key={x.entity_id} className="flex justify-between gap-2"><dt className="text-kn-text-2">{x.name}{x.source === "global" ? " (ikut global)" : ""}</dt><dd className="tabular-nums">{Number(x.price) > 0 ? formatCurrency(x.price) : "belum ada"}</dd></div>)}
          </dl>
        )}
        <Field label={`Harga jual ${lingkup === "semua" ? "semua PT" : entityName} per ${row.base_unit}`}>
          <MoneyInput testId="pl-input-price" value={price} onChange={(v) => setPrice(v)} autoFocus />
          {Number.isFinite(numeric) && numeric > 0 && (
            <span data-testid="pl-price-diff" className="mt-1 block text-fs-12 text-kn-text-2">
              {diff === 0 ? "Sama dengan harga global."
                : `${diff > 0 ? "Lebih tinggi" : "Lebih rendah"} ${formatCurrency(Math.abs(diff))} dari harga global.`}
              {row.hpp_ref > 0 && numeric < row.hpp_ref && <b className="text-kn-danger-text"> Di bawah harga pokok.</b>}
            </span>
          )}
        </Field>
        {(diBawahModal || (row.hpp_ref > 0 && numeric > 0 && numeric < row.hpp_ref)) && (
          <Field label="Alasan menjual di bawah harga pokok">
            <input data-testid="pl-input-alasan" className="field" placeholder="Contoh: menghabiskan sisa warna lama" value={alasan} onChange={(e) => setAlasan(e.target.value)} />
          </Field>
        )}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div><span className="field-label">Berlaku mulai</span><KNDatePicker data-testid="pl-input-from" value={validFrom} onChange={setValidFrom} /></div>
          <div><span className="field-label">Berlaku sampai (boleh kosong)</span><KNDatePicker data-testid="pl-input-until" value={validUntil} onChange={setValidUntil} /></div>
        </div>
        <HargaSesudah productId={row.product_id} mulai={validFrom} sampai={validUntil} entityId={entityId} semua={lingkup === "semua"} unit={row.base_unit} />
        <Field label="Catatan (boleh kosong)">
          <input data-testid="pl-input-note" className="field" placeholder="Contoh: penyesuaian harga triwulan 3" value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        <PesananBerjalan data={info?.pesanan_berjalan} unit={row.base_unit} />
        <p className="text-fs-12 text-kn-text-2">Harga lama ditutup pada tanggal mulai harga baru dan tetap terlihat di riwayat.</p>
      </div>
    </FormModal>
  );
}

// ─── Riwayat Harga Modal ─────────────────────────────────────────────────────
export function HistoryModal({ row, entityId, entities, canManage, onClose, onChanged }) {
  const [records, setRecords] = useState([]);
  const d = useDaftarLokal(records, null, { pageSize: 25 });
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");
  const [gagal, setGagal] = useState("");

  const load = useCallback(async () => {
    setLoading(true); setErr("");
    try {
      const res = await axios.get(`${API}/pricelist/records`,
        { params: { product_id: row.product_id, entity_id: entityId } });
      setRecords(Array.isArray(res.data) ? res.data : []);
    } catch (e) {
      setErr(apiErrorText(e, "Gagal memuat riwayat."));
    } finally {
      setLoading(false);
    }
  }, [row.product_id, entityId]);

  useEffect(() => { load(); }, [load]);

  const deactivate = async (id) => {
    setGagal("");
    try {
      const r = await axios.delete(`${API}/pricelist/${id}`);
      notifySuccess(`Harga dinonaktifkan. Yang dipakai sekarang ${formatCurrency(r.data?.berikutnya?.price)}${r.data?.berikutnya?.source === "global" ? " (harga global)" : ""}.`);
      load(); onChanged();
    } catch (e) {
      setGagal(apiErrorText(e, "Gagal menonaktifkan harga."));
    }
  };

  return (
    <DetailPopup open onClose={onClose} title="Riwayat harga" subtitle={row.product_name} testId="pl-history-modal" maxWidth="max-w-3xl"
      badges={<EntityBadge entityId={entityId} entities={entities} />}>
      <ErrorNotice message={gagal} onDismiss={() => setGagal("")} testId="pl-history-gagal" />
      <ResponsiveTable testId="pl-history" rows={d.pageRows} rowTestId={(r) => `pl-hist-row-${r.id}`} what="riwayat harga" loading={loading} error={err} onRetry={load}
        empty={`Belum ada harga khusus badan usaha untuk produk ini. Harga yang dipakai: harga global ${formatCurrency(row.global_price)}.`}
        columns={[
          { key: "sell_price", header: "Harga", align: "right", mobile: "amount", render: (r) => <b>{formatCurrency(r.sell_price)}</b> },
          { key: "valid_from", header: "Mulai", mobile: "title", render: (r) => formatDate(r.valid_from) },
          { key: "valid_until", header: "Sampai", render: (r) => (r.valid_until ? formatDate(r.valid_until) : "Seterusnya") },
          { key: "effective_status", header: "Status", mobile: "badge", render: (r) => {
            const m = STATUS_META[r.effective_status] || STATUS_META.inactive;
            return <StatusBadge tone={m.tone} label={m.label} />;
          } },
          { key: "note", header: "Catatan", wrap: true, render: (r) => r.note || "—" },
        ]}
        actions={canManage ? (r) => r.status !== "inactive" && <Button jenis="teks" kecil testId={`pl-deactivate-${r.id}`} onClick={() => deactivate(r.id)}>Nonaktifkan</Button> : undefined}
        footer={records.length > 25 ? <PaginationBar {...d.pager} label="harga" testId="pricelist-records-pager"
          exportConfig={{ columns: KOLOM_RIWAYAT, rows: d.pageRows, fetchAll: async () => records, filename: `riwayat-harga-${row.sku}` }} /> : null} />
    </DetailPopup>
  );
}

// ─── Impor CSV: diperiksa dulu, baru diterapkan (PG-769) ─────────────────────
const KOLOM_SOROT = [
  { key: "nama", header: "Produk", wrap: true, mobile: "title", render: (r) => <b>{r.nama || r.sku}</b> },
  { key: "sku", header: "Kode", mobile: "subtitle" },
  { key: "lama", header: "Sekarang", align: "right", render: (r) => formatCurrency(r.lama) },
  { key: "baru", header: "Di berkas", align: "right", mobile: "amount", render: (r) => <b>{formatCurrency(r.baru)}</b> },
];

export function ImporHargaModal({ berkas, entityId, entityName, onClose, onSelesai }) {
  const [hasil, setHasil] = useState(null);
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [alasan, setAlasan] = useState("");
  const [yakin, setYakin] = useState(false);
  const kirim = useCallback((isi) => axios.post(`${API}/pricelist/import`, { entity_id: entityId, csv_text: berkas.teks, ...isi }).then((r) => r.data || {}), [berkas.teks, entityId]);
  useEffect(() => {
    let hidup = true;
    kirim({ pratinjau: true }).then((d) => { if (hidup) setHasil(d); }).catch((e) => { if (hidup) setGalat(apiErrorText(e, "Gagal membaca berkas CSV.")); });
    return () => { hidup = false; };
  }, [kirim]);
  const aneh = hasil?.jumlah_tak_wajar || 0, rugi = hasil?.jumlah_di_bawah_modal || 0, jadi = hasil?.applied || 0;
  const terapkan = async () => {
    setGalat(""); setSibuk(true);
    try { onSelesai(await kirim({ tetap_lanjut: yakin, alasan, dilihat: hasil?.dilihat })); } catch (e) { setGalat(apiErrorText(e, "Impor belum diterapkan.")); setSibuk(false); }
  };
  return (
    <FormModal open onClose={onClose} title={`Impor harga ${entityName}`} subtitle={berkas.nama} testId="pl-impor" busy={sibuk || (!hasil && !galat)} error={galat}
      onSubmit={terapkan} submitTestId="pl-impor-terapkan" submitLabel={`Terapkan ${jadi} harga`} submitDisabled={!jadi || (aneh > 0 && !yakin)}>
      <div className="space-y-3 text-fs-14">
        {!hasil ? !galat && <p>Memeriksa isi berkas…</p> : <>
          <p data-testid="pl-impor-ringkas">{jadi} harga berubah, {hasil.tidak_berubah || 0} tetap, {hasil.skipped || 0} dilewati.</p>
          {(hasil.errors || []).length > 0 && <ul data-testid="pl-impor-galat" className="max-h-32 list-disc space-y-0.5 overflow-y-auto pl-5 text-fs-13 text-kn-danger-text">{hasil.errors.map((x) => <li key={x}>{x}</li>)}</ul>}
          {aneh > 0 && <>
            <p className="text-kn-warning-text" data-testid="pl-impor-aneh">{aneh} harga berubah lebih dari {formatPct(hasil.batas_wajar_pct, 1, { trim: true })}. Pastikan kolomnya tidak tertukar.</p>
            <ResponsiveTable testId="pl-impor-sorot" rows={hasil.tak_wajar} rowKey="baris" what="harga" columns={KOLOM_SOROT} />
            <label className="flex items-start gap-2"><input type="checkbox" className="mt-1" data-testid="pl-impor-yakin" checked={yakin} onChange={(e) => setYakin(e.target.checked)} /><span>Harganya memang segitu, terapkan saja</span></label>
          </>}
          {rugi > 0 && <Field label={`Alasan ${rugi} harga di bawah harga pokok`}><input data-testid="pl-impor-alasan" className="field" value={alasan} onChange={(e) => setAlasan(e.target.value)} placeholder="Tanpa alasan, barisnya dilewati" /></Field>}
        </>}
      </div>
    </FormModal>
  );
}

/** Impor yang harganya masih berlaku; satu impor dibatalkan sekaligus dan harga sebelumnya berlaku lagi. */
export function RiwayatImporModal({ entityId, entityName, onClose, onChanged }) {
  const [rows, setRows] = useState([]);
  const [status, setStatus] = useState({ loading: true, error: "" });
  const muat = useCallback(async () => {
    setStatus({ loading: true, error: "" });
    try { setRows((await axios.get(`${API}/pricelist/impor`, { params: { entity_id: entityId } })).data?.items || []); setStatus({ loading: false, error: "" }); }
    catch (e) { setStatus({ loading: false, error: apiErrorText(e, "Riwayat impor gagal dimuat.") }); }
  }, [entityId]);
  useEffect(() => { muat(); }, [muat]);
  const batalkan = async (r) => {
    const ya = await askConfirm({ title: "Batalkan impor harga ini?", confirmLabel: "Batalkan impor", testId: "pl-impor-batal-tanya",
      message: `${r.jumlah} harga dari impor ${formatDate(r.pada)} dimatikan dan harga sebelumnya berlaku lagi.` });
    if (!ya) return;
    try {
      const d = (await axios.delete(`${API}/pricelist/${r.price_id}`, { params: { satu_impor: true } })).data;
      notifySuccess(`${d.dibatalkan} harga dibatalkan.`); muat(); onChanged();
    } catch (e) { setStatus({ loading: false, error: apiErrorText(e, "Impor belum bisa dibatalkan.") }); }
  };
  return (
    <DetailPopup open onClose={onClose} title={`Impor harga ${entityName}`} subtitle="Sepuluh impor terakhir yang harganya masih berlaku" testId="pl-impor-riwayat" maxWidth="max-w-2xl">
      <ResponsiveTable testId="pl-impor-daftar" rows={rows} rowKey="impor_id" what="impor" loading={status.loading} error={status.error} onRetry={muat} empty="Belum ada impor harga yang bisa dibatalkan."
        columns={[{ key: "pada", header: "Tanggal", mobile: "title", render: (r) => formatDate(r.pada) }, { key: "oleh", header: "Oleh", render: (r) => r.oleh || "—" },
          { key: "jumlah", header: "Harga berlaku", align: "right", mobile: "amount" }]}
        actions={(r) => <Button kecil testId={`pl-impor-batal-${r.impor_id}`} onClick={() => batalkan(r)}>Batalkan</Button>} />
    </DetailPopup>
  );
}
