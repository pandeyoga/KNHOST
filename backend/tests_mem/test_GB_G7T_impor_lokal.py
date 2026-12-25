"""G7-T — impor di dalam fungsi membayangi nama impor di atas berkas untuk SELURUH fungsi itu, jadi pemakaian sebelum
barisnya meledak (`UnboundLocalError`). Itu yang membuat Terima Hasil makloon menjawab 500 saat ditekan dua kali."""
import ast
from pathlib import Path

import pytest

BELAKANG = Path(__file__).resolve().parents[1]
#: Modul pemegang kunci dan niat: di berkas yang sudah mengimpornya di atas, impor lokalnya selalu berlebihan.
SAGA = {"services.atomic_claim", "services.niat", "services.pegangan"}


def _nama_impor(node):
    """[(nama di berkas, modul asal)]"""
    if isinstance(node, ast.Import):
        return [((a.asname or a.name).split(".")[0], a.name) for a in node.names]
    if isinstance(node, ast.ImportFrom):
        return [(a.asname or a.name, f"{node.module}.{a.name}") for a in node.names]
    return []


def _isi(fungsi):
    """Simpul milik fungsi itu sendiri (tanpa isi fungsi di dalamnya)."""
    tumpuk = list(ast.iter_child_nodes(fungsi))
    while tumpuk:
        n = tumpuk.pop()
        yield n
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            tumpuk.extend(ast.iter_child_nodes(n))


def periksa(sumber: str) -> list:
    pohon, rusak = ast.parse(sumber), []
    atas = {m for n in pohon.body for m in _nama_impor(n)}
    for f in ast.walk(pohon):
        if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        isi = list(_isi(f))
        lokal = {}
        for n in sorted((n for n in isi if isinstance(n, (ast.Import, ast.ImportFrom))), key=lambda n: n.lineno):
            for nama, modul in _nama_impor(n):
                lokal.setdefault(nama, (n.lineno, modul))
        lebih_dulu = {a.arg for a in [*f.args.args, *f.args.kwonlyargs, *f.args.posonlyargs]} | {
            n.id for n in isi if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        for nama, (baris, modul) in lokal.items():
            pakai = [n.lineno for n in isi if isinstance(n, ast.Name) and n.id == nama and isinstance(n.ctx, ast.Load)]
            if pakai and min(pakai) < baris and nama not in lebih_dulu:
                rusak.append(f"{f.name}: `{nama}` dipakai di baris {min(pakai)}, baru diimpor di baris {baris}")
            elif modul in SAGA and (nama, modul) in atas:
                rusak.append(f"{f.name}: impor `{nama}` di baris {baris} membayangi impor di atas berkas; hapus")
    return rusak


def test_pemeriksa_mengenali_kesalahannya():
    contoh = "from services import atomic_claim as _s\ndef f():\n    _s.terhenti(1)\n    from services import atomic_claim as _s\n"
    assert "dipakai di baris 3" in periksa(contoh)[0]
    assert "membayangi" in periksa("from services import niat\ndef f():\n    from services import niat\n    niat.sapu()\n")[0]
    assert periksa("def f():\n    if a:\n        import x\n        x.b()\n    else:\n        import x\n        x.c()\n") == []
    assert periksa("def f():\n    from services import niat\n    niat.sapu()\n") == []


def _tidak_dipegang(sumber: str) -> bool:
    """Memasang `kunci_baru` sendiri (bukan lewat `claim`) tanpa mendaftarkannya: tidak didetakkan, dan `mark_failed` serta
    `release` tanpa token tidak mengenainya, jadi proses yang gagal tidak pernah bertanda gagal."""
    pakai = {getattr(n.func, "attr", getattr(n.func, "id", "")) for n in ast.walk(ast.parse(sumber)) if isinstance(n, ast.Call)}
    return "kunci_baru" in pakai and not pakai & {"pegang_kunci", "akibat"}   # `niat.akibat` mendaftarkannya


def test_kunci_yang_dipasang_sendiri_didaftarkan():
    assert _tidak_dipegang("def f():\n    d['saga_lock'] = saga.kunci_baru('uji')\n")
    assert _tidak_dipegang("def f():\n    d['saga_lock'] = kunci_baru('uji')\n")
    assert not _tidak_dipegang("def f():\n    d['saga_lock'] = saga.kunci_baru('uji')\n    pegangan.pegang_kunci('x', d)\n")
    assert not _tidak_dipegang("def f():\n    d['saga_lock'] = saga.kunci_baru('uji')\n    niat.akibat('x', d, g)\n")
    lupa = [str(p.relative_to(BELAKANG)) for f in ("services", "routers") for p in sorted((BELAKANG / f).rglob("*.py"))
            if _tidak_dipegang(p.read_text(encoding="utf-8"))]
    assert not lupa, lupa


@pytest.mark.parametrize("folder", ["services", "routers"])
def test_tidak_ada_impor_lokal_yang_membayangi(folder):
    rusak = [f"{p.relative_to(BELAKANG)} {x}" for p in sorted((BELAKANG / folder).rglob("*.py"))
             for x in periksa(p.read_text(encoding="utf-8"))]
    assert not rusak, "\n".join(rusak)
