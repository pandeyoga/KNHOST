/** Panjang paling sedikit kata sandi, dari pengaturan (`GET /auth/password`). Selama belum terjawab: 8; server tetap memeriksa lagi. */
import { useEffect, useState } from "react";
import axios, { API } from "../services/apiClient";

export default function useAturanSandi(aktif = true) {
  const [minimal, setMinimal] = useState(8);
  useEffect(() => {
    if (!aktif) return undefined;
    let hidup = true;
    Promise.resolve(axios.get(`${API}/auth/password`))
      .then((r) => { if (hidup && Number(r?.data?.min_length) > 0) setMinimal(Number(r.data.min_length)); })
      .catch(() => {});
    return () => { hidup = false; };
  }, [aktif]);
  return minimal;
}
