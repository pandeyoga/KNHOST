// G1-B (keputusan pemilik 23 Des) — printer tujuan bebas gudang, cetak ulang satu/beberapa roll, pindah printer, antrean HP.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import AntreanCetakModal from "../AntreanCetakModal";
import { CetakUlangButton } from "../CetakUlangDialog";
import KirimLabelQrButton from "../KirimLabelQr";
import PrintRfidDialog from "../PrintRfidDialog";
import { PrintJobDetail } from "../PrinterQueuePanel";
import RollJourneyPopup from "../../wms/RollJourneyPopup";
import { ReprintRollButton } from "../../mobile/MobileTaskActions";
import { setAccessContext } from "../../../config/roles";
import { queuedLabelText, sebutPrinter } from "../../../utils/labelQueue";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true,
  default: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), put: jest.fn(), patch: jest.fn(), delete: jest.fn(),
    defaults: { headers: { common: { "X-Entity-Id": "ent_ksc" } } } },
  API: "/api",
  setLocationScope: () => {},
}));
jest.mock("../../../services/live/liveClient", () => ({
  __esModule: true, liveClient: { status: "off", subscribe: () => () => {}, onStatus: () => () => {}, emit: () => {} },
}));
jest.mock("../../../components/KNSelect", () => ({
  __esModule: true,
  default: ({ value, onValueChange, options = [], disabled, ...p }) => (
    <select data-testid={p["data-testid"]} value={value} disabled={disabled} onChange={(e) => onValueChange(e.target.value)}>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>),
}));
jest.mock("../../../components/ExportMenu", () => () => null);
jest.mock("../../../hooks/useDomainEnums", () => ({
  __esModule: true, default: () => ({ options: () => [], labelOf: (_n, v) => v }),
}));

const ok = (data) => Promise.resolve({ data, headers: {} });
const PRINTER = [
  { id: "p1", nama: "CP30-01", lokasi: "Gudang Woven", gudang_sendiri: true, status: "siap", siap: true, status_label: "Siap", antrean_label: 0 },
  { id: "p2", nama: "CP30-02", lokasi: "Gudang Knitting", gudang_sendiri: false, status: "mati", siap: false, status_label: "Mati", antrean_label: 3 },
];
const ROLLS = [1, 2, 3].map((n) => ({ id: `r${n}`, roll_no: `RL-00${n}`, product_name: "Katun", lot: "7", qty: 50, unit: "yard",
  warehouse_id: "wh_k", epc_tail: n === 2 ? "" : `A${n}` }));
const TUJUAN = { count: 2, printers: PRINTER, dipilih: "p2" };

function layani(rute = {}) {
  mockGet.mockImplementation((url, cfg) => {
    const p = String(url).replace("/api", "");
    if (rute[p]) return typeof rute[p] === "function" ? rute[p](cfg) : ok(rute[p]);
    if (p === "/rfid/printers/tujuan") return ok(TUJUAN);
    if (p === "/rfid/label-dokumen") return ok({ source_label: "PO-0456", rolls: ROLLS, terpotong: false, batas: 500 });
    return ok({});
  });
  mockPost.mockImplementation((url, body) => {
    const p = String(url).replace("/api", "");
    if (rute[`POST ${p}`]) return rute[`POST ${p}`](body);
    if (p === "/rfid/print-jobs/ulang/preview") {
      return ok({ rows: body.roll_ids.map((id) => ({ roll_id: id, roll_no: id, aksi: id === "r2" ? "tag_baru" : "ganti", keterangan: "" })),
        jumlah: body.roll_ids.length, dilewati: 0, bisa_cetak: true, printer: {} });
    }
    if (p === "/rfid/print-jobs/ulang") {
      return ok({ jobs: [{ id: "j1", job_number: "PJ-9", item_count: body.roll_ids.length, target_device_name: "CP30-02" }],
        jumlah: body.roll_ids.length, dilewati: [], printer_warning: "Menunggu printer CP30-02 menyala." });
    }
    return ok({});
  });
}
let mounted = [];
async function tenang(ms = 0) {
  await act(async () => { await new Promise((r) => setTimeout(r, ms)); });
  for (let i = 0; i < 6; i += 1) await act(async () => {});
}
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(el); });
  await tenang();
  mounted.push({ host, root });
}
const $ = (tid) => document.querySelector(`[data-testid="${tid}"]`);
const klik = async (tid, ms = 0) => { await act(async () => { $(tid).click(); }); await tenang(ms); };
const isi = async (tid, v) => {
  const el = $(tid);
  const proto = el.tagName === "SELECT" ? HTMLSelectElement : el.tagName === "TEXTAREA" ? HTMLTextAreaElement : HTMLInputElement;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto.prototype, "value").set.call(el, v);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
  await tenang();
};
const kiriman = (path) => mockPost.mock.calls.filter(([u]) => u === `/api${path}`);

