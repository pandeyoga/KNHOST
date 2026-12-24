/**
 * useBukaDokumen — "Buka yang sudah ada" dari `services/putarUlang.js` (G1-F): buka dokumennya dan muat ulang layarnya,
 * supaya formulir yang tadi mengirim ikut tertutup di layar mana pun (nilai kembalinya dipakai sebagai `key`).
 */
import { useEffect, useRef, useState } from "react";
import { EVENT_BUKA_DOKUMEN } from "../services/putarUlang";

export default function useBukaDokumen(onBuka) {
  const [ke, setKe] = useState(0);
  const ref = useRef(onBuka); ref.current = onBuka;
  useEffect(() => {
    const dengar = (e) => { setKe((n) => n + 1); if (e.detail?.link) ref.current?.(e.detail.link); };
    window.addEventListener(EVENT_BUKA_DOKUMEN, dengar);
    return () => window.removeEventListener(EVENT_BUKA_DOKUMEN, dengar);
  }, []);
  return ke;
}
