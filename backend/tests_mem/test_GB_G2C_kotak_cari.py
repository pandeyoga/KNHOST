"""G2-C (SEK-12) — mengetik tanda khusus di kotak cari tidak boleh membuat layar galat; pencocokannya satu fungsi bersama."""
import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.anyio
BACKEND = Path(__file__).resolve().parents[1]
KETIKAN = {"q", "search", "cari", "term", "keyword"}
BULAN = {"month", "period", "bulan"}


def _dibersihkan(simpul: ast.AST) -> dict:
    """{nama: baris} isian yang di fungsi ini sudah dijadikan pola aman (`re.escape` / `search_pattern`)."""
    hasil: dict = {}
    for n in ast.walk(simpul):
        if isinstance(n, ast.Assign) and any(isinstance(x, ast.Call) and getattr(x.func, "attr", getattr(x.func, "id", ""))
                                             in ("escape", "search_pattern") for x in ast.walk(n.value)):
            for t in n.targets:
                if isinstance(t, ast.Name):
                    hasil[t.id] = min(n.lineno, hasil.get(t.id, n.lineno))
    return hasil


def _mentah(teks: str, nama: str = ""):
    """`$regex` yang nilainya ketikan pengguna apa adanya (`q`, `q.strip()`, atau bulan di dalam f-string)."""
    pohon = ast.parse(teks)
    fungsi = [n for n in ast.walk(pohon) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    kena = set()
    for f in fungsi:
        aman = _dibersihkan(f)
        for n in ast.walk(f):
            if not isinstance(n, ast.Dict):
                continue
            for k, v in zip(n.keys, n.values):
                if not (isinstance(k, ast.Constant) and k.value == "$regex"):
                    continue
                if isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute) and v.func.attr == "strip":
                    v = v.func.value
                isian = [v] if isinstance(v, ast.Name) else [x.value for x in ast.walk(v) if isinstance(x, ast.FormattedValue)]
                if any(isinstance(x, ast.Name) and x.id in KETIKAN | BULAN and aman.get(x.id, n.lineno) >= n.lineno for x in isian):
                    kena.add(f"{nama}:{n.lineno}")
    return sorted(kena)


def test_SEK12_pemindai_mengenali_yang_mentah():
    mentah = 'def f(q):\n    a = {"$regex": q}\n    b = {"$regex": q.strip()}\n    q = re.escape(q)\n    return {"$regex": q}\n'
    assert _mentah(mentah) == [":2", ":3"]
    assert _mentah('def f(month):\n    return {"$regex": f"^{month}"}\n') == [":2"]
    assert _mentah('def f(q):\n    cari = search_pattern(q)\n    return {"$regex": cari}\n') == []


def test_SEK12_ketikan_tidak_dipakai_mentah():
    liar = [x for d in ("routers", "services") for p in sorted((BACKEND / d).rglob("*.py")) for x in _mentah(p.read_text(encoding="utf-8"), str(p.relative_to(BACKEND)))]
    assert not liar, f"pakai pagination.search_pattern(q): {liar}"


async def test_SEK12_semua_kotak_cari_menerima_tanda_khusus(klien, aplikasi, db, kepala_admin):
    await db.products.insert_one({"id": "p1", "sku": "KN(1)", "name": "Batik (biru)", "status": "active", "entity_id": "ent_ksc"})
    skema = aplikasi.openapi()
    rute = [(jalan, p["name"]) for jalan, isi in skema["paths"].items() if "{" not in jalan
            for p in isi.get("get", {}).get("parameters", []) if p["in"] == "query" and p["name"] in KETIKAN
            and not any(x.get("required") and x["name"] != p["name"] for x in isi["get"]["parameters"])]
    assert len(rute) > 60, "daftar rute bercari tidak terbaca"
    rusak = []
    for jalan, nama in rute:
        for ketik in ("(", "[a-"):
            r = await klien.get(jalan, headers=kepala_admin, params={nama: ketik})
            if r.status_code >= 500:
                rusak.append(f"{jalan}?{nama}={ketik} → {r.status_code}")
    assert not rusak, rusak
    r = await klien.get("/api/users/hr-employees-available", headers=kepala_admin, params={"q": "("})
    assert r.status_code in (200, 404), r.text
