#!/usr/bin/env python3
"""INV-CFG-KONV — konvensi kunci Pusat Pengaturan (G2-D 4c; `docs/blueprint/02_STANDAR.md` §2.1; audit 29 Nov
`08_gap_rencana_vs_prinsip.md` IZ-08, `00_RINGKASAN_GAP.md` c7 butir 4).

Kenapa ada: `config_registry.E()` memberi bawaan diam-diam — izin pengubah `settings.manage`, lingkup grup + PT, tidak
bertanggal. Rancangan baru (vendor biaya, kartu pihak) menulis tabel pengaturan tanpa kolom izin dan lingkup, dan hanya
9 dari ~500 kunci bertanggal; pembaca tidak bisa tahu apakah "PT" atau "tidak bertanggal" itu keputusan atau lupa.
Mulai G2-D setiap kunci BARU wajib menulis ketiganya di `E(...)`: `permission=(<sumber daya>, <aksi>)`,
`scopes=(...)`, `bertanggal=True/False`.

Garis dasar (`data/konvensi_kunci_lama.json`, basis 99bf0e7) = kunci lama dan bidang yang belum ditulisnya. Garis dasar
HANYA boleh menyusut: kunci lama yang kini menulis bidangnya, atau sudah dihapus, wajib dicabut dari berkas (butir usang
= pelanggaran), supaya kunci baru tidak bisa menumpang.

Pemakaian:
    python scripts/guardrails/verify_config_convention.py              # exit 1 bila ada pelanggaran
    python scripts/guardrails/verify_config_convention.py --self-test  # satu kasus merah per aturan
    python scripts/guardrails/verify_config_convention.py --bangun     # tulis ulang garis dasar (HANYA saat dibuat)
"""
import json
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BACKEND, Guard, tanpa_basis_data  # noqa: E402

BASIS = "99bf0e7"
BERKAS = Path(__file__).resolve().parent / "data" / "konvensi_kunci_lama.json"
KONVENSI = ("permission", "scopes", "bertanggal")
NAMA = {"permission": "izin pengubah (`permission=`)", "scopes": "lingkup (`scopes=`)",
        "bertanggal": "bertanggal atau tidak (`bertanggal=`)"}


def muat() -> Dict[str, frozenset]:
    """kunci → bidang konvensi yang ditulis eksplisit (registry termuat utuh)."""
    sys.path.insert(0, str(BACKEND))
    tanpa_basis_data()
    import config_registry as reg  # noqa: WPS433
    return {k: reg.eksplisit(k) for k in reg.keys()}


def garis_dasar() -> Dict[str, List[str]]:
    if not BERKAS.exists():
        return {}
    return dict(json.loads(BERKAS.read_text(encoding="utf-8")).get("kunci") or {})


def periksa(kunci: Dict[str, frozenset], garis_dasar: Dict[str, Iterable[str]]) -> List[Tuple[str, str]]:
    """(kunci, pesan) untuk tiap kunci yang tidak menulis bidang konvensi dan tidak dikecualikan garis dasar."""
    out: List[Tuple[str, str]] = []
    for k in sorted(kunci):
        boleh = set(garis_dasar.get(k) or ())
        kurang = [b for b in KONVENSI if b not in kunci[k] and b not in boleh]
        if kurang:
            out.append((k, "kunci baru wajib menyebut " + ", ".join(NAMA[b] for b in kurang)))
    return out


def usang(kunci: Dict[str, frozenset], garis_dasar: Dict[str, Iterable[str]]) -> List[str]:
    """Butir garis dasar yang tidak lagi diperlukan (kunci hilang / bidangnya kini ditulis) — wajib dicabut."""
    out: List[str] = []
    for k, bidang in sorted(garis_dasar.items()):
        if k not in kunci:
            out.append(f"{k}: kunci sudah tidak ada di registry")
            continue
        for b in bidang:
            if b in kunci[k]:
                out.append(f"{k}: `{b}` kini ditulis — cabut dari garis dasar")
    return out


def bangun() -> int:
    kunci = muat()
    data = {"basis": BASIS,
            "catatan": ("Kunci registry di basis yang belum menulis izin/lingkup/bertanggal secara eksplisit. Hanya boleh "
                        "menyusut (INV-CFG-KONV)."),
            "kunci": {k: [b for b in KONVENSI if b not in v] for k, v in sorted(kunci.items())
                      if any(b not in v for b in KONVENSI)}}
    BERKAS.parent.mkdir(parents=True, exist_ok=True)
    BERKAS.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"garis dasar ditulis: {len(data['kunci'])} kunci → {BERKAS}")
    return 0


def main() -> int:
    g = Guard("INV-CFG-KONV", "kunci baru menyebut izin pengubah, lingkup, dan bertanggal atau tidak")
    kunci, dasar = muat(), garis_dasar()
    g.bump(len(kunci) * len(KONVENSI))
    if not dasar:
        g.add(f"garis dasar {BERKAS.name} tidak ada atau kosong")
    for k, pesan in periksa(kunci, dasar):
        g.add(f"{k}: {pesan}")
    for pesan in usang(kunci, dasar):
        g.add(f"[garis dasar usang] {pesan}")
    print(f"  {len(kunci)} kunci · {len(dasar)} kunci lama di garis dasar")
    return g.finish()


def self_test() -> int:
    gagal = 0

    def cek(nama: str, ok: bool) -> None:
        nonlocal gagal
        print(f"  {'✓' if ok else '✗'} {nama}")
        gagal += 0 if ok else 1

    semua = frozenset(KONVENSI)
    cek("kunci baru tanpa izin → merah", [k for k, _ in periksa({"a.b": semua - {"permission"}}, {})] == ["a.b"])
    cek("kunci baru tanpa lingkup → merah", [k for k, _ in periksa({"a.b": semua - {"scopes"}}, {})] == ["a.b"])
    cek("kunci baru tanpa bertanggal → merah", [k for k, _ in periksa({"a.b": semua - {"bertanggal"}}, {})] == ["a.b"])
    cek("kunci baru lengkap → hijau", periksa({"a.b": semua}, {}) == [])
    cek("kunci lama sesuai garis dasar → hijau", periksa({"a.b": frozenset()}, {"a.b": list(KONVENSI)}) == [])
    cek("garis dasar usang (bidang kini ditulis) → merah", usang({"a.b": semua}, {"a.b": ["scopes"]}) != [])
    cek("garis dasar usang (kunci hilang) → merah", usang({}, {"a.b": ["scopes"]}) != [])
    return gagal


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        raise SystemExit(1 if self_test() else 0)
    if "--bangun" in sys.argv:
        raise SystemExit(bangun())
    raise SystemExit(main())
