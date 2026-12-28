// BSK-T9 — layar Barang BS (barang sortir): Stok BS, terima karung, turunkan ke BS, cetak label, turunkan nilai.
// Angka harapan dihitung tangan di komentar. API ditiru; wewenang tombol dari izin (`can`), bukan nama peran.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import BarangBsView from "../inventory/bs/BarangBsView";
import BsStokList from "../inventory/bs/BsStokList";
import { printInboundRollLabels } from "../../utils/rollLabels";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockAskReason = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), put: jest.fn(), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../services/confirmService", () => ({
  __esModule: true,
  askReason: (...a) => mockAskReason(...a),
  askConfirm: jest.fn(async () => true),
  askChoice: jest.fn(async () => "page"),
}));
jest.mock("../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onValueChange?.(e.target.value)}>
      <option value="">—</option>
      {(p.options || []).filter((o) => o.value !== "").map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../../components/EntityScopeBanner", () => ({ __esModule: true, default: () => <div data-testid="stub-scope" /> }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
// G1-F — kunci kirim ulang di dalam isi juga dikirim sebagai header, dan keduanya harus sama.
const berkepala = () => ({ headers: { "Idempotency-Key": mockPost.mock.calls[mockPost.mock.calls.length - 1][1].kunci } });
const teks = (el) => (el ? el.textContent.replace(/\s+/g, " ").trim() : "");
const flush = async (n = 4) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await flush();
}
const klik = async (el, kali = 1) => { await act(async () => { for (let i = 0; i < kali; i += 1) el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); await flush(); };
async function ketik(el, nilai) {
  const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement : el.tagName === "SELECT" ? HTMLSelectElement : HTMLInputElement;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto.prototype, "value").set.call(el, nilai);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
}

const KARUNG = { id: "r1", nomor: "KRG-00001", bentuk: "karung", produk: "BS Kiloan Campur", qty: 25.5, unit: "kg", gudang: "Gudang A",
  pt: "PT KSC", keadaan: "tersedia", bernilai: false, nilai: 0, asal: { sumber: "makloon", label: "Hasil makloon", ref_number: "SPK-1" }, umur_hari: 3 };
const ROLL = { id: "r2", nomor: "R-0042", bentuk: "roll", produk: "Katun Combed", qty: 100, unit: "yard", gudang: "Gudang A",
  pt: "PT KSC", keadaan: "tersedia", bernilai: true, nilai: 1500000, asal: { sumber: "regrade", label: "Turun mutu di gudang", ref_number: "" }, umur_hari: 10 };
const amplop = (items) => ({ data: { items, total: items.length, page: 1, page_size: 50, has_more: false } });
const IZIN_BUAT = { bs: ["view", "create"], wms: ["view", "scan"] };
const IZIN_PENUH = { bs: ["view", "create", "approve"], wms: ["view", "scan"], costing: ["view"] };
const USER = (permissions) => ({ id: "u1", name: "Sari", role: "warehouse", permissions });

function sediakan({ stok = [KARUNG, ROLL], stokError = false } = {}) {
  mockGet.mockImplementation((url) => {
    if (url === "/api/bs/stok") return stokError ? Promise.reject({ response: { status: 500, data: { detail: "boom" } } }) : Promise.resolve(amplop(stok));
    if (url === "/api/rfid/printers/tujuan") return Promise.resolve({ data: { printers: [{ id: "prn_bs", nama: "Printer QR", lokasi: "Gudang A", status: "siap", status_label: "Siap" }] } });
    if (url === "/api/bs/jenis") return Promise.resolve({ data: [{ id: "p_campur", name: "BS Kiloan Campur" }] });
    if (url === "/api/makloon-orders") return Promise.resolve({ data: [{ id: "mko1", mko_number: "SPK-1", status: "open" }, { id: "mko2", mko_number: "SPK-2", status: "cancelled" }] });
    if (url === "/api/warehouses") return Promise.resolve({ data: [{ id: "wh1", name: "Gudang A" }] });
    if (url === "/api/rfid/lookup") return Promise.resolve({ data: { roll: { id: "r2", roll_no: "R-0042", length_remaining: 100, unit: "yard", grade: "A", unit_cost: 15000 }, product_name: "Katun Combed" } });
    return Promise.resolve({ data: {} });
  });
}
const lihatView = (izin, extra = {}) => <BarangBsView currentUser={USER(izin)} selectedEntity="ent_ksc" {...extra} />;
const paramsStok = () => mockGet.mock.calls.filter((c) => c[0] === "/api/bs/stok").map((c) => c[1]?.params || {});

beforeEach(() => { sediakan(); });
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = "";
  mockGet.mockReset(); mockPost.mockReset(); mockAskReason.mockReset();
});

