#!/usr/bin/env python3
"""INV-PINTU-02: tidak ada alamat simpan tanpa pemakai. Cara lama ditutup di perubahan yang sama dengan lahirnya cara baru (keputusan pemilik P2).

KENAPA. Dari 30 Nov sampai 27 Des 2026 241 alamat simpan baru dibuat dan tidak satu pun ditutup. Alamat yang tidak dipakai layar tetap menerima perintah
dengan aturan lama yang lebih longgar (PG-271: 100 yard siap jual tanpa PO, tanpa alasan, tanpa jurnal).

APA YANG DIHITUNG. Setiap alamat simpan yang tidak dipanggil atau disebut oleh: layar (`frontend/src`), alat (`middleware/`), atau jalur yang dikirim
server ke layar (mis. `"path": f"/cash-counts/{id}/approve"` di antrean persetujuan). Uji, seed, dan skrip pemeriksa TIDAK dihitung sebagai pemakai.
Alamat yang memang dipanggil pihak luar (webhook, alat yang sumbernya tidak di repo ini) ditulis beserta alasannya di `data/satu_pintu/pemakai_luar.json`.
Yang sudah dipastikan orang tidak punya pemakai (`kelas: tanpa_pemakai` di rute.json, audit 27 Des) ikut dihitung walau mesin ragu.

Alamat yang sudah ditutup (`backend/alamat_ditutup.py`: dijawab 410 dengan jalan penggantinya) tidak boleh punya rute lagi.

TIDAK MENANGKAP: alamat yang fungsinya masih disebut di layar tetapi tombolnya sudah tidak ada (pemeriksa hanya melihat teks kode), dan alamat lama yang
masih punya tombol. Yang kedua dijaga verify_pintu_pekerjaan lewat jumlah pintu per pekerjaan.

Pakai: python scripts/guardrails/verify_pintu_alamat_yatim.py [--daftar] [--rapikan] [--self-test]
"""
from __future__ import annotations

import ast
import re
from collections import Counter
from typing import Dict, List, Optional, Set, Tuple

import _satu_pintu as D
from _satu_pintu import Bagian, Hasil, Masalah

#: daftar aturan yang menyebut alamat tanpa memanggilnya
DAFTAR_ATURAN = re.compile(r"^(idempotency|login_only_endpoints|nominal_registry|entity_write_guard|server|live_middleware|penjaga_isian|services\.isian_tersembunyi|permissions_config|access_modules)$")


ALAMAT = re.compile(r"(?:POST |PUT |PATCH |DELETE )?/[a-z][\w{}/.-]*")


def _alamat_di(t: ast.Module) -> Set[str]:
    lewati, h = set(), set()
    for n in D.simpul(t):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
            if n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant):
                lewati.add(id(n.body[0].value))
            for d in getattr(n, "decorator_list", ()):
                lewati |= {id(x) for x in D.simpul(d)}
    for n in D.simpul(t):
        s = None
        if isinstance(n, ast.JoinedStr):
            s = "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in n.values)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and "/" in n.value[:8]:
            s = re.sub(r"\{\w+\}", "{}", n.value)
        if s and id(n) not in lewati and s.count("/") > 1 and ALAMAT.fullmatch(s):
            h.add(D.Layar.rapikan(s.split(" ")[-1]))
    return h


def dari_server(srv: D.Server) -> Set[str]:
    """Alamat yang dirakit server lalu dikirim ke layar (nilai kamus atau argumen, bukan penanda rute dan bukan uraian)."""
    return set().union(*(D.ingat(t, "alamat", _alamat_di) for m, (_, t) in srv.pohon.items() if not DAFTAR_ATURAN.match(m)))


def _kode_di(t: ast.Module) -> Set[str]:
    return {n.value.replace("_", "-") for n in D.simpul(t) if isinstance(n, ast.Constant) and isinstance(n.value, str) and re.fullmatch(r"[a-z]+([-_][a-z0-9]+)+", n.value)}


