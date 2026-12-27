#!/usr/bin/env python3
"""INV-MASUK-01 — akun contoh tidak tampil dan sandinya tidak ikut ke berkas layar yang dipasang.

Sampai Des 2026 layar masuk terisi sendiri akun admin contoh beserta sandinya, menampilkan enam tombol masuk cepat, dan menulis
sandinya di layar. Semuanya ikut ke versi yang dipasang. Sekarang satu penanda, `REACT_APP_KN_DEMO_DATA` (nama sama dengan
`KN_DEMO_DATA` di server), bawaannya MATI dan dibaca saat layar dibangun.

Yang diperiksa (statik, tanpa server):
  A. sandi contoh (dibaca dari `backend/scripts/demo_api.py`) hanya tertulis di `frontend/src/config/akunContoh.js`;
  B. berkas itu hanya dimuat `components/LoginScreen.jsx`, lewat `process.env.REACT_APP_KN_DEMO_DATA === "true" ? require(...) : null`
     (bukan `import`, yang selalu ikut ke hasil build), dan isian email serta sandinya mulai kosong;
  C. `craco.config.js` memberi nilai mati bila penandanya tidak diisi, dan jalur pasang (`deploy/`) tidak menyalakannya;
  D. folder hasil build (`frontend/build`, atau `--build <folder>`) tidak memuat sandi itu. Nilainya tidak pernah dicetak. Build pengembang
     yang penandanya sengaja menyala dilewati: `craco.config.js` menaruh `akun-contoh.txt` di dalamnya. Tandanya dari penanda, bukan dari
     berkas akunnya, jadi sandi yang ikut tanpa penanda tetap merah.

    python scripts/guardrails/verify_akun_contoh.py [--build <folder>]
    python scripts/guardrails/verify_akun_contoh.py --self-test
"""
import re
import sys
from pathlib import Path
from typing import Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, FRONTEND, ROOT, Guard, B, G, R, X  # noqa: E402

PENANDA, TANDA_BUILD = "REACT_APP_KN_DEMO_DATA", "akun-contoh.txt"
AKUN, LAYAR = "config/akunContoh.js", "components/LoginScreen.jsx"
MUAT = re.compile(r'process\.env\.' + PENANDA + r'\s*===\s*"true"\s*\?\s*require\("[^"]*akunContoh"\)\s*:\s*null')
MATI = re.compile(r'process\.env\.' + PENANDA + r'\s*===\s*undefined[\s\S]{0,200}?"process\.env\.' + PENANDA + r'":\s*JSON\.stringify\("false"\)')
NYALA = re.compile(PENANDA + r'\s*[=:]\s*["\']?(?!false\b|["\']|\s|$)\S', re.I)


def sandi_contoh() -> str:
    return re.search(r'^DEMO_PASSWORD = "([^"]+)"', (BACKEND / "scripts" / "demo_api.py").read_text(encoding="utf-8"), re.M).group(1)


def periksa_kode(berkas: Dict[str, str], craco: str, pasang: Dict[str, str], sandi: str) -> List[str]:
    out: List[str] = []
    for rel, isi in berkas.items():
        if sandi in isi and rel != AKUN:
            out.append(f"{rel} — memuat sandi akun contoh. Satu-satunya tempatnya `{AKUN}`.")
        if rel not in (AKUN, LAYAR) and "/__tests__/" not in f"/{rel}" and re.search(r'["\'][^"\']*akunContoh["\']', isi):
            out.append(f"{rel} — memuat `akunContoh`. Hanya layar masuk yang boleh, lewat penanda.")
    layar = berkas.get(LAYAR, "")
    if len(re.findall(r"akunContoh[\"']", layar)) != 1 or not MUAT.search(layar):
        out.append(f"{LAYAR} — `akunContoh` harus dimuat lewat `process.env.{PENANDA} === \"true\" ? require(…) : null` (tanpa `import`).")
    for nama in ("email", "password"):
        if not re.search(r"\[\s*" + nama + r"\s*,\s*\w+\s*\]\s*=\s*useState\(\"\"\)", layar):
            out.append(f"{LAYAR} — isian {nama} tidak mulai kosong.")
    if not MATI.search(craco):
        out.append(f"craco.config.js — `{PENANDA}` yang tidak diisi harus bernilai \"false\" saat build, supaya cabang akun contoh dibuang.")
    if not re.search(r'process\.env\.' + PENANDA + r'\s*===\s*"true"\)[\s\S]{0,900}?emitAsset\("' + re.escape(TANDA_BUILD) + '"', craco):
        out.append(f"craco.config.js — build yang penandanya menyala harus diberi tanda `{TANDA_BUILD}`.")
    out += [f"{rel} — menyalakan `{PENANDA}` di jalur pasang." for rel, isi in pasang.items() if NYALA.search(isi)]
    return out


def periksa_build(folder: Path, sandi: str) -> List[str]:
    if (folder / TANDA_BUILD).is_file():
        return []
    kunci = sandi.encode()
    return [f"{p.relative_to(folder)} — hasil build memuat sandi akun contoh padahal penanda `{PENANDA}` tidak menyala."
            for p in sorted(folder.rglob("*")) if p.is_file() and kunci in p.read_bytes()]


def _teks(akar: Path, pola: str = "*") -> Dict[str, str]:
    return {str(p.relative_to(akar)).replace("\\", "/"): p.read_text(encoding="utf-8", errors="ignore")
            for p in sorted(akar.rglob(pola)) if p.is_file() and p.suffix in (".js", ".jsx", ".html", ".json", ".css", ".yml", ".yaml", ".sh", ".conf", "")
            or p.is_file() and "Dockerfile" in p.name}


