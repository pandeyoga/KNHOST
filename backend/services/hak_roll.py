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


def _bebas(r: Dict[str, Any]) -> float:
    from services.roll_service import free_length
    return free_length(r)


class Hak:
    """Pembagian roll bebas kepada pemilik janji. `bagian` = [{roll_id, so_id, number, product_id, entity_id, warehouse_id,
    dok, qty, at}]; `asal` = {roll: kedatangannya} untuk roll yang kedatangannya sedang dijanjikan ke seseorang; `belum` = roll bebasnya
    belum cukup untuk semua janji."""

    def __init__(self, bagian: Optional[List[Dict[str, Any]]] = None, asal: Optional[Dict[str, Dok]] = None, belum: bool = False):
        self.bagian, self.asal, self.belum = bagian or [], asal or {}, belum
        self._per: Dict[str, List[Dict[str, Any]]] = {}
        for b in self.bagian:
            self._per.setdefault(b["roll_id"], []).append(b)

    def lain(self, roll_id: str, order_id: str = "") -> float:
        """Panjang roll itu yang menjadi hak pesanan selain `order_id`."""
        return round(sum(b["qty"] for b in self._per.get(roll_id, []) if b["so_id"] != order_id), 4)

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
        """[(pesanan, barang, PT)] yang barang janjinya sudah bisa diberikan, urut waktu mengikat."""
        return list(dict.fromkeys((b["so_id"], b["product_id"], b["entity_id"])
                                  for b in sorted(self.bagian, key=lambda b: (b["at"], b["so_id"]))))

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
            out.append({**r, "asal_dijanjikan": True} if r["id"] in self.asal else r)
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


async def _janji(product_ids: Optional[List[str]], entity_id: str) -> List[Dict[str, Any]]:
    """Janji pesanan aktif menurut kedatangannya: [{order, so_id, number, product_id, entity_id, dok, qty, at, lot_hold, lot_wait,
    butuh}]. `qty` = yang tersimpan (belum dikurangi yang sudah dipegang), `dipegang` = yang sudah dipegang saat ditulis."""
    from services.backorder_service import ACTIVE
    out: List[Dict[str, Any]] = []
    async for so in db.sales_orders.find(
            {"has_backorder": True, "status": {"$in": ACTIVE}, "backorders.kedatangan.doc_id": {"$gt": ""},
             **({"entity_id": entity_id} if entity_id else {}),
             "backorders": {"$elemMatch": {**({"product_id": {"$in": product_ids}} if product_ids else {}),
                                           "kedatangan.0": {"$exists": True}}}}, _ORDER):
        for bo in so.get("backorders") or []:
            butuh = float(bo.get("backorder_qty") or 0)
            if (product_ids and bo.get("product_id") not in product_ids) or bo.get("status") == "fulfilled" or butuh <= EPS:
                continue
            for k in bo.get("kedatangan") or []:
                out.append({"order": so, "so_id": so["id"], "number": so.get("number") or "", "product_id": bo["product_id"],
                            "entity_id": so.get("entity_id") or "", "dok": (k["source"], k["doc_id"]), "qty": float(k["qty"]),
                            "dipegang": float(k.get("dipegang") or 0), "at": k.get("at") or "", "butuh": butuh,
                            "label": k.get("number") or "", "lot_hold": bool(bo.get("lot_hold")), "lot_wait": bool(bo.get("lot_wait"))})
    out.sort(key=lambda j: (j["at"], j["so_id"]))
    return out


def tersisa(qty: float, dipegang_dulu: float, dipegang_kini: float) -> float:
    """Janji yang belum sampai ke tangan pesanannya: yang bertambah dipegang sejak janji ditulis sudah dipenuhi."""
    return round(max(qty - max(dipegang_kini - dipegang_dulu, 0.0), 0.0), 4)


