// Tanggal uang dan kejadian ditulis menurut WIB: yang terjadi sebelum pukul 07.00 tidak mundur sehari, dan tanggal tanpa jam tidak diberi jam karangan.
import { formatKapan } from "../../utils/formatters";
import { designRequestRounds } from "../../components/RevisionProgress";

const PAGI = "2026-12-28T22:30:00+00:00";      // 29 Des 2026 pukul 05.30 WIB

test("kejadian: stempel ditulis dengan jam WIB, tanggal bayar tanpa jam, dan yang kosong tetap kosong", () => {
  expect(formatKapan(PAGI)).toMatch(/^29 Des 2026.*05[.:]30 WIB$/);
  expect(formatKapan("2026-12-29")).toBe("29 Des 2026"); expect(formatKapan("")).toBe("");
});

test("ronde desain yang diserahkan pagi hari bertanggal hari itu", () => {
  expect(designRequestRounds({ history: [{ event: "delivered", at: PAGI }] })[0].sub).toBe("29 Des 2026");
});
