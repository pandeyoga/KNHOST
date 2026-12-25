#!/usr/bin/env python3
"""INV-HARI-WIB-01 (G2-D) — "hari ini" di kode aplikasi selalu hari WIB (`services/book_date.py`), bukan hari UTC atau jam mesin.

Antara pukul 00.00 dan 07.00 WIB tanggal UTC masih kemarin. Kode yang memotong `now_iso()[:10]`, memakai
`datetime.now(timezone.utc).date()`, atau `date.today()` (zona mesin) salah satu hari pada jam itu: jatuh tempo belum
lewat, umur hutang kurang satu, dokumen bertanggal kemarin. Sembilan tempat seperti itu ditemukan 24 Des 2026.

MERAH bila di `backend/**` (di luar uji, seed, dan skrip):
  · stempel "sekarang" UTC dipotong menjadi tanggal: `now_iso()[:10]`, `str(now)[:10]`, `now_iso().split("T")[0]`,
    `(isian or now_iso())[:10]`;
  · tanggal diambil dari waktu UTC: `.date()`, `.weekday()`, `.year`, `.strftime(...)` tanpa jam, f-string `{now:%Y%m%d}`,
    `.replace(day=1)` / `.replace(hour=0)`;
  · tanggal tanpa jam (`due_date`, `valid_until`, …) dibandingkan atau dikurangkan dengan jam UTC;
  · `date.today()`, `datetime.today()`, `datetime.now()` tanpa zona.
"Sekarang" dikenali langsung, lewat nama yang diisi dengannya, atau lewat pembantu (`_now()`) yang isinya dibaca.
Yang benar: `book_date.tanggal_buku()` (teks), `hari_ini()` (date), `awal_hari()` / `akhir_hari()` (stempel waktu).
Cap waktu nama berkas (ada `%H`) bukan batas hari dan tidak dihitung.

    python scripts/guardrails/verify_hari_wib.py [--self-test]
"""
from __future__ import annotations

import ast
import os
import re
import sys
from typing import Callable, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from _common import BACKEND, Guard, G, R, B, X  # noqa: E402

LUAR = {"tests", "tests_mem", "scripts", "seeds", "tools", "__pycache__"}
AWALAN_UJI = ("test_", "backend_test", "seed")
#: Satu-satunya tempat jam mesin diubah menjadi hari WIB.
SUMBER = {"services/book_date.py"}
GALAT_TULIS = "tidak bisa dibaca Python (galat penulisan kode)"


#: Pembantu yang jawabannya "sekarang" bila asal impornya tidak terbaca. Pembantu di berkas repo dibaca isinya.
DIKENAL = {"now_iso": "teks", "_now_iso": "teks", "utc_now_iso": "teks", "_now": "waktu", "utcnow": "waktu", "utc_now": "waktu", "now_utc": "waktu"}
#: Kunci dokumen yang isinya tanggal tanpa jam (bukan stempel `…_at`).
TANGGAL = re.compile(r"^(date|tanggal|tgl|eta|as_of|due|jatuh_tempo|.*(_date|_due|_eta|_tempo)|tgl_.*|valid_(from|to|until)|effective_(from|to)|"
                     r"berlaku_(dari|sampai|mulai)|needed_by|start_date|end_date)$")
#: Sudah lewat pengubah hari WIB.
SAH = {"awal_hari", "akhir_hari", "tanggal_buku", "hari_ini", "umur_hari",
       "compute_deadline"}   # `return_policy_service`: akhir hari WIB
#: Kunci bernama tanggal yang di berkas ini ISINYA stempel lengkap (berjam): membandingkannya dengan jam UTC memang benar.
STEMPEL = {
    ("services/credit_override_service.py", "valid_until"),     # izin kredit: jam keputusan + sekian hari
    ("services/credit_gate.py", "valid_until"),                 # izin kredit yang sama
    ("services/ekatalog_service.py", "berlaku_sampai"),         # 23.59.59 WIB hari terakhir, disimpan UTC (`batas_berlaku`)
}
FUNGSI = (ast.FunctionDef, ast.AsyncFunctionDef)


def _panggilan(x: ast.AST) -> str:
    """"datetime.now", "date.today", "now_iso" … dari sebuah pemanggilan (kosong bila bukan)."""
    if not isinstance(x, ast.Call):
        return ""
    f = x.func
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        dasar = f.value.attr if isinstance(f.value, ast.Attribute) else getattr(f.value, "id", "")
        return f"{dasar}.{f.attr}"
    return ""


