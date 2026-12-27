#!/usr/bin/env python3
"""(b) INV-PINTU-02 — tidak ada alamat simpan tanpa pemakai: cara lama ditutup di perubahan yang sama dengan lahirnya cara baru.

KENAPA. Dari 30 Nov sampai 27 Des 241 alamat simpan baru dibuat dan tidak satu pun ditutup. Alamat yang tidak dipakai layar tetap menerima perintah
dengan aturan lama yang lebih longgar (PG-271: 100 yard siap jual tanpa PO, tanpa alasan, tanpa jurnal).

APA YANG DIHITUNG. Setiap alamat simpan yang tidak dipanggil atau disebut oleh: layar (`frontend/src`), alat (`middleware/`), atau jalur yang dikirim
server ke layar (mis. `"path": f"/cash-counts/{id}/approve"` di antrean persetujuan). Uji, seed, dan skrip pemeriksa TIDAK dihitung sebagai pemakai.
Alamat yang memang dipanggil pihak luar (webhook, alat yang sumbernya tidak di repo ini) ditulis beserta alasannya di `registri/pemakai_luar.json`.

RATCHET per alamat: alamat yatim baru = merah. Alamat yang ditutup dicabut dari garis dasar dengan --rapikan.

TIDAK MENANGKAP: alamat yang fungsinya masih disebut di layar tetapi tombolnya sudah tidak ada (pemeriksa hanya melihat teks kode), dan alamat lama yang
masih punya tombol. Yang kedua dijaga (a) lewat jumlah pintu per pekerjaan.

Pakai: python periksa_alamat_yatim.py [--daftar] [--awal] [--rapikan] [--json] [--mesin] [--self-test]
"""
from __future__ import annotations

import ast
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import _dasar as D
from _dasar import Guard

#: daftar aturan yang menyebut alamat tanpa memanggilnya
DAFTAR_ATURAN = re.compile(r"^(idempotency|login_only_endpoints|nominal_registry|entity_write_guard|server|live_middleware|penjaga_isian|services\.isian_tersembunyi|permissions_config|access_modules)$")
ALAT = re.compile(r"\.(py|kt|java|js|ts|go|cs|html)$")


def dari_server(srv: D.Server) -> Set[str]:
    """Alamat yang dirakit server lalu dikirim ke layar (nilai kamus atau argumen, bukan penanda rute dan bukan uraian)."""
    h = set()
    for m, (_, t) in srv.pohon.items():
        if DAFTAR_ATURAN.match(m):
            continue
        lewati = set()
        for n in ast.walk(t):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
                if n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant):
                    lewati.add(id(n.body[0].value))
                for d in getattr(n, "decorator_list", ()):
                    lewati |= {id(x) for x in ast.walk(d)}
        for n in ast.walk(t):
            if id(n) in lewati:
                continue
            s = None
            if isinstance(n, ast.JoinedStr):
                s = "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in n.values)
            elif isinstance(n, ast.Constant) and isinstance(n.value, str):
                s = re.sub(r"\{\w+\}", "{}", n.value)
            if s and re.fullmatch(r"(?:POST |PUT |PATCH |DELETE )?/[a-z][\w{}/.-]*", s) and s.count("/") > 1:
                h.add(D.Layar.rapikan(s.split(" ")[-1]))
    return h


def kode_server(srv: D.Server) -> Set[str]:
    """Kode langkah yang dikirim layanan ke layar lalu dirangkai menjadi alamat (`start-review`, `return-final`)."""
    return {n.value.replace("_", "-") for m, (_, t) in srv.pohon.items() if m.startswith(("services.", "routers.")) for n in ast.walk(t)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and re.fullmatch(r"[a-z]+([-_][a-z0-9]+)+", n.value)}


def pemakai_alat(akar: Optional[Path] = None) -> Dict[str, str]:
    """Teks tiap aplikasi alat di middleware/ (tanpa uji dan simulator)."""
    akar = akar or D.AKAR / "middleware"; h = {}
    if akar.exists():
        for app in sorted(p for p in akar.iterdir() if p.is_dir()):
            h[app.name] = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in sorted(app.rglob("*"))
                                    if p.is_file() and ALAT.search(p.name) and not re.search(r"/(tests?|simulator|docs|androidTest|evidence)/", str(p)))
    return h


