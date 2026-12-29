"""PP-27 — bagian mana dari pesanan yang masih bisa diubah, dinilai per barang dan per kiriman.

Dulu satu roll yang diambil gudang mengunci seluruh pesanan, juga kiriman lusa yang belum disentuh. Aturannya sekarang satu, di berkas ini
(keputusan pemilik 6: boleh diajukan selama BARANGNYA belum disiapkan):

* Yang sudah diambil atau dikirim tetap (`Siap.diambil`). Jumlah satu barang, dan jumlahnya di satu kiriman, tidak bisa di bawah itu.
* Selebihnya bebas: dikurangi, ditambah, dihapus, atau diganti, juga selagi tugasnya sedang berjalan. Roll dilepas dari yang belum disentuh
  dulu, baru dari sisa tugas yang sedang berjalan (`giliran_lepas`).
* Tugas potong contoh dan tugas lama tanpa alokasi dihitung sudah disiapkan seluruhnya (`Tugas.beku`).
* Dua halangan yang hilang sendiri, jadi permintaannya ditunda dan tidak ditutup (`batas`): kendala ambil yang menunggu keputusan, dan roll yang
  sedang di jalan antar gudang (tetap dihitung dipegang, tidak pernah dilepas sampai diterima).
* Alokasi tugas yang sudah berjalan tetap ber-id sama; hanya rollnya yang dilepas yang keluar darinya (`alokasi_jalan`).
* Pesanan yang dipecah: pembagian ke kirimannya ikut disimpan bersama perubahannya (`susun_rencana`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from db import db
from services import rencana_kirim as rk
from services import rencana_tugas as rt

EPS = 0.01
#: status pesanan yang tugas ambilnya sudah ada; bagian yang belum diambil masih bisa diubah
DI_GUDANG = ("confirmed", "partially_picked", "picked", "partially_shipped")


@dataclass
class Tugas:
    id: str
    alokasi: str
    kiriman: str
    barang: str
    jumlah: float
    diambil: float      # sudah diambil atau dikirim; tugas beku = seluruhnya
    keluar: float
    beku: bool
    kendala: float = 0.0   # bagian `diambil` yang belum benar-benar diambil, hanya menunggu kendalanya diputus


@dataclass
class Siap:
    tugas: List[Tugas] = field(default_factory=list)
    tetap: Set[str] = field(default_factory=set)      # roll yang sudah diambil: tidak pernah dilepas
    dikunci: Set[str] = field(default_factory=set)    # roll tugas yang kendala ambilnya menunggu keputusan
    jalan: Dict[str, Tuple[str, float]] = field(default_factory=dict)      # {roll di jalan antar gudang: (barang, panjang)}

    @property
    def ada(self) -> bool:
        """Gudang sudah mengambil atau mengirim sesuatu."""
        return any(t.diambil > EPS for t in self.tugas)

    @property
    def berjalan(self) -> bool:
        """Gudang sudah mulai mengerjakan pesanan ini, walau belum ada yang diambil: alamat, tanggal, dan harganya memakai jalannya sendiri."""
        return bool(self.tugas)

    @property
    def mulai(self) -> Set[str]:
        return {t.alokasi for t in self.tugas if t.alokasi}

    def diambil(self, barang: str, kiriman: Optional[str] = None, *, nyata: bool = False) -> float:
        """`nyata` = tanpa bagian yang hanya menunggu kendala ambilnya diputus."""
        return round(sum(t.diambil - (t.kendala if nyata else 0.0) for t in self.tugas if t.barang == barang and kiriman in (None, t.kiriman)), 2)

    def di_jalan(self, barang: str) -> float:
        """Belum dipindai dan sedang di jalan; yang sudah dipindai lalu dibawa sudah terhitung di `diambil`."""
        return round(sum(n for x, (p, n) in self.jalan.items() if p == barang and x not in self.tetap | self.dikunci), 2)

    def tidak_dilepas(self, roll_id: str) -> bool:
        return roll_id in self.tetap or roll_id in self.dikunci or roll_id in self.jalan

    def keluar(self, barang: str = "") -> float:
        return round(sum(t.keluar for t in self.tugas if barang in ("", t.barang)), 2)


def kunci_roll(r: Dict[str, Any]) -> str:
    """Id satu bagian roll yang dipegang: reservasi potongnya, atau rollnya sendiri bila utuh. Untuk entri alokasi dan baris `_held`."""
    return str((r.get("reservation_id") if r.get("pending_cut") else r.get("roll_id") or r.get("id")) or "")


def pesan_kendala(apa: str) -> str:
    return (f"{apa} sedang ada kendala ambil di gudang yang menunggu keputusan Admin Gudang, jadi belum bisa dikurangi, dihapus, atau diganti. "
            "Lanjutkan sesudah kendalanya diputus.")


def batas(siap: Siap, barang: str, nama: str, satuan: str, faktor: float, jadi: float, kiriman: Optional[str] = None, ke: int = 0) -> Optional[Dict[str, Any]]:
    """Mengapa barang ini (di satu kiriman, bila `kiriman` disebut) tidak bisa menjadi `jadi` satuan dasar; 0 = dihapus atau diganti. None = bisa.
    → `{code, message}`, ditambah `sementara` bila halangannya hilang sendiri."""
    sebut = lambda n: f"{round(n / faktor, 2):g} {satuan}".strip()  # noqa: E731
    di = f" di kiriman {ke}" if kiriman is not None else ""
    nyata = siap.diambil(barang, kiriman, nyata=True)
    if jadi + EPS < nyata:
        akhir = " Kurangi dari kiriman lain." if di else " Yang sudah disiapkan dikembalikan lewat retur sesudah diterima toko."
        return {"code": "sudah_disiapkan", "message": f"{nama}: {sebut(nyata)}{di} sudah disiapkan gudang, jadi " + (
            "jumlahnya tidak bisa di bawah itu." if jadi > EPS or di else "tidak bisa dihapus atau diganti. Kurangi jumlahnya sampai angka itu.") + akhir}
    if jadi + EPS < siap.diambil(barang, kiriman):
        return {"code": "kendala_ambil", "sementara": True, "message": pesan_kendala(f"{nama}{di}")}
    if kiriman is None and siap.di_jalan(barang) and jadi + EPS < siap.diambil(barang) + siap.di_jalan(barang):
        return {"code": "roll_di_jalan", "sementara": True, "message": (
            f"{nama}: {sebut(siap.di_jalan(barang))} masih di jalan antar gudang, jadi belum bisa dilepas. Tunggu sampai diterima, lalu ubah pesanannya.")}
    return None


async def baca(order: Dict[str, Any]) -> Siap:
    s = Siap()
    async for r in db.inventory_rolls.find({"reserved_ref.id": order["id"], "status": "in_transit_transfer"}, {"_id": 0, "id": 1, "product_id": 1, "length_remaining": 1}):
        s.jalan[r["id"]] = (r.get("product_id") or "", float(r.get("length_remaining") or 0))
    if order.get("status") not in DI_GUDANG:
        return s
    alok = {a.get("id"): a for a in order.get("allocations") or [] if a.get("id")}
    async for t in db.wms_tasks.find({"order_id": order["id"], "flow_type": "outbound", "status": {"$ne": "cancelled"},
                                      "$or": [{"status": {"$nin": list(rt.BELUM_MULAI)}}, {"picked_qty": {"$gt": 0}}]}, {"_id": 0}):
        a = alok.get(t.get("allocation_id"))
        kendala = a is not None and t.get("status") == "escalated" and t.get("task_subtype") != "sample_cut"
        beku = a is None or kendala or t.get("task_subtype") == "sample_cut"
        keluar = round(float(t.get("shipped_qty") or 0), 2)
        jumlah = round(max(float((a or t).get("quantity") or 0), float(t.get("picked_qty") or 0), keluar), 2)
        s.tugas.append(Tugas(
            id=t["id"], alokasi=(a or {}).get("id") or "", kiriman=rk.id_kiriman(order, {"rencana_id": t.get("rencana_id") or (a or {}).get("rencana_id")}),
            barang=t.get("line_product_id") or t.get("product_id") or "", jumlah=jumlah, keluar=keluar, beku=beku,
            diambil=jumlah if beku else round(max(float(t.get("picked_qty") or 0), keluar), 2),
            kendala=round(jumlah - max(float(t.get("picked_qty") or 0), keluar), 2) if kendala else 0.0))
        s.tetap |= {str(e["roll_id"]) for e in t.get("scan_log") or [] if e.get("roll_id")}
        if beku and a:
            (s.dikunci if kendala else s.tetap).update(kunci_roll(e) for e in a.get("rolls") or [])
    await _tanpa_tugas(order, s)
    if s.tugas:
        s.tetap |= {r["id"] async for r in db.inventory_rolls.find(
            {"reserved_ref.id": order["id"], "status": {"$in": ["picked", "packed"]}}, {"_id": 0, "id": 1})}
    return s


async def _tanpa_tugas(order: Dict[str, Any], s: Siap) -> None:
    """Surat jalan lebih banyak dari yang tercatat di tugasnya (data lama, tugas yang tidak tersimpan): barangnya tetap sudah keluar."""
    kirim: Dict[Tuple[str, str, str], float] = {}
    async for x in db.shipments.find({"order_id": order["id"], "status": {"$nin": ["cancelled", "void"]}},
                                     {"_id": 0, "product_id": 1, "qty": 1, "allocation_id": 1, "rencana_id": 1}):
        k = (x.get("product_id") or "", x.get("allocation_id") or "", x.get("rencana_id") or "")
        kirim[k] = kirim.get(k, 0.0) + float(x.get("qty") or 0)
    for barang in dict.fromkeys(k[0] for k in kirim):
        kurang = round(sum(q for k, q in kirim.items() if k[0] == barang) - s.keluar(barang), 2)
        if kurang <= EPS:
            continue
        tercatat = {t.alokasi for t in s.tugas if t.barang == barang}
        _b, alokasi, rencana = next((k for k in kirim if k[0] == barang and k[1] not in tercatat), (barang, "", ""))
        s.tugas.append(Tugas(id="", alokasi=alokasi, kiriman=rk.id_kiriman(order, {"rencana_id": rencana}), barang=barang, jumlah=kurang,
                             diambil=kurang, keluar=kurang, beku=True))


# ── stok: roll mana yang dilepas ──────────────────────────────────────────
def giliran_lepas(order: Dict[str, Any], siap: Siap, barang: str, dipegang: List[Dict[str, Any]], dulu: Iterable[str] = ()) \
        -> List[Tuple[List[Dict[str, Any]], float]]:
    """[(baris roll, paling banyak dilepas darinya)] menurut giliran: kiriman yang dikurangi (`dulu`) sebelum yang lain, dan yang belum
    disentuh gudang sebelum sisa tugas yang sedang berjalan. Roll yang di jalan antar gudang tidak ikut."""
    bebas = {kunci_roll(r): r for r in dipegang if not siap.tidak_dilepas(kunci_roll(r))}
    jalan = {t.alokasi: t for t in siap.tugas if t.barang == barang}
    dulu, kelompok = set(dulu), {}
    for a in order.get("allocations") or []:
        if a.get("product_id") != barang:
            continue
        t = jalan.get(a.get("id"))
        isi = [bebas.pop(k) for k in map(kunci_roll, a.get("rolls") or []) if k in bebas]
        if isi and not (t and t.beku):
            lama = kelompok.setdefault((a.get("rencana_id") not in dulu if dulu else False, bool(t)), [[], 0.0])
            lama[0] += isi
            lama[1] += float("inf") if not t else t.jumlah - t.diambil
    if bebas:   # tidak tercatat di alokasi mana pun: belum disentuh siapa pun
        kelompok.setdefault((bool(dulu), False), [[], 0.0])[0].extend(bebas.values())
        kelompok[(bool(dulu), False)][1] = float("inf")
    return [(isi, batas) for _, (isi, batas) in sorted(kelompok.items(), key=lambda x: x[0]) if batas > EPS]


def alokasi_jalan(order: Dict[str, Any], siap: Siap, barang: str, dipegang: List[Dict[str, Any]],
                  semula: Optional[Dict[str, float]] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """→ (alokasi tugas yang sudah berjalan sesudah sebagian rollnya dilepas, baris roll yang belum masuk alokasi mana pun). `semula` =
    {roll: panjang} yang dipegang sebelum diubah: entri yang memang sudah tidak dipegang waktu itu (sudah berangkat, data lama) dibiarkan."""
    bebas = {kunci_roll(r): r for r in dipegang if kunci_roll(r) not in siap.tetap}
    utuh = {r["id"]: k for k, r in bebas.items()}
    out = []
    for a in order.get("allocations") or []:
        if a.get("product_id") != barang or a.get("id") not in siap.mulai:
            continue
        isi, hilang = [], 0.0
        for e in a.get("rolls") or []:
            if str(e.get("roll_id")) in siap.tetap or kunci_roll(e) in siap.tetap:
                isi.append(e)
                continue
            k = kunci_roll(e) if kunci_roll(e) in bebas else utuh.get(e.get("roll_id"), "")
            r = bebas.pop(k, None)
            if r is None and semula is not None and e.get("roll_id") not in semula:
                isi.append(e)
                continue
            jadi = float((r or {}).get("length_remaining") or 0)
            hilang += float(e.get("length") or 0) - jadi
            if r:
                isi.append({**e, "length": round(jadi, 2), **({"pending_cut": True, "reservation_id": r["reservation_id"]} if r.get("pending_cut") else {})})
        jumlah = round(float(a.get("quantity") or 0) - hilang, 2)
        if jumlah > EPS:
            out.append(a if abs(hilang) <= EPS else {**rt._alokasi(a, a.get("rencana_id") or "", [
                {"e": e, "n": rt._sen(e.get("length"))} for e in isi] or [{"e": None, "n": 0}], baru=False), "quantity": jumlah})
    return out, list(bebas.values())


async def sesuaikan_tugas(order_id: str, actor_name: str) -> int:
    """Tugas yang sedang berjalan mengikuti alokasinya sesudah pesanannya dikurangi: jumlahnya turun (tidak pernah di bawah yang sudah
    diambil), dan yang belum mengambil apa pun dibatalkan bila barangnya tidak jadi. Aman diulang."""
    from core_utils import now_iso
    from services import outbound_task_state as ots
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
    alok = {a.get("id"): a for a in order.get("allocations") or []}
    n = 0
    async for t in db.wms_tasks.find({"order_id": order_id, "flow_type": "outbound", "status": {"$in": list(ots.ACTIVE_PICK)},
                                      "task_subtype": {"$ne": "sample_cut"}, "allocation_id": {"$nin": ["", None]}}, {"_id": 0}):
        diambil, keluar, kini = (round(float(t.get(k) or 0), 2) for k in ("picked_qty", "shipped_qty", "quantity"))
        if t["status"] == "created" and diambil <= EPS:
            continue   # belum disentuh: `_regen_tasks`
        jadi = round(max(float((alok.get(t["allocation_id"]) or {}).get("quantity") or 0), diambil, keluar), 2)
        if jadi >= kini - EPS:
            continue
        ke = "cancelled" if jadi <= EPS else ots.derived_status(jadi, diambil, keluar)
        ke = t["status"] if ke == "packing" and t["status"] == "staging" else ke
        hasil = await ots.transition(
            t["id"], "ubah_pesanan", ke, actor_name=actor_name, prev_status=t["status"], extra_filter={"picked_qty": t.get("picked_qty"), "quantity": t["quantity"]},
            set_fields={**({"cancel_reason": "Barang tidak lagi dipesan (pesanan diubah)", "cancelled_by": actor_name, "cancelled_at": now_iso()}
                           if ke == "cancelled" else {"quantity": jadi}), "updated_at": now_iso()},
            note=f"pesanan diubah: {kini:g} menjadi {jadi:g}")
        n += bool(hasil)
    return n


# ── kiriman ───────────────────────────────────────────────────────────────
def _geser(kini: Dict[str, float], beda: float, dasar: Dict[str, float], mulai: Set[str]) -> None:
    """Pilihan bawaan bila toko tidak menyebut kirimannya: tambahan ke kiriman pertama yang belum disentuh, pengurangan dari yang terakhir."""
    if beda > 0:
        rid = next((r for r in kini if kini[r] > EPS and r not in mulai), None) or next((r for r in kini if r not in mulai), None) or list(kini)[-1]
        kini[rid] = round(kini[rid] + beda, 4)
        return
    for rid in sorted(reversed(list(kini)), key=lambda r: r in mulai):
        ambil = min(-beda, max(kini[rid] - dasar.get(rid, 0.0), 0.0))
        kini[rid], beda = round(kini[rid] - ambil, 4), round(beda + ambil, 4)
        if beda >= -EPS:
            return


async def susun_rencana(order: Dict[str, Any], items: List[Dict[str, Any]], berubah: Iterable[str], pilihan: Dict[str, Dict[str, float]],
                        ganti: Dict[str, str], siap: Siap, lepas: Optional[Dict[str, List[str]]] = None) -> Optional[Dict[str, Any]]:
    """Pembagian ke kiriman sesudah perubahan → `{rencana, turun: {barang: [kiriman]}, batal: [kiriman]}`, atau None bila pesanannya satu
    kiriman. `pilihan` = {barang: {kiriman: jumlah}} yang disebut toko; `ganti` = {barang baru: barang lama} (kirimannya ikut barang lama).
    `lepas` = {barang: roll yang dilepas}: jumlahnya turun di kiriman tempat roll itu."""
    if not rk.dipecah(order):
        if pilihan:
            raise rk.galat("SATU_KIRIMAN", "Pesanan ini hanya satu kiriman. Muat ulang lalu isi jumlahnya sekali saja.")
        return None
    mulai = await rt.rencana_mulai(order)
    lama = rk.baca(order, mulai)
    isi = {r["id"]: {b["line_id"]: float(b["qty"]) for b in r["baris"]} for r in lama}
    berubah, baru, turun = set(berubah), {rid: {} for rid in isi}, {}
    for lid, it in rk.kunci_baris(items):
        pid, mau = it.get("product_id") or "", round(float(it.get("quantity") or 0), 4)
        asal = ganti.get(pid) or lid
        kini = {rid: isi[rid].get(asal, 0.0) for rid in isi}
        f = rk.faktor_dasar(it)
        dasar = {rid: siap.diambil(pid, rid) / f for rid in isi}
        semula = dict(kini)
        if pid in pilihan:
            if asing := set(pilihan[pid]) - set(isi):
                raise rk.galat("KIRIMAN_BERUBAH", f"Kiriman pesanan ini baru saja berubah ({len(asing)} tidak ada lagi). Muat ulang lalu isi lagi.", 409)
            kini.update({rid: round(float(q), 4) for rid, q in pilihan[pid].items()})
            if abs(sum(kini.values()) - mau) > EPS:
                raise rk.galat("JUMLAH_KIRIMAN", f"{rk.nama_baris(it) or pid}: jumlah semua kiriman {sum(kini.values()):g} {it.get('unit') or ''}, "
                               f"sedangkan jumlah pesanannya {mau:g}. Samakan dulu.")
        elif pid in berubah:
            for a in order.get("allocations") or [] if (lepas or {}).get(pid) else []:
                rid = a.get("rencana_id")
                if a.get("product_id") == pid and rid in kini:
                    kini[rid] = round(max(kini[rid] - sum(float(e.get("length") or 0) for e in a.get("rolls") or [] if e.get("roll_id") in lepas[pid]) / f, dasar[rid]), 4)
            _geser(kini, round(mau - sum(kini.values()), 4), dasar, mulai)
        for n, rid in enumerate(isi, 1):
            if h := batas(siap, pid, rk.nama_baris(it) or pid, it.get("unit") or "", f, kini[rid] * f, rid, n):
                raise rk.galat(h["code"], h["message"], 409, **({"sementara": True} if h.get("sementara") else {}))
            if kini[rid] > EPS:
                baru[rid][lid] = kini[rid]
        if pid in berubah:
            turun[pid] = [rid for rid in isi if kini[rid] < semula[rid] - EPS]
    out, batal = [], []
    for r in lama:
        r = {k: v for k, v in r.items() if k != "turunan"}
        r["baris"] = [{"line_id": lid, "qty": q} for lid, q in baru[r["id"]].items()]
        if not r["baris"] and isi[r["id"]]:
            r["status"] = rk.BATAL
            batal.append(r["id"])
        out.append(r)
    return {"rencana": out, "turun": turun, "batal": batal}


def tulisan_rencana(order: Dict[str, Any], hasil: Optional[Dict[str, Any]], oleh: str, nomor: str) -> Dict[str, Any]:
    """Isian pesanan untuk pembagian baru; {} bila tidak dipecah. Kiriman yang jadi kosong batal, dan kepala pesanan mengikuti yang tersisa."""
    if not hasil:
        return {}
    from core_utils import now_iso
    lama = {r["id"]: r for r in rk.hidup(order)}
    out = []
    for r in hasil["rencana"]:
        a = lama.get(r["id"]) or {}
        if [(b["line_id"], b["qty"]) for b in a.get("baris") or []] != [(b["line_id"], b["qty"]) for b in r["baris"]]:
            r = {**r, "versi": int(r.get("versi") or 0) + 1, "riwayat": [*(r.get("riwayat") or []), {
                "pada": now_iso(), "oleh": oleh, "aksi": "dibatalkan" if r["id"] in hasil["batal"] else "jumlah", "isi": f"Pesanan diubah ({nomor})" if nomor else "Pesanan diubah"}][-50:]}
        out.append(r)
    mati = [r for r in order.get("rencana_kirim") or [] if isinstance(r, dict) and r.get("status") == rk.BATAL and r.get("id") not in {x["id"] for x in out}]
    kepala = rk.kepala([r for r in out if r["status"] != rk.BATAL]) if hasil["batal"] else {}
    return {"rencana_kirim": [*mati, *out], "rencana_versi": int(order.get("rencana_versi") or 0) + 1, **kepala}


async def kabari_gudang(tugas: Iterable[Dict[str, Any]], **isi: Any) -> None:
    """Kabar ke petugas gudang tempat tugas-tugas itu, satu per orang. Tidak pernah menggagalkan pekerjaan yang memanggilnya."""
    import logging
    from services import notification_service as ns
    for wid in sorted({t.get("warehouse_id") or "" for t in tugas}):
        try:
            await ns.create_addressed(roles=("warehouse", "warehouse_admin"), permission=("wms", "scan"), kerja_gudang=True, warehouse_id=wid,
                                      link="wms-outbound", **isi)
        except Exception as exc:  # noqa: BLE001
            logging.getLogger(__name__).warning("[PP-27] kabar gudang %s gagal: %s", isi.get("ref"), exc)


# ── selama permintaan perubahan menunggu ───────────────────────────────────────────
def tahan_ambil(turun: Iterable[str], per_kiriman: Dict[str, List[str]], semua: bool) -> List[Dict[str, str]]:
    """Yang tidak diambil gudang selama permintaannya menunggu: barang yang diminta dikurangi, dihapus, atau diganti (hanya di kiriman yang
    dikurangi bila pesanannya dipecah), atau semuanya (`semua`: alamat atau tanggalnya ikut diminta)."""
    if semua:
        return [{"product_id": "", "rencana_id": ""}]
    return [{"product_id": p, "rencana_id": r} for p in turun for r in (per_kiriman.get(p) or [""])]


def tertahan(tugas: Dict[str, Any], permintaan: Iterable[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Permintaan yang menahan tugas ini, atau None. Tugas yang barangnya sudah lengkap diambil tidak tertahan: tinggal dikirim."""
    if tugas.get("flow_type") != "outbound" or tugas.get("status") not in ("created", "scheduled", "picking", "partially_shipped"):
        return None
    if float(tugas.get("picked_qty") or 0) + EPS >= float(tugas.get("quantity") or 0):
        return None
    for amd in permintaan:
        for x in amd.get("tahan_ambil") or []:
            if x["product_id"] in ("", tugas.get("product_id")) and x["rencana_id"] in ("", tugas.get("rencana_id") or ""):
                return amd
    return None
