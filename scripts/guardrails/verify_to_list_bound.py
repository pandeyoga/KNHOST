#!/usr/bin/env python3
"""INV-PERF-01 — `to_list(n)` dengan n > 20000 DILARANG di kode produksi backend,
kecuali terdaftar di ALLOWLIST ber-alasan tertulis (≥20 karakter) — pola INV-UI-07/08.

Kelas cacat yang ditutup (T-03 audit 2026-09): 63 pemanggilan `to_list(≥20000)`;
beberapa memuat SELURUH koleksi lalu menyaring di Python (mis. `product_sales_velocity`
memuat semua `inventory_movements` untuk memilih 2 jenis mutasi). Angka ini hanya bisa
TURUN: entri ALLOWLIST yang sudah tidak ada di kode → MERAH juga (ratchet), supaya
daftar-kecuali tidak menjadi kuburan alasan basi.

Cakupan: backend/**/*.py KECUALI berkas uji/POC/seed/skrip migrasi (`backend/scripts/`,
`backend/tests/`, `*test*`, `*_poc*`, `seed_*`, `_smoke*`, `poc_*`).

G5-D — aturan kedua: membaca SELURUH koleksi besar (saringan kosong) dengan batas angka, `db.products.find({}).to_list(2000)`,
juga dilarang: di data besar barang ke-2.001 dianggap tidak ada (nama kosong, "Produk tidak ditemukan", jumlah kurang).
Pakai `services/muat_data.py` (`produk_untuk`, `peta_dokumen`, `per_kelompok`), agregasi, atau `to_list(None)` dengan
proyeksi kolom. Bacaan berbatas yang memang "sekian baris saja" ditulis `.limit(n).to_list(n)`. Bacaan bersaring yang tetap
terpotong saat berjalan ditandai `backend/batas_baca.py`.

Pakai:  python3 scripts/guardrails/verify_to_list_bound.py
        python3 scripts/guardrails/verify_to_list_bound.py --self-test
"""
from __future__ import annotations

import ast
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
from _common import Guard, BACKEND, G, R, X  # noqa: E402

LIMIT = 20000
RE_TOLIST = re.compile(r"\.to_list\(\s*([0-9_]+)\s*\)")
EXCLUDE_PARTS = ("/tests/", "/scripts/", "/_legacy/")
EXCLUDE_NAME = re.compile(r"(test|_poc|^poc_|^seed_|^_smoke|^_)", re.I)

# Kunci: (path relatif ke backend, n). Nilai: (jumlah kejadian yang DIIZINKAN, alasan ≥20 huruf).
# Menambah kejadian baru di berkas yang sama dengan n sama → jumlah naik → MERAH.
ALLOWLIST: dict[tuple[str, int], tuple[int, str]] = {
}

# G5-D — koleksi yang tumbuh sampai puluhan/ratusan ribu baris (master & transaksi).
KOLEKSI_BESAR = frozenset({
    "products", "product_templates", "customers", "entity_prices", "customer_prices", "sales_orders", "shipments", "wms_tasks",
    "journal_entries", "inventory_rolls", "inventory_movements", "inventory_balances", "inventory_lots", "cash_transactions",
    "ar_receipts", "purchase_orders", "vendor_bills", "payment_plans", "customer_balances", "credit_notes"})
# Pengisian awal basis data (bukan jalur permintaan): (berkas, koleksi) → alasan.
BOLEH_UTUH: dict[tuple[str, str], str] = {}


def _utuh_berbatas(src: str) -> list[tuple[int, str, int]]:
    """[(baris, koleksi, n)] pembacaan `db.<koleksi besar>.find({}…).to_list(n)` tanpa `.limit(...)`."""
    out = []
    for node in ast.walk(ast.parse(src)):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "to_list" and node.args
                and isinstance(node.args[0], ast.Constant) and type(node.args[0].value) is int):
            continue
        x, berlimit = node.func.value, False
        while isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr != "find":
            berlimit |= x.func.attr == "limit"
            x = x.func.value
        if berlimit or not (isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute)):
            continue
        k = x.func.value
        nama = k.attr if isinstance(k, ast.Attribute) else (
            k.slice.value if isinstance(k, ast.Subscript) and isinstance(k.slice, ast.Constant) else "")
        kosong = not x.args or (isinstance(x.args[0], ast.Dict) and not x.args[0].keys)
        if nama in KOLEKSI_BESAR and kosong:
            out.append((node.lineno, nama, node.args[0].value))
    return out


