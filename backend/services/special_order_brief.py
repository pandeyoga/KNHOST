"""special_order_brief.py — SATU penyusun isi pesanan khusus untuk semua penerimanya (G1-A).

Dulu tiap jalur (permintaan desain, spesifikasi & sample R&D, proofing, revisi, PR/PO, makloon) merangkai isinya sendiri,
sehingga catatan, warna, dan foto hilang di tengah jalan. Kini semuanya memakai `susun_brief`:

  * `susun_brief(od, item)`   → isi terstruktur (catatan berjudul, spesifikasi, warna, jumlah, tenggat, foto);
  * `teks_brief(isi, awalan)` → teksnya untuk kolom brief/catatan;
  * `sebarkan_foto(od_id)`    → foto (termasuk yang menyusul) ke semua dokumen penerima; aman diulang.

Penerima menyimpan potretnya di `order_briefs[]` (sample, PR, PO, order makloon); permintaan desain memakai kolomnya sendiri
(`brief`, `color_targets`, `references`). Foto = RUJUKAN berkas yang sama, bukan salinan. Harga target tidak pernah ikut.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core_utils import now_iso, qty_num_id
from db import db

#: (kunci, judul, untuk orang dalam saja). Isi yang sama persis hanya muncul sekali, di judul yang lebih dulu. Dua kotak di
#: form (G6-A): "Arahan untuk pembuat" tercetak di semua surat ke pemasok/mitra; "Catatan internal" (`notes`, termasuk catatan
#: pesanan lama) tidak pernah.
CATATAN: Tuple[Tuple[str, str, bool], ...] = (
    ("arahan", "Arahan untuk pembuat", False), ("warna_baru", "Catatan warna baru", False), ("spesifikasi", "Catatan spesifikasi", False),
    ("referensi", "Catatan referensi", False), ("item", "Catatan item", False), ("pesanan", "Catatan internal", True))
JENIS_KAIN = {"woven": "Woven (tenun)", "knit": "Knit (rajut)"}
#: Penerima ber-`order_briefs[]` → status yang tidak lagi menerima foto menyusul.
PENERIMA: Dict[str, Tuple[str, ...]] = {
    "md_samples": ("cancelled",), "purchase_requisitions": ("cancelled", "rejected"),
    "purchase_orders": ("cancelled", "rejected"), "makloon_orders": ("cancelled",)}


def label_pesanan(od: Dict[str, Any]) -> str:
    return f"Pesanan khusus {od.get('number')} · {od.get('customer_name', '')}"


# ─── Bagian isi ──────────────────────────────────────────────────────────────
def _catatan(od: Dict[str, Any], item: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    spek = od.get("spec") or {}
    # Pesanan ber-item menyimpan salinan catatan pesanan di `custom_item.notes` → jangan disebut "Catatan item".
    butir = item if item is not None else ({} if od.get("items") else od.get("custom_item") or {})
    sumber = {"arahan": od.get("arahan"), "warna_baru": spek.get("color_new_note"), "spesifikasi": spek.get("notes"),
              "referensi": od.get("reference_notes"), "item": butir.get("notes"), "pesanan": od.get("notes")}
    out: List[Dict[str, Any]] = []
    sudah = set()
    for kunci, judul, internal in CATATAN:
        teks = str(sumber[kunci] or "").strip()
        if teks and teks.casefold() not in sudah:
            sudah.add(teks.casefold())
            out.append({"key": kunci, "label": judul, "text": teks, "internal": internal})
    return out


async def spek_butir(od: Dict[str, Any], item: Dict[str, Any]) -> Dict[str, Any]:
    """Kain satu barang: yang tersimpan di barangnya, lalu kain dasarnya (pesanan lama tidak menyalinnya), lalu spesifikasi
    pesanan (pesanan lama mengisinya sekali untuk semua). Kosong = belum diketahui, tidak ditebak."""
    from services.special_order_items import SIFAT_KAIN, sifat_kain
    umum = od.get("spec") or {}
    induk = {} if all(item.get(k) for k in SIFAT_KAIN) else await sifat_kain(item)
    return {**umum, **{k: item.get(k) or induk.get(k) or umum.get(k) for k in SIFAT_KAIN}}


async def _spesifikasi(od: Dict[str, Any], item: Dict[str, Any]) -> List[Dict[str, str]]:
    spek = await spek_butir(od, item)
    baris = [("Dasar", item.get("source_label")),
             ("Jenis kain", JENIS_KAIN.get(spek.get("fabric_type") or "", spek.get("fabric_type"))),
             ("Gramasi", f"{qty_num_id(spek['gramasi'])} gsm" if spek.get("gramasi") else ""),
             ("Lebar", f"{qty_num_id(spek['lebar'])} cm" if spek.get("lebar") else ""),
             ("SKU usulan", spek.get("sku_hint"))]
    for kunci, nilai in ((od.get("custom_item") or {}).get("specifications") or {}).items():
        baris.append((str(kunci).replace("_", " ").strip().capitalize(), nilai))
    return [{"label": k, "value": str(v).strip()} for k, v in baris if str(v if v is not None else "").strip()]


def baris_warna(sumber: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Warna mentah pada item/spesifikasi pesanan: `color_targets[]`, atau `color_id` tunggal (data & layar lama)."""
    baris = [dict(r) for r in sumber.get("color_targets") or [] if r]
    cid = str(sumber.get("color_id") or "").strip()
    if cid and all((r.get("color_id") or "") != cid for r in baris):
        baris.insert(0, {"color_id": cid})
    return baris


