"""Siapkan data deck Flow Krusial Sales dari src/krusial.json + src/skenario/S*.json + hasil uji jalan (uji/hasil/S*/).

Keluaran: src/ppt/data.json (dibaca buat_ppt_krusial.js), src/ppt/alur/*.html (diagram berlajur, dirender jadi PNG oleh
render_alur.js), dan salinan JPEG ringan tangkapan layar di gambar/ (PNG asli uji jalan tidak di-commit).
    python docs/pelatihan/2026-12-17_sales/src/ppt/siapkan_data.py
Diagram alur memakai pembuat diagram yang sama dengan pelatihan Keuangan (`2026-11-18_keuangan/src/bangun.py: flow_svg`).
"""
import glob
import json
import os
import re
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(os.path.join(HERE, ".."))
ROOT = os.path.abspath(os.path.join(SRC, ".."))
KEU = os.path.abspath(os.path.join(ROOT, "..", "2026-11-18_keuangan", "src"))
sys.path.insert(0, KEU)
import bangun as B  # noqa: E402  (hanya flow_svg)

TANGGAL = "17 Desember 2026"
DOC_ID = "KN-LATIH-SLS-001"


def bersih(s) -> str:
    s = str(s or "")
    s = re.sub(r"\[\[(.+?)\]\]", r"[\1]", s)
    s = re.sub(r"\*(.+?)\*", r"\1", s)
    s = re.sub(r"`(.+?)`", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def opt(rel: str, max_w: int = 1400) -> str:
    """JPEG ringan di gambar/<S>/… dari PNG uji jalan (uji/hasil/<S>/…)."""
    src = os.path.join(ROOT, rel or "")
    if not rel or not os.path.exists(src):
        return ""
    dst_rel = os.path.join("gambar", os.path.relpath(src, os.path.join(ROOT, "uji", "hasil"))).rsplit(".", 1)[0] + ".jpg"
    dst = os.path.join(ROOT, dst_rel)
    if not os.path.exists(dst) or os.path.getmtime(dst) < os.path.getmtime(src):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        im = Image.open(src).convert("RGB")
        if im.width > max_w:
            im = im.resize((max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
        im.save(dst, "JPEG", quality=80, optimize=True, progressive=True)
    return dst_rel


def ukuran(rel: str):
    with Image.open(os.path.join(ROOT, rel)) as im:
        return [im.width, im.height]


def judul_langkah(aksi: str) -> str:
    t = bersih(aksi)
    for sep in (" → ", "; ", " — ", ". ", ", lalu ", " lalu "):
        if sep in t and 12 <= t.index(sep) <= 64:
            t = t[: t.index(sep)]
            break
    if len(t) > 64:
        t = t[:61].rsplit(" ", 1)[0] + "…"
    return t


def svg_html(svg: str) -> str:
    return ("<!doctype html><html><head><meta charset='utf-8'><style>html,body{margin:0;background:#fff}"
            "#d{width:1500px;padding:8px}</style></head><body><div id='d'>" + svg + "</div></body></html>")


# Peta alur penjualan: di mana tiap alur (1–7) terjadi, lintas peran.
PETA = [
    {"peran": "Sales", "label": "① Toko siap dipesan"},
    {"peran": "Sales", "label": "② Pesanan di POS"},
    {"peran": "Manajer", "label": "②③ Izin kredit · harga khusus", "cabang": "Hanya bila lewat plafon / minta harga khusus"},
    {"peran": "Finance", "label": "④ Terima lapor bayar CBD/DP"},
    {"peran": "Admin Sales", "label": "⑤ Periksa & lepas ke gudang"},
    {"peran": "Gudang", "label": "⑤ Ambil, muat, Surat Jalan"},
    {"peran": "Admin Sales", "label": "⑤ Tandai diterima"},
    {"peran": "Sales", "label": "⑥ Tagih · janji bayar"},
    {"peran": "Finance", "label": "⑥ Uang masuk (kwitansi)"},
    {"peran": "Sales", "label": "⑦ Batal · tutup sisa · retur", "cabang": "Kapan saja ada perubahan; diputus Manajer"},
]


def main() -> None:
    K = json.load(open(os.path.join(SRC, "krusial.json"), encoding="utf-8"))
    os.makedirs(os.path.join(HERE, "alur"), exist_ok=True)
    with open(os.path.join(HERE, "alur", "peta_penjualan.html"), "w", encoding="utf-8") as fh:
        fh.write(svg_html(B.flow_svg(PETA)))
    out = {"tanggal": TANGGAL, "doc_id": DOC_ID, "krusial": K, "skenario": [], "nav": []}
    for f in sorted(glob.glob(os.path.join(SRC, "skenario", "S*.json")), key=lambda p: int(re.sub(r"\D", "", os.path.basename(p)) or 0)):
        d = json.load(open(f, encoding="utf-8"))
        kode = d["kode"]
        if d.get("alur"):
            with open(os.path.join(HERE, "alur", f"{kode}.html"), "w", encoding="utf-8") as fh:
                fh.write(svg_html(B.flow_svg(d["alur"])))
        hasil = {}
        hp = os.path.join(ROOT, "uji", "hasil", kode, "hasil.json")
        if os.path.exists(hp):
            hasil = json.load(open(hp, encoding="utf-8"))
        langkah = []
        for s in d.get("langkah") or []:
            rel = opt(s.get("gambar"))
            langkah.append({"no": s.get("no"), "peran": bersih(s.get("peran")), "menu": bersih(s.get("menu")),
                            "judul": bersih(s.get("judul")) or judul_langkah(s.get("aksi")), "aksi": bersih(s.get("aksi")),
                            "isi": bersih(s.get("isi")), "hasil": bersih(s.get("hasil")), "img": rel,
                            "wh": ukuran(rel) if rel else None})
        steps = hasil.get("steps") or []
        out["skenario"].append({
            "kode": kode, "judul": bersih(d.get("judul")), "pengantar": bersih(d.get("pengantar")), "peran": bersih(d.get("peran")),
            "konsep": [bersih(x) for x in d.get("konsep") or []],
            "alur": [{"peran": a.get("peran"), "label": bersih(a.get("label")), "cabang": bersih(a.get("cabang"))}
                     for a in d.get("alur") or []],
            "dokumen_per_tahap": [{"tahap": bersih(r.get("tahap")), "dokumen": bersih(r.get("dokumen")), "buku": bersih(r.get("buku"))}
                                  for r in d.get("dokumen_per_tahap") or []],
            "titik_kontrol": [bersih(x) for x in d.get("titik_kontrol") or []],
            "kesalahan_umum": [bersih(x) for x in d.get("kesalahan_umum") or []],
            "catatan_pelatih": bersih(d.get("catatan_pelatih")),
            "langkah": langkah,
            "uji": {"ok": bool(hasil.get("ok")), "lulus": sum(1 for s in steps if s.get("ok")), "langkah": len(steps)}})
    for n in K.get("nav") or []:
        rel = opt(n.get("gambar"))
        if rel:
            out["nav"].append({"img": rel, "wh": ukuran(rel), "keterangan": n.get("keterangan", [])})
    with open(os.path.join(HERE, "data.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    n = sum(len(s["langkah"]) for s in out["skenario"])
    print(f"data.json: {len(out['skenario'])} alur · {n} layar · "
          f"{sum(1 for s in out['skenario'] for x in s['langkah'] if x['img'])} bergambar · "
          f"uji {sum(s['uji']['lulus'] for s in out['skenario'])}/{sum(s['uji']['langkah'] for s in out['skenario'])} langkah lulus")


if __name__ == "__main__":
    main()
