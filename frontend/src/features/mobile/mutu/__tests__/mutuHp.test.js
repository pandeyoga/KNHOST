// G3-C — aplikasi HP pemeriksa mutu: tab dari izin, poin cacat tanpa mengetik, usulan grade dari server, simpan per roll tanpa hilang
// dan tanpa ganda, warna berdampingan dengan contoh, keputusan SPK, periksa acak, retur.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import http from "axios";
import MobileQualityApp from "../../MobileQualityApp";
import { layarHpUntuk } from "../../layarHp";
import { cacatPerPoin, gabung, isianAwal, kirimanQc, ubahCacat, urai } from "../isiRoll";
import { ISIAN } from "../../../inspections/isianHasil";
import { pending } from "../../../../utils/offlineQueue";
import { setAccessContext } from "../../../../config/roles";
import useTampilanHp from "../../../../hooks/useTampilanHp";

const mockTanya = jest.fn();   // jawaban atas pertanyaan "yakin?"; bawaannya ya
const mockGet = jest.fn(); const mockPost = jest.fn();
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, API: "/api", setLocationScope: () => {},
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), patch: jest.fn(), delete: jest.fn(), defaults: { headers: { common: {} } } } }));
jest.mock("../../../../services/live/liveClient", () => ({ __esModule: true, liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} } }));
jest.mock("../../../sales/mobile/MobilePwa", () => ({ MobilePushBanner: () => null, MobilePushCard: () => null, MobileInstallCard: () => null, syncPushSubscription: () => {}, dropPushSubscription: async () => {} }));
jest.mock("../../../../services/confirmService", () => ({ ...jest.requireActual("../../../../services/confirmService"), askReason: async () => "warna belang di tepi", askConfirm: (...a) => mockTanya(...a), askChoice: async () => "" }));
jest.mock("../../../documents/DocumentActionsBar", () => () => null);
jest.mock("../../pindai/tanda", () => ({ tandaPindai: () => {} }));
jest.mock("../../../../components/AttachmentThumb", () => ({ AttachmentThumb: ({ item, testId }) => <i data-testid={testId} data-url={item.url} /> }));
jest.mock("../../../sales/retur/ajukanRetur", () => ({ ...jest.requireActual("../../../sales/retur/ajukanRetur"), siapkanFoto: async (f) => ({ id: `f-${f.name}`, name: f.name, type: "image/jpeg", data: "QUJD" }) }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const qc = { id: "u1", name: "Mulyadi", role: "qc", permissions: { qc: ["view", "inspect", "random_check", "release"], sales_return: ["view"], task: ["view"] }, allowed_entity_ids: ["ent_ksc"], view_resources: null };
const md = { ...qc, id: "u2", name: "Lestari", role: "md_quality", permissions: { md_quality: ["view", "inspect", "decide"], sales_return: ["view"] }, hidden_views: ["qc-inspection"] };
const META = { defect_points: [1, 2, 3, 4].map((point) => ({ point, label: `arti ${point}` })), max_photos: 6, grade_auto: false, md_quality_kinds: ["po_receipt", "return_customer"],
  color_results: [{ value: "sesuai", label: "Cocok" }, { value: "beda", label: "Beda" }], handfeel_results: [{ value: "sesuai", label: "Cocok" }, { value: "beda", label: "Beda" }],
  decisions: [{ value: "terima", label: "Terima semua" }, { value: "terima_sebagian", label: "Terima sebagian" }, { value: "tolak", label: "Tolak" }],
  policy: { color_mismatch_action: "tahan", handfeel_mismatch_action: "catat", min_reason_length: 5, accept_all_with_hold_action: "peringatkan" }, officers: [], can_qc: true, can_qc_release: true, can_random_check: true };
const roll = (n, x = {}) => ({ id: `l${n}`, roll_id: `r${n}`, roll_no: `RL-${n}`, article: "Katun", quantity: 50, unit: "yard", defects: [], ...x });
const spk = (x = {}) => ({ id: "s1", number: "INS-1", kind: "qc_4point", status: "assigned", entity_id: "ent_ksc", assigned_to: "u1", assigned_name: "Mulyadi", supplier_name: "PT Tekstil",
  ref_doc_number: "PO-7", updated_at: "1", summary: { lines: 2, inspected: 0, hold: 0 }, sampling: { part: "qc", checked: 0, total: 2, required: "••••", required_rolls: 2 }, lines: [roll(1), roll(2)], ...x });
let dok; let jawab; let kirim; let putus; let meta;
const kotor = (u) => String(u).split("?")[0];
beforeEach(() => {
  localStorage.clear(); localStorage.setItem("kn_user", JSON.stringify({ id: "u1" })); window.history.replaceState(null, "", "/"); Element.prototype.scrollTo = () => {}; Element.prototype.scrollIntoView = () => {};
  window.matchMedia = (m) => ({ matches: /max-width/.test(m), addEventListener() {}, removeEventListener() {} });
  dok = spk(); kirim = []; putus = false; meta = META;
  jawab = { "/api/inspections/hp/ringkas": () => ({ jumlah: { saya: 3, belum: 2, ditahan: 0, retur: 4, kedatangan: 5, tugas: 1 } }), "/api/inspections": () => ({ items: [dok], total: 1, has_more: false }),
    "/api/inspections/s1": () => dok, "/api/inspections/meta": () => meta, "/api/master/grades": () => ["A", "B", "C"].map((code) => ({ code, name: code, active: true })),
    "/api/inspections/s1/acuan": () => ({ nomor: "SMP-9", warna: "Navy", foto: [{ id: "c1", filename: "a.jpg", content_type: "image/jpeg", asal: "Contoh yang disetujui" }] }) };
  mockGet.mockReset(); mockPost.mockReset(); mockTanya.mockReset(); mockTanya.mockResolvedValue(true);
  mockGet.mockImplementation((url, c) => {
    if (/usulan-grade$/.test(url)) return Promise.resolve({ data: { points: c.params.p1 + 2 * c.params.p2 + 3 * c.params.p3 + 4 * c.params.p4, grade: c.params.p4 ? "B" : "A", auto: false }, headers: {} });
    return Promise.resolve({ data: jawab[kotor(url)]?.(c) ?? [], headers: {} });
  });
  http.defaults.headers.common["X-Entity-Id"] = "ent_ksc";
  http.defaults.adapter = async (c) => {
    if (putus) { const e = new Error("Network Error"); e.code = "ERR_NETWORK"; throw e; }
    const isi = JSON.parse(c.data); const lid = c.url.split("/")[5];
    kirim.push([c.url, isi, c.headers.get("Idempotency-Key")]);
    dok = { ...dok, updated_at: `${Number(dok.updated_at) + 1}`, status: "in_progress", sampling: { ...dok.sampling, checked: dok.sampling.checked + 1 },
      lines: dok.lines.map((l) => (l.id === lid ? { ...l, qc_at: "x", inspected_at: "x", grade_after: isi.grade, defects: isi.defects, decision: isi.decision } : l)) };
    return { data: dok, status: 200, statusText: "OK", headers: {}, config: c };
  };
});
let host; let root;
const tunggu = async (ms = 0) => { for (let i = 0; i < 8; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, ms ? ms / 8 : 0)); }); };
const pasang = async (user, props = {}) => {
  setAccessContext(user); host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  await act(async () => { root.render(<MobileQualityApp user={user} entities={[]} {...props} />); }); await tunggu();
};
const lepas = async () => { await act(async () => { root?.unmount(); }); document.body.innerHTML = ""; root = null; };
afterEach(async () => { await lepas(); setAccessContext(null); });
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const klik = async (id) => { if (!q(id)) throw new Error(`tidak ada ${id}`); await act(async () => { q(id).click(); }); await tunggu(); };
const teks = (id) => q(id)?.textContent.replace(/\s+/g, " ") || "";
const bukaRoll = async (user = qc) => { await pasang(user, { initialTab: "spk" }); await klik("hp-spk-INS-1-buka"); await klik("hp-spk-periksa"); };
const foto = async (id, nama) => { const i = document.querySelector(`[data-testid="${id}"] input[type="file"]`) || q(id); Object.defineProperty(i, "files", { value: [new File(["x"], nama, { type: "image/jpeg" })], configurable: true });
  await act(async () => { i.dispatchEvent(new Event("change", { bubbles: true })); }); await tunggu(); };

