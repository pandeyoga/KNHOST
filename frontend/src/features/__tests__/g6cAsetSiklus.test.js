// G6-C (AT-2) — layar siklus aset: pelepasan berdokumen (pembeli, rekening/piutang, PPN, porsi), tombol Pindah lokasi /
// Selesaikan / Terima pelunasan menurut status & izin, dan baris tagihan biaya berjenis aset.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), defaults: { headers: { common: {} } } },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value || ""} disabled={p.disabled}
      onChange={(e) => p.onValueChange && p.onValueChange(e.target.value)}>
      <option value="">{p.placeholder || ""}</option>
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../../components/KNDatePicker", () => ({
  __esModule: true,
  default: (p) => <input data-testid={p["data-testid"]} value={p.value || ""} onChange={(e) => p.onChange?.(e.target.value)} />,
}));
jest.mock("../../components/FormModal", () => ({ title, children, onSubmit, submitLabel, submitDisabled, submitTestId,
  testId, footer }) => (
  <div data-testid={testId}><h2>{title}</h2>{children}{footer}
    {onSubmit && <button type="button" data-testid={submitTestId} disabled={submitDisabled} onClick={onSubmit}>{submitLabel}</button>}
  </div>
));

// eslint-disable-next-line import/first
import RowMenu from "../../components/RowMenu";
import { DisposeDialog, salahPelepasan } from "../finance/FixedAssetsParts";
// eslint-disable-next-line import/first
import { sisaPiutang, useAssetAt2Actions } from "../finance/FixedAssetAt2";
// eslint-disable-next-line import/first
import ExpenseBillLinesEditor from "../purchasing/ExpenseBillLinesEditor";
// eslint-disable-next-line import/first
import { barisKirim, periksaBaris } from "../purchasing/ExpenseBillModal";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (host, id) => host.querySelector(`[data-testid="${id}"]`);
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  await act(async () => { createRoot(host).render(el); });
  await flush();
  return host;
}
const ubah = async (el, v) => {
  const proto = el.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, v);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
  await flush();
};
const klik = async (el) => { await act(async () => { el.click(); }); await flush(); };

const ASET = { id: "fa_1", number: "FA-1", name: "Mesin", entity_id: "ent_ksc", status: "active", book_value: 6000000,
  acquisition_cost: 10000000, accumulated_depreciation: 4000000 };

beforeEach(() => {
  document.body.innerHTML = "";
  mockGet.mockReset(); mockPost.mockReset();
  mockGet.mockResolvedValue({ data: [{ id: "ba_1", name: "BCA", entity_id: "ent_ksc", is_active: true, status: "active",
    cash_type: "kas_besar", account_type: "bank" }] });
  mockPost.mockResolvedValue({ data: {} });
});

test("salahPelepasan: pembeli wajib bila ada hasil; porsi sah; sebagian piutang ditolak", () => {
  expect(salahPelepasan({ proceeds: 0, porsi: 100 })).toBe("");
  expect(salahPelepasan({ proceeds: 5, buyer: "AB", payment: "kas", porsi: 100 })).toContain("pembeli");
  expect(salahPelepasan({ proceeds: 5, buyer: "Toko", payment: "piutang", porsi: 50 })).toContain("sebagian");
  expect(salahPelepasan({ proceeds: 0, porsi: 0 })).toContain("Porsi");
});

test("Lepas aset berhasil: kirim pembeli, rekening, PPN, porsi", async () => {
  const kirim = jest.fn();
  const host = await mount(<DisposeDialog asset={ASET} busy={false} onCancel={() => {}} onSubmit={kirim} />);
  await ubah(q(host, "dispose-proceeds-input"), "7000000");
  expect(q(host, "dispose-submit-btn").disabled).toBe(true);   // pembeli belum diisi
  await ubah(q(host, "dispose-buyer-input"), "CV Mesin Bekas");
  await ubah(q(host, "dispose-tax-select"), "ppn");
  await ubah(q(host, "dispose-portion-input"), "50");
  expect(q(host, "dispose-submit-btn").disabled).toBe(false);
  await klik(q(host, "dispose-submit-btn"));
  expect(kirim).toHaveBeenCalledWith(expect.objectContaining({ proceeds: 7000000, buyer_name: "CV Mesin Bekas",
    payment: "kas", bank_account_id: "ba_1", tax_mode: "ppn", portion_pct: 50 }));
});

