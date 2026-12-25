// FE-04 (review 2026-10-20) — tombol Setujui/Tolak transfer mengikuti izin efektif, bukan nama peran.
import React from "react";
import { act } from "react";
import { createRoot } from "react-dom/client";
import TransferDetailModal from "../TransferDetailModal";

const transfer = { id: "trf_1", transfer_number: "TRF-1", status: "waiting_approval", items: [],
  from_warehouse_name: "A", to_warehouse_name: "B", status_history: [] };
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let root;
// Jendela rincian baku tampil lewat portal ke <body> (G7-L3), jadi isinya dibaca dari document.body.
const render = async (user) => {
  root = createRoot(document.body.appendChild(document.createElement("div")));
  await act(async () => { root.render(
    <TransferDetailModal transfer={transfer} user={user} onClose={() => {}} onApprove={() => {}} onReject={() => {}}
      onUpdateStatus={() => {}} onCancel={() => {}} />); });
  return document.body.innerHTML;
};
afterEach(async () => { await act(async () => root.unmount()); document.body.innerHTML = ""; });

test.each([
  ["admin berizin", { role: "admin", permissions: { transfer: ["approve", "reject"] } }, true, true],
  ["peran kustom berizin approve saja", { role: "cr_gudang", permissions: { transfer: ["approve"] } }, true, false],
  ["manager yang izinnya dicabut", { role: "manager", permissions: { transfer: ["view"] } }, false, false],
])("%s", async (_n, user, approve, reject) => {
  const html = await render(user);
  expect(html.includes("approve-transfer-button")).toBe(approve);
  expect(html.includes("reject-transfer-button")).toBe(reject);
});
