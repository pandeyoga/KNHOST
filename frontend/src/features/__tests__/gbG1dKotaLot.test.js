// G1-D — "Lokasi" = kota di POS komputer & HP, tempat ambil, dan aturan "wajib satu lot" di layar pesanan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import KotaSelect, { daftarKota, useKotaJual, useTempatPesanan } from "../../components/KotaSelect";
import { savePosCtx } from "../pos/PosStartGate";
import CheckoutDrawer from "../pos/CheckoutDrawer";
import { pilihanLotLengkap, tanyaPilihanLot } from "../pos/PilihanLot";
import OrderLotApproval from "../orders/OrderLotApproval";
import ReallocateRollsModal from "../orders/ReallocateRollsModal";
import FulfillmentLineCard from "../sales_admin/FulfillmentLineCard";
import RollReconcileSheet from "../../components/RollReconcileSheet";
import { kalimatKekurangan } from "../orders/soStatusView";

jest.mock("../../services/apiClient", () => ({ __esModule: true, API: "/api",
  default: { get: jest.fn(), post: jest.fn(), put: jest.fn(() => Promise.resolve({ data: {} })) } }));
jest.mock("../../components/KNSelect", () => (props) => (
  <select data-testid={props["data-testid"]} value={props.value} disabled={props.disabled} onChange={(e) => props.onValueChange(e.target.value)}>
    <option value="">-</option>
    {(props.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
  </select>
));
jest.mock("../../components/KNDatePicker", () => (props) => (
  <input data-testid={props["data-testid"]} value={props.value || ""} onChange={(e) => props.onChange(e.target.value)} />));
jest.mock("../crm/picker/TokoPicker", () => () => null);
jest.mock("../pos/CreateCustomerModal", () => () => null);
jest.mock("../../components/StoreCreditBadge", () => () => null);
jest.mock("../pos/SalesTeamEditor", () => ({ SalesTeamEditor: () => null, salesTeamError: () => "", customerDefaultTeam: () => [],
  useSalesTeamRules: () => ({ can_set_team: false }) }));
jest.mock("../pos/CheckoutPaymentDestination", () => () => null);
jest.mock("../../hooks/useEffectivePrices", () => ({ ...jest.requireActual("../../hooks/useEffectivePrices"), useEffectivePrices: () => ({ priceMap: {}, error: "", retry: () => {} }),
  pickPrice: () => ({ price: 100, has_special: false, source: "entity" }), sourceMeta: () => ({ label: "", fg: "#000" }) }));
jest.mock("../../context/EntityScopeContext", () => ({ useEntityScope: () => ({ canWrite: true, writeBlockHint: "" }) }));
jest.mock("../../services/confirmService", () => ({ __esModule: true, askChoice: jest.fn(), askText: jest.fn(), askConfirm: jest.fn() }));

const axios = require("../../services/apiClient").default;
const tanya = require("../../services/confirmService");
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const wait = (ms) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const ubah = (el, v) => act(async () => {
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, v);
  el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
});
const klik = (id) => act(async () => { q(id).click(); });

const SITES = [
  { id: "s_srg", name: "Soreang", city_key: "bandung", city_name: "Bandung" },
  { id: "s_rcm", name: "Rancamalang", city_key: "bandung", city_name: "Bandung" },
  { id: "s_jkt", name: "Cideng", city_key: "jakarta", city_name: "Jakarta" },
];
const OPSI = [{ key: "split", label: "Bagi kiriman", help: "h1" }, { key: "approved_mix", label: "Toko sudah setuju campur lot", help: "h2" },
  { key: "wait", label: "Tunggu satu lot yang cukup", help: "h3" }];
let root;
const pasang = async (el) => {
  const host = document.createElement("div"); document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await wait(5);
};
beforeEach(() => {
  jest.clearAllMocks(); sessionStorage.clear();
  axios.get.mockImplementation((url) => Promise.resolve({ data: String(url).endsWith("/warehouse-sites") ? { sites: SITES } : {} }));
});
afterEach(() => { act(() => root?.unmount()); root = null; document.body.innerHTML = ""; });

describe("Lokasi = kota", () => {
  test("satu baris per kota; lokasi nonaktif tidak membuat kota baru", async () => {
    expect(daftarKota([...SITES, { id: "x", name: "Lama", city_key: "tegal", city_name: "Tegal", active: false }]).map((k) => [k.name, k.sites.length]))
      .toEqual([["Bandung", 2], ["Jakarta", 1]]);
    await pasang(<KotaSelect value="" onChange={() => {}} testId="kota" />);
    expect(q("kota-wrap").textContent).toMatch(/^Lokasi \*/);
    expect([...q("kota").options].map((o) => o.textContent)).toEqual(["-", "Bandung", "Jakarta"]);
  });

  test("konteks lama yang menyimpan lokasi terbaca sebagai kotanya; kota yang tidak ada lagi diabaikan", async () => {
    const Baca = ({ awal, id }) => { const k = useKotaJual(awal); return <i data-testid={id}>{`${k.city}|${k.cityName}`}</i>; };
    await pasang(<><Baca id="lama" awal={{ site_id: "s_srg" }} /><Baca id="hilang" awal={{ city: "tegal", site_id: "s_jkt" }} /></>);
    expect(q("lama").textContent).toBe("bandung|Bandung");
    expect(q("hilang").textContent).toBe("jakarta|Jakarta");
  });

  test("pesanan lama tanpa kota tetap menyebut kota lokasinya", async () => {
    const Baca = ({ o, id }) => { const t = useTempatPesanan()(o); return <i data-testid={id}>{`${t.kota}|${t.lokasi}`}</i>; };
    await pasang(<><Baca id="lama" o={{ fulfillment_site_id: "s_rcm" }} /><Baca id="baru" o={{ fulfillment_city: "bandung" }} /></>);
    expect(q("lama").textContent).toBe("Bandung|Rancamalang");
    expect(q("baru").textContent).toBe("Bandung|");
  });

  test("pilihan disimpan di server sebagai kota, sekali per perubahan", () => {
    savePosCtx({ city: "bandung", customer_id: "c1" });
    savePosCtx({ city: "bandung", customer_id: "c2" });
    expect(axios.put.mock.calls).toEqual([["/api/stock/my-site", { city: "bandung" }]]);
  });
});

describe("Checkout", () => {
  const pelanggan = { id: "c1", name: "Toko Satu Lot", entity_id: "ent_ksc", addresses: [{ id: "a1", label: "Toko", address: "Jl. Braga 1", city: "Bandung", recipient_name: "Bu Rina", phone: "08123456789" }] };
  const barang = { id: "p1", name: "Kain A", sku: "K-A", base_unit: "yard", price: 100 };
  const buka = async (props = {}, keranjang) => {
    const kirim = jest.fn();
    await pasang(<CheckoutDrawer open onClose={() => {}} cart={keranjang || [{ product: barang, quantity: 500, unit: "yard" }]} setCart={() => {}}
      selectedCustomer={pelanggan} setSelectedCustomer={() => {}} selectedAddress="a1" setSelectedAddress={() => {}}
      onSubmitOrder={kirim} city="bandung" {...props} />);
    await wait(480);
    return kirim;
  };
  beforeEach(() => axios.post.mockImplementation((url) => Promise.resolve({ data: String(url).endsWith("/preview-lots")
    ? { requires_confirmation: false, requires_lot_choice: true, lot_options: OPSI,
      lines: [{ product_id: "p1", product_name: "Kain A", requested_qty: 500, largest_lot: "L-1", largest_lot_qty: 300, lot_blocked_qty: 200 }] }
    : { lines: [] } })));

  test("tanpa hak melihat nomor lot, kalimatnya tetap utuh", async () => {
    axios.post.mockImplementation(() => Promise.resolve({ data: { requires_confirmation: false, requires_lot_choice: true, lot_options: OPSI,
      lines: [{ product_id: "p1", product_name: "Kain A", requested_qty: 500, largest_lot_qty: 300, lot_blocked_qty: 200 }] } }));
    await buka(); await klik("checkout-next");
    expect(q("checkout-lot-choice-line-p1").textContent).toBe("Kain A 500 yard: lot terbesar 300 yard");
  });

  test("toko wajib satu lot: lot terbesar disebut, pilihan wajib, lalu ikut terkirim; ambil sendiri menanyakan tempat", async () => {
    const kirim = await buka();
    expect(axios.post).toHaveBeenCalledWith("/api/sales-orders/preview-lots", expect.objectContaining({ fulfillment_city: "bandung" }));
    await klik("checkout-next");
    expect(q("checkout-lot-choice-line-p1").textContent).toBe("Kain A 500 yard: lot terbesar L-1 (300 yard)");
    expect(q("checkout-next").disabled).toBe(true);
    await klik("checkout-lot-choice-approved_mix");
    expect(q("checkout-next").disabled).toBe(true);                    // nama orang toko belum diisi
    await ubah(q("checkout-lot-choice-approved-by"), "Bu Rina");
    await klik("checkout-next");
    expect(q("checkout-review-lot").textContent).toMatch(/Toko sudah setuju campur lot \(Bu Rina\)/);
    await klik("fulfillment-ambil");
    await ubah(q("pickup-date-input"), "2030-01-02");
    expect(q("checkout-submit").disabled).toBe(true);
    expect(q("checkout-submit").textContent).toMatch(/Pilih tempat ambil/);
    expect([...q("pickup-site").options].map((o) => o.textContent)).toEqual(["-", "Soreang", "Rancamalang"]);
    await ubah(q("pickup-site"), "s_rcm");
    expect(q("checkout-submit").disabled).toBe(true);                  // stok kota itu sedang diperiksa ulang
    await wait(480);
    await klik("checkout-submit");
    expect(kirim).toHaveBeenCalledWith(expect.objectContaining({ fulfillment_site_id: "s_rcm", lot_choice: "approved_mix",
      lot_approval: { approved_by: "Bu Rina" } }));
  });

  test("kota dengan satu lokasi: tempat ambil terisi sendiri; dikirim = tidak menyebut lokasi", async () => {
    axios.post.mockImplementation(() => Promise.resolve({ data: { lines: [] } }));
    const kirim = await buka({ city: "jakarta" });
    await klik("checkout-next"); await klik("checkout-next");
    await klik("fulfillment-ambil");
    expect(q("pickup-site").value).toBe("s_jkt");
    await klik("fulfillment-kirim");
    await wait(480);
    await klik("checkout-submit");
    expect(kirim.mock.calls[0][0].fulfillment_site_id).toBe("");
    expect(kirim.mock.calls[0][0].lot_choice).toBeUndefined();
  });

  test("kota asal barang disebut; ambil sendiri menghitung stok kota itu saja dan sisanya bisa menunggu", async () => {
    const dikirim = "Diambil dari Jakarta karena belum cukup di Bandung.";
    const ambil = "Ambil sendiri hanya dari Bandung: ada 40 yard. Di kota lain: Jakarta 460 yard.";
    axios.post.mockImplementation((url, isi) => Promise.resolve({ data: !String(url).endsWith("/preview-lots") ? { lines: [] }
      : { lines: [isi.fulfillment_method === "ambil"
        ? { product_id: "p1", product_name: "Kain A", backorder_qty: 460, stock_elsewhere: [{ city: "Jakarta", qty: 460 }], city_note: ambil }
        : { product_id: "p1", product_name: "Kain A", backorder_qty: 0, stock_elsewhere: [], city_note: dikirim }] } }));
    const kirim = await buka();
    await klik("checkout-next");
    expect(q("checkout-city-note-p1").textContent).toBe(`Kain A: ${dikirim}`);
    expect(q("backorder-option-card")).toBeNull();
    await klik("checkout-next");
    expect(q("checkout-city-note-p1").textContent).toBe(`Kain A: ${dikirim}`);
    await klik("fulfillment-ambil");
    await ubah(q("pickup-site"), "s_rcm");
    await ubah(q("pickup-date-input"), "2030-01-02");
    await wait(480);
    expect(axios.post).toHaveBeenLastCalledWith("/api/sales-orders/preview-lots",
      expect.objectContaining({ fulfillment_method: "ambil", fulfillment_site_id: "s_rcm" }));
    expect(q("checkout-city-note-p1").textContent).toBe(`Kain A: ${ambil}`);
    expect(q("backorder-option-card").textContent).toMatch(/460 yard belum ada di Bandung/);
    await klik("checkout-submit");
    expect(kirim).toHaveBeenCalledWith(expect.objectContaining({ fulfillment_method: "ambil", allow_backorder: true }));
  });

  test("pilihan lot yang baru muncul sesudah memilih ambil sendiri bisa diisi di langkah terakhir", async () => {
    axios.post.mockImplementation((url, isi) => Promise.resolve({ data: isi.fulfillment_method === "ambil"
      ? { requires_lot_choice: true, lot_options: OPSI, lines: [{ product_id: "p1", product_name: "Kain A", requested_qty: 500, largest_lot_qty: 300, lot_blocked_qty: 200 }] }
      : { lines: [] } }));
    const kirim = await buka({ city: "jakarta" });
    await klik("checkout-next"); await klik("checkout-next");
    await klik("fulfillment-ambil"); await ubah(q("pickup-date-input"), "2030-01-02");
    await wait(480);
    expect(q("checkout-submit").disabled).toBe(true);
    await klik("checkout-lot-choice-split");
    await klik("checkout-submit");
    expect(kirim).toHaveBeenCalledWith(expect.objectContaining({ lot_choice: "split" }));
  });

  test("yang tidak boleh mencatat persetujuan toko membaca kalimatnya, bukan pilihannya", async () => {
    axios.post.mockImplementation(() => Promise.resolve({ data: { requires_lot_choice: true, lot_options: [OPSI[0], OPSI[2]],
      lot_note: "Toko setuju campur lot? Minta sales mencatat persetujuan toko.",
      lines: [{ product_id: "p1", product_name: "Kain A", requested_qty: 500, largest_lot_qty: 300, lot_blocked_qty: 200 }] } }));
    await buka(); await klik("checkout-next");
    expect(q("checkout-lot-choice-approved_mix")).toBeNull();
    expect(q("checkout-lot-choice-note").textContent).toMatch(/Minta sales mencatat persetujuan toko/);
  });

  test("baris beli per roll tidak ikut pratinjau lot", async () => {
    await buka({}, [{ product: barang, quantity: 50, unit: "yard", purchase_mode: "roll", rolls_snapshot: [] }]);
    expect(axios.post.mock.calls.some(([u]) => u.endsWith("/preview-lots"))).toBe(false);
  });
});

describe("Pilihan lot dari penolakan server", () => {
  test("setuju campur menanyakan nama orang toko; batal di tengah = tidak dikirim ulang", async () => {
    tanya.askChoice.mockResolvedValueOnce("approved_mix"); tanya.askText.mockResolvedValueOnce("Pak Dodi");
    expect(await tanyaPilihanLot({ message: "Pesan server", options: OPSI })).toEqual({ lot_choice: "approved_mix", lot_approval: { approved_by: "Pak Dodi" } });
    expect(tanya.askChoice.mock.calls[0][0]).toMatchObject({ message: "Pesan server", choices: [{ key: "split" }, { key: "approved_mix" }, { key: "wait" }] });
    tanya.askChoice.mockResolvedValueOnce("split");
    expect(await tanyaPilihanLot({ options: OPSI })).toEqual({ lot_choice: "split", lot_approval: null });
    tanya.askChoice.mockResolvedValueOnce("approved_mix"); tanya.askText.mockResolvedValueOnce(null);
    expect(await tanyaPilihanLot({ options: OPSI })).toBeNull();
    expect(pilihanLotLengkap({ key: "approved_mix", approved_by: "12 " })).toBe(false);
  });
});

describe("Persetujuan toko di pesanan", () => {
  const pesanan = { id: "so1", status: "reserved", items: [{ product_id: "p1", product_name: "Kain A", base_unit: "yard" }],
    backorders: [{ id: "b1", product_id: "p1", product_name: "Kain A", backorder_qty: 200, lot_hold: { qty: 200, lots: [{ lot: "L-2", qty: 200 }] } }],
    lot_approvals: [{ id: "l1", product_id: "p1", lots: ["L-9"], approved_by: "Bu Rina", by: "Sales Satu", at: "2026-12-24T01:00:00+00:00" }] };
  const boleh = { permissions: { order: ["update"] } };

  test("tombol mencatat nama orang toko dan menyebut hasilnya; riwayat menyebut siapa & kapan", async () => {
    tanya.askText.mockResolvedValueOnce("Pak Dodi");
    axios.post.mockResolvedValueOnce({ data: { filled_qty: 200, busy: false } });
    const selesai = jest.fn();
    await pasang(<OrderLotApproval order={pesanan} user={boleh} onChanged={selesai} />);
    expect(q("order-lot-wait-p1").textContent).toMatch(/200 yard ada di lot lain \(L-2\), menunggu persetujuan toko/);
    expect(q("order-lot-history-l1").textContent).toMatch(/Bu Rina \(toko\) setuju lot berbeda untuk Kain A: L-9\. Dicatat Sales Satu/);
    await klik("order-lot-approve-p1");
    expect(axios.post).toHaveBeenCalledWith("/api/sales-orders/so1/lot-approval", { product_id: "p1", approved_by: "Pak Dodi" });
    expect(q("order-lot-message").textContent).toMatch(/200 yard dicadangkan dari lot lain/);
    expect(selesai).toHaveBeenCalled();
  });

  test("tanpa izin ubah pesanan tidak ada tombol; pesanan tanpa urusan lot tidak menampilkan panel", async () => {
    await pasang(<><OrderLotApproval order={pesanan} user={{ permissions: { order: ["view"] } }} />
      <OrderLotApproval order={{ ...pesanan, id: "so2", backorders: [{ product_id: "p1", backorder_qty: 5 }], lot_approvals: [] }} user={boleh} testPrefix="biasa" /></>);
    expect(q("order-lot-wait-p1").textContent).toMatch(/Minta sales mencatat persetujuan toko\./);
    expect(q("order-lot-approve-p1")).toBeNull();
    expect(q("biasa-panel")).toBeNull();
  });

  test("Ganti Roll: penolakan lot berbeda → catat persetujuan untuk lot itu, lalu disimpan ulang", async () => {
    axios.get.mockImplementation(() => Promise.resolve({ data: { lot_rule: { mode: "strict_single", lots: ["L-1"] },
      items: [{ id: "r2", roll_no: "R2", lot: "L-2", eligible: true, status: "available", length_remaining: 50, other_lot: true }] } }));
    axios.post.mockRejectedValueOnce({ response: { status: 409, data: { detail: { code: "LOT_NEEDS_APPROVAL", message: "Kain A: roll beda lot.", lots: ["L-2"],
      options: [OPSI[1]] } } } })
      .mockResolvedValueOnce({ data: {} }).mockResolvedValueOnce({ data: {} });
    tanya.askText.mockResolvedValueOnce("Bu Rina");
    const selesai = jest.fn();
    await pasang(<ReallocateRollsModal order={pesanan} item={{ product_id: "p1", product_name: "Kain A", base_quantity: 50, base_unit: "yard" }} onClose={() => {}} onDone={selesai} />);
    expect(q("so-realloc-other-lot-r2").textContent).toMatch(/perlu persetujuan toko/);
    await klik("so-realloc-roll-r2");
    await klik("so-realloc-submit");
    expect(q("so-realloc-error").textContent).toMatch(/Kain A: roll beda lot\./);
    await klik("so-realloc-lot-approve");
    await wait(5);
    expect(axios.post.mock.calls[1]).toEqual(["/api/sales-orders/so1/lot-approval", { product_id: "p1", approved_by: "Bu Rina", lots: ["L-2"] }]);
    expect(axios.post.mock.calls[2][0]).toBe("/api/sales-orders/so1/items/p1/reallocate");
    expect(selesai).toHaveBeenCalled();
  });

  test("Ganti Roll: yang tidak boleh mencatat tidak ditawari tombolnya", async () => {
    axios.get.mockImplementation(() => Promise.resolve({ data: { items: [{ id: "r2", roll_no: "R2", lot: "L-2", eligible: true, status: "available", length_remaining: 50 }] } }));
    axios.post.mockRejectedValueOnce({ response: { status: 409, data: { detail: { code: "LOT_NEEDS_APPROVAL", options: [], lots: ["L-2"],
      message: "Kain A: pilih roll dari satu lot, atau minta sales mencatat persetujuan toko dulu." } } } });
    await pasang(<ReallocateRollsModal order={pesanan} item={{ product_id: "p1", product_name: "Kain A", base_quantity: 50, base_unit: "yard" }} onClose={() => {}} onDone={() => {}} />);
    await klik("so-realloc-roll-r2"); await klik("so-realloc-submit");
    expect(q("so-realloc-error").textContent).toMatch(/minta sales mencatat persetujuan toko/);
    expect(q("so-realloc-lot-approve")).toBeNull();
  });

  test("Layar pemenuhan tidak menawarkan stok dari lot lain sebelum toko setuju", async () => {
    const ubahBaris = jest.fn();
    await pasang(<FulfillmentLineCard line={{ product_id: "p1", product_name: "Kain A", unit: "yard", backorder_qty: 200, planned_qty: 0, own_available: 200,
      own_lot: { usable_qty: 40, blocked_qty: 160 }, own_by_warehouse: [], own_rolls: [], other_entities: [], incoming_total: 0 }} onChange={ubahBaris} />);
    expect(q("fulfill-lot-note-p1").textContent).toMatch(/160 yard ada di lot lain.*sesudah persetujuan toko dicatat di detail pesanan/);
    await klik("fulfill-stock-p1-max");
    expect(ubahBaris).toHaveBeenCalledWith(expect.objectContaining({ stock: 40 }));
  });

  test("Layar pemenuhan menyebut kota asal, dan siapa yang mencatat persetujuan bila bukan dia", async () => {
    await pasang(<FulfillmentLineCard line={{ product_id: "p1", product_name: "Kain A", unit: "yard", backorder_qty: 200, planned_qty: 0, own_available: 40,
      own_lot: { usable_qty: 40, blocked_qty: 160, can_record: false }, city_note: "Ambil sendiri hanya dari Bandung.", own_by_warehouse: [], own_rolls: [],
      other_entities: [], incoming_total: 0 }} onChange={() => {}} />);
    expect(q("fulfill-lot-note-p1").textContent).toMatch(/Minta sales mencatat persetujuan toko\./);
    expect(q("fulfill-city-note-p1").textContent).toBe("Ambil sendiri hanya dari Bandung.");
  });
});

test("Genapkan roll: saran meminta aturan toko & kota; lot kurang = jumlah tetap, pilihan lot saat checkout", async () => {
  const pakai = jest.fn();
  axios.post.mockResolvedValue({ data: [{ product_id: "p1", target_qty: 150, options: {
    round_down: { roll_lines: [{ roll_id: "r1", take_qty: 100 }], snapshot: [], total_qty: 100, delta: -50, roll_count: 1 },
    take_all: { roll_lines: [], snapshot: [], total_qty: 150, delta: 0, roll_count: 0, backorder_qty: 0, lot_short: { largest_lot_qty: 100 } } } }] });
  await pasang(<RollReconcileSheet open productId="p1" entityId="ent_ksc" targetQty={150} baseUnit="yard" customerId="c1" city="bandung"
    onConfirm={pakai} onClose={() => {}} />);
  expect(axios.post.mock.calls[0][1]).toMatchObject({ customer_id: "c1", fulfillment_city: "bandung", entity_id: "ent_ksc" });
  const penuh = q("reconcile-option-take_all").textContent;
  expect(penuh).toMatch(/Tetap 150 yard/);
  expect(penuh).toMatch(/lot terbesar 100 yard/i);
  expect(penuh).not.toMatch(/backorder/i);
  await klik("reconcile-option-take_all"); await klik("reconcile-confirm");
  expect(pakai).toHaveBeenCalledWith([], 150, [], "take_all");
});

test("rincian pesanan: sisa di lot lain disebut menunggu persetujuan toko, bukan menunggu barang masuk", () => {
  const so = (...baris) => ({ id: "so1", backorders: baris.map((lot_hold) => ({ backorder_qty: 50, lot_hold })) });
  const tahan = { qty: 50, lots: ["B"] };
  expect(kalimatKekurangan(so(tahan))).toBe("Sisanya ada di lot lain, menunggu persetujuan toko.");
  expect(kalimatKekurangan(so(null))).toBe("Sebagian item menunggu barang masuk, dan dicadangkan otomatis saat barangnya diterima.");
  expect(kalimatKekurangan(so(null, tahan))).toMatch(/menunggu barang masuk.*lot lain.*persetujuan toko/);
});
