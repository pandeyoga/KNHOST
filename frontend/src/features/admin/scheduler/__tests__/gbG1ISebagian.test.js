// G1-I (X1-15) — tugas yang sebagian butirnya gagal tampil "Sebagian gagal", bukan "Sukses" atau "Belum pernah".
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { RunStatusBadge, RunTable } from "../SchedulerParts";

jest.mock("../../../../components/KNSelect", () => () => null);
jest.mock("@/hooks/useListSearch", () => (rows) => ({ toolbar: null, pageRows: rows }));
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, default: {}, API: "/api" }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function pasang(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  await act(async () => { createRoot(host).render(el); });
  return host;
}

test("lencana sebagian gagal", async () => {
  const host = await pasang(<RunStatusBadge status="sebagian" />);
  expect(host.textContent).toBe("Sebagian gagal");
});

test("riwayat memuat jumlah gagal dan keterangannya", async () => {
  const host = await pasang(<RunTable runs={[{ id: "r1", job_label: "Peringatan Anggaran", status: "sebagian",
    created: 2, gagal: 1, detail: "3 baris anggaran over/mendekati batas, 1 PT gagal dihitung" }]} />);
  const sel = [...host.querySelectorAll('[data-testid="run-row-r1"] td')].map((x) => x.textContent);
  expect(sel[4]).toBe("2");
  expect(sel[5]).toBe("1");
  expect(sel[8]).toContain("1 PT gagal dihitung");
});
