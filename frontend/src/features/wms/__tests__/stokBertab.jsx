// Pembungkus uji: di aplikasi tab Saldo, Roll, dan Mutasi ada di baris tab Operasi Gudang; di sini diganti tiga tombol polos.
import { useState } from "react";
import InventoryStockView from "../InventoryStockView";

export default function StokBertab(props) {
  const [tab, setTab] = useState("balances");
  return (
    <>
      {["balances", "rolls", "ledger"].map((k) => <button key={k} type="button" data-testid={`inventory-tab-${k}`} onClick={() => setTab(k)}>{k}</button>)}
      <InventoryStockView {...props} tab={tab} />
    </>
  );
}
