"""VP-3 (`docs/gelombang-besar/SPEK_VARIAN_PEMASOK.md` §2) — satu warna dari beberapa pemasok di sisi PENJUALAN.

Bagi gudang, tiap versi (= pemasok) adalah barang yang berbeda: roll, alokasi, tugas ambil, retur, dan tukar roll semuanya per barang.
Bagi sales, warnanya satu dengan "2 versi warna". Berkas ini satu-satunya tempat yang menjembatani keduanya: mana yang sewarna, versi
mana yang ditawarkan, apa yang terjadi bila satu versi tidak cukup, dan persetujuan toko atas pesanan yang mencampur versi.

Aturan pemilik (keputusan 1 dan 3)
  * Satu pesanan tidak mencampur versi kecuali tokonya setuju (`sales_orders.versi_approvals`: siapa di toko, siapa yang mencatat,
    kapan). Berlaku di semua jalan yang mengubah barang pesanan: pesanan baru, ubah pesanan, tawaran versi lain, pengganti retur.
  * Nama pemasok tidak pernah disebut di sini: semua kalimat dan jawaban hanya memuat "versi 1", "versi 2".

Istilah
  sewarna   `products.kelompok_jual` + mutu (`varian_pemasok_service`). Pelaku yang tidak boleh melihat mutu: tanpa mutu, sama dengan
            kartu yang ia lihat.
  versi     `products.versi_pemasok`. Barang yang pemasoknya hanya satu tidak punya kelompok berisi dua versi, jadi tidak ada satu pun
            fungsi di sini yang mengubah jawabannya: selama sakelar pemasok kedua mati, semuanya diam.

  gerbang            pesanan baru, sebelum apa pun dicadangkan: tanya (409), atau jalankan pilihannya. Pilihan orangnya satu per pesanan.
  layar              pratinjau yang sama untuk katalog, keranjang, dan checkout, beserta versi yang disarankan.
  periksa_perubahan  Ubah pesanan: pindah versi dan campuran baru wajib menyebut orang toko yang setuju.
  tawarkan, cabut    sesudah pesanan jadi: sisa yang menunggu ditawarkan versi lain; toko batal setuju.
  pastikan_kirim     surat jalan: versi yang tidak (lagi) disetujui tidak berangkat.
  periksa_data       INV-VP-03.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import new_id, now_iso, qty_num_id
from db import db
from services import varian_pemasok_service as vps
from services.field_visibility import nama_warna
from services.serempak import serempak

EPS = 0.01
GANTI, BAGI, BAGI_LAIN, CAMPUR, TUNGGU = "ganti", "split", "split_lain", "approved_mix", "wait"
DIBAGI = (BAGI, BAGI_LAIN)
#: Urutan tampil. Kalimat `ganti` diisi nomor versinya.
PILIHAN: Tuple[Tuple[str, str, str], ...] = (
    (GANTI, "Pakai versi {v} saja", "Versi {v} cukup untuk semuanya."),
    (BAGI, "Bagi kiriman", "Satu versi dikirim dulu. Sisanya menunggu versi yang sama."),
    (BAGI_LAIN, "Bagi kiriman dari versi yang ada", "{lain} dikirim dulu, karena versi yang dipesan sedang habis. Sisanya menunggu versi yang sama."),
    (CAMPUR, "Toko sudah setuju campur versi", "Semua dicadangkan sekarang dari dua versi. Isi nama orang toko yang setuju."),
    (TUNGGU, "Tunggu satu versi yang cukup", "Belum ada yang dicadangkan sampai satu versi cukup untuk semuanya."),
)
#: Dua versi digabung pun belum cukup.
CAMPUR_KURANG = "Yang ada dicadangkan sekarang dari dua versi, sisanya Pending. Isi nama orang toko yang setuju."
BEDA = "Warnanya bisa sedikit beda."
HAL = "campur versi warna"
#: Surat jalan yang batal bukan bukti toko pernah menerima versi itu.
SJ_BATAL = ("cancelled", "void", "batal")
#: Untuk hitungan di MongoDB: satu nilai per varian seperti yang dilihat sales (versi-versi satu warna semutu = satu varian).
SATU_VARIAN = {"$cond": [{"$gt": [{"$ifNull": ["$kelompok_jual", ""]}, ""]}, {"$concat": ["$kelompok_jual", "|", {"$ifNull": ["$grade", ""]}]}, "$id"]}
#: Isian barang yang dibutuhkan keranjang untuk menampilkan versi lain.
KOLOM_BARANG = ("id", "sku", "name", "color", "color_hex", "warna_hex", "category", "base_unit", "image", "template_id", "template_name",
                "variant_attrs", "variant_label", "grade", "kelompok_jual", "versi_pemasok", "price")


def _angka(n: float, satuan: str) -> str:
    return f"{qty_num_id(n)} {satuan}".strip()


def _dan(isi: List[str]) -> str:
    return " dan ".join([", ".join(isi[:-1]), isi[-1]]) if len(isi) > 1 else "".join(isi)


def sebutan(nomor: Any) -> str:
    return f"versi {nomor}"


# ── yang sewarna ────────────────────────────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Kelompok:
    kunci: str
    versi: Dict[int, Tuple[Dict[str, Any], ...]]      # nomor → barangnya (lebih dari satu hanya bila mutunya disembunyikan)

    @property
    def barang(self) -> Dict[str, Dict[str, Any]]:
        return {p["id"]: p for ps in self.versi.values() for p in ps}

    def nomor(self, product_id: str) -> int:
        return nomor(self.barang[product_id])

    @property
    def nama(self) -> str:
        p = next(iter(self.barang.values()))
        warna = str(p.get("color") or "").strip()
        nama = nama_warna(p)
        return nama if not warna or warna.casefold() in nama.casefold() else f"{nama} {warna}"

    @property
    def satuan(self) -> str:
        return next(iter(self.barang.values())).get("base_unit") or ""


#: Kolom barang yang dibaca `kunci` dan `kelompok_jual`; pembaca barang yang harganya dihitung per warna menggabungkannya ke kolomnya sendiri.
KOLOM_KUNCI = {"_id": 0, "id": 1, "sku": 1, "kelompok_jual": 1, "versi_pemasok": 1, "grade": 1}


async def nomor_versi(ids: Iterable[str]) -> Dict[str, int]:
    ids = sorted({i for i in ids if i})
    return {p["id"]: nomor(p) async for p in db.products.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "versi_pemasok": 1})} if ids else {}


async def versi_lain(ids: Iterable[str]) -> Dict[str, List[str]]:
    """{barang: versi lain dari warna dan mutu yang sama, urut nomor versi} — hanya yang punya. Untuk harga yang dibaca per warna."""
    ids = sorted({i for i in ids if i})
    punya = await db.products.find({"id": {"$in": ids}, "kelompok_jual": {"$gt": ""}}, KOLOM_KUNCI).to_list(None) if ids else []
    if not punya:
        return {}
    kel = _susun(await db.products.find({"kelompok_jual": {"$in": sorted({p["kelompok_jual"] for p in punya})}}, KOLOM_KUNCI).to_list(None), True)
    return {p["id"]: [x["id"] for n, ps in sorted(kel[kunci(p)].versi.items()) if n != nomor(p) for x in ps] for p in punya if kunci(p) in kel}


async def sewarna(saring: Dict[str, Any], lihat_mutu: bool) -> Dict[str, List[str]]:
    """{barang yang ditampilkan: semua barang sewarnanya, urut nomor versi} di antara barang yang cocok `saring`, hanya yang lebih dari satu. Untuk
    layar yang menulis satu baris per warna (V1); `lihat_mutu` = pembacanya membedakan grade."""
    prods = await db.products.find({"$and": [saring or {}, {"kelompok_jual": {"$gt": ""}}]}, KOLOM_KUNCI).to_list(None)
    return {ids[0]: ids for g in _susun(prods, lihat_mutu, minimal=1).values() if len(ids := list(g.barang)) > 1}


def nomor(prod: Dict[str, Any]) -> int:
    return int(prod.get("versi_pemasok") or 0)


def kunci(prod: Dict[str, Any], lihat_mutu: bool = True) -> str:
    """Kunci sewarna; "" = barangnya tidak mungkin punya versi lain."""
    k = str(prod.get("kelompok_jual") or "")
    return f"{k}|{vps.mutu(prod)}" if k and lihat_mutu else k


def _susun(prods: Iterable[Dict[str, Any]], lihat_mutu: bool, minimal: int = 2) -> Dict[str, Kelompok]:
    """Hanya kelompok yang benar-benar berisi `minimal` versi atau lebih."""
    per: Dict[str, Dict[int, List[Dict[str, Any]]]] = {}
    for p in sorted(prods, key=lambda x: (nomor(x), vps.mutu(x), str(x.get("sku") or ""), x["id"])):
        k = kunci(p, lihat_mutu)
        if k:
            per.setdefault(k, {}).setdefault(nomor(p), []).append(p)
    return {k: Kelompok(k, {n: tuple(ps) for n, ps in v.items()}) for k, v in per.items() if len(v) >= minimal}


async def _lihat_mutu() -> bool:
    from services.field_visibility import pelaku_boleh_lihat
    return await pelaku_boleh_lihat("grade")


async def _muat(ids: Iterable[str]) -> List[Dict[str, Any]]:
    ids = sorted({i for i in ids if i})
    return await db.products.find({"id": {"$in": ids}}, {"_id": 0}).to_list(None) if ids else []


async def kelompok_jual(prods: List[Dict[str, Any]], customer_id: str = "", lihat_mutu: Optional[bool] = None) -> Dict[str, Kelompok]:
    """Kelompok barang-barang ini beserta versi lain yang boleh dijual ke pelanggan itu oleh pelakunya."""
    kunci_db = sorted({p["kelompok_jual"] for p in prods if p.get("kelompok_jual")})
    if not kunci_db:
        return {}
    from request_context import get_actor
    from services.catalog_access import visible_query
    from services.pos_recommendation_service import visible_for
    q: Dict[str, Any] = {"kelompok_jual": {"$in": kunci_db}, "status": {"$ne": "inactive"}}
    actor = get_actor()
    ada = {p["id"]: p for p in prods}
    async for p in db.products.find(visible_query(actor, q) if actor else q, {"_id": 0}):
        if p["id"] not in ada and not p.get("bs_kiloan") and visible_for(p, customer_id):
            ada[p["id"]] = p
    lihat = await _lihat_mutu() if lihat_mutu is None else lihat_mutu
    perlu = {kunci(p, lihat) for p in prods}
    return {k: g for k, g in _susun(ada.values(), lihat).items() if k in perlu}


async def id_versi_lain(product_id: str) -> List[str]:
    """Barang sewarna dan semutu dari pemasok lain. [] = tidak ada."""
    p = await db.products.find_one({"id": product_id, "kelompok_jual": {"$nin": [None, ""]}}, {"_id": 0, "id": 1, "kelompok_jual": 1, "versi_pemasok": 1, "grade": 1})
    return [x["id"] for x in await vps.saudara_versi(p, {"id": 1, "versi_pemasok": 1, "sku": 1}) if nomor(x) != nomor(p)] if p else []


async def tandai(rows: List[Dict[str, Any]], kunci_id: str = "id", lihat_mutu: Optional[bool] = None) -> List[Dict[str, Any]]:
    """Baris barang untuk layar jual: `versi_warna` = {nomor, jumlah} bila warnanya punya versi lain, selain itu tidak ditambah apa pun."""
    ids = [r.get(kunci_id) for r in rows if r.get(kunci_id)]
    if kunci_id == "id" and not any(r.get("kelompok_jual") for r in rows):
        return rows
    punya = {p["id"]: p for p in await db.products.find({"id": {"$in": ids}, "kelompok_jual": {"$nin": [None, ""]}}, {
        "_id": 0, "id": 1, "kelompok_jual": 1, "versi_pemasok": 1, "grade": 1}).to_list(None)}
    if not punya:
        return rows
    lihat = await _lihat_mutu() if lihat_mutu is None else lihat_mutu
    semua: Dict[str, set] = {}
    async for p in db.products.find({"kelompok_jual": {"$in": sorted({p["kelompok_jual"] for p in punya.values()})}, "status": {"$ne": "inactive"}},
                                    {"_id": 0, "id": 1, "kelompok_jual": 1, "versi_pemasok": 1, "grade": 1}):
        semua.setdefault(kunci(p, lihat), set()).add(nomor(p))
    for r in rows:
        p = punya.get(r.get(kunci_id))
        n = len(semua.get(kunci(p, lihat), ())) if p else 0
        if n > 1:
            r["versi_warna"] = {"nomor": nomor(p), "jumlah": n}
    return rows


def satu_kartu(isi: Iterable[Any], ambil=lambda x: x, selain: Optional[Dict[str, Any]] = None) -> List[Any]:
    """Deretan barang (sorotan, terlaris, rekomendasi): warna yang sama dari pemasok lain tidak tampil dua kali. Yang pertama menang.
    `selain` = barang yang sedang dilihat: versi lainnya bukan "barang lain"."""
    out, sudah = [], {kunci(selain): nomor(selain)} if selain and kunci(selain) else {}
    for x in isi:
        p = ambil(x)
        k = kunci(p)
        if k and sudah.setdefault(k, nomor(p)) != nomor(p):
            continue
        out.append(x)
    return out


def satu_versi(prods: List[Dict[str, Any]], bebas: Dict[str, float], cukup: float, utamakan: str = "") -> List[Dict[str, Any]]:
    """Satu barang per warna untuk katalog sample: potongannya diambil dari satu versi saja (yang dipilih orang, lalu yang bahannya paling
    banyak). Versi yang tidak cukup hanya dipakai bila tidak ada yang lain, supaya warnanya tetap terbaca habis."""
    pilih: Dict[str, Dict[str, Any]] = {}
    nilai = lambda p: (p["id"] == utamakan, bebas.get(p["id"], 0.0) >= cukup, bebas.get(p["id"], 0.0), -nomor(p))  # noqa: E731
    for p in prods:
        k = kunci(p) or p["id"]
        if k not in pilih or nilai(p) > nilai(pilih[k]):
            pilih[k] = p
    ambil = {p["id"] for p in pilih.values()}
    return [p for p in prods if p["id"] in ambil]


def penyetuju_asal(order: Dict[str, Any], barang: Iterable[str]) -> Optional[Dict[str, str]]:
    """Orang toko yang menyetujui campuran versi WARNA INI di pesanan asal dan belum mencabutnya, diwarisi pesanan lanjutannya (pengganti retur)."""
    a = next((x for x in reversed(order.get("versi_approvals") or []) if x.get("jenis") == "campur" and not x.get("dicabut")
              and set(barang) <= set(x.get("product_ids") or [])), None)
    return {"approved_by": a["approved_by"], "note": f"Dari pesanan {order.get('number') or 'asal'}"} if a else None


async def tandai_baris(items: List[Dict[str, Any]], setuju: Iterable[Dict[str, Any]] = ()) -> None:
    """Baris pesanan mencatat nomor versinya (`versi_warna`) bila warnanya punya versi lain: dibaca layar, cetakan, dan tugas gudang. `setuju` =
    persetujuan tokonya; barang yang disebut di sana ikut ditandai walau mutunya berbeda (dipesan orang yang tidak melihat mutu)."""
    sebut = {p for a in setuju for p in a.get("product_ids") or []}
    for it in items:
        it.pop("versi_warna", None)
    for it in await tandai(items, "product_id", True):
        if it.get("versi_warna"):
            it["versi_warna"] = it["versi_warna"]["nomor"]
    lain = [it for it in items if it.get("product_id") in sebut and not it.get("versi_warna")]
    per = {p["id"]: nomor(p) for p in await _muat(it["product_id"] for it in lain)}
    for it in lain:
        if per.get(it["product_id"]):
            it["versi_warna"] = per[it["product_id"]]


# ── stok tiap versi dan versi yang disarankan ───────────────────────────────────────────────────────────────────────
@dataclass
class _Stok:
    siap: float = 0.0            # bisa dicadangkan pesanan ini sekarang (`alokasi_pesanan.stok_layak`)
    satu_lot: float = 0.0        # dari satu lot, bila toko wajib satu lot
    tertua: str = "9999"
    datang: float = 0.0          # akan datang dan belum milik pesanan mana pun
    perkiraan: str = ""


async def _stok(ctx: Any, ids: Iterable[str], butuh: float) -> Dict[str, _Stok]:
    from services import alokasi_pesanan as ap, pasokan_bebas
    ids = list(dict.fromkeys(ids))
    out: Dict[str, _Stok] = {}
    for pid, s in zip(ids, await serempak(ids, lambda x: ap.stok_layak(ctx, x, butuh))):
        umur = [str(r.get("received_date") or r.get("created_at") or "")[:10] for r in s["rolls"]]
        out[pid] = _Stok(round(float(s["available"]), 2), round(float(s["usable_qty"]), 2), min((u for u in umur if u), default="9999"))
    for r in await pasokan_bebas.baris(ids):
        if r["owner_entity_id"] == ctx.entity_id and pasokan_bebas.bisa_dijanjikan(r) and r["qty_bebas"] > EPS:
            s = out[r["product_id"]]
            s.datang = round(s.datang + float(r["qty_bebas"]), 2)
            s.perkiraan = min(x for x in (s.perkiraan, str(r.get("eta") or "")[:10]) if x) if s.perkiraan or r.get("eta") else ""
    return out


async def _terakhir_dikirim(customer_id: str, ids: List[str]) -> str:
    """Barang yang terakhir dikirim ke toko ini di antara `ids` (kain biasa maupun sample); "" = belum pernah."""
    if not customer_id:
        return ""
    pesanan = await db.sales_orders.distinct("id", {"customer_id": customer_id, "items.product_id": {"$in": ids}})
    s = await db.shipments.find({"order_id": {"$in": pesanan}, "product_id": {"$in": ids}, "status": {"$nin": list(SJ_BATAL)}}, {
        "_id": 0, "product_id": 1}).sort("created_at", -1).limit(1).to_list(1) if pesanan else []
    return s[0]["product_id"] if s else ""


def _punya(g: Kelompok, n: int, stok: Dict[str, _Stok], isi: str = "siap") -> float:
    return round(sum(getattr(stok[p["id"]], isi) for p in g.versi[n]), 2)


def _saran(g: Kelompok, stok: Dict[str, _Stok], butuh: float, terakhir: int, boleh: Iterable[int] = ()) -> Tuple[int, str]:
    """(versi, sebabnya): yang terakhir dikirim ke toko ini bila cukup; lalu yang cukup sendirian dengan stok tertua; tidak ada yang cukup →
    yang terakhir dikirim bila masih ada, atau yang paling banyak."""
    calon = [n for n in g.versi if not boleh or n in boleh]
    cukup = [n for n in calon if _punya(g, n, stok) + EPS >= max(butuh, EPS)]
    tua = lambda n: min(stok[p["id"]].tertua for p in g.versi[n])  # noqa: E731
    if terakhir in cukup:
        return terakhir, "Versi ini yang terakhir dikirim ke toko ini."
    if cukup:
        # toko wajib satu lot: versi yang cukup dari satu lot didahulukan, supaya pertanyaannya tidak dua kali
        n = min(cukup, key=lambda x: (_punya(g, x, stok, "satu_lot") + EPS < butuh, tua(x), x))
        return n, ("Hanya versi ini yang cukup." if len(cukup) == 1 and len(calon) > 1 else "Stoknya lebih lama di gudang." if len(calon) > 1 else "")
    if terakhir in calon and _punya(g, terakhir, stok) > EPS:
        return terakhir, "Versi ini yang terakhir dikirim ke toko ini."
    n = max(calon, key=lambda x: (_punya(g, x, stok), _punya(g, x, stok, "datang"), -x))
    return n, "Stoknya paling banyak." if _punya(g, n, stok) > EPS else ""


def _bagi(ps: Tuple[Dict[str, Any], ...], butuh: float, stok: Dict[str, _Stok]) -> Dict[str, float]:
    """`butuh` dibagi ke barang satu versi (lebih dari satu hanya bila mutunya disembunyikan): sebanyak yang ada, sisanya di yang pertama."""
    out: Dict[str, float] = {}
    sisa = round(butuh, 2)
    for p in sorted(ps, key=lambda x: -stok[x["id"]].siap):
        n = round(min(sisa, stok[p["id"]].siap), 2)
        if n > EPS:
            out[p["id"]], sisa = n, round(sisa - n, 2)
    if sisa > EPS:
        utama = next(iter(out), ps[0]["id"])
        out[utama] = round(out.get(utama, 0.0) + sisa, 2)
    return out


@dataclass
class _Masalah:
    """Satu warna yang tidak bisa dipenuhi satu versi, atau sudah memuat dua versi. `usulan` = {pilihan: {barang: jumlah dasar}}."""
    g: Kelompok
    kode: str
    stok: Dict[str, _Stok]
    pesan: Dict[str, float]
    per_roll: Dict[str, float]
    utama: int
    ganti: int = 0
    dulu: int = 0                                              # versi yang dikirim dulu bila kirimannya dibagi
    usulan: Dict[str, Dict[str, float]] = field(default_factory=dict)
    harga: Dict[str, float] = field(default_factory=dict)      # {barang: harga per satuan dasar}; kosong = pembacanya tidak melihat harga
    kurang: bool = False                                       # semua versi digabung pun belum cukup
    hanya_stok: bool = False                                   # toko ini hanya boleh membeli dari stok yang ada, tidak boleh Pending

    def beda_harga(self, barang: Iterable[str] = ()) -> str:
        """"Harganya berbeda: versi 1 Rp32.000, versi 2 Rp45.000 per yard." bila `barang` (bawaan: semua versi yang tampil) tidak seharga
        dengan yang dipesan; "" bila sama."""
        semua = {**self.pesan, **self.per_roll}
        lihat = {self.g.nomor(p): self.harga[p] for p in [*semua, *(barang or [b["product_id"] for b in self.baris()])] if p in self.harga}
        if len(set(lihat.values())) < 2:
            return ""
        from core_utils import rupiah
        return f"Harganya berbeda: {', '.join(f'{sebutan(n)} {rupiah(h)}' for n, h in sorted(lihat.items()))} per {self.g.satuan}."

    @property
    def jumlah(self) -> float:
        return round(sum(self.pesan.values()) + sum(self.per_roll.values()), 2)

    def baris(self) -> List[Dict[str, Any]]:
        dipakai = {self.g.nomor(p) for p in {**self.pesan, **self.per_roll}}
        return [{"versi": n, "label": sebutan(n), "product_id": ps[0]["id"], "siap": _punya(self.g, n, self.stok), "datang": _punya(self.g, n, self.stok, "datang"),
                 "dipesan": round(sum((self.pesan.get(p["id"]) or 0) + (self.per_roll.get(p["id"]) or 0) for p in ps), 2)}
                for n, ps in self.g.versi.items() if n in dipakai or _punya(self.g, n, self.stok) > EPS]

    def kalimat(self) -> str:
        sat = self.g.satuan
        ada = _dan([f"{b['label']} ada {_angka(b['siap'], sat)}" for b in self.baris()])
        if self.kode == "VERSI_CAMPUR":
            pakai = _dan([f"{b['label']} {_angka(b['dipesan'], sat)}" for b in self.baris() if b["dipesan"] > EPS])
            return f"{self.g.nama} memakai {pakai}; stoknya {ada}"
        return f"{self.g.nama} {_angka(self.jumlah, sat)}: {ada}"

    def layar(self) -> Dict[str, Any]:
        beda = self.beda_harga()
        return {"code": self.kode, "key": self.g.kunci, "product_id": next(iter({**self.pesan, **self.per_roll})), "product_name": self.g.nama,
                "unit": self.g.satuan, "requested_qty": self.jumlah, "versi": self.baris(), "text": f"{self.kalimat()}.{' ' + beda if beda else ''}",
                "proposals": {k: [{"product_id": p, "versi": self.g.nomor(p), "quantity": q} for p, q in v.items()] for k, v in self.usulan.items()}}


async def _nilai(ctx: Any, g: Kelompok, pesan: Dict[str, float], per_roll: Dict[str, float], customer_id: str,
                 stok: Optional[Dict[str, _Stok]] = None, terakhir: Optional[str] = None) -> Optional[_Masalah]:
    """Bagian pesanan untuk satu warna → masalahnya, atau None. `pesan` = {barang: jumlah dasar} baris biasa, `per_roll` = roll yang
    ditunjuk orang (tidak bisa dipindah ke versi lain)."""
    total = round(sum(pesan.values()), 2)
    stok = stok or await _stok(ctx, g.barang, total)
    sisa = {pid: _Stok(max(s.siap - per_roll.get(pid, 0.0), 0.0), s.satu_lot, s.tertua, s.datang, s.perkiraan) for pid, s in stok.items()}
    dipesan: Dict[int, float] = {}
    for pid, q in pesan.items():
        dipesan[g.nomor(pid)] = round(dipesan.get(g.nomor(pid), 0.0) + q, 2)
    roll = {g.nomor(pid) for pid, q in per_roll.items() if q > EPS}
    dipakai = sorted(set(dipesan) | roll)
    ada = {n: _punya(g, n, sisa) for n in g.versi}
    kurang = {n: round(q - ada[n], 2) for n, q in dipesan.items() if q > ada[n] + EPS}
    lebih = {n: round(ada[n] - dipesan.get(n, 0.0), 2) for n in g.versi if ada[n] > dipesan.get(n, 0.0) + EPS}
    if len(dipakai) < 2 and not (kurang and any(n not in kurang for n in lebih)):
        return None
    return await _masalah(ctx, g, sisa, pesan, per_roll, customer_id, terakhir)


async def _masalah(ctx: Any, g: Kelompok, sisa: Dict[str, _Stok], pesan: Dict[str, float], per_roll: Dict[str, float], customer_id: str,
                   terakhir: Optional[str] = None) -> _Masalah:
    """Usulan tiap pilihan untuk satu warna, dari stok `sisa` (sudah dikurangi roll yang ditunjuk orang)."""
    total = round(sum(pesan.values()), 2)
    dipesan: Dict[int, float] = {}
    for pid, q in pesan.items():
        dipesan[g.nomor(pid)] = round(dipesan.get(g.nomor(pid), 0.0) + q, 2)
    roll = {g.nomor(pid) for pid, q in per_roll.items() if q > EPS}
    dipakai = sorted(set(dipesan) | roll)
    ada = {n: _punya(g, n, sisa) for n in g.versi}
    akhir = await _terakhir_dikirim(customer_id, list(g.barang)) if terakhir is None else terakhir
    akhir_v = g.nomor(akhir) if akhir in g.barang else 0
    utama = dipakai[0] if len(dipakai) == 1 else _saran(g, sisa, total, akhir_v, roll or dipakai)[0]
    m = _Masalah(g, "VERSI_CAMPUR" if len(dipakai) > 1 else "VERSI_TIDAK_CUKUP", sisa, pesan, per_roll, utama)
    if len(roll) < 2:
        satu = [n for n in g.versi if ada[n] + EPS >= total and (not roll or n in roll)]
        if satu and total > EPS and (len(dipakai) > 1 or satu != dipakai):
            m.ganti = utama if utama in satu else _saran(g, sisa, total, akhir_v, satu)[0]
            m.usulan[GANTI] = _bagi(g.versi[m.ganti], total, sisa)
        m.usulan[TUNGGU] = _bagi(g.versi[utama], total, sisa) if total > EPS else {}
        # "satu versi dikirim dulu" hanya benar untuk versi yang ada barangnya; pindah ke versi lain = pilihan tersendiri yang menyebut versinya
        ada_utama = ada[utama] > EPS or bool(roll)
        m.dulu = utama if ada_utama else _saran(g, sisa, total, akhir_v)[0]
        m.usulan[BAGI_LAIN] = _bagi(g.versi[m.dulu], total, sisa) if total > EPS else {}
        if ada_utama:
            m.usulan[BAGI] = m.usulan[BAGI_LAIN]
    # campur: tiap versi sebanyak yang dipesan dan ada; kekurangannya ke versi lain; yang tidak dimiliki siapa pun tetap di versi utamanya
    jatah = {n: round(min(dipesan.get(n, 0.0), ada[n]), 2) for n in g.versi}
    belum = round(total - sum(jatah.values()), 2)
    for n in sorted(g.versi, key=lambda x: (x != akhir_v, -(ada[x] - jatah[x]), x)):
        ambil = round(min(belum, ada[n] - jatah[n]), 2)
        if ambil > EPS:
            jatah[n], belum = round(jatah[n] + ambil, 2), round(belum - ambil, 2)
    if belum > EPS:
        jatah[utama] = round(jatah[utama] + belum, 2)
    m.kurang = belum > EPS
    m.hanya_stok = any(_hanya_stok(p, customer_id) for p in g.barang.values())
    await _pasang_harga(ctx, m)
    m.usulan[CAMPUR] = {pid: q for n, q0 in jatah.items() if q0 > EPS for pid, q in _bagi(g.versi[n], q0, sisa).items()}
    return m


async def _habis(ctx: Any, g: Kelompok, stok: Dict[str, _Stok], pesan: Dict[str, float], customer_id: str) -> _Masalah:
    """Semua versi warna ini habis: yang tersisa hanya menunggu."""
    m = await _masalah(ctx, g, stok, pesan, {}, customer_id)
    m.usulan = {TUNGGU: m.usulan[TUNGGU]}
    return m


def _hanya_stok(prod: Dict[str, Any], customer_id: str) -> bool:
    """Pembeli lama desain yang kini milik toko lain (`special_order_phase2.assert_customer_allowed`): boleh dari stok, tidak boleh Pending."""
    pemilik = prod.get("exclusive_customer_id") or ""
    return bool(pemilik) and pemilik != customer_id and customer_id in (prod.get("exclusive_allow_customer_ids") or [])


async def _pasang_harga(ctx: Any, m: _Masalah) -> None:
    """Harga tiap versi bagi toko ini, supaya orangnya tahu sebelum memilih. Yang tidak boleh melihat harga jual tidak diberi tahu."""
    from request_context import get_actor
    from services import customer_price_service, nominal
    if "harga_jual" in await nominal.tersembunyi_untuk(get_actor()):
        return
    h = await customer_price_service.resolve_many(ctx.entity_id, ctx.customer_id, list(m.g.barang), m.g.barang, include_special=True, quantity=m.jumlah)
    m.harga = {p: round(float(x.get("price") or 0), 2) for p, x in h.items()}


def _berlaku(m: _Masalah, k: str) -> bool:
    """Pilihan `k` benar-benar bisa dijalankan untuk warna ini: yang menyisakan Pending tidak ditawarkan bila barangnya tidak boleh Pending."""
    return k in m.usulan and not (m.hanya_stok and (k in (*DIBAGI, TUNGGU) or (k == CAMPUR and m.kurang)))


async def _opsi(masalah: List[_Masalah]) -> List[Dict[str, str]]:
    """Pilihan yang berlaku untuk SEMUA warna yang bermasalah dan boleh dipakai pelakunya. Harga yang berubah karena pilihannya ikut disebut."""
    from services import alokasi_pesanan as ap
    catat = await ap.boleh_mencatat()
    versi = "/".join(str(n) for n in dict.fromkeys(m.ganti for m in masalah))
    kurang = any(m.kurang for m in masalah)
    lain = _dan([f"{m.g.nama} {sebutan(m.dulu)}" if len(masalah) > 1 else sebutan(m.dulu).capitalize() for m in masalah])
    ada = [k for k, _l, _b in PILIHAN if all(_berlaku(m, k) for m in masalah) and (catat or k != CAMPUR)]
    return [{"key": k, "label": label.format(v=versi), "help": " ".join(x for x in (
        CAMPUR_KURANG if k == CAMPUR and kurang else bantu.format(v=versi, lain=lain), *(m.beda_harga(m.usulan[k]) for m in masalah)) if x)}
            for k, label, bantu in PILIHAN if k in ada and not (k == BAGI_LAIN and BAGI in ada)]


async def _tolak(masalah: List[_Masalah], kepala: str = "") -> HTTPException:
    from services import alokasi_pesanan as ap
    opsi = await _opsi(masalah)
    campur = any(m.kode == "VERSI_CAMPUR" for m in masalah)
    kunci_opsi = [o["key"] for o in opsi]
    cara = {GANTI: "pakai satu versi yang cukup", BAGI: "bagi kiriman", BAGI_LAIN: "bagi kiriman dari versi yang ada", CAMPUR: "catat bahwa toko setuju campur versi", TUNGGU: "tunggu sampai satu versi cukup"}
    pilih = [cara[k] for k in kunci_opsi]
    saran = f" Pilih: {', '.join(pilih[:-1])}{' atau ' if len(pilih) > 1 else ''}{pilih[-1]}." if pilih else (
        " Barang ini hanya dijual dari stok yang ada. Kurangi jumlahnya." if any(m.hanya_stok for m in masalah) else " Keluarkan salah satu versinya dari pesanan.")
    if CAMPUR not in kunci_opsi and not await ap.boleh_mencatat():
        saran += f" Untuk campur versi, {ap.MINTA_SALES}."
    kepala = kepala or ("Satu pesanan tidak boleh mencampur versi warna tanpa persetujuan toko." if campur else "Satu versi warna tidak cukup.")
    return HTTPException(status_code=409, detail={
        "code": "VERSI_CAMPUR" if campur else "VERSI_TIDAK_CUKUP", "problems": [m.layar() for m in masalah], "options": opsi,
        "message": " ".join(x for x in (f"{kepala} {'; '.join(m.kalimat() for m in masalah)}.", *(m.beda_harga() for m in masalah), f"{BEDA}{saran}") if x)})


# ── persetujuan toko ────────────────────────────────────────────────────────────────────────────────────────────────
def catatan(product_ids: Iterable[str], versi: Iterable[int], nama: str, penyetuju: Dict[str, str], actor: Dict[str, Any], cara: str,
            jenis: str = "campur") -> Dict[str, Any]:
    """`jenis`: "campur" = toko setuju beberapa versi dalam satu pesanan; "ganti" = toko setuju versinya diganti (tidak mengizinkan campur)."""
    return {"id": new_id("vera"), "jenis": jenis, "product_ids": list(dict.fromkeys(product_ids)), "versi": sorted(set(versi)), "product_name": nama, **penyetuju,
            "source": cara, "by": actor.get("name", ""), "by_id": actor.get("id", ""), "at": now_iso()}


def _disetujui(order: Dict[str, Any], barang: Iterable[str]) -> bool:
    """Toko setuju barang-barang ini bercampur, dan belum mencabutnya."""
    ada = {p for a in order.get("versi_approvals") or [] if a.get("jenis") == "campur" and not a.get("dicabut") for p in a.get("product_ids") or []}
    return set(barang) <= ada


def campuran(items: Iterable[Dict[str, Any]], prods: Iterable[Dict[str, Any]], lihat_mutu: bool = True) -> Dict[str, Kelompok]:
    """Warna yang ada di pesanan ini dalam dua versi atau lebih."""
    ids = {i.get("product_id") for i in items if not i.get("is_sample")}
    return _susun((p for p in prods if p["id"] in ids), lihat_mutu)


def tercampur(order: Dict[str, Any], prods: List[Dict[str, Any]]) -> Dict[str, Kelompok]:
    """Warna yang tercampur di pesanan tersimpan: dua versi semutu, atau yang tokonya pernah ditanya (juga bila mutunya berbeda)."""
    out = campuran(order.get("items") or [], prods)
    sebut = {p for a in order.get("versi_approvals") or [] if a.get("jenis") == "campur" for p in a.get("product_ids") or []}
    if sebut:
        ada = {p for g in out.values() for p in g.barang}
        lain = [i for i in order.get("items") or [] if i.get("product_id") in sebut and i["product_id"] not in ada]
        out.update(campuran(lain, prods, False))
    return out


async def _penyetuju(isian: Optional[Dict[str, Any]]) -> Dict[str, str]:
    from services import alokasi_pesanan as ap
    if not await ap.boleh_mencatat():
        raise HTTPException(status_code=403, detail=f"Anda belum punya akses untuk mencatatnya, {ap.MINTA_SALES}.")
    return ap.periksa_penyetuju(isian, HAL)


# ── pesanan baru ────────────────────────────────────────────────────────────────────────────────────────────────────
@dataclass
class Hasil:
    """Hasil gerbang versi satu pesanan baru, dipakai saat mencadangkan tiap baris."""
    kunci: str = ""
    menunggu: FrozenSet[str] = frozenset()                    # sisanya menunggu versinya sendiri
    kurang: FrozenSet[str] = frozenset()                      # dicampur pun belum cukup: sisanya Pending, seperti tertulis di pilihannya
    janji: Dict[str, float] = field(default_factory=dict)     # "Bagi kiriman": stok tiap barang saat pilihannya dijalankan
    per_roll: FrozenSet[str] = frozenset()                    # roll yang ditunjuk orang: tidak pernah menjadi pertanyaan jumlah
    setuju: List[Dict[str, Any]] = field(default_factory=list)
    kelompok: Dict[str, Kelompok] = field(default_factory=dict)
    ctx: Any = None
    customer_id: str = ""

    def tunggu(self, product_id: str) -> bool:
        return self.kunci == TUNGGU and product_id in self.menunggu

    def sisa_menunggu(self, product_id: str) -> bool:
        return (self.kunci in (*DIBAGI, TUNGGU) and product_id in self.menunggu) or product_id in self.kurang

    def isi_pesanan(self) -> Dict[str, Any]:
        return {"versi_approvals": self.setuju} if self.setuju else {}

    async def periksa_hasil(self, items: List[Dict[str, Any]]) -> None:
        """Sesudah dicadangkan: orang lain mendahului di antara pemeriksaan dan pencadangan, jadi satu versi ternyata tidak cukup → tanya lagi.
        Pemanggilnya melepas semua yang sudah dicadangkan."""
        kurang = {i["product_id"] for i in items if float(i.get("backorder_qty") or 0) > EPS and i["product_id"] not in self.per_roll}
        if kurang:
            await self._tanya(items, [g for g in self.kelompok.values() if kurang & set(g.barang)], dipegang=True)

    async def tanya_lagi(self, items: List[Dict[str, Any]], sebab: HTTPException, roll: str = "") -> None:
        """Pencadangan ditolak dan semua rollnya sudah dilepas: bila sebabnya versi ini kini tidak cukup sedangkan versi lain ada, yang keluar
        pertanyaannya, bukan "stok tidak cukup". `roll` = barang yang roll pilihannya ditolak (sudah diambil, ditahan): sebabnya sendiri yang
        tampil beserta yang harus dilakukan, karena pilihan versi tidak mengembalikan roll itu."""
        if roll:
            g = next((g for g in self.kelompok.values() if roll in g.barang), None)
            if g and isinstance(sebab.detail, str):
                stok = await _stok(self.ctx, g.barang, 0.0)
                ada = _dan([f"{sebutan(n)} ada {_angka(_punya(g, n, stok), g.satuan)}" for n in g.versi if _punya(g, n, stok) > EPS]) or "stoknya habis"
                raise HTTPException(status_code=sebab.status_code, detail={"code": "ROLL_PILIHAN_DITOLAK", "product_id": roll, "message": (
                    f"{sebab.detail} Hapus {g.nama} dari keranjang, lalu tambahkan lagi dan pilih rollnya. Sekarang {ada}."), "options": [
                        # dijawab di antrean HP, yang tidak punya keranjang; `sebab` = kalimat di sana
                        {"key": "roll_lain", "product_id": roll, "label": "Pakai roll lain, jumlahnya sama", "sebab": sebab.detail,
                         "help": f"Gudang yang memilih rollnya. Sekarang {ada}."}]})
        elif self.kunci not in (*DIBAGI, TUNGGU):
            await self._tanya(items, list(self.kelompok.values()))

    async def _tanya(self, items: List[Dict[str, Any]], kel: List[Kelompok], dipegang: bool = False) -> None:
        if not self.ctx or self.kunci == TUNGGU:
            return
        masalah = []
        for g in kel:
            kena = [i for i in items if i["product_id"] in g.barang and not i.get("is_sample")]
            if all(i["product_id"] in self.per_roll for i in kena):
                continue
            stok = await _stok(self.ctx, g.barang, 0.0)
            for i in kena if dipegang else ():    # yang baru saja dipegang pesanan ini masih miliknya
                stok[i["product_id"]].siap = round(stok[i["product_id"]].siap + float(i.get("reserved_qty") or 0), 2)
            pesan, per_roll = _jumlah((i["product_id"], float(i["base_quantity"]), i["product_id"] in self.per_roll) for i in kena)
            if self.kunci in DIBAGI and not self._ingkar(kena, stok):
                continue
            m = await _nilai(self.ctx, g, pesan, per_roll, self.customer_id, stok)
            if self.kunci in DIBAGI:      # yang dijanjikan "dikirim dulu" keburu diambil: ditanya lagi, juga bila semua versinya ikut habis
                habis = not any(s.siap > EPS for s in stok.values())
                masalah.append(await _habis(self.ctx, g, stok, pesan, self.customer_id) if habis else m or await _masalah(
                    self.ctx, g, stok, pesan, per_roll, self.customer_id))
            elif m and (m.kode == "VERSI_TIDAK_CUKUP" or m.usulan[CAMPUR] != pesan):
                masalah.append(m)
        if masalah:
            raise await _tolak(masalah, "Stoknya baru saja diambil pesanan lain.")

    def _ingkar(self, kena: List[Dict[str, Any]], stok: Dict[str, _Stok]) -> bool:
        """"Satu versi dikirim dulu" tidak jadi seperti yang dibaca orangnya: stoknya berkurang sesudah pilihannya diperiksa, dan yang
        tercadang lebih sedikit. Yang kurang karena aturan lot toko (stoknya tetap) bukan ingkar."""
        return any(p in self.janji and stok[p].siap + EPS < self.janji[p] and float(i.get("reserved_qty") or 0) + EPS < min(
            self.janji[p], float(i["base_quantity"])) for i in kena for p in [i["product_id"]])


def _jumlah(baris: Iterable[Tuple[str, float, bool]]) -> Tuple[Dict[str, float], Dict[str, float]]:
    pesan: Dict[str, float] = {}
    per_roll: Dict[str, float] = {}
    for pid, q, roll in baris:
        ke = per_roll if roll else pesan
        ke[pid] = round(ke.get(pid, 0.0) + q, 2)
    return pesan, per_roll


async def _konteks(payload: Any, customer: Optional[Dict[str, Any]], entity_id: str) -> Any:
    """Konteks pencadangan yang sama dengan pesanan yang akan lahir (aturan lot toko, kota, ambil sendiri)."""
    from services import alokasi_pesanan as ap
    from services.config_service import get_allocation_policy
    from services.kota import kunci_kota
    from services.stok_pilih_roll import minimum_toko
    metode = payload.fulfillment_method or "kirim"
    tempat = ap.tempat(kunci_kota(payload.fulfillment_city), (payload.fulfillment_site_id or "").strip(), metode)
    return ap.dari_checkout(order_id="", entity_id=entity_id, customer_id=(customer or {}).get("id") or "", kota_pelanggan=(customer or {}).get("city") or "",
                            kebijakan={**await get_allocation_policy(entity_id, customer or {}), **tempat}, grade_wajib={},
                            mutu_minimum=await minimum_toko((customer or {}).get("id") or ""))


def _dasar(prod: Dict[str, Any], it: Any, faktor: Dict[str, float]) -> float:
    from services.uom_service import to_base
    return to_base(prod, float(it.quantity or 0), it.unit, faktor)


def _per_roll(it: Any) -> bool:
    return getattr(it, "purchase_mode", "qty") == "roll" and bool(getattr(it, "roll_lines", None))


async def gerbang(payload: Any, *, customer: Dict[str, Any], entity_id: str, actor: Dict[str, Any], tetap: bool = False,
                  asal: Optional[Dict[str, Any]] = None) -> Hasil:
    """Periksa semua warna pesanan yang akan dibuat, SEBELUM harga dihitung dan sebelum apa pun dicadangkan. Tidak ada warna yang punya versi
    lain → tidak ada yang berubah. Pilihan orangnya (`payload.versi_choice`) dijalankan dengan menyusun ulang baris `payload` di sini, jadi
    harga, kiriman, dan pencadangannya mengikuti baris yang sebenarnya.
    `tetap` = pesanan lanjutan buatan sistem (pengganti retur, pesanan khusus): versinya tidak diganti dan tidak ditanyakan; persetujuan tokonya
    diwarisi dari pesanan `asal`, warna demi warna."""
    pilihan = str(payload.versi_choice or "").strip().lower()
    if pilihan and pilihan not in {k for k, _l, _b in PILIHAN}:
        raise HTTPException(status_code=400, detail="Pilihan versi warna tidak dikenal.")
    baris = [it for it in payload.items if not it.is_sample]
    if (payload.order_type or "").strip().lower() == "sample" or (payload.quality_class or "").strip().lower() == "bs" or not baris:
        return Hasil()
    prods = {p["id"]: p for p in await _muat(it.product_id for it in baris)}
    kel = await kelompok_jual(list(prods.values()), customer["id"])
    if not kel:
        return Hasil()
    if tetap:
        # tidak ada persetujuan yang berlaku untuk warna itu → tidak dicatat, dan versinya ditahan sampai sales mencatatnya
        campur = [(g, penyetuju_asal(asal or {}, g.barang)) for g in campuran([{"product_id": it.product_id} for it in baris], prods.values()).values()]
        return Hasil(setuju=[catatan(g.barang, g.versi, g.nama, siapa, actor, "lanjutan") for g, siapa in campur if siapa])
    from services.uom_service import load_fixed_factors
    faktor, ctx = await load_fixed_factors(), await _konteks(payload, customer, entity_id)
    hasil = Hasil(kelompok=kel, ctx=ctx, customer_id=customer["id"], per_roll=frozenset(it.product_id for it in baris if _per_roll(it)))
    masalah = []
    for g in kel.values():
        pesan, per_roll = _jumlah((it.product_id, _dasar(prods[it.product_id], it, faktor), _per_roll(it)) for it in baris if it.product_id in g.barang)
        m = await _nilai(ctx, g, pesan, per_roll, customer["id"])
        if m:
            masalah.append(m)
    if not masalah and pilihan in DIBAGI:
        # "satu versi dikirim dulu", tetapi sementara itu semua versinya habis: tidak ada yang bisa dikirim dulu, jadi ditanya lagi
        for g in kel.values():
            pesan, per_roll = _jumlah((it.product_id, _dasar(prods[it.product_id], it, faktor), _per_roll(it)) for it in baris if it.product_id in g.barang)
            stok = await _stok(ctx, g.barang, 0.0) if sum(pesan.values()) > EPS and not per_roll else {}
            hasil.janji.update({p: s.siap for p, s in stok.items() if p in pesan})
            if stok and not any(s.siap > EPS for s in stok.values()):
                masalah.append(await _habis(ctx, g, stok, pesan, customer["id"]))
        if masalah:
            raise await _tolak(masalah, "Stoknya baru saja diambil pesanan lain.")
    if not masalah:
        # sudah menjawab "bagi" atau "tunggu", lalu stoknya berubah lagi sebelum terkirim: jawabannya tetap dijalankan
        if pilihan in (*DIBAGI, TUNGGU):
            hasil.kunci, hasil.menunggu = pilihan, frozenset(p for g in kel.values() for p in g.barang if not _hanya_stok(g.barang[p], customer["id"]))
        return hasil
    if pilihan == CAMPUR:
        penyetuju = await _penyetuju(payload.versi_approval.model_dump() if payload.versi_approval else None)
    if not pilihan or pilihan not in {o["key"] for o in await _opsi(masalah)}:
        raise await _tolak(masalah)
    setuju = []
    for m in masalah:
        target = m.usulan[pilihan]
        if target != m.pesan:
            _susun_ulang(payload, m, target, faktor)
        semua = {**target, **{p: q for p, q in m.per_roll.items() if q > EPS}}
        if pilihan == CAMPUR and len({m.g.nomor(p) for p in semua}) > 1:
            setuju.append(catatan(semua, (m.g.nomor(p) for p in semua), m.g.nama, penyetuju, actor, "checkout"))
    hasil.kunci, hasil.setuju = pilihan, setuju
    hasil.menunggu = frozenset(p for m in masalah for p in m.usulan[pilihan])
    hasil.kurang = frozenset(p for m in masalah if pilihan == CAMPUR and m.kurang for p in m.usulan[CAMPUR])
    hasil.janji = {p: m.stok[p].siap for m in masalah for p in m.usulan[pilihan]} if pilihan in DIBAGI else {}
    return hasil


def _susun_ulang(payload: Any, m: _Masalah, target: Dict[str, float], faktor: Dict[str, float]) -> None:
    """Baris biasa warna ini diganti `target` ({barang: jumlah dasar}) di tempat yang sama; pembagian kirimannya ikut. Jumlah seluruhnya dalam
    satuan pesanannya tidak berubah: selisih pembulatan jatuh di versi yang stoknya paling longgar."""
    from services.uom_service import to_base
    g = m.g
    kena = [it for it in payload.items if it.product_id in g.barang and not it.is_sample and not _per_roll(it)]
    contoh, urut = {it.product_id: it for it in reversed(kena)}, payload.items.index(kena[0])
    satuan = kena[0].unit
    f = {pid: to_base(p, 1.0, satuan, faktor, precision=6) or 1.0 for pid, p in g.barang.items()}
    tetap = {pid: x[0].quantity for pid, dasar in target.items() for x in [[it for it in kena if it.product_id == pid]]
             if len(x) == 1 and x[0].unit == satuan and abs(_dasar(g.barang[pid], x[0], faktor) - dasar) <= EPS}
    jumlah = {pid: tetap[pid] if pid in tetap else math.floor(dasar / f[pid] * 100 + 1e-6) / 100 for pid, dasar in target.items()}
    diganti = [pid for pid in target if pid not in tetap]
    if diganti:
        longgar = max(diganti, key=lambda p: m.stok[p].siap - target[p])
        if len({round(x, 6) for p, x in f.items() if p in target or p in contoh}) == 1 and all(it.unit == satuan for it in kena):
            jumlah[longgar] = round(sum(it.quantity for it in kena) - sum(q for p, q in jumlah.items() if p != longgar), 2)
        else:      # satuannya berbeda, atau isi satu satuannya berbeda antar versi (kg): jumlah dasarnya yang dipegang
            jumlah[longgar] = round(target[longgar] / f[longgar], 2)
    asal = {it.product_id: to_base(g.barang[it.product_id], 1.0, it.unit, faktor, precision=6) or 1.0 for it in kena}
    baru = [(contoh.get(pid) or kena[0]).model_copy(update={
        "product_id": pid, "quantity": q, "unit": satuan, "base_quantity": 0,
        **({} if pid in tetap else {"qty_rolls": None, "target_quantity": None})}) for pid, q in jumlah.items()]   # harga khusus berlaku untuk warnanya
    sisa = [it for it in payload.items if not any(it is k for k in kena)]
    payload.items = [*sisa[:urut], *baru, *sisa[urut:]]
    _bagi_kiriman(payload, g, jumlah, f, asal)


def _bagi_kiriman(payload: Any, g: Kelompok, jumlah: Dict[str, float], f: Dict[str, float], asal: Dict[str, float]) -> None:
    """Kiriman yang dipecah: tiap kiriman tetap membawa jumlah warna yang sama, diisi versi pertama sampai habis lalu versi berikutnya. `f` dan
    `asal` = isi satu satuan (dasar) sesudah dan sebelum disusun ulang. Jumlah tiap versi di semua kirimannya tepat sama dengan barisnya."""
    isi = {pid: q * f[pid] for pid, q in jumlah.items()}
    letak: Dict[str, List[Any]] = {pid: [] for pid in jumlah}
    for r in payload.rencana_kirim or []:
        milik = [b for b in r.baris if b.line_id.split("#")[0] in g.barang]
        if not milik:
            continue
        perlu, baru = sum(b.qty * asal.get(b.line_id.split("#")[0], 1.0) for b in milik), []
        for pid in isi:
            n = min(perlu, isi[pid])
            if round(n / f[pid], 2) > 0:
                baru.append(milik[0].model_copy(update={"line_id": pid, "qty": round(n / f[pid], 2)}))
                letak[pid].append(baru[-1])
                isi[pid], perlu = isi[pid] - n, perlu - n
        if not baru:      # semua versinya sudah habis dibagi: pembagian orangnya melebihi pesanan, biar pemeriksa kiriman yang menyebutnya
            baru = [milik[0].model_copy(update={"line_id": next(iter(jumlah)), "qty": sum(b.qty for b in milik)})]
        elif perlu > EPS:
            baru[-1].qty = round(baru[-1].qty + perlu / f[baru[-1].line_id], 2)
        n = r.baris.index(milik[0])
        lain = [b for b in r.baris if not any(b is m for m in milik)]
        r.baris = [*lain[:n], *baru, *lain[n:]]
    for pid, baris in letak.items():      # sisa pembulatan satuan; yang lebih besar dari itu salah bagi orangnya, tidak ditutupi
        beda = round(jumlah[pid] - sum(b.qty for b in baris), 2)
        if baris and 0 < abs(beda) <= 0.01 * (len(baris) + 1) + 1e-9:
            besar = max(baris, key=lambda b: b.qty)
            besar.qty = round(besar.qty + beda, 2)


# ── pratinjau untuk layar ───────────────────────────────────────────────────────────────────────────────────────────
async def layar(payload: Any, *, customer: Optional[Dict[str, Any]], entity_id: str) -> Dict[str, Any]:
    """Keadaan versi barang-barang di layar: `lines` = tiap warna yang punya versi lain (jumlah tiap versi, versi yang disarankan), `problems` &
    `options` = yang akan ditanyakan `gerbang` bila pesanannya dibuat sekarang. Tidak menulis apa pun."""
    from services import alokasi_pesanan as ap, customer_price_service
    kosong: Dict[str, Any] = {"lines": [], "problems": [], "options": [], "note": ""}
    prods = {p["id"]: p for p in await _muat(it.product_id for it in payload.items)}
    baris = [it for it in payload.items if it.product_id in prods]
    cid = (customer or {}).get("id") or ""
    kel = await kelompok_jual(list(prods.values()), cid)
    if not kel:
        return kosong
    from services.uom_service import load_fixed_factors
    from services.warna_varian import pasang_warna
    faktor, ctx = await load_fixed_factors(), await _konteks(payload, customer, entity_id)
    semua = {pid: p for g in kel.values() for pid, p in g.barang.items()}
    # harga tiap versi untuk JUMLAH yang dipesan, sama dengan saat pesanannya disimpan (syarat minimum harga khusus)
    dipesan = customer_price_service.jumlah_dasar([(it.product_id, it.quantity, it.unit) for it in baris], prods, faktor)
    harga = await customer_price_service.untuk_pesanan(entity_id, cid, {
        p: sum(dipesan.get(x, 0.0) for x in g.barang) for g in kel.values() for p in g.barang}, semua)
    await pasang_warna(list(semua.values()))
    lines, masalah = [], []
    for g in kel.values():
        kena = [it for it in baris if it.product_id in g.barang]
        pesan, per_roll = _jumlah((it.product_id, _dasar(prods[it.product_id], it, faktor), it.purchase_mode == "roll") for it in kena)
        butuh = round(sum(pesan.values()), 2)
        stok = await _stok(ctx, g.barang, butuh)
        akhir = await _terakhir_dikirim(cid, list(g.barang))
        dipakai = {g.nomor(it.product_id) for it in kena}
        tampil = [n for n in g.versi if _punya(g, n, stok) > EPS or _punya(g, n, stok, "datang") > EPS] or [min(dipakai)]
        saran, sebab = _saran(g, stok, butuh, g.nomor(akhir) if akhir else 0, tampil)
        versi = []
        for n in sorted({*tampil, saran}):
            ps = sorted(g.versi[n], key=lambda p: -stok[p["id"]].siap)
            nilai = float((harga.get(ps[0]["id"]) or {}).get("price") or ps[0].get("price") or 0)
            versi.append({"versi": n, "label": sebutan(n).capitalize(), "product_id": ps[0]["id"], "product_ids": [p["id"] for p in ps],
                          "siap": _punya(g, n, stok), "datang": _punya(g, n, stok, "datang"), "perkiraan": min((stok[p["id"]].perkiraan for p in ps if stok[p["id"]].perkiraan), default=""),
                          "price": nilai, "product": {**{k: ps[0].get(k) for k in KOLOM_BARANG}, "price": nilai, "versi_warna": {"nomor": n, "jumlah": len(g.versi)}}})
        ada = _dan([_angka(v["siap"], g.satuan) if v["siap"] > EPS else f"{_angka(v['datang'], g.satuan)} yang akan datang" for v in versi])
        lines.append({"product_id": kena[0].product_id, "product_ids": list(g.barang), "key": g.kunci, "product_name": g.nama, "unit": g.satuan,
                      "text": f"{len(versi)} versi warna: {ada}. {BEDA}" if len(versi) > 1 else "",
                      "price_differs": len({v["price"] for v in versi}) > 1,
                      "versions": versi, "chosen": {"product_id": next(v["product_id"] for v in versi if v["versi"] == saran), "versi": saran,
                                                    "reason": sebab if len(versi) > 1 else ""}})
        m = await _nilai(ctx, g, pesan, per_roll, cid, stok, akhir)
        if m:
            masalah.append(m)
    catat = await ap.boleh_mencatat()
    return {"lines": lines, "problems": [m.layar() for m in masalah], "options": await _opsi(masalah) if masalah else [],
            "note": "" if catat or not masalah else f"Toko setuju campur versi? {ap.MINTA_SALES[0].upper()}{ap.MINTA_SALES[1:]}."}


# ── ubah pesanan ────────────────────────────────────────────────────────────────────────────────────────────────────
async def _versi_semula(order: Dict[str, Any], prods: List[Dict[str, Any]], perlu: Iterable[str], lihat: bool) -> Dict[str, set]:
    """{warna: versi yang terakhir disepakati dengan toko} untuk menilai perubahan. Warna yang ada di pesanan: versinya sekarang, atau versi yang
    dipertahankan bila persetujuan campurnya dicabut. Warna yang barisnya sudah pernah dikeluarkan dari pesanan ini (`perlu`): versi terakhir
    sebelum dikeluarkan, supaya "hapus dulu, tambah belakangan" sama nilainya dengan mengganti."""
    per = {p["id"]: p for p in prods}
    out: Dict[str, set] = {}
    for i in order.get("items") or []:
        if not i.get("is_sample") and i.get("product_id") in per and kunci(per[i["product_id"]], lihat):
            out.setdefault(kunci(per[i["product_id"]], lihat), set()).add(nomor(per[i["product_id"]]))
    for g in tercampur(order, [p for p in prods if any(i.get("product_id") == p["id"] for i in order.get("items") or [])]).values():
        tahan, dicabut = _tertahan(order, g)
        tetap = {g.nomor(p) for p in g.barang if p not in tahan}
        for k in {kunci(p, lihat) for p in g.barang.values()} if dicabut and tetap else ():
            out[k] = tetap
    dicari = set(perlu) - set(out)
    if not dicari:
        return out
    keluar: List[Tuple[str, str]] = [(str(x.get("at") or ""), x.get("product_id") or "") for x in order.get("line_cancellations") or []]
    async for a in db.doc_amendments.find({"doc_type": "sales_order", "doc_id": order["id"], "status": {"$in": ["applied", "auto_applied"]},
                                           "changes.field": {"$in": ["remove", "replace"]}}, {"_id": 0, "applied_at": 1, "changes": 1}):
        keluar += [(str(a.get("applied_at") or ""), c.get("product_id") or "") for c in a["changes"] if c.get("field") in ("remove", "replace")]
    dulu = {p["id"]: p for p in await _muat(p for _w, p in keluar)}
    waktu: Dict[str, str] = {}
    for kapan, pid in sorted(keluar):
        k = kunci(dulu[pid], lihat) if pid in dulu else ""
        if k in dicari:
            out[k] = {*(out.get(k, set()) if waktu.get(k) == kapan else ()), nomor(dulu[pid])}
            waktu[k] = kapan
    return out


async def periksa_perubahan(order: Dict[str, Any], items: List[Dict[str, Any]], isian: Optional[Dict[str, Any]], actor: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Barang pesanan akan menjadi `items` → persetujuan toko yang ikut dicatat bersama perubahannya. Yang dinilai keadaan akhirnya dibanding yang
    terakhir disepakati dengan toko, bukan nama tombolnya: warna yang akan memakai versi lain, dan versi yang baru masuk ke warna yang sudah
    memuat versi lain, wajib menyebut orang toko yang setuju. Susunan versi yang tidak berubah tidak ditanya."""
    lama = {i.get("product_id") for i in order.get("items") or []}
    baru = {i.get("product_id") for i in items}
    if baru == lama or (baru < lama and not any(a.get("dicabut") for a in order.get("versi_approvals") or [])):
        return []
    prods = await _muat(lama | baru)
    if not any(p.get("kelompok_jual") for p in prods):
        return []
    lihat = await _lihat_mutu()
    akhir = _susun((p for p in prods if p["id"] in {i.get("product_id") for i in items if not i.get("is_sample")}), lihat, 1)
    semula = await _versi_semula(order, prods, akhir, lihat)
    campur = [g for g in akhir.values() if len(g.versi) > 1 and set(g.barang) - lama and not _disetujui(order, g.barang)]
    pindah = [(g, semula[k]) for k, g in akhir.items() if len(g.versi) == 1 and semula.get(k) and not set(g.versi) <= semula[k]]
    if not pindah and not campur:
        return []
    from services import alokasi_pesanan as ap
    if not str((isian or {}).get("approved_by") or "").strip():
        cara = ("Isi nama orang toko yang setuju." if await ap.boleh_mencatat() else f"{ap.MINTA_SALES[0].upper()}{ap.MINTA_SALES[1:]}.")
        apa = [f"{g.nama} akan memakai {_dan([sebutan(n) for n in g.versi])}" for g in campur] + [
            f"{g.nama} pindah dari {_dan([sebutan(n) for n in sorted(dari)])} ke {_dan([sebutan(n) for n in g.versi])}" for g, dari in pindah]
        raise HTTPException(status_code=409, detail={"code": "VERSI_PERLU_SETUJU", "can_record": await ap.boleh_mencatat(),
                                                     "message": f"{'; '.join(apa)}. {BEDA} Toko harus setuju dulu. {cara}"})
    siapa = await _penyetuju(isian)
    return [catatan(g.barang, g.versi, g.nama, siapa, actor, "ubah_pesanan") for g in campur] + [
        catatan([*(p["id"] for p in prods if p["id"] in lama and kunci(p, lihat) == g.kunci), *g.barang], {*dari, *g.versi}, g.nama, siapa, actor, "ubah_pesanan", "ganti")
        for g, dari in pindah]


