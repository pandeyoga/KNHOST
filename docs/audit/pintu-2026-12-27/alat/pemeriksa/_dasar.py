"""Alat bersama pemeriksa "satu pintu" (purwarupa audit 27 Des 2026). Hanya membaca kode; tidak butuh basis data, server, atau Node.

Isi:
  · AKAR            akar repo (dicari ke atas; `KN_AKAR=/jalur` untuk memeriksa salinan lain, mis. versi lama)
  · Server()        semua fungsi backend, rute, dan pohon panggilannya (AST)
  · Layar()         semua panggilan simpan dan teks alamat di layar
  · GarisDasar      daftar pelanggaran yang sudah ada, SATU BARIS PER PELANGGARAN (bukan jumlah per berkas), hanya boleh menyusut

Kenapa kuncinya nama pelanggaran, bukan jumlah: jumlah bisa tetap sama walau satu yang lama dihapus dan satu yang baru dibuat.
"""
from __future__ import annotations

import ast
import gc
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

SINI = Path(__file__).resolve().parent


def _cari_akar() -> Path:
    if os.environ.get("KN_AKAR"):
        return Path(os.environ["KN_AKAR"]).resolve()
    for p in [SINI, *SINI.parents]:
        if (p / "backend" / "server.py").exists() and (p / "frontend" / "src").exists():
            return p
    raise SystemExit("akar repo tidak ditemukan (set KN_AKAR)")


AKAR = _cari_akar()
BE, FE = AKAR / "backend", AKAR / "frontend" / "src"
REPO_ALAT = next((p for p in [SINI, *SINI.parents] if (p / "scripts" / "guardrails" / "_common.py").exists()), AKAR)
sys.path.insert(0, str(REPO_ALAT / "scripts" / "guardrails"))
from _common import C, G, Guard, R, X, Y  # noqa: E402,F401

REG_DIR = SINI / "registri"
DASAR_DIR = Path(os.environ.get("KN_DASAR") or SINI / "garis_dasar")   # KN_DASAR: untuk memutar ulang riwayat
LEWATI = re.compile(r"(^|/)(tests?|tests_mem|tools|scripts|__pycache__)/|(^|/)(test_|backend_test|seed_|_smoke|_fase|conftest)")
METODE = ("post", "put", "patch", "delete")
TULIS = {"insert_one", "insert_many", "update_one", "update_many", "find_one_and_update", "replace_one", "find_one_and_replace",
         "delete_one", "delete_many", "find_one_and_delete", "bulk_write"}


def kelompok(nama: str, k: str) -> str:
    """Butir yang boleh saling menggantikan. `penulis_kolom`: kolom + modul (fungsinya boleh berganti nama); lainnya: butir itu sendiri."""
    return k.rsplit(".", 1)[0] if nama.startswith("penulis_kolom") else k


# ── garis dasar per butir ───────────────────────────────────────────────────────────────────────────────────────────────
class GarisDasar:
    """{"_catatan":…, "butir": {kunci: keterangan}}. Butir baru = merah. Butir yang sudah beres = pengingat, dicabut `--rapikan`."""

    def __init__(self, nama: str):
        self.nama, self.berkas = nama, DASAR_DIR / f"{nama}.json"
        self.butir: Dict[str, str] = json.loads(self.berkas.read_text(encoding="utf-8"))["butir"] if self.berkas.exists() else {}

    def banding(self, kini: Dict[str, str]) -> Tuple[List[str], List[str]]:
        """→ (baru, sudah beres). Fungsi yang hanya berganti nama di modul yang sama bukan pelanggaran baru."""
        baru, beres = sorted(set(kini) - set(self.butir)), sorted(set(self.butir) - set(kini))
        self.ganti_nama = {}
        for k in list(baru):
            lama = next((b for b in beres if b not in self.ganti_nama.values() and kelompok(self.nama, b) == kelompok(self.nama, k)), None)
            if lama:
                self.ganti_nama[k] = lama; baru.remove(k)
        return baru, [b for b in beres if b not in self.ganti_nama.values()]

    def tulis(self, butir: Dict[str, str], catatan: str) -> None:
        DASAR_DIR.mkdir(exist_ok=True)
        self.berkas.write_text(json.dumps({"_catatan": catatan, "jumlah": len(butir), "butir": dict(sorted(butir.items()))},
                                          ensure_ascii=False, indent=0) + "\n", encoding="utf-8")


