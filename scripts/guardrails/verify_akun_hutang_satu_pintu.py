#!/usr/bin/env python3
"""INV-HB-01 (G4-C VB-2, rancangan vendor biaya §5.2) — akun hutang di jalur tagihan, bayar, kontrabon, dan selisih bayar
hanya dari SATU pembantu `gl_service.akun_hutang_dokumen` (potret `ap_ledger` dokumen: usaha 2-1100 / biaya 2-1120).

Tagihan biaya dibukukan ke Hutang Biaya; jalur yang menulis akun hutangnya langsung (mis. `ACC_HUTANG` di lawan kas bayar)
akan membayar hutang biaya dari Hutang Usaha — saldo satu akun negatif, akun lain lebih, dan rekonsiliasi kedua jenis
hutang salah. Pola INV-UMP-01 (`verify_akun_uang_muka_pemasok.py`).

Statik (`ast`) atas `CAKUPAN`:
  * MODUL (seluruh isi berkas): bayar hutang, kontrabon, selisih bayar, tagihan biaya;
  * FUNGSI di `gl_service`: jurnal tagihan, potongan kontrabon, hapus sisa hutang, lawan kas keluar;
  * CABANG `ref_type == "vendor_bill"` / `"contra_bon"` di `gl_service._cash_out_contra` (cabang lain fungsi itu —
    mis. biaya masuk `landed_cost` — bukan jalur tagihan);
  * FUNGSI keputusan selisih bayar & pembaliknya di `posting_registry`.
MERAH bila di cakupan itu:
  [1] string harfiah TEPAT "2-1100" atau "2-1120" (teks panjang yang menyebut kode, mis. pesan / docstring, tidak);
  [2] nama `ACC_HUTANG` / `ACC_HUTANG_BIAYA` dibaca (`gl.ACC_HUTANG`, nama polos), diimpor, atau disebut sebagai teks TEPAT;
  [3] kunci pemetaan TEPAT "pembelian.hutang" / "hutang.biaya" (`account_for` / `account_key` melewati potret dokumen).
Juga MERAH: lokasi `CAKUPAN` yang tidak ditemukan lagi — penjaga tidak boleh buta diam-diam; daftar cakupan ikut kode.

Pakai:  python3 scripts/guardrails/verify_akun_hutang_satu_pintu.py
        python3 scripts/guardrails/verify_akun_hutang_satu_pintu.py --self-test
        python3 scripts/guardrails/verify_akun_hutang_satu_pintu.py --lapor
"""
from __future__ import annotations

import ast
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from _common import Guard, ROOT, G, R, X  # noqa: E402

INV = "INV-HB-01"
KODE = {"2-1100", "2-1120"}
NAMA = {"ACC_HUTANG", "ACC_HUTANG_BIAYA"}
KUNCI = {"pembelian.hutang", "hutang.biaya"}

#: (berkas di bawah `backend/`, fungsi atau "" = seluruh modul, nilai `ref_type` cabang atau "" = seluruh fungsi).
CAKUPAN: Tuple[Tuple[str, str, str], ...] = (
    ("services/ap_payment_service.py", "", ""),
    ("services/contra_bon_service.py", "", ""),
    ("services/payment_variance_service.py", "", ""),
    ("services/expense_bill_service.py", "", ""),
    ("services/gl_service.py", "post_vendor_bill", ""),
    ("services/gl_service.py", "post_contra_bon_deduction", ""),
    ("services/gl_service.py", "post_ap_variance_writeoff", ""),
    ("services/gl_service.py", "_lawan_kas_keluar", ""),
    ("services/gl_service.py", "_cash_out_contra", "vendor_bill"),
    ("services/gl_service.py", "_cash_out_contra", "contra_bon"),
    ("services/posting_registry.py", "post_variance_decision", ""),
    ("services/posting_registry.py", "post_variance_decision_reversal", ""),
)
RULE_TEXT = {
    1: "kode akun hutang harfiah \"2-1100\"/\"2-1120\" di jalur tagihan — pakai `gl_service.akun_hutang_dokumen`",
    2: "`ACC_HUTANG`/`ACC_HUTANG_BIAYA` dipakai di jalur tagihan — pakai `gl_service.akun_hutang_dokumen`",
    3: "kunci pemetaan hutang (`pembelian.hutang`/`hutang.biaya`) dipakai di jalur tagihan — pakai "
       "`gl_service.akun_hutang_dokumen`",
}


def _lokasi(item: Tuple[str, str, str]) -> str:
    berkas, fungsi, cabang = item
    return f"{berkas}:{fungsi or '<modul>'}" + (f"[{cabang}]" if cabang else "")


def _fungsi(tree: ast.AST, nama: str) -> List[ast.AST]:
    return [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == nama]


def _menyebut(node: ast.AST, nilai: str) -> bool:
    return any(isinstance(n, ast.Constant) and n.value == nilai for n in ast.walk(node))


