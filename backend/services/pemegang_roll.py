"""PP-06 — SIAPA MEMEGANG satu roll: satu jawaban dan satu kalimat untuk semua layar.

Sebabnya: pesanan, tahanan, perbaikan, retur, penyisihan, dan penghapusan masing-masing menandai rollnya sendiri, dan tidak semuanya melihat
tanda yang lain. Roll yang masih di bengkel terjual, roll retur yang belum diputus diturunkan ke BS, roll sisihan satu toko diambil produksi.

    catatan(roll)            semua pemegang yang tertulis di rollnya, dari yang paling menentukan. Hanya membaca dokumennya.
    kalimat(rolls)           {id roll: "Roll RL-1 sedang diperbaiki (RPR-00012). Terima hasilnya di dokumen itu dulu."}
    tolak(rolls, ...)        409 `ROLL_DIPEGANG` dengan kalimat itu, sebelum apa pun ditulis
    sisihkan / lepas_sisihan penyisihan untuk pelanggan atau pesanan

Yang menegakkannya di tulisan: `roll_state.transition` (roll sisihan tidak diambil pihak lain, `sisihan=`; roll tertahan tidak diambil), dan
`roll_state.BEBAS` = saringan semua pencari roll yang bukan alokasi pesanan. Kalimat di sini hanya menyebut sebabnya lebih dulu.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import now_iso
from db import db
from services import roll_state as _rs

EPS = 0.005
# jenis → (koleksi, kolom nomor, kalimat "Roll X …", jalan keluarnya)
_JENIS: Dict[str, Tuple[str, str, str, str]] = {
    "perbaikan": ("repair_orders", "number", "sedang diperbaiki", "Terima hasilnya di dokumen perbaikan itu dulu."),
    "mitra": ("makloon_orders", "mko_number", "sedang di mitra makloon", "Terima atau kembalikan bahannya di order makloon itu dulu."),
    "retur_beli": ("purchase_returns", "number", "sedang dipegang retur ke pemasok", "Selesaikan atau batalkan retur itu dulu."),
    "retur": ("sales_returns", "number", "masih menunggu keputusan retur pelanggan", "Putuskan nasibnya di retur itu dulu."),
    "qc_datang": ("", "", "masih menunggu keputusan QC barang datang", "Putuskan di SPK Inspeksi dulu."),
    "hapus_bs": ("bs_penghapusan", "number", "sedang diajukan untuk dihapus", "Putuskan pengajuannya di Barang BS dulu."),
    "klaim_bs": ("", "", "sedang diklaim ke pemasok", "Selesaikan klaimnya dulu."),
    "pesanan": ("sales_orders", "number", "sudah dipesan", "Lepas dari pesanan itu dulu."),
    "pindah": ("warehouse_transfers", "code", "sedang dipindah ke gudang lain", "Selesaikan atau batalkan pindah gudang itu dulu."),
    "keluar_manual": ("manual_issues", "number", "sudah dipakai Barang Keluar Manual", "Selesaikan atau batalkan dokumen itu dulu."),
    "dokumen": ("", "", "sedang dipakai dokumen lain", "Lepas dari dokumen itu dulu."),
    "makloon": ("material_reservations", "source_number", "sebagian sudah dicadangkan untuk makloon", "Lepas cadangannya dulu, atau pilih roll lain."),
    "rak": ("", "", "sedang dalam perpindahan", "Tunggu perpindahannya selesai."),
    "tahanan": ("", "", "sedang ditahan", "Lepas tahanannya dulu, atau pilih roll lain."),
    "ember": ("", "", "ditahan atau diproses dengan cara lama, menurut jumlah", "Lepas dari kartu rollnya dulu."),
    "turun_bs": ("", "", "sedang diturunkan ke BS", "Tunggu sampai selesai, lalu muat ulang."),
    "sisihan": ("", "", "sudah disisihkan", "Lepas penyisihannya dulu, atau pilih roll lain."),
}
_RUJUKAN = {"sales_order": "pesanan", "transfer": "pindah", "wh_transfer": "pindah", "manual_issue": "keluar_manual", "makloon": "makloon"}
#: Pemegang yang membuat rollnya bukan milik siapa pun untuk diputuskan selain dokumennya sendiri (juga selagi ditahan atau di karantina).
MENENTUKAN = ("perbaikan", "mitra", "retur_beli", "retur", "hapus_bs", "klaim_bs")


def _id(ref: Any) -> str:
    return str(ref.get("id") or "") if isinstance(ref, dict) else ""


def catatan(roll: Dict[str, Any]) -> List[Dict[str, str]]:
    """`[{jenis, id, nomor}]` — semua yang memegang roll ini menurut dokumennya sendiri; [] = bebas. Urut dari yang paling menentukan."""
    from services import roll_hold_service as rh
    st, ember, out = roll.get("status") or "", roll.get("bucket_ref") or {}, []

    def ada(jenis: str, did: Any = "", nomor: Any = "") -> None:
        out.append({"jenis": jenis, "id": str(did or ""), "nomor": str(nomor or "")})
    if roll.get("repair_open"):
        ada("perbaikan", roll["repair_open"], ember.get("number") if ember.get("type") == "repair" else "")
    if st == "subcon":
        ada("mitra", ember.get("mko_id") or _id(ember), ember.get("mko_number") or ember.get("number"))
    if st == "quarantine" and _id(roll.get("supplier_return_ref")):
        ada("retur_beli", _id(roll["supplier_return_ref"]), roll["supplier_return_ref"].get("no"))
    if st in ("quarantine", "hold") and roll.get("return_id") and roll.get("origin_type") == "return" and roll.get("qc_status") != "released":
        ada("retur", roll["return_id"])
    if roll.get("bs_hapus_id"):
        ada("hapus_bs", roll["bs_hapus_id"])
    if (roll.get("bs_po") or {}).get("keputusan") == "klaim":
        ada("klaim_bs")
    if roll.get("qc_task_id") and st == "quarantine":
        ada("qc_datang", roll["qc_task_id"])
    ref = roll.get("reserved_ref") or {}
    if _id(ref) and st not in ("delivered", "consumed"):
        ada(_RUJUKAN.get(ref.get("type") or "", "dokumen"), _id(ref), ref.get("number") or ref.get("no"))
    for x in roll.get("length_reservations") or []:
        r = x.get("ref") or {}
        ada("makloon" if r.get("type") == "makloon" else _RUJUKAN.get(r.get("type") or "", "dokumen"), _id(r), r.get("number") or r.get("no"))
    if _id(roll.get("active_movement")):
        ada("rak", _id(roll["active_movement"]), roll["active_movement"].get("number"))
    if ember.get("type") == "turun_bs" and st == "hold":
        ada("turun_bs", _id(ember))
    if ember.get("type") in ("hold", "wip") and st in ("hold", "wip"):
        ada("ember", _id(ember))
    if rh.aktif(roll) or (st == "hold" and not out):   # `hold` tanpa pemilik (data lama) tetap terbaca ditahan
        ada("tahanan")
    if _id(roll.get("earmarked_for")):
        ada("sisihan", _id(roll["earmarked_for"]), roll["earmarked_for"].get("name"))
    return out


async def _nomor(rows: Iterable[Dict[str, str]]) -> Dict[Tuple[str, str], str]:
    out, cari = {}, {}
    for c in rows:
        if c["nomor"]:
            out[(c["jenis"], c["id"])] = c["nomor"]
        elif _JENIS[c["jenis"]][0] and c["id"]:
            cari.setdefault(c["jenis"], set()).add(c["id"])
    for jenis, ids in cari.items():
        coll, kolom = _JENIS[jenis][:2]
        async for d in db[coll].find({"id": {"$in": sorted(ids)}}, {"_id": 0, "id": 1, kolom: 1}):
            out[(jenis, d["id"])] = str(d.get(kolom) or "")
    return out


def _sebab_tahan(roll: Dict[str, Any]) -> str:
    from services import roll_hold_service as rh
    return "; ".join(f"{rh.PEMILIK[p]}: {str(v.get('reason') or '').strip()}".rstrip(": ") for p, v in rh.semua(roll))


async def kalimat(rolls: Iterable[Dict[str, Any]], *, abaikan: Iterable[str] = (), milik: Iterable[str] = ()) -> Dict[str, str]:
    """Kenapa roll-roll ini tidak bisa dipakai, kalimat yang sama di semua layar; roll yang bebas tidak ada di hasilnya. `abaikan` = jenis pemegang
    yang tidak menghalangi pekerjaan ini. `milik` = id dokumen atau pelanggan yang memang berhak (pesanan sendiri, toko yang disisihkan)."""
    lewat, punya, kena = set(abaikan), {x for x in milik if x}, {}
    for r in rolls:
        for c in catatan(r):
            if c["jenis"] not in lewat and c["id"] not in punya:
                kena[r["id"]] = (r, c)
                break
    nomor = await _nomor([c for _, c in kena.values()])
    return {rid: f"{_inti(r, c, nomor)}. {_JENIS[c['jenis']][3]}" for rid, (r, c) in kena.items()}


def _inti(r: Dict[str, Any], c: Dict[str, str], nomor: Dict[Tuple[str, str], str]) -> str:
    """"Roll RL-1 sudah dipesan untuk KSC/SO-00012" — tanpa titik dan tanpa sarannya."""
    sebut = _sebab_tahan(r) if c["jenis"] == "tahanan" else nomor.get((c["jenis"], c["id"])) or c["nomor"]
    untuk = c["jenis"] in ("pesanan", "sisihan")
    return f"Roll {r.get('roll_no') or r['id']} {_JENIS[c['jenis']][2]}" + (f" untuk {sebut}" if untuk else f" ({sebut})") * bool(sebut)


async def sebab_ditahan(rolls: Iterable[Dict[str, Any]]) -> Dict[str, str]:
    """{id roll: "QC 4 poin: Bolong, sedang diajukan untuk dihapus (KSC/HBS-0001), disisihkan untuk Toko Sinar"} untuk daftar roll yang ditahan: semua
    yang menahannya, bukan yang pertama saja."""
    rolls = list(rolls)
    pegang = {r["id"]: [c for c in catatan(r) if c["jenis"] not in ("pesanan", "ember", "qc_datang")] for r in rolls}
    nomor = await _nomor([c for cs in pegang.values() for c in cs])
    return {r["id"]: ", ".join(_sebab_tahan(r) or "ditahan" if c["jenis"] == "tahanan" else _inti(r, c, nomor).removeprefix(f"Roll {r.get('roll_no') or r['id']} ")
                               for c in pegang[r["id"]]) for r in rolls}


async def inti(roll: Dict[str, Any], **k: Any) -> str:
    """Sebabnya saja, tanpa nomor roll dan tanpa saran ("sudah dipesan untuk KSC/SO-00012"), untuk daftar yang menyebut banyak roll sekaligus."""
    kata = (await kalimat([roll], **k)).get(roll["id"], "")
    return kata.split(". ")[0].removeprefix(f"Roll {roll.get('roll_no') or roll['id']} ") if kata else ""


def kalimat_langsung(roll: Dict[str, Any], *, abaikan: Iterable[str] = (), milik: Iterable[str] = ()) -> str:
    """`kalimat` tanpa membaca basis data: nomor dokumen hanya disebut bila sudah tertulis di rollnya. Untuk penyaring yang tidak bisa menunggu."""
    lewat, punya = set(abaikan), {x for x in milik if x}
    c = next((c for c in catatan(roll) if c["jenis"] not in lewat and c["id"] not in punya), None)
    return f"{_inti(roll, c, {})}. {_JENIS[c['jenis']][3]}" if c else ""


async def alasan(rolls: Iterable[Dict[str, Any]], **k: Any) -> str:
    """Satu kalimat untuk beberapa roll: "" bila semuanya bebas. Untuk layanan yang menolak dengan galatnya sendiri."""
    k_ = await kalimat(rolls, **k)
    isi = list(k_.values())
    return "" if not isi else isi[0] + (f" {len(isi) - 1} roll lain juga sedang dipegang." if len(isi) > 1 else "")


async def tolak(rolls: Iterable[Dict[str, Any]], **k: Any) -> None:
    if sebab := await alasan(rolls, **k):
        raise HTTPException(status_code=409, detail={"code": "ROLL_DIPEGANG", "message": sebab})


async def berhak(ref: Optional[Dict[str, Any]], pelanggan: str = "") -> List[str]:
    """Id yang membuat penyisihan roll ini miliknya: dokumennya sendiri, dan pelanggan pesanannya."""
    ref = ref or {}
    if ref.get("type") == "sales_order" and ref.get("id") and not pelanggan:
        pelanggan = (await db.sales_orders.find_one({"id": ref["id"]}, {"_id": 0, "customer_id": 1}) or {}).get("customer_id") or ""
    return [x for x in (str(ref.get("id") or ""), pelanggan) if x]


# ── penyisihan untuk pelanggan atau pesanan ─────────────────────────────────────────────────────────────────────────
async def sisihkan(roll: Dict[str, Any], untuk: Dict[str, Any]) -> None:
    """Sisihkan roll bebas. Yang sudah disisihkan untuk pihak lain, dipesan sebagian, atau sedang dipindah ditolak; dulu penyisihan kedua
    menimpa yang pertama tanpa kabar. G5-B — juga yang sudah dijanjikan ke pesanan lain."""
    from services import hak_roll
    await tolak([roll], milik=[untuk["id"]])
    await hak_roll.tolak({roll["id"]: 0.0}, untuk["id"] if untuk.get("type") == "order" else "")
    if not (await db.inventory_rolls.update_one(
            {"id": roll["id"], "status": "available", **_rs.boleh_diambil(untuk["id"]),
             **_rs.TIDAK_DIPESAN, "repair_open": {"$in": [None, ""]}},
            {"$set": {"earmarked_for": untuk, "updated_at": now_iso()}})).matched_count:
        raise HTTPException(status_code=409, detail="Roll ini baru saja dipakai atau ditahan orang lain. Muat ulang daftarnya.")
