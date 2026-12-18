package id.kubusteknologi.kn.u300;

import com.sun.net.httpserver.HttpServer;
import id.kubusteknologi.kn.u300.core.AntennaGuard;
import id.kubusteknologi.kn.u300.core.OriginRule;
import id.kubusteknologi.kn.u300.core.PinLock;
import org.json.JSONArray;
import org.json.JSONObject;

import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Jalur layanan untuk uji lab (audit pra-perangkat 10 Des, Tugas 2): aturan origin HTTP lab (RE-01) di provisioning
 * maupun di setiap permintaan Api, pemeriksaan sambungan antena (RE-03), builtin_service.action block_after_init
 * (RE-05) dan batas daya konduksi (RL-02) — semua fail-closed.
 */
public class LabPathTest {
    static int checks;
    static void check(boolean v, String label) { checks++; if (!v) throw new AssertionError("check " + checks + ": " + label); }
    interface Action { void run() throws Exception; }
    static String error(Action a) { try { a.run(); return null; } catch (Exception e) { return e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage(); } }
    static boolean ok(String origin, boolean cleartext) { return OriginRule.problem(origin, cleartext) == null; }
    static JSONObject cfg() { return Json.parse(Config.simulation().toString()); }
    static JSONObject params(JSONObject c) throws Exception { return c.getJSONObject("hardware_profile").getJSONObject("parameters"); }
    static JSONObject tuning(JSONObject c) throws Exception { return params(c).getJSONObject("agent_tuning"); }
    static JSONObject radio(JSONObject c) throws Exception { return params(c).getJSONObject("radio"); }
    /** Profil perangkat (bukan simulasi) terkomisi, daya per port {@code dbm}. */
    static JSONObject device(int dbm) throws Exception {
        JSONObject c = cfg(); params(c).put("commissioned", true);
        radio(c).put("antenna_power_dbm", Json.obj("1", dbm, "2", dbm, "3", dbm));
        return c;
    }
    static Map<Integer, Boolean> ports(int... connected) { Map<Integer, Boolean> m = new TreeMap<>(); for (int p = 1; p <= 16; p++) m.put(p, false); for (int p : connected) m.put(p, true); return m; }

