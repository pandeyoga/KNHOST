"""G5-B (putaran 6) — membagikan barang yang baru bebas ke pesanan yang menunggu, di satu tempat.

Kenapa ada: pesanan batal, tahanan lepas, order makloon batal, barang lulus periksa mutu: semuanya membebaskan roll, dan tiap
pintu dulu harus ingat menawarkannya sendiri (order makloon dan penyisihan lupa). Pengisiannya juga ikut ditunggu orang yang
menekan tombol: 40 pesanan yang menunggu = setengah menit.

Aturannya:
* Roll yang bebas sudah bertuan sejak saat itu juga: `hak_roll.hitung` membaginya dari roll dan antrean yang ada. Yang dikerjakan
  di sini hanya memindahkannya ke pesanan pemiliknya, jadi boleh menyusul.
* Penawarannya dipasang di tempat rollnya mendarat: `roll_state.transition` menuju Tersedia dan `roll_service.rebuild_balance`
  yang angka Tersedianya naik (`catat`). Pintu baru ikut dengan sendirinya. Yang tidak lewat keduanya (penyisihan dilepas,
  ikatan berubah) memanggil `tawarkan`.
* Selama satu permintaan, barangnya hanya dicatat: di memori dan di niatnya (`niat_transaksi` jenis `bagi_pending`, ditulis
  sebelum rollnya bebas). Dibagikan sesudah jawabannya terkirim. Server mati di antaranya: `niat.sapu` melanjutkan.
* Jawabannya membawa kepala `X-Pending-Dibagikan: <jumlah pesanan>`; layar memberi tahu penekannya.
* Di luar permintaan (skrip, uji yang memanggil layanan langsung) `tawarkan` membagikan saat itu juga dan `catat` diam.
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from core_utils import new_id
from db import db
from services import baca_sekali, pegangan

logger = logging.getLogger(__name__)
KEPALA = "X-Pending-Dibagikan"
JENIS = "bagi_pending"
Pasangan = Tuple[str, str]   # (PT, barang)
_TULIS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class _Kumpulan:
    """Barang yang rollnya bebas selama satu permintaan atau satu pekerjaan terjadwal."""

    def __init__(self, pekerja: bool = False):
        self.pekerja = pekerja                 # sedang membagikan: roll yang ia sentuh sendiri tidak dicatat lagi
        self.semua: Set[Pasangan] = set()
        self.tertulis: Set[Pasangan] = set()   # sudah ada di niatnya
        self.niat: Optional[Dict[str, Any]] = None
        self._satu = asyncio.Lock()

    async def tambah(self, pasangan: Iterable[Pasangan]) -> None:
        baru = {p for p in pasangan if all(p)}
        self.semua |= baru
        if self.pekerja or not baru - self.tertulis:
            return
        async with self._satu:
            perlu = [p for p in sorted(baru - self.tertulis) if await _ada_yang_menunggu(p)]
            if not perlu:
                return
            from services import niat
            isi = [{"pt": pt, "barang": pid} for pt, pid in perlu]
            if self.niat is None:
                p = await db.products.find_one({"id": perlu[0][1]}, {"_id": 0, "sku": 1, "name": 1}) or {}
                with pegangan.lingkup():   # G7-T — catatan sampingan: diteruskan penyapu tidak menghentikan aksi induknya
                    self.niat = await niat.mulai(JENIS, new_id("bagi"), entity_id=perlu[0][0], isi={"pasangan": isi}, actor=niat.SISTEM,
                                                 number=p.get("sku") or p.get("name") or "")
            else:
                await db[niat.COLL].update_one({"id": self.niat["id"]}, {"$addToSet": {"isi.pasangan": {"$each": isi}}})
            self.tertulis |= set(perlu)


_kini: ContextVar[Optional[_Kumpulan]] = ContextVar("roll_baru_bebas", default=None)


async def _ada_yang_menunggu(p: Pasangan) -> bool:
    from services import versi_warna   # VP-3 — yang menunggu versi lain dari warna yang sama tidak diisi, tetapi salesnya dikabari
    from services.backorder_service import ACTIVE

    async def ada(barang: Any) -> bool:
        return bool(await db.sales_orders.find_one({"has_backorder": True, "status": {"$in": ACTIVE}, "entity_id": p[0],
                                                    "backorders.product_id": barang}, {"_id": 1}))
    return await ada(p[1]) or bool((lain := await versi_warna.id_versi_lain(p[1])) and await ada({"$in": lain}))


async def catat(pasangan: Iterable[Pasangan], ulang: bool = False) -> None:
    """Kait: roll barang-barang ini akan atau baru saja bebas. Tidak pernah menggagalkan aksinya."""
    kumpul = _kini.get()
    if kumpul is None or kumpul.pekerja:
        return
    try:   # yang tadi tidak ditunggu siapa pun tidak ditanyakan lagi tiap roll; `tawarkan` di akhir aksinya bertanya ulang
        await kumpul.tambah(p for p in set(pasangan) if ulang or p not in kumpul.semua)
    except Exception as exc:  # noqa: BLE001 — barangnya tetap milik antreannya; job "Barang Pending Siap" mengisikannya
        logger.warning("[pembagian] barang yang baru bebas belum tercatat: %s", exc)


async def tawarkan(pasangan: Iterable[Pasangan]) -> None:
    """Pintu yang memanggil sendiri: dibagikan sesudah permintaannya dijawab, atau sekarang bila tidak ada permintaan. Tidak
    pernah menggagalkan aksinya."""
    pasangan = [p for p in dict.fromkeys(pasangan) if all(p)]
    if _kini.get() is None:
        await _bagikan_aman(pasangan)
    elif pasangan:
        kumpul = _kini.get()
        if kumpul.pekerja:
            await kumpul.tambah(pasangan)
        else:
            await catat(pasangan, ulang=True)


async def catat_roll(saring: Dict[str, Any], jadi: Optional[Dict[str, Any]] = None) -> None:
    """`catat` untuk roll-roll yang cocok `saring`, dibaca SEBELUM mereka bebas. `jadi` = kolom yang ikut berubah."""
    if _kini.get() is None or _kini.get().pekerja:
        return
    jadi = jadi or {}
    rows = await db.inventory_rolls.find(saring, {"_id": 0, "product_id": 1, "owner_entity_id": 1}).to_list(None)
    await catat({(jadi.get("owner_entity_id") or r.get("owner_entity_id") or "", jadi.get("product_id") or r.get("product_id") or "")
                 for r in rows})


def sedang_membagikan() -> bool:
    return bool(_kini.get() and _kini.get().pekerja)


@asynccontextmanager
async def kumpulkan():
    """Pekerjaan terjadwal: barang yang bebas selama pekerjaannya dibagikan sekali di akhir."""
    if _kini.get() is not None:
        yield
        return
    kumpul = _Kumpulan()
    tanda = _kini.set(kumpul)
    try:
        yield
    finally:
        _kini.reset(tanda)
    await _tuntaskan(kumpul)


async def _tuntaskan(kumpul: _Kumpulan) -> int:
    """Bagikan yang terkumpul lalu tutup niatnya. Gagal: niatnya dibiarkan, dilanjutkan `niat.sapu`. → jumlah pesanan terisi."""
    if not kumpul.tertulis:
        return 0
    from services import niat
    try:
        with pegangan.lingkup():   # G7-T — berjalan sesudah lingkup permintaannya ditutup
            n = await bagikan(sorted(kumpul.tertulis))
            await niat.tutup(kumpul.niat)
        return n
    except Exception as exc:  # noqa: BLE001
        logger.warning("[pembagian] barang yang baru bebas belum dibagikan, dicoba lagi: %s", exc)
        return 0


async def _bagikan_aman(pasangan: Iterable[Pasangan]) -> None:
    try:   # pemanggil mungkin memegang kunci pesanan lain, jadi yang sibuk tidak ditunggu
        await bagikan(pasangan, tunggu=0)
    except Exception as exc:  # noqa: BLE001 — aksinya sudah tersimpan; job "Barang Pending Siap" mengulang
        logger.warning("[pembagian] barang yang baru bebas belum dibagikan: %s", exc)


#: Satu pembagian per barang × PT dalam proses ini; yang datang berikutnya tinggal melihat bahwa barangnya sudah habis dibagi.
_giliran: Dict[Pasangan, List[Any]] = {}


@asynccontextmanager
async def _bergiliran(p: Pasangan):
    isi = _giliran.setdefault(p, [asyncio.Lock(), 0])
    isi[1] += 1
    try:
        async with isi[0]:
            yield
    finally:
        isi[1] -= 1
        if not isi[1]:
            _giliran.pop(p, None)


@baca_sekali.selama_jalan
async def bagikan(pasangan: Iterable[Pasangan], tunggu: float = 2.0) -> int:
    """Ikatan kedatangan dihitung ulang, lalu roll yang bebas diisikan ke pesanan pemiliknya (`backorder_service`). Barang yang
    pengisiannya sempat tertunda karena pesanannya terkunci ikut dikerjakan. → jumlah pesanan yang terisi."""
    from services import alokasi_pesanan as ap, backorder_service as bo
    from services.doc_events import oleh_sistem
    pekerja = _Kumpulan(pekerja=True)
    tanda = _kini.set(pekerja)
    selesai: Set[Pasangan] = set()
    terisi = 0
    antre = [p for p in dict.fromkeys(pasangan) if all(p)]
    try:
        with oleh_sistem("Barang yang baru bebas dibagikan"):
            while antre:
                p = antre.pop(0)
                async with _bergiliran(p):
                    await ap.segarkan_ikatan(p[0], [p[1]])
                    terisi += (await bo.auto_fulfill_backorders(
                        p[1], p[0], tunggu=tunggu, reason="Pending terisi dari barang yang baru bebas"))["orders_touched"]
                selesai.add(p)
                antre += [x for x in sorted(pekerja.semua) if x not in selesai and x not in antre]
    finally:
        _kini.reset(tanda)
    return terisi


async def lanjutkan(n: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Pelanjut `niat.PELANJUT_NIAT`: servernya mati sesudah rollnya bebas dan sebelum selesai dibagikan."""
    from services import niat
    terisi = await bagikan([(p["pt"], p["barang"]) for p in n["isi"]["pasangan"]])
    await niat.tutup(n)
    return {"orders_touched": terisi}


