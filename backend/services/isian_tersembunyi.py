"""G2-D — SATU pintu tulis-balik: isian yang disembunyikan dari pembacanya tidak tertimpa saat ia menyimpan formulirnya.

Layar yang nilainya disamarkan mengirim kembali kosong, 0, atau tanpa isian itu sama sekali. Dulu rute penyimpannya
menganggap itu isian baru, sehingga nilai yang sudah ada hilang. Middleware `redaksi_respons` memanggil `jaga` sebelum rute
berjalan: dokumen tersimpan disamarkan dengan aturan yang sama seperti saat dibaca akun itu, lalu badan permintaan
dibandingkan dengannya.

- Isian tersembunyi yang kosong, 0, tidak dikirim, atau sama dengan yang tampil → diganti nilai tersimpan.
- Isian tersembunyi yang diketik padahal sudah terisi → ditolak: yang tidak melihat nilainya tidak bisa menggantinya.
- Isian yang tampil, isian yang masih kosong di dokumennya, dan baris baru → apa adanya.
- Baris yang tidak bisa dipastikan pasangannya padahal nilai tersembunyinya dikirim kosong → ditolak dengan kalimat
  (`BarisTakDikenal`), tidak pernah dikosongkan diam-diam. Baris tanpa pengenal diberi pengenal oleh `beri_pengenal`.

Pemeriksaan izin DI DALAM rute ("yang tidak melihat harga tidak boleh mengetiknya") membaca `diketik(...)`, yaitu yang
benar-benar dikirim orangnya, bukan badan yang isian tersembunyinya sudah dikembalikan pintu ini.

Rute baru yang menimpa isian tersamar didaftarkan di `DAFTAR` (uji `test_GB_G2-D_simpan` memeriksa kelengkapannya).
Penulis lain (impor, keputusan, dokumen turunan) memakai `mata(...)`; penjaga saat berjalan: `penjaga_isian.py`.
"""
from __future__ import annotations

import copy
import json
import re
import zlib
from contextvars import ContextVar
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

from nominal_registry import MASK, MASK_RP

PESAN = ("{isian} sudah terisi dan tidak tampil untuk akun Anda, jadi tidak bisa diganti dari sini. Kosongkan isian itu lalu "
         "simpan lagi, atau minta rekan yang boleh melihatnya untuk mengubahnya.")
_NAMA = (("tariff", "Tarif"), ("cost", "Biaya"), ("amount", "Jumlah uang"), ("pokok", "Harga pokok"), ("price", "Harga"),
         ("harga", "Harga"), ("rate", "Tarif"), ("supplier", "Pemasok"), ("grade", "Grade"), ("lot", "Lot"), ("origin", "Asal"))
#: Pengenal baris, dicoba berurutan. `_NOMOR` = diberikan server: isian yang tidak dikenal berarti dokumennya sudah berubah
#: sejak dibuka. `_BARANG` = barangnya sendiri: barang lain memang baris lain. Selain itu baris dicocokkan menurut isian yang
#: tampil (nama dan kode bebas bisa kembar atau diganti, jadi bukan pengenal).
_NOMOR = ("line_id", "roll_id", "id", "line_no", "seq")
_BARANG = ("product_id", "material_product_id")
PESAN_BARIS = ("Baris “{baris}” tidak bisa dipasangkan dengan yang tersimpan, padahal ada isiannya yang tidak tampil untuk akun Anda. "
               "Muat ulang halaman ini lalu ulangi perubahannya, atau minta rekan yang boleh melihat isian itu untuk menyimpannya.")
_HILANG = object()


class IsianTertutup(ValueError):
    """Isian tersembunyi yang sudah terisi diketik ulang."""

    def __init__(self, kunci: str):
        nama = next((n for potong, n in _NAMA if potong in kunci), "Isian ini")
        super().__init__(PESAN.format(isian=nama))


