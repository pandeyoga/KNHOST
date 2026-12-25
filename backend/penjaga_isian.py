"""Penjaga isian tersembunyi (G2-D) — memeriksa hasil tulisan, bukan bentuk rutenya.

`services/isian_tersembunyi.py` mengembalikan isian tersembunyi di rute yang terdaftar. Rute baru yang lupa didaftarkan,
impor, dan keputusan yang menulis dokumen lain tidak lewat sana. Modul ini memasang satu penjaga di penulis MongoDB (dipanggil
`db.py`): bila yang sedang menyimpan tidak melihat sebagian isi dokumennya, dokumen dibandingkan sebelum dan sesudah ditulis.

Pelanggaran = isian yang tidak tampil baginya
  · menjadi kosong atau 0 ("hilang"),
  · menjadi persis seperti yang ia ketik ("diketik"), atau
  · bertukar dengan baris lain ("tertukar");
  · di impor berkas (isinya tidak terbaca di sini): berubah apa pun.
Hitungan ulang server (total, sisa, HPP rata-rata) bukan pelanggaran.

Saat uji, pelanggaran menggagalkan ujinya (`tests_mem/conftest.py`). Saat produksi hanya ditulis ke log, tanpa nilainya:
pekerjaan orang tidak pernah dihentikan penjaga ini. Tulisan yang memang mengosongkan isian tersembunyi:

    with penjaga_isian.boleh("roll kembali ke pemasok: alokasinya dilepas"):
        await db.goods_receipts.update_one(...)

Batas: hanya koleksi di `alamat_baca()`; tulisan yang mengenai lebih dari `BANYAK` dokumen sekali jalan, dokumen yang baru
dibuat, `bulk_write`, dan tugas di luar permintaan pengguna tidak diperiksa.
"""
from __future__ import annotations

import asyncio
import copy
import logging
import re
from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Deque, Dict, Iterator, List, Optional, Tuple

log = logging.getLogger("penjaga_isian")
BANYAK = 20
METODE = ("update_one", "update_many", "replace_one", "find_one_and_update", "find_one_and_replace")
#: Pelanggaran terakhir, dibaca kerangka uji. Isinya tempat dan nama isian, tidak pernah nilainya.
CATATAN: Deque[str] = deque(maxlen=200)
_boleh: "ContextVar[str]" = ContextVar("kn_boleh_isian", default="")

#: Koleksi berisian tersembunyi yang tidak punya rute di `isian_tersembunyi.DAFTAR` → alamat bacanya (menentukan yang tidak tampil).
TAMBAHAN: Dict[str, str] = {
    "purchase_requisitions": "/api/purchase-requisitions/x",
    "customers": "/api/customers/x",
    "makloon_orders": "/api/makloon-orders/x",
    "special_orders": "/api/special-orders/x",
    "sample_orders": "/api/sample-orders/x",
    "sales_returns": "/api/sales-returns/x",
    "entity_prices": "/api/pricelist/x",
    "customer_prices": "/api/customer-prices/x",
}
#: Tulisan yang hanya menyentuh isian ini tidak mungkin menghapus isian tersembunyi: tidak dibaca ulang.
_RINGAN = frozenset({"status", "updated_at", "updated_by", "version", "timeline", "saga_lock", "history", "notes", "approval_status"})
#: Angka yang selalu dihitung server dari isian lain; boleh menjadi 0 (mis. sisa yang sudah lunas).
_HITUNGAN = re.compile(r"total|subtotal|outstanding|remaining|sisa|paid|balance|_value$|^value|terbayar|nilai|drawdown|wac|avg|^dpp|^ppn|tax|shrink")
_PENGENAL = ("line_id", "roll_id", "id", "line_no", "seq", "supplier_id", "product_id")
_HILANG = object()


@contextmanager
def boleh(alasan: str) -> Iterator[None]:
    """Tulisan di dalamnya memang mengosongkan atau mengganti isian yang tidak dilihat pelakunya; `alasan` wajib."""
    if not alasan.strip():
        raise ValueError("sebutkan alasannya")
    tanda = _boleh.set(alasan)
    try:
        yield
    finally:
        _boleh.reset(tanda)