async def _warna(od: Dict[str, Any], item: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Warna item; tanpa warna item → warna spesifikasi pesanan (cadangan pesanan lama, M13)."""
    from services.color_service import warna_target
    out = []
    for r in baris_warna(item) or baris_warna(od.get("spec") or {}):
        try:
            w = await warna_target(r)
        except ValueError:   # warna Pustaka sudah dihapus / data lama: tetap terlihat, tidak hilang diam-diam
            w = {**{k: r.get(k) or "" for k in ("color_id", "code", "hex", "pantone_code", "note")},
                 "name": r.get("name") or "Warna di pesanan tidak ditemukan lagi di Pustaka Warna"}
        if w:
            out.append(w)
    return out


def _foto(od: Dict[str, Any], item_id: str) -> List[Dict[str, Any]]:
    """Foto pesanan + foto milik item itu (tanpa item = semuanya). `path` sama = berkas yang sama."""
    return [{k: f.get(k, "") for k in ("id", "filename", "content_type", "size", "path", "caption", "uploaded_by", "uploaded_at")}
            for f in od.get("references") or [] if not item_id or not f.get("item_id") or f["item_id"] == item_id]


# ─── Penyusun ────────────────────────────────────────────────────────────────
async def susun_brief(od: Dict[str, Any], item: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Isi pesanan khusus untuk satu item (atau seluruh pesanan bila tanpa item / data lama `custom_item`)."""
    butir = item if item is not None else (od.get("custom_item") or {})
    return {
        "special_order_id": od["id"], "special_order_number": od.get("number", ""),
        "special_order_item_id": (item or {}).get("id", ""), "line_no": (item or {}).get("line_no") or 0,
        "customer_name": od.get("customer_name", ""),
        "title": butir.get("description") or od.get("title") or "",
        "notes": _catatan(od, item), "specs": await _spesifikasi(od, butir), "colors": await _warna(od, butir),
        "quantity": butir.get("quantity") or 0, "unit": butir.get("unit") or "meter",
        "target_date": str(od.get("expected_delivery") or "")[:10],
        "references": _foto(od, (item or {}).get("id", "")),
    }


def teks_warna(w: Dict[str, Any]) -> str:
    nama = " ".join(x for x in (w.get("code"), w.get("name")) if x)
    pantone = w.get("pantone_code") or ""
    rinci = [f"Pantone {pantone}" if pantone and pantone != w.get("name") else "",
             w.get("hex") if w.get("hex") != w.get("name") else "", w.get("note")]
    return " · ".join(x for x in [nama, *rinci] if x)


def _baris_catatan(c: Dict[str, Any]) -> str:
    return f"{c['label']}: {c['text']}"


def teks_brief(isi: Dict[str, Any], awalan: str = "") -> str:
    """Teks isi: baris pertama = ringkas (dipakai juga sebagai judul), lalu satu baris per hal."""
    from services.pdf_resolvers import fmt_date
    kepala = f"Pesanan khusus {isi['special_order_number']} · {isi['customer_name']}"
    if isi.get("line_no"):
        kepala += f" · item {isi['line_no']}"
    if isi.get("title"):
        kepala += f": {isi['title']}"
    baris = [" ".join(x for x in (awalan.strip(), kepala) if x)]
    if isi["specs"]:
        baris.append("Spesifikasi — " + "; ".join(f"{s['label']}: {s['value']}" for s in isi["specs"]))
    if isi["colors"]:
        baris.append("Warna: " + "; ".join(teks_warna(w) for w in isi["colors"]))
    if isi["quantity"]:
        baris.append(f"Jumlah: {qty_num_id(isi['quantity'])} {isi['unit']}")
    if isi["target_date"]:
        baris.append(f"Tenggat kirim ke pelanggan: {fmt_date(isi['target_date'])}")
    baris += [_baris_catatan(c) for c in isi["notes"]]
    return "\n".join(baris)


def teks_untuk_supplier(dok: Dict[str, Any], kolom: str = "brief") -> str:
    """Teks brief tanpa catatan yang hanya untuk orang dalam (dipakai surat yang keluar ke supplier)."""
    teks = dok.get(kolom) or ""
    for b in dok.get("order_briefs") or []:
        for c in b.get("notes") or []:
            if c.get("internal"):
                teks = teks.replace("\n" + _baris_catatan(c), "")
    return teks


def arahan_untuk_pemasok(dok: Dict[str, Any]) -> str:
    """Arahan pembuat dari pesanan khusus yang dibawa PO / SPK makloon, untuk dicetak. Beberapa pesanan dengan arahan berbeda
    disebut nomor dan barangnya."""
    baris = [(c["text"], b) for b in dok.get("order_briefs") or [] for c in b.get("notes") or [] if c.get("key") == "arahan"]
    if len({t for t, _b in baris}) <= 1:
        return f"Arahan untuk pembuat: {baris[0][0]}" if baris else ""
    return "\n".join(f"Arahan untuk pembuat ({b.get('special_order_number', '')} · {b.get('title', '')}): {t}" for t, b in baris)


# ─── Foto ke penerima ────────────────────────────────────────────────────────
async def sebarkan_foto(od_id: str, actor: Optional[Dict[str, Any]] = None) -> None:
    """Pastikan semua dokumen turunan pesanan ini memuat fotonya. Aman diulang (dicocokkan lewat id foto)."""
    od = await db.special_orders.find_one({"id": od_id}, {"_id": 0, "id": 1, "references": 1})
    if not od or not od.get("references"):
        return
    from services import design_request_service as dreq
    async for d in db.design_requests.find({"special_order_id": od_id}, {"_id": 0, "id": 1, "special_order_item_id": 1}):
        await dreq.tempel_referensi(d["id"], _foto(od, d.get("special_order_item_id") or ""), actor or {})
    for kol, mati in PENERIMA.items():
        async for dok in db[kol].find({"order_briefs.special_order_id": od_id, "status": {"$nin": list(mati)}},
                                      {"_id": 0, "id": 1, "order_briefs": 1}):
            for i, b in enumerate(dok["order_briefs"]):
                if b.get("special_order_id") != od_id:
                    continue
                ada = {f.get("id") for f in b.get("references") or []}
                for f in _foto(od, b.get("special_order_item_id") or ""):
                    if f["id"] not in ada:
                        await db[kol].update_one(
                            {"id": dok["id"], f"order_briefs.{i}.references.id": {"$ne": f["id"]}},
                            {"$push": {f"order_briefs.{i}.references": f}, "$set": {"updated_at": now_iso()}})


async def berkas_pesanan(dok: Dict[str, Any], file_id: str) -> Tuple[bytes, str]:
    """Isi satu foto pesanan yang menempel di dokumen penerima (pemanggil sudah memeriksa izin & badan usahanya)."""
    from services import storage_service as storage
    f = next((f for b in dok.get("order_briefs") or [] for f in b.get("references") or [] if f.get("id") == file_id), None)
    if not f:
        raise FileNotFoundError("Foto pesanan tidak ditemukan.")
    data, tipe = await storage.get_object(f["path"])
    return data, f.get("content_type") or tipe


async def jawab_foto(dok: Dict[str, Any], file_id: str):
    """Jawaban HTTP satu foto pesanan untuk layar penerima; tidak ada → 404 berkalimat."""
    from fastapi import HTTPException
    from fastapi.responses import Response
    try:
        data, tipe = await berkas_pesanan(dok, file_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Foto pesanan tidak ditemukan.") from exc
    return Response(content=data, media_type=tipe, headers={"Cache-Control": "private, max-age=300"})


async def isi_dari_pr(pr_id: str) -> List[Dict[str, Any]]:
    """Isi pesanan khusus yang dibawa PR → diteruskan ke PO / order makloon yang lahir darinya."""
    pr = await db.purchase_requisitions.find_one({"id": pr_id}, {"_id": 0, "order_briefs": 1}) if pr_id else None
    return list((pr or {}).get("order_briefs") or [])