class BarisTakDikenal(IsianTertutup):
    """Baris yang dikirim tidak bisa dipastikan pasangannya di dokumen tersimpan."""

    def __init__(self, baris: Dict[str, Any], no: int):
        nama = next((str(baris[k]) for k in ("label", "name", "product_name", "sku", "code") if baris.get(k)), str(no))
        ValueError.__init__(self, PESAN_BARIS.format(baris=nama))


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


def _aturan_grade(dok: Dict[str, Any], _badan: Dict[str, Any], _letak: Dict[str, str]) -> Any:
    from services.sales_p04_service import minimum_aturan
    return {**dok, "min_grade": minimum_aturan(dok)}   # aturan lama menyimpannya sebagai `allowed_grades`


def _harga_pic(dok: Dict[str, Any], _badan: Dict[str, Any], _letak: Dict[str, str]) -> Any:
    return dok.get("pricing_input")


def _isian_po_bahan(dok: Dict[str, Any], _badan: Dict[str, Any], _letak: Dict[str, str]) -> Any:
    """Isian PO bahan order makloon yang dipakai bila formulirnya dikirim kosong oleh yang tidak melihatnya."""
    return (dok.get("po_bahan") or {}).get("isian") or {}


def _baris_pesanan(dok: Dict[str, Any], _badan: Dict[str, Any], _letak: Dict[str, str]) -> Any:
    return {"lines": dok.get("items") or []}


def _baris_kontrak(dok: Dict[str, Any], _badan: Dict[str, Any], _letak: Dict[str, str]) -> Any:
    """Yang tidak melihat harga kontraknya tidak bisa memastikannya: isiannya ditolak, dan tidak dilengkapi diam-diam."""
    return {"items": dok.get("contract_items") or []}


def _baris_retur_beli(dok: Dict[str, Any], _badan: Dict[str, Any], _letak: Dict[str, str]) -> Any:
    """Harga retur yang diisi belakangan: yang tidak melihat harganya ditolak rutenya, dan tidak dilengkapi diam-diam."""
    return {"prices": [{"line": i, "price": it.get("price")} for i, it in enumerate(dok.get("items") or [])]}


DAFTAR: Tuple[Rute, ...] = (
    Rute("POST", "/api/rfqs/{id}/quote", "rfqs", SEMUA, _pemasok),
    Rute("POST", "/api/purchase-orders/{id}/amend", "purchase_orders"),
    Rute("POST", "/api/purchase-orders/{id}/contract-prices", "purchase_orders", TIDAK, _baris_kontrak),
    Rute("POST", "/api/purchase-returns/{id}/price", "purchase_returns", TIDAK, _baris_retur_beli, ketikan_lolos=True),
    Rute("PATCH", "/api/supplier-contracts/{id}", "supplier_contracts"),
    Rute("PATCH", "/api/supplier-items/{id}", "supplier_items"),
    Rute("PATCH", "/api/supplier-price-list/{id}", "supplier_price_lists"),
    Rute("PATCH", "/api/supplier-prepayments/{id}", "supplier_prepayments", SEMUA),
    Rute("PATCH", "/api/suppliers/{id}", "suppliers"),
    Rute("PATCH", "/api/makloons/{id}", "makloons"),
    Rute("PATCH", "/api/process-recipes/{id}", "process_recipes"),
    Rute("POST", "/api/makloon-orders/{id}/material-po", "makloon_orders", TIDAK, _isian_po_bahan, ketikan_lolos=True),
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
    Rute("PUT", "/api/customers/{id}/grade-rules", "customer_grade_rules", SEMUA, _aturan_grade, "customer_id"),
    Rute("PATCH", "/api/price-approvals/{id}", "price_approvals"),
    Rute("PATCH", "/api/recurring-bills/{id}", "recurring_templates"),
    Rute("PATCH", "/api/recurring-journals/{id}", "recurring_templates"),
    Rute("POST", "/api/special-orders/{id}/pic-prices", "special_orders", SEMUA, _harga_pic),
    Rute("POST", "/api/sales-returns-claims/{id}/check", "return_supplier_claims"),
    Rute("POST", "/api/product-templates/{id}/generate-variants", "product_templates"),
    Rute("PATCH", "/api/registration/sessions/{sesi}/lines/{id}", "initial_registration_lines", TIDAK, ketikan_lolos=True),
)