def scan_utuh(root: Path = BACKEND) -> dict[tuple[str, str], list[tuple[int, int]]]:
    found: dict[tuple[str, str], list[tuple[int, int]]] = {}
    for f in sorted(root.rglob("*.py")):
        rel = str(f.relative_to(root))
        if any(p in f"/{rel}" for p in EXCLUDE_PARTS) or EXCLUDE_NAME.search(f.name) or "/tests_mem/" in f"/{rel}":
            continue
        for ln, kol, n in _utuh_berbatas(f.read_text(errors="ignore")):
            found.setdefault((rel, kol), []).append((ln, n))
    return found


def scan(root: Path = BACKEND) -> dict[tuple[str, int], list[int]]:
    """{(rel_path, n): [nomor baris, ...]} untuk semua to_list(n > LIMIT) di kode produksi."""
    found: dict[tuple[str, int], list[int]] = {}
    for f in sorted(root.rglob("*.py")):
        rel = str(f.relative_to(root))
        if any(p in f"/{rel}" for p in EXCLUDE_PARTS) or EXCLUDE_NAME.search(f.name):
            continue
        for i, line in enumerate(f.read_text(errors="ignore").splitlines(), 1):
            for m in RE_TOLIST.finditer(line):
                n = int(m.group(1).replace("_", ""))
                if n > LIMIT:
                    found.setdefault((rel, n), []).append(i)
    return found


def check(found: dict[tuple[str, int], list[int]], allow=ALLOWLIST) -> Guard:
    g = Guard("INV-PERF-01", f"to_list(n) dengan n > {LIMIT} dilarang di kode produksi (kecuali allowlist ber-alasan)")
    for key, lines in sorted(found.items()):
        g.bump()
        rel, n = key
        if key not in allow:
            g.add(f"backend/{rel}:{','.join(map(str, lines))} — to_list({n}) > {LIMIT}. Pindahkan penyaring ke query / "
                  "pakai agregasi / paginasi (backend/pagination.py), atau daftarkan di ALLOWLIST dengan alasan ≥20 huruf.")
            continue
        cap, reason = allow[key]
        if len(reason.strip()) < 20:
            g.add(f"backend/{rel} to_list({n}): alasan allowlist terlalu pendek (<20 huruf): {reason!r}")
        if len(lines) > cap:
            g.add(f"backend/{rel}:{','.join(map(str, lines))} — to_list({n}) muncul {len(lines)}× > {cap}× yang diizinkan. "
                  "Kejadian BARU tidak boleh ditambah; angka ini hanya boleh turun.")
    for key, (cap, _) in allow.items():
        g.bump()
        if key not in found:
            g.add(f"backend/{key[0]} to_list({key[1]}) ada di ALLOWLIST tetapi tidak lagi di kode — hapus entrinya (ratchet).")
    return g


def check_utuh(g: Guard, found: dict[tuple[str, str], list[tuple[int, int]]], boleh=None) -> Guard:
    boleh = BOLEH_UTUH if boleh is None else boleh
    for (rel, kol), titik in sorted(found.items()):
        g.bump()
        if len(boleh.get((rel, kol), "").strip()) >= 20:
            continue
        for ln, n in titik:
            g.add(f"backend/{rel}:{ln} — `{kol}` dibaca utuh tetapi berhenti di {n} baris: selebihnya dianggap tidak ada. Pakai "
                  "services/muat_data.py, agregasi, atau `.limit(n)` bila memang hanya sekian baris yang dimaksud.")
    for rel, kol in boleh:
        g.bump()
        if (rel, kol) not in found:
            g.add(f"backend/{rel} `{kol}` ada di BOLEH_UTUH tetapi tidak lagi di kode — hapus entrinya (ratchet).")
    return g