test("tab dari izin: QC Kedatangan, SPK, Pindai, Retur; MD Quality tanpa Kedatangan; lencana dari server", async () => {
  const tab = () => [...document.querySelectorAll('[data-testid^="mobile-tab-btn-"]')].map((b) => b.dataset.testid.slice(15)).filter((t) => !t.endsWith("-badge"));
  await pasang(qc); expect(tab()).toEqual(["kedatangan", "spk", "scan", "retur", "more"]);
  expect([teks("mobile-tab-btn-kedatangan-badge"), teks("mobile-tab-btn-spk-badge"), teks("mobile-tab-btn-retur-badge")].map((t) => t.replace(/\D/g, ""))).toEqual(["5", "3", "4"]);
  expect(layarHpUntuk(qc, "todo-tasks").id).toBe("tugas"); expect(layarHpUntuk(qc, "inspections").id).toBe("spk"); expect(layarHpUntuk(qc, "todo-tasks").judul).toBe("Tugas saya"); expect(layarHpUntuk(qc, "logistics")).toBeNull();
  await lepas(); await pasang(md); expect(tab()).toEqual(["spk", "scan", "retur", "more"]);
});

test("cacat ditambah dan dikurang per poin; catatan berposisi dari komputer tidak ikut hilang", () => {
  const berposisi = { point_value: 2, count: 1, interval: 7, code: "LB" };
  let c = ubahCacat([berposisi], 2, 1); c = ubahCacat(c, 2, 1); c = ubahCacat(c, 4, 1);
  expect([cacatPerPoin(c, 2), cacatPerPoin(c, 4), cacatPerPoin(c, 1)]).toEqual([3, 1, 0]);
  c = ubahCacat(ubahCacat(c, 2, -1), 2, -1); expect(c).toEqual([berposisi, { point_value: 4, count: 1 }]);
  expect(ubahCacat(c, 1, -1)).toEqual(c);
  const isi = isianAwal(roll(1, { defects: [{ ...berposisi, note: null }], quantity: 50 }), "qc");
  // Putaran 3: satu simpan = satu hasil utuh, jadi semua isian selalu dikirim dan yang kosong berarti kosong.
  const kirimanKosong = { part: "qc", ...Object.fromEntries(ISIAN.qc.map((x) => [x.key, x.kosong])), photos: [] };
  expect(kirimanQc(isi)).toEqual({ ...kirimanKosong, defects: [berposisi] });
});

