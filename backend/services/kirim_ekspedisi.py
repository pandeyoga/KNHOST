"""C4 — kiriman yang dibawa ekspedisi, sesudah diserahkan ke kurir: nomor resi per surat jalan, tanda sampai, dan pengingatnya.

Berbeda dari armada sendiri: tidak ada sopir kita di tempat penerima, jadi tidak ada foto terima. Resinya menyusul, dan admin logistik yang
menandai sampai. Satu serahan ke kurir berisi beberapa surat jalan; tiap surat jalan punya pengirimannya sendiri (`logistics_deliveries`), jadi resi
dan sampainya dicatat di sana dan semua yang membaca pengiriman (rincian pesanan, surat jalan, riwayat) langsung membacanya.

  isi_resi(isian, aktor)   satu-satunya pintu nomor resi, satu atau banyak sekaligus. Yang baru diisi orang lain tidak tertimpa.
  sampai(ids, …)           satu-satunya pintu sampainya kiriman ekspedisi; akibatnya (pesanan, roll) tetap lewat `logistics_service.transition`.
  daftar(cakupan, …)       yang sedang dibawa kurir dan yang biayanya belum dicatat.
  job_pengingat()          satu pemberitahuan per PT per hari untuk yang lewat batasnya.

Keduanya menulis satu dokumen per surat jalan. Diminta banyak sekaligus, yang bisa tetap tersimpan dan yang tidak disebut sebabnya.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta
from typing import Any, Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

from core_utils import now_iso
from db import db
from services import rencana_kirim as rk
from services.book_date import tanggal_buku, tanggal_panjang

logger = logging.getLogger(__name__)
COLL = "logistics_deliveries"
WIB = ZoneInfo("Asia/Jakarta")
PENGINGAT = "ekspedisi_belum_lengkap"
K_RESI, K_SAMPAI, K_BIAYA = "logistik.ingatkan_resi_hari", "logistik.ingatkan_sampai_hari", "logistik.ingatkan_biaya_hari"
#: biaya yang dicari kurangnya: diserahkan paling lama sekian hari lalu, supaya data dari sebelum ada catatan ongkir tidak ditagih selamanya
JENDELA_BIAYA = 90
SEBUT = 8           # nomor surat jalan yang disebut di satu pemberitahuan
KELOMPOK = ("", "resi", "telat", "biaya")


# ── menulis ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _tanggal(iso: Any) -> str:
    """Hari WIB satu waktu kejadian; "" bila tidak terbaca."""
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(WIB).date().isoformat()
    except ValueError:
        return ""


def _sebab(d: Optional[Dict[str, Any]]) -> str:
    """Mengapa kiriman ini tidak bisa diurus dari sini; "" = bisa."""
    if not d:
        return "Kirimannya tidak ditemukan. Muat ulang daftarnya."
    if d.get("mode") != "expedition":
        return "Dibawa armada sendiri atau diambil pelanggan, jadi tidak memakai resi dan diterimanya dicatat dengan foto."
    if d.get("status") == "cancelled":
        return "Surat jalannya sudah dibatalkan."
    if d.get("digantikan"):
        return f"Barangnya sudah dikirim ulang dengan {d['digantikan'].get('perjalanan') or d['digantikan'].get('number', '')}. Isi di sana."
    return ""


async def _satu(delivery_id: str) -> Optional[Dict[str, Any]]:
    return await db[COLL].find_one({"id": delivery_id}, {"_id": 0})


def _gagal(delivery_id: str, d: Optional[Dict[str, Any]], pesan: str) -> Dict[str, Any]:
    return {"id": delivery_id, "surat_jalan": ", ".join(dict.fromkeys((d or {}).get("shipment_nos") or [])), "pesan": pesan}


async def isi_resi(isian: List[Dict[str, Any]], actor: Dict[str, Any]) -> Dict[str, Any]:
    """`isian` = [{id, resi, dilihat}]. → {tersimpan: [id], gagal: [{id, surat_jalan, pesan}]}. Mengirim lagi isian yang sama tidak menulis apa pun."""
    from services.logistics_service import _event
    jadi: List[str] = []
    gagal: List[Dict[str, Any]] = []
    for x in isian:
        d = await _satu(x["id"])
        resi, dilihat = " ".join(str(x.get("resi") or "").split())[:60], str(x.get("dilihat") or "").strip()
        sebab = _sebab(d)
        kini = (d or {}).get("tracking_no") or ""
        if not sebab and kini != resi:
            if kini == dilihat:
                res = await db[COLL].update_one({"id": d["id"], "status": {"$ne": "cancelled"}, "digantikan": None, "tracking_no": kini if kini else {"$in": ["", None]}}, {
                    "$set": {"tracking_no": resi, "updated_at": now_iso()},
                    "$push": {"timeline": _event("resi", actor.get("name", ""), (f"Resi {resi}" if resi else "Resi dikosongkan") + (f", semula {kini}" if kini else ""))}})
                if not res.modified_count:
                    d = await _satu(x["id"])      # baru saja diisi, dibatalkan, atau diteruskan truk lain
                    kini, sebab = (d or {}).get("tracking_no") or "", _sebab(d)
                else:
                    kini = resi
            if not sebab and kini != resi:
                sebab = f"Resinya sudah diisi orang lain: {kini or 'dikosongkan'}. Muat ulang, lalu ganti bila memang salah."
        (gagal.append(_gagal(x["id"], d, sebab)) if sebab else jadi.append(x["id"]))
    return {"tersimpan": jadi, "gagal": gagal}


async def sampai(ids: List[str], actor: Dict[str, Any], *, tanggal: str = "", penerima: str = "", catatan: str = "") -> Dict[str, Any]:
    """Ditandai sampai di tujuan pada `tanggal` (bawaan hari ini). Yang sudah sampai dibiarkan seperti tercatat."""
    from services import logistics_service as lg
    hari_ini = tanggal_buku()
    try:
        tgl = tanggal_buku(tanggal or None)
    except ValueError:
        raise rk.galat("TANGGAL_SALAH", "Tanggal sampainya tidak dikenali. Pilih dari kalender.")
    jadi: List[str] = []
    gagal: List[Dict[str, Any]] = []
    for i in dict.fromkeys(ids):
        d = await _satu(i)
        sebab = _sebab(d)
        if not sebab and d["status"] not in ("delivered", "completed"):
            serah = _tanggal(d.get("departed_at"))
            if d["status"] != "in_transit":
                sebab = "Gagal kirim. Kirim ulang atau batalkan surat jalannya." if d["status"] == "failed" else "Barangnya belum diserahkan ke kurir."
            elif tgl > hari_ini:
                sebab = "Tanggal sampainya belum tiba."
            elif serah and tgl < serah:
                sebab = f"Tanggal sampainya sebelum barang diserahkan ke kurir ({tanggal_panjang(serah)})."
            else:
                try:
                    await lg.transition(i, {"to": "delivered", "receiver_name": " ".join(penerima.split()), "note": catatan,
                                            "received_at": now_iso() if tgl == hari_ini else f"{tgl}T12:00:00+07:00"}, actor.get("name", ""))
                except ValueError as exc:      # dua orang menandai bersamaan: yang kedua melihat hasil yang pertama
                    sebab = "" if ((await _satu(i)) or {}).get("status") in ("delivered", "completed") else str(exc)
        (gagal.append(_gagal(i, d, sebab)) if sebab else jadi.append(i))
    return {"tersimpan": jadi, "gagal": gagal}


# ── membaca ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def lama_hari(perkiraan: Any) -> Optional[int]:
    """Hari terlama dari perkiraan layanan yang ditulis bebas: "2 sampai 3 hari" → 3; tanpa angka → None."""
    angka = [int(x) for x in re.findall(r"\d+", str(perkiraan or ""))]
    return max(angka) if angka else None


def batas() -> Dict[str, Callable]:
    """Lamanya menunggu sebelum diingatkan, per PT."""
    from services import reminder_policy as rp
    return {"resi": rp.per_pt(K_RESI), "sampai": rp.per_pt(K_SAMPAI), "biaya": rp.per_pt(K_BIAYA)}


def _tambah(hari: str, n: int) -> str:
    return (date.fromisoformat(hari) + timedelta(days=n)).isoformat()


async def _isi(cakupan: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Semua yang masih menunggu sesuatu: sedang dibawa kurir, atau sudah sampai tetapi biayanya belum dicatat."""
    from services.ongkir_service import per_pengiriman
    hari_ini = tanggal_buku()
    sejak = _tambah(hari_ini, -JENDELA_BIAYA)
    rows = await db[COLL].find({"$and": [cakupan, {"mode": "expedition", "digantikan": None, "$or": [{"status": "in_transit"}, {"status": {"$in": ["delivered", "completed"]}, "departed_at": {"$gte": sejak}}]}]},
                               {"_id": 0, "photos": 0, "timeline": 0, "positions": 0}).sort([("departed_at", 1), ("number", 1)]).to_list(None)
    ongkir = await per_pengiriman([d["id"] for d in rows])
    pesanan = {o["id"]: o async for o in db.sales_orders.find({"id": {"$in": list({d.get("order_id") or "" for d in rows})}}, {"_id": 0, "id": 1, "rencana_kirim": 1})}
    layanan = {(e["id"], x.get("nama")): lama_hari(x.get("perkiraan_hari")) async for e in db.ekspedisi.find({}, {"_id": 0, "id": 1, "layanan": 1}) for x in e.get("layanan") or []}
    nomor = {p["id"]: p["number"] async for p in db.perjalanan_kirim.find({"id": {"$in": [d.get("perjalanan_id") or "" for d in rows]}}, {"_id": 0, "id": 1, "number": 1})}
    tunggu, out = batas(), []
    for d in rows:
        pt, serah, jalan = d.get("entity_id") or "", _tanggal(d.get("departed_at")) or hari_ini, d["status"] == "in_transit"
        hari = {k: int(await f(pt) or 0) for k, f in tunggu.items()}
        kira = layanan.get((d.get("ekspedisi_id") or "", d.get("service_level") or ""))
        perkiraan = _tambah(serah, kira if kira is not None else hari["sampai"]) if kira is not None or hari["sampai"] else ""
        langsung = rk.dibayar_langsung(pesanan.get(d.get("order_id")) or {}, d.get("rencana_id") or "")
        tanpa_resi, tanpa_biaya = jalan and not d.get("tracking_no"), not langsung and d["id"] not in ongkir and not float(d.get("shipping_cost") or 0)
        ingat = [k for k, kena, sampai_ in (("resi", tanpa_resi, _tambah(serah, hari["resi"]) <= hari_ini), ("sampai", jalan, bool(perkiraan) and perkiraan < hari_ini),
                                            ("biaya", tanpa_biaya, _tambah(serah, hari["biaya"]) <= hari_ini)) if hari[k] and kena and sampai_]
        if jalan or "biaya" in ingat:
            out.append({**{k: d.get(k) for k in ("id", "number", "perjalanan_id", "order_id", "order_number", "customer_name", "entity_id", "courier_name", "service_level", "destination", "status", "departed_at")},
                        "perjalanan": nomor.get(d.get("perjalanan_id") or "", ""), "shipment_nos": list(dict.fromkeys(d.get("shipment_nos") or [])), "tracking_no": d.get("tracking_no") or "",
                        "perkiraan_sampai": perkiraan if jalan else "", "dibayar_langsung": langsung, "tanpa_biaya": tanpa_biaya, "ingat": ingat})
    return out