def dipakai_alat(alamat: str, alat: Dict[str, str]) -> str:
    """Nama alat yang memuat seluruh ruas tetap alamat ini sebagai teks (alamat di Kotlin/Java dirakit sepotong-sepotong)."""
    ruas = [q.strip("/") for q in re.split(r"\{[^}]*\}", re.sub(r"^/api", "", alamat)) if q.strip("/")]
    p = ruas[0].split("/") if ruas else []; awal = {"/".join(p[i:]) for i in range(max(1, len(p) - 1))}   # alat sering menyimpan awalan alamatnya di setelan
    ada = lambda q, t: re.search(r"[\"'`/}]" + re.escape(q) + r"(?=[\"'`/?$]|\Z)", t)  # noqa: E731
    for nama, t in alat.items():
        if ruas and any(ada(q, t) for q in awal) and all(ada(q, t) for q in ruas[1:]):
            return nama
    return ""


def _cocok_longgar(r: List[str], u: List[str]) -> Optional[List[str]]:
    """Ruas rute `r` lawan alamat layar `u` yang sebagian dirakit saat berjalan. `{}` pertama dan terakhir boleh mewakili beberapa ruas.
    Hasil: potongan alamat yang TIDAK terbukti dari alamat itu (harus ditemukan sebagai teks di dekat pemanggilnya), atau None bila tidak cocok."""
    def telusur(i, j):
        if j == len(u):
            return [] if i == len(r) else None
        if i == len(r):
            return None
        bebas = u[j].strip("{}") == ""
        for n in range(1, (len(r) - i if bebas and j in (0, len(u) - 1) else 1) + 1):
            bagian = r[i: i + n]
            if not bebas:
                if "{}" in u[j]:
                    if not re.fullmatch(".*".join(map(re.escape, u[j].split("{}"))), bagian[0]) and not bagian[0].startswith("{"):
                        return None
                elif bagian[0] != u[j] and not bagian[0].startswith("{"):
                    return None
            sisa = telusur(i + n, j + 1)
            if sisa is not None:
                baru = re.sub(r"(/\{\})+$", "", "/".join("{}" if q.startswith("{") else q for q in bagian))
                return ([baru] if "{}" in u[j] and baru.strip("{}/") else []) + sisa
        return None
    return telusur(0, 0)


DEFINISI = re.compile(r"(?m)^(?:export\s+)?(?:const|(?:async\s+)?function)\s+(\w+)|^\s{2}(\w+):\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*=>")


def fungsi_mati(layar: D.Layar) -> Dict[Tuple[str, int], str]:
    """(berkas, baris) panggilan yang berada di pembantu kirim yang namanya tidak pernah disebut lagi di mana pun."""
    n: Counter = Counter()
    for t in layar.teks.values():
        n.update(re.findall(r"(?<![\w/-])\w+(?![\w-])", t))
    h = {}
    for f, b, _, _ in layar.panggilan():
        t = layar.teks[f]; akhir = sum(len(x) + 1 for x in t.split("\n")[: b]); d = None
        for d in DEFINISI.finditer(t, 0, akhir):
            pass
        nama = d and (d.group(1) or d.group(2))
        if nama and n[nama] == 1:
            h[(f, b)] = nama
    return h