test("periksa roll: ketuk tambah, usulan grade dari server, grade tetap dipilih petugas, simpan lalu roll berikutnya", async () => {
  await bukaRoll();
  expect(teks("hp-periksa-urut")).toBe("Roll 1 dari 2");
  await klik("hp-poin-4-tambah"); await klik("hp-poin-4-tambah"); await klik("hp-poin-4-kurang"); await klik("hp-poin-1-tambah"); await tunggu(400);
  expect(teks("hp-poin-4-angka")).toBe("1"); expect(teks("hp-periksa-total")).toBe("Total 5 poin"); expect(teks("hp-periksa-grade-B")).toBe("B, usulan");
  await klik("hp-periksa-simpan"); expect(teks("hp-periksa-galat")).toContain("Pilih grade"); expect(kirim).toHaveLength(0);
  await klik("hp-periksa-grade-B"); await foto("hp-foto-ambil", "cacat.jpg"); await klik("hp-periksa-simpan");
  expect(kirim).toHaveLength(1);
  expect(kirim[0][0]).toBe("/api/inspections/s1/lines/l1/inspect");
  expect(kirim[0][1]).toMatchObject({ part: "qc", grade: "B", decision: "terima", defects: [{ point_value: 4, count: 1 }, { point_value: 1, count: 1 }], photos: [{ id: "f-cacat.jpg", data: "QUJD" }] });
  expect(teks("hp-periksa-urut")).toBe("Roll 2 dari 2"); expect(teks("hp-periksa-simpan")).toBe("Simpan hasil");
});

test("tanpa sinyal: hasil masuk antrean sekali, diperbaiki = menggantikan, tersambung lagi = terkirim satu kali", async () => {
  await bukaRoll(); putus = true;
  await klik("hp-poin-2-tambah"); await klik("hp-periksa-grade-A"); await klik("hp-periksa-simpan");
  expect(pending().map((i) => [i.url, i.data.defects])).toEqual([["/api/inspections/s1/lines/l1/inspect", [{ point_value: 2, count: 1 }]]]);
  await klik("mobile-sub-back"); expect(teks("hp-roll-RL-1")).toContain("Menunggu sinyal"); expect(q("hp-spk-putuskan")).toBeNull();
  await klik("hp-roll-RL-1"); expect(teks("hp-poin-2-angka")).toBe("1"); expect(q("hp-periksa-antre")).not.toBeNull();
  await klik("hp-poin-2-tambah"); await klik("hp-periksa-simpan");
  expect(pending()).toHaveLength(1); expect(pending()[0].data.defects).toEqual([{ point_value: 2, count: 2 }]);
  putus = false; await act(async () => { window.dispatchEvent(new Event("online")); }); await tunggu();
  expect(kirim.map((k) => k[1].defects)).toEqual([[{ point_value: 2, count: 2 }]]); expect(pending()).toHaveLength(0);
});

test("aplikasi tertutup sebelum disimpan: isian dan jumlah cacatnya dibuka lagi, bisa dibuang", async () => {
  await bukaRoll(); await klik("hp-poin-3-tambah"); await klik("hp-periksa-grade-C"); await lepas();
  await bukaRoll(); expect(teks("hp-poin-3-angka")).toBe("1"); expect(q("hp-periksa-grade-C").getAttribute("aria-pressed")).toBe("true"); expect(q("hp-periksa-lanjutan")).not.toBeNull();
  await klik("hp-periksa-mulai-lagi"); expect(teks("hp-poin-3-angka")).toBe("0"); expect(q("hp-periksa-lanjutan")).toBeNull(); expect(kirim).toHaveLength(0);
});

test("sinyal putus sesudah server mencatat: menekan Simpan lagi memakai kunci yang sama", async () => {
  await bukaRoll(); await klik("hp-periksa-grade-A");
  const asli = http.defaults.adapter; const kunci = [];
  http.defaults.adapter = async (c) => { kunci.push(c.headers.get("Idempotency-Key")); if (kunci.length === 1) { const e = new Error("x"); e.response = { status: 502, data: {}, headers: {} }; throw e; } return asli(c); };
  await klik("hp-periksa-simpan"); expect(q("hp-periksa-galat")).not.toBeNull(); await klik("hp-periksa-simpan");
  expect(kunci).toHaveLength(2); expect(kunci[0]).toBe(kunci[1]);
});

