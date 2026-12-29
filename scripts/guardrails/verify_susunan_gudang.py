#!/usr/bin/env python3
"""INV-RAK-01 (GUDANG-2; T-40) — susunan gudang dan letak roll tidak saling menimpa, dan layarnya satu bentuk.

1. Susunan (`warehouses.zones`) gudang yang sudah ada hanya ditulis di `PENULIS_SUSUNAN`, dan setiap penulisnya menaikkan `zones_rev`. Tanpa itu dua orang yang
   mengubah susunan bersamaan saling menghapus rak.
2. `location_service` menulis susunan dengan syarat nomor yang dilihatnya, mengunci rak yang dihapus atau diganti kodenya, dan membaca ulang susunannya di dalam
   kunci saat menaruh roll. Roll yang sedang dipindah gudang ditolak. Kode rak di roll disamakan sesudah susunannya tersimpan (`selaraskan_kode_rak`):
   jejaknya ditulis dulu, dan tandanya dipasang hanya bila bedanya sudah nol.
   Jendela yang mengubah bagian yang sudah ada mengirim keadaan saat ia dibuka (`awal`), jadi menekan Simpan dua kali tidak menimpa ubahan orang lain.
3. Lokasi Rak: paling banyak empat tab, tanpa kartu angka yang mengulang isinya, dan tanpa pemilih gudang sendiri (gudangnya di bilah atas).
4. Alamat rak = BARIS dan NOMOR RAK (pemilik, 28 Des 2026); tingkat dan kotak hanya di rak yang memang dibagi. "zona", "bin", "lemari", dan "level" tidak
   ditulis di teks yang dibaca orang.

    python scripts/guardrails/verify_susunan_gudang.py [--self-test]
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import B, G, Guard, R, X  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
BE, SRC = ROOT / "backend", ROOT / "frontend/src"
PINTU = "services/location_service.py"
LAYAR = "features/wms/LocationPutawayView.jsx"
MAP = "features/wms/location"
PENULIS_SUSUNAN = {PINTU: "pintunya", "services/kategori_rujukan.py": "kategori barang diganti nama, jadi aturan isi rak ikut diganti"}
TULIS = re.compile(r"[\"']\$set[\"']\s*:\s*\{[^{}]*[\"']zones[\"']|\b(?:setel|upd|sets?|patch|data|update)\[[\"']zones[\"']\]\s*=")
SYARAT = {
    r'"zones_rev":\s*kini': "susunan ditulis tanpa memeriksa nomor yang dilihat pengirimnya",
    r"for bid in removed \+ ganti:[^\n]*\n\s*await pr\.acquire_bin_lock\(bid": "rak yang dihapus atau diganti kodenya tidak dikunci terhadap roll yang sedang ditaruh",
    r"release_bin_lock\(bid\)\n\s*await selaraskan_kode_rak\(": "kode rak yang diganti tidak disamakan di rollnya",
    r"location_migrations\.insert_many\([^\n]*\n\s*diubah \+= await _ganti_kode\(": "kode rak di roll diganti sebelum jejaknya ditulis",
    r"if not beda:\n[^\n]*\"kode_rak_rev\": rev": "tanda selaras dipasang tanpa menghitung ulang bedanya",
    r"acquire_bin_lock\(bin_id[^\n]*\n(?:(?!release_bin_lock)[\s\S])*?db\.warehouses\.find_one": "susunannya tidak dibaca ulang di dalam kunci saat menaruh roll",
    r'gerak\.get\("id"\)': "roll yang sedang dipindah gudang bisa ditaruh",
}
SENTUH = re.compile(r"\{[^{}]*\bsentuh:[^\n]*")
KATA = re.compile(r"(?<![\w./-])(?:[Bb]in|[Ll]emari|[Ll]evel|[Zz]ona)(?:nya)?(?![\w./-])")


def tanpa_komentar(kode: str) -> str:
    return re.sub(r"/\*[\s\S]*?\*/|(?<![:\"'`])//[^\n]*", "", kode)


def teks_layar(kode: str) -> List[str]:
    """Teks yang dibaca orang: kalimat di dalam kutip (berspasi, atau satu kata berhuruf besar) dan teks di antara tag."""
    kode = tanpa_komentar(kode)
    kode = re.sub(r"^import .*$|\b(?:className|data-testid|testId|key)=(?:\"[^\"]*\"|\{[^{}]*\})", "", kode, flags=re.M)
    lagi = None
    while lagi != kode:
        lagi, kode = kode, re.sub(r"\$\{[^{}]*\}", "·", kode)
    kutip = [m.group(2) for m in re.finditer(r"([\"'`])((?:(?!\1)[^\\\n])*)\1", kode)]
    return [t for t in kutip if " " in t.strip() or t[:1].isupper()] + re.findall(r">([^<>{}=;()]*[A-Za-z][^<>{}=;()]*)<", kode)


def periksa_server(berkas: Dict[str, str]) -> List[str]:
    out = []
    for rel, isi in berkas.items():
        if not TULIS.search(isi):
            continue
        if rel not in PENULIS_SUSUNAN:
            out.append(f"backend/{rel} — menulis susunan gudang sendiri. Lewat `location_service.save_warehouse_structure`.")
        elif "zones_rev" not in isi:
            out.append(f"backend/{rel} — menulis susunan tanpa menaikkan `zones_rev`.")
    for pola, sebab in SYARAT.items():
        if not re.search(pola, berkas.get(PINTU, "")):
            out.append(f"backend/{PINTU} — {sebab}.")
    return out


def periksa_layar(berkas: Dict[str, str]) -> List[str]:
    out, layar = [], tanpa_komentar(berkas.get(LAYAR, ""))
    tab = re.search(r"<PageTabs[\s\S]*?tabs=\{\[([\s\S]*?)\]\}", layar)
    n = len(re.findall(r"\bkey:", tab.group(1))) if tab else 0
    if not 1 <= n <= 4 or len(re.findall(r"<PageTabs\b", layar)) != 1:
        out.append(f"{LAYAR} — paling banyak empat tab, dalam satu bilah (kini {n}).")
    for nama, sebab in (("MetricRow", "kartu angka mengulang isi daftar zona"), ("KNSelect", "gudang dipilih di bilah atas saja"), ("SaringanGudang", "gudang dipilih di bilah atas saja")):
        if re.search(rf"<{nama}\b", layar):
            out.append(f"{LAYAR} — `{nama}`: {sebab}.")
    for rel, isi in berkas.items():
        for m in SENTUH.finditer(tanpa_komentar(isi)):
            if not re.search(r"\bawal\b", m.group(0)):
                out.append(f"{rel} — `simpan(…, {{ sentuh }})` tanpa `awal`: Simpan kedua menimpa ubahan orang lain.")
        for t in teks_layar(isi):
            m = KATA.search(t)
            if m:
                out.append(f"{rel} — tertulis \"{m.group(0)}\" di \"{t.strip()[:60]}\". Istilahnya Baris, Rak, dan bila bertingkat Tingkat, Kotak.")
    return out


def _server() -> Dict[str, str]:
    return {str(p.relative_to(BE)).replace("\\", "/"): p.read_text(encoding="utf-8") for d in ("services", "routers") for p in sorted((BE / d).rglob("*.py"))}


def _layar() -> Dict[str, str]:
    return {str(p.relative_to(SRC)).replace("\\", "/"): p.read_text(encoding="utf-8") for p in [SRC / LAYAR, *sorted((SRC / MAP).glob("*.js*"))]}


def scan() -> Guard:
    g = Guard("INV-RAK-01", "susunan gudang bernomor, letak roll terkunci, dan Lokasi Rak satu bentuk")
    be, fe = _server(), _layar()
    for _ in range(len(be) + len(fe)):
        g.bump()
    for v in periksa_server(be) + periksa_layar(fe):
        g.add(v)
    return g


def self_test() -> int:
    be, fe = _server(), _layar()
    pintu, layar = be[PINTU], fe[LAYAR]
    server = lambda **ubah: periksa_server({**be, **{k.replace("__", "/") + ".py": v for k, v in ubah.items()}})   # noqa: E731
    tampil = lambda rel, isi: periksa_layar({**fe, rel: isi})   # noqa: E731
    kasus = [
        ("kode nyata saat ini HIJAU", not scan().violations),
        ("berkas lain menulis zones → MERAH", len(server(routers__baru='await db.warehouses.update_one({"id": i}, {"$set": {"name": n, "zones": z}})')) == 1),
        ("gudang baru (insert) beserta zones → hijau", server(routers__baru='await db.warehouses.insert_one({"id": i, "zones": [{"id": 1}]})') == []),
        ("penulis kedua tanpa `zones_rev` → MERAH", len(periksa_server({**be, "services/kategori_rujukan.py": be["services/kategori_rujukan.py"].replace("zones_rev", "x")})) == 1),
        *[(f"{sebab} → MERAH", len(periksa_server({**be, PINTU: re.sub(pola, "x", pintu)})) >= 1) for pola, sebab in SYARAT.items()],
        ("lima tab → MERAH", len(tampil(LAYAR, layar.replace('{ key: "cuts"', '{ key: "x", label: "Lain" }, { key: "cuts"'))) == 1),
        ("bilah tab kedua → MERAH", len(tampil(LAYAR, layar.replace("<PageTabs", "<PageTabs tabs={[]} /><PageTabs", 1))) == 1),
        ("pemilih gudang sendiri → MERAH", len(tampil(LAYAR, layar.replace("<PageHeader", "<KNSelect /><PageHeader", 1))) == 1),
        ("kartu angka → MERAH", len(tampil(LAYAR, layar.replace("<PageHeader", "<MetricRow /><PageHeader", 1))) == 1),
        ("jendela tanpa `awal` → MERAH", len(tampil(f"{MAP}/A.jsx", "await susunan.simpan(f, { sentuh: [a.id] });")) == 1),
        ("jendela dengan `awal` → hijau", tampil(f"{MAP}/A.jsx", "await susunan.simpan(f, { awal, sentuh: [a.id] });") == []),
        ("\"Ubah bin\" di antara tag → MERAH", len(tampil(f"{MAP}/A.jsx", "<Button>Ubah bin</Button>")) == 1),
        ("\"12 lemari\" di kalimat → MERAH", len(tampil(f"{MAP}/A.jsx", "const t = `${n} lemari di baris ini`;")) == 1),
        ("nama variabel, testid, dan komentar → hijau", tampil(f"{MAP}/A.jsx", '// satu bin kosong\nconst lemari = r.bin; <b data-testid="lp-ubah-lemari" className="kn-bin x">{lemari.nama}</b>') == []),
    ]
    print(f"{B}== SELF-TEST INV-RAK-01 =={X}")
    for nama, ok in kasus:
        print(f"  [{G + 'PASS' + X if ok else R + 'FAIL' + X}] {nama}")
    return sum(1 for _, ok in kasus if not ok)


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        raise SystemExit(1 if self_test() else 0)
    raise SystemExit(scan().finish())
