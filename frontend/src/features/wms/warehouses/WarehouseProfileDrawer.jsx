/**
 * Profil gudang: lokasi, fungsi, cara catat stok, aturan simpan, dan gerbang RFID. Semuanya bisa diubah pengguna karena fungsi
 * gudang bisa berubah (keputusan pemilik; PREP-C 8 Nov 2026). Bentuk kirimannya sama dengan `warehouse_profile_service`.
 */
import { useEffect, useState } from "react";
import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import KNSelect from "../../../components/KNSelect";
import useDomainEnums from "../../../hooks/useDomainEnums";
import { Centang, KelompokCentang } from "../formParts";
import { errText, listGateDevices, listTemplates, patchWarehouse, WH_ROLES } from "./warehouseApi";
import WarehouseGateSection from "./WarehouseGateSection";
import { DAFTAR_ATURAN, STOCK_MODES, STORAGE_FORMS, belumDiisi, beraturan, gatePayload, normalizeGate, toggleIn } from "./warehouseProfileUtils";

const RULE_MODES = [
  { value: "none", label: "Semua barang" },
  { value: "combined", label: "Hanya barang tertentu" },
];
const JALUR = [{ value: "", label: "Ikut bawaan" }, { value: "transit", label: "Lewat Transit" }, { value: "langsung", label: "Langsung dari gudang ini" }];
const SINGGAH = ["transit", "central_inbound", "inspection"];
const sama = (v) => ({ key: v, label: v });

