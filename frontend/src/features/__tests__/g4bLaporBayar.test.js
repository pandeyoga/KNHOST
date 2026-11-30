// G4-B — Lapor Bayar: T1 (keputusan pemilik D2) "Terima + kelebihan jadi titipan" — konfirmasi pelapor saat nominal di
// atas sisa tagihan (409 `lebih_sisa` → kirim ulang bertanda) dan tombol Finance untuk laporan di atas sisa (pratinjau
// menyebut bagian pesanan, kelebihan, PT → `POST terima {kelebihan_titipan: true}`).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import LaporBayarDialog from "../orders/payReport/LaporBayarDialog";
import PayReportList, { terimaTitipanPreviewText } from "../orders/payReport/PayReportList";
import { askConfirm, askReason } from "../../services/confirmService";
import { notifySuccess } from "../../utils/feedback";

jest.mock("../../services/apiClient", () => ({
  __esModule: true, default: { get: jest.fn(), post: jest.fn(), patch: jest.fn(), defaults: { headers: { common: {} } } }, API: "/api",
}));
jest.mock("../../components/KNSelect", () => {
  const M = ({ value, onValueChange, options = [], "data-testid": tid, disabled }) => (
    <select data-testid={tid} value={value ?? ""} disabled={disabled} onChange={(e) => onValueChange(e.target.value)}>
      <option value="" />
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: M, KNSelect: M };
});
jest.mock("../../components/KNDatePicker", () => ({
  __esModule: true,
  default: ({ value, onChange, "data-testid": tid }) => <input data-testid={tid} value={value || ""} onChange={(e) => onChange(e.target.value)} />,
}));
jest.mock("../../services/confirmService", () => ({ askConfirm: jest.fn(), askReason: jest.fn() }));
jest.mock("../../utils/feedback", () => ({ notifySuccess: jest.fn() }));
jest.mock("../../hooks/use-toast", () => ({ __esModule: true, toast: jest.fn() }));
jest.mock("../../hooks/useBlobUrl", () => ({
  ...jest.requireActual("../../hooks/useBlobUrl"),
  useBlobUrl: () => ({ src: "blob:bukti", type: "image/png", status: "ok" }),
}));

const axios = require("../../services/apiClient").default;
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id, host = document) => host.querySelector(`[data-testid="${id}"]`);
const tick = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const setVal = (el, v) => {
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, v);
  el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
};
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); });
  await tick();
  return { host, root };
}
afterEach(() => { document.body.innerHTML = ""; });

const ORDER = { id: "so1", number: "KSC/SO-1", entity_id: "ent1", status: "approved", receiving_account_id: "acc1" };
const METHODS = [{ code: "transfer", name: "Transfer Bank", needs_account: "bank" }];
const ACCOUNTS = [{ id: "acc1", name: "BCA Utama", bank_name: "BCA", account_number: "123", holder_name: "PT A" }];
const REPORT = { id: "lb1", number: "LB-1", order_id: "so1", order_number: "KSC/SO-1", amount: 1200000, transfer_date: "2026-11-25",
  method: "transfer", account_id: "acc1", account_name: "BCA Utama", status: "menunggu", created_by_name: "Sari",
  attachments: [{ id: "att1", original_filename: "bukti.png", content_type: "image/png" }], attachment_count: 1 };
const LEBIH = { ...REPORT, sisa_tagihan: 1000000, lebih_bayar: 200000, ada_kelebihan: true, pt_nama: "PT Kain Suka Cita" };
const PESAN_LEBIH = "Nominal Rp 1.200.000 melebihi sisa tagihan pesanan (Rp 1.000.000). Bila pelanggan memang mentransfer lebih, "
  + "kirim lagi dengan konfirmasi: kelebihan Rp 200.000 menjadi titipan pelanggan saat Finance menerima laporan ini.";

beforeEach(() => {
  axios.get.mockReset(); axios.post.mockReset(); askConfirm.mockReset(); askReason.mockReset(); notifySuccess.mockReset();
  axios.get.mockImplementation(async (url) => {
    if (url === "/api/payment-methods") return { data: METHODS };
    if (url === "/api/bank-accounts/receiving") return { data: ACCOUNTS };
    if (url === "/api/settings/effective") return { data: { payment: { wajib_nomor_referensi: false } } };
    return { data: [] };
  });
});

