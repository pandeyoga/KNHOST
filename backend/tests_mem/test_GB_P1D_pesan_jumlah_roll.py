"""P1-D (X2-A S-2, S-5) — penolakan "genapkan roll" memakai kalimat biasa dan angka berkoma, bukan kode pilihan."""
import re
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

pytestmark = pytest.mark.anyio


async def _tolak(db, **isi) -> str:
    from services.sales_order_helpers import assert_roll_rounding
    await db.inventory_rolls.delete_many({"id": {"$in": ["p1d_r1", "p1d_r2"]}})
    await db.inventory_rolls.insert_many([{"id": "p1d_r1", "length_remaining": 100.25, "length_reserved": 0},
                                          {"id": "p1d_r2", "length_remaining": 133.12, "length_reserved": 0}])
    baris = [SimpleNamespace(model_dump=lambda r=r: {"roll_id": r, "take_qty": 0}) for r in ("p1d_r1", "p1d_r2")]
    dasar = {"roll_lines": baris, "rounding_choice": "", "target_quantity": None, "base_quantity": 233.37, "quantity": 233.37}
    with pytest.raises(HTTPException) as g:
        await assert_roll_rounding(SimpleNamespace(**{**dasar, **isi}), {"id": "u", "name": "Uji"})
    assert g.value.status_code == 422
    return g.value.detail


@pytest.mark.parametrize("isi", [
    {"rounding_choice": "round_up", "target_quantity": 200, "base_quantity": 200.5},   # jumlah baris ≠ jumlah roll
    {"target_quantity": 200},                                                          # belum memilih
    {"rounding_choice": "round_down", "target_quantity": 200},                         # pilihan tidak sesuai
    {"rounding_choice": "exact_cut_x", "target_quantity": 200},                        # pilihan tak dikenal
])
async def test_kalimat_biasa_angka_berkoma(db, isi):
    pesan = await _tolak(db, **isi)
    assert not re.search(r"\d\.\d{1,2}\b", pesan), pesan                      # 233.37 → 233,37
    assert not re.search(r"(?i)qty|final|round_|exact|faktur memakai", pesan), pesan
    if not str(isi.get("rounding_choice", "")).endswith("_x"):
        assert "233,37" in pesan