test("MD Quality: contoh dan kain berdampingan, peringatan akan ditahan sebelum disimpan", async () => {
  meta = { ...META, can_qc: false, can_qc_release: false, can_md_quality: true, can_md_quality_decide: true };
  dok = spk({ kind: "po_receipt", md_only: true, sampling: { part: "md_quality", checked: 0, total: 2, required: "••••", required_rolls: 2 } });
  localStorage.setItem("kn_user", JSON.stringify({ id: "u2" }));
  await bukaRoll(md);
  expect(q("hp-poin-1")).toBeNull(); expect(q("hp-md-contoh-foto").dataset.url).toBe("/api/inspections/s1/acuan/c1"); expect(teks("hp-md-acuan")).toContain("SMP-9");
  await foto("hp-md-foto-ambil", "kain.jpg"); expect(q("hp-md-kain-foto").getAttribute("src")).toBe("data:image/jpeg;base64,QUJD");
  await klik("hp-md-simpan"); expect(teks("hp-md-galat")).toContain("warna");
  await klik("hp-md-warna-beda"); expect(q("hp-md-ditahan")).not.toBeNull(); await klik("hp-md-warna-sesuai"); expect(q("hp-md-ditahan")).toBeNull();
  await klik("hp-md-handfeel-sesuai"); await klik("hp-md-simpan");
  expect(kirim[0][1]).toMatchObject({ part: "md_quality", color_result: "sesuai", handfeel_result: "sesuai" });
});

test("roll terakhir selesai → layar keputusan: hasil per roll, Terima dan Tahan di bawah", async () => {
  dok = spk({ lines: [roll(1, { qc_at: "x", inspected_at: "x", grade_after: "A", points_snapshot: 3, decision: "terima" }), roll(2)], sampling: { part: "qc", checked: 1, total: 2, required: "••••", required_rolls: 2 }, status: "in_progress" });
  mockPost.mockResolvedValue({ data: {} });
  await bukaRoll(); await klik("hp-periksa-grade-C"); await klik("hp-periksa-putusan-tolak"); await klik("hp-periksa-simpan");
  expect(teks("hp-putus-roll")).toContain("grade A, 3 poin"); expect(teks("hp-putus-sebagian")).toContain("RL-2"); expect(teks("hp-putus-bawah")).toBe("TahanTerima");
  await klik("hp-putus-terima");
  expect(mockPost.mock.calls.pop().slice(0, 2)).toEqual(["/api/inspections/s1/finish", expect.objectContaining({ decision: "terima_sebagian" })]);
});

test("SPK yang rollnya sudah cukup diperiksa bisa diputuskan saat dibuka lagi; yang belum cukup hanya bisa dilanjutkan", async () => {
  dok = spk({ lines: [roll(1, { qc_at: "x", inspected_at: "x", decision: "terima" }), roll(2, { qc_at: "x", inspected_at: "x", decision: "terima" })], sampling: { part: "qc", checked: 2, total: 2, required: "••••", required_rolls: 2 }, status: "in_progress" });
  await pasang(qc, { initialTab: "spk" }); await klik("hp-spk-INS-1-buka"); expect(teks("hp-spk-bawah")).toBe("Putuskan"); await klik("hp-spk-putuskan"); expect(q("hp-putus")).toBeTruthy(); await lepas();
  dok = spk({ lines: [roll(1, { qc_at: "x", inspected_at: "x", decision: "terima" }), roll(2)], sampling: { part: "qc", checked: 1, total: 2, required: "••••", required_rolls: 2 }, status: "in_progress" });
  await pasang(qc, { initialTab: "spk" }); await klik("hp-spk-INS-1-buka"); expect(teks("hp-spk-bawah")).toBe("Lanjut periksa");
});

test("semua roll tidak lolos: satu ketukan menahan, alasannya diminta, dan tidak ada pilihan Terima", async () => {
  dok = spk({ lines: [roll(1, { qc_at: "x", inspected_at: "x", decision: "tolak" }), roll(2)], sampling: { part: "qc", checked: 1, total: 2, required: "••••", required_rolls: 2 }, status: "in_progress" });
  mockPost.mockResolvedValue({ data: {} });
  await bukaRoll(); await klik("hp-periksa-grade-C"); await klik("hp-periksa-putusan-tolak"); await klik("hp-periksa-simpan");
  expect(q("hp-putus-terima")).toBeNull(); await klik("hp-putus-tolak-kirim");
  expect(mockPost.mock.calls.pop().slice(0, 2)).toEqual(["/api/inspections/s1/finish", expect.objectContaining({ decision: "tolak", remark: "warna belang di tepi" })]);
});