def _pilah(r: Dict[str, Any], kelompok: str) -> bool:
    return {"": r["status"] == "in_transit", "resi": r["status"] == "in_transit" and not r["tracking_no"], "telat": "sampai" in r["ingat"], "biaya": "biaya" in r["ingat"]}[kelompok]


async def daftar(cakupan: Dict[str, Any], *, kelompok: str = "", q: str = "", page: int = 1, page_size: int = 25) -> Dict[str, Any]:
    from pagination import build_search, envelope
    cari = build_search(q, ["shipment_nos", "number", "tracking_no", "courier_name", "customer_name", "order_number"])
    rows = await _isi({"$and": [cakupan, cari]} if cari else cakupan)
    cocok = [r for r in rows if _pilah(r, kelompok if kelompok in KELOMPOK else "")]
    return {**envelope(cocok[(page - 1) * page_size:page * page_size], len(cocok), page, page_size),
            "counts": {k or "semua": sum(1 for r in rows if _pilah(r, k)) for k in KELOMPOK}}


# ── mengingatkan ────────────────────────────────────────────────────────────────────────────────────────────────────
def _kalimat(rows: List[Dict[str, Any]], jenis: str, kepala: str) -> str:
    kena = [f"{', '.join(r['shipment_nos']) or r['number']} ({r['customer_name']})" for r in rows if jenis in r["ingat"]]
    lebih = len(kena) - SEBUT
    return f"{kepala.format(n=len(kena))}: {', '.join(kena[:SEBUT])}{f', dan {lebih} lagi' if lebih > 0 else ''}." if kena else ""