def jalankan(g: Guard, nama: str, kini: Dict[str, str], catatan: str, argumen: List[str], perbaikan: str, berkas_diperiksa: int) -> int:
    """Akhir yang sama untuk semua pemeriksa: --daftar, --awal (sekali saat dipasang), --rapikan (hanya mengurangi), atau membandingkan."""
    d = GarisDasar(nama)
    if "--json" in argumen:
        print(json.dumps(kini, ensure_ascii=False, indent=0)); return 0
    if "--daftar" in argumen:
        for k in sorted(kini):
            print(f"  {k}  — {kini[k]}")
    if "--awal" in argumen:
        if d.berkas.exists() and "--paksa" not in argumen:
            print(f"{R}garis dasar {nama} sudah ada; --awal hanya untuk pemasangan pertama.{X}"); return 1
        d.tulis(kini, catatan); print(f"{G}garis dasar {nama}: {len(kini)} butir → {d.berkas}{X}"); return 0
    if "--rapikan" in argumen:
        d.banding(kini); sisa = {k: v for k, v in kini.items() if k in d.butir or k in d.ganti_nama}
        d.tulis(sisa, catatan); print(f"{G}garis dasar {nama}: {len(d.butir)} → {len(sisa)}{X}"); return 0
    g.bump(berkas_diperiksa)
    baru, beres = d.banding(kini)
    for k in baru:
        g.add(f"BARU  {k} — {kini[k]}\n      {perbaikan}")
    print(f"  {nama}: hari ini {len(kini)} · garis dasar {len(d.butir)} · baru {len(baru)} · sudah beres {len(beres)}")
    if beres:
        print(f"  {G}↓{X} {len(beres)} butir sudah tidak ada; jalankan --rapikan supaya tidak bisa kembali: {', '.join(beres[:3])}{' …' if len(beres) > 3 else ''}")
    return g.finish()


# ── server ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
class Rute:
    __slots__ = ("metode", "alamat", "modul", "fungsi", "berkas", "baris")

    def __init__(self, metode, alamat, modul, fungsi, berkas, baris):
        self.metode, self.alamat, self.modul, self.fungsi, self.berkas, self.baris = metode, alamat, modul, fungsi, berkas, baris

    @property
    def kunci(self) -> str:
        return f"{self.metode} {self.alamat}"


