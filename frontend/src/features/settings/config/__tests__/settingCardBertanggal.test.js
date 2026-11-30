// PK-46 — kartu pengaturan BERTANGGAL (tabel PPh 21): di bawah kotak "Berlaku sejak" ada teks bantu bahwa dokumen
// sebelum tanggal itu tetap memakai nilai lama. Kunci biasa tidak menampilkannya. G3-B (4d) — kunci bertanggal kini juga
// PPN, BPJS, lembur, dan denda: teksnya umum (`KETERANGAN_BERTANGGAL`: faktur, slip gaji, nota denda), bukan "tabel".
// Perbaikan putaran 1 (I3): kunci bertanggal memilih tanggal berlaku di dialog simpan (uji `g3bSimpanBertanggal`).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SettingCard from "../SettingCard";
import { KETERANGAN_BERTANGGAL } from "../configApi";

// Pemilih bawaan (KNSelect → cmdk, KNDateTimePicker → popover) diganti tiruan ringan: yang diuji hanya teks kartu.
jest.mock("../../../../components/KNSelect", () => () => null);
jest.mock("@/components/KNDateTimePicker", () => () => null);
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, default: {}, API: "/api" }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (host, id) => host.querySelector(`[data-testid="${id}"]`);

async function bukaJadwal(item) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  const noop = () => {};
  await act(async () => {
    root.render(
      <SettingCard item={item} scopeType="global" scopeId="" canEdit onSave={async () => true}
        onReset={noop} onClearEntity={noop} onWhy={noop} onSimulate={noop} onHistory={noop} />,
    );
  });
  await act(async () => { q(host, `cfg-input-${item.key}`).click(); });            // nilai berubah → kotak simpan
  // G3-B (P1-I3) — kunci bertanggal tidak punya kotak "Jadwalkan…": tanggal berlaku dipilih di dialog simpan.
  const toggle = q(host, `cfg-sched-toggle-${item.key}`);
  if (toggle) await act(async () => { toggle.click(); });                         // "Jadwalkan berlaku sejak…"
  return host;
}

const kartu = (over) => ({
  label: "Uji", help: "", impact: "", example: "", type: "bool", value: false, default: false,
  scopes: ["global"], status: "active", source_layer: "code_default", source_label: "Default sistem",
  requires_reason: true, risk: "high", consumers: [], scheduled: [], ...over,
});

afterEach(() => { document.body.innerHTML = ""; });

test("kunci bertanggal: teks bantu dokumen lama di kotak perubahan; tanggal dipilih saat menyimpan", async () => {
  const host = await bukaJadwal(kartu({ key: "hr.pph21.uji", bertanggal: true }));
  expect(q(host, "cfg-sched-toggle-hr.pph21.uji")).toBeNull();
  const em = q(host, "cfg-efffrom-bertanggal-hr.pph21.uji");
  expect(em).not.toBeNull();
  expect(em.textContent).toContain(KETERANGAN_BERTANGGAL);
  expect(em.textContent).toContain("slip gaji");
  expect(em.textContent).toContain("Tanggal berlaku dipilih saat menyimpan.");
});

test("kunci biasa: teks bantu itu tidak tampil", async () => {
  const host = await bukaJadwal(kartu({ key: "sales.uji", bertanggal: false }));
  expect(host.textContent).toContain("Berlaku sejak");
  expect(q(host, "cfg-efffrom-bertanggal-sales.uji")).toBeNull();
  expect(host.textContent).not.toContain("tetap memakai nilai lama");
});
