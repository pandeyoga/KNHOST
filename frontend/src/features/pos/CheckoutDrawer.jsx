import { useEffect, useMemo, useState } from "react";
import QcRequestPicker, { qcPayload } from "../../components/QcRequestPicker";
import {
  X, ChevronRight, ChevronLeft, Users, UserPlus, PackageCheck, Receipt,
  AlertTriangle, Layers, ShieldAlert, ShieldCheck, CreditCard, CheckCircle2, Truck, Scissors, Gift, Banknote,
} from "lucide-react";
import { isSampleCart, clampSampleQty, canSample } from "../../utils/sampleOrder";
import axios, { API } from "../../services/apiClient";
import { formatCurrency, formatQty, todayWib } from "../../utils/formatters";
import { formatUnitTotals } from "../../utils/qtyByUnit";
import { computeOrderPreview } from "../../utils/pricing";
import { convFactor } from "../../utils/uom";
import { MixedLotConfirmModal } from "../../components/MixedLotConfirmModal";
import KNSelect from "../../components/KNSelect";
import StoreCreditBadge from "../../components/StoreCreditBadge";
import CreateCustomerModal from "./CreateCustomerModal";
import TokoPicker from "../crm/picker/TokoPicker";
import OrderPriceRequestModal from "./OrderPriceRequestModal";
import { CheckoutItemCard, Row } from "./CheckoutItemCard";
import { MixedCartNotice } from "./MixedCartNotice";
import { HargaKosongNotice, barangTanpaHarga } from "./HargaKosongNotice";
import CheckoutStep3 from "./CheckoutStep3";
import PilihanLot, { AsalKota, isianLot, pilihanLotLengkap } from "./PilihanLot";   // G1-D — satu lot per kiriman
import { useTempatAmbil } from "./TempatAmbil";
import { gateBlocked } from "./CreditGateBox";
import CheckoutPaymentDestination from "./CheckoutPaymentDestination";
import { SalesTeamEditor, salesTeamError, customerDefaultTeam, useSalesTeamRules } from "./SalesTeamEditor";
import { useEffectivePrices, pickPrice, sourceMeta } from "../../hooks/useEffectivePrices";
import { useEntityScope } from "../../context/EntityScopeContext";
import { canSeeSourcing } from "../../utils/sourcingVisibility";
import { can } from "../../config/roles";
import { NON_PPN_MIN_LETTERS, countLetters } from "./CheckoutNonPpn";
import { apiErrorText } from "../../utils/apiError";
import { alamatSiapKirim, alamatUtama } from "../../utils/alamatPelanggan";   // G2-A — alamat diminta di langkah kirim
import { INTERNAL_REQUEST_REASON } from "../../components/FulfillmentInfo";
import { bagiBaris, kalimatPasokan } from "../../utils/pasokan";
import { barangKeranjang, isianServer, kurangKiriman, KURIR_KOSONG, mulaiPecah, ONGKIR_KOSONG } from "../../utils/rencanaKirim";   // G4-A
import { useEkspedisi } from "./kiriman/KurirOngkir";

const STEPS = [
  { n: 1, label: "Pelanggan", icon: Users },
  { n: 2, label: "Termin & Lot", icon: Layers },
  { n: 3, label: "Review", icon: CheckCircle2 },
];

