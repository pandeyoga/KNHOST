#!/usr/bin/env python3
"""INV-PINTU-05: kotak di Pusat Pengaturan yang tampil harus dibaca kode yang benar-benar dipanggil.

KENAPA. Kotaknya tersedia dan nilainya tersimpan, jadi orang mengira aturannya berjalan (17 temuan audit 27 Des 2026). Pemeriksa lama
(`audit_config_wiring.py --strict`) hanya memastikan nama kuncinya TERTULIS di fungsi yang didaftarkan. Fungsi itu sendiri bisa tidak pernah dipanggil, dan
berkas yang didaftarkan tanpa nama fungsi cukup menyebut kata yang sama di mana saja.

MENAHAN bila sebuah kunci aktif:
  E1  tidak dibaca fungsi mana pun di server maupun layar;
  E2  hanya dibaca fungsi yang mati: tidak terjangkau dari alamat, tugas terjadwal, atau awal server menyala.
BAHAN CARI SAJA, tidak pernah menahan (`--sebagian`): pengaturan dibaca di satu pintu, tetapi pintu lain pekerjaan yang sama tidak bisa mencapainya. Dari
14 contoh yang diperiksa tangan, 10 ternyata memang langkah yang berbeda.

TIDAK MENANGKAP: nilai yang dibaca lalu disimpan ke dokumen dan tidak dipakai lagi (PG-382), angka yang ditulis tetap di layar padahal ada
pengaturannya (PG-151, 308, 356), dan isian data induk yang tidak dibaca (PG-048, 456). Untuk itu perlu uji "ubah nilainya, hasilnya harus berubah".

Pakai: python scripts/guardrails/verify_pintu_pengaturan.py [--daftar] [--sebagian] [--rapikan] [--self-test]
"""
from __future__ import annotations

import ast
import re
import sys
from collections import defaultdict
from typing import Dict, List, Optional, Set, Tuple

import _satu_pintu as D
from _satu_pintu import Bagian, Hasil, Masalah

KATALOG = re.compile(r"^(config_catalog\w*|config_registry)$")
BUKAN = re.compile(r"^(config_|services\.config_(health|resolver|impact|store|values|write|admin)|routers\.(settings|config)|bootstrap$|permissions|input_rules)")
DAFTAR = {"DEFAULT_GLOBAL_SETTINGS"}


def kunci_terdaftar(srv: D.Server) -> Dict[str, dict]:
    h = {}
    for m, (rel, t) in srv.pohon.items():
        if not KATALOG.match(m):
            continue
        for n in D.simpul(t):
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "E" and n.args and isinstance(n.args[0], ast.Constant):
                kw = {k.arg: k.value for k in n.keywords}
                teks = lambda x: [y.value for y in D.simpul(kw[x]) if isinstance(y, ast.Constant) and isinstance(y.value, str)] if x in kw else []  # noqa: E731
                h[n.args[0].value] = {"label": "".join(teks("label")), "aktif": (teks("status") or ["active"])[0] == "active", "konsumen": teks("consumers"), "di": f"{rel}:{n.lineno}"}
    return h


