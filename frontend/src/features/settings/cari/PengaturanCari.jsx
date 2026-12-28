/**
 * PengaturanCari (G7-L6) — kotak "Cari di semua pengaturan" di ujung kanan bilah tab SEMUA halaman Pengaturan.
 *
 * Menggantikan layar "Cari Semua Pengaturan": di mana pun pengguna berada di Pengaturan, aturan apa pun bisa dicari,
 * dibaca, dan diubah di tempat (mesin yang sama, `useSettingsBrowser`). Selama ada yang dicari, isi halaman di bawahnya
 * disembunyikan lewat CSS (`.cfg-cari-global.is-aktif ~ *`), tidak dilepas, supaya isian yang belum disimpan tidak hilang.
 * Layar `settings-cfg-*` dan Riwayat & Kesehatan punya kotak yang sama di bilahnya sendiri, jadi tidak digambar dua kali.
 * Yang tampil mengikuti izin server; peran tanpa hak baca pengaturan tidak melihat kotaknya.
 */
import { Suspense, lazy, useEffect, useState } from "react";
import { DiUjungBilah } from "../../../components/HubTabs";
import SearchInput from "../../../components/SearchInput";
import { useAppNav } from "../../../context/AppNavContext";
import { HUB_TABS } from "../../../config/hubTabs";

// Mesin pengaturan cukup besar: dimuat saat pertama kali ada yang dicari.
const HasilCari = lazy(() => import("./HasilCari"));

/** Halaman yang sudah punya kotak cari yang sama di bilahnya. */
export const punyaKotakSendiri = (view) => /^settings-cfg-/.test(view) || view === "settings-config";

/** Halaman Pengaturan mana pun (tab hub `settings-*`). */
const HALAMAN = new Set(Object.keys(HUB_TABS).filter((h) => h.startsWith("settings-"))
  .flatMap((h) => HUB_TABS[h].map((t) => t.view)));
export const halamanPengaturan = (view) => HALAMAN.has(view);

export default function PengaturanCari({ view, selectedEntity, entities = [] }) {
  const { canOpen } = useAppNav();
  const [q, setQ] = useState("");
  useEffect(() => { setQ(""); }, [view]);
  if (!halamanPengaturan(view) || punyaKotakSendiri(view) || !canOpen("settings-config")) return null;
  const aktif = q.trim().length > 0;
  return (
    <div className={`cfg-cari-global${aktif ? " is-aktif" : ""}`} data-testid="pengaturan-cari">
      <DiUjungBilah><SearchInput value={q} onChange={setQ} placeholder="Cari di semua pengaturan" testId="pengaturan-cari-isian" className="cfg-cari" /></DiUjungBilah>
      {aktif ? (
        <Suspense fallback={<p className="cfg-hint">Memuat pengaturan…</p>}>
          <HasilCari q={q} onQ={setQ} selectedEntity={selectedEntity} entities={entities} />
        </Suspense>
      ) : null}
    </div>
  );
}