#: Daftar baris yang dulu lahir tanpa pengenal: diberi `beri_pengenal` saat dibaca layar dan di sini.
BARIS_BERPENGENAL: Dict[str, Tuple[str, ...]] = {"supplier_contracts": ("aux_fees",)}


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


def beri_pengenal(baris: Any) -> List[Dict[str, Any]]:
    """Baris lama tanpa `line_id` → pengenal turunan yang sama setiap kali dibaca (urutan + isian yang tidak tersembunyi).
    Dipakai saat dokumen dikirim ke layar DAN saat dicocokkan di sini; dokumennya sendiri baru menyimpannya saat disimpan."""
    out, dipakai = [], {str(b.get("line_id")) for b in baris or [] if isinstance(b, dict) and b.get("line_id")}
    for i, b in enumerate(baris or [], start=1):
        if isinstance(b, dict) and not b.get("line_id"):
            ciri = "|".join(str(b.get(k) or "") for k in ("code", "label", "name", "basis", "product_id", "unit"))
            turunan = f"b{i}-{zlib.crc32(ciri.encode()) & 0xffff:04x}"
            b = {**b, "line_id": turunan if turunan not in dipakai else f"{turunan}x"}
        out.append(b)
    return out


def _sama_tampak(kirim: Dict[str, Any], asli: Dict[str, Any], tampak: Dict[str, Any]) -> bool:
    """Semua isian tampil yang dikirim sama dengan baris tersimpan ini (isian bersarang tidak ikut dibandingkan)."""
    ada = False
    for k, v in kirim.items():
        if k not in asli or (k in _NOMOR and v in (None, "")) or isinstance(v, (dict, list)) or isinstance(asli[k], (dict, list)) or tampak.get(k, _HILANG) != asli[k]:
            continue
        ada = True
        if str(v if v is not None else "").strip() == str(asli[k] if asli[k] is not None else "").strip() or (_kosong(v) and _kosong(asli[k])):
            continue
        try:
            if float(v) == float(asli[k]):
                continue
        except (TypeError, ValueError):
            pass
        return False
    return ada


def tertutup(asli: Dict[str, Any], tampak: Dict[str, Any]) -> set:
    """Kunci di satu baris yang nilainya terisi tetapi (sebagian) tidak tampil."""
    return {k for k, v in asli.items() if tampak.get(k, _HILANG) != v and not _kosong(v)}


def _nama_baris(b: Dict[str, Any]) -> Tuple[str, ...]:
    return tuple(str(b.get(k) or "").strip().casefold() for k in ("code", "kode", "label", "name"))


def _beda_tersembunyi(calon: List[int], asli: List[Any], tampak: List[Any], kirim: Dict[str, Any]) -> bool:
    """Nilai tersembunyi yang tidak dikirim berbeda di antara baris-baris yang tampak sama ini."""
    kunci = set().union(*(tertutup(asli[j], tampak[j]) for j in calon))
    return any((_kosong(kirim.get(k)) or "•" in str(kirim.get(k))) and any(asli[j].get(k) != asli[calon[0]].get(k) for j in calon) for k in kunci)


