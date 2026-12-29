/**
 * Menyimpan perubahan susunan gudang. Layarnya mengirim perubahannya saja (`ubah(zones, isi, dasar)`); di sini perubahan itu dipasang di susunan terbaru yang
 * diketahui dan dikirim bersama nomornya. Ditolak karena orang lain baru menyimpan: susunan terbaru dibaca, lalu dicoba lagi.
 *
 * `awal` = susunan saat jendelanya dibuka (`susunan.dasar` waktu itu), `sentuh` = bagian yang diisi di jendela itu. Di SETIAP simpan bagian itu dibandingkan
 * dengan keadaannya saat jendela dibuka, bukan saat terakhir dimuat: layarnya memuat ulang diam-diam selagi orangnya mengetik, dan menekan Simpan dua kali
 * tidak mengubah kenyataan bahwa isiannya berangkat dari susunan lama. Berbeda = tidak ditimpa, sampai jendelanya dibuka ulang.
 */
import { useCallback, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { normalizeZones } from "./locUtils";
import { potret } from "./susunan";

const salin = (x) => JSON.parse(JSON.stringify(x));

export default function useSusunan({ whId, loc, muat }) {
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");

  const simpan = useCallback(async (ubah, { awal = null, sentuh = [], kabar = "Susunan gudang tersimpan" } = {}) => {
    setSibuk(true); setGalat("");
    let dasar = loc, alasan = "";
    const asal = awal ? normalizeZones(awal.zones) : null;
    const tertinggal = () => { const kini = normalizeZones(dasar.zones); return Boolean(asal) && sentuh.some((t) => potret(asal, t) !== potret(kini, t)); };
    try {
      for (let coba = 0; coba < 6; coba += 1) {
        if (tertinggal()) {
          setGalat("Bagian ini diubah orang lain sejak jendela ini dibuka, jadi isian Anda belum disimpan. Tutup jendela ini, lihat susunan terbarunya, lalu ubah lagi bila masih perlu.");
          return false;
        }
        const zones = salin(normalizeZones(dasar.zones));
        const isi = {};                      // `isi.tanda` = tanda di denah, hanya dikirim bila diubah
        const pesan = ubah(zones, isi, dasar);
        if (typeof pesan === "string") { setGalat(pesan); return false; }
        try {
          await axios.put(`${API}/warehouses/${whId}/structure`, { zones, rev: dasar.rev, migration_reason: alasan, ...isi });
          notifySuccess(typeof kabar === "function" ? kabar() : kabar, alasan ? "Perpindahan alamatnya ikut tercatat." : "");
          await muat();
          return true;
        } catch (e) {
          const d = e?.response?.data?.detail || {};
          if (d.code === "LOCATION_MIGRATION_REASON" && !alasan) {
            alasan = await askReason({ title: "Kenapa susunannya diubah?", message: d.message, reasonLabel: "Alasan", confirmLabel: "Simpan" });
            if (!alasan) return false;
          } else if (d.code === "SUSUNAN_BERUBAH") {
            dasar = (await axios.get(`${API}/warehouses/${whId}/locations`)).data;
            if (tertinggal()) await muat();
          } else throw e;
        }
      }
      setGalat("Susunan gudang ini sedang banyak diubah orang lain. Coba simpan lagi sebentar lagi.");
      return false;
    } catch (e) {
      setGalat(apiErrorText(e, "Susunan belum tersimpan. Coba lagi."));
      return false;
    } finally { setSibuk(false); }
  }, [whId, loc, muat]);

  return { simpan, sibuk, galat, setGalat, dasar: loc };
}