def _utc(simpul) -> bool:
    return any(isinstance(a, ast.Attribute) and a.attr in ("utc", "UTC") for a in simpul)


def jenis(x: ast.AST, nama: Dict[str, str], bantu: Dict[str, str]) -> str:
    """"waktu" (datetime sekarang UTC), "teks" (stempel ISO sekarang UTC), atau "" bila bukan keduanya."""
    if isinstance(x, ast.Name):
        return nama.get(x.id, "")
    if isinstance(x, ast.Await):
        return jenis(x.value, nama, bantu)
    if isinstance(x, ast.BinOp):   # sekarang ± selisih hari; sekarang − waktu lain = lama waktu, bukan tanggal
        kiri = jenis(x.left, nama, bantu)
        return kiri if kiri == "waktu" and not jenis(x.right, nama, bantu) else ""
    if isinstance(x, ast.BoolOp):   # `isian or now_iso()`
        return next(filter(None, (jenis(v, nama, bantu) for v in x.values)), "")
    if isinstance(x, ast.IfExp):
        return jenis(x.body, nama, bantu) or jenis(x.orelse, nama, bantu)
    p = _panggilan(x)
    if not p:
        return ""
    if p.endswith("datetime.utcnow"):
        return "waktu"
    if p.endswith("datetime.now"):
        return "waktu" if _utc([*x.args, *(k.value for k in x.keywords)]) else ""
    if p == "str" and x.args:
        return "teks" if jenis(x.args[0], nama, bantu) else ""
    if isinstance(x.func, ast.Attribute):
        dasar = jenis(x.func.value, nama, bantu)
        if dasar == "waktu":
            if x.func.attr == "isoformat":
                return "teks"
            if x.func.attr == "replace" or (x.func.attr == "astimezone" and _utc(x.args)):
                return "waktu"
            return ""
        if dasar == "teks" and x.func.attr == "replace":
            return "teks"
    return bantu.get(p, bantu.get(p.split(".")[-1], "") if p.split(".")[-1].lstrip("_").startswith("now_iso") else "")


def pembantu(pohon: ast.AST, baca: Callable[[str], Optional[str]], dalam: int = 0) -> Dict[str, str]:
    """{nama fungsi yang tersedia di berkas ini: jenis jawabannya}: ditulis di sini, atau diimpor (isinya dibaca)."""
    hasil = dict(DIKENAL)
    for x in ast.walk(pohon):
        if isinstance(x, ast.ImportFrom) and x.module and not x.level and dalam < 2:
            for a in x.names:
                isi = baca(x.module)
                if isi is not None and (a.name in DIKENAL or "now" in a.name):
                    try:
                        hasil[a.asname or a.name] = pembantu(ast.parse(isi), baca, dalam + 1).get(a.name, "")
                    except SyntaxError:
                        pass   # berkas itu dilaporkan sendiri
    for x in ast.walk(pohon):
        if isinstance(x, FUNGSI):
            balik = [r.value for r in ast.walk(x) if isinstance(r, ast.Return) and r.value is not None]
            j = {jenis(v, {}, DIKENAL) for v in balik}
            hasil[x.name] = j.pop() if len(j) == 1 else ""
    return hasil


def _potong_hari(x: ast.Subscript) -> bool:
    s = x.slice
    return isinstance(s, ast.Slice) and isinstance(s.upper, ast.Constant) and isinstance(s.upper.value, int) and 0 < s.upper.value <= 10


def baca_modul(nama: str) -> Optional[str]:
    p = BACKEND.joinpath(*nama.split(".")).with_suffix(".py")
    return p.read_text(encoding="utf-8") if p.is_file() else None