def yatim(rute: List[D.Rute], layar: D.Layar, server: Set[str], alat: Dict[str, str], luar: Dict[str, str],
          kode: Set[str] = frozenset()) -> Dict[str, str]:
    simpan = [r for r in rute if r.metode != "GET"]; c, semua = D.Pencocok(simpan), D.Pencocok(rute); pakai: Set[str] = set()
    ruas = lambda a: [q for q in re.sub(r"^/api", "", a).strip("/").split("/") if q]  # noqa: E731
    tetangga: Dict[str, Set[str]] = {}

    potong: Dict[str, Set[str]] = {}

    def potongan(g: str) -> Set[str]:
        if g not in potong:
            h: Set[str] = set(); t = "\n".join("" if (g, i) in mati else x for i, x in enumerate(layar.teks[g].split("\n"), 1))
            for m in re.finditer(r"`((?:\\.|[^`\\])*)`|\"((?:\\.|[^\"\\\n])*)\"|'((?:\\.|[^'\\\n])*)'", t):
                q = re.sub(r"\$\{[^}]*\}", "{}", m.group(1) or m.group(2) or m.group(3) or "")
                if " " not in q and len(q) > 1:
                    p = [x for x in q.replace("_", "-").split("/") if x]; h |= {"/".join(p[i:j]) for i in range(len(p)) for j in range(i + 1, len(p) + 1)}
            potong[g] = h | {x.replace("_", "-") for x in re.findall(r"\b([a-z][\w]*)\s*:", t)}
        return potong[g]

    def dekat(f: str) -> Set[str]:
        """Potongan alamat yang tertulis di dekat pemanggilnya: seluruh folder untuk `features/…`, berkasnya sendiri untuk pembantu umum, dan
        folder yang mengimpornya (alamat dasar sering dititipkan: `<Lampiran dasar={…}>`). `"klaim/putus"` menghasilkan klaim/putus, klaim, dan
        putus; `${id}` menjadi `{}`; nama kunci kamus (`approve: …`) ikut dihitung; `_` dianggap sama dengan `-`."""
        if f not in tetangga:
            d = f.rsplit("/", 1)[0] + "/" if f.startswith("features/") else f; dasar = "/" + f.rsplit("/", 1)[-1].rsplit(".", 1)[0]
            folder = {d} | {g.rsplit("/", 1)[0] + "/" if g.startswith("features/") else g for g, t in layar.teks.items() if dasar + '"' in t}
            tetangga[f] = set().union(*(potongan(g) for g in layar.teks if any(g.startswith(x) for x in folder)))
        return tetangga[f]

    dirakit = []; mati = fungsi_mati(layar)
    for f, b, m, us in layar.panggilan():
        if (f, b) in mati:
            continue
        for u in us or ["/{}"]:
            tepat = [r for r in c.cari(m, u) if all(a.startswith("{") or a == b for a, b in zip(ruas(r.alamat), ruas(u)))]
            pakai |= {r.kunci for r in tepat}
            if "{}" in u:
                dirakit.append((f, m, ruas(u)))
            if not tepat:   # `${url}/lampiran`, `${jenis.endpoint}/${id}`: awalannya dititipkan dari luar
                dirakit.append((f, m, ["{}", *ruas(u)]))
    for u in list(layar.alamat_disebut(mati)) + sorted(server):
        # alamat yang juga punya rute baca dan hanya disebut bukan bukti dipakai menyimpan, kecuali satu-satunya metode
        baca = {r.alamat for r in semua.cari("GET", u)}
        pakai |= {r.kunci for r in c.cari(None, u) if r.alamat not in baca and all(a.startswith("{") or a == b for a, b in zip(ruas(r.alamat), ruas(u)))}
    h = {}
    for r in simpan:
        if r.kunci in pakai or r.kunci in luar or dipakai_alat(r.alamat, alat):
            continue
        rs = ruas(r.alamat); kena = False
        for f, m, u in dirakit:
            if m != r.metode or len(u) > len(rs):
                continue
            butuh = _cocok_longgar(rs, u)
            if butuh is None:
                continue
            if all(q.replace("_", "-") in dekat(f) or q.replace("_", "-") in kode for q in butuh):
                kena = True; break
        if not kena:
            h[r.kunci] = f"{r.berkas}:{r.baris} {r.fungsi}"
    return h


