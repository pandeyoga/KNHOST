"""G2-D — SATU pintu tulis-balik: isian yang disembunyikan dari pembacanya tidak tertimpa saat ia menyimpan formulirnya.

Layar yang nilainya disamarkan mengirim kembali kosong, 0, atau tanpa isian itu sama sekali. Dulu rute penyimpannya
menganggap itu isian baru, sehingga nilai yang sudah ada hilang. Middleware `redaksi_respons` memanggil `jaga` sebelum rute
berjalan: dokumen tersimpan disamarkan dengan aturan yang sama seperti saat dibaca akun itu, lalu badan permintaan
dibandingkan dengannya.

- Isian tersembunyi yang kosong, 0, tidak dikirim, atau sama dengan yang tampil → diganti nilai tersimpan.
- Isian tersembunyi yang diketik padahal sudah terisi → ditolak: yang tidak melihat nilainya tidak bisa menggantinya.
- Isian yang tampil, isian yang masih kosong di dokumennya, dan baris baru → apa adanya.

Rute baru yang menimpa isian tersamar didaftarkan di `DAFTAR` (uji `test_GB_G2-D_simpan` memeriksa kelengkapannya).
"""
from __future__ import annotations

import copy
import json
import re
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

from nominal_registry import MASK, MASK_RP

PESAN = ("{isian} sudah terisi dan tidak tampil untuk akun Anda, jadi tidak bisa diganti dari sini. Kosongkan isian itu lalu "
         "simpan lagi, atau minta rekan yang boleh melihatnya untuk mengubahnya.")
_NAMA = (("tariff", "Tarif"), ("cost", "Biaya"), ("amount", "Jumlah uang"), ("pokok", "Harga pokok"), ("price", "Harga"),
         ("harga", "Harga"), ("rate", "Tarif"), ("supplier", "Pemasok"), ("grade", "Grade"), ("lot", "Lot"), ("origin", "Asal"))
#: Kunci pengenal baris, dicoba berurutan; tanpa pengenal, baris dicocokkan menurut urutannya bila banyaknya sama.
_PENGENAL = ("line_id", "roll_id", "id", "line_no", "seq", "product_id", "code", "kode", "label", "name")
_HILANG = object()


class IsianTertutup(ValueError):
    """Isian tersembunyi yang sudah terisi diketik ulang."""

    def __init__(self, kunci: str):
        nama = next((n for potong, n in _NAMA if potong in kunci), "Isian ini")
        super().__init__(PESAN.format(isian=nama))


#: Isian tersembunyi yang tidak ikut dikirim: `BARIS` = dilengkapi di dalam baris dan objek bersarang (selalu ditulis utuh),
#: `SEMUA` = juga di kepala (rutenya mengganti seluruh isi), `TIDAK` = "tidak dikirim" sudah berarti "tidak berubah".
BARIS, SEMUA, TIDAK = "baris", "semua", "tidak"


class Rute(NamedTuple):
    metode: str
    jalur: str                       # `{id}` = pengenal dokumen; nama lain boleh dipakai `bagian`
    koleksi: str
    lengkapi: str = BARIS            # isian tersembunyi yang TIDAK dikirim: dilengkapi di mana (lihat di atas)
    bagian: Optional[Callable[[Dict[str, Any], Dict[str, Any], Dict[str, str]], Any]] = None   # potongan dokumen yang ditulis
    kunci: str = "id"
    ketikan_lolos: bool = False      # rutenya punya penolakan sendiri untuk isian tersembunyi yang diketik


def _pemasok(dok: Dict[str, Any], badan: Dict[str, Any], _letak: Dict[str, str]) -> Any:
    return next((s for s in dok.get("suppliers") or [] if s.get("supplier_id") == badan.get("supplier_id")), None)


def _baris(dok: Dict[str, Any], _badan: Dict[str, Any], letak: Dict[str, str]) -> Any:
    return next((b for b in dok.get("lines") or [] if str(b.get("line_no")) == letak["baris"]), None)


def _baris_pesanan(dok: Dict[str, Any], _badan: Dict[str, Any], _letak: Dict[str, str]) -> Any:
    return {"lines": dok.get("items") or []}


DAFTAR: Tuple[Rute, ...] = (
    Rute("POST", "/api/rfqs/{id}/quote", "rfqs", SEMUA, _pemasok),
    Rute("POST", "/api/purchase-orders/{id}/amend", "purchase_orders"),
    Rute("PATCH", "/api/supplier-contracts/{id}", "supplier_contracts"),
    Rute("PATCH", "/api/supplier-items/{id}", "supplier_items"),
    Rute("PATCH", "/api/supplier-price-list/{id}", "supplier_price_lists"),
    Rute("PATCH", "/api/supplier-prepayments/{id}", "supplier_prepayments", SEMUA),
    Rute("PATCH", "/api/suppliers/{id}", "suppliers"),
    Rute("PATCH", "/api/makloons/{id}", "makloons"),
    Rute("PATCH", "/api/process-recipes/{id}", "process_recipes"),
    Rute("PATCH", "/api/production/boms/{id}", "mfg_boms"),
    Rute("PATCH", "/api/products/{id}", "products"),
    Rute("PATCH", "/api/product-templates/{id}", "product_templates"),
    Rute("PUT", "/api/sample-prices/{id}", "sample_price_master", SEMUA, None, "template_id"),
    Rute("PATCH", "/api/rnd/specs/{id}", "md_specs"),
    Rute("PATCH", "/api/rnd/samples/{id}", "md_samples"),
    Rute("PATCH", "/api/sales-orders/{id}", "sales_orders"),
    Rute("POST", "/api/sales-orders/{id}/changes", "sales_orders", TIDAK, _baris_pesanan, ketikan_lolos=True),
    Rute("POST", "/api/sales-orders/{id}/change-preview", "sales_orders", TIDAK, _baris_pesanan, ketikan_lolos=True),
    Rute("POST", "/api/sales-orders/{id}/override", "sales_orders", TIDAK, _baris_pesanan, ketikan_lolos=True),
    Rute("POST", "/api/sales-orders/{id}/override-preview", "sales_orders", TIDAK, _baris_pesanan, ketikan_lolos=True),
    Rute("POST", "/api/repair-orders/{id}/receive", "repair_orders"),
    Rute("PUT", "/api/inventory/manual-receipts/{id}", "manual_receipts", SEMUA, ketikan_lolos=True),
    Rute("PATCH", "/api/goods-receipts/{id}/lines/{baris}", "goods_receipts", SEMUA, _baris),
    Rute("PATCH", "/api/lots/{id}", "inventory_lots"),
    Rute("PATCH", "/api/registration/sessions/{sesi}/lines/{id}", "initial_registration_lines", TIDAK, ketikan_lolos=True),
)


