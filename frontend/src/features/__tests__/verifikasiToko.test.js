// PLB-T10 — verifikasi toko di layar (spec §6.7) + petunjuk kembar lintas PT (§6.4):
// * pengaturan `pelanggan.wajib_foto_lokasi` menyala → simpan form toko baru nonaktif sampai foto + lokasi ada;
// * izin lokasi ditolak → pesan izin lokasi; foto + lokasi terbaca → "Lokasi: akurasi ±{n} m";
// * dialog keputusan: Tolak butuh catatan ≥ 5 huruf, tautan peta memuat `q=-6.9,107.6`, 409 basi → muat ulang;
// * dialog kembar: petunjuk lintas PT hanya untuk baris PT lain.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import VerificationCapture from "../crm/verification/VerificationCapture";
import VerificationBadge from "../crm/verification/VerificationBadge";
import VerificationDecisionDialog from "../crm/verification/VerificationDecisionDialog";
import CustomerFormModal from "../crm/CustomerFormModal";
import CustomerDuplicateDialog from "../crm/CustomerDuplicateDialog";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), put: jest.fn(), defaults: { headers: { common: {} } } },
  API: "/api",
}));
jest.mock("../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onValueChange?.(e.target.value)}>
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../../components/LocationFields", () => ({
  __esModule: true, default: () => <div data-testid="stub-location" />, locationIncomplete: () => "",
}));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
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
async function ketik(el, nilai) {
  const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement : HTMLInputElement;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto.prototype, "value").set.call(el, nilai);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
}
async function pilihFoto(el) {
  const file = new File([new Uint8Array([255, 216, 255])], "depan.jpg", { type: "image/jpeg" });
  await act(async () => {
    Object.defineProperty(el, "files", { value: [file], configurable: true });
    el.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await flush();
}
const gps = (impl) => { Object.defineProperty(global.navigator, "geolocation", { value: { getCurrentPosition: impl }, configurable: true }); };

beforeEach(() => {
  global.URL.createObjectURL = jest.fn(() => "blob:foto");
  global.URL.revokeObjectURL = jest.fn();
});
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = []; document.body.innerHTML = "";
  mockGet.mockReset(); mockPost.mockReset();
});

const SETELAN = { data: { pelanggan: { wajib_foto_lokasi: true } } };
const sesudahGet = (url) => (String(url).endsWith("/settings/effective") ? Promise.resolve(SETELAN) : Promise.resolve({ data: {} }));

describe("PLB-T10 — foto + lokasi di form toko baru", () => {
  const form = () => (
    <CustomerFormModal open editTarget={null} currentUser={{ id: "s1", name: "Sari", role: "sales", permissions: {} }}
      salesUsers={[]} selectedEntity="ent_ksc" onClose={() => {}} onSaved={() => {}} />
  );

  test("pengaturan menyala → simpan nonaktif tanpa lokasi, hilang setelah foto + lokasi", async () => {
    mockGet.mockImplementation(sesudahGet);
    gps((ok) => ok({ coords: { latitude: -6.9, longitude: 107.6, accuracy: 12.4 } }));
    await mount(form());
    expect(q("customer-form-submit").disabled).toBe(true);
    expect(teks(q("customer-form-modal"))).toContain("Wajib: foto depan toko dan lokasi.");
    await pilihFoto(document.body.querySelector('input[type="file"]'));
    expect(q("customer-form-submit").disabled).toBe(false);
    expect(teks(q("customer-form-modal"))).not.toContain("Wajib: foto depan toko dan lokasi.");
  });

  test("pengaturan mati → simpan tidak ditahan", async () => {
    mockGet.mockImplementation(() => Promise.resolve({ data: { pelanggan: { wajib_foto_lokasi: false } } }));
    await mount(form());
    expect(q("customer-form-submit").disabled).toBe(false);
  });
});

