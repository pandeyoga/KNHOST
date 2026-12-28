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
            fungsi di sini yang mengubah jawabannya: selama sakelar `katalog.pemasok_kedua` mati, semuanya diam.

  gerbang            pesanan baru, sebelum apa pun dicadangkan: tanya (409), atau jalankan pilihannya. Pilihan orangnya satu per pesanan.
  layar              pratinjau yang sama untuk katalog, keranjang, dan checkout, beserta versi yang disarankan.
  periksa_perubahan  Ubah pesanan: pindah versi dan campuran baru wajib menyebut orang toko yang setuju.
  tawarkan, cabut    sesudah pesanan jadi: sisa yang menunggu ditawarkan versi lain; toko batal setuju.
  pastikan_kirim     surat jalan: versi yang tidak (lagi) disetujui tidak berangkat.
  periksa_data       INV-VP-03.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import new_id, now_iso, qty_num_id
from db import db
from services import varian_pemasok_service as vps
from services.serempak import serempak

EPS = 0.01
GANTI, BAGI, CAMPUR, TUNGGU = "ganti", "split", "approved_mix", "wait"
#: Urutan tampil. Kalimat `ganti` diisi nomor versinya.
PILIHAN: Tuple[Tuple[str, str, str], ...] = (
    (GANTI, "Pakai versi {v} saja", "Versi {v} cukup untuk semuanya."),
    (BAGI, "Bagi kiriman", "Satu versi dikirim dulu. Sisanya menunggu versi yang sama."),
    (CAMPUR, "Toko sudah setuju campur versi", "Semua dicadangkan sekarang dari dua versi. Isi nama orang toko yang setuju."),
    (TUNGGU, "Tunggu satu versi yang cukup", "Belum ada yang dicadangkan sampai satu versi cukup untuk semuanya."),
)
BEDA = "Warnanya bisa sedikit beda."
HAL = "campur versi warna"
#: Surat jalan yang batal bukan bukti toko pernah menerima versi itu.
SJ_BATAL = ("cancelled", "void", "batal")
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
        nama = str(p.get("name") or p.get("sku") or p["id"])
        return nama if not warna or warna.casefold() in nama.casefold() else f"{nama} {warna}"

    @property
    def satuan(self) -> str:
        return next(iter(self.barang.values())).get("base_unit") or ""


def nomor(prod: Dict[str, Any]) -> int:
    return int(prod.get("versi_pemasok") or 0)


def kunci(prod: Dict[str, Any], lihat_mutu: bool = True) -> str:
    """Kunci sewarna; "" = barangnya tidak mungkin punya versi lain."""
    k = str(prod.get("kelompok_jual") or "")
    return f"{k}|{vps.mutu(prod)}" if k and lihat_mutu else k


def _susun(prods: Iterable[Dict[str, Any]], lihat_mutu: bool) -> Dict[str, Kelompok]:
    """Hanya kelompok yang benar-benar berisi dua versi atau lebih."""
    per: Dict[str, Dict[int, List[Dict[str, Any]]]] = {}
    for p in sorted(prods, key=lambda x: (nomor(x), vps.mutu(x), str(x.get("sku") or ""), x["id"])):
        k = kunci(p, lihat_mutu)
        if k:
            per.setdefault(k, {}).setdefault(nomor(p), []).append(p)
    return {k: Kelompok(k, {n: tuple(ps) for n, ps in v.items()}) for k, v in per.items() if len(v) > 1}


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


async def tandai(rows: List[Dict[str, Any]], kunci_id: str = "id") -> List[Dict[str, Any]]:
    """Baris barang untuk layar jual: `versi_warna` = {nomor, jumlah} bila warnanya punya versi lain, selain itu tidak ditambah apa pun."""
    ids = [r.get(kunci_id) for r in rows if r.get(kunci_id)]
    if kunci_id == "id" and not any(r.get("kelompok_jual") for r in rows):
        return rows
    punya = {p["id"]: p for p in await db.products.find({"id": {"$in": ids}, "kelompok_jual": {"$nin": [None, ""]}}, {
        "_id": 0, "id": 1, "kelompok_jual": 1, "versi_pemasok": 1, "grade": 1}).to_list(None)}
    semua: Dict[str, set] = {}
    async for p in db.products.find({"kelompok_jual": {"$in": sorted({p["kelompok_jual"] for p in punya.values()})}, "status": {"$ne": "inactive"}},
                                    {"_id": 0, "id": 1, "kelompok_jual": 1, "versi_pemasok": 1, "grade": 1}) if punya else _kosong():
        semua.setdefault(kunci(p), set()).add(nomor(p))
    for r in rows:
        p = punya.get(r.get(kunci_id))
        n = len(semua.get(kunci(p), ())) if p else 0
        if n > 1:
            r["versi_warna"] = {"nomor": nomor(p), "jumlah": n}
    return rows


