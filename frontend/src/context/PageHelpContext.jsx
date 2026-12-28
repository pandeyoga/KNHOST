/**
 * PageHelpContext — isi ikon ? di samping judul halaman (meja gelombang 1, spek 2026-11-25 §5.1).
 *
 * Kepala meja lama (judul kedua, paragraf alur, kotak "Bukan wewenang meja ini") dihapus; penjelasannya pindah ke SATU
 * ikon ? di samping judul halaman di bilah atas. Layar yang terpasang menyetel isinya lewat `usePageHelp`; `TopBar`
 * menggambar `PageHelpButton` (via `titleAddon`).
 *
 *   usePageHelp(<>Alur …</>, "sales_admin|…");   // selama terpasang: isi ? = node; dilepas saat unmount
 *
 * Efek `usePageHelp` hanya bergantung pada `key` (bukan `node`, yang dibuat ulang tiap render) agar tidak berputar:
 * isi baru dipasang saat `key` berubah. Di luar `PageHelpProvider` (mis. uji komponen, aplikasi HP) hook ini tidak
 * berbuat apa-apa dan tombolnya tidak tampil.
 */
import { createContext, useContext, useEffect, useRef, useState } from "react";
import HelpTip from "../components/HelpTip";

// Dua konteks: penyetel (stabil) dan isi. Layar yang menyetel tidak ikut dirender ulang saat isinya berubah.
const SetHelpContext = createContext(null);
const HelpContext = createContext(null);
const JudulContext = createContext([]);   // nama layar di bilah atas, dan judul panjangnya (dikenali sebagai layar yang sama)

/** Judul pendek untuk bilah atas & kepala HP: tanpa keterangan sesudah " · " ("Barang Masuk · Surat Jalan …" → "Barang Masuk"). */
export const judulPendek = (title) => String(title || "").split(/\s+[·—]\s+/)[0].trim();

/** Teks di dalam judul yang dikirim sebagai elemen (`title={<span data-testid=…>Tagihan Supplier</span>}`). */
export const teksDari = (n) => (n == null || typeof n === "boolean" ? "" : Array.isArray(n) ? n.map(teksDari).join("")
  : typeof n === "object" ? teksDari(n.props?.children) : String(n));

const rata = (t) => judulPendek(t).toLowerCase().replace(/\s*\([^)]*\)/g, "").replace(/[^a-z0-9 ]+/g, " ").replace(/\s+/g, " ").trim();
/** `true` bila judul layar sudah tertulis di bilah atas (sama, atau salah satunya kelanjutan yang lain). */
export function useJudulDiBilah(title) {
  const b = rata(teksDari(title));
  return [useContext(JudulContext)].flat().map(rata).some((a) => a && b && (a === b || a.startsWith(`${b} `) || b.startsWith(`${a} `)));
}

export function PageHelpProvider({ children, judul = [] }) {
  const [help, setHelp] = useState(null);   // { token, node } | null
  return (
    <SetHelpContext.Provider value={setHelp}>
      <HelpContext.Provider value={help}><JudulContext.Provider value={judul}>{children}</JudulContext.Provider></HelpContext.Provider>
    </SetHelpContext.Provider>
  );
}

/** Selama komponen terpasang, isi ? halaman = `node`; dipasang ulang hanya bila `key` berubah. */
export function usePageHelp(node, key) {
  const setHelp = useContext(SetHelpContext);
  const nodeRef = useRef(node);
  nodeRef.current = node;
  useEffect(() => {
    if (!setHelp || nodeRef.current == null) return undefined;
    const token = {};
    setHelp({ token, node: nodeRef.current });
    // Hanya melepas isi miliknya sendiri — layar lain yang sudah memasang isinya tidak terhapus.
    return () => setHelp((cur) => (cur && cur.token === token ? null : cur));
  }, [setHelp, key]);
}

/** Ikon ? halaman (di `TopBar`); `null` bila tidak ada isi. */
export function PageHelpButton() {
  const help = useContext(HelpContext);
  if (!help || !help.node) return null;
  return <HelpTip text={help.node} testId="page-help" label="Tentang layar ini" />;
}