@baca_sekali.selama_jalan
async def _berapa(kumpul: _Kumpulan) -> int:
    """Berapa pesanan yang akan menerima barang yang baru bebas. Sekali hitung per PT."""
    from services import hak_roll
    pesanan: Set[str] = set()
    for pt in sorted({a for a, _ in kumpul.tertulis}):
        hak = await hak_roll.hitung([b for a, b in sorted(kumpul.tertulis) if a == pt], pt)
        pesanan |= {so for so, _, _ in hak.pemilik()}
    return len(pesanan)


class PembagianMiddleware:
    """Lapisan ASGI: mengumpulkan barang yang bebas selama satu permintaan, menyebut jumlah pesanan yang akan menerimanya di kepala
    jawaban, lalu membagikannya sesudah jawabannya terkirim."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("method") not in _TULIS or not (scope.get("path") or "").startswith("/api/"):
            return await self.app(scope, receive, send)
        kumpul = _Kumpulan()

        async def kirim(pesan):
            if pesan["type"] == "http.response.start" and kumpul.tertulis and 200 <= int(pesan.get("status") or 0) < 300:
                try:
                    n = await _berapa(kumpul)
                    if n:
                        pesan = {**pesan, "headers": [*pesan.get("headers", []), (KEPALA.lower().encode(), str(n).encode())]}
                except Exception as exc:  # noqa: BLE001 — kepalanya hanya keterangan
                    logger.warning("[pembagian] jumlah pesanan yang menerima barang belum terhitung: %s", exc)
            await send(pesan)

        tanda = _kini.set(kumpul)
        try:
            await self.app(scope, receive, kirim)
        finally:
            _kini.reset(tanda)
        if await _tuntaskan(kumpul):
            _kabari_layar(kumpul)


def _kabari_layar(kumpul: _Kumpulan) -> None:
    """Pesanan yang baru terisi terlihat di layar yang sedang terbuka tanpa dimuat ulang."""
    from services import live_topics
    from services.live_bus import bus
    try:
        bus.publish(live_topics.topics_for("/api/sales-orders"), entity_ids=sorted({pt for pt, _ in kumpul.tertulis}), exact=True)
    except Exception as exc:  # noqa: BLE001 — sinyal tidak boleh menggagalkan apa pun
        logger.warning("[pembagian] sinyal layar gagal diabaikan: %s", exc)