def periksa(teks: str, baca: Callable[[str], Optional[str]] = lambda _: None) -> List[Tuple[int, str]]:
    """→ [(baris, sebab)] pada satu sumber. Berkas yang tidak bisa dibaca Python = satu pelanggaran."""
    try:
        pohon = ast.parse(teks)
    except SyntaxError as e:
        return [(e.lineno or 1, GALAT_TULIS)]
    hasil: List[Tuple[int, str]] = []
    bantu = pembantu(pohon, baca)

    def dalam(simpul: ast.AST):
        for a in ast.iter_child_nodes(simpul):
            yield a
            if not isinstance(a, FUNGSI):
                yield from dalam(a)

    def tanggal_polos(x: ast.AST, asal: Dict[str, List[ast.AST]], lompat: int = 0) -> str:
        """Kunci tanggal tanpa jam yang menjadi asal ekspresi ini (kosong bila tidak ada atau sudah diubah ke hari WIB)."""
        for a in ast.walk(x):
            if isinstance(a, ast.Call) and _panggilan(a).split(".")[-1] in SAH:
                return ""
        for a in ast.walk(x):
            kunci = a.value if isinstance(a, ast.Constant) and isinstance(a.value, str) else a.attr if isinstance(a, ast.Attribute) else ""
            if kunci and TANGGAL.match(kunci):
                return kunci
            if isinstance(a, ast.Name) and lompat < 3:
                k = next(filter(None, (tanggal_polos(v, asal, lompat + 1) for v in asal.get(a.id, []))), "")
                if k:
                    return k
        return ""

    def lingkup(simpul: ast.AST, awal: Dict[str, str]) -> None:
        anak, nama = list(dalam(simpul)), dict(awal)
        asal: Dict[str, List[ast.AST]] = {}
        if isinstance(simpul, FUNGSI):
            for p in (*simpul.args.posonlyargs, *simpul.args.args, *simpul.args.kwonlyargs):
                nama.pop(p.arg, None)
        isian = [(t.id, a.value) for a in anak if isinstance(a, ast.Assign) for t in a.targets if isinstance(t, ast.Name)]
        isian += [(a.target.id, a.value) for a in anak if isinstance(a, (ast.AnnAssign, ast.NamedExpr)) and isinstance(a.target, ast.Name) and a.value]
        for n, v in isian:
            asal.setdefault(n, []).append(v)
        for _ in range(2):   # nama yang diisi dari nama lain
            for n, v in isian:
                j = jenis(v, nama, bantu)
                if j:
                    nama[n] = j
        for n, v in isian:   # nama yang juga diisi nilai lain: tidak ditebak
            if not jenis(v, nama, bantu):
                nama.pop(n, None)

        # `(now - due).days`, langsung atau lewat nama: selisih yang dibaca sebagai jumlah hari (bukan detik).
        hari = [a.value for a in anak if isinstance(a, ast.Attribute) and a.attr == "days"]
        hari += [v for a in list(hari) if isinstance(a, ast.Name) for v in asal.get(a.id, [])]
        per_hari = {id(a) for a in hari}

        def j(x: ast.AST) -> str:
            return jenis(x, nama, bantu)
        for a in anak:
            if isinstance(a, FUNGSI):
                lingkup(a, nama)
            elif isinstance(a, ast.Subscript):
                if _potong_hari(a) and j(a.value) == "teks":
                    hasil.append((a.lineno, "waktu UTC dipotong menjadi tanggal"))
                elif isinstance(a.value, ast.Call) and isinstance(a.value.func, ast.Attribute) and a.value.func.attr in ("split", "partition") \
                        and j(a.value.func.value) == "teks":
                    hasil.append((a.lineno, "waktu UTC dipotong menjadi tanggal"))
            elif isinstance(a, ast.FormattedValue):
                pola = "".join(str(v.value) for v in getattr(a.format_spec, "values", []) if isinstance(v, ast.Constant))
                if j(a.value) == "waktu" and re.search(r"%[YymdjbBaAxD]", pola) and "%H" not in pola:
                    hasil.append((a.lineno, "tanggal ditulis dari waktu UTC (f-string)"))
            elif isinstance(a, ast.Call):
                p = _panggilan(a)
                if p in ("date.today", "datetime.today") or (p.endswith("datetime.now") and not a.args and not a.keywords):
                    hasil.append((a.lineno, f"{p}() memakai zona mesin"))
                elif isinstance(a.func, ast.Attribute) and j(a.func.value) == "waktu":
                    pola = a.args[0].value if a.args and isinstance(a.args[0], ast.Constant) else ""
                    if a.func.attr in ("date", "weekday", "isoweekday", "isocalendar", "toordinal") or (a.func.attr == "strftime" and "%H" not in str(pola)):
                        hasil.append((a.lineno, f"tanggal diambil dari waktu UTC (.{a.func.attr})"))
                    elif a.func.attr == "replace" and {k.arg for k in a.keywords} & {"day", "month", "hour"}:
                        hasil.append((a.lineno, "batas hari atau bulan dibuat dari waktu UTC (.replace)"))
            elif isinstance(a, ast.Attribute) and a.attr in ("year", "month", "day") and j(a.value) == "waktu":
                hasil.append((a.lineno, f"tanggal diambil dari waktu UTC (.{a.attr})"))
            elif isinstance(a, ast.Compare):
                sisi = [a.left, *a.comparators]
                for x, y in zip(sisi, sisi[1:]):
                    for kini, lain in ((x, y), (y, x)):
                        k = tanggal_polos(lain, asal) if j(kini) and not j(lain) else ""
                        if k:
                            hasil.append((a.lineno, f"tanggal tanpa jam (`{k}`) dibandingkan dengan jam UTC"))
            elif isinstance(a, ast.Dict):   # kueri: {"valid_until": {"$gte": now_iso()}}
                for k, v in zip(a.keys, a.values):
                    if isinstance(k, ast.Constant) and isinstance(k.value, str) and TANGGAL.match(k.value.split(".")[-1]) and isinstance(v, ast.Dict) \
                            and any(isinstance(o, ast.Constant) and o.value in ("$gt", "$gte", "$lt", "$lte") and j(i) for o, i in zip(v.keys, v.values)):
                        hasil.append((a.lineno, f"tanggal tanpa jam (`{k.value}`) dibandingkan dengan jam UTC"))
            elif isinstance(a, ast.BinOp) and isinstance(a.op, ast.Sub):
                for kini, lain in ((a.left, a.right), (a.right, a.left)):
                    k = tanggal_polos(lain, asal) if id(a) in per_hari and j(kini) == "waktu" and not j(lain) else ""
                    if k:
                        hasil.append((a.lineno, f"selisih hari tanggal tanpa jam (`{k}`) dihitung dari jam UTC"))
    lingkup(pohon, {})
    return sorted(set(hasil))


