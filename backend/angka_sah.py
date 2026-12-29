"""NaN dan tak hingga ditolak di satu tempat, untuk semua alamat.

Keduanya lolos dari setiap pembanding (`nan <= 0` salah, `nan > sisa` salah), jadi kas, setoran, dan jumlah barang bisa tersimpan tanpa nilai.
Dulu tiap isian harus menuliskan penolakannya sendiri, dan penolakannya pun dijawab 500 karena balasannya memuat NaN itu lagi.

  1. `pasang()`, dipanggil `server.py` sebelum skema mana pun dimuat:
     · semua model isian mewarisi `allow_inf_nan=False`, juga untuk teks "NaN" dan "inf";
     · isi JSON permintaan diurai `urai`: NaN, Infinity, dan angka sebesar 1e999 ditolak, juga di alamat yang isinya tidak berskema.
  2. `pasang_alamat(app)`, sesudah semua alamat terdaftar: angka di `?…=`, di alamatnya, dan di formulir.
  3. `jawab_galat`: galat isian selalu 422 dengan bentuk yang sama, dan kalimatnya terbaca.

Alamat baru ikut dengan sendirinya. Pemeriksanya `tests_mem/test_GB_ANGKA_SAH.py`: menelusuri semua isian angka semua alamat (INV-NUM-03)."""
from __future__ import annotations

import json
import math
import typing
from typing import Any, Union

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, TypeAdapter

KALIMAT = "bukan angka yang sah. Tulis angka biasa, lalu coba lagi."


def _tolak(teks: str) -> Any:
    raise HTTPException(status_code=422, detail=f"Ada isian yang {KALIMAT}")


def _pecahan(teks: str) -> float:
    n = float(teks)
    return n if math.isfinite(n) else _tolak(teks)


def urai(mentah: Union[bytes, str]) -> Any:
    """`json.loads` yang menolak NaN, Infinity, dan angka yang meluap (422). Bukan JSON sah → `ValueError`, seperti biasa."""
    return json.loads(mentah, parse_constant=_tolak, parse_float=_pecahan)


async def _json(self: Request) -> Any:
    if not hasattr(self, "_json"):
        self._json = urai(await self.body())
    return self._json


def pasang() -> None:
    import starlette.requests
    BaseModel.model_config = ConfigDict(**{**BaseModel.model_config, "allow_inf_nan": False})
    starlette.requests.Request.json = _json


def _bagian(tipe: Any) -> Any:
    yield tipe
    for x in typing.get_args(tipe):
        yield from _bagian(x)


def pasang_alamat(app: FastAPI) -> None:
    """Isian di luar model (`?nominal=`, bagian alamat, formulir) punya pemeriksanya sendiri-sendiri; angkanya dibuat menolak NaN juga."""
    from fastapi.dependencies.utils import get_flat_dependant
    from fastapi.routing import APIRoute
    for r in app.routes:
        if not isinstance(r, APIRoute):
            continue
        d = get_flat_dependant(r.dependant)
        for f in [*d.query_params, *d.path_params, *d.header_params, *d.cookie_params, *d.body_params]:
            tipe = f.field_info.annotation
            if float in _bagian(tipe) and not any(isinstance(t, type) and issubclass(t, BaseModel) for t in _bagian(tipe)):
                f._type_adapter = TypeAdapter(typing.Annotated[tipe, f.field_info], config=ConfigDict(allow_inf_nan=False))


def _terbaca(x: Any) -> Any:
    if isinstance(x, float) and not math.isfinite(x):
        return str(x)
    if isinstance(x, dict):
        return {k: _terbaca(v) for k, v in x.items()}
    return [_terbaca(v) for v in x] if isinstance(x, (list, tuple)) else x


async def jawab_galat(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """Bentuk bawaan FastAPI (`[{loc, msg, type, input}]`, dibaca `apiError.js`). NaN di dalamnya ditulis sebagai teks supaya balasannya sah."""
    galat = [{**g, "msg": KALIMAT} if g.get("type") == "finite_number" else g for g in _terbaca(jsonable_encoder(exc.errors()))]
    return JSONResponse(status_code=422, content={"detail": galat})
