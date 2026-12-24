/**
 * SaringHp — di komputer isinya (dropdown saringan) tampil sebaris di `ListToolbar`; di HP semuanya masuk ke satu tombol
 * "Saring" yang membuka lembar pilihan. Angka di tombol = jumlah saringan yang sedang dipakai.
 *
 *   <ListToolbar …>
 *     <SearchInput … />
 *     <SaringHp testId="po-saring" aktif={jumlahSaringan} onReset={kosongkan}><FilterSelect … /><LineFilter … /></SaringHp>
 *   </ListToolbar>
 */
import { useState } from "react";
import { SlidersHorizontal } from "lucide-react";
import useIsMobile from "../hooks/useIsMobile";
import Button from "./Button";
import DetailPopup from "./DetailPopup";

export default function SaringHp({ children, aktif = 0, onReset, testId = "saring" }) {
  const hp = useIsMobile();
  const [buka, setBuka] = useState(false);
  if (!hp) return <>{children}</>;
  return (
    <>
      <Button icon={SlidersHorizontal} testId={testId} aria-expanded={buka} onClick={() => setBuka(true)}>Saring{aktif > 0 ? ` (${aktif})` : ""}</Button>
      <DetailPopup open={buka} onClose={() => setBuka(false)} title="Saring" testId={`${testId}-lembar`} maxWidth="max-w-md"
        footer={<>
          {aktif > 0 && onReset && <Button testId={`${testId}-hapus`} onClick={() => { onReset(); setBuka(false); }}>Hapus saringan</Button>}
          <Button jenis="utama" testId={`${testId}-pakai`} onClick={() => setBuka(false)}>Tampilkan</Button>
        </>}>
        <div className="grid gap-3 [&>*]:!w-full [&>span>button]:!w-full">{children}</div>
      </DetailPopup>
    </>
  );
}