def alamat_baca() -> Dict[str, str]:
    """Koleksi yang dijaga → alamat membaca satu dokumennya."""
    from services.isian_tersembunyi import DAFTAR
    out = dict(TAMBAHAN)
    for r in DAFTAR:
        jalur = r.jalur.split("/lines/{baris}")[0]
        if r.metode == "POST":
            jalur = jalur.rsplit("/", 1)[0]
        out[r.koleksi] = re.sub(r"\{\w+\}", "x", jalur)
    return out


_ALAMAT: Dict[str, str] = {}


def _kosong(v: Any) -> bool:
    from services.isian_tersembunyi import _kosong as kosong
    return kosong(v)


def _ketikan(badan: Any, out: Optional[Dict[str, List[Any]]] = None) -> Dict[str, List[Any]]:
    out = {} if out is None else out
    if isinstance(badan, list):
        for x in badan:
            _ketikan(x, out)
    elif isinstance(badan, dict):
        for k, v in badan.items():
            if isinstance(v, (dict, list)):
                _ketikan(v, out)
            elif not _kosong(v):
                out.setdefault(k, []).append(v)
    return out


def _sama(a: Any, b: Any) -> bool:
    if a == b:
        return True
    try:
        return abs(float(a) - float(b)) < 1e-9
    except (TypeError, ValueError):
        return False


def _baris(lama: List[Any], baru: List[Any]) -> Optional[List[Tuple[int, int]]]:
    """Pasangan indeks menurut pengenal barisnya; `None` = barisnya tidak berpengenal."""
    for k in _PENGENAL:
        kl, kb = [x.get(k) for x in lama], [x.get(k) for x in baru]
        if all(v not in (None, "") for v in kl) and len(set(map(str, kl))) == len(kl) and any(v not in (None, "") for v in kb):
            letak = {str(v): i for i, v in enumerate(kb)}
            return [(i, letak[str(v)]) for i, v in enumerate(kl) if str(v) in letak]
    return None


def bandingkan(lama: Any, tampak: Any, baru: Any, ketik: Optional[Dict[str, List[Any]]], jalur: str = "") -> List[str]:
    """Isian yang tidak tampil (`lama` ≠ `tampak`) dan rusak di `baru`: `"items.price (hilang)"`. `ketik=None` = impor berkas."""
    salah: List[str] = []
    if isinstance(lama, dict) and isinstance(tampak, dict) and isinstance(baru, dict):
        for k, v in lama.items():
            t, b, sini = tampak.get(k, _HILANG), baru.get(k, _HILANG), f"{jalur}.{k}".lstrip(".")
            if t == v or _kosong(v) or _HITUNGAN.search(k):
                continue
            if isinstance(v, (dict, list)) and type(t) is type(v) and len(t) and any(isinstance(x, (dict, list)) for x in (v.values() if isinstance(v, dict) else v)):
                salah += bandingkan(v, t, b, ketik, sini)
            elif isinstance(t, str) and "•" in t and t.strip("Rp •"):
                continue   # teks yang sebagian tampil boleh ditulis ulang
            elif b is _HILANG or _kosong(b):
                salah.append(f"{sini} (hilang)")
            elif not _sama(v, b) and ketik is None:
                salah.append(f"{sini} (berubah oleh impor)")
            elif not _sama(v, b) and any(_sama(b, x) for x in (ketik or {}).get(k, ())):
                salah.append(f"{sini} (diketik)")
        return salah
    if isinstance(lama, list) and isinstance(tampak, list) and isinstance(baru, list) and len(lama) == len(tampak):
        if not all(isinstance(x, dict) for x in [*lama, *tampak, *baru]):
            return salah
        pasangan = _baris(lama, baru)
        if pasangan is not None:
            for i, j in pasangan:
                salah += bandingkan(lama[i], tampak[i], baru[j], ketik, jalur)
                for k, v in lama[i].items():
                    b = baru[j].get(k)
                    if tampak[i].get(k, _HILANG) != v and not isinstance(v, (dict, list)) and not _kosong(v) and not _sama(v, b) and not _kosong(b) \
                            and not _HITUNGAN.search(k) and any(_sama(b, x.get(k)) for n, x in enumerate(lama) if n != i):
                        salah.append(f"{jalur}.{k} (tertukar)")
            return salah
        for k in {k for a, t in zip(lama, tampak) for k, v in a.items() if t.get(k, _HILANG) != v and not _HITUNGAN.search(k)}:
            ada, kini = (sum(not _kosong(x.get(k)) for x in xs) for xs in (lama, baru))
            if kini < min(ada, len(baru)):
                salah.append(f"{jalur}.{k} (hilang)")
    return salah