def _pasangan(kirim: List[Any], asli: List[Any], tampak: List[Any]) -> List[Optional[int]]:
    """Indeks baris tersimpan untuk tiap baris yang dikirim (`None` = baris baru). Tidak pasti padahal ada nilai tersembunyi
    yang akan hilang → `BarisTakDikenal`."""
    if not all(isinstance(x, dict) for x in [*kirim, *asli]):
        return [i if i < len(asli) else None for i in range(len(kirim))] if len(kirim) == len(asli) else [None] * len(kirim)
    hasil: List[Optional[int]] = [None] * len(kirim)
    asing: List[int] = []                 # berpengenal, tetapi pengenalnya tidak ada di dokumen tersimpan
    tanpa = list(range(len(kirim)))       # tanpa pengenal (tidak dikirim atau kosong): dicocokkan menurut isian yang tampil
    for k in (*_NOMOR, *_BARANG):
        punya = [a.get(k) for a in asli]
        if any(v in (None, "") for v in punya) or len({str(v) for v in punya}) != len(punya) or all(b.get(k) in (None, "") for b in kirim):
            continue
        letak = {str(v): i for i, v in enumerate(punya)}
        hasil = [letak.get(str(b.get(k))) for b in kirim]
        tanpa = [i for i, b in enumerate(kirim) if b.get(k) in (None, "")]
        asing = [i for i, j in enumerate(hasil) if j is None and i not in tanpa and k in _NOMOR]
        break
    sisa = [j for j in range(len(asli)) if j not in hasil]

    def pasang(i: int, j: int) -> None:
        hasil[i] = j
        sisa.remove(j)
    while True:   # yang calonnya tinggal satu lebih dulu, supaya sisanya ikut pasti
        calon = {i: [j for j in sisa if _sama_tampak(kirim[i], asli[j], tampak[j])] for i in tanpa if hasil[i] is None}
        pasti = next(((i, js[0]) for i, js in calon.items() if len(js) == 1), None)
        if pasti is None:
            break
        pasang(*pasti)
    ragu = []
    for i, js in calon.items():
        js = [j for j in js if j in sisa]
        if len(js) > 1 and sum(x == calon[i] for x in calon.values()) < len(calon[i]) and _beda_tersembunyi(calon[i], asli, tampak, kirim[i]):
            ragu.append(i)   # sebagian dari baris yang tampak sama dihapus: tidak diketahui yang mana
        elif js:
            pasang(i, i if i in js else js[0])
    if ragu:
        raise BarisTakDikenal(kirim[ragu[0]], ragu[0] + 1)
    for i in tanpa:   # isian lainnya diganti, tetapi kode dan namanya masih sama dan hanya satu yang begitu
        sama = [j for j in sisa if _nama_baris(asli[j]) == _nama_baris(kirim[i])] if hasil[i] is None and any(_nama_baris(kirim[i])) else []
        if len(sama) == 1 and sum(_nama_baris(kirim[n]) == _nama_baris(kirim[i]) for n in tanpa if hasil[n] is None) == 1:
            pasang(i, sama[0])
    asing += [i for i in tanpa if hasil[i] is None]
    if asing:
        hilang = set().union(*(tertutup(asli[j], tampak[j]) for j in range(len(asli)) if j not in hasil))
        for i in asing:
            if any(_kosong(kirim[i].get(k)) or "•" in str(kirim[i].get(k)) for k in hilang):
                raise BarisTakDikenal(kirim[i], i + 1)
    return hasil


def _daftar_polos(v: Any) -> bool:
    """Daftar nilai biasa (mis. daftar grade): disembunyikan dan dikembalikan sebagai satu isian, bukan per baris."""
    return isinstance(v, list) and bool(v) and not any(isinstance(x, (dict, list)) for x in v)


def pulihkan(kirim: Any, asli: Any, tampak: Any, lengkapi: str = BARIS, *, ketikan_lolos: bool = False, dalam: bool = False) -> Any:
    """Badan permintaan dengan isian tersembunyinya sudah dikembalikan ke nilai tersimpan (lihat keterangan berkas)."""
    if isinstance(kirim, list) and isinstance(asli, list) and isinstance(tampak, list) and len(asli) == len(tampak):
        return [b if i is None else pulihkan(b, asli[i], tampak[i], lengkapi, ketikan_lolos=ketikan_lolos, dalam=True)
                for b, i in zip(kirim, _pasangan(kirim, asli, tampak))]
    if not (isinstance(kirim, dict) and isinstance(asli, dict) and isinstance(tampak, dict)):
        return kirim
    out = dict(kirim)
    for k, v in asli.items():
        t = tampak.get(k, _HILANG)
        if isinstance(v, (dict, list)) and type(t) is type(v) and (t == v or not (_kosong(t) or _daftar_polos(v))):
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
        elif isinstance(v, str) and isinstance(t, str) and not _kosong(t) and t not in (MASK, MASK_RP) and "•" not in str(out[k]):
            continue   # teks yang sebagian tampil (nama, catatan) boleh ditulis ulang
        elif not ketikan_lolos:
            raise IsianTertutup(k)
    return out


