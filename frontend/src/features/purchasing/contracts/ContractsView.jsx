/**
 * ContractsView (FASE D/E · PS-06 · D-05/D-07/D-09) — Kontrak Harga: tarif, susut wajar, dan masa berlaku per mitra makloon & pemasok.
 * Harga antar-PT disimpan sebagai kontrak juga dan jumlahnya ratusan, jadi layar terbuka pada kontrak mitra & pemasok; harga
 * antar-PT dilihat lewat saringan Jenis (mengisinya di layar Harga Internal Antar-PT, D-23).
 */
import { useCallback, useEffect, useState } from "react";
import { Plus } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { can } from "../../../config/roles";
import { useAppNav } from "../../../context/AppNavContext";
import useFocusDoc from "../../../hooks/useFocusDoc";
import useProcessTypes from "../../../hooks/useProcessTypes";
import { askConfirm, askReason } from "../../../services/confirmService";
import apiErrorText from "../../../utils/apiError";
import { formatCurrency, formatDate, formatQty } from "../../../utils/formatters";
import { domainLabels } from "../../../utils/statusVocab";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import EntityBadge from "../../../components/EntityBadge";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import FocusNotice from "../../../components/FocusNotice";
import { ListToolbar, MetricRow, PageHeader, SearchInput } from "../../../components/ListPageParts";
import OkNotice from "../../../components/OkNotice";
import PaginationBar, { propHalaman } from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { openTrace } from "../../documents/trace/traceDeepLink";
import { internalPriceAccess, internalPriceSummary } from "../../interco_prices/internalPriceApi";
import { openRnd } from "../../rnd/rndDeepLink";
import { openConfig } from "../../settings/config/configDeepLink";
import { DaftarNilai, Samping, cakupan } from "../daftarBagian";
import { deleteContract, FALLBACK_BASIS_LABELS, setContractStatus } from "../makloon/makloonApi";
import { usePagedList } from "../../../hooks/usePagedList";
import ContractFormModal from "./ContractFormModal";
import ContractToleranceInline from "./ContractToleranceInline";

const NYATA = "makloon,purchase";
const JENIS = { makloon: "Makloon", purchase: "Pembelian", internal: "Harga antar-PT" };
const hariIni = () => new Date().toISOString().slice(0, 10);