class Server:
    #: dipanggil hampir semua rute; tidak menunjukkan pekerjaannya
    PRASARANA = re.compile(r"^(dependencies|auth|db|request_context|core_utils|pagination|entity_scope|idempotency|services\.(doc_events|notif|audit|"
                           r"owner_scope|lingkup_gudang|config_service|config_resolver|role_registry|wa_|turn_notification|notification|book_date|atomic_claim|"
                           r"saga_lock|penomoran|numbering|log_retention|ai_ops_metrics))")

    def __init__(self, sumber: Optional[Dict[str, str]] = None):
        """`sumber` = {berkas: isi} untuk uji diri; tanpa itu membaca backend/."""
        gc.disable()   # ±1.000 pohon dibuat sekali dan dipakai sampai selesai
        self.pohon: Dict[str, Tuple[str, ast.Module]] = {}
        self.teks: Dict[str, str] = {}
        isi = sumber.items() if sumber is not None else ((str(p.relative_to(BE)), p.read_text(encoding="utf-8")) for p in sorted(BE.rglob("*.py"))
                                                         if not LEWATI.search(str(p.relative_to(BE))))
        for rel, teks in isi:
            try:
                t = ast.parse(teks)
            except SyntaxError as e:
                print(f"{Y}  dilewati (tidak terbaca): {rel}: {e}{X}"); continue
            m = rel.removesuffix(".py").replace("/", ".").removesuffix(".__init__")
            self.pohon[m] = (f"backend/{rel}", t); self.teks[m] = teks
        self.fn: Dict[Tuple[str, str], ast.AST] = {}
        self.imp: Dict[str, dict] = {}
        self.konst: Dict[str, Dict[str, str]] = {}
        for m, (_, t) in self.pohon.items():
            self.konst[m] = {g.id: n.value.value for n in t.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
                             and isinstance(n.value.value, str) for g in n.targets if isinstance(g, ast.Name)}
            self._daftar(m, t.body, "")
        for m, (_, t) in self.pohon.items():
            self.imp[m] = self._impor(t, m)
        self._panggil: Dict[Tuple[str, str], Set[Tuple[str, str]]] = {}
        self._tutup: Dict[Tuple[str, str], Set[Tuple[str, str]]] = {}

    def _daftar(self, m, badan, awal):
        for n in badan:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.fn[(m, awal + n.name)] = n
            elif isinstance(n, ast.ClassDef):
                self._daftar(m, n.body, n.name + ".")
            elif isinstance(n, (ast.If, ast.Try)):
                self._daftar(m, n.body, awal)

    def _impor(self, node, m):
        h = {}
        for n in ast.walk(node):
            if isinstance(n, ast.Import):
                for a in n.names:
                    h[a.asname or a.name.split(".")[0]] = ("mod", a.name if a.asname else a.name.split(".")[0])
            elif isinstance(n, ast.ImportFrom):
                asal = n.module or ""
                if n.level:
                    asal = ".".join(m.split(".")[: -n.level] + ([asal] if asal else []))
                for a in n.names:
                    penuh = f"{asal}.{a.name}" if asal else a.name
                    h[a.asname or a.name] = ("mod", penuh) if penuh in self.pohon else ("nama", asal, a.name)
        return h

    def teks_konstan(self, m: str, nama: str, dalam: int = 0) -> Optional[str]:
        if nama in self.konst.get(m, {}):
            return self.konst[m][nama]
        i = self.imp.get(m, {}).get(nama)
        return self.teks_konstan(i[1], i[2], dalam + 1) if i and i[0] == "nama" and dalam < 4 else None

    def teks_dari(self, a: ast.AST, m: str) -> Optional[str]:
        """Teks tetap: `"…"`, `BASE`, `BASE + "/x"`, `f"{BASE}/{{id}}"`. None bila ada bagian yang baru diketahui saat berjalan."""
        if isinstance(a, ast.Constant):
            return a.value if isinstance(a.value, str) else None
        if isinstance(a, ast.Name):
            return self.teks_konstan(m, a.id)
        if isinstance(a, ast.BinOp) and isinstance(a.op, ast.Add):
            x, y = self.teks_dari(a.left, m), self.teks_dari(a.right, m)
            return None if x is None or y is None else x + y
        if isinstance(a, ast.JoinedStr):
            b = [self.teks_dari(v.value if isinstance(v, ast.FormattedValue) else v, m) for v in a.values]
            return None if None in b else "".join(b)
        return None

    def rute(self) -> List[Rute]:
        """Rute dari penanda `@router.post("…")` beserta awalan pemasangnya. 27 Des 2026: 2.451 dari 2.451 rute aplikasi yang dirakit terbaca, tidak ada yang lebih."""
        if hasattr(self, "_rute"):
            return self._rute
        awalan, sisip = defaultdict(dict), []
        for m, (_, t) in self.pohon.items():
            for n in ast.walk(t):
                if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and getattr(n.value.func, "id", getattr(n.value.func, "attr", "")) == "APIRouter":
                    p = next((k.value.value for k in n.value.keywords if k.arg == "prefix" and isinstance(k.value, ast.Constant)), "")
                    for g in n.targets:
                        if isinstance(g, ast.Name):
                            awalan[m][g.id] = p
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "include_router" and n.args and m != "server":
                    a = n.args[0]
                    if isinstance(a, ast.Attribute) and isinstance(a.value, ast.Name):
                        i = self.imp[m].get(a.value.id); anak = (i[1], a.attr) if i and i[0] == "mod" else None
                    else:
                        i = self.imp[m].get(getattr(a, "id", "")); anak = (i[1], i[2]) if i and i[0] == "nama" else None
                    if anak and isinstance(n.func.value, ast.Name):
                        sisip.append((m, n.func.value.id, anak))
        for m, induk, (am, an) in sisip:
            if an in awalan.get(am, {}) and awalan[am][an] == "":
                awalan[am][an] = awalan[m].get(induk, "")
        h, lihat = [], set(); self._rute = h
        for (m, nama), n in self.fn.items():
            for d in n.decorator_list:
                if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in METODE + ("get",) and isinstance(d.func.value, ast.Name) \
                        and d.args and (d.func.value.id in awalan.get(m, {}) or (m == "server" and d.func.value.id == "app")):
                    s = self.teks_dari(d.args[0], m)
                    if s is None:
                        continue
                    alamat = awalan.get(m, {}).get(d.func.value.id, "") + s; k = (d.func.attr.upper(), alamat)
                    if k not in lihat:
                        lihat.add(k); h.append(Rute(k[0], alamat, m, nama, self.pohon[m][0], n.lineno))
        return h

    def panggil(self, k: Tuple[str, str]) -> Set[Tuple[str, str]]:
        if k in self._panggil:
            return self._panggil[k]
        m, nama = k; node = self.fn[k]; imp = {**self.imp[m], **self._impor(node, m)}; h = set()
        for n in ast.walk(node):
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name):
                i = imp.get(n.value.id)
                if i and i[0] == "mod" and (i[1], n.attr) in self.fn:
                    h.add((i[1], n.attr))
                elif n.value.id in ("self", "cls") and "." in nama and (m, nama.split(".")[0] + "." + n.attr) in self.fn:
                    h.add((m, nama.split(".")[0] + "." + n.attr))
            elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                i = imp.get(n.id)
                if i and i[0] == "nama" and (i[1], i[2]) in self.fn:
                    h.add((i[1], i[2]))
                elif (m, n.id) in self.fn and n.id != nama:
                    h.add((m, n.id))
        self._panggil[k] = h
        return h

    def jangkau(self, k: Tuple[str, str]) -> Set[Tuple[str, str]]:
        """Semua fungsi yang terjangkau dari `k`, tidak menembus prasarana. Batas atas: tidak semuanya selalu dijalankan."""
        if k not in self._tutup:
            lihat, tumpuk = {k}, [k]
            while tumpuk:
                for q in self.panggil(tumpuk.pop()):
                    if q not in lihat and not self.PRASARANA.search(q[0]):
                        lihat.add(q); tumpuk.append(q)
            self._tutup[k] = lihat
        return self._tutup[k]

    def koleksi(self, x: ast.AST, m: str, lokal: Dict[str, str]) -> Optional[str]:
        """`db.sales_orders`, `db[COLL]`, `db["x"]`, atau nama lokal yang berisi salah satunya; "?…" bila tidak terbaca."""
        if isinstance(x, ast.Attribute):
            if isinstance(x.value, ast.Name) and x.value.id in ("db", "_db", "database", "dbx"):
                return x.attr
            if isinstance(x.value, ast.Attribute) and x.value.attr == "db":
                return x.attr
        if isinstance(x, ast.Subscript) and (getattr(x.value, "id", "") in ("db", "_db", "dbx") or getattr(x.value, "attr", "") == "db"):
            s = x.slice
            if isinstance(s, ast.Constant):
                return str(s.value)
            if isinstance(s, ast.Name):
                return self.teks_konstan(m, s.id) or lokal.get(s.id) or f"?{s.id}"
            if isinstance(s, ast.Attribute) and isinstance(s.value, ast.Name):
                i = self.imp[m].get(s.value.id)
                if i and i[0] == "mod":
                    return self.teks_konstan(i[1], s.attr) or f"?{s.attr}"
            return "?dinamis"
        if isinstance(x, ast.Name) and x.id in lokal:
            return lokal[x.id]
        return None

    def tulisan(self, k: Tuple[str, str]) -> List[Tuple[str, str, ast.Call]]:
        """[(koleksi, operasi, simpul)] yang ditulis langsung oleh fungsi `k`, termasuk lewat `pintu_status`."""
        m = k[0]; node = self.fn[k]; lokal, h = {}, []; imp = self.imp[m]
        for n in ast.walk(node):
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                c = self.koleksi(n.value, m, lokal)
                if c:
                    lokal[n.targets[0].id] = c
        for n in ast.walk(node):
            if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)):
                continue
            if n.func.attr in TULIS:
                c = self.koleksi(n.func.value, m, lokal)
                if c:
                    h.append((c, n.func.attr, n))
            elif isinstance(n.func.value, ast.Name) and n.args and n.func.attr in ("ambil", "tulis", "tulis_banyak", "ganti"):
                i = imp.get(n.func.value.id) or self._impor(node, m).get(n.func.value.id)
                if i and i[1].endswith("pintu_status"):
                    a = n.args[0]; c = a.value if isinstance(a, ast.Constant) else self.teks_konstan(m, a.id) if isinstance(a, ast.Name) else None
                    h.append((str(c or "?dinamis"), "pintu_status." + n.func.attr, n))
        return h