def kode_server(srv: D.Server) -> Set[str]:
    """Kode langkah yang dikirim layanan ke layar lalu dirangkai menjadi alamat (`start-review`, `return-final`)."""
    return set().union(*(D.ingat(t, "kode", _kode_di) for m, (_, t) in srv.pohon.items() if m.startswith(("services.", "routers."))))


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
            # Kode langkah dari server hanya bukti bila awal alamatnya tertulis di pemanggilnya (`/retur/${id}/${langkah}`). Tanpa itu, kata apa pun
            # yang kebetulan sama di server akan membebaskan alamat baru.
            langkah = kode if any("{}" not in q for q in u) else ()
            if all(q.replace("_", "-") in dekat(f) or q.replace("_", "-") in langkah for q in butuh):
                kena = True; break
        if not kena:
            h[r.kunci] = f"{r.berkas}:{r.baris} {r.fungsi}"
    return h


def periksa(k: D.Keadaan, dasar: Optional[Dict[str, str]] = None) -> Hasil:
    mesin = yatim(k.rute_kode, k.layar, dari_server(k.srv), k.alat, k.luar, kode_server(k.srv)); kini = {}
    orang = {q for q, r in k.rute.items() if r["kelas"] == "tanpa_pemakai" and q in k.simpan and q not in k.luar} - set(mesin)
    for q in [*mesin, *sorted(orang)]:
        r = k.simpan[q]; i = next((i for i in k.rute.get(q, {}).get("pekerjaan", ()) if i in k.kerja), "")
        kini[q] = Masalah(f"{q} menerima simpanan tetapi tidak dipanggil layar, alat, atau server mana pun.", f"{r.berkas}:{r.baris} {r.fungsi}",
                          f"{k.kerja[i]['nama']}: {k.pintu_resmi(i)}" if i else "",
                          "Hubungkan ke tombolnya di perubahan ini, atau hapus alamatnya. Kalau yang memanggil pihak luar (alat, webhook), tulis siapa dan buktinya di "
                          f"{D.BUKU}/pemakai_luar.json.", catat=f"{r.modul}.{r.fungsi}")
    buta = sum(not u for _, _, _, u in k.layar.panggilan())
    tutup = {D.polos(q): (q, jalan) for q, jalan in D.ditutup(k.srv).items()}
    hidup = [Masalah(f"{r.kunci} sudah ditutup tetapi rutenya hidup lagi.", f"{r.berkas}:{r.baris} {r.fungsi}", tutup[D.polos(r.kunci)][1],
                     "Hapus rutenya dan pakai jalan penggantinya. Bila memang harus dibuka lagi, tanya pemilik, lalu cabut barisnya dari backend/alamat_ditutup.py dan daftarkan "
                     f"alamatnya di {D.BUKU}/rute.json.") for r in k.srv.rute() if D.polos(r.kunci) in tutup]
    return Hasil("INV-PINTU-02", "tidak ada alamat simpan tanpa pemakai (cara lama yang masih hidup)",
                 [Bagian("alamat_yatim", kini, "Alamat simpan tanpa pemakai saat dipasang (cara lama). Hanya boleh menyusut.", dasar)], len(k.simpan),
                 [f"{len(k.simpan)} alamat simpan · {len(k.layar.teks)} berkas layar · {len(k.luar)} dipakai pihak luar · {buta} panggilan layar yang alamatnya tidak terbaca",
                  f"tanpa pemakai: {len(kini)} = ditemukan mesin {len(mesin)} + hanya dipastikan orang {len(orang)} · ditutup beserta penggantinya: {len(tutup)}"], hidup)


