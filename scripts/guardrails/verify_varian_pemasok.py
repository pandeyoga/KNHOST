#!/usr/bin/env python3
"""INV-VP-01 — satu artikel, pemasok berbeda = varian berbeda (VP-1; `docs/gelombang-besar/SPEK_VARIAN_PEMASOK.md` §5).

Yang diperiksa (statik, tanpa server):
  A. pola kode produk hanya ditulis di satu berkas server (`services/kode_produk_service.py`) dan satu berkas layar
     (`utils/polaKode.js`), juga perakitannya: tempat lain yang merakit sendiri berhenti cocok begitu bentuknya berubah;
  B. daftar pemasok artikel (`product_templates.pemasok`) hanya ditulis pintunya;
  C. pemasok ARTIKEL (`supplier_id`/`supplier`/`origin` di `product_templates`) tidak dibaca di luar pintunya. Pemasok satu barang
     ditanyakan ke `kode_produk_service.pemasok_barang`; artikel berkode pendek tidak punya pemasok sama sekali;
  D. sakelar `katalog.pemasok_kedua` hanya dibaca `varian_pemasok_service.dibuka`.

Bagian datanya (ruas pemasok kode = kode singkat identitasnya, satu nomor warna = satu warna, dan lain-lain) ada di
`varian_pemasok_service.periksa_data`, dijalankan `scripts/verify_data_integrity.py`.

    python scripts/guardrails/verify_varian_pemasok.py
    python scripts/guardrails/verify_varian_pemasok.py --self-test
"""
import re
import sys
from pathlib import Path
from typing import Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, FRONTEND, Guard, B, G, R, X  # noqa: E402

POLA_SERVER, POLA_LAYAR = "services/kode_produk_service.py", "utils/polaKode.js"
PINTU = "services/varian_pemasok_service.py"
#: `[LI]` = ruas asal di pola kode; `[A-Z]{2}-[A-Z]{2}` = awalan PT-kategori.
POLA = re.compile(r"\[LI\]|\[A-Z\]\{\{?2\}?\}-\(?\[A-Z\]\{\{?2")
RAKIT = re.compile(r"\{[^{}\n]*kat[^{}\n]*\}[^\n]{0,40}\{[^{}\n]*(?:urut|nomor)[^{}\n]*\}-\{")
TULIS_DAFTAR = re.compile(r"""\$(?:push|set|pull|addToSet)["']?\s*:\s*\{[^{}\n]*["']pemasok(?:\.[^"']*)?["']\s*:""")
#: Pembaca pemasok artikel yang sah: pintunya, dan artikel lama yang kodenya masih memuat pemasok.
PEMBACA_ARTIKEL = {POLA_SERVER, PINTU, "services/varian_pemasok_migrasi.py", "services/product_template_service.py",
                   "services/kode_migrasi_service.py",
                   "services/client_dataset_service.py",   # membandingkan isian artikel yang terkunci, bukan memilih pemasok
                   "services/bmm_import_service.py",       # asal artikel lama di pratinjau impor; artikel berkode pendek lewat `entri`
                   "services/rfid_print_service.py",       # asal di label, cadangan terakhir untuk barang lama tanpa asal
                   "routers/product_templates.py"}         # jejak riwayat saat artikel dibuat
BACA_ARTIKEL = re.compile(r"""\b(?:tpl|parent|induk|template|artikel|t)(?:\.get\(\s*|\[)["'](?:supplier_id|supplier|origin)["']""")
MUAT_ARTIKEL = re.compile(r"""product_templates\.(?:find|find_one|distinct|aggregate)\((?:[^()]|\([^()]*\)){0,500}?["'](?:supplier_id|supplier|origin)["']""")
SAKELAR = "katalog.pemasok_kedua"
PEMBACA_SAKELAR = {"config_catalog_katalog.py", PINTU}


def periksa(server: Dict[str, str], layar: Dict[str, str]) -> List[str]:
    out: List[str] = []
    for rel, isi in server.items():
        for no, baris in enumerate(isi.split("\n"), 1):
            kode = baris.split("#", 1)[0]
            if rel != POLA_SERVER and (POLA.search(kode) or RAKIT.search(kode)):
                out.append(f"backend/{rel}:{no} — pola atau rakitan kode produk ditulis sendiri. Pakai `kode_produk_service` (urai_kode, "
                           "kode_varian, awalan_pemasok, rakit_segmen).")
            if rel not in (PINTU, "services/varian_pemasok_migrasi.py") and TULIS_DAFTAR.search(kode):
                out.append(f"backend/{rel}:{no} — menulis daftar pemasok artikel. Pintunya `varian_pemasok_service.daftarkan`.")
            if SAKELAR in kode and rel not in PEMBACA_SAKELAR:
                out.append(f"backend/{rel}:{no} — membaca `{SAKELAR}` sendiri. Tanyakan `varian_pemasok_service.dibuka(pt)`.")
        if rel not in PEMBACA_ARTIKEL:
            for m in [*MUAT_ARTIKEL.finditer(isi), *(BACA_ARTIKEL.finditer(isi) if "product_templates" in isi else ())]:
                out.append(f"backend/{rel}:{isi.count(chr(10), 0, m.start()) + 1} — membaca pemasok/asal dari ARTIKEL. Pemasok milik barangnya: "
                           "`products.supplier_id`, atau `kode_produk_service.pemasok_barang`.")
    for rel, isi in layar.items():
        if rel == POLA_LAYAR or "__tests__" in rel:
            continue
        for no, baris in enumerate(isi.split("\n"), 1):
            if POLA.search(baris):
                out.append(f"frontend/src/{rel}:{no} — pola kode produk ditulis sendiri. Pakai `{POLA_LAYAR}`.")
    return out


