"""NaN dan tak hingga ditolak di satu tempat untuk semua alamat, dengan 422 yang terbaca. Tidak ada skema yang perlu menuliskannya sendiri."""
import json
import typing

import pytest
from pembantu_pp41 import KSC, REK
from pydantic import BaseModel, ValidationError
from test_GB_PP41_batal_uang import d  # noqa: F401

pytestmark = pytest.mark.anyio
BURUK = (float("nan"), float("inf"), float("-inf"), "NaN", "inf", "1e999")


def _bagian(tipe):
    """Semua tipe di dalam sebuah anotasi: `Optional[List[X]]` → X, dan seterusnya."""
    yield tipe
    for x in typing.get_args(tipe):
        if not isinstance(x, (str, int, float)):
            yield from _bagian(x)


def _model(tipe, sudah):
    for t in _bagian(tipe):
        if isinstance(t, type) and issubclass(t, BaseModel) and t not in sudah:
            sudah.add(t)
            for f in t.model_fields.values():
                _model(f.annotation, sudah)
    return sudah


def _berangka(tipe):
    return any(t is float for t in _bagian(tipe))


def _teks_juga(tipe):
    """`lebar: float | str` ("1,5 m"): teksnya dibaca layanannya sendiri, jadi yang diperiksa di sini hanya angkanya."""
    return any(typing.get_origin(t) is not dict and {float, str} <= set(typing.get_args(t)) for t in _bagian(tipe))


def _contoh(tipe, nilai):
    """Nilai buruk yang ditaruh di tempat angkanya: angka, `List[float]`, atau `Dict[str, float]`."""
    asal = typing.get_origin(tipe)
    if asal in (list, set, tuple):
        return [_contoh(typing.get_args(tipe)[0], nilai)]
    if asal is dict:
        return {"a": _contoh(typing.get_args(tipe)[1], nilai)}
    if asal is not None:
        return next(_contoh(t, nilai) for t in typing.get_args(tipe) if _berangka(t))
    return nilai


def _isian(app):
    """(nama, tipe, pemeriksa) semua isian angka yang bisa dikirim orang: isi JSON, isi formulir, alamat, dan `?…=`."""
    from fastapi.dependencies.utils import get_flat_dependant
    from fastapi.routing import APIRoute
    model, lepas = set(), {}
    for r in app.routes:
        if not isinstance(r, APIRoute):
            continue
        d = get_flat_dependant(r.dependant)
        for f in [*d.body_params, *d.query_params, *d.path_params, *d.header_params, *d.cookie_params]:
            if _model(f.field_info.annotation, model) and any(isinstance(t, type) and issubclass(t, BaseModel) for t in _bagian(f.field_info.annotation)):
                continue
            if _berangka(f.field_info.annotation):
                lepas[f"{sorted(r.methods)[0]} {r.path} {f.name}"] = f
    return ([(f"{m.__module__}.{m.__name__}.{n}", f.annotation, lambda v, m=m, n=f.alias or n: _satu_isian(m, n, v)) for m in model for n, f in m.model_fields.items() if _berangka(f.annotation)]
            + [(n, f.field_info.annotation, lambda v, f=f: not f.validate(v, {}, loc=("x",))[1]) for n, f in lepas.items()])


def _satu_isian(m, nama, nilai):
    """Satu isian diperiksa sendiri: isian lain yang belum diisi tidak dihitung."""
    try:
        m.model_validate({nama: nilai})
    except ValidationError as e:
        return not any(g["loc"][:1] in ((nama,), ()) for g in e.errors())
    return True


def lolos(app):
    """→ (banyak isian angka, yang masih menerima NaN atau tak hingga, yang angka biasa pun ditolaknya: pemeriksaannya tidak berarti)."""
    semua = _isian(app)
    return (len(semua), sorted(n for n, t, p in semua if any(p(_contoh(t, v)) for v in BURUK if not (isinstance(v, str) and _teks_juga(t)))),
            sorted(n for n, t, p in semua if not any(p(_contoh(t, v)) for v in (1, 0, 50))))


def test_semua_isian_angka_menolak_nan_dan_tak_hingga():
    import server
    n, terima, buta = lolos(server.app)
    assert n > 300 and not buta, (n, buta)
    assert not terima, f"{len(terima)} dari {n} isian angka masih menerima NaN atau tak hingga: {terima[:12]}"


@pytest.mark.parametrize("nilai", ["NaN", "Infinity", "-Infinity", "1e999", '"NaN"', '"inf"'])
@pytest.mark.parametrize("alamat,isi", [
    ("/api/hr/payroll/remittances", {"kind": "bpjs", "period": "2026-10", "amount": "@", "paid_date": "2026-11-10"}),                             # berskema
    ("/api/cash-transactions", {"cash_type": "kas_besar", "direction": "out", "amount": "@", "category": "Operasional", "entity_id": KSC})])
async def test_dijawab_422_dengan_kalimat_biasa(klien, kepala_admin, db, alamat, isi, nilai):
    r = await klien.post(alamat, headers={**kepala_admin, "X-Entity-Id": KSC, "Content-Type": "application/json"}, content=json.dumps(isi).replace('"@"', nilai))
    assert r.status_code == 422, (r.status_code, r.text)
    galat = r.json()["detail"]
    assert "bukan angka yang sah" in (galat if isinstance(galat, str) else galat[0]["msg"]), galat
    assert await db.cash_transactions.count_documents({"category": "Operasional", "entity_id": KSC, "amount": {"$not": {"$lt": 1e15}}}) == 0


async def test_pintu_kas_menolak_yang_bukan_angka(d, db):  # noqa: F811
    """Alamat yang isinya tidak berskema membaca teks "NaN" sendiri: pintu kasnya tetap menolak."""
    from services import cash_ledger
    for n in (float("nan"), float("inf")):
        with pytest.raises(cash_ledger.CashRejected, match="Nominal kas"):
            await cash_ledger.create_cash(entity_id=KSC, direction="out", amount=n, ref_type="uji_nan", ref_id="x", account_id=REK)
    assert await db.cash_transactions.count_documents({"ref_type": "uji_nan"}) == 0


def test_skema_yang_menuliskannya_sendiri_tidak_perlu():
    """Satu tempat: `angka_sah.py`. Salinan di skema tidak salah, tetapi yang baru tidak perlu menulisnya."""
    from pydantic import BaseModel as Dasar

    class Baru(Dasar):
        nominal: float
        rinci: dict[str, float] = {}
    for isi in ({"nominal": "NaN"}, {"nominal": float("inf")}, {"nominal": 1, "rinci": {"a": float("nan")}}):
        with pytest.raises(ValidationError):
            Baru(**isi)
    assert Baru(nominal="1.5").nominal == 1.5


async def test_galat_isian_lain_bentuknya_tetap(klien, kepala_admin):
    r = await klien.post("/api/hr/payroll/remittances", headers={**kepala_admin, "X-Entity-Id": KSC}, json={"kind": "bpjs", "amount": -5, "paid_date": "2026-11-10"})
    assert r.status_code == 422
    assert {(".".join(map(str, g["loc"])), g["type"]) for g in r.json()["detail"]} == {("body.period", "missing"), ("body.amount", "greater_than")}