function Daftar({ assets, izin }) {
  const at2 = useAssetAt2Actions({ lokasi: [{ id: "s1", name: "Soreang" }], reload: async () => {}, notify: () => {}, izin });
  return <div>{assets.map((a) => <div key={a.id}>{at2.tombol(a)}<RowMenu testId={`menu-${a.id}`} items={at2.butir(a)} /></div>)}{at2.dialogs}</div>;
}

test("tombol per status & izin; Selesaikan mengirim ke rute selesaikan", async () => {
  const adp = { ...ASET, id: "fa_adp", status: "in_progress" };
  const piutang = { ...ASET, id: "fa_p", status: "disposed", disposal: { payment: "piutang", receivable_outstanding: 4000000 } };
  expect(sisaPiutang(piutang)).toBe(4000000);
  let host = await mount(<Daftar assets={[ASET, adp, piutang]} izin={{ ubah: true, lepas: true }} />);
  await klik(q(host, "menu-fa_1"));                                    // G7-L5: Pindah lokasi di menu baris
  expect(q(document.body, "asset-move-btn-fa_1")).not.toBeNull();
  expect(q(host, "asset-adp-btn-fa_1")).toBeNull();
  expect(q(host, "asset-adp-btn-fa_adp")).not.toBeNull();
  expect(q(host, "asset-receipt-btn-fa_p")).not.toBeNull();
  await klik(q(host, "asset-adp-btn-fa_adp"));
  await klik(q(host, "asset-adp-submit"));
  expect(mockPost.mock.calls[0][0]).toBe("/api/fixed-assets/fa_adp/selesaikan");
  document.body.innerHTML = "";
  host = await mount(<Daftar assets={[ASET, adp, piutang]} izin={{ ubah: false, lepas: false }} />);
  expect(q(host, "menu-fa_1")).toBeNull();
  expect(q(host, "asset-receipt-btn-fa_p")).toBeNull();
});

test("baris tagihan biaya berjenis aset: kategori wajib, akun diturunkan server", async () => {
  const opsi = { kategori_aset: [{ name: "Kendaraan" }], adp: [], adp_siap: false, lokasi: [{ id: "s1", name: "Soreang" }] };
  let lines = [{ jenis: "biaya", description: "", expense_account_code: "", amount: "" }];
  const Wadah = () => {
    const [ls, setLs] = React.useState(lines);
    lines = ls;
    return <ExpenseBillLinesEditor lines={ls} onChange={setLs} akun={[]} opsiAset={opsi} testId="eb" />;
  };
  const host = await mount(<Wadah />);
  await ubah(q(host, "eb-line-jenis-0"), "aset");
  expect(q(host, "eb-line-kategori-0")).not.toBeNull();
  await ubah(q(host, "eb-line-desc-0"), "Mobil boks");
  await ubah(q(host, "eb-line-amount-0"), "12000000");
  const jumlah = { ppn: 0, batasPpn: 0 };
  expect(periksaBaris(lines, "non_ppn", jumlah)).toContain("kategori");
  await ubah(q(host, "eb-line-kategori-0"), "Kendaraan");
  expect(periksaBaris(lines, "non_ppn", jumlah)).toBe("");
  expect(barisKirim(lines)[0]).toMatchObject({ jenis: "aset", category: "Kendaraan", expense_account_code: "",
    amount: 12000000 });
  await ubah(q(host, "eb-line-jenis-0"), "aset_dp");
  expect(q(host, "eb-line-adp-mati-0")).not.toBeNull();   // akun ADP belum dipetakan
});