async def _kosong():
    for x in ():
        yield x


def satu_kartu(isi: List[Any], ambil=lambda x: x) -> List[Any]:
    """Deretan barang (sorotan, terlaris, rekomendasi): warna yang sama dari pemasok lain tidak tampil dua kali. Yang pertama menang."""
    out, sudah = [], {}
    for x in isi:
        p = ambil(x)
        k = kunci(p)
        if k and sudah.setdefault(k, nomor(p)) != nomor(p):
            continue
        out.append(x)
    return out


async def tandai_baris(items: List[Dict[str, Any]]) -> None:
    """Baris pesanan mencatat nomor versinya (`versi_warna`) bila warnanya punya versi lain: dibaca layar, cetakan, dan tugas gudang."""
    for it in items:
        it.pop("versi_warna", None)
    for it in await tandai(items, "product_id"):
        if it.get("versi_warna"):
            it["versi_warna"] = it["versi_warna"]["nomor"]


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
    usulan: Dict[str, Dict[str, float]] = field(default_factory=dict)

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
        return {"code": self.kode, "key": self.g.kunci, "product_id": next(iter({**self.pesan, **self.per_roll})), "product_name": self.g.nama,
                "unit": self.g.satuan, "requested_qty": self.jumlah, "versi": self.baris(), "text": f"{self.kalimat()}.",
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
    akhir = await _terakhir_dikirim(customer_id, list(g.barang)) if terakhir is None else terakhir
    akhir_v = g.nomor(akhir) if akhir in g.barang else 0
    utama = dipakai[0] if len(dipakai) == 1 else _saran(g, sisa, total, akhir_v, roll or dipakai)[0]
    m = _Masalah(g, "VERSI_CAMPUR" if len(dipakai) > 1 else "VERSI_TIDAK_CUKUP", sisa, pesan, per_roll, utama)
    if len(roll) < 2:
        satu = [n for n in g.versi if ada[n] + EPS >= total and (not roll or n in roll)]
        if satu and total > EPS and (len(dipakai) > 1 or satu != dipakai):
            m.ganti = utama if utama in satu else _saran(g, sisa, total, akhir_v, satu)[0]
            m.usulan[GANTI] = _bagi(g.versi[m.ganti], total, sisa)
        m.usulan[BAGI] = m.usulan[TUNGGU] = _bagi(g.versi[utama], total, sisa) if total > EPS else {}
    # campur: tiap versi sebanyak yang dipesan dan ada; kekurangannya ke versi lain; yang tidak dimiliki siapa pun tetap di versi utamanya
    jatah = {n: round(min(dipesan.get(n, 0.0), ada[n]), 2) for n in g.versi}
    belum = round(total - sum(jatah.values()), 2)
    for n in sorted(g.versi, key=lambda x: (x != akhir_v, -(ada[x] - jatah[x]), x)):
        ambil = round(min(belum, ada[n] - jatah[n]), 2)
        if ambil > EPS:
            jatah[n], belum = round(jatah[n] + ambil, 2), round(belum - ambil, 2)
    if belum > EPS:
        jatah[utama] = round(jatah[utama] + belum, 2)
    m.usulan[CAMPUR] = {pid: q for n, q0 in jatah.items() if q0 > EPS for pid, q in _bagi(g.versi[n], q0, sisa).items()}
    return m


async def _opsi(masalah: List[_Masalah]) -> List[Dict[str, str]]:
    """Pilihan yang berlaku untuk SEMUA warna yang bermasalah dan boleh dipakai pelakunya."""
    from services import alokasi_pesanan as ap
    catat = await ap.boleh_mencatat()
    versi = "/".join(str(n) for n in dict.fromkeys(m.ganti for m in masalah))
    return [{"key": k, "label": label.format(v=versi), "help": bantu.format(v=versi)} for k, label, bantu in PILIHAN
            if all(k in m.usulan for m in masalah) and (catat or k != CAMPUR)]


async def _tolak(masalah: List[_Masalah]) -> HTTPException:
    from services import alokasi_pesanan as ap
    opsi = await _opsi(masalah)
    campur = any(m.kode == "VERSI_CAMPUR" for m in masalah)
    kunci_opsi = [o["key"] for o in opsi]
    cara = {GANTI: "pakai satu versi yang cukup", BAGI: "bagi kiriman", CAMPUR: "catat bahwa toko setuju campur versi", TUNGGU: "tunggu sampai satu versi cukup"}
    pilih = [cara[k] for k in kunci_opsi]
    saran = f" Pilih: {', '.join(pilih[:-1])}{' atau ' if len(pilih) > 1 else ''}{pilih[-1]}." if pilih else " Keluarkan salah satu versinya dari pesanan."
    if CAMPUR not in kunci_opsi and not await ap.boleh_mencatat():
        saran += f" Untuk campur versi, {ap.MINTA_SALES}."
    kepala = "Satu pesanan tidak boleh mencampur versi warna tanpa persetujuan toko." if campur else "Satu versi warna tidak cukup."
    return HTTPException(status_code=409, detail={
        "code": "VERSI_CAMPUR" if campur else "VERSI_TIDAK_CUKUP", "problems": [m.layar() for m in masalah], "options": opsi,
        "message": f"{kepala} {'; '.join(m.kalimat() for m in masalah)}. {BEDA}{saran}"})


# ── persetujuan toko ────────────────────────────────────────────────────────────────────────────────────────────────
def catatan(product_ids: Iterable[str], versi: Iterable[int], nama: str, penyetuju: Dict[str, str], actor: Dict[str, Any], cara: str,
            jenis: str = "campur") -> Dict[str, Any]:
    """`jenis`: "campur" = toko setuju beberapa versi dalam satu pesanan; "ganti" = toko setuju versinya diganti (tidak mengizinkan campur)."""
    return {"id": new_id("vera"), "jenis": jenis, "product_ids": sorted(product_ids), "versi": sorted(set(versi)), "product_name": nama, **penyetuju,
            "source": cara, "by": actor.get("name", ""), "by_id": actor.get("id", ""), "at": now_iso()}


def _disetujui(order: Dict[str, Any], barang: Iterable[str]) -> bool:
    """Toko setuju barang-barang ini bercampur, dan belum mencabutnya."""
    ada = {p for a in order.get("versi_approvals") or [] if a.get("jenis") == "campur" and not a.get("dicabut") for p in a.get("product_ids") or []}
    return set(barang) <= ada


def _campuran(items: Iterable[Dict[str, Any]], prods: Iterable[Dict[str, Any]], lihat_mutu: bool = True) -> Dict[str, Kelompok]:
    """Warna yang ada di pesanan ini dalam dua versi atau lebih."""
    ids = {i.get("product_id") for i in items if not i.get("is_sample")}
    return _susun((p for p in prods if p["id"] in ids), lihat_mutu)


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
    setuju: List[Dict[str, Any]] = field(default_factory=list)
    kelompok: Dict[str, Kelompok] = field(default_factory=dict)
    ctx: Any = None
    customer_id: str = ""

    def tunggu(self, product_id: str) -> bool:
        return self.kunci == TUNGGU and product_id in self.menunggu

    def sisa_menunggu(self, product_id: str) -> bool:
        return self.kunci in (BAGI, TUNGGU) and product_id in self.menunggu

    def isi_pesanan(self) -> Dict[str, Any]:
        return {"versi_approvals": self.setuju} if self.setuju else {}

    async def periksa_hasil(self, items: List[Dict[str, Any]]) -> None:
        """Sesudah dicadangkan: orang lain mendahului di antara pemeriksaan dan pencadangan, jadi satu versi ternyata tidak cukup → tanya lagi.
        Pemanggilnya melepas semua yang sudah dicadangkan."""
        kurang = {i["product_id"] for i in items if float(i.get("backorder_qty") or 0) > EPS and i.get("purchase_mode") != "roll"}
        if kurang:
            await self._tanya(items, [g for g in self.kelompok.values() if kurang & set(g.barang)], dipegang=True)

    async def tanya_lagi(self, items: List[Dict[str, Any]]) -> None:
        """Pencadangan ditolak dan semua rollnya sudah dilepas: bila sebabnya versi ini kini tidak cukup sedangkan versi lain ada, yang keluar
        pertanyaannya, bukan "stok tidak cukup"."""
        await self._tanya(items, list(self.kelompok.values()))

    async def _tanya(self, items: List[Dict[str, Any]], kel: List[Kelompok], dipegang: bool = False) -> None:
        if not self.ctx or self.kunci in (BAGI, TUNGGU):
            return
        masalah = []
        for g in kel:
            kena = [i for i in items if i["product_id"] in g.barang and not i.get("is_sample")]
            stok = await _stok(self.ctx, g.barang, 0.0)
            for i in kena if dipegang else ():    # yang baru saja dipegang pesanan ini masih miliknya
                stok[i["product_id"]].siap = round(stok[i["product_id"]].siap + float(i.get("reserved_qty") or 0), 2)
            pesan, per_roll = _jumlah((i["product_id"], float(i["base_quantity"]), i.get("purchase_mode") == "roll") for i in kena)
            m = await _nilai(self.ctx, g, pesan, per_roll, self.customer_id, stok)
            if m and (m.kode == "VERSI_TIDAK_CUKUP" or m.usulan[CAMPUR] != pesan):
                masalah.append(m)
        if masalah:
            raise await _tolak(masalah)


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
    metode = payload.fulfillment_method or "kirim"
    tempat = ap.tempat(kunci_kota(payload.fulfillment_city), (payload.fulfillment_site_id or "").strip(), metode)
    return ap.dari_checkout(order_id="", entity_id=entity_id, customer_id=(customer or {}).get("id") or "", kota_pelanggan=(customer or {}).get("city") or "",
                            kebijakan={**await get_allocation_policy(entity_id, customer or {}), **tempat}, grade_wajib={})


def _dasar(prod: Dict[str, Any], it: Any, faktor: Dict[str, float]) -> float:
    from services.uom_service import to_base
    return to_base(prod, float(it.quantity or 0), it.unit, faktor)


def _per_roll(it: Any) -> bool:
    return getattr(it, "purchase_mode", "qty") == "roll" and bool(getattr(it, "roll_lines", None))


async def gerbang(payload: Any, *, customer: Dict[str, Any], entity_id: str, actor: Dict[str, Any], tetap: bool = False) -> Hasil:
    """Periksa semua warna pesanan yang akan dibuat, SEBELUM harga dihitung dan sebelum apa pun dicadangkan. Tidak ada warna yang punya versi
    lain → tidak ada yang berubah. Pilihan orangnya (`payload.versi_choice`) dijalankan dengan menyusun ulang baris `payload` di sini, jadi
    harga, kiriman, dan pencadangannya mengikuti baris yang sebenarnya.
    `tetap` = pesanan lanjutan buatan sistem (pengganti retur, pesanan khusus): versinya tidak diganti dan tidak ditanyakan."""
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
        campur = _campuran([{"product_id": it.product_id} for it in baris], prods.values())
        setuju = [catatan(g.barang, g.versi, g.nama, _bawaan(payload.versi_approval), actor, "lanjutan") for g in campur.values()]
        return Hasil(BAGI, frozenset(prods), setuju, kel)
    from services.uom_service import load_fixed_factors
    faktor, ctx = await load_fixed_factors(), await _konteks(payload, customer, entity_id)
    masalah = []
    for g in kel.values():
        pesan, per_roll = _jumlah((it.product_id, _dasar(prods[it.product_id], it, faktor), _per_roll(it)) for it in baris if it.product_id in g.barang)
        m = await _nilai(ctx, g, pesan, per_roll, customer["id"])
        if m:
            masalah.append(m)
    if not masalah:
        return Hasil(kelompok=kel, ctx=ctx, customer_id=customer["id"])
    if pilihan == CAMPUR:
        penyetuju = await _penyetuju(payload.versi_approval.model_dump() if payload.versi_approval else None)
    if not pilihan or pilihan not in {o["key"] for o in await _opsi(masalah)}:
        raise await _tolak(masalah)
    setuju = []
    for m in masalah:
        target = m.usulan[pilihan]
        if target != m.pesan:
            _susun_ulang(payload, m.g, target, faktor)
        semua = {**target, **{p: q for p, q in m.per_roll.items() if q > EPS}}
        if pilihan == CAMPUR and len({m.g.nomor(p) for p in semua}) > 1:
            setuju.append(catatan(semua, (m.g.nomor(p) for p in semua), m.g.nama, penyetuju, actor, "checkout"))
    return Hasil(pilihan, frozenset(p for m in masalah for p in m.usulan[pilihan]), setuju, kel, ctx, customer["id"])


def _bawaan(isian: Any) -> Dict[str, str]:
    """Persetujuan yang diwarisi pesanan lanjutan; pesanan asalnya yang sudah memeriksanya."""
    d = isian.model_dump() if isian else {}
    return {"approved_by": str(d.get("approved_by") or "").strip() or "sesuai pesanan asal", "note": str(d.get("note") or "").strip()}


def _susun_ulang(payload: Any, g: Kelompok, target: Dict[str, float], faktor: Dict[str, float]) -> None:
    """Baris biasa warna ini diganti `target` ({barang: jumlah dasar}) di tempat yang sama; pembagian kirimannya ikut."""
    from services.uom_service import to_base
    kena = [it for it in payload.items if it.product_id in g.barang and not it.is_sample and not _per_roll(it)]
    contoh, urut = {it.product_id: it for it in reversed(kena)}, payload.items.index(kena[0])
    satuan = kena[0].unit
    baru, jumlah = [], {}
    for pid, dasar in target.items():
        asal = contoh.get(pid) or kena[0]
        f = to_base(g.barang[pid], 1.0, satuan, faktor, precision=6) or 1.0
        semula = [it for it in kena if it.product_id == pid]
        utuh = len(semula) == 1 and abs(_dasar(g.barang[pid], semula[0], faktor) - dasar) <= EPS
        q = semula[0].quantity if utuh else round(dasar / f, 2)
        jumlah[pid] = q
        baru.append(asal.model_copy(update={
            "product_id": pid, "quantity": q, "unit": satuan, "base_quantity": 0,
            **({} if utuh else {"qty_rolls": None, "target_quantity": None}),
            **({} if asal.product_id == pid else {"price_approval_id": ""})}))   # harga khusus disetujui untuk satu barang
    sisa = [it for it in payload.items if not any(it is k for k in kena)]
    payload.items = [*sisa[:urut], *baru, *sisa[urut:]]
    _bagi_kiriman(payload, g, jumlah)


def _bagi_kiriman(payload: Any, g: Kelompok, jumlah: Dict[str, float]) -> None:
    """Kiriman yang dipecah: tiap kiriman tetap membawa jumlah warna yang sama, diisi versi pertama sampai habis lalu versi berikutnya."""
    isi = dict(jumlah)
    for r in payload.rencana_kirim or []:
        milik = [b for b in r.baris if b.line_id.split("#")[0] in g.barang]
        if not milik:
            continue
        perlu, baru = round(sum(b.qty for b in milik), 4), []
        for pid in isi:
            n = round(min(perlu, isi[pid]), 4)
            if n > 0:
                baru.append(milik[0].model_copy(update={"line_id": pid, "qty": n}))
                isi[pid], perlu = round(isi[pid] - n, 4), round(perlu - n, 4)
        if perlu > 0 and baru:      # selisih pembulatan satuan
            baru[-1].qty = round(baru[-1].qty + perlu, 4)
        letak = r.baris.index(milik[0])
        lain = [b for b in r.baris if not any(b is m for m in milik)]
        r.baris = [*lain[:letak], *baru, *lain[letak:]]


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
    harga = await customer_price_service.resolve_many(entity_id, cid, list(semua), semua)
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