# ── layar ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
def tanpa_komentar(s: str) -> str:
    """Kosongkan komentar JS; teks dan nomor baris dipertahankan. Isi string tidak disentuh (`https://…` bukan komentar)."""
    out, i, n, kut = [], 0, len(s), None
    while i < n:
        c = s[i]
        if kut:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(s[i + 1]); i += 2; continue
            if c == kut or (c == "\n" and kut != "`"):
                kut = None
            i += 1; continue
        if c in "'\"`":
            kut = c; out.append(c); i += 1; continue
        if c == "/" and i + 1 < n and s[i + 1] in "/*":
            akhir = s.find("\n", i) if s[i + 1] == "/" else s.find("*/", i + 2) + 2
            if akhir <= 0 or akhir < i:
                akhir = n
            out.append(re.sub(r"[^\n]", " ", s[i:akhir])); i = akhir; continue
        out.append(c); i += 1
    return "".join(out)


def _potong(s: str, i: int, buka="([{", tutup=")]}") -> int:
    """Indeks akhir argumen yang mulai di `i`: koma atau kurung tutup di tingkat yang sama."""
    d, kut = 0, None
    while i < len(s):
        c = s[i]
        if kut:
            if c == "\\":
                i += 2; continue
            if kut == "`" and c == "$" and s[i + 1: i + 2] == "{":
                j = _potong_kurawal(s, i + 1); i = j; continue
            if c == kut:
                kut = None
        elif c in "'\"`":
            kut = c
        elif c in buka:
            d += 1
        elif c in tutup:
            if d == 0:
                return i
            d -= 1
        elif c in ",;" and d == 0:
            return i
        i += 1
    return len(s)