    public static void main(String[] args) throws Exception {
        // ---- RE-01: origin — HTTPS selalu; HTTP hanya build debug + loopback / RFC1918, literal saja
        check(ok("https://erp.example.com", false) && ok("https://erp.example.com", true) && ok("HTTPS://erp.example.com:8443", false), "https origin boleh (debug & release)");
        check(!ok("http://127.0.0.1:8001", false) && OriginRule.problem("http://127.0.0.1:8001", false).contains("HTTPS"), "release: http ditolak walau loopback");
        for (String o : new String[]{"http://127.0.0.1:8001", "http://127.255.255.254", "http://localhost:8001", "http://LOCALHOST", "http://[::1]:8001",
                "http://[0:0:0:0:0:0:0:1]", "http://[::0001]", "http://10.0.0.1", "http://10.255.255.255:8001", "http://172.16.0.1",
                "http://172.31.255.254", "http://192.168.0.1:8001", "http://192.168.255.255"})
            check(ok(o, true), "debug: http boleh ke " + o);
        for (String o : new String[]{"http://172.15.255.255", "http://172.32.0.1", "http://192.169.0.1", "http://192.167.255.255", "http://11.0.0.1",
                "http://9.255.255.255", "http://8.8.8.8", "http://169.254.1.1", "http://0.0.0.0", "http://100.64.0.1", "http://128.0.0.1",
                "http://[::2]", "http://[1::]", "http://[::ffff:127.0.0.1]", "http://[fe80::1%25eth0]", "http://[::1:0]",
                "http://010.0.0.1", "http://10.0.0", "http://10.0.0.1.5", "http://0x0a.0.0.1", "http://167772161", "http://256.0.0.1",
                "http://10.0.0.01", "http://laptop.local:8001", "http://localhost.", "http://my-erp", "http://10.0.0.1.nip.io",
                "http://sub.localhost"})
            check(!ok(o, true), "debug: http ditolak ke " + o);
        check(OriginRule.problem("http://8.8.8.8", true).contains("8.8.8.8"), "pesan menyebut host yang ditolak");
        for (String o : new String[]{"http://127.0.0.1:8001/api", "https://erp.example.com/", "https://u:p@erp.example.com", "https://erp.example.com?x=1",
                "https://erp.example.com#f", "http://127.0.0.1:70000", "ftp://127.0.0.1", "erp.example.com", "127.0.0.1:8001", "", "   ",
                "http://", "https:///x", "http://exa mple.com"})
            check(!ok(o, true), "bukan origin bersih ditolak: '" + o + "'");
        check(!ok(null, true), "origin null ditolak");
        check(OriginRule.privateHost("[::1]") && OriginRule.privateHost("::1") && OriginRule.privateHost("localhost") && !OriginRule.privateHost(null)
                && !OriginRule.privateHost("[]") && !OriginRule.privateHost(""), "privateHost: kurung siku IPv6, kosong/null");

        // ---- RE-01: Api memeriksa ulang origin tersimpan di setiap permintaan (provisioning lama/rusak tidak lolos)
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        AtomicInteger hits = new AtomicInteger();
        server.createContext("/api/rfid/v2/test", x -> { hits.incrementAndGet(); byte[] b = "{\"ok\":true}".getBytes(StandardCharsets.UTF_8); x.sendResponseHeaders(200, b.length); x.getResponseBody().write(b); x.close(); });
        server.start();
        try {
            String local = "http://127.0.0.1:" + server.getAddress().getPort();
            Api release = api(local, false);
            String e1 = error(() -> release.call("GET", "/test", null, null));
            check(e1 != null && e1.contains("HTTPS") && hits.get() == 0, "Api release: http loopback ditolak sebelum koneksi");
            boolean typed = false; try { release.call("GET", "/test", null, null); } catch (Api.OriginRejected expected) { typed = true; }
            check(typed, "Api: penolakan origin bertipe OriginRejected (layar menampilkan alasannya)");
            check(api(local, true).call("GET", "/test", null, null).getBoolean("ok") && hits.get() == 1, "Api debug: http loopback tersambung");
            check(error(() -> api("http://8.8.8.8:9", true).call("GET", "/test", null, null)).contains("8.8.8.8"), "Api debug: http publik ditolak");
            check(error(() -> api(local + "/x", true).call("GET", "/test", null, null)) != null && hits.get() == 1, "Api: origin tersimpan ber-path ditolak");
            check(error(() -> api("", true).call("GET", "/test", null, null)) != null, "Api: origin kosong ditolak");
        } finally { server.stop(0); }

        // ---- RE-03: sambungan antena (getAntennaConnectState) sebelum inventory
        check(AntennaGuard.mode(null).equals("block") && AntennaGuard.mode(JSONObject.NULL).equals("block") && AntennaGuard.mode("warn").equals("warn"), "mode: bawaan block, warn diterima");
        for (Object bad : new Object[]{"Block", "ignore", "", 1, true}) check(error(() -> AntennaGuard.mode(bad)) != null, "mode tidak dikenal ditolak: " + bad);
        List<String> wanted = Arrays.asList("1", "2", "3");
        check(AntennaGuard.missing(ports(1), wanted).equals(Arrays.asList("2", "3")), "port profil tanpa antena terdaftar");
        check(AntennaGuard.missing(null, wanted).equals(wanted) && AntennaGuard.missing(new TreeMap<>(), Collections.singletonList("1")).size() == 1, "status tak terbaca → semua port profil belum terbukti");
        check(AntennaGuard.missing(ports(1), Arrays.asList("1", "x")).equals(Collections.singletonList("x")), "id port rusak = belum terbukti");
        JSONObject all = AntennaGuard.step(ports(1, 2, 3), null, wanted, "block");
        check(all.getBoolean("ok") && !all.getBoolean("blocks") && all.getString("item").equals("antenna_connect") && all.getJSONObject("connected").getBoolean("2")
                && !all.getJSONObject("connected").getBoolean("4"), "semua tersambung → lolos, status per port di laporan");
        JSONObject miss = AntennaGuard.step(ports(1), null, wanted, "block");
        check(!miss.getBoolean("ok") && miss.getBoolean("blocks") && miss.getString("note").contains("2, 3") && miss.getJSONArray("missing").length() == 2, "block: port 2,3 tanpa antena → tidak mulai");
        JSONObject warn = AntennaGuard.step(ports(1), null, wanted, "warn");
        check(!warn.getBoolean("ok") && !warn.getBoolean("blocks") && warn.getString("note").startsWith("PERINGATAN"), "warn: dicatat, tetap mulai");
        JSONObject unreadable = AntennaGuard.step(ports(1, 2, 3), "RuntimeException: uart", wanted, "block");
        check(!unreadable.getBoolean("ok") && unreadable.getBoolean("blocks") && unreadable.getString("note").contains("tidak terbaca"), "galat baca → block (fail-closed) walau peta terisi");
        check(AntennaGuard.step(null, null, wanted, "block").getBoolean("blocks") && AntennaGuard.step(new TreeMap<>(), null, wanted, "block").getBoolean("blocks"), "daftar null/kosong → block");
        check(!AntennaGuard.step(null, "x", wanted, "warn").getBoolean("blocks"), "warn tetap mulai saat status tak terbaca (pilihan sadar profil)");
        check(AntennaGuard.step(ports(1), null, wanted, "bogus").getBoolean("blocks"), "mode tak dikenal di step → block");
        // ---- review T2 M3: peringatan warn tampil (layar/telemetry); block & ok tidak menghasilkan peringatan
        JSONArray rep = new JSONArray().put(warn).put(Json.obj("item", "power_cap", "ok", true));
        check(AntennaGuard.warning(rep).startsWith("PERINGATAN") && AntennaGuard.warning(rep).contains("2, 3"), "warn: peringatan diambil dari laporan setelan");
        check(AntennaGuard.warning(new JSONArray().put(all)).isEmpty() && AntennaGuard.warning(new JSONArray().put(miss)).isEmpty()
                && AntennaGuard.warning(new JSONArray()).isEmpty() && AntennaGuard.warning(null).isEmpty(), "ok/block/kosong → tanpa peringatan");
        check(AntennaGuard.warning(new JSONArray().put(Json.obj("item", "antenna_connect", "ok", false))).isEmpty(), "langkah tanpa 'blocks' → bukan peringatan (anggap block)");

        // ---- RL-04 / review T2 N-2: kunci PIN 60 dtk pada jam monotonik (elapsedRealtime) + identitas boot
        PinTerminal pin = new PinTerminal("boot-A", 500_000L, 1_765_000_000_000L);
        for (int i = 0; i < 5; i++) check(!pin.wrong(), "salah ke-" + (i + 1) + " diperiksa");
        check(pin.fails == 5 && pin.locked(), "5 PIN salah → terkunci");
        check(!pin.wrong() && pin.fails == 5, "terkunci: PIN tidak diperiksa, hitungan tidak berubah");
        // jam dinding dimundurkan (1 dtk / 1 jam / 1 tahun) — tidak berpengaruh, kunci tetap sampai elapsed berakhir
        for (long back : new long[]{1_000L, 3_600_000L, 365L * 86_400_000L}) { pin.wall -= back; check(pin.locked(), "jam mundur " + back + " ms → tetap terkunci"); }
        // jam dinding dimajukan — juga tidak berpengaruh
        for (long fwd : new long[]{61_000L, 86_400_000L}) { pin.wall += fwd; check(pin.locked(), "jam maju " + fwd + " ms → tetap terkunci"); }
        pin.elapsed += 59_999; check(pin.locked(), "elapsed 59,999 dtk → masih terkunci");
        // berakhir normal (boot sama) → hitungan mulai dari 0: satu salah tidak langsung mengunci (RL-04)
        pin.elapsed += 1; check(!pin.locked(), "elapsed 60 dtk → kunci habis");
        check(!pin.wrong() && pin.fails == 1 && !pin.locked(), "salah pertama sesudah kunci habis tidak mengunci lagi");
        // reboot saat terkunci → tidak terkunci, tetapi hitungan dipertahankan → satu salah berikut langsung mengunci lagi
        PinTerminal r = new PinTerminal("boot-A", 500_000L, 1_765_000_000_000L);
        for (int i = 0; i < 5; i++) r.wrong();
        check(r.locked(), "sebelum reboot: terkunci");
        r.reboot("boot-B", 20_000L);
        check(!r.locked() && r.fails == 5, "reboot → tidak terkunci, hitungan 5 dipertahankan");
        check(!r.wrong() && r.fails == 6 && r.locked(), "reboot: satu salah → terkunci lagi (tidak ada percobaan tak terbatas)");
        r.reboot("boot-C", 15_000L); check(r.right() && r.fails == 0 && !r.locked(), "PIN benar sesudah reboot → hitungan 0");
        // reboot ketika elapsed baru lebih besar dari akhir kunci lama tidak membuat kunci dianggap habis-normal
        PinTerminal r2 = new PinTerminal("boot-A", 10_000L, 0L);
        for (int i = 0; i < 5; i++) r2.wrong();
        r2.reboot("boot-B", 900_000L);
        check(PinLock.state(r2.lockBoot, r2.lockEnd, r2.boot, r2.elapsed) == PinLock.State.OTHER_BOOT && !r2.wrong() && r2.locked(), "reboot dengan elapsed besar → boot lain, salah berikut mengunci");
        // anomali: boot sama tetapi sisa kunci > 60 dtk (mustahil secara monotonik) → diperlakukan boot lain (hitungan tetap)
        check(PinLock.state("b", 200_000L, "b", 100_000L) == PinLock.State.OTHER_BOOT && PinLock.priorFails(5, "b", 200_000L, "b", 100_000L) == 5, "sisa > 60 dtk → boot lain, hitungan tetap");
        check(PinLock.state("", 0, "b", 1) == PinLock.State.NONE && PinLock.priorFails(3, "", 0, "b", 1) == 3 && PinLock.priorFails(-1, "", 0, "b", 1) == 0, "belum pernah terkunci → hitungan tersimpan");
        check(PinLock.state("b", 70_000L, "", 10_000L) == PinLock.State.OTHER_BOOT && !PinLock.locked("b", 70_000L, null, 10_000L), "boot tak terbaca → bukan kunci aktif, hitungan tetap");
        check(PinLock.lockEndAfter(4, 1_000) == 0 && PinLock.lockEndAfter(5, 1_000) == 61_000 && PinLock.lockEndAfter(9, 1_000) == 61_000, "salah ke-5 dan seterusnya mengunci 60 dtk");

        // ---- RE-03/RE-05: pengaturan profil diterima & divalidasi fail-closed di Config
        Config d = new Config(cfg(), "SIM-GATE", true);
        check("block".equals(d.antennaConnectCheck) && "block".equals(d.builtinAction) && d.builtinBlocksBeforeInit() && d.builtinBlocksAfterInit(), "bawaan: antenna_connect_check=block, builtin action=block (sebelum & sesudah init)");
        JSONObject c = cfg(); tuning(c).put("antenna_connect_check", "warn");
        check("warn".equals(new Config(c, "SIM-GATE", true).antennaConnectCheck), "antenna_connect_check=warn diterima");
        c = cfg(); tuning(c).put("antenna_connect_check", JSONObject.NULL);
        check("block".equals(new Config(c, "SIM-GATE", true).antennaConnectCheck), "antenna_connect_check null → block");
        for (Object bad : new Object[]{"ignore", "BLOCK", 0, false}) {
            JSONObject b = cfg(); tuning(b).put("antenna_connect_check", bad);
            check(error(() -> new Config(b, "SIM-GATE", true)) != null, "antenna_connect_check tidak valid ditolak: " + bad);
        }
        c = cfg(); tuning(c).put("builtin_service", Json.obj("ports", new JSONArray().put(9160).put(9260), "action", "block_after_init"));
        Config bai = new Config(c, "SIM-GATE", true);
        check(!bai.builtinBlocksBeforeInit() && bai.builtinBlocksAfterInit(), "block_after_init: port diperiksa hanya sesudah init()");
        c = cfg(); tuning(c).put("builtin_service", Json.obj("action", "warn"));
        Config w = new Config(c, "SIM-GATE", true);
        check(!w.builtinBlocksBeforeInit() && !w.builtinBlocksAfterInit(), "warn: tidak menghentikan start");
        for (Object bad : new Object[]{"block-after-init", "skip", 1}) {
            JSONObject b = cfg(); tuning(b).put("builtin_service", Json.obj("action", bad));
            check(error(() -> new Config(b, "SIM-GATE", true)) != null, "builtin_service.action tidak valid ditolak: " + bad);
        }
        check(d.summary().getString("antenna_connect_check").equals("block") && d.summary().getString("builtin_action").equals("block"), "ringkasan telemetry memuat pengaturan");

        // ---- RL-02: batas daya konduksi radio.max_conducted_dbm (bawaan 16 dBm), fail-closed di atasnya
        Config p15 = new Config(device(15), "SIM-GATE", false);
        check(p15.maxConductedDbm == Config.DEFAULT_MAX_CONDUCTED_DBM && Config.DEFAULT_MAX_CONDUCTED_DBM == 16 && !p15.maxConductedFromProfile
                && "bawaan".equals(p15.summary().getString("max_conducted_source")), "bawaan 16 dBm; profil lab 15 dBm lolos");
        check(id.kubusteknologi.kn.u300.core.BenchPower.MAX_DBM == Config.DEFAULT_MAX_CONDUCTED_DBM, "K10: batas atas daya uji meja = batas konduksi bawaan agent");
        check(new Config(device(16), "SIM-GATE", false).maxConductedDbm == 16, "tepat di batas bawaan lolos");
        String over = error(() -> new Config(device(17), "SIM-GATE", false));
        check(over != null && over.contains("batas konduksi") && over.contains("bawaan"), "17 dBm tanpa batas profil → ditolak (fail-closed)");
        check(error(() -> new Config(device(30), "SIM-GATE", false)).contains("port 1"), "30 dBm ditolak, pesan menyebut port");
        JSONObject capped = device(20); radio(capped).put("max_conducted_dbm", 20);
        Config c20 = new Config(capped, "SIM-GATE", false);
        check(c20.maxConductedDbm == 20 && c20.maxConductedFromProfile && "profil".equals(c20.summary().getString("max_conducted_source")), "batas profil 20 → 20 dBm lolos");
        JSONObject above = device(21); radio(above).put("max_conducted_dbm", 20);
        check(error(() -> new Config(above, "SIM-GATE", false)).contains("radio.max_conducted_dbm"), "21 dBm > batas profil 20 → ditolak");
        JSONObject nul = device(15); radio(nul).put("max_conducted_dbm", JSONObject.NULL);
        check(new Config(nul, "SIM-GATE", false).maxConductedDbm == 16, "batas null → bawaan");
        for (Object bad : new Object[]{34, -1, "16", 15.5, true}) {
            JSONObject b = device(15); radio(b).put("max_conducted_dbm", bad);
            check(error(() -> new Config(b, "SIM-GATE", false)) != null, "batas tidak valid ditolak: " + bad);
            JSONObject s = cfg(); radio(s).put("max_conducted_dbm", bad);
            check(error(() -> new Config(s, "SIM-GATE", true)) != null, "batas tidak valid ditolak juga di simulasi: " + bad);
        }
        JSONObject legacy = device(15); params(legacy).remove("radio");
        params(legacy).put("expected_region_code", 63).put("expected_antenna_power_dbm", Json.obj("1", 20, "2", 20, "3", 20));
        check(error(() -> new Config(legacy, "SIM-GATE", false)) != null, "profil 0.4 (verifikasi saja) 20 dBm juga dibatasi bawaan");
        JSONObject unused = device(15); radio(unused).getJSONObject("antenna_power_dbm").put("9", 33);
        check(new Config(unused, "SIM-GATE", false).maxConductedDbm == 16, "daya port di luar antenna_ids tidak diterapkan → tidak menolak");

        System.out.println("PASS: " + checks + " lab-path (origin HTTP lab, sambungan antena, layanan bawaan, batas daya) assertions");
    }