describe("PLB-T10 — VerificationCapture", () => {
  test("izin lokasi ditolak → pesan izin lokasi", async () => {
    gps((ok, gagal) => gagal({ code: 1, message: "User denied" }));
    const onChange = jest.fn();
    await mount(<VerificationCapture value={null} onChange={onChange} />);
    const input = document.body.querySelector('input[type="file"]');
    expect(input.getAttribute("capture")).toBe("environment");
    expect(input.getAttribute("accept")).toBe("image/*");
    await pilihFoto(input);
    expect(teks(q("verification-capture"))).toContain("Lokasi tidak bisa dibaca. Izinkan lokasi untuk browser di pengaturan HP, lalu coba lagi.");
  });

  test("posisi tak tersedia (2) dan waktu habis (3) punya pesan sendiri", async () => {
    gps((ok, gagal) => gagal({ code: 3 }));
    await mount(<VerificationCapture value={null} onChange={() => {}} />);
    await pilihFoto(document.body.querySelector('input[type="file"]'));
    expect(teks(q("verification-capture"))).toContain("Lokasi terlalu lama didapat. Coba lagi di tempat terbuka.");
    gps((ok, gagal) => gagal({ code: 2 }));
    await pilihFoto(document.body.querySelector('input[type="file"]'));
    expect(teks(q("verification-capture"))).toContain("Lokasi HP belum tersedia. Nyalakan GPS lalu coba lagi.");
  });

  test("lokasi terbaca → akurasi tampil, nilai dikirim ke pemanggil dengan opsi GPS akurat", async () => {
    let opsi = null;
    gps((ok, gagal, o) => { opsi = o; ok({ coords: { latitude: -6.9, longitude: 107.6, accuracy: 12.4 } }); });
    function Bungkus() {
      const [v, setV] = React.useState(null);
      return <VerificationCapture value={v} onChange={setV} />;
    }
    await mount(<Bungkus />);
    await pilihFoto(document.body.querySelector('input[type="file"]'));
    expect(opsi).toEqual({ enableHighAccuracy: true, timeout: 10000 });
    expect(teks(q("verification-capture"))).toContain("Lokasi: akurasi ±12 m");
    expect(q("verification-capture").querySelector("img").getAttribute("src")).toBe("blob:foto");
  });
});

