package id.kainnusantara.handheld;

import android.content.Intent;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.inputmethod.EditorInfo;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONObject;

import java.util.Arrays;
import java.util.Map;

import id.kainnusantara.handheld.core.Json;
import id.kainnusantara.handheld.core.OperatorCache;

/**
 * Login operator memakai akun ERP biasa (`/api/auth/login`) lalu mengikat operator ke perangkat
 * (`/api/handheld/session/start` — menutup sesi operator sebelumnya = ganti operator). Sandi hanya di memori.
 * Antrean milik operator lain tidak dikirim atas nama operator ini.
 */
public final class LoginActivity extends BaseActivity {
    private EditText email, password;
    private Ui.Banner banner;
    private Ui.Action enter;
    private boolean busy;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        JSONObject cfg = Json.parseOrEmpty(app.store.kv("device.config", "")).optJSONObject("device");
        String place = Json.str(cfg, "site_name").isEmpty() ? Json.str(cfg, "warehouse_name") : Json.str(cfg, "site_name");
        LinearLayout body = Ui.hero(this, "Masuk operator", "Alat " + Json.str(cfg, "code") + (place.isEmpty() ? "" : " · " + place));
        banner = Ui.banner(body);
        if (!app.profile.commissioned) banner.show(Ui.TONE_WARN, "Alat ini belum lulus uji meja (commissioning) — setelan radio masih titik awal.");

        LinearLayout c = Ui.card(this);
        body.addView(c);
        Ui.label(c, "Email ERP");
        email = Ui.field(c, "nama@kainnusantara.id", app.store.kv("last.email", ""), InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS);
        Ui.label(c, "Password");
        password = Ui.field(c, "Password", "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        password.setTypeface(Ui.font(400));   // tipe sandi memaksa huruf monospace — samakan dengan isian lain
        password.setImeOptions(EditorInfo.IME_ACTION_DONE);
        password.setOnEditorActionListener((v, id, ev) -> { if (id == EditorInfo.IME_ACTION_DONE) { login(); return true; } return false; });
        LinearLayout gap = Ui.col(this);
        gap.setPadding(0, Ui.dp(this, 8), 0, 0);
        c.addView(gap);
        enter = Ui.action(gap, R.drawable.ic_arrow_right, "Masuk", v -> login());

        Map<String, Integer> others = app.store.pendingByUser();
        if (!others.isEmpty()) {
            StringBuilder s = new StringBuilder("Kiriman belum terkirim di alat ini:");
            for (Map.Entry<String, Integer> e : others.entrySet())
                s.append("\n• ").append(e.getValue()).append(" milik ").append(app.store.kv("user.name." + e.getKey(), e.getKey()));
            s.append("\nTiap kiriman hanya dikirim saat pemiliknya masuk.");
            Ui.banner(body).show(Ui.TONE_INFO, s.toString());
        }
        TextView diag = Ui.plain(this, "Mode diagnostik (teknisi, PIN)", 14, Ui.BRAND, 700);
        diag.setGravity(Gravity.CENTER);
        diag.setPadding(0, Ui.dp(this, 16), 0, Ui.dp(this, 16));
        diag.setOnClickListener(v -> startActivity(new Intent(this, DiagnosticsActivity.class)));
        body.addView(diag, Ui.fill());
    }

    /** Gagal login = salah sandi, bukan sesi habis — jangan dialihkan ke layar ini lagi. */
    @Override void onLoginRequired() { }

    private void login() {
        if (busy) return;
        String e = email.getText().toString().trim();
        char[] pw = password.getText().toString().toCharArray();
        if (e.isEmpty() || pw.length == 0) { banner.show(Ui.TONE_WARN, "Isi email dan password dulu."); return; }
        password.setText("");
        busy = true;
        enter.set(R.drawable.ic_refresh, "Masuk…").enabled(false);
        banner.hide();
        bg(() -> {
            JSONObject res = app.api.login(e, pw);
            Arrays.fill(pw, '\0');
            String token = Json.str(res, "token");
            if (token.isEmpty()) throw new IllegalStateException("ERP tidak mengembalikan token sesi.");
            app.secure.put("user_token", token);
            return app.api.sessionStart();
        }, me -> {
            JSONObject u = me.optJSONObject("user"), op = me.optJSONObject("operator_session");
            // Cache baca (snapshot + daftar sesi terakhir) milik operator sebelumnya tidak boleh tampil di operator baru.
            if (OperatorCache.onLogin(app.store, Json.str(u, "id"))) app.store.audit("Operator berganti — cache baca lokal dibuang (antrean tetap)");
            app.store.set("last.email", e);
            app.store.set("user.id", Json.str(u, "id"));
            app.store.set("user.name", Json.str(u, "name"));
            app.store.set("user.name." + Json.str(u, "id"), Json.str(u, "name"));
            app.store.set("op.session", Json.str(op, "id"));
            app.store.set("me", me.toString());
            app.store.audit("Login operator " + Json.str(u, "email") + " (sesi " + Json.str(op, "id") + ")");
            app.requestSync();
            app.refreshProfile(true);   // K-RFID-14: nilai "Radio C5" terbaru dari ERP sesudah operator masuk
            startActivity(new Intent(this, HomeActivity.class));
            finish();
        }, ex -> {
            Arrays.fill(pw, '\0');
            busy = false;
            app.secure.remove("user_token");
            enter.set(R.drawable.ic_arrow_right, "Masuk").enabled(true);
            banner.show(Ui.TONE_BAD, "Gagal masuk: " + friendly(ex));
        });
    }
}
