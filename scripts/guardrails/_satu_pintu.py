"""scripts/guardrails/_satu_pintu.py: alat bersama delapan pemeriksa "satu pekerjaan, satu pintu" (INV-PINTU-01…08).

Hanya membaca kode dan dua folder data; tidak butuh basis data, server, atau Node.

  · Server()        semua fungsi backend, rute, dan pohon panggilannya (AST)
  · Layar()         semua panggilan simpan dan teks alamat di layar
  · Bagian          masalah lama, SATU BARIS PER MASALAH (bukan jumlah per berkas), hanya boleh menyusut
  · Keadaan         kode dan buku daftar pekerjaan (`data/satu_pintu/`) yang dibaca kedelapan pemeriksa

Kenapa kuncinya nama masalah, bukan jumlah: jumlah bisa tetap sama walau satu yang lama dihapus dan satu yang baru dibuat.
Kode dibaca sekali per proses; jalankan semuanya lewat `verify_satu_pintu.py` supaya tidak membaca delapan kali.
"""
from __future__ import annotations

import ast
import gc
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import G, Guard, R, ROOT, X, Y  # noqa: E402

AKAR = ROOT
BE, FE = AKAR / "backend", AKAR / "frontend" / "src"
REG_DIR = AKAR / "scripts" / "guardrails" / "data" / "satu_pintu"
DASAR_DIR = AKAR / "scripts" / "guardrails" / "baselines" / "satu_pintu"
LEWATI = re.compile(r"(^|/)(tests?|tests_mem|tools|scripts|__pycache__)/|(^|/)(test_|backend_test|seed_|_smoke|_fase|conftest)")
METODE = ("post", "put", "patch", "delete")
TULIS = {"insert_one", "insert_many", "update_one", "update_many", "find_one_and_update", "replace_one", "find_one_and_replace",
         "delete_one", "delete_many", "find_one_and_delete", "bulk_write"}
BUKU = "scripts/guardrails/data/satu_pintu"
RAPIKAN = "python scripts/guardrails/verify_satu_pintu.py --rapikan"


# ── pohon kode ──────────────────────────────────────────────────────────────────────────────────────────────────────────
class _Simpan:
    __slots__ = ("isi",)


