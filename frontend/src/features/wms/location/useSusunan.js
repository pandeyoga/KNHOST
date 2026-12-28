/**
 * Menyimpan perubahan susunan gudang. Layarnya mengirim perubahannya saja (`ubah(zones)`); di sini perubahan itu dipasang di susunan terakhir yang
 * dilihat dan dikirim bersama nomornya. Ditolak karena orang lain baru menyimpan: susunan terbaru dibaca, lalu dicoba lagi selama bagian yang diubah
 * (`sentuh`) belum disentuh orang lain. Bagian yang sama sudah diubah orang lain = tidak ditimpa, orangnya diberi tahu.
 */
import { useCallback, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { normalizeZones } from "./locUtils";
import { bagian } from "./susunan";

const salin = (x) => JSON.parse(JSON.stringify(x));

export default function useSusunan({ whId, loc, muat }) {
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");

  const simpan = useCallback(async (ubah, { sentuh = [], kabar = "Susunan gudang tersimpan" } = {}) => {
    setSibuk(true); setGalat("");
    let dasar = loc, alasan = "";
    try {
      for (let coba = 0; coba < 6; coba += 1) {
        const zones = salin(normalizeZones(dasar.zones));
        const isi = {};                      // `isi.tanda` = tanda di denah, hanya dikirim bila diubah
        const pesan = ubah(zones, isi);
        if (typeof pesan === "string") { setGalat(pesan); return false; }
        try {
          await axios.put(`${API}/warehouses/${whId}/structure`, { zones, rev: dasar.rev, migration_reason: alasan, ...isi });
          notifySuccess(kabar, alasan ? "Perpindahan alamatnya ikut tercatat." : "");
          await muat();
          return true;
        } catch (e) {
          const d = e?.response?.data?.detail || {};
          if (d.code === "LOCATION_MIGRATION_REASON" && !alasan) {
            alasan = await askReason({ title: "Kenapa susunannya diubah?", message: d.message, reasonLabel: "Alasan", confirmLabel: "Simpan" });
            if (!alasan) return false;
          } else if (d.code === "SUSUNAN_BERUBAH") {
            const baru = (await axios.get(`${API}/warehouses/${whId}/locations`)).data;
            const sama = sentuh.every((id) => JSON.stringify(bagian(normalizeZones(dasar.zones), id)) === JSON.stringify(bagian(normalizeZones(baru.zones), id)));
            dasar = baru;
            if (!sama) {
              await muat();
              setGalat("Bagian ini baru saja diubah orang lain. Tutup jendela ini, lihat susunan terbarunya, lalu ubah lagi bila masih perlu.");
              return false;
            }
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

  return { simpan, sibuk, galat, setGalat };
}
