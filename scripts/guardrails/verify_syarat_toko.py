#!/usr/bin/env python3
"""INV-SYARAT-TOKO-01 (PP-10) — termin dan PPN pesanan diambil dari tokonya di semua pintu.

KENAPA. Cara bayar di kartu toko dulu tidak dibaca mesin mana pun, Pesanan Khusus dan Jual BS memakai termin bawaan PT tanpa menyebutnya, dan
"tanpa PPN" hanya ada di checkout.

APA YANG DIPERIKSA (statik, `ast` dan teks):
  [1] termin bawaan PT (`default_payment_term_code`) hanya dibaca `cara_bayar_toko` dan `PEMBACA_PT` (layar kesiapan dan master);
  [2] `create_order` memutus termin dan pajaknya lewat `cara_bayar_toko`, dan Pesanan Khusus menyimpan `special_order_bayar.potret`;
  [3] tiap `SalesOrderCreate(...)` buatan server menyebut terminnya;
  [4] tiap layar yang membuat pesanan memakai `useSyaratPesanan`.

Pakai:  python3 scripts/guardrails/verify_syarat_toko.py [--self-test]
"""
from __future__ import annotations

import ast
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from _common import BACKEND, Guard, G, R, X  # noqa: E402

LAYAR = Path(BACKEND).parent / "frontend" / "src"
PEMBACA_PT = {"services/cara_bayar_toko.py", "services/config_service.py", "services/entity_readiness_service.py", "services/entity_master_service.py"}
WAJIB: Dict[Tuple[str, str], Set[str]] = {
    ("routers/sales_orders.py", "create_order"): {"bawaan", "pajak_pesanan"},
    ("routers/special_orders.py", "create_special_order"): {"potret"},
    ("routers/special_orders.py", "lock_price"): {"periksa_kunci"},
    ("routers/special_orders.py", "convert_special_order_to_so"): {"warisan"},
    ("services/special_order_bayar.py", "_termin"): {"bawaan", "periksa_uang_muka"},
    ("services/customer_write_service.py", "periksa_pajak"): {"periksa_tanda_ppn"},
}
#: Pembuat pesanan di layar: teks pemanggilannya → berkas yang ikut diperiksa.
PEMBUAT = re.compile(r"axios\.post\(`\$\{API\}/special-orders`|=> buatPesananBs\(|kirim\(\(\) => onSubmitOrder\(")


def _nama(c: ast.Call) -> str:
    f = c.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def periksa(py: Dict[str, str], js: Dict[str, str]) -> Tuple[List[str], int]:
    out: List[str] = []
    n, per = 0, {}
    for berkas, isi in sorted(py.items()):
        if not any(k in isi for k in ("default_payment_term_code", "SalesOrderCreate(")) and berkas not in {b for b, _ in WAJIB}:
            continue
        for atas in ast.iter_child_nodes(ast.parse(isi)):
            fn = getattr(atas, "name", "<modul>")
            for c in (x for x in ast.walk(atas) if isinstance(x, ast.Call)):
                n += 1
                nama = _nama(c)
                per.setdefault((berkas, fn), set()).add(nama)
                if nama == "default_payment_term_code" and berkas not in PEMBACA_PT:
                    out.append(f"[1] {berkas}:{c.lineno} `{fn}` — termin bawaan PT dipakai langsung; lewat `cara_bayar_toko.bawaan`")
                if nama == "SalesOrderCreate" and not any(k.arg == "payment_term_code" for k in c.keywords):
                    out.append(f"[3] {berkas}:{c.lineno} `{fn}` — pesanan dibuat tanpa menyebut terminnya")
    for tempat, wajib in WAJIB.items():
        kurang = wajib - per.get(tempat, set())
        if kurang:
            out.append(f"[2] {tempat[0]} `{tempat[1]}` tidak memanggil {', '.join(sorted(kurang))}")
    ada = 0
    for berkas, isi in sorted(js.items()):
        if PEMBUAT.search(isi):
            n, ada = n + 1, ada + 1
            if "useSyaratPesanan(" not in isi:
                out.append(f"[4] {berkas} — layar pembuat pesanan tidak membaca termin dan PPN tokonya (`useSyaratPesanan`)")
    if js and ada < 3:
        out.append("[4] layar pembuat pesanan yang dikenali kurang dari tiga — sesuaikan `PEMBUAT`")
    return out, n


def _sumber() -> Tuple[Dict[str, str], Dict[str, str]]:
    akar = Path(BACKEND)
    py = {str(p.relative_to(akar)): p.read_text(encoding="utf-8") for d in ("services", "routers") for p in sorted((akar / d).rglob("*.py"))}
    js = {str(p.relative_to(LAYAR)): p.read_text(encoding="utf-8") for p in sorted(LAYAR.rglob("*.js*")) if "__tests__" not in p.parts} if LAYAR.exists() else {}
    return py, js


UJI: List[Tuple[str, str, Optional[str], str]] = [
    ("[1]", "routers/crm.py", None, "async def x(e):\n    return await default_payment_term_code(e)\n"),
    ("[2]", "routers/sales_orders.py", "await _cbt.bawaan(", "await _lain("),
    ("[2]", "routers/special_orders.py", "await bayar.periksa_kunci(", "await _lain("),
    ("[3]", "routers/special_orders.py", "        payment_term_code=so.get(\"payment_term_code\") or \"\",", "        "),
]


def self_test() -> int:
    py, js = _sumber()
    dasar, _ = periksa(py, js)
    gagal = [f"kode asli harus hijau: {dasar[:5]}"] if dasar else []
    for tanda, berkas, lama, baru in UJI:
        isi = py[berkas]
        if lama is not None and lama not in isi:
            gagal.append(f"{tanda} {berkas}: teks uji tidak ada lagi: {lama[:60]!r}")
            continue
        jadi = isi + "\n\n" + baru if lama is None else isi.replace(lama, baru)
        if not any(t.startswith(tanda) for t in periksa({**py, berkas: jadi}, js)[0]):
            gagal.append(f"{tanda} {berkas}: pelanggaran buatan lolos")
    if not any(t.startswith("[4]") for t in periksa(py, {**js, "x.jsx": "axios.post(`${API}/special-orders`, d)"})[0]):
        gagal.append("[4] layar: pelanggaran buatan lolos")
    for g in gagal:
        print(f"{R}❌ {g}{X}")
    if not gagal:
        print(f"{G}✅ self-test: {len(UJI) + 1} pelanggaran buatan ditangkap{X}")
    return 1 if gagal else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    g = Guard("INV-SYARAT-TOKO-01", "Termin dan PPN pesanan diambil dari tokonya di semua pintu")
    temuan, n = periksa(*_sumber())
    g.bump(n)
    for t in temuan:
        g.add(t)
    return g.finish()


if __name__ == "__main__":
    sys.exit(main())