def _potong_kurawal(s: str, i: int) -> int:
    d = 0
    while i < len(s):
        if s[i] in "'\"`":
            j = i + 1
            while j < len(s) and s[j] != s[i]:
                j += 2 if s[j] == "\\" else 1
            i = j
        elif s[i] == "{":
            d += 1
        elif s[i] == "}":
            d -= 1
            if d == 0:
                return i + 1
        i += 1
    return len(s)


API = re.compile(r"^(API|BASE|API_BASE|API_URL|BACKEND_URL|BACKEND)$")


class Layar:
    PANGGIL = re.compile(r"\b(?:(?P<klien>\w*(?:[aA]xios|[aA]pi|[hH]ttp|[cC]lient)\w*)\.(?P<m>post|put|patch|delete|get|del)|(?P<uang>moneyPost|moneyPut|moneyPatch|moneyDelete|offlinePost))\s*(?:\?\.)?\(")
    UANG = {"moneyPost": "POST", "moneyPut": "PUT", "moneyPatch": "PATCH", "moneyDelete": "DELETE", "offlinePost": "POST"}

    def __init__(self, sumber: Optional[Dict[str, str]] = None):
        if sumber is None:
            sumber = {str(p.relative_to(FE)): p.read_text(encoding="utf-8", errors="ignore") for p in sorted([*FE.rglob("*.jsx"), *FE.rglob("*.js")])
                      if "__tests__" not in str(p) and ".test." not in p.name and "__mocks__" not in str(p)}
        self.mentah = sumber
        self.teks = {f: tanpa_komentar(t) for f, t in sumber.items()}

    def _nilai(self, f: str, nama: str) -> List[str]:
        """Isi `const nama = …` / `nama: …` / `function nama() { return … }` di berkas yang sama (cukup untuk pola repo ini)."""
        s = self.teks[f]; h = []
        for m in re.finditer(r"\b(?:const|let|var)\s+" + re.escape(nama) + r"\s*=\s*(?:\([^()]*\)\s*=>\s*|\w+\s*=>\s*)?", s):
            h.append(s[m.end(): _potong(s, m.end())])
        for m in re.finditer(r"\bfunction\s+" + re.escape(nama) + r"\s*\([^)]*\)\s*\{", s):
            j = _potong_kurawal(s, m.end() - 1); h += [r.group(1) for r in re.finditer(r"\breturn\s+([^;]+);", s[m.end(): j])]
        return h

    def urai(self, f: str, e: str, dalam: int = 0) -> List[str]:
        """Ekspresi alamat → daftar alamat yang mungkin; bagian yang berubah saat berjalan menjadi `{}`."""
        e = e.strip()
        if not e or dalam > 5:
            return []
        h = []
        if e[0] in "'\"" and e[-1] == e[0] and e.count(e[0]) == 2:
            return [e[1:-1]]
        if e[0] == "`":
            j = 1; bagian = [""]
            while j < len(e) and e[j] != "`":
                if e.startswith("${", j):
                    k = _potong_kurawal(e, j + 1); d = e[j + 2: k - 1].strip(); j = k
                    if API.match(d) and not self._nilai(f, d):
                        v = [""]
                    else:
                        v = [x for x in self.urai(f, d, dalam + 1)][:8] or ["{}"]
                        if API.match(d) and all(x.startswith(("http", "{}")) for x in v):
                            v = [""]
                    bagian = [a + b for a in bagian for b in v][:32]
                else:
                    bagian = [a + e[j] for a in bagian]; j += 1
            if j >= len(e) - 1:
                return bagian
        # pilihan `a ? b : c`, `a || b`, `a + b`
        d, kut, tanda = 0, None, []
        for i, c in enumerate(e):
            if kut:
                kut = None if c == kut and e[i - 1] != "\\" else kut
            elif c in "'\"`":
                kut = c
            elif c in "([{":
                d += 1
            elif c in ")]}":
                d -= 1
            elif d == 0 and (c in "?:+" or e.startswith("||", i) or e.startswith("??", i)):
                tanda.append((i, "??" if e.startswith("??", i) else c))
        t = [x for x in tanda if x[1] == "?" and e[x[0] + 1: x[0] + 2] not in (".", "?") and e[x[0] - 1] != "?"]
        if t:
            i = t[0][0]; sisa = e[i + 1:]; tk = [x[0] for x in tanda if x[1] == ":" and x[0] > i]
            if tk:
                return self.urai(f, e[i + 1: tk[-1] if len(t) == 1 else tk[0]], dalam + 1) + self.urai(f, e[(tk[-1] if len(t) == 1 else tk[0]) + 1:], dalam + 1)
            return self.urai(f, sisa, dalam + 1)
        atau = [x[0] for x in tanda if x[1] in ("|", "??")]
        if atau:
            return self.urai(f, e[: atau[0]], dalam + 1) + self.urai(f, e[atau[0] + 2:], dalam + 1)
        plus = [x[0] for x in tanda if x[1] == "+"]
        if plus:
            a = self.urai(f, e[: plus[-1]], dalam + 1) or ["{}"]; b = self.urai(f, e[plus[-1] + 1:], dalam + 1) or ["{}"]
            return [x + y for x in a for y in b][:24]
        m = re.match(r"^encodeURIComponent\(", e)
        if m:
            return ["{}"]
        if re.match(r"^\w+$", e):
            return ["" if API.match(e) and not self._nilai(f, e) else x for v in (self._nilai(f, e) or []) for x in self.urai(f, v, dalam + 1)][:12] or ([""] if API.match(e) else [])
        m = re.match(r"^(\w+)\(", e)
        if m:
            for v in self._nilai(f, m.group(1)):
                h += self.urai(f, v, dalam + 1)
            return h[:12]
        m = re.match(r"^(\w+)(\[[^\]]+\]|\.\w+)", e)
        if m:   # kamus alamat: PATHS[jenis], AKSI.kirim — setiap nilai yang berupa alamat dianggap mungkin
            for v in self._nilai(f, m.group(1)):
                if v.strip().startswith("{"):
                    kunci = m.group(2)[1:] if m.group(2)[0] == "." else None
                    for q in re.finditer(r"([\w$'\"]+)\s*:\s*(?:\([^()]*\)\s*=>\s*|\w+\s*=>\s*)?", v):
                        if kunci and q.group(1).strip("'\"") != kunci:
                            continue
                        isi = v[q.end(): _potong(v, q.end())]
                        if isi[:1] in "'\"`":
                            h += self.urai(f, isi, dalam + 1)
            return h[:40]
        return []

    @staticmethod
    def rapikan(u: str) -> str:
        u = re.sub(r"[?#].*$", "", u); u = re.sub(r"^\{\}(?=/)", "", u); u = re.sub(r"(?<!^)//", "/{}/", u); u = re.sub(r"^/?api(?=/)", "", u)
        return ("/" + u.strip("/")) if u.strip("/") else ""

    def panggilan(self) -> List[Tuple[str, int, str, List[str]]]:
        """[(berkas, baris, METODE, [alamat])] untuk setiap panggilan simpan. Alamat kosong = tidak terbaca."""
        if hasattr(self, "_pg"):
            return self._pg
        h = self._pg = []
        for f, s in self.teks.items():
            if f.endswith(("utils/moneyRequest.js", "utils/offlineQueue.js", "services/apiClient.js")):
                continue
            for m in self.PANGGIL.finditer(s):
                metode = self.UANG.get(m.group("uang") or "") or {"del": "DELETE"}.get(m.group("m"), (m.group("m") or "").upper())
                if metode == "GET":
                    continue
                a, b = m.end(), _potong(s, m.end()); awal = ""
                if m.group("klien") == "grnApi":   # grnApi.post(id, "langkah")
                    a = b + 1; b = _potong(s, a); awal = "/goods-receipts/{}/"
                u = sorted({self.rapikan(awal + x) for x in self.urai(f, s[a:b])} - {""})
                h.append((f, s.count("\n", 0, m.start()) + 1, metode, u))
        return h

    def alamat_disebut(self, mati: Iterable[Tuple[str, int]] = ()) -> Dict[str, Set[str]]:
        """alamat (berbentuk `/a/{}/b`) → berkas yang menuliskannya di mana saja, kecuali sebagai argumen GET atau di baris `mati`."""
        h = defaultdict(set); mati = set(mati)
        for f, s in self.teks.items():
            for m in re.finditer(r"`(?:\\.|[^`\\])*`|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'", s):
                t = m.group(0)
                if "/" not in t or re.search(r"\.get\(\s*$", s[max(0, m.start() - 12): m.start()]) \
                        or (mati and (f, s.count("\n", 0, m.start()) + 1) in mati):
                    continue
                for u in self.urai(f, t):
                    if re.match(r"^(\{\})?/?[a-z]", u):
                        r = self.rapikan(u if u.startswith(("/", "{}")) else "/" + u)
                        if r:
                            h[r].add(f)
        return h