describe("BSK-T9 — daftar Stok BS", () => {
  test("U1 baris karung berlabel Karung dan 25,5 kg; saringan Karung mengirim bentuk=karung", async () => {
    await mount(lihatView(IZIN_BUAT));
    const baris = teks(q("bs-row-r1"));
    expect(baris).toContain("Karung");
    expect(baris).toContain("25,5 kg");
    expect(baris).toContain("KRG-00001");
    expect(teks(q("bs-row-r2"))).toContain("Roll");
    expect(paramsStok()[0].bentuk).toBeUndefined();
    await ketik(q("bs-bentuk"), "karung"); await flush();
    expect(paramsStok().some((p) => p.bentuk === "karung")).toBe(true);
    await ketik(q("bs-keadaan"), "bernilai"); await flush();
    expect(paramsStok().some((p) => p.keadaan === "bernilai")).toBe(true);
  });

  test("U2 label saringan persis spec", async () => {
    await mount(lihatView(IZIN_BUAT));
    expect(teks(q("bs-bentuk"))).toBe("—RollKarung");
    expect(teks(q("bs-keadaan"))).toBe("—TersediaDipesanMenunggu hapusDiklaim ke pemasokMasih bernilai");
  });

  test("U3 kolom Nilai hanya dengan costing.view", async () => {
    await mount(lihatView(IZIN_BUAT));
    expect(teks(q("bs-table"))).not.toContain("Nilai");
    expect(teks(q("bs-row-r2"))).not.toContain("1.500.000");
    for (const r of roots) await act(async () => r.unmount());
    roots = []; document.body.innerHTML = "";
    await mount(lihatView(IZIN_PENUH));
    expect(teks(q("bs-table"))).toContain("Nilai");
    expect(teks(q("bs-row-r2"))).toContain("1.500.000");
  });

  test("U4 keadaan kosong, galat, dan tanpa izin dibedakan", async () => {
    sediakan({ stok: [] });
    await mount(lihatView(IZIN_BUAT));
    expect(teks(q("bs-empty"))).toContain("Belum ada barang BS");
    expect(q("bs-error")).toBeNull();
    for (const r of roots) await act(async () => r.unmount());
    roots = []; document.body.innerHTML = "";
    sediakan({ stokError: true });
    await mount(lihatView(IZIN_BUAT));
    expect(q("bs-error")).not.toBeNull();
    expect(q("bs-empty")).toBeNull();
    for (const r of roots) await act(async () => r.unmount());
    roots = []; document.body.innerHTML = "";
    await mount(lihatView({ order: ["view"] }));
    expect(q("bs-no-access")).not.toBeNull();
  });

  test("U5 tombol sesuai izin; Semua PT mematikan tombol buat", async () => {
    await mount(lihatView({ bs: ["view"] }));
    expect(q("bs-terima-karung")).toBeNull();
    expect(q("bs-turunkan")).toBeNull();
    for (const r of roots) await act(async () => r.unmount());
    roots = []; document.body.innerHTML = "";
    await mount(lihatView(IZIN_BUAT));
    expect(q("bs-terima-karung").disabled).toBe(false);
    for (const r of roots) await act(async () => r.unmount());
    roots = []; document.body.innerHTML = "";
    await mount(<BarangBsView currentUser={USER(IZIN_BUAT)} selectedEntity="all" />);
    expect(q("bs-terima-karung").disabled).toBe(true);
    expect(q("bs-turunkan").disabled).toBe(true);
    expect(q("bs-buat-catatan")).not.toBeNull();
    expect(q("bs-row-r1")).not.toBeNull();   // daftar tetap tampil
  });

  test("U6 tombol Jual/Ajukan hapus tersembunyi bila prop kosong, tampil bila ada", async () => {
    await mount(<BsStokList entityId="ent_ksc" perms={IZIN_BUAT} />);
    await klik(q("bs-pilih-r1"));
    expect(q("bs-jual")).toBeNull();
    expect(q("bs-ajukan-hapus")).toBeNull();
    for (const r of roots) await act(async () => r.unmount());
    roots = []; document.body.innerHTML = "";
    const onJual = jest.fn();
    await mount(<BsStokList entityId="ent_ksc" perms={IZIN_BUAT} onJual={onJual} onAjukanHapus={() => {}} />);
    await klik(q("bs-pilih-r1"));
    await klik(q("bs-jual"));
    expect(onJual).toHaveBeenCalledWith([expect.objectContaining({ id: "r1" })]);
    expect(q("bs-ajukan-hapus")).not.toBeNull();
  });
});

