// G7-L6 — Pengaturan › Sistem dan Dokumen & Notifikasi: pengingat, catatan audit, kamus aturan kain, impor data awal,
// surat jalan dibaca otomatis. Kepala tabel tetap ada saat kosong, klik baris membuka rincian, isian ditanya sebelum dibuang,
// dan saringan yang tidak menemukan apa-apa tidak ditulis "belum ada".
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
const mockKirim = jest.fn();
const mockTanya = jest.fn();
jest.mock("../../../services/apiClient", () => ({
  __esModule: true, API: "/api", BACKEND_URL: "",
  default: { get: (...a) => mockGet(...a), post: (...a) => mockKirim("post", ...a), put: (...a) => mockKirim("put", ...a),
    patch: (...a) => mockKirim("patch", ...a), delete: (...a) => mockKirim("delete", ...a), defaults: { headers: { common: {} } } },
  setAuthToken: () => {}, setActiveEntity: () => {}, setLocationScope: () => {},
}));
jest.mock("../../../components/KNSelect", () => {
  const S = (p) => (
    <select data-testid={p["data-testid"]} value={p.value ?? ""} disabled={p.disabled} onChange={(e) => p.onValueChange?.(e.target.value)}>
      {(p.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: S, KNSelect: S };
});
jest.mock("../../../services/confirmService", () => ({ askConfirm: (...a) => mockTanya(...a), askReason: (...a) => mockTanya(...a) }));

/* eslint-disable import/first */
import AdminAuditList, { auditChanges, gabungLabel } from "../AdminAuditList";
import { catatanLayak, EnumList, TransitionList } from "../domain/DomainRegistryParts";
import { JobTable, keadaanMesin, RunTable } from "../scheduler/SchedulerParts";
import ClientDatasetImportView from "../../settings/masters/ClientDatasetImportView";
import GrnProfilesPanel from "../../wms/grn/GrnProfilesPanel";
import { EntityScopeProvider } from "../../../context/EntityScopeContext";
/* eslint-enable import/first */

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = () => {};
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const flush = async (n = 8) => { for (let i = 0; i < n; i += 1) await act(async () => {}); };
const click = async (id) => { const el = q(id); if (!el) throw new Error(`tidak ada: ${id}`); await act(async () => { el.click(); }); await flush(); };
const isi = async (id, nilai) => {
  const el = q(id);
  const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement : el.tagName === "SELECT" ? HTMLSelectElement : HTMLInputElement;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto.prototype, "value").set.call(el, nilai);
    el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
  });
  await flush(3);
};
const kepala = (id) => [...(q(id)?.querySelectorAll("th") || [])].map((t) => t.textContent);
let akar = null;
async function pasang(el, peta = {}) {
  mockGet.mockImplementation((url, cfg) => {
    const k = Object.keys(peta).sort((a, b) => b.length - a.length).find((x) => String(url).startsWith(`/api${x}`));
    const v = k ? peta[k] : [];
    return Promise.resolve({ data: typeof v === "function" ? v(cfg?.params || {}, url) : v });
  });
  const host = document.createElement("div");
  document.body.appendChild(host);
  akar = createRoot(host);
  await act(async () => { akar.render(<EntityScopeProvider selectedEntity="ent_ksc" entities={[]} canSwitch>{el}</EntityScopeProvider>); });
  await flush();
}
const lepas = async () => { if (akar) await act(async () => { akar.unmount(); }); akar = null; document.body.innerHTML = ""; };
beforeEach(() => { mockTanya.mockResolvedValue(false); mockKirim.mockResolvedValue({ data: {} }); });
afterEach(async () => { await lepas(); mockGet.mockReset(); mockKirim.mockReset(); mockTanya.mockReset(); });

