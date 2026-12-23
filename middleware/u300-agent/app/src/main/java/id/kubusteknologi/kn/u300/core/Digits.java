package id.kubusteknologi.kn.u300.core;

/**
 * Papan angka 3×4 di layar (audit RB-04): U300 dioperasikan dengan monitor HDMI + mouse, mungkin tanpa keyboard
 * layar maupun fisik. Tombol: 1–9, 0, {@link #BACK} (hapus satu), {@link #CLEAR} (kosongkan). Tanpa Android.
 */
public final class Digits {
    private Digits() {}

    public static final String BACK = "⌫";
    public static final String CLEAR = "C";
    /** Urutan tombol baris demi baris (4 baris × 3 kolom). */
    public static final String[] KEYS = {"1", "2", "3", "4", "5", "6", "7", "8", "9", BACK, "0", CLEAR};

    /** Isi baru setelah tombol ditekan; hanya digit yang dipertahankan, paling banyak {@code maxLen}. */
    public static String press(String current, String key, int maxLen) {
        String cur = current == null ? "" : current.replaceAll("[^0-9]", "");
        if (CLEAR.equals(key)) return "";
        if (BACK.equals(key)) return cur.isEmpty() ? "" : cur.substring(0, cur.length() - 1);
        if (key != null && key.length() == 1 && Character.isDigit(key.charAt(0)) && cur.length() < Math.max(1, maxLen)) return cur + key;
        return cur;
    }
}