def pembaca(srv: D.Server, kunci: Dict[str, dict]) -> Dict[str, Set[Tuple[str, str]]]:
    """kunci → fungsi yang menyebutnya: utuh, lewat konstanta modul, f-string `"kontrol.{aksi}.x"`, atau induk+daun dari kamus setelan lama."""
    baca, tetap = defaultdict(set), defaultdict(lambda: defaultdict(set))
    kepala = {k.split(".")[0] for k in kunci}
    per_daun = defaultdict(list)
    for k in kunci:
        per_daun[k.split(".")[-1]].append(k)
    for m, (_, t) in srv.pohon.items():
        if KATALOG.match(m):
            continue
        for n in t.body:
            if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None:
                sasaran = n.targets if isinstance(n, ast.Assign) else [n.target]
                pasangan = [(a, b) for g in sasaran for a, b in (zip(g.elts, n.value.elts) if isinstance(g, ast.Tuple) and isinstance(n.value, ast.Tuple) else [(g, n.value)])]
                for g, v in pasangan:
                    ks = {x.value for x in D.simpul(v) if isinstance(x, ast.Constant) and isinstance(x.value, str) and x.value in kunci}
                    if ks and isinstance(g, ast.Name) and g.id not in DAFTAR:
                        tetap[m][g.id] |= ks
    for (m, f), node in srv.fn.items():
        if BUKAN.search(m) or KATALOG.match(m):
            continue
        kata, dipakai, k0 = set(), set(), (m, f)   # dipakai = `cfg.get("x")` atau `cfg["x"]`, bukan sekadar disebut (daftar isian saat menyimpan setelan)
        for x in D.simpul(node):
            if isinstance(x, ast.Call) and getattr(x.func, "attr", "") == "get" and x.args and isinstance(x.args[0], ast.Constant):
                dipakai.add(x.args[0].value)
            elif isinstance(x, ast.Subscript) and isinstance(x.ctx, ast.Load) and isinstance(x.slice, ast.Constant):
                dipakai.add(x.slice.value)
            if isinstance(x, ast.Constant) and isinstance(x.value, str):
                kata.add(x.value)
                if x.value in kunci:
                    baca[x.value].add(k0)
            elif isinstance(x, ast.JoinedStr) and x.values and isinstance(x.values[0], ast.Constant) and str(x.values[0].value).split(".")[0] in kepala:
                pola = "".join(re.escape(str(v.value)) if isinstance(v, ast.Constant) else r"[^.]+" for v in x.values)
                for k in kunci:
                    if re.fullmatch(pola, k):
                        baca[k].add(k0)
            elif isinstance(x, (ast.Name, ast.Attribute)):
                if isinstance(x, ast.Name):
                    i = srv.imp[m].get(x.id); mm, nn = (i[1], i[2]) if i and i[0] == "nama" else (m, x.id)
                else:
                    i = srv.imp[m].get(getattr(x.value, "id", "")); mm, nn = (i[1], x.attr) if i and i[0] == "mod" else ("", "")
                for k in tetap.get(mm, {}).get(nn, ()):
                    baca[k].add(k0)
        for w in dipakai & set(per_daun):   # kamus setelan lama: s["allocation"]["lot_mode"], cfg.get("alias_mode")
            for k in per_daun[w]:
                p = k.split("."); milik = {c.split(":")[0].removesuffix(".py").replace("/", ".") for c in kunci[k]["konsumen"]}
                if len(p) > 1 and (p[-2] in kata or m in milik or len(per_daun[w]) == 1):
                    baca[k].add(k0)
    return baca


def fungsi_hidup(srv: D.Server) -> Set[Tuple[str, str]]:
    """Terjangkau dari alamat mana pun, dari `server.py`, penjadwal, atau dirujuk di tingkat modul (kamus kerja, daftar tugas)."""
    kelas = defaultdict(set)
    for m, f in srv.fn:
        if "." in f:
            kelas[(m, f.split(".")[0])].add((m, f))
    tumpuk = [(r.modul, r.fungsi) for r in srv.rute()] + [k for k in srv.fn if k[0] == "server" or "scheduler" in k[0]]
    hidup: Set[Tuple[str, str]] = set()

    def rujukan(node, m):
        for x in D.simpul(node):
            k = None
            if isinstance(x, ast.Name):
                i = srv.imp[m].get(x.id); k = (i[1], i[2]) if i and i[0] == "nama" else (m, x.id)
            elif isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name):
                i = srv.imp[m].get(x.value.id) or srv._impor(node, m).get(x.value.id) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else srv.imp[m].get(x.value.id)
                k = (i[1], x.attr) if i and i[0] == "mod" else None
            if k in srv.fn:
                yield k
            if k in kelas:
                yield from kelas[k]
    for m, (_, t) in srv.pohon.items():
        for n in t.body:
            if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom)):
                tumpuk += rujukan(n, m)
    while tumpuk:
        k = tumpuk.pop()
        if k in hidup or k not in srv.fn:
            continue
        hidup.add(k); tumpuk += [q for q in srv.panggil(k) if q not in hidup]
        for x in D.simpul(srv.fn[k]):   # kelas yang dipakai → semua metodenya
            if isinstance(x, ast.Name):
                i = srv.imp[k[0]].get(x.id); tumpuk += kelas.get((i[1], i[2]) if i and i[0] == "nama" else (k[0], x.id), ())
            elif isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name):
                i = srv.imp[k[0]].get(x.value.id)
                if i and i[0] == "mod":
                    tumpuk += kelas.get((i[1], x.attr), ())
    return hidup