async def pindah_versi(lama: List[Dict[str, Any]], baru: List[Dict[str, Any]]) -> set:
    """Barang yang hanya berpindah antar versi: jumlah warnanya, harga per satuan dasar, dan diskonnya tetap, jadi nilai pesanannya tidak
    berubah walau barisnya bertambah atau berkurang."""
    beda = {i["product_id"] for i in lama} ^ {i["product_id"] for i in baru} | {
        i["product_id"] for i in lama for j in baru if i["product_id"] == j["product_id"] and float(i.get("quantity") or 0) != float(j.get("quantity") or 0)}
    out: set = set()
    for g in _susun(await _muat({i["product_id"] for i in [*lama, *baru]}), True).values() if beda else ():
        a, b = ([i for i in isi if i["product_id"] in g.barang] for isi in (lama, baru))
        dasar = lambda isi: round(sum(float(i.get("base_quantity") or i.get("quantity") or 0) for i in isi), 2)  # noqa: E731
        harga = {(round(float(i.get("line_total", i.get("subtotal")) or 0) / dasar([i]), 1) if dasar([i]) else 0.0, float(i.get("discount_percent") or 0)) for i in [*a, *b]}
        if a and b and abs(dasar(a) - dasar(b)) <= 0.05 and len(harga) == 1:
            out |= {p for p in g.barang if p in beda}
    return out