def _tersentuh(ubah: Any) -> bool:
    if not isinstance(ubah, dict) or not any(k.startswith("$") for k in ubah):
        return True   # dokumen utuh atau pipa agregasi
    return any(str(f).split(".")[0] not in _RINGAN for op, isi in ubah.items() if isinstance(isi, dict) for f in isi)


async def _periksa(koleksi: Any, p: Any, samar: Any, sebelum: List[Dict[str, Any]], sesi: Any) -> None:
    from services import isian_tersembunyi as it, redaksi_respons as rr
    rute, _ = it.rute_untuk(p.metode, p.path)
    ketik = None if p.diketik is None and "impor" in p.path else {} if rute and rute.ketikan_lolos else _ketikan(p.diketik)
    kini = {d["_id"]: d async for d in koleksi.find({"_id": {"$in": [d["_id"] for d in sebelum]}}, **sesi)}
    for lama in sebelum:
        baru = kini.get(lama["_id"])
        if baru is None or baru == lama:
            continue
        isi = {k: v for k, v in lama.items() if k != "_id"}
        for s in sorted(set(bandingkan(isi, await rr.terapkan(copy.deepcopy(isi), samar), baru, ketik))):
            kata = f"{p.metode} {p.path}: {koleksi.name}/{lama.get('id') or lama.get('template_id') or lama.get('customer_id') or '?'} {s}"
            CATATAN.append(kata)
            log.warning("[penjaga_isian] isian yang tidak tampil bagi penyimpannya berubah: %s", kata)


def pasang(contoh: Any) -> None:
    """Pasang penjaga pada kelas koleksi `contoh` (Motor; database tiruan saat uji). Sekali per proses."""
    kelas = type(contoh)
    if getattr(kelas, "_penjaga_isian", False):
        return

    def bungkus(nama: str) -> None:
        asli = getattr(kelas, nama)

        def tulis(self, saring, *a, **kw):
            from services import isian_tersembunyi as it   # sesudah `db` siap
            p = it.PENULIS.get()
            if p is None or _boleh.get():
                return asli(self, saring, *a, **kw)
            if not _ALAMAT:
                _ALAMAT.update(alamat_baca())
            jalur = _ALAMAT.get(self.name)
            ubah = a[0] if a else kw.get("update", kw.get("replacement"))
            if not jalur or not _tersentuh(ubah):
                return asli(self, saring, *a, **kw)

            async def jalan():
                samar, sebelum, sesi = None, [], {"session": kw["session"]} if kw.get("session") else {}
                try:
                    from services import redaksi_respons as rr
                    samar = await rr.samaran(jalur, p.token)
                    if samar.ada:
                        n = BANYAK + 1 if nama == "update_many" else 1
                        sebelum = [d async for d in self.find(saring, **sesi).limit(n)]
                        sebelum = copy.deepcopy(sebelum) if len(sebelum) <= BANYAK else []
                except Exception:  # noqa: BLE001 — penjaga tidak pernah menghalangi tulisannya
                    log.exception("[penjaga_isian] %s belum bisa dibaca sebelum ditulis", self.name)
                hasil = await asli(self, saring, *a, **kw)
                if sebelum:
                    try:
                        await _periksa(self, p, samar, sebelum, sesi)
                    except Exception:  # noqa: BLE001
                        log.exception("[penjaga_isian] %s belum bisa diperiksa", self.name)
                return hasil
            return asyncio.ensure_future(jalan())   # Motor menjalankan perintahnya walau tidak ditunggu
        tulis.__name__ = nama
        setattr(kelas, nama, tulis)
    for nama in METODE:
        bungkus(nama)
    kelas._penjaga_isian = True