beforeEach(() => {
  mockGet.mockReset(); mockPost.mockReset(); layani();
  setAccessContext({ role: "warehouse", permissions: { wms: ["view", "scan", "print"] } });
});
afterEach(async () => { for (const m of mounted) { await act(async () => { m.root.unmount(); }); m.host.remove(); } mounted = []; });
afterAll(() => setAccessContext(null));

test("cetak ulang satu dari banyak roll: hanya roll yang dicentang, ke printer pilihan terakhir walau sedang mati", async () => {
  await mount(<CetakUlangButton source="grn:t1" />);
  await klik("cetak-ulang-buka");
  expect($("cetak-ulang-daftar").querySelectorAll("input:checked").length).toBe(0);   // banyak roll = dicentang sendiri
  expect($("cetak-ulang-kirim").disabled).toBe(true);
  const pilihan = [...$("cetak-ulang-printer-select").options].map((o) => o.textContent);
  expect(pilihan).toEqual(["CP30-01 · Gudang Woven · Siap", "CP30-02 · Gudang Knitting · Mati"]);
  expect($("cetak-ulang-printer-select").value).toBe("p2");
  expect($("cetak-ulang-printer-status").textContent).toContain("begitu printer menyala");
  await klik("cetak-ulang-pilih-r2", 300);
  expect($("cetak-ulang-kirim").textContent).toContain("Cetak ulang 1 label");
  await klik("cetak-ulang-kirim");
  const [[, body, cfg]] = kiriman("/rfid/print-jobs/ulang");
  expect(body).toEqual({ roll_ids: ["r2"], printer_id: "p2", reason_code: "damaged", note: "" });
  expect(cfg.headers["Idempotency-Key"]).toBeTruthy();
  expect($("cetak-ulang-hasil").textContent).toContain("1 label masuk antrean di printer CP30-02 (PJ-9)");
  expect($("cetak-ulang-menunggu").textContent).toContain("Menunggu printer CP30-02 menyala");
});

test("satu roll langsung tercentang; tekan dobel hanya mengirim sekali; Lainnya wajib ditulis alasannya", async () => {
  await mount(<CetakUlangButton rolls={[ROLLS[1]]} />);
  await klik("cetak-ulang-buka", 300);
  expect($("cetak-ulang-pilih-r2").checked).toBe(true);
  expect([...$("cetak-ulang-alasan").options].map((o) => o.textContent)).toEqual(["Label rusak", "Label hilang", "Salah tempel", "Lainnya"]);
  await isi("cetak-ulang-alasan", "other");
  expect($("cetak-ulang-kirim").disabled).toBe(true);
  await isi("cetak-ulang-catatan", "tulisan pudar");
  await act(async () => { $("cetak-ulang-kirim").click(); $("cetak-ulang-kirim").click(); });
  await tenang();
  expect(kiriman("/rfid/print-jobs/ulang").length).toBe(1);
  expect(kiriman("/rfid/print-jobs/ulang")[0][1]).toMatchObject({ reason_code: "other", note: "tulisan pudar" });
});

