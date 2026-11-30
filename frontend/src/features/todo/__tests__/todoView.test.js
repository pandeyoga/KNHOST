// G4-E (N5-1) — layar Tugas Saya: tab menurut izin (Tim: view_team, Berulang: template_manage), daftar dari server (`tampil`, `sort`),
// tanda lewat tenggat, Buat tugas (orang lain hanya bila `task.assign`), rincian: Tandai selesai hanya pelaksana, pemberi
// memeriksa (setujui/kembalikan), fokus dari Meja Saya membuka rincian.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import TodoView from "../TodoView";
import { askReason } from "../../../services/confirmService";

const mockGet = jest.fn();
const mockPost = jest.fn();
const mockPatch = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: (...a) => mockPatch(...a),
    defaults: { headers: { common: {} } } },
  API: "/api",
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../../components/EntityScopeBanner", () => () => null);
jest.mock("../../documents/preview/DocLink", () => ({ number }) => <span>{number}</span>);
jest.mock("../../../services/confirmService", () => ({ askReason: jest.fn() }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const T = (o = {}) => ({ id: "tdo_1", title: "Telepon Toko A", note: "Tanya stok", due_date: "2026-11-20", priority: "tinggi",
  assignee_id: "u1", assignee_name: "Ani", created_by_id: "u2", created_by_name: "Manajer", status: "terbuka", lewat_tenggat: true,
  jumlah_komentar: 0, comments: [], source: "manual", entity_id: "ent_ksc", ...o });
const page = (items) => ({ items, total: items.length, page: 1, page_size: 20, has_more: false });
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
async function flush(n = 10) { for (let i = 0; i < n; i += 1) await act(async () => {}); }
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  await flush();
}
const user = (perms, id = "u1") => ({ id, role: "sales", permissions: perms });
const SAYA = { task: ["view", "create"] };
let tugas;
beforeEach(() => {
  askReason.mockImplementation(() => Promise.resolve("perlu foto"));   // CRA resetMocks: pasang di sini
  tugas = T();
  mockGet.mockImplementation((url) => {
    if (url === "/api/todo/tasks") return Promise.resolve({ data: page([tugas]) });
    if (url === "/api/todo/tasks/tdo_1") return Promise.resolve({ data: tugas });
    if (url === "/api/todo/templates") return Promise.resolve({ data: page([{ id: "tdt_1", title: "Setor kas sore", active: true,
      jadwal: { jenis: "mingguan", hari_minggu: 0 }, target: { jenis: "akun", user_ids: ["u1"] }, tenggat_hari: 0 }]) });
    if (url === "/api/todo/people") return Promise.resolve({ data: { items: [{ id: "u9", name: "Budi" }] } });
    return Promise.resolve({ data: [] });
  });
  mockPost.mockImplementation((url) => Promise.resolve({ data: { ...tugas, status: url.endsWith("/selesai") ? "selesai" : tugas.status } }));
  mockPatch.mockImplementation(() => Promise.resolve({ data: {} }));
});
afterEach(async () => {
  for (const r of roots) await act(async () => r.unmount());
  roots = [];
  document.body.innerHTML = "";
});

test("daftar Tugas saya dari server, lewat tenggat bertanda, tab Tim/Berulang tersembunyi tanpa izin", async () => {
  await mount(<TodoView currentUser={user(SAYA)} selectedEntity="ent_ksc" />);
  expect(q("todo-row-tdo_1").textContent).toContain("Telepon Toko A");
  expect(q("todo-lewat-tdo_1").textContent).toBe("Lewat tenggat");
  expect(q("todo-tab-tim")).toBeNull();
  expect(q("todo-tab-berulang")).toBeNull();
  expect(q("todo-buat")).not.toBeNull();
  const p = mockGet.mock.calls.filter(([u]) => u === "/api/todo/tasks");
  expect(p[p.length - 1][1].params).toMatchObject({ tampil: "saya", sort: "due_date", entity_id: "ent_ksc",
    status: "terbuka,menunggu_periksa" });
});

test("tab Tim memakai tampil=tim; tab Berulang menampilkan templat (task.template_manage)", async () => {
  await mount(<TodoView currentUser={user({ task: ["view", "create", "view_team", "template_manage"] })} selectedEntity="ent_ksc" />);
  await act(async () => { q("todo-tab-tim").click(); });
  await flush();
  const p = mockGet.mock.calls.filter(([u]) => u === "/api/todo/tasks");
  expect(p[p.length - 1][1].params).toMatchObject({ tampil: "tim" });
  await act(async () => { q("todo-tab-berulang").click(); });
  await flush();
  expect(q("todo-templat-tdt_1").textContent).toContain("Tiap Senin");
  await act(async () => { q("todo-templat-alih-tdt_1").click(); });
  await flush();
  expect(mockPatch).toHaveBeenCalledWith("/api/todo/templates/tdt_1", { active: false });
});

test("templat: penerima yang dilewati server tampil dengan alasannya (tinjauan akhir G4 Tugas I-3)", async () => {
  mockGet.mockImplementation((url) => {
    if (url === "/api/todo/templates") return Promise.resolve({ data: page([{ id: "tdt_2", title: "Cek pesanan pagi", active: true,
      jadwal: { jenis: "harian" }, target: { jenis: "izin", resource: "order", action: "view" }, tenggat_hari: 0,
      penerima_dilewati: [{ user_id: "u7", name: "Sari", alasan: "tanpa izin Lihat tugas" }] }, { id: "tdt_3", title: "Lain",
      active: true, jadwal: { jenis: "harian" }, target: { jenis: "akun", user_ids: ["u1"] }, penerima_dilewati: [] }]) });
    return Promise.resolve({ data: page([]) });
  });
  await mount(<TodoView currentUser={user({ task: ["view", "create", "template_manage"] })} selectedEntity="ent_ksc" />);
  await act(async () => { q("todo-tab-berulang").click(); });
  await flush();
  expect(q("todo-templat-lewati-tdt_2").textContent).toBe("Dilewati 1 akun: Sari (tanpa izin Lihat tugas)");
  expect(q("todo-templat-lewati-tdt_3")).toBeNull();
});

test("pelaksana menandai selesai dari rincian; bukan pelaksana tidak melihat tombolnya", async () => {
  await mount(<TodoView currentUser={user(SAYA, "u1")} selectedEntity="ent_ksc" />);
  await act(async () => { q("todo-open-tdo_1").click(); });
  await flush();
  expect(q("todo-act-selesai")).not.toBeNull();
  expect(q("todo-act-batal")).toBeNull();                  // bukan pemberi tugas
  await act(async () => { q("todo-act-selesai").click(); });
  await flush();
  expect(mockPost).toHaveBeenCalledWith("/api/todo/tasks/tdo_1/selesai", {});
});

test("pemberi memeriksa hasil: setujui / kembalikan memakai alasan", async () => {
  tugas = T({ status: "menunggu_periksa", perlu_periksa: true, lewat_tenggat: false });
  await mount(<TodoView currentUser={user({ task: ["view", "create", "assign"] }, "u2")} selectedEntity="ent_ksc" />);
  await act(async () => { q("todo-open-tdo_1").click(); });
  await flush();
  expect(q("todo-act-selesai")).toBeNull();
  expect(q("todo-act-setujui")).not.toBeNull();
  await act(async () => { q("todo-act-kembalikan").click(); });
  await flush();
  expect(mockPost).toHaveBeenCalledWith("/api/todo/tasks/tdo_1/kembalikan", { alasan: "perlu foto" });
  expect(q("todo-alih")).not.toBeNull();                   // task.assign: tugaskan ulang
});

test("Buat tugas: pilihan orang lain hanya bagi pemegang task.assign", async () => {
  await mount(<TodoView currentUser={user(SAYA)} selectedEntity="ent_ksc" />);
  await act(async () => { q("todo-buat").click(); });
  await flush();
  expect(q("todo-form")).not.toBeNull();
  expect(q("todo-form-assignee")).toBeNull();
  await act(async () => { q("todo-form-save").click(); });
  await flush();
  expect(mockPost).not.toHaveBeenCalled();                 // judul kosong ditolak di layar
  expect(document.body.textContent).toContain("Judul tugas wajib diisi.");
});

test("fokus dari Meja Saya membuka rincian tugas", async () => {
  await mount(<TodoView currentUser={user(SAYA)} selectedEntity="ent_ksc" focusDoc={{ focus_type: "todo_task", focus_id: "tdo_1", ts: 1 }}
    onClearFocus={() => {}} />);
  expect(q("todo-detail")).not.toBeNull();
});