_sekali: Dict[str, object] = {}


def server() -> Server:
    """Satu indeks untuk semua pemeriksa dalam satu proses (`jalankan_semua.py`)."""
    if "server" not in _sekali:
        _sekali["server"] = Server()
    return _sekali["server"]


def layar() -> Layar:
    if "layar" not in _sekali:
        _sekali["layar"] = Layar()
    return _sekali["layar"]


class Pencocok:
    """alamat layar → rute server. Ruas `{}` di layar cocok dengan ruas isian server; ruas tetap harus sama."""

    def __init__(self, rute: Iterable[Rute]):
        self.per = defaultdict(list)
        for r in rute:
            s = [q for q in re.sub(r"^/api", "", r.alamat).strip("/").split("/") if q]
            self.per[len(s)].append((s, r))

    def cari(self, metode: Optional[str], u: str) -> List[Rute]:
        s = [q for q in u.strip("/").split("/") if q]
        if not s or all(q == "{}" for q in s):
            return []
        p = []
        for rs, r in self.per.get(len(s), ()):
            if metode and r.metode != metode:
                continue
            n = 0.0
            for a, b in zip(rs, s):
                if a.startswith("{"):
                    n += 1 if "{}" in b else 0.2
                elif a == b:
                    n += 2
                elif "{}" in b and re.fullmatch(".+".join(map(re.escape, b.split("{}"))), a):
                    n += 0.1
                else:
                    n = -1; break
            if n > 0:
                p.append((n, r))
        if not p:
            return []
        mx = max(x[0] for x in p)
        return [r for n, r in p if n >= mx - (1.01 if mx < 1.3 * len(s) and "{}" in u else 0.001)]


def muat_registri(nama: str) -> dict:
    p = REG_DIR / nama
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