describe("Catatan audit", () => {
  const LOG = { id: "a1", timestamp: "2026-12-01T03:00:00Z", actor: "admin@kainnusantara.id", action: "update", entity_type: "customer",
    doc_number: "Toko Jaya", before: { name: "Toko Jaya", status: "active" }, after: { name: "Toko Jaya Abadi", status: "active" }, scope_entity_id: "ent_ksc", scope_entity_name: "KSC" };
  const jawab = (items) => (p) => ({ items, total: items.length, page: 1, page_size: 50, pilihan: p.pilihan ? { actor: ["admin@kainnusantara.id"], entity_type: ["customer"], action: ["update"] } : undefined });

  test("kosong: kepala tabel tetap ada; disaring tanpa hasil: dikatakan tidak ada yang cocok, bukan 'belum ada'", async () => {
    await pasang(<AdminAuditList />, { "/audit-logs": jawab([]) });
    expect(kepala("audit-tabel")).toEqual(expect.arrayContaining(["Waktu", "Pelaku", "Kejadian", "Data", "PT"]));
    expect(q("audit-empty").textContent).toBe("Belum ada catatan untuk PT ini.");
    await isi("audit-actor-filter", "admin@kainnusantara.id");
    expect(q("audit-empty")).toBeNull();
    expect(q("audit-tabel").parentElement.textContent).toContain("yang cocok dengan saringan");
  });

  test("saringan dikirim ke server; klik baris menampilkan isi sebelum dan sesudah", async () => {
    await pasang(<AdminAuditList />, { "/audit-logs": jawab([LOG]) });
    await isi("audit-actor-filter", "admin@kainnusantara.id");
    expect(mockGet.mock.calls.some(([, c]) => c?.params?.actor === "admin@kainnusantara.id" && c.params.page === 1)).toBe(true);
    await click("audit-row-a1");
    expect(q("audit-rincian-ubah").textContent).toContain("Toko Jaya menjadi Toko Jaya Abadi");
  });

  test("hanya isian yang berubah yang ditulis; pilihan berlabel sama digabung", () => {
    expect(auditChanges(LOG)).toEqual([["Nama", "Toko Jaya", "Toko Jaya Abadi"]]);
    expect(gabungLabel(["b", "a", "c"], (k) => (k === "c" ? "Lain" : "Sama"))).toEqual([{ key: "c", label: "Lain" }, { key: "b,a", label: "Sama" }]);
  });
});

describe("Pengingat otomatis", () => {
  const PERMS = { view: true, run: true, configure: true };
  const JOB = { id: "j1", label: "Pengingat jatuh tempo", description: "Faktur lewat jatuh tempo.", schedule_label: "Tiap hari 07:00", enabled: true,
    schedule: { type: "daily", hour: 7, minute: 0 }, recipients: "Finance", last_status: "failed", last_error: "Koneksi putus", next_run: null };
  const Tabel = (p) => <JobTable jobs={[JOB]} loading={false} status={{ engine_alive: false }} perms={PERMS} busyId="" onRun={p.onRun || jest.fn()} onPatch={jest.fn()} saring={p.saring || ""} onSaring={jest.fn()} />;

  test("mesin yang mati ditulis apa adanya beserta akibatnya, dan 'jalan berikutnya' tidak menjanjikan jam", async () => {
    const m = keadaanMesin({ engine_alive: false, running: true });
    expect(m.hidup).toBe(false);
    expect(m.teks).toContain("Tidak ada pengingat yang terkirim sesuai jadwal");
    expect(keadaanMesin({ engine_alive: true, last_auto_run_at: "2026-12-01T00:00:00Z" })).toMatchObject({ hidup: true });
    await pasang(<Tabel />);
    await click("job-row-j1");
    expect(q("job-detail-next").textContent).toBe("Mesin pengingat tidak berjalan");
    expect(q("job-detail-panel").textContent).toContain("Koneksi putus");
  });

  test("tombol Jalankan di baris tidak ikut membuka rincian; kosong tetap berkepala", async () => {
    const onRun = jest.fn();
    await pasang(<Tabel onRun={onRun} />);
    await click("job-run-j1");
    expect(onRun).toHaveBeenCalledWith("j1");
    expect(q("job-detail-panel")).toBeNull();
    await lepas();
    await pasang(<RunTable runs={[]} loading={false} jobs={[JOB]} jobId="" onJob={jest.fn()} saring="" onSaring={jest.fn()} batas={80} />);
    expect(kepala("run-table")).toEqual(expect.arrayContaining(["Waktu", "Pengingat", "Hasil"]));
  });
});