test("roll yang dilewati disebut sebabnya; gagal kirim tetap di dialog dengan pesan server", async () => {
  layani({
    "POST /rfid/print-jobs/ulang/preview": () => ok({ rows: [{ roll_id: "r1", aksi: "lewati", keterangan: "Label roll ini masih menunggu di PJ-7" }],
      jumlah: 0, dilewati: 1, bisa_cetak: false }),
  });
  await mount(<CetakUlangButton rolls={[ROLLS[0]]} />);
  await klik("cetak-ulang-buka", 300);
  expect($("cetak-ulang-sebab-r1").textContent).toContain("masih menunggu di PJ-7");
  expect($("cetak-ulang-kirim").disabled).toBe(true);
});

test("tanpa izin cetak tombolnya tidak ada", async () => {
  setAccessContext({ role: "sales", permissions: { wms: ["view"] } });
  await mount(<CetakUlangButton rolls={[ROLLS[0]]} />);
  expect($("cetak-ulang-buka")).toBeNull();
});

const JOB = { id: "j1", job_number: "PJ-9", kind: "rfid_tag", status: "queued", item_count: 1, warehouse_id: "wh_k", target_device_id: "p2",
  target_device_name: "CP30-02", printer: { state: "offline" }, printer_warning: "Menunggu printer CP30-02 menyala.", bisa_pindah: true,
  bisa_batal: true, items: [{ item_id: "i1", seq: 1, roll_no: "RL-001", status: "pending", epc: "E2801160" }] };

test("label menunggu bisa dipindah ke printer lain; pembuatnya bisa membatalkan tanpa izin persetujuan", async () => {
  layani({ "/rfid/print-jobs/j1": JOB });
  await mount(<PrintJobDetail jobId="j1" onClose={() => {}} />);
  expect($("print-job-target").textContent).toContain("CP30-02");
  expect($("print-job-cancel")).not.toBeNull();
  await klik("print-job-pindah");
  expect([...$("pindah-printer-pilih-select").options].map((o) => o.value)).toEqual(["p1"]);   // printer sekarang tidak ditawarkan
  await klik("pindah-printer-kirim");
  expect(kiriman("/rfid/print-jobs/j1/pindah-printer")[0][1]).toEqual({ printer_id: "p1" });
  expect($("pindah-printer")).toBeNull();
});

test("label yang sedang dicetak atau milik orang lain: tombol pindah dan batal tidak tampil", async () => {
  layani({ "/rfid/print-jobs/j1": { ...JOB, bisa_pindah: false, bisa_batal: false } });
  await mount(<PrintJobDetail jobId="j1" onClose={() => {}} />);
  expect($("print-job-pindah")).toBeNull();
  expect($("print-job-cancel")).toBeNull();
});

test("antrean di HP: yang belum selesai saja, dengan keterangan menunggu printer; tombolnya membuka rincian", async () => {
  layani({ "/rfid/printers/queue": { jobs: [{ ...JOB, counts: {} }, { id: "j2", job_number: "PJ-1", status: "printed", item_count: 1 }] },
    "/rfid/print-jobs/j1": JOB });
  await mount(<AntreanCetakModal onClose={() => {}} />);
  expect($("antrean-cetak-j2")).toBeNull();
  expect($("antrean-cetak-peringatan-j1").textContent).toContain("Menunggu printer CP30-02 menyala");
  await klik("antrean-cetak-buka-j1");
  expect($("print-job-pindah")).not.toBeNull();
});

