package id.kainnusantara.handheld.core;

/**
 * Pengurai aliran SSE (text/event-stream) per baris, tanpa I/O: pemanggil menyuplai baris utuh (tanpa terminator).
 * Baris kosong = akhir event; {@code data:} berulang digabung dengan "\n"; baris komentar (": ...") = detak
 * → {@code onEvent("ping", null, null)}. Event tanpa {@code event:} bernama "message"; event tanpa data dan tanpa
 * nama diabaikan.
 */
public final class LiveStream {
    public interface Listener { void onEvent(String event, String id, String data); }

    private final Listener listener;
    private String event, id;
    private StringBuilder data;

    public LiveStream(Listener l) { this.listener = l; }

    public void line(String line) {
        if (line == null) return;
        if (line.isEmpty()) { dispatch(); return; }
        if (line.charAt(0) == ':') { listener.onEvent("ping", null, null); return; }
        int c = line.indexOf(':');
        String field = c < 0 ? line : line.substring(0, c);
        String value = c < 0 ? "" : line.substring(c + 1);
        if (value.startsWith(" ")) value = value.substring(1);
        switch (field) {
            case "event": event = value; break;
            case "id": id = value; break;
            case "data":
                if (data == null) data = new StringBuilder(); else data.append('\n');
                data.append(value);
                break;
            default: break; // retry: dan bidang tak dikenal diabaikan
        }
    }

    private void dispatch() {
        String ev = event, i = id, d = data == null ? null : data.toString();
        event = null; id = null; data = null;
        if (ev == null && d == null) return;
        listener.onEvent(ev == null ? "message" : ev, i, d);
    }
}
