/**
 * MakloonWizard (FASE D · PS-04) — Wizard Order Makloon MULTI-TAHAP & MULTI-MITRA.
 *
 * 3 tahap: (1) Bahan & gudang → (2) Rantai proses (langkah bebas, mitra berbeda) →
 * (3) Ringkasan biaya berjenjang + simpan.
 * Rantai DIPAKSA sistem: bahan langkah N+1 = hasil langkah N (tidak bisa diketik bebas).
 */
import { useEffect, useMemo, useState } from "react";
import MoneyInput from "@/components/MoneyInput";
import { ArrowLeft, ArrowRight, Boxes, Check, Plus, Save, TriangleAlert } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import KNSelect from "../../../components/KNSelect";
import ProductSelect from "../../../components/ProductSelect";
import { formatCurrency, formatQty } from "../../../utils/formatters";
import MakloonStepEditor, { effectiveFlow } from "./MakloonStepEditor";
import { fetchEnum, fetchStages, FALLBACK_BASIS_LABELS } from "./makloonApi";
import { MATERIAL_FLOW_BADGE, NEXT_ACTION_LABELS } from "../../../constants/makloonVocab";
import FormModal from "../../../components/FormModal";
import { canCurrent } from "../../../config/roles";
import { apiErrorText } from "../../../utils/apiError";
import { PilihanPo } from "./MkoPoBahan";
import MakloonChainCheck from "./MakloonChainCheck";   // G2-E — rantai artikel di ringkasan
import { IsiHppPerkiraan } from "../../catalog/HargaPokok";
import PelangganSelect from "../../crm/picker/PelangganSelect";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { Bagian } from "../../../components/Kotak";
import DecimalInput from "../../../components/DecimalInput";
import { parseDecimal, teksBaku } from "../../../utils/decimalInput";

const MODE_OPTS = [
  { value: "process_only", label: "Proses Saja (bahan dari stok)" },
  { value: "buy_process", label: "Beli + Proses (buat PO bahan)" },
];

const emptyStep = () => ({
  // FASE T — `stage_code` adalah pilihan utama petugas (dari master Tahapan Proses);
  // `process_type` mengikutinya dan tetap dikirim untuk mesin tarif/estimasi.
  stage_code: "", material_flow: "",
  // MP-T2 — tanpa tahap bawaan (dulu "tenun"): tahap dipilih dari yang menerima tahap bahan masuk.
  process_type: "", makloon_id: "", makloon_name: "", output_product_id: "",
  output_name: "", output_unit: "", byproduct_product_id: "", byproduct_name: "",
  input_qty: "", waste_pct: "", tolerance_pct: "", byproduct_pct: "",
  tariff_basis: "", tariff_rate: "", tariff_formula: "", ppi: "", colors: "", repeats: "",
  yield_factor: "", yield_override_reason: "", aux_fees: [],
});

/** Syarat simpan yang bisa langsung diisi di ringkasan → contoh isiannya. */
const ISIAN_SYARAT = {
  manual_material_reason: "mis. jumlah dari pengalaman mitra",
  route_reason: "mis. pemasok kosong, produksi sendiri lebih murah",
};

