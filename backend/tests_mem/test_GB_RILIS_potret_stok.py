"""Alat pembanding stok sebelum dan sesudah rilis: selisih nyata disebut, baris saldo kembar yang digabung tidak."""
import copy
import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("potret_stok", Path(__file__).resolve().parents[2] / "scripts/rilis/potret_stok.py")
ps = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(ps)


def _potret():
    p = {k: {} for k in ps.ISI}
    p["inventory_rolls"] = {"r1": ["R-1", "prd", "pt", "wh", None, "L", "L", 50.0, 50.0, "yard", "A", None, "available", None, None, 1]}
    p["inventory_balances"] = {i: ["prd", "wh", "pt", 50.0, 50.0, 0, 0, 0, 1] for i in ("b1", "b2")}
    return p


def test_baris_kembar_digabung_bukan_perbedaan(capsys):
    lama, baru = _potret(), _potret()
    baru["inventory_balances"].pop("b2")
    assert ps.banding(lama, baru) == 0
    assert "Baris saldo kembar digabung: prd di wh milik pt, 2 baris menjadi 1" in capsys.readouterr().out


def test_stok_yang_berubah_tetap_disebut(capsys):
    lama = _potret()
    kurang = copy.deepcopy(lama)
    kurang["inventory_rolls"]["r1"][8] = 40.0
    assert ps.banding(copy.deepcopy(lama), kurang) == 1 and "length_remaining berubah: 1" in capsys.readouterr().out
    lama["inventory_balances"].pop("b2")
    hilang = copy.deepcopy(lama)
    hilang["inventory_balances"] = {}
    assert ps.banding(lama, hilang) == 1 and "inventory_balances hilang: 1" in capsys.readouterr().out
