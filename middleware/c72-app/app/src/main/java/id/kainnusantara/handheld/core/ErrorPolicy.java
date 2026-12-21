package id.kainnusantara.handheld.core;

/**
 * Penanganan galat ERP berdasarkan {@code detail.code} lalu status HTTP. Pola dari agent U300 0.5
 * ({@code id.kubusteknologi.kn.u300.core.ErrorPolicy}, AUD-MW-06) disesuaikan untuk handheld: dua identitas
 * (perangkat & pengguna) diblokir terpisah; konflik bisnis TIDAK diulang; galat sementara diulang dengan ID sama.
 */
public final class ErrorPolicy {
    private ErrorPolicy() {}

    public enum Action {
        /** Gangguan sementara (jaringan, 5xx, 429, permintaan sama sedang diproses) → ulang dengan ID SAMA. */
        RETRY,
        /** Sesi pengguna habis/ditolak → login ulang operator yang sama; antrean tetap. */
        LOGIN_REQUIRED,
        /** Device key ditolak/perangkat dicabut → provisioning ulang (ber-PIN); antrean tetap. */
        DEVICE_BLOCKED,
        /** Antrean milik operator lain → tunggu operator itu login. */
        OTHER_OPERATOR,
        /** ID sama dengan isi berbeda → kerusakan data lokal; perlu peninjauan ber-PIN (jangan ganti ID). */
        IDEMPOTENCY,
        /** Ditolak permanen (izin/cakupan/validasi) → tampilkan, jangan ulang. */
        REJECTED
    }

    public static Action classify(int status, String code, Boolean retryable) {
        String c = code == null ? "" : code;
        switch (c) {
            case "DEVICE_KEY_REQUIRED":
            case "DEVICE_KEY_INVALID":
            case "DEVICE_DISABLED":
            case "DEVICE_NOT_HANDHELD":
                return Action.DEVICE_BLOCKED;
            case "OPERATOR_MISMATCH":
                return Action.OTHER_OPERATOR;
            case "IDEMPOTENCY_CONFLICT":
                return Action.IDEMPOTENCY;
            case "REQUEST_IN_PROGRESS":
            case "SAGA_IN_PROGRESS":
            case "EPC_GENERATION_FAILED":
                return Action.RETRY;
            default:
                break;
        }
        if (status <= 0) return Action.RETRY;                   // jaringan putus / timeout
        if (status == 401) return Action.LOGIN_REQUIRED;        // sesi ERP pengguna (device key punya kode sendiri)
        if (status == 408 || status == 425 || status == 429 || status >= 500) return Action.RETRY;
        if (Boolean.TRUE.equals(retryable)) return Action.RETRY;
        return Action.REJECTED;
    }

    /** Jeda ulang eksponensial (2 dtk … maks) dengan jitter ±20 %; menghormati Retry-After server. */
    public static long backoffMs(int attempts, long maxMs, long retryAfterMs, double jitter01) {
        long base = 2000L << Math.min(Math.max(attempts - 1, 0), 10);
        long capped = Math.min(maxMs, base);
        long withJitter = (long) (capped * (0.8 + 0.4 * Math.max(0, Math.min(1, jitter01))));
        return Math.max(withJitter, Math.max(0, retryAfterMs));
    }

    /** Teks untuk staf bila ERP tidak membalas JSON (proxy 502/504, halaman HTML, galat server tanpa isi). */
    public static final String SERVER_TROUBLE = "Server sedang bermasalah, coba lagi sebentar.";

    /** Teks bawaan framework / proxy (bukan pesan KNHOST) — tidak pernah ditampilkan ke staf apa adanya. */
    private static final java.util.Set<String> TRANSPORT_TEXT = new java.util.HashSet<>(java.util.Arrays.asList(
            "not found", "method not allowed", "internal server error", "bad gateway", "service unavailable",
            "gateway timeout", "unauthorized", "forbidden", "too many requests", "bad request", "unprocessable entity"));

    /**
     * Pesan galat untuk staf (ADAPTASI 0.5.0-lab): pesan KNHOST berkode/berbahasa Indonesia apa adanya; teks transport
     * mentah ("ERP HTTP 502", HTML proxy, "Not Found", daftar validasi JSON) diganti kalimat sehari-hari per kelas status.
     */
    public static String staffText(int status, String code, String message) {
        String c = code == null ? "" : code, m = message == null ? "" : message.trim();
        if ("NETWORK".equals(c) || status <= 0) return "Tidak tersambung ke ERP. Periksa Wi-Fi lalu coba lagi.";
        if ("VALIDATION".equals(c)) return "Isian ditolak ERP (bentuknya tidak sesuai) \u2014 periksa isian lalu coba lagi.";
        boolean raw = m.isEmpty() || m.startsWith("ERP HTTP") || m.startsWith("<")
                || (c.isEmpty() && TRANSPORT_TEXT.contains(m.toLowerCase(java.util.Locale.ROOT)));
        if (!raw) return m;
        if (status >= 500) return SERVER_TROUBLE;
        if (status == 401) return "Sesi login habis \u2014 silakan masuk lagi.";
        if (status == 403) return "Akun ini tidak punya izin untuk pekerjaan ini.";
        if (status == 404 || status == 405) return "Fitur atau data ini belum ada di ERP \u2014 minta admin memeriksa versi ERP.";
        if (status == 429) return "ERP sedang sibuk \u2014 coba lagi sebentar.";
        return "ERP menolak permintaan ini \u2014 coba lagi atau hubungi admin.";
    }

    public static String label(Action a) {
        switch (a) {
            case RETRY: return "gangguan sementara — dicoba ulang otomatis";
            case LOGIN_REQUIRED: return "sesi login habis — login ulang";
            case DEVICE_BLOCKED: return "perangkat ditolak/dicabut ERP — hubungi admin";
            case OTHER_OPERATOR: return "milik operator lain — terkirim saat operator itu login";
            case IDEMPOTENCY: return "isi antrean berubah — perlu peninjauan (PIN)";
            default: return "ditolak ERP — lihat pesan";
        }
    }
}