# ── sesudah pesanan jadi ────────────────────────────────────────────────────────────────────────────────────────────
async def _pesanan(order_id: str) -> Dict[str, Any]:
    o = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not o:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan.")
    return o


def _kurang(order: Dict[str, Any], product_id: str) -> float:
    return round(sum(float(b.get("backorder_qty") or 0) for b in order.get("backorders") or [] if b.get("product_id") == product_id and b.get("status") != "fulfilled"), 2)


async def _dikirim(order_id: str, ids: Iterable[str]) -> set:
    return set(await db.shipments.distinct("product_id", {"order_id": order_id, "product_id": {"$in": list(ids)}, "status": {"$nin": list(SJ_BATAL)}}))


def _tertahan(order: Dict[str, Any], g: Kelompok) -> Tuple[set, Optional[Dict[str, Any]]]:
    """(barang yang tidak boleh berangkat, catatan pencabutannya) untuk warna yang tercampur di pesanan ini."""
    if _disetujui(order, g.barang):
        return set(), None
    cabut = next((a for a in reversed(order.get("versi_approvals") or []) if a.get("dicabut") and set(a.get("product_ids") or []) & set(g.barang)), None)
    tetap = ((cabut or {}).get("dicabut") or {}).get("pertahankan")
    n = g.nomor(tetap) if tetap in g.barang else 0
    return {p for p in g.barang if g.nomor(p) != n}, cabut