_BUTUH_SIMPAN = (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def simpul(node: ast.AST) -> List[ast.AST]:
    """Sama urutannya dengan `ast.walk`, tetapi diingat per fungsi dan per berkas (tanpa penanda kosong `Load`, `Add`, …). Delapan pemeriksa menelusuri
    fungsi yang sama berkali-kali; tanpa ini penelusurannya sendiri memakan ±45 dari 63 detik."""
    s = node.__dict__.get("_simpul")
    if s is not None:
        return s.isi
    h = [node]; tambah = h.append
    for x in h:
        for v in x.__dict__.values():
            k = v.__class__
            if v is None or k is int or k is str:
                continue
            if k is list:
                for y in v:
                    if isinstance(y, ast.AST) and y.__dict__:
                        tambah(y)
            elif isinstance(v, ast.AST) and v.__dict__:
                tambah(v)
    if isinstance(node, _BUTUH_SIMPAN):
        s = _Simpan(); s.isi = h; node._simpul = s
    return h


def ingat(t: ast.AST, nama: str, hitung):
    """Hasil hitungan yang hanya bergantung pada satu pohon, disimpan di pohonnya. Pemutar riwayat memakai pohon yang sama untuk berkas yang tidak berubah."""
    d = t.__dict__.setdefault("_ingat", {})
    if nama not in d:
        d[nama] = hitung(t)
    return d[nama]


_urai_ingat: Dict[Tuple[str, str], ast.Module] = {}


def urai_py(rel: str, teks: str) -> ast.Module:
    k = (rel, teks)
    if k not in _urai_ingat:
        _urai_ingat[k] = ast.parse(teks)
    return _urai_ingat[k]


def polos(k: str) -> str:
    """Nama isian di alamat tidak ikut dibandingkan: `/x/{id}/batal` dan `/x/{bid}/batal` adalah alamat yang sama."""
    return re.sub(r"\{[^{}/]*\}", "{}", k)


# ── masalah, garis dasar, dan hasil satu pemeriksa ──────────────────────────────────────────────────────────────────────
class Masalah:
    """Satu hal yang salah, ditulis untuk orang yang tidak ikut membuat pemeriksanya: apa, di mana, pintu resminya apa, dan harus bagaimana."""
    __slots__ = ("apa", "di", "pintu", "lakukan", "catat")

    def __init__(self, apa: str, di: str = "", pintu: str = "", lakukan: str = "", catat: Optional[str] = None):
        self.apa, self.di, self.pintu, self.lakukan = apa, di, pintu, lakukan
        self.catat = apa if catat is None else catat   # keterangan di garis dasar; tanpa nomor baris supaya tidak berubah tiap kali kodenya bergeser

    def __str__(self) -> str:
        return "\n".join([self.apa, *(f"      {n:<16}{v}" for n, v in (("Letaknya", self.di), ("Pintu resminya", self.pintu), ("Yang dilakukan", self.lakukan)) if v)])


#: Butir sekelompok boleh saling menggantikan asal jumlahnya tidak bertambah: fungsi yang berganti nama di modul yang sama, pintu baru yang menggantikan
#: pintu lama di pekerjaan yang sama, dan panggilan yang pindah ke berkas layar lain. Nama garis dasar yang tidak disebut: butir itu sendiri.
KELOMPOK = {"penulis_kolom": lambda k: k.rsplit(".", 1)[0], "pesan_penolakan": lambda k: k.rsplit(".", 1)[0],
            "pekerjaan_pintu": lambda k: k.split("|")[0], "pekerjaan_pemanggil": lambda k: k.split("|")[0]}


class Bagian:
    """Masalah yang ada sekarang, dibandingkan dengan garis dasar `baselines/satu_pintu/<nama>.json` ({"butir": {kunci: keterangan}}).
    `sah(kunci)`: butir di luar garis dasar yang bukan masalah, jadi tidak menahan."""

    def __init__(self, nama: str, kini: Dict[str, Masalah], catatan: str, dasar: Optional[Dict[str, str]] = None, sah=None):
        self.nama, self.kini, self.catatan, self.kelompok, self.sah = nama, kini, catatan, KELOMPOK.get(nama, lambda k: k), sah or (lambda k: False)
        self.dasar: Dict[str, str] = dasar if dasar is not None else baca_dasar(nama)
        self.baru, self.beres, self.ganti = self._banding()

    def _banding(self) -> Tuple[List[str], List[str], Dict[str, str]]:
        kini, dasar = {polos(k): k for k in self.kini}, {polos(k): k for k in self.dasar}
        baru = [k for q, k in sorted(kini.items()) if q not in dasar and not self.sah(k)]; beres = [k for q, k in sorted(dasar.items()) if q not in kini]
        sisa: Dict[str, List[str]] = defaultdict(list); ganti: Dict[str, str] = {}
        for k in beres:
            sisa[self.kelompok(k)].append(k)
        for k in list(baru):
            if sisa.get(self.kelompok(k)):
                ganti[k] = sisa[self.kelompok(k)].pop(0); baru.remove(k)
        return baru, [k for k in beres if k not in ganti.values()], ganti

    def rapikan(self) -> int:
        """Cabut yang sudah beres. Tidak pernah menambah masalah; keterangan butir lama dibiarkan supaya diff-nya hanya baris yang dicabut."""
        lama = {polos(k): v for k, v in self.dasar.items()}
        isi = {k: lama.get(polos(k), m.catat) for k, m in self.kini.items() if polos(k) in lama or k in self.ganti or self.nama == "pekerjaan_pemanggil" and self.sah(k)}
        if isi != self.dasar:
            tulis_dasar(self.nama, isi, self.catatan)
        return len(isi)


def baca_dasar(nama: str) -> Dict[str, str]:
    p = DASAR_DIR / f"{nama}.json"
    return json.loads(p.read_text(encoding="utf-8"))["butir"] if p.exists() else {}


def tulis_dasar(nama: str, butir: Dict[str, str], catatan: str) -> None:
    DASAR_DIR.mkdir(parents=True, exist_ok=True)
    (DASAR_DIR / f"{nama}.json").write_text(json.dumps({"_catatan": catatan, "butir": dict(sorted(butir.items()))}, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")


class Hasil:
    """Hasil satu pemeriksa. `salah` = yang selalu menahan (bukan masalah lama yang bisa dicatat); `info` = keterangan yang tidak menahan."""

    def __init__(self, kode: str, judul: str, bagian: List[Bagian], diperiksa: int, info: Iterable[str] = (), salah: Iterable[Masalah] = (), utang: Optional[int] = None):
        self.kode, self.judul, self.bagian, self.diperiksa, self.info, self.salah = kode, judul, bagian, diperiksa, list(info), list(salah)
        self.utang = utang if utang is not None else (len(bagian[0].kini) if bagian else 0)   # angka yang dipantau: masalah lama yang masih ada

    @property
    def baru(self) -> List[Masalah]:
        return self.salah + [b.kini[k] for b in self.bagian for k in b.baru]

    @property
    def beres(self) -> List[str]:
        return [k for b in self.bagian for k in b.beres]

    def cetak(self) -> int:
        g = Guard(self.kode, self.judul); g.bump(self.diperiksa)
        for i in self.info:
            print(f"  {i}")
        for b in self.bagian:
            for k, lama in sorted(b.ganti.items()):
                print(f"  {Y}~{X} {k} menggantikan {lama}")
        if self.beres:
            print(f"  {G}↓{X} {len(self.beres)} masalah lama sudah tidak ada: {'; '.join(self.beres[:3])}{' …' if len(self.beres) > 3 else ''}. Kunci supaya tidak kembali: {RAPIKAN}")
        for m in self.baru:
            g.add(str(m))
        return g.finish()


def utama(periksa, uji_diri) -> None:
    """Baris perintah yang sama untuk kedelapan pemeriksa: --self-test · --daftar · --rapikan (--update) · --awal (--init, hanya pemasangan pertama)."""
    arg = sys.argv[1:]
    if "--self-test" in arg:
        sys.exit(uji_diri())
    h = periksa(kini())
    if "--daftar" in arg:
        for b in h.bagian:
            for k in sorted(b.kini):
                print(f"  {b.nama}: {k}: {b.kini[k].apa}")
    if {"--rapikan", "--update"} & set(arg):
        for b in h.bagian:
            print(f"  {b.nama}: {len(b.dasar)} → {b.rapikan()}")
        sys.exit(0)
    if {"--awal", "--init"} & set(arg):
        sys.exit(awal([h]))
    sys.exit(h.cetak())


def awal(hasil: List[Hasil]) -> int:
    """Hanya saat dipasang. Garis dasar yang sudah ada tidak ditimpa; menambahnya bukan cara memperbaiki."""
    kode = 0
    for b in (b for h in hasil for b in h.bagian):
        if (DASAR_DIR / f"{b.nama}.json").exists():
            print(f"{R}garis dasar {b.nama} sudah ada dan hanya boleh turun; tidak ditimpa.{X}"); kode = 1
        else:
            tulis_dasar(b.nama, {k: m.catat for k, m in b.kini.items()}, b.catatan); print(f"{G}garis dasar {b.nama}: {len(b.kini)}{X}")
    return kode


def uji(kode: str, judul: str, kasus: Iterable[Tuple[str, object, object]]) -> int:
    """Uji diri: [(nama, dapat, harap)]. Setiap pemeriksa wajib punya kasus yang memerah dan kasus yang tidak boleh dituduh."""
    g = Guard(kode + " SELF-TEST", judul)
    for n, dapat, harap in kasus:
        g.bump()
        if dapat != harap:
            g.add(f"kasus '{n}': diharapkan {harap}, dapat {dapat}")
    return g.finish()


# ── sumber kode ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def bukan_uji(rel: str) -> bool:
    return "__tests__" not in rel and "__mocks__" not in rel and ".test." not in rel


def sumber_server() -> Dict[str, str]:
    return {r: p.read_text(encoding="utf-8") for p in sorted(BE.rglob("*.py")) if not LEWATI.search(r := p.relative_to(BE).as_posix())}


def sumber_layar() -> Dict[str, str]:
    return {r: p.read_text(encoding="utf-8", errors="ignore") for p in sorted([*FE.rglob("*.jsx"), *FE.rglob("*.js")]) if bukan_uji(r := p.relative_to(FE).as_posix())}


def ditutup(srv: "Server") -> Dict[str, str]:
    """"METODE alamat" → jalan penggantinya, dari daftar di `backend/alamat_ditutup.py` (dibaca sebagai teks; tidak menjalankan aplikasinya)."""
    for n in srv.pohon.get("alamat_ditutup", ("", ast.Module(body=[], type_ignores=[])))[1].body:
        if isinstance(n, ast.AnnAssign) and getattr(n.target, "id", "") == "_PENGGANTI":
            return {q: jalan for jalan, daftar in ast.literal_eval(n.value).items() for q in daftar}
    return {}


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
        for rel, teks in (sumber if sumber is not None else sumber_server()).items():
            try:
                t = urai_py(rel, teks)
            except SyntaxError as e:
                print(f"{Y}  dilewati (tidak terbaca): {rel}: {e}{X}"); continue
            m = rel.removesuffix(".py").replace("/", ".").removesuffix(".__init__")
            self.pohon[m] = (f"backend/{rel}", t); self.teks[m] = teks
        self.fn: Dict[Tuple[str, str], ast.AST] = {}
        self._impor_ingat: Dict[int, dict] = {}   # pohonnya dipegang self.pohon, jadi id-nya tidak dipakai ulang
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
        if id(node) in self._impor_ingat:
            return self._impor_ingat[id(node)]
        h = self._impor_ingat[id(node)] = {}
        for n in simpul(node):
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
            for n in simpul(t):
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
        for n in simpul(node):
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
        for n in simpul(node):
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                c = self.koleksi(n.value, m, lokal)
                if c:
                    lokal[n.targets[0].id] = c
        for n in simpul(node):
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
_TEKS_ATAU_KOMENTAR = re.compile(r"""'(?:\\.|[^'\\\n])*'?|"(?:\\.|[^"\\\n])*"?|`(?:\\.|[^`\\])*`?|//[^\n]*|/\*.*?(?:\*/|\Z)""", re.S)


def tanpa_komentar(s: str) -> str:
    """Kosongkan komentar JS; teks dan nomor baris dipertahankan. Isi string tidak disentuh (`https://…` bukan komentar)."""
    return _TEKS_ATAU_KOMENTAR.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)) if m.group(0)[0] == "/" else m.group(0), s)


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


