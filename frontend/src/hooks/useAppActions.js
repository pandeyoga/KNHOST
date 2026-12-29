import { useCallback, useEffect, useRef } from "react";
import axios, { API, setAuthToken, setActiveEntity, setLocationScope } from "../services/apiClient";
import { forgetDocEntities } from "../services/docEntityRegistry";
import { defaultViewForRole, defaultNavIdForRole } from "../config/navigationConfig";
import { can, registerDynamicRoles } from "../config/roles";
import { formatCurrency, formatQty } from "../utils/formatters";
import { formatUnitTotals } from "../utils/qtyByUnit";
import { offlinePost } from "../utils/offlineQueue";
import { blocksOrder, isOrderable, notOrderableReason } from "../utils/lifecycle";
import { sampleLimit, clampSampleQty, SAMPLE_KINDS } from "../utils/sampleOrder";
import { sirenOnNewAlarms } from "../utils/sirenAlarm";
import { askConfirm } from "@/services/confirmService";
import { getStage, getSubStatus, stageMeta, subStatusLabel } from "../utils/soStatus";
import { apiErrorText } from "../utils/apiError";
import { makeCreateCustomer } from "../features/pos/customerCreateAction";
import { tanyaPilihanLot } from "../features/pos/PilihanLot";
import { tanyaPilihanVersi } from "../features/pos/pilihanVersi";
import { tanyaVersi } from "../components/VersiWarna";
import useIntentKey from "./useIntentKey";
import { aksiTagihan } from "../features/purchasing/aksiTagihan";
import { confirmBillApprove } from "../utils/moneyConfirm";
import { tinggalkan } from "../utils/penjagaIsian";
import { alamatUtama } from "../utils/alamatPelanggan";
import { ambilPelanggan } from "./useKatalog";
import { kalimatTerikat } from "../utils/pasokan";
import { ringkasImpor } from "../components/HasilImpor";
import { izinkanDariNotif } from "../features/wms/muat/MintaIzin";

// G0-11 — nama resource API → kata benda Indonesia untuk dialog & pesan Master Data.
const RESOURCE_LABEL = {
  customers: "pelanggan", products: "produk", categories: "kategori", uoms: "satuan", warehouses: "gudang",
  "document-templates": "template dokumen", templates: "template dokumen", suppliers: "supplier", users: "pengguna",
};
const capFirst = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
// Tinjauan akhir G3 (C-1) — jenis dokumen tombol lama → jenis cetak registri (`pdf_resolvers.DOC_REGISTRY`).
const PDF_JENIS_LAMA = { invoice: "invoice", faktur: "invoice", quotation: "quotation", sales_order: "sales_order" };

// Cek UI UAT v3 — notifikasi SO baru dulu menampilkan kode mentah ("waiting stock"); kini "Dipesan · Menunggu stok (backorder)".
const soStatusText = (o) => [stageMeta(getStage(o))?.label, ...(getSubStatus(o) || []).map(subStatusLabel)].filter(Boolean).join(" · ");

/**
 * Business logic / async action hook for the App shell.
 *
 * Accepts all relevant state values + setters and returns a flat object of
 * memoized async action functions. This keeps App.js focused on layout and
 * routing, while all REST orchestration + side-effects live here.
 *
 * NOTE: Keep this hook pure-orchestration only; no JSX, no DOM.
 */