async def pastikan_kirim(order_id: str, product_ids: Iterable[str] = (), roll_ids: Iterable[str] = (), ambil: bool = False) -> None:
    """Pagar surat jalan, dipanggil sambil memegang kunci pesanan: versi yang bercampur tanpa persetujuan toko (belum pernah, atau sudah
    dicabut) tidak berangkat. Versi yang dipertahankan saat persetujuannya dicabut tetap boleh. `ambil` = belum dimuat, baru akan diambil dari
    rak: ditolak dengan sebab yang sama, supaya gudang tidak menyiapkan barang yang tidak akan berangkat."""
    o = await db.sales_orders.find_one({"id": order_id or "__none__", "items.versi_warna": {"$exists": True}}, {
        "_id": 0, "number": 1, "items.product_id": 1, "items.is_sample": 1, "versi_approvals": 1})
    if not o:
        return
    ids = {p for p in product_ids if p} | set(await db.inventory_rolls.distinct("product_id", {"id": {"$in": list(roll_ids)}}))
    for g in tercampur(o, await _muat(i["product_id"] for i in o["items"])).values():
        tahan, cabut = _tertahan(o, g)
        kena = sorted({g.nomor(p) for p in tahan & ids})
        if not kena:
            continue
        boleh = sorted({g.nomor(p) for p in g.barang if p not in tahan})
        isi = (f"toko tidak jadi setuju campur versi (dicatat {cabut['dicabut'].get('by') or 'sales'}). " + (
            f"Biarkan di rak{', siapkan ' + _dan([sebutan(n) for n in boleh]) + ' saja' if boleh else ''}." if ambil else f"Keluarkan {_dan([sebutan(n) for n in kena])} dari muatan"
               + (f", kirim {_dan([sebutan(n) for n in boleh])} saja." if boleh else "."))) if cabut else (
            "pesanan ini berisi lebih dari satu versi warna dan toko belum setuju. Minta sales mencatat persetujuan toko di detail pesanan.")
        raise HTTPException(status_code=409, detail={"code": "VERSI_DITAHAN", "product_ids": sorted(tahan & ids), "message": f"{g.nama} {_dan([sebutan(n) for n in kena])} belum bisa {'diambil' if ambil else 'dikirim'}: {isi}"})


