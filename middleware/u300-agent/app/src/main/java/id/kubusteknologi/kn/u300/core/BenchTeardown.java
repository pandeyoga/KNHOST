package id.kubusteknologi.kn.u300.core;

import java.util.ArrayList;
import java.util.List;

/**
 * Urutan penutupan butir uji meja (temuan review I-2). {@code stopInventory()} SDK selalu true dan callback sunyi
 * tanpa tag di medan tidak membuktikan RF berhenti; bila setelan asal (daya asal — mungkin 30 dBm — dan mask semua
 * port) ditulis balik saat RF masih menyala, pengaman daya/port dilanggar. Maka: bila inventory pernah dimulai dan
 * modul belum di-free, {@link Step#FREE_RF} dulu (free() mematikan catu modul = RF mati), lalu {@link Step#REINIT}
 * hanya untuk memulihkan, {@link Step#RESTORE}, dan {@link Step#FREE} di akhir. Tanpa Android.
 */
public final class BenchTeardown {
    private BenchTeardown() {}

    public enum Step { FREE_RF, REINIT, RESTORE, FREE }

    /**
     * @param inventoryStarted startInventoryTag pernah dipanggil di butir ini
     * @param alreadyFreed     modul sudah di-free (mis. callback tidak sunyi dalam 3 dtk)
     * @param anyChange        ada setelan yang diubah (antena/daya/Gen2/region) dan harus dikembalikan
     */
    public static List<Step> plan(boolean inventoryStarted, boolean alreadyFreed, boolean anyChange) {
        List<Step> out = new ArrayList<>();
        if (inventoryStarted && !alreadyFreed) out.add(Step.FREE_RF);
        boolean rfOff = alreadyFreed || inventoryStarted;
        if (anyChange) {
            if (rfOff) out.add(Step.REINIT);
            out.add(Step.RESTORE);
        }
        out.add(Step.FREE);
        return out;
    }
}
