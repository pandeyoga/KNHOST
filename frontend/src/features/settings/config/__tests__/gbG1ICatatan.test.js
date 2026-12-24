// G1-I (K1) — catatan server (berapa barang ikut bawaan PT, berapa yang titik pesannya 0) tampil di kartu pengaturan.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SettingCard from "../SettingCard";

jest.mock("../../../../components/KNSelect", () => ({ __esModule: true, default: () => null, KNSelect: () => null }));
jest.mock("@/components/KNDateTimePicker", () => () => null);
jest.mock("../../../../components/KNDatePicker", () => () => null);
jest.mock("../../../../services/apiClient", () => ({ __esModule: true, default: {}, API: "/api" }));
jest.mock("../../../../services/confirmService", () => ({ askConfirm: jest.fn(), askReason: jest.fn() }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function kartu(over) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const item = { key: "stock.reorder_point_default", label: "Titik pesan bawaan", help: "Artinya.", type: "number", default: 0,
    value: 0, stored_value: 0, scopes: ["global", "entity"], status: "active", source_layer: "global", source_label: "Aturan grup",
    consumers: [], scheduled: [], ...over };
  const kosong = () => {};
  await act(async () => { createRoot(host).render(<SettingCard item={item} scopeType="entity" scopeId="e" scopeLabel="KANDA" canEdit
    onSave={async () => true} onReset={kosong} onClearEntity={kosong} onWhy={kosong} onSimulate={kosong} onHistory={kosong} />); });
  return host.querySelector(`[data-testid="cfg-catatan-${item.key}"]`);
}

test("catatan tampil bila server mengirimnya, tidak ada bila kosong", async () => {
  expect((await kartu({ catatan: "12 barang ikut angka ini, 3 barang diisi 0." })).textContent).toBe("12 barang ikut angka ini, 3 barang diisi 0.");
  expect(await kartu({})).toBeNull();
});