def berkas():
    for p in sorted(BACKEND.rglob("*.py")):
        r = p.relative_to(BACKEND)
        if not (LUAR & set(r.parts)) and not r.name.startswith(AWALAN_UJI) and not r.name.endswith("_test.py") and r.as_posix() not in SUMBER:
            yield r.as_posix(), p


def main() -> int:
    g = Guard("INV-HARI-WIB-01", '"hari ini" = hari WIB (services/book_date.py), bukan hari UTC / zona mesin')
    for nama, p in berkas():
        g.bump()
        for baris, sebab in periksa(p.read_text(encoding="utf-8"), baca_modul):
            if any(berkas == nama and f"(`{kunci}`)" in sebab for berkas, kunci in STEMPEL):
                continue
            if sebab == GALAT_TULIS:
                g.add(f"{nama}:{baris} {sebab} → perbaiki dulu baris itu, lalu jalankan penjaga ini lagi.")
                continue
            g.add(f"{nama}:{baris} {sebab} → pakai book_date.tanggal_buku() / hari_ini() / awal_hari() / akhir_hari().")
    return g.finish()


MODUL_UJI = {"m_utc": "def now_x():\n    return datetime.now(timezone.utc)\n", "m_wib": "def now_y():\n    return datetime.now(WIB)\n"}


