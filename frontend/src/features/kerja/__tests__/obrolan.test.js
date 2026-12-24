// G8-B — obrolan: satu bentuk untuk dokumen, tugas, dan kanal; sebut orang, berkas ≤ 10 MB, hapus pesan sendiri; tujuan notifikasinya.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import Obrolan from "../Obrolan";
import { kataSebut, pecahSebut, sebutTertulis, sisipSebut } from "../obrolanTeks";
import { notifDocTarget } from "../../notifications/notifDocTarget";
import { askConfirm } from "../../../services/confirmService";

const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({ __esModule: true, API: "/api",
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a) } }));
jest.mock("../../../components/AttachmentThumb", () => ({ __esModule: true, default: ({ items }) => <i>{items.map((x) => x.url).join()}</i> }));
jest.mock("../../../services/confirmService", () => ({ askConfirm: jest.fn() }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};

const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const P = (o) => ({ id: "kps_1", at: "2026-12-24T03:00:00+00:00", by_id: "u2", by_name: "Budi", teks: "Tolong cek @Ani Lestari ya", sebut: [{ id: "u1", name: "Ani Lestari" }],
  berkas: [], milik_saya: false, dihapus: false, ...o });
async function flush(n = 8) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let root;
async function mount(props = {}) {
  const host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<Obrolan tipe="sales_order" id="ord_1" {...props} />); });
  await flush();
}
async function ketik(v) {
  await act(async () => {
    const el = q("obrolan-isi");
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(el, v);
    el.setSelectionRange(v.length, v.length);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
}
let pesan;
beforeEach(() => {
  pesan = [P(), P({ id: "kps_2", at: "2026-12-24T03:05:00+00:00", teks: "Siap", sebut: [], milik_saya: true, berkas: [{ id: "b1", filename: "a.pdf", content_type: "application/pdf" }] })];
  askConfirm.mockResolvedValue(true);
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/orang") ? { items: [{ id: "u3", name: "Citra Dewi" }] } : { items: pesan, masih_ada: false } }));
  mockPost.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/hapus") ? { ...pesan[1], dihapus: true, teks: "", berkas: [] } : P({ id: "kps_3", at: "2026-12-24T04:00:00+00:00", teks: "baru", sebut: [], milik_saya: true }) }));
});
afterEach(async () => { await act(async () => root?.unmount()); root = null; document.body.innerHTML = ""; });

test("penolong sebut: hanya kata yang sedang diketik sesudah @", () => {
  expect(kataSebut("halo @bu", 8)).toBe("bu");
  expect(kataSebut("halo @", 6)).toBe("");
  expect(kataSebut("surel a@b", 9)).toBeNull();
  expect(sisipSebut("halo @bu nanti", 8, "Budi S")).toEqual({ teks: "halo @Budi S  nanti", kursor: 13 });
  expect(sebutTertulis("hai @Budi", [{ id: 1, name: "Budi" }, { id: 2, name: "Ani" }])).toEqual([{ id: 1, name: "Budi" }]);
  expect(pecahSebut("a @Budi S b", [{ name: "Budi" }, { name: "Budi S" }]).filter((x) => x.sebut)).toEqual([{ teks: "@Budi S", sebut: true }]);
});

test("pesan tampil dengan pengirim, sebutan, dan berkasnya; hanya pesan sendiri yang bisa dihapus", async () => {
  await mount();
  expect(q("obrolan-pesan-kps_1").textContent).toContain("Budi");
  expect(q("obrolan-pesan-kps_2").textContent).toContain("/api/kerja/berkas/kps_2/b1");
  expect(q("obrolan-hapus-kps_1")).toBeNull();
  await act(async () => { q("obrolan-hapus-kps_2").click(); }); await flush();
  expect(q("obrolan-pesan-kps_2").textContent).toContain("Pesan dihapus.");
});

test("menyebut orang dari saran lalu mengirim: id orangnya ikut terkirim", async () => {
  jest.useFakeTimers();
  await mount();
  await ketik("tolong @ci");
  await act(async () => { jest.advanceTimersByTime(250); }); await flush();
  await act(async () => { q("obrolan-saran-u3").click(); jest.advanceTimersByTime(10); }); await flush();
  expect(q("obrolan-isi").value).toBe("tolong @Citra Dewi ");
  jest.useRealTimers();
  await act(async () => { q("obrolan-kirim").click(); }); await flush();
  const [url, form] = mockPost.mock.calls[0];
  expect(url).toBe("/api/kerja/obrolan/sales_order/ord_1");
  expect(form.get("teks")).toBe("tolong @Citra Dewi");
  expect(JSON.parse(form.get("sebut"))).toEqual(["u3"]);
  expect(q("obrolan-pesan-kps_3")).not.toBeNull();
});

test("berkas lebih dari 10 MB ditolak sebelum dikirim", async () => {
  await mount();
  const f = new File(["x"], "besar.pdf", { type: "application/pdf" });
  Object.defineProperty(f, "size", { value: 11 * 1024 * 1024 });
  await act(async () => {
    Object.defineProperty(q("obrolan-file"), "files", { value: [f], configurable: true });
    q("obrolan-file").dispatchEvent(new Event("change", { bubbles: true }));
  });
  expect(q("obrolan-error").textContent).toContain("besar.pdf lebih dari 10 MB.");
  expect(q("obrolan-kirim").disabled).toBe(true);
});

test("notifikasi: disebut di dokumen → Jejak Dokumen; di tugas/kabar tugas → jendela tugas; di kanal → kanalnya", () => {
  expect(notifDocTarget({ type: "obrolan_sebut", ref: "obrolan:sales_order:ord_1:u1", link: "doc-trace" }).link)
    .toMatchObject({ view: "doc-trace", trace: { docType: "sales_order", docId: "ord_1" } });
  const tugas = { view: "my-desk", focus_type: "todo_task", focus_id: "tdo_1a" };
  expect(notifDocTarget({ type: "obrolan_sebut", ref: "obrolan:tugas:tdo_1a:u1" }).link).toMatchObject(tugas);
  expect(notifDocTarget({ type: "todo_assigned", ref: "todo:tdo_1a:u1" }).link).toMatchObject(tugas);
  expect(notifDocTarget({ type: "todo_assigned", ref: "todo:tdo_1a" }).link).toMatchObject(tugas);
  expect(notifDocTarget({ type: "todo_kabar", ref: "todo_pesan:tdo_1a:u1" }).link).toMatchObject(tugas);
  expect(notifDocTarget({ type: "obrolan_sebut", ref: "obrolan:kanal:kkn_1:u1" }).link).toMatchObject({ view: "my-desk", focus_type: "kerja_kanal", focus_id: "kkn_1" });
});

test("asisten: tombolnya hanya bila server menyatakan hidup; usulan membuka formulir, tugas baru ada sesudah disimpan orangnya", async () => {
  await mount();
  expect(q("asisten")).toBeNull();
  await act(async () => root.unmount()); document.body.innerHTML = "";
  mockGet.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/todo/people") ? { items: [{ id: "u3", name: "Citra Dewi" }] }
    : url.includes("trace-search") ? { items: [] }
    : { items: pesan, masih_ada: false, judul: "Pesanan SO-1", asisten: { boleh_menugaskan: true } } }));
  mockPost.mockImplementation((url) => Promise.resolve({ data: url.endsWith("/asisten")
    ? { ringkasan: "Rak 3 belum dihitung.", usulan: [{ title: "Hitung rak 3", note: "", due_date: "2026-12-30", assignee_id: "u3", assignee_name: "Citra Dewi" }] }
    : { id: "tdo_1" } }));
  await mount();
  await act(async () => { q("asisten-ringkas").click(); }); await flush();
  expect(mockPost.mock.calls.map(([u]) => u)).toEqual(["/api/kerja/obrolan/sales_order/ord_1/asisten"]);
  expect(q("asisten-hasil").textContent).toContain("Rak 3 belum dihitung.");
  await act(async () => { q("asisten-buat-0").click(); }); await flush();
  expect(mockPost).toHaveBeenCalledTimes(1);
  expect(Array.from(document.body.querySelectorAll("input")).some((x) => x.value === "Hitung rak 3")).toBe(true);
});

test("obrolan dokumen yang tidak boleh dibuka tidak tampil; tugas dan kanal menjelaskan galatnya", async () => {
  mockGet.mockRejectedValue({ response: { status: 403, data: { detail: "Akses ditolak" } } });
  await mount();
  expect(q("obrolan")).toBeNull();
  expect(q("obrolan-error")).toBeNull();
  await act(async () => root.unmount());
  await mount({ tipe: "tugas", id: "tdo_1" });
  expect(q("obrolan-error")).not.toBeNull();
});