def self_test() -> int:
    fails = 0

    def case(name, found, allow, expect_red):
        nonlocal fails
        g = check(found, allow)
        red = bool(g.violations)
        ok = red == expect_red
        fails += 0 if ok else 1
        print(f"  [{G if ok else R}{'PASS' if ok else 'FAIL'}{X}] {name} → {'MERAH' if red else 'hijau'}")

    case("kode bersih, allowlist kosong → hijau", {}, {}, False)
    case("to_list(50000) baru tanpa allowlist → MERAH", {("services/x.py", 50000): [10]}, {}, True)
    case("to_list(20000) tepat batas → tidak dipindai (hijau)", scan_fake("x = await db.a.find().to_list(20000)\n"), {}, False)
    case("to_list(20001) → MERAH", scan_fake("x = await db.a.find().to_list(20001)\n"), {}, True)
    case("to_list(100_000) dengan underscore → MERAH", scan_fake("x = await db.a.find().to_list(100_000)\n"), {}, True)
    case("terdaftar dengan alasan panjang → hijau", {("services/x.py", 50000): [10]},
         {("services/x.py", 50000): (1, "alasan yang cukup panjang untuk lolos")}, False)
    case("terdaftar tapi alasan pendek → MERAH", {("services/x.py", 50000): [10]},
         {("services/x.py", 50000): (1, "pendek")}, True)
    case("kejadian bertambah melebihi kuota allowlist → MERAH", {("services/x.py", 50000): [10, 20]},
         {("services/x.py", 50000): (1, "alasan yang cukup panjang untuk lolos")}, True)
    case("entri allowlist basi (kode sudah bersih) → MERAH (ratchet)", {},
         {("services/x.py", 50000): (1, "alasan yang cukup panjang untuk lolos")}, True)
    case("berkas uji/POC/seed dikecualikan → hijau",
         scan_fake("x = await db.a.find().to_list(999999)\n", name="test_core_x_poc.py"), {}, False)

    def utuh(name, src, red, boleh=None):
        nonlocal fails
        found = {("services/x.py", kol): [(ln, n)] for ln, kol, n in _utuh_berbatas(src)}
        merah = bool(check_utuh(Guard("INV-PERF-01", "uji"), found, boleh or {}).violations)
        fails += 0 if merah == red else 1
        print(f"  [{G if merah == red else R}{'PASS' if merah == red else 'FAIL'}{X}] {name} → {'MERAH' if merah else 'hijau'}")

    utuh("peta semua barang berbatas 2000 → MERAH", "async def f():\n x = await db.products.find({}, {'_id': 0}).to_list(2000)\n", True)
    utuh("bentuk db['products'].sort(...) → MERAH", "async def f():\n x = await db['products'].find().sort('a', 1).to_list(500)\n", True)
    utuh("to_list(None) → hijau", "async def f():\n x = await db.products.find({}).to_list(None)\n", False)
    utuh("`.limit(20)` disengaja → hijau", "async def f():\n x = await db.products.find({}).limit(20).to_list(20)\n", False)
    utuh("bersaring → hijau (ditandai saat berjalan)", "async def f():\n x = await db.products.find({'id': 1}).to_list(20)\n", False)
    utuh("koleksi kecil → hijau", "async def f():\n x = await db.warehouses.find({}).to_list(100)\n", False)
    utuh("entri BOLEH_UTUH basi → MERAH", "x = 1\n", True, {("services/y.py", "products"): "alasan yang cukup panjang untuk lolos"})
    real = check_utuh(check(scan()), scan_utuh())
    ok = not real.violations
    fails += 0 if ok else 1
    print(f"  [{G if ok else R}{'PASS' if ok else 'FAIL'}{X}] kode nyata saat ini HIJAU ({len(real.violations)} pelanggaran)")
    for v in real.violations:
        print(f"    ✗ {v[:160]}")
    print(f"{G if not fails else R}  SELF-TEST {'HIJAU' if not fails else 'MERAH'} ({fails} gagal).{X}")
    return 1 if fails else 0


def scan_fake(src: str, name: str = "services/fake_service.py") -> dict:
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src)
        return scan(Path(d))


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    return check_utuh(check(scan()), scan_utuh()).finish()


if __name__ == "__main__":
    sys.exit(main())
