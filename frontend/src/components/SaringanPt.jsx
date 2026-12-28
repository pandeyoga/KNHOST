/**
 * SaringanPt — saringan "PT pemilik barang" di bilah tabel layar gudang (T-41). Satu pilihan untuk seluruh menu Gudang & Logistik:
 * berpindah tab tidak mengubahnya, keluar dari menu mengosongkannya. Tidak tampil di luar menu gudang dan bagi akun satu PT.
 *
 *   <ListToolbar …><SearchInput … /><SaringanPt /></ListToolbar>
 *
 * Daftarnya disaring server (kepala `X-Lingkup-Kerja`); layar yang tidak memuat ulang saat `selectedEntity` berganti memakai
 * `useEntityScope().selectedEntity` sebagai pemicu muatnya.
 */
import { useEntityScope } from "../context/EntityScopeContext";
import FilterSelect from "./FilterSelect";

export default function SaringanPt({ testId = "saring-pt", className = "" }) {
  const { menuGudang, saringPt, entities, pickEntity } = useEntityScope();
  const pts = (entities || []).filter((e) => e?.id && e.id !== "all" && e.status !== "archived");
  if (!menuGudang || pts.length < 2) return null;
  return (
    <FilterSelect testId={testId} ariaLabel="PT pemilik barang" className={className} value={saringPt || ""} onChange={(k) => pickEntity(k || "all")}
      options={[{ key: "", label: "Semua PT" }, ...pts.map((e) => ({ key: e.id, label: e.short_name || e.legal_name || e.name }))]} />
  );
}
