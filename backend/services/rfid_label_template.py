"""PREP-F — templat label RFID 70 × 22 mm untuk printer Chainway CP30EN (+ pratinjau).

Satu fungsi tata letak (`layout`) menghasilkan elemen ber-satuan dot yang dipakai DUA kali:
  · dirender ke ZPL (`render_zpl`) untuk printer, dan
  · dikirim apa adanya ke UI sebagai pratinjau SVG (perkiraan) — pratinjau tidak bisa menyimpang dari ZPL.

Profil printer (per perangkat, `rfid_devices.printer_profile`) mengatur dpi 203/300, ukuran media, geser (offset),
posisi inlay (`^RS` p), jumlah percobaan encode, mode galat, dan cara printer melaporkan hasil encode.

PERINGATAN (asumsi bertanda): seluruh perintah RFID — `^RS`, `^RFW,H`, `^RFR`+`^HV` (baca balik), `^RVE`
(laporan hasil encode) — diambil dari bahasa ZPL Zebra dan BELUM TERBUKTI di firmware CP30EN. Lebar huruf font 0
juga perkiraan konservatif. Semua masuk daftar uji meja di `docs/rfid/hasil/PREP-F-PRINTER-CP30EN.md`.

PRN-ERP (18 Des 2026, permintaan pemilik) — teks yang terlalu panjang TIDAK lagi kehilangan ujungnya: huruf diperkecil
bertahap sampai batas terbaca (judul ±h20/w16 dot @203 dpi, diskalakan untuk 300 dpi), dan bila masih terlalu panjang
yang dipotong BAGIAN TENGAH ("..", ASCII) supaya ekor (warna + grade) tetap tercetak. Jumlah memakai koma desimal
Indonesia ("52,5 yard").

KODE Task 7 (pemilik 22 Des, P-12) — grade hanya tampil lewat AKHIRAN KODE (`KF-WV26000001-L-ABC-002-B`): tulisan
"Grade …" terpisah tidak dicetak bila kode produk membawa grade roll itu (`grade_tertulis`); grade A tidak pernah ditulis.
Hanya produk yang kodenya tidak membawa grade (khusus / tanpa sumbu grade) — atau kode yang membawa grade LAIN dari roll
(mis. roll menunggu keputusan QC) — yang tetap menulis grade non-A. Ruang kanan baris warna yang dibebaskan dipakai
teks warna (baris itu memakai lebar penuh; baris tanpa warna & tanpa grade dilewati, tidak ada baris kosong).
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from services.epc import canonical_epc, display_epc
from services.zpl_text import zpl_field

TEMPLATE_ID = "rfid_70x22"
TEMPLATE_VERSION = 8   # … 4: ^LS, ekor grade, presisi kg · 5 (PRN-LABEL3): angka besar kanan bawah, LOT persis, asal
#                        · 6 (KODE Task 7, P-12): grade lewat akhiran kode — "Grade …" hanya bila kode tidak membawanya
#                        · 7 (pemilik 22 Des "lokal hanya di kode saja"): LOKAL/IMPOR tidak dicetak bila kode membawa asal;
#                          kode format baru: kode lama TIDAK dicetak
#                        · 8 (pemilik 29 Des): kode format baru membawa PT (KF/ST/CT) — singkatan PT TIDAK dicetak lagi
#                          di depannya; baris kode = kode saja. Kode format lama tetap "PT · kode lama · SKU"
BASE_DPI = 203

DEFAULT_PROFILE: Dict[str, Any] = {
    "template": TEMPLATE_ID,
    "dpi": 203,                    # 203 | 300 (cek label pabrik / ~HI saat uji meja)
    "label_width_mm": 70.0,
    "label_height_mm": 22.0,
    "offset_x_dots": 0,            # ^LH x — geser seluruh isi ke kanan (0..200)
    "offset_y_dots": 0,            # ^LH y — geser ke bawah (0..200)
    "label_shift_dots": 0,         # PRN-ERP M13 — ^LS −200..200: positif = seluruh isi bergeser ke KIRI (Zebra)
    "label_top": 0,                # ^LT −120..120 — penyetelan halus vertikal
    "darkness": None,              # ^MD −30..30 (None = setelan printer)
    "print_speed": None,           # ^PR 1..14 (None = setelan printer)
    "rfid_position": "",           # ^RS p: "" = bawaan printer; mis. "F0", "B4" (mm) atau angka dot (firmware lama)
    "rfid_tries": 1,               # ^RS n 1..10 — 1 = satu label per item (hasil per item jelas)
    "rfid_error_mode": "N",        # ^RS e: N lanjut | P jeda | E mode galat
    "void_length_dots": None,      # ^RS v — panjang cetakan VOID (None = bawaan)
    "encode_report": "hv",         # none | hv (^RFR+^HV baca balik EPC) | hv+rv (+ ^RVE); "rv" saja DITOLAK (I1)
    "confirm_without_readback": False,  # PRN-ERP M5 — untuk label RFID SELALU False (tanpa baca balik ≠ chip tertulis)
    "qr_magnification": None,      # None = otomatis dari tinggi label
    "media_rfid": True,            # media berinlay: label cetak ulang teks membawa chip kosong (lihat laporan)
    "orientation": "",             # PRN-ERP K5 — ^PO: "" = bawaan printer (tanpa ^PO) | N normal | I terbalik 180°
}

# PRN-ERP I1 — `rv` saja (^RVE) tidak membawa EPC: balasan basi label sebelumnya bisa "mengonfirmasi" label VOID.
# Bukti chip tertulis hanya dari baca balik ^HV yang cocok EPC (kontrak K-F); `hv+rv` boleh (^RVE hanya penurun).
ENCODE_REPORTS = ("none", "hv", "hv+rv")
ERROR_MODES = ("N", "P", "E")
ORIENTATIONS = ("", "N", "I")
_HV_FIELD = 9
HV_HEADER = "EPC["
HV_TERM = "]"


def normalize_profile(raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Profil tervalidasi + nilai bawaan. Nilai di luar batas DITOLAK (ValueError), tidak dipotong diam-diam."""
    p = dict(DEFAULT_PROFILE)
    for k, v in (raw or {}).items():
        if k in DEFAULT_PROFILE:
            p[k] = v
    try:
        p["dpi"] = int(p["dpi"])
        p["label_width_mm"] = float(p["label_width_mm"])
        p["label_height_mm"] = float(p["label_height_mm"])
        p["offset_x_dots"] = int(p["offset_x_dots"] or 0)
        p["offset_y_dots"] = int(p["offset_y_dots"] or 0)
        p["label_shift_dots"] = int(p["label_shift_dots"] or 0)
        p["label_top"] = int(p["label_top"] or 0)
        p["rfid_tries"] = int(p["rfid_tries"] or 1)
        p["darkness"] = None if p["darkness"] in (None, "") else int(p["darkness"])
        p["print_speed"] = None if p["print_speed"] in (None, "") else int(p["print_speed"])
        p["void_length_dots"] = None if p["void_length_dots"] in (None, "") else int(p["void_length_dots"])
        p["qr_magnification"] = None if p["qr_magnification"] in (None, "") else int(p["qr_magnification"])
    except (TypeError, ValueError) as e:
        raise ValueError(f"Profil printer tidak valid: {e}")
    checks = [
        (p["dpi"] in (203, 300), "dpi harus 203 atau 300"),
        (20 <= p["label_width_mm"] <= 110, "lebar label 20–110 mm"),
        (10 <= p["label_height_mm"] <= 100, "tinggi label 10–100 mm"),
        (0 <= p["offset_x_dots"] <= 200 and 0 <= p["offset_y_dots"] <= 200, "offset 0–200 dot"),
        (-200 <= p["label_shift_dots"] <= 200, "geser kiri (^LS) −200..200 dot"),
        (-120 <= p["label_top"] <= 120, "label top −120..120"),
        (1 <= p["rfid_tries"] <= 10, "jumlah percobaan encode 1–10"),
        (p["rfid_error_mode"] in ERROR_MODES, "mode galat RFID N/P/E"),
        (p["encode_report"] != "rv", "laporan encode ^RVE saja tidak sah untuk label RFID (tidak membawa EPC — balasan "
                                     "basi bisa mengonfirmasi label VOID); pakai baca balik ^HV atau ^HV + ^RVE"),
        (p["encode_report"] in ENCODE_REPORTS, f"laporan encode salah satu {', '.join(ENCODE_REPORTS)}"),
        (p["darkness"] is None or -30 <= p["darkness"] <= 30, "darkness −30..30"),
        (p["print_speed"] is None or 1 <= p["print_speed"] <= 14, "kecepatan 1–14"),
        (p["qr_magnification"] is None or 1 <= p["qr_magnification"] <= 10, "pembesaran QR 1–10"),
    ]
    for ok, msg in checks:
        if not ok:
            raise ValueError(f"Profil printer tidak valid: {msg}")
    pos = str(p.get("rfid_position") or "").strip().upper()
    if pos and not (pos.isdigit() or (pos[0] in "FB" and pos[1:].isdigit())):
        raise ValueError("Profil printer tidak valid: posisi inlay kosong, angka dot, atau F/B + mm (mis. F0, B4)")
    p["rfid_position"] = pos
    p["confirm_without_readback"] = bool(p["confirm_without_readback"])
    p["media_rfid"] = bool(p["media_rfid"])
    p["orientation"] = str(p.get("orientation") or "").strip().upper()
    if p["orientation"] not in ORIENTATIONS:
        raise ValueError("Profil printer tidak valid: orientasi cetak kosong (bawaan printer), N (normal) atau I (terbalik)")
    if p["confirm_without_readback"]:
        raise ValueError("Profil printer tidak valid: 'anggap chip tertulis tanpa laporan encode' tidak tersedia untuk "
                         "label RFID — tanpa baca balik EPC, label VOID / chip kosong bisa tercatat sukses (mode galat "
                         "apa pun).")
    p["template"] = TEMPLATE_ID
    return p