test("tugas saya lebih dulu; kosong menunjuk yang belum ditugaskan; ambil tugas hanya bila diizinkan pengaturan", async () => {
  dok = spk({ status: "draft", assigned_to: "", assigned_name: "" });
  jawab["/api/inspections"] = (c) => (c.params.status === "draft" ? { items: [dok], total: 1 } : { items: [], total: 0 });
  await pasang(qc, { initialTab: "spk" });
  expect(mockGet.mock.calls.find(([u]) => u === "/api/inspections")[1].params).toMatchObject({ assigned_to: "u1" });
  await klik("hp-spk-daftar-kosong-action"); await klik("hp-spk-INS-1-buka");
  expect(q("hp-spk-ambil")).toBeNull(); expect(teks("hp-spk-penugasan")).toContain("Manajer memilih petugasnya"); expect(q("hp-spk-periksa")).toBeNull();
  await lepas(); meta = { ...META, policy: { ...META.policy, petugas_ambil_sendiri: true } }; mockPost.mockResolvedValue({ data: { ...dok, status: "assigned", updated_at: "9" } });
  await pasang(qc, { initialTab: "spk" }); await klik("hp-spk-saring-belum"); await klik("hp-spk-INS-1-buka"); await klik("hp-spk-ambil");
  expect(mockPost.mock.calls[0][0]).toBe("/api/inspections/s1/ambil"); expect(q("hp-spk-periksa")).not.toBeNull();
});

test("Kedatangan: Periksa membuka SPK cacat yang ada, atau membuatnya sekali lalu langsung ke roll pertama", async () => {
  jawab["/api/inbound/qc/queue"] = () => [{ id: "t1", product_name: "Katun", supplier_name: "PT Tekstil", po_number: "PO-7", received_qty: 100, unit: "yard", entity_id: "ent_ksc", qc_spk: null, inspection: null }];
  mockPost.mockResolvedValue({ data: dok });
  await pasang(qc); expect(teks("hp-kedatangan-t1")).toContain("Cacat 4 poin: belum mulai");
  await klik("hp-kedatangan-periksa-t1");
  expect(mockPost.mock.calls.map((c) => [c[0], c[1]])).toEqual([["/api/inspections/qc-4point", { task_id: "t1", hanya_pertama: true }]]); expect(teks("hp-periksa-urut")).toBe("Roll 1 dari 2");
});

test("masuk dari HP: pemeriksa mutu langsung di aplikasinya; akun lain yang membuka SPK inspeksi tetap di layar bersama", async () => {
  const Layar = ({ user }) => <p data-testid="tampil">{String(useTampilanHp({ user, rolesVersion: 1, activeView: "inspections", activeNavId: "quality-hub", handleNavSelect: () => {} }).tampilApp)}</p>;
  const tampil = async (user) => { setAccessContext(user); host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(<Layar user={user} />); }); const t = teks("tampil"); await lepas(); return t; };
  expect(await tampil(qc)).toBe("true"); expect(await tampil(md)).toBe("true"); expect(await tampil({ ...qc, id: "u3", role: "manager", permissions: { inspection: ["*"], qc: ["*"] } })).toBe("false");
});

// ── Putaran 2: dua petugas memeriksa roll yang sama ──────────────────────────────────────────────────────────────────
const BUDI = { part: "qc", at: "2026-12-24T03:00:00Z", by: "Budi", grade: "BS", points: 36, decision: "tolak", defects: [{ point_value: 4, count: 9 }], remark: "Sobek panjang", photos: [{ id: "att_b", ref: "fb", filename: "b.jpg", content_type: "image/jpeg" }] };
/** Budi menyimpan lebih dulu; server menolak kiriman yang belum melihat hasilnya. */
const budiMenyimpan = () => {
  dok = { ...dok, updated_at: "50", status: "in_progress", lines: dok.lines.map((l) => (l.id === "l1" ? { ...l, qc_at: BUDI.at, qc_by: "Budi", inspected_at: BUDI.at, grade_after: "BS", points_snapshot: 36, decision: "tolak", defects: BUDI.defects, qc_remark: BUDI.remark, qc_photos: BUDI.photos } : l)) };
  const asli = http.defaults.adapter;
  http.defaults.adapter = async (c) => {
    if (!putus && !(JSON.parse(c.data).seen || []).includes(BUDI.at)) { const e = new Error("409"); e.response = { status: 409, headers: {}, data: { detail: { code: "BARIS_BERUBAH", message: "RL-1 sudah diperiksa Budi sesudah Anda mulai mengisi.", tercatat: BUDI } } }; throw e; }
    return asli(c);
  };
};
const isiTanpaSinyal = async () => { await bukaRoll(); putus = true; await klik("hp-poin-1-tambah"); await klik("hp-periksa-grade-A"); await klik("hp-periksa-simpan"); await klik("mobile-sub-back"); };
const tersambung = async () => { putus = false; await act(async () => { window.dispatchEvent(new Event("online")); }); await tunggu(); };