def uji_diri() -> int:
    asal = {"routers/a.py": 'from fastapi import APIRouter\nrouter = APIRouter(prefix="/api")\n'
                    + "".join(f'@router.{m}("{p}")\nasync def f{i}():\n    """lihat /lama/{{id}}/simpan"""\n' for i, (m, p) in enumerate(
                        [("post", "/dok/{id}/klaim/putus"), ("post", "/dok/{id}/hapus-semua"), ("post", "/a"), ("get", "/a"), ("post", "/lama/{id}/simpan"), ("post", "/kas/{id}/approve"), ("patch", "/b/{id}"), ("get", "/b/{id}"), ("post", "/alat/{id}/mulai"), ("post", "/hook"), ("post", "/retur-kilat")])),
                    "services/q.py": 'JENIS = "retur_kilat"\ndef antre(i):\n    return {"path": f"/kas/{i}/approve"}\n'}; srv = D.Server(asal)
    layar = {"A.jsx": 'axios.post(`${API}/a`, x); axios.get(`${API}/b/${id}`); const s = "/b/{id}";',
             "Umum.jsx": "export const kirim = (alamat, b) => axios.post(`${alamat}`, b);",
             "features/d/D.jsx": 'const post = (p, b) => axios.post(`${API}/dok/${id}/${p}`, b); post("klaim/putus", {});',
             "features/d/dApi.js": "export const hapus = (id) =>\n  axios.post(`${API}/dok/${id}/hapus-semua`);\n"}
    srv_tutup = D.Server({**asal, "alamat_ditutup.py": '_PENGGANTI: dict = {"Simpan lewat Form dokumen.": ("POST /api/lama/{dok}/simpan", "POST /api/sudah/hilang")}\n'})
    k = lambda **x: D.Keadaan(srv_tutup if x.pop("tutup", False) else srv, D.Layar({**layar, **x.pop("layar", {})}), {"pemakai_luar": {"POST /api/hook": "bank"}, "rute": x.pop("rute", {}), "pekerjaan": x.pop("kerja", {})},  # noqa: E731
                              {"c72": 'val u = "/alat/" + id + "/mulai"'})
    dapat = set(periksa(k(), {}).bagian[0].kini); lama = "POST /api/lama/{id}/simpan"
    kerja = {"dok.simpan": {"nama": "Menyimpan dokumen", "pintu_resmi": "Form dokumen", "rute_resmi": ["POST /api/a"], "pintu": []}}
    pesan = str(periksa(k(rute={lama: {"kelas": "pintu", "pekerjaan": ["dok.simpan"]}}, kerja=kerja), {"PATCH /api/b/{id}": "", "POST /api/dok/{id}/hapus-semua": "", "POST /api/retur-kilat": ""}).baru[0])
    return D.uji("INV-PINTU-02", "alamat simpan tanpa pemakai (merah dan hijau)", [
        ("cara lama tanpa pemakai tertangkap, walau disebut di uraian", lama in dapat, True),
        ("ubah yang alamatnya hanya dibaca layar tertangkap", "PATCH /api/b/{id}" in dapat, True),
        ("dipanggil hanya dari pembantu kirim yang tidak dipakai siapa pun = yatim", "POST /api/dok/{id}/hapus-semua" in dapat, True),
        ("dipanggil layar, dikirim server, dipakai alat, pihak luar, dan ekor alamat yang dititipkan tidak dituduh", len(dapat), 4),
        ("nama alamat yang kebetulan sama dengan kata di server tidak membebaskannya", "POST /api/retur-kilat" in dapat, True),
        ("yang sudah tercatat tidak menahan, walau nama isiannya berganti", periksa(k(), {q.replace("{id}", "{x}"): "" for q in dapat}).baru, []),
        ("yang baru menahan dan menyebut pintu resminya", all(x in pesan for x in (lama, "Form dokumen (POST /api/a)", "hapus alamatnya")), True),
        ("sesudah dihubungkan ke tombol menjadi hijau", lama in periksa(k(layar={"Z.jsx": "moneyPost(`${API}/lama/${id}/simpan`, b, k);"}), {}).bagian[0].kini, False),
        ("alamat yang sudah ditutup lalu hidup lagi menahan, dan menyebut penggantinya", [str(m) for m in periksa(k(tutup=True), {q: "" for q in dapat}).baru][0].count("lewat Form dokumen"), 1),
        ("alamat yang ditutup dan rutenya memang sudah tidak ada tidak menahan", len(periksa(k(tutup=True), {q: "" for q in dapat}).baru), 1),
        ("yang dipastikan orang tetap dihitung", "POST /api/a" in periksa(k(rute={"POST /api/a": {"kelas": "tanpa_pemakai", "pekerjaan": []}}), {}).bagian[0].kini, True)])


if __name__ == "__main__":
    D.utama(periksa, uji_diri)