def _pola(jalur: str) -> "re.Pattern[str]":
    return re.compile("^" + re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", jalur) + "$")


_CARI: List[Tuple[Rute, "re.Pattern[str]"]] = [(r, _pola(r.jalur)) for r in DAFTAR]


def rute_untuk(metode: str, path: str) -> Tuple[Optional[Rute], Dict[str, str]]:
    for rute, rx in _CARI:
        if rute.metode == metode:
            m = rx.match(path)
            if m:
                return rute, m.groupdict()
    return None, {}


def _kosong(v: Any) -> bool:
    if isinstance(v, str):
        v = v.strip()
        try:
            return v == "" or float(v) == 0
        except ValueError:
            return False
    return v is None or (not isinstance(v, bool) and v in (0, [], {}))


def _pasangan(kirim: List[Any], asli: List[Any]) -> List[Optional[int]]:
    """Indeks baris tersimpan untuk tiap baris yang dikirim (`None` = baris baru)."""
    if not all(isinstance(x, dict) for x in [*kirim, *asli]):
        return [i if i < len(asli) else None for i in range(len(kirim))] if len(kirim) == len(asli) else [None] * len(kirim)
    for k in _PENGENAL:
        punya = [a.get(k) for a in asli]
        if any(v in (None, "") for v in punya) or len({str(v) for v in punya}) != len(punya) or not any(k in b for b in kirim):
            continue
        letak = {str(v): i for i, v in enumerate(punya)}
        return [letak.get(str(b.get(k))) for b in kirim]
    return list(range(len(kirim))) if len(kirim) == len(asli) else [None] * len(kirim)


def pulihkan(kirim: Any, asli: Any, tampak: Any, lengkapi: str = BARIS, *, ketikan_lolos: bool = False, dalam: bool = False) -> Any:
    """Badan permintaan dengan isian tersembunyinya sudah dikembalikan ke nilai tersimpan (lihat keterangan berkas)."""
    if isinstance(kirim, list) and isinstance(asli, list) and isinstance(tampak, list) and len(asli) == len(tampak):
        return [b if i is None else pulihkan(b, asli[i], tampak[i], lengkapi, ketikan_lolos=ketikan_lolos, dalam=True)
                for b, i in zip(kirim, _pasangan(kirim, asli))]
    if not (isinstance(kirim, dict) and isinstance(asli, dict) and isinstance(tampak, dict)):
        return kirim
    out = dict(kirim)
    for k, v in asli.items():
        t = tampak.get(k, _HILANG)
        if isinstance(v, (dict, list)) and type(t) is type(v):
            if k in out:
                out[k] = pulihkan(out[k], v, t, lengkapi, ketikan_lolos=ketikan_lolos, dalam=True)
            continue
        if t == v or _kosong(v):
            continue
        if k not in out:
            if lengkapi == SEMUA or (dalam and lengkapi == BARIS):
                out[k] = v
        elif _kosong(out[k]) or out[k] == t:
            out[k] = v
        elif isinstance(v, str) and isinstance(t, str) and t not in (MASK, MASK_RP) and "•" not in str(out[k]):
            continue   # teks yang sebagian tampil (nama, catatan) boleh ditulis ulang
        elif not ketikan_lolos:
            raise IsianTertutup(k)
    return out


async def jaga(metode: str, path: str, mentah: bytes, token: str) -> bytes:
    """Badan permintaan yang aman disimpan; sama persis bila tidak ada yang perlu dikembalikan."""
    rute, letak = rute_untuk(metode, path)
    if not rute:
        return mentah
    from services import redaksi_respons as rr
    baca = path if metode != "POST" else path.rsplit("/", 1)[0]
    if "baris" in letak:
        baca = path.split("/lines/", 1)[0]
    samar = await rr.samaran(baca, token)
    if not samar.ada:
        return mentah
    try:
        badan = json.loads(mentah or b"null")
    except ValueError:
        return mentah
    isi = badan.get("data") if isinstance(badan, dict) and set(badan) == {"data"} else badan
    if not isinstance(isi, dict):
        return mentah
    from db import db
    asli = await db[rute.koleksi].find_one({rute.kunci: letak["id"]}, {"_id": 0})
    if not asli:
        return mentah
    tampak = await rr.terapkan(copy.deepcopy(asli), samar)
    if rute.bagian:
        asli, tampak = rute.bagian(asli, isi, letak), rute.bagian(tampak, isi, letak)
    baru = pulihkan(isi, asli, tampak, rute.lengkapi, ketikan_lolos=rute.ketikan_lolos)
    if baru == isi:
        return mentah
    return json.dumps({"data": baru} if isi is not badan else baru, ensure_ascii=False, default=str).encode()