test("hasil lama dari antrean tidak menimpa hasil petugas lain: roll bertanda Perlu diperiksa ulang dengan kedua hasil", async () => {
  await isiTanpaSinyal(); expect(pending()[0].data.seen).toEqual([]);
  budiMenyimpan(); await tersambung();
  expect(kirim).toHaveLength(0); expect(pending()).toHaveLength(1); expect(teks("hp-roll-RL-1")).toContain("Perlu diperiksa ulang"); expect(teks("mw-offline-status")).toContain("perlu diperiksa ulang");
  await klik("hp-roll-RL-1"); const banding = teks("hp-dua-hasil");
  ["Hasil Anda", "Budi", "BS", "9 cacat, 36 poin", "Tidak lolos", "Sobek panjang"].forEach((k) => expect(banding).toContain(k));
  expect(q("hp-dua-hasil-foto-lain-0").dataset.url).toBe("/api/inspections/s1/lines/l1/photos/att_b"); expect(teks("hp-periksa-bawah")).toBe("Bandingkan dan pilih hasilnya");
  expect(q("hp-dua-hasil-foto-saya-0")).toBeNull();   // foto Budi bukan foto saya
  await klik("hp-periksa-lihat-beda"); expect(kirim).toHaveLength(0);   // tombol bawah hanya menggulir ke pembandingnya
  await klik("hp-periksa-pakai-saya"); expect(kirim).toHaveLength(0);     // pembanding baru muncul: ketukan yang terlanjur tidak menimpa
  await tunggu(650); await klik("hp-periksa-pakai-saya");
  expect(kirim).toHaveLength(1); expect(kirim[0][1]).toMatchObject({ grade: "A", photos: [], seen: expect.arrayContaining([BUDI.at]) }); expect(pending()).toHaveLength(0);
});

test("memilih hasil yang tercatat: isian sendiri dilepas, tidak ada yang dikirim", async () => {
  await isiTanpaSinyal(); budiMenyimpan(); await tersambung();
  await klik("hp-roll-RL-1"); await tunggu(650);
  mockTanya.mockResolvedValueOnce(false); await klik("hp-periksa-pakai-tercatat"); expect(pending()).toHaveLength(1);   // batal: hasil sendiri tetap ada
  await klik("hp-periksa-pakai-tercatat");
  expect(kirim).toHaveLength(0); expect(pending()).toHaveLength(0); expect(localStorage.getItem("kn_qc_draf:u1:l1:qc")).toBeNull();
});

test("daftar antrean ikut menunjukkan kedua hasil dan pilihannya, bukan sekadar Kirim lagi", async () => {
  await isiTanpaSinyal(); budiMenyimpan(); await tersambung(); const [it] = pending();
  await klik("mw-offline-lihat"); expect(q(`antrean-ulang-${it.key}`)).toBeNull(); expect(teks(`antrean-label-${it.key}`)).toBe("Perlu diperiksa ulang");
  await klik(`antrean-buka-${it.key}`); expect(teks("hp-dua-hasil")).toContain("Budi"); await tunggu(650); await klik("antrean-pakai-saya");
  expect(kirim[0][1]).toMatchObject({ grade: "A", photos: [], seen: [BUDI.at] }); expect(pending()).toHaveLength(0);
});

test("foto sendiri yang masih di HP ikut tampil di perbandingan", async () => {
  await bukaRoll(); putus = true; await foto("hp-foto-ambil", ["c1.jpg"]); await klik("hp-periksa-grade-A"); await klik("hp-periksa-simpan"); await klik("mobile-sub-back");
  budiMenyimpan(); await tersambung(); await klik("hp-roll-RL-1"); await tunggu(50);
  expect(q("hp-dua-hasil-foto-saya-0").tagName).toBe("IMG");
});

test("ada sinyal: hasil orang lain yang muncul selagi mengisi langsung ditunjukkan; form yang belum disentuh ikut berganti", async () => {
  await bukaRoll(); await klik("hp-periksa-grade-A"); budiMenyimpan(); await klik("hp-periksa-simpan");
  expect(q("hp-periksa-galat")).toBeNull(); expect(teks("hp-dua-hasil")).toContain("Budi"); expect(kirim).toHaveLength(0);
});

test("jawaban server hilang lalu isiannya diperbaiki: kunci kiriman lama ikut disebut, jadi hasil sendiri tidak dianggap milik orang lain", async () => {
  await bukaRoll(); await klik("hp-periksa-grade-A"); const asli = http.defaults.adapter; let lama = "";
  http.defaults.adapter = async (c) => { lama = c.headers.get("Idempotency-Key"); const e = new Error("x"); e.response = { status: 502, data: {}, headers: {} }; throw e; };
  await klik("hp-periksa-simpan"); http.defaults.adapter = asli; await klik("hp-periksa-grade-B"); await klik("hp-periksa-simpan");
  expect(kirim[0][1]).toMatchObject({ grade: "B", seen: [lama] });
});

test("total poin dan usulan grade dibaca ulang sendiri begitu tersambung", async () => {
  const asli = mockGet.getMockImplementation(); let mati = true;
  mockGet.mockImplementation((u, c) => (mati && /usulan-grade$/.test(u) ? Promise.reject(new Error("x")) : asli(u, c)));
  await bukaRoll(); await klik("hp-poin-4-tambah"); await tunggu(400); expect(q("hp-periksa-tanpa-sinyal")).not.toBeNull();
  mati = false; await act(async () => { window.dispatchEvent(new Event("online")); }); await tunggu(400);
  expect(q("hp-periksa-tanpa-sinyal")).toBeNull(); expect(teks("hp-periksa-total")).toBe("Total 4 poin");
});

