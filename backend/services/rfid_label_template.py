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
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from services.epc import canonical_epc, display_epc
from services.zpl_text import zpl_field

TEMPLATE_ID = "rfid_70x22"
TEMPLATE_VERSION = 2   # PRN-ERP — 2: huruf menyusut + potong tengah + koma desimal + ^PO (render ulang saat klaim)
BASE_DPI = 203

DEFAULT_PROFILE: Dict[str, Any] = {
    "template": TEMPLATE_ID,
    "dpi": 203,                    # 203 | 300 (cek label pabrik / ~HI saat uji meja)
    "label_width_mm": 70.0,
    "label_height_mm": 22.0,
    "offset_x_dots": 0,            # ^LH x — geser seluruh isi ke kanan (0..200)
    "offset_y_dots": 0,            # ^LH y — geser ke bawah (0..200)
    "label_top": 0,                # ^LT −120..120 — penyetelan halus vertikal
    "darkness": None,              # ^MD −30..30 (None = setelan printer)
    "print_speed": None,           # ^PR 1..14 (None = setelan printer)
    "rfid_position": "",           # ^RS p: "" = bawaan printer; mis. "F0", "B4" (mm) atau angka dot (firmware lama)
    "rfid_tries": 1,               # ^RS n 1..10 — 1 = satu label per item (hasil per item jelas)
    "rfid_error_mode": "N",        # ^RS e: N lanjut | P jeda | E mode galat
    "void_length_dots": None,      # ^RS v — panjang cetakan VOID (None = bawaan)
    "encode_report": "hv",         # none | hv (^RFR+^HV baca balik EPC) | rv (^RVE _+,n_/_-,n_) | hv+rv
    "confirm_without_readback": False,  # encode_report=none: True → tanpa galat dianggap encode terkonfirmasi
    #                                     PRN-ERP P9 — hanya sah bersama mode galat P/E (mode N: VOID = "sukses")
    "qr_magnification": None,      # None = otomatis dari tinggi label
    "media_rfid": True,            # media berinlay: label cetak ulang teks membawa chip kosong (lihat laporan)
    "orientation": "",             # PRN-ERP K5 — ^PO: "" = bawaan printer (tanpa ^PO) | N normal | I terbalik 180°
}

ENCODE_REPORTS = ("none", "hv", "rv", "hv+rv")
ERROR_MODES = ("N", "P", "E")
ORIENTATIONS = ("", "N", "I")
# PRN-ERP P9 — "anggap chip tertulis tanpa laporan encode" hanya boleh bila printer BERHENTI saat encode gagal
# (P jeda / E mode galat). Dengan N printer mencetak VOID lalu lanjut → connector menyatakan chip kosong "tertulis".
CONFIRM_WITHOUT_READBACK_MODES = ("P", "E")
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
        (-120 <= p["label_top"] <= 120, "label top −120..120"),
        (1 <= p["rfid_tries"] <= 10, "jumlah percobaan encode 1–10"),
        (p["rfid_error_mode"] in ERROR_MODES, "mode galat RFID N/P/E"),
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
    if p["confirm_without_readback"] and p["rfid_error_mode"] not in CONFIRM_WITHOUT_READBACK_MODES:
        raise ValueError("Profil printer tidak valid: 'anggap chip tertulis tanpa laporan encode' hanya boleh bila mode "
                         "galat RFID P (jeda) atau E (mode galat) — dengan N printer mencetak VOID lalu lanjut, sehingga "
                         "label tanpa chip tertulis dianggap sukses.")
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


