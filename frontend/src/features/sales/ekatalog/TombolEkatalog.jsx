/**
 * TombolEkatalog (G8-A) — satu tombol di etalase: buka form e-katalog untuk pelanggan yang sedang dilayani. Tampil hanya bagi
 * akun yang boleh membuat katalog. `onOpen` = jalur aplikasi HP (tanpa navigasi menu komputer).
 */
import { Share2 } from "lucide-react";
import Button from "../../../components/Button";
import { canCurrent } from "../../../config/roles";
import { useAppNav } from "../../../context/AppNavContext";

export default function TombolEkatalog({ customer = null, onOpen = null }) {
  const { go, canOpen } = useAppNav();
  if (!canCurrent("ekatalog", "create") || !(onOpen || canOpen("ekatalog"))) return null;
  return (
    <Button kecil icon={Share2} testId="etalase-ekatalog"
      onClick={() => (onOpen ? onOpen() : go("ekatalog", { preset: { buat: true, customer } }))}>Bagikan katalog</Button>
  );
}
