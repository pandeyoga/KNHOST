"""Surat yang keluar ke pemasok dan mitra tidak menyebut nama pelanggan (keputusan pemilik 24 Des 2026).

Pemasok yang tahu untuk siapa barangnya bisa menghubungi pelanggan itu langsung. Penggantinya nomor pesanan: cukup untuk
mencocokkan, tidak menyebut orangnya. Namanya masuk ke surat lewat banyak isian (judul sample, kepala catatan pesanan khusus,
peruntukan makloon, catatan yang diketik orang), jadi dibuang di titik cetak bersama (`pdf_service.build_document`), bukan di
tiap penyusun. Dokumen tersimpan dan layar orang dalam tidak berubah. Yang dikenali hanya nama lengkap; singkatan yang
diketik sendiri di catatan tetap tercetak."""
from __future__ import annotations

import re
from typing import Any, Dict, Iterator

DOKUMEN_PEMASOK = frozenset({"md_sample_work_order", "purchase_order", "purchase_return", "rfq", "makloon_spk", "makloon_sj"})
_NAMA = ("customer_name", "exclusive_customer_name")
_ID_PELANGGAN = ("customer_id", "exclusive_customer_id")
_NOMOR = ("special_order_number", "so_number", "order_number")
#: Isian penunjuk pesanan → koleksinya. Nama dan nomornya dibaca dari sana juga (dokumen lama tidak menyimpan nama).
_PESANAN = {"special_order_id": "special_orders", "so_id": "sales_orders", "source_so_id": "sales_orders",
            "source_so_ids": "sales_orders"}
#: Bagian cetakan yang memang nama pihak suratnya, atau bukan kalimat.
_LEWATI = frozenset({"party_to", "signatures", "src"})
_PEMISAH = r"[·—–-]"


def _bagian(o: Any) -> Iterator[Dict[str, Any]]:
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from _bagian(v)
    elif isinstance(o, list):
        for v in o:
            yield from _bagian(v)


async def nama_pelanggan(sumber: Dict[str, Any], db) -> Dict[str, str]:
    """Nama pelanggan yang terkait dokumen ini → nomor pesanannya ("" bila tidak ada)."""
    nama: Dict[str, str] = {}
    orang: Dict[str, str] = {}
    pesanan: Dict[str, set] = {}

    def catat(d: Dict[str, Any], nomor: str) -> None:
        for k in _NAMA:
            if isinstance(d.get(k), str) and d[k].strip():
                nama[d[k].strip()] = nama.get(d[k].strip()) or nomor
        for k in _ID_PELANGGAN:
            if d.get(k):
                orang[d[k]] = orang.get(d[k]) or nomor

    utama = next((str(sumber[k]) for k in _NOMOR if sumber.get(k)), "")
    for d in _bagian(sumber):
        catat(d, next((str(d[k]) for k in _NOMOR if d.get(k)), utama))
        for k, kol in _PESANAN.items():
            pesanan.setdefault(kol, set()).update(x for x in (d.get(k) if isinstance(d.get(k), list) else [d.get(k)]) if x)
    for kol, ids in pesanan.items():
        if ids:
            for od in await db[kol].find({"id": {"$in": sorted(ids)}}, {"_id": 0, "number": 1, "customer_id": 1, "customer_name": 1}
                                         ).to_list(len(ids)):
                catat(od, od.get("number") or "")
    if orang:
        for c in await db.customers.find({"id": {"$in": sorted(orang)}}, {"_id": 0, "id": 1, "name": 1}).to_list(len(orang)):
            catat({"customer_name": c.get("name")}, orang[c["id"]])
    return nama


def tanpa_nama(teks: str, nama: Dict[str, str]) -> str:
    """Buang nama pelanggan dari satu kalimat: bersama tanda pemisahnya bila ada, selain itu diganti nomor pesanan."""
    for n in sorted(nama, key=len, reverse=True):
        if n.lower() not in teks.lower():
            continue
        x, nomor = rf"(?<!\w){re.escape(n)}(?!\w)", nama[n]
        if re.fullmatch(rf"\s*{x}\s*", teks, re.I):
            teks = nomor or "pelanggan kami"
            continue
        teks = re.sub(rf"\s+{_PEMISAH}\s+{x}", "", teks, flags=re.I)
        teks = re.sub(rf"^\s*{x}\s+{_PEMISAH}\s+", "", teks, flags=re.I)
        teks = re.sub(rf"\bpelanggan\s+{x}", lambda _m: f"pesanan {nomor or 'pelanggan'}", teks, flags=re.I)
        teks = re.sub(x, lambda _m: nomor or "pelanggan kami", teks, flags=re.I)
    return teks


def _bersihkan(o: Any, nama: Dict[str, str]) -> Any:
    if isinstance(o, str):
        return tanpa_nama(o, nama)
    if isinstance(o, dict):
        return {k: v if k in _LEWATI else _bersihkan(v, nama) for k, v in o.items()}
    return [_bersihkan(v, nama) for v in o] if isinstance(o, list) else o


async def sembunyikan_pelanggan(isi: Dict[str, Any], jenis: str, sumber: Dict[str, Any], db) -> Dict[str, Any]:
    """Isi cetak dokumen ke pemasok tanpa nama pelanggan. Surat yang sudah ditandatangani dibiarkan: penerimanya sudah
    membacanya, dan mengubah isinya membuat tanda tangannya dianggap tidak berlaku."""
    if jenis not in DOKUMEN_PEMASOK:
        return isi
    nama = await nama_pelanggan(sumber, db)
    bersih = _bersihkan(isi, nama) if nama else isi
    if bersih != isi and await db.document_signatures.find_one(
            {"doc_type": jenis, "source_id": sumber.get("id"), "status": "signed"}, {"_id": 0, "id": 1}):
        return isi
    return bersih