def cut_middle(text: str, max_chars: int) -> Tuple[str, bool]:
    """PRN-ERP — teks > `max_chars` dipotong di TENGAH ("..") supaya ujungnya tetap: nama produk berakhiran varian
    (warna + grade, sesudah " / " terakhir) mempertahankan varian utuh; teks lain berbagi kepala/ekor sama panjang."""
    t = " ".join(str(text or "").split())
    if len(t) <= max_chars:
        return t, False
    room = max_chars - len(ELLIPSIS)
    if room < 4:
        return t[:max(1, max_chars)].rstrip(), True
    tail = ""
    if " / " in t:
        seg = t.rsplit(" / ", 1)[1].strip()
        if seg and len(seg) <= room - 4:      # kepala minimal 4 huruf (nama produk tetap dikenali)
            tail = seg
    if not tail:
        tail = t[-((room + 1) // 2):].lstrip()
    head = t[:room - len(tail)].rstrip()
    return f"{head}{ELLIPSIS}{tail}", True


def fit_line(text: str, width_dots: float, sizes: Sequence[Tuple[int, int]],
             glyph: float = 0.62) -> Dict[str, Any]:
    """Pilih ukuran font (tinggi, lebar dot) TERBESAR yang membuat teks muat di `width_dots`; bila ukuran terkecil pun
    tidak muat, potong tengah. → {text, h, w, max_chars, cut, shrunk}."""
    t = " ".join(str(text or "").split())
    for i, (h, w) in enumerate(sizes):
        max_chars = max(4, int(width_dots // (w * glyph)))
        if len(t) <= max_chars:
            return {"text": t, "h": h, "w": w, "max_chars": max_chars, "cut": False, "shrunk": i > 0}
    h, w = sizes[-1]
    max_chars = max(4, int(width_dots // (w * glyph)))
    out, cut = cut_middle(t, max_chars)
    return {"text": out, "h": h, "w": w, "max_chars": max_chars, "cut": cut, "shrunk": len(sizes) > 1}


def format_qty_id(qty: Any) -> str:
    """Angka jumlah gaya Indonesia: koma desimal, titik ribuan, maks 2 desimal tanpa nol di belakang ("52,5")."""
    try:
        q = float(qty or 0)
    except (TypeError, ValueError):
        q = 0.0
    s = f"{q:,.2f}".rstrip("0").rstrip(".")
    return s.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def _fmt_qty(qty: Any, unit: str) -> str:
    return f"{format_qty_id(qty)} {unit or ''}".strip()


def label_content(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    """Isi terbaca manusia dari snapshot item (dibekukan saat job dibuat)."""
    epc = snapshot.get("epc") or ""
    return {
        "title": snapshot.get("product_name") or snapshot.get("sku") or "",
        "sku": snapshot.get("sku") or "",
        "roll_no": snapshot.get("roll_no") or "",
        "kata": snapshot.get("kata") or "Roll",   # BSK — "Karung" untuk karung BS; bawaan "Roll"
        "lot": snapshot.get("lot") or "-",
        "qty": _fmt_qty(snapshot.get("qty"), snapshot.get("unit") or ""),
        "grade": snapshot.get("grade") or "",
        "epc": epc,
        "epc_tail": (epc[-8:] if epc else ""),
    }


# Lebar rata-rata glif font 0 ≈ 0,62 × parameter lebar (perkiraan konservatif — wajib dicek di uji meja).
_GLYPH = 0.62

# PRN-ERP — ukuran font per baris (tinggi, lebar dalam dot @203 dpi), dari besar ke kecil. Ukuran pertama = tata letak
# PREP-F; ukuran terakhir = batas terbaca (h20/w16 ≈ 2,5 mm). Di 300 dpi semua diskalakan 300/203.
ROW_SIZES: Dict[str, Tuple[Tuple[int, int], ...]] = {
    "title": ((26, 22), (24, 20), (22, 18), (20, 16)),
    "sku": ((22, 18), (20, 16)),
    "roll_no": ((26, 24), (24, 22), (22, 20)),
    "lot_qty": ((22, 18), (20, 16)),
    "epc": ((20, 16),),
}


def layout(snapshot: Dict[str, Any], profile: Dict[str, Any], *, rfid: bool = True) -> Dict[str, Any]:
    """Tata letak label (dot) — dasar 203 dpi, diskalakan untuk 300 dpi."""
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
    epc_line = f"EPC ..{c['epc_tail']}" if c["epc_tail"] else "EPC -"
    if c["grade"]:
        epc_line += f"  G {c['grade']}"
    rows = [  # (teks, y dasar 203 dpi, peran) — ukuran font per peran di ROW_SIZES
        (c["title"], 10, "title"),
        (c["sku"], 40, "sku"),
        (f"{c['kata']} {c['roll_no']}", 66, "roll_no"),
        (f"Lot {c['lot']} | {c['qty']}", 98, "lot_qty"),
        (epc_line, 126, "epc"),
    ]
    truncated: List[str] = []
    shrunk: List[str] = []
    for text, y, role in rows:
        sizes = [(round(h * s), round(w * s)) for h, w in ROW_SIZES[role]]
        f = fit_line(text, tw, sizes, _GLYPH)
        if f["cut"]:
            truncated.append(role)
        elif f["shrunk"]:
            shrunk.append(role)
        elements.append({"type": "text", "x": x0, "y": round(y * s), "h": f["h"], "w": f["w"], "text": f["text"],
                         "max_chars": f["max_chars"], "role": role, "width": tw, "cut": f["cut"]})
    bottom = max(e["y"] + (e.get("h") or e.get("size") or 0) for e in elements)
    warnings = []
    if bottom > H - m // 2:
        warnings.append(f"Isi label melewati tinggi media ({bottom} > {H} dot) — periksa profil/ukuran label.")
    if x0 + 40 > W:
        warnings.append("Kolom teks terlalu sempit — kecilkan QR (pembesaran) atau perlebar label.")
    if truncated:
        warnings.append("Teks terpotong di tengah (..) agar muat: " + ", ".join(truncated))
    return {"template": TEMPLATE_ID, "template_version": TEMPLATE_VERSION, "dpi": profile["dpi"],
            "width_dots": W, "height_dots": H, "width_mm": profile["label_width_mm"],
            "height_mm": profile["label_height_mm"], "offset_x_dots": profile["offset_x_dots"],
            "offset_y_dots": profile["offset_y_dots"], "rfid": rfid, "elements": elements,
            "truncated": truncated, "shrunk": shrunk, "warnings": warnings,
            "orientation": profile.get("orientation") or "",
            "epc_display": display_epc(c["epc"]) if c["epc"] else ""}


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
    if rfid:
        lines += _rfid_block(canonical_epc(snapshot.get("epc")), profile)
    for e in lay["elements"]:
        if e["type"] == "qr":
            lines.append(f"^FO{e['x']},{e['y']}^BQN,2,{e['mag']}^FH_^FDMA,{zpl_field(e['data'], 60)}^FS")
        else:
            lines.append(f"^FO{e['x']},{e['y']}^A0N,{e['h']},{e['w']}^FH_^FD{zpl_field(e['text'], e['max_chars'])}^FS")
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
    return {"product_name": "Batik Mega Mendung Premium", "sku": "BTK-MEGA-001", "roll_no": "RL-2611-000123",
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
           "format_qty_id", "strip_rfid"]
