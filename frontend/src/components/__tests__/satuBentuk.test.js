// Satu bentuk untuk semua jendela dan bilah daftar (pemilik 27 Des): kepala jendela rincian digambar cangkang bersama, saringan yang
// sedang dipakai bisa dilepas dengan ×, dan "/" menuju kotak cari daftar yang sedang dilihat.
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { Route } from "lucide-react";
import DetailModal from "../DetailModal";
import FilterSelect from "../FilterSelect";
import SearchInput from "../SearchInput";

let root, host;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const mount = async (ui) => { await act(async () => { root.render(ui); }); };
beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true;
  host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
  Element.prototype.getClientRects = () => [1];   // jsdom tidak menata letak
});
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); });

test("jendela rincian: judul bawaan = label, satu tombol tutup di kepala, isi bergulir di bawahnya", async () => {
  const tutup = jest.fn();
  await mount(<DetailModal framed label="Rincian retur" testId="r" onClose={tutup}><p>isi</p></DetailModal>);
  const kepala = q("r").querySelector(".kn-modal-head");
  expect(kepala.textContent).toBe("Rincian retur");
  expect(q("r").querySelectorAll('[aria-label="Tutup"]')).toHaveLength(1);
  expect(kepala.contains(q("r-close-x"))).toBe(true);
  expect(q("r").querySelector(".kn-detail-isi").textContent).toBe("isi");
  await act(async () => { q("r-close-x").click(); });
  expect(tutup).toHaveBeenCalledTimes(1);
});

test("jendela rincian: judul, keterangan, ikon, dan nama uji tombol tutup bisa diisi", async () => {
  await mount(<DetailModal framed label="Jejak" judul={<b>Jejak RL-1</b>} ket="Gudang Woven" ikon={Route} tutupTestId="jejak-close"
    testId="j" onClose={() => {}}><p>isi</p></DetailModal>);
  expect(q("j").getAttribute("aria-label")).toBe("Jejak");
  expect(q("j").querySelector(".kn-modal-title").textContent).toBe("Jejak RL-1");
  expect(q("j").querySelector(".kn-modal-head").textContent).toContain("Gudang Woven");
  expect(q("j").querySelector(".kn-modal-icon svg")).not.toBeNull();
  expect(q("jejak-close")).not.toBeNull(); expect(q("j-close-x")).toBeNull();
});

test("saringan tampil biru hanya selama dipakai", async () => {
  const ubah = jest.fn();
  const S = (v) => <FilterSelect testId="s" value={v} onChange={ubah} options={[{ key: "all", label: "Semua status" }, { key: "open", label: "Terbuka" }]} />;
  await mount(S("all"));
  expect(q("s").className).not.toMatch(/is-aktif/);
  await mount(S("open"));
  expect(q("s").className).toMatch(/is-aktif/);
});

describe("tombol cepat /", () => {
  const tekan = (el, init = {}) => act(async () => { el.dispatchEvent(new KeyboardEvent("keydown", { key: "/", bubbles: true, cancelable: true, ...init })); });
  const UI = ({ jendela }) => (
    <div>
      <div className="kn-toolbar"><SearchInput testId="hal" value="" onChange={() => {}} placeholder="Cari" /></div>
      <input data-testid="lain" />
      {jendela && <div role="dialog"><div className="kn-toolbar"><SearchInput testId="jen" value="" onChange={() => {}} placeholder="Cari" /></div></div>}
    </div>);

  test("menuju kotak cari halaman; di dalam jendela menuju kotak cari jendela", async () => {
    await mount(<UI />); await tekan(document.body);
    expect(document.activeElement).toBe(q("hal"));
    q("hal").blur();
    await mount(<UI jendela />); await tekan(document.body);
    expect(document.activeElement).toBe(q("jen"));
  });

  test("tidak mengganggu saat orang sedang mengetik atau memakai Ctrl", async () => {
    await mount(<UI />);
    q("lain").focus(); await tekan(q("lain"));
    expect(document.activeElement).toBe(q("lain"));
    q("lain").blur(); await tekan(document.body, { ctrlKey: true });
    expect(document.activeElement).not.toBe(q("hal"));
  });
});
