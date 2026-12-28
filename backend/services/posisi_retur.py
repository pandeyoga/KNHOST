"""G4-B — di mana barang retur sekarang, siapa pemegangnya, kapan kira-kira tiba, dan siapa yang harus bertindak.

SATU hitungan untuk rincian, daftar (kolom dan saringan "Posisi"), linimasa, dan kabarnya, di komputer dan HP, untuk retur jual
dan retur beli. Tidak ada yang diisi manual dan tidak ada yang disimpan di sini: semuanya diturunkan dari yang sudah tercatat
(`roll_locations`, `goods_stage`, `return_shipment`, `return_plan`, `jemput`, perjalanan sopir, kiriman ke Rancamalang, status
pemasok).

* `jual(...)` / `beli(...)` — posisi satu dokumen; `sisipkan(jenis, docs)` mengisi `doc["posisi"]` untuk satu halaman sekaligus.
* `posisi_retur_saring.saringan(jenis, kunci)` — kueri untuk saringan daftar. Hasilnya WAJIB sama dengan `kunci_jual` dan
  `kunci_beli` di sini (dijaga `tests_mem/test_GB_G4B_posisi.py`): keduanya diubah bersama.
* Perkiraan tiba: tanggal rencana atau tanggal perjalanan sopir bila ada; selain itu tanggal berangkat + lama kirim (daftar
  Ekspedisi bila lamanya diisi, kalau tidak pengaturan `returns.perkiraan_hari_*`).
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple

from db import db
from services import purchase_return_state as prs
from services import return_qc2_flow as qflow
from services import return_state as st
from services.book_date import tanggal_buku

JUAL, BELI = "sales_return", "purchase_return"
#: kunci saringan → sebutannya di layar, urut perjalanan barang
PILIHAN: Dict[str, Dict[str, str]] = {
    JUAL: {"pelanggan": "Di pelanggan", "jalan": "Di perjalanan", "gudang": "Di gudang", "periksa": "Di tempat periksa",
           "kembalikan": "Harus dikembalikan", "tuntas": "Selesai"},
    BELI: {"gudang": "Masih di gudang", "jalan": "Di perjalanan ke pemasok", "pemasok": "Di pemasok", "tuntas": "Selesai"},
}
AKHIR = tuple(sorted(st.SETTLED_STATES)) + qflow.END_STATUSES
_BELUM_DIPUTUS = (st.DRAFT, st.PENDING_APPROVAL)
_AKHIR_TANPA_TIBA = (st.NEGO_SETTLED, st.CANCELLED)   # bisa terjadi tanpa barangnya pernah sampai di gudang
DARI_TAHAP = {"at_customer": "pelanggan", "with_holder": "jalan", "in_transit": "jalan", "at_warehouse": "gudang",
               "at_qc": "periksa", "qc_done": "periksa"}
PENGANTAR = {"sales": "sales", "armada": "sopir", "ekspedisi": "ekspedisi"}


# ─── Bahan bersama satu halaman ─────────────────────────────────────────────────────────────────────────────────────
async def bahan(jenis: str, docs: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Perjalanan sopir, kiriman, lama kirim, dan pengaturan untuk dokumen-dokumen ini (satu kueri per koleksi)."""
    from services.nilai_pengaturan import nilai
    docs = list(docs)
    b: Dict[str, Any] = {"hari_ini": tanggal_buku(), "perjalanan": {}, "kiriman": {}, "lama": {}, "hari": {}, "gudang": {}}
    kurir = set()
    if jenis == JUAL:
        ids = [d["id"] for d in docs if kunci_jual(d) in ("pelanggan", "jalan", "kembalikan")]
        if ids:
            async for p in db.perjalanan_kirim.find(
                    {"jemput.return_id": {"$in": ids}, "status": {"$ne": "batal"}},
                    {"_id": 0, "id": 1, "number": 1, "status": 1, "tanggal": 1, "driver_name": 1, "vehicle_plate": 1,
                     "warehouse_id": 1, "jemput": 1, "created_at": 1}).sort("created_at", 1):
                for j in p["jemput"]:
                    b["perjalanan"].setdefault(j["return_id"], []).append({**p, "jemput": j})
            per = {d["id"]: d for d in docs}
            b["perjalanan"] = {i: perjalanan_berlaku(per[i], semua) for i, semua in b["perjalanan"].items() if i in per}
        lokasi = [x for d in docs for x in (d.get("roll_locations") or {}).values()]
        nomor = {x.get("doc_ref") for x in lokasi} | {(x.get("holder") or {}).get("manifest_id") for x in lokasi}
        nomor -= {None, ""}
        if nomor:
            async for m in db.return_manifests.find(
                    {"$or": [{"id": {"$in": list(nomor)}}, {"number": {"$in": list(nomor)}}]},
                    {"_id": 0, "id": 1, "number": 1, "mode": 1, "carrier": 1, "driver": 1, "tracking_no": 1,
                     "destination_warehouse_name": 1, "dispatched_at": 1}):
                b["kiriman"][m["id"]] = b["kiriman"][m["number"]] = m
                kurir.add(m.get("carrier"))
        kurir |= {(d.get("return_shipment") or {}).get("courier") for d in docs}
        kurir |= {(x.get("holder") or {}).get("name") for x in lokasi if (x.get("holder") or {}).get("type") == "ekspedisi"}
    else:
        kurir = {d.get("carrier") for d in docs}
    gudang = {p.get("warehouse_id") for p in b["perjalanan"].values()} | {d.get("warehouse_id") for d in docs if jenis == BELI}
    gudang -= {None, ""}
    if gudang:
        b["gudang"] = {w["id"]: w.get("name", "") async for w in db.warehouses.find(
            {"id": {"$in": list(gudang)}}, {"_id": 0, "id": 1, "name": 1})}
    kunci = {_kunci_nama(k) for k in kurir if k}
    if kunci:
        async for e in db.ekspedisi.find({"nama_kunci": {"$in": list(kunci)}}, {"_id": 0, "nama_kunci": 1, "layanan": 1}):
            b["lama"][e["nama_kunci"]] = _hari_terlama(e.get("layanan") or [])
    for pt in {d.get("entity_id") or "" for d in docs}:
        b["hari"][pt] = {"ekspedisi": int(await nilai("returns.perkiraan_hari_ekspedisi", pt)),
                         "gudang": int(await nilai("returns.perkiraan_hari_antar_gudang", pt))}
    return b