_nama_ingat: Dict[str, tuple] = {}   # isi berkas layar → letak nama di dalamnya
API = re.compile(r"^(API|BASE|API_BASE|API_URL|BACKEND_URL|BACKEND)$")


class Layar:
    PANGGIL = re.compile(r"\b(?:(?P<klien>\w*(?:[aA]xios|[aA]pi|[hH]ttp|[cC]lient)\w*)\.(?P<m>post|put|patch|delete|get|del)|(?P<uang>moneyPost|moneyPut|moneyPatch|moneyDelete|offlinePost))\s*(?:\?\.)?\(")
    UANG = {"moneyPost": "POST", "moneyPut": "PUT", "moneyPatch": "PATCH", "moneyDelete": "DELETE", "offlinePost": "POST"}

    def __init__(self, sumber: Optional[Dict[str, str]] = None):
        self.teks = {f: tanpa_komentar(t) for f, t in (sumber if sumber is not None else sumber_layar()).items()}

    KONST = re.compile(r"\b(?:const|let|var)\s+(\w+)\s*=\s*(?:\([^()]*\)\s*=>\s*|\w+\s*=>\s*)?")
    FUNGSI = re.compile(r"\bfunction\s+(\w+)\s*\([^)]*\)\s*\{")

    def _nilai(self, f: str, nama: str) -> List[str]:
        """Isi `const nama = …` / `function nama() { return … }` di berkas yang sama (cukup untuk pola repo ini)."""
        s = self.teks[f]
        if s not in _nama_ingat:
            letak: Dict[str, List[Tuple[int, int]]] = defaultdict(list)
            for jenis, pola in ((0, self.KONST), (1, self.FUNGSI)):
                for m in pola.finditer(s):
                    letak[m.group(1)].append((jenis, m.end()))
            _nama_ingat[s] = (letak, {})
        letak, isi = _nama_ingat[s]
        if nama not in isi:
            h = isi[nama] = []
            for jenis, i in letak.get(nama, ()):
                if jenis == 0:
                    h.append(s[i: _potong(s, i)])
                else:
                    h += [r.group(1) for r in re.finditer(r"\breturn\s+([^;]+);", s[i: _potong_kurawal(s, i - 1)])]
        return isi[nama]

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


