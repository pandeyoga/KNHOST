"""PP-03 — satu truk, satu daftar roll, satu surat jalan: roll MANA naik truk MANA.

Daftarnya milik perjalanannya (`perjalanan_kirim.muatan[].roll = {<gudang>: [{roll_id, oleh, pada, cara}]}`) dan hanya ditulis di sini.
Jumlah di perjalanan (`baris`, "jatah") adalah rencana; yang tertulis di surat jalan selalu rollnya. Sistem tidak pernah memilihkan roll
untuk salah satu dari beberapa truk.

    isi(...)       roll satu truk untuk layar muat, cek muat, dan surat jalan, beserta dari mana datangnya:
                     dipilih         petugas memindai atau memilihnya satu per satu; dipakai apa adanya
                     semua           hanya truk ini yang membawa barangnya, jadi semua roll yang sudah diambil naik truk ini
                     belum_dipilih   barangnya dibagi ke beberapa truk dan petugas belum menyebut rollnya; daftarnya KOSONG
    ubah(...)      menambah atau mengeluarkan roll dari daftar, dipakai semua alat. Satu roll hanya di satu truk. Mulai memilih = mulai
                   dari kosong: roll yang tidak dipilih atau dipindai tidak naik.
    periksa(...)   roll yang disebut layar penekan tombol = roll di daftarnya, dan jumlahnya masuk akal terhadap jatah truknya, dihitung
                   bersama yang dimuat truk itu dari gudang lain

Semua tulisan di bawah kunci pesanan. Satu roll milik satu pesanan, jadi dua orang yang memuat bersamaan bergantian di kunci itu dan
roll yang sama tidak bisa tercatat di dua truk.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Set

from fastapi import HTTPException

from core_utils import now_iso, qty_num_id
from db import db
from services import rencana_kirim as rk
from services.pesanan_tuntas import kunci_pesanan

EPS = 0.01
DIPILIH, SEMUA, BELUM = "dipilih", "semua", "belum_dipilih"
SEBUT_BELUM = "Rollnya belum dipilih untuk truk ini. Pindai atau pilih roll yang naik ke truk ini dulu."


# ── membaca ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def perlu_truk(r: Dict[str, Any]) -> bool:
    """Kiriman yang diantar kita (armada atau ekspedisi) berangkat lewat perjalanan. Yang diambil sendiri atau dijemput kurir
    pelanggan tidak punya truk kita (A08)."""
    return r.get("cara") == "kirim" and (r.get("kurir") or {}).get("jenis") != "kurir_pelanggan"


async def truk(order: Dict[str, Any], rencana_id: str, warehouse_id: str = "") -> List[Dict[str, Any]]:
    """Muatan kiriman ini di tiap perjalanan yang masih disusun, urut nomor. `terbit` = surat jalannya dari gudang ini sudah terbit, jadi
    truk itu tidak dimuati lagi."""
    from services.perjalanan_service import sebut
    out = []
    async for p in db.perjalanan_kirim.find({"status": "disusun", "muatan": {"$elemMatch": {"order_id": order["id"], "rencana_id": rencana_id}}},
                                            {"_id": 0, "timeline": 0, "photos": 0}).sort("number", 1):
        m = next((x for x in p["muatan"] if x["order_id"] == order["id"] and x["rencana_id"] == rencana_id and not x.get("surat_lama")), None)      # surat lama sudah berlaku: bukan tempat memuat roll baru
        if not m:
            continue
        out.append({"perjalanan_id": p["id"], "number": p["number"], "armada": sebut(p), "plat": p.get("vehicle_plate") or "", "pengemudi": p.get("driver_name") or p.get("courier_name") or "", "tanggal": p.get("tanggal") or "", "baris": m.get("baris") or [],
                    "roll": m.get("roll") or {}, "kirim_ulang": m.get("kirim_ulang") or [], "terbit": False})
    if warehouse_id and out:
        sudah = {s["perjalanan_id"] for s in await terbit(order["id"], rencana_id, [t["perjalanan_id"] for t in out]) if s.get("daftar_truk") and s.get("warehouse_id") == warehouse_id}
        out = [{**t, "terbit": t["perjalanan_id"] in sudah} for t in out]
    return out


def jatah(r: Dict[str, Any], baris: Iterable[Dict[str, Any]]) -> Dict[str, float]:
    """{barang: jumlah satuan stok} yang direncanakan naik satu truk; {} = semua sisa kiriman itu."""
    per = {b["line_id"]: b for b in r["baris"]}
    out: Dict[str, float] = {}
    for b in baris:
        asal = per.get(b["line_id"])
        if asal:
            faktor = float(asal["qty_dasar"]) / float(asal["qty"]) if float(asal["qty"]) else 1.0
            out[asal["product_id"]] = round(out.get(asal["product_id"], 0.0) + float(b["qty"]) * faktor, 2)
    return out


def melebihi(total: float, batas: float, panjang: Iterable[float]) -> bool:
    """Panjang roll tidak pernah persis sama dengan jatah truk, jadi lebih kurang dari satu roll masih wajar. Lebih satu roll penuh = roll
    truk lain ikut naik."""
    return total - batas > EPS and total - batas > max([0.0, *panjang]) - EPS


def pas(total: float, batas: float, panjang: Iterable[float]) -> bool:
    """Semua roll ini memang dibutuhkan jatahnya: tanpa yang terpendek pun jatahnya tidak terpenuhi. Tidak pas = ada roll yang harus
    ditinggal, dan orang yang memilihnya."""
    return total - batas <= EPS or total - min([*panjang], default=0.0) < batas - EPS


async def terbit(order_id: str, rencana_id: str, perjalanan_ids: Iterable[str]) -> List[Dict[str, Any]]:
    """Surat jalan yang masih berlaku untuk truk-truk ini."""
    return await db.shipments.find({"perjalanan_id": {"$in": [p for p in perjalanan_ids if p]}, "order_id": order_id, "rencana_id": {"$in": [rencana_id, "", None]},
                                    "status": {"$nin": ["cancelled", "void"]}}, {"_id": 0, "id": 1, "shipment_no": 1, "perjalanan_id": 1, "product_id": 1, "qty": 1, "unit": 1,
                                                                                  "warehouse_id": 1, "daftar_truk": 1, "rolls.roll_id": 1}).to_list(None)


async def termuat(order_id: str, rencana_id: str, perjalanan_ids: Iterable[str]) -> Dict[str, Dict[str, float]]:
    """`{perjalanan: {barang: jumlah}}` menurut surat jalan truk-truk ini yang masih berlaku. Truk tanpa surat jalan tidak disebut."""
    out: Dict[str, Dict[str, float]] = {}
    for s in await terbit(order_id, rencana_id, perjalanan_ids):
        per = out.setdefault(s["perjalanan_id"], {})
        per[s["product_id"]] = round(per.get(s["product_id"], 0.0) + float(s.get("qty") or 0), 2)
    return out


async def _dari_lain(semua: List[Dict[str, Any]], warehouse_id: str, sj: Iterable[Dict[str, Any]]) -> Dict[tuple, float]:
    """`{(perjalanan, barang): jumlah}` yang sudah dimuat truk-truk ini di luar daftar gudang ini: surat jalannya, dan daftar roll gudang
    lain yang surat jalannya belum terbit. Jatah truk berlaku untuk seluruh isinya, bukan per gudang."""
    out: Dict[tuple, float] = {}
    sudah = set()
    for s in sj:
        out[(s["perjalanan_id"], s["product_id"])] = out.get((s["perjalanan_id"], s["product_id"]), 0.0) + float(s.get("qty") or 0)
        sudah |= {x.get("roll_id") for x in s.get("rolls") or []}
    di = {x["roll_id"]: t["perjalanan_id"] for t in semua for w, isi_ in t["roll"].items() if w != warehouse_id for x in isi_ if x["roll_id"] not in sudah}
    if di:
        async for x in db.inventory_rolls.find({"id": {"$in": list(di)}}, {"_id": 0, "id": 1, "product_id": 1, "length_remaining": 1}):
            out[(di[x["id"]], x["product_id"])] = out.get((di[x["id"]], x["product_id"]), 0.0) + float(x.get("length_remaining") or 0)
    return out


def bagi(siap: List[Dict[str, Any]], r: Dict[str, Any], semua: List[Dict[str, Any]], warehouse_id: str, keluar: Optional[Dict[tuple, float]] = None) -> Dict[str, Dict[str, Any]]:
    """`{perjalanan: {rolls, sumber, belum: [barang]}}` dari roll yang sudah diambil. Tanpa basis data, supaya mudah diuji. Satu barang pun
    belum dipilih → daftarnya kosong: roll barang lain tidak ikut diam-diam. `keluar` = `_dari_lain`."""
    keluar = keluar or {}
    pegang = {x["roll_id"]: t["perjalanan_id"] for t in semua for isi_ in t["roll"].values() for x in isi_}
    per = {x["id"]: x for x in siap}
    porsi = {t["perjalanan_id"]: jatah(r, t["baris"]) for t in semua}
    terbuka = [t for t in semua if warehouse_id not in t["roll"]]

    def membawa(t: Dict[str, Any], pid: str) -> bool:
        return not t["baris"] or pid in porsi[t["perjalanan_id"]]
    out: Dict[str, Dict[str, Any]] = {}
    for t in semua:
        pj = t["perjalanan_id"]
        if warehouse_id in t["roll"]:
            out[pj] = {"rolls": [per[x["roll_id"]] for x in t["roll"][warehouse_id] if x["roll_id"] in per], "sumber": DIPILIH, "belum": []}
            continue
        rolls: List[Dict[str, Any]] = []
        belum: List[str] = []
        for pid in dict.fromkeys(x["product_id"] for x in siap):
            if not membawa(t, pid):
                continue
            bebas = [x for x in siap if x["product_id"] == pid and x["id"] not in pegang]
            panjang = [float(x.get("length_remaining") or 0) for x in bebas]
            batas = porsi[pj].get(pid)
            muat = batas is None or pas(sum(panjang) + keluar.get((pj, pid), 0.0), batas, panjang)
            pasti = all(x.get("pasti", True) or x.get("cukup") for x in bebas)
            if [u for u in terbuka if membawa(u, pid)] == [t] and muat and pasti:
                rolls += bebas
            elif bebas:
                belum.append(pid)
        out[pj] = {"rolls": [] if belum else rolls, "sumber": BELUM if belum else SEMUA, "belum": belum}
    return out


async def isi(order: Dict[str, Any], r: Dict[str, Any], warehouse_id: str, perjalanan_id: str = "", *, siap: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Roll satu truk di satu gudang → `{rolls, sumber, calon, truk, jatah}`. `calon` = roll yang sudah diambil dan belum di daftar truk
    mana pun (termasuk isi truk ini). `perjalanan_id` kosong = kiriman tanpa truk: semua yang sudah diambil dan belum di daftar truk."""
    from services.loading_check_service import roll_siap
    siap = siap if siap is not None else await roll_siap(order["id"], warehouse_id, r["id"], so=order)
    semua = await truk(order, r["id"], warehouse_id)
    lain = {x["roll_id"]: t for t in semua if t["perjalanan_id"] != perjalanan_id for isi_ in t["roll"].values() for x in isi_}
    calon = [x for x in siap if x["id"] not in lain]
    ini = next((t for t in semua if t["perjalanan_id"] == perjalanan_id), None)
    if not ini:       # yang diambil tanpa pindai dan calonnya lebih banyak: orang yang menyebut rollnya
        jelas = [x for x in calon if x.get("pasti", True) or x.get("cukup")]
        return {**({"rolls": jelas, "sumber": SEMUA} if len(jelas) == len(calon) else {"rolls": [], "sumber": BELUM}), "calon": calon, "truk": semua, "jatah": {}, "ini": None}
    keluar = await _dari_lain(semua, warehouse_id, await terbit(order["id"], r["id"], [t["perjalanan_id"] for t in semua]))
    return {**bagi(siap, r, semua, warehouse_id, keluar)[perjalanan_id], "calon": calon, "truk": semua, "jatah": jatah(r, ini["baris"]), "ini": ini,
            "dari_lain": {pid: round(q, 2) for (pj, pid), q in keluar.items() if pj == perjalanan_id}}