const file = () => new File(["x"], "bukti.png", { type: "image/png" });
async function isiDialog() {
  await act(async () => setVal(q("lapor-bayar-amount"), "1200000"));
  await act(async () => setVal(q("lapor-bayar-method"), "transfer"));
  await tick();
  const input = q("lapor-bayar-file");
  await act(async () => {
    Object.defineProperty(input, "files", { value: [file()], configurable: true });
    input.dispatchEvent(new Event("change", { bubbles: true }));
  });
}
const tolakLebih = { response: { status: 409, data: { detail: { code: "lebih_sisa", message: PESAN_LEBIH } } } };

describe("G4-B T1 — dialog Lapor bayar: nominal di atas sisa tagihan", () => {
  test("409 lebih_sisa → konfirmasi dengan kalimat server → kirim ulang bertanda, lalu unggah bukti", async () => {
    askConfirm.mockResolvedValue(true);
    let n = 0;
    axios.post.mockImplementation(async (url) => {
      if (url.endsWith("/payment-reports")) { n += 1; if (n === 1) throw tolakLebih; return { data: { ...REPORT, attachments: [] } }; }
      return { data: REPORT.attachments[0] };
    });
    const onDone = jest.fn();
    await mount(<LaporBayarDialog order={ORDER} shortfall={1000000} onClose={() => {}} onDone={onDone} />);
    await isiDialog();
    await act(async () => { q("lapor-bayar-submit").click(); });
    await tick();
    expect(askConfirm).toHaveBeenCalledTimes(1);
    expect(askConfirm.mock.calls[0][0]).toMatchObject({ title: "Nominal melebihi sisa tagihan", message: PESAN_LEBIH });
    const lapor = axios.post.mock.calls.filter(([u]) => u.endsWith("/payment-reports"));
    expect(lapor).toHaveLength(2);
    expect(lapor[0][1].lebih_sisa_dikonfirmasi).toBeUndefined();
    expect(lapor[1][1]).toMatchObject({ amount: 1200000, lebih_sisa_dikonfirmasi: true });
    expect(lapor[1][2].headers["Idempotency-Key"]).not.toBe(lapor[0][2].headers["Idempotency-Key"]);   // niat baru
    expect(axios.post.mock.calls.some(([u]) => u === "/api/payment-reports/lb1/attachments")).toBe(true);
    expect(onDone).toHaveBeenCalled();
  });

  test("konfirmasi dibatalkan → tidak ada laporan kedua, tanpa unggahan, dialog tetap terbuka", async () => {
    askConfirm.mockResolvedValue(false);
    axios.post.mockRejectedValue(tolakLebih);
    const onDone = jest.fn();
    await mount(<LaporBayarDialog order={ORDER} shortfall={1000000} onClose={() => {}} onDone={onDone} />);
    await isiDialog();
    await act(async () => { q("lapor-bayar-submit").click(); });
    await tick();
    expect(axios.post).toHaveBeenCalledTimes(1);
    expect(onDone).not.toHaveBeenCalled();
    expect(q("lapor-bayar-submit").disabled).toBe(false);
  });
});