def _cabang(fn: ast.AST, nilai: str) -> List[ast.stmt]:
    badan: List[ast.stmt] = []
    for n in ast.walk(fn):
        if isinstance(n, ast.If) and _menyebut(n.test, nilai):
            badan.extend(n.body)
    return badan


def _temuan(nodes: Iterable[ast.AST], awal: str) -> Dict[str, Dict[int, List[int]]]:
    found: Dict[str, Dict[int, List[int]]] = {}

    def hit(fn: str, rule: int, line: int) -> None:
        found.setdefault(fn, {}).setdefault(rule, []).append(line)

    def walk(node: ast.AST, fn: str) -> None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if node.value in KODE:
                hit(fn, 1, node.lineno)
            elif node.value in KUNCI:
                hit(fn, 3, node.lineno)
            elif node.value in NAMA:
                hit(fn, 2, node.lineno)
        elif isinstance(node, ast.ImportFrom) and any(a.name in NAMA for a in node.names):
            hit(fn, 2, node.lineno)
        elif isinstance(node, ast.Name) and node.id in NAMA and isinstance(node.ctx, ast.Load):
            hit(fn, 2, node.lineno)
        elif isinstance(node, ast.Attribute) and node.attr in NAMA and isinstance(node.ctx, ast.Load):
            hit(fn, 2, node.lineno)
        for ch in ast.iter_child_nodes(node):
            nfn = fn
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)):
                nfn = f"{fn}.{ch.name}" if fn and not fn.endswith(">") else ch.name
            walk(ch, nfn)

    for n in nodes:
        walk(n, awal)
    return found


def scan(root: Path, cakupan: Iterable[Tuple[str, str, str]] = CAKUPAN
         ) -> Tuple[Dict[str, Dict[int, List[int]]], List[str], int]:
    found: Dict[str, Dict[int, List[int]]] = {}
    hilang: List[str] = []
    n = 0
    trees: Dict[str, Optional[ast.AST]] = {}
    for item in cakupan:
        berkas, fungsi, cabang = item
        if berkas not in trees:
            p = root / "backend" / berkas
            try:
                trees[berkas] = ast.parse(p.read_text(encoding="utf-8")) if p.exists() else None
            except (SyntaxError, UnicodeDecodeError):
                trees[berkas] = None
        tree = trees[berkas]
        if tree is None:
            hilang.append(_lokasi(item))
            continue
        if not fungsi:
            nodes: List[ast.AST] = [tree]
            awal = "<modul>"
        else:
            fns = _fungsi(tree, fungsi)
            nodes = [st for fn in fns for st in (_cabang(fn, cabang) if cabang else [fn])]
            awal = fungsi + (f"[{cabang}]" if cabang else "")
            if not nodes:
                hilang.append(_lokasi(item))
                continue
            if not cabang:
                nodes = [st for fn in fns for st in fn.body]
        n += 1
        for fn, aturan in _temuan(nodes, awal).items():
            lok = f"{berkas}:{fn}"
            for rule, baris in aturan.items():
                found.setdefault(lok, {}).setdefault(rule, []).extend(baris)
    return found, hilang, n


def check(root: Path = ROOT, cakupan: Iterable[Tuple[str, str, str]] = CAKUPAN) -> Guard:
    g = Guard(INV, "akun hutang jalur tagihan, bayar, kontrabon lewat satu pembantu `gl_service.akun_hutang_dokumen`")
    found, hilang, n = scan(root, cakupan)
    g.bump(n)
    for lok in hilang:
        g.add(f"cakupan {lok} tidak ditemukan (berkas/fungsi/cabang diganti?) — perbarui CAKUPAN penjaga ini")
    for lok, aturan in sorted(found.items()):
        for rule, baris in sorted(aturan.items()):
            g.add(f"[{rule}] {lok} baris {', '.join(map(str, sorted(baris)))}: {RULE_TEXT[rule]}")
    return g


def lapor(root: Path = ROOT) -> Dict[str, Any]:
    found, hilang, _ = scan(root)
    return {"temuan": {k: {str(r): b for r, b in v.items()} for k, v in sorted(found.items())}, "hilang": hilang}


# ── Bukti-merah ──────────────────────────────────────────────────────────────────────────────────────────────────────
_GL = '''
ACC_HUTANG = "2-1100"
ACC_HUTANG_BIAYA = "2-1120"
def akun_hutang_dokumen(doc):
    return ACC_HUTANG_BIAYA if (doc or {}).get("ap_ledger") == "biaya" else ACC_HUTANG
def post_vendor_bill(bill):
    """Dr beban / Cr 2-1120 (biaya) atau 2-1100 (usaha)."""
    return [(akun_hutang_dokumen(bill), 0, bill["grand_total"])]
async def post_contra_bon_deduction(*, cb_id, amount):
    return [(await akun_hutang_rujukan("contra_bon", cb_id), amount, 0)]
async def post_ap_variance_writeoff(*, akun_hutang, amount):
    return [(akun_hutang, amount, 0)]
def _cash_out_contra(txn, um="", hut=""):
    ref_type = txn.get("ref_type") or ""
    if ref_type == "vendor_bill":
        contra = hut
    elif ref_type == "contra_bon":
        contra = hut
    elif ref_type == "landed_cost":
        contra = ACC_HUTANG
    return contra
async def _lawan_kas_keluar(txn, entity_id):
    return _cash_out_contra(txn, "", await akun_hutang_rujukan(txn["ref_type"], txn["ref_id"]))
'''
_REG = '''
from services import gl_service as gl
async def post_variance_decision(d):
    return await gl.post_ap_variance_writeoff(akun_hutang=await gl.akun_hutang_rujukan("vendor_bill", d["bill_id"]))
async def post_variance_decision_reversal(d):
    return await gl.akun_hutang_rujukan("vendor_bill", d["bill_id"])
'''
_PAKAI = '''
from services import gl_service as gl
def akun(bill):
    """Hutang biaya (2-1120) atau hutang usaha (2-1100) dari potret dokumen."""
    return gl.akun_hutang_dokumen(bill)
'''