def pilih_truk(r: Dict[str, Any], semua: List[Dict[str, Any]], perjalanan_id: str, *, wajib: bool = True) -> str:
    """Id truk yang dimaksud. Satu truk: itu. Beberapa truk dan tidak disebut: diminta memilih. Belum ada truk: disusun dulu. Truk yang
    surat jalannya dari gudang ini sudah terbit tidak lagi menjadi pilihan; ia hanya bisa disebut."""
    if perjalanan_id:
        if not any(t["perjalanan_id"] == perjalanan_id for t in semua):
            raise rk.galat("TRUK_BERUBAH", "Truk ini tidak lagi membawa kiriman itu, atau sudah berangkat. Muat ulang lalu pilih truknya lagi.", 409)
        return perjalanan_id
    sudah = [t for t in semua if t.get("terbit")]
    semua = [t for t in semua if not t.get("terbit")]
    if len(semua) == 1:
        return semua[0]["perjalanan_id"]
    if semua and wajib:
        raise rk.galat("PILIH_TRUK", f"Kiriman ini dibawa {len(semua)} truk: {', '.join(t['armada'] or t['number'] for t in semua)}. Pilih truk yang sedang dimuat.",
                       409, truk=ringkas_truk(semua))
    if not semua and wajib and perlu_truk(r):
        raise rk.galat("BELUM_ADA_TRUK", ("Truk yang tadi dimuat sudah punya surat jalan. Pilih truk berikutnya untuk sisanya." if sudah else
                                          "Kiriman ini belum masuk perjalanan. Pilih truknya saat menekan Kirim, atau susun perjalanannya di Pengiriman, bagian Rencana kirim."), 409)
    return ""