test("jenis dan letak cacat: boleh kosong, satu cacat dirinci tanpa mengubah jumlahnya", async () => {
  meta = { ...META, defect_codes: [{ code: "KO", label: "Kotor" }, { code: "BL", label: "" }], policy: { ...META.policy, inspection_points: { interval_yard: 15 } } };
  await bukaRoll(); expect(q("hp-cacat-rinci")).toBeNull();
  await klik("hp-poin-2-tambah"); await klik("hp-poin-2-tambah"); await klik("hp-poin-4-tambah"); await klik("hp-cacat-rinci");
  expect(document.querySelectorAll('[data-testid^="hp-cacat-baris-"]')).toHaveLength(3);
  await klik("hp-cacat-baris-1"); await klik("hp-cacat-kode-KO");
  const letak = q("hp-cacat-letak"); await act(async () => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(letak, "32,5"); letak.dispatchEvent(new Event("input", { bubbles: true })); }); await tunggu();
  expect(teks("hp-cacat-baris-1")).toContain("KO · Kotor, yard 32,5"); await klik("mobile-sub-back");
  expect(teks("hp-poin-2-angka")).toBe("2"); expect(teks("hp-cacat-rinci")).toContain("1 dari 3");
  await klik("hp-periksa-grade-A"); await klik("hp-periksa-simpan");
  expect(kirim[0][1].defects).toEqual(expect.arrayContaining([{ point_value: 2, count: 1 }, { point_value: 2, count: 1, code: "KO", at_yard: 32.5 }, { point_value: 4, count: 1 }]));
});

test("roll dibuka dari SPK: layarnya mulai dari atas, bukan dari tempat gulir daftar SPK", async () => {
  Element.prototype.scrollTo = function gulir(_x, y) { this.scrollTop = y; };
  await pasang(qc, { initialTab: "spk" }); const layar = document.querySelector(".m-main"); layar.scrollTop = 300;
  await klik("hp-spk-INS-1-buka"); await tunggu(80); expect(layar.scrollTop).toBe(0);
  await klik("hp-spk-periksa"); await tunggu(80); expect(layar.scrollTop).toBe(0);
});

// ── Putaran 3: yang dilihat di pembanding = yang tersimpan ───────────────────────────────────────────────────────────
test("hasil sendiri menggantikan utuh: tidak ada catatan, putusan, yard per grade, atau foto Budi yang ikut dikirim", async () => {
  await isiTanpaSinyal(); budiMenyimpan(); await tersambung(); await klik("hp-roll-RL-1"); await tunggu(650); await klik("hp-periksa-pakai-saya");
  const { seen, part, photos, ...isi } = kirim[0][1];
  expect(Object.keys(isi).sort()).toEqual(ISIAN.qc.map((x) => x.key).sort());
  expect(isi).toMatchObject({ grade: "A", decision: "terima", remark: "", yard_split: {}, repair_note: "", defects: [{ point_value: 1, count: 1 }] }); expect(photos).toEqual([]);
});

test("hasil lain masuk selagi layar tergulir: dibawa ke pembanding, tombol bawah tidak pernah berubah menjadi tombol timpa", async () => {
  await bukaRoll(); await klik("hp-periksa-grade-A"); const gulir = jest.fn(); Element.prototype.scrollIntoView = gulir;
  budiMenyimpan(); await klik("hp-periksa-simpan"); expect(gulir).toHaveBeenCalledTimes(1);
  await klik("hp-periksa-lihat-beda"); expect(gulir).toHaveBeenCalledTimes(1);   // ketukan kedua yang terlanjur jatuh tidak menggeser pembandingnya
  await tunggu(650); await klik("hp-periksa-lihat-beda"); expect(gulir).toHaveBeenCalledTimes(2); expect(kirim).toHaveLength(0);
});

test("bentrok dengan hasil sendiri dari layar lain tidak menyebut nama petugas itu sebagai orang lain", async () => {
  await bukaRoll(); await klik("hp-periksa-grade-A");
  http.defaults.adapter = async () => { const e = new Error("409"); e.response = { status: 409, headers: {}, data: { detail: { code: "BARIS_BERUBAH", message: "x", tercatat: { ...BUDI, by: "Mulyadi", sendiri: true } } } }; throw e; };
  await klik("hp-periksa-simpan"); expect(teks("hp-dua-hasil")).toContain("Anda sudah memeriksa roll ini dari layar lain"); expect(teks("hp-dua-hasil")).not.toContain("Mulyadi");
});

test("roll yang ditahan: layar menyebut tahanannya tidak ikut lepas dan siapa yang bisa melepas", async () => {
  meta = { ...META, pelepas_tahanan: { qc_4point: ["Kepala Gudang", "Manajer"] } }; dok = spk({ lines: [roll(1, { hold: true }), roll(2)] });
  await bukaRoll(); expect(teks("hp-periksa-tahanan")).toBe("Roll ini sedang ditahan. Mengganti hasil tidak melepas tahanannya. Yang bisa melepas: Kepala Gudang atau Manajer, dengan alasan.");
});