async def hitung(product_ids: Optional[Iterable[str]], entity_id: str = "", rolls: Optional[List[Dict[str, Any]]] = None,
                 seolah_lepas: Optional[Dict[str, float]] = None, order_id: str = "") -> Hak:
    """Pembagian roll bebas sekarang (`product_ids` None = semua barang). `rolls` = roll bebas barang × PT itu yang sudah dibaca
    pemanggil (`roll_service.roll_mentah`, belum disaring untuk siapa pun); None = dibaca di sini. `seolah_lepas` = {roll:
    panjang} di `rolls` yang sebenarnya sedang dipegang `order_id`. Tanpa janji yang barangnya sudah ada: satu kueri saja."""
    from services import alokasi_pesanan as ap, pasokan_bebas as pb, roll_service as rs
    from services.bs_penjualan import baris_bs
    ids = [p for p in dict.fromkeys(product_ids or []) if p]
    if rolls == [] or not (ids or product_ids is None):
        return Hak()
    janji = await _janji(ids or None, entity_id)
    if not janji:
        return Hak()
    tanda = await pb.penanda_roll({j["dok"] for j in janji})
    if rolls is None:
        rolls = await rs.roll_mentah(sorted({j["product_id"] for j in janji}), entity_id, pb.saring_asal(tanda))
    asal: Dict[str, Dok] = {}
    per: Dict[Tuple[Dok, str, str], List[Dict[str, Any]]] = {}
    for r in rolls:
        d = pb.asal_roll(r, tanda)
        if d and _bebas(r) > EPS:
            asal[r["id"]] = d
            per.setdefault((d, r["product_id"], r.get("owner_entity_id") or ""), []).append(r)
    janji = [j for j in janji if (j["dok"], j["product_id"], j["entity_id"]) in per]
    if not janji:
        return Hak(asal=asal)
    pids, sos = {j["product_id"] for j in janji}, {j["so_id"] for j in janji}
    di_tangan = await pb.roll_dipegang(pids, sos)
    pegang = await pb.dipegang({j["dok"] for j in janji}, pids, sos, di_tangan)
    for x, n in (seolah_lepas or {}).items():
        r = next((r for r in rolls if r["id"] == x and x in asal), None)
        if r and (order_id, r["product_id"], asal[x]) in pegang:
            pegang[(order_id, r["product_id"], asal[x])] -= n
    for j in janji:
        j["qty"] = min(tersisa(j["qty"], j["dipegang"], pegang.get((j["so_id"], j["product_id"], j["dok"]), 0.0)), j["butuh"])
    janji = [j for j in janji if j["qty"] > EPS]
    if not janji:
        return Hak(asal=asal)
    # Semua bacaan sekali di depan: banyak pesanan yang menunggu tidak boleh memperlambat Etalase dan checkout.
    menurut: Dict[Tuple[Dok, str, str], List[Dict[str, Any]]] = {}
    for j in janji:
        menurut.setdefault((j["dok"], j["product_id"], j["entity_id"]), []).append(j)
    # Roll yang masih diperiksa mutu ikut menentukan LOT mana yang dipilih, supaya pilihannya tidak berganti-ganti selama
    # roll satu kedatangan lulus satu per satu; ia sendiri belum bisa dibagikan.
    whs, konteks, diperiksa, datang = await asyncio.gather(
        rs._gudang_alokasi(), ap.dari_banyak(j["order"] for j in janji), _di_periksa(menurut, tanda), _masih_datang(janji))
    tangan: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for r in di_tangan:
        for so in {(x or {}).get("id") for x in (r.get("reserved_ref"), *(b.get("ref") for b in r.get("length_reservations") or []))}:
            tangan.setdefault((so, r["product_id"]), []).append(r)
    bagian: List[Dict[str, Any]] = []
    belum = False
    for kunci, grup in menurut.items():
        kumpulan, mulai = per[kunci], len(bagian)
        layak = {i: await ap.layak(konteks[j["so_id"]], j["product_id"], kumpulan + diperiksa.get(kunci, []), whs, baris_bs(
            j["order"], next((x for x in j["order"].get("items") or [] if x.get("product_id") == j["product_id"]), {})))
            for i, j in enumerate(grup)}
        rebutan: Dict[str, int] = {}
        for daftar in layak.values():
            for r in daftar:
                rebutan[r["id"]] = rebutan.get(r["id"], 0) + 1
        sisa = {r["id"]: _bebas(r) for r in kumpulan}
        for i, j in enumerate(grup):
            mau = j["qty"]
            ctx = konteks[j["so_id"]]
            pol = await rs._lengkapi_lokasi(await ap._kebijakan(ctx, j["product_id"], False, False, acuan=ap.lot_dipegang(
                ctx, j["product_id"], tangan.get((j["so_id"], j["product_id"]), []))), "", ctx.entity_id)
            for r in _urutan(j, ctx, layak[i], sisa, rebutan, whs, pol, datang.get(kunci, 0.0)):
                n = round(min(sisa[r["id"]], mau), 2)
                if n <= EPS:
                    continue
                sisa[r["id"]], mau = round(sisa[r["id"]] - n, 4), round(mau - n, 4)
                bagian.append({"roll_id": r["id"], "so_id": j["so_id"], "number": j["number"], "product_id": j["product_id"],
                               "entity_id": j["entity_id"], "warehouse_id": r.get("warehouse_id") or "", "dok": j["dok"],
                               "lot": r.get("lot"), "label": j["label"], "qty": n, "at": j["at"]})
                if mau <= EPS:
                    break
            belum = belum or mau > EPS
        for b in bagian[mulai:]:
            b["habis"] = sisa[b["roll_id"]] <= EPS
    return Hak(bagian, asal, belum)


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
    return sorted(utama, key=lambda r: rebutan[r["id"]]) + sorted(lain, key=lambda r: rebutan[r["id"]])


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
    pesanan selain `order_id`. → {roll yang kedatangannya sedang dijanjikan: panjang yang harus tersisa untuk pemilik janjinya};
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
            if r["id"] in hak.asal:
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
    sesudah = await hitung([product_id], entity_id, kini)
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