describe("BSK-T9 — Terima karung", () => {
  async function isi() {
    await klik(q("bs-terima-karung"));
    await ketik(q("bs-karung-spk"), "mko1");
    await ketik(q("bs-karung-gudang"), "wh1");
    await ketik(q("bs-karung-berat-0"), "25,5");
  }

  test("U7 mengirim satu POST berkunci walau tombol diklik dua kali; SPK batal tidak ditawarkan", async () => {
    mockPost.mockResolvedValue({ data: { karung: [{ id: "k1", nomor: "KRG-00007", product_id: "p_campur", berat_kg: 25.5, status: "available" }], jumlah: 1, total_kg: 25.5 } });
    await mount(lihatView(IZIN_BUAT));
    await klik(q("bs-terima-karung"));
    expect(Array.from(q("bs-karung-spk").options).map((o) => o.textContent)).toEqual(["—", "SPK-1"]);
    await isi();
    const kirim = q("bs-karung-modal-submit");
    await klik(kirim, 2);
    expect(mockPost).toHaveBeenCalledTimes(1);
    expect(mockPost).toHaveBeenCalledWith("/api/bs/karung", {
      sumber: "makloon", mko_id: "mko1", warehouse_id: "wh1", karung: [{ berat_kg: 25.5, product_id: "p_campur" }], kunci: expect.any(String) }, berkepala());
    expect(teks(q("bs-karung-nomor"))).toContain("KRG-00007");
    expect(q("bs-karung-label-actions")).not.toBeNull();
    expect(teks(q("bs-karung-label-popup"))).toContain("1 karung");
  });

  test("U8 galat server BERAT_WAJIB tampil sebagai teksnya", async () => {
    mockPost.mockRejectedValue({ response: { status: 400, data: { detail: { code: "BERAT_WAJIB", message: "Isi berat setiap karung (kg, lebih dari 0)." } } } });
    await mount(lihatView(IZIN_BUAT));
    await isi();
    await klik(q("bs-karung-modal-submit"));
    expect(mockPost).toHaveBeenCalledTimes(1);
    expect(teks(q("bs-karung-modal-error"))).toBe("Isi berat setiap karung (kg, lebih dari 0).");
  });

  test("U9 berat kosong ditolak di layar tanpa memanggil server; stok lama tidak butuh SPK", async () => {
    mockPost.mockResolvedValue({ data: { karung: [], jumlah: 0, total_kg: 0 } });
    await mount(lihatView(IZIN_BUAT));
    await klik(q("bs-terima-karung"));
    await ketik(q("bs-karung-spk"), "mko1");
    await ketik(q("bs-karung-gudang"), "wh1");
    await klik(q("bs-karung-modal-submit"));
    expect(mockPost).not.toHaveBeenCalled();
    expect(teks(q("bs-karung-modal-error"))).toBe("Isi berat setiap karung (kg, lebih dari 0).");
    await klik(q("bs-karung-sumber-stok_awal"));
    expect(q("bs-karung-spk")).toBeNull();
  });
});