def tulis_registri(nama: str, isi: dict, catatan: str) -> None:
    """Satu baris per butir, urut, supaya perubahan mudah dibaca di diff dan jarang bentrok saat dua cabang digabung."""
    REG_DIR.mkdir(parents=True, exist_ok=True)
    baris = ",\n".join(f"  {json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)}" for k, v in sorted(isi.items()))
    (REG_DIR / nama).write_text('{\n "_catatan": ' + json.dumps(catatan, ensure_ascii=False) + ',\n "isi": {\n' + baris + "\n }\n}\n", encoding="utf-8")


class Keadaan:
    """Semua yang dibaca pemeriksa: kode server, kode layar, aplikasi alat, dan buku daftar. Uji dan pemutar riwayat membuat keadaan lain dari sini."""

    def __init__(self, srv: Server, layar: Layar, buku: Dict[str, dict], alat: Optional[Dict[str, str]] = None):
        self.srv, self.layar, self.alat = srv, layar, alat or {}
        self.rute_kode = srv.rute(); self.simpan = {r.kunci: r for r in self.rute_kode if r.metode != "GET"}
        nama = {polos(k): k for k in self.simpan}; sama = lambda k: nama.get(polos(k), k)   # noqa: E731  (nama isian mengikuti kode)
        self.rute = {sama(k): v for k, v in buku.get("rute", {}).items()}
        self.kerja = {i: {**p, "rute_resmi": [sama(k) for k in p.get("rute_resmi", ())], "pintu": [{**d, "rute": [sama(k) for k in d["rute"]]} for d in p.get("pintu", ())],
                          "izin": {sama(k): v for k, v in (p.get("izin") or {}).items()}} for i, p in buku.get("pekerjaan", {}).items()}
        self.luar = {sama(k): v for k, v in buku.get("pemakai_luar", {}).items()}
        self.kolom, self.angka = buku.get("kolom_penting", {}), buku.get("angka", {})

    def pintu_resmi(self, i: str) -> str:
        """Pintu resmi satu pekerjaan dalam kata sehari-hari, beserta alamatnya. Bila alamatnya belum satu ("beberapa cara tetap ada"), sebut cara yang tetap dipakai."""
        p = self.kerja.get(i) or {}; hidup = lambda ks: [k for k in ks if k in self.simpan]  # noqa: E731
        alamat = hidup(p.get("rute_resmi", ()))[:2]; tetap = [] if alamat else [f"{d['nama']} ({k[0]})" for d in p.get("pintu", ()) if d.get("nasib") != "ditutup" for k in [hidup(d["rute"])] if k]
        return ((p.get("pintu_resmi") or "belum ditetapkan, tanyakan pemilik") + (f" ({', '.join(alamat)})" if alamat else "")
                + (f"; yang sudah ada: {', '.join(tetap[:3])}" if tetap else "") + f" [{i}]")


def pemakai_alat(akar: Optional[Path] = None) -> Dict[str, str]:
    """Teks tiap aplikasi alat di middleware/ (tanpa uji dan simulator)."""
    akar = akar or AKAR / "middleware"; h = {}
    if akar.exists():
        for app in sorted(p for p in akar.iterdir() if p.is_dir()):
            h[app.name] = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in sorted(app.rglob("*"))
                                    if p.is_file() and re.search(r"\.(py|kt|java|js|ts|go|cs|html)$", p.name) and not re.search(r"/(tests?|simulator|docs|androidTest|evidence)/", str(p)))
    return h


BUKU_NAMA = ("pekerjaan", "rute", "pemakai_luar", "kolom_penting", "angka")
_kini: List[Keadaan] = []


def buku() -> Dict[str, dict]:
    return {n: muat_registri(f"{n}.json").get("isi", {}) for n in BUKU_NAMA}


def kini() -> Keadaan:
    """Keadaan repo ini; dibaca sekali walau dipakai delapan pemeriksa."""
    if not _kini:
        _kini.append(Keadaan(Server(), Layar(), buku(), pemakai_alat()))
    return _kini[0]
