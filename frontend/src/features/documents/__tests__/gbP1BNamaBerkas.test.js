/** P1-B (W-2) — unduhan PDF bernama seperti di server (jenis dan nomor suratnya), bukan kode jenis dan garis miring. */
import { unduhPdf } from "../cetakDokumen";

const mockGet = jest.fn();
jest.mock("axios", () => ({ __esModule: true, default: { get: (...a) => mockGet(...a), interceptors: { request: { use: () => {} }, response: { use: () => {} } }, defaults: { headers: { common: {} } } } }));

test("nama berkas dari server; tanpa itu nomornya tetap aman untuk nama berkas", async () => {
  URL.createObjectURL = () => "blob:x"; URL.revokeObjectURL = () => {};
  const nama = [];
  jest.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function klik() { nama.push(this.download); });
  mockGet.mockResolvedValueOnce({ data: new Blob(["x"]), headers: { "content-disposition": 'attachment; filename="Surat Jalan KSC-SJ-00048.pdf"' } });
  await unduhPdf({ doc_type: "shipment", source_id: "shp1", number: "KSC/SJ-00048" });
  mockGet.mockResolvedValueOnce({ data: new Blob(["x"]), headers: {} });
  await unduhPdf({ doc_type: "shipment", source_id: "shp1", number: "KSC/SJ-00048" });
  expect(nama).toEqual(["Surat Jalan KSC-SJ-00048.pdf", "Dokumen KSC-SJ-00048.pdf"]);
  expect(mockGet.mock.calls[0][0]).toContain("/pdf/render/shipment/shp1");
});