def profile_key(profile: Dict[str, Any]) -> str:
    """Sidik profil (12 hex) — tercatat per item supaya payload yang dicetak bisa ditelusuri ke profil."""
    blob = json.dumps({k: profile.get(k) for k in sorted(DEFAULT_PROFILE)}, sort_keys=True, default=str)
    return hashlib.sha256(f"{TEMPLATE_VERSION}|{blob}".encode()).hexdigest()[:12]


def label_dims(profile: Dict[str, Any]) -> Tuple[int, int]:
    dpmm = profile["dpi"] / 25.4
    return round(profile["label_width_mm"] * dpmm), round(profile["label_height_mm"] * dpmm)


def _qr_modules(data: str) -> int:
    """Perkiraan konservatif versi QR (mode byte, koreksi galat M): versi v → 17 + 4v modul."""
    n = len(data.encode("utf-8"))
    for v, cap in ((1, 14), (2, 26), (3, 42), (4, 62), (5, 84)):
        if n <= cap:
            return 17 + 4 * v
    return 17 + 4 * 6


ELLIPSIS = ".."   # ASCII — aman di semua font/emulasi printer (bukan "…")


def _head_words(t: str, n: int) -> str:
    """Awal `t` maks `n` huruf, dipotong di batas kata bila bisa (kepala minimal 4 huruf)."""
    head = t[:max(0, n)]
    if len(t) > n and head and not t[n:n + 1].isspace() and " " in head:
        cut = head.rsplit(" ", 1)[0]
        if len(cut) >= 4:
            head = cut
    return head.rstrip(" /-|·")