describe("BSK-T9 — Turunkan ke BS", () => {
  async function tambahRoll() {
    await klik(q("bs-turunkan"));
    await ketik(q("bs-turun-kode"), "R-0042");
    await klik(q("bs-turun-tambah"));
  }

  test("U10 menolak simpan tanpa alasan; dengan alasan mengirim roll_ids, hasil, alasan, kunci", async () => {
    mockPost.mockResolvedValue({ data: { rolls: [{ id: "r2", nomor: "R-0042", grade: "BS" }], karung: [], penurunan: [] } });
    await mount(lihatView(IZIN_PENUH));
    await tambahRoll();
    expect(teks(q("bs-turun-daftar"))).toContain("R-0042");
    expect(teks(q("bs-turun-nilai"))).toContain("Nilai yang dibebankan"); // 100 yd x Rp 15.000 = Rp 1.500.000
    expect(teks(q("bs-turun-nilai"))).toContain("1.500.000");
    await klik(q("bs-turun-modal-submit"));
    expect(mockPost).not.toHaveBeenCalled();
    expect(teks(q("bs-turun-modal-error"))).toContain("alasan");
    await ketik(q("bs-turun-alasan"), "cacat tenun parah");
    await klik(q("bs-turun-modal-submit"), 2);
    expect(mockPost).toHaveBeenCalledTimes(1);
    expect(mockPost).toHaveBeenCalledWith("/api/bs/turunkan", { roll_ids: ["r2"], hasil: "roll", alasan: "cacat tenun parah", kunci: expect.any(String) }, berkepala());
  });

  test("U11 hasil karung menambah baris karung; tanpa costing.view ringkasan nilai tidak tampil", async () => {
    mockPost.mockResolvedValue({ data: { rolls: [{ id: "r2" }], karung: [{ id: "k9", nomor: "KRG-00009", product_id: "p_campur", berat_kg: 12 }], penurunan: [] } });
    await mount(lihatView(IZIN_BUAT));
    await tambahRoll();
    expect(q("bs-turun-nilai")).toBeNull();
    await ketik(q("bs-turun-alasan"), "sisa potongan");
    await klik(q("bs-turun-hasil-pilih-karung"));
    await ketik(q("bs-turun-berat-0"), "12");
    await klik(q("bs-turun-modal-submit"));
    expect(mockPost).toHaveBeenCalledWith("/api/bs/turunkan", {
      roll_ids: ["r2"], hasil: "karung", alasan: "sisa potongan", karung: [{ berat_kg: 12, product_id: "p_campur" }], kunci: expect.any(String) }, berkepala());
    expect(teks(q("bs-turun-karung"))).toContain("KRG-00009");
  });
});

describe("BSK-T9 — Cetak label dan Turunkan nilai", () => {
  test("U12 Cetak label: pilih printer dulu, lalu /rfid/print-jobs dengan id terpilih dan printernya (G3-B)", async () => {
    mockPost.mockResolvedValue({ data: { job_number: "PJ-1", item_count: 2 } });
    await mount(<BsStokList entityId="ent_ksc" perms={IZIN_BUAT} />);
    expect(q("bs-cetak")).toBeNull();            // belum ada yang dipilih
    await klik(q("bs-pilih-r1"));
    await klik(q("bs-pilih-r2"));
    await klik(q("bs-cetak"));
    expect(mockPost).not.toHaveBeenCalled();
    expect(q("kirim-label-qr-printer")).not.toBeNull();
    await klik(q("kirim-label-qr-kirim"));
    expect(mockPost).toHaveBeenCalledWith("/api/rfid/print-jobs", { roll_ids: ["r1", "r2"], kind: "qr_label", source: "stok_bs", printer_id: "prn_bs" },
      { headers: { "Idempotency-Key": expect.any(String) } });
    expect(teks(q("bs-info"))).toContain("PJ-1");
  });

  test("U13 Turunkan nilai: hanya bs.approve; konfirmasi menyebut total nilai dan PT", async () => {
    mockAskReason.mockResolvedValue("nilai sisa sudah tidak laku");
    mockPost.mockResolvedValue({ data: { penurunan: [], jumlah: 1 } });
    await mount(<BsStokList entityId="ent_ksc" perms={IZIN_BUAT} />);
    await klik(q("bs-pilih-r2"));
    expect(q("bs-turun-nilai")).toBeNull();      // tanpa bs.approve
    for (const r of roots) await act(async () => r.unmount());
    roots = []; document.body.innerHTML = "";
    await mount(<BsStokList entityId="ent_ksc" perms={IZIN_PENUH} />);
    await klik(q("bs-pilih-r1"));                // karung tidak bernilai → tombol belum ada
    expect(q("bs-turun-nilai")).toBeNull();
    await klik(q("bs-pilih-r2"));
    await klik(q("bs-turun-nilai"));
    const opsi = mockAskReason.mock.calls[0][0];
    expect(opsi.message).toContain("1.500.000");
    expect(opsi.message).toContain("PT KSC");
    expect(mockPost).toHaveBeenCalledWith("/api/bs/turunkan-nilai", { roll_ids: ["r2"], alasan: "nilai sisa sudah tidak laku", kunci: expect.any(String) }, berkepala());
  });
});

