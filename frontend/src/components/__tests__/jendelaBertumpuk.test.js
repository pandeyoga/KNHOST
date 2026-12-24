// Des 2026 — jendela yang terakhir dibuka selalu di atas: dulu pertanyaan "Yakin?" (90) dan form (60) tersembunyi di belakang
// jendela rincian (120).
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import ConfirmHost from "../ConfirmHost";
import DetailPopup from "../DetailPopup";
import FormModal from "../FormModal";
import { askConfirm } from "../../services/confirmService";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const z = (el) => Number(window.getComputedStyle(el).zIndex);
let host; let root;
beforeEach(() => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); });
afterEach(async () => { await act(async () => { root.unmount(); }); host.remove(); });

function Layar() {
  const [form, setForm] = React.useState(false);
  return (
    <>
      <ConfirmHost />
      <DetailPopup open onClose={() => {}} title="SO-0001" testId="rinci"
        actions={<button type="button" data-testid="buka-form" onClick={() => setForm(true)}>Ubah</button>}>isi</DetailPopup>
      <FormModal open={form} title="Ubah" onClose={() => setForm(false)} onSubmit={() => {}} testId="form">isi</FormModal>
    </>
  );
}

test("form di atas rincian, pertanyaan di atas form; tombol kepala rincian tampil di samping tombol tutup", async () => {
  await act(async () => { root.render(<Layar />); });
  expect(q("rinci").querySelector(".kn-modal-head").contains(q("buka-form"))).toBe(true);
  await act(async () => { q("buka-form").click(); });
  expect(z(q("form-overlay"))).toBeGreaterThan(z(q("rinci-overlay")));
  await act(async () => { askConfirm({ title: "Yakin?", testId: "tanya" }); });
  expect(z(q("tanya"))).toBeGreaterThan(z(q("form-overlay")));
});