    /**
     * Tiruan alur {@code Provision.checkPin} (tanpa PBKDF2): status tersimpan (hitungan, akhir kunci, boot kunci) + jam
     * perangkat. {@code wall} sengaja ada tetapi TIDAK dipakai aturan — membuktikan ubah jam dinding tidak berpengaruh.
     */
    static final class PinTerminal {
        String boot, lockBoot = ""; long elapsed, wall, lockEnd; int fails;
        PinTerminal(String boot, long elapsed, long wall) { this.boot = boot; this.elapsed = elapsed; this.wall = wall; }
        boolean locked() { return PinLock.locked(lockBoot, lockEnd, boot, elapsed); }
        boolean attempt(boolean ok) {
            if (locked()) return false;
            fails = ok ? 0 : PinLock.priorFails(fails, lockBoot, lockEnd, boot, elapsed) + 1;
            lockEnd = PinLock.lockEndAfter(fails, elapsed); lockBoot = lockEnd > 0 ? boot : "";
            return ok;
        }
        boolean wrong() { return attempt(false); }
        boolean right() { return attempt(true); }
        void reboot(String newBoot, long newElapsed) { boot = newBoot; elapsed = newElapsed; }
    }

    static Api api(String url, boolean cleartext) {
        return new Api(new Api.Settings() {
            public boolean simulation() { return false; }
            public String url() { return url; }
            public String token() { return "TEST_ONLY_DEVICE_KEY"; }
            public boolean cleartextAllowed() { return cleartext; }
        });
    }
}