test("isian tanpa kotak di HP disebut dan bisa dikosongkan", async () => {
  dok = spk({ lines: [roll(1, { yard_split: { A: 40, B: 10 }, repair_note: "tambal" }), roll(2)] });
  await bukaRoll(); expect(teks("hp-periksa-ikut")).toContain("yard per grade A 40 yard, B 10 yard; perbaikan tambal");
  await klik("hp-periksa-ikut-kosongkan"); expect(q("hp-periksa-ikut")).toBeNull(); await klik("hp-periksa-grade-A"); await klik("hp-periksa-simpan");
  expect(kirim[0][1]).toMatchObject({ yard_split: {}, repair_note: "" });
});

test("urutan rincian cacat tidak bergeser: dirinci, disimpan, lalu dibuka lagi", () => {
  const awal = [{ point_value: 1, count: 2 }, { point_value: 2, count: 3 }];
  const satuan = urai(awal); satuan[3] = { ...satuan[3], code: "KO", at_yard: 32.5 };
  const simpan = gabung(satuan); expect(urai(simpan)).toEqual(satuan); expect(simpan).toHaveLength(4);
  const tambah = urai(ubahCacat(simpan, 2, 1)); expect(tambah.slice(0, satuan.length)).toEqual(satuan); expect(tambah).toHaveLength(6);
  expect(urai(ubahCacat(ubahCacat(simpan, 2, 1), 2, -1))).toEqual(satuan);
});

// ── Putaran 4 ────────────────────────────────────────────────────────────────────────────────────────────────────────
const bukaRollSatu = async () => { await pasang(qc, { initialTab: "spk" }); await klik("hp-spk-INS-1-buka"); await klik("hp-roll-RL-1"); };
test("Pakai hasil saya tertahan karena grade kosong: isian grade dibawa ke layar, pesannya di situ, dan hilang begitu dipilih", async () => {
  await bukaRoll(); await klik("hp-poin-1-tambah"); budiMenyimpan(); await lepas(); await bukaRollSatu(); await tunggu(650);
  const gulir = []; Element.prototype.scrollIntoView = function ke() { gulir.push(this.dataset.testid); };
  await klik("hp-periksa-pakai-saya"); expect(kirim).toHaveLength(0);
  expect(gulir).toEqual(["hp-periksa-galat"]); expect(q("hp-periksa-galat").parentElement.contains(q("hp-periksa-grade-A"))).toBe(true); expect(teks("hp-periksa-galat")).toBe("Pilih grade roll dulu.");
  await klik("hp-periksa-pakai-saya"); expect(gulir).toHaveLength(2);
  await klik("hp-periksa-grade-A"); expect(q("hp-periksa-galat")).toBeNull();
  await klik("hp-periksa-pakai-saya"); expect(kirim[0][1]).toMatchObject({ grade: "A", seen: expect.arrayContaining([BUDI.at]) });
});

test("MD Quality: handfeel yang belum dipilih disebut di isiannya", async () => {
  meta = { ...META, can_qc: false, can_qc_release: false, can_md_quality: true, can_md_quality_decide: true };
  dok = spk({ kind: "po_receipt", md_only: true, sampling: { part: "md_quality", checked: 0, total: 2, required: "••••", required_rolls: 2 } });
  await bukaRoll(md); const gulir = []; Element.prototype.scrollIntoView = function ke() { gulir.push(this.dataset.testid); };
  await klik("hp-md-warna-sesuai"); await klik("hp-md-simpan"); expect(kirim).toHaveLength(0);
  expect(gulir).toEqual(["hp-md-galat"]); expect(teks("hp-md-galat")).toBe("Pilih hasil handfeel dulu."); expect(q("hp-md-galat").parentElement.contains(q("hp-md-handfeel-sesuai"))).toBe(true);
});

test("draf HP versi lama belum menyebut hasil yang dilihatnya: isiannya tetap ada dan dibandingkan dengan yang tercatat", async () => {
  const isi = { ...isianAwal(roll(1), "qc"), cacat: [{ point_value: 2, count: 3 }], grade: "B", catatan: "Isian lama" };
  localStorage.setItem("kn_qc_draf:u1:l1:qc", JSON.stringify({ isi })); budiMenyimpan();
  await bukaRollSatu(); const banding = teks("hp-dua-hasil"); ["Isian lama", "3 cacat, 6 poin", "Budi", "36 poin"].forEach((k) => expect(banding).toContain(k));
  await tunggu(650); await klik("hp-periksa-pakai-saya"); expect(kirim[0][1]).toMatchObject({ grade: "B", remark: "Isian lama", seen: [BUDI.at] });
});

test("kode cacat berapa pun panjangnya yang diterima Pengaturan bisa dipilih di HP", async () => {
  meta = { ...META, defect_codes: [{ code: "KOTOR", label: "" }, { code: "C1", label: "Coretan" }] };
  await bukaRoll(); await klik("hp-poin-4-tambah"); await klik("hp-cacat-rinci"); await klik("hp-cacat-baris-1"); await klik("hp-cacat-kode-C1");
  expect(teks("hp-cacat-baris-1")).toContain("C1 · Coretan"); await klik("mobile-sub-back"); await klik("hp-periksa-grade-A"); await klik("hp-periksa-simpan");
  expect(kirim[0][1].defects).toEqual([{ point_value: 4, count: 1, code: "C1" }]);
});
