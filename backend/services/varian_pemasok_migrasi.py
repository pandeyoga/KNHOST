"""VP-2 (U01, V3; `docs/gelombang-besar/SPEK_VARIAN_PEMASOK.md` §1.6–§1.8) — memindahkan artikel yang SUDAH ADA ke bentuk "pemasok di
varian". Kode varian, label, tag, stok, harga pokok, nomor dokumen, dan jurnal tidak disentuh; `product_id` tidak berganti.

  langkah 0  `susun_rencana` / `tulis_rencana`   hanya membaca: artikel, varian, pemasok kembar antar-PT, barang campur, artikel mirip, masalah
  langkah A  isian pemasok di varian             `variant_options.supplier`, `variant_key`, `versi_pemasok`, `kelompok_jual`, `pemasok[]`
  langkah B  kode artikel pendek                 `CT-WV26000004-L-GST` → `CT-WV26000004`; yang panjang masuk `kode_lama[]`; salinan kodenya ikut
  dibalik    `balikkan`, `balikkan_semua`        A dan B, selama belum ada varian dari pemasok kedua di artikel itu. Yang sudah diganti orang
                                                 sesudah pemindahan dibiarkan dan disebut (`dibiarkan`), tidak ditimpa nilai lamanya

Satu artikel dikerjakan di dalam kuncinya sendiri. Niatnya tersimpan di kunci itu, jadi server yang mati di tengah meninggalkan artikel
terkunci dan pekerjaannya diteruskan penyapu (`niat.PELANJUT_KUNCI`) atau jalan ulang alat ini. Setiap langkah aman diulang: yang sudah
ditulis dilewati. Nilai sebelumnya disimpan di koleksi `pindah_pemasok` SEBELUM dokumennya ditulis, dan dihapus sesudah dibalik; dokumen
barang dan artikelnya sendiri tidak memuat jejak apa pun.

INV-VP-02 — stok dan nilai satu artikel sama persis sebelum dan sesudah dipindahkan (`hitungan`). Beda satu saja: artikel itu dikembalikan
(`BedaHitungan`), begitu juga artikel yang tidak rapi (`TidakRapi`); yang lain tetap jalan. Seluruh data dihitung sekali di awal dan sekali di
akhir: yang berubah selagi alat berjalan adalah pekerjaan orang lain, jadi disebut (`berubah_di_luar`), bukan alasan mengembalikan artikel
yang hitungannya sendiri sama.

Kain yang mirip (CERUTY, CERUTY ULTRAFINE L, CERUTY UL) hanya DIDAFTAR (V3): MD yang memutuskan, tidak ada yang digabung di sini.
Menjalankannya di data nyata hanya atas perintah pemilik, sesudah cadangan. Alat: `scripts/varian_pemasok.py`.
"""
from __future__ import annotations

import copy
import hashlib
import json
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from core_utils import new_id, now_iso
from db import db
from services import atomic_claim as saga
from services import catalog_rules
from services import kode_migrasi_service as kms
from services import kode_produk_service as kps
from services import varian_pemasok_service as vps

AKSI, AKSI_BALIK = "pindah_pemasok_varian", "pindah_pemasok_varian_balik"
#: Nilai sebelum dipindahkan, satu dokumen per artikel dan per varian: artikel `{id, artikel, A: {at, sebelum, sesudah, selesai}, B: {…, kode}}`,
#: varian `{id, artikel, sebelum, sesudah}`. `isian` = yang ditulis atau dibuang; yang dibuang tidak ada di `sesudah`.
JEJAK = "pindah_pemasok"
ALASAN = "U01: satu kain satu artikel, pemasok berbeda menjadi varian berbeda. Kode varian, label, dan stok tidak berubah"

#: Isian yang ditulis tiap langkah; hanya ini yang dikembalikan saat dibalik.
ISIAN_VARIAN = ("variant_options", "variant_attrs", "variant_label", "variant_key", "supplier_id", "supplier", "origin", "nomor_warna",
                "versi_pemasok", "kelompok_jual", "pemasok_campur", "updated_at")
ISIAN_A = ("pemasok", "updated_at")
ISIAN_B = ("sku_prefix", "kode_baru", "kode_lama", "supplier_id", "supplier", "origin", "updated_at")

#: kode → (arti, cara menyelesaikan): lembar "Masalah" dan "Petunjuk".
MASALAH: Dict[str, Tuple[str, str]] = {
    "PEMASOK_HILANG": ("Pemasok artikel tidak ada di master Pemasok.", "Pilih pemasok yang benar atau kembalikan barisnya di master Pemasok, lalu ulangi rencana."),
    "KODE_SINGKAT_BEDA": ("Kode singkat pemasok di master berbeda dengan yang tertulis di kode artikel.",
                          "Kode artikel yang benar. Samakan kode singkat di master Pemasok, lalu ulangi rencana."),
    "ASAL_BEDA": ("Asal artikel (Lokal/Impor) berbeda dengan huruf asal di kodenya.", "Perbaiki asal artikelnya, lalu ulangi rencana."),
    "KODE_VARIAN_LAIN": ("Ada varian yang kodenya bukan kode artikel ini.", "Rapikan variannya di Induk & Varian dulu."),
    "PEMASOK_VARIAN_LAIN": ("Ada varian yang tercatat milik pemasok lain dari artikelnya.", "Periksa pemasok varian itu dulu; kodenya memuat pemasok artikel."),
    "WARNA_GANDA": ("Satu nomor warna dipakai dua warna, atau satu warna punya dua nomor.", "Rapikan variannya dulu; nomor warna tidak ditebak."),
    "VARIAN_GANDA": ("Dua varian berwarna dan bermutu sama.", "Nonaktifkan atau gabungkan yang ganda dulu."),
    "VARIAN_TIDAK_COCOK": ("Pilihan varian tidak cocok dengan pilihan di artikelnya.", "Perbaiki pilihannya di Induk & Varian dulu."),
    "KODE_PENDEK_DIPAKAI": ("Kode pendek yang akan dipakai sudah milik artikel lain.", "Laporkan ke tim aplikasi; nomor artikel seharusnya tidak kembar."),
    "KODE_PENDEK_BENTROK": ("Dua artikel bernomor sama dari pemasok berbeda: keduanya akan memendek menjadi kode yang sama.",
                            "Keduanya dilewati. Bila kainnya sama, itu satu artikel dengan dua pemasok: putuskan bersama MD. Bila beda, laporkan ke tim aplikasi."),
    "TIDAK_RAPI": ("Isi artikel atau variannya tidak cocok dengan kodenya.", "Rapikan yang disebut di Induk & Varian dulu, lalu ulangi rencana."),
    "SEDANG_DIUBAH": ("Artikelnya sedang diubah orang di aplikasi.", "Ulangi beberapa menit lagi."),
}


class BedaHitungan(RuntimeError):
    """INV-VP-02 — stok, nilai, atau nomor berubah selama pemindahan. Yang sudah ditulis sudah dibalik."""


class TidakRapi(ValueError):
    """Isi artikel ini sendiri yang bermasalah, bukan stoknya. Yang sempat ditulis sudah dibalik; artikel lain tidak terpengaruh."""


class SedangDipegang(ValueError):
    """Artikelnya dikunci: alat ini berhenti di tengah, atau orang sedang mengubahnya. Tidak ada yang ditulis."""


# ─── INV-VP-02: hitungan stok, nilai, dan nomor ──────────────────────────────────────────────────────────────────────