describe("PLB-T10 — VerificationDecisionDialog", () => {
  const META = { status: "menunggu", lat: -6.9, lng: 107.6, accuracy_m: 12.4, captured_by_name: "Sari",
    captured_at: "2026-12-13T08:00:00+07:00", has_photo: true };
  const muat = () => mockGet.mockImplementation((url) => (String(url).endsWith("/photo")
    ? Promise.resolve({ data: new Blob(["x"], { type: "image/jpeg" }) }) : Promise.resolve({ data: META })));
  const dialog = (props = {}) => (
    <VerificationDecisionDialog customerId="c1" customerName="Toko Maju" onClose={() => {}} onDone={() => {}} {...props} />
  );

  test("Tolak butuh catatan ≥ 5 huruf; tautan peta memuat koordinat; foto lewat blob", async () => {
    muat();
    await mount(dialog());
    expect(teks(q("verification-decision"))).toContain("Diambil Sari");
    expect(q("verification-map").getAttribute("href")).toBe("https://www.google.com/maps?q=-6.9,107.6");
    expect(teks(q("verification-decision"))).toContain("±12 m");
    expect(mockGet).toHaveBeenCalledWith("/api/customers/c1/verification/photo", { responseType: "blob" });
    expect(q("verification-decision").querySelector("img").getAttribute("src")).toBe("blob:foto");
    await ketik(q("verification-note"), "abc");
    expect(q("verification-reject").disabled).toBe(true);
    await ketik(q("verification-note"), "foto buram");
    expect(q("verification-reject").disabled).toBe(false);
  });

  test("pengambil foto = pengguna → peringatan tampil, tombol tetap aktif; galat dua orang terbaca jelas", async () => {
    mockGet.mockImplementation((url) => (String(url).endsWith("/photo")
      ? Promise.resolve({ data: new Blob(["x"]) }) : Promise.resolve({ data: { ...META, pengambil_adalah_anda: true } })));
    await mount(dialog());
    expect(teks(q("verification-self"))).toBe("Foto ini Anda kirim sendiri. Verifikasi perlu diputus orang lain.");
    expect(q("verification-approve").disabled).toBe(false);
    mockPost.mockRejectedValueOnce({ response: { status: 403, data: { detail: { code: "KONTROL_DUA_ORANG", message: "Pengirim foto tidak boleh memutus sendiri." } } } });
    await act(async () => { q("verification-approve").dispatchEvent(new MouseEvent("click", { bubbles: true })); });
    await flush();
    expect(teks(q("verification-decision"))).toContain("Pengirim foto tidak boleh memutus sendiri.");
    expect(teks(q("verification-decision"))).not.toContain("[object Object]");
    mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: "Putusan harus orang lain." } } });
    await act(async () => { q("verification-approve").dispatchEvent(new MouseEvent("click", { bubbles: true })); });
    await flush();
    expect(teks(q("verification-decision"))).toContain("Putusan harus orang lain.");
  });

  test("peringatan tidak tampil bila pengambil orang lain", async () => {
    muat();
    await mount(dialog());
    expect(q("verification-self")).toBeNull();
  });

  test("blob tidak dibuat bila dialog sudah ditutup sebelum unduhan selesai", async () => {
    let lepas;
    mockGet.mockImplementation((url) => (String(url).endsWith("/photo")
      ? new Promise((r) => { lepas = () => r({ data: new Blob(["x"]) }); }) : Promise.resolve({ data: META })));
    await mount(dialog());
    await act(async () => { roots.pop().unmount(); });
    await act(async () => { lepas(); });
    await flush();
    expect(global.URL.createObjectURL).not.toHaveBeenCalled();
  });

  test("Terverifikasi mengirim keputusan; 409 basi memanggil onStale", async () => {
    muat();
    const onDone = jest.fn(); const onStale = jest.fn();
    mockPost.mockResolvedValueOnce({ data: {} });
    await mount(dialog({ onDone, onStale }));
    await act(async () => { q("verification-approve").dispatchEvent(new MouseEvent("click", { bubbles: true })); });
    await flush();
    expect(mockPost).toHaveBeenCalledWith("/api/customers/c1/verification/decide", { hasil: "terverifikasi", note: "" });
    expect(onDone).toHaveBeenCalled();
    mockPost.mockRejectedValueOnce({ response: { status: 409, data: { detail: { code: "VERIFIKASI_TIDAK_MENUNGGU", message: "Verifikasi toko ini tidak sedang menunggu keputusan." } } } });
    await act(async () => { q("verification-approve").dispatchEvent(new MouseEvent("click", { bubbles: true })); });
    await flush();
    expect(onStale).toHaveBeenCalled();
    expect(teks(q("verification-decision"))).toContain("tidak sedang menunggu keputusan");
  });
});

describe("PLB-T10 — lencana", () => {
  test("hijau / kuning / merah; belum = tanpa lencana", async () => {
    await mount(<div>
      <VerificationBadge status="terverifikasi" testId="b1" /><VerificationBadge status="menunggu" testId="b2" />
      <VerificationBadge status="ditolak" testId="b3" /><VerificationBadge status="belum" testId="b4" />
    </div>);
    expect(teks(q("b1"))).toBe("Terverifikasi");
    expect(teks(q("b2"))).toBe("Menunggu verifikasi");
    expect(teks(q("b3"))).toBe("Ditolak");
    expect(q("b4")).toBeNull();
  });
});

describe("PLB-T10 — petunjuk kembar lintas PT", () => {
  test("hanya baris PT lain yang mendapat petunjuk", async () => {
    const kembar = [
      { id: "k1", name: "Toko Michi", city: "Bandung", entity_id: "ent_kanda", entity_name: "Kanda", assigned_sales_name: "Budi", sebab: ["hp"] },
      { id: "k2", name: "Toko Michi 2", city: "Bandung", entity_id: "ent_ksc", entity_name: "KSC", assigned_sales_name: "Sari", sebab: ["hp"] },
    ];
    await mount(<CustomerDuplicateDialog open message="Mungkin kembar" kembar={kembar} entityId="ent_ksc" onCancel={() => {}} onConfirm={() => {}} />);
    expect(teks(q("customer-duplicate-xpt-k1"))).toBe(
      "Toko ini sudah ada di Kanda. Bila toko yang sama, minta Admin Sales memindahkan PT-nya — jangan buat catatan baru.");
    expect(q("customer-duplicate-xpt-k2")).toBeNull();
  });
});
