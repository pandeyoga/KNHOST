"""P1-F — saldo toko pelanggan disebut "Saldo pelanggan" di layar; nama akun buku besarnya tidak berubah."""
import ast
import importlib
import pathlib

import pytest

SVC = pathlib.Path(__file__).resolve().parents[1] / "services"
NAMA_AKUN = {"Saldo Kredit Pelanggan (Store Credit)"}


@pytest.mark.parametrize("berkas", ["posting_registry", "finance_case_actions", "gl_service", "payment_method_service", "gl_mapping_registry"])
def test_teks_layar_memakai_saldo_pelanggan(berkas):
    pohon = ast.parse((SVC / f"{berkas}.py").read_text(encoding="utf-8"))
    dok = {id(n.body[0].value) for n in ast.walk(pohon)
           if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
           and n.body and isinstance(n.body[0], ast.Expr)}
    lama = {getattr(importlib.import_module(f"services.{berkas}"), "NAMA_LAMA_TITIPAN", "")}
    sisa = [n.value for n in ast.walk(pohon) if isinstance(n, ast.Constant) and isinstance(n.value, str)
            and id(n) not in dok and "saldo kredit" in n.value.lower() and n.value not in NAMA_AKUN | lama]
    assert sisa == []


@pytest.mark.anyio
async def test_nama_cara_bayar_lama_ikut_berganti_kecuali_yang_diubah_pemilik(db):
    from services import payment_method_service as pms
    await pms.ensure_seed()
    kol = db[pms.COLL]
    baris = await kol.find_one({"code": "deposit", "entity_id": "all"})
    assert baris["name"] == "Titipan / saldo pelanggan"
    for ada, harap in (("Titipan / saldo kredit", "Titipan / saldo pelanggan"), ("Potong titipan toko", "Potong titipan toko")):
        await kol.update_one({"id": baris["id"]}, {"$set": {"name": ada}})
        await pms.ensure_seed()
        assert (await kol.find_one({"id": baris["id"]}))["name"] == harap
    await kol.update_one({"id": baris["id"]}, {"$set": {"name": baris["name"]}})