def _baca(akar: Path, pola: List[str], suffix) -> Dict[str, str]:
    return {str(p.relative_to(akar)).replace("\\", "/"): p.read_text(encoding="utf-8", errors="ignore")
            for d in pola for p in sorted(akar.glob(d)) if p.is_file() and p.suffix in suffix}


def scan() -> Guard:
    g = Guard("INV-VP-01", "satu artikel beberapa pemasok: pola kode, daftar pemasok, dan sakelarnya satu pintu")
    server = _baca(BACKEND, ["*.py", "services/**/*.py", "routers/**/*.py"], (".py",))
    server = {k: v for k, v in server.items() if not k.startswith(("backend_test", "test_"))}
    layar = _baca(FRONTEND / "src", ["**/*"], (".js", ".jsx"))
    g.bump(len(server) + len(layar))
    for wajib, isi in ((POLA_SERVER, server), (PINTU, server), (POLA_LAYAR, layar)):
        if wajib not in isi:
            g.add(f"{wajib} tidak ada, padahal menjadi satu-satunya pintu.")
    for v in periksa(server, layar):
        g.add(v)
    return g


def self_test() -> int:
    merah = [
        ("pola di berkas server lain", {"services/x.py": 'RX = re.compile(r"^[A-Z]{2}-[A-Z]{2}\\d{8}-[LI]-")'}, {}),
        ("merakit sendiri", {"services/x.py": '''k = f"{b['pt']}-{b['kat']}{yy}{urut:06d}-{asal}-{sup}"'''}, {}),
        ("menulis daftar pemasok", {"routers/x.py": 'await db.product_templates.update_one(q, {"$push": {"pemasok": e}})'}, {}),
        ("membaca pemasok artikel", {"services/purchase_x.py": 'tpl = await db.product_templates.find_one(q)\nsid = tpl.get("supplier_id")'}, {}),
        ("memuat pemasok artikel", {"services/purchase_x.py": 'await db.product_templates.find_one({"id": i}, {"_id": 0, "supplier_id": 1})'}, {}),
        ("membaca sakelar", {"services/x.py": 'await value_of("katalog.pemasok_kedua", {})'}, {}),
        ("pola di layar", {}, {"utils/rollLabels.js": "const K = /^[A-Z]{2}-[A-Z]{2}\\d{8}-[LI]-/;"}),
    ]
    hijau = [
        ("pintunya sendiri", {POLA_SERVER: 'R = r"^[A-Z]{2}-[A-Z]{2}\\d{8}-[LI]-"', PINTU: '{"$push": {"pemasok": e}}  # katalog.pemasok_kedua'}, {}),
        ("pemasok barangnya", {"services/purchase_x.py": 'p = await db.products.find_one(q, {"supplier_id": 1})\nsid = p.get("supplier_id")'}, {}),
        ("artikel tanpa pemasok", {"services/x.py": 'await db.product_templates.find_one({"id": i}, {"_id": 0, "name": 1})\nx = doc.get("supplier_id")'}, {}),
        ("kode dokumen lain", {"services/x.py": 'n = f"BMM-{yymm}-{nomor:04d}"'}, {}),
        ("komentar", {"services/x.py": "x = 1  # pola lama [LI]"}, {}),
        ("pola di berkas layarnya", {}, {POLA_LAYAR: "[A-Z]{2}-[A-Z]{2}[LI]", "x/__tests__/a.js": "[LI]"}),
    ]
    gagal = [f"harus merah: {n}" for n, s, f in merah if not periksa(s, f)] + \
            [f"harus hijau: {n} → {periksa(s, f)}" for n, s, f in hijau if periksa(s, f)]
    for x in gagal:
        print(f"{R}✗{X} {x}")
    print(f"{G if not gagal else R}{B}SELF-TEST INV-VP-01: {len(merah) + len(hijau) - len(gagal)}/{len(merah) + len(hijau)}{X}")
    return 1 if gagal else 0


if __name__ == "__main__":
    sys.exit(self_test() if "--self-test" in sys.argv else scan().finish())
