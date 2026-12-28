#!/usr/bin/env python3
"""INV-GUDANG-MENU-01 (GUDANG-1; T-41, T-36, U08) — menu Gudang & Logistik menurut gudang, dan harga pokok bukan urusan gudang.

1. Setiap layar di grup menu Gudang & Logistik (`navStructure.js` + `hubTabs.js`) memuat saringan PT pemilik bersama
   (`components/SaringanPt.jsx`), atau tertulis di `TANPA_SARINGAN` beserta alasannya. Alasan yang basi (layarnya sudah punya saringan,
   atau tidak ada lagi di menu) juga merah.
2. Layar itu tidak membuat pemilih PT sendiri (`selectedEntity` dikirim sebagai parameter permintaan): PT hanya lewat kepala
   permintaan (`hooks/useMenuGudang.js`), supaya layar, unduhan, dan server memakai satu saringan.
3. Tidak ada isian harga pokok di layar gudang (`unit_cost` di kotak isian `features/wms`, `features/inventory`, `features/mobile`).
4. Harga pokok roll yang masih kosong hanya diisi dari `services/harga_pokok_roll.py`: berkas server lain yang menulis
   `"cost_missing": False` harus tertulis di `PENULIS_LAIN` beserta alasannya.
5. Saringan gudang di layar itu hanya lewat `components/SaringanGudang.jsx` (hilang bila bilah atas sudah menunjuk satu gudang): pilihan
   "Semua gudang" yang ditulis sendiri merah, kecuali di `PILIHAN_GUDANG_LAIN` beserta alasannya.
6. Keadaan stok ("Habis", "Tertahan", …) hanya dari server: layar gudang tidak menghitungnya dari `available_qty`.
7. Daftar unduhan yang boleh memuat semua PT di satu gudang disebut satu per satu (`lingkup_gudang.UNDUHAN_GUDANG`): setiap daftar yang
   diunduh layar gudang ada di sana, dan isinya hanya daftar kelompok gudang/logistik yang terdaftar di Pusat Export. Daftar baru
   tertutup sampai didaftarkan.

    python scripts/guardrails/verify_menu_gudang.py [--self-test]
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Callable, Dict, List, Set

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "frontend/src"
BE = ROOT / "backend"

TANPA_SARINGAN: Dict[str, str] = {
    "md-warehouses": "daftar gedung, bukan barang; gedung khusus satu PT ditandai di barisnya sendiri",
}
PENULIS_LAIN: Dict[str, str] = {
    "services/interco_service.py": "roll berpindah PT dengan harga antar-PT yang dijurnal di transaksinya",
    "services/interco_return_service.py": "roll kembali ke PT penjual dengan harga perolehannya, dijurnal di returnya",
}
PILIHAN_GUDANG_LAIN: Dict[str, str] = {
    "features/wms/warehouses/WarehouseMasterView.jsx": "jenis daftar gedung (semua atau milik satu PT), bukan saringan isi gudang",
}

Baca = Callable[[str], str]


def _baca(rel: str) -> str:
    p = SRC / rel
    return p.read_text(encoding="utf-8") if p.exists() else ""


def layar_gudang(baca: Baca = _baca) -> List[str]:
    """Id layar di grup menu gudang: butir menunya, atau semua tab hubnya."""
    nav, hub = baca("config/navStructure.js"), baca("config/hubTabs.js")
    blok = nav[nav.index('groupId: "gudang"'):]
    blok = blok[:blok.index("\n  },")]
    out: List[str] = []
    for baris in blok.splitlines():
        m = re.search(r'\{\s*id:\s*"([\w-]+)"', baris)
        if not m or baris.strip().startswith("//"):
            continue
        h = re.search(r'hub:\s*"([\w-]+)"', baris)
        v = re.search(r'view:\s*"([\w-]+)"', baris)
        if h:
            isi = re.search(r'"' + re.escape(h.group(1)) + r'":\s*\[(.*?)\n  \]', hub, re.S)
            out += [t.group(1) for t in re.finditer(r'^\s*\{\s*view:\s*"([\w-]+)"', isi.group(1) if isi else "", re.M)]
        else:
            out.append(v.group(1) if v else m.group(1))
    return list(dict.fromkeys(out))


def berkas_layar(baca: Baca = _baca) -> Dict[str, Set[str]]:
    """Layar → berkas komponennya (dari `AppViewRouter.jsx` + `appViewImports.js`)."""
    router, imp = baca("AppViewRouter.jsx"), baca("appViewImports.js")
    peta = dict(re.findall(r'const\s+(\w+)\s*=\s*lazy\(\(\)\s*=>\s*import\("\./([^"]+)"', router + "\n" + imp))
    peta.update(re.findall(r'import\s+(\w+)\s+from\s+"\./([^"]+)"', router))
    out: Dict[str, Set[str]] = {}
    cabang = list(re.finditer(r'activeView\s*===\s*"([\w-]+)"', router))
    for i, m in enumerate(cabang):
        akhir = cabang[i + 1].start() if i + 1 < len(cabang) else len(router)
        for komp in re.findall(r"<([A-Z]\w+)", router[m.end():min(akhir, m.end() + 1200)]):
            if komp in peta:
                out.setdefault(m.group(1), set()).add(peta[komp])
    return out


def _isi_penuh(rel: str, baca: Baca, dalam: int = 3) -> Dict[str, str]:
    """Isi komponen beserta berkas `features/` yang dipakainya (sampai `dalam` tingkat)."""
    out: Dict[str, str] = {}
    antre = [(rel, 0)]
    while antre:
        r, d = antre.pop()
        for akhiran in ("", ".jsx", ".js"):
            isi = baca(r + akhiran)
            if isi:
                break
        else:
            continue
        if r + akhiran in out:
            continue
        out[r + akhiran] = isi
        if d >= dalam:
            continue
        for m in re.finditer(r'(?:from|import\()\s*"(\.[^"]+)"', isi):
            bagian = (Path(r).parent / m.group(1)).as_posix()
            potong: List[str] = []
            for x in bagian.split("/"):
                if x == "..":
                    potong = potong[:-1]
                elif x != ".":
                    potong.append(x)
            if potong and potong[0] == "features":
                antre.append(("/".join(potong), d + 1))
    return out


def periksa_layar(baca: Baca = _baca, tanpa: Dict[str, str] = TANPA_SARINGAN) -> List[str]:
    salah, peta, menu = [], berkas_layar(baca), layar_gudang(baca)
    for v in menu:
        isi = {}
        for rel in peta.get(v, ()):
            isi.update(_isi_penuh(rel, baca))
        if not isi:
            salah.append(f"{v}: komponennya tidak ditemukan di AppViewRouter.jsx")
            continue
        punya = any("<SaringanPt" in t for t in isi.values())
        if not punya and v not in tanpa:
            salah.append(f"{v}: layar di menu Gudang & Logistik tanpa <SaringanPt /> (PT pemilik barang harus bisa disaring)")
        if punya and v in tanpa:
            salah.append(f"{v}: sudah punya <SaringanPt />, hapus dari TANPA_SARINGAN")
    salah += [f"{v}: tertulis di TANPA_SARINGAN tetapi tidak ada di menu gudang" for v in tanpa if v not in menu]
    return salah


_PARAM_PT = re.compile(r"entity_id:\s*selectedEntity\b|entity_id=\$\{(?:encodeURIComponent\()?selectedEntity")


def periksa_param_pt(baca: Baca = _baca) -> List[str]:
    salah, peta = [], berkas_layar(baca)
    for v in layar_gudang(baca):
        for rel in peta.get(v, ()):
            for nama, isi in _isi_penuh(rel, baca).items():
                for i, baris in enumerate(isi.splitlines(), start=1):
                    if _PARAM_PT.search(baris) and "get(" in baris:
                        salah.append(f"{nama}:{i}: PT dikirim sebagai parameter dari layar gudang; kepala permintaannya sudah memuatnya")
    return sorted(set(salah))


def periksa_saringan_gudang(baca: Baca = _baca, lain: Dict[str, str] = PILIHAN_GUDANG_LAIN) -> List[str]:
    peta = berkas_layar(baca)
    menulis = {n for v in layar_gudang(baca) for rel in peta.get(v, ()) for n, isi in _isi_penuh(rel, baca).items()
               if re.search(r"""(?:label:|allLabel=|",)\s*["'`]Semua gudang["'`]""", isi, re.I)}
    salah = [f"{n}: pilihan \"Semua gudang\" ditulis sendiri; pakai <SaringanGudang />" for n in sorted(menulis) if n not in lain]
    return salah + [f"{n}: tertulis di PILIHAN_GUDANG_LAIN tetapi tidak menulisnya lagi" for n in lain if n not in menulis]


_HITUNG_KEADAAN = re.compile(r"available_qty[^\n]{0,40}(?:<=|===?)\s*0[^\n]{0,60}(?:habis|empty)", re.I)


def periksa_keadaan(berkas: Dict[str, str]) -> List[str]:
    return [f"{n}: keadaan stok dihitung di layar; pakai `state` dari server dan <LencanaStok />"
            for n, isi in sorted(berkas.items()) if _HITUNG_KEADAAN.search(isi)]


KELOMPOK_UNDUHAN = {"Gudang & Logistik", "Gudang", "Logistik"}


def periksa_unduhan(layar: Dict[str, str], registri: str, lingkup: str) -> List[str]:
    m = re.search(r"UNDUHAN_GUDANG\s*=\s*frozenset\(\{(.*?)\}\)", lingkup, re.S)
    boleh = set(re.findall(r'"([a-z_]+)"', m.group(1))) if m else set()
    kelompok = dict(re.findall(r'"id":\s*"([a-z_]+)",\s*"label":\s*"[^"]*",\s*"group":\s*"([^"]+)"', registri))
    kelompok.update(re.findall(r'\bS\(\s*"([a-z_]+)",\s*"[^"]*",\s*"([^"]+)"', registri))
    salah = [f"unduhan {d}: kelompoknya {kelompok.get(d, 'tidak ada di Pusat Export')}, bukan daftar gudang" for d in sorted(boleh)
             if kelompok.get(d) not in KELOMPOK_UNDUHAN]
    for n, isi in sorted(layar.items()):
        for d in re.findall(r'dataset(?:=|:\s*)"([a-z_]+)"', isi):
            if d not in boleh and kelompok.get(d) in KELOMPOK_UNDUHAN:
                salah.append(f"{n}: mengunduh {d}, tetapi belum didaftarkan di lingkup_gudang.UNDUHAN_GUDANG (isinya hanya satu PT)")
    return salah


_ISIAN_HPP = re.compile(r"<(?:MoneyInput|DecimalInput|input)\b[^>]*unit_cost", re.S)


def periksa_isian_hpp(berkas: Dict[str, str]) -> List[str]:
    return [f"{n}: isian harga pokok di layar gudang; harga pokok diisi Keuangan (Buku Besar › Harga Pokok Stok)"
            for n, isi in sorted(berkas.items()) if _ISIAN_HPP.search(isi)]


def periksa_penulis(berkas: Dict[str, str], lain: Dict[str, str] = PENULIS_LAIN) -> List[str]:
    menulis = {n for n, isi in berkas.items() if re.search(r'"cost_missing":\s*False', isi)}
    salah = [f"{n}: mengisi harga pokok roll yang kosong di luar services/harga_pokok_roll.py" for n in sorted(menulis)
             if n != "services/harga_pokok_roll.py" and n not in lain]
    return salah + [f"{n}: tertulis di PENULIS_LAIN tetapi tidak menulisnya lagi" for n in lain if n not in menulis]


def _layar_gudang_semua() -> Dict[str, str]:
    return {str(p.relative_to(SRC)): p.read_text(encoding="utf-8") for d in ("features/wms", "features/inventory", "features/mobile")
            for p in (SRC / d).rglob("*.jsx") if "__tests__" not in p.parts}


def _server() -> Dict[str, str]:
    return {str(p.relative_to(BE)): p.read_text(encoding="utf-8") for d in ("services", "routers") for p in (BE / d).glob("*.py")}


def self_test() -> int:
    nav = 'groupId: "gudang",\n items: [\n { id: "h", hub: "h" },\n { id: "v2", view: "v2" },\n // { id: "mati" },\n ],\n  },\n'
    dasar = {"config/navStructure.js": nav, "config/hubTabs.js": '  "h": [\n    { view: "v1", label: "x" },\n  ],\n',
             "AppViewRouter.jsx": '{activeView === "v1" && <Aa />}\n{activeView === "v2" && <Bb />}',
             "appViewImports.js": 'const Aa = lazy(() => import("./features/wms/A"));\nconst Bb = lazy(() => import("./features/wms/B"));',
             "features/wms/A.jsx": 'import P from "./P";', "features/wms/P.jsx": "<SaringanPt />", "features/wms/B.jsx": "<SaringanPt />"}

    def b(**ubah):
        d = {**dasar, **{k.replace("__", "/"): v for k, v in ubah.items()}}
        return lambda rel: d.get(rel, "")
    tanpa_b = {**dasar, "features/wms/B.jsx": "x"}
    kasus = [
        ("menu dan tab hub terbaca", layar_gudang(b()) == ["v1", "v2"]),
        ("saringan di berkas anak dihitung", periksa_layar(b(), {}) == []),
        ("layar tanpa saringan merah", len(periksa_layar(lambda r: tanpa_b.get(r, ""), {})) == 1),
        ("layar tanpa saringan beralasan hijau", periksa_layar(lambda r: tanpa_b.get(r, ""), {"v2": "alasan"}) == []),
        ("alasan basi merah", len(periksa_layar(b(), {"v2": "alasan"})) == 1),
        ("alasan untuk layar yang tidak ada merah", len(periksa_layar(b(), {"v9": "alasan"})) == 1),
        ("PT sebagai parameter merah", len(periksa_param_pt(lambda r: {**dasar, "features/wms/B.jsx": 'axios.get(u, { params: { entity_id: selectedEntity } })'}.get(r, ""))) == 1),
        ("isian harga pokok merah", len(periksa_isian_hpp({"a.jsx": "<MoneyInput value={b.unit_cost} />"})) == 1),
        ("menampilkan nilai bukan isian", periksa_isian_hpp({"a.jsx": "{formatCurrency(r.unit_cost)}"}) == []),
        ("penulis lain merah", len(periksa_penulis({"services/x.py": '{"cost_missing": False}'}, {})) == 1),
        ("pintunya sendiri hijau", periksa_penulis({"services/harga_pokok_roll.py": '{"cost_missing": False}'}, {}) == []),
        ("saringan gudang sendiri merah", len(periksa_saringan_gudang(lambda r: {**dasar, "features/wms/P.jsx": '{ key: "", label: "Semua gudang" }'}.get(r, ""), {})) == 1),
        ("saringan gudang bersama hijau", periksa_saringan_gudang(b(), {}) == []),
        ("alasan pilihan gudang basi merah", len(periksa_saringan_gudang(b(), {"features/wms/P.jsx": "alasan"})) == 1),
        ("keadaan dihitung di layar merah", len(periksa_keadaan({"a.jsx": 'if (Number(b.available_qty) <= 0) return "empty";'})) == 1),
        ("unduhan penjualan di daftar gudang merah", len(periksa_unduhan({}, '"id": "so", "label": "x", "group": "Penjualan"', 'UNDUHAN_GUDANG = frozenset({"so"})')) == 1),
        ("unduhan layar gudang belum terdaftar merah", len(periksa_unduhan({"a.jsx": '<Unduh dataset="lot" />'}, 'S("lot", "x", "Gudang", 1)', "UNDUHAN_GUDANG = frozenset({})")) == 1),
        ("unduhan terdaftar hijau", periksa_unduhan({"a.jsx": 'dataset: "lot"'}, 'S("lot", "x", "Gudang", 1)', 'UNDUHAN_GUDANG = frozenset({"lot"})') == []),
        ("penulis basi merah", len(periksa_penulis({"services/x.py": ""}, {"services/x.py": "alasan"})) == 1),
    ]
    gagal = [n for n, ok in kasus if not ok]
    print(f"self-test menu gudang: {len(kasus) - len(gagal)}/{len(kasus)} lulus" + (f"; gagal: {', '.join(gagal)}" if gagal else ""))
    return 1 if gagal else 0


def _berkas_menu(baca: Baca = _baca) -> Dict[str, str]:
    peta = berkas_layar(baca)
    return {n: isi for v in layar_gudang(baca) for rel in peta.get(v, ()) for n, isi in _isi_penuh(rel, baca).items()}


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    salah = periksa_layar() + periksa_param_pt() + periksa_saringan_gudang() + periksa_keadaan(_layar_gudang_semua()) + periksa_isian_hpp(_layar_gudang_semua()) + periksa_penulis(_server()) \
        + periksa_unduhan(_berkas_menu(), "\n".join(isi for n, isi in _server().items() if n.startswith("services/export_registry")),
                          (BE / "services/lingkup_gudang.py").read_text(encoding="utf-8"))
    for s in salah:
        print("  ✗", s)
    print(f"{'MERAH' if salah else 'HIJAU'} · INV-GUDANG-MENU-01 · {len(layar_gudang())} layar menu gudang, {len(TANPA_SARINGAN)} tanpa saringan beralasan")
    return 1 if salah else 0


if __name__ == "__main__":
    sys.exit(main())
