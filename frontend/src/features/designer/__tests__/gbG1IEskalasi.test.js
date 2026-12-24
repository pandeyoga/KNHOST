// G1-I (X1-15) — eskalasi SLA yang sebagian gagal ditulis apa adanya, bukan "Gagal … tidak diketahui".
import { pesanEskalasi } from "../designerMeta";

test("eskalasi sebagian gagal menyebut yang terkirim dan yang gagal", () => {
  expect(pesanEskalasi({ status: "sebagian", created: 3, gagal: 1, detail: "4 ronde lewat tenggat" }))
    .toBe("3 peringatan terkirim, 1 gagal: 4 ronde lewat tenggat");
});

test("berhasil dan gagal tetap terbaca", () => {
  expect(pesanEskalasi({ status: "success", created: 0 })).toContain("Tidak ada peringatan baru");
  expect(pesanEskalasi({ status: "success", created: 2, detail: "x" })).toBe("2 peringatan terkirim: x");
  expect(pesanEskalasi({ status: "failed", error: "putus" })).toBe("Gagal menjalankan eskalasi: putus");
});