def _sidik(baris: List[Any]) -> str:
    return hashlib.sha256(json.dumps(baris, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:16]


async def _sidik_koleksi(koleksi: str, kolom: Tuple[str, ...], saring: Optional[Dict[str, Any]] = None) -> Tuple[int, str]:
    rows = [[d.get(k) for k in kolom] async for d in db[koleksi].find(saring or {}, {"_id": 0, **{k: 1 for k in kolom}})]
    return len(rows), _sidik(sorted(rows, key=lambda r: json.dumps(r, default=str)))


async def hitungan(product_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Yang wajib sama persis sebelum dan sesudah. `product_ids` = hanya barang itu (per artikel; tanpa jurnal dan nomor dokumen,
    yang tidak tercatat per barang)."""
    saring = {} if product_ids is None else {"product_id": {"$in": product_ids}}
    out: Dict[str, Any] = {}
    stok: Dict[str, List[float]] = defaultdict(lambda: [0, 0.0, 0.0])
    nilai: Dict[str, float] = defaultdict(float)
    async for r in db.inventory_rolls.find(saring, {"_id": 0, "product_id": 1, "owner_entity_id": 1, "warehouse_id": 1, "status": 1,
                                                   "length_remaining": 1, "length_initial": 1, "unit_cost": 1}):
        s = stok[f"{r.get('product_id')}|{r.get('owner_entity_id')}|{r.get('warehouse_id')}|{r.get('status')}"]
        sisa = float(r.get("length_remaining") or 0)
        s[0], s[1], s[2] = s[0] + 1, s[1] + sisa, s[2] + float(r.get("length_initial") or 0)
        nilai[str(r.get("owner_entity_id"))] += sisa * float(r.get("unit_cost") or 0)
    out["roll per barang, PT, gudang"] = {k: [v[0], round(v[1], 4), round(v[2], 4)] for k, v in sorted(stok.items())}
    out["nilai roll per PT"] = {k: round(v, 2) for k, v in sorted(nilai.items())}
    for nama, koleksi, kolom in (("saldo stok", "inventory_balances", ("product_id", "warehouse_id", "owner_entity_id", "on_hand_qty", "available_qty",
                                                                     "reserved_qty", "quantity")),
                                 ("roll dan labelnya", "inventory_rolls", ("id", "roll_no", "product_id", "lot_id", "sku", "product_name", "label_cetak_ulang")),
                                 ("mutasi stok", "inventory_movements", ("id", "product_id", "quantity", "movement_type")),
                                 ("tag RFID", "rfid_tags", ("id", "epc", "roll_id", "product_id", "sku", "product_name")),
                                 ("lot", "inventory_lots", ("id", "lot_number", "product_id", "sku"))):
        n, sidik = await _sidik_koleksi(koleksi, kolom, saring)
        out[f"jumlah {nama}"], out[f"isi {nama}"] = n, sidik
    n, sidik = await _sidik_koleksi("products", ("id", "sku", "name", "price", "harga_pokok"),
                                    {} if product_ids is None else {"id": {"$in": product_ids}})
    out["jumlah barang"], out["kode, nama, dan harga barang"] = n, sidik
    if product_ids is None:
        out.update(await _hitungan_umum())
    return out


async def _hitungan_umum() -> Dict[str, Any]:
    from indexes import UNIQUE_DOC_NUMBER_FIELDS
    out: Dict[str, Any] = {}
    saldo: Dict[str, float] = defaultdict(float)
    async for j in db.journal_entries.find({"status": {"$nin": ["draft", "void", "cancelled"]}}, {"_id": 0, "entity_id": 1, "lines": 1}):
        for b in j.get("lines") or []:
            saldo[f"{j.get('entity_id')}|{b.get('account_code')}"] += float(b.get("debit") or 0) - float(b.get("credit") or 0)
    out["saldo akun buku besar"] = {k: round(v, 2) for k, v in sorted(saldo.items())}
    n, sidik = await _sidik_koleksi("journal_entries", ("id", "number", "status", "total_debit"))
    out["jumlah jurnal"], out["isi jurnal"] = n, sidik
    n, sidik = await _sidik_koleksi("roll_label_prints", ("roll_id", "at"))
    out["jumlah label tercetak"], out["isi label tercetak"] = n, sidik
    label = sorted([[j.get("id"), [((i.get("label") or {}).get("sku"), i.get("status")) for i in j.get("items") or []]]
                    async for j in db.rfid_print_jobs.find({}, {"_id": 0, "id": 1, "items.label.sku": 1, "items.status": 1})], key=str)
    out["kode di antrean cetak"] = _sidik(label)
    for koleksi, kolom in UNIQUE_DOC_NUMBER_FIELDS:
        n, sidik = await _sidik_koleksi(koleksi, ("id", kolom))
        out[f"nomor {koleksi}"] = [n, sidik]
    return out


def bandingkan(sebelum: Dict[str, Any], sesudah: Dict[str, Any]) -> List[str]:
    """[] = sama persis; selain itu apa yang beda, dalam kalimat. Yang menyebut barang dan jumlahnya lebih dulu."""
    out = []
    for k in sorted(set(sebelum) | set(sesudah), key=lambda k: (not isinstance(sebelum.get(k, sesudah.get(k)), dict), k)):
        a, b = sebelum.get(k), sesudah.get(k)
        if a == b:
            continue
        if isinstance(a, dict) and isinstance(b, dict):
            beda = [f"{x}: {a.get(x)} → {b.get(x)}" for x in sorted(set(a) | set(b)) if a.get(x) != b.get(x)]
            out.append(f"{k} ({len(beda)}): " + "; ".join(beda[:5]))
        elif isinstance(a, list) and isinstance(b, list):   # [jumlah, sidik]
            out.append(f"{k}: {a[0]} → {b[0]} dokumen" if a[0] != b[0] else f"{k}: ada yang berubah")
        elif isinstance(a, str) and isinstance(b, str):   # sidik isi, bukan untuk dibaca orang
            out.append(f"{k}: berubah")
        else:
            out.append(f"{k}: {a} → {b}")
    return out


# ─── langkah 0: rencana (hanya membaca) ──────────────────────────────────────────────────────────────────────────────

class _Master:
    def __init__(self, sups: List[Dict[str, Any]], artikel: List[Dict[str, Any]], pembelian: Dict[str, Set[str]]) -> None:
        self.sup = {s["id"]: s for s in sups}
        self.kode_master = {kps.identitas_pemasok(s): s["kode_singkat"] for s in sups if s.get("kode_singkat")}
        self.pendek: Dict[str, List[Dict[str, Any]]] = defaultdict(list)   # kode pendek → semua artikel yang memakai atau akan memakainya
        for t in artikel:
            if tahap(t) != "lama":
                self.pendek[kps.artikel_pendek(kps.kode_baku(t["sku_prefix"]))].append(t)
        self.pembelian = pembelian           # id barang → identitas pemasok yang pernah menjualnya


async def _pembelian(sups: List[Dict[str, Any]], product_ids: Optional[List[str]] = None) -> Dict[str, Set[str]]:
    """Dari pemasok mana saja satu barang pernah dibeli atau datang: PO yang sah dan Barang Masuk Manual yang terposting."""
    peta = {s["id"]: s for s in sups}
    nama: Dict[str, Set[str]] = defaultdict(set)
    for s in sups:
        nama[_nama_usaha(s.get("name"))].add(kps.identitas_pemasok(s))
    out: Dict[str, Set[str]] = defaultdict(set)
    saring = {} if product_ids is None else {"$in": product_ids}

    def catat(sid: Any, teks: Any, baris: Any) -> None:
        ident = kps.identitas_dari_id(str(sid), peta) if sid else ""
        if not ident:   # dokumen lama yang pemasoknya diketik: hanya bila namanya menunjuk tepat satu perusahaan
            kena = nama.get(_nama_usaha(teks)) or set()
            ident = next(iter(kena)) if len(kena) == 1 else f"nama:{_nama_usaha(teks)}" if _nama_usaha(teks) else ""
        for b in baris or []:
            if ident and b.get("product_id"):
                out[b["product_id"]].add(ident)

    q = {"status": {"$nin": ["cancelled", "rejected", "draft"]}, **({"items.product_id": saring} if saring else {})}
    async for po in db.purchase_orders.find(q, {"_id": 0, "supplier_id": 1, "supplier": 1, "supplier_name": 1, "items.product_id": 1}):
        catat(po.get("supplier_id"), po.get("supplier_name") or po.get("supplier"), po.get("items"))
    q = {"status": "posted", **({"lines.product_id": saring} if saring else {})}
    async for m in db.manual_receipts.find(q, {"_id": 0, "supplier_id": 1, "supplier_name": 1, "lines.product_id": 1}):
        catat(m.get("supplier_id"), m.get("supplier_name"), m.get("lines"))
    return out


def _pemasok_lain(idents: Set[str], identitas: Any, nama: Any) -> Set[str]:
    """Yang bukan pemasok ini; nama ketikan yang sama dengan nama pemasok ini bukan pemasok lain."""
    return idents - {str(identitas or ""), f"nama:{_nama_usaha(nama)}"}


async def _muat_master(product_ids: Optional[List[str]] = None) -> _Master:
    sups = [s async for s in db.suppliers.find({}, {**kps._PROJ_IDENTITAS, "npwp": 1, "code": 1})]
    artikel = [t async for t in db.product_templates.find({}, {"_id": 0, "id": 1, "sku_prefix": 1, "name": 1, "pemasok": 1, "axes": 1})]
    return _Master(sups, artikel, await _pembelian(sups, product_ids))


def tahap(tpl: Dict[str, Any]) -> str:
    """"lama" (kode format lama, tidak disentuh) · "panjang" (belum dipindahkan) · "A" (isian pemasok sudah, kode masih panjang) · "B"
    (selesai, atau memang lahir berkode pendek). Penulisan yang tidak rapi (spasi, huruf kecil) tetap dikenali supaya disebut di rencana."""
    d = kps.urai_kode(kps.kode_baku(tpl.get("sku_prefix")))
    if not d or d["warna"]:
        return "lama"
    if not d["asal"]:
        return "B"
    return "A" if catalog_rules.pemasok_di_varian(tpl) else "panjang"


def _susun(tpl: Dict[str, Any], anak: List[Dict[str, Any]], m: _Master) -> Dict[str, Any]:
    """Isian yang akan ditulis untuk satu artikel, dan apa yang menghalanginya. Tidak membaca atau menulis database."""
    baku = kps.kode_baku(tpl["sku_prefix"])
    d = kps.urai_kode(baku) or {}
    out: Dict[str, Any] = {"id": tpl["id"], "nama": tpl.get("name") or "", "kode": tpl["sku_prefix"], "kode_pendek": kps.artikel_pendek(baku),
                           "tahap": tahap(tpl), "status": tpl.get("status") or "", "masalah": [], "ket": [], "varian": []}

    def masalah(kode: str, ket: str) -> None:
        if kode not in out["masalah"]:
            out["masalah"].append(kode)
        out["ket"].append(ket)

    if out["tahap"] != "B" and tpl["sku_prefix"] != baku:
        masalah("TIDAK_RAPI", f"kode artikelnya {tpl['sku_prefix']!r} memuat spasi atau huruf kecil")
    if out["tahap"] in ("A", "B"):
        e = (tpl["pemasok"] or [{}])[0]
    else:
        sid = str(tpl.get("supplier_id") or "")
        sup = m.sup.get(sid)
        if not sup:
            masalah("PEMASOK_HILANG", f"pemasok {tpl.get('supplier') or sid or '-'} tidak ada di master")
        elif str(sup.get("kode_singkat") or "") != d["sup"]:
            masalah("KODE_SINGKAT_BEDA", f"kode artikel {d['sup']}, master {sup.get('kode_singkat') or '(kosong)'}")
        asal = {"L": "lokal", "I": "impor"}[d["asal"]]
        if tpl.get("origin") and tpl["origin"] != asal:
            masalah("ASAL_BEDA", f"asal artikel {tpl['origin']}, kode {d['asal']}")
        e = {"identitas": kps.identitas_pemasok(sup) or sid, "supplier_id": sid, "nama": (sup or {}).get("name") or tpl.get("supplier") or sid,
             "kode": d["sup"], "asal": asal, "nomor": 1, "awalan": tpl["sku_prefix"], "sejak": tpl.get("created_at") or now_iso()}
    out["entri"] = e
    kembar = [t for t in m.pendek.get(out["kode_pendek"], []) if t["id"] != tpl["id"]]
    if out["tahap"] != "B" and kembar:
        siapa = ", ".join(f"{t.get('name') or t['id']} ({t['sku_prefix']})" for t in kembar)
        if any(tahap(t) == "B" for t in kembar):
            masalah("KODE_PENDEK_DIPAKAI", f"{out['kode_pendek']} sudah dipakai {siapa}")
        else:
            masalah("KODE_PENDEK_BENTROK", f"{out['kode_pendek']} juga akan menjadi kode {siapa}")
    calon = {**tpl, "pemasok": [e]}
    warna_nomor: Dict[str, Set[int]] = defaultdict(set)
    kunci: Dict[str, str] = {}
    for p in sorted(anak, key=lambda x: str(x.get("sku") or "")):
        v: Dict[str, Any] = {"id": p["id"], "sku": p.get("sku") or "", "warna": p.get("color") or "", "mutu": str(p.get("grade") or "A"), "sudah": bool(
            vps.identitas_varian(p)), "campur": sorted(_pemasok_lain(m.pembelian.get(p["id"], set()), e.get("identitas"), e.get("nama"))), "ubah": {}}
        out["varian"].append(v)
        if out["tahap"] == "B":   # selesai, atau memang lahir berkode pendek (boleh dari beberapa pemasok): tidak ada yang ditulis
            continue
        dv = kps.urai_kode(kps.kode_baku(v["sku"]))
        if not dv or not dv["warna"] or kps.awalan_varian(kps.kode_baku(v["sku"])) != baku:
            masalah("KODE_VARIAN_LAIN", f"{v['sku'] or p['id']} bukan kode artikel {out['kode']}")
            continue
        if v["sudah"]:
            kunci[str(p.get("variant_key"))] = v["sku"]
            continue
        if p.get("supplier_id") and kps.identitas_dari_id(p["supplier_id"], m.sup) != e.get("identitas"):
            masalah("PEMASOK_VARIAN_LAIN", f"{v['sku']} tercatat milik {(m.sup.get(p['supplier_id']) or {}).get('name') or p.get('supplier')}")
            continue
        q = copy.deepcopy(p)
        q["variant_options"] = {**(q.get("variant_options") or {}), vps.SUMBU_PEMASOK: e.get("identitas")}
        try:
            catalog_rules.combination(calon, q)
        except ValueError as exc:
            masalah("VARIAN_TIDAK_COCOK", f"{v['sku']}: {exc}")
            continue
        nomor = int(dv["warna"])
        warna_nomor[str(q["variant_options"].get("color") or "")].add(nomor)
        if q["variant_key"] in kunci:
            masalah("VARIAN_GANDA", f"{v['sku']} dan {kunci[q['variant_key']]}")
        kunci[q["variant_key"]] = v["sku"]
        v["ubah"] = {**{k: q[k] for k in ("variant_options", "variant_attrs", "variant_label", "variant_key")}, "supplier_id": e.get("supplier_id"),
                     "supplier": e.get("nama"), "origin": e.get("asal"), "nomor_warna": nomor, "versi_pemasok": e.get("nomor"),
                     "kelompok_jual": vps.susun_kelompok(tpl["id"], nomor), **({"pemasok_campur": True} if v["campur"] else {})}
    for w, n in warna_nomor.items():
        if len(n) > 1:
            masalah("WARNA_GANDA", f"warna {w} bernomor {', '.join(f'{x:03d}' for x in sorted(n))}")
    dipakai = [x for n in warna_nomor.values() for x in n]
    for x in sorted({x for x in dipakai if dipakai.count(x) > 1}):
        masalah("WARNA_GANDA", f"nomor {x:03d} dipakai {', '.join(sorted(w for w, n in warna_nomor.items() if x in n))}")
    if out["tahap"] != "B" and not out["masalah"]:   # hasilnya diperiksa dengan aturan yang sama sebelum satu pun ditulis
        ubah = {v["id"]: v["ubah"] for v in out["varian"]}
        for ket in vps.periksa_artikel({**calon, "sku_prefix": tpl["sku_prefix"], "kode_baru": True}, [{**p, **ubah.get(p["id"], {})} for p in anak], m.kode_master):
            masalah("TIDAK_RAPI", ket)
    return out


_nama_usaha = kps.nama_usaha_baku


def _pemasok_kembar(sups: List[Dict[str, Any]], dipakai: Set[str], pt: Dict[str, str]) -> List[Dict[str, Any]]:
    """Perusahaan yang sama di buku beberapa PT (nama atau NPWP sama) yang belum beridentitas satu: tanpa disatukan, barangnya
    menjadi dua varian berkode berbeda (§0 nomor 5). Hanya didaftar; penyatuannya `kode_produk_service.satukan_identitas`."""
    grup: Dict[str, Dict[str, Dict[str, Any]]] = defaultdict(dict)
    for s in sups:
        if s.get("group_entity_id"):
            continue
        npwp = kps.npwp_baku(s.get("npwp"))
        for k in {f"nama {_nama_usaha(s.get('name'))}" if _nama_usaha(s.get("name")) else "", f"NPWP {npwp}" if npwp else ""} - {""}:
            grup[k][s["id"]] = s
    out, sudah = [], set()
    for sebab, anggota in sorted(grup.items()):
        ident = {kps.identitas_pemasok(s) for s in anggota.values()}
        kunci = tuple(sorted(anggota))
        if len(ident) < 2 or len({s.get("entity_id") for s in anggota.values()}) < 2 or kunci in sudah:
            continue
        sudah.add(kunci)
        for s in sorted(anggota.values(), key=lambda s: (s["id"] not in dipakai, str(s["id"]))):
            out.append({"kelompok": sebab, "id": s["id"], "nama": s.get("name") or "", "pt": pt.get(str(s.get("entity_id")), str(s.get("entity_id") or "")),
                        "kode_singkat": s.get("kode_singkat") or "", "npwp": s.get("npwp") or "", "kodenya_sudah_dipakai": "ya" if s["id"] in dipakai else "",
                        "catatan": "kedua kodenya sudah dipakai, tidak bisa disatukan" if len(dipakai & set(anggota)) > 1 else ""})
    return out


_BUANG_NAMA = {"KAIN", "FABRIC", "L", "THE"}


def _artikel_mirip(tpls: List[Dict[str, Any]], pemasok: Dict[str, str]) -> List[Dict[str, Any]]:
    """V3 — calon kain yang sama tetapi tercatat sebagai beberapa artikel: jenis, tahap, dan satuannya sama, dan nama yang satu termuat di
    nama yang lain atau hampir sama. Mirip bukan bukti: kolom putusannya kosong untuk MD."""
    out = []
    kata = {t["id"]: [k for k in _nama_usaha(t.get("name")).split() if k not in _BUANG_NAMA] for t in tpls}
    urut = sorted(tpls, key=lambda t: (str(t.get("name") or ""), t["id"]))
    for i, a in enumerate(urut):
        for b in urut[i + 1:]:
            if any((a.get(k) or "") != (b.get(k) or "") for k in ("fabric_type", "stage", "base_unit")) or not kata[a["id"]] or not kata[b["id"]]:
                continue
            ka, kb = kata[a["id"]], kata[b["id"]]
            mirip = SequenceMatcher(None, " ".join(ka), " ".join(kb)).ratio()
            termuat = set(ka) <= set(kb) or set(kb) <= set(ka)
            if mirip < 0.86 and not (termuat and len(ka[0]) >= 4 and ka[0] == kb[0]):
                continue
            out.append({"artikel_1": a.get("name") or "", "kode_1": a.get("sku_prefix") or "", "pemasok_1": pemasok.get(a["id"], ""), "id_1": a["id"],
                        "artikel_2": b.get("name") or "", "kode_2": b.get("sku_prefix") or "", "pemasok_2": pemasok.get(b["id"], ""), "id_2": b["id"],
                        "kemiripan_persen": round(mirip * 100), "putusan_md": ""})
    return sorted(out, key=lambda x: -x["kemiripan_persen"])


async def susun_rencana(artikel_ids: Optional[List[str]] = None, m: Optional[_Master] = None) -> Dict[str, Any]:
    """Langkah 0. Hanya membaca."""
    m = m or await _muat_master()
    tpls = [t async for t in db.product_templates.find({} if artikel_ids is None else {"id": {"$in": artikel_ids}}, {"_id": 0})]
    anak: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    async for p in db.products.find({} if artikel_ids is None else {"template_id": {"$in": artikel_ids}}, {"_id": 0}):
        anak[str(p.get("template_id") or "")].append(p)
    pt = {e["id"]: e.get("short_name") or e["id"] async for e in db.business_entities.find({}, {"_id": 0, "id": 1, "short_name": 1})}
    roll = {r["_id"]: r["n"] for r in await db.inventory_rolls.aggregate([
        {"$match": {"length_remaining": {"$gt": 0}}}, {"$group": {"_id": "$product_id", "n": {"$sum": 1}}}]).to_list(None)}
    artikel, lama, dipakai = [], [], set()
    for t in sorted(tpls, key=lambda t: (str(t.get("sku_prefix") or ""), t["id"])):
        if tahap(t) == "lama":
            lama.append({"nama": t.get("name") or "", "kode": t.get("sku_prefix") or "", "pt": pt.get(str(t.get("pt_pendaftar")), str(t.get("pt_pendaftar") or "")),
                         "status": t.get("status") or "", "id": t["id"]})
            continue
        a = _susun(t, anak.get(t["id"], []), m)
        if t.get(saga.LOCK) and (t[saga.LOCK].get("action") not in (AKSI, AKSI_BALIK)):
            a["masalah"].append("SEDANG_DIUBAH")
            a["ket"].append(f"sedang diubah {t[saga.LOCK].get('by') or 'orang'} di aplikasi; ulangi beberapa menit lagi")
        a.update(pt=pt.get(str(t.get("pt_pendaftar")), str(t.get("pt_pendaftar") or "")), jumlah_roll=sum(roll.get(v["id"], 0) for v in a["varian"]),
                 terhenti=(t.get(saga.LOCK) or {}).get("action") in (AKSI, AKSI_BALIK))
        for v in a["varian"]:
            v["jumlah_roll"] = roll.get(v["id"], 0)
        dipakai |= {e["supplier_id"] for e in [a["entri"], *(t.get("pemasok") or [])] if e.get("supplier_id")}
        artikel.append(a)
    nama = {i: s.get("name") or i for i, s in m.sup.items()}
    sebut = lambda ident: next((nama[s["id"]] for s in m.sup.values() if kps.identitas_pemasok(s) == ident), ident.removeprefix("nama:"))  # noqa: E731
    semua = {p["id"]: p for daftar in anak.values() for p in daftar}
    campur = []
    for pid, idents in sorted(m.pembelian.items()):
        p = semua.get(pid)
        if not p:
            continue
        milik = vps.identitas_varian(p) or kps.identitas_dari_id(str(p.get("supplier_id") or ""), m.sup)
        if _pemasok_lain(idents, milik, p.get("supplier")) if milik else len(idents) > 1:
            campur.append({"kode": p.get("sku") or "", "nama": p.get("name") or "", "pemasok_tertulis": p.get("supplier") or "",
                           "pernah_dari": ", ".join(sorted(sebut(i) for i in idents)), "jumlah_roll": roll.get(pid, 0), "id": pid})
    aktif = [t for t in tpls if (t.get("status") or "active") == "active"]
    siap = [a for a in artikel if a["tahap"] in ("panjang", "A") and not a["masalah"]]
    return {"dibuat": now_iso(), "database": db.name, "artikel": artikel, "format_lama": lama, "campur": campur,
            "pemasok_kembar": _pemasok_kembar(list(m.sup.values()), dipakai, pt),
            "artikel_mirip": _artikel_mirip(aktif, {t["id"]: t.get("supplier") or ", ".join(e.get("nama") or "" for e in t.get("pemasok") or []) for t in aktif}),
            "ringkasan": {"artikel_kode_baru": len(artikel), "siap_dipindahkan": len(siap), "varian_siap": sum(len(a["varian"]) for a in siap),
                          "roll_di_dalamnya": sum(a["jumlah_roll"] for a in siap), "sudah_selesai": sum(a["tahap"] == "B" for a in artikel),
                          "bermasalah": sum(bool(a["masalah"]) for a in artikel), "terhenti": sum(a["terhenti"] for a in artikel),
                          "artikel_kode_format_lama": len(lama), "barang_campur": len(campur)}}


LEMBAR = {
    "Artikel": (("nama", "Artikel", 30), ("kode", "Kode sekarang", 24), ("kode_pendek", "Menjadi", 20), ("pt", "PT", 16), ("pemasok", "Pemasok", 26),
                ("tahap", "Keadaan", 26), ("jumlah_varian", "Varian", 8), ("jumlah_roll", "Roll", 8), ("masalah", "Masalah", 50), ("id", "id", 22)),
    "Varian": (("sku", "Kode varian (tidak berubah)", 32), ("artikel", "Artikel", 28), ("warna", "Warna", 20), ("mutu", "Mutu", 7), ("jumlah_roll", "Roll", 8),
               ("campur", "Pernah juga dari", 30), ("id", "id", 22)),
    "Kode format lama": (("nama", "Artikel", 34), ("kode", "Kode", 26), ("pt", "PT", 16), ("status", "Status", 12), ("id", "id", 22)),
    "Pemasok antar-PT": (("kelompok", "Sama karena", 32), ("nama", "Nama", 30), ("pt", "Di buku PT", 18), ("kode_singkat", "Kode singkat", 12), ("npwp", "NPWP", 22),
                         ("kodenya_sudah_dipakai", "Kodenya sudah dipakai", 20), ("catatan", "Catatan", 44), ("id", "id", 22)),
    "Barang campur": (("kode", "Kode", 32), ("nama", "Nama", 34), ("pemasok_tertulis", "Pemasok tertulis", 26), ("pernah_dari", "Pernah dibeli dari", 44),
                      ("jumlah_roll", "Roll", 8), ("id", "id", 22)),
    "Artikel mirip": (("artikel_1", "Artikel 1", 30), ("kode_1", "Kode 1", 24), ("pemasok_1", "Pemasok 1", 24), ("artikel_2", "Artikel 2", 30), ("kode_2", "Kode 2", 24),
                      ("pemasok_2", "Pemasok 2", 24), ("kemiripan_persen", "Kemiripan (%)", 13), ("putusan_md", "Putusan MD: sama / beda", 24), ("id_1", "id 1", 22), ("id_2", "id 2", 22)),
}
_KEADAAN = {"panjang": "belum dipindahkan", "A": "isian pemasok sudah, kode belum", "B": "selesai"}


async def tulis_rencana(keluaran: Path) -> Dict[str, Any]:
    """`rencana.xlsx` (untuk dibaca orang) dan `rencana.json` di folder `keluaran`. Tidak menulis database."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    r = await susun_rencana()
    keluaran = Path(keluaran)
    keluaran.mkdir(parents=True, exist_ok=True)
    isi = {"Artikel": [{**a, "pemasok": a["entri"].get("nama"), "tahap": _KEADAAN[a["tahap"]], "jumlah_varian": len(a["varian"]),
                        "masalah": "; ".join([*(MASALAH[k][0] for k in a["masalah"]), *a["ket"]])} for a in r["artikel"]],
           "Varian": [{**v, "artikel": a["nama"], "campur": ", ".join(v["campur"])} for a in r["artikel"] for v in a["varian"]],
           "Kode format lama": r["format_lama"], "Pemasok antar-PT": r["pemasok_kembar"], "Barang campur": r["campur"], "Artikel mirip": r["artikel_mirip"]}
    wb = Workbook()
    ws = wb.active
    ws.title = "Ringkasan"
    ws.append([f"Rencana memindahkan artikel ke kode pendek ({r['database']}, {r['dibuat'][:16]})"])
    ws["A1"].font = Font(bold=True)
    for k, v in r["ringkasan"].items():
        ws.append([k.replace("_", " "), v])
    for teks in ("", "Kode varian, label, tag, stok, harga pokok, dan nomor dokumen tidak berubah.",
                 "Yang berubah hanya kode artikelnya: asal dan pemasok pindah ke variannya. Kode artikel lama tetap bisa dicari.",
                 "Lembar Kode format lama tidak dipindahkan: kodenya diganti dulu dengan ganti_kode_produk.py.",
                 "Lembar Artikel mirip hanya daftar. MD yang memutuskan satu per satu, tidak ada yang digabung otomatis.",
                 "Artikel yang bermasalah dilewati; cara menyelesaikannya:"):
        ws.append([teks])
    for kode in sorted({k for a in r["artikel"] for k in a["masalah"]}):
        ws.append([MASALAH[kode][0], MASALAH[kode][1]])
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 70, 60
    for nama, kolom in LEMBAR.items():
        ws = wb.create_sheet(nama)
        ws.append([j for _, j, _ in kolom])
        for c in ws[1]:
            c.font, c.fill = Font(bold=True), PatternFill("solid", fgColor="DDEBF7")
        for i, (_, _, lebar) in enumerate(kolom):
            ws.column_dimensions[chr(65 + i)].width = lebar
        for b in isi[nama]:
            ws.append([b.get(k) if not isinstance(b.get(k), (list, dict)) else ", ".join(map(str, b[k])) for k, _, _ in kolom])
        ws.freeze_panes = "A2"
    wb.save(keluaran / "rencana.xlsx")
    (keluaran / "rencana.json").write_text(json.dumps(r, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return {**{k: r[k] for k in ("ringkasan", "database")}, "berkas": [str(keluaran / "rencana.xlsx"), str(keluaran / "rencana.json")]}


# ─── langkah A dan B: satu artikel ───────────────────────────────────────────────────────────────────────────────────

async def _jejak(id_: str) -> Dict[str, Any]:
    return await db[JEJAK].find_one({"_id": id_}) or {}


async def _catat(id_: str, artikel: str, batch: str, isi: Dict[str, Any]) -> None:
    await db[JEJAK].update_one({"_id": id_}, {"$set": {"id": id_, "artikel": artikel, "batch": batch, **isi}}, upsert=True)


async def _anak(tid: str) -> List[Dict[str, Any]]:
    return [p async for p in db.products.find({"template_id": tid}, {"_id": 0})]


async def _tulis_induk(tpl: Dict[str, Any], op: Dict[str, Any], **syarat: Any) -> Dict[str, Any]:
    """Tulisan ke artikel hanya selama kuncinya masih milik proses ini."""
    res = await db.product_templates.update_one({"id": tpl["id"], **saga.milik(tpl), **syarat}, op)
    if not res.matched_count:
        raise RuntimeError(f"Artikel {tpl.get('sku_prefix')} berubah di tengah pemindahan. Tidak dilanjutkan; ulangi.")
    kini = await db.product_templates.find_one({"id": tpl["id"]}, {"_id": 0}) or {}
    return kini


async def _masih_dipegang(tpl: Dict[str, Any]) -> None:
    """Varian ditulis hanya selama artikelnya masih dipegang proses ini: yang diambil alih orang lain (`--ambil-alih`) berhenti menulis."""
    if not await db.product_templates.find_one({"id": tpl["id"], **saga.milik(tpl)}, {"_id": 1}):
        raise RuntimeError(f"Artikel {tpl.get('sku_prefix')} sudah diambil alih proses lain. Tidak dilanjutkan dari sini.")


async def _langkah_a(tpl: Dict[str, Any], batch: str, m: _Master) -> Dict[str, Any]:
    r = _susun(tpl, await _anak(tpl["id"]), m)
    if r["masalah"]:
        raise ValueError("; ".join(r["ket"]))
    if tahap(tpl) == "panjang":
        tulis = {"pemasok": [r["entri"]], "updated_at": now_iso()}
        await _catat(tpl["id"], tpl["id"], batch, {"A": {"at": now_iso(), "sebelum": kms.potret_sebelum(tpl, ISIAN_A), "sesudah": tulis, "isian": list(tulis)}})
        tpl = await _tulis_induk(tpl, {"$set": tulis}, pemasok={"$exists": False})
    asli = {p["id"]: p for p in await _anak(tpl["id"])}
    for v in r["varian"]:
        if v["sudah"]:
            continue
        tulis = {**v["ubah"], "updated_at": now_iso()}
        p = asli[v["id"]]
        await _catat(p["id"], tpl["id"], batch, {"at": now_iso(), "sebelum": kms.potret_sebelum(p, ISIAN_VARIAN), "sesudah": tulis, "isian": list(tulis)})
        await _masih_dipegang(tpl)
        res = await db.products.update_one({"id": p["id"], "sku": p["sku"], "updated_at": p.get("updated_at"), f"variant_options.{vps.SUMBU_PEMASOK}": {"$exists": False}},
                                           {"$set": tulis})
        if not res.modified_count:
            raise RuntimeError(f"Varian {p['sku']} berubah di tengah pemindahan. Tidak dilanjutkan; ulangi.")
    await _catat(tpl["id"], tpl["id"], batch, {"A.selesai": now_iso()})
    return tpl


async def _langkah_b(tpl: Dict[str, Any], batch: str) -> Dict[str, Any]:
    panjang, pendek = tpl["sku_prefix"], kps.artikel_pendek(tpl["sku_prefix"])
    if tahap(tpl) == "A":
        tulis = {"sku_prefix": pendek, "kode_baru": True, "updated_at": now_iso()}
        sebelum = {**kms.potret_sebelum(tpl, ISIAN_B), "salinan": await kms._potret_salinan_induk(tpl["id"], pendek)}
        sesudah = {**tulis, "kode_lama": [*(tpl.get("kode_lama") or []), *([] if panjang in (tpl.get("kode_lama") or []) else [panjang])]}
        await _catat(tpl["id"], tpl["id"], batch, {"B": {"at": now_iso(), "kode": panjang, "sebelum": sebelum, "sesudah": sesudah, "isian": list(ISIAN_B)}})
        tpl = await _tulis_induk(tpl, {
            "$set": tulis, "$unset": {"supplier_id": "", "supplier": "", "origin": ""}, "$addToSet": {"kode_lama": panjang}}, sku_prefix=panjang)
    await kms._salinan_induk(tpl["id"], tpl["sku_prefix"])
    await _catat(tpl["id"], tpl["id"], batch, {"B.selesai": now_iso()})
    return tpl


async def _audit(tpl: Dict[str, Any], aksi: str, isi: Dict[str, Any], aktor: str) -> None:
    from dependencies import audit
    if not await db.audit_logs.find_one({"action": aksi, "entity_id": tpl["id"], "after.batch": isi["batch"], "after.langkah": isi["langkah"]}, {"_id": 1}):
        await audit(aktor, aksi, "product_templates", tpl["id"], isi, reason=ALASAN, scope_entity_id=tpl.get("pt_pendaftar"), source=AKSI)


async def _jalankan(tpl: Dict[str, Any], m: Optional[_Master] = None) -> Dict[str, Any]:
    """Isi pekerjaan satu artikel yang kuncinya sudah dipegang; aman diulang dari awal (yang sudah ditulis dilewati)."""
    n = tpl[saga.LOCK]["niat"]
    pids = [p["id"] for p in await _anak(tpl["id"])]
    sebelum = await hitungan(pids)
    kode_awal, asal = tpl["sku_prefix"], tpl
    try:
        if "A" in n["langkah"] and tahap(tpl) != "B":
            tpl = await _langkah_a(tpl, n["batch"], m or await _muat_master(pids))
        if "B" in n["langkah"]:
            tpl = await _langkah_b(tpl, n["batch"])
        rapi = await vps.periksa_data(tpl["id"])
    except ValueError as exc:
        rapi = [str(exc)]
    except DuplicateKeyError:
        rapi = [f"kode {kps.artikel_pendek(kode_awal)} atau pilihan variannya sudah dipakai artikel lain"]
    if rapi:
        await _balik({**(await db.product_templates.find_one({"id": asal["id"]}, {"_id": 0}) or {}), saga.LOCK: asal[saga.LOCK]}, "AB")
        raise TidakRapi(f"Artikel {kode_awal} tidak rapi, jadi dilewati dan kembali seperti semula: {'; '.join(rapi[:5])}")
    if beda := bandingkan(sebelum, await hitungan(pids)):
        await _balik(tpl, "AB")
        raise BedaHitungan(f"Artikel {kode_awal} dikembalikan karena stok atau nilainya berubah tepat selagi dipindahkan: {'; '.join(beda[:5])}")
    await vps.tandai_keadaan()
    await _audit(tpl, AKSI, {"kode_lama": kode_awal, "kode_baru": tpl["sku_prefix"], "varian": len(pids), "batch": n["batch"], "langkah": n["langkah"]}, n["pelaku"])
    return {"id": tpl["id"], "nama": tpl.get("name") or "", "kode_lama": kode_awal, "kode_baru": tpl["sku_prefix"], "varian": len(pids)}


def cara_lanjut(tid: str, aksi: str = AKSI) -> str:
    """Perintah untuk artikel yang alatnya berhenti di tengah; satu kalimat untuk CLI, rencana, dan Kunci Saga."""
    balik = f"--batalkan {tid} --backup-ok --ambil-alih"
    return f"Teruskan pembatalannya dengan `{balik}`." if aksi == AKSI_BALIK else (
        f"Teruskan dengan `--terapkan --artikel {tid} --backup-ok --ambil-alih`, atau kembalikan seperti semula dengan `{balik}`.")


async def _setengah(tid: str) -> bool:
    """Artikel ini baru sebagian dipindahkan atau sebagian dikembalikan? Langkah yang utuh bertanda `selesai`; pembatalan mencabut tandanya
    sebelum mengubah apa pun."""
    j = await _jejak(tid)
    return any(j.get(x) and not j[x].get("selesai") for x in ("A", "B"))


async def alasan_jangan_lepas(doc: Dict[str, Any]) -> str:
    """`niat.TAHAN_LEPAS` — artikel yang baru setengah dipindahkan tidak boleh dilepas: yang memakainya akan mendapat varian kembar.
    Belum ada yang tertulis, atau sudah utuh → boleh."""
    if not await _setengah(doc["id"]):
        return ""
    return ("Artikel ini baru setengah dipindahkan ke kode pendek, jadi kuncinya tidak bisa dilepas. Tekan Lanjutkan, atau minta tim aplikasi menjalankan "
            f"varian_pemasok.py. {cara_lanjut(doc['id'], doc[saga.LOCK]['action'])}")


async def _pegang(tid: str, aksi: str, niat: Dict[str, Any], ambil_alih: bool) -> Dict[str, Any]:
    """Artikel beserta kuncinya. Kunci alat ini yang terhenti (atau `ambil_alih`) diteruskan; pembatalan boleh mengambil alih pemindahan yang
    berhenti di tengah, karena jejaknya sudah tertulis sebelum setiap perubahan. Selain itu → `SedangDipegang` dengan langkahnya."""
    tpl = await db.product_templates.find_one({"id": tid}, {"_id": 0, "id": 1, "name": 1, "sku_prefix": 1, saga.LOCK: 1}) or {}
    kunci = tpl.get(saga.LOCK) or {}
    if kunci.get("action") == aksi or (aksi, kunci.get("action")) == (AKSI_BALIK, AKSI):
        if aksi == AKSI_BALIK and (sebab := await _penghalang_balik(await db.product_templates.find_one({"id": tid}, {"_id": 0}), niat["langkah"])):
            raise ValueError(sebab)   # ditolak sebelum kuncinya disentuh: artikel setengah jalan tetap terkunci
        if diambil := await saga.ambil_alih("product_templates", tid, kunci["action"], paksa=ambil_alih):
            if kunci["action"] == aksi:
                return diambil
            return await _tulis_induk(diambil, {"$set": {f"{saga.LOCK}.action": aksi, f"{saga.LOCK}.niat": niat}})
    elif not kunci:
        try:
            return await saga.claim("product_templates", tid, aksi, actor=niat["pelaku"], niat=niat)
        except HTTPException:   # dikunci orang di antara bacaan dan klaim
            kunci = (await db.product_templates.find_one({"id": tid}, {"_id": 0, saga.LOCK: 1}) or {}).get(saga.LOCK) or {}
    nama = f"{tpl.get('name') or tid} ({tpl.get('sku_prefix')})"
    if kunci.get("action") in (AKSI, AKSI_BALIK):
        kerja = "Pembatalan" if kunci["action"] == AKSI_BALIK else "Pemindahan"
        raise SedangDipegang(f"{kerja} artikel {nama} berhenti di tengah, atau masih berjalan. Pastikan tidak ada alat ini yang sedang berjalan. "
                             + cara_lanjut(tid, kunci["action"]))
    raise SedangDipegang(f"Artikel {nama} sedang diubah {kunci.get('by') or 'orang'} di aplikasi. Ulangi beberapa menit lagi.")


async def _dalam_kunci(tid: str, aksi: str, niat: Dict[str, Any], kerja: Any, *, ambil_alih: bool = False) -> Dict[str, Any]:
    """Kunci artikel, kerjakan, lepas. Ditolak → kunci dilepas (yang sempat ditulis sudah dibalik). Gagal di tengah → kunci ditinggal
    bertanda gagal, dan jalan berikutnya meneruskannya."""
    tpl = await _pegang(tid, aksi, niat, ambil_alih)
    token = tpl[saga.LOCK]["token"]
    try:
        hasil = await kerja(tpl)
    except (ValueError, BedaHitungan) as exc:
        if await _setengah(tid):   # tidak pernah dilepas dalam keadaan separuh
            await saga.mark_failed("product_templates", tid, str(exc), token)
        else:
            await saga.release("product_templates", tid, token)
        raise
    except Exception as exc:
        await saga.mark_failed("product_templates", tid, str(getattr(exc, "detail", exc)), token)
        raise RuntimeError(f"Artikel {tpl.get('sku_prefix')} berhenti di tengah: {getattr(exc, 'detail', exc)}. {cara_lanjut(tid, aksi)}") from exc
    await saga.release("product_templates", tid, token)
    return hasil


async def lanjutkan(doc: Dict[str, Any], actor: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Pelanjut penyapu (`niat.PELANJUT_KUNCI`): kunci artikel yang prosesnya mati di tengah."""
    kunci = doc[saga.LOCK]
    kerja = _jalankan if kunci["action"] == AKSI else _balik_jalan
    return await _dalam_kunci(doc["id"], kunci["action"], kunci["niat"], kerja)


# ─── dibalik ─────────────────────────────────────────────────────────────────────────────────────────────────────────

#: Milik bentuk barunya sendiri: selalu dilepas saat dibalik.
_MILIK_BENTUK = ("versi_pemasok", "kelompok_jual", "pemasok_campur", "pemasok")
_KOMBINASI = ("variant_options", "variant_attrs", "variant_label", "variant_key")


def _pulih(doc: Dict[str, Any], jejak: Dict[str, Any], wajib: Tuple[str, ...] = ()) -> Tuple[Dict[str, Any], List[str]]:
    """(tulisan yang mengembalikan nilai sebelumnya, isian yang DIBIARKAN karena sudah diganti orang sesudah pemindahan). `wajib` = tetap
    dikembalikan. `updated_at` hanya dikembalikan bila dokumennya belum disentuh lagi sejak itu."""
    sebelum, isian = copy.deepcopy(jejak["sebelum"]), [f for f in jejak["isian"] if f != "updated_at"]
    dibiarkan = [f for f in kms.isian_berubah(doc, jejak["sesudah"], isian) if f not in (*wajib, *_MILIK_BENTUK)]
    pulih = [f for f in isian if f not in dibiarkan]
    if doc.get("updated_at") == jejak["sesudah"].get("updated_at"):
        pulih.append("updated_at")
    op = kms.operasi_pulih({"nilai": {f: v for f, v in sebelum["nilai"].items() if f in pulih}, "tidak_ada": [f for f in sebelum["tidak_ada"] if f in pulih]})
    if "updated_at" not in pulih:
        op.setdefault("$set", {})["updated_at"] = now_iso()
    return op, dibiarkan


def _bentuk_lama(tpl: Dict[str, Any], p: Dict[str, Any]) -> Dict[str, Any]:
    """Pilihan varian tanpa sumbu pemasoknya: untuk varian yang lahir, atau yang pilihannya diganti orang, sesudah pemindahan."""
    q = copy.deepcopy(p)
    q["variant_options"] = {k: v for k, v in (p.get("variant_options") or {}).items() if k != vps.SUMBU_PEMASOK}
    catalog_rules.combination({k: v for k, v in tpl.items() if k != "pemasok"}, q)
    return {k: q[k] for k in _KOMBINASI}


def _varian_ke_bentuk_lama(tpl: Dict[str, Any], p: Dict[str, Any], jejak: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    if not jejak:   # lahir sesudah pemindahan, dari pemasok yang sama
        return {"$set": {**_bentuk_lama(tpl, p), "updated_at": now_iso()}, "$unset": {k: "" for k in _MILIK_BENTUK if k in p}}, []
    op, dibiarkan = _pulih(p, jejak)
    if set(dibiarkan) & set(_KOMBINASI):   # pilihannya diganti orang: isinya dipertahankan, hanya pemasoknya yang dilepas
        for bagian in op.values():
            for f in _KOMBINASI:
                bagian.pop(f, None)
        op.setdefault("$set", {}).update(_bentuk_lama(tpl, p))
        dibiarkan = [f for f in dibiarkan if f not in _KOMBINASI]
    return {k: v for k, v in op.items() if v}, dibiarkan


_SEBUTAN_SALINAN = {"product_templates:base_fabric_sku_prefix": "kain dasar artikel", "products:base_fabric_sku_prefix": "kain dasar barang",
                    "md_specs:base_fabric_sku_prefix": "kain dasar spesifikasi R&D", "incentive_rates:target_code": "sasaran tarif insentif",
                    kms.KUNCI_ALTS: "kain pengganti artikel"}


async def _sebut_salinan(b: Dict[str, Any]) -> str:
    coll = b["salinan"].split(":", 1)[0]
    d = await db[coll].find_one({"id": b["id"]}, {"_id": 0, "name": 1, "title": 1, "sku": 1, "target_name": 1}) or {}
    nama = d.get("sku") or d.get("name") or d.get("title") or d.get("target_name") or ""
    return f"{_SEBUTAN_SALINAN.get(b['salinan'], b['salinan'])} {nama} ({b['id']})".replace("  ", " ")


async def _penghalang_balik(tpl: Dict[str, Any], langkah: str) -> str:
    if tahap(tpl) != "panjang" and not (await _jejak(tpl["id"])).get("A"):
        return f"Artikel {tpl.get('sku_prefix')} lahir berkode pendek, jadi tidak ada bentuk lamanya."
    if langkah == "A" and tahap(tpl) == "B":
        return "Kode artikelnya sudah pendek. Balikkan langkah B dulu, atau keduanya sekaligus."
    asal = (tpl.get("pemasok") or [{}])[0].get("identitas")
    lain = sorted({vps.identitas_varian(p) for p in await _anak(tpl["id"])} - {"", asal})
    if lain:
        nama = ", ".join((vps.entri(tpl, i) or {}).get("nama") or i for i in lain)
        return f"Artikel {tpl.get('sku_prefix')} sudah punya varian dari {nama}. Kode artikel panjang hanya bisa untuk satu pemasok, jadi tidak bisa dibalik."
    if "A" in langkah:
        for p in await _anak(tpl["id"]):   # dicoba dulu tanpa menulis: tidak ada artikel yang baru separuh kembali
            try:
                if vps.identitas_varian(p):
                    _varian_ke_bentuk_lama(tpl, p, await _jejak(p["id"]))
            except ValueError as exc:
                return f"Pilihan varian {p.get('sku')} tidak cocok dengan artikelnya ({exc}). Rapikan dulu di Induk & Varian, lalu ulangi."
    return ""


async def _balik(tpl: Dict[str, Any], langkah: str) -> Tuple[Dict[str, Any], List[str]]:
    """B lalu A, di dalam kunci artikel; aman diulang. → (artikel, yang dibiarkan karena sudah diganti orang)."""
    jejak = await _jejak(tpl["id"])
    dibiarkan: List[str] = []
    if "B" in langkah and jejak.get("B"):
        b, pendek, panjang = jejak["B"], kps.artikel_pendek(tpl["sku_prefix"]), jejak["B"]["kode"]
        await db[JEJAK].update_one({"_id": tpl["id"]}, {"$unset": {"B.selesai": ""}})
        if tpl["sku_prefix"] != panjang:
            op, sisa = _pulih(tpl, b, wajib=("sku_prefix",))
            tpl = await _tulis_induk(tpl, op, sku_prefix=pendek)
            dibiarkan += [f"{f} artikel ini" for f in sisa]
        # Salinan kode: yang masih tulisan alat ini kembali ke nilainya sendiri, yang lahir sesudahnya mengikuti kode panjang, yang diganti orang dibiarkan.
        salinan = await kms.keadaan_salinan_induk(b["sebelum"].get("salinan") or {}, tpl["id"], pendek)
        await kms.pulihkan_salinan_induk(salinan, tpl["id"], pendek, panjang)
        dibiarkan += [await _sebut_salinan(x) for x in salinan if x["keadaan"] == "diubah" and x["kini"] != x["lama"]]
        await db[JEJAK].update_one({"_id": tpl["id"]}, {"$unset": {"B": ""}})
    if "A" in langkah and jejak.get("A"):
        await db[JEJAK].update_one({"_id": tpl["id"]}, {"$unset": {"A.selesai": ""}})
        for p in await _anak(tpl["id"]):
            if not vps.identitas_varian(p):
                continue
            op, sisa = _varian_ke_bentuk_lama(tpl, p, await _jejak(p["id"]))
            dibiarkan += [f"{f} barang {p['sku']}" for f in sisa]
            await _masih_dipegang(tpl)
            res = await db.products.update_one({"id": p["id"], "updated_at": p.get("updated_at")}, op)
            if not res.modified_count:
                raise RuntimeError(f"Varian {p['sku']} berubah saat dibalik. Tidak dilanjutkan; ulangi.")
        if catalog_rules.pemasok_di_varian(tpl):
            tpl = await _tulis_induk(tpl, _pulih(tpl, jejak["A"])[0])
        await db[JEJAK].delete_many({"artikel": tpl["id"]})
    return tpl, dibiarkan


async def _balik_jalan(tpl: Dict[str, Any]) -> Dict[str, Any]:
    n = tpl[saga.LOCK]["niat"]
    if sebab := await _penghalang_balik(tpl, n["langkah"]):
        raise ValueError(sebab)
    kode = tpl["sku_prefix"]
    pids = [p["id"] for p in await _anak(tpl["id"])]
    sebelum = await hitungan(pids)
    tpl, dibiarkan = await _balik(tpl, n["langkah"])
    await vps.tandai_keadaan()
    # Artikelnya sudah kembali dan alat ini tidak menulis stok: stok yang berubah di saat yang sama adalah pekerjaan gudang, bukan kegagalan.
    berubah = bandingkan(sebelum, await hitungan(pids))
    isi = {"kode_lama": kode, "kode_baru": tpl["sku_prefix"], "varian": len(pids), "batch": n["batch"], "langkah": n["langkah"]}
    await _audit(tpl, AKSI_BALIK, {**isi, **({"dibiarkan": dibiarkan} if dibiarkan else {})}, n["pelaku"])
    return {"id": tpl["id"], "nama": tpl.get("name") or "", "kode_lama": kode, "kode_baru": tpl["sku_prefix"], "varian": len(pids),
            "dibiarkan": dibiarkan, "stok_berubah_saat_itu": berubah}


async def balikkan(artikel_id: str, *, backup_ok: bool, langkah: str = "AB", aktor: str = "alat varian pemasok", batch: str = "",
                   ambil_alih: bool = False) -> Dict[str, Any]:
    """Satu artikel kembali ke bentuk sebelum dipindahkan. Ditolak (`ValueError`, tidak ada yang ditulis) bila sudah ada varian dari pemasok
    kedua. Varian baru dari pemasok yang sama ikut disesuaikan."""
    if not backup_ok:
        raise ValueError("Cadangkan dulu datanya, lalu jalankan dengan --backup-ok.")
    tpl = await db.product_templates.find_one({"id": artikel_id}, {"_id": 0})
    if not tpl:
        raise ValueError(f"Artikel {artikel_id} tidak ditemukan.")
    if not tpl.get(saga.LOCK) and tahap(tpl) == "panjang":
        return {"id": artikel_id, "kode_baru": tpl["sku_prefix"], "dilewati": "belum dipindahkan"}
    return await _dalam_kunci(artikel_id, AKSI_BALIK, {"batch": batch or new_id("vpb"), "langkah": langkah, "pelaku": aktor}, _balik_jalan, ambil_alih=ambil_alih)


async def balikkan_semua(*, backup_ok: bool, aktor: str = "alat varian pemasok", ambil_alih: bool = False) -> Dict[str, Any]:
    """Semua artikel kembali ke bentuk lama: wajib sebelum kembali ke versi aplikasi yang belum mengenal bentuk ini. Yang tidak bisa
    disebut sebabnya, yang lain tetap dikembalikan. `aman` = tidak ada lagi artikel berbentuk baru atau setengah jalan, dan tidak ada PT
    yang sakelarnya menyala (artikel barunya akan lahir berkode pendek lagi)."""
    if not backup_ok:
        raise ValueError("Cadangkan dulu datanya, lalu jalankan dengan --backup-ok.")
    batch, out = new_id("vpb"), {"database": db.name, "dibalik": [], "gagal": []}
    q = {"$or": [{"pemasok": {"$exists": True}}, {f"{saga.LOCK}.action": {"$in": [AKSI, AKSI_BALIK]}}]}
    for t in [t async for t in db.product_templates.find(q, {"_id": 0, "id": 1, "name": 1, "sku_prefix": 1}).sort("id", 1)]:
        try:
            out["dibalik"].append(await balikkan(t["id"], backup_ok=True, aktor=aktor, batch=batch, ambil_alih=ambil_alih))
        except Exception as exc:  # noqa: BLE001 — satu artikel tertahan tidak menghentikan yang lain; dilaporkan
            out["gagal"].append({"id": t["id"], "nama": t.get("name") or "", "kode": t.get("sku_prefix") or "", "sebab": str(getattr(exc, "detail", exc))[:400]})
    await vps.tandai_keadaan()
    out["sakelar_menyala"] = [e.get("short_name") or e["id"] async for e in db.business_entities.find({}, {"_id": 0, "id": 1, "short_name": 1})
                              if await vps.dibuka(e["id"])]
    out["aman"] = not out["sakelar_menyala"] and not await db.product_templates.count_documents(q)
    return {**out, "ringkasan": {"dibalik": len(out["dibalik"]), "gagal": len(out["gagal"])}}


# ─── banyak artikel ──────────────────────────────────────────────────────────────────────────────────────────────────

async def pindahkan(artikel_id: str, *, langkah: str = "AB", batch: str = "", aktor: str = "alat varian pemasok", ambil_alih: bool = False,
                    m: Optional[_Master] = None) -> Dict[str, Any]:
    """Langkah A lalu B untuk satu artikel. Yang sudah selesai dilewati."""
    tpl = await db.product_templates.find_one({"id": artikel_id}, {"_id": 0})
    if not tpl or tahap(tpl) == "lama":
        raise ValueError("Artikel berkode format lama tidak dipindahkan. Ganti kodenya dulu." if tpl else f"Artikel {artikel_id} tidak ditemukan.")
    jejak = await _jejak(artikel_id)
    selesai = tahap(tpl) == "B" and (not jejak.get("B") or jejak["B"].get("selesai")) or \
        tahap(tpl) == "A" and "B" not in langkah and (jejak.get("A") or {}).get("selesai")
    if selesai and not tpl.get(saga.LOCK):
        return {"id": artikel_id, "nama": tpl.get("name") or "", "kode_baru": tpl["sku_prefix"], "dilewati": "sudah selesai"}
    return await _dalam_kunci(artikel_id, AKSI, {"batch": batch or new_id("vpm"), "langkah": langkah, "pelaku": aktor},
                              lambda kini: _jalankan(kini, m), ambil_alih=ambil_alih)


async def terapkan(artikel_ids: Optional[List[str]] = None, *, backup_ok: bool, langkah: str = "AB", aktor: str = "alat varian pemasok",
                   ambil_alih: bool = False) -> Dict[str, Any]:
    """Semua artikel berkode baru (atau `artikel_ids`), satu per satu; satu artikel yang tidak jadi tidak menghentikan yang lain.
      dilewati          bermasalah di rencana, atau sudah selesai
      kembali           stok atau nilainya berubah tepat selagi dipindahkan, jadi dikembalikan
      gagal             tidak rapi, sedang dikunci, atau berhenti di tengah
      berubah_di_luar   yang berubah di seluruh data selagi alat berjalan, bukan oleh alat ini
      tertinggal        semua yang belum berbentuk baru sesudah jalan ini, beserta sebabnya"""
    if not backup_ok:
        raise ValueError("Cadangkan dulu datanya, lalu jalankan dengan --backup-ok.")
    from services import product_variant_service as pvs
    await pvs.ensure_indexes()   # `uq_kode_artikel` harus ada sebelum kode pendek pertama ditulis
    batch = new_id("vpm")
    m = await _muat_master()
    r = await susun_rencana(artikel_ids, m)
    out: Dict[str, Any] = {"batch": batch, "database": db.name, "langkah": langkah, "dipindahkan": [], "dilewati": [], "kembali": [], "gagal": []}
    sebelum = await hitungan()
    for a in r["artikel"]:
        if a["masalah"] and not a["terhenti"]:
            out["dilewati"].append({"id": a["id"], "nama": a["nama"], "kode": a["kode"], "sebab": "; ".join(dict.fromkeys(a["ket"] or a["masalah"]))})
            continue
        try:
            h = await pindahkan(a["id"], langkah=langkah, batch=batch, aktor=aktor, ambil_alih=ambil_alih, m=m)
            out["dilewati" if h.get("dilewati") else "dipindahkan"].append(h if not h.get("dilewati") else {**h, "sebab": h["dilewati"]})
        except BedaHitungan as exc:
            out["kembali"].append({"id": a["id"], "nama": a["nama"], "kode": a["kode"], "sebab": str(exc)})
        except Exception as exc:  # noqa: BLE001 — satu artikel gagal tidak menghentikan yang lain; tercatat dan bisa diulang
            d = getattr(exc, "detail", None)
            out["gagal"].append({"id": a["id"], "nama": a["nama"], "kode": a["kode"], "sebab": str((d.get("message") if isinstance(d, dict) else d) or exc)[:500]})
    out["berubah_di_luar"] = bandingkan(sebelum, await hitungan())
    out["tertinggal"] = [*out["kembali"], *out["gagal"], *(x for x in out["dilewati"] if x["sebab"] != "sudah selesai")]
    await vps.tandai_keadaan()
    out["ringkasan"] = {k: len(out[k]) for k in ("dipindahkan", "dilewati", "kembali", "gagal", "tertinggal")}
    return out