def ringkas_truk(semua: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{**{k: t[k] for k in ("perjalanan_id", "number", "armada", "plat", "pengemudi", "tanggal")}, "terbit": bool(t.get("terbit"))} for t in semua]


async def pemegang(roll_ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    """{id roll: truk yang daftarnya memuat roll itu} untuk truk yang belum berangkat. Dipakai kartu roll dan pemilik tunggal roll."""
    from services.perjalanan_service import sebut
    ids = set(roll_ids)
    out: Dict[str, Dict[str, Any]] = {}
    async for p in db.perjalanan_kirim.find({"status": "disusun", "muatan.roll": {"$exists": True}}, {"_id": 0, "timeline": 0, "photos": 0}):
        for m in p.get("muatan") or []:
            for isi_ in (m.get("roll") or {}).values():
                out.update({x["roll_id"]: {"perjalanan_id": p["id"], "number": p["number"], "armada": sebut(p), "order_id": m["order_id"]} for x in isi_ if x["roll_id"] in ids})
    return out


# ── memeriksa sebelum surat jalan ───────────────────────────────────────────────────────────────────────────────────
def _nomor(rolls: Iterable[Dict[str, Any]], n: int = 5) -> str:
    nos = [x.get("roll_no") or x["id"] for x in rolls]
    return ", ".join(nos[:n]) + (f", dan {len(nos) - n} lagi" if len(nos) > n else "")


async def periksa(isi_: Dict[str, Any], roll_ids: Iterable[str]) -> List[Dict[str, Any]]:
    """Roll yang dilihat penekan tombol → roll surat jalannya. 409 bila daftarnya sudah berubah, ada roll yang bukan isi truk ini, atau
    jumlahnya jauh melebihi jatah truknya."""
    minta = list(dict.fromkeys(str(x) for x in roll_ids))
    if not minta:
        raise rk.galat("ROLL_BELUM_DIPILIH", SEBUT_BELUM, 409)
    boleh = {x["id"]: x for x in (isi_["rolls"] if isi_["sumber"] == DIPILIH else isi_["calon"])}
    asing = [i for i in minta if i not in boleh]
    if asing:
        rows = {x["id"]: x async for x in db.inventory_rolls.find({"id": {"$in": asing}}, {"_id": 0, "id": 1, "roll_no": 1})}
        di = {x["roll_id"]: t for t in isi_["truk"] if t is not isi_["ini"] for z in t["roll"].values() for x in z}
        truk_ = next((di[i] for i in asing if i in di), None)
        raise rk.galat("DAFTAR_BERUBAH", f"Roll {_nomor([rows.get(i) or {'id': i} for i in asing])} " + (
            f"tercatat di truk {truk_['armada'] or truk_['number']}." if truk_ else "tidak lagi di daftar truk ini: belum diambil, sudah berangkat, atau dikeluarkan.")
            + " Periksa daftar rollnya lagi sebelum berangkat.", 409)
    if isi_["sumber"] == DIPILIH and len(minta) != len(boleh):
        baru = [x for i, x in boleh.items() if i not in set(minta)]
        raise rk.galat("DAFTAR_BERUBAH", f"Daftar roll truk ini baru ditambah: {_nomor(baru)}. Periksa lagi sebelum berangkat.", 409)
    pilih = [boleh[i] for i in minta]
    periksa_jatah(isi_, pilih)
    return pilih


def periksa_jatah(isi_: Dict[str, Any], rolls: List[Dict[str, Any]]) -> None:
    """Jatah satu truk dibandingkan seluruh isinya dari semua gudang, jadi kelebihannya ketahuan saat menyusun, bukan saat Berangkat."""
    for pid, batas in isi_["jatah"].items():
        panjang = [float(x.get("length_remaining") or 0) for x in rolls if x["product_id"] == pid]
        lain = (isi_.get("dari_lain") or {}).get(pid, 0.0)
        if panjang and melebihi(sum(panjang) + lain, batas, panjang):
            raise rk.galat("LEBIH_JATAH", f"Truk {isi_['ini']['armada'] or isi_['ini']['number']} dijatah {qty_num_id(batas)}, sedangkan {len(panjang)} roll di daftarnya "
                                          f"{qty_num_id(round(sum(panjang), 2))}" + (f" dan {qty_num_id(lain)} lagi sudah dimuat dari gudang lain" if lain > EPS else "")
                                          + ". Keluarkan roll yang tidak naik, atau ubah jumlahnya di perjalanan.", 409)
    if isi_["ini"] and isi_["jatah"]:
        lain = [x for x in rolls if x["product_id"] not in isi_["jatah"]]
        if lain:
            raise rk.galat("BUKAN_MUATAN", f"Roll {_nomor(lain)} bukan barang yang dibawa truk ini. Pindahkan ke truknya, atau ubah isi perjalanannya.", 409)


# ── menulis ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _kenali(kode: Iterable[str]) -> Dict[str, str]:
    """{kode pindai: id roll} dari id, nomor roll, atau EPC."""
    from services.epc import try_canonical
    kode = [str(k or "").strip() for k in kode]
    out: Dict[str, str] = {}
    async for x in db.inventory_rolls.find({"$or": [{"id": {"$in": kode}}, {"roll_no": {"$in": [*kode, *(k.upper() for k in kode)]}}]}, {"_id": 0, "id": 1, "roll_no": 1}):
        out.update({k: x["id"] for k in kode if k == x["id"] or k.upper() == str(x.get("roll_no") or "").upper()})
    sisa = {(try_canonical(k) or k): k for k in kode if k and k not in out}
    if sisa:
        async for t in db.rfid_tags.find({"epc": {"$in": list(sisa)}, "status": "active"}, {"_id": 0, "epc": 1, "roll_id": 1}):
            if t.get("roll_id"):
                out[sisa[t["epc"]]] = t["roll_id"]
    return out


async def ubah(order_id: str, warehouse_id: str, rencana_id: str, perjalanan_id: str, actor: Dict[str, Any], *, tambah: Iterable[str] = (), lepas: Iterable[str] = (),
               kosongkan: bool = False, semua: bool = False, cara: str = "pilih") -> Dict[str, Any]:
    """Ubah daftar roll satu truk. `kosongkan` = mulai dari nol (memindai satu per satu), `semua` = semua roll yang belum di truk lain.
    → `{ditambah, dilepas, ditolak: [{kode, sebab}]}`. Yang ditolak disebut satu per satu; sisanya tetap tersimpan."""
    async with kunci_pesanan(order_id, "memuat truk", tunggu=30.0):
        order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
        r = rk.satu(order, rencana_id) if order else None
        if not r:
            raise rk.galat("KIRIMAN_HILANG", "Kiriman ini sudah berubah. Muat ulang daftarnya.", 409)
        pj = pilih_truk(r, await truk(order, r["id"], warehouse_id), perjalanan_id)
        if not pj:
            raise rk.galat("TANPA_TRUK", "Barang ini tidak diantar truk kita, jadi rollnya dipilih langsung saat diserahkan.", 409)
        await _di_tempat_muat(pj, warehouse_id)
        kini = await isi(order, r, warehouse_id, pj)
        await pastikan_belum_terbit(order_id, r["id"], pj, warehouse_id)
        tambah = list(tambah)
        # Memilih dimulai dari kosong. Hanya melepas satu dari daftar bawaan yang tampil tercentang berarti sisanya memang yang dilihatnya.
        dulu: List[Dict[str, Any]] = [] if kosongkan or (kini["sumber"] != DIPILIH and (tambah or semua)) else kini["ini"]["roll"].get(warehouse_id) if kini["sumber"] == DIPILIH else [
            {"roll_id": x["id"], "oleh": actor.get("name", ""), "pada": now_iso(), "cara": "semua"} for x in kini["rolls"]]
        hidup = {x["id"]: x for x in kini["calon"]}
        dulu = [x for x in dulu if x["roll_id"] in hidup]
        punya: Set[str] = {x["roll_id"] for x in dulu}
        minta = [str(k) for k in tambah] + ([i for i in hidup if i not in punya and (not kini["jatah"] or hidup[i]["product_id"] in kini["jatah"])] if semua else [])
        kenal = await _kenali([*minta, *lepas])
        di = {x["roll_id"]: t for t in kini["truk"] if t["perjalanan_id"] != pj for z in t["roll"].values() for x in z}
        ditambah, ditolak = [], []
        for k in dict.fromkeys(minta):
            rid = kenal.get(k.strip())
            sebab = ("tidak dikenal." if not rid else "sudah di daftar truk ini." if rid in punya else
                     f"sudah di truk {di[rid]['armada'] or di[rid]['number']}. Keluarkan dari sana dulu." if rid in di else
                     "bukan milik kiriman ini, atau belum diambil dari rak. Ambil dulu, baru dimuat." if rid not in hidup else
                     "bukan barang yang dibawa truk ini." if kini["jatah"] and hidup[rid]["product_id"] not in kini["jatah"] else "")
            if sebab:
                ditolak.append({"kode": k, "sebab": f"{(hidup.get(rid) or {}).get('roll_no') or k} {sebab}", "ganda": bool(rid and rid in punya)})
                continue
            punya.add(rid)
            ditambah.append(rid)
            dulu.append({"roll_id": rid, "oleh": actor.get("name", ""), "pada": now_iso(), "cara": cara})
        buang = {kenal[k.strip()] for k in map(str, lepas) if k.strip() in kenal} & punya
        dulu = [x for x in dulu if x["roll_id"] not in buang]
        if ditambah:
            periksa_jatah(kini, [hidup[x["roll_id"]] for x in dulu])
        await _simpan(order_id, r["id"], pj, warehouse_id, dulu)
    return {"perjalanan_id": pj, "ditambah": [hidup[i].get("roll_no") or i for i in ditambah], "dilepas": [hidup[i].get("roll_no") or i for i in buang if i in hidup],
            "ditolak": ditolak}


async def _di_tempat_muat(perjalanan_id: str, warehouse_id: str) -> None:
    """Truk yang direncanakan tanpa gudang asal dimuat di gudang pertama yang mengisinya; sesudah itu hanya di sana. Gudang yang lewat Transit tidak
    memuat truk (ALUR-KIRIM)."""
    from services.perjalanan_service import periksa_tempat
    p = await db.perjalanan_kirim.find_one({"id": perjalanan_id, "status": "disusun"}, {"_id": 0, "warehouse_id": 1, "muatan.roll": 1})
    if not p:
        return      # `_simpan` yang menolaknya
    await periksa_tempat(warehouse_id, p)
    if not p.get("warehouse_id"):
        await db.perjalanan_kirim.update_one({"id": perjalanan_id, "status": "disusun", "warehouse_id": {"$in": ["", None]}}, {"$set": {"warehouse_id": warehouse_id, "gudang_otomatis": True}})


async def _tulis_muatan(order_id: str, rencana_id: str, perjalanan_id: str, ubah: Any) -> bool:
    """Ubah satu muatan perjalanan yang masih disusun. Muatan pesanan LAIN di truk yang sama bisa keluar bersamaan (kuncinya lain), jadi
    letaknya diperiksa di tulisannya dan dicari lagi bila bergeser. Nomor versi perjalanannya tetap: layar yang sedang mengubah sopirnya
    tidak ditolak karena ada roll yang dipindai."""
    for _ in range(5):
        p = await db.perjalanan_kirim.find_one({"id": perjalanan_id, "status": "disusun"}, {"_id": 0, "muatan.order_id": 1, "muatan.rencana_id": 1})
        i = next((i for i, m in enumerate((p or {}).get("muatan") or []) if m["order_id"] == order_id and m["rencana_id"] == rencana_id), None)
        if i is None:
            return False
        res = await db.perjalanan_kirim.update_one({"id": perjalanan_id, "status": "disusun", f"muatan.{i}.order_id": order_id, f"muatan.{i}.rencana_id": rencana_id}, ubah(i))
        if res.matched_count:
            return True
    return False


async def _simpan(order_id: str, rencana_id: str, perjalanan_id: str, warehouse_id: str, isi_: List[Dict[str, Any]]) -> None:
    if not await _tulis_muatan(order_id, rencana_id, perjalanan_id, lambda i: {"$set": {f"muatan.{i}.roll.{warehouse_id}": isi_, "updated_at": now_iso()}}):
        raise rk.galat("TRUK_BERUBAH", "Truk ini baru saja berangkat atau isinya diubah. Muat ulang lalu coba lagi.", 409)


async def tetapkan(order_id: str, rencana_id: str, perjalanan_id: str, warehouse_id: str, roll_ids: Iterable[str], oleh: str, cara: str, *, lunak: bool = False) -> None:
    """Daftar truk = roll ini: hasil bacaan alat, izin berangkat tanpa cek, atau roll yang baru diterbitkan surat jalannya. Dipanggil di
    bawah kunci pesanan, sesudah rollnya diperiksa. `lunak` = truk yang sudah tidak disusun tidak menggagalkan pemanggilnya."""
    if not perjalanan_id:
        return
    if not lunak:
        await _di_tempat_muat(perjalanan_id, warehouse_id)
    try:
        await _simpan(order_id, rencana_id, perjalanan_id, warehouse_id, [{"roll_id": i, "oleh": oleh, "pada": now_iso(), "cara": cara} for i in dict.fromkeys(roll_ids)])
    except HTTPException:
        if not lunak:
            raise


async def lepas_sj_batal(order_id: str, baris: Iterable[Dict[str, Any]]) -> None:
    """Surat jalan yang dibatalkan, sedangkan truknya masih membawa surat jalan lain pesanan yang sama (susulan): rollnya keluar dari daftar
    truk itu, jadi bebas dikirim lagi. Satu-satunya surat jalan di truknya → daftarnya tetap, untuk surat penggantinya."""
    per: Dict[tuple, List[str]] = {}
    for s in baris:
        if s.get("daftar_truk") and s.get("perjalanan_id"):
            per.setdefault((s["perjalanan_id"], s.get("rencana_id") or "", s["warehouse_id"]), []).extend(x["roll_id"] for x in s.get("rolls") or [])
    for (pj, rid, wid), ids in per.items():
        if any(s.get("warehouse_id") == wid for s in await terbit(order_id, rid, [pj])):
            await _buang(pj, order_id, rid, wid, ids)


async def roll_keluar(order_id: str, roll_id: str) -> None:
    """Roll ini bukan milik pesanannya lagi (pindaiannya dibatalkan, atau diganti karena rusak): keluar dari truk yang belum berangkat, dan surat
    jalannya yang mungkin sudah dicetak menjadi cetakan berikutnya. Aman diulang."""
    async for p in db.perjalanan_kirim.find({"status": "disusun", "muatan.order_id": order_id, "muatan.roll": {"$exists": True}}, {"_id": 0, "id": 1, "muatan": 1}):
        for m in p["muatan"]:
            for gudang, isi_ in (m.get("roll") or {}).items() if m["order_id"] == order_id else ():
                if any(x["roll_id"] == roll_id for x in isi_):
                    surat = m.get("surat")
                    await _tulis_muatan(order_id, m["rencana_id"], p["id"], lambda i: {"$set": {  # noqa: B023 — dipakai langsung di putaran ini
                        f"muatan.{i}.roll.{gudang}": [x for x in isi_ if x["roll_id"] != roll_id], f"muatan.{i}.dipilih": [x for x in m.get("dipilih") or [] if x != roll_id],  # noqa: B023
                        **({f"muatan.{i}.surat.cetakan": int(surat.get("cetakan") or 1) + 1} if surat else {}), "updated_at": now_iso()}})  # noqa: B023


async def ikut_dibawa(order_id: str, roll_ids: Iterable[str], tujuan: str) -> None:
    """Truk dari versi sebelumnya yang rollnya sudah dipilih di gudang penyimpanan, lalu dibawa ke Transit: begitu tiba, daftarnya pindah ke Transit dan
    truknya dimuat di sana. Yang belum tiba tetap tercatat dipilih untuk truk itu dan naik daftar saat tiba. Aman diulang."""
    tiba = list(roll_ids)
    async for p in db.perjalanan_kirim.find({"status": "disusun", "muatan.order_id": order_id, "muatan.roll": {"$exists": True}}, {"_id": 0, "id": 1, "muatan": 1}):
        for m in p["muatan"]:
            roll = m.get("roll") or {} if m["order_id"] == order_id else {}
            di_sana = {x["roll_id"] for x in roll.get(tujuan) or []}
            lama = {x["roll_id"]: x for g, isi_ in roll.items() if g != tujuan for x in isi_}
            ikut = [lama.get(i) or {"roll_id": i, "oleh": "", "pada": now_iso(), "cara": "pilih"} for i in tiba if i not in di_sana and (i in lama or i in (m.get("dipilih") or []))]
            if not ikut:
                continue
            surat = m.get("surat")
            await _tulis_muatan(order_id, m["rencana_id"], p["id"], lambda i: {"$set": {  # noqa: B023 — dipakai langsung di putaran ini
                f"muatan.{i}.roll": {tujuan: [*(roll.get(tujuan) or []), *ikut]}, f"muatan.{i}.dipilih": list(dict.fromkeys([*(m.get("dipilih") or []), *di_sana, *lama])),  # noqa: B023
                **({f"muatan.{i}.surat.cetakan": int(surat.get("cetakan") or 1) + 1} if surat else {}), "warehouse_id": tujuan, "updated_at": now_iso()}, "$addToSet": {"gudang_ids": tujuan}})  # noqa: B023


async def _buang(perjalanan_id: str, order_id: str, rencana_id: str, warehouse_id: str, roll_ids: List[str]) -> None:
    """Daftar satu muatan tanpa roll-roll ini. Daftarnya hanya ditulis di bawah kunci pesanannya, jadi cukup dibaca lalu ditulis."""
    p = await db.perjalanan_kirim.find_one({"id": perjalanan_id, "status": "disusun"}, {"_id": 0, "muatan": 1}) or {}
    m = next((m for m in p.get("muatan") or [] if m["order_id"] == order_id and m["rencana_id"] == rencana_id), None)
    lama = ((m or {}).get("roll") or {}).get(warehouse_id)
    if lama and any(x["roll_id"] in roll_ids for x in lama):
        sisa = [x for x in lama if x["roll_id"] not in roll_ids]
        await _tulis_muatan(order_id, rencana_id, perjalanan_id, lambda i: {"$set": {f"muatan.{i}.roll.{warehouse_id}": sisa, "updated_at": now_iso()}})


async def pastikan_belum_terbit(order_id: str, rencana_id: str, perjalanan_id: str, warehouse_id: str) -> None:
    """Satu truk, satu surat jalan. Surat jalan dari versi lama (sebelum ada daftar truk) boleh disusul sisanya. Roll yang siap sesudah
    surat jalannya terbit ikut truk itu lewat tombol Kirim, dengan surat jalan susulannya sendiri."""
    ada = [s for s in await terbit(order_id, rencana_id, [perjalanan_id]) if s.get("daftar_truk") and s.get("warehouse_id") == warehouse_id]
    if ada:
        raise rk.galat("SJ_SUDAH_TERBIT", f"Surat jalan {ada[0]['shipment_no']} untuk truk ini sudah terbit, jadi isinya tidak bisa diubah. Batalkan dulu surat jalannya, "
                                          "lalu muat ulang dan terbitkan sekaligus.", 409)