export default function WarehouseProfileDrawer({ warehouse, sites = [], categories = [], entities = [], transit = [], onClose, onSaved }) {
  const [siteId, setSiteId] = useState(warehouse.site_id || "");
  const [roles, setRoles] = useState(warehouse.roles || []);
  const { options: enumOptions } = useDomainEnums();
  const activeGrades = enumOptions("grade").map((o) => o.value);
  const rules0 = warehouse.storage_rules || {};
  const [ruleMode, setRuleMode] = useState(beraturan(rules0) ? "combined" : "none");
  const [cats, setCats] = useState(rules0.categories || []);
  const [grades, setGrades] = useState(rules0.grades || []);
  const [fabrics, setFabrics] = useState(rules0.fabric_types || []);
  const [tplIds, setTplIds] = useState(rules0.template_ids || []);
  const [owners, setOwners] = useState(rules0.owner_entity_ids || []);
  const [stockMode, setStockMode] = useState(warehouse.stock_mode || "roll_tagged");
  const [storageForm, setStorageForm] = useState(warehouse.storage_form || "rack");
  const [jalur, setJalur] = useState(warehouse.jalur_kirim || "");
  const [transitId, setTransitId] = useState(warehouse.gudang_transit_id || "");
  const [gate, setGate] = useState(() => normalizeGate(warehouse.gate_config));
  const [devices, setDevices] = useState([]);
  const [templates, setTemplates] = useState([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    listGateDevices(warehouse.id).then(setDevices).catch(() => setDevices([]));
    listTemplates().then(setTemplates).catch(() => setTemplates([]));
  }, [warehouse.id]);

  const toggle = (list, setList) => (val) => { setError(""); setList(toggleIn(list, val)); };
  const terbatas = ruleMode === "combined";
  const aturan = { mode: ruleMode, ...Object.fromEntries(DAFTAR_ATURAN.map((k, i) => [k, terbatas ? [cats, grades, fabrics, tplIds, owners][i] : []])) };
  const hanyaSinggah = roles.some((r) => SINGGAH.includes(r)) && !roles.some((r) => ["storage", "material", "return"].includes(r));

  const iniTransit = roles.includes("transit");
  const kini = warehouse.jalur_kirim_efektif;

  const save = async () => {
    if (terbatas && !beraturan(aturan)) { setError("Pilih dulu barang yang boleh disimpan di gudang ini, atau pilih Semua barang."); return; }
    setSaving(true); setError("");
    try {
      await patchWarehouse(warehouse.id, {
        site_id: siteId,
        roles,
        stock_mode: stockMode,
        storage_form: storageForm,
        jalur_kirim: iniTransit ? "" : jalur,
        gudang_transit_id: !iniTransit && jalur === "transit" ? transitId : "",
        storage_rules: aturan,
        gate_config: gatePayload(gate),
      });
      onSaved(`Profil ${warehouse.name} tersimpan.`);
    } catch (e) { setError(errText(e, "Gagal menyimpan profil gudang.")); }
    finally { setSaving(false); }
  };

  const siteOpts = [{ value: "", label: "Tanpa lokasi" },
    ...sites.map((s) => ({ value: s.id, label: `${s.name}${s.city ? ` (${s.city})` : ""}` }))];
  const tplName = Object.fromEntries(templates.map((t) => [t.id, t.name]));
  const isian = (label, el, lebar = "") => <label className={`block ${lebar}`.trim()}><span className="field-label">{label}</span>{el}</label>;

  return (
    <FormModal open onClose={onClose} title={`Profil ${warehouse.name}`} size="md" testId="wh-profile-drawer" busy={saving} error={error}
      footer={({ tutup }) => (
        <>
          <Button testId="wh-profile-close" onClick={tutup} disabled={saving}>Batal</Button>
          <Button jenis="utama" testId="wh-profile-save" onClick={save} sibuk={saving}>Simpan profil</Button>
        </>
      )}>
      <div className="space-y-5">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {isian("Lokasi", <KNSelect data-testid="wh-profile-site" value={siteId} onValueChange={setSiteId} options={siteOpts} className="field w-full" placeholder="Pilih lokasi" />, "sm:col-span-2")}
          {isian("Cara catat stok", <KNSelect data-testid="wh-profile-stock-mode" value={stockMode} onValueChange={setStockMode} options={STOCK_MODES} className="field w-full" />)}
          {isian("Bentuk simpan", <KNSelect data-testid="wh-profile-storage-form" value={storageForm} onValueChange={setStorageForm} options={STORAGE_FORMS} className="field w-full" />)}
        </div>
        <KelompokCentang judul="Fungsi gudang (boleh lebih dari satu)" items={WH_ROLES} nilai={roles} onToggle={toggle(roles, setRoles)} testIdOf={(k) => `wh-profile-role-${k}`}
          testId="wh-profile-roles" />
        <section className="grid grid-cols-1 gap-3 sm:grid-cols-2" data-testid="wh-profile-jalur">
          {iniTransit ? <p className="text-fs-13 text-kn-text-2 sm:col-span-2">Barang pesanan dari gudang lain berkumpul di sini, lalu dimuat ke truk.</p> : (<>
            {isian("Barang pesanan dikirim lewat", <KNSelect data-testid="wh-profile-jalur-kirim" value={jalur} onValueChange={setJalur} options={JALUR} className="field w-full" />)}
            {jalur === "transit" && isian("Gedung Transit", <KNSelect data-testid="wh-profile-transit" value={transitId} onValueChange={setTransitId} placeholder="Pilih gedung Transit" className="field w-full"
              options={[{ value: "", label: "Yang di lokasi yang sama" }, ...transit.filter((t) => t.id !== warehouse.id).map((t) => ({ value: t.id, label: t.name }))]} />)}
            {jalur === "" && kini && <p className="text-fs-13 text-kn-text-2 sm:col-span-2" data-testid="wh-profile-jalur-kini">Sekarang {kini.cara === "transit" ? `lewat ${kini.transit_nama}` : "langsung dari gudang ini"}. {kini.sebab}.</p>}
            {kini?.peringatan && jalur !== "transit" && <p className="notice-bar warning sm:col-span-2" data-testid="wh-profile-jalur-peringatan"><span>{kini.peringatan}</span></p>}
            {jalur === "langsung" && <p className="text-fs-13 text-kn-text-2 sm:col-span-2">Barang yang sudah diambil langsung tampil di Siap dimuat gudang ini.</p>}
          </>)}
        </section>
        {roles.includes("storage") && roles.some((r) => ["transit", "central_inbound"].includes(r)) && (
          <p data-testid="wh-profile-single-note" className="text-fs-13 text-kn-text-2">Roll baru langsung tercatat tersimpan di gudang ini, tinggal ditempatkan ke bin.</p>
        )}

        <section className="space-y-3">
          {isian("Barang yang boleh disimpan", <KNSelect data-testid="wh-profile-rulemode" value={ruleMode} onValueChange={(v) => { setError(""); setRuleMode(v); }} options={RULE_MODES} className="field w-full" />)}
          {!terbatas && belumDiisi(rules0) && <p data-testid="wh-profile-belum-diisi" className="notice-bar warning"><span>Aturan gudang ini dulu dipilih tetapi belum diisi, jadi sekarang menerima semua barang.</span></p>}
          {terbatas && <p className="text-fs-13 text-kn-text-2">{hanyaSinggah ? "Gudang ini hanya disinggahi, jadi aturannya baru berlaku bila fungsinya juga Penyimpanan."
            : "Barang lain ditolak di semua jalan masuk: penerimaan, hasil makloon, retur, pindah gudang, dan Barang Masuk Manual. Yang sudah ada di sini tidak dipindah."}</p>}
          {terbatas && (
            <KelompokCentang judul="Jenis kain" testId="wh-profile-fabrics" items={enumOptions("fabric_type").map((o) => ({ key: o.value, label: o.label }))} nilai={fabrics}
              onToggle={toggle(fabrics, setFabrics)} testIdOf={(f) => `wh-profile-fabric-${f}`} catatan="Tanpa centang berarti semua jenis kain boleh." />
          )}
          {terbatas && (
            <KelompokCentang judul="Kategori" testId="wh-profile-categories" items={categories.map((c) => ({ key: c.name, label: c.name }))} nilai={cats} onToggle={toggle(cats, setCats)}
              testIdOf={(k) => `wh-profile-cat-${categories.find((c) => c.name === k)?.id}`} catatan="Tanpa centang berarti semua kategori boleh." />
          )}
          {terbatas && (
            <KelompokCentang judul="Grade" testId="wh-profile-grades" items={[...activeGrades, ...grades.filter((g) => !activeGrades.includes(g))].map(sama)} nilai={grades}
              onToggle={toggle(grades, setGrades)} testIdOf={(g) => `wh-profile-grade-${g}`} catatan="Tanpa centang berarti semua grade boleh." />
          )}
          {terbatas && (
            <>
              <div data-testid="wh-profile-templates">
                {isian("Artikel", <KNSelect data-testid="wh-profile-template-add" value="" placeholder="Semua artikel. Pilih untuk membatasi." searchable className="field w-full"
                  options={templates.filter((t) => !tplIds.includes(t.id)).map((t) => ({ value: t.id, label: t.name }))} onValueChange={(v) => v && setTplIds([...tplIds, v])} />)}
                <div className="mt-1 flex flex-wrap gap-x-5 gap-y-1">
                  {tplIds.map((t) => <Centang key={t} checked label={tplName[t] || "Artikel"} onChange={() => toggle(tplIds, setTplIds)(t)} testId={`wh-profile-template-${t}`} />)}
                </div>
              </div>
              <KelompokCentang judul="PT pemilik barang" testId="wh-profile-owners" items={entities.map((e) => ({ key: e.id, label: e.short_name || e.legal_name || e.name || "PT tanpa nama" }))}
                nilai={owners} onToggle={toggle(owners, setOwners)} testIdOf={(id) => `wh-profile-owner-${id}`} catatan="Tanpa centang berarti semua PT boleh." />
            </>
          )}
        </section>

        <WarehouseGateSection gate={gate} setGate={setGate} devices={devices} quantityMode={stockMode === "quantity"} />
      </div>
    </FormModal>
  );
}
