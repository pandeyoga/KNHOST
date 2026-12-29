#!/usr/bin/env python3
"""INV-UANG-KELUAR-01 (PP-14) — kode yang mengeluarkan kas bertanya dulu ke aturan orang kedua.

KENAPA. Batas dan orang kedua dulu dipasang di tombolnya. Tombol yang lupa dipasangi (biaya kampanye, beli aset, setor pajak, uang antar-PT,
bayar tagihan langsung) mengeluarkan uang berapa pun oleh satu orang. Sekarang semua tempat yang melahirkan kas keluar terdaftar di
`backend/services/uang_keluar.py:PINTU` beserta aksi kontrolnya dan fungsi yang bertanya.

YANG MERAH (statik, `ast`, atas `backend/services` dan `backend/routers`):
  [1] `create_cash`, `record_return_cash` (arah selain "in"), atau `twin_cash` dipanggil fungsi yang tidak terdaftar di `PINTU`;
  [2] baris `PINTU` yang fungsinya tidak lagi mengeluarkan kas (berpindah nama = daftar ini ikut diperbarui);
  [3] fungsi yang disebut bertanya tidak ada, atau tidak lagi memanggil pembantunya untuk aksi itu;
  [4] fungsi yang bertanya tidak dipanggil siapa pun.

Pakai: python scripts/guardrails/verify_uang_keluar.py [--self-test]"""
from __future__ import annotations

import ast
import os
import sys
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterator, List, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from _common import G, Guard, R, ROOT, X  # noqa: E402

INV, SUMBER = "INV-UANG-KELUAR-01", "services/uang_keluar.py"
PEMBUAT = {"create_cash", "twin_cash", "record_return_cash"}
#: Pembantu yang menilai orang kedua; yang di `BERAKSI` membawa aksinya sendiri.
PENANYA = {"periksa", "dinilai", "tolak_bila_pelaku_sama", "butuh_orang_kedua", "potret_keputusan"}
BERAKSI = {"periksa_langsung": "uang_keluar_langsung", "periksa_antar_pt": "uang_antar_pt", "periksa_uang_retur": "retur_penjualan"}
#: Yang meneruskan, bukan mengeluarkan: kas kembarnya sendiri, dan kas uang retur (pemanggilnya yang terdaftar).
PENERUS = {"services/interco_money_service.py:twin_cash", "services/cash_ledger.py:record_return_cash"}


def _nama(c: ast.Call) -> str:
    return c.func.attr if isinstance(c.func, ast.Attribute) else getattr(c.func, "id", "")


def _fungsi(pohon: ast.AST) -> Iterator[ast.AST]:
    return (n for n in ast.walk(pohon) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))


def _masuk(c: ast.Call) -> bool:
    arah = next((k.value for k in c.keywords if k.arg == "direction"), None)
    return isinstance(arah, ast.Constant) and arah.value == "in"


def _pintu(akar: Path) -> Dict[str, Tuple[str, str]]:
    for n in ast.parse((akar / "backend" / SUMBER).read_text(encoding="utf-8")).body:
        if isinstance(n, ast.AnnAssign) and getattr(n.target, "id", "") == "PINTU":
            return ast.literal_eval(n.value)
    return {}


def _tetapan(pohon: ast.AST) -> Dict[str, str]:
    """Nama tetapan modul yang berisi nama aksi (`AKSI = "catat_mutasi"`)."""
    return {t.id: n.value.value for n in getattr(pohon, "body", []) if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
            and isinstance(n.value.value, str) for t in n.targets if isinstance(t, ast.Name)}


def _bertanya(fn: ast.AST, aksi: str, tetapan: Dict[str, str]) -> bool:
    for c in (x for x in ast.walk(fn) if isinstance(x, ast.Call)):
        if BERAKSI.get(_nama(c)) == aksi:
            return True
        if _nama(c) in PENANYA and any((isinstance(a, ast.Constant) and a.value == aksi) or (isinstance(a, ast.Name) and tetapan.get(a.id) == aksi) for a in c.args[:1]):
            return True
        if aksi == "pengurang_piutang" and _nama(c) == "periksa" and any(k.arg == "sumber" for k in c.keywords):   # `ar_reduction_guard.periksa`
            return True
    return False


@lru_cache(maxsize=None)
def _baca(rel: str, teks: str):
    """Satu berkas: (pengeluar kas [(kunci, baris)], {kunci: (fungsi, tetapan)}, {(nama yang dipakai, di mana)})."""
    pohon = ast.parse(teks)
    tetapan, keluar, fungsi, dipanggil = _tetapan(pohon), [], {}, set()
    for fn in _fungsi(pohon):
        kunci = f"{rel}:{fn.name}"
        fungsi[kunci] = (fn, tetapan)
        for x in ast.walk(fn):
            if isinstance(x, ast.Name):
                dipanggil.add((x.id, kunci))
            elif isinstance(x, ast.Call):
                dipanggil.add((_nama(x), kunci))
                if _nama(x) in PEMBUAT and not _masuk(x) and kunci not in PENERUS:
                    keluar.append((kunci, x.lineno))
    return keluar, fungsi, dipanggil