def contoh_bersih() -> Dict[str, str]:
    files = {berkas: _PAKAI for berkas, _f, _c in CAKUPAN
             if berkas not in ("services/gl_service.py", "services/posting_registry.py")}
    files["services/gl_service.py"] = _GL
    files["services/posting_registry.py"] = _REG
    return files


def _mini(files: Dict[str, str], cakupan: Iterable[Tuple[str, str, str]] = CAKUPAN) -> Guard:
    with tempfile.TemporaryDirectory() as d:
        r = Path(d)
        for rel, src in files.items():
            p = r / "backend" / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(src, encoding="utf-8")
        return check(r, cakupan)


def self_test() -> int:
    fails = 0

    def case(name: str, g: Guard, expect_red: bool) -> None:
        nonlocal fails
        red = bool(g.violations)
        ok = red == expect_red
        fails += 0 if ok else 1
        print(f"  [{G if ok else R}{'PASS' if ok else 'FAIL'}{X}] {name} → {'MERAH' if red else 'hijau'}")
        if not ok:
            for v in g.violations:
                print(f"      · {v}")

    ok = contoh_bersih()

    def ganti(berkas: str, src: str) -> Dict[str, str]:
        return {**ok, berkas: src}

    case("jalur tagihan lewat pembantu; docstring menyebut 2-1100/2-1120; landed cost tetap ACC_HUTANG → hijau",
         _mini(ok), False)
    case("\"2-1100\" harfiah di bayar hutang (ap_payment_service) → MERAH",
         _mini(ganti("services/ap_payment_service.py", _PAKAI + "def lawan():\n    return '2-1100'\n")), True)
    case("`gl.ACC_HUTANG_BIAYA` langsung di kontrabon → MERAH",
         _mini(ganti("services/contra_bon_service.py", _PAKAI + "K = gl.ACC_HUTANG_BIAYA\n")), True)
    case("kunci `hutang.biaya` lewat account_for di kontrabon → MERAH",
         _mini(ganti("services/contra_bon_service.py",
                     _PAKAI + "async def a(e):\n    return await gl.account_for('hutang.biaya', e)\n")), True)
    case("`ACC_HUTANG` di cabang vendor_bill `_cash_out_contra` → MERAH",
         _mini(ganti("services/gl_service.py", _GL.replace('if ref_type == "vendor_bill":\n        contra = hut',
                                                          'if ref_type == "vendor_bill":\n        contra = ACC_HUTANG'))),
         True)
    case("impor `from services.gl_service import ACC_HUTANG as H` di selisih bayar → MERAH",
         _mini(ganti("services/payment_variance_service.py",
                     _PAKAI + "from services.gl_service import ACC_HUTANG as H\n")), True)
    case("pembalik hapus sisa memakai `gl.ACC_HUTANG` → MERAH",
         _mini(ganti("services/posting_registry.py",
                     _REG + "async def post_variance_decision_reversal(d):\n    return gl.ACC_HUTANG\n")), True)
    case("berkas cakupan hilang (bayar hutang diganti nama) → MERAH",
         _mini({k: v for k, v in ok.items() if k != "services/ap_payment_service.py"}), True)
    case("cabang `contra_bon` hilang dari `_cash_out_contra` → MERAH",
         _mini(ganti("services/gl_service.py", _GL.replace('ref_type == "contra_bon"', 'ref_type == "kontrabon"'))),
         True)
    real = check()
    hijau = not real.violations
    fails += 0 if hijau else 1
    print(f"  [{G if hijau else R}{'PASS' if hijau else 'FAIL'}{X}] kode nyata saat ini HIJAU "
          f"({len(real.violations)} pelanggaran)")
    for v in real.violations[:20]:
        print(f"    ✗ {v[:180]}")
    print(f"{G if not fails else R}  SELF-TEST {'HIJAU' if not fails else 'MERAH'} ({fails} gagal).{X}")
    return 1 if fails else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    if "--lapor" in sys.argv:
        print(json.dumps(lapor(), ensure_ascii=False, indent=1))
        return 0
    return check().finish()


if __name__ == "__main__":
    sys.exit(main())
