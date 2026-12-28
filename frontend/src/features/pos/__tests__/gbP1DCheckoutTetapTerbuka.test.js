// P1-D (X2-A S-1, S-2) — checkout tertutup hanya bila pesanan jadi; galatnya tampil di dalam jendela; tombol mati selama
// menyimpan; jumlah barang per roll tidak bisa diketik.
import React, { act, useState } from "react";
import { createRoot } from "react-dom/client";
import CheckoutDrawer from "../CheckoutDrawer";
import MobileCart from "../../sales/mobile/MobileCart";

jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api", default: { get: jest.fn(), post: jest.fn(), put: jest.fn() } }));
jest.mock("../../../components/KNDatePicker", () => ({ __esModule: true, formatDateId: (x) => x,
  default: (props) => <input data-testid={props["data-testid"]} value={props.value || ""} onChange={(e) => props.onChange(e.target.value)} /> }));
jest.mock("../../crm/picker/TokoPicker", () => () => null);
jest.mock("../CreateCustomerModal", () => () => null);
jest.mock("../PosFBT", () => ({ PosFBT: () => null }));
jest.mock("../../../components/StoreCreditBadge", () => () => null);
jest.mock("../../sales/mobile/MobileCustomerBar", () => ({ __esModule: true, default: () => null, useCreditStatus: () => null }));
jest.mock("../SalesTeamEditor", () => ({ SalesTeamEditor: () => null, salesTeamError: () => "", customerDefaultTeam: () => [], useSalesTeamRules: () => ({ can_set_team: false }) }));
jest.mock("../CheckoutPaymentDestination", () => () => null);
jest.mock("../../../hooks/useEffectivePrices", () => ({ ...jest.requireActual("../../../hooks/useEffectivePrices"), useEffectivePrices: () => ({ priceMap: {}, error: "", retry: () => {} }),
  pickPrice: () => ({ price: 100, has_special: false, source: "entity" }), sourceMeta: () => ({ label: "", fg: "#000" }) }));
jest.mock("../../../context/EntityScopeContext", () => ({ useEntityScope: () => ({ canWrite: true, writeBlockHint: "" }) }));
jest.mock("../../../services/confirmService", () => ({ __esModule: true, askChoice: jest.fn(), askText: jest.fn(), askConfirm: jest.fn() }));

const axios = require("../../../services/apiClient").default;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const wait = (ms) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const klik = (id) => act(async () => { q(id).click(); });
let root;
const pasang = async (el) => {
  const host = document.createElement("div"); document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
  await wait(5);
};
const TOKO = { id: "c1", name: "Toko Maju", entity_id: "ent_ksc", addresses: [
  { id: "a1", label: "Toko", address: "Jl. Braga 1", city: "Bandung", recipient_name: "Bu Rina", phone: "08123456789" }] };
const POTONG = { product: { id: "p1", name: "Rayon Twill Premium Motif Bunga Besar", sku: "RTP-1", base_unit: "yard", price: 100 }, quantity: 50, unit: "yard" };
const PER_ROLL = { product: { id: "p2", name: "Sifon Halus", sku: "SF-1", base_unit: "yard", price: 100, sampleable: true }, quantity: 500, unit: "yard",
  purchase_mode: "roll", roll_lines: [{ roll_id: "r1", quantity: 233.37 }, { roll_id: "r2", quantity: 266.63 }], rolls_snapshot: [] };
beforeEach(() => {
  jest.clearAllMocks(); sessionStorage.clear();
  axios.post.mockImplementation(() => Promise.resolve({ data: { lines: [] } }));
  axios.get.mockImplementation(() => Promise.resolve({ data: {} }));
});
afterEach(() => { act(() => root?.unmount()); root = null; document.body.innerHTML = ""; });

function Layar({ kirim, isi = [POTONG] }) {
  const [buka, setBuka] = useState(true);
  const [cart, setCart] = useState(isi);
  return (<>
    <span data-testid="layar">{buka ? "terbuka" : "tertutup"}</span><span data-testid="keranjang">{JSON.stringify(cart.map((c) => [c.product.id, c.quantity]))}</span>
    <CheckoutDrawer open={buka} onClose={() => setBuka(false)} cart={cart} setCart={setCart} selectedCustomer={TOKO} setSelectedCustomer={() => {}}
      selectedAddress="a1" setSelectedAddress={() => {}} onSubmitOrder={kirim} />
  </>);
}
async function sampaiPeriksa() { await wait(500); await klik("checkout-next"); await klik("checkout-next"); }

test("server menolak: jendela tetap terbuka di langkah 3, alasannya tampil di dalam jendela", async () => {
  await pasang(<Layar kirim={jest.fn(() => Promise.resolve({ ok: false, error: "Stok Rayon tinggal 20 yard." }))} />);
  await sampaiPeriksa();
  await klik("checkout-submit");
  expect(q("layar").textContent).toBe("terbuka");
  expect(q("checkout-drawer").textContent).toContain("Langkah 3 dari 3");
  expect(q("checkout-drawer-error").textContent).toBe("Stok Rayon tinggal 20 yard.");
  expect(q("checkout-submit").disabled).toBe(false);
});

test("sambungan putus tanpa jawaban: jendela tetap terbuka", async () => {
  await pasang(<Layar kirim={jest.fn(() => Promise.reject(new Error("putus")))} />);
  await sampaiPeriksa();
  await klik("checkout-submit");
  expect(q("layar").textContent).toBe("terbuka");
  expect(q("checkout-drawer-error").textContent).not.toBe("");
});

test("selama menyimpan tombolnya mati dan ketukan kedua tidak mengirim lagi; berhasil baru tertutup", async () => {
  let selesai; const kirim = jest.fn(() => new Promise((r) => { selesai = r; }));
  await pasang(<Layar kirim={kirim} />);
  await sampaiPeriksa();
  await act(async () => { q("checkout-submit").click(); q("checkout-submit").click(); });
  expect(kirim).toHaveBeenCalledTimes(1);
  expect(q("checkout-submit").disabled).toBe(true);
  expect(q("checkout-back").disabled).toBe(true);
  expect(q("layar").textContent).toBe("terbuka");
  await act(async () => { selesai({ ok: true }); });
  expect(q("layar").textContent).toBe("tertutup");
});

test("HP: keranjang memakai checkout yang sama, ditolak = checkout tetap terbuka dan keranjang tidak ditinggalkan", async () => {
  const onDone = jest.fn();
  await pasang(<MobileCart cart={[POTONG]} setCart={() => {}} data={{}} selectedCustomer={TOKO} setSelectedCustomer={() => {}} selectedAddress="a1"
    setSelectedAddress={() => {}} onSubmitOrder={() => Promise.resolve({ ok: false, error: "Kredit tertahan." })} onDone={onDone} entityId="ent_ksc" />);
  await klik("mobile-checkout-btn");
  await sampaiPeriksa();
  await klik("checkout-submit");
  expect(q("checkout-drawer-error").textContent).toBe("Kredit tertahan.");
  expect(onDone).not.toHaveBeenCalled();
});

test("jumlah barang per roll terkunci di checkout, barang potong tetap bisa diubah", async () => {
  await pasang(<Layar kirim={jest.fn()} isi={[POTONG, PER_ROLL]} />);
  await wait(500); await klik("checkout-next");
  expect(q("cart-item-qty-input-p1")).not.toBeNull();
  expect(q("cart-item-qty-input-p2")).toBeNull();
  expect(q("cart-item-roll-p2").textContent).toContain("500 yard");
  expect(q("cart-item-roll-p2").textContent).toContain("2 roll");
});
