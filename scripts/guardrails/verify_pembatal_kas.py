#!/usr/bin/env python3
"""INV-CASH-04 — uang yang tercatat selalu bisa dibatalkan dari dokumennya (PP-41).

KELAS CACAT YANG DICEGAH: sebuah dokumen mencatat kas, Transaksi Kas menolak membatalkannya ("batalkan lewat dokumen asalnya"), dan dokumen asalnya
tidak punya tombol batal. Salah rekening lalu ditambal jurnal tangan.

APA YANG DIPERIKSA (statik):
  1. Tiap `ref_type` yang dikirim ke pembuat kas (`create_cash`, `twin_cash`, `record_return_cash`, `_cash_doc`, `_cash_txn`) atau ditulis di dokumen
     `cash_transactions` terdaftar di `services/pembatalan.py::KAS`. Yang belum punya pembatal ada di `BELUM`, dan daftarnya hanya boleh berkurang.
  2. Pintu yang disebut benar ada: `Jenis` di `pembatalan_dokumen` / `pembatalan_antar_pt`, atau `berkas:fungsi`.
  3. Tiap `Jenis` punya tombolnya di layar (`<BatalkanUang jenis="…">`) dan tempatnya tertulis di `LETAK`.
  4. Izin di layar (`utils/pembatalanUang.js`) sama dengan izin di server.

    python scripts/guardrails/verify_pembatal_kas.py
    python scripts/guardrails/verify_pembatal_kas.py --self-test
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, ROOT, G, R, X  # noqa: E402

PEMBUAT = {"create_cash", "twin_cash", "record_return_cash", "_cash_doc", "_cash_txn"}
#: Hanya boleh berkurang.
BELUM_BOLEH = {"finance_case", "fixed_asset_disposal", "fixed_asset_disposal_receipt"}
#: `ref_type` yang datang dari pemanggil (parameter), jadi dibaca di pemanggilnya.
LAYAR = ROOT / "frontend" / "src"


def _konstanta(pohon: ast.Module) -> Dict[str, str]:
    return {t.id: n.value.value for n in pohon.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)
            for t in n.targets if isinstance(t, ast.Name)}


def _teks(n: ast.AST, kon: Dict[str, str]) -> Set[str]:
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        return {n.value} if n.value else set()
    if isinstance(n, ast.Name):
        return {kon[n.id]} if n.id in kon else set()
    if isinstance(n, ast.IfExp):
        return _teks(n.body, kon) | _teks(n.orelse, kon)
    return set()


def jenis_kas(sumber: str) -> Dict[str, int]:
    """`ref_type` → baris pertamanya di berkas ini."""
    pohon = ast.parse(sumber)
    kon, out = _konstanta(pohon), {}
    for n in ast.walk(pohon):
        if not isinstance(n, ast.Call):
            continue
        nama = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
        isi: List[ast.AST] = []
        if nama in PEMBUAT:
            isi = [k.value for k in n.keywords if k.arg == "ref_type"]
        elif nama == "insert_one" and isinstance(n.func, ast.Attribute) and "cash_transactions" in ast.unparse(n.func.value):
            isi = [v for a in n.args for d in ast.walk(a) if isinstance(d, ast.Dict) for k, v in zip(d.keys, d.values) if isinstance(k, ast.Constant) and k.value == "ref_type"]
        for v in isi:
            for t in _teks(v, kon):
                out.setdefault(t, n.lineno)
    return out


def _kamus(sumber: str, nama: str) -> Dict[str, Any]:
    for n in ast.parse(sumber).body:
        t = n.target if isinstance(n, ast.AnnAssign) else n.targets[0] if isinstance(n, ast.Assign) else None
        if isinstance(t, ast.Name) and t.id == nama:
            return ast.literal_eval(n.value)
    raise SystemExit(f"{nama} tidak ditemukan di services/pembatalan.py")


def _jenis(sumber: str, nama: str) -> Set[str]:
    for n in ast.parse(sumber).body:
        t = n.target if isinstance(n, ast.AnnAssign) else None
        if isinstance(t, ast.Name) and t.id == nama and isinstance(n.value, ast.Dict):
            return {k.value for k in n.value.keys if isinstance(k, ast.Constant)}
    return set()


def _izin_layar(js: str) -> Dict[str, List[List[str]]]:
    blok = js.split("export const IZIN = {", 1)[1].split("\n};", 1)[0]
    return {m.group(1): re.findall(r'\["([^"]+)", "([^"]+)"\]', m.group(2)) for m in re.finditer(r"^\s*(\w+): \[(.+)\],?$", blok, re.M)}


def _izin_server(sumber: str) -> Dict[str, List[tuple]]:
    """Izin tiap `Jenis` dari argumen keempatnya: `_izin(m, a)`, `_interco(a)`, `_pinjaman(a)`, `lambda _d: (("m", "a"),)`."""
    out: Dict[str, List[tuple]] = {}
    for n in ast.walk(ast.parse(sumber)):
        if not (isinstance(n, ast.Dict) and n.keys and all(isinstance(v, ast.Call) and getattr(v.func, "id", "") == "Jenis" for k, v in zip(n.keys, n.values) if k is not None)):
            continue
        for k, v in zip(n.keys, n.values):
            if k is None:
                continue
            a = v.args[3]
            if isinstance(a, ast.Call):
                arg = [x.value for x in a.args]
                out[k.value] = {"_izin": lambda x: [tuple(x)], "_interco": lambda x: [("interco", x[0])], "_pinjaman": lambda x: [("interco_finance", "view"), ("interco", x[0])]}[a.func.id](arg)
            elif isinstance(a, ast.Lambda):
                out[k.value] = [tuple(x) for x in ast.literal_eval(a.body)]
            else:   # `_izin_uang_muka`: bergantung jenis hutangnya; bawaannya uang muka pemasok
                out[k.value] = [("supplier_prepayment", "pay")]
    return out


def periksa(kas: Dict[str, str], terdaftar: Dict[str, str], belum: Set[str], jenis: Set[str], letak: Set[str], tombol: Set[str], ada_fungsi) -> List[str]:
    """`kas` = ref_type → tempat lahirnya. Murni, dipakai self-test."""
    out = [f"{di}: kas berjenis `{t}` belum punya pembatal. Buat `Jenis`-nya di services/pembatalan_dokumen.py (atau tunjuk pintu yang ada), daftarkan di `KAS`, dan pasang tombolnya."
           for t, di in sorted(kas.items()) if t not in terdaftar and t not in belum]
    out += [f"`BELUM` bertambah: {t}. Daftar ini hanya boleh berkurang." for t in sorted(belum - BELUM_BOLEH)]
    out += [f"`{t}` sudah punya pembatal tetapi masih di `BELUM`." for t in sorted(belum & set(terdaftar))]
    for t, pintu in sorted(terdaftar.items()):
        if ":" in pintu:
            if not ada_fungsi(*pintu.split(":")):
                out.append(f"`KAS[{t}]` menunjuk {pintu} yang tidak ada.")
        elif pintu not in jenis:
            out.append(f"`KAS[{t}]` menunjuk Jenis `{pintu}` yang tidak ada.")
    out += [f"`{t}` tidak punya kalimat tempat tombolnya di `LETAK`." for t in sorted(set(terdaftar) - letak - {"manual"})]
    out += [f"Jenis `{j}` tidak punya tombol di layar mana pun (`<BatalkanUang jenis=\"{j}\"`)." for j in sorted(jenis - tombol)]
    return out


def nyata() -> List[str]:
    kas: Dict[str, str] = {}
    for p in sorted([*(BACKEND / "services").rglob("*.py"), *(BACKEND / "routers").rglob("*.py")]):
        s = p.read_text(encoding="utf-8")
        if "ref_type" in s:
            for t, b in jenis_kas(s).items():
                kas.setdefault(t, f"{p.relative_to(BACKEND)}:{b}")
    pem = (BACKEND / "services/pembatalan.py").read_text(encoding="utf-8")
    dok, antar = [(BACKEND / f"services/{f}.py").read_text(encoding="utf-8") for f in ("pembatalan_dokumen", "pembatalan_antar_pt")]
    jenis = _jenis(dok, "JENIS") | _jenis(antar, "JENIS_ANTAR_PT")
    tombol = {m for p in LAYAR.rglob("*.jsx") if "__tests__" not in str(p) for m in re.findall(r'<BatalkanUang[^>]*?jenis="(\w+)"', p.read_text(encoding="utf-8"))}

    def ada(berkas: str, fungsi: str) -> bool:
        p = BACKEND / berkas
        return p.exists() and bool(re.search(rf"^async def {fungsi}\(", p.read_text(encoding="utf-8"), re.M))
    out = periksa(kas, _kamus(pem, "KAS"), set(_kamus(pem, "BELUM")), jenis, set(_kamus(pem, "LETAK")), tombol, ada)
    server, layar = {**_izin_server(dok), **_izin_server(antar)}, _izin_layar((LAYAR / "utils/pembatalanUang.js").read_text(encoding="utf-8"))
    out += [f"Izin `{j}` berbeda: server {server.get(j)}, layar {layar.get(j)}." for j in sorted(jenis | set(layar)) if [tuple(x) for x in server.get(j, [])] != [tuple(x) for x in layar.get(j, [])]]
    if len(kas) < 20 or not server:
        out.append(f"Pembacaannya rusak: hanya {len(kas)} jenis kas dan {len(server)} izin terbaca.")
    return out


def self_test() -> int:
    ada = lambda b, f: (b, f) == ("services/a.py", "batal")   # noqa: E731
    baik = dict(terdaftar={"denda": "bayar_denda", "lama": "services/a.py:batal"}, belum=set(), jenis={"bayar_denda"}, letak={"denda", "lama"}, tombol={"bayar_denda"}, ada_fungsi=ada)
    kasus = [
        ("lengkap", {"denda": "x:1", "lama": "x:2"}, {}, 0), ("jenis kas baru tanpa pembatal", {"baru": "x:1"}, {}, 1), ("yang belum bertambah", {}, {"belum": {"baru"}}, 1),
        ("yang belum tetapi sudah ada", {}, {"terdaftar": {**baik["terdaftar"], "finance_case": "bayar_denda"}, "letak": {"denda", "lama", "finance_case"}, "belum": {"finance_case"}}, 1),
        ("pintunya hilang", {}, {"ada_fungsi": lambda b, f: False}, 1), ("jenisnya hilang", {}, {"jenis": set()}, 1), ("tanpa tempat tombol", {}, {"letak": {"lama"}}, 1), ("tanpa tombol", {}, {"tombol": set()}, 1)]
    salah = [n for n, k, ubah, harap in kasus if len(periksa(k, **{**baik, **ubah})) != harap]
    baca = [("await cl.create_cash(entity_id=e, ref_type='denda', ref_id=i)", {"denda"}), ("REF = 'kampanye'\nx = create_cash(ref_type=REF)", {"kampanye"}),
            ("money.twin_cash(ref_type='a' if x else 'b')", {"a", "b"}), ("db.cash_transactions.insert_one({'ref_type': 'c'})", {"c"}), ("db.penalties.insert_one({'ref_type': 'c'})", set()), ("create_cash(ref_type=tipe)", set())]
    salah += [s for s, harap in baca if set(jenis_kas(s)) != harap]
    n = len(kasus) + len(baca)
    print(f"{R}SELF-TEST GAGAL{X}: {salah}" if salah else f"{G}SELF-TEST LULUS{X} ({n} kasus)")
    return int(bool(salah))


def main(argv: Optional[List[str]] = None) -> int:
    if "--self-test" in (argv or sys.argv[1:]):
        return self_test()
    out = nyata()
    for x in out:
        print(f"{R}✗{X} {x}")
    print(f"{R}INV-CASH-04 MERAH{X} ({len(out)})" if out else f"{G}INV-CASH-04 LULUS{X}: tiap jenis kas punya pembatal di dokumennya.")
    return int(bool(out))


if __name__ == "__main__":
    raise SystemExit(main())