async def keadaan(order: Dict[str, Any]) -> Dict[str, Any]:
    """Untuk panel "Versi warna" di detail pesanan: `waiting` = sisa yang menunggu versinya sedangkan versi lain ada, `held` = tercampur tanpa
    persetujuan, `approvals` = catatan persetujuan toko. Pesanan tanpa versi: semuanya kosong."""
    from services import alokasi_pesanan as ap
    from services import permintaan_perubahan_service as pps
    from services.backorder_service import ACTIVE
    out: Dict[str, Any] = {"waiting": [], "held": [], "approvals": order.get("versi_approvals") or [], "can_record": await ap.boleh_mencatat(), "locked": ""}
    items = [i for i in order.get("items") or [] if i.get("versi_warna")]
    if not items:
        return out
    prods = await _muat(i["product_id"] for i in order["items"])
    halangan = None
    for g in tercampur(order, prods).values():
        tahan, cabut = _tertahan(order, g)
        if tahan and order.get("status") in ACTIVE:
            halangan = await pps.halangan_ganti(order, tahan)   # PP-27 — hanya bila versi yang dilepas sendiri sudah diambil
            lepas, sisa = ([sebutan(n) for n in sorted({g.nomor(p) for p in g.barang if (p in tahan) == ditahan})] for ditahan in (True, False))
            langkah = "" if not cabut or not sisa else f" {_sesudah_disiapkan(_dan(sisa))}" if halangan else " Tekan Satukan versi supaya sisanya menunggu " + _dan(sisa) + "."
            out["held"].append({"product_ids": sorted(g.barang), "product_name": g.nama, "versi": sorted(g.versi), "approval_id": (cabut or {}).get("id", ""),
                                "text": f"{g.nama} berisi {_dan([sebutan(n) for n in g.versi])}, " + (
                                    "tetapi toko tidak jadi setuju. " if cabut else "tetapi persetujuan toko belum dicatat. ")
                                + f"{_dan(lepas).capitalize()} tidak bisa dikirim.{langkah}"})
    tunggu = [i for i in items if _kurang(order, i["product_id"]) > EPS] if order.get("status") in ACTIVE else []
    if tunggu:
        ctx = await ap.dari_pesanan(order)
        kel = await kelompok_jual([p for p in prods if p["id"] in {i["product_id"] for i in tunggu}], order.get("customer_id") or "", True)
        halangan = await pps.hambatan(order)
        for i in tunggu:
            g = next((g for g in kel.values() if i["product_id"] in g.barang), None)
            kurang = _kurang(order, i["product_id"])
            stok = await _stok(ctx, [p for p in g.barang if g.nomor(p) != g.nomor(i["product_id"])], kurang) if g else {}
            lain = [{"product_id": p, "versi": g.nomor(p), "label": sebutan(g.nomor(p)).capitalize(), "siap": s.siap} for p, s in stok.items() if s.siap > EPS]
            if lain:
                out["waiting"].append({"product_id": i["product_id"], "product_name": g.nama, "versi": g.nomor(i["product_id"]), "qty": kurang, "unit": g.satuan,
                                       "others": sorted(lain, key=lambda x: -x["siap"]), "text": (
                                           f"{g.nama}: {_angka(kurang, g.satuan)} menunggu {sebutan(g.nomor(i['product_id']))}. "
                                           f"{_dan([x['label'] + ' ada ' + _angka(x['siap'], g.satuan) for x in lain])}. {BEDA}")})
        if halangan and out["waiting"]:
            out["locked"] = ("Barang pesanan ini sudah disiapkan gudang, jadi versi lain tidak bisa ditambahkan ke pesanan ini. Kalau toko mau versi lain, tekan "
                             "Tutup sisa di pesanan ini, lalu buat pesanan baru untuk sisanya.")
    return out


