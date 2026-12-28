/**
 * CustomerQueuePanel (Meja gelombang 2, Task 8) — panel pop-up antrean `pelanggan_tanpa_sales` (Meja Admin Sales).
 * Baris ber-`ref_type` customer berarti dua hal di meja berbeda (pelanggan tanpa sales vs uang masuk), jadi panel ini
 * dikunci ke ANTREAN (`queue:pelanggan_tanpa_sales`), bukan ke jenis dokumen. Isi: fakta pelanggan dari baris
 * (kode · PT · umur) + ringkasan pelanggannya (`PelangganRingkas`): kontak, alamat, pesanan, dan siapa yang terakhir melayaninya.
 * Aksi "Tetapkan sales" ada di kaki pop-up (`DeskRowDetail`).
 */
import { GenericPanel } from "./GenericDeskPanel";
import { permsOf } from "./deskPerms";
import PelangganRingkas from "./PelangganRingkas";

// Kode & nama sudah ada di judul pop-up; lencana/PT/umur di subjudul; kotanya ada di alamat.
const DI_JUDUL = ["badge", "entity_id", "age", "subtitle"];

export default function CustomerQueuePanel({ row, queue, currentUser, testPrefix = "desk", pt = "" }) {
  const perms = permsOf(currentUser);
  return (
    <div className="grid gap-3">
      <PelangganRingkas id={row.ref_id} nama={row.title} kota={row.subtitle} perms={perms} testPrefix={testPrefix} />
      <GenericPanel row={row} queue={queue} p={testPrefix} pt={pt} except={DI_JUDUL} />
    </div>
  );
}
