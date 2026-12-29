/** PP-15 — "mungkin sudah dicatat" ditanyakan sekali di satu tempat, draf tagihan biaya bisa diubah, dan ongkir ditandai ditagih. */
import { askConfirm, askText } from "../../../services/confirmService";
import { KEPALA_TETAP, tanyaKembar } from "../../../services/tanyaKembar";
import axios from "../../../services/apiClient";
import { tandaiOngkirDitagih } from "../../finance/ongkirDitagih";
import { jenisKasAkun } from "../../sales/RekeningOngkir";
import { barisKirim, isianDraf } from "../ExpenseBillModal";

jest.mock("../../../services/confirmService", () => ({ __esModule: true, askConfirm: jest.fn(), askText: jest.fn(), askReason: jest.fn(), subscribeConfirm: jest.fn(), settleConfirm: jest.fn() }));

const galat = (config = {}) => Object.assign(new Error("409"), { config: { url: "/x", headers: {}, ...config },
  response: { status: 409, data: { detail: { code: "MUNGKIN_KEMBAR", message: "PLN sudah punya tagihan VB-1" } } } });

beforeEach(() => jest.clearAllMocks());

test("tetap catat mengirim permintaan yang sama sekali lagi dengan kepalanya", async () => {
  askConfirm.mockResolvedValue(true);
  const kirim = jest.fn().mockResolvedValue({ data: 1 });
  await expect(tanyaKembar(galat({ data: "{}" }), kirim)).resolves.toEqual({ data: 1 });
  expect(askConfirm.mock.calls[0][0].message).toMatch(/VB-1/);
  expect(kirim.mock.calls[0][0]).toMatchObject({ url: "/x", data: "{}", knTetap: true, headers: { [KEPALA_TETAP]: "1" } });
});

test("periksa dulu, atau sudah pernah dijawab, meneruskan galatnya", async () => {
  askConfirm.mockResolvedValue(false);
  const kirim = jest.fn();
  await expect(tanyaKembar(galat(), kirim)).rejects.toThrow("409");
  await expect(tanyaKembar(galat({ knTetap: true }), kirim)).rejects.toThrow("409");
  await expect(tanyaKembar(new Error("lain"), kirim)).rejects.toThrow("lain");
  expect(kirim).not.toHaveBeenCalled();
  expect(askConfirm).toHaveBeenCalledTimes(1);
});

test("draf yang dibuka untuk diubah lalu disimpan tanpa perubahan tetap sama", () => {
  const bill = { supplier_id: "s", supplier_invoice_no: "", bill_date: "2026-12-20T00:00:00", due_date: "", ppn_amount: 11000, notes: "n",
    items: [{ description: "Listrik", expense_account_code: "6-4100", line_total: 90000 },
      { description: "Mesin", jenis_baris: "aset", expense_account_code: "1-2100", line_total: 10000, aset: { category: "Peralatan", name: "Mesin A", serial_number: "9" } }] };
  const { form, lines } = isianDraf(bill);
  expect(form).toMatchObject({ vendor_id: "s", bill_date: "2026-12-20", tax_mode: "ppn", ppn_amount: "11000" });
  expect(barisKirim(lines)).toEqual([{ description: "Listrik", expense_account_code: "6-4100", amount: 90000 },
    { description: "Mesin", jenis: "aset", expense_account_code: "", amount: 10000, category: "Peralatan", adp_id: "", asset_name: "Mesin A", serial_number: "9", location_id: "" }]);
});

test("ongkir retur ditandai ditagih untuk semua kirimannya, dengan satu nomor", async () => {
  askText.mockResolvedValue(" ND-7 ");
  const post = jest.spyOn(axios, "post").mockResolvedValue({});
  await expect(tandaiOngkirDitagih({ ref_id: "r1", number: "RJ-1", title: "Toko A", value: 5, ongkir_entries: [{ id: "k1:r1" }, { id: "k2:r1" }] })).resolves.toBe(true);
  expect(post.mock.calls.map((c) => [c[0].split("/api").pop(), c[1].reference])).toEqual([["/sales-returns/r1/qc2/ongkir/k1%3Ar1/billed", "ND-7"], ["/sales-returns/r1/qc2/ongkir/k2%3Ar1/billed", "ND-7"]]);
  askText.mockResolvedValue(null);
  await expect(tandaiOngkirDitagih({ ref_id: "r1", ongkir_entries: [{ id: "x" }] })).resolves.toBe(false);
});

test("rekening ongkir hanya ditanya bila dibayar dari kas atau bank", () => {
  expect(jenisKasAkun({ pay_default: "1-1110" }, "")).toBe("kas_kecil");
  expect(jenisKasAkun({ pay_default: "1-1110" }, "1-1100")).toBe("kas_besar");
  expect(jenisKasAkun({ pay_default: "1-1110" }, "2-1900")).toBeNull();
});