def perjalanan_berlaku(ret: Dict[str, Any], semua: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Perjalanan yang menentukan posisi retur ini, bukan yang terakhir dibuat: yang membawanya, lalu jadwal yang masih berlaku, lalu yang
    terakhir gagal mengambilnya. {} = tidak ada."""
    j = ret.get("jemput") or {}
    milik = next((p for p in semua if p["id"] == j.get("perjalanan_id")), {})
    if j.get("status") == "dibawa":
        return milik
    return next((p for p in reversed(semua) if p["status"] in ("disusun", "berangkat") and p["jemput"].get("status") == "rencana"), milik)


def _kunci_nama(nama: Any) -> str:
    return " ".join(str(nama or "").split()).lower()


def _hari_terlama(layanan: List[Dict[str, Any]]) -> int:
    """Lama kirim yang tertulis di daftar Ekspedisi ("2-3 hari" → 3); 0 = tidak diisi."""
    return max([int(n) for x in layanan for n in re.findall(r"\d{1,2}", str(x.get("perkiraan_hari") or ""))], default=0)


def _lama_ekspedisi(b: Dict[str, Any], pt: str, nama: str = "") -> int:
    return b["lama"].get(_kunci_nama(nama)) or b["hari"].get(pt, {}).get("ekspedisi", 0)


def _perkiraan(tanggal: str, dasar: str, b: Dict[str, Any], tambah: int = 0) -> Optional[Dict[str, Any]]:
    """`{tanggal, dasar, lewat_hari}`; `lewat_hari` > 0 = sudah lewat dari perkiraannya."""
    if not tanggal:
        return None
    try:
        tgl = date.fromisoformat(tanggal_buku(tanggal)) + timedelta(days=tambah)
    except ValueError:
        return None
    return {"tanggal": tgl.isoformat(), "dasar": dasar,
            "lewat_hari": max(0, (date.fromisoformat(b["hari_ini"]) - tgl).days)}


def _langkah(teks: str, oleh: str, jalur: str = "barang") -> Dict[str, str]:
    return {"teks": teks, "oleh": oleh, "jalur": jalur}


def _jadi(jenis: str, kunci: str, teks: str, **kw: Any) -> Dict[str, Any]:
    return {"kunci": kunci, "label": PILIHAN[jenis][kunci], "teks": teks, "pemegang": kw.get("pemegang") or "",
            "sejak": kw.get("sejak") or "", "tujuan": kw.get("tujuan") or "", "tiba": kw.get("tiba"),
            "langkah": [x for x in kw.get("langkah") or [] if x], "pecah": kw.get("pecah") or []}


# ─── Barang yang masih di truk ──────────────────────────────────────────────────────────────────────────────────────
def pulang_lama(ret: Dict[str, Any]) -> bool:
    """Retur alur lama yang berakhir selagi barangnya kita bawa (ditolak, atau selesai dari foto): barangnya milik pelanggan dan harus
    dikembalikan. Alur dua tahap memakai `goods_return_pending`."""
    j, status = ret.get("jemput") or {}, ret.get("status")
    return (not qflow.is_qc2(ret) and j.get("status") == "dibawa" and not j.get("dikembalikan_pada")
            and (status == st.REJECTED or (status in _AKHIR_TANPA_TIBA and not ret.get("goods_arrived_at"))))


def di_truk(ret: Dict[str, Any], p: Dict[str, Any]) -> Dict[str, Any]:
    """Barang retur ini yang masih dibawa perjalanan `p`, dibaca dari lokasi TIAP roll: `gudang` = jumlah yang harus diserahkan ke gudang,
    `toko` = jumlah yang harus dikembalikan ke pelanggan, `rolls` = rollnya. Barang tanpa nomor roll dihitung satu."""
    titik = next((x for x in p.get("jemput") or [] if x.get("return_id") == ret["id"]), {})
    if titik.get("status") != "dibawa":
        return {"gudang": 0, "toko": 0, "rolls": []}
    j, lokasi, qc2 = ret.get("jemput") or {}, ret.get("roll_locations") or {}, qflow.is_qc2(ret)
    # "Barang sampai" dicatat tanpa pindai = seluruh barangnya sudah di gudang
    sampai = not qc2 and bool(ret.get("goods_arrived_at")) and (not lokasi or any(m.get("milestone") == "goods_arrived" for m in ret.get("milestones") or []))
    milik = j.get("status") == "dibawa" and j.get("perjalanan_id") == p["id"] and not j.get("dikembalikan_pada") and not sampai
    semua = list(dict.fromkeys(qflow._claimed(ret) + qflow.rejected_roll_ids(ret)))
    ditunggu = set(qflow.expected_rolls(ret) if qc2 else semua)

    def masih(rid: str) -> bool:
        x = lokasi.get(rid) or {}
        if x.get("stage") == "with_holder":
            h = x.get("holder") or {}
            return x["doc_ref"] == p.get("number") if x.get("doc_ref") else bool(h.get("user_id")) and h["user_id"] == p.get("driver_user_id")
        return not x.get("stage") and milik and rid in ditunggu
    rolls = [r for r in semua if masih(r)]
    if ret.get("status") in qflow.END_STATUSES or pulang_lama(ret):
        pulang = set(rolls)
    else:
        pulang = set(qflow.return_pending_rolls(ret)) if qc2 else set()
    if not semua:
        return {"gudang": int(milik and not pulang_lama(ret)), "toko": int(pulang_lama(ret) and milik), "rolls": []}
    return {"gudang": sum(1 for r in rolls if r not in pulang), "toko": sum(1 for r in rolls if r in pulang), "rolls": rolls}


# ─── Retur jual ─────────────────────────────────────────────────────────────────────────────────────────────────────
def _kunci_lama(ret: Dict[str, Any]) -> str:
    status = ret.get("status")
    if pulang_lama(ret):
        return "kembalikan"
    if status in AKHIR:
        return "tuntas"
    if status == st.INSPECTING:
        return "periksa"
    if any((x or {}).get("stage") == "in_transit" for x in (ret.get("roll_locations") or {}).values()):
        return "jalan"
    if ret.get("goods_arrived_at") or status == st.INSPECTED:
        return "gudang"
    if ((ret.get("jemput") or {}).get("status") == "dibawa" or (ret.get("return_shipment") or {}).get("shipped") is True
            or ret.get("shipped_to_store_at")):
        return "jalan"
    return "pelanggan"


def kunci_jual(ret: Dict[str, Any]) -> str:
    if not qflow.is_qc2(ret):
        return _kunci_lama(ret)
    tahap = ret.get("goods_stage") or "at_customer"
    if int(ret.get("goods_return_pending") or 0) > 0 and (ret.get("status") in qflow.END_STATUSES or tahap in qflow.GOODS_TERMINAL):
        return "kembalikan"
    if tahap in qflow.GOODS_TERMINAL:
        return "tuntas"
    if tahap == "at_customer" and (ret.get("jemput") or {}).get("status") == "dibawa":
        return "jalan"
    return DARI_TAHAP[tahap]


def sebut_pengantar(holder: Optional[Dict[str, Any]]) -> str:
    """"sopir Dedi", "ekspedisi JNE", "sales Rina"."""
    h = holder or {}
    return " ".join(x for x in (PENGANTAR.get(h.get("type") or "", ""), h.get("name") or "") if x) or "pengantar"


def _tempat(loc: Dict[str, Any], jemput: Dict[str, Any], sopir: str) -> str:
    """Tempat satu roll dalam kata; kunci pengelompokan `pecah`."""
    s = loc.get("stage")
    if s == "with_holder":
        return f"Dibawa {sebut_pengantar(loc.get('holder'))}"
    if s == "in_transit":
        return f"Menuju {loc.get('to_warehouse_name') or 'gudang tujuan'}"
    if s in ("received", "arrived"):
        return f"Di {loc.get('warehouse_name') or 'gudang'}"
    if s == "returned_to_customer":
        return "Dikembalikan ke pelanggan"
    if s == "lost":
        return "Hilang di perjalanan"
    if jemput.get("dikembalikan_pada"):
        return "Dikembalikan ke pelanggan"
    return f"Dibawa sopir {sopir}".strip() if jemput.get("status") == "dibawa" else "Di pelanggan"


def _rolls(ret: Dict[str, Any]) -> List[str]:
    if qflow.is_qc2(ret):
        return qflow._tracked(ret)
    return list(dict.fromkeys(r for it in ret.get("items") or [] for r in (it.get("roll_ids") or [])))


_TAHAP_LOKASI = {"pelanggan": (None,), "jalan": ("with_holder", "in_transit"), "gudang": ("received", "arrived"),
                 "periksa": ("received", "arrived"), "kembalikan": qflow.HELD_STAGES, "tuntas": ("received", "arrived")}


def _contoh(ret: Dict[str, Any], kunci: str) -> Dict[str, Any]:
    """Lokasi roll yang mewakili posisi dokumennya (terbaru di posisi itu); {} = tidak ada pindai."""
    semua = list((ret.get("roll_locations") or {}).values())
    cocok = [x for x in semua if x.get("stage") in _TAHAP_LOKASI[kunci]]
    if kunci in ("gudang", "periksa") and qflow.is_qc2(ret):
        cocok = [x for x in cocok if bool(x.get("is_qc_area")) == (kunci == "periksa")] or cocok
    return max(cocok, key=lambda x: str(x.get("at") or ""), default={})


def jual(ret: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """Posisi satu retur jual. `b` = `bahan(JUAL, …)`."""
    kunci, status = kunci_jual(ret), ret.get("status")
    loc, pt = _contoh(ret, kunci), ret.get("entity_id") or ""
    plan, kirim, jemput = ret.get("return_plan") or {}, ret.get("return_shipment") or {}, ret.get("jemput") or {}
    p = b["perjalanan"].get(ret["id"]) or {}
    titik = p.get("jemput") or {}
    sopir = p.get("driver_name") or jemput.get("oleh") or kirim.get("driver") or ""
    toko, pulang = ret.get("customer_name") or "Pelanggan", b["gudang"].get(p.get("warehouse_id") or "", "")
    pecah: Dict[str, int] = {}
    for rid in _rolls(ret):
        t = _tempat((ret.get("roll_locations") or {}).get(rid) or {}, jemput, sopir)
        pecah[t] = pecah.get(t, 0) + 1
    kw: Dict[str, Any] = {"sejak": loc.get("at") or "", "pecah": [{"teks": t, "roll": n} for t, n in pecah.items()] if len(pecah) > 1 else []}
    sales = ret.get("created_by") or "Sales"
    if kunci == "pelanggan":
        teks, kw["pemegang"] = "Di pelanggan", toko
        if status not in _BELUM_DIPUTUS:
            cara = plan.get("cara") or {"pickup_fleet": "dijemput", "customer_courier": "dikirim_toko"}.get(kirim.get("method") or "", "")
            rencana = p.get("tanggal") if titik.get("status") == "rencana" else plan.get("date") or kirim.get("scheduled_at")
            kw["tiba"] = _perkiraan(rencana, "perjalanan sopir" if titik.get("status") == "rencana" else "rencana", b)
            if titik.get("status") == "rencana":
                kw["langkah"] = [_langkah(f"Jemput barang ({p.get('number', '')})", f"Sopir {sopir}".strip())]
            elif cara == "dijemput":
                kw["langkah"] = [_langkah("Jadwalkan jemput ulang" if titik.get("status") == "gagal" else "Jadwalkan penjemputan", "Logistik")]
            elif cara == "dikirim_toko":
                kw["langkah"] = [_langkah("Kirim barang ke gudang", toko)]
            elif cara == "diantar_sales":
                kw["langkah"] = [_langkah("Antar barang ke gudang", sales)]
            else:
                kw["langkah"] = [_langkah("Ambil atau terima barangnya", "Sales atau gudang")]
    elif kunci == "jalan":
        teks = _jalan_jual(ret, b, loc, p, kw, pt=pt, sopir=sopir, pulang=pulang)
    elif kunci == "gudang":
        g = loc.get("warehouse_name") or "gudang"
        teks, kw["pemegang"], kw["sejak"] = f"Di {g}", g, kw["sejak"] or ret.get("goods_arrived_at")
        if qflow.is_qc2(ret):
            kw["langkah"] = [_langkah("Kirim ke tempat periksa", g)]
        elif status == st.APPROVED:
            kw["langkah"] = [_langkah("Periksa barang", "QC")]
    elif kunci == "periksa":
        g = loc.get("warehouse_name") or "tempat periksa"
        sudah = ret.get("goods_stage") == "qc_done"
        teks = f"Di {g}, " + ("sudah diperiksa" if sudah else "sedang diperiksa" if status == st.INSPECTING else "menunggu diperiksa")
        kw["pemegang"] = g
        kw["langkah"] = [_langkah("Putuskan tujuan barang", "Penentu barang retur") if sudah else _langkah("Periksa barang", "QC")]
    elif kunci == "kembalikan":
        siapa = sebut_pengantar(loc.get("holder")) if loc.get("holder") or not sopir else f"sopir {sopir}"
        kw["pemegang"] = loc.get("warehouse_name") or loc.get("to_warehouse_name") or siapa[:1].upper() + siapa[1:]
        kw["sejak"] = kw["sejak"] or jemput.get("pada")
        teks = f"{_tempat(loc, jemput, sopir)}, harus kembali ke pelanggan"
        kw["langkah"] = [_langkah("Kembalikan barang ke pelanggan", kw["pemegang"])]
        if loc.get("stage") in (None, "with_holder"):
            kw["langkah"].append(_langkah("atau terima dulu di gudang", pulang or "Gudang"))
    else:
        teks, kw["pemegang"] = _tuntas_jual(ret, loc, toko)
    langkah = list(kw.get("langkah") or [])
    if status == st.DRAFT:
        langkah = [_langkah("Ajukan retur", sales, "dokumen")]
    elif status == st.PENDING_APPROVAL:
        langkah = [_langkah("Setujui atau tolak retur", "Penyetuju retur", "dokumen")] + langkah
    elif status == (st.APPROVED if qflow.is_qc2(ret) else st.INSPECTED):
        langkah.append(_langkah("Proses uang pelanggan", "Finance", "uang"))
    kw["langkah"] = langkah
    return _jadi(JUAL, kunci, teks, **kw)


def _jalan_jual(ret: Dict[str, Any], b: Dict[str, Any], loc: Dict[str, Any], p: Dict[str, Any], kw: Dict[str, Any], *, pt: str,
                sopir: str, pulang: str) -> str:
    """Isi `kw` untuk barang yang sedang di jalan; hasilnya kalimat posisinya."""
    jemput, kirim = ret.get("jemput") or {}, ret.get("return_shipment") or {}
    h = loc.get("holder") or {}
    m = b["kiriman"].get(h.get("manifest_id") or "") or b["kiriman"].get(loc.get("doc_ref") or "") or {}
    if loc.get("stage") == "in_transit" or m:
        tujuan = loc.get("to_warehouse_name") or m.get("destination_warehouse_name") or "gudang tujuan"
        luar = m.get("mode") == "third_party"
        kurir = (m.get("carrier") if luar else m.get("driver")) or h.get("name") or ""
        lama = _lama_ekspedisi(b, pt, kurir) if luar else b["hari"].get(pt, {}).get("gudang", 0)
        kw.update(tujuan=tujuan, pemegang=" ".join(x for x in ("Ekspedisi" if luar else "Sopir" if kurir else "", kurir) if x) or "Armada kita",
                  tiba=_perkiraan(m.get("dispatched_at") or loc.get("at"), "lama kirim", b, lama),
                  langkah=[_langkah("Pindai barang saat tiba", tujuan)])
        return f"Menuju {tujuan}"
    if h or jemput.get("status") == "dibawa":
        dijemput = jemput.get("status") == "dibawa" and h.get("type") in (None, "armada") and loc.get("doc_ref") in (None, "", p.get("number"))
        nama = sebut_pengantar(h) if h else f"sopir {sopir}".strip()
        rencana = (p.get("tanggal") if dijemput else "") or ""
        kw.update(sejak=kw["sejak"] or jemput.get("pada"), pemegang=nama[:1].upper() + nama[1:], tujuan=pulang if dijemput else "",
                  tiba=(_perkiraan(max(rencana, tanggal_buku(jemput.get("pada"))), "perjalanan sopir", b) if dijemput
                        else _perkiraan(loc.get("at"), "lama kirim", b, _lama_ekspedisi(b, pt, h.get("name")) if h.get("type") == "ekspedisi"
                                        else b["hari"].get(pt, {}).get("gudang", 0))),
                  langkah=[_langkah("Terima dan pindai barang", (pulang if dijemput else "") or "Gudang")])
        return f"Dibawa {nama}" + (f" ke {pulang}" if dijemput and pulang else "")
    kurir = kirim.get("courier") or ""
    nama = f"ekspedisi {kurir}" if kurir else f"sopir {kirim['driver']}" if kirim.get("driver") else "pengantar"
    berangkat = kirim.get("shipped_at") or ret.get("shipped_to_store_at")
    kw.update(sejak=berangkat, pemegang=nama[:1].upper() + nama[1:],
              tiba=_perkiraan(berangkat, "lama kirim", b, _lama_ekspedisi(b, pt, kurir) if kurir else b["hari"].get(pt, {}).get("gudang", 0)),
              langkah=[_langkah("Terima dan pindai barang", "Gudang")])
    return f"Dibawa {nama}"


def _tuntas_jual(ret: Dict[str, Any], loc: Dict[str, Any], toko: str) -> Tuple[str, str]:
    tahap, status, g = ret.get("goods_stage"), ret.get("status"), loc.get("warehouse_name") or ""
    if tahap == "lost":
        return "Hilang di perjalanan", ""
    if tahap == "returned_to_customer" or (ret.get("jemput") or {}).get("dikembalikan_pada"):
        return "Dikembalikan ke pelanggan", toko
    if tahap == "not_returning" or status in qflow.END_STATUSES:
        return ("Tetap di pelanggan", toko) if not g else (f"Terakhir di {g}", g)
    return (f"Selesai, di {g}" if g else "Selesai"), g


# ─── Retur beli ─────────────────────────────────────────────────────────────────────────────────────────────────────
def menunggu_kembali(ret: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [r for r in ret.get("supplier_rejected_rolls") or [] if not r.get("goods_back_at")]


def kunci_beli(ret: Dict[str, Any]) -> str:
    status, s = ret.get("status"), ret.get("supplier_status") or ""
    if status in ("rejected", "cancelled"):
        return "tuntas"
    if status == "approved":
        if s == prs.SHIPPED:
            return "jalan"
        if s == prs.REJECTED or (s == prs.ACCEPTED and menunggu_kembali(ret)):
            return "pemasok"
        if s in (prs.ACCEPTED, prs.GOODS_BACK):
            return "tuntas"
    return "gudang"


def beli(ret: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """Posisi satu retur beli. `b` = `bahan(BELI, …)`."""
    kunci, status, s = kunci_beli(ret), ret.get("status"), ret.get("supplier_status") or ""
    pemasok, g = ret.get("supplier_name") or "Pemasok", b["gudang"].get(ret.get("warehouse_id") or "", "") or "gudang"
    from services.retur_tanpa_harga import belum
    kw: Dict[str, Any] = {}
    if kunci == "gudang":
        teks, kw["pemegang"], kw["sejak"] = f"Masih di {g}", g, ret.get("approved_at") or ret.get("created_at")
        kw["langkah"] = [{"draft": _langkah("Ajukan retur", ret.get("created_by") or "Pembuat retur", "dokumen"),
                          "pending_approval": _langkah("Isi harga beli returnya", ret.get("harga_ditunggu") or "Pengisi harga", "dokumen") if belum(ret)   # PP-07
                          else _langkah("Setujui atau tolak retur", "Penyetuju retur", "dokumen")}.get(
            status or "", _langkah("Kirim ke pemasok", f"Petugas {g}" if g != "gudang" else "Petugas gudang"))]
    elif kunci == "jalan":
        kurir, cara = ret.get("carrier") or "", ret.get("ship_method") or ""
        pemegang = (pemasok if cara == "supplier_pickup" else f"Ekspedisi {kurir}" if cara == "expedition" or (kurir and not cara)
                    else " ".join(x for x in ("Armada kita", kurir) if x))
        berangkat, pt = ret.get("ship_date") or ret.get("shipped_at"), ret.get("entity_id") or ""
        lama = b["hari"].get(pt, {}).get("gudang", 0) if cara in ("own_fleet", "supplier_pickup") else _lama_ekspedisi(b, pt, kurir)
        teks = f"Menuju {pemasok}"
        kw.update(pemegang=pemegang, sejak=ret.get("shipped_at"), tujuan=pemasok, tiba=_perkiraan(berangkat, "lama kirim", b, lama),
                  langkah=[_langkah("Catat jawaban pemasok", "Pembelian")])
    elif kunci == "pemasok":
        sisa = menunggu_kembali(ret)
        teks = f"Di {pemasok}, {len(sisa)} roll ditolak" if s == prs.ACCEPTED else f"Di {pemasok}, ditolak"
        kw.update(pemegang=pemasok, sejak=ret.get("supplier_rejected_at") or ret.get("accepted_at"), tujuan=g,
                  langkah=[_langkah("Terima barang yang kembali", g)])
    elif s == prs.GOODS_BACK:
        teks, kw["pemegang"], kw["sejak"] = f"Kembali di {g}", g, ret.get("goods_back_at")
    elif status == "approved":
        teks, kw["pemegang"], kw["sejak"] = f"Diterima {pemasok}", pemasok, ret.get("accepted_at") or ret.get("approved_at")
    else:   # ditolak atau dibatalkan: barangnya tidak pernah pergi, atau sudah dikembalikan pembalikannya
        teks, kw["pemegang"], kw["sejak"] = f"Tetap di {g}", g, ret.get("rejected_at") or ret.get("reversed_at")
    return _jadi(BELI, kunci, teks, **kw)


# ─── Pintu ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def sisipkan(jenis: str, docs: List[Dict[str, Any]], *, tanpa_uang: bool = False) -> List[Dict[str, Any]]:
    """`doc["posisi"]` untuk satu halaman daftar atau satu rincian. `tanpa_uang` = pembaca gudang/QC (langkah uang dibuang)."""
    if not docs:
        return docs
    b = await bahan(jenis, docs)
    for d in docs:
        d["posisi"] = (jual if jenis == JUAL else beli)(d, b)
        if tanpa_uang:
            d["posisi"]["langkah"] = [x for x in d["posisi"]["langkah"] if x["jalur"] != "uang"]
    return docs


async def satu(jenis: str, doc: Dict[str, Any], *, tanpa_uang: bool = False) -> Dict[str, Any]:
    return (await sisipkan(jenis, [dict(doc)], tanpa_uang=tanpa_uang))[0]["posisi"]