describe("G4-B T1 — daftar laporan: Terima + kelebihan jadi titipan", () => {
  const mountList = (reports, props = {}) => mount(
    <PayReportList reports={reports} canDecide canCreate={false} onChanged={() => {}} {...props} />);

  test("laporan di atas sisa: kalimat sisa & kelebihan; tombol titipan menggantikan Terima biasa", async () => {
    const { host } = await mountList([LEBIH]);
    expect(q("pay-report-lb1-lebih", host).textContent).toMatch(/Melebihi sisa tagihan pesanan Rp\s?1\.000\.000/);
    expect(q("pay-report-lb1-lebih", host).textContent).toMatch(/kelebihan Rp\s?200\.000 menjadi titipan pelanggan/);
    expect(q("pay-report-lb1-terima", host)).toBeNull();
    expect(q("pay-report-lb1-terima-titipan", host).textContent).toMatch(/Terima \+ kelebihan jadi titipan/);
    expect(q("pay-report-lb1-tolak", host)).not.toBeNull();
  });

  test("pratinjau menyebut nominal, bagian pesanan, kelebihan, PT → POST {kelebihan_titipan: true}", async () => {
    askConfirm.mockResolvedValue(true);
    axios.post.mockResolvedValue({ data: { report: { ...LEBIH, status: "diterima" }, receipt_number: "AR-0009", released: true,
      waiting_bank: false, lebih_bayar_titipan: 200000 } });
    const onChanged = jest.fn();
    const { host } = await mountList([LEBIH], { onChanged });
    await act(async () => { q("pay-report-lb1-terima-titipan", host).click(); });
    await tick();
    const msg = askConfirm.mock.calls[0][0].message;
    expect(msg).toBe(terimaTitipanPreviewText(LEBIH));
    expect(msg).toMatch(/Kwitansi Rp\s?1\.200\.000 ke rekening BCA Utama akan diterbitkan: Rp\s?1\.000\.000 untuk pesanan KSC\/SO-1, kelebihan Rp\s?200\.000 menjadi titipan pelanggan di PT Kain Suka Cita/);
    const [url, body, cfg] = axios.post.mock.calls[0];
    expect(url).toBe("/api/payment-reports/lb1/terima");
    expect(body).toEqual({ kelebihan_titipan: true });
    expect(cfg.headers["Idempotency-Key"]).toBeTruthy();
    expect(q("pay-report-notice", host).textContent).toMatch(/Kelebihan Rp\s?200\.000 dicatat sebagai titipan pelanggan/);
    expect(onChanged).toHaveBeenCalledWith(expect.objectContaining({ ok: true, kind: "terima_titipan" }));
  });

  test("laporan tanpa kelebihan tetap Terima biasa (isi permintaan kosong)", async () => {
    askConfirm.mockResolvedValue(true);
    axios.post.mockResolvedValue({ data: { report: { ...REPORT, status: "diterima" }, receipt_number: "AR-1", released: false,
      waiting_bank: false, lebih_bayar_titipan: 0 } });
    const { host } = await mountList([{ ...REPORT, amount: 600000, sisa_tagihan: 1000000, lebih_bayar: 0, ada_kelebihan: false }]);
    expect(q("pay-report-lb1-lebih", host)).toBeNull();
    await act(async () => { q("pay-report-lb1-terima", host).click(); });
    await tick();
    expect(axios.post.mock.calls[0][1]).toBeNull();
  });

  test("laporan diterima bertitipan menulis kelebihannya", async () => {
    const { host } = await mountList([{ ...REPORT, status: "diterima", receipt_number: "AR-0009", lebih_bayar_titipan: 200000 }]);
    expect(q("pay-report-lb1", host).textContent).toMatch(/Kwitansi AR-0009 · kelebihan Rp\s?200\.000 jadi titipan pelanggan/);
  });
});

// G4-B T2 (keputusan pemilik D3) — empat mata: pelapor tidak menerima laporannya sendiri (penilaian server).
const PESAN_EMPAT_MATA = "Terima lapor bayar harus diputuskan orang lain: Anda yang mengajukannya. Minta rekan yang berwenang. "
  + "Admin dapat mengubah aturan ini di Pengaturan › Persetujuan › Kontrol dua orang.";

describe("G4-B T2 — daftar laporan: empat mata", () => {
  const mountList = (reports, props = {}) => mount(
    <PayReportList reports={reports} canDecide canCreate={false} onChanged={() => {}} {...props} />);

  test("laporan sendiri: Terima mati dengan kalimat server, Tolak tetap bisa, tanpa POST", async () => {
    const { host } = await mountList([{ ...REPORT, terima_kontrol: { ditolak: true, pesan: PESAN_EMPAT_MATA } }]);
    expect(q("pay-report-lb1-terima", host).disabled).toBe(true);
    expect(q("pay-report-lb1-terima", host).getAttribute("aria-describedby")).toBe("pay-report-lb1-terima-reason");
    expect(q("pay-report-lb1-terima-reason", host).textContent).toBe(PESAN_EMPAT_MATA);
    expect(q("pay-report-lb1-tolak", host).disabled).toBe(false);
    await act(async () => { q("pay-report-lb1-terima", host).click(); });
    expect(askConfirm).not.toHaveBeenCalled();
    expect(axios.post).not.toHaveBeenCalled();
  });

  test("laporan sendiri di atas sisa: tombol titipan juga mati", async () => {
    const { host } = await mountList([{ ...LEBIH, terima_kontrol: { ditolak: true, pesan: PESAN_EMPAT_MATA } }]);
    expect(q("pay-report-lb1-terima-titipan", host).disabled).toBe(true);
    expect(q("pay-report-lb1-terima-reason", host).textContent).toBe(PESAN_EMPAT_MATA);
  });

  test("laporan orang lain (ditolak: false) → Terima aktif, tanpa kalimat alasan", async () => {
    const { host } = await mountList([{ ...REPORT, terima_kontrol: { ditolak: false, pesan: "" } }]);
    expect(q("pay-report-lb1-terima", host).disabled).toBe(false);
    expect(q("pay-report-lb1-terima-reason", host)).toBeNull();
  });
});