export default function ContractsView({ currentUser, selectedEntity, focusDoc, onClearFocus }) {
  const { labelOf: namaProses } = useProcessTypes();
  const { go, canOpen } = useAppNav();
  const [cari, setCari] = useState("");
  const [jenis, setJenis] = useState("");
  const [segera, setSegera] = useState(false);
  const [rinci, setRinci] = useState(null);
  const [form, setForm] = useState(null);      // null = tertutup · {kontrak}
  const [notice, setNotice] = useState("");
  const [galat, setGalat] = useState("");
  const [antarPt, setAntarPt] = useState(null); // {missing_total} bila boleh melihat harga internal
  const h = usePagedList("/supplier-contracts", { search: cari, pageSize: 20,
    params: { ...cakupan(selectedEntity), contract_type: jenis === "semua" ? "" : jenis || NYATA, ...(segera ? { segera: 1 } : {}) } });
  const per = h.raw?.by_status || {};
  const jumlah = (v) => v.split(",").reduce((n, k) => n + Number(per[k] || 0), 0);

  // Sisir gerbang peran (2026-10-20): buat/ubah status/hapus = supplier_contract.create/update/delete;
  // pintasan kebijakan membuka Pusat Pengaturan (settings.view; hak ubah per setelan dari server).
  const perms = currentUser?.permissions;
  const bolehUbah = can(perms, "supplier_contract", "update");

  useEffect(() => { (async () => {
    try { if ((await internalPriceAccess()).can_view) setAntarPt((await internalPriceSummary()) || {}); }
    catch { setAntarPt(null); }
  })(); }, []);

  const muatRinci = useCallback(async (id) => { setRinci((await axios.get(`${API}/supplier-contracts/${id}`)).data); }, []);
  const segarkan = async () => { h.refresh(); if (rinci) await muatRinci(rinci.id).catch(() => setRinci(null)); };
  // PK-44 (IA-04) — tautan dokumen membuka rincian kontrak ber-id itu (sama dengan klik barisnya di daftar).
  const fokus = useFocusDoc(focusDoc, "supplier_contract", muatRinci, onClearFocus);

  // G4-01 — Hentikan/Aktifkan meminta alasan (tercatat di riwayat status), hapus meminta konfirmasi.
  async function ubahStatus(c, status) {
    const henti = status === "terminated";
    const alasan = await askReason({
      title: `${henti ? "Hentikan" : "Aktifkan"} kontrak ${c.contract_number}?`,
      message: henti
        ? `Kontrak dengan ${c.partner_name || "mitra ini"} tidak dipakai lagi untuk order dan PO baru. Dokumen yang sudah memakainya tidak berubah.`
        : `Kontrak dengan ${c.partner_name || "mitra ini"} dipakai lagi untuk order dan PO baru selama masa berlakunya.`,
      reasonLabel: henti ? "Alasan dihentikan" : "Alasan diaktifkan", confirmLabel: henti ? "Hentikan kontrak" : "Aktifkan kontrak", danger: henti,
    });
    if (alasan === null) return;
    setGalat("");
    try { await setContractStatus(c.id, status, alasan, c.status); setNotice(`${c.contract_number} ${henti ? "dihentikan" : "diaktifkan"}.`); await segarkan(); }
    catch (e) { setGalat(apiErrorText(e, "Status kontrak tidak bisa diubah.")); }
  }
  async function hapus(c) {
    if (!(await askConfirm({ title: `Hapus kontrak ${c.contract_number}?`, confirmLabel: "Hapus kontrak", danger: true,
      message: `Tarif, susut, dan toleransi untuk ${c.partner_name || "mitra ini"} ikut terhapus dan tidak bisa dikembalikan. Kontrak yang sudah dipakai order atau PO tidak bisa dihapus, hentikan saja.` }))) return;
    setGalat("");
    try { await deleteContract(c.id); setRinci(null); setNotice(`${c.contract_number} dihapus.`); h.refresh(); }
    catch (e) { setGalat(apiErrorText(e, "Kontrak tidak bisa dihapus.")); }
  }

  const untuk = (c) => (c.contract_type === "makloon" ? namaProses(c.process_type) || "Makloon" : JENIS[c.contract_type] || c.contract_type);
  const satuanTarif = (c) => { const t = FALLBACK_BASIS_LABELS[c.tariff_basis] || c.tariff_basis || ""; return t.charAt(0).toLowerCase() + t.slice(1); };
  const lewat = (c) => c.status === "active" && c.valid_to && c.valid_to < hariIni();
  const berlaku = (c) => (c.valid_to ? <>{formatDate(c.valid_to)}{lewat(c) && <Samping perlu>sudah lewat</Samping>}</> : "Tanpa batas");
  const kolom = [
    { key: "partner_name", header: "Mitra atau pemasok", mobile: "title", lebar: 230, render: (c) => <span className="font-semibold">{c.partner_name || "—"}</span> },
    { key: "contract_number", header: "Nomor", mobile: "subtitle" },
    { key: "untuk", header: "Untuk", priority: 2, render: untuk },
    { key: "barang", header: "Barang", priority: 3, lebar: 220, render: (c) => c.product_name || "Semua barang" },
    { key: "tarif", header: "Tarif", align: "right", mobile: "amount", render: (c) => <>{formatCurrency(c.tariff_rate || 0)}<Samping>{satuanTarif(c)}</Samping></> },
    { key: "valid_to", header: "Berlaku sampai", priority: 1, render: berlaku },
    { key: "status", header: "Status", mobile: "badge", render: (c) => <StatusBadge domain="kontrak_harga" status={c.status} /> },
  ];
  const CSV = [
    { key: "contract_number", header: "Nomor" }, { header: "Jenis", get: (c) => JENIS[c.contract_type] || c.contract_type }, { key: "partner_name", header: "Mitra atau Pemasok" },
    { header: "Untuk", get: untuk }, { header: "Barang", get: (c) => c.product_name || "Semua barang" }, { header: "Tarif", type: "int", get: (c) => c.tariff_rate || 0 },
    { header: "Satuan Tarif", get: satuanTarif }, { header: "Susut Wajar (%)", type: "num", get: (c) => c.shrinkage_pct || 0 }, { header: "Toleransi (%)", type: "num", get: (c) => c.tolerance_pct ?? "" },
    { key: "valid_from", header: "Berlaku dari", type: "date" }, { key: "valid_to", header: "Berlaku sampai", type: "date" },
    { header: "Status", get: (c) => domainLabels("kontrak_harga")[c.status] || c.status },
  ];
  const kartu = (k, label) => ({ label, value: jumlah(k), testId: `contracts-metric-${k}`, active: jenis === k && !segera,
    onClick: () => { setSegera(false); setJenis(jenis === k && !segera ? "" : k); } });
  const kurang = antarPt?.missing_total || 0;

  return (
    <div data-testid="supplier-contracts-view" className="view-container">
      <PageHeader title={<span data-testid="contracts-title">Kontrak Harga</span>}
        help="Tarif, susut wajar, dan masa berlaku yang disepakati dengan mitra makloon dan pemasok. Dipakai otomatis saat membuat order makloon dan PO. Bila jumlahnya juga disepakati, pakai Kontrak Pembelian." />
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="contracts-notice" />
      <ErrorNotice message={rinci ? "" : galat} onDismiss={() => setGalat("")} testId="contracts-error" />
      <FocusNotice {...fokus} testId="contracts-focus-notice" />
      <MetricRow testId="contracts-stats" items={[kartu("makloon", "Kontrak makloon"), kartu("purchase", "Kontrak pembelian"),
        { label: "Berakhir 30 hari lagi", value: h.raw?.segera_berakhir ?? 0, testId: "contracts-metric-segera", tone: h.raw?.segera_berakhir ? "warning" : undefined, active: segera, onClick: () => setSegera(!segera) }]} />
      <ListToolbar testId="contracts-toolbar" count={`${h.total} kontrak`}
        actions={<>
          {/* D-23 — harga antar-PT diisi di satu layar; manajer & gudang memakai tab `supplier-internal-prices`. */}
          {antarPt && <Button testId="contracts-internal-link" onClick={() => go(canOpen("internal-prices") ? "internal-prices" : "supplier-internal-prices")}>
            {kurang ? `Harga antar-PT (${kurang} belum diisi)` : "Harga antar-PT"}</Button>}
          {can(perms, "settings", "view") && <Button testId="contracts-policy-button" onClick={() => openConfig({ group: "makloon", key: "makloon.contract_mode" })}>Aturan makloon</Button>}
          {can(perms, "supplier_contract", "create") && <Button jenis="utama" icon={Plus} testId="contracts-create-button" onClick={() => setForm({ kontrak: null })}>Buat kontrak</Button>}
        </>}>
        <SearchInput testId="contracts-search" placeholder="Cari nomor, mitra, atau barang" value={cari} onChange={setCari} />
        <FilterSelect testId="contracts-filter" ariaLabel="Jenis" value={jenis} onChange={(v) => { setSegera(false); setJenis(v || ""); }}
          options={[{ key: "", label: "Mitra dan pemasok", count: jumlah(NYATA) }, ...Object.entries(JENIS).map(([k, label]) => ({ key: k, label, count: jumlah(k) })),
            { key: "semua", label: "Semua jenis", count: jumlah("makloon,purchase,internal") }]} />
      </ListToolbar>
      <ResponsiveTable testId="contracts-list" what="kontrak" rows={h.items} columns={kolom} loading={h.loading} error={h.error} onRetry={h.refresh}
        onRowClick={(r) => { setGalat(""); setRinci(r); }} activeKey={rinci?.id} rowTestId={(c) => `contract-row-${c.id}`}
        filtered={Boolean(cari || jenis || segera)} onReset={() => { setCari(""); setJenis(""); setSegera(false); }}
        empty="Belum ada kontrak. Buat kontrak supaya tarif dan susut wajar terisi sendiri saat membuat order."
        footer={<PaginationBar testId="contracts-pager" label="kontrak" {...propHalaman(h)} exportConfig={{ filename: "kontrak-harga", columns: CSV, rows: h.items, fetchAll: h.fetchAll }} />} />

      {rinci && (
        <DetailPopup open testId="contract-detail" onClose={() => { setRinci(null); setGalat(""); }} error={galat} onDismissError={() => setGalat("")} title={rinci.partner_name || rinci.contract_number}
          subtitle={[rinci.contract_number, rinci.title].filter(Boolean).join(", ")} badges={<StatusBadge domain="kontrak_harga" status={rinci.status} />}
          footer={<div className="kn-modal-actions">
            {can(perms, "supplier_contract", "delete") && <Button jenis="teks" testId={`contract-delete-${rinci.id}`} onClick={() => hapus(rinci)}>Hapus</Button>}
            <Button testId={`contract-trace-${rinci.id}`} onClick={() => openTrace({ docType: "supplier_contract", docId: rinci.id, number: rinci.contract_number })}>Jejak dokumen</Button>
            {bolehUbah && (rinci.status === "active"
              ? <Button testId={`contract-terminate-${rinci.id}`} onClick={() => ubahStatus(rinci, "terminated")}>Hentikan</Button>
              : <Button testId={`contract-activate-${rinci.id}`} onClick={() => ubahStatus(rinci, "active")}>Aktifkan</Button>)}
            {bolehUbah && <Button jenis="utama" testId={`contract-open-${rinci.id}`} onClick={() => setForm({ kontrak: rinci })}>Ubah</Button>}
          </div>}>
          <DaftarNilai isi={[
            ["Jenis", JENIS[rinci.contract_type] || rinci.contract_type], ["PT", <EntityBadge key="pt" entityId={rinci.entity_id} />],
            rinci.contract_type === "makloon" && ["Proses", untuk(rinci)], ["Barang", rinci.product_name || "Semua barang"],
            ["Tarif", `${formatCurrency(rinci.tariff_rate || 0)} ${satuanTarif(rinci)}`], Number(rinci.min_charge) > 0 && ["Tagihan paling sedikit", formatCurrency(rinci.min_charge)],
            rinci.tariff_formula && ["Rumus tarif", rinci.tariff_formula],
            ...(rinci.aux_fees || []).map((a) => [a.label || "Biaya tambahan", formatCurrency(a.amount || 0)]),
            rinci.contract_type === "makloon" && ["Susut / toleransi", <ContractToleranceInline key="tol" contract={rinci} canEdit={bolehUbah && rinci.status !== "terminated"} onSaved={() => { setGalat(""); segarkan(); }} onError={setGalat} />],
            Number(rinci.moq) > 0 && ["Pesanan paling sedikit", formatQty(rinci.moq)], Number(rinci.lead_time_days) > 0 && ["Lama kerja", `${rinci.lead_time_days} hari`],
            ["Berlaku dari", rinci.valid_from ? formatDate(rinci.valid_from) : "—"], ["Berlaku sampai", berlaku(rinci)],
            // FASE F — jawaban atas "harga ini dari mana?": permintaan sample yang menjadi asal harganya.
            rinci.sample_ref && ["Asal harga", <button key="asal" type="button" className="link-button" data-testid={`contract-sample-ref-${rinci.id}`}
              onClick={() => openRnd({ view: "rnd-samples", sampleNumber: rinci.sample_ref })}>Sample {rinci.sample_ref}</button>],
            rinci.notes && ["Catatan", rinci.notes],
          ]} />
        </DetailPopup>
      )}
      {form && <ContractFormModal contract={form.kontrak} selectedEntity={selectedEntity} onClose={() => setForm(null)} onError={setGalat}
        onSaved={() => { setNotice(form.kontrak ? `${form.kontrak.contract_number} disimpan.` : "Kontrak dibuat."); setForm(null); segarkan(); }} />}
    </div>
  );
}
