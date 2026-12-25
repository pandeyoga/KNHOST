"""P1-D (X2-A S-4c) — teks angka berarti sama di layar dan server. Tabel `contohAngka.json` juga dipakai uji layar
`frontend/src/utils/__tests__/gbP1DArtiAngka.test.js`: "1.400,5" = 1400.5, "1.400" = 1400 (bukan 1,4), "60.5" = 60.5."""
import json
import pathlib

import pytest

from core_utils import parse_decimal, teks_angka
from services.csv_money import parse_money
from services.impor_master import sel

CONTOH = json.loads((pathlib.Path(__file__).parents[2] / "frontend/src/utils/__tests__/contohAngka.json").read_text(encoding="utf-8"))


def _baca(pembaca, teks):
    try:
        return pembaca(teks)
    except ValueError:
        return None


@pytest.mark.parametrize("teks,jumlah,uang,csv", CONTOH["teks"])
def test_arti_sama(teks, jumlah, uang, csv):
    assert _baca(lambda t: parse_decimal(t, 8), teks) == jumlah
    assert _baca(lambda t: parse_decimal(t, 2), teks) == (None if uang is None else round(uang, 2))
    assert _baca(parse_money, teks) == csv
    assert csv is None or csv == uang


@pytest.mark.parametrize("angka,teks", CONTOH["baku"])
def test_teks_baku_tidak_berubah_arti(angka, teks):
    """Angka yang dikirim atau diekspor sebagai teks tetap angka itu, juga bila pecahannya tepat tiga angka."""
    assert teks_angka(angka) == teks
    assert parse_decimal(teks, 8) == angka and parse_money(teks) == angka
    assert sel(float(angka)) in (teks, str(int(angka)) if float(angka).is_integer() else teks)


def test_angka_json_tidak_berubah():
    from core_utils import MoneyDecimal, QtyDecimal
    from pydantic import TypeAdapter
    q, u = TypeAdapter(QtyDecimal), TypeAdapter(MoneyDecimal)
    assert [q.validate_python(x) for x in (1.234, 1400.5, 1400, "1.400,5", "1.400", "60.5")] == [1.234, 1400.5, 1400, 1400.5, 1400, 60.5]
    assert [u.validate_python(x) for x in (1.23, "1.400", "1.400,50", "1,400")] == [1.23, 1400, 1400.5, 1400]


def test_faktor_konversi_tidak_dibulatkan_dua_desimal():
    """`factor` dulu bertipe uang: "0,9144" tersimpan 0,91 dan "1,094" kini akan terbaca 1.094."""
    from schemas_uom import UomRuleIn, UomRulePatch
    assert UomRuleIn(from_unit="yard", to_unit="meter", factor="0,9144").factor == 0.9144
    assert UomRulePatch(factor="1,094").factor == 1.094