def periksa(akar: Path = ROOT) -> Guard:
    g = Guard(INV, "kas keluar bertanya ke aturan orang kedua")
    pintu, keluar, fungsi, dipanggil = _pintu(akar), set(), {}, set()
    if not pintu:
        g.add(f"{SUMBER}: daftar PINTU tidak terbaca")
        return g
    for d in ("services", "routers"):
        for p in sorted((akar / "backend" / d).glob("*.py")):
            k, f, n = _baca(f"{d}/{p.name}", p.read_text(encoding="utf-8"))
            fungsi.update(f)
            dipanggil |= n
            for kunci, baris in k:
                g.bump()
                keluar.add(kunci)
                if kunci not in pintu:
                    g.add(f"[1] {kunci} (baris {baris}) mengeluarkan kas tanpa terdaftar di {SUMBER}:PINTU")
    for kunci, (aksi, penanya) in pintu.items():
        g.bump()
        if kunci not in keluar:
            g.add(f"[2] {kunci} tidak lagi mengeluarkan kas; perbarui PINTU")
        fn, tetapan = fungsi.get(penanya, (None, {}))
        if fn is None or not _bertanya(fn, aksi, tetapan):
            g.add(f"[3] {penanya} tidak bertanya ke aturan `{aksi}` sebelum {kunci} mengeluarkan kas")
        elif not fn.decorator_list and not any(nama == fn.name and dari != penanya for nama, dari in dipanggil):
            g.add(f"[4] {penanya} tidak dipanggil siapa pun")
    return g


def uji_diri() -> int:
    rusak: List[Tuple[str, str, str, str]] = [
        ("[1]", "services/hadiah.py", "", "async def beri(x):\n    await cash_ledger.create_cash(entity_id=x, direction='out', amount=1)\n"),
        ("[1]", "services/hadiah.py", "", "async def beri(x, arah):\n    await cash_ledger.create_cash(entity_id=x, direction=arah, amount=1)\n"),
        ("[1]", "services/hadiah.py", "", "async def pindah(x):\n    await money.twin_cash(out_entity=x, in_entity='b', amount=1)\n"),
        ("[1]", "services/hadiah.py", "", "async def kembali(x):\n    await cash_ledger.record_return_cash(entity_id=x, direction='out', amount=1)\n"),
        ("[3]", "services/return_service.py", "uang_keluar.periksa_uang_retur(", "tidak_diperiksa("),
        ("[4]", "services/return_roll_settlement_service.py", "await _tanya_uang_keluar(", "await _dilewati("),
        ("[2]", "services/marketing_cost_service.py", "async def record_cost(", "async def catat_biaya("),
        ("[3]", "services/marketing_cost_service.py", "uang_keluar.periksa_langsung(", "tidak_diperiksa("),
        ("[3]", "services/ap_payment_service.py", 'uk.periksa("bayar_hutang"', 'uk.periksa("lain"'),
        ("[4]", "services/ap_payment_service.py", "await _orang_kedua(", "await _dilewati("),
    ]
    benar = "async def terima(x):\n    await cash_ledger.create_cash(entity_id=x, direction='in', amount=1)\n"
    gagal = [f"pohon asli merah: {v}" for v in periksa().violations]
    with tempfile.TemporaryDirectory() as t:
        akar = Path(t)
        for d in ("services", "routers"):
            (akar / "backend" / d).mkdir(parents=True)
            for p in (ROOT / "backend" / d).glob("*.py"):
                (akar / "backend" / d / p.name).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
        for no, berkas, cari, ganti in [*rusak, ("", "services/hadiah.py", "", benar)]:
            p = akar / "backend" / berkas
            asli = p.read_text(encoding="utf-8") if p.exists() else ""
            if cari and cari not in asli:
                gagal.append(f"contoh {no} {berkas}: '{cari}' tidak ada lagi")
                continue
            p.write_text(asli.replace(cari, ganti) if cari else ganti, encoding="utf-8")
            hasil = periksa(akar).violations
            p.write_text(asli, encoding="utf-8")
            if no and not any(v.startswith(no) for v in hasil):
                gagal.append(f"{no} {berkas}: pelanggaran tidak terlihat")
            if not no and hasil:
                gagal.append(f"kode yang benar dituduh: {hasil}")
    for x in gagal:
        print(f"{R}✗{X} {x}")
    print(f"{R if gagal else G}[UJI DIRI {'GAGAL' if gagal else 'LULUS'}]{X} {len(rusak)} pelanggaran buatan, 1 contoh benar")
    return 1 if gagal else 0


if __name__ == "__main__":
    sys.exit(uji_diri() if "--self-test" in sys.argv else periksa().finish())