describe("BSK-T9 fix 1 — label karung", () => {
  const ambilHtml = async (task, rolls) => {
    let html = "";
    const w = { document: { open() {}, write(h) { html += h; }, close() {} } };
    const asli = window.open;
    window.open = () => w;
    try { await printInboundRollLabels(task, rolls); } finally { window.open = asli; }
    return html;
  };
  const teksHtml = (h) => h.replace(/<[^>]+>/g, "|").replace(/\|+/g, "|");

  test("U14 label karung: 'Karung KRG-… · 25,5 kg · produk', tanpa Grade/Lot; berat bulat tanpa ,0", async () => {
    const html = await ambilHtml({ product_name: "BS Kiloan Campur", warehouse_id: "wh1" },
      [{ roll_no: "KRG-00001", length: 25.5, unit: "kg", grade: "BS", bentuk: "karung" },
        { roll_no: "KRG-00002", length: 12, unit: "kg", grade: "BS", bentuk: "karung" }]);
    expect(html).toContain("Karung KRG-00001 · 25,5 kg · BS Kiloan Campur");
    expect(html).toContain("Karung KRG-00002 · 12 kg · BS Kiloan Campur");
    expect(html).not.toContain("Lot ");
    expect(html).not.toContain("Grade");
    expect(html).not.toContain("25.5");
  });

  test("U15 label roll biasa tidak berubah (Grade non-A, Lot, panjang titik desimal)", async () => {
    // KODE Task 7 (P-12) — grade A tidak pernah ditulis; grade non-A ditulis bila kode produk tidak membawanya
    const html = await ambilHtml({ product_name: "Katun", warehouse_id: "wh1" },
      [{ roll_no: "R-1", length: 25.5, unit: "yard", grade: "B", lot: "L1" }]);
    expect(html).toContain('<div class="row"><span class="b">25.5 yard</span> · Grade B</div>');
    expect(html).toContain('<div class="row">Lot L1</div>');
    expect(html).not.toContain("Karung");
    expect(html).toContain('<div class="row b">Katun</div>');
  });
});

describe("BSK-T9 fix 2 — fokus dokumen penurunan nilai", () => {
  const fd = (extra) => ({ focus_type: "bs_penurunan_nilai", focus_id: "bspn_1", nonce: "n1", ...extra });

  test("U16 dengan nomor roll: daftar disaring ke nomor itu (q=)", async () => {
    await mount(lihatView(IZIN_BUAT, { focusDoc: fd({ number: "R-0042" }), onClearFocus: () => {} }));
    await act(async () => { await new Promise((r) => setTimeout(r, 450)); });   // cari ditunda 350 ms (usePagedList)
    await flush(6);
    expect(paramsStok().some((p) => p.q === "R-0042")).toBe(true);
    expect(q("bs-focus-notice")).toBeNull();
    expect(q("bs-focus-catatan")).toBeNull();
  });

  test("U17 tanpa nomor: daftar utuh + catatan netral, bukan 'tidak ditemukan'", async () => {
    await mount(lihatView(IZIN_BUAT, { focusDoc: fd({}), onClearFocus: () => {} }));
    await flush(6);
    expect(paramsStok().every((p) => p.q === undefined)).toBe(true);
    expect(q("bs-focus-notice")).toBeNull();
    expect(teks(q("bs-focus-catatan"))).toContain("menampilkan seluruh Stok BS");
    expect(q("bs-row-r1")).not.toBeNull();
  });
});

