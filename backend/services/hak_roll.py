"""G5-B (putaran 4) — SATU pintu "roll ini boleh dipakai siapa".

Kenapa ada: jumlah janji tidak pernah melebihi barang, tetapi rollnya sendiri tidak bertuan. Begitu barang sebuah kedatangan
bebas (lulus periksa mutu, atau dilepas pesanan yang batal), siapa pun yang membaca stok lebih dulu mengambilnya, termasuk
pesanan yang baru dibuat dan janji dari kedatangan lain. Pemilik janjinya mendapat 0.

Aturannya:
* Roll yang berasal dari kedatangan yang sudah dijanjikan (`sales_orders.backorders[].kedatangan`) hanya boleh dipakai pemilik
  janjinya, sampai sebesar janjinya yang belum diterima. Selebihnya bebas untuk siapa saja.
* Bagian itu DIHITUNG dari roll dan janji yang ada, tidak ditandai di roll. Jadi tidak ada penanda yang bisa tertinggal, dan
  hasilnya tidak bergantung siapa yang datang lebih dulu.
* Roll untuk seorang pemilik janji harus LAYAK baginya: aturan yang sama dengan pengambilannya (`alokasi_pesanan.layak`: PT,
  mutu, gudang, kota ambil, penyisihan, asal retur, lalu lot toko). Janji yang barangnya tidak layak tidak menahan apa pun.
* Beberapa pemilik janji atas satu kedatangan dilayani menurut waktu mengikat; roll yang hanya cocok untuk satu dari mereka
  disimpan untuknya.
* Roll bebas lain (pesanan batal, tahanan dilepas, stok awal, sisa kedatangan) adalah hak pesanan yang MENUNGGU barang itu,
  tertua dulu, sebesar kekurangannya yang belum ditutup janji di atas (putaran 6). Jadi begitu sebuah roll bebas ia sudah
  bertuan, juga selagi pengisiannya masih berjalan di latar atau pesanan pemiliknya sedang dikunci orang: pesanan baru
  tidak bisa mendahului. Pesanan yang rollnya baru dilepas orang tidak mengambil kembali roll itu (`stok_sejak`). Bahan
  makloon yang belum terkunci di roll tidak ikut dibagikan.
* Lot: toko "wajib satu lot" didahulukan pada lot yang boleh atau paling cukup baginya. Selama pengisiannya belum pernah dicoba,
  lot lain ikut disimpan sampai sebesar janjinya (tokonya mungkin setuju); sesudah tercatat "menunggu persetujuan toko"
  (`lot_hold`) lot lain itu bebas lagi. Toko yang menunggu satu lot (`lot_wait`) hanya memegang lot yang memang bisa cukup.

  hitung(barang, PT, rolls)   pembagiannya sekarang → `Hak`
  Hak.terapkan(rolls, pesanan)   roll untuk pesanan itu, sesudah bagian pesanan lain dikurangi (`sisakan` = bagian mereka)
  tolak(...) / masih_boleh(...)  periksa roll yang ditunjuk orang sebelum diambil, dan periksa lagi sesudah diambil: dua orang yang
                                 membaca bersamaan tidak bisa berdua mengambil bagian orang ketiga
  sesudah_fakta(rolls)           rollnya ditahan, rusak, hilang, dikoreksi, atau dikembalikan: tidak ditolak, tetapi janjinya langsung
                                 pindah dan salesnya dikabari; `terdampak` memberi tahu layarnya lebih dulu

Semua pengambil stok lewat sini: `roll_service` (pesanan baru, isi Pending, koreksi, Keep, tukar roll, antar-PT, pindah gudang),
`makloon_roll_lock`, sampel, barang keluar manual, penyisihan roll, tahan stok dan WIP per jumlah, bahan makloon, perbaikan. Pintu
baru yang lupa ditolak `scripts/guardrails/verify_hak_roll.py`. Angka "Tersedia" (`stock_figures.segments`) memakainya juga.
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException

from db import db

logger = logging.getLogger(__name__)
EPS = 0.01
Dok = Tuple[str, str]   # (sumber, id dokumen)
_ORDER = {"_id": 0, "allocations": 0, "timeline": 0, "status_history": 0, "tax_snapshot": 0, "pending_approvals": 0}
#: `dok` bagian antrean: roll bebas biasa, bukan dari kedatangan yang dijanjikan.
STOK: Dok = ("stok", "")


def _bebas(r: Dict[str, Any]) -> float:
    from services.roll_service import free_length
    return free_length(r)


class Hak:
    """Pembagian roll bebas kepada pemilik janji lalu kepada antrean. `bagian` = [{roll_id, so_id, number, product_id, entity_id,
    warehouse_id, dok, qty, at}] (`dok` = `STOK` untuk bagian antrean); `awas` = roll yang diperebutkan (kedatangannya dijanjikan,
    atau ada yang menunggu barangnya), jadi diperiksa lagi sesudah diambil; `belum` = roll bebasnya belum cukup untuk semua;
    `tanya` = [(pesanan, barang, PT)] yang tokonya perlu ditanya lagi karena ada lot lain yang belum pernah ditawarkan."""

    def __init__(self, bagian: Optional[List[Dict[str, Any]]] = None, awas: Iterable[str] = (), belum: bool = False,
                 tanya: Iterable[Tuple[str, str, str]] = ()):
        self.bagian, self.awas, self.belum, self.tanya = bagian or [], set(awas), belum, list(tanya)
        self._per: Dict[str, List[Dict[str, Any]]] = {}
        for b in self.bagian:
            self._per.setdefault(b["roll_id"], []).append(b)

    def lain(self, roll_id: str, order_id: str = "") -> float:
        """Panjang roll itu yang menjadi hak pesanan selain `order_id`."""
        return round(sum(b["qty"] for b in self._per.get(roll_id, []) if b["so_id"] != order_id), 4)

    def di_roll(self, roll_id: str) -> List[Dict[str, Any]]:
        """Bagian roll itu per pesanan yang memilikinya."""
        return self._per.get(roll_id, [])

    def nomor(self, roll_id: str, order_id: str = "") -> List[str]:
        return list(dict.fromkeys(b["number"] or "pesanan lain" for b in self._per.get(roll_id, []) if b["so_id"] != order_id))

    def milik(self, order_id: str, product_id: str = "") -> Dict[str, float]:
        """{roll: panjang} hak pesanan itu."""
        out: Dict[str, float] = {}
        for b in self.bagian:
            if b["so_id"] == order_id and product_id in ("", b["product_id"]):
                out[b["roll_id"]] = round(out.get(b["roll_id"], 0.0) + b["qty"], 4)
        return out

    def pemilik(self) -> List[Tuple[str, str, str]]:
        """[(pesanan, barang, PT)] yang barangnya sudah bisa diberikan: pemilik janji urut waktu mengikat, lalu antrean urut umur."""
        return list(dict.fromkeys((b["so_id"], b["product_id"], b["entity_id"])
                                  for b in sorted(self.bagian, key=lambda b: (b["dok"] == STOK, b["at"], b["so_id"]))))

    def terapkan(self, rolls: List[Dict[str, Any]], order_id: str = "", hanya_janji: bool = False) -> List[Dict[str, Any]]:
        """`rolls` (`length_remaining` = panjang bebas) untuk pesanan itu: bagian pesanan lain dikurangi, yang habis dibuang.
        Roll yang tidak lagi utuh diberi `physical_length` (dipesan per panjang) dan `sisakan` (panjang yang harus tertinggal).
        `hanya_janji` = hanya roll yang memang hak pesanan ini, paling banyak sebesar haknya."""
        milik = self.milik(order_id) if hanya_janji else {}
        out = []
        for r in rolls:
            sisih, ada = self.lain(r["id"], order_id), float(r["length_remaining"])
            boleh = min(ada - sisih, milik.get(r["id"], 0.0)) if hanya_janji else ada - sisih
            if boleh <= EPS:
                continue
            if boleh < ada - EPS:
                r = {**r, "physical_length": r.get("physical_length", ada), "length_remaining": round(boleh, 4), "sisakan": sisih}
            out.append({**r, "asal_dijanjikan": True} if r["id"] in self.awas else r)
        return out

    def tanpa_janji(self, rolls: List[Dict[str, Any]], order_id: str = "") -> List[Dict[str, Any]]:
        """`rolls` mentah dengan bagian pesanan lain ditulis sebagai panjang yang sudah dipesan, jadi `free_length` = yang boleh
        diambil; yang habis dibuang. `sisakan` = bagian itu, untuk CAS pengambilnya. Untuk pengambil yang bukan pesanan."""
        out = []
        for r in rolls:
            n = self.lain(r["id"], order_id)
            r = {**r, "length_reserved": round(float(r.get("length_reserved") or 0) + n, 4), "sisakan": n} if n > EPS else r
            if n <= EPS or _bebas(r) > EPS:
                out.append(r)
        return out

    def per_gudang(self) -> Dict[Tuple[str, str, str], Tuple[float, int]]:
        """{(barang, gudang, PT): (panjang yang sudah dijanjikan, jumlah roll yang seluruh sisanya dijanjikan)} — pengurang
        angka "Tersedia"."""
        out: Dict[Tuple[str, str, str], Tuple[float, int]] = {}
        habis = set()
        for b in self.bagian:
            k = (b["product_id"], b["warehouse_id"], b["entity_id"])
            n, r = out.get(k, (0.0, 0))
            baru = b["habis"] and b["roll_id"] not in habis
            habis |= {b["roll_id"]} if baru else set()
            out[k] = (round(n + b["qty"], 4), r + int(baru))
        return out


async def _menunggu(product_ids: Optional[List[str]], entity_id: str) -> List[Dict[str, Any]]:
    """Baris kekurangan semua pesanan aktif, satu per pesanan × barang, tertua dulu (dokumennya dibaca belakangan, hanya bila
    memang ada roll yang bisa dibagikan): [{so_id, number, product_id, entity_id, butuh, antre, stok_sejak, lot_hold, lot_wait,
    kedatangan, terkunci}]. `terkunci` = sedang dikerjakan seseorang, jadi yang dipegangnya mungkin belum tercatat."""
    from services.backorder_service import ACTIVE
    out: List[Dict[str, Any]] = []
    async for so in db.sales_orders.find(
            {"has_backorder": True, "status": {"$in": ACTIVE}, **({"entity_id": entity_id} if entity_id else {}),
             **({"backorders.product_id": product_ids[0] if len(product_ids) == 1 else {"$in": product_ids}} if product_ids else {})},
            {"_id": 0, "id": 1, "number": 1, "entity_id": 1, "created_at": 1, "backorders": 1, "saga_lock.token": 1}):
        out += _baris(so, product_ids)
    out.sort(key=lambda j: (j["antre"], j["so_id"]))
    return out


def _baris(so: Dict[str, Any], product_ids: Optional[Iterable[str]]) -> List[Dict[str, Any]]:
    per: Dict[str, Dict[str, Any]] = {}
    for bo in so.get("backorders") or []:
        pid, n = bo.get("product_id"), float(bo.get("backorder_qty") or 0)
        if not pid or (product_ids and pid not in product_ids) or bo.get("status") == "fulfilled" or n <= EPS:
            continue
        j = per.setdefault(pid, {
            "so_id": so["id"], "number": so.get("number") or "", "product_id": pid, "entity_id": so.get("entity_id") or "",
            "butuh": 0.0, "antre": str(so.get("created_at") or ""), "stok_sejak": "",
            "lot_hold": None, "lot_wait": False, "kedatangan": [], "terkunci": bool(so.get("saga_lock"))})
        j["butuh"] = round(j["butuh"] + n, 4)
        j["stok_sejak"] = max(j["stok_sejak"], bo.get("stok_sejak") or "")
        j["lot_hold"], j["lot_wait"] = j["lot_hold"] or bo.get("lot_hold"), j["lot_wait"] or bool(bo.get("lot_wait"))
        j["kedatangan"] += [{**k, "butuh": n} for k in bo.get("kedatangan") or [] if k.get("doc_id")]
    return list(per.values())


def tersisa(qty: float, dipegang_dulu: float, dipegang_kini: float) -> float:
    """Janji yang belum sampai ke tangan pesanannya: yang bertambah dipegang sejak janji ditulis sudah dipenuhi."""
    return round(max(qty - max(dipegang_kini - dipegang_dulu, 0.0), 0.0), 4)


def bebas_sejak(r: Dict[str, Any]) -> str:
    """Kapan roll ini terakhir bebas: lahir, atau masuk Tersedia. Pengambilan yang dibatalkan di tengah tidak dihitung."""
    from services.status_history import time_of
    masuk = [e for e in r.get("status_history") or [] if e.get("status") == "available" and not str(e.get("action") or "").endswith("_rollback")]
    return max(str(r.get("created_at") or ""), time_of(masuk[-1]) if masuk else "")


class _Bacaan:
    """Pesanan, toko, dan roll di tangan mereka, dibaca sekaligus per kelompok: ratusan pesanan yang menunggu tidak boleh berarti
    ratusan kueri di Etalase dan checkout."""

    def __init__(self, pids: Iterable[str], seolah_lepas: Dict[str, float], order_id: str):
        self.pids, self.seolah, self.order_id = sorted(set(pids)), seolah_lepas, order_id
        self.pesanan: Dict[str, Dict[str, Any]] = {}
        self.konteks: Dict[str, Any] = {}
        self.di_tangan: List[Dict[str, Any]] = []
        self.tangan: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        self.butuh: Dict[Tuple[str, str], float] = {}      # kekurangan pesanan terkunci, dibaca sebelum roll di tangannya
        self.belum_tercatat: Dict[Tuple[str, str], float] = {}

    async def muat(self, baris: Iterable[Dict[str, Any]]) -> None:
        from services import alokasi_pesanan as ap, pasokan_bebas as pb
        baru = {j["so_id"]: j for j in baris if j["so_id"] not in self.pesanan}
        if not baru:
            return
        dok = {o["id"]: o async for o in db.sales_orders.find({"id": {"$in": sorted(baru)}}, _ORDER)}
        kunci = sorted({x for x, j in baru.items() if j["terkunci"]} | ({self.order_id} & baru.keys()))
        tercatat: Dict[str, set] = {}
        async for o in db.sales_orders.find({"id": {"$in": kunci}}, {
                "_id": 0, "id": 1, "backorders": 1, "allocations.rolls.roll_id": 1, "allocations.rolls.reservation_id": 1}) if kunci else _kosong():
            tercatat[o["id"]] = {x for a in o.get("allocations") or [] for r in a.get("rolls") or []
                                 for x in (r.get("reservation_id"), r.get("roll_id"))}
            for j in _baris(o, self.pids):
                self.butuh[(o["id"], j["product_id"])] = j["butuh"]
            for pid in self.pids:
                self.butuh.setdefault((o["id"], pid), 0.0)
        # Dibaca SESUDAH pesanannya: pengisi memegang roll lebih dulu, baru menyimpan pesanannya.
        pegang = await pb.roll_dipegang(self.pids, baru)
        self.di_tangan += pegang
        for r in pegang:
            milik = [((r.get("reserved_ref") or {}).get("id"), r["id"], float(r.get("length_remaining") or 0)),
                     *(((b.get("ref") or {}).get("id"), b.get("id"), float(b.get("qty") or 0)) for b in r.get("length_reservations") or [])]
            for so, tanda, n in milik:
                if so in baru:
                    k = (so, r["product_id"])
                    if r not in self.tangan.setdefault(k, []):
                        self.tangan[k].append(r)
                    if so in tercatat and tanda not in tercatat[so]:
                        self.belum_tercatat[k] = self.belum_tercatat.get(k, 0.0) + n - (
                            self.seolah.get(r["id"], 0.0) if so == self.order_id else 0.0)
        self.konteks.update(await ap.dari_banyak(dok.values()))
        self.pesanan.update({x: dok.get(x) or {} for x in baru})

    async def layak(self, j: Dict[str, Any], rolls: List[Dict[str, Any]], whs: Dict[str, Any]) -> List[Dict[str, Any]]:
        from services import alokasi_pesanan as ap
        from services.bs_penjualan import baris_bs
        o = self.pesanan[j["so_id"]]
        if j["stok_sejak"]:   # rollnya dilepas orang: hanya yang bebas sesudah itu, atau yang memang disisihkan untuknya
            rolls = [r for r in rolls if bebas_sejak(r) > j["stok_sejak"] or j["so_id"] in str(r.get("earmarked_for") or "")]
        return await ap.layak(self.konteks[j["so_id"]], j["product_id"], rolls, whs, baris_bs(
            o, next((x for x in o.get("items") or [] if x.get("product_id") == j["product_id"]), {})))

    async def kebijakan(self, j: Dict[str, Any], tunggu: bool = False) -> Dict[str, Any]:
        from services import alokasi_pesanan as ap, roll_service as rs
        ctx, pid = self.konteks[j["so_id"]], j["product_id"]
        return await rs._lengkapi_lokasi(await ap._kebijakan(ctx, pid, False, tunggu, acuan=ap.lot_dipegang(
            ctx, pid, self.tangan.get((j["so_id"], pid), []))), "", ctx.entity_id)


async def _kosong():
    for x in ():
        yield x


#: {roll: panjang} yang tadinya dipegang pesanan yang sedang diubah di permintaan ini (`boleh_dipegang_lagi`).
_dilepas: ContextVar[Dict[str, float]] = ContextVar("roll_dilepas_sendiri", default={})


@asynccontextmanager
async def boleh_dipegang_lagi(order_id: str):
    """Mengubah pesanan (pindah kota, ubah rencana kirim, koreksi yang gagal di tengah) melepas rollnya dulu lalu memegang lagi yang
    masih cocok. Selama itu antrean belum menerima roll yang dilepasnya; yang tidak jadi dipegang lagi bebas begitu selesai."""
    isi = dict(_dilepas.get())
    async for r in db.inventory_rolls.find({"$or": [{"reserved_ref.id": order_id}, {"length_reservations.ref.id": order_id}]},
                                           {"_id": 0, "id": 1, "reserved_ref.id": 1, "length_remaining": 1, "length_reservations": 1}):
        n = float(r.get("length_remaining") or 0) if (r.get("reserved_ref") or {}).get("id") == order_id else sum(
            float(b.get("qty") or 0) for b in r.get("length_reservations") or [] if (b.get("ref") or {}).get("id") == order_id)
        isi[r["id"]] = round(isi.get(r["id"], 0.0) + n, 4)
    tanda = _dilepas.set(isi)
    try:
        yield
    finally:
        _dilepas.reset(tanda)


async def hitung(product_ids: Optional[Iterable[str]], entity_id: str = "", rolls: Optional[List[Dict[str, Any]]] = None,
                 seolah_lepas: Optional[Dict[str, float]] = None, order_id: str = "", tanpa_pesanan: str = "") -> Hak:
    """Pembagian roll bebas sekarang (`product_ids` None = semua barang). `rolls` = roll bebas barang × PT itu yang sudah dibaca
    pemanggil (`roll_service.roll_mentah`, belum disaring untuk siapa pun); None = dibaca di sini. `seolah_lepas` = {roll:
    panjang} di `rolls` yang sebenarnya sedang dipegang `order_id`. `tanpa_pesanan` = pesanan yang tidak ikut antre. Tidak ada
    yang menunggu barangnya: satu kueri saja."""
    from services import roll_service as rs
    ids = [p for p in dict.fromkeys(product_ids or []) if p]
    if rolls == [] or not (ids or product_ids is None):
        return Hak()
    menunggu = [j for j in await _menunggu(ids or None, entity_id) if j["so_id"] != tanpa_pesanan]
    if not menunggu:
        return Hak()
    if rolls is None:
        rolls = await rs.roll_mentah(sorted({j["product_id"] for j in menunggu}), entity_id)
    rolls = [r for r in rolls if _bebas(r) > EPS]
    ada = {(r["product_id"], r.get("owner_entity_id") or "") for r in rolls}
    rebut = [j for j in menunggu if (j["product_id"], j["entity_id"]) in ada]
    if not rebut:
        return Hak(belum=True)
    baca = _Bacaan((j["product_id"] for j in rebut), seolah_lepas or {}, order_id)
    whs = await rs._gudang_alokasi()
    sisa = {r["id"]: _bebas(r) for r in rolls}
    bagian, belum = await _bagi_janji(rebut, rolls, sisa, baca, whs)
    simpan = {x: min(n, sisa[x]) for x, n in _dilepas.get().items() if x in sisa}
    sisa.update({x: sisa[x] - n for x, n in simpan.items()})
    antre, tanya, kurang = await _bagi_antrean(rebut, rolls, sisa, baca, whs, bagian)
    bagian += antre
    sisa.update({x: sisa[x] + n for x, n in simpan.items()})
    for b in bagian:
        b["habis"] = sisa[b["roll_id"]] <= EPS
    pasangan = {(j["product_id"], j["entity_id"]) for j in rebut}
    awas = {r["id"] for r in rolls if (r["product_id"], r.get("owner_entity_id") or "") in pasangan}
    return Hak(bagian, awas, belum or kurang or len(rebut) < len(menunggu), tanya)


def _bagian(j: Dict[str, Any], r: Dict[str, Any], dok: Dok, label: str, n: float, at: str) -> Dict[str, Any]:
    return {"roll_id": r["id"], "so_id": j["so_id"], "number": j["number"], "product_id": j["product_id"],
            "entity_id": j["entity_id"], "warehouse_id": r.get("warehouse_id") or "", "dok": dok, "lot": r.get("lot"),
            "label": label, "qty": n, "at": at}


async def bisa_memakai(product_id: str, entity_id: str, rolls: List[Dict[str, Any]], pesanan: Iterable[str]) -> Dict[str, float]:
    """{pesanan: panjang dari `rolls` yang bisa dipakainya} seandainya hanya dia yang menunggu: orang memilih penerimanya, jadi
    antrean tidak dilihat, tetapi aturan tokonya (mutu, kota, lot) tetap: lot yang masih harus ditanyakan ke tokonya tidak ikut
    (`lot_hold` terisi). `rolls` = `length_remaining` adalah yang ditawarkan."""
    from services import roll_service as rs
    mau = set(pesanan)
    baris = [{**j, "stok_sejak": "", "lot_hold": j["lot_hold"] or {"lots": []}} for j in await _menunggu([product_id], entity_id) if j["so_id"] in mau]
    baca, whs = _Bacaan([product_id], {}, ""), await rs._gudang_alokasi()
    await baca.muat(baris)
    out: Dict[str, float] = {}
    for j in baris:
        bagian, _, _ = await _bagi_antrean([j], rolls, {r["id"]: float(r["length_remaining"]) for r in rolls}, baca, whs, [], bahan=False)
        out[j["so_id"]] = round(sum(b["qty"] for b in bagian), 2)
    return out


async def sisa_dilepas(product_ids: Iterable[str]) -> Dict[Tuple[str, str], float]:
    """PP-28 — {(pesanan, barang): panjang yang masih bisa ditahannya lagi} untuk pesanan yang rollnya dilepas orang (`stok_sejak`) dan belum
    dipesan ulang. Stok yang sudah menjadi hak pesanan lain tidak dihitung, dan satu roll tidak dihitung untuk dua pesanan: yang menunggu lebih
    lama didahulukan, sama dengan bila keduanya memesan ulang. Hanya membaca."""
    from services import roll_service as rs
    pids = [p for p in dict.fromkeys(product_ids) if p]
    if not pids:
        return {}
    mau = [{**j, "stok_sejak": "", "lot_hold": j["lot_hold"] or {"lots": []}} for j in await _menunggu(pids, "") if j["stok_sejak"]]
    if not mau:
        return {}
    mentah = await rs.roll_mentah(sorted({j["product_id"] for j in mau}))
    out: Dict[Tuple[str, str], float] = {}
    baca, whs = _Bacaan(pids, {}, ""), await rs._gudang_alokasi()
    await baca.muat(mau)
    for pt in sorted({j["entity_id"] for j in mau}):
        ids = sorted({j["product_id"] for j in mau if j["entity_id"] == pt})
        milik = [r for r in mentah if (r.get("owner_entity_id") or "") == pt and r["product_id"] in ids]
        rolls = (await hitung(ids, pt, milik)).tanpa_janji(milik) if milik else []
        bagian, _, _ = await _bagi_antrean([j for j in mau if j["entity_id"] == pt], rolls, {r["id"]: _bebas(r) for r in rolls}, baca, whs, [])
        for b in bagian:
            k = (b["so_id"], b["product_id"])
            out[k] = round(out.get(k, 0.0) + b["qty"], 2)
    return out


async def _bagi_janji(menunggu: List[Dict[str, Any]], rolls: List[Dict[str, Any]], sisa: Dict[str, float], baca: _Bacaan,
                      whs: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], bool]:
    """Tahap 1: roll dari kedatangan yang dijanjikan → pemilik janjinya, menurut waktu mengikat. `sisa` dikurangi di tempat."""
    from services import pasokan_bebas as pb
    janji = sorted(({**j, "dok": (k["source"], k["doc_id"]), "qty": float(k["qty"]), "dipegang": float(k.get("dipegang") or 0),
                     "at": k.get("at") or "", "butuh": k["butuh"], "label": k.get("number") or ""}
                    for j in menunggu for k in j["kedatangan"]), key=lambda j: (j["at"], j["so_id"]))
    if not janji:
        return [], False
    tanda = await pb.penanda_roll({j["dok"] for j in janji})
    per: Dict[Tuple[Dok, str, str], List[Dict[str, Any]]] = {}
    for r in rolls:
        d = pb.asal_roll(r, tanda)
        if d:
            per.setdefault((d, r["product_id"], r.get("owner_entity_id") or ""), []).append(r)
    janji = [j for j in janji if (j["dok"], j["product_id"], j["entity_id"]) in per]
    if not janji:
        return [], False
    await baca.muat(janji)
    pids, sos = {j["product_id"] for j in janji}, {j["so_id"] for j in janji}
    pegang = await pb.dipegang({j["dok"] for j in janji}, pids, sos, baca.di_tangan)
    for r in rolls:
        k = (baca.order_id, r["product_id"], pb.asal_roll(r, tanda))
        if r["id"] in baca.seolah and k in pegang:
            pegang[k] -= baca.seolah[r["id"]]
    for j in janji:
        j["qty"] = min(tersisa(j["qty"], j["dipegang"], pegang.get((j["so_id"], j["product_id"], j["dok"]), 0.0)), j["butuh"])
    janji = [j for j in janji if j["qty"] > EPS]
    if not janji:
        return [], False
    menurut: Dict[Tuple[Dok, str, str], List[Dict[str, Any]]] = {}
    for j in janji:
        menurut.setdefault((j["dok"], j["product_id"], j["entity_id"]), []).append(j)
    # Roll yang masih diperiksa mutu ikut menentukan LOT mana yang dipilih, supaya pilihannya tidak berganti-ganti selama
    # roll satu kedatangan lulus satu per satu; ia sendiri belum bisa dibagikan.
    diperiksa, datang = await asyncio.gather(_di_periksa(menurut, tanda), _masih_datang(janji))
    bagian: List[Dict[str, Any]] = []
    belum = False
    for kunci, grup in menurut.items():
        layak = {i: await baca.layak(j, per[kunci] + diperiksa.get(kunci, []), whs) for i, j in enumerate(grup)}
        rebutan: Dict[str, int] = {}
        for daftar in layak.values():
            for r in daftar:
                rebutan[r["id"]] = rebutan.get(r["id"], 0) + 1
        milik = {r["id"] for r in per[kunci]}
        for i, j in enumerate(grup):
            mau = j["qty"]
            for r in _urutan(j, baca.konteks[j["so_id"]], layak[i], {x: sisa[x] for x in milik}, rebutan, whs,
                             await baca.kebijakan(j), datang.get(kunci, 0.0)):
                n = round(min(sisa[r["id"]], mau), 2)
                if n <= EPS:
                    continue
                sisa[r["id"]], mau = round(sisa[r["id"]] - n, 4), round(mau - n, 4)
                bagian.append(_bagian(j, r, j["dok"], j["label"], n, j["at"]))
                if mau <= EPS:
                    break
            belum = belum or mau > EPS
    return bagian, belum


async def _bagi_antrean(menunggu: List[Dict[str, Any]], rolls: List[Dict[str, Any]], sisa: Dict[str, float], baca: _Bacaan,
                        whs: Dict[str, Any], sudah: List[Dict[str, Any]],
                        bahan: bool = True) -> Tuple[List[Dict[str, Any]], List[Tuple[str, str, str]], bool]:
    """Tahap 2: roll bebas yang tersisa → pesanan yang menunggu, tertua dulu. Pesanannya dibaca berkelompok sampai rollnya habis,
    jadi biayanya mengikuti banyaknya barang, bukan panjang antreannya. `bahan` = sisakan bahan makloon yang belum terkunci."""
    from services.roll_service import kelompok_lot
    from services.stock_figures import makloon_by_product_entity
    antre: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    per: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for j in menunggu:
        antre.setdefault((j["product_id"], j["entity_id"]), []).append(j)
    for r in rolls:
        k = (r["product_id"], r.get("owner_entity_id") or "")
        if k in antre:
            per.setdefault(k, []).append(r)
    for k in antre:   # barang yang tidak punya satu roll bebas pun: antreannya tetap dibaca, tidak ada yang dibagi
        per.setdefault(k, [])
    dapat: Dict[Tuple[str, str], float] = {}
    for b in sudah:
        dapat[(b["so_id"], b["product_id"])] = dapat.get((b["so_id"], b["product_id"]), 0.0) + b["qty"]
    makloon = await makloon_by_product_entity(sorted({p for p, _ in per})) if bahan else {}
    # Kelompok pertama tiap barang sekaligus: yang kekurangannya sudah menghabiskan rollnya, ditambah sedikit.
    awal: List[Dict[str, Any]] = []
    for k, daftar in antre.items():
        total = sum(sisa[r["id"]] for r in per[k]) - makloon.get(k, 0.0)
        for i, j in enumerate(daftar):
            if total <= EPS or i >= 20:
                break
            awal.append(j)
            total -= j["butuh"] - dapat.get((j["so_id"], j["product_id"]), 0.0)
    await baca.muat(awal)
    bagian: List[Dict[str, Any]] = []
    tanya: List[Tuple[str, str, str]] = []
    kurang = False
    for k, daftar in antre.items():
        kumpulan, kelompok = per[k], 20
        for i, j in enumerate(daftar):
            total = sum(sisa[r["id"]] for r in kumpulan) - makloon.get(k, 0.0)
            if total <= EPS:   # habis, atau selebihnya bahan makloon
                kurang = kurang or any(x["butuh"] - dapat.get((x["so_id"], x["product_id"]), 0.0) > EPS for x in daftar[i:])
                break
            if j["so_id"] not in baca.pesanan:
                await baca.muat(daftar[i:i + kelompok])
                kelompok *= 2
            if not baca.pesanan[j["so_id"]]:
                continue   # terhapus selagi dihitung
            s = (j["so_id"], j["product_id"])
            mau = round(min(j["butuh"], baca.butuh.get(s, j["butuh"])) - dapat.get(s, 0.0) - max(baca.belum_tercatat.get(s, 0.0), 0.0), 4)
            if mau <= EPS:
                continue
            boleh = await baca.layak(j, [r for r in kumpulan if sisa[r["id"]] > EPS], whs)
            mau = min(mau, round(sum(sisa[r["id"]] for r in boleh) - makloon.get(k, 0.0), 4))
            if j["lot_wait"] and mau + EPS < j["butuh"]:
                kurang = True   # tokonya menunggu satu lot yang cukup untuk semuanya
                continue
            pol = await baca.kebijakan(j, j["lot_wait"]) if mau > EPS else {}
            for r in _urutan({**j, "qty": mau}, baca.konteks[j["so_id"]], boleh, sisa, {}, whs, pol, 0.0) if mau > EPS else []:
                n = round(min(sisa[r["id"]], mau), 2)
                if n <= EPS:
                    continue
                sisa[r["id"]], mau = round(sisa[r["id"]] - n, 4), round(mau - n, 4)
                dapat[s] = round(dapat.get(s, 0.0) + n, 4)
                bagian.append(_bagian(j, r, STOK, "", n, j["antre"]))
                if mau <= EPS:
                    break
            kurang = kurang or j["butuh"] - dapat.get(s, 0.0) > EPS
            if mau > EPS and j["lot_hold"] and baca.konteks[j["so_id"]].wajib_satu and not j["lot_wait"]:
                lot = {kelompok_lot(r, pol) for r in boleh if sisa[r["id"]] > EPS}
                if lot != {x.get("lot") for x in j["lot_hold"].get("lots") or []}:
                    tanya.append((j["so_id"], j["product_id"], j["entity_id"]))
    return bagian, tanya, kurang


async def _di_periksa(kunci: Iterable[Tuple[Dok, str, str]], tanda: Dict[str, Dok]) -> Dict[Tuple[Dok, str, str], List[Dict[str, Any]]]:
    from services import pasokan_bebas as pb
    kunci, out = set(kunci), {}
    async for r in db.inventory_rolls.find(
            {"product_id": {"$in": sorted({p for _, p, _ in kunci})}, "status": {"$in": ["quarantine", "blocked"]},
             "qc_task_id": {"$nin": [None, ""]}, "length_remaining": {"$gt": EPS}, "bs_po.keputusan": {"$ne": "klaim"},
             "$or": pb.saring_asal({k: d for k, d in tanda.items() if d in {x[0] for x in kunci}})["$or"]}, {"_id": 0}):
        k = (pb.asal_roll(r, tanda), r["product_id"], r.get("owner_entity_id") or "")
        if k in kunci:
            out.setdefault(k, []).append(r)
    return out


def _urutan(j: Dict[str, Any], ctx: Any, layak: List[Dict[str, Any]], sisa: Dict[str, float], rebutan: Dict[str, int],
            whs: Dict[str, Any], pol: Dict[str, Any], datang: float) -> List[Dict[str, Any]]:
    """Roll bebas yang layak bagi janji `j`, menurut urutan disimpan untuknya. Lot dan kotanya dipilih perencana yang sama dengan
    pencadangannya (`roll_service._build_allocation_plan`)."""
    from services import roll_service as rs

    def rencana(rolls: List[Dict[str, Any]], qty: float) -> Dict[str, Any]:
        return rs._build_allocation_plan(rolls, qty, ctx.kota_pelanggan, whs, pol)
    semua = [{**r, "length_remaining": sisa[r["id"]] if r["id"] in sisa else float(r["length_remaining"])} for r in layak]
    semua = [r for r in semua if r["length_remaining"] > EPS]
    bebas = [r for r in semua if r["id"] in sisa]
    if not bebas:
        return []
    p = rencana(semua, j["butuh"] if j["lot_wait"] else j["qty"])
    if j["lot_wait"] and p["usable_available"] + datang + EPS < j["butuh"]:
        return []   # tokonya menunggu satu lot yang cukup, dan kedatangan ini tidak akan bisa memenuhinya
    pilih = {r["id"] for r in p["ordered_rolls"]}
    utama = [r for r in p["ordered_rolls"] if r["id"] in sisa]
    lain = [r for r in bebas if r["id"] not in pilih]
    if j["lot_wait"] or (ctx.wajib_satu and j["lot_hold"]):
        lain = []
    elif lain and not ctx.wajib_satu:
        lain = rencana(lain, j["qty"])["ordered_rolls"]
    else:
        lain.sort(key=lambda r: (rs._fifo_key(r), r["id"]))
    return sorted(utama, key=lambda r: rebutan.get(r["id"], 0)) + sorted(lain, key=lambda r: rebutan.get(r["id"], 0))


async def _masih_datang(janji: List[Dict[str, Any]]) -> Dict[Tuple[Dok, str, str], float]:
    """Yang belum tiba dari kedatangan yang ditunggu toko "satu lot" (`lot_wait`)."""
    from services.stock_figures import incoming_rows
    tunggu, out = [j for j in janji if j["lot_wait"]], {}
    for r in await incoming_rows({j["product_id"] for j in tunggu}, sources={j["dok"][0] for j in tunggu}) if tunggu else []:
        k = ((r["source"], r["doc_id"]), r["product_id"], r["owner_entity_id"])
        out[k] = out.get(k, 0.0) + r["qty"]
    return out


# ── roll yang ditunjuk atau baru saja diambil ───────────────────────────────────────────────────────────────────────
def galat(nomor: List[str], roll_no: str, bebas: float, unit: str = "", saran: str = "Pilih roll lain.") -> HTTPException:
    sisa = f" Yang masih bebas {bebas:g}{f' {unit}' if unit else ''}." if bebas > EPS else ""
    return HTTPException(status_code=409, detail={
        "code": "ROLL_DIJANJIKAN", "message": f"Roll {roll_no} sudah dijanjikan ke {_dan(nomor)}.{sisa} {saran}"})


async def tandai(rolls: Iterable[Dict[str, Any]]) -> None:
    """Isi `dijanjikan_ke` (nomor pesanan) pada roll yang sebagian atau seluruhnya sudah dijanjikan; untuk daftar pilihan roll."""
    rolls = [r for r in rolls if r and _bebas(r) > EPS]
    for pid, pt in dict.fromkeys((r.get("product_id") or "", r.get("owner_entity_id") or "") for r in rolls):
        hak = await hitung([pid], pt)
        for r in rolls:
            if hak.lain(r["id"]) > EPS and (r.get("product_id") or "", r.get("owner_entity_id") or "") == (pid, pt):
                r["dijanjikan_ke"] = hak.nomor(r["id"])


def galat_jumlah(hak: Hak, roll_ids: List[str], bebas: float, minta: float, unit: str = "") -> HTTPException:
    """Diminta per jumlah, dan yang bebas kurang karena selebihnya untuk pesanan yang menunggu."""
    nomor = list(dict.fromkeys(n for x in roll_ids for n in hak.nomor(x)))
    sat = f" {unit}" if unit else ""
    return HTTPException(status_code=409, detail={
        "code": "ROLL_DIJANJIKAN", "pesanan": nomor, "bebas": round(max(bebas, 0.0), 2),
        "message": f"Yang bebas {max(bebas, 0.0):g}{sat}, diminta {minta:g}{sat}. Selebihnya sudah tiba untuk {_dan(nomor)}. "
                   "Kurangi jumlahnya, atau bicarakan dulu dengan sales pesanan itu."})


def _dan(nomor: List[str], paling: int = 4) -> str:
    tampil = nomor[:paling] + ([f"{len(nomor) - paling} pesanan lain"] if len(nomor) > paling else [])
    return " dan ".join([", ".join(tampil[:-1]), tampil[-1]] if len(tampil) > 1 else tampil)


async def tolak(ambil: Dict[str, float], order_id: str = "", **pesan: str) -> Dict[str, float]:
    """409 `ROLL_DIJANJIKAN` bila `ambil` ({roll: panjang; ≤ 0 = seluruh panjang bebasnya}) memakan bagian yang sudah dijanjikan ke
    pesanan selain `order_id`. → {roll yang diperebutkan (`Hak.awas`): panjang yang harus tersisa untuk pesanan lain};
    tidak kosong = periksa lagi sesudah diambil (`masih_boleh`)."""
    ids = [x for x in ambil if x]
    rolls = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0})} if ids else {}
    ada: Dict[str, float] = {}
    for pid, pt in dict.fromkeys((r.get("product_id") or "", r.get("owner_entity_id") or "") for r in rolls.values()):
        hak = await hitung([pid], pt)
        for r in rolls.values():
            if (r.get("product_id") or "", r.get("owner_entity_id") or "") != (pid, pt):
                continue
            sisih = hak.lain(r["id"], order_id)
            boleh = round(_bebas(r) - sisih, 4)
            if r["id"] in hak.awas:
                ada[r["id"]] = sisih
            if sisih > EPS and (ambil[r["id"]] <= 0 or ambil[r["id"]] > boleh + EPS):
                raise galat(hak.nomor(r["id"], order_id), r.get("roll_no") or r["id"], max(boleh, 0.0), r.get("unit") or "", **pesan)
    return ada


# ── keadaan barangnya yang berubah ──────────────────────────────────────────────────────────────────────────────────
#: Roll yang janjinya dihitung ulang sekaligus di akhir `fakta_sekali` ({(PT, barang)}).
_fakta: ContextVar[Optional[set]] = ContextVar("fakta_roll", default=None)


async def sesudah_fakta(rolls: Iterable[Any]) -> None:
    """Roll-roll ini (dokumen atau id) baru berubah karena keadaan barangnya: ditahan, rusak, hilang saat dihitung, salah catat,
    dikembalikan ke pemasok, atau bebas lagi. Fakta barang tidak ditolak walau rollnya sudah dijanjikan; janjinya langsung pindah
    ke barang yang masih ada dan salesnya dikabari sekali. Tidak pernah menggagalkan aksinya."""
    rolls = list(rolls)
    ids = [r for r in rolls if isinstance(r, str) and r]
    rolls = [r for r in rolls if isinstance(r, dict)]
    if ids:
        rolls += [r async for r in db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0, "product_id": 1, "owner_entity_id": 1})]
    kena = {(r.get("owner_entity_id") or "", r["product_id"]) for r in rolls if r.get("product_id")}
    kumpul = _fakta.get()
    if kumpul is not None:
        kumpul |= kena
        return
    await _hitung_ulang(kena)


async def _hitung_ulang(kena: set) -> None:
    from services import alokasi_pesanan as ap
    try:
        for pt in sorted({p for p, _ in kena}):
            await ap.barang_berubah(pt, sorted(x for p, x in kena if p == pt))
    except Exception as exc:  # noqa: BLE001 — aksinya sudah tersimpan; job "Barang Pending Siap" mengulang
        logger.warning("[hak_roll] janji sesudah barangnya berubah belum dihitung ulang: %s", exc)


@asynccontextmanager
async def fakta_sekali():
    """Banyak roll berubah dalam satu aksi: janjinya dihitung ulang sekali di akhir, jadi salesnya mendapat satu kabar."""
    if _fakta.get() is not None:
        yield
        return
    kumpul: set = set()
    tanda = _fakta.set(kumpul)
    try:
        yield
    finally:
        _fakta.reset(tanda)
        if kumpul:
            await _hitung_ulang(kumpul)


async def terdampak(ambil: Dict[str, float]) -> List[Dict[str, Any]]:
    """Untuk layar, sebelum aksinya: pesanan yang kehilangan barang bila roll-roll ini ({roll: panjang; ≤ 0 = seluruh panjang
    bebasnya}) ditahan atau dikeluarkan → [{so_id, number, customer_name, product_id, qty, unit}], urut nomor. Roll yang bisa
    diganti roll lain dari kedatangan yang sama tidak dihitung."""
    from services import roll_service as rs
    rolls = {r["id"]: r async for r in db.inventory_rolls.find(
        {"id": {"$in": [x for x in ambil if x]}, "status": "available"}, {"_id": 0})}
    out: List[Dict[str, Any]] = []
    for pid, pt in dict.fromkeys((r["product_id"], r.get("owner_entity_id") or "") for r in rolls.values()):
        kini = [r for r in await rs.roll_mentah([pid], pt) if _bebas(r) > EPS]
        dulu = await hitung([pid], pt, kini)
        if not dulu.bagian:
            continue
        nanti = await hitung([pid], pt, [r for r in ({**r, "length_reserved": round(float(r.get("length_reserved") or 0) + (
            ambil[r["id"]] if ambil[r["id"]] > 0 else _bebas(r)), 4)} if r["id"] in ambil else r for r in kini) if _bebas(r) > EPS])
        for so, nomor in {b["so_id"]: b["number"] for b in dulu.bagian}.items():
            hilang = round(sum(dulu.milik(so).values()) - sum(nanti.milik(so).values()), 2)
            if hilang > EPS:
                pesanan = await db.sales_orders.find_one({"id": so}, {"_id": 0, "customer_name": 1}) or {}
                out.append({"so_id": so, "number": nomor, "customer_name": pesanan.get("customer_name") or "", "product_id": pid,
                            "qty": hilang, "unit": next((r.get("unit") or "" for r in rolls.values() if r["product_id"] == pid), "")})
    return sorted(out, key=lambda x: x["number"])


async def masih_boleh(product_id: str, entity_id: str, ambil: Dict[str, float], order_id: str = "") -> bool:
    """Sesudah roll-roll ini diambil: apakah semua pemilik janji lain masih mendapat sebanyak seandainya ini tidak diambil?
    False = memakan bagian mereka (orang lain mengambil sisanya pada saat yang sama), jadi harus dilepas lagi."""
    from services import roll_service as rs
    kini = [r for r in await rs.roll_mentah([product_id], entity_id) if _bebas(r) > EPS]
    sesudah = await hitung([product_id], entity_id, kini) if kini else Hak(belum=True)   # tidak ada yang tersisa
    if not sesudah.belum:
        return True
    rolls = {r["id"]: r for r in kini}
    async for r in db.inventory_rolls.find({"id": {"$in": list(ambil)}}, {"_id": 0}):
        if r.get("status") == "available":    # dipesan per panjang: rollnya masih bebas sebagian
            rolls[r["id"]] = {**r, "length_reserved": round(float(r.get("length_reserved") or 0) - ambil[r["id"]], 4)}
        else:
            rolls[r["id"]] = {**r, "status": "available", "reserved_ref": None, "length_reserved": 0.0,
                              "length_remaining": max(float(r.get("length_remaining") or 0), ambil[r["id"]])}   # habis dipakai = 0
    sebelum = await hitung([product_id], entity_id, list(rolls.values()), ambil, order_id)
    return all(sum(sesudah.milik(so).values()) + 2 * EPS >= sum(sebelum.milik(so).values())
               for so in {b["so_id"] for b in sebelum.bagian} - {order_id})
