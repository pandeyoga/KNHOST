/**
 * UomConversionView (FASE B · D-06/D-07) — layar “Konversi Satuan”.
 *
 * Masalah yang dijawab (KN_18 §11 D-06/D-07): perusahaan memakai banyak satuan
 * (meter, yard, kg, roll, cone, bal, lbs…) dan tiap dokumen memakai satuan yang
 * berbeda. Tanpa registry + jejak, laporan pecah dan tagihan makloon sulit diaudit.
 *
 * Lima bagian dipilih lewat satu kotak pilihan (`uom-bagian`): satuan dan faktor, aturan antar satuan (tambah/ubah/nonaktifkan,
 * audit otomatis), kalkulator (memakai server, angka layar = angka tersimpan), riwayat konversi dokumen (bukti D-07), dan
 * tautan ke pengaturan toleransi (FASE G-0).
 *
 * Nav: Produk & Harga → Konversi Satuan (admin & manager; ubah butuh izin uom:update).
 *
 * Fase 3 · P2 (D-21) — layar UTAMA "Satuan & Konversi" (`md-uoms`; alias `uom-conversions`). Dulu md-uoms merender
 * daftar master UOM (AdminView) dengan layar ini disisipkan di bawahnya → satuan tampil di dua daftar dengan nama &
 * faktor berbeda. Kini satu tabel "Satuan & faktor" (`UomUnitsPanel`: Satuan baru · Ubah faktor) + aturan konversi
 * antar satuan (kemasan, formula, faktor tetap yang belum tampil sebagai faktor satuan). L-03: pop-up aturan →
 * `FormModal`.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Plus, RefreshCw, Ruler } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import DecimalInput from "../../../components/DecimalInput";
import KNSelect from "../../../components/KNSelect";
import Button, { IconButton } from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import PaginationBar from "../../../components/PaginationBar";
import SearchInput from "../../../components/SearchInput";
import UomInputConvert from "../../../components/UomInputConvert";
import useUomConversions, { invalidateUomCache } from "../../../hooks/useUomConversions";
import { RingkasanAturan, RuleTable, UsageTable } from "./UomConversionParts";
import UomUnitsPanel, { buildUnitRows } from "./UomUnitsPanel";
import FormModal from "../../../components/FormModal";
import DesktopOnlyNotice from "../../../components/DesktopOnlyNotice";
import ConfigRedirectCard from "../../settings/config/ConfigRedirectCard";
import useDaftarLokal from "../../../hooks/useDaftarLokal";
import { can } from "../../../config/roles";
import { askConfirm } from "../../../services/confirmService";
import ProductSelect from "../../../components/ProductSelect";
import { teksBaku } from "../../../utils/decimalInput";

const BAGIAN = [
  { key: "satuan", label: "Satuan dan faktor" },
  { key: "aturan", label: "Aturan antar satuan" },
  { key: "kalkulator", label: "Kalkulator konversi" },
  { key: "riwayat", label: "Riwayat konversi dokumen" },
  { key: "pengaturan", label: "Toleransi dan penerimaan" },
];
const EKSPOR = [
  { key: "from_unit", header: "Dari" }, { key: "to_unit", header: "Ke" }, { key: "factor", header: "Faktor" }, { key: "note", header: "Catatan" },
  { key: "status", header: "Status", get: (r) => (r.status === "active" ? "Aktif" : "Nonaktif") },
];
const EMPTY_RULE = { from_unit: "", to_unit: "", kind: "fixed", factor: "", formula: "",
                     note: "", status: "active" };

export default function UomConversionView({ user }) {
  const { catalog, reload, units, dimensions, kinds, formulas, settings, unitOptions } = useUomConversions();
  const canEdit = can(user?.permissions, "uom", "update");   // Sisir gerbang peran (2026-10-20) — tulis /uom-conversions/rules
  const canCreate = can(user?.permissions, "uom", "create");

  const [bagian, setBagian] = useState("satuan");
  const [rules, setRules] = useState([]);
  const [usage, setUsage] = useState([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");
  const [filter, setFilter] = useState({ dimension: "", kind: "", status: "" });
  const [modal, setModal] = useState(null);      // {mode:'create'|'edit', data}
  const [modalErr, setModalErr] = useState("");
  const [busyId, setBusyId] = useState("");
  // kalkulator
  const [calc, setCalc] = useState({ product_id: "", qty: "1", unit: "" });

  const load = useCallback(async () => {
    setLoading(true); setErr("");
    try {
      const [r, u] = await Promise.all([
        axios.get(`${API}/uom-conversions/rules`),
        axios.get(`${API}/uom-conversions/usage`, { params: { limit: 20 } }),
      ]);
      setRules(r.data?.rules || []);
      setUsage(u.data?.usage || []);
    } catch (e) {
      setErr(e.response?.data?.detail || "Gagal memuat aturan konversi.");
    } finally { setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);

  // D-21 — faktor tetap yang sudah tampil sebagai "faktor ke satuan dasar" di tabel Satuan & faktor tidak diulang.
  const usedRuleIds = useMemo(() => buildUnitRows(catalog?.units || [], catalog?.units_master || [], rules,
    catalog?.dimensions || []).usedRuleIds, [catalog, rules]);
  const shown = useMemo(() => rules.filter((r) => !usedRuleIds.has(r.id)
    && (!filter.dimension || r.dimension === filter.dimension)
    && (!filter.kind || r.kind === filter.kind)
    && (!filter.status || r.status === filter.status)), [rules, filter, usedRuleIds]);
  const daftar = useDaftarLokal(shown, null, { pageSize: 30, reset: `${filter.dimension}|${filter.kind}|${filter.status}` });
  const jumlahStatus = (v) => rules.filter((r) => (!filter.dimension || r.dimension === filter.dimension)
    && (!filter.kind || r.kind === filter.kind) && (!v || r.status === v)).length;

  async function submitRule() {
    setModalErr("");
    const d = modal?.data || {};
    try {
      const body = {
        from_unit: d.from_unit, to_unit: d.to_unit, kind: d.kind,
        factor: teksBaku(d.factor || "0"), formula: d.formula || "",
        note: d.note || "", status: d.status || "active",
      };
      if (modal.mode === "create") {
        await axios.post(`${API}/uom-conversions/rules`, body);
      } else {
        await axios.patch(`${API}/uom-conversions/rules/${d.id}`, body);
      }
      setModal(null);
      invalidateUomCache();
      await load();
    } catch (e) {
      setModalErr(e.response?.data?.detail || "Aturan gagal disimpan.");
    }
  }

  async function toggleRule(r) {
    // UAT 24 Okt (audit UI tahap 2) — G4-20: aturan konversi GLOBAL dulu langsung dinonaktifkan sekali klik.
    const off = r.status === "active";
    const ok = await askConfirm({
      title: `${off ? "Nonaktifkan" : "Aktifkan"} aturan ${r.from_unit} ke ${r.to_unit}?`,
      message: off
        ? "Aturan ini berlaku global dan dipakai permintaan pembelian, pesanan pembelian, penerimaan barang, dan dokumen lain untuk mengubah satuan. "
          + "Setelah nonaktif, konversi di dokumen baru tidak lagi memakai aturan ini."
        : "Aturan dipakai lagi untuk konversi satuan di semua dokumen baru.",
      confirmLabel: off ? "Nonaktifkan aturan" : "Aktifkan aturan",
      danger: off,
    });
    if (!ok) return;
    setBusyId(r.id); setErr("");
    try {
      await axios.post(`${API}/uom-conversions/rules/${r.id}/status`, null,
        { params: { status: r.status === "active" ? "inactive" : "active" } });
      invalidateUomCache();
      await load();
    } catch (e) {
      setErr(e.response?.data?.detail || "Gagal mengubah status aturan.");
    } finally { setBusyId(""); }
  }

  const [calcProduct, setCalcProduct] = useState(null);   // G5-D — dicari di server (dulu 300 barang pertama)
  // Kalkulator langsung siap pakai: pilih satuan contoh dari katalog server (sedimensi dengan
  // satuan dasar, bukan satuan dasar itu sendiri). Tanpa satuan, kalkulator dulu macet di
  // "Menghitung konversi…" karena qty 1 sudah terisi tapi satuan masih kosong.
  useEffect(() => {
    if (calc.unit || !units.length) return;
    const base = calcProduct?.base_unit || "meter";
    const baseDim = (units.find((u) => u.code === base) || {}).dimension;
    const pick = units.find((u) => u.dimension === baseDim && u.code !== base) || units[0];
    if (pick) setCalc((c) => (c.unit ? c : { ...c, unit: pick.code }));
  }, [units, calc.unit, calcProduct]);

  const bukaUbah = (r) => { setModal({ mode: "edit", data: { ...r, factor: String(r.factor ?? "").replace(".", ",") } }); setModalErr(""); };
  const saring = Boolean(filter.dimension || filter.kind || filter.status || daftar.q.trim());

  return (
    <div data-testid="uom-conversion-view">
      <DesktopOnlyNotice testId="uom-desktop-notice" what="Satuan & Konversi" />
      <ListToolbar testId="uom-bilah" actions={(
        <>
          <IconButton icon={RefreshCw} label="Muat ulang" testId="uom-refresh" onClick={load} />
          {bagian === "aturan" && canEdit && (
            <Button jenis="utama" icon={Plus} testId="uom-rule-add" onClick={() => { setModal({ mode: "create", data: { ...EMPTY_RULE } }); setModalErr(""); }}>Tambah aturan</Button>
          )}
        </>
      )}>
        <FilterSelect testId="uom-bagian" ariaLabel="Bagian yang ditampilkan" value={bagian} onChange={setBagian} options={BAGIAN} />
        {bagian === "aturan" && (
          <>
            <SearchInput testId="uom-rules-search" value={daftar.q} onChange={daftar.setQ} placeholder="Cari satuan, dimensi, atau jenis" />
            <FilterSelect testId="uom-filter-dimension" ariaLabel="Dimensi" value={filter.dimension} onChange={(v) => setFilter({ ...filter, dimension: v })}
              options={[{ key: "", label: "Semua dimensi" }, ...dimensions.map((d) => ({ key: d.value, label: d.label }))]} />
            <FilterSelect testId="uom-filter-kind" ariaLabel="Jenis aturan" value={filter.kind} onChange={(v) => setFilter({ ...filter, kind: v })}
              options={[{ key: "", label: "Semua jenis" }, ...kinds.map((k) => ({ key: k.value, label: k.label }))]} />
            <FilterSelect testId="uom-filter-status" ariaLabel="Status aturan" value={filter.status} onChange={(v) => setFilter({ ...filter, status: v })}
              options={[["", "Semua status"], ["active", "Aktif"], ["inactive", "Nonaktif"]].map(([key, label]) => ({ key, label, count: jumlahStatus(key) }))} />
          </>
        )}
      </ListToolbar>
      <ErrorNotice message={err} onRetry={load} onDismiss={() => setErr("")} testId="uom-error" />

      {/* D-21 — satu tabel satuan + faktornya (master satuan / aturan / satuan dasar) */}
      {bagian === "satuan" && (
        <UomUnitsPanel catalog={catalog} rules={rules} canCreate={canCreate} canEdit={canEdit} onEditRule={bukaUbah} onChanged={async () => { await reload(); await load(); }} />
      )}

      {bagian === "aturan" && (
        <div className="space-y-2">
          <RingkasanAturan rules={rules} settings={settings} />
          <RuleTable rules={daftar.pageRows} canEdit={canEdit} busyId={busyId} loading={loading} onEdit={bukaUbah} onToggle={toggleRule}
            filtered={saring} onReset={() => { setFilter({ dimension: "", kind: "", status: "" }); daftar.setQ(""); }}
            kinds={kinds} dimensions={dimensions} formulas={formulas}
            footer={daftar.shown.length > daftar.pager.pageSize ? (
              <PaginationBar {...daftar.pager} label="aturan" testId="uom-rules-pager" exportConfig={{ filename: "aturan-konversi", rows: daftar.pageRows, fetchAll: async () => daftar.shown, columns: EKSPOR }} />
            ) : null} />
        </div>
      )}

      {/* Kalkulator konversi — memakai endpoint yang sama dengan dokumen */}
      {bagian === "kalkulator" && (
        <div data-testid="uom-calculator" className="grid max-w-3xl grid-cols-1 gap-4 text-fs-14 sm:grid-cols-2">
          <label className="block">
            <span className="field-label">Barang, boleh dikosongkan</span>
            <ProductSelect compact triggerTestId="uom-calc-product" value={calc.product_id} label="Pilih barang"
              onClear={() => { setCalcProduct(null); setCalc({ ...calc, product_id: "" }); }}
              onSelect={(p) => { setCalcProduct(p); setCalc({ ...calc, product_id: p.id, unit: calc.unit || p.base_unit || "meter" }); }} />
            <span className="mt-1 block text-fs-12 text-kn-text-2">
              {calc.product_id ? `Satuan dasar barang ini ${calcProduct?.base_unit || "meter"}`
                : "Tanpa barang, hanya satuan sejenis (yard ke meter). Pilih barang untuk konversi panjang ke berat atau faktor kemasan per barang."}
            </span>
          </label>
          <label className="block">
            <span className="field-label">Jumlah dan satuan dokumen</span>
            <UomInputConvert testId="uom-calc" productId={calc.product_id} baseUnit={calcProduct?.base_unit || "meter"}
              qty={calc.qty} onQtyChange={(v) => setCalc({ ...calc, qty: v })} unit={calc.unit} onUnitChange={(v) => setCalc({ ...calc, unit: v })} />
          </label>
        </div>
      )}

      {bagian === "riwayat" && <UsageTable usage={usage} loading={loading} />}

      {/* FASE G-0 — toleransi & kebijakan penerimaan hanya diubah di Pusat Pengaturan. */}
      {bagian === "pengaturan" && (
        <ConfigRedirectCard
          title="Toleransi konversi dan kebijakan penerimaan"
          note="Di sana juga ada simulator untuk melihat kapan sebuah selisih hanya diperingatkan dan kapan ditolak."
          group="stok-satuan"
          testId="uom-config-redirect"
          settings={[
            { key: "uom.warn_pct", label: "Ambang peringatan selisih" },
            { key: "uom.block_pct", label: "Ambang blokir selisih" },
            { key: "uom.precision", label: "Pembulatan hasil konversi" },
            { key: "uom.allow_override", label: "Boleh menimpa hasil konversi" },
            { key: "receiving.supplier_uom_input_mode", label: "Input satuan supplier" },
            { key: "receiving.block_over_remaining", label: "Blokir terima melebihi sisa PO" },
          ]}
        />
      )}

      <FormModal open={!!modal} onClose={() => setModal(null)} testId="uom-rule-modal" icon={Ruler} size="md"
        title={modal?.mode === "create" ? "Tambah aturan konversi" : "Ubah aturan konversi"}
        subtitle="Aturan berlaku global untuk semua produk. Faktor per produk (mis. 1 roll = 50 yard) diisi di data produknya dan dipakai lebih dulu daripada aturan ini."
        onSubmit={submitRule} error={modalErr} submitLabel="Simpan aturan" submitTestId="uom-rule-submit"
        submitDisabled={!modal?.data?.from_unit || !modal?.data?.to_unit}>
        {modal && (
            <div className="grid gap-2">
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <label className="grid gap-1">
                  <span className="field-label !mb-0">Satuan asal *</span>
                  <KNSelect data-testid="uom-rule-from" className="field" searchable
                    value={modal.data.from_unit} placeholder="mis. yard"
                    options={unitOptions()}
                    onValueChange={(v) => setModal({ ...modal, data: { ...modal.data, from_unit: v } })} />
                </label>
                <label className="grid gap-1">
                  <span className="field-label !mb-0">Satuan tujuan *</span>
                  <KNSelect data-testid="uom-rule-to" className="field" searchable
                    value={modal.data.to_unit} placeholder="mis. meter"
                    options={unitOptions()}
                    onValueChange={(v) => setModal({ ...modal, data: { ...modal.data, to_unit: v } })} />
                </label>
              </div>
              <label className="grid gap-1">
                <span className="field-label !mb-0">Jenis aturan *</span>
                <KNSelect data-testid="uom-rule-kind" className="field" value={modal.data.kind}
                  options={kinds.map((k) => ({ value: k.value, label: k.label }))}
                  onValueChange={(v) => setModal({ ...modal, data: { ...modal.data, kind: v } })} />
                <span className="text-fs-12 text-kn-text-2">
                  {(kinds.find((k) => k.value === modal.data.kind) || {}).note}
                </span>
              </label>
              {modal.data.kind === "formula" ? (
                <label className="grid gap-1">
                  <span className="field-label !mb-0">Formula *</span>
                  <KNSelect data-testid="uom-rule-formula" className="field"
                    value={modal.data.formula || "gsm_width"}
                    options={[{ value: "gsm_width", label: "GSM × lebar ÷ 1000 (kg per meter)" }]}
                    onValueChange={(v) => setModal({ ...modal, data: { ...modal.data, formula: v } })} />
                </label>
              ) : (
                <label className="grid gap-1">
                  <span className="field-label !mb-0">
                    Faktor (1 {modal.data.from_unit || "asal"} = ? {modal.data.to_unit || "tujuan"}) *
                  </span>
                  <DecimalInput data-testid="uom-rule-factor" className="field" min={0}
                    placeholder="mis. 0,9144" value={modal.data.factor}
                    onChange={(v) => setModal({ ...modal, data: { ...modal.data, factor: v } })} />
                </label>
              )}
              <label className="grid gap-1">
                <span className="field-label !mb-0">Catatan</span>
                <input data-testid="uom-rule-note" className="field"
                  placeholder="mis. cone benang standar pabrik A"
                  value={modal.data.note || ""}
                  onChange={(e) => setModal({ ...modal, data: { ...modal.data, note: e.target.value } })} />
              </label>
            </div>
        )}
      </FormModal>
    </div>
  );
}