# ─── Penulis permintaan yang sedang berjalan ─────────────────────────────────────────────────────────────────────────
class Penulis(NamedTuple):
    """Dipasang middleware `redaksi_respons` untuk tiap permintaan tulis; kosong di luar permintaan (tugas berkala, skrip)."""
    metode: str
    path: str
    token: str
    diketik: Any = None   # isi yang benar-benar dikirim orangnya, sebelum `jaga` mengembalikan isian tersembunyi


PENULIS: "ContextVar[Optional[Penulis]]" = ContextVar("kn_penulis", default=None)


def diketik(isi: Any) -> Dict[str, Any]:
    """Isi yang benar-benar dikirim orangnya untuk pemeriksaan izin di dalam rute. `isi` = badan yang diterima rutenya, dipakai
    bila tidak ada permintaan (pemanggil layanan, uji unit)."""
    p = PENULIS.get()
    badan = p.diketik if p else None
    if isinstance(badan, dict):
        return {**badan, **badan["data"]} if isinstance(badan.get("data"), dict) else badan
    return isi.model_dump(exclude_unset=True) if hasattr(isi, "model_dump") else isi


class Mata:
    """Cara penulis permintaan ini membaca dokumen. Dipakai penulis di luar `DAFTAR`: impor, keputusan, dan rute yang
    menulis dokumen lain dari yang disebut alamatnya."""

    def __init__(self, samar: Any = None):
        self.samar = samar

    async def tampak(self, dok: Dict[str, Any]) -> Dict[str, Any]:
        if self.samar is None or not self.samar.ada:
            return dok
        from services import redaksi_respons as rr
        return await rr.terapkan(copy.deepcopy(dok), self.samar)

    async def isian(self, ubah: Dict[str, Any], dok: Dict[str, Any]) -> Dict[str, Any]:
        """`ubah` yang boleh ditulis: isian tersembunyi yang kosong → nilai lama, yang diketik → `IsianTertutup`."""
        return pulihkan(ubah, dok, await self.tampak(dok), TIDAK)

    @staticmethod
    def tolak(kunci: str) -> None:
        """403 untuk rute yang memeriksa ketikannya sendiri."""
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail=str(IsianTertutup(kunci)))


async def mata(jalur: str) -> Mata:
    """`jalur` = alamat baca dokumennya (menentukan kelompok yang disamarkan)."""
    p = PENULIS.get()
    if p is None:
        return Mata()
    from services import redaksi_respons as rr
    return Mata(await rr.samaran(jalur, p.token))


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
    if not isinstance(badan, dict):
        return mentah
    from db import db
    asli = await db[rute.koleksi].find_one({rute.kunci: letak["id"]}, {"_id": 0})
    if not asli:
        return mentah
    for k in BARIS_BERPENGENAL.get(rute.koleksi, ()):
        asli[k] = beri_pengenal(asli.get(k))
    tampak = await rr.terapkan(copy.deepcopy(asli), samar)

    def aman(isi: Dict[str, Any]) -> Dict[str, Any]:
        a, t = (rute.bagian(asli, isi, letak), rute.bagian(tampak, isi, letak)) if rute.bagian else (asli, tampak)
        return pulihkan(isi, a, t, rute.lengkapi, ketikan_lolos=rute.ketikan_lolos)
    # Bentuk `{"data": {...}}`: isinya yang ditulis. Isian di luar `data` ikut diperiksa, supaya bentuk campuran tidak lolos.
    dalam = badan.get("data") if isinstance(badan.get("data"), dict) else None
    luar = {k: v for k, v in badan.items() if k != "data"} if dalam is not None else badan
    baru = aman(luar) if luar or dalam is None else {}
    if dalam is not None:
        baru = {**baru, "data": aman(dalam)}
    return mentah if baru == badan else json.dumps(baru, ensure_ascii=False, default=str).encode()
