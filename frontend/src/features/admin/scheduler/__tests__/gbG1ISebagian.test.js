// G1-I (X1-15) — tugas yang sebagian butirnya gagal tampil "Sebagian gagal", bukan "Berhasil" atau "Belum pernah jalan".
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { JobTable, RunStatusBadge, RunTable } from "../SchedulerParts";

jest.mock("../../../../components/KNSelect", () => () => null);
jest.mock("../../../../hooks/useListSearch", () => (rows) => ({ shown: rows, pageRows: rows, q: "", setQ: () => {}, pager: null }));
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, default: {}, API: "/api" }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function pasang(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  await act(async () => { createRoot(host).render(el); });
  return host;
}

const JALAN = { id: "r1", job_label: "Peringatan Anggaran", status: "sebagian", trigger: "auto", created: 2, gagal: 1,
  detail: "3 baris anggaran mendekati batas, 1 PT gagal dihitung" };

test("lencana sebagian gagal", async () => {
  const host = await pasang(<RunStatusBadge status="sebagian" />);
  expect(host.textContent).toBe("Sebagian gagal");
});

test("riwayat memuat jumlah gagal, rinciannya memuat keterangan", async () => {
  const host = await pasang(<RunTable runs={[JALAN]} saring="" jobs={[]} jobId="" onJob={() => {}} onSaring={() => {}} batas={1} />);
  const baris = host.querySelector('[data-testid="run-row-r1"]');
  expect(baris.textContent).toContain("Sebagian gagal");
  await act(async () => { baris.click(); });
  const isi = document.querySelector('[data-testid="run-rincian"]').textContent;
  expect(isi).toContain("1 PT gagal dihitung");
  expect(isi).toMatch(/Gagal\s*1/);
});

test("saringan sebagian dan terakhir gagal ikut memuat yang gagal sebagian", async () => {
  const lulus = { ...JALAN, id: "r2", status: "success", gagal: 0 };
  const riwayat = await pasang(<RunTable runs={[JALAN, lulus]} saring="sebagian" jobs={[]} jobId="" onJob={() => {}} onSaring={() => {}} batas={2} />);
  expect(riwayat.querySelector('[data-testid="run-row-r1"]')).not.toBeNull();
  expect(riwayat.querySelector('[data-testid="run-row-r2"]')).toBeNull();
  const jobs = [{ id: "a", label: "A", enabled: true, last_status: "sebagian" }, { id: "b", label: "B", enabled: true, last_status: "success" }];
  const daftar = await pasang(<JobTable jobs={jobs} perms={{}} saring="gagal" onSaring={() => {}} onRun={() => {}} onPatch={() => {}} />);
  expect(daftar.querySelector('[data-testid="job-row-a"]')).not.toBeNull();
  expect(daftar.querySelector('[data-testid="job-row-b"]')).toBeNull();
});