export default function MakloonWizard({ selectedEntity, onClose, onSaved, onError,
                                       prefill = null, prContext = null }) {
  const [stage, setStage] = useState(1);
  const [saving, setSaving] = useState(false);
  const [warehouses, setWarehouses] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const [stageOptions, setStageOptions] = useState([]);   // FASE T — dari master
  const [basisOptions, setBasisOptions] = useState([]);
  const [err, setErr] = useState("");
  const [tanpaHpp, setTanpaHpp] = useState(prefill?.bahan_tanpa_hpp || null);   // G1-H — bahan yang harga pokoknya kosong

  const [head, setHead] = useState({
    mode: "process_only", material_product_id: "", material_name: "", material_unit: "",
    material_qty: "", from_warehouse_id: "", target_warehouse_id: "",
    supplier_id: "", supplier_name: "", material_price: "", material_po_id: "", notes: "",
    route_reason: "", manual_material_reason: "",
    route_id: "",   // G2-E — rute yang dipakai "Isi dari rute utama" (server mencocokkan rute itu lebih dulu)
    // MP-T5b (K-74) — peruntukan bahan (wajib untuk greige/PFD/PFP; server menegakkan dari pengaturan)
    purpose_kind: "", purpose_customer_id: "", purpose_store: "",
  });
  // Daftar pelanggan hanya untuk pemegang izin lihat pelanggan (peran gudang tidak) — pilihan "Untuk pelanggan" disembunyikan.
  const canPickCustomer = canCurrent("customer", "view");
  const [steps, setSteps] = useState([emptyStep()]);
  const [materialProduct, setMaterialProduct] = useState(null);
  // G1-H (X1-01) — jumlah bahan hasil hitungan rute sudah membawa alasannya sendiri. Begitu jumlahnya diubah orang,
  // alasan otomatis itu tidak lagi benar: dikosongkan supaya pengubahnya menulis alasannya.
  const [alasanRute, setAlasanRute] = useState("");
  const ubahJumlahBahan = (v) => setHead((p) => ({
    ...p, material_qty: v,
    manual_material_reason: alasanRute && p.manual_material_reason === alasanRute ? "" : p.manual_material_reason }));

  useEffect(() => {
    (async () => {
      try {
        const [w, s, st, be] = await Promise.all([
          axios.get(`${API}/warehouses`).catch(() => ({ data: [] })),
          axios.get(`${API}/suppliers`).catch(() => ({ data: [] })),
          // FASE T (keputusan 4a) — pilihan langkah datang dari MASTER Tahapan Proses,
          // bukan daftar hardcode. `spk_only` menyaring tahap yang memang bisa jadi
          // langkah SPK, jadi "Benang (bahan masuk)" & "Inspeksi" tidak ikut muncul.
          fetchStages().catch(() => []),
          fetchEnum("tariff_basis").catch(() => null),
        ]);
        const whs = Array.isArray(w.data) ? w.data : [];
        setWarehouses(whs);
        setSuppliers(Array.isArray(s.data) ? s.data : []);
        const stages = Array.isArray(st) ? st : [];
        setStageOptions(stages);
        setBasisOptions((be?.values || Object.keys(FALLBACK_BASIS_LABELS).map((k) => ({ value: k, label: FALLBACK_BASIS_LABELS[k] })))
          .map((v) => ({ value: v.value, label: v.label })));
        // Cek UI UAT v3 (S9) — dulu menimpa gudang dari prefill PR (Jakarta) dengan gudang pertama di daftar.
        if (whs[0]) setHead((p) => ({ ...p, from_warehouse_id: p.from_warehouse_id || whs[0].id,
                                       target_warehouse_id: p.target_warehouse_id || whs[0].id }));
      } catch (e) { setErr("Gagal memuat data pendukung wizard — tutup lalu buka lagi."); }   // 23 Okt — di dalam wizard
    })();
  }, []); // eslint-disable-line

  // FASE E — prefill dari baris PR (1 klik): bahan/mitra/kontrak/qty diturunkan
  // dari Resep Proses oleh backend, lalu user masih bisa mengubah di wizard.
  const applyPayload = (p) => {
    if (!p) return;
    setHead((prev) => ({
      ...prev,
      mode: p.mode || "process_only",
      material_product_id: p.material_product_id || "",
      material_name: p.material_name || "",
      material_unit: p.material_unit || "",
      material_qty: p.material_qty != null ? teksBaku(p.material_qty) : "",
      from_warehouse_id: p.from_warehouse_id || prev.from_warehouse_id,
      target_warehouse_id: p.target_warehouse_id || p.from_warehouse_id || prev.target_warehouse_id,
      notes: p.notes || prev.notes,
      supplier_id: p.supplier_id || prev.supplier_id,
      supplier_name: p.supplier_id ? (suppliers.find((x) => x.id === p.supplier_id)?.name || prev.supplier_name) : prev.supplier_name,
      route_id: p.route_id || "",
      manual_material_reason: p.manual_material_reason || prev.manual_material_reason,
    }));
    setAlasanRute(p.manual_material_reason || "");
    if (p.material_product_id) {
      setMaterialProduct({
        id: p.material_product_id, sku: p.material_sku || "",
        name: p.material_name || "", base_unit: p.material_unit || "", stage: p.material_stage || "",
      });
    }
    if ((p.steps || []).length) {
      setSteps(p.steps.map((s) => ({
        ...emptyStep(),
        stage_code: s.stage_code || "",
        process_type: s.process_type || "",
        makloon_id: s.makloon_id || "",
        makloon_name: s.makloon_name || "",
        recipe_id: s.recipe_id || "",
        contract_id: s.contract_id || "",
        output_product_id: s.output_product_id || "",
        // Nama & satuan hasil WAJIB dipetakan, kalau tidak kolom "Produk Hasil"
        // tampak kosong dan ringkasan rantai menampilkan "?" meski data sudah benar.
        output_name: s.output_name || "",
        output_unit: s.output_unit || "",
        byproduct_product_id: s.byproduct_product_id || "",
        byproduct_name: s.byproduct_name || "",
      })));
    }
  };
  // Kunci isi (bukan identitas objek): pintu Pesanan Pembelian mengirim `{payload: {mode}}` baru tiap render.
  const prefillKey = JSON.stringify(prefill?.payload || null);
  useEffect(() => { applyPayload(prefill?.payload); }, [prefillKey]); // eslint-disable-line

  // MP-T2 — isi langkah dari rute utama barang hasil (tahap, mitra, kontrak, resep, bahan, qty bahan).
  const [routeTarget, setRouteTarget] = useState({ product_id: "", name: "", qty: "" });
  const [routeNote, setRouteNote] = useState("");
  // G1-D MK-0 (N12-02) — peringatan rencana (GSM/lebar kosong → qty bahan tidak dihitung, bukan 1:1) tampil terpisah.
  const [routeWarns, setRouteWarns] = useState([]);
  useEffect(() => {   // prefill baris PR dari rute: qty bahan tak terhitung → peringatan yang sama
    if (prefill?.qty_ready === false) setRouteWarns([...(prefill.explain || []).slice(-1), ...(prefill.warnings || [])]);
  }, [prefillKey]); // eslint-disable-line
  const fillFromRoute = async () => {
    setErr(""); setRouteNote(""); setRouteWarns([]);
    if (!routeTarget.product_id || !(parseDecimal(routeTarget.qty) > 0)) { setErr("Pilih barang hasil dan isi jumlahnya dulu."); return; }
    try {
      const r = await axios.get(`${API}/makloon-orders/plan-from-route`, { params: { product_id: routeTarget.product_id, qty: parseDecimal(routeTarget.qty) } });
      if (!r.data.ready) { setErr(r.data.reason || "Rute belum bisa dipakai."); return; }
      applyPayload(r.data.payload);
      const ok = r.data.qty_ready !== false;
      const last = (r.data.explain || []).slice(-1)[0] || "";
      setRouteNote(`Diisi dari rute “${r.data.route?.name || ""}”. ${ok ? last : ""}`.trim());
      setRouteWarns([...(ok ? [] : [last]), ...(r.data.warnings || [])].filter(Boolean));
    } catch (e) { setErr(e.response?.data?.detail || "Gagal membaca rute."); }
  };

  // Rantai: input langkah N+1 = output langkah N (dipaksa sistem)
  useEffect(() => {
    setSteps((prev) => prev.map((s, i) => (i === 0
      ? { ...s, input_qty: head.material_qty }
      : { ...s, input_qty: prev[i - 1]?._preview?.estimate?.expected_output_qty ?? s.input_qty })));
  }, [head.material_qty, steps.length, JSON.stringify(steps.map((s) => s._preview?.estimate?.expected_output_qty))]); // eslint-disable-line

  // FASE T — setiap langkah WAJIB punya tahap. Langkah yang lahir tanpa tahap (langkah
  // baru, atau prefill dari baris PR yang hanya membawa `process_type`) dicarikan
  // tahapnya di master memakai aturan yang sama dengan jembatan kompatibilitas backend
  // (`_resolve_stage`): lewat `process_type`. Tanpa ini kartu langkah tidak bisa
  // menjelaskan apakah kainnya berubah/bergerak, dan petugas baru tahu setelah menyimpan.
  useEffect(() => {
    if (!stageOptions.length) return;
    setSteps((prev) => {
      let touched = false;
      const next = prev.map((s, i) => {
        if (s.stage_code) return s;
        // MP-T2 — hanya tahap yang menerima tahap bahan masuk; tanpa calon tunggal → dibiarkan kosong (dipilih petugas).
        const cands = stagesAccepting(inputStageAt(i, prev));
        const hit = (s.process_type && (cands.find((o) => o.process_type === s.process_type)
          || stageOptions.find((o) => o.process_type === s.process_type))) || (cands.length === 1 ? cands[0] : null);
        if (!hit) return s;
        touched = true;
        return {
          ...s,
          stage_code: hit.value,
          process_type: hit.process_type || s.process_type,
          material_flow: hit.material_flow === "either" ? (hit.material_flow_default || "moves") : "",
        };
      });
      return touched ? next : prev;
    });
  }, [stageOptions, steps.length, materialProduct?.stage]); // eslint-disable-line

  /** MP-T2 — tahap bahan masuk langkah i: bahan awal untuk langkah 1; hasil tahap sebelumnya untuk langkah berikut. */
  function inputStageAt(i, list = steps) {
    if (i === 0) return materialProduct?.stage || "";
    const prevStg = stageOptions.find((o) => o.value === list[i - 1]?.stage_code);
    if (!prevStg) return "";
    if (prevStg.changes_stage === false) return inputStageAt(i - 1, list);
    return prevStg.to_stage || "";
  }
  function stagesAccepting(inStage) {
    return stageOptions.filter((o) => !inStage || !o.from_stage || o.from_stage === inStage);
  }

  const inputProductFor = (i) => {
    if (i === 0) return materialProduct;
    const prev = steps[i - 1];
    // FASE T — tahap yang tidak mengubah kain meneruskan kain yang SAMA ke langkah
    // berikutnya (mis. Screen di tengah rantai pre-treatment → printing). Kalau di sini
    // tetap dibaca `output_product_id` (yang memang kosong), langkah sesudahnya tampak
    // "belum punya bahan" padahal rantainya utuh.
    const stg = stageOptions.find((o) => o.value === prev?.stage_code);
    if (stg?.changes_stage === false) return inputProductFor(i - 1);
    return prev?.output_product_id
      ? { id: prev.output_product_id, name: prev.output_name, base_unit: prev.output_unit }
      : null;
  };

  const stageOf = (s) => stageOptions.find((o) => o.value === s.stage_code) || null;

  /** Peringatan yang TIDAK memblokir (keputusan pemilik 3b) — disebut sebelum simpan. */
  const softWarnings = useMemo(() => {
    const out = [];
    steps.forEach((s, i) => {
      const stg = stageOf(s);
      const srvWarn = s._preview?.stage?.warnings || [];
      srvWarn.forEach((w) => out.push(`Langkah ${i + 1}: ${w}`));
      if (!srvWarn.length && stg?.needs_vendor && !s.makloon_id) {
        out.push(`Langkah ${i + 1} (${stg.label || stg.value}): tahap ini dikerjakan mitra, `
          + "tetapi mitra makloon belum dipilih. SPK tetap bisa disimpan — pilih mitra "
          + "sebelum Issue/Catat Jasa.");
      }
    });
    return out;
  }, [steps, stageOptions]); // eslint-disable-line

  const whOpts = useMemo(() => warehouses.map((w) => ({ value: w.id, label: `${w.name} (${w.code})` })), [warehouses]);
  const supOpts = useMemo(
    () => [{ value: "", label: "— Pilih supplier —" }, ...suppliers.map((s) => ({ value: s.id, label: s.name }))],
    [suppliers]);

  const plannedService = steps.reduce((a, s) => a + (s._preview?.tariff?.amount || 0), 0);
  const finalStep = steps[steps.length - 1];
  const finalQty = finalStep?._preview?.estimate?.expected_output_qty || 0;
  const partners = new Set(steps.map((s) => s.makloon_id).filter(Boolean));

  const validateStage1 = () => {
    if (!head.material_product_id) return "Produk bahan wajib dipilih.";
    if (!(parseDecimal(head.material_qty) > 0)) return "Qty bahan harus lebih dari 0.";
    if (!head.from_warehouse_id) return "Gudang sumber bahan wajib dipilih.";
    if (head.mode === "buy_process" && !head.material_po_id && !head.supplier_id) return "Supplier bahan wajib dipilih untuk mode Beli + Proses.";
    return "";
  };
  const validateStage2 = () => {
    for (let i = 0; i < steps.length; i += 1) {
      const s = steps[i];
      const stg = stageOf(s);
      if (!s.stage_code) return `Langkah ${i + 1}: tahapan proses wajib dipilih.`;
      // Mitra TIDAK memblokir (keputusan pemilik 3b): SPK darurat yang mitranya belum
      // diputuskan harus tetap bisa dicatat. Kelalaian itu muncul sebagai peringatan di
      // ringkasan + tersimpan di dokumen, dan gate INV-DOMAIN-06 memerah bila tidak ada
      // satu pun mitra terdaftar untuk prosesnya.
      if (stg?.changes_stage === false) {
        // Tahap tanpa transformasi: produk hasil = kain yang sama (diisi backend).
      } else if (!s.output_product_id) {
        return `Langkah ${i + 1}: produk hasil (output) wajib dipilih.`;
      }
      if (parseDecimal(s.yield_factor) > 0 && !(s.yield_override_reason || "").trim()) {
        return `Langkah ${i + 1}: override yield wajib disertai alasan (bisa diaudit).`;
      }
    }
    return "";
  };

  const next = () => {
    const msg = stage === 1 ? validateStage1() : validateStage2();
    if (msg) { setErr(msg); return; }
    setErr("");
    setStage((v) => v + 1);
  };

  // T-26 — bahan yang sama masih akan datang dari PO yang belum dipakai (mis. order makloon yang dibatalkan): tawarkan, jangan beli dua kali.
  const [poAda, setPoAda] = useState([]);
  const jumlahBahan = parseDecimal(head.material_qty) || 0;
  useEffect(() => {
    if (head.mode !== "buy_process" || !head.material_product_id || !(jumlahBahan > 0)) { setPoAda([]); return undefined; }
    let live = true;
    const t = setTimeout(() => {
      axios.get(`${API}/makloon-orders/material-po/candidates`, { params: { product_id: head.material_product_id, qty: jumlahBahan, unit: head.material_unit,
        entity_id: selectedEntity && selectedEntity !== "all" ? selectedEntity : "" } })
        .then((r) => r.data?.items || []).catch(() => [])   // tanpa izin melihat PO: tidak ditawarkan
        .then((items) => { if (!live) return; setPoAda(items); setHead((p) => (p.material_po_id && !items.some((x) => x.id === p.material_po_id) ? { ...p, material_po_id: "" } : p)); });
    }, 300);
    return () => { live = false; clearTimeout(t); };
  }, [head.mode, head.material_product_id, head.material_unit, jumlahBahan, selectedEntity]);

  /** Payload `POST /makloon-orders` (juga dipakai pratinjau rantai artikel di ringkasan — G2-E). */
  const buildPayload = () => ({
    mode: head.mode,
    material_product_id: head.material_product_id,
    material_qty: parseDecimal(head.material_qty) || 0,
    material_unit: head.material_unit,
    from_warehouse_id: head.from_warehouse_id,
    target_warehouse_id: head.target_warehouse_id || head.from_warehouse_id,
    supplier_id: head.supplier_id, supplier_name: head.supplier_name,
    material_price: parseDecimal(head.material_price) || 0,
    ...(head.mode === "buy_process" && head.material_po_id ? { material_po_id: head.material_po_id } : {}),
    notes: head.notes,
    route_reason: head.route_reason,
    manual_material_reason: head.manual_material_reason,
    ...(head.purpose_kind ? { purpose: { kind: head.purpose_kind, customer_id: head.purpose_customer_id, store_name: head.purpose_store } } : {}),
    entity_id: selectedEntity && selectedEntity !== "all" ? selectedEntity : "",
    steps: steps.map((s, i) => {
      const stg = stageOf(s);
      const prevStg = i > 0 ? stageOf(steps[i - 1]) : null;
      // Rantai: bahan langkah ini = hasil langkah sebelumnya. Bila langkah sebelumnya
      // TIDAK mengubah kain, hasilnya adalah kain yang sama → pakai bahan yang sama.
      const inputId = i === 0
        ? head.material_product_id
        : (prevStg?.changes_stage === false
          ? (inputProductFor(i)?.id || steps[i - 1].output_product_id)
          : steps[i - 1].output_product_id);
      const out = {
        // FASE T — tahap dari master; `process_type` tetap dikirim (mesin tarif lama).
        stage_code: s.stage_code || "",
        process_type: s.process_type,
        makloon_id: s.makloon_id,
        recipe_id: s.recipe_id || "",
        contract_id: s.contract_id || "",
        input_product_id: inputId,
        output_product_id: s.output_product_id,
        byproduct_product_id: s.byproduct_product_id || "",
        byproduct_pct: parseDecimal(s.byproduct_pct) || 0,
        colors: parseInt(s.colors, 10) || 0,
        repeats: parseInt(s.repeats, 10) || 0,
      };
      // Aliran kain hanya dikirim bila master membuka dua-duanya — bila master
      // mengunci, nilai dari layar akan diabaikan backend dan hanya menambah
      // peringatan yang membingungkan.
      if (stg?.material_flow === "either") out.material_flow = effectiveFlow(stg, s);
      if (s.waste_pct !== "" && s.waste_pct != null) out.waste_pct = parseDecimal(s.waste_pct);
      if (s.tolerance_pct !== "" && s.tolerance_pct != null) out.tolerance_pct = parseDecimal(s.tolerance_pct);
      if (s.tariff_basis) out.tariff_basis = s.tariff_basis;
      if (s.tariff_rate !== "" && s.tariff_rate != null) out.tariff_rate = parseDecimal(s.tariff_rate);
      if (s.tariff_formula) out.tariff_formula = s.tariff_formula;
      if (s.ppi !== "" && s.ppi != null) out.ppi = parseDecimal(s.ppi);
      if (parseDecimal(s.yield_factor) > 0) {
        out.yield_factor = parseDecimal(s.yield_factor);
        out.yield_override_reason = s.yield_override_reason;
      }
      if ((s.aux_fees || []).length) {
        out.aux_fees = s.aux_fees
          .filter((f) => parseDecimal(f.amount) > 0)
          .map((f) => ({ code: f.code || f.label || "biaya", label: f.label || f.code || "Biaya",
                         basis: f.basis || "lumpsum", amount: parseDecimal(f.amount) || 0 }));
      }
      return out;
    }),
    ...(head.route_id ? { route_id: head.route_id } : {}),
  });

  // G2-E (MK-3) — pratinjau rantai artikel (kain dasar, rute terdaftar, data belum lengkap) saat membuka ringkasan.
  const [chain, setChain] = useState(null);
  useEffect(() => {
    if (stage !== 3) return undefined;
    let live = true;
    setChain(null);
    axios.post(`${API}/makloon-orders/chain-check`, buildPayload())
      .then((r) => { if (live) setChain(r.data || null); })
      .catch((e) => {
        const d = e.response?.data?.detail;
        if (live) setChain({ error: typeof d === "string" ? d : "Rantai artikel belum bisa diperiksa — server memeriksanya lagi saat simpan." });
      });
    return () => { live = false; };
  }, [stage]); // eslint-disable-line
  // P1-E (M-2) — semua isian yang masih diminta server, sekaligus di ringkasan. `ganjal` = belum terisi.
  const syarat = chain?.syarat || [];
  const ganjal = syarat.filter((x) => (x.kunci in ISIAN_SYARAT ? !(head[x.kunci] || "").trim() : true));
  const chainBlocks = !!chain && (chain.needs_permission || (chain.needs_reason && !(head.route_reason || "").trim()) || ganjal.length > 0);

  const save = async () => {
    const msg = validateStage1() || validateStage2();
    if (msg) { setErr(msg); setStage(msg.startsWith("Langkah") ? 2 : 1); return; }
    // G4-28 — server menolak qty bahan manual tanpa alasan (jalan mundur bila pratinjau syarat gagal dimuat).
    if (!steps.some((s) => s.recipe_id) && !(head.manual_material_reason || "").trim()) {
      setErr("Tulis dasar jumlah bahan yang diisi sendiri di langkah Bahan & Gudang."); setStage(1); return;
    }
    setSaving(true);
    setErr(""); setTanpaHpp(null);
    const payload = buildPayload();
    try {
      // FASE E — bila wizard dibuka dari baris PR, order dibuat lewat endpoint realisasi
      // agar jejak kebutuhan → realisasi (PR ↔ Order Makloon) tercatat otomatis.
      const res = prContext?.pr_id
        ? await axios.post(`${API}/purchase-requisitions/${prContext.pr_id}/realize-makloon`,
                           { line_no: prContext.line_no, payload })
        : await axios.post(`${API}/makloon-orders`, payload);
      onSaved?.(prContext?.pr_id ? res.data.makloon_order : res.data);
    } catch (e) {
      setTanpaHpp(e.response?.data?.detail?.bahan?.[0] || null);
      setErr(apiErrorText(e, "Gagal membuat order makloon."));
      setSaving(false);
    }
  };

  return (
    // Fase 4 · R3 (L-03) — lapisan `fixed inset-0` buatan sendiri → FormModal (layar penuh di HP, Esc berlapis, klik latar
    // tidak membuang isian, galat di kaki pop-up). Isi & langkah wizard tidak berubah. Testid `makloon-wizard`,
    // `wizard-stages`, `wizard-back/-next/-save` tetap.
    <FormModal open onClose={onClose} size="xl" icon={Boxes} testId="makloon-wizard" busy={saving} error={err}
      title="Buat Order Makloon"
      subtitle={prContext?.pr_number
        ? `Realisasi ${prContext.pr_number} baris ${prContext.line_no} · bahan & mitra terisi dari rute produk / resep proses`
        : "Bahan → rantai proses → simpan · tahap mengikuti Master Tahapan Proses · tarif dari kontrak"}
      footer={(
        /* G4-28 — kaki standar: semua tombol rata kanan (Batal/Kembali lalu aksi utama). */
        <div className="flex items-center justify-end gap-2">
          <button type="button" className="secondary-button" onClick={stage === 1 ? onClose : () => setStage((v) => v - 1)} data-testid="wizard-back">
            {stage === 1 ? "Batal" : <><ArrowLeft size={13} /> Kembali</>}
          </button>
          {stage < 3 ? (
            <button type="button" className="primary-button" onClick={next} data-testid="wizard-next">
              Lanjut <ArrowRight size={13} />
            </button>
          ) : (
            <button type="button" className="primary-button" onClick={save} disabled={saving || chainBlocks} data-testid="wizard-save"
              title={chainBlocks ? (chain.needs_permission ? "Butuh izin menyimpang dari rute artikel" : "Lengkapi isian yang diminta di atas") : undefined}>
              <Save size={13} /> {saving ? "Menyimpan…" : "Simpan Order Makloon"}
            </button>
          )}
        </div>
      )}>
      <div className="space-y-3">
        <div className="-mx-4 -mt-3.5 mb-1 flex flex-wrap items-center gap-2 border-b border-kn-divider bg-kn-neutral-soft px-4 py-2" data-testid="wizard-stages">
          {["Bahan & Gudang", "Rantai Proses", "Ringkasan & Simpan"].map((t, i) => (
            <div key={t} className={`flex items-center gap-1.5 rounded-full px-2.5 py-1 text-fs-12 font-semibold ${stage === i + 1 ? "bg-kn-action text-white" : stage > i + 1 ? "bg-kn-success-soft text-kn-success-text" : "bg-white text-kn-text-2 border border-kn-divider"}`}>
              {stage > i + 1 ? <Check size={11} /> : <span>{i + 1}</span>} {t}
            </div>
          ))}
        </div>

        {tanpaHpp && (
          <div data-testid="wizard-tanpa-hpp">
            <p className="notice-bar warning"><span>{tanpaHpp.name}{tanpaHpp.sku ? ` (${tanpaHpp.sku})` : ""} belum punya harga pokok, jadi nilai order ini belum bisa dihitung.</span></p>
            <IsiHppPerkiraan bahan={tanpaHpp} onBuka={onClose} testId="wizard-isi-hpp" />
          </div>
        )}
        {stage === 1 && !prContext?.pr_id && (
          <div className="rounded-lg border border-kn-divider bg-kn-action-soft p-3" data-testid="wizard-route-fill">
            <p className="mb-2 text-fs-12 font-semibold text-kn-action">Isi dari rute produk (disarankan)</p>
            <div className="grid grid-cols-1 gap-2 md:grid-cols-[1fr_140px_auto] md:items-end">
              <Field label="Barang yang dibuat (hasil akhir)">
                <ProductSelect value={routeTarget.product_id} valueName={routeTarget.name} triggerTestId="wizard-route-product"
                  label="Pilih barang hasil…" onSelect={(p) => setRouteTarget((t) => ({ ...t, product_id: p.id, name: `${p.sku} · ${p.name}` }))} />
              </Field>
              <Field label="Jumlah hasil">
                <DecimalInput data-testid="wizard-route-qty" className="field" value={routeTarget.qty}
                  onChange={(v) => setRouteTarget((t) => ({ ...t, qty: v }))} placeholder="mis. 500" />
              </Field>
              <button type="button" className="primary-button" data-testid="wizard-route-apply" onClick={fillFromRoute}>Isi dari rute utama</button>
            </div>
            {routeNote && <p className="mt-2 text-fs-12 text-kn-success-text" data-testid="wizard-route-note">{routeNote}</p>}
          </div>
        )}
        {stage === 1 && routeWarns.length > 0 && (
          <ul className="list-disc pl-4 text-fs-12 text-kn-warning-text" data-testid="wizard-route-warn">
            {routeWarns.map((w) => <li key={w}>{w}</li>)}
          </ul>
        )}
        {stage === 1 && (
          <div className="grid gap-3 md:grid-cols-2">
            <Field label="Mode Pesanan">
              <KNSelect data-testid="wizard-mode" className="field" value={head.mode}
                onValueChange={(v) => setHead((p) => ({ ...p, mode: v }))} options={MODE_OPTS} />
            </Field>
            <Field label="Produk Bahan (input awal) *">
              <ProductSelect value={head.material_product_id} valueName={head.material_name}
                triggerTestId="wizard-material"
                onSelect={(p) => {
                  setMaterialProduct(p);
                  setHead((h) => ({ ...h, material_product_id: p.id, material_name: p.name, material_unit: p.base_unit }));
                }} />
            </Field>
            <Field label={`Qty Bahan (${head.material_unit || "unit"}) *`}>
              <DecimalInput data-testid="wizard-material-qty" className="field" value={head.material_qty}
                onChange={ubahJumlahBahan} placeholder="mis. 200" />
            </Field>
            <Field label="Gudang Sumber Bahan *">
              <KNSelect data-testid="wizard-from-wh" className="field" value={head.from_warehouse_id}
                onValueChange={(v) => setHead((p) => ({ ...p, from_warehouse_id: v }))} options={whOpts} />
            </Field>
            <Field label="Gudang Tujuan Hasil">
              <KNSelect data-testid="wizard-target-wh" className="field" value={head.target_warehouse_id}
                onValueChange={(v) => setHead((p) => ({ ...p, target_warehouse_id: v }))} options={whOpts} />
            </Field>
            {head.mode === "buy_process" && poAda.length > 0 && (
              <div className="md:col-span-2" data-testid="wizard-po-ada">
                <p className="mb-1 text-fs-14">Bahan ini masih akan datang dari PO yang belum dipakai order lain. Pakai PO itu supaya tidak terbeli dua kali?</p>
                <PilihanPo calon={poAda} pilih={head.material_po_id} onPilih={(id) => setHead((p) => ({ ...p, material_po_id: id }))} testId="wizard-po" lain="Buat PO baru" />
              </div>
            )}
            {head.mode === "buy_process" && !head.material_po_id && (
              <>
                <Field label="Supplier Bahan *">
                  <KNSelect data-testid="wizard-supplier" className="field" value={head.supplier_id}
                    onValueChange={(v) => setHead((p) => ({ ...p, supplier_id: v, supplier_name: suppliers.find((s) => s.id === v)?.name || "" }))}
                    options={supOpts} />
                </Field>
                <Field label={`Harga beli bahan per ${head.material_unit || "satuan"}`}>
                  <MoneyInput testId="wizard-material-price" className="field" value={head.material_price}
                    hint="Kosong = memakai kontrak atau harga terakhir pemasoknya"
                    onChange={(v) => setHead((p) => ({ ...p, material_price: v }))} />
                </Field>
              </>
            )}
            {!prContext?.pr_id && (
              <Field label={`Peruntukan bahan${["grey", "pfd", "pfp"].includes(materialProduct?.stage) ? " *" : ""}`}>
                <KNSelect data-testid="wizard-purpose" className="field" value={head.purpose_kind} placeholder="Pilih peruntukan"
                  onValueChange={(v) => setHead((p) => ({ ...p, purpose_kind: v }))}
                  options={[canPickCustomer && { value: "pelanggan", label: "Untuk pelanggan" }, { value: "toko", label: "Untuk toko sendiri" },
                    { value: "stok", label: "Stok" }].filter(Boolean)} />
              </Field>
            )}
            {head.purpose_kind === "pelanggan" && (
              <Field label="Pelanggan *" wadah="div">
                <PelangganSelect testId="wizard-purpose-customer" value={head.purpose_customer_id} label="Pilih pelanggan…" wajib
                  onSelect={(c) => setHead((p) => ({ ...p, purpose_customer_id: c.id }))} />
              </Field>
            )}
            {head.purpose_kind === "toko" && (
              <Field label="Nama toko *">
                <input data-testid="wizard-purpose-store" className="field" value={head.purpose_store}
                  onChange={(e) => setHead((p) => ({ ...p, purpose_store: e.target.value }))} placeholder="mis. Toko AB" />
              </Field>
            )}
            <div className="md:col-span-2">
              <Field label="Catatan">
                <input data-testid="wizard-notes" className="field" value={head.notes}
                  onChange={(e) => setHead((p) => ({ ...p, notes: e.target.value }))}
                  placeholder="mis. produksi kain printing motif A untuk SO-0007" />
              </Field>
            </div>
            {/* UAT 24 Okt (audit UI tahap 2) — G4-28: alasan qty manual baru muncul setelah bahan dipilih
                dan memang belum ada resep (dulu wajib-merah sebelum apa pun dipilih). */}
            {head.material_product_id && !steps.some((s) => s.recipe_id) && (
              <div className="md:col-span-2">
                <Field label="Alasan qty bahan manual (belum ada resep/yield) *">
                  <input data-testid="wizard-manual-material-reason" className="field" value={head.manual_material_reason}
                    onChange={(e) => setHead((p) => ({ ...p, manual_material_reason: e.target.value }))}
                    placeholder="mis. resep artikel belum diisi, qty dari pengalaman mitra" />
                </Field>
              </div>
            )}
            <div className="md:col-span-2">
              <Field label="Alasan memilih jalur makloon (diminta bila barang ini biasanya dibeli)">
                <input data-testid="wizard-route-reason" className="field" value={head.route_reason}
                  onChange={(e) => setHead((p) => ({ ...p, route_reason: e.target.value }))}
                  placeholder="mis. supplier kosong, produksi sendiri lebih murah" />
              </Field>
            </div>
          </div>
        )}

        {stage === 2 && (
          <div className="space-y-3">
            {steps.map((s, i) => (
              <MakloonStepEditor key={i} index={i} step={s} inputProduct={inputProductFor(i)} inputStage={inputStageAt(i)}
                stageOptions={stageOptions} basisOptions={basisOptions} entityId={selectedEntity}
                canRemove={steps.length > 1}
                onChange={(ns) => setSteps((p) => p.map((x, idx) => (idx === i ? ns : x)))}
                onRemove={() => setSteps((p) => p.filter((_, idx) => idx !== i))} />
            ))}
            <button type="button" data-testid="wizard-add-step" className="secondary-button w-full justify-center"
              onClick={() => setSteps((p) => [...p, emptyStep()])}>
              <Plus size={13} /> Tambah Langkah Proses (mitra boleh berbeda)
            </button>
          </div>
        )}

        {stage === 3 && (
          <div className="space-y-3" data-testid="wizard-summary">
            {syarat.length > 0 && (
              <div className="rounded-lg border border-kn-divider bg-kn-warning-soft p-3" data-testid="wizard-syarat">
                <p className="text-fs-13 font-bold text-kn-text">{ganjal.length ? "Lengkapi dulu sebelum menyimpan" : "Isian yang diminta sudah lengkap"}</p>
                <div className="mt-2 space-y-2">
                  {syarat.map((x) => (x.kunci in ISIAN_SYARAT ? (
                    <Field key={x.kunci} label={x.pesan}>
                      <input data-testid={`wizard-syarat-${x.kunci}`} className="field" value={head[x.kunci] || ""} placeholder={ISIAN_SYARAT[x.kunci]}
                        onChange={(e) => setHead((p) => ({ ...p, [x.kunci]: e.target.value }))} />
                    </Field>
                  ) : (
                    <div key={x.kunci} className="flex flex-wrap items-center gap-2 text-fs-13" data-testid={`wizard-syarat-${x.kunci}`}>
                      <span className="min-w-0 flex-1">{x.pesan}</span>
                      {x.kunci === "purpose" && <button type="button" className="secondary-button" onClick={() => setStage(1)}>Isi peruntukan</button>}
                      {x.kunci === "po_bahan" && <button type="button" className="secondary-button" data-testid="wizard-betulkan-bahan" onClick={() => setStage(1)}>Betulkan bahan</button>}
                    </div>
                  )))}
                </div>
              </div>
            )}
            <MakloonChainCheck chain={chain} reason={head.route_reason}
              onReason={(v) => setHead((p) => ({ ...p, route_reason: v }))} />
            {softWarnings.length > 0 && (
              // Peringatan yang TIDAK memblokir tetap harus DIBACA sebelum menyimpan.
              // Bila hanya muncul sesudah simpan (toast), ia hilang bersama layarnya.
              <div data-testid="wizard-soft-warnings"
                className="rounded-lg border border-kn-divider bg-kn-warning-soft px-3 py-2">
                <p className="flex items-center gap-1.5 text-fs-12 font-bold text-kn-warning-text">
                  <TriangleAlert size={12} /> Bisa disimpan, tetapi perhatikan ini
                </p>
                <ul className="mt-1 space-y-1 text-fs-12 text-kn-warning-text">
                  {softWarnings.map((w, i) => (
                    <li key={`w${i}`} data-testid={`wizard-soft-warning-${i}`}>• {w}</li>
                  ))}
                </ul>
                <p className="mt-1 text-fs-12 text-kn-warning-text">
                  Peringatan ini ikut tersimpan di dokumen SPK, jadi petugas berikutnya
                  tetap melihatnya di layar rincian.
                </p>
              </div>
            )}
            <Bagian judul="Rantai proses">
              <div className="space-y-2">
                <div className="flex flex-wrap items-center gap-1.5 text-fs-12">
                  <span className="rounded bg-kn-neutral-soft px-2 py-1 font-semibold">{head.material_name} · {formatQty(parseDecimal(head.material_qty) || 0)} {head.material_unit}</span>
                  {steps.map((s, i) => {
                    const stg = stageOf(s);
                    const noTr = stg?.changes_stage === false;
                    return (
                      <span key={i} className="flex items-center gap-1.5">
                        <ArrowRight size={12} className="text-kn-text-2" />
                        <span className={`rounded px-2 py-1 font-semibold ${
                          noTr ? "bg-kn-special-soft text-kn-special-text" : "bg-kn-action-soft text-kn-action"}`}>
                          {noTr
                            ? `${stg.label || stg.value} (kain tetap)`
                            : `${s.output_name || "?"} · ${formatQty(s._preview?.estimate?.expected_output_qty || 0)} ${s.output_unit}`}
                          <span className="ml-1 text-fs-12 font-normal text-kn-text-2">({s.makloon_name || "mitra belum dipilih"})</span>
                        </span>
                      </span>
                    );
                  })}
                </div>
                <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
                  <Kpi label="Jumlah langkah" value={steps.length} />
                  <Kpi label="Mitra terlibat" value={String(partners.size)} />
                  <Kpi label="Perkiraan hasil akhir" value={`${formatQty(finalQty)} ${finalStep?.output_unit || ""}`} tone="var(--kn-action)" />
                  <Kpi label="Rencana ongkos jasa" value={formatCurrency(plannedService)} tone="var(--kn-success-text)" />
                </div>
              </div>
            </Bagian>
            <Bagian judul="Rencana biaya per langkah">
              <ResponsiveTable testId="wizard-summary-table" rows={steps} rowKey={(_s, i) => i} rowTestId={(_s, i) => `wizard-summary-row-${i + 1}`} what="langkah"
                columns={[
                  { key: "langkah", header: "Langkah", mobile: "title", render: (s, i) => `${i + 1}. ${stageOf(s)?.label || s.stage_code || s.process_type}` },
                  { key: "makloon_name", header: "Mitra", mobile: "subtitle", lebar: 180 },
                  { key: "aliran", header: "Aliran kain", render: (s) => { const a = effectiveFlow(stageOf(s), s); return MATERIAL_FLOW_BADGE[a] || a; } },
                  { key: "berikut", header: "Langkah berikutnya", render: (s) => NEXT_ACTION_LABELS[effectiveFlow(stageOf(s), s) === "service_only" ? "record_service" : "issue"] },
                  { key: "basis", header: "Dasar tarif", render: (s) => FALLBACK_BASIS_LABELS[s._preview?.tariff?.basis] || s._preview?.tariff?.basis },
                  { key: "hasil", header: "Perkiraan hasil", align: "right", render: (s) => `${formatQty(s._preview?.estimate?.expected_output_qty || 0)} ${s.output_unit}` },
                  { key: "ongkos", header: "Ongkos jasa", align: "right", mobile: "amount", render: (s) => formatCurrency(s._preview?.tariff?.amount || 0) },
                ]} />
            </Bagian>
          </div>
        )}
      </div>

    </FormModal>
  );
}

function Field({ label, children, wadah: Wadah = "label" }) {   // wadah="div" untuk pemilih yang berisi tombol
  return (
    <Wadah className="block">
      <span className="mb-1 block text-fs-12 font-semibold text-kn-text-2">{label}</span>
      {children}
    </Wadah>
  );
}
function Kpi({ label, value, tone = "var(--kn-text)" }) {
  return (
    <div className="min-w-0">
      <p className="text-fs-12 text-kn-text-2">{label}</p>
      <p className="text-fs-14 font-bold tabular-nums leading-tight" style={{ color: tone }}>{value}</p>
    </div>
  );
}
