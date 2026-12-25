import { useCallback, useEffect, useRef, useState } from "react";
import { tutupBilaBerhasil } from "../utils/tutupBilaBerhasil";

/**
 * useKirim — tombol simpan sebuah jendela: mati selama menyimpan, tertutup hanya bila berhasil, galat tampil di dalamnya.
 *   const { busy, error, kirim } = useKirim();
 *   <FormModal busy={busy} error={error} onSubmit={() => kirim(() => axios.post(…), onClose, "Pesanan belum jadi.")} />
 * Ketukan kedua saat masih menyimpan diabaikan (dikunci seketika, tidak menunggu gambar ulang).
 */
export function useKirim() {
  const [st, setSt] = useState({ busy: false, error: "" });
  const jalan = useRef(false);
  const hidup = useRef(true);
  useEffect(() => { hidup.current = true; return () => { hidup.current = false; }; }, []);
  const kirim = useCallback(async (aksi, tutup, cadangan) => {
    if (jalan.current) return { ok: false, error: "" };
    jalan.current = true;
    setSt({ busy: true, error: "" });
    const r = await tutupBilaBerhasil(aksi, tutup, cadangan);
    jalan.current = false;
    if (hidup.current) setSt({ busy: false, error: r.ok ? "" : r.error });
    return r;
  }, []);
  const setError = useCallback((error) => setSt((s) => ({ ...s, error })), []);
  return { ...st, kirim, setError };
}
export default useKirim;