async def tawarkan(order: Dict[str, Any], product_id: str, ke: str, isian: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Toko setuju sisa yang menunggu diisi versi lain (`ke`): jumlahnya pindah ke baris versi itu lewat Permintaan perubahan, jadi harga, stok,
    tugas gudang, dan persetujuan nilai memakai pintu yang sama. Pesanan yang sudah tercampur tanpa persetujuan: dicatat saja."""
    from services import alokasi_pesanan as ap
    from services import permintaan_perubahan_service as pps
    from services.pesanan_tuntas import kunci_pesanan
    from services.uom_service import faktor_pesanan
    siapa = await _penyetuju(isian)
    async with kunci_pesanan(order["id"], "mencatat persetujuan toko"):
        order = await _pesanan(order["id"])
        prods = {p["id"]: p for p in await _muat([*(i["product_id"] for i in order.get("items") or []), ke])}
        tahan = next((g for g in tercampur(order, prods.values()).values() if product_id in g.barang and _tertahan(order, g)[0]), None)
        if tahan:
            s = catatan(tahan.barang, tahan.versi, tahan.nama, siapa, actor, "pesanan")
            await _catat(order, {"$push": {"versi_approvals": s}}, "Toko setuju campur versi warna", s, actor)
            await pps.tutup_penyatuan(await _pesanan(order["id"]), actor)   # mati sebelum ini: permintaannya ditolak saat diputus (`penyatuan_gugur`)
            return {"approval": s, "status": "tercatat", "message": f"Persetujuan {siapa['approved_by']} dicatat. Kedua versi boleh dikirim."}
        sah = next((x for x in reversed(order.get("versi_approvals") or []) if x.get("jenis") == "campur" and not x.get("dicabut")
                    and product_id in (x.get("product_ids") or [])), None)
        if not ke and sah:      # ditekan lagi, atau servernya mati sebelum permintaan penyatuannya ditutup
            await pps.tutup_penyatuan(order, actor)
            return {"approval": sah, "status": "tercatat", "message": f"Persetujuan {sah['approved_by']} sudah tercatat. Kedua versi boleh dikirim."}
        baris = next((i for i in order.get("items") or [] if i["product_id"] == product_id), None)
        asal, tujuan = prods.get(product_id), prods.get(ke)
        if not baris or not asal or not tujuan or not kunci(asal) or kunci(asal) != kunci(tujuan) or nomor(asal) == nomor(tujuan):
            raise HTTPException(status_code=400, detail="Barang yang ditawarkan bukan versi lain dari warna ini. Muat ulang lalu pilih lagi.")
        kurang = _kurang(order, product_id)
        if kurang <= EPS:
            raise HTTPException(status_code=409, detail="Tidak ada lagi yang menunggu di barang ini. Muat ulang pesanannya.")
        siap = (await _stok(await ap.dari_pesanan(order), [ke], kurang))[ke].siap
        ambil = round(min(kurang, siap), 2)
        if ambil <= EPS:
            raise HTTPException(status_code=409, detail=f"{sebutan(nomor(tujuan)).capitalize()} baru saja habis diambil pesanan lain. Muat ulang pesanannya.")
        f = (await faktor_pesanan(order["items"]))
        ada = next((i for i in order["items"] if i["product_id"] == ke), None)
        dasar = float(baris.get("base_quantity") or baris["quantity"])
        if ambil + EPS >= dasar and not ada:
            isi = {"lines": [{"product_id": product_id, "replace_with": ke}]}
        else:
            isi = {"lines": [{"product_id": product_id, "remove": True} if ambil + EPS >= dasar else
                             {"product_id": product_id, "quantity": round((dasar - ambil) / f[product_id], 2)}]}
            if ada:
                isi["lines"].append({"product_id": ke, "quantity": round(float(ada["quantity"]) + ambil / f[ke], 2)})
            else:
                isi["add_items"] = [{"product_id": ke, "quantity": ambil}]
        amd = await _ubah(pps, order, {**isi, "versi_approval": isian, "note": f"Toko setuju {sebutan(nomor(tujuan))}: {siapa['approved_by']}"}, actor)
    return {**_jawab(amd), "qty": ambil, "unit": tujuan.get("base_unit") or "", "message": (
        f"Persetujuan dicatat. {_angka(ambil, tujuan.get('base_unit') or '')} pindah ke {sebutan(nomor(tujuan))}." if amd["status"] == "auto_applied" else
        f"Persetujuan dicatat. Harganya berbeda, jadi menunggu persetujuan {', '.join(amd.get('approvers') or []) or 'Manajer'}.")}


def _sesudah_disiapkan(versi: str) -> str:
    """Langkah pemegang pesanannya bila barangnya sudah di tangan gudang, jadi barisnya tidak bisa disusun ulang."""
    return f"Kirim {versi} dulu, tekan Tutup sisa di pesanan ini, lalu buat pesanan baru untuk sisanya."


def _jawab(amd: Dict[str, Any]) -> Dict[str, Any]:
    return {"status": "berlaku" if amd["status"] == "auto_applied" else "menunggu", "change_number": amd.get("number", "")}


async def _ubah(pps: Any, order: Dict[str, Any], body: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    from services.amendment_service import AmendmentError
    from services.so_override_service import OverrideError
    try:
        amd = await pps.ajukan(order, body, actor)
    except (OverrideError, AmendmentError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    from routers.order_changes import catat
    await catat(actor, order, amd)
    return amd


async def _catat(order: Dict[str, Any], ubah: Dict[str, Any], kejadian: str, s: Dict[str, Any], actor: Dict[str, Any], saring: Optional[Dict[str, Any]] = None) -> bool:
    from core_utils import timeline_entry
    from dependencies import audit
    isi = f"{s['product_name']} {_dan([sebutan(n) for n in s['versi']])}: {s['approved_by']} (toko)"
    ubah = {**ubah, "$set": {**(ubah.get("$set") or {}), "updated_at": now_iso()},
            "$push": {**(ubah.get("$push") or {}), "timeline": timeline_entry("versi_warna", kejadian, actor.get("name", ""), isi)}}
    if not (await db.sales_orders.update_one({"id": order["id"], **(saring or {})}, ubah)).modified_count:
        return False
    await audit(actor.get("name", ""), "so_versi_approval", "sales_order", order["id"], {"product_ids": s["product_ids"], "versi": s["versi"], "approved_by": s["approved_by"]},
                kejadian, scope_entity_id=order.get("entity_id") or "")
    return True


async def cabut(order_id: str, approval_id: str, isian: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Toko batal setuju campur versi. Dua langkah yang aman diulang: (1) persetujuannya ditandai dicabut, sejak itu versi yang dilepas tidak
    bisa berangkat (`pastikan_kirim`); (2) barisnya disusun lagi menjadi satu versi dan sisanya menunggu versi itu. Langkah 2 belum bisa
    (barangnya sudah disiapkan gudang, atau harganya perlu disetujui) → pesanannya tetap tertahan dengan kalimat apa yang harus dilakukan."""
    from input_rules import count_letters
    from services import alokasi_pesanan as ap
    from services.pesanan_tuntas import kunci_pesanan
    if not await ap.boleh_mencatat():
        raise HTTPException(status_code=403, detail="Anda belum punya akses untuk mencabut persetujuan toko. Minta sales pesanan ini.")
    alasan = str(isian.get("reason") or "").strip()
    async with kunci_pesanan(order_id, "mencabut persetujuan toko"):
        order = await _pesanan(order_id)
        a = next((x for x in order.get("versi_approvals") or [] if x["id"] == approval_id), None)
        if not a:
            raise HTTPException(status_code=404, detail="Persetujuan itu tidak ada di pesanan ini. Muat ulang pesanannya.")
        g = next((g for g in tercampur(order, await _muat(i["product_id"] for i in order["items"])).values() if set(g.barang) & set(a["product_ids"])), None)
        if a.get("dicabut") and not g:
            return {"status": "berlaku", "message": "Persetujuan ini sudah dicabut dan pesanannya sudah satu versi."}
        if a["jenis"] == "ganti" and not a.get("dicabut"):
            raise HTTPException(status_code=409, detail="Versinya sudah diganti. Kalau toko mau versi yang semula, ubah barangnya lewat Ubah pesanan.")
        if not a.get("dicabut"):
            if count_letters(alasan) < 3:
                raise HTTPException(status_code=400, detail="Tulis alasan toko tidak jadi setuju (minimal 3 huruf).")
            tetap = await _pertahankan(order, g, str(isian.get("keep_product_id") or "")) if g else ""
            tanda = {"by": actor.get("name", ""), "by_id": actor.get("id", ""), "at": now_iso(), "reason": alasan[:500], "pertahankan": tetap}
            if not await _catat(order, {"$set": {"versi_approvals.$.dicabut": tanda}}, "Toko batal setuju campur versi warna", a, actor,
                                {"versi_approvals": {"$elemMatch": {"id": approval_id, "dicabut": {"$exists": False}}}}):
                raise HTTPException(status_code=409, detail="Persetujuan ini baru saja dicabut orang lain. Muat ulang pesanannya.")
            a = {**a, "dicabut": tanda}
        if not g:
            return {"status": "berlaku", "message": "Persetujuan dicabut."}
        return await _satukan(await _pesanan(order_id), g, a, actor)


async def _pertahankan(order: Dict[str, Any], g: Kelompok, minta: str) -> str:
    """Versi yang tetap dikirim: yang sudah berangkat, atau pilihan orangnya, atau yang paling banyak dicadangkan."""
    sudah = await _dikirim(order["id"], g.barang)
    if len({g.nomor(p) for p in sudah}) > 1:
        raise HTTPException(status_code=409, detail="Kedua versi sudah dikirim, jadi persetujuannya tidak bisa dicabut lagi. Kalau toko menolak barangnya, ajukan retur.")
    if minta and minta not in g.barang:
        raise HTTPException(status_code=400, detail="Versi yang dipertahankan tidak ada di pesanan ini. Muat ulang lalu pilih lagi.")
    if sudah:
        p = next(iter(sudah))
        if minta and g.nomor(minta) != g.nomor(p):
            raise HTTPException(status_code=409, detail=f"{sebutan(g.nomor(p)).capitalize()} sudah dikirim, jadi versi itu yang dipertahankan.")
        return p
    return minta or max((i for i in order["items"] if i["product_id"] in g.barang), key=lambda i: (float(i.get("reserved_qty") or 0), -g.nomor(i["product_id"])))["product_id"]


async def _satukan(order: Dict[str, Any], g: Kelompok, a: Dict[str, Any], actor: Dict[str, Any], ulang: int = 3) -> Dict[str, Any]:
    """Baris versi yang dilepas dikeluarkan, jumlahnya pindah ke versi yang dipertahankan. Status pesanannya ditulis orang lain di antaranya
    (dilepas ke gudang) → dibaca ulang di sini, paling banyak `ulang` kali."""
    from services import permintaan_perubahan_service as pps
    from services.uom_service import faktor_pesanan
    tetap = a["dicabut"]["pertahankan"]
    n, lepas = g.nomor(tetap), [i for i in order["items"] if i["product_id"] in g.barang and g.nomor(i["product_id"]) != g.nomor(tetap)]
    versi_lepas = _dan([sebutan(x) for x in sorted({g.nomor(i["product_id"]) for i in lepas})])
    halangan = await pps.halangan_ganti(order, [i["product_id"] for i in lepas])
    if halangan:
        return {"status": "tertahan", "message": f"Persetujuan dicabut. Barangnya sudah disiapkan gudang, jadi {versi_lepas} ditahan dan tidak bisa berangkat. "
                                                 f"{_sesudah_disiapkan(sebutan(n))}"}
    f = await faktor_pesanan(order["items"])
    baris = next(i for i in order["items"] if i["product_id"] == tetap)
    lines: List[Dict[str, Any]] = [{"product_id": i["product_id"], "remove": True} for i in lepas]
    per_roll = baris.get("purchase_mode") == "roll"      # jumlah baris per roll mengikuti rollnya: tidak bisa ditambah
    if not per_roll:
        tambah = sum(float(i.get("base_quantity") or i["quantity"]) for i in lepas)
        lines.append({"product_id": tetap, "quantity": round(float(baris["quantity"]) + tambah / f[tetap], 2)})
    try:
        amd = await _ubah(pps, order, {"lines": lines, "note": f"Toko batal setuju campur versi: {a['dicabut']['reason']}", "versi_cabut": a["id"]}, actor)
    except HTTPException as exc:
        isi = exc.detail if isinstance(exc.detail, dict) else {"message": exc.detail}
        if isi.get("code") == "pesanan_berubah" and ulang > 0:
            return await _satukan(await _pesanan(order["id"]), g, a, actor, ulang - 1)
        sebab = isi.get("message")
        return {"status": "tertahan", "message": f"Persetujuan dicabut dan {versi_lepas} ditahan, tetapi pesanannya belum bisa disatukan: {sebab} Sesudah itu tekan Satukan versi."}
    if amd["status"] != "auto_applied":
        return {**_jawab(amd), "message": f"Persetujuan dicabut dan {versi_lepas} ditahan. Penyatuannya mengubah nilai pesanan, jadi menunggu persetujuan "
                                          f"{', '.join(amd.get('approvers') or []) or 'Manajer'}."}
    tunggu = _kurang(await _pesanan(order["id"]), tetap)
    lanjut = "." if per_roll else f" dan jumlahnya dicadangkan dari {sebutan(n)}." if tunggu <= EPS else (
        f" dan jumlahnya pindah ke {sebutan(n)}: {_angka(tunggu, g.satuan)} masih menunggu barang datang.")
    return {**_jawab(amd), "message": f"Persetujuan dicabut. {versi_lepas[0].upper()}{versi_lepas[1:]} dikeluarkan dari pesanan{lanjut}"}


async def penyatuan_gugur(amd: Dict[str, Any], order: Dict[str, Any]) -> str:
    """Permintaan ini lahir dari "Toko batal setuju" dan tokonya sudah setuju lagi → sebabnya tidak berlaku lagi; "" = masih berlaku."""
    asal = ((amd.get("payload") or {}).get("permintaan") or {}).get("versi_cabut")
    a = next((x for x in order.get("versi_approvals") or [] if x["id"] == asal), None) if asal else None
    if not a or not _disetujui(order, a.get("product_ids") or []):
        return ""
    lagi = next(x for x in reversed(order["versi_approvals"]) if x.get("jenis") == "campur" and not x.get("dicabut"))
    return f"{lagi['approved_by']} (toko) sudah setuju lagi campur versi warna {a['product_name']}, jadi kedua versinya tetap di pesanan."


# ── kabar, cetakan, data ────────────────────────────────────────────────────────────────────────────────────────────
async def kabari_versi_lain(product_id: str, entity_id: str) -> int:
    """Barang ini baru bebas: pesanan yang menunggu versi lain dari warna yang sama dikabari salesnya, sekali sehari. Tidak ada yang diisi
    sendiri, karena toko belum ditanya."""
    lain = await id_versi_lain(product_id)
    if not lain:
        return 0
    from services import alokasi_pesanan as ap
    from services.alert_ops_service import notify_backorder_ready
    from services.backorder_service import ACTIVE
    n = 0
    async for o in db.sales_orders.find({"entity_id": entity_id, "has_backorder": True, "status": {"$in": ACTIVE}, "backorders.product_id": {"$in": lain}}, {"_id": 0}):
        ditolak = {p for x in o.get("versi_approvals") or [] if x.get("dicabut") for p in x.get("product_ids") or []}
        if product_id in ditolak and not _disetujui(o, [product_id]):    # toko sudah menjawab tidak; panel pesanannya tetap bisa menawarkan
            continue
        for pid in (p for p in lain if _kurang(o, p) > EPS):
            siap = (await _stok(await ap.dari_pesanan(o), [product_id], _kurang(o, pid)))[product_id].siap
            if siap > EPS:
                n += await notify_backorder_ready(o, pid, kind="versi", qty=_kurang(o, pid), pengganti={"product_id": product_id, "siap": siap})
    return n


#: Cetakan yang menyebut versinya bila pesanannya memuat dua versi satu warna. Faktur pajak tidak: nama barangnya mengikuti yang dilaporkan.
CETAKAN = ("sales_order", "quotation", "invoice", "picking_list", "delivery_note", "shipment")


async def cetak(jenis: str, sumber: Dict[str, Any], isi: Dict[str, Any]) -> Dict[str, Any]:
    """Isi cetakan (`pdf_resolvers`) pesanan yang memuat dua versi warna yang sama: nama barangnya diberi "(versi 1)", "(versi 2)", dan
    persetujuan toko ditulis di catatannya. Pesanan lain dikembalikan apa adanya."""
    if jenis not in CETAKAN:
        return isi
    oid = sumber.get("order_id") or sumber.get("ref_order_id") if jenis == "shipment" else sumber.get("id")
    o = await db.sales_orders.find_one({"id": oid or "__none__", "items.versi_warna": {"$exists": True}}, {
        "_id": 0, "items": 1, "versi_approvals": 1})
    kel = tercampur(o, await _muat(i["product_id"] for i in o["items"])) if o else {}
    if not kel:
        return isi
    tanda = {p["id"]: f" ({sebutan(nomor(p))})" for g in kel.values() for p in g.barang.values()}
    sku = {p["sku"]: tanda[p["id"]] for g in kel.values() for p in g.barang.values() if p.get("sku")}
    baris = [*(isi.get("items") or []), *(b for t in [*(isi.get("extra_tables") or []), *(isi.get("appendix") or [])] for b in t.get("items") or [])]
    no = {str(b["roll"]) for b in baris if isinstance(b, dict) and b.get("roll")}
    roll = {r["roll_no"]: tanda[r["product_id"]] async for r in db.inventory_rolls.find({"roll_no": {"$in": sorted(no)}, "product_id": {"$in": list(tanda)}}, {
        "_id": 0, "roll_no": 1, "product_id": 1})} if no else {}
    for b in baris:
        t = (sku.get(b.get("sku") or b.get("kode")) or roll.get(str(b.get("roll") or ""))) if isinstance(b, dict) else None
        k = next((k for k in ("desc", "nama", "barang") if t and b.get(k)), None)
        if k and not str(b[k]).endswith(t):
            b[k] = f"{b[k]}{t}"
    # surat jalan yang sudah ditandatangani tidak berubah isinya karena persetujuannya dicabut sesudah barangnya berangkat
    kata = kalimat_setuju(o, pada=str(sumber.get("created_at") or "") if jenis == "shipment" else "")
    if jenis == "picking_list":
        kata = f"{kata} Pisahkan roll tiap versi, jangan ditukar.".strip()
        kata += "".join(f" {g.nama} {_dan([sebutan(n) for n in sorted({g.nomor(p) for p in tahan})])} ditahan, jangan dimuat." for g in kel.values() if (tahan := _tertahan(o, g)[0]))
    return {**isi, "notes": "\n".join(x for x in (isi.get("notes"), kata) if x)} if kata and jenis != "invoice" else isi


def kalimat_setuju(order: Dict[str, Any], singkat: bool = False, pada: str = "") -> str:
    """Persetujuan campur versi yang berlaku (sekarang, atau saat `pada`), untuk cetakan dan tugas gudang."""
    from services.pdf_resolvers import fmt_date

    def berlaku(x: Dict[str, Any]) -> bool:
        dicabut = (x.get("dicabut") or {}).get("at") or ""
        return x.get("jenis") == "campur" and ((x["at"] <= pada and (not dicabut or dicabut > pada)) if pada else not dicabut)
    return " ".join(f"{x['product_name']}: toko setuju {_dan([sebutan(n) for n in x['versi']])} dalam satu pesanan ({x['approved_by']}"
                    + ("" if singkat else f", dicatat {x['by']} {fmt_date(x['at'])}") + ")." for x in order.get("versi_approvals") or [] if berlaku(x))


async def tandai_tugas(tasks: List[Dict[str, Any]]) -> None:
    """Tugas gudang atas warna yang punya versi lain menyebut versinya, dan apa kata toko bila pesanannya tercampur (`versi_warna`)."""
    ids = sorted({t["order_id"] for t in tasks if t.get("order_id")})
    pesanan = {o["id"]: o async for o in db.sales_orders.find({"id": {"$in": ids}, "items.versi_warna": {"$exists": True}}, {
        "_id": 0, "id": 1, "items": 1, "versi_approvals": 1})} if ids else {}
    prods = await _muat(i["product_id"] for o in pesanan.values() for i in o["items"]) if pesanan else []
    kel = {oid: tercampur(o, prods) for oid, o in pesanan.items()}
    for t in tasks:
        o = pesanan.get(t.get("order_id") or "")
        n = next((i.get("versi_warna") for i in (o or {}).get("items") or [] if i["product_id"] == t.get("product_id")), None)
        if not n:
            continue
        g = next((g for g in kel[o["id"]].values() if t["product_id"] in g.barang), None)
        tahan, cabut = _tertahan(o, g) if g else (set(), None)
        if t["product_id"] in tahan:
            isi = f"Jangan dimuat: {'toko tidak jadi setuju campur versi' if cabut else 'toko belum setuju campur versi'}. {sebutan(n).capitalize()} ini ditahan sampai pesanannya dibereskan sales."
        elif g and cabut:
            isi = f"Ini {sebutan(n)}. Versi lain di pesanan ini ditahan karena toko tidak jadi setuju."
        elif g:
            isi = f"Ini {sebutan(n)}. Pesanan ini berisi {_dan([sebutan(x) for x in g.versi])}. {kalimat_setuju(o, singkat=True)} Pisahkan rollnya, jangan ditukar."
        else:
            isi = f"Ini {sebutan(n)}. Warna ini punya versi lain, jangan ditukar."
        t["versi_warna"] = {"nomor": n, "tertahan": t["product_id"] in tahan, "text": isi}
        akhiran = f" ({sebutan(n)})"
        if t.get("product_name") and not t["product_name"].endswith(akhiran):
            t["product_name"] += akhiran


async def periksa_data() -> List[str]:
    """INV-VP-03: pesanan yang memuat dua versi satu warna (mutu sama) punya catatan persetujuan toko, dan versi yang persetujuannya dicabut tidak
    dikirim sesudahnya. Pesanan lanjutan (dari retur atau pesanan khusus) boleh belum punya catatan selama belum ada yang dikirim: versinya masih
    ditahan. [] = ya. Hanya membaca (`scripts/verify_data_integrity.py`)."""
    out: List[str] = []
    async for o in db.sales_orders.find({"items.versi_warna": {"$exists": True}, "order_type": {"$ne": "sample"}, "quality_class": {"$ne": "bs"},
                                         "status": {"$nin": ["cancelled", "expired", "rejected"]}},
                                        {"_id": 0, "id": 1, "number": 1, "items.product_id": 1, "items.is_sample": 1, "versi_approvals": 1,
                                         "source_special_order_id": 1, "replacement_for_return": 1}):
        for g in tercampur(o, await _muat(i["product_id"] for i in o["items"])).values():
            if _disetujui(o, g.barang):
                continue
            tahan, a = _tertahan(o, g)
            if not a and (o.get("source_special_order_id") or o.get("replacement_for_return")) and not await _dikirim(o["id"], tahan):
                continue
            if not a:
                out.append(f"{o['number']}: {g.nama} memuat {_dan([sebutan(n) for n in g.versi])} tanpa persetujuan toko")
                continue
            lewat = await db.shipments.find({"order_id": o["id"], "product_id": {"$in": sorted(tahan)}, "status": {"$nin": list(SJ_BATAL)},
                                             "created_at": {"$gt": a["dicabut"]["at"]}}, {"_id": 0, "shipment_no": 1}).to_list(5)
            out += [f"{o['number']}: {s.get('shipment_no')} terbit untuk {g.nama} sesudah persetujuan tokonya dicabut" for s in lewat]
    return out
