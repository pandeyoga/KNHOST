/**
 * JanjiTerdampak — G5-B. Kalimat di pop-up "Tahan roll" dan "Kirim retur ke pemasok": pesanan yang barangnya sudah tiba dan ikut
 * terambil. Kosong bila tidak ada yang terdampak. `alamat` = rute `…/janji-terdampak` di server.
 */
import { useEffect, useState } from "react";
import { kalimatTerdampak, pesananTerdampak } from "../utils/janjiRoll";

export default function JanjiTerdampak({ alamat, testId }) {
  const [teks, setTeks] = useState("");
  useEffect(() => {
    let hidup = true;
    setTeks("");
    pesananTerdampak(alamat).then((p) => { if (hidup) setTeks(kalimatTerdampak(p)); });
    return () => { hidup = false; };
  }, [alamat]);
  return teks ? <p className="rounded-md bg-kn-warning-soft px-3 py-2 text-fs-12 text-kn-warning-text" data-testid={testId}>{teks}</p> : null;
}
