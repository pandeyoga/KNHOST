package id.kubusteknologi.kn.u300.core;

import java.net.URI;
import java.net.URISyntaxException;
import java.util.Locale;

/**
 * Aturan origin ERP (audit pra-perangkat 10 Des, RE-01). HTTPS selalu boleh. HTTP polos hanya bila pemanggil
 * mengizinkan (build DEBUG / lab) DAN host = loopback (127.0.0.0/8, ::1, {@code localhost}) atau jaringan lokal RFC1918
 * (10/8, 172.16/12, 192.168/16). network_security_config Android tidak bisa menyatakan rentang RFC1918, jadi aturan ini
 * dipakai di dua tempat: saat provisioning disimpan dan setiap kali permintaan dibuat (origin tersimpan tidak bisa
 * melewatinya). Hanya literal: nama host selain {@code localhost} ditolak (DNS bisa menunjuk ke mana saja), IPv4 wajib
 * empat oktet desimal tanpa nol di depan (010.x bisa dibaca oktal), IPv6 hanya loopback tanpa zona. Tanpa Android.
 */
public final class OriginRule {
    private OriginRule() {}

    private static final String OCTET = "(25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])";
    private static final String IPV4 = OCTET + "\\." + OCTET + "\\." + OCTET + "\\." + OCTET;

    /**
     * @param origin           isian/tersimpan, mis. {@code https://erp.example.com} atau {@code http://192.168.1.20:8001}
     * @param cleartextAllowed true hanya di build DEBUG (lab)
     * @return {@code null} bila boleh; selain itu alasan penolakan untuk operator
     */
    public static String problem(String origin, boolean cleartextAllowed) {
        String text = origin == null ? "" : origin.trim();
        if (text.isEmpty()) return "Alamat ERP kosong.";
        URI u;
        try {
            u = new URI(text);
        } catch (URISyntaxException e) {
            return "Alamat ERP tidak valid: " + text;
        }
        String scheme = u.getScheme() == null ? "" : u.getScheme().toLowerCase(Locale.ROOT);
        if (u.getHost() == null || u.getRawUserInfo() != null || u.getRawQuery() != null || u.getRawFragment() != null
                || (u.getRawPath() != null && !u.getRawPath().isEmpty()) || u.getPort() > 65535)
            return "Alamat harus origin tanpa path/query, contoh https://erp.example.com";
        if ("https".equals(scheme)) return null;
        if (!"http".equals(scheme)) return "Alamat harus origin HTTPS, contoh https://erp.example.com";
        if (!cleartextAllowed)
            return "Alamat harus origin HTTPS, contoh https://erp.example.com (HTTP polos hanya di APK debug lab, ke laptop lokal).";
        if (!privateHost(u.getHost()))
            return "HTTP polos hanya ke loopback (127.x, ::1, localhost) atau jaringan lokal (10.x, 172.16–31.x, 192.168.x); host "
                    + u.getHost() + " ditolak — pakai HTTPS.";
        return null;
    }

    /** Loopback / RFC1918 / {@code localhost}; host IPv6 boleh berkurung siku seperti dari {@link URI#getHost()}. */
    public static boolean privateHost(String host) {
        if (host == null) return false;
        String h = host.trim();
        if (h.startsWith("[") && h.endsWith("]") && h.length() > 2) h = h.substring(1, h.length() - 1);
        if (h.equalsIgnoreCase("localhost")) return true;
        if (h.indexOf(':') >= 0) return ipv6Loopback(h);
        return ipv4Private(h);
    }

    static boolean ipv4Private(String h) {
        if (!h.matches(IPV4)) return false;
        String[] p = h.split("\\.");
        int a = Integer.parseInt(p[0]), b = Integer.parseInt(p[1]);
        return a == 127 || a == 10 || (a == 172 && b >= 16 && b <= 31) || (a == 192 && b == 168);
    }

    /** {@code ::1} dalam bentuk apa pun (0:0:0:0:0:0:0:1, ::0001, …); tanpa zona, tanpa IPv4 tertanam. */
    static boolean ipv6Loopback(String h) {
        if (!h.matches("[0-9A-Fa-f:]+")) return false;
        int dc = h.indexOf("::");
        if (dc != h.lastIndexOf("::")) return false;
        String[] groups;
        if (dc >= 0) {
            String left = h.substring(0, dc), right = h.substring(dc + 2);
            String[] l = left.isEmpty() ? new String[0] : left.split(":", -1);
            String[] r = right.isEmpty() ? new String[0] : right.split(":", -1);
            if (l.length + r.length > 7) return false;
            groups = new String[8];
            for (int i = 0; i < 8; i++) groups[i] = "0";
            System.arraycopy(l, 0, groups, 0, l.length);
            System.arraycopy(r, 0, groups, 8 - r.length, r.length);
        } else {
            groups = h.split(":", -1);
            if (groups.length != 8) return false;
        }
        for (int i = 0; i < 8; i++) {
            String g = groups[i];
            if (g.isEmpty() || g.length() > 4) return false;
            int v = Integer.parseInt(g, 16);
            if (v != (i == 7 ? 1 : 0)) return false;
        }
        return true;
    }
}