def dibaca_layar(layar: D.Layar, k: str, tunggal: bool = False) -> bool:
    """`tunggal` = nama isiannya milik satu pengaturan saja, jadi `settings?.employment_types` di layar cukup jelas menunjuk pengaturan itu."""
    p = k.split("."); pola = [r"\b" + r"\s*\??\.\s*".join(map(re.escape, p[-2:])) + r"\b"] + [r"\bsettings\s*\??\.\s*" + re.escape(p[-1]) + r"\b"] * tunggal
    return any(k in t or re.search("|".join(pola), t) for t in layar.teks.values())


def nilai(srv: D.Server, layar: D.Layar) -> Tuple[Dict[str, Masalah], Dict[str, dict], dict, set]:
    K = kunci_terdaftar(srv); B = pembaca(srv, K); hidup = fungsi_hidup(srv); h = {}; ujung = [k.split(".")[-1] for k in K]
    for k, v in K.items():
        if not v["aktif"]:
            continue
        b = B.get(k, set())
        if b & hidup or dibaca_layar(layar, k, ujung.count(k.split(".")[-1]) == 1):
            continue
        h[k] = Masalah(f"Pengaturan '{v['label']}' tampil dan bisa diubah, tetapi " + ("tidak dibaca kode mana pun." if not b else f"hanya dibaca {', '.join('.'.join(x) for x in sorted(b))} yang tidak pernah dipanggil."),
                       v["di"], "services/config_resolver.py (value_of), dipanggil dari pintu pekerjaan yang diatur",
                       f"Baca `{k}` di pintu pekerjaannya, atau beri `status=\"not_used\"` beserta alasannya supaya tidak tampil sebagai kotak yang bekerja.")
    return h, K, B, hidup


def sebagian_pintu(srv: D.Server, K, B, kerja: dict, rute: dict) -> List[Tuple[str, str, List[str], List[str]]]:
    lama, srv.PRASARANA = srv.PRASARANA, re.compile(r"^(dependencies|auth|db|request_context|core_utils|pagination|idempotency|entity_scope|services\.(doc_events|audit))$"); srv._tutup = {}
    R = {r.kunci: (r.modul, r.fungsi) for r in srv.rute()}; pintu = defaultdict(set); h = []
    for k, r in rute.items():
        if r["kelas"] == "pintu" and k in R:
            for i in r["pekerjaan"]:
                pintu[i].add(k)
    for i, ks in sorted(pintu.items()):
        if len(ks) < 2:
            continue
        for k, b in B.items():
            if not K[k]["aktif"]:
                continue
            ya = {q for q in ks if ({R[q]} | srv.panggil(R[q])) & b}
            tidak = {q for q in ks if ya and not srv.jangkau(R[q]) & b}
            if tidak:
                h.append((i, k, sorted(ya), sorted(tidak)))
    srv.PRASARANA, srv._tutup = lama, {}
    return h


def periksa(k: D.Keadaan, dasar: Optional[Dict[str, str]] = None) -> Hasil:
    kini, K, _, hidup = nilai(k.srv, k.layar)
    return Hasil("INV-PINTU-05", "pengaturan yang tampil harus dibaca kode yang dipanggil", [Bagian("pengaturan_tak_dibaca", kini, "Pengaturan aktif yang tidak dibaca. Hanya boleh menyusut.", dasar)], len(K),
                 [f"{len(K)} kunci, aktif {sum(v['aktif'] for v in K.values())} · fungsi yang terjangkau {len(hidup)} dari {len(k.srv.fn)}"])