def self_test() -> int:
    kasus = [
        ("now_iso()[:10] → MERAH", "today = now_iso()[:10]", 1),
        ("now_iso()[:7] (bulan) → MERAH", "def f():\n    return core_utils.now_iso()[:7]", 1),
        ("datetime.now(timezone.utc).date() → MERAH", "d = datetime.now(timezone.utc).date()", 1),
        ("strftime tanggal atas UTC → MERAH", "d = datetime.now(timezone.utc).strftime('%Y-%m-%d')", 1),
        ("isoformat()[:10] atas UTC → MERAH", "d = datetime.now(timezone.utc).isoformat()[:10]", 1),
        ("lewat nama di fungsi yang sama → MERAH", "def f():\n    now = datetime.now(timezone.utc)\n    return now.date(), now.year", 2),
        ("date.today() dan datetime.now() → MERAH", "a = date.today()\nb = datetime.now()", 2),
        ("utcnow().date() → MERAH", "a = datetime.utcnow().date()", 1),
        ("sekarang ± selisih hari lalu dipotong → MERAH", "a = (datetime.now(timezone.utc) + timedelta(days=1)).date()\nb = (datetime.now(timezone.utc) - timedelta(days=9)).isoformat()[:10]", 2),
        ("tanggal_buku() / hari_ini() → hijau", "a = tanggal_buku()\nb = hari_ini() - timedelta(days=3)", 0),
        ("cap waktu nama berkas (ada jam) → hijau", "n = datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')", 0),
        ("selisih waktu dan now_iso() utuh → hijau", "a = now_iso()\nb = datetime.now(timezone.utc) - timedelta(days=7)", 0),
        ("tanggal milik dokumen → hijau", "a = doc['created_at'][:10]\nb = datetime.fromisoformat(x).date()", 0),
        ("datetime.now(WIB).date() → hijau", "a = datetime.now(WIB).date()", 0),
        ("nama yang juga diisi nilai lain tidak ditebak → hijau",
         "def f(on):\n    now = datetime.now(timezone.utc)\n    if on:\n        now = parse(on)\n    return now.date()", 0),
        ("tertulis di teks/komentar → hijau", "# now_iso()[:10]\nx = 'date.today()'", 0),
        ("pembantu _now() yang isinya UTC → MERAH", "def _now():\n    return datetime.now(timezone.utc)\na = _now().date()\nb = _now().replace(day=1)\nc = _now().weekday()", 3),
        ("pembantu yang diimpor: isinya dibaca → MERAH untuk UTC, hijau untuk WIB", "from m_utc import now_x\nfrom m_wib import now_y\na = now_x().date()\nb = now_y().date()", 1),
        ("f-string tanggal → MERAH, f-string berjam → hijau", "now = datetime.now(timezone.utc)\na = f'STOK {now:%Y%m%d}'\nb = f'{now:%Y%m%d-%H%M}'", 1),
        ("str(now)[:10] dan split('T') → MERAH", "now = datetime.now(timezone.utc)\na = str(now)[:10]\nb = now_iso().split('T')[0]", 2),
        ("stempel lewat nama, atau `isian or now_iso()` → MERAH", "def f(isian):\n    n = now_iso()\n    m = n\n    a = m[:10]\n    return a, (isian or now_iso())[:10]", 2),
        ("jatuh tempo dibandingkan dan dikurangkan dengan jam UTC → MERAH",
         "def f(b):\n    now = datetime.now(timezone.utc)\n    dv = b.get('due_date')\n    due = None\n    due = datetime.fromisoformat(str(dv))\n    due = due.replace(tzinfo=timezone.utc)\n    return due < now, (now - due).days", 2),
        ("masa berlaku sebagai teks dan sebagai kueri → MERAH", "a = doc['valid_until'] < now_iso()\nq = {'valid_until': {'$gte': now_iso()}}", 2),
        ("jatuh tempo dibandingkan dengan hari WIB, stempel dengan jam UTC → hijau",
         "a = doc['due_date'] < tanggal_buku()\nb = akhir_hari(doc['due_date']) < now_iso()\nc = doc['locked_until_at'] < now_iso()\nd = datetime.now(timezone.utc) - parse(doc['created_at'])", 0),
        ("jam pada stempel (`[:16]`, .replace(microsecond=0)) → hijau", "a = now_iso()[:16]\nb = datetime.now(timezone.utc).replace(microsecond=0)", 0),
        ("berkas bergalat penulisan → MERAH, bukan berhenti", "def f(:\n    pass", 1),
    ]
    gagal = 0
    print(f"{B}== SELF-TEST INV-HARI-WIB-01 =={X}")
    for nama, isi, harap in kasus:
        dapat = len(periksa(isi, MODUL_UJI.get))
        gagal += dapat != harap
        print(f"  [{G + 'PASS' + X if dapat == harap else R + 'FAIL' + X}] {nama} (harap={harap}, dapat={dapat})")
    print(f"{R}{B}  SELF-TEST MERAH ({gagal} kasus).{X}" if gagal else f"{G}  HIJAU — penjaga menuduh hari UTC dan menerima hari WIB.{X}")
    return gagal


if __name__ == "__main__":
    raise SystemExit((1 if self_test() else 0) if "--self-test" in sys.argv else main())
