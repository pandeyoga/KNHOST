/** Temuan contoh pemilik di layar: tagihan pesanan tanpa rencana, alat gerbang yang belum dipasang, dan gudang dari tombol Saring di HP. */
import { act } from "react";
import { createRoot } from "react-dom/client";
import { setAccessContext } from "../../config/roles";
import { EntityScopeProvider } from "../../context/EntityScopeContext";
import SoPaymentPanel from "../finance/payments/SoPaymentPanel";
import { LipatSaringan } from "../mobile/gudang/Masuk";
import GateLiveVerdict, { useGateStatus } from "../rfid/GateLiveVerdict";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const mockGet = jest.fn();
jest.mock("axios", () => ({ __esModule: true, default: { get: (...a) => mockGet(...a), post: jest.fn(), interceptors: { request: { use: () => {} }, response: { use: () => {} } }, defaults: { headers: { common: {} } } } }));
jest.mock("../../hooks/useLiveList", () => ({ ...jest.requireActual("../../hooks/useLiveList"), useLive: () => {} }));
jest.mock("../../components/KNSelect", () => ({ value, onValueChange, options = [], "data-testid": tid }) => (
  <select data-testid={tid} value={value ?? ""} onChange={(e) => onValueChange(e.target.value)}>{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>));
let root;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const pasang = async (el) => { root = createRoot(document.body.appendChild(document.createElement("div"))); await act(async () => root.render(el)); await act(async () => { await new Promise((r) => setTimeout(r, 10)); }); };
const jawab = (peta) => mockGet.mockReset().mockImplementation((url) => Promise.resolve({ data: Object.entries(peta).find(([k]) => url.includes(k))?.[1] ?? {}, headers: {} }));
beforeEach(() => setAccessContext({ role: "admin" }));
afterEach(async () => { await act(async () => root.unmount()); document.body.innerHTML = ""; setAccessContext(null); });

const SO = { id: "so1", entity_id: "ent_ksc", customer_id: "c1", status: "done", grand_total: 900000, payment_status: "unpaid" };
test("rincian pesanan: tagihan dari termin tampil walau rencananya belum disusun", async () => {
  jawab({ "/by-doc/": { plan: null, penalties: [], tagihan: [{ line_id: "l1", label: "Surat jalan SJ-1", amount: 900000, paid_amount: 0, outstanding: 900000, due_date: "2027-01-28" }] } });
  await pasang(<SoPaymentPanel order={SO} currentUser={{ permissions: {} }} />);
  expect(q("sop-empty")).toBeNull();
  expect(q("sop-tagihan").textContent).toContain("Surat jalan SJ-1");
  expect(q("sop-tagihan").textContent).toContain("900.000");
});
test("rincian pesanan: nominal yang tidak tampil bagi akunnya ditulis tertutup, bukan lunas, dan rencananya tidak dibuka untuk diubah", async () => {
  const S = "••••";
  jawab({ "/by-doc/": { plan: null, penalties: [], tagihan: [{ line_id: "l1", label: "Surat jalan SJ-1", amount: S, paid_amount: S, outstanding: S, due_date: "2027-01-28" }] } });
  await pasang(<SoPaymentPanel order={SO} currentUser={{ permissions: {} }} />);
  expect(q("sop-tagihan").textContent).toContain("Surat jalan SJ-1");
  expect(q("sop-tagihan").textContent.match(/Rp ••••/g)).toHaveLength(3);
  expect(q("sop-tagihan").textContent).not.toContain("Lunas");
  await act(async () => root.unmount()); document.body.innerHTML = "";
  jawab({ "/by-doc/": { plan: { id: "p1", number: "RPB-1", mode_label: "Cicilan", total_amount: S, paid_total: S, lines: [] }, penalties: [], tagihan: [], next_due: { due_date: "2027-01-28", amount: S, paid_amount: S } } });
  await pasang(<SoPaymentPanel order={SO} currentUser={{ permissions: { payment_plan: ["update", "create"] } }} />);
  expect(q("sop-next-due").textContent).toContain("Rp ••••");
  expect(q("sop-edit")).toBeNull();
});
test("rincian pesanan: belum ada tagihan disebut apa adanya", async () => {
  jawab({ "/by-doc/": { plan: null, penalties: [], tagihan: [] } });
  await pasang(<SoPaymentPanel order={SO} currentUser={{ permissions: {} }} />);
  expect(q("sop-empty").textContent).toContain("Belum ada tagihan");
});

function Pantau() { const s = useGateStatus("g1", true); return <GateLiveVerdict gate={{ id: "g1", code: "GATE-1" }} status={s} />; }
test.each([[false, "belum_dipasang", "ALATNYA BELUM DIPASANG"], [true, "device_offline", "GERBANG MATI"]])("pantau langsung, alat pernah melapor %s", async (terpasang, keadaan, kalimat) => {
  jawab({ "gate": { device: { id: "g1", status: "online", enabled: true, heartbeat_age_s: 2376, terpasang }, passage: null, latched: false } });
  await pasang(<Pantau />);
  expect(q("rfid-gate-kiosk").getAttribute("data-state")).toBe(keadaan);
  expect(q("rfid-gate-kiosk").textContent).toContain(kalimat);
  expect(q("rfid-gate-kiosk").textContent.includes("2376 detik")).toBe(terpasang);
});

test("HP: tombol Saring juga memilih gudang, sama dengan di kepala layar", async () => {
  jawab({ "/location-scope": { view: { mode: "site", choice: "wh:w1" }, home_set: true, home_label: "Rancamalang",
    options: [{ value: "", kind: "home", label: "" }, { value: "wh:w1", label: "Gudang Woven" }, { value: "wh:w2", label: "Gudang Knitting" }] } });
  const pilih = jest.fn(), kosongkan = jest.fn();
  await pasang(<EntityScopeProvider selectedEntity="all" entities={[]} lokasiHp={{ nilai: "wh:w1", pilih }}>
    <LipatSaringan kerja={{ arah: "keluar", jumlahSaringan: 0, pilihan: { kapan: [] }, nilai: {}, ubah: () => {}, kosongkan }} testId="hp-keluar" /></EntityScopeProvider>);
  expect(q("hp-keluar-saring").textContent).toBe("Saring (1)");
  await act(async () => q("hp-keluar-saring").click());
  await act(async () => { await new Promise((r) => setTimeout(r, 10)); });
  const s = q("hp-keluar-saring-gudang");
  expect([...s.options].map((o) => o.textContent)).toEqual(["Lokasi kerja saya · Rancamalang", "Gudang Woven", "Gudang Knitting"]);
  await act(async () => { s.value = "wh:w2"; s.dispatchEvent(new Event("change", { bubbles: true })); });
  expect(pilih).toHaveBeenLastCalledWith("wh:w2");
  await act(async () => q("hp-keluar-saring-kosong").click());
  expect(pilih).toHaveBeenLastCalledWith("");
});