describe("Kamus aturan kain", () => {
  test("satu baris satu aturan; daftar pilihan membuka semua isinya", async () => {
    await pasang(<><TransitionList transitions={[{ from_stage: "grey", process_type: "celup", to_stage: "finished" }]} labelOf={(j, v) => ({ grey: "Grey", celup: "Celup", finished: "Kain jadi" }[v] || v)} />
      <EnumList enums={{ stage: { label: "Tahap", in_use: true, values: [{ value: "grey", label: "Grey" }, { value: "pfd", label: "PFD" }] } }} /></>);
    expect(q("domain-transition-matrix").textContent).toContain("Kain jadi");
    await click("enum-card-stage");
    expect(q("domain-enum-rincian").textContent).toContain("PFD");
  });

  test("catatan yang masih memuat nama kolom tidak ditampilkan", () => {
    expect(catatanLayak("Dipakai saat pesanan makloon dibuat.")).toBe("Dipakai saat pesanan makloon dibuat.");
    expect(catatanLayak("lihat need_status pada PR")).toBe("");
  });
});

describe("Impor data awal", () => {
  const BATCH = { id: "b1", filename: "artikel.csv", status: "committed", created_at: "2026-12-01T03:00:00Z", created_by: "Admin", summary: { rows: 3, ok: 2, same: 0, error: 1, templates: 1, products: 1, supplier_items: 0 } };
  test("tiga langkah, berlaku untuk semua PT ditulis di depan, riwayat dibuka dengan klik", async () => {
    await pasang(<ClientDatasetImportView />, { "/client-dataset/batches": [] });
    expect(kepala("cds-batches")).toEqual(expect.arrayContaining(["Waktu", "File", "Keadaan"]));
    expect(q("cds-berlaku").textContent).toContain("berlaku untuk semua PT");
    expect(q("cds-upload").disabled).toBe(true);
    await lepas();
    await pasang(<ClientDatasetImportView />, { "/client-dataset/batches": [BATCH] });
    await click("cds-batch-b1");
    expect(q("cds-rincian").textContent).toContain("3 baris: 2 diubah, 0 sudah sama, 1 ditolak");
    await click("cds-rollback-b1-rincian");
    expect(mockTanya).toHaveBeenCalledWith(expect.objectContaining({ title: "Batalkan impor ini?", danger: true }));
    expect(mockKirim).not.toHaveBeenCalled();
  });
});

describe("Penerimaan Barang — mitra yang dikenali", () => {
  const MITRA = { partner_id: "sup1", partner_name: "PT Pemasok", partner_type: "supplier", confirmed_count: 4, ocr_lines_total: 10, ocr_lines_corrected: 1, ocr_accuracy_pct: 90,
    active_locale: "id", format_notes: "", aliases: [], corrections: [], item_map: [], locale_votes: { id: 2, en: 0 }, locale_locked: false, last_grn_number: "KSC/GRN-00001" };
  test("kosong berkepala; klik baris = form; petunjuk yang belum disimpan ditanya dulu", async () => {
    await pasang(<GrnProfilesPanel />, { "/grn": [] });
    expect(kepala("grn-profile")).toEqual(expect.arrayContaining(["Mitra", "Ketepatan baca"]));
    await lepas();
    const peta = { "/grn/dn-profiles": [MITRA], "/goods-receipts/dn-profiles": [MITRA] };
    await pasang(<GrnProfilesPanel />, peta);
    await click("grn-profile-sup1");
    await isi("grn-profile-notes-sup1", "Jumlah ditulis dalam yard.");
    await click("grn-profile-form-close");
    expect(mockTanya).toHaveBeenCalledWith(expect.objectContaining({ title: "Buang isian?" }));
    expect(q("grn-profile-notes-sup1")).not.toBeNull();
  });
});
