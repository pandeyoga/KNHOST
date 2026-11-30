// G3-D (sisa tinjauan G1) — predikat tombol dokumen di layar.
//  (1) tanpa `currentUser`/izin: tanda tangan TIDAK ditawarkan (dulu `!perms` = semua boleh, termasuk Tanda Tangan);
//  (2) daftar jenis `/pdf/doc-types` tidak diminta bila pengguna tak memegang izin aksi dokumen apa pun (tanpa 403 berulang);
//  (3) aturan WA otomatis menampilkan label jenis dari server, bukan kode mentah.
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockGet = jest.fn();
jest.mock("../../services/apiClient", () => ({
  __esModule: true, API: "/api",
  default: { get: (...a) => mockGet(...a), post: () => Promise.resolve({ data: {} }), delete: () => Promise.resolve({ data: {} }),
    put: () => Promise.resolve({ data: {} }), defaults: { headers: { common: {} } } },
}));
jest.mock("../documents/ESignModal", () => () => null);
jest.mock("../documents/WhatsAppModal", () => () => null);
jest.mock("../../components/KNSelect", () => {
  const M = ({ value, options = [], "data-testid": tid }) => (
    <select data-testid={tid} value={value ?? ""} onChange={() => {}}>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
  return { __esModule: true, default: M, KNSelect: M };
});

import DocumentActionsBar from "../documents/DocumentActionsBar";
import WhatsAppRules from "../documents/WhatsAppRules";
import { docTypeAccess, fetchDocTypes, resetDocTypesCache, punyaAksiDokumen } from "../documents/docTypesAccess";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.body.querySelector(`[data-testid="${id}"]`);
const tick = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
let roots = [];
async function mount(el) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  roots.push(root);
  await act(async () => { root.render(el); });
  for (let i = 0; i < 4; i += 1) await tick();
  return host;
}
afterEach(async () => {
  for (const r of roots) await act(async () => { r.unmount(); });
  roots = [];
  document.body.innerHTML = "";
});

const JENIS = [{ doc_type: "sales_order", label: "Pesanan Penjualan", esignable: true, module: "order", can_print: true }];
const doctypeCalls = () => mockGet.mock.calls.filter(([u]) => String(u).includes("/pdf/doc-types"));

beforeEach(() => {
  resetDocTypesCache();
  mockGet.mockImplementation((url) => {
    if (url.includes("/pdf/doc-types")) return Promise.resolve({ data: JENIS });
    if (url.includes("/whatsapp/rules")) {
      return Promise.resolve({ data: { rules: [
        { id: "r1", doc_type: "penalty", doc_label: "Nota Denda Keterlambatan", event: "issued", recipient_mode: "customer", enabled: true },
        { id: "r2", doc_type: "jenis_dicabut", doc_label: "", event: "created", recipient_mode: "customer", enabled: true },
      ] } });
    }
    return Promise.resolve({ data: {} });
  });
});

test("(1) docTypeAccess tanpa izin: cetak/kirim tetap (server menegakkan), tanda tangan TIDAK ditawarkan", () => {
  for (const perms of [undefined, null]) {
    const a = docTypeAccess(perms, null, "sales_order");
    expect(a.print).toBe(true);
    expect(a.send).toBe(true);
    expect(a.sign).toBe(false);
    expect(a.seeSign).toBe(false);
  }
  // dengan izin: tetap mengikuti izin + daftar jenis
  const ada = docTypeAccess({ order: ["view"], esign: ["sign", "view"], document: ["print"] }, JENIS, "sales_order");
  expect(ada.sign).toBe(true);
});

test("(1) bilah aksi tanpa currentUser: Pratinjau/Unduh ada, Tanda Tangan tidak, walau jenisnya esignable", async () => {
  await mount(<DocumentActionsBar docType="sales_order" sourceId="so1" entityId="ent_ksc" number="SO-1" esignable label="Pesanan" />);
  expect(q("doc-act-preview")).not.toBeNull();
  expect(q("doc-act-esign")).toBeNull();
});

test("(2) punyaAksiDokumen: salah satu izin aksi dokumen cukup", () => {
  expect(punyaAksiDokumen({ document: ["print"] })).toBe(true);
  expect(punyaAksiDokumen({ esign: ["sign"] })).toBe(true);
  expect(punyaAksiDokumen({ document_delivery: ["send"] })).toBe(true);
  expect(punyaAksiDokumen({ document: ["view"] })).toBe(true);
  expect(punyaAksiDokumen({ order: ["view"], logistics: ["view"] })).toBe(false);
  expect(punyaAksiDokumen({ x: ["*"], document: ["*"] })).toBe(true);
  expect(punyaAksiDokumen(null)).toBe(true);   // pemanggil lama tanpa izin: biarkan server yang menjawab
});

test("(2) fetchDocTypes tanpa izin aksi dokumen: tidak memanggil server (tanpa 403 berulang)", async () => {
  const perms = { order: ["view"], logistics: ["view"] };
  expect(await fetchDocTypes("usr_sopir|driver", perms)).toEqual([]);
  expect(await fetchDocTypes("usr_sopir|driver", perms)).toEqual([]);
  expect(doctypeCalls()).toHaveLength(0);
});

test("(2) fetchDocTypes dengan izin cetak saja (tanpa izin lihat): dipanggil sekali per pengguna", async () => {
  const perms = { document: ["print"], order: ["view"] };
  expect(await fetchDocTypes("usr_a|x", perms)).toEqual(JENIS);
  expect(await fetchDocTypes("usr_a|x", perms)).toEqual(JENIS);
  expect(doctypeCalls()).toHaveLength(1);
});

test("(2) bilah aksi pengguna tanpa izin dokumen: tidak ada permintaan doc-types, tidak ada tombol", async () => {
  const sopir = { id: "usr_sopir", role: "driver", permissions: { logistics: ["view", "update"] } };
  await mount(<DocumentActionsBar docType="delivery_manifest" sourceId="lg1" number="LG-1" label="Manifest" esignable currentUser={sopir} />);
  expect(doctypeCalls()).toHaveLength(0);
  expect(q("doc-act-preview")).toBeNull();
  expect(q("doc-act-esign")).toBeNull();
});

test("(3) aturan WA otomatis menampilkan label dari server; jenis tak dikenal tidak menampilkan kode mentah", async () => {
  await mount(<WhatsAppRules docTypes={[]} />);
  const r1 = q("wa-rule-r1");
  expect(r1.textContent).toContain("Nota Denda Keterlambatan");
  expect(r1.textContent).not.toContain("penalty");
  const r2 = q("wa-rule-r2");
  expect(r2.textContent).not.toContain("jenis_dicabut");
  expect(r2.textContent).toContain("Jenis dokumen tidak dikenal");
});
