import { useRef } from "react";
import { belumPasti, kunciBaru, kunciTertahan, lepasKunci, tahanKunci } from "../utils/intentKeys";

/**
 * Satu niat = satu Idempotency-Key. Isi sama → kunci sama sampai server memberi jawaban pasti (berhasil / ditolak karena
 * isinya). Jaringan putus, server galat, atau "masih diproses" (409 sementara) BUKAN jawaban pasti: kuncinya ditahan, juga
 * kalau form ditutup lalu dibuka lagi (`utils/intentKeys.js`). Isi berubah → kunci baru.
 *
 * `send(payload, fn)` mengurus semuanya. Pemakai `keyFor` langsung wajib memanggil `settle()` (berhasil) atau `settle(e)`.
 */
export default function useIntentKey(prefix = "ik") {
  const ref = useRef({ body: null, key: "" });
  const keyFor = (payload) => {
    const body = JSON.stringify(payload);
    if (ref.current.body !== body) ref.current = { body, key: kunciTertahan(prefix, body) || kunciBaru(prefix) };
    return ref.current.key;
  };
  const buang = ({ body, key }) => {
    lepasKunci(prefix, body);
    if (ref.current.key === key) ref.current = { body: null, key: "" };
  };
  const done = () => buang(ref.current);
  const putuskan = (niat, e) => { if (e !== undefined && belumPasti(e)) tahanKunci(prefix, niat.body, niat.key); else buang(niat); };
  const settle = (e) => putuskan(ref.current, e);
  const send = async (payload, fn) => {
    keyFor(payload);
    const niat = ref.current;
    tahanKunci(prefix, niat.body, niat.key);   // sebelum dikirim: halaman yang dimuat ulang di tengah jalan pun aman
    try { const r = await fn(niat.key); putuskan(niat); return r; }
    catch (e) { putuskan(niat, e ?? null); throw e; }
  };
  return { keyFor, done, settle, send };
}
