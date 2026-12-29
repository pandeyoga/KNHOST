/** PP-14 — rekening tujuan di form bayar menandai yang baru diganti; pengaturan cara batas dihitung tersimpan bersama aturan lain. */
import { act } from "react";
import { createRoot } from "react-dom/client";
import axios from "../../../../services/apiClient";
import RekeningTujuan, { teksBaruDiganti } from "../RekeningTujuan";
import { itemsPerubahan } from "../../../settings/kontrol/DualControlView";
import { teksRekeningGaji } from "../../../hr/TransferListPanel";

jest.mock("../../../../services/apiClient", () => ({ __esModule: true, default: { get: jest.fn() }, API: "/api" }));

let akar, wadah;
const q = (id) => wadah.querySelector(`[data-testid="${id}"]`);
const pasang = async (rek) => {
  axios.get.mockResolvedValue({ data: rek });
  await act(async () => { akar.render(<RekeningTujuan supplierId="s1" testId="tujuan" />); });
};
beforeEach(() => { wadah = document.createElement("div"); document.body.appendChild(wadah); akar = createRoot(wadah); });
afterEach(async () => { await act(async () => akar.unmount()); wadah.remove(); });

test("rekening yang baru diganti ditandai bersama penggantinya", async () => {
  await pasang({ bank_name: "BCA", account_no: "999", account_holder: "PT A", baru_diganti: { at: "2026-12-20T00:00:00+00:00", oleh: "Rina", dulu: "BCA ••••2233" } });
  expect(axios.get).toHaveBeenCalledWith("/api/suppliers/s1/rekening-tujuan");
  expect(q("tujuan").textContent).toMatch(/BCA 999 a\.n\. PT A/);
  expect(q("tujuan-baru").textContent).toMatch(/oleh Rina \(dulu BCA ••••2233\)/);
});

test("rekening lama tidak ditandai, dan yang kosong disebut kosong", async () => {
  await pasang({ bank_name: "", account_no: "", account_holder: "", baru_diganti: null });
  expect(q("tujuan").textContent).toMatch(/belum diisi/);
  expect(q("tujuan-baru")).toBeNull();
  expect(teksBaruDiganti(null)).toBe("");
});

test("cara batas dihitung ikut disimpan hanya bila berubah", () => {
  const data = { rows: [], batas_dihitung: "dokumen", pengubah_po_dihitung: false };
  expect(itemsPerubahan(data, { rows: {}, batas_dihitung: "dokumen" }, "ent_ksc", "uji")).toEqual([]);
  expect(itemsPerubahan(data, { rows: {}, batas_dihitung: "pemasok_hari", pengubah_po_dihitung: true }, "ent_ksc", "uji").map((x) => [x.key, x.value, x.scope_id]))
    .toEqual([["kontrol.batas_dihitung", "pemasok_hari", "ent_ksc"], ["kontrol.pengubah_po_dihitung", true, "ent_ksc"]]);
});

test("slip yang masih memakai rekening lama disebut lama, beserta nomor sekarang dan jalannya", () => {
  const t = { at: "2026-12-20T00:00:00+00:00", oleh: "Rina", dulu: "BCA ••••2233", kini: "BCA ••••8877", slip_lama: true };
  expect(teksRekeningGaji(t, "posted")).toMatch(/^Slip ini masih memakai rekening lama\. Rekeningnya sekarang BCA ••••8877.*Anulir penggajian ini lalu buat lagi/);
  expect(teksRekeningGaji(t, "draft")).toMatch(/Hitung ulang/);
  expect(teksRekeningGaji(t, "paid")).not.toMatch(/buat lagi/);
  expect(teksRekeningGaji({ ...t, slip_lama: false }, "posted")).toMatch(/^Baru diganti .*dulu BCA ••••2233/);
  expect(teksRekeningGaji({ ...t, kini: "" }, "posted")).toMatch(/dikosongkan/);
  expect(teksBaruDiganti({ ...t, kini: "" })).toMatch(/^Baru dikosongkan/);
});