def jalan(arg: List[str]) -> int:
    srv, layar = D.server(), D.layar(); rute = srv.rute()
    luar = D.muat_registri("pemakai_luar.json").get("isi", {})
    kini = yatim(rute, layar, dari_server(srv), pemakai_alat(), luar, kode_server(srv))
    # Yang sudah dipastikan orang tidak punya pemakai (audit 27 Des) tetap dihitung walau mesin ragu karena layar merakit alamatnya saat berjalan.
    tangan = {k for k, r in D.muat_registri("rute.json").get("isi", {}).items() if r["kelas"] == "tanpa_pemakai"}
    mesin = set(kini)
    for r in rute:
        if r.kunci in tangan and r.kunci not in kini and r.kunci not in luar:
            kini[r.kunci] = f"{r.berkas}:{r.baris} {r.fungsi} (dipastikan audit)"
    if "--mesin" in arg:
        kini = {k: v for k, v in kini.items() if k in mesin}
    g = Guard("INV-PINTU-02", "tidak ada alamat simpan tanpa pemakai (cara lama yang masih hidup)")
    buta = [f"{f}:{b}" for f, b, _, u in layar.panggilan() if not u]
    print(f"  {sum(r.metode != 'GET' for r in rute)} alamat simpan diperiksa · {len(layar.teks)} berkas layar · {len(luar)} dipakai pihak luar · {len(buta)} panggilan layar yang alamatnya tidak terbaca")
    print(f"  tanpa pemakai: {len(kini)} = ditemukan mesin {len(mesin)} + hanya terlihat orang {len(kini) - len(mesin & set(kini))}")
    return D.jalankan(g, "alamat_yatim", kini, "Alamat simpan tanpa pemakai saat dipasang (cara lama). Hanya boleh menyusut.", arg,
                      "Alamat ini tidak dipanggil siapa pun. Pakai dari layar, atau hapus. Bila dipanggil pihak luar, tulis di registri/pemakai_luar.json beserta siapa.", len(rute))


def uji_diri() -> int:
    g = Guard("INV-PINTU-02 SELF-TEST", "alamat simpan tanpa pemakai (dua arah)")
    srv = D.Server({"routers/a.py": 'from fastapi import APIRouter\nrouter = APIRouter(prefix="/api")\n'
                    + "".join(f'@router.{m}("{p}")\nasync def f{i}():\n    """lihat /lama/{{id}}/simpan"""\n' for i, (m, p) in enumerate(
                        [("post", "/dok/{id}/klaim/putus"), ("post", "/dok/{id}/hapus-semua"), ("post", "/a"), ("get", "/a"), ("post", "/lama/{id}/simpan"), ("post", "/kas/{id}/approve"), ("patch", "/b/{id}"), ("get", "/b/{id}"), ("post", "/alat/{id}/mulai"), ("post", "/hook")])),
                    "services/q.py": 'def antre(i):\n    return {"path": f"/kas/{i}/approve"}\n'})
    lay = D.Layar({"A.jsx": 'axios.post(`${API}/a`, x); axios.get(`${API}/b/${id}`); const s = "/b/{id}";',
                   "features/d/D.jsx": 'const post = (p, b) => axios.post(`${API}/dok/${id}/${p}`, b); post("klaim/putus", {});',
                   "features/d/dApi.js": "export const hapus = (id) =>\n  axios.post(`${API}/dok/${id}/hapus-semua`);\n"})
    dapat = set(yatim(srv.rute(), lay, dari_server(srv), {"c72": 'val u = "/alat/" + id + "/mulai"'}, {"POST /api/hook": "bank"}))
    for n, benar in [
        ("cara lama tanpa pemakai tertangkap, walau disebut di uraian", "POST /api/lama/{id}/simpan" in dapat),
        ("ubah yang alamatnya hanya dibaca layar tertangkap", "PATCH /api/b/{id}" in dapat),
        ("dipanggil layar tidak dituduh", "POST /api/a" not in dapat), ("dikirim server ke layar tidak dituduh", "POST /api/kas/{id}/approve" not in dapat),
        ("dipakai alat tidak dituduh", "POST /api/alat/{id}/mulai" not in dapat), ("pihak luar terdaftar tidak dituduh", "POST /api/hook" not in dapat), ("ekor alamat yang dititipkan dari berkas yang sama tidak dituduh", "POST /api/dok/{id}/klaim/putus" not in dapat),
        ("dipanggil hanya dari pembantu kirim yang tidak dipakai siapa pun = yatim", "POST /api/dok/{id}/hapus-semua" in dapat), ("jumlahnya tepat", len(dapat) == 3)]:
        g.bump()
        if not benar:
            g.add(f"kasus '{n}' gagal: {sorted(dapat)}")
    d = D.GarisDasar("_uji_"); d.butir = {"x": ""}; g.bump()
    if d.banding({"y": ""}) != (["y"], ["x"]):
        g.add("garis dasar per butir salah")
    return g.finish()


if __name__ == "__main__":
    sys.exit(uji_diri() if "--self-test" in sys.argv else jalan(sys.argv[1:]))
