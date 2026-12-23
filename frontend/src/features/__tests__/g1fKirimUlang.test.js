/**
 * G1-F (UANG-02) — kunci kirim ulang tetap sama sampai server memberi jawaban pasti.
 * Kejadian audit: simpan kwitansi → jaringan putus → tekan lagi (409 "masih diproses") → tekan lagi = kwitansi kedua.
 */
import { act } from "react";
import { createRoot } from "react-dom/client";
import axios from "axios";
import apiClient, { setActiveEntity } from "../../services/apiClient";
import useIntentKey from "../../hooks/useIntentKey";
import { makeBatchKeys } from "../finance/ap/apPartyApi";
import { moneyPost } from "../../utils/moneyRequest";

jest.mock("../../components/KNSelect", () => ({ __esModule: true, default: () => null, KNSelect: () => null }));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
/** Majukan jam tiruan sambil memberi giliran pada janji (jest 27 belum punya versi Async). */
const maju = async (ms) => { for (let t = 0; t < ms; t += 250) { jest.advanceTimersByTime(250); for (let i = 0; i < 30; i += 1) await Promise.resolve(); } };   // eslint-disable-line no-await-in-loop
const PUTUS = () => Object.assign(new Error("Network Error"), { code: "ERR_NETWORK" });
const galat = (status, code, headers = {}) => Object.assign(new Error(String(status)), { response: { status, headers, data: { detail: code ? { code, message: "x" } : "x" } } });

let akar = [];
function pasang(prefix = "kwitansi") {
  let niat; const Uji = () => { niat = useIntentKey(prefix); return null; };
  const root = createRoot(document.createElement("div")); akar.push(root);
  act(() => root.render(<Uji />));
  return { niat: () => niat, lepas: () => act(() => root.unmount()) };
}
/** Kirim `isi` dengan jawaban server berurutan; kembalikan kunci yang dipakai tiap percobaan. */
async function urut(niat, isi, jawaban) {
  const kunci = [];
  for (const j of jawaban) {
    await niat().send(isi, async (k) => { kunci.push(k); if (j) throw j; return "ok"; }).catch(() => {});
  }
  return kunci;
}
beforeEach(() => { sessionStorage.clear(); akar = []; setActiveEntity("ent_ksc"); });

const ISI = { customer_id: "c1", amount: 1000000 };

test("jaringan putus → masih diproses → berhasil: satu kunci; sesudah berhasil kuncinya baru", async () => {
  const k = await urut(pasang().niat, ISI, [PUTUS(), galat(409, "IDEMPOTENT_IN_PROGRESS"), galat(409, "IDEMPOTENT_STALE"), galat(502), galat(401), null, null]);
  expect(new Set(k.slice(0, 6)).size).toBe(1);
  expect(k[6]).not.toBe(k[0]);
});

test("dokumen sedang dikerjakan orang lain / header sementara menahan kunci; ditolak karena isinya → kunci baru", async () => {
  const k = await urut(pasang().niat, ISI, [galat(409, "SAGA_IN_PROGRESS"), galat(409, "", { "x-idempotency-retry": "true" }), galat(409, "STATE_CHANGED"), galat(400), null]);
  expect(k[1]).toBe(k[0]); expect(k[2]).toBe(k[0]);
  expect(k[3]).not.toBe(k[2]); expect(k[4]).not.toBe(k[3]);
});

test("form ditutup lalu dibuka lagi dengan isi sama → kunci sama; isi atau PT berbeda → kunci lain", async () => {
  const a = pasang(); const [k1] = await urut(a.niat, ISI, [PUTUS()]); a.lepas();
  const b = pasang();
  expect(b.niat().keyFor(ISI)).toBe(k1);
  expect(b.niat().keyFor({ ...ISI, amount: 2 })).not.toBe(k1);
  setActiveEntity("ent_kanda");
  expect(pasang().niat().keyFor(ISI)).not.toBe(k1);
  expect(sessionStorage.getItem("kn_niat_kirim")).not.toMatch(/1000000|customer/);   // hanya sidik, bukan isi
});

test("isi yang tidak bisa dikenali (berkas) tidak diingat lintas form", async () => {
  const a = pasang(); const [k1] = await urut(a.niat, new FormData(), [PUTUS()]); a.lepas();
  expect(pasang().niat().keyFor(new FormData())).not.toBe(k1);
});

test("bayar banyak: masih diproses menahan kunci tagihan, ditolak pasti membuangnya", () => {
  const keys = makeBatchKeys("vb"); const k = keys.keyFor("b1", ISI);
  keys.settle("b1", galat(409, "SAGA_IN_PROGRESS")); expect(keys.keyFor("b1", ISI)).toBe(k);
  keys.settle("b1", galat(400)); expect(keys.keyFor("b1", ISI)).not.toBe(k);
});

test("layar menunggu 'masih diproses' dengan permintaan yang sama persis, lalu menerima hasil pertamanya", async () => {
  jest.useFakeTimers();
  const asli = axios.defaults.adapter; const masuk = [];
  axios.defaults.adapter = async (config) => {
    masuk.push([config.headers["Idempotency-Key"], config.data]);
    if (masuk.length < 3) throw Object.assign(new Error("409"), { config, response: { status: 409, headers: {}, config, data: { detail: { code: "IDEMPOTENT_IN_PROGRESS", message: "x" } } } });
    return { data: { number: "KW-1" }, status: 200, statusText: "OK", headers: {}, config };
  };
  try {
    const p = moneyPost("/api/ar-receipts", ISI, "kunci-1");
    await maju(5000);
    expect((await p).data.number).toBe("KW-1");
    expect(masuk).toEqual(Array(3).fill(["kunci-1", JSON.stringify(ISI)]));
    expect(apiClient).toBe(axios);
  } finally { axios.defaults.adapter = asli; jest.useRealTimers(); }
});

test("niat yang belum pernah dikirim boleh ditutup (wizard yang tidak memakai semua langkahnya)", () => {
  const { niat } = pasang();
  expect(() => { niat().done(); niat().settle(); niat().settle(PUTUS()); }).not.toThrow();
  const keys = makeBatchKeys("vb");
  expect(() => { keys.done("x"); keys.settle("x", PUTUS()); }).not.toThrow();
});