export function useAppActions(state) {
  const permVersion = useRef(0); // AUTH-05 — versi matriks izin yang terakhir dibaca
  const notifPages = useRef(1);  // DS-T8 — jumlah halaman lonceng yang sudah dimuat ("Muat lagi")
  // PK-12 — setujui tagihan vendor dari notifikasi (memposting hutang) ber-Idempotency-Key.
  const billApproveIntent = useIntentKey("vbapn");
  const {
    user, token, selectedCustomer, selectedAddress, cart, data, selectedEntity, entities,
    setUser, setToken, setActiveView, setNotice,
    setData, setTemplates, setUoms, setUsers, setPermissions,
    setSelectedCustomer, setSelectedAddress, setSelectedProduct, setBreakdown,
    setCart, setLastLabel, setPreviewHtml,   // C-1 — setLastDocument tidak dipakai lagi (cetak lewat /pdf/render)
    setActiveDetail, setLoading, setEntities, setNotifications, setUnreadCount,
    setNotifMeta,
    setSettings, setPaymentTerms, setEntityContext, setSelectedEntity,
    setActiveNavId,   // grouped IA nav highlight sync
    setLocationChoice,   // FIX-1 — cakupan lokasi kerja (bilah cakupan)
  } = state;

  // Helper: query suffix entitas aktif (Multi-Entity Fase 0).
  const entityParam = (selectedEntity && selectedEntity !== "all") ? `?entity_id=${selectedEntity}` : "";
  const entityValue = (selectedEntity && selectedEntity !== "all") ? selectedEntity : "";

  // PERF (Fase 1): ref agar loadAll TIDAK bergantung pada selectedCustomer.
  // Sebelumnya selectedCustomer ada di deps loadAll → tiap pilih customer di POS
  // memicu reload penuh (8-11 API) = sumber lag. Sekarang reload penuh hanya saat
  // login / ganti entitas / ganti role.
  const selectedCustomerRef = useRef(selectedCustomer);
  useEffect(() => { selectedCustomerRef.current = selectedCustomer; }, [selectedCustomer]);

  // FASE F — mode penegakan lifecycle produk yang BERLAKU (dari `/api/rnd/meta`).
  // Dipakai `addToCart` sebagai pagar UX; server tetap penjaga terakhir.
  const rndEnforcementRef = useRef("block");

  // Keep axios auth header in sync with token.
  // Fase 3 · P8 (catatan koordinator) — dipasang SINKRON saat render, bukan di useEffect: efek anak berjalan LEBIH DULU
  // dari efek induk, jadi permintaan pertama layar saat muat halaman dulu berangkat tanpa token (401 sesaat di dev
  // lintas-origin). Idempoten (hanya bila token berubah) — aman untuk render ganda StrictMode.
  const authTokenRef = useRef(undefined);
  if (authTokenRef.current !== token) {
    authTokenRef.current = token;
    setAuthToken(token);
  }

  const login = async (email, password) => {
    try {
      const response = await axios.post(`${API}/auth/login`, { email, password });
      setAuthToken(response.data.token);
      setToken(response.data.token);
      // FASE E-8 (E8.1) — IZIN EFEKTIF pengguna ikut disimpan pada objek user supaya
      // layar bisa bertanya `can(currentUser.permissions, "interco", "create")` alih-alih
      // menebak dari literal peran. Tanpa ini, tombol untuk peran baru (Admin Sales /
      // Finance) tetap mati walau server mengizinkan — atau hidup lalu ditolak 403.
      // PR-T7 (PR-UX-41) — jawaban login kini membawa konteks izin LENGKAP (penyaring menu `view_resources`, tab
      // tersembunyi) + daftar peran: peran kustom terdaftar dan izin terpasang SEBELUM layar pertama digambar
      // (dulu beranda sementara = beranda Sales dan `canCurrent()` menjawab "boleh" sampai `/auth/me` dijawab).
      if (Array.isArray(response.data.roles)) registerDynamicRoles(response.data.roles);
      const authedUser = {
        ...response.data.user,
        permissions: response.data.permissions || {},
        role_label: response.data.role_label || response.data.user?.role || "",
        ...(response.data.view_resources ? { view_resources: response.data.view_resources,
          view_actions: response.data.view_actions || {},   // PR-T5 — syarat aksi menu meja peran
          hidden_views: response.data.hidden_views || [] } : {}),
      };
      setUser(authedUser);
      localStorage.setItem("kn_token", response.data.token);
      localStorage.setItem("kn_user", JSON.stringify(authedUser));
      // Multi-Entity (F0-B): simpan konteks entitas + tentukan entitas aktif valid.
      const ec = response.data.entity_context || null;
      if (ec) {
        if (setEntityContext) setEntityContext(ec);
        localStorage.setItem("kn_entity_ctx", JSON.stringify(ec));
        if (Array.isArray(ec.entities)) setEntities(ec.entities);
        // FIX-1 (audit B1 UI-39) — login SELALU mulai dari PT BAWAAN akun. Dulu memakai `kn_entity` sisa sesi
        // sebelumnya: di HP bersama, sopir & Admin Gudang mendarat di "Kanda Fabric" milik petugas Soreang.
        const allowedIds = ec.allowed_entity_ids || [];
        // G3-A — akun yang bekerja per gudang tidak memilih PT: ia melihat semua PT di gudangnya.
        const def = ec.lingkup_gudang ? "all" : ec.home_entity_id && (allowedIds.includes(ec.home_entity_id) || !ec.can_switch_entity)
          ? ec.home_entity_id : (allowedIds[0] || ec.entities?.[0]?.id || "all");
        setSelectedEntity?.(def);
        localStorage.setItem("kn_entity", def);
        setActiveEntity(def);
      }
      setLocationChoice?.("");   // FIX-1 — cakupan lokasi mulai dari lokasi kerja akun ini
      setActiveView(defaultViewForRole(response.data.user.role));
      if (setActiveNavId) setActiveNavId(defaultNavIdForRole(response.data.user.role));
      setNotice(`Login berhasil sebagai ${authedUser.role_label || authedUser.role}.`);
      // M9 (pemilik 16 Nov) — panel "panduan awal" (Buat UOM pertama, Buat pengguna baru, …) dihapus dari layar kerja.
    } catch (error) {
      setNotice(error.response?.data?.detail || "Login gagal.");
    }
  };

  const logout = () => tinggalkan(keluar);
  const keluar = () => {
    // FIX-1 (audit B1b UI-44) — "Keluar" WAJIB mengakhiri sesi di SERVER (cabut sesi + hapus cookie HttpOnly). Dulu hanya
    // state & localStorage yang dikosongkan: `/auth/me` tetap 200 sebagai pengguna lama. Dikirim sebelum header Bearer
    // dicabut; gagal jaringan tidak menahan keluar (login berikutnya di peramban ini juga mencabut sesi cookie lama).
    try {
      const auth = axios.defaults.headers.common.Authorization;
      axios.post(`${API}/auth/logout`, {}, { withCredentials: true, ...(auth ? { headers: { Authorization: auth } } : {}) })
        .catch(() => {});
    } catch (_) { /* abaikan */ }
    setUser(null);
    setToken("");
    // FIX-1 (audit B1 UI-39) — logout menghapus SELURUH status klien milik pengguna: PT aktif & konteksnya, cakupan
    // lokasi, bin "lokasi saya" HP, bin pendaftaran, konteks POS, saringan lini — supaya pengguna berikutnya di
    // perangkat yang sama tidak bekerja di PT/lokasi orang sebelumnya. Antrean offline TIDAK dihapus (bukti pindai
    // belum terkirim); setiap butir terikat pengguna perekamnya (`offlineQueue`).
    const PER_USER_KEYS = ["kn_token", "kn_user", "kn_entity", "kn_entity_ctx", "kn_loc_scope", "kn_my_bin", "kn_pos_ctx"];
    const PER_USER_PREFIXES = ["kn_reg_bin_", "kn.lineFilter."];
    try {
      PER_USER_KEYS.forEach((k) => localStorage.removeItem(k));
      Object.keys(localStorage).filter((k) => PER_USER_PREFIXES.some((p) => k.startsWith(p)))
        .forEach((k) => localStorage.removeItem(k));
    } catch (_) { /* penyimpanan tak tersedia */ }
    setActiveEntity("");
    setLocationScope?.("");
    forgetDocEntities();
    setSelectedEntity?.("all");
    setEntityContext?.(null);
    setLocationChoice?.("");
    setNotice("Anda sudah logout.");
  };

  // UAT 24 Okt (audit UI tahap 2) — G0-02: klik kartu KPI dulu LANGSUNG memindah halaman lalu membuka laci berisi
  // angka stok yang menjumlah kg+meter+yard jadi satu dan teks Inggris ("inspect produk", "Review orders").
  // Kini halaman tetap; pindah hanya lewat tombol di laci, dan stok ditulis per satuan.
  const showMetricDetail = (type) => {
    const metric = data.metrics || {};
    const details = {
      products: { title: "Produk Aktif", body: "Jumlah produk yang masih aktif dijual. Buka katalog untuk melihat stok per gudang tiap produk.", target: "sales", cta: "Buka katalog", facts: [{ label: "Total produk", value: formatQty(metric.products || 0) }, { label: "Langkah berikutnya", value: "Periksa katalog & rincian stok per gudang" }] },
      available: { title: "Stok Tersedia", body: "Stok yang masih bisa dijual setelah dikurangi stok yang sudah dipesan.", target: "sales", cta: "Lihat stok produk", facts: [{ label: "Jml tersedia", value: formatUnitTotals(metric.available_by_unit, metric.available_qty) }, ...(metric.available_rolls != null ? [{ label: "Jumlah roll", value: `${formatQty(metric.available_rolls)} roll` }] : []), { label: "Saran", value: "Dahulukan barang yang stoknya menipis" }] },
      reserved: { title: "Stok Dipesan", body: "Stok yang sedang dipesan pesanan penjualan; dilepas kembali bila pesanan kedaluwarsa atau dibatalkan.", target: "orders", cta: "Lihat pesanan", facts: [{ label: "Jml dipesan", value: formatUnitTotals(metric.reserved_by_unit, metric.reserved_qty) }, { label: "Kontrol", value: "Cek umur pesanan & persetujuan" }] },
      orders: { title: "Pesanan Aktif", body: "Pesanan aktif yang masih menunggu persetujuan, konfirmasi, penyiapan gudang, atau pembayaran.", target: "orders", cta: "Lihat pesanan", facts: [{ label: "Pesanan aktif", value: formatQty(metric.active_orders || 0) }, { label: "Langkah berikutnya", value: "Setujui/konfirmasi yang masih menunggu" }] },
      warehouses: { title: "Gudang Aktif", body: "Gudang yang aktif. Buka Operasi Gudang untuk melihat struktur gudang, rak, tugas scan, dan mutasi stok.", target: "operations", cta: "Buka Operasi Gudang", facts: [{ label: "Jumlah gudang", value: formatQty(metric.warehouses || 0) }, { label: "Saran", value: "Periksa tugas scan yang menunggu" }] },
    };
    setActiveDetail(details[type]);
  };

  // FIX-5 (B1b UI-51) — `loadAll` dulu berjalan 3× per buka aplikasi (±1 MB dasbor tiap kali): efek bergantung pada
  // OBJEK `user`, yang dibuat ulang oleh setiap `/auth/me` (pulih sesi + segar izin berkala) walau isinya sama. Kini
  // kuncinya = identitas pengguna + peran + PT + SIDIK izin: muat ulang hanya bila salah satunya benar-benar berubah
  // (izin berubah tetap memuat ulang — dulu `loadAll` malah memakai izin basi dari closure lama).
  const permKey = JSON.stringify(user?.permissions || {});
  const userKey = user ? String(user.id || user.email || "anon") : "";
  const loadAll = useCallback(async () => {
    setLoading(true);
    setActiveEntity(selectedEntity || "all");  // pastikan header entitas sinkron
    const eq = (selectedEntity && selectedEntity !== "all") ? `?entity_id=${selectedEntity}` : "";
    try {
      const [dash, tpls, uomResp, entResp, notifResp, unreadResp, setResp, termResp,
             rndResp] = await Promise.all([
        axios.get(`${API}/dashboard${eq}`).catch(() => ({ data: { products: [], customers: [], orders: [], warehouses: [], metrics: {} } })),
        // Master hanya untuk peran yang berizin — peran sempit (sopir) tidak lagi memicu 403 di console.
        can(user?.permissions, "template", "view")
          ? axios.get(`${API}/document-templates`).catch(() => ({ data: [] })) : Promise.resolve({ data: [] }),
        can(user?.permissions, "uom", "view")
          ? axios.get(`${API}/uoms`).catch(() => ({ data: [] })) : Promise.resolve({ data: [] }),
        axios.get(`${API}/entities`).catch(() => ({ data: [] })),
        axios.get(`${API}/notifications`, { params: { page: 1, page_size: 20, ...(selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}) } }).catch(() => ({ data: { items: [], total: 0, has_more: false } })),
        axios.get(`${API}/notifications/unread-count${eq}`).catch(() => ({ data: { count: 0 } })),
        axios.get(`${API}/settings/effective${eq}`).catch(() => ({ data: {} })),
        axios.get(`${API}/payment-terms`).catch(() => ({ data: [] })),
        // FASE F — kebijakan lifecycle produk (rnd.lifecycle_enforcement) supaya POS
        // bisa MENANDAI produk yang belum boleh dijual sebelum sales menabrak
        // penolakan server di ujung checkout. Server tetap penjaga terakhir.
        // Dipagari izin: peran tanpa `rnd.view` (mis. Finance) tidak lagi memanggil
        // dan memunculkan 403 di console.
        can(user?.permissions, "rnd", "view")
          ? axios.get(`${API}/rnd/meta${eq}`).catch(() => ({ data: { policy: {} } }))
          : Promise.resolve({ data: { policy: {} } }),
      ]);
      const rndPolicy = rndResp.data?.policy || {};
      rndEnforcementRef.current = String(rndPolicy.lifecycle_enforcement || "block");
      setData({ ...dash.data, rnd_policy: rndPolicy });
      setTemplates(tpls.data);
      setUoms(uomResp.data);
      setEntities(Array.isArray(entResp.data) ? entResp.data : []);
      const notifItems = Array.isArray(notifResp.data?.items) ? notifResp.data.items : [];
      setNotifications(notifItems);
      sirenOnNewAlarms(notifItems);   // DS-T8 — baseline sirine: muat ulang seketika pertama hanya membunyikan alarm BARU
      notifPages.current = notifResp.data?.page || 1;
      setNotifMeta?.({ page: notifPages.current,
                       total: notifResp.data?.total || 0,
                       has_more: Boolean(notifResp.data?.has_more) });
      setUnreadCount(unreadResp.data?.count || 0);
      setSettings(setResp.data || {});
      setPaymentTerms(Array.isArray(termResp.data) ? termResp.data.filter((t) => t.active !== false) : []);

      // G5-D — mutasi & tugas gudang tidak lagi ikut dimuat di sini (±1 MB tiap masuk): tidak ada layar yang memakainya,
      // layar gudang memuat datanya sendiri.
      const myPerms = user?.permissions || {};

      if (can(myPerms, "user", "view")) {
        // FASE F-6 — SATU izin tidak boleh menarik panggilan yang bukan wewenangnya.
        // Keputusan F-2 memberi `manager + user.view` (BACA) supaya kolom "akun tertaut"
        // di layar Karyawan tidak lagi kosong. Efek sampingnya: manajer ikut masuk blok
        // ini lalu memanggil `/permissions` (butuh `permission.view`) → 403 di konsol setiap kali
        // beranda dimuat, ditelan `.catch()` menjadi "matriks izin kosong". Persis
        // kelas "panel mati" yang diaudit F-2: layar diam, orangnya tak pernah tahu.
        // Obatnya sesuai doktrin repo: JANGAN memanggil yang tak boleh dipakai —
        // tiap panggilan dipagari IZINNYA SENDIRI, bukan izin tetangganya.
        // G7-L6 — catatan audit tidak lagi ikut dimuat di sini (500 baris tiap masuk); layarnya memuat per halaman.
        const [userResp, permissionResp] = await Promise.all([
          axios.get(`${API}/users`).catch(() => ({ data: [] })),
          can(myPerms, "permission", "view")
            ? axios.get(`${API}/permissions`).catch(() => ({ data: { matrix: {}, actions: [] } }))
            : Promise.resolve({ data: { matrix: {}, actions: [] } }),
        ]);
        setUsers(userResp.data || []);
        permVersion.current = permissionResp.data?.version ?? 0;
        setPermissions(permissionResp.data || { matrix: {}, actions: [] });
      }

      // UAT 24 Okt (P8) — pelanggan TIDAK lagi dipilih otomatis (dulu pelanggan pertama daftar): pemilik meminta
      // pelanggan dipilih sengaja di gerbang "Mulai jualan". Yang dipulihkan hanya pilihan sesi ini.
      if (!selectedCustomerRef.current) {
        let ctxId = "";
        try { ctxId = JSON.parse(sessionStorage.getItem("kn_pos_ctx") || "{}").customer_id || ""; } catch { ctxId = ""; }
        // G5-D — diambil per id: dasbor hanya memuat 100 toko, jadi mencarinya di sana bisa meleset.
        const c = ctxId ? await ambilPelanggan(ctxId) : null;
        if (c && !selectedCustomerRef.current) {
          setSelectedCustomer(c);
          setSelectedAddress(alamatUtama(c)?.id || "");
        }
      }
    } catch (error) {
      setNotice(error.response?.data?.detail || "Gagal mengambil data sistem.");
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.role, selectedEntity, permKey, userKey]);

  // Auto-load data once user is authenticated (FIX-5 UI-51 — kunci stabil, bukan objek `user`).
  useEffect(() => { if (userKey) loadAll(); }, [loadAll, userKey]);

  const inspectProduct = async (product) => {
    setSelectedProduct(product);
    if (!product) return;
    const response = await axios.get(`${API}/products/${product.id}/stock-breakdown`);
    setBreakdown(response.data);
  };

  /** VP-3 — warna dari beberapa pemasok yang ditambahkan tanpa memilih versinya (deretan kasir, "Sering dibeli", barang pelengkap): server yang
   *  menentukan versinya menurut toko dan jumlahnya. Tidak terjawab → versi yang tampil di kartunya. */
  const tambahBerversi = async (product, qty, unit, extra) => {
    let dipakai = product;
    try {
      const d = await tanyaVersi([{ product_id: product.id, quantity: Number(qty) || 0, unit: unit || product.base_unit }],
        { customerId: selectedCustomerRef.current?.id || "", entityId: entityValue });
      const baris = d?.lines?.[0];
      const v = baris?.versions?.find((x) => x.versi === baris.chosen.versi);
      if (v) dipakai = { ...product, ...v.product, available_qty: v.siap };
    } catch { /* pesanannya tetap ditanya server saat dibuat */ }
    addToCart(dipakai, qty, unit, { ...extra, versi_dipilih: true });
  };

  const addToCart = (product, qty, unit, extra = {}) => {
    if (product?.versi_warna?.jumlah > 1 && !extra?.versi_dipilih) { tambahBerversi(product, qty, unit, extra); return; }
    // L01 — kartu gabungan (beda grade/asal tersembunyi): qty dipecah ke SKU nyata, stok terbanyak dulu.
    const members = product?.merged_members;
    const sameUnit = !unit || unit === product?.base_unit;
    if (members?.length > 1 && sameUnit && !(extra && (extra.is_sample || extra.purchase_mode === "roll")) && Number(qty) > 0) {
      let left = Number(qty);
      members.forEach((m, i) => {
        if (left <= 0) return;
        const inCart = (cart || []).filter((c) => c.product.id === m.id).reduce((t, c) => t + Number(c.quantity || 0), 0);
        const free = Math.max(0, Number(m.available_qty || 0) - inCart);
        const take = i === members.length - 1 ? left : Math.min(left, free);
        if (take > 0) { addToCart(m, Math.round(take * 100) / 100, unit, extra); left -= take; }
      });
      const free = members.reduce((t, m) => t + Number(m.available_qty || 0), 0)
        - (cart || []).filter((c) => members.some((m) => m.id === c.product.id)).reduce((t, c) => t + Number(c.quantity || 0), 0);
      if (Number(qty) > free + 1e-6) setNotice(`Qty melebihi stok tersedia (${Math.max(0, Math.round(free * 100) / 100)} ${product.base_unit}) — sisanya menjadi Pending dan ditinjau Admin Sales.`);
      return;
    }
    if (members?.length > 1) product = members[0];
    // FASE F — barang yang belum sah (masih di alur R&D) TIDAK boleh masuk keranjang.
    // Dicegah di sini supaya sales tahu sejak awal, bukan gagal di ujung checkout.
    if (blocksOrder(product, rndEnforcementRef.current)) {
      setNotice(notOrderableReason(product));
      return;
    }
    if (!isOrderable(product) && String(rndEnforcementRef.current) === "warn") {
      setNotice(`Perhatian: ${notOrderableReason(product)}`);
    }
    // REVISI SAMPEL — keranjang SATU jenis: sample tidak boleh bercampur dengan roll/yard biasa.
    const wantSample = !!(extra && extra.is_sample);
    const cartNow = cart || [];
    if (cartNow.length > 0 && cartNow.every((i) => !!i.is_sample) !== wantSample) {
      setNotice(wantSample
        ? "Keranjang sedang berisi ORDER BIASA (PO). Sample harus dibuat sebagai Pesanan Sample terpisah — selesaikan/kosongkan keranjang dulu."
        : "Keranjang sedang berisi ORDER SAMPEL. Pembelian roll/yard biasa tidak boleh digabung — selesaikan/kosongkan keranjang sample dulu.");
      return;
    }
    // §3-C — "Jual sebagai sample": satu baris per produk, panjang potongan, harga master sample/manual.
    if (wantSample) {
      const kind = extra.sample_kind || "standard";
      const lim = sampleLimit(product, kind);
      const len = clampSampleQty(product, Number(qty) > 0 ? Number(qty) : lim.max_qty, kind) || lim.max_qty;
      setCart((current) => [...current.filter((item) => item.product.id !== product.id),
        { product, quantity: len, unit: product.base_unit, is_sample: true, sample_kind: kind, sample_price: null }]);
      setNotice(`${product.name} — sample ${SAMPLE_KINDS[kind]?.label.toLowerCase() || ""} ${formatQty(len)} ${product.base_unit} masuk keranjang sample (maks ${formatQty(lim.max_qty)} ${lim.unit} untuk ${lim.label}).`);
      return;
    }
    // SALES REVAMP V2 — Mode "Beli per Roll": pilih roll spesifik (utuh), qty = Σ panjang roll.
    if (extra && extra.purchase_mode === "roll") {
      const rollLines = extra.roll_lines || [];
      const total = Math.round(rollLines.reduce((s, r) => s + Number(r.take_qty || 0), 0) * 100) / 100;
      if (total <= 0) { setNotice(`${product.name} — tidak ada roll yang bisa diambil; pilih jumlah biasa; sisanya menjadi Pending.`); return; }
      setCart((current) => {
        const others = current.filter((item) => item.product.id !== product.id);
        return [...others, {
          product, quantity: total, unit: product.base_unit,
          purchase_mode: "roll", roll_lines: rollLines, rolls_snapshot: extra.rolls_snapshot || [],
          rounding_choice: extra.rounding_choice || "", target_quantity: extra.target_quantity ?? null,
        }];
      });
      setNotice(`${product.name} — ${rollLines.length} roll (${formatQty(total)} ${product.base_unit}) masuk keranjang.`);
      return;
    }
    const addQty = Number(qty) > 0 ? Number(qty) : Math.min(10, Math.max(1, product.available_qty || 1));
    const useUnit = unit || product.base_unit;
    setCart((current) => {
      const existing = current.find((item) => item.product.id === product.id);
      if (existing) {
        // baris roll lama diganti dgn baris qty bila user tambah ulang dgn qty biasa
        if (existing.purchase_mode === "roll") {
          return current.map((item) =>
            item.product.id === product.id
              ? { product, quantity: addQty, unit: useUnit }
              : item
          );
        }
        return current.map((item) =>
          item.product.id === product.id
            ? { ...item, quantity: Number(item.quantity || 0) + addQty, unit: useUnit }
            : item
        );
      }
      return [...current, { product, quantity: addQty, unit: useUnit }];
    });
    setNotice(`${product.name} (${formatQty(addQty)} ${useUnit}) masuk keranjang.`);
  };

  // Fase 3 · P3 (D-05) — "Pelanggan Baru" = form lengkap CustomerFormModal yang menyimpan sendiri; aksi ini memilih
  // pelanggan tersimpan (atau jalur form lama). Lihat features/pos/customerCreateAction.js.
  const createCustomer = makeCreateCustomer({ entityValue, setSelectedCustomer, setSelectedAddress, setNotice, loadAll });

  /** Hasil: `{ ok: true }` atau `{ ok: false, error }`; galatnya ditampilkan jendela checkout yang tetap terbuka (P1-D). */
  const submitOrder = async (extra = {}) => {
    const isi = extra.cart || cart;   // VP-3 — keranjang sesudah pilihan versi warnanya diterapkan
    try {
      const payload = {
        customer_id: selectedCustomer.id,
        shipping_address_id: selectedAddress,
        shipment_policy: "allow_partial_shipment",
        entity_id: entityValue,
        order_discount_percent: 0,
        fulfillment_method: extra.fulfillment_method || "kirim",
        fulfillment_city: extra.fulfillment_city || "",         // G1-D — kota jualan ("Lokasi" di POS)
        fulfillment_site_id: extra.fulfillment_site_id || "",   // satu lokasi: tempat ambil sendiri
        lot_choice: extra.lot_choice || "",                     // G1-D — pilihan bila satu lot tidak cukup
        ...(extra.versi_choice ? { versi_choice: extra.versi_choice, versi_approval: extra.versi_approval || null } : {}),   // VP-3
        lot_approval: extra.lot_approval || null,
        pickup_date: extra.pickup_date || "",
        delivery_date: extra.delivery_date || "",
        rencana_kirim: extra.rencana_kirim || [],               // G4-A — kosong = satu kiriman dari isian di atas
        sales_team: Array.isArray(extra.sales_team) ? extra.sales_team : [],
        payment_term_code: extra.payment_term_code || "",
        payment_method_code: extra.payment_method_code || "",      // PM-T2 — cara bayar (kode daftar induk)
        receiving_account_id: extra.receiving_account_id || "",    // PM-T2 — rekening tujuan ("" = bawaan PT)
        allow_backorder: Boolean(extra.allow_backorder),
        qc_request: extra.qc_request || "none",
        qc_sample_pct: Number(extra.qc_sample_pct) || 10,
        confirm_mixed_lot: Boolean(extra.confirm_mixed_lot),
        confirm_makloon_override: Boolean(extra.confirm_makloon_override),
        needs_tax_invoice: Boolean(extra.needs_tax_invoice),
        tax_override: extra.tax_override || "",
        tax_override_reason: extra.tax_override_reason || "",   // PK-45/TX-T1 — alasan pesanan tanpa PPN
        ...(extra.syarat_dilihat ? { syarat_dilihat: extra.syarat_dilihat } : {}),   // PP-10 — termin dan PPN yang tampil; berubah → 409 SYARAT_BERUBAH
        // REVISI SAMPEL — jenis pesanan & skema bayar sample (SOS-, meja Admin Sample)
        order_type: extra.order_type || (isi.length > 0 && isi.every((i) => i.is_sample) ? "sample" : "regular"),
        sample_billing: extra.sample_billing || "",
        items: isi.map((item) => {
          const sp = (extra.special_prices || {})[item.product.id];
          const req = (extra.special_requests || {})[item.product.id];   // Trial 22 Okt (E10) — untuk pesanan ini
          const base = {
            product_id: item.product.id, quantity: item.quantity, unit: item.unit,
            discount_percent: 0,
            price_approval_id: sp && sp.has_special ? (sp.price_approval_id || "") : "",
            // PP-08 (PG-770) — harga yang dilihat pemesannya; sudah berubah → server bertanya dulu (409 HARGA_BERUBAH)
            ...(extra.harga_tampil?.[item.product.id] != null ? { harga_dilihat: Number(extra.harga_disetujui?.[item.product.id] ?? extra.harga_tampil[item.product.id]) } : {}),
            ...(req && !item.is_sample ? { requested_price: Number(req.price), special_price_reason: req.reason } : {}),
          };
          // §3-C — baris sample: harga master sample / manual, dipenuhi lewat permintaan potong gudang.
          if (item.is_sample) {
            return { ...base, unit: item.product.base_unit || item.unit, price_approval_id: "", is_sample: true,
              sample_kind: item.sample_kind || "standard",
              sample_price: Number(item.sample_price) > 0 ? Number(item.sample_price) : null };
          }
          // SALES REVAMP V2 — Beli per Roll: kirim pilihan roll eksplisit.
          if (item.purchase_mode === "roll") {
            return { ...base, purchase_mode: "roll", roll_lines: item.roll_lines || [],
              rounding_choice: item.rounding_choice || "", target_quantity: item.target_quantity ?? null };
          }
          return base;
        }),
      };
      const r = await offlinePost(`${API}/sales-orders`, payload, { label: `Pesanan ${selectedCustomer?.name || ""} (${isi.length} baris)`,
        baris: isi.map((i) => i.product.name) });
      if (r.queued) {
        // Offline (HP sales): pesanan antre dengan Idempotency-Key — dikirim sekali saat sinyal kembali.
        setNotice("Tidak ada sinyal. Pesanan tersimpan di HP dan dikirim sendiri, satu kali, saat sinyal kembali.");
        setCart([]);
        return { ok: true };
      }
      const response = { data: r.data };
      const o = response.data;
      const tail = o.ppn_amount > 0 ? ` · PPN ${formatQty(o.ppn_amount)}` : "";
      const isSmp = o.order_type === "sample";
      setNotice(isSmp
        ? `${o.number} (Pesanan Sample ${o.sample_billing === "free" ? "GRATIS" : "BERBAYAR"}) dibuat — ${o.sample_billing === "paid" ? "menunggu persetujuan pembayaran Finance/Admin Sample." : "langsung masuk meja Admin Sample."}`
        : `${o.number} dibuat (${soStatusText(o)})${tail}. Grand total Rp ${formatQty(o.grand_total)}`
          + ((o.pending_approvals || []).some((x) => x.type === "special_price" && x.status === "pending")
            ? " (harga normal) — harga khusus diminta untuk pesanan ini; belum masuk gudang sampai Manajer memutuskan."
            : ".")
          + (o.pasokan?.length ? ` Pending: ${kalimatTerikat(o.pasokan)}.` : ""));   // G5-B — yang benar-benar terikat
      setCart([]);
      setActiveView(isSmp ? "sample-orders" : "orders");
      // P1-D — pesanan sudah jadi: jendela tidak menunggu daftar dimuat ulang, dan gagal memuatnya bukan pesanan gagal.
      Promise.resolve(loadAll()).catch(() => {});
      return { ok: true };
    } catch (error) {
      const detail = error.response?.data?.detail;
      // KN_17 — 409 gate kredit (customer terblokir tanpa override approved)
      if (typeof detail === "object" && detail && detail.code === "CREDIT_BLOCKED") {
        // CR-T3 — alasan kini {code, message}
        const reasons = (detail.reasons || []).map((r) => (typeof r === "string" ? r : r?.message || "")).filter(Boolean).join(" ");
        return { ok: false, error: `${detail.message}${reasons ? ` ${reasons}` : ""}` };
      }
      // W2-REQ-07 — stok dicadangkan makloon: mode "approve" → konfirmasi lalu kirim ulang (butuh ACC manajer).
      if (typeof detail === "object" && detail && detail.code === "MAKLOON_RESERVED_APPROVAL") {
        const ok = await askConfirm({
          title: "Stok dicadangkan untuk makloon",
          message: `${detail.message} Pesanan akan menunggu persetujuan manajer.`,
          confirmLabel: "Lanjut & minta persetujuan",
        });
        if (ok) return submitOrder({ ...extra, confirm_makloon_override: true });
        return { ok: false, error: "Pesanan belum dibuat: stoknya dicadangkan untuk makloon." };
      }
      if (["HARGA_BERUBAH", "SYARAT_BERUBAH"].includes(detail?.code)) {   // harga, termin, dan PPN ditanyakan sekaligus
        const harga = detail.items || [];
        const ok = await askConfirm({
          title: harga.length ? "Harga sudah berubah" : "Termin atau PPN sudah berubah", confirmLabel: harga.length ? "Pesan dengan harga baru" : "Pesan dengan syarat baru", testId: "harga-berubah",
          message: [...harga.map((h) => `${h.nama}: ${formatCurrency(h.lama)} menjadi ${formatCurrency(h.baru)} per ${h.unit}${h.khusus_berakhir ? " (harga khususnya sudah berakhir)" : ""}.`), detail.syarat?.kalimat].filter(Boolean).join(" "),
        });
        if (ok) return submitOrder({ ...extra, harga_disetujui: { ...extra.harga_disetujui, ...Object.fromEntries(harga.map((h) => [h.product_id, h.baru])) },
          ...(detail.syarat ? { syarat_dilihat: { payment_term_code: detail.syarat.payment_term_code, tanpa_ppn: detail.syarat.tanpa_ppn } } : {}) });
        return { ok: false, error: "Pesanan belum dibuat. Tutup lalu buka lagi keranjangnya untuk melihat yang baru." };
      }
      // G1-D — aturan "wajib satu lot": tanya pilihannya (stok bisa berubah sesudah layar checkout dibuka), lalu kirim ulang.
      if (["SINGLE_LOT_NOT_ENOUGH", "LOT_NEEDS_APPROVAL"].includes(detail?.code) && detail.options?.length) {
        const isian = await tanyaPilihanLot(detail);
        if (isian) return submitOrder({ ...extra, ...isian });
        return { ok: false, error: `Pesanan belum dibuat. ${detail.message}` };
      }
      // VP-3 — satu versi warna tidak cukup, atau dua versi tanpa persetujuan toko (stoknya bisa berubah sesudah checkout dibuka).
      if (["VERSI_TIDAK_CUKUP", "VERSI_CAMPUR"].includes(detail?.code) && detail.options?.length) {
        const isian = await tanyaPilihanVersi(detail);
        if (isian) return submitOrder({ ...extra, ...isian });
        return { ok: false, error: `Pesanan belum dibuat. ${detail.message}` };
      }
      // Sub-fase 1.7 — 409 mixed-lot terstruktur (detail object). UI dialog menangani konfirmasi;
      // pesan fallback bila sampai ke sini tanpa konfirmasi.
      return { ok: false, error: apiErrorText(error, "Pesanan belum dibuat. Coba lagi.") };
    }
  };

  const mutateOrder = async (path, successMessage) => {
    try {
      const response = await axios.post(`${API}${path}`);
      setNotice(successMessage(response.data));
      await loadAll();
    } catch (error) {
      setNotice(error.response?.data?.detail || "Aksi order gagal.");
    }
  };

  const approvePurchaseOrder = async (poId) => {
    try {
      const response = await axios.post(`${API}/purchase-orders/${poId}/approve`);
      setNotice(`PO ${response.data.po_number} disetujui. Inbound task otomatis dibuat.`);
      await loadAll();
      return response.data;
    } catch (error) {
      setNotice(error.response?.data?.detail || "Gagal approve PO.");
      return null;
    }
  };

  const markDelivered = async (orderId) => {
    try {
      const response = await axios.post(`${API}/sales-orders/${orderId}/mark-delivered`);
      setNotice(`Order ${response.data.number} ditandai DITERIMA (Selesai).`);
      await loadAll();
      return response.data;
    } catch (error) {
      setNotice(error.response?.data?.detail || "Gagal menandai diterima.");
      return null;
    }
  };

  // Tinjauan akhir G3 (C-1) — tombol "Faktur (PPN)" mencetak lewat mesin registri (`/pdf/render`: `document.print` + izin
  // modul dokumen, nominal tersamar "Rp ••••" untuk peran tanpa izin lihat harga), bukan mesin templat lama
  // `documents/generate|preview` yang dulu mencetak harga utuh untuk semua pembaca.
  const generateDocument = (documentType, orderId) => {
    const jenis = PDF_JENIS_LAMA[documentType] || documentType;
    window.open(`${API}/pdf/render/${jenis}/${orderId}?format=html&download=false`, "_blank", "noopener,noreferrer");
    setNotice("Dokumen dibuka di tab baru untuk dicetak.");
  };

  const generateLabel = async (targetType, targetId) => {
    try {
      const validTargetType = ["product", "wms_task"].includes(targetType) ? targetType : "product";
      const response = await axios.post(`${API}/documents/barcode`, { target_type: validTargetType, target_id: targetId, label_size: "80x50mm" });
      setLastLabel({ label_html: response.data.label_html, code: targetId, label_size: "80x50mm", qr_matrix: [] });
      setActiveView("documents");
      setNotice(`Label barcode untuk ${targetType}/${targetId} berhasil dibuat.`);
    } catch (error) {
      setNotice(error.response?.data?.detail || "Gagal generate label.");
    }
  };

  // KODE (22 Des) — pesan galat master data SELALU kalimat (string). `detail` server bisa berupa objek
  // `{code, message}` (mis. 400 INDUK_WAJIB); dulu objek itu diteruskan ke `setNotice` lalu dirender `{notice}` →
  // React melempar galat ("Objects are not valid as a React child") dan layar runtuh.
  const adminErrorText = (error, fallback) => (error?.response?.data?.detail ? apiErrorText(error, fallback) : fallback);

  // Fase A — mengembalikan {ok, data, error} agar form (mis. master produk) bisa
  // menampilkan pesan validasi domain 400 secara inline, bukan hanya notice global.
  const adminCreate = async (resource, payload) => {
    try {
      const response = await axios.post(`${API}/${resource}`, payload);
      setNotice(`${resource} dibuat: ${response.data.name || response.data.code || response.data.email}`);
      await loadAll();
      return { ok: true, data: response.data };
    } catch (error) {
      const msg = adminErrorText(error, `Gagal membuat ${resource}.`);
      setNotice(msg);
      return { ok: false, error: msg };
    }
  };

  const adminPatch = async (resource, id, dataPatch) => {
    try {
      const response = await axios.patch(`${API}/${resource}/${id}`, { data: dataPatch });
      setNotice(`${resource} berhasil diupdate.`);
      await loadAll();
      return { ok: true, data: response.data };
    } catch (error) {
      const msg = adminErrorText(error, `Gagal update ${resource}.`);
      setNotice(msg);
      return { ok: false, error: msg };
    }
  };

  // UAT 24 Okt (audit UI tahap 2) — G0-11 · P-01: "Nonaktifkan" di Master Data dulu langsung DELETE tanpa konfirmasi
  // dan pesannya memakai nama resource mentah ("customers dinonaktifkan.", "Gagal deactivate customers.").
  const adminDelete = async (resource, id, name = "") => {
    const noun = RESOURCE_LABEL[resource] || "data";
    const key = resource === "document-templates" ? "templates" : resource;
    const row = (Array.isArray(data?.[key]) ? data[key] : []).find((r) => r?.id === id);
    const nm = name || row?.name || row?.code || "";
    const subject = `${noun}${nm ? ` ${nm}` : ""}`;
    const ok = await askConfirm({
      title: `Nonaktifkan ${subject}?`,
      message: `${capFirst(noun)} ini tidak bisa dipakai di transaksi baru. Data & riwayat lamanya tetap tersimpan dan bisa diaktifkan kembali.`,
      danger: true,
      confirmLabel: "Nonaktifkan",
      testId: "admin-delete-confirm",
    });
    if (!ok) return;
    try {
      // PLG-T11 — pelanggan tidak punya DELETE di server; "Nonaktifkan" = ubah status lewat PATCH (data tetap tersimpan).
      if (resource === "customers") await axios.patch(`${API}/customers/${id}`, { data: { status: "inactive" } });
      else await axios.delete(`${API}/${resource}/${id}`);
      setNotice(`${capFirst(subject)} dinonaktifkan.`);
      await loadAll();
    } catch (error) {
      setNotice(adminErrorText(error, `Gagal menonaktifkan ${subject}.`));
    }
  };

  const subjekImpor = (r) => ({ products: "produk", customers: "pelanggan", warehouses: "gudang" }[r] || r);

  const importMaster = async (resource, file, dry_run = false) => {
    if (!file) { setNotice("Pilih file CSV/XLSX terlebih dahulu."); return; }
    const form = new FormData();
    form.append("file", file);
    try {
      const resourceMap = { products: "import-products", customers: "import-customers", warehouses: "import-warehouses" };
      const endpoint = resourceMap[resource] || `import-${resource}`;
      const url = `${API}/master-data/${endpoint}${dry_run ? "?dry_run=true" : ""}`;
      const response = await axios.post(url, form, { headers: { "Content-Type": "multipart/form-data" } });
      const errs = response.data.errors || [];
      const errText = errs.length ? ` ${errs.slice(0, 3).join("; ")}${errs.length > 3 ? "; dan lainnya" : ""}` : "";
      setNotice(`${dry_run ? "Pratinjau" : "Hasil"} impor ${subjekImpor(resource)}: ${ringkasImpor(response.data)}.${errText}`);
      if (!dry_run) await loadAll();
      return response.data;
    } catch (error) {
      setNotice(adminErrorText(error, `Impor ${subjekImpor(resource)} gagal.`));
    }
    return null;
  };

  const exportMaster = async (resource, _format) => {
    try {
      const resourceMap = { products: "export-products", customers: "export-customers", warehouses: "export-warehouses" };
      const endpoint = resourceMap[resource] || `export-${resource}`;
      const response = await axios.get(`${API}/master-data/${endpoint}`, { responseType: "blob" });
      const url = URL.createObjectURL(new Blob([response.data]));
      const link = document.createElement("a");
      link.href = url;
      link.download = `kain_nusantara_${resource}.csv`;
      link.click();
      URL.revokeObjectURL(url);
      setNotice(`${resource} berhasil di-export sebagai CSV.`);
    } catch (error) {
      setNotice(adminErrorText(error, `Export ${resource} gagal.`));
    }
  };

  const seedDemo = async () => {
    const ok = await askConfirm({
      title: "Ganti SELURUH data operasional dengan data demo?",
      message: "Semua pesanan, stok, tugas gudang, pengguna, dan produk yang ada sekarang akan "
        + "DIHAPUS, lalu diganti data demo yang realistis. Tindakan ini tidak bisa dibatalkan.",
      confirmLabel: "Hapus & Isi Data Demo",
      danger: true,
      testId: "seed-demo-confirm",
    });
    if (!ok) return;
    setNotice("Sedang menjalankan seed demo... mohon tunggu 5–10 detik.");
    try {
      const response = await axios.post(`${API}/admin/seed-demo`, {
        confirm: "YES_CLEAR_AND_SEED_DEMO_DATA",
      });
      const s = response.data.summary || {};
      setNotice(
        `Seed sukses · ${s.products || 0} produk · ${s.sales_orders || 0} order · ` +
        `${s.inbound_tasks || 0} inbound · ${s.outbound_tasks || 0} outbound. ` +
        `Silakan refresh halaman.`
      );
      await loadAll();
    } catch (error) {
      setNotice(error.response?.data?.detail || "Seed gagal dijalankan.");
    }
  };

  const previewTemplate = async (templateId, orderId) => {
    try {
      // G3 D4-DOC-01 — pratinjau template TERPILIH (id); jenis dokumen ditentukan server dari template.
      const response = await axios.post(`${API}/document-templates/${templateId}/preview`, { source_id: orderId }, { responseType: "text" });
      setPreviewHtml(response.data);
      setNotice("Preview template diperbarui.");
    } catch (error) {
      const raw = error.response?.data;
      let detail = raw?.detail;
      if (typeof raw === "string") { try { detail = JSON.parse(raw).detail; } catch { detail = ""; } }
      setNotice(detail || "Preview template gagal. Pastikan ada order untuk preview.");
    }
  };

  // ── Notification Center (Fase 0) ──────────────────────────────────────────
  // BERHALAMAN (2026-06): daftar dulu dipotong keras di 100 baris tanpa halaman
  // berikutnya, sementara lencana menghitung SEMUA yang belum dibaca — begitu kotak
  // melewati 100 pesan, angka di lencana tak lagi bisa dibuktikan dari layar.
  const NOTIF_PAGE_SIZE = 20;
  // DS-T8 (putusan 12) — `{keepPages: true}` (jalur seketika): halaman "Muat lagi" tetap (≤ 200 baris = batas server).
  const loadNotifications = useCallback(async (opts) => {
    const pages = opts?.keepPages === true ? Math.min(Math.max(1, notifPages.current), 200 / NOTIF_PAGE_SIZE) : 1;
    const params = { page: 1, page_size: NOTIF_PAGE_SIZE * pages };
    if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
    const eq = (selectedEntity && selectedEntity !== "all") ? `?entity_id=${selectedEntity}` : "";
    try {
      const [n, u] = await Promise.all([
        axios.get(`${API}/notifications`, { params }),
        axios.get(`${API}/notifications/unread-count${eq}`),
      ]);
      const items = Array.isArray(n.data?.items) ? n.data.items : [];
      setNotifications(items);
      sirenOnNewAlarms(items);   // sirine kepala gudang — alarm gate MERAH baru
      notifPages.current = pages > 1 ? pages : (n.data?.page || 1);
      setNotifMeta?.({ page: notifPages.current, total: n.data?.total || items.length,
                       has_more: Boolean(n.data?.has_more) });
      setUnreadCount(u.data?.count || 0);
    } catch (_) { /* silent */ }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedEntity]);

  /** Halaman berikutnya lonceng — ditambahkan ke daftar (tidak menggantinya). */
  const loadMoreNotifications = useCallback(async (nextPage) => {
    const params = { page: nextPage, page_size: NOTIF_PAGE_SIZE };
    if (selectedEntity && selectedEntity !== "all") params.entity_id = selectedEntity;
    try {
      const res = await axios.get(`${API}/notifications`, { params });
      const items = Array.isArray(res.data?.items) ? res.data.items : [];
      setNotifications((prev) => {
        const seen = new Set(prev.map((n) => n.id));
        return [...prev, ...items.filter((n) => !seen.has(n.id))];
      });
      notifPages.current = res.data?.page || nextPage;
      setNotifMeta?.({ page: notifPages.current,
                       total: res.data?.total || 0,
                       has_more: Boolean(res.data?.has_more) });
    } catch (_) { /* silent */ }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedEntity]);

  const markNotificationRead = async (id) => {
    try { await axios.post(`${API}/notifications/${id}/read`); await loadNotifications(); } catch (_) {}
  };

  const markAllNotificationsRead = async () => {
    const eq = (selectedEntity && selectedEntity !== "all") ? `?entity_id=${selectedEntity}` : "";
    try {
      await axios.post(`${API}/notifications/read-all${eq}`);
      await loadNotifications();
      setNotice("Semua notifikasi ditandai dibaca.");
    } catch (_) {}
  };

  const generateNotifications = async () => {
    try {
      const r = await axios.post(`${API}/notifications/generate`);
      setNotice(`Scan event selesai: ${r.data.created} notifikasi baru.`);
      await loadNotifications();
    } catch (error) {
      setNotice(error.response?.data?.detail || "Gagal memindai notifikasi.");
    }
  };

  // Depth #3 — approve PO langsung dari kartu notifikasi.
  const approveFromNotification = async (notif) => {
    if (!notif?.action_id) return null;
    if (notif.action_type === "izin_muat") {   // PP-03 — izin kirim yang diminta gudang
      try {
        const kalimat = await izinkanDariNotif(notif);
        if (kalimat) { setNotice(kalimat); try { await axios.post(`${API}/notifications/${notif.id}/read`); } catch (_) {} await loadNotifications(); }
        return kalimat || null;
      } catch (error) {
        setNotice(apiErrorText(error, "Izinnya belum tercatat. Coba lagi."));
        return null;
      }
    }
    if (notif.action_type === "vendor_bill_approve") {   // COMM-04 — tagihan vendor kampanye
      // PK-13 (A5) — muat tagihan dulu (nomor, pemasok, nominal, PT) lalu tanya; gagal memuat → galat, TIDAK disetujui.
      let bill;
      try {
        bill = (await axios.get(`${API}/vendor-bills/${notif.action_id}`)).data;
      } catch (error) {
        const d = error.response?.data?.detail;
        setNotice((typeof d === "string" ? d : d?.message) || "Gagal memuat tagihan — tagihan belum disetujui.");
        return null;
      }
      if (!(await confirmBillApprove(bill, entities))) return null;
      try {
        const res = await billApproveIntent.send({ id: notif.action_id, aksi: "approve" },
          (k) => aksiTagihan("approve", notif.action_id, undefined, k));
        setNotice(`Tagihan ${res.data.bill_number} disetujui — Beban Pemasaran & Hutang dijurnal.`);
        await loadNotifications();
        await loadAll();
        return res.data;
      } catch (error) {
        const d = error.response?.data?.detail;
        setNotice((typeof d === "string" ? d : d?.message) || "Gagal menyetujui tagihan dari notifikasi.");
        return null;
      }
    }
    try {
      const res = await axios.post(`${API}/purchase-orders/${notif.action_id}/approve`);
      setNotice(`PO ${res.data.po_number} disetujui dari notifikasi. Inbound task dibuat.`);
      try { await axios.post(`${API}/notifications/${notif.id}/read`); } catch (_) {}
      await loadNotifications();
      await loadAll();
      return res.data;
    } catch (error) {
      setNotice(error.response?.data?.detail || "Gagal approve PO dari notifikasi.");
      return null;
    }
  };

  return {
    login, logout, showMetricDetail, loadAll,
    inspectProduct, addToCart, createCustomer, submitOrder, mutateOrder,
    markDelivered, generateDocument, generateLabel,
    approvePurchaseOrder,
    adminCreate, adminPatch, adminDelete, importMaster, exportMaster,
    seedDemo, previewTemplate,
    loadNotifications, loadMoreNotifications,
    markNotificationRead, markAllNotificationsRead, generateNotifications,
    approveFromNotification,
  };
}
