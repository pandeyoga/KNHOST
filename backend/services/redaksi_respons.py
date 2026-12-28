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
tidak pernah boleh tersimpan sebagai harga. G2-D — isian tersembunyi yang dikirim kosong atau 0 dikembalikan ke nilai
tersimpannya sebelum rute berjalan (`services/isian_tersembunyi.py`).
"""
from __future__ import annotations

import json
import logging
from typing import Any, FrozenSet, NamedTuple, Optional, Set
from urllib.parse import parse_qsl, urlencode

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

import nominal_registry as nreg
from services import field_visibility as fv
from services import beli_tertutup, catatan_artikel, isian_tersembunyi, nama_pemasok, nominal, samar_berkas
from services.badan_permintaan import berisi_json
from services import od_pricing_service as odp
from services import penyaji_sample as penyaji

_log = logging.getLogger("redaksi")
#: M-2 — kalimat bila penyamaran gagal (respons ditahan, bukan dikirim utuh).
PESAN_GAGAL = ("Data ini memuat nilai yang harus disamarkan untuk peran Anda, tetapi penyamaran gagal sehingga data "
               "ditahan. Coba lagi; bila berulang, laporkan ke Admin.")
_TULIS = ("POST", "PUT", "PATCH")
#: Jalur yang badan tulisnya boleh memuat "••••" (rahasia integrasi yang tersamar ditulis ulang apa adanya, sesi).
_TULIS_BEBAS = ("/api/auth", "/api/integrations", "/api/admin/integrations", "/api/settings/integrations")


class Samaran(NamedTuple):
    """Yang disembunyikan dari pemilik sesi `token` di jalur `path` (dipakai respons dan `isian_tersembunyi`)."""
    path: str
    token: str
    atribut: Set[str] = frozenset()
    biaya_od: bool = False
    jenis: Optional[str] = None
    nominal: FrozenSet[str] = frozenset()
    hpp: bool = False
    gudang: bool = False
    sampel: Optional[penyaji.Hak] = None   # G6-A — hak baca sample R&D bila ada bagian yang tertutup
    beli: bool = False                     # T-26 — isi pembelian di dokumen yang bukan PO (`beli_tertutup`)
    catatan: bool = False                  # PRODUK-1 — catatan pendaftaran barang (`catatan_artikel.jaring`)

    @property
    def ada(self) -> bool:
        return bool(self.atribut or self.biaya_od or self.nominal or self.hpp or self.gudang or self.sampel or self.beli or self.catatan)


async def samaran(path: str, token: str) -> Samaran:
    atribut = set() if path.startswith(fv.EXEMPT_PREFIXES) else await fv.hidden_for_token(token)
    # biaya Pesanan Khusus (P2.5)
    biaya_od = path.startswith((odp.OD_PATH, odp.SO_PATH)) and not await odp.can_view_cost_token(token)
    # nominal (G3-C)
    jenis = nominal.jalur_untuk(path)
    tersembunyi = await nominal.tersembunyi_token(token)
    kelompok = nominal.kena_jalur(jenis, tersembunyi) if jenis and not path.endswith(nreg.HITUNGAN_DOKUMEN) else frozenset()
    hak = await penyaji.hak_untuk_token(token)
    # harga modal di semua respons (G1-E, O3-4); uang di pintu gudang (G3-A); sample R&D (G6-A)
    return Samaran(path, token, atribut, biaya_od, jenis, kelompok, nominal.saring_hpp(path, tersembunyi),
                   nominal.saring_gudang(path) and await nominal.pembaca_gudang_token(token), None if all(hak) else hak,
                   not await beli_tertutup.boleh_token(token), not await catatan_artikel.boleh_token(token))


async def terapkan(data: Any, s: Samaran) -> Any:
    """Isi respons/dokumen seperti yang dibaca pemilik sesi itu."""
    path = s.path
    if s.biaya_od:
        data = odp.redact_od(data, await odp.nama_mitra()) if path.startswith(odp.OD_PATH) else odp.redact_so(data)
    if s.sampel:
        data = penyaji.saring_jawaban(data, s.sampel)
    if s.beli:
        data = beli_tertutup.saring(data)
    if s.catatan:
        data = catatan_artikel.jaring(data)
    if s.atribut:
        await fv.ensure_product_grades(data, s.atribut)   # G5-D — hanya barang yang disebut isinya
        data = fv.redact(data, s.atribut)
        if "supplier" in s.atribut and path.startswith(nama_pemasok.JALUR):   # G2-D — nama di dalam teks
            data = nama_pemasok.samarkan(data, await nama_pemasok.pola())
        if "supplier" in s.atribut and path.startswith(fv.JALUR_TANPA_ID_PEMASOK):
            data = fv.tanpa_id_pemasok(data)
    if s.nominal:
        data = nominal.samarkan_jalur(data, s.jenis, s.nominal, path=path)
    if s.hpp:
        data = nominal.buang_hpp(data, path)
    if s.gudang:
        uid = await nominal.id_pembaca(s.token) if path.startswith(nominal.ISIAN_GUDANG) else ""
        data = nominal.samarkan_gudang(data, path, uid)
    return data


def _json(text: str, status: int = 400) -> Response:
    return Response(content=text.encode(), status_code=status, media_type="application/json")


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
        if request.method not in (*_TULIS, "DELETE"):
            return await self._jawab(request, call_next, path, token)
        diketik = None
        if request.method in _TULIS and not path.startswith(_TULIS_BEBAS) and berisi_json(request.headers.get("content-type")):
            raw = await request.body()
            try:
                diketik = json.loads(raw) if raw else {}
            except ValueError:   # bukan JSON sah: rutenya sendiri yang menolak
                pass
            if nominal.ada_penanda(diketik):
                return _json(json.dumps({"detail": nominal.PESAN_PENANDA}, ensure_ascii=False))
            try:
                aman = await isian_tersembunyi.jaga(request.method, path, raw, token)
            except isian_tersembunyi.IsianTertutup as exc:
                return _json(json.dumps({"detail": str(exc)}, ensure_ascii=False), 403)
            if aman is not raw:
                request._body = aman   # noqa: SLF001 — badan yang diteruskan ke rute
                request.scope["headers"] = [h for h in request.scope["headers"] if h[0].lower() != b"content-length"] + [
                    (b"content-length", str(len(aman)).encode())]
        # Penyimpannya dikenal sampai ke lapisan data: `isian_tersembunyi.mata/diketik` dan `penjaga_isian`.
        tanda = isian_tersembunyi.PENULIS.set(isian_tersembunyi.Penulis(request.method, path, token, diketik))
        try:
            return await self._jawab(request, call_next, path, token)
        finally:
            isian_tersembunyi.PENULIS.reset(tanda)

    async def _jawab(self, request, call_next, path: str, token: str) -> Response:
        s = await samaran(path, token)
        # ── atribut stok (L01) ─────────────────────────────────────────────────────────────────────────────────
        if s.atribut:
            if "lot" in s.atribut and path.startswith("/api/lots"):
                return Response(content=json.dumps({"detail": "Registri LOT tidak tersedia untuk peran Anda."}).encode(),
                                status_code=403, media_type="application/json")
            drop = fv.query_keys_for(s.atribut, path)   # KODE — penyaring pemasok hanya di jalur produk & katalog
            qs = parse_qsl(request.scope.get("query_string", b"").decode(), keep_blank_values=True)
            if any(k in drop for k, _ in qs):
                request.scope["query_string"] = urlencode([(k, v) for k, v in qs if k not in drop]).encode()
        if not s.ada:
            return await call_next(request)
        response = await call_next(request)
        tipe_isi = response.headers.get("content-type", "")
        if not (tipe_isi and berisi_json(tipe_isi)):
            if s.atribut and samar_berkas.jenis(tipe_isi) and not path.startswith(samar_berkas.SUDAH_SAMAR):
                return await _berkas(response, tipe_isi, s.atribut, path)   # G5-D — unduhan seperti layarnya
            return response
        body = b"".join([chunk async for chunk in response.body_iterator])
        s = s._replace(hpp=s.hpp and nominal.mungkin_ada_hpp(body), sampel=s.sampel if penyaji.mungkin_ada(body) else None,
                       beli=s.beli and beli_tertutup.mungkin_ada(body), catatan=s.catatan and catatan_artikel.mungkin_ada(body))
        if not s.ada:   # tidak ada yang perlu disaring → dikirim apa adanya
            return _ulang(response, body)
        data = None
        try:
            data = json.loads(body)
        except ValueError:   # badan bukan JSON (berkas, teks) — diteruskan apa adanya, tidak ada yang disamarkan
            content = body
        else:
            # Tinjauan akhir G3 (M-2) — galat di langkah penyamaran = GAGAL-TERTUTUP: badan asli tidak pernah dikirim
            # (dulu satu `try` membungkus urai + penyamaran, dan `ValueError` redaktor mengirim angka utuh).
            try:
                data = await terapkan(data, s)
                content = json.dumps(data, ensure_ascii=False, default=str).encode()
            except Exception:  # noqa: BLE001 — apa pun galatnya, angka asli tidak boleh lolos
                _log.exception("[redaksi] penyamaran %s gagal — respons ditahan", path)
                return Response(content=json.dumps({"detail": PESAN_GAGAL}, ensure_ascii=False).encode(),
                                status_code=500, media_type="application/json")
        headers = [h for h in response.raw_headers if h[0].lower() != b"content-length"]
        headers.append((b"content-length", str(len(content)).encode()))
        if s.atribut:
            headers.append((b"x-kn-fields-hidden", ",".join(sorted(s.atribut)).encode()))
        if s.biaya_od:
            headers.append((b"x-kn-od-cost-hidden", b"1"))
        if s.gudang and not s.nominal:
            headers.append((nreg.HEADER.lower().encode(), b"gudang"))
        if s.nominal:   # kelompok yang BENAR-BENAR disamarkan (meja: per antrean); tanpa penanda = tidak ada yang kena
            kena = data.get(nreg.FLAG) if isinstance(data, dict) and content is not body else sorted(s.nominal)
            if kena:
                headers.append((nreg.HEADER.lower().encode(), ",".join(kena).encode()))
        out = Response(content=content, status_code=response.status_code)
        out.raw_headers = headers
        return out
