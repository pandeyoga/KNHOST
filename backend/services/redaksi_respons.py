"""G3-C — SATU middleware redaksi respons JSON (12-NM-07; audit 07 §5.2): atribut stok (L01 `field_visibility`), biaya
Pesanan Khusus (P2.5 `od_pricing.view_cost`), dan visibilitas nominal (`services/nominal.py`). G1-E: harga modal dibuang
dari SEMUA jalur untuk pembaca tanpa kelompok "harga pokok" (jalur yang belum disaring tertulis di `nominal_registry`).

G6-A: catatan dalam, harga pemenang, dan nama pemasok di sample R&D (`services/penyaji_sample.py`), di semua jalur. Dijalankan
sebelum atribut stok, selagi id pemasoknya masih ada untuk mencocokkan peserta dengan rondenya.

Dulu dua middleware terpisah masing-masing membongkar dan menyusun ulang badan respons; nominal akan menjadi yang
ketiga. Kini satu kali urai JSON, langkah berurutan (biaya OD → sample → atribut → nominal → harga modal → gudang),
header lama dipertahankan (`x-kn-fields-hidden`, `x-kn-od-cost-hidden`) + `X-KN-Nominal-Hidden`.

Posisi di `server.py` sama dengan dua middleware lama: di LUAR `IdempotencyMiddleware`, sehingga balasan ulang dari
penyimpanan idempotensi (yang menyimpan badan asli) ikut tersamar (07 §3.2-12).

Tulis-balik (07 §3.2-11): permintaan POST/PUT/PATCH yang mengirim penanda "••••" sebagai NILAI ditolak 400 — penanda
tidak pernah boleh tersimpan sebagai harga.
"""
from __future__ import annotations

import json
import logging
from urllib.parse import parse_qsl, urlencode

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

import nominal_registry as nreg
from services import field_visibility as fv
from services import nama_pemasok, nominal, samar_berkas
from services import od_pricing_service as odp
from services import penyaji_sample as penyaji

_log = logging.getLogger("redaksi")
#: M-2 — kalimat bila penyamaran gagal (respons ditahan, bukan dikirim utuh).
PESAN_GAGAL = ("Data ini memuat nilai yang harus disamarkan untuk peran Anda, tetapi penyamaran gagal sehingga data "
               "ditahan. Coba lagi; bila berulang, laporkan ke Admin.")
_TULIS = ("POST", "PUT", "PATCH")
#: Jalur yang badan tulisnya boleh memuat "••••" (rahasia integrasi yang tersamar ditulis ulang apa adanya, sesi).
_TULIS_BEBAS = ("/api/auth", "/api/integrations", "/api/admin/integrations", "/api/settings/integrations")


def _json(text: str) -> Response:
    return Response(content=text.encode(), status_code=400, media_type="application/json")


def _ulang(response, body: bytes) -> Response:
    """Respons yang badannya sudah dibaca, dikirim lagi persis sama (header asli dipertahankan)."""
    out = Response(content=body, status_code=response.status_code)
    out.raw_headers = list(response.raw_headers)
    return out


async def _berkas(response, tipe_isi: str, hidden, path: str) -> Response:
    """G5-D — berkas unduhan dan halaman cetak disamarkan sama dengan layarnya; gagal menyamarkan = berkasnya ditahan."""
    body = b"".join([chunk async for chunk in response.body_iterator])
    try:
        content = await samar_berkas.samarkan(body, tipe_isi, hidden)
    except Exception:  # noqa: BLE001 — apa pun galatnya, isi asli tidak boleh lolos
        _log.exception("[redaksi] penyamaran berkas %s gagal — respons ditahan", path)
        return Response(content=json.dumps({"detail": PESAN_GAGAL}, ensure_ascii=False).encode(), status_code=500, media_type="application/json")
    out = Response(content=content, status_code=response.status_code)
    out.raw_headers = [h for h in response.raw_headers if h[0].lower() not in (b"content-length", b"etag")] + [
        (b"content-length", str(len(content)).encode()), (b"x-kn-fields-hidden", ",".join(sorted(hidden)).encode())]
    return out


class RedaksiResponsMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        path = request.url.path
        if not path.startswith("/api/"):
            return await call_next(request)
        from dependencies import extract_token
        token = extract_token(request)
        # ── tulis-balik penanda ────────────────────────────────────────────────────────────────────────────────
        if request.method in _TULIS and not path.startswith(_TULIS_BEBAS) and \
                "json" in (request.headers.get("content-type") or ""):
            raw = await request.body()
            if nominal.mungkin_ada_penanda(raw):
                try:
                    if nominal.ada_penanda(json.loads(raw or b"null")):
                        return _json(json.dumps({"detail": nominal.PESAN_PENANDA}, ensure_ascii=False))
                except ValueError:
                    pass
        # ── atribut stok (L01) ─────────────────────────────────────────────────────────────────────────────────
        hidden_attr = set() if path.startswith(fv.EXEMPT_PREFIXES) else await fv.hidden_for_token(token)
        if hidden_attr:
            if "lot" in hidden_attr and path.startswith("/api/lots"):
                return Response(content=json.dumps({"detail": "Registri LOT tidak tersedia untuk peran Anda."}).encode(),
                                status_code=403, media_type="application/json")
            drop = fv.query_keys_for(hidden_attr, path)   # KODE — penyaring pemasok hanya di jalur produk & katalog
            qs = parse_qsl(request.scope.get("query_string", b"").decode(), keep_blank_values=True)
            if any(k in drop for k, _ in qs):
                request.scope["query_string"] = urlencode([(k, v) for k, v in qs if k not in drop]).encode()
        # ── biaya Pesanan Khusus (P2.5) ────────────────────────────────────────────────────────────────────────
        is_od, is_so = path.startswith(odp.OD_PATH), path.startswith(odp.SO_PATH)
        od_redact = (is_od or is_so) and not await odp.can_view_cost_token(token)
        # ── nominal (G3-C) ─────────────────────────────────────────────────────────────────────────────────────
        jenis = nominal.jalur_untuk(path)
        tersembunyi = await nominal.tersembunyi_token(token)
        hidden_nom = nominal.kena_jalur(jenis, tersembunyi) if jenis and not path.endswith(nreg.HITUNGAN_DOKUMEN) else frozenset()
        # ── harga modal di semua respons (G1-E, O3-4) ──────────────────────────────────────────────────────────
        hpp = nominal.saring_hpp(path, tersembunyi)
        # ── uang di pintu gudang (G3-A) ────────────────────────────────────────────────────────────────────────
        gudang = nominal.saring_gudang(path) and await nominal.pembaca_gudang_token(token)
        # ── sample R&D (G6-A) ──────────────────────────────────────────────────────────────────────────────────
        hak = await penyaji.hak_untuk_token(token)
        sampel = not all(hak)
        if not (hidden_attr or od_redact or hidden_nom or hpp or gudang or sampel):
            return await call_next(request)
        response = await call_next(request)
        tipe_isi = response.headers.get("content-type", "")
        if "application/json" not in tipe_isi:
            if hidden_attr and samar_berkas.jenis(tipe_isi) and not path.startswith(samar_berkas.SUDAH_SAMAR):
                return await _berkas(response, tipe_isi, hidden_attr, path)   # G5-D — unduhan seperti layarnya
            return response
        body = b"".join([chunk async for chunk in response.body_iterator])
        hpp = hpp and nominal.mungkin_ada_hpp(body)
        sampel = sampel and penyaji.mungkin_ada(body)
        data = None
        try:
            data = json.loads(body) if (hidden_attr or od_redact or hidden_nom or hpp or gudang or sampel) else None
        except ValueError:   # badan bukan JSON (berkas, teks) — diteruskan apa adanya, tidak ada yang disamarkan
            content = body
        else:
            if not (hidden_attr or od_redact or hidden_nom or hpp or gudang or sampel):   # tidak ada yang perlu disaring → apa adanya
                return _ulang(response, body)
            if hidden_attr:
                await fv.ensure_product_grades(data, hidden_attr)
            # Tinjauan akhir G3 (M-2) — galat di langkah penyamaran = GAGAL-TERTUTUP: badan asli tidak pernah dikirim
            # (dulu satu `try` membungkus urai + penyamaran, dan `ValueError` redaktor mengirim angka utuh).
            try:
                if od_redact:
                    data = odp.redact_od(data, await odp.nama_mitra()) if is_od else odp.redact_so(data)
                if sampel:
                    data = penyaji.saring_jawaban(data, hak)
                if hidden_attr:
                    data = fv.redact(data, hidden_attr)
                    if "supplier" in hidden_attr and path.startswith(nama_pemasok.JALUR):   # G2-D — nama di dalam teks
                        data = nama_pemasok.samarkan(data, await nama_pemasok.pola())
                if hidden_nom:
                    data = nominal.samarkan_jalur(data, jenis, hidden_nom, path=path)
                if hpp:
                    data = nominal.buang_hpp(data, path)
                if gudang:
                    uid = await nominal.id_pembaca(token) if path.startswith(nominal.ISIAN_GUDANG) else ""
                    data = nominal.samarkan_gudang(data, path, uid)
                content = json.dumps(data, ensure_ascii=False, default=str).encode()
            except Exception:  # noqa: BLE001 — apa pun galatnya, angka asli tidak boleh lolos
                _log.exception("[redaksi] penyamaran %s gagal — respons ditahan", path)
                return Response(content=json.dumps({"detail": PESAN_GAGAL}, ensure_ascii=False).encode(),
                                status_code=500, media_type="application/json")
        headers = [h for h in response.raw_headers if h[0].lower() != b"content-length"]
        headers.append((b"content-length", str(len(content)).encode()))
        if hidden_attr:
            headers.append((b"x-kn-fields-hidden", ",".join(sorted(hidden_attr)).encode()))
        if od_redact:
            headers.append((b"x-kn-od-cost-hidden", b"1"))
        if gudang and not hidden_nom:
            headers.append((nreg.HEADER.lower().encode(), b"gudang"))
        if hidden_nom:   # kelompok yang BENAR-BENAR disamarkan (meja: per antrean); tanpa penanda = tidak ada yang kena
            kena = data.get(nreg.FLAG) if isinstance(data, dict) and content is not body else sorted(hidden_nom)
            if kena:
                headers.append((nreg.HEADER.lower().encode(), ",".join(kena).encode()))
        out = Response(content=content, status_code=response.status_code)
        out.raw_headers = headers
        return out