def cut_middle(text: str, max_chars: int) -> Tuple[str, bool]:
    """PRN-ERP — teks > `max_chars` dipotong di TENGAH ("..") supaya ujungnya tetap. Nama berpola
    "<nama> <nomor design> / <varian>": nomor design + varian dipertahankan utuh, yang dipotong kata-kata nama di
    tengah (mis. "JACQUARD ALEEZA..13523 / RGL KSMR 02 B"); bila tidak muat, hanya varian. M11 — segmen terakhir
    ≤ 3 huruf (grade, mis. "/ A") ikut membawa segmen sebelumnya (warna). Teks lain: kepala & ekor berbagi tempat,
    dipotong di batas kata."""
    t = " ".join(str(text or "").split())
    if len(t) <= max_chars:
        return t, False
    room = max_chars - len(ELLIPSIS)
    if room < 8:
        return t[:max(1, max_chars)].rstrip(), True
    if " / " in t:
        segs = t.split(" / ")
        splits = []                                   # (dasar, ekor) dari yang paling banyak membawa konteks
        if len(segs) >= 3 and len(segs[-1]) <= 3:
            splits.append((" / ".join(segs[:-2]), " / ".join(segs[-2:])))
        splits.append((" / ".join(segs[:-1]), segs[-1]))
        cands = []
        for base, seg in splits:
            words = base.split(" ")
            if len(words) > 1:   # nomor design (kata terakhir sebelum " / ") ikut ekor
                cands.append((" ".join(words[:-1]), f"{words[-1]} / {seg}"))
            cands.append((base, seg))
        for head_src, tail in cands:
            if tail and len(tail) <= room - 4:
                head = _head_words(head_src, room - len(tail))
                if len(head) >= 4:
                    return f"{head}{ELLIPSIS}{tail}", True
    tail = t[-((room + 1) // 2):]
    if " " in tail and not t[-len(tail) - 1:-len(tail)].isspace():
        tail = tail.split(" ", 1)[1]                      # ekor mulai di awal kata
    tail = tail.lstrip()
    return f"{_head_words(t, room - len(tail))}{ELLIPSIS}{tail}", True


def cut_end(text: str, max_chars: int) -> Tuple[str, bool]:
    """Potong di UJUNG ("..") — awal teks tetap (kode SKU: awalnya yang membedakan produk)."""
    t = " ".join(str(text or "").split())
    if len(t) <= max_chars:
        return t, False
    return t[:max(1, max_chars - len(ELLIPSIS))].rstrip() + ELLIPSIS, True


def fit_kode(text: str, sku: Any, width_dots: float, sizes: Sequence[Tuple[int, int]],
             glyph: float = 0.62) -> Dict[str, Any]:
    """`fit_line(mode="end")` untuk baris kode yang berakhir dengan kode produk: terpotong → kode format baru dipotong di
    TENGAH (`potong_kode`) supaya ekor nomor warna + grade tetap tercetak."""
    f = fit_line(text, width_dots, sizes, glyph, mode="end")
    t, s = " ".join(str(text or "").split()), _c(sku)
    if f["cut"] and s and t.endswith(s) and ekor_kode(s):
        lead = t[:len(t) - len(s)]
        if f["max_chars"] - len(lead) >= len(ELLIPSIS) + len(ekor_kode(s)) + 4:
            f = {**f, "text": lead + potong_kode(s, f["max_chars"] - len(lead))[0]}
    return f


def fit_line(text: str, width_dots: float, sizes: Sequence[Tuple[int, int]],
             glyph: float = 0.62, mode: str = "middle") -> Dict[str, Any]:
    """Pilih ukuran font (tinggi, lebar dot) TERBESAR yang membuat teks muat di `width_dots`; bila ukuran terkecil pun
    tidak muat, potong (`middle` tengah / `end` ujung). → {text, h, w, max_chars, cut, shrunk}."""
    t = " ".join(str(text or "").split())
    for i, (h, w) in enumerate(sizes):
        max_chars = max(4, int(width_dots // (w * glyph)))
        if len(t) <= max_chars:
            return {"text": t, "h": h, "w": w, "max_chars": max_chars, "cut": False, "shrunk": i > 0}
    h, w = sizes[-1]
    max_chars = max(4, int(width_dots // (w * glyph)))
    out, cut = (cut_end if mode == "end" else cut_middle)(t, max_chars)
    return {"text": out, "h": h, "w": w, "max_chars": max_chars, "cut": cut, "shrunk": len(sizes) > 1}


# PRN-ERP M11 — jumlah di label memakai presisi satuannya: berat (kg) 3 desimal (12,345 kg tidak jadi 12,35);
# panjang 2; satuan hitungan 0. Satuan tak dikenal → 2.
QTY_DECIMALS = {"kg": 3, "kilogram": 3, "kilo": 3, "gram": 0, "g": 0, "roll": 0, "rol": 0, "pcs": 0, "pc": 0,
                "buah": 0, "panel": 0}


def qty_decimals(unit: str) -> int:
    return QTY_DECIMALS.get(str(unit or "").strip().lower(), 2)


def format_qty_id(qty: Any, decimals: int = 2) -> str:
    """Angka jumlah gaya Indonesia: koma desimal, titik ribuan, maks `decimals` desimal tanpa nol di belakang."""
    try:
        q = float(qty or 0)
    except (TypeError, ValueError):
        q = 0.0
    s = f"{q:,.{max(0, int(decimals))}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def _fmt_qty(qty: Any, unit: str) -> str:
    return f"{format_qty_id(qty, qty_decimals(unit))} {unit or ''}".strip()


LABEL_V = 3          # PRN-LABEL3 — v2: 6 baris (template_name, warna, kode lama, PT) · v3: + lot_text, qty_big, origin_text
SEP = " \u00b7 "     # pemisah baris kode: "KSC · WP7243 · KNPRT…" (UTF-8 lewat ^CI28 + ^FH)
LOT_NONE = "LOT-000000"
# Nomor lot ERP ("KANDA/LOT-2612-0007") tidak dicetak lagi (pemilik, label v3).
ERP_LOT_RE = re.compile(r"^[A-Z0-9]{2,12}/LOT-\d{4}-\d+$")
# PRN-LABEL3 — satuan SINGKAT untuk angka besar kanan bawah (pemilik): yard → yd, meter → m, kg → kg.
UNIT_SHORT = {"yard": "yd", "yards": "yd", "yd": "yd", "yrd": "yd", "meter": "m", "m": "m", "mtr": "m", "metre": "m",
              "kg": "kg", "kilogram": "kg", "kilo": "kg"}
# PRN-LABEL3 — asal barang dicetak terpisah dari nama (ujung kanan baris 1); tidak diketahui → tidak dicetak.
ORIGIN_TEXT = {"lokal": "LOKAL", "local": "LOKAL", "impor": "IMPORT", "import": "IMPORT"}


def _c(v: Any) -> str:
    return " ".join(str(v or "").split())


def unit_short(unit: str) -> str:
    u = _c(unit)
    return UNIT_SHORT.get(u.lower(), u)


def qty_big_text(qty: Any, unit: str) -> str:
    """Angka besar kanan bawah: koma desimal + presisi satuan + satuan singkat ("83,5 yd", "25,345 kg", "1.234,5 m")."""
    return f"{format_qty_id(qty, qty_decimals(unit_short(unit) or unit))} {unit_short(unit)}".strip()


def origin_text(value: Any) -> str:
    return ORIGIN_TEXT.get(_c(value).lower(), "")


def lot_text_of(*candidates: Any, erp_lot: Any = "") -> str:
    """Lot PERSIS seperti tertulis (Excel/opname, lalu lot pemasok); nomor lot ERP (atau salinannya di `dye_lot` dari
    backfill) dilewati; semua kosong → "LOT-000000"."""
    erp = _c(erp_lot)
    for v in candidates:
        t = _c(v)
        if t and t != erp and not ERP_LOT_RE.match(t.upper()):
            return t
    return LOT_NONE


def grade_tertulis(snapshot: Dict[str, Any]) -> str:
    """P-12 — grade yang DITULIS terpisah di label ("" = tidak ditulis). Grade A tidak pernah ditulis. Kode produk yang
    membawa grade roll (`grade_kode` dibekukan saat job dibuat; snapshot lama: akhiran kode format baru di `sku`) →
    tidak ditulis. Selain itu (kode tanpa grade, atau membawa grade lain) → grade roll ditulis."""
    g = _c(snapshot.get("grade")).upper()
    if not g or g == "A":
        return ""
    if "grade_kode" in snapshot:
        kode = _c(snapshot.get("grade_kode")).upper()
    else:
        from services.kode_produk_service import urai_kode
        d = urai_kode(_c(snapshot.get("sku")).upper())
        kode = (d["grade"] or "A") if d and d["warna"] else ""
    return "" if kode == g else g


def _sama_teks(a: str, b: str) -> bool:
    """Dua teks warna sama bila huruf/angkanya sama (abaikan spasi, tanda baca, besar-kecil): "10960" ≈ "10 - 960"."""
    return re.sub(r"[^0-9A-Z]", "", a.upper()) == re.sub(r"[^0-9A-Z]", "", b.upper())


def baris_warna(sku: Any, color_code: Any, color: Any) -> str:
    """Isi baris warna label (pemilik 22 Des: "HITAM HITAM" dobel). Kode format baru → nomor warna dari kode
    (`Warna 001 HITAM`, sama dengan segmen `-001` di kode). Kode lama → kode warna hanya bila BUKAN sekadar nama warna
    yang ditulis ulang (kode pilihan "HITAM"/"10960" untuk warna "HITAM"/"10 - 960" tidak dicetak dua kali)."""
    from services.kode_produk_service import urai_kode
    nama = _c(color)
    d = urai_kode(_c(sku).upper())
    kode = d["warna"] if d and d.get("warna") else _c(color_code)
    if kode and nama and not (d and d.get("warna")) and _sama_teks(kode, nama):
        kode = ""
    return " ".join(x for x in (kode, nama or "-") if x)


def kode_baru(sku: Any) -> bool:
    """Kode produk format baru (`kode_produk_service.urai_kode`)? Kode baru membawa PT/kategori/asal/pemasok/warna/grade
    sendiri dan unik lintas PT — label tidak mencetak kode lama, asal, atau grade terpisah (pemilik 22 Des)."""
    from services.kode_produk_service import urai_kode
    return bool(urai_kode(_c(sku).upper()))


def ekor_kode(sku: Any) -> str:
    """Ekor kode varian format baru yang membawa nomor warna + grade ("-002-B", "-002-A"; kode lama grade A tanpa
    akhiran: "-002"); kode lain → ""."""
    from services.kode_produk_service import urai_kode
    d = urai_kode(_c(sku).upper())
    if not (d and d["warna"]):
        return ""
    return f"-{d['warna']}" + (f"-{d['grade']}" if d["grade"] else "")


def potong_kode(sku: Any, max_chars: int) -> Tuple[str, bool]:
    """Kode produk terlalu panjang untuk barisnya: kode format baru dipotong di TENGAH supaya ekor nomor warna + grade
    tetap tercetak ("KF-WV26000001-L..-002-B" — grade hanya tampil lewat akhiran kode, P-12); kode lain dipotong di
    UJUNG (awal kode yang membedakan produk)."""
    t = _c(sku)
    if len(t) <= max_chars:
        return t, False
    ekor = ekor_kode(t)
    ruang = max_chars - len(ELLIPSIS) - len(ekor)
    if ekor and ruang >= 4:
        return t[:len(t) - len(ekor)][:ruang].rstrip("-") + ELLIPSIS + ekor, True
    return cut_end(t, max_chars)


def kode_tercetak_utuh(sku: Any, teks: str) -> bool:
    """Grade yang dibawa kode produk TERBACA di teks kode yang tercetak: kode utuh, atau ekor nomor warna + grade-nya
    utuh di ujung baris (`potong_kode`)."""
    s = _c(sku)
    if not s:
        return False
    if s in teks:
        return True
    ekor = ekor_kode(s)
    return bool(ekor) and _c(teks).endswith(ekor)


def asal_tercetak(sku: Any, teks: str) -> bool:
    """Pemilik 22 Des ("lokal hanya di kode saja, jangan ada di printnya") — kode format baru membawa asal (segmen L/I):
    asal terbaca di label bila teks kode yang tercetak memuat kode artikel sampai segmen asal (`KF-WV26000001-L`, juga
    sesudah `potong_kode`). Kode format lama tidak membawa asal → False (teks LOKAL/IMPORT tetap dicetak)."""
    from services.kode_produk_service import urai_kode
    d = urai_kode(_c(sku).upper())
    return bool(d) and f"{d['pt']}-{d['kat']}{d['yy']}{d['urut']}-{d['asal']}" in teks


def grade_tampil(c: Dict[str, Any], kode_teks: str) -> str:
    """Grade yang ditulis terpisah di label: `grade_tertulis`, KECUALI kode yang membawa grade itu tidak terbaca di baris
    kode yang tercetak (tidak dicetak — mis. QR "PT · kode lama" — atau terpotong tanpa ekor grade) → grade roll non-A
    tetap ditulis supaya grade tidak hilang dari label (tinjauan Task 7, butir 2). Grade A tetap tidak pernah ditulis."""
    if c["grade"]:
        return c["grade"]
    if c["grade_roll"] and not kode_tercetak_utuh(c["sku"], kode_teks):
        return c["grade_roll"]
    return ""


def label_content(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    """Isi terbaca manusia dari snapshot item (dibekukan saat job dibuat). Snapshot lama (tanpa `label_v`): judul =
    nama produk, baris warna hanya grade, baris kode hanya SKU — tidak ada baris kosong. Snapshot sebelum v3: lot dari
    field `lot` bila bukan nomor lot ERP (selain itu "LOT-000000"), angka besar dihitung dari qty/satuan, tanpa asal."""
    epc = snapshot.get("epc") or ""
    v2 = int(snapshot.get("label_v") or 0) >= 2
    sku = _c(snapshot.get("sku"))
    color = ""
    if v2:
        color = f"Warna {baris_warna(sku, snapshot.get('color_code'), snapshot.get('color'))}"
    pt, legacy = _c(snapshot.get("pt_code")), _c(snapshot.get("legacy_sku"))
    if kode_baru(sku):   # pemilik 22 & 29 Des — kode format baru (unik lintas PT, membawa PT): hanya kode yang dicetak
        pt = legacy = ""
    lead = [x for x in ((pt, legacy) if pt else ()) if x]   # kode lama hanya unik per PT → hanya bersama kode PT
    lot_text = _c(snapshot.get("lot_text")) or lot_text_of(snapshot.get("lot"))
    return {
        "title": (_c(snapshot.get("template_name")) or _c(snapshot.get("source_name"))
                  or _c(snapshot.get("product_name")) or sku),
        "origin": _c(snapshot.get("origin_text")),
        "color": color,
        "codes_lead": SEP.join(lead), "sku": sku,
        "codes": SEP.join(lead + ([sku] if sku else [])),
        "sku_legacy": legacy,
        "roll_no": snapshot.get("roll_no") or "",
        "kata": snapshot.get("kata") or "Roll",   # BSK — "Karung" untuk karung BS; bawaan "Roll"
        "lot": snapshot.get("lot") or "-",
        "lot_text": lot_text,
        "qty": _fmt_qty(snapshot.get("qty"), snapshot.get("unit") or ""),
        "qty_big": _c(snapshot.get("qty_big")) or qty_big_text(snapshot.get("qty"), snapshot.get("unit") or ""),
        "grade": grade_tertulis(snapshot),   # KODE Task 7 — hanya grade yang TIDAK dibawa kode (lihat `grade_tampil`)
        "grade_roll": "" if _c(snapshot.get("grade")).upper() in ("", "A") else _c(snapshot.get("grade")).upper(),
        "epc": epc,
        "epc_tail": (epc[-8:] if epc else ""),
        "label_v": int(snapshot.get("label_v") or 1),
    }


# Lebar rata-rata glif font 0 ≈ 0,62 × parameter lebar (perkiraan konservatif — wajib dicek di uji meja).
_GLYPH = 0.62

# PRN-ERP (pemilik 18 Des: "6 baris terpisah") — ukuran font per baris (tinggi, lebar dot @203 dpi) dari besar ke
# kecil; ukuran terakhir = batas terbaca (h20/w16 ≈ 2,5 mm). Tinggi slot = ukuran pertama; jarak antarbaris 5 dot.
# PRN-LABEL3: baris 5 = LOT (teks lot persis), baris 6 = EPC sedikit lebih kecil (18/14); angka panjang/berat BESAR
# rata kanan di kanan bawah dari puncak baris LOT sampai batas bawah: 176 − 4 − 116 = 56 dot (7 mm) @203 dpi,
# 260 − 6 − 171 = 83 dot (7 mm) @300 dpi.
ROW_SIZES: Dict[str, Tuple[Tuple[int, int], ...]] = {
    "title": ((26, 22), (24, 20), (22, 18), (20, 16)),
    "color": ((20, 16),),
    "codes": ((20, 16),),
    "roll_no": ((22, 20), (20, 16)),
    "lot": ((20, 16),),
    "epc": ((18, 14),),
}
ROW_GAP = 5
BIG_W_RATIO = 0.7        # lebar font angka besar = 0,7 × tinggi (font 0 dipadatkan supaya "1.234,5 m" muat)
BIG_MIN_H = 30           # batas bawah tinggi angka besar @203 dpi (diskalakan) bila teks sangat panjang
EPC_SAMPLE = "EPC ..XXXXXXXX"


def _est(text: str, w: int) -> int:
    return int(len(text) * w * _GLYPH) + 1


def _codes_line(c: Dict[str, Any], width: float, size: Tuple[int, int]) -> Dict[str, Any]:
    """Baris 3 — kode format baru: kode saja; kode lama: "PT · kode lama · SKU". Terlalu panjang → SKU dipotong
    (`potong_kode`: kode format baru di TENGAH — ekor nomor warna + grade tetap; kode lama di UJUNG), awal "PT · kode
    lama" tetap."""
    h, w = size
    max_chars = max(4, int(width // (w * _GLYPH)))
    full = c["codes"]
    if len(full) <= max_chars:
        return {"text": full, "h": h, "w": w, "max_chars": max_chars, "cut": False, "shrunk": False}
    lead = c["codes_lead"] + SEP if c["codes_lead"] else ""
    if c["sku"] and max_chars - len(lead) >= 6:
        sku, _ = potong_kode(c["sku"], max_chars - len(lead))
        return {"text": lead + sku, "h": h, "w": w, "max_chars": max_chars, "cut": True, "shrunk": False}
    t, _ = cut_end(full, max_chars)
    return {"text": t, "h": h, "w": w, "max_chars": max_chars, "cut": True, "shrunk": False}


def layout(snapshot: Dict[str, Any], profile: Dict[str, Any], *, rfid: bool = True) -> Dict[str, Any]:
    """Tata letak label (dot) — dasar 203 dpi, diskalakan untuk 300 dpi. Kolom teks di kanan QR:
    (1) nama + design … ASAL rata kanan (hanya bila kode tidak membawa asal), (2) warna … grade rata kanan (hanya bila
    kode tidak membawa grade), (3) kode (kode lama: PT · kode lama · SKU), (4) Roll/Karung,
    (5) LOT persis, (6) EPC ekor; angka panjang/berat BESAR rata kanan di kanan bawah (baris 5–6 kiri dibatasi lebarnya).
    Elemen rata kanan (`align: right`, `block_w`) dirender `^FB<block_w>,1,0,R,0` — pratinjau memakai tepi kanan sama."""
    W, H = label_dims(profile)
    s = profile["dpi"] / BASE_DPI
    m = round(8 * s)
    c = label_content(snapshot)
    qr_data = c["roll_no"] or c["epc"]
    modules = _qr_modules(qr_data)
    mag = profile.get("qr_magnification") or max(2, min(round(6 * s), (H - 2 * m) // modules))
    qr = modules * mag
    elements: List[Dict[str, Any]] = [{
        "type": "qr", "x": m, "y": max(m, (H - qr) // 2), "size": qr, "mag": mag, "data": qr_data,
        "label": "QR nomor roll"}]
    x0 = m + qr + round(12 * s)
    tw = W - x0 - m
    gap = round(ROW_GAP * s)
    bottom_limit = H - m // 2
    truncated: List[str] = []
    shrunk: List[str] = []

    def sizes(role: str) -> List[Tuple[int, int]]:
        return [(round(h * s), round(w * s)) for h, w in ROW_SIZES[role]]

    def put(role: str, f: Dict[str, Any], x: int, y: int, width: float, **extra: Any) -> None:
        if f["cut"]:
            truncated.append(role)
        elif f["shrunk"]:
            shrunk.append(role)
        elements.append({"type": "text", "x": x, "y": y, "h": f["h"], "w": f["w"], "text": f["text"],
                         "max_chars": max(f["max_chars"], len(f["text"])), "role": role, "width": width,
                         "cut": f["cut"], **extra})

    def put_right(role: str, text: str, y: int, h: int, w: int) -> int:
        """Teks rata kanan ke tepi kanan kolom (`^FB`); → perkiraan lebarnya (untuk membatasi teks kiri)."""
        ew = _est(text, w)
        put(role, {"text": text, "h": h, "w": w, "max_chars": len(text), "cut": False, "shrunk": False},
            x0, y, ew, align="right", block_w=tw, text_x=x0 + tw - ew)
        return ew

    # Angka besar: lebar disisakan untuk teks EPC (14 huruf) di kirinya; tinggi menyusut bila tidak muat.
    epc_sz = sizes("epc")[0]
    big_room = tw - _est(EPC_SAMPLE, epc_sz[1]) - gap
    # KODE Task 7 — grade terpisah hanya bila kode yang tercetak (baris 3) tidak membawanya (`grade_tampil`); asal
    # (LOKAL/IMPORT, kanan baris 1) hanya bila kode yang tercetak tidak membawanya (`asal_tercetak`) — ruang dipakai judul
    kode_teks = _codes_line(c, tw, sizes("codes")[-1])["text"] if c["codes"] else ""
    grade = grade_tampil(c, kode_teks)
    asal = "" if asal_tercetak(c["sku"], kode_teks) else c["origin"]
    rows: List[Tuple[str, str]] = [("title", c["title"]), ("color", c["color"]), ("codes", c["codes"]),
                                   ("roll_no", f"{c['kata']} {c['roll_no']}".strip()),
                                   ("lot", c["lot_text"]),
                                   ("epc", f"EPC ..{c['epc_tail']}" if c["epc_tail"] else "EPC -")]
    y = m
    big = None
    for role, text in rows:
        if role == "color" and not (text or grade):
            continue                                     # tidak ada baris kosong
        if role not in ("color", "title") and not text:
            continue
        sz = sizes(role)
        if role == "title":
            ow = put_right("origin", asal, y, sz[-1][0], sz[-1][1]) + gap * 2 if asal else 0
            put("title", fit_line(text, tw - ow, sz, _GLYPH), x0, y, tw - ow)
        elif role == "color":
            gw = put_right("grade", f"Grade {grade}", y, sz[-1][0], sz[-1][1]) + gap * 2 if grade else 0
            if text:
                put("color", fit_line(text, tw - gw, sz, _GLYPH), x0, y, tw - gw)
        elif role == "codes":
            put("codes", _codes_line(c, tw, sz[-1]), x0, y, tw)
        elif role in ("lot", "epc"):
            if big is None:                              # angka besar mulai sejajar puncak baris LOT
                bh = bottom_limit - y
                bh_min = round(BIG_MIN_H * s)
                h_big = bh
                while h_big > bh_min and _est(c["qty_big"], round(h_big * BIG_W_RATIO)) > big_room:
                    h_big -= max(1, round(h_big * 0.06))
                w_big = round(h_big * BIG_W_RATIO)
                bw = put_right("qty_big", c["qty_big"], y, h_big, w_big)
                if bw > big_room:
                    truncated.append("qty_big")
                big = {"w": bw}
            left = tw - big["w"] - gap * 2
            put(role, fit_line(text, left, sz, _GLYPH), x0, y, left)
        else:
            put(role, fit_line(text, tw, sz, _GLYPH), x0, y, tw)
        y += sz[0][0] + gap
    texts = sorted((e for e in elements if e["type"] == "text"), key=lambda e: (e["y"], e["x"]))
    bottom = max(e["y"] + (e.get("h") or e.get("size") or 0) for e in elements)
    warnings = []
    if bottom > bottom_limit:
        warnings.append(f"Isi label melewati tinggi media ({bottom} > {H} dot) — periksa profil/ukuran label.")
    if _overlaps(texts):
        warnings.append("Baris teks bertumpuk — periksa ukuran label/huruf.")
    if x0 + 40 > W:
        warnings.append("Kolom teks terlalu sempit — kecilkan QR (pembesaran) atau perlebar label.")
    if truncated:
        warnings.append("Teks dipotong agar muat: " + ", ".join(truncated))
    return {"template": TEMPLATE_ID, "template_version": TEMPLATE_VERSION, "dpi": profile["dpi"],
            "width_dots": W, "height_dots": H, "width_mm": profile["label_width_mm"],
            "height_mm": profile["label_height_mm"], "offset_x_dots": profile["offset_x_dots"],
            "offset_y_dots": profile["offset_y_dots"], "rfid": rfid, "elements": elements,
            "truncated": truncated, "shrunk": shrunk, "warnings": warnings, "label_v": c["label_v"],
            "orientation": profile.get("orientation") or "", "label_shift_dots": profile.get("label_shift_dots") or 0,
            "epc_display": display_epc(c["epc"]) if c["epc"] else ""}


def text_box(e: Dict[str, Any]) -> Tuple[int, int, int, int]:
    """Kotak (x1, y1, x2, y2) perkiraan sebuah elemen teks — rata kanan memakai tepi kanan blok."""
    x1 = e.get("text_x", e["x"])
    return x1, e["y"], x1 + _est(e["text"], e["w"]), e["y"] + e["h"]


def _overlaps(texts: List[Dict[str, Any]]) -> bool:
    boxes = [text_box(e) for e in texts]
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]:
                return True
    return False


def _rfid_block(epc_hex: str, profile: Dict[str, Any]) -> List[str]:
    rs = ["8", profile["rfid_position"] or "",
          "" if profile["void_length_dots"] is None else str(profile["void_length_dots"]),
          str(profile["rfid_tries"]), profile["rfid_error_mode"]]
    out = [f"^RS{','.join(rs).rstrip(',')}"]
    if "rv" in profile["encode_report"]:
        out.append("^RVE")
    out.append(f"^RFW,H^FD{epc_hex}^FS")
    if "hv" in profile["encode_report"]:
        out.append(f"^RFR,H^FN{_HV_FIELD}^FS")
        out.append(f"^FH_^HV{_HV_FIELD},24,{HV_HEADER},{HV_TERM}_0D_0A,L^FS")
    return out


def render_zpl(snapshot: Dict[str, Any], profile: Dict[str, Any], *, rfid: bool = True) -> str:
    """ZPL satu label. `rfid=False` → label teks saja (cetak ulang teks / label QR) TANPA perintah tulis chip."""
    lay = layout(snapshot, profile, rfid=rfid)
    lines = ["^XA", "^CI28", f"^PW{lay['width_dots']}", f"^LL{lay['height_dots']}",
             f"^LH{profile['offset_x_dots']},{profile['offset_y_dots']}"]
    if profile["label_top"]:
        lines.append(f"^LT{profile['label_top']}")
    if profile["darkness"] is not None:
        lines.append(f"^MD{profile['darkness']}")
    if profile["print_speed"] is not None:
        lines.append(f"^PR{profile['print_speed']}")
    if profile.get("orientation"):
        lines.append(f"^PO{profile['orientation']}")
    if profile.get("label_shift_dots"):
        lines.append(f"^LS{profile['label_shift_dots']}")
    if rfid:
        lines += _rfid_block(canonical_epc(snapshot.get("epc")), profile)
    for e in lay["elements"]:
        if e["type"] == "qr":
            lines.append(f"^FO{e['x']},{e['y']}^BQN,2,{e['mag']}^FH_^FDMA,{zpl_field(e['data'], 60)}^FS")
        else:
            fb = f"^FB{e['block_w']},1,0,R,0" if e.get("align") == "right" and e.get("block_w") else ""
            lines.append(f"^FO{e['x']},{e['y']}^A0N,{e['h']},{e['w']}{fb}^FH_^FD{zpl_field(e['text'], e['max_chars'])}^FS")
    lines.append("^PQ1")
    lines.append("^XZ")
    return "\n".join(lines)


def payload_sha256(zpl: str) -> str:
    return hashlib.sha256(zpl.encode("utf-8")).hexdigest()


# PRN-ERP P6 — perintah chip RFID (tulis/baca/laporan) yang TIDAK boleh ada di ZPL yang keluar dari ERP ke tangan orang
# (unduhan, pratinjau): mengirimnya manual di samping connector = dua chip ber-EPC sama.
_RFID_CMD = re.compile(r"\^RS[^\^\n]*|\^RVE[^\^\n]*|\^RFW[^\^]*\^FD[^\^]*\^FS|\^RFR[^\^]*\^FN\d+\^FS"
                       r"|(?:\^FH[^\^]?)?\^HV[^\^]*\^FS")
_RFID_LEFT = re.compile(r"\^(RS|RFW|RFR|HV|RVE|WT|RB|RW)")
NO_CHIP_NOTE = ("TANPA CHIP - perintah tulis dan baca RFID dihapus oleh ERP, hanya untuk uji tata letak. "
                "Label sungguhan dicetak connector.")


def strip_rfid(zpl: str, *, note: bool = True) -> str:
    """ZPL tanpa blok chip (`^RS`, `^RVE`, `^RFW…^FS`, `^RFR…^FS`, `^HV…^FS`); `note` = sisipkan komentar `^FX` sesudah
    setiap `^XA` supaya berkasnya sendiri menyatakan tidak menulis chip. Baris yang masih memuat perintah RFID lain
    (format lama tak dikenal) dibuang utuh — lebih baik label tanpa satu baris daripada chip tertulis."""
    out = []
    for line in _RFID_CMD.sub("", zpl or "").split("\n"):
        if not line.strip() or _RFID_LEFT.search(line):
            continue
        out.append(line)
        if note and line.strip().startswith("^XA"):
            out.append(f"^FX{NO_CHIP_NOTE}^FS")
    return "\n".join(out)


def expected_responses(profile: Dict[str, Any], rfid: bool) -> Dict[str, Any]:
    """Untuk connector: balasan host yang ditunggu per label (tergantung profil). Disertakan di job & config."""
    if not rfid:
        return {"readback": False, "encode_result": False}
    return {"readback": "hv" in profile["encode_report"], "readback_header": HV_HEADER, "readback_term": HV_TERM,
            "encode_result": "rv" in profile["encode_report"],
            "confirm_without_readback": profile["confirm_without_readback"]}


def sample_snapshot() -> Dict[str, Any]:
    return {"label_v": LABEL_V, "lot_text": "LOT 7", "qty_big": "52,5 yd", "origin_text": "LOKAL",
            "product_name": "CHARITY EMBRO PRINT 18398 / ST 04 BIRU A",
            "template_name": "CHARITY EMBRO PRINT 18398 / ST 04", "source_name": "CHARITY EMBRO PRINT 18398 / ST 04",
            "color": "BIRU", "color_code": "001", "legacy_sku": "WP7243", "pt_code": "KSC",
            "sku": "KNPRT0085-X-BIRX-XA-XX-XX", "roll_no": "RL-2611-000123",
            "lot": "LOT-2611-0042", "qty": 52.5, "unit": "yard", "grade": "A",
            "epc": "E2" + "0" * 14 + "12345678"}


def dot_budget(profile: Dict[str, Any]) -> Dict[str, Any]:
    """Hitungan dot untuk laporan/UI: 70 mm @203 dpi ≈ 559–560 dot, @300 dpi ≈ 827 dot."""
    W, H = label_dims(profile)
    return {"dpi": profile["dpi"], "width_dots": W, "height_dots": H,
            "dots_per_mm": round(profile["dpi"] / 25.4, 3),
            "exact_width": round(profile["label_width_mm"] * profile["dpi"] / 25.4, 1),
            "exact_height": round(profile["label_height_mm"] * profile["dpi"] / 25.4, 1)}


__all__ = ["DEFAULT_PROFILE", "normalize_profile", "profile_key", "layout", "render_zpl", "payload_sha256",
           "expected_responses", "sample_snapshot", "dot_budget", "label_dims", "fit_line", "cut_middle",
           "cut_end", "format_qty_id", "strip_rfid", "LABEL_V", "SEP", "qty_big_text", "origin_text", "lot_text_of",
           "unit_short", "text_box", "grade_tertulis", "grade_tampil", "potong_kode", "fit_kode", "ekor_kode",
           "asal_tercetak", "kode_baru"]
