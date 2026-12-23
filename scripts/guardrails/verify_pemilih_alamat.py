#!/usr/bin/env python3
"""INV-ALAMAT-01 — alamat pelanggan dipilih lewat satu pemilih, bukan "alamat pertama di daftar".

Yang dicegah (G2-A): layar dan server memakai `addresses[0]` sebagai alamat utama. Urutan daftar = urutan dibuat, jadi alamat
pertama bisa bukan alamat utama, bisa sudah diarsipkan, dan pelanggan yang didaftarkan sampai kota tidak punya alamat sama sekali.

ATURAN (statik, tanpa server):
  A. Tidak ada pengambilan alamat pertama: `addresses[0]`, `addresses?.[0]`, `(addresses || [])[0]`, `(….get("addresses") or [{}])[0]`,
     `addresses.at(0)`.
  B. Tidak ada pemilih alamat utama/tagih buatan sendiri dari daftar alamat (`addresses … find(is_primary)`, `next(… addresses …
     is_primary)`).
Pakai `services/customer_identity.py` (`alamat_utama`, `alamat_kirim`, `alamat_tagih`, `alamat_pesanan`) di server dan
`frontend/src/utils/alamatPelanggan.js` di layar. Diperiksa: `backend/` (selain uji, seed, dan skrip) dan `frontend/src`
(selain uji). Tidak ada daftar pengecualian selain dua berkas pemilih itu.

    python scripts/guardrails/verify_pemilih_alamat.py [--self-test]
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
from _common import FRONTEND, ROOT, Guard  # noqa: E402

BACKEND = ROOT / "backend"
PEMILIH = {BACKEND / "services" / "customer_identity.py", FRONTEND / "src" / "utils" / "alamatPelanggan.js"}
BUKAN_JALAN = {"scripts", "tests", "tests_mem", "__pycache__", "uploads", "venv", ".venv", "__tests__", "node_modules"}
# `addresses`, `addresses"`, `addresses")` lalu boleh `or [{}]` / `|| []` / `?.` sebelum `[0]`.
PERTAMA = re.compile(r"\baddresses\b[\"']?\]?\)*\s*(?:(?:or|\|\||\?\?)\s*\[[^\]]*\]\s*\)*)?\s*(?:\?\.)?\s*(?:\[\s*0\s*\]|\.at\(\s*0\s*\))")
SENDIRI = (re.compile(r"\baddresses\b[^;\n]{0,60}\.(?:find|filter)\([^;\n]{0,60}\bis_(?:primary|billing)\b"),
           re.compile(r"\bnext\(\s*\(?[^\n]{0,60}\bfor\b[^\n]{0,60}\baddresses\b[^\n]{0,80}\bis_(?:primary|billing)\b"))
KOMENTAR = {".py": re.compile(r"#[^\n]*|\"\"\".*?\"\"\"", re.S), ".js": re.compile(r"/\*.*?\*/|(?<!:)//[^\n]*", re.S)}


def periksa(teks: str, akhiran: str):
    pola = KOMENTAR[".py" if akhiran == ".py" else ".js"]
    t = pola.sub(lambda m: "\n" * m.group(0).count("\n"), teks)
    out = [(m, "mengambil alamat pertama di daftar") for m in PERTAMA.finditer(t)]
    out += [(m, "memilih alamat utama dengan caranya sendiri") for rx in SENDIRI for m in rx.finditer(t)]
    return sorted((t.count("\n", 0, m.start()) + 1, pesan) for m, pesan in out)


def berkas():
    for akar, akhiran in ((BACKEND, {".py"}), (FRONTEND / "src", {".js", ".jsx"})):
        for folder, sub, nama_berkas in os.walk(akar):
            sub[:] = [s for s in sub if s not in BUKAN_JALAN]
            for nama in sorted(nama_berkas):
                p = akar.__class__(folder) / nama
                if p.suffix in akhiran and p not in PEMILIH and ".test." not in nama \
                        and not re.match(r"(test_|seed_|backend_test|conftest)", nama):
                    yield p


def uji_diri() -> int:
    merah = [(".py", 'a = (c.get("addresses") or [{}])[0]'), (".py", 'a = c["addresses"][0]["id"]'), (".py", "x = addresses[0]"),
             (".py", 'a = next((a for a in c.get("addresses") or [] if a.get("is_primary")), None)'),
             (".jsx", 'setSelectedAddress(c?.addresses?.[0]?.id || "")'), (".js", "const a = (c.addresses || [])[0];"),
             (".js", "response.data.addresses[0].id"), (".js", "c.addresses.at(0)"),
             (".jsx", "const u = (c.addresses || []).find((a) => a.is_primary) || null;")]
    hijau = [(".py", 'daftar = [baru if a.get("id") == address_id else a for a in customer["addresses"]]'),
             (".py", "# addresses[0] bukan alamat utama\nalamat = alamat_utama(customer)"),
             (".py", 'q = {"addresses.0.city": 1}'), (".js", "const list = alamatAktif(c); // addresses[0]"),
             (".js", 'const a = pelanggan.addresses.find((x) => x.id === dipilih);'), (".js", "ctx.addresses.map((a) => a.id)"),
             (".js", 'open("https://contoh.id/x"); alamatUtama(c)?.id')]
    gagal = [f"tidak tertangkap: {t}" for a, t in merah if not periksa(t, a)]
    gagal += [f"salah tuduh: {t}" for a, t in hijau if periksa(t, a)]
    for x in gagal:
        print("  [FAIL] SELF-TEST", x)
    if not gagal:
        print(f"  [PASS] SELF-TEST: {len(merah)} pelanggaran tertangkap, {len(hijau)} pemakaian sah tidak salah tuduh.")
    return 1 if gagal else 0


def main() -> int:
    if "--self-test" in sys.argv and uji_diri():
        return 1
    g = Guard("INV-ALAMAT-01", "Alamat pelanggan dipilih lewat satu pemilih")
    for p in berkas():
        g.bump()
        for baris, pesan in periksa(p.read_text(encoding="utf-8", errors="ignore"), p.suffix):
            g.add(f"{p.relative_to(ROOT)}:{baris} — {pesan}. Pakai `customer_identity.alamat_*` (server) atau "
                  "`utils/alamatPelanggan` (layar).")
    return g.finish()


if __name__ == "__main__":
    raise SystemExit(main())