async def job_pengingat() -> Dict[str, Any]:
    """Penjadwal `ekspedisi_pengingat`. Satu pemberitahuan per PT per hari ke pemegang izin atur pengiriman."""
    from services import reminder_policy as rp
    per: Dict[str, List[Dict[str, Any]]] = {}
    for r in await _isi({}):
        if r["ingat"]:
            per.setdefault(r["entity_id"] or "", []).append(r)
    dibuat = gagal = 0
    for pt, rows in per.items():
        isi = [x for x in (_kalimat(rows, "resi", "Resi {n} surat jalan belum diisi"), _kalimat(rows, "sampai", "{n} surat jalan belum ditandai sampai, padahal perkiraan harinya sudah lewat"),
                           _kalimat(rows, "biaya", "Biaya kirim {n} surat jalan belum dicatat")) if x]
        try:
            dibuat += len(await rp.notify(PENGINGAT, pt or None, notif_type=PENGINGAT, ref=f"ekspedisi:{pt}:{tanggal_buku()}", title=f"{len(rows)} kiriman ekspedisi perlu dilengkapi",
                                          body=" ".join(isi), severity="warning", link="logistics", dedupe_scope="ever"))
        except Exception as exc:  # noqa: BLE001 — satu PT gagal diberi tahu tidak menghentikan yang lain
            gagal += 1
            logger.warning("[kirim_ekspedisi] pengingat PT %s gagal: %s", pt, exc)
    return {"created": dibuat, "scanned": sum(len(x) for x in per.values()), "gagal": gagal, "detail": f"{dibuat} pemberitahuan kiriman ekspedisi" + (f", {gagal} gagal (lihat log)" if gagal else "")}