def scan(build: List[Path]) -> Guard:
    g = Guard("INV-MASUK-01", "akun contoh hanya lewat penanda, sandinya tidak ikut ke versi yang dipasang")
    sandi = sandi_contoh()
    layar = {**_teks(FRONTEND / "src"), **{f"public/{k}": v for k, v in _teks(FRONTEND / "public").items()}}
    pasang = {f"deploy/{k}": v for k, v in _teks(ROOT / "deploy").items() if not k.endswith(".dev")}
    for v in periksa_kode(layar, (FRONTEND / "craco.config.js").read_text(encoding="utf-8"), pasang, sandi):
        g.add(v)
    g.bump(len(layar) + len(pasang) + 1)
    for folder in build:
        for v in periksa_build(folder, sandi):
            g.add(v)
        g.bump(sum(1 for p in folder.rglob("*") if p.is_file()))
        print(f"  hasil build diperiksa: {folder}" if not (folder / TANDA_BUILD).is_file()
              else f"  hasil build dilewati: {folder} dibangun untuk pengembangan (penanda menyala). Jangan dipasang.")
    if not build:
        print("  hasil build: tidak ada `frontend/build`, dilewati (pakai --build <folder>)")
    return g


def self_test() -> int:
    s = "SandiUji-1"
    layar = ('const contoh = process.env.REACT_APP_KN_DEMO_DATA === "true" ? require("../config/akunContoh") : null;\n'
             'const [email, setEmail] = useState("");\nconst [password, setPassword] = useState("");')
    craco = ('if (process.env.REACT_APP_KN_DEMO_DATA === undefined) { webpackConfig.plugins.push(new DefinePlugin('
             '{ "process.env.REACT_APP_KN_DEMO_DATA": JSON.stringify("false") })); } else if (process.env.REACT_APP_KN_DEMO_DATA === "true") '
             '{ x.emitAsset("akun-contoh.txt", y); }')
    dasar = {AKUN: f'export const DEMO_PASSWORD = "{s}";', LAYAR: layar}
    pasang = {"deploy/docker-compose.yml": "REACT_APP_BACKEND_URL: https://x"}
    n = lambda b=None, c=craco, p=None: len(periksa_kode({**dasar, **(b or {})}, c, p or pasang, s))  # noqa: E731
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        (Path(t) / "main.js").write_text("var a=1")
        bersih = periksa_build(Path(t), s)
        (Path(t) / "main.js").write_text(f'var a="{s}"')
        bocor = periksa_build(Path(t), s)
        (Path(t) / TANDA_BUILD).write_text("x")
        sengaja = periksa_build(Path(t), s)
    kasus = [
        ("bentuk yang benar → hijau", n() == 0),
        ("sandi tertulis di layar lain → MERAH", n({"features/x/A.jsx": f'const p = "{s}"'}) == 1),
        ("akunContoh diimpor layar lain → MERAH", n({"features/x/A.jsx": 'import { AKUN_CONTOH } from "../../config/akunContoh"'}) == 1),
        ("layar masuk memakai `import` → MERAH", n({LAYAR: layar.replace('process.env.REACT_APP_KN_DEMO_DATA === "true" ? require("../config/akunContoh") : null',
                                                                      'x') + '\nimport * as c from "../config/akunContoh";'}) == 1),
        ("isian email terisi sendiri → MERAH", n({LAYAR: layar.replace('setEmail] = useState("")', 'setEmail] = useState("admin@x")')}) == 1),
        ("isian sandi terisi sendiri → MERAH", n({LAYAR: layar.replace('setPassword] = useState("")', "setPassword] = useState(contoh.P)")}) == 1),
        ("build tanpa nilai bawaan mati → MERAH", n(c="module.exports = {}") == 2),
        ("build menyala tanpa ditandai → MERAH", n(c=craco.replace("emitAsset", "lain")) == 1),
        ("hasil build pengembang yang bertanda → hijau", sengaja == []),
        ("deploy menyalakan penanda → MERAH", n(p={"deploy/docker-compose.yml": 'REACT_APP_KN_DEMO_DATA: "true"'}) == 1),
        ("deploy menulis penanda mati → hijau", n(p={"deploy/docker-compose.yml": 'REACT_APP_KN_DEMO_DATA: "false"'}) == 0),
        ("hasil build bersih → hijau, memuat sandi → MERAH", bersih == [] and len(bocor) == 1),
        ("pesan pelanggaran tidak mencetak sandinya", not any(s in v for v in bocor + periksa_kode({**dasar, "a.jsx": s}, craco, pasang, s))),
        ("kode nyata saat ini HIJAU", not scan([]).violations),
    ]
    gagal = sum(1 for _, ok in kasus if not ok)
    print(f"{B}== SELF-TEST INV-MASUK-01 =={X}")
    for nama, ok in kasus:
        print(f"  [{G + 'PASS' + X if ok else R + 'FAIL' + X}] {nama}")
    return gagal


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        raise SystemExit(1 if self_test() else 0)
    folder = [Path(sys.argv[i + 1]) for i, a in enumerate(sys.argv[:-1]) if a == "--build"]
    if not folder and (FRONTEND / "build").is_dir():
        folder = [FRONTEND / "build"]
    raise SystemExit(scan(folder).finish())
