// Pembungkus uji: di aplikasi tab Saldo, Roll, dan Mutasi ada di baris tab Operasi Gudang; di sini diganti tiga tombol polos.
import { useState } from "react";
import Button from "../../../components/Button";
import InventoryStockView from "../InventoryStockView";

export default function StokBertab(props) {
  const [tab, setTab] = useState("balances");
  return (
    <>
      {["balances", "rolls", "ledger"].map((k) => <Button key={k} testId={`inventory-tab-${k}`} onClick={() => setTab(k)}>{k}</Button>)}
      <InventoryStockView {...props} tab={tab} />
    </>
  );
}