describe("BSK-T9 fix 3 — Turunkan ke BS: daftar jenis gagal dimuat", () => {
  test("U18 galat muat tampil, Simpan karung nonaktif; baris tanpa jenis ditolak di layar", async () => {
    mockGet.mockImplementation((url) => {
      if (url === "/api/bs/stok") return Promise.resolve(amplop([KARUNG]));
      if (url === "/api/bs/jenis") return Promise.reject({ response: { status: 500, data: { detail: "boom" } } });
      if (url === "/api/warehouses") return Promise.resolve({ data: [{ id: "wh1", name: "Gudang A" }] });
      if (url === "/api/rfid/lookup") return Promise.resolve({ data: { roll: { id: "r2", roll_no: "R-0042", length_remaining: 100, unit: "yard", grade: "A" }, product_name: "Katun" } });
      return Promise.resolve({ data: {} });
    });
    await mount(lihatView(IZIN_BUAT));
    await klik(q("bs-turunkan"));
    expect(teks(q("bs-turun-modal-error"))).toBe("boom");
    await ketik(q("bs-turun-kode"), "R-0042");
    await klik(q("bs-turun-tambah"));
    await ketik(q("bs-turun-alasan"), "sisa potongan");
    await klik(q("bs-turun-hasil-pilih-karung"));
    await ketik(q("bs-turun-berat-0"), "12");
    expect(q("bs-turun-modal-submit").disabled).toBe(true);
    await klik(q("bs-turun-modal-submit"));
    expect(mockPost).not.toHaveBeenCalled();
    await klik(q("bs-turun-hasil-pilih-roll"));
    expect(q("bs-turun-modal-submit").disabled).toBe(false);   // hasil roll tidak butuh daftar jenis
  });

  test("U19 baris karung tanpa jenis ditolak sebelum POST (daftar jenis kosong tanpa galat)", async () => {
    mockGet.mockImplementation((url) => {
      if (url === "/api/bs/stok") return Promise.resolve(amplop([KARUNG]));
      if (url === "/api/bs/jenis") return Promise.resolve({ data: [] });
      if (url === "/api/warehouses") return Promise.resolve({ data: [] });
      if (url === "/api/rfid/lookup") return Promise.resolve({ data: { roll: { id: "r2", roll_no: "R-0042", length_remaining: 100, unit: "yard", grade: "A" }, product_name: "Katun" } });
      return Promise.resolve({ data: {} });
    });
    await mount(lihatView(IZIN_BUAT));
    await klik(q("bs-turunkan"));
    await ketik(q("bs-turun-kode"), "R-0042");
    await klik(q("bs-turun-tambah"));
    await ketik(q("bs-turun-alasan"), "sisa potongan");
    await klik(q("bs-turun-hasil-pilih-karung"));
    await ketik(q("bs-turun-berat-0"), "12");
    await klik(q("bs-turun-modal-submit"));
    expect(mockPost).not.toHaveBeenCalled();
    expect(teks(q("bs-turun-modal-error"))).toBe("Pilih jenis BS untuk setiap karung.");
  });
});

// GRG-BSK-FIX (review akhir, M11) — produk BS kiloan ("BS Kiloan Campur", harga 0) tidak ditawarkan di katalog pesanan
// reguler/POS: server menolaknya (409 BS_HANYA_PESANAN_BS), penjualannya lewat Pesanan BS.
describe("katalog pesanan reguler tanpa produk BS kiloan", () => {
  test("jualReguler: bs_kiloan disaring, produk biasa tetap", () => {
    const { jualReguler } = require("../../utils/variants");
    const katalog = [{ id: "p1", name: "Katun Jepang" }, { id: "bsk", name: "BS Kiloan Campur", bs_kiloan: true, price: 0 },
      { id: "p2", name: "Rayon", bs_kiloan: false }];
    expect(katalog.filter(jualReguler).map((p) => p.id)).toEqual(["p1", "p2"]);
    expect(jualReguler(undefined)).toBe(true);
  });
});