test("label QR ke antrean: pilih printer dulu, lalu dikirim ke printer itu", async () => {
  layani({ "POST /rfid/print-jobs": (b) => ok({ job_number: "PJ-3", item_count: b.roll_ids.length, target_device_name: "CP30-01" }) });
  await mount(<KirimLabelQrButton rolls={ROLLS} source="lot:l1" testId="uji-queue" />);
  await klik("uji-queue");
  expect(mockGet.mock.calls.find(([u]) => u.endsWith("/printers/tujuan"))[1].params).toEqual({ warehouse_id: "wh_k", kind: "qr_label" });
  await isi("kirim-label-qr-printer-select", "p1");
  await klik("kirim-label-qr-kirim");
  expect(kiriman("/rfid/print-jobs")[0][1]).toEqual({ roll_ids: ["r1", "r2", "r3"], kind: "qr_label", source: "lot:l1", printer_id: "p1" });
  expect($("uji-queue-info").textContent).toBe("Antrean PJ-3 · 3 label menunggu di printer CP30-01.");
});

test("Cetak label RFID: pratinjau dan job memakai printer yang dipilih", async () => {
  layani({
    "POST /rfid/print-jobs/preview": (b) => ok({ kind: "rfid_tag", requested: 1, print_count: 1, new_epc: 1, write_epc: 0, can_create: true,
      rows: [{ roll_id: "r1", roll_no: "RL-001", action: "new_epc" }], print_roll_ids: ["r1"], skip_groups: [], queue: {},
      warehouse: { id: "wh_k", name: "Gudang Knitting" }, printer: { state: b.printer_id === "p1" ? "ready" : "offline", printers: [] } }),
    "POST /rfid/print-jobs": () => ok({ ...JOB, id: "j1" }), "/rfid/print-jobs/j1": JOB,
  });
  await mount(<PrintRfidDialog rollIds={["r1"]} source="po:1" onClose={() => {}} />);
  expect(kiriman("/rfid/print-jobs/preview").at(-1)[1].printer_id).toBe("p2");
  await isi("print-rfid-tujuan-select", "p1");
  expect(kiriman("/rfid/print-jobs/preview").at(-1)[1].printer_id).toBe("p1");
  await klik("print-rfid-confirm-btn");
  expect(kiriman("/rfid/print-jobs")[0][1]).toMatchObject({ roll_ids: ["r1"], kind: "rfid_tag", printer_id: "p1" });
});

test("rincian roll tanpa tag hidup: Cetak ulang label tetap bisa ditekan dan membuka dialognya", async () => {
  layani({ "/inventory/rolls/r2/journey-timeline": { roll: { id: "r2", roll_no: "RL-002", product_name: "Katun", epc_tail: "", warehouse_id: "wh_k", unit: "yard",
    length_remaining: 20, status: "available", hold: {} }, documents: [], events: [], can_correct: false, can_reprint: true } });
  await mount(<RollJourneyPopup rollId="r2" onClose={() => {}} />);
  expect($("roll-journey-reprint").disabled).toBe(false);
  await klik("roll-journey-reprint", 300);
  expect($("cetak-ulang-pilih-r2").checked).toBe(true);
});

test("kartu barang masuk di HP membuka daftar roll dokumen yang sama dengan komputer", async () => {
  await mount(<ReprintRollButton task={{ id: "t1", product_name: "Katun", status: "qc_check", received_qty: 50 }} />);
  await klik("mw-reprint-t1");
  expect(mockGet.mock.calls.find(([u]) => u.endsWith("/label-dokumen"))[1].params).toEqual({ source: "grn:t1" });
  expect($("cetak-ulang-daftar").querySelectorAll("li").length).toBe(3);
});

test("kalimat antrean menyebut nama printer tanpa kata printer dobel", () => {
  expect(sebutPrinter("CP30-02")).toBe("printer CP30-02");
  expect(sebutPrinter("Printer Woven")).toBe("Printer Woven");
  expect(queuedLabelText({ job_number: "PJ1", item_count: 2, target_device_name: "Printer Woven" }))
    .toBe("Antrean PJ1 · 2 label menunggu di Printer Woven.");
});