def cetak_sebagian(k: D.Keadaan) -> int:
    _, K, B, _ = nilai(k.srv, k.layar); s = sebagian_pintu(k.srv, K, B, k.kerja, k.rute)
    print(f"  {D.Y}calon 'pengaturan hanya berlaku di sebagian pintu': {len(s)} pasangan di {len({x[0] for x in s})} pekerjaan. Bahan cari, bukan tuduhan.{D.X}")
    for i, q, ya, tidak in s:
        print(f"   {i} · {q} ({K[q]['label']})\n      dibaca: {', '.join(ya[:2])}\n      tidak terjangkau: {', '.join(tidak[:3])}{' …' if len(tidak) > 3 else ''}")
    return 0


def uji_diri() -> int:
    srv = D.Server({
        "config_catalog_x.py": 'A = "p.nama"\nE("a.dibaca", label="A", consumers=("services/s.py:f",))\nE("a.mati", label="B")\nE("a.yatim", label="C")\nE("a.tak_dipakai", label="D", status="not_used")\n'
                               'E("kontrol.kas.min", label="E")\nE("ui.lipat", label="F")\nE("alokasi.mode", label="G")\nE("meja.kuning", label="H")\nE("p.nama", label="I")\nE("lot.jejak", label="J", consumers=("services/s.py",))\n'
                               'E("sdm.jenis", label="K")\nE("sdm.kembar", label="L")\nE("lain.kembar", label="M")\n',
        "services/s.py": 'K1, K2 = "meja.kuning", "lain"\nclass Hitung:\n    async def jalan(self):\n        return await value_of("p.nama")\nasync def f():\n    await value_of("a.dibaca"); await value_of(f"kontrol.{aksi}.min"); s["alokasi"]["mode"]; await value_of(K1); return Hitung()\n'
                         "async def simpan_setelan(payload):\n    for k in ('jejak', 'lain'):\n        baru[k] = payload.get(k)\n"
                         'async def tidak_pernah_dipanggil():\n    return await value_of("a.mati")\n',
        "routers/r.py": 'from fastapi import APIRouter\nfrom services import s\nrouter = APIRouter(prefix="/api")\n@router.post("/x")\nasync def x():\n    await s.f(); await s.simpan_setelan({})\n@router.post("/y")\nasync def y(): ...\n'})
    lay = D.Layar({"App.js": "const a = settings?.ui?.lipat !== false; const b = settings?.jenis || []; const c = settings?.kembar;"})
    kini, K, B, _ = nilai(srv, lay); k = D.Keadaan(srv, lay, {})
    s = sebagian_pintu(srv, K, B, {}, {"POST /api/x": {"kelas": "pintu", "pekerjaan": ["q.buat"]}, "POST /api/y": {"kelas": "pintu", "pekerjaan": ["q.buat"]}})
    baru = periksa(k, {"a.mati": "", "lot.jejak": "", "sdm.kembar": "", "lain.kembar": ""}).baru
    return D.uji("INV-PINTU-05", "pengaturan yang tidak dibaca (merah dan hijau)", [
        ("yang tidak dibaca dan yang pembacanya mati", sorted(kini), ["a.mati", "a.yatim", "lain.kembar", "lot.jejak", "sdm.kembar"]),
        ("bunyi pesannya membedakan keduanya", "tidak pernah dipanggil" in kini["a.mati"].apa and "mana pun" in kini["a.yatim"].apa, True),
        ("masalah lama tidak menahan, yang baru menahan dengan caranya", len(baru) == 1 and all(x in str(baru[0]) for x in ("'C'", "value_of", "not_used")), True),
        ("semua sudah tercatat = hijau", periksa(k, {q: "" for q in kini}).baru, []),
        ("pengaturan yang hanya dibaca satu pintu jadi calon", any(x[1] == "a.dibaca" and x[3] == ["POST /api/y"] for x in s), True)])


if __name__ == "__main__":
    if "--sebagian" in sys.argv:
        sys.exit(cetak_sebagian(D.kini()))
    D.utama(periksa, uji_diri)
