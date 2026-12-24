"""G1-F (tinjauan P1) — dokumen di balik jawaban yang diputar ulang (`idempotency.py`).

Saat kunci kirim ulang dijawab dengan jawaban lama, layar perlu menyebut dokumennya ("sudah tercatat sebagai … pukul …",
Buka yang sudah ada), dan server perlu tahu apakah dokumen itu masih berlaku. Dokumennya dikenali dari isi jawaban (id)
lewat peta dokumen yang sudah ada (`doc_refs_service.DOC_TYPES`, lalu `posting_registry.KINDS`), jadi pintu baru ikut
tanpa daftar tersendiri. Hanya dibaca saat putar ulang, yang jarang terjadi.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterator, List, Optional, Tuple
from urllib.parse import quote

from db import db

DOC_HEADER = "X-Idempotent-Doc"
#: Dokumen yang tidak berlaku lagi. "Ditolak" bukan batal: dokumennya masih ada dan alasan penolakannya perlu dibaca.
STATUS_BATAL = frozenset({"void", "voided", "cancelled", "canceled", "batal", "dibatalkan", "dianulir"})
_BAYAR = re.compile(r"^/api/(vendor-bills|contra-bons)/([^/]+)/pay/?$")
_JENIS_BAYAR = {"vendor-bills": "vendor_bill", "contra-bons": "contra_bon"}


def batal(doc: Dict[str, Any]) -> bool:
    return str(doc.get("status") or "").lower() in STATUS_BATAL


def _calon(body: Any, path: str) -> Iterator[Dict[str, Any]]:
    """Dokumen di dalam jawaban: tingkat atas lalu satu tingkat di bawahnya. Dokumen yang id-nya ada di alamat permintaan
    dilewati: ia sudah ada sebelum kiriman ini (menyetujui, membatalkan, membayar), bukan hasilnya."""
    if not isinstance(body, dict):
        return
    di_alamat = set(path.split("/"))
    for d in [body, *[v for v in body.values() if isinstance(v, dict)]]:
        if isinstance(d.get("id"), str) and d["id"] and d["id"] not in di_alamat:
            yield d


def _koleksi() -> List[Tuple[str, str, str, Dict[str, Any]]]:
    """[(koleksi, jenis DOC_TYPES | "", label, spesifikasi KINDS)]; tiap koleksi sekali."""
    from services import doc_refs_service as refs, posting_registry as reg
    peta: Dict[str, Tuple[str, str, str, Dict[str, Any]]] = {}
    for jenis, m in refs.DOC_TYPES.items():
        peta.setdefault(m["collection"], (m["collection"], jenis, m["label"], {}))
    for s in reg.KINDS.values():
        peta.setdefault(s["collection"], (s["collection"], "", s["label"], s))
    return list(peta.values())


def _keterangan(jenis: str, label: str, spec: Dict[str, Any], doc: Dict[str, Any]) -> Dict[str, Any]:
    from services import doc_refs_service as refs, posting_registry as reg
    if jenis:
        link = refs.link_of(jenis, doc)
        nomor = link.get("number") or ""
    else:
        nomor = str(reg.pick(doc, spec.get("number_field") or "number") or "")
        link = reg._link(spec, doc, nomor)
    return {"number": nomor, "label": label, "link": link if link.get("view") else {}, "batal": batal(doc)}


async def _cari(doc_id: str) -> Optional[Dict[str, Any]]:
    for koleksi, jenis, label, spec in _koleksi():
        if doc := await db[koleksi].find_one({"id": doc_id}, {"_id": 0}):
            return _keterangan(jenis, label, spec, doc)
    return None


async def _pembayaran(path: str, kunci: str) -> Optional[Dict[str, Any]]:
    """Bayar tagihan / kontrabon: jawabannya tagihan itu, sedangkan yang dicatat adalah kasnya (niat bayar)."""
    m = _BAYAR.match(path)
    if not m:
        return None
    from services import ap_payment_service as aps, doc_refs_service as refs
    niat = await db[aps.COLL].find_one({"id": aps.intent_id_for(_JENIS_BAYAR[m.group(1)], m.group(2), kunci)}, {"_id": 0})
    if not niat:
        return None
    kas = {"id": niat.get("cash_txn_id") or "", "number": niat.get("cash_txn_number") or ""}
    return {"number": kas["number"] or niat.get("target_number") or "", "label": "Pembayaran",
            "link": refs.link_of("cash_transaction", kas) if kas["id"] else {},
            "batal": bool(niat.get("voided_at")) or batal(niat)}


async def keterangan(body: Any, path: str, kunci: str, at: str = "") -> Dict[str, Any]:
    """`{number, label, link, at, batal, pada}` untuk jawaban `body`. `batal` = ada dokumen hasil kiriman itu yang kini
    batal padahal waktu dijawab belum. `pada` = yang disebut dokumen induknya (mis. pinjaman yang diangsur), bukan
    dokumen hasil kiriman. Dokumennya tidak dikenali → nomor dari jawaban, tanpa tautan."""
    hasil: List[Dict[str, Any]] = []
    if ket := await _pembayaran(path, kunci):
        hasil.append(ket)
    for d in _calon(body, path):
        if ket := await _cari(d["id"]):
            hasil.append({**ket, "batal": ket["batal"] and not batal(d)})
    isi = body if isinstance(body, dict) else {}
    utama = hasil[0] if hasil else {"number": "", "label": "", "link": {}}
    pada = not hasil and isi.get("id") in path.split("/")
    if pada:
        utama = await _cari(isi["id"]) or utama
    return {**utama, "number": utama["number"] or str(isi.get("number") or ""), "at": at, "pada": pada,
            "batal": any(k["batal"] for k in hasil)}


def header(ket: Dict[str, Any]) -> Dict[str, str]:
    """Header ASCII untuk layar (`frontend/src/services/putarUlang.js`)."""
    return {DOC_HEADER: quote(json.dumps(ket, ensure_ascii=False), safe="")} if ket else {}