/** EPIC5 — Checkout stepper 3 langkah. Memakai ulang preview ATP/lot/harga-khusus + gate kredit. */
export default function CheckoutDrawer({
  open, onClose, cart, setCart,
  selectedCustomer, setSelectedCustomer, selectedAddress, setSelectedAddress,
  onCreateCustomer, onSubmitOrder, settings = {}, paymentTerms = [], selectedEntity = "all", onShowDetail, user = null, city = "",
}) {
  const [step, setStep] = useState(1);
  // FASE E-3 (user story 7) — pesanan WAJIB lahir di satu badan usaha.
  const { canWrite, writeBlockHint } = useEntityScope();
  const [orderDiscount, setOrderDiscount] = useState(0);
  const [paymentTerm, setPaymentTerm] = useState("");
  // PM-T2 — cara bayar + rekening tujuan (daftar induk PM-T1 · rekening penerimaan PT pesanan).
  const [payDest, setPayDest] = useState({ method: "", account: "" });
  const payMethodRequired = Boolean(settings?.payment?.wajib_cara_bayar_di_pesanan);
  const [allowBackorder, setAllowBackorder] = useState(false);
  const [qcReq, setQcReq] = useState({ mode: "none", pct: 10 });
  const [showMixedConfirm, setShowMixedConfirm] = useState(false);
  const [showCreateCustomer, setShowCreateCustomer] = useState(false);
  const [allocation, setAllocation] = useState({ map: {}, loading: false, entityId: "" });
  const [transferRequests, setTransferRequests] = useState({});
  const [lotPlan, setLotPlan] = useState({ requires_confirmation: false, lines: [], policy: {}, loading: false });
  const [credit, setCredit] = useState(null);
  // Uji alur A1 (pelatihan 18 Nov) — izin kredit disetujui Manajer SESUDAH kotak kredit dimuat: tanpa periksa ulang tombol
  // tetap "Kredit Tertahan" (pesan izin menyuruh menekan Buat Sales Order lagi, tetapi tombolnya mati). Naikkan = muat ulang.
  const [creditTick, setCreditTick] = useState(0);
  const [needsTaxInvoice, setNeedsTaxInvoice] = useState(false);  // F6 — minta Faktur Pajak
  // TX-T1 (K-33) — pesanan tanpa PPN: hanya pemegang izin `order.tax_override` di PT PKP, wajib beralasan (PK-45).
  const [nonPpn, setNonPpn] = useState(false);
  const [nonPpnReason, setNonPpnReason] = useState("");
  const [fulfillmentMethod, setFulfillmentMethod] = useState("kirim");  // kirim | ambil (Order Pengambilan)
  const [pickupDate, setPickupDate] = useState("");
  const [pickupPilih, setPickupPilih] = useState("");
  const tempatAmbil = useTempatAmbil(city, pickupPilih);   // G1-D — satu lokasi di kota itu, hanya untuk ambil sendiri
  const lokasiAmbil = fulfillmentMethod === "ambil" ? tempatAmbil.siteId : "";
  const [lotPilih, setLotPilih] = useState({});            // G1-D — {key, approved_by}
  const [kurir, setKurir] = useState(KURIR_KOSONG);       // G4-A — kurir & penanggung ongkir yang diminta (satu kiriman)
  const [ongkir, setOngkir] = useState(ONGKIR_KOSONG);
  const [kiriman, setKiriman] = useState(null);           // G4-A — null = satu kiriman untuk semua; daftar = dipecah
  const ekspedisi = useEkspedisi(open && step === 3);
  const [deliveryDate, setDeliveryDate] = useState("");   // F-SHIP — request tgl pengiriman (opsional, metode kirim)
  const [salesTeam, setSalesTeam] = useState([]);         // F-4c REVISI — tim sales PER ORDER (prefill dari customer)
  const teamRules = useSalesTeamRules(user);              // G2-B (M31) — batas anggota PT & izin atur tim
  const [spModalItem, setSpModalItem] = useState(null);  // item yg sedang diajukan harga khusus
  // Trial 22 Okt (E10) — permintaan harga khusus UNTUK PESANAN INI: {productId: {price, reason}} → ikut baris SO.
  const [spReq, setSpReq] = useState({});
  const [spRefresh] = useState(0);                       // (harga khusus efektif dimuat sekali per checkout)
  // REVISI SAMPEL — keranjang satu jenis; mode sample punya pilihan Gratis/Berbayar (wajib) & tanpa lot/backorder.
  const sampleMode = isSampleCart(cart);
  const mixedCart = cart.some((it) => it.is_sample) && cart.some((it) => !it.is_sample);
  const [sampleBilling, setSampleBilling] = useState("");   // "free" | "paid"

  const defaultTerm = settings?.finance?.default_payment_term_code || "";
  useEffect(() => { if (!paymentTerm && defaultTerm) setPaymentTerm(defaultTerm); }, [defaultTerm]); // eslint-disable-line
  useEffect(() => { if (open) { setStep(1); setSpReq({}); setSampleBilling(""); setQcReq({ mode: "none", pct: 10 }); setPayDest({ method: "", account: "" }); setLotPilih({}); setKiriman(null); setKurir(KURIR_KOSONG); setOngkir(ONGKIR_KOSONG); } }, [open]);
  // isi keranjang berubah → pembagian lama tidak berlaku lagi
  useEffect(() => { setKiriman(null); }, [cart]);
  // F-4c REVISI — prefill tim sales dari default customer saat customer dipilih (boleh di-override per order).
  useEffect(() => { setSalesTeam(customerDefaultTeam(selectedCustomer)); }, [selectedCustomer?.id]); // eslint-disable-line
  // TX-T1 — pelanggan "Selalu minta faktur pajak" → permintaan faktur langsung tercentang (tetap bisa dilepas).
  useEffect(() => { setNeedsTaxInvoice(!!selectedCustomer?.tax_profile?.always_tax_invoice); }, [selectedCustomer?.id]); // eslint-disable-line

  // Diskon manual DIHAPUS untuk semua role — potongan harga hanya via Harga Khusus
  // (special-price) yang diajukan di detail SO & disetujui manager/admin.
  const allowItemDiscount = false;
  const allowOrderDiscount = false;
  const entityFor = selectedEntity && selectedEntity !== "all" ? selectedEntity : (selectedCustomer?.entity_id || "");

  // F1b — harga EFEKTIF per pelanggan dalam SATU panggilan (harga khusus → pelanggan →
  // PT → umum). `pickPrice` per baris menghormati qty minimum aturan harga khusus,
  // sehingga angka di review checkout SAMA dengan yang disimpan server.
  const cartIds = useMemo(() => cart.map((i) => i.product.id), [cart]);
  const { priceMap: specialMap, error: priceError, retry: retryPrices } = useEffectivePrices({
    customerId: selectedCustomer?.id || "",
    entityId: entityFor,
    productIds: cartIds,
    enabled: open && cart.length > 0,
    delay: 400,
    refreshKey: spRefresh,
  });

  // ATP / alokasi preview — debounced (baris sample dikecualikan: dipenuhi lewat potong gudang).
  const stockCart = useMemo(() => cart.filter((i) => !i.is_sample), [cart]);
  const sampleCount = cart.length - stockCart.length;
  useEffect(() => {
    if (!open || !stockCart.length) { setAllocation({ map: {}, loading: false, entityId: "" }); return undefined; }
    let cancelled = false;
    setAllocation((a) => ({ ...a, loading: true }));
    const timer = setTimeout(async () => {
      try {
        const res = await axios.post(`${API}/sales-orders/preview-allocation`, {
          entity_id: entityFor, customer_id: selectedCustomer?.id || "",
          items: stockCart.map((i) => ({ product_id: i.product.id, quantity: i.quantity, unit: i.unit })),
        });
        if (cancelled) return;
        const map = {};
        (res.data.lines || []).forEach((l) => { map[l.product_id] = l; });
        setAllocation({ map, loading: false, entityId: res.data.entity_id || entityFor, entityName: res.data.entity_name || "" });
      } catch { if (!cancelled) setAllocation({ map: {}, loading: false, entityId: "" }); }
    }, 350);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [open, stockCart, entityFor, selectedCustomer]); // eslint-disable-line

  // Lot plan (mixed-lot confirmation) — debounced.
  useEffect(() => {
    // Baris "beli per roll" tidak ikut: rollnya dipilih orang, aturan lotnya diperiksa saat roll dicadangkan.
    const lotCart = stockCart.filter((i) => i.purchase_mode !== "roll");
    if (!open || !lotCart.length || !selectedCustomer?.id) { setLotPlan({ requires_confirmation: false, lines: [], policy: {}, loading: false }); return undefined; }
    let cancelled = false;
    setLotPlan((lp) => ({ ...lp, loading: true }));
    const timer = setTimeout(async () => {
      try {
        const res = await axios.post(`${API}/sales-orders/preview-lots`, {
          entity_id: entityFor, customer_id: selectedCustomer?.id || "", fulfillment_city: city,
          fulfillment_method: fulfillmentMethod, fulfillment_site_id: lokasiAmbil,   // ambil sendiri = stok kota itu saja
          items: lotCart.map((i) => ({ product_id: i.product.id, quantity: i.quantity, unit: i.unit })),
        });
        if (cancelled) return;
        setLotPlan({ requires_confirmation: !!res.data.requires_confirmation, lines: res.data.lines || [], policy: res.data.policy || {}, options: res.data.requires_lot_choice ? res.data.lot_options || [] : [], note: res.data.lot_note || "", loading: false });
      } catch { if (!cancelled) setLotPlan({ requires_confirmation: false, lines: [], policy: {}, loading: false }); }
    }, 400);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [open, stockCart, entityFor, selectedCustomer, city, fulfillmentMethod, lokasiAmbil]); // eslint-disable-line

  // Harga per baris SETELAH menghormati qty minimum aturan harga khusus.
  // §3-C — baris sample: harga manual sales → harga master sample (quote) → harga daftar.
  const linePrices = useMemo(() => {
    const out = {};
    cart.forEach((i) => {
      if (i.is_sample) {
        if (sampleBilling === "free") { out[i.product.id] = { price: 0, has_special: false, source: "sampel_gratis" }; return; }
        const price = Number(i.sample_price) > 0 ? Number(i.sample_price) : (Number(i.sample_unit_price) > 0 ? Number(i.sample_unit_price) : Number(i.product.price || 0));
        out[i.product.id] = { price, has_special: false, source: Number(i.sample_price) > 0 ? "manual_sampel" : (i.sample_source || "harga_daftar") };
        return;
      }
      out[i.product.id] = pickPrice(specialMap[i.product.id], i.quantity);
    });
    return out;
  }, [cart, specialMap, sampleBilling]);

  const cartPriced = cart.map((item) => {
    const sp = linePrices[item.product.id];
    if (item.is_sample) return { ...item, product: { ...item.product, price: Number(sp?.price || 0) } };
    const factor = convFactor(item.product, item.unit || item.product.base_unit) ?? 1;
    // Harga dasar = harga EFEKTIF pelanggan (pelanggan → PT → umum), bukan harga umum saja.
    const basePrice = sp ? Number(sp.price) : (item.product.price || 0);
    const scaled = Math.round(basePrice * factor * 100) / 100;
    const price = sp && sp.has_special ? Number(sp.price) : scaled;
    return { ...item, product: { ...item.product, price } };
  });
  const ptPkp = settings?.tax?.is_pkp !== false;
  const canNonPpn = ptPkp && !sampleMode && can(user?.permissions, "order", "tax_override");
  const nonPpnOn = canNonPpn && nonPpn;
  const nonPpnInvalid = nonPpnOn && countLetters(nonPpnReason) < NON_PPN_MIN_LETTERS;
  const p = useMemo(() => computeOrderPreview(cartPriced, orderDiscount, settings, nonPpnOn ? { taxOverride: "non_ppn" } : {}),
    [cartPriced, orderDiscount, settings, nonPpnOn]);
  // Total BILA harga khusus disetujui (dua total berlabel — tidak ada satu angka yang bisa disangka final).
  const reqLines = cartPriced.filter((it) => !it.is_sample && spReq[it.product.id]);
  const pReq = useMemo(() => (reqLines.length ? computeOrderPreview(cartPriced.map((it) => (spReq[it.product.id] && !it.is_sample
    ? { ...it, product: { ...it.product, price: Number(spReq[it.product.id].price) } } : it)), orderDiscount, settings) : null),
  [cartPriced, spReq, orderDiscount, settings]); // eslint-disable-line react-hooks/exhaustive-deps

  // Gate kredit live.
  useEffect(() => {
    const cid = selectedCustomer?.id;
    if (!open || !cid || cart.length === 0) { setCredit(null); return undefined; }
    let active = true;
    const t = setTimeout(() => {
      // CR-T3 — termin & PT pesanan ikut dinilai (termin di luar daftar pelanggan = ditolak; angka per PT, K-29)
      axios.get(`${API}/customers/${cid}/credit-status`, { params: { amount: p.grand, term_code: paymentTerm || "",
        entity_id: entityFor && entityFor !== "all" ? entityFor : "" } })
        .then((r) => { if (active) setCredit(r.data); }).catch(() => { if (active) setCredit(null); });
    }, 350);
    return () => { active = false; clearTimeout(t); };
  }, [open, selectedCustomer, p.grand, cart.length, paymentTerm, entityFor, creditTick]); // eslint-disable-line

  // Cek UI UAT v3 (S7) — kekurangan yang bisa dipenuhi PT lain (`inter_company`) juga butuh izin backorder di server
  // ("Stok milik entitas tidak mencukupi … Aktifkan backorder"); dulu kartu backorder tidak muncul → SO ditolak tanpa jalan.
  // Trial 22 Okt (B6) — kekurangan dijumlah PER SATUAN (kg & yard tidak dicampur; dulu tertulis "unit").
  // G1-D — ambil sendiri: stok kota lain tidak ikut, jadi kekurangannya dihitung dari kota itu (pratinjau lot).
  const kurangKota = Object.fromEntries((lotPlan?.lines || []).filter((l) => l.stock_elsewhere?.length).map((l) => [l.product_id, Number(l.backorder_qty) || 0]));
  const adaKurangKota = Object.values(kurangKota).some((n) => n > 0);
  // G5-B — bagian dari kedatangan juga Pending (server menyimpannya sebagai kekurangan), jadi ikut dihitung dan disebut asalnya.
  const barisKurang = stockCart.map((i) => {
    const l = allocation.map?.[i.product.id];
    const bagi = bagiBaris(l);
    const unit = l?.unit || i.product.base_unit || "";
    const qty = bagi.datang + bagi.ptLain + bagi.kurang;
    return { id: i.product.id, nama: i.product.name, unit, qty: Math.max(qty, kurangKota[i.product.id] || 0), kalimat: qty > 0 ? kalimatPasokan(bagi, unit) : "" };
  }).filter((b) => b.qty > 0);
  const backorderByUnit = barisKurang.reduce((m, b) => ({ ...m, [b.unit]: (m[b.unit] || 0) + b.qty }), {});
  const backorderQtyTotal = Object.values(backorderByUnit).reduce((s, q) => s + q, 0);
  const hasBackorderLine = backorderQtyTotal > 0;
  // Stok sales = global: kekurangan di entitas penjual otomatis diteruskan ke admin (transfer/PO).
  useEffect(() => { if (hasBackorderLine) setAllowBackorder(true); }, [hasBackorderLine]);
  const mixedLotLines = (lotPlan?.lines || []).filter((l) => l.requires_confirmation);
  const requiresLotConfirmation = !!lotPlan?.requires_confirmation && mixedLotLines.length > 0;
  const requiresLotChoice = (lotPlan?.options || []).length > 0;
  const lotChoiceLines = requiresLotChoice ? lotPlan.lines.filter((l) => Number(l.lot_blocked_qty) > 0)
    .map((l) => ({ ...l, unit: stockCart.find((i) => i.product.id === l.product_id)?.product.base_unit || "" })) : [];
  const lotInvalid = requiresLotChoice && !(pilihanLotLengkap(lotPilih) && lotPlan.options.some((o) => o.key === lotPilih.key));
  const creditBlocked = gateBlocked(credit);   // CR-T3 — hasil akhir gerbang (izin kredit / bayar dulu sudah dihitung)
  // CR-T3 — "Termin Pembayaran" hanya memuat termin yang diizinkan profil kredit pelanggan (kosong = semua termin PT).
  const allowedTerms = credit?.gate?.allowed_term_codes || [];
  const termOptions = allowedTerms.length ? paymentTerms.filter((t) => allowedTerms.includes(t.code)) : paymentTerms;
  useEffect(() => {
    if (!allowedTerms.length || allowedTerms.includes(paymentTerm)) return;
    const pick = allowedTerms.includes(credit?.gate?.default_term_code) ? credit.gate.default_term_code : allowedTerms[0];
    if (pick) setPaymentTerm(pick);
  }, [allowedTerms.join(","), paymentTerm]); // eslint-disable-line

  const updateQty = (id, q) => setCart(cart.map((it) => it.product.id === id ? { ...it, quantity: it.is_sample ? clampSampleQty(it.product, q, it.sample_kind) : (Number(q) || 0) } : it));
  const updateDiscount = (id, d) => setCart(cart.map((it) => it.product.id === id ? { ...it, discount_percent: Math.max(0, Math.min(100, Number(d) || 0)) } : it));
  const remove = (id) => setCart(cart.filter((it) => it.product.id !== id));
  // §3-C — toggle per baris dilepas (REVISI SAMPEL: keranjang satu jenis; sample dipilih di QuickView).
  const updateSample = (id, patch) => setCart((cur) => cur.map((it) => it.product.id === id ? { ...it, ...patch } : it));
  // Sample ↔ ecer: ke ecer jumlah dipertahankan (dijual sebagai potongan berbayar biasa).
  const toggleSample = (id) => setCart((cur) => cur.map((it) => {
    if (it.product.id !== id) return it;
    if (it.is_sample) return { ...it, is_sample: false, sample_kind: undefined, sample_price: null };
    if (!canSample(it.product)) return it;
    const kind = it.sample_kind || "standard";
    return { ...it, is_sample: true, sample_kind: kind, quantity: clampSampleQty(it.product, it.quantity, kind) };
  }));

  // G4-A — satu kiriman tetap memakai isian pesanan (kurir & ongkir ikut bila diisi); dipecah = daftar kiriman.
  const barangKiriman = barangKeranjang(cart);
  const kurangPecah = kiriman ? kurangKiriman(barangKiriman, kiriman, { customer: selectedCustomer, hariIni: todayWib() }) : [];
  const adaPermintaanKurir = !sampleMode && fulfillmentMethod === "kirim" && (kurir.jenis || ongkir.ditanggung !== "kn");
  const isianKiriman = kiriman ? isianServer(barangKiriman, kiriman) : adaPermintaanKurir
    ? isianServer(barangKiriman, [{ cara: "kirim", address_id: selectedAddress, tanggal: deliveryDate, kurir, ongkir,
      jumlah: Object.fromEntries(barangKiriman.map((b) => [b.line_id, String(b.jumlah)])) }]) : [];

  const doSubmit = (confirmMixed) => {
    onSubmitOrder({
      order_discount_percent: 0, payment_term_code: paymentTerm,
      payment_method_code: payDest.method, receiving_account_id: payDest.method ? payDest.account : "",
      allow_backorder: allowBackorder, special_prices: linePrices, special_requests: spReq, confirm_mixed_lot: !!confirmMixed, ...qcPayload(qcReq),
      needs_tax_invoice: p.isPkp !== false ? needsTaxInvoice : false,
      tax_override: nonPpnOn ? "non_ppn" : "",
      tax_override_reason: nonPpnOn ? nonPpnReason.trim() : "",
      fulfillment_method: fulfillmentMethod,
      pickup_date: fulfillmentMethod === "ambil" ? pickupDate : "",
      fulfillment_site_id: lokasiAmbil,
      ...(requiresLotChoice ? isianLot(lotPilih) : {}),
      delivery_date: fulfillmentMethod === "kirim" ? deliveryDate : "",
      rencana_kirim: isianKiriman,
      sales_team: salesTeam,
      order_type: sampleMode ? "sample" : "regular",
      sample_billing: sampleMode ? sampleBilling : "",
    });
    onClose();
  };
  const handleSubmitClick = () => { if (requiresLotConfirmation) setShowMixedConfirm(true); else doSubmit(false); };

  // PK-30 (IC-09) — stok PT lain diminta lewat PERMINTAAN INTERNAL (Admin Sales menjadikannya transaksi antar-PT
  // berharga kontrak). Jalur transfer antar-PT harga pokok yang lama sudah ditutup server (410).
  const handleRequestTransfer = async (line) => {
    const qty = line.breakdown?.inter_company || 0;
    if (qty <= 0) return;
    setTransferRequests((t) => ({ ...t, [line.product_id]: { status: "requesting" } }));
    try {
      const r = await axios.post(`${API}/internal-requests`, {
        items: [{ product_id: line.product_id, quantity: qty }],
        reason: INTERNAL_REQUEST_REASON,
      });
      setTransferRequests((t) => ({ ...t, [line.product_id]: { status: "requested", number: r.data?.number || "" } }));
    } catch (e) {
      setTransferRequests((t) => ({ ...t, [line.product_id]: { status: "error", message: apiErrorText(e) } }));
    }
  };

  if (!open) return null;
  const kartuKurang = hasBackorderLine && (
    <div data-testid="backorder-option-card" className="rounded-md border border-[#F5C9A6] bg-[#FFF7EF] p-2.5">
      <div className="flex items-start gap-2">
        <AlertTriangle size={14} className="mt-0.5 shrink-0 text-[#A8221A]" />
        <div>
          <p className="text-[11.5px] font-semibold text-[#8C4A00]">{formatUnitTotals(backorderByUnit)} belum ada di {adaKurangKota
            ? tempatAmbil.cityName || "kota ini" : `stok ${allocation.entityName || "PT penjual"}`}, jadi Pending dan diatur Admin Sales.</p>
          {barisKurang.filter((b) => b.kalimat).map((b) => (
            <p key={b.id} data-testid={`backorder-line-${b.id}`} className="mt-1 text-fs-12 text-kn-text"><b>{b.nama}</b>: {b.kalimat}</p>
          ))}
          <label className="mt-1.5 flex cursor-pointer items-center gap-2">
            <input data-testid="allow-backorder-checkbox" type="checkbox" className="h-3.5 w-3.5 accent-[#0058CC]" checked={allowBackorder} onChange={(e) => setAllowBackorder(e.target.checked)} />
            <span className="text-[11.5px] font-medium text-[#1C1C1E]">Teruskan ke Admin Sales untuk dipenuhi</span>
          </label>
        </div>
      </div>
    </div>
  );
  const pilihanLot = <PilihanLot lines={lotChoiceLines} options={lotPlan.options} note={lotPlan.note} value={lotPilih} onChange={setLotPilih} />;
  const canNext1 = !!selectedCustomer;   // G2-A — alamat baru diminta di langkah 3, hanya bila dikirim
  const alamatKurang = !kiriman && fulfillmentMethod === "kirim" && !alamatSiapKirim(selectedCustomer, selectedAddress);
  const canNext2 = cart.length > 0 && !mixedCart && !lotPlan.loading && !lotInvalid && (!sampleMode || !!sampleBilling);
  const billingInvalid = sampleMode && !sampleBilling;
  const hargaKosong = barangTanpaHarga(cart, linePrices, settings);   // G1-I (X1-18) — server menolak harga Rp0
  const pickupInvalid = !kiriman && fulfillmentMethod === "ambil" && (!pickupDate || !tempatAmbil.siteId);
  // G2-B putaran 1 (M7) — tanpa izin atur tim, tim terkunci (server memakai tim pelanggan): tidak memblokir checkout
  const teamInvalid = teamRules.can_set_team && !!salesTeamError(salesTeam, teamRules.max_members);
  const payMethodMissing = payMethodRequired && !payDest.method;   // PM-T2 — pengaturan PT mewajibkan cara bayar
  // Trial 22 Okt (E1) — banding dengan "hari ini" WIB; toISOString() = UTC → pagi hari "hari ini" dianggap lampau/kemarin.
  // 15 Nov: dulu memakai zona PERANGKAT (sama salahnya di perangkat berzona UTC) → kini todayWib().
  const todayLocal = todayWib();
  const deliveryInvalid = !kiriman && fulfillmentMethod === "kirim" && !!deliveryDate && deliveryDate < todayLocal;

  return (
    <div className="fixed inset-0 z-[110] flex justify-end bg-black/40" data-testid="checkout-drawer">
      <div className="flex h-full w-full max-w-[520px] flex-col bg-[#F7F8FA] shadow-2xl">
        {/* Header + stepper */}
        <div className="border-b border-[#EFF0F2] bg-white px-4 py-3">
          <div className="flex items-center justify-between">
            <h2 className="text-[15px] font-bold">{sampleMode ? <span data-testid="checkout-sample-title" className="flex items-center gap-2"><Scissors size={15} className="text-[#9A5B00]" /> Checkout Pesanan Sample</span> : "Checkout"}</h2>
            <button data-testid="checkout-close" className="icon-button" onClick={onClose} aria-label="Tutup"><X size={18} /></button>
          </div>
          {sampleMode && <p data-testid="checkout-sample-banner" className="mt-1.5 rounded-md border border-[#F3D9A4] bg-[#FFF9EC] px-2.5 py-1.5 text-[11px] text-[#9A5B00]">Pesanan <b>SAMPEL</b> (nomor SOS-) — terpisah dari pesanan roll biasa. Diurus <b>Admin Sample</b>, dipotong gudang dari roll (RFID), lalu dikirim / diambil.</p>}
          <div className="mt-3 flex items-center">
            {STEPS.map((s, i) => {
              const Icon = s.icon;
              const active = step === s.n, done = step > s.n;
              return (
                <div key={s.n} className="flex flex-1 items-center">
                  <div data-testid={`checkout-step-indicator-${s.n}`} className={`flex items-center gap-1.5 ${active ? "text-[#0058CC]" : done ? "text-[#126E2C]" : "text-[#9A9BA3]"}`}>
                    <span className={`flex h-6 w-6 items-center justify-center rounded-full text-[11px] font-bold ${active ? "bg-[#0058CC] text-white" : done ? "bg-[#126E2C] text-white" : "bg-[#E5E5EA] text-[#6B6B73]"}`}>
                      {done ? <CheckCircle2 size={14} /> : s.n}
                    </span>
                    <span className="hidden text-[11px] font-semibold sm:inline">{s.label}</span>
                  </div>
                  {i < STEPS.length - 1 && <div className={`mx-1.5 h-0.5 flex-1 ${done ? "bg-[#126E2C]" : "bg-[#E5E5EA]"}`} />}
                </div>
              );
            })}
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-4">
          {step === 1 && (
            <div data-testid="checkout-step-1" className="space-y-3">
              <div className="section-card">
                <div className="section-head"><div className="flex items-center gap-2"><Users size={14} className="text-[#0058CC]" /><h2 className="text-[13px]">Pilih Pelanggan</h2></div></div>
                <div className="section-body space-y-3">
                  <TokoPicker testId="checkout-customer-select" entityId={selectedEntity} value={selectedCustomer}
                    onPick={(row) => { setSelectedCustomer(row); setSelectedAddress(alamatUtama(row)?.id || ""); }} />
                  <button data-testid="checkout-new-customer-button" className="secondary-button w-full" onClick={() => setShowCreateCustomer(true)}><UserPlus size={14} /> Pelanggan Baru</button>
                  {selectedCustomer && (
                    <div className="rounded-md border border-[#EFF0F2] bg-[#FAFBFC] p-2.5">
                      <p data-testid="checkout-selected-customer" className="text-[12.5px] font-semibold">{selectedCustomer.name}</p>
                      <p className="text-[11px] text-[#3C3C43]">{[selectedCustomer.pic_name, selectedCustomer.phone].filter(Boolean).join(" • ")}</p>
                      <div className="mt-1.5"><StoreCreditBadge customerId={selectedCustomer.id} testId="checkout-store-credit" /></div>
                    </div>
                  )}
                </div>
              </div>

              {cart.length > 0 && (
                <div className="section-card" data-testid="checkout-step1-items">
                  <div className="section-head"><div className="flex items-center gap-2"><PackageCheck size={14} className="text-[#0058CC]" /><h2 className="text-[13px]">Item Pesanan ({cart.length})</h2></div></div>
                  <div className="section-body space-y-1.5">
                    {cart.map((it) => (
                      <div key={it.product.id} data-testid={`step1-item-${it.product.id}`} className="rounded-md border border-[#EFF0F2] bg-[#FAFBFC] px-2.5 py-1.5">
                        <div className="flex items-center justify-between gap-2">
                          <div className="min-w-0">
                            <p className="text-[12px] font-semibold truncate">{it.product.name}</p>
                            <p className="text-[10.5px] text-[#6B6B73]">
                              {it.product.sku} · {formatQty(it.quantity)} {it.product.base_unit || "meter"}
                              {it.purchase_mode === "roll" && (
                                <span data-testid={`step1-item-rollmode-${it.product.id}`} className="ml-1 inline-flex items-center gap-0.5 rounded-full bg-[#EAF2FF] px-1.5 py-0.5 text-[9px] font-bold text-[#0058CC]"><Layers size={9} /> per roll · qty terkunci</span>
                              )}
                              {it.is_sample && (
                                <span data-testid={`step1-item-sample-${it.product.id}`} className="ml-1 inline-flex items-center gap-0.5 rounded-full bg-[#FFF3D6] px-1.5 py-0.5 text-[9px] font-bold text-[#9A5B00]"><Scissors size={9} /> sample · potong gudang</span>
                              )}
                            </p>
                          </div>
                          {/* F1b — ringkasan langkah-1 WAJIB memakai harga efektif pelanggan.
                              Dulu memakai `it.product.price` (harga umum) sehingga satu layar
                              menampilkan dua total berbeda dengan tombol keranjang. */}
                          <p className="shrink-0 text-right text-[12px] font-semibold tabular-nums">
                            {linePrices[it.product.id]?.source === "sampel_gratis" ? "Free" : formatCurrency(Number(linePrices[it.product.id]?.price ?? it.product.price ?? 0) * (it.quantity || 0))}
                            {linePrices[it.product.id]
                              && ["customer", "special_approval"].includes(linePrices[it.product.id].source) && (
                              <span data-testid={`step1-item-source-${it.product.id}`} className="block text-[9.5px] font-bold"
                                style={{ color: sourceMeta(linePrices[it.product.id].source).fg }}>
                                {sourceMeta(linePrices[it.product.id].source).label}
                              </span>
                            )}
                          </p>
                        </div>
                        {it.purchase_mode === "roll" && (it.rolls_snapshot || []).length > 0 && (
                          <div data-testid={`cart-item-rolls-${it.product.id}`} className="mt-1.5 rounded-md border border-[#E0E7FF] bg-[#F5F8FF] p-2">
                            <p className="mb-1 flex items-center gap-1 text-[10px] font-bold uppercase tracking-wide text-[#0058CC]">
                              <Layers size={11} /> {(it.rolls_snapshot || []).length} roll dipilih
                            </p>
                            <div className="space-y-0.5">
                              {(it.rolls_snapshot || []).map((r) => (
                                <div key={r.roll_id} className="flex items-center gap-1.5 text-[10.5px]">
                                  <span className="font-semibold text-[#1C1C1E]">{r.roll_no}</span>
                                  <span className="text-[#8E8E93]">· {formatQty(r.length)} {it.product.base_unit || "meter"}</span>
                                  {canSeeSourcing(user) && (
                                  <span className={`ml-auto inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5 text-[9px] font-semibold ${r.is_cross_entity ? "bg-[#FFF3E0] text-[#9A5B00]" : "bg-[#EEF1F4] text-[#3C3C43]"}`}>
                                    {r.owner_entity_name}{r.is_cross_entity ? " · transfer" : ""}
                                  </span>
                                  )}
                                </div>
                              ))}
                            </div>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {step === 2 && (
            <div data-testid="checkout-step-2" className="space-y-2">
              {mixedCart && <MixedCartNotice cart={cart} setCart={setCart} />}
              <HargaKosongNotice items={hargaKosong} />
              {cart.length === 0 && <p data-testid="checkout-empty" className="rounded-md border border-dashed border-[#E5E5EA] bg-white p-3 text-[12px] text-[#6B6B73]">Keranjang kosong.</p>}
              {sampleMode && cart.length > 0 && (
                <div data-testid="sample-billing-choice" className="rounded-md border border-[#F3D9A4] bg-[#FFF9EC] p-3">
                  <p className="text-[11px] font-bold uppercase tracking-wide text-[#9A5B00]">Skema sample — wajib dipilih</p>
                  <div className="mt-2 grid grid-cols-2 gap-2">
                    <button type="button" data-testid="sample-billing-free" onClick={() => setSampleBilling("free")}
                      className={`flex items-center justify-center gap-1.5 rounded-md border px-2 py-2 text-[12px] font-semibold ${sampleBilling === "free" ? "border-[#126E2C] bg-[#EAF7EE] text-[#126E2C]" : "border-[#E5E5EA] bg-white text-[#6B6B73]"}`}>
                      <Gift size={14} /> Sample Gratis
                    </button>
                    <button type="button" data-testid="sample-billing-paid" onClick={() => setSampleBilling("paid")}
                      className={`flex items-center justify-center gap-1.5 rounded-md border px-2 py-2 text-[12px] font-semibold ${sampleBilling === "paid" ? "border-[#9A5B00] bg-[#FFF3D6] text-[#9A5B00]" : "border-[#E5E5EA] bg-white text-[#6B6B73]"}`}>
                      <Banknote size={14} /> Sample Berbayar
                    </button>
                  </div>
                  <p data-testid="sample-billing-hint" className="mt-1.5 text-[10.5px] text-[#6B6B73]">
                    {sampleBilling === "free" ? "Gratis → langsung masuk meja Admin Sample → diteruskan ke gudang."
                      : sampleBilling === "paid" ? "Berbayar → Finance/Admin Sample menyetujui pembayaran dulu → baru masuk tim sample."
                        : "Pilih gratis atau berbayar untuk melanjutkan."}
                  </p>
                </div>
              )}
              {cart.map((item) => (
                <CheckoutItemCard
                  key={item.product.id}
                  item={item}
                  sp={linePrices[item.product.id]}
                  notice={spReq[item.product.id] ? { applied: false, onEdit: () => setSpModalItem(item),
                    message: `Diminta ${formatCurrency(spReq[item.product.id].price)} untuk pesanan ini · diputus Manajer — ubah` } : null}
                  allowItemDiscount={allowItemDiscount}
                  selectedCustomer={selectedCustomer}
                  onRemove={remove}
                  onUpdateQty={updateQty}
                  onUpdateDiscount={updateDiscount}
                  onRequestSpecial={() => setSpModalItem(item)}
                  allocationLine={allocation.map[item.product.id]}
                  stockEntityName={allocation.entityName}
                  allocationLoading={allocation.loading}
                  reqStatus={transferRequests[item.product.id]}
                  onRequestTransfer={handleRequestTransfer}
                  onUpdateSample={updateSample}
                  onToggleSample={toggleSample}
                  sampleBilling={sampleBilling}
                />
              ))}

              {cart.length > 0 && (
                <div className="grid gap-2 rounded-md border border-[#EFF0F2] bg-white p-2.5">
                  <div>
                    <label className="text-[9px] font-bold uppercase tracking-wide text-[#8E8E93]">Termin Pembayaran</label>
                    <KNSelect data-testid="payment-term-select" className="field" value={paymentTerm} onValueChange={setPaymentTerm}
                      options={termOptions.length === 0 ? [{ value: "", label: "Default" }] : termOptions.map((t) => ({ value: t.code, label: t.name }))} />
                    {allowedTerms.length > 0 && <p className="mt-0.5 text-fs-12 text-kn-text-2" data-testid="payment-term-allowed-note">Hanya termin yang diizinkan untuk pelanggan ini.</p>}
                  </div>
                  <CheckoutPaymentDestination entityId={entityFor} value={payDest} onChange={setPayDest} required={payMethodRequired} />
                  {allowOrderDiscount && (
                    <div>
                      <label className="text-[9px] font-bold uppercase tracking-wide text-[#8E8E93]">Diskon Pesanan (%)</label>
                      <input data-testid="order-discount-input" className="field" type="number" min="0" max="100" value={orderDiscount} onChange={(e) => setOrderDiscount(Math.max(0, Math.min(100, Number(e.target.value) || 0)))} />
                    </div>
                  )}
                  <p data-testid="sales-discount-note" className="rounded-md bg-[#FFF7EC] px-2 py-1.5 text-[10px] text-[#9A5B00]">
                    Potongan harga hanya via <b>Harga Khusus</b>. Klik <b>"Minta Harga Khusus"</b> di tiap item — berlaku <b>hanya untuk pesanan ini</b>, diputus Manajer sesudah pesanan dibuat.
                  </p>
                </div>
              )}

              {cart.length > 0 && selectedCustomer && (
                <div data-testid="checkout-sales-team" className="rounded-md border border-[#EFF0F2] bg-white p-2.5">
                  <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-[#6B6B73]">
                    <Users size={13} className="text-[#0058CC]" /> Tim Sales & Bagi Insentif (pesanan ini)
                  </div>
                  <p className="mb-2 text-[10.5px] text-[#8E8E93]">{teamRules.can_set_team
                    ? "Terisi otomatis dari bawaan pelanggan — bisa diubah khusus untuk pesanan ini (PIC + pendamping sales, total bagi 100%)."
                    : "Mengikuti tim sales pelanggan."}</p>
                  <SalesTeamEditor value={salesTeam} onChange={setSalesTeam} rules={teamRules} />
                </div>
              )}

              <QcRequestPicker value={qcReq} onChange={setQcReq} />
              {kartuKurang}
              <AsalKota lines={lotPlan.lines} />
              {requiresLotChoice && pilihanLot}
              {requiresLotConfirmation && (
                <div data-testid="mixed-lot-warning-card" className="rounded-md border border-[#D9C2EE] bg-[#F7F2FE] p-2.5">
                  <div className="flex items-start gap-2">
                    <Layers size={14} className="mt-0.5 shrink-0 text-[#6B219A]" />
                    <div>
                      <p className="text-[11.5px] font-semibold text-[#5B1A86]">{mixedLotLines.length} item akan dipenuhi dari beberapa lot (mixed lot).</p>
                      <p className="mt-0.5 text-[10.5px] text-[#6B219A]">Konfirmasi diperlukan saat membuat pesanan — warna/dye-lot bisa berbeda antar lot.</p>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {step === 3 && qcReq.mode !== "none" && (
            <p data-testid="checkout-review-qc" className="mb-2 rounded-md bg-[#FFF6E5] px-2 py-1 text-[11px] font-semibold text-[#B26A00]">
              Request QC: {qcReq.mode === "full" ? "seluruh roll" : `sampling ${qcPayload(qcReq).qc_sample_pct}%`} — kirim ditahan sampai QC lulus.
            </p>
          )}
          {step === 3 && <HargaKosongNotice items={hargaKosong} />}
          {/* Cara ambil dipilih di langkah ini dan mengubah stok yang boleh dipakai → kekurangan & pilihan lotnya diisi di sini. */}
          {step === 3 && <AsalKota lines={lotPlan.lines} />}
          {step === 3 && adaKurangKota && <div className="mb-2">{kartuKurang}</div>}
          {step === 3 && requiresLotChoice && fulfillmentMethod === "ambil" && <div className="mb-2">{pilihanLot}</div>}
          {step === 3 && requiresLotChoice && !lotInvalid && fulfillmentMethod !== "ambil" && (
            <p data-testid="checkout-review-lot" className="mb-2 rounded-md bg-kn-warning-soft px-2 py-1 text-fs-12 font-semibold text-kn-warning-text">
              Satu lot tidak cukup: {lotPlan.options.find((o) => o.key === lotPilih.key)?.label}{lotPilih.key === "approved_mix" ? ` (${lotPilih.approved_by.trim()})` : ""}.
            </p>
          )}
          {step === 3 && (
            <CheckoutStep3
              fulfillmentMethod={fulfillmentMethod} setFulfillmentMethod={setFulfillmentMethod}
              pickupDate={pickupDate} setPickupDate={setPickupDate} tempatAmbil={tempatAmbil} setPickupSite={setPickupPilih}
              deliveryDate={deliveryDate} setDeliveryDate={setDeliveryDate}
              selectedCustomer={selectedCustomer} selectedAddress={selectedAddress}
              setSelectedAddress={setSelectedAddress} setSelectedCustomer={setSelectedCustomer}
              p={p} cart={cart} pricedCart={cartPriced} paymentTerm={paymentTerm}
              needsTaxInvoice={needsTaxInvoice} setNeedsTaxInvoice={setNeedsTaxInvoice}
              nonPpn={canNonPpn ? { on: nonPpn, setOn: setNonPpn, reason: nonPpnReason, setReason: setNonPpnReason } : null}
              credit={credit} creditBlocked={creditBlocked} entityId={entityFor && entityFor !== "all" ? entityFor : ""}
              onRecheckCredit={() => setCreditTick((t) => t + 1)}
              hasBackorderLine={hasBackorderLine} allowBackorder={allowBackorder} barisKurang={barisKurang}
              requiresLotConfirmation={requiresLotConfirmation} mixedLotLines={mixedLotLines}
              spReq={spReq} requestedGrand={pReq?.grand ?? null}
              sampleCount={sampleCount} sampleMode={sampleMode} sampleBilling={sampleBilling}
              termInfo={paymentTerms.find((t) => t.code === paymentTerm) || null}
              kirim={{ kurir, setKurir, ongkir, setOngkir, ekspedisi, barang: barangKiriman, kiriman, setKiriman, kurang: kurangPecah,
                bisaPecah: !sampleMode && cart.length > 0, gabung: () => setKiriman(null),
                mulai: () => setKiriman(mulaiPecah(barangKiriman, { cara: fulfillmentMethod, address_id: selectedAddress, lokasi_ambil: lokasiAmbil,
                  tanggal: fulfillmentMethod === "ambil" ? pickupDate : deliveryDate, kurir, ongkir })) }}
            />
          )}
        </div>

        {/* Footer nav */}
        <div className="border-t border-[#EFF0F2] bg-white px-4 py-3">
          <div className="flex items-center justify-between gap-2">
            {step > 1 ? (
              <button data-testid="checkout-back" className="secondary-button" onClick={() => setStep(step - 1)}><ChevronLeft size={14} /> Kembali</button>
            ) : <span />}
            {priceError && (
              <div data-testid="checkout-price-error" className="mr-auto flex items-center gap-2 rounded border border-red-300 bg-red-50 px-3 py-1.5 text-xs text-red-700">
                <span>Harga kontrak pelanggan gagal dimuat ({String(priceError)}). Angka di layar bisa berbeda dari yang disimpan.</span>
                <button type="button" data-testid="checkout-price-retry" className="underline font-semibold" onClick={retryPrices}>Muat ulang</button>
              </div>
            )}
            {step < 3 ? (
              <button data-testid="checkout-next" className="primary-button" disabled={step === 1 ? !canNext1 : !canNext2} onClick={() => setStep(step + 1)}>
                Lanjut <ChevronRight size={14} />
              </button>
            ) : (
              <button data-testid="checkout-submit" className={`primary-button ${sampleMode ? "!bg-[#9A5B00] hover:!bg-[#7A4700]" : ""}`} disabled={!canWrite || kurangPecah.length > 0 || mixedCart || hargaKosong.length > 0 || !selectedCustomer || alamatKurang || cart.length === 0 || lotPlan.loading || creditBlocked || pickupInvalid || lotInvalid || deliveryInvalid || teamInvalid || billingInvalid || payMethodMissing || nonPpnInvalid || !!priceError} title={priceError ? "Harga pelanggan gagal dimuat — muat ulang dulu." : writeBlockHint} onClick={handleSubmitClick}>
                <PackageCheck size={14} /> {!canWrite ? "Pilih Badan Usaha Dulu" : kurangPecah.length ? "Lengkapi kirimannya" : mixedCart ? "Pisahkan Sample & Ecer" : hargaKosong.length ? "Harga Belum Ditetapkan" : billingInvalid ? "Pilih Gratis/Berbayar" : creditBlocked ? (credit?.gate?.result === "tolak" ? "Termin Tidak Diizinkan" : "Kredit Tertahan") : alamatKurang ? "Lengkapi alamat kirim" : pickupInvalid ? (tempatAmbil.siteId ? "Pilih Tanggal Ambil" : "Pilih Tempat Ambil") : lotInvalid ? "Pilih Cara Penuhi Lot" : teamInvalid ? "Perbaiki Tim Sales" : nonPpnInvalid ? "Isi Alasan Tanpa PPN" : deliveryInvalid ? "Tanggal Kirim Tak Valid" : payMethodMissing ? "Pilih Cara Bayar" : requiresLotConfirmation ? "Tinjau Lot & Buat" : sampleMode ? `Buat Pesanan Sample (${sampleBilling === "free" ? "Gratis" : "Berbayar"})` : "Buat Sales Order"}
              </button>
            )}
          </div>
        </div>
      </div>

      <CreateCustomerModal open={showCreateCustomer} onClose={() => setShowCreateCustomer(false)} onCreated={onCreateCustomer} user={user} selectedEntity={selectedEntity} />
      <OrderPriceRequestModal
        open={!!spModalItem}
        item={spModalItem}
        normalPrice={Number(cartPriced.find((it) => it.product.id === spModalItem?.product?.id)?.product?.price || 0)}
        value={spModalItem ? spReq[spModalItem.product.id] : null}
        onClose={() => setSpModalItem(null)}
        onSave={(v) => { setSpReq((r) => ({ ...r, [spModalItem.product.id]: v })); setSpModalItem(null); }}
        onClear={() => { setSpReq((r) => { const n = { ...r }; delete n[spModalItem.product.id]; return n; }); setSpModalItem(null); }}
      />
      <MixedLotConfirmModal open={showMixedConfirm} lines={mixedLotLines} policy={lotPlan?.policy || {}} onCancel={() => setShowMixedConfirm(false)} onConfirm={() => { setShowMixedConfirm(false); doSubmit(true); }} />
    </div>
  );
}
