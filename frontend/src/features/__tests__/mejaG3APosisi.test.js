// G3-A T5 — tab "Posisi" Beranda Keuangan punya syarat akses sendiri (`accessId: "finance-posisi"` → `view_actions`
// server = `accounting.view`). Dulu id tab = id hub (`finance-tower`), sehingga tab ikut terbuka bersama hub untuk peran
// kustom ber-modul Piutang (Meja Keuangan) tanpa `accounting.view` dan layarnya langsung 403 (temuan sapuan G2-C2).
import { hubTabsForRole } from "../../config/navigationConfig";
import { registerDynamicRoles, setAccessContext } from "../../config/roles";

const VIEW_ACTIONS = {
  "finance-desk": [["tax_invoice", "create"], ["accounting", "view"]],
  "finance-desk-pantau": [["tax_invoice", "create"], ["accounting", "view"]],
  "finance-posisi": [["accounting", "view"]],
};
const NAV = ["keuangan", "finance-tower", "finance-desk", "finance-desk-pantau", "bi-finance"];

beforeAll(() => {
  registerDynamicRoles([{ id: "cr_g3a_pajak", label: "Pajak", custom: true, base_role: "", nav: { add: NAV, remove: [] } }]);
});
afterEach(() => setAccessContext(null));

const masuk = (role, permissions) => setAccessContext({
  role, permissions, view_resources: {}, hidden_views: [], view_actions: VIEW_ACTIONS,
});
const tab = (role) => hubTabsForRole("finance-tower", role).map((t) => t.view);

test("peran kustom tanpa accounting.view: Meja Keuangan ada, Posisi tidak", () => {
  masuk("cr_g3a_pajak", { tax_invoice: ["create"] });
  expect(tab("cr_g3a_pajak")).toEqual(["finance-desk", "finance-desk-pantau", "bi-finance"]);
});

test("peran kustom dengan accounting.view: Posisi tampil", () => {
  masuk("cr_g3a_pajak", { tax_invoice: ["create"], accounting: ["view"] });
  expect(tab("cr_g3a_pajak")).toContain("finance-tower");
});

test("peran bawaan Manajer (memegang accounting.view) dan Admin: tab sama dengan sebelum", () => {
  masuk("manager", { accounting: ["view"], payment_variance: ["decide"] });
  expect(tab("manager")).toEqual(["finance-desk", "finance-desk-pantau", "finance-tower", "bi-finance"]);
  setAccessContext({ role: "admin", permissions: {}, view_actions: VIEW_ACTIONS });
  expect(tab("admin")).toEqual(["finance-desk", "finance-desk-pantau", "finance-tower", "bi-finance"]);
});
