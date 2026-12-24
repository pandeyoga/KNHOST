"""G8-A — e-katalog untuk umum (tanpa akun): `/api/katalog/{token}`.

Tiga rute, semuanya hanya membaca potret katalog (`services/ekatalog_publik.py`), berbatas laju per pengunjung, dan tidak
diindeks mesin pencari. Katalog tidak dikenal, dicabut, dan lewat masa berlaku dijawab sama persis. Terdaftar dengan
alasannya di `scripts/guardrails/verify_auth_coverage.py` (`PUBLIC_ALLOWLIST`).
"""
import secrets
from typing import Dict

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse

from services import ekatalog_publik as pub
from services.app_url import configured_app_url
from services.ekatalog_halaman import halaman, halaman_pesan

router = APIRouter(prefix="/api")

_UMUM = {"X-Robots-Tag": "noindex, nofollow, noarchive", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
         "Cache-Control": "no-store"}
_TIDAK_BERLAKU = ("Katalog tidak tersedia", "Katalog ini sudah tidak berlaku atau tautannya salah. Hubungi sales Anda untuk "
                                            "mendapat katalog terbaru.")


def _kepala(nonce: str) -> Dict[str, str]:
    csp = ("default-src 'none'; img-src 'self'; connect-src 'self'; "
           f"style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; "
           "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    return {**_UMUM, "Content-Security-Policy": csp, "X-Frame-Options": "DENY"}


def _halaman_pesan(kode: int, judul: str, isi: str, **tambahan: str) -> HTMLResponse:
    nonce = secrets.token_urlsafe(12)
    return HTMLResponse(halaman_pesan(judul, isi, nonce), status_code=kode, headers={**_kepala(nonce), **tambahan})


async def _tunggu(request: Request, jenis: str = "buka") -> int:
    return await pub.tunggu(pub.alamat_pengunjung(request.headers, request.client), jenis)


@router.get("/katalog/{token}", include_in_schema=False)
async def buka_katalog(token: str, request: Request) -> HTMLResponse:
    # tanpa-pagar: halaman tamu tanpa login; pagarnya tautan rahasia yang bisa dicabut dan isi yang sudah disaring saat dibuat
    sisa = await _tunggu(request)
    d = None if sisa else await pub.buka(token)
    if d:
        sisa = await pub.tunggu_katalog(d["id"])
    if sisa:
        return _halaman_pesan(429, "Tunggu sebentar", f"Katalog ini terlalu sering dibuka. Coba lagi dalam {sisa} detik.",
                              **{"Retry-After": str(sisa)})
    if not d:
        return _halaman_pesan(404, *_TIDAK_BERLAKU)
    nonce = secrets.token_urlsafe(12)
    return HTMLResponse(halaman(d["publik"], f"/api/katalog/{token}", nonce, configured_app_url()), headers=_kepala(nonce))


@router.get("/katalog/{token}/foto/{kunci}", include_in_schema=False)
async def foto_katalog(token: str, kunci: str, request: Request) -> Response:
    # tanpa-pagar: foto milik katalog tamu; kunci fotonya hanya berlaku untuk tautan itu
    sisa = await _tunggu(request, "foto")
    if sisa:
        return Response(status_code=429, headers={**_UMUM, "Retry-After": str(sisa)})
    data = await pub.foto(token, kunci)
    if not data:
        return Response(status_code=404, headers=_UMUM)
    return Response(content=data, media_type="image/jpeg", headers={**_UMUM, "Cache-Control": "private, max-age=3600"})


@router.post("/katalog/{token}/jejak", include_in_schema=False)
async def catat_jejak(token: str, request: Request) -> Response:
    # tanpa-pagar: jejak tamu tanpa login; hanya menambah hitungan pada katalog pemilik tautan
    sisa = await _tunggu(request, "jejak")
    if sisa:
        return Response(status_code=429, headers={**_UMUM, "Retry-After": str(sisa)})
    badan, terlalu_besar = await pub.baca_badan(request)
    if terlalu_besar:
        return Response(status_code=413, headers=_UMUM)
    try:
        isi = pub.baca_jejak(badan)
    except ValueError:
        return Response(status_code=400, headers=_UMUM)
    if await pub.orang_dalam(request):
        ada = bool(await pub.buka(token))
    else:
        ada = await pub.catat_jejak(token, isi)
    return Response(status_code=204 if ada else 404, headers=_UMUM)
