/** Beberapa bagian pengaturan di satu layar meminta daftar yang sama bersamaan: satu permintaan dipakai bersama. */
jest.mock("../../../../services/apiClient", () => ({
  __esModule: true, API: "/api", default: { get: jest.fn(), put: jest.fn(), post: jest.fn() },
}));
import axios from "../../../../services/apiClient";
import { configApi } from "../configApi";

const tunda = () => { let selesai; const janji = new Promise((r) => { selesai = r; }); return { janji, selesai }; };

beforeEach(() => { axios.get.mockReset(); axios.put.mockReset(); });

test("permintaan sama yang masih berjalan dipakai bersama; yang beda atau sudah selesai diminta lagi", async () => {
  const a = tunda();
  axios.get.mockReturnValueOnce(a.janji).mockResolvedValue({ data: { items: ["baru"] } });
  const satu = configApi.effective({ group: "komisi", entity_id: "ent_ksc" });
  const dua = configApi.effective({ entity_id: "ent_ksc", group: "komisi" });
  const lain = configApi.effective({ group: "komisi", entity_id: "ent_kanda" });
  expect(axios.get).toHaveBeenCalledTimes(2);
  a.selesai({ data: { items: ["lama"] } });
  expect(await satu).toEqual({ items: ["lama"] });
  expect(await dua).toEqual({ items: ["lama"] });
  await lain;
  expect(await configApi.effective({ group: "komisi", entity_id: "ent_ksc" })).toEqual({ items: ["baru"] });
  expect(axios.get).toHaveBeenCalledTimes(3);
});

test("sesudah menyimpan, jawaban lama yang masih di jalan tidak dipakai", async () => {
  axios.get.mockReturnValueOnce(tunda().janji).mockResolvedValue({ data: { items: ["baru"] } });
  configApi.effective({ group: "g" });
  axios.put.mockResolvedValue({ data: {} });
  await configApi.save([]);
  expect(await configApi.effective({ group: "g" })).toEqual({ items: ["baru"] });
});

test("permintaan gagal tidak diingat", async () => {
  axios.get.mockRejectedValueOnce(new Error("putus")).mockResolvedValue({ data: { groups: [] } });
  await expect(configApi.registry()).rejects.toThrow("putus");
  expect(await configApi.registry()).toEqual({ groups: [] });
});
