"""VP-1 (U01, U04b, V1; `docs/gelombang-besar/SPEK_VARIAN_PEMASOK.md` §1) — satu kain = satu artikel, pemasok berbeda = varian
berbeda. SATU pintu untuk pemasok varian: siapa pemasoknya, nomor versinya, dan varian mana yang menjadi milik siapa.

Istilah
  artikel bersumbu pemasok  artikel ber-daftar `pemasok` (`catalog_rules.pemasok_di_varian`). Setiap variannya menyimpan
                            `variant_options.supplier` = identitas pemasok (`kode_produk_service.identitas_pemasok`).
                            Artikel lama yang kodenya masih memuat pemasok tidak punya daftar itu dan berperilaku seperti
                            sebelumnya sampai dipindahkan (VP-2).
  pemasok[]                 `{identitas, supplier_id, nama, kode, asal, nomor, awalan, sejak}`; `kode` & `asal` = segmen kode varian,
                            `nomor` = `versi_pemasok` (1, 2, 3 …), tetap untuk satu pemasok di seluruh artikel; `awalan` = kode variannya
                            sebelum nomor warna (`CT-WV26000004-L-GST`), dipakai kotak cari.
  kelompok jual             semua varian yang artikel, nomor warna, dan mutunya sama; bedanya hanya pemasok. Kuncinya
                            `<id artikel>:<nomor warna>` (`products.kelompok_jual`). Kunci ini dibaca semua layar, jadi hanya memuat
                            yang boleh dilihat semua orang; pembaca di server yang perlu satu mutu memakai `saudara_versi`.

Aturan
  * Pemasok kedua hanya dibuka oleh sakelar `katalog.pemasok_kedua` (per PT pendaftar artikel), dan hanya di artikel berkode
    pendek: kode panjang memuat pemasok pertama.
  * Pemasok varian tidak pernah diganti sesudah varian lahir (kodenya memuat pemasok itu).
  * `pemasok[]` hanya ditulis `daftarkan` (di dalam kunci artikel) dan alat migrasinya.
"""
from __future__ import annotations

import asyncio
import re
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import now_iso
from db import db
from services import kode_produk_service as kps
from services.catalog_rules import SUMBU_PEMASOK, pemasok_di_varian

SAKELAR = "katalog.pemasok_kedua"
#: Isian varian yang ditentukan pemasoknya: hanya ditulis layanan ini, tidak berubah sesudah varian lahir.
ISIAN_PEMASOK = ("supplier_id", "supplier", "origin", "versi_pemasok", "kelompok_jual")
COBA, JEDA = 12, 0.05   # menunggu kunci artikel yang sedang dipegang pembuat varian lain


def _galat(status: int, code: str, message: str, **extra: Any) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message, **extra})


async def dibuka(entity_id: str) -> bool:
    """Boleh ada pemasok kedua di artikel PT ini? Pengaturan yang tidak terbaca = belum dibuka."""
    from services.config_resolver import value_of
    return bool(await value_of(SAKELAR, {"entity_id": entity_id or ""}))


async def _artikel_per_pt() -> Dict[str, Dict[str, int]]:
    """id PT pendaftar → `{panjang, pendek}`: artikel aktif berformat baru yang kodenya masih memuat pemasok, dan yang pemasoknya sudah di varian."""
    out: Dict[str, Dict[str, int]] = {}
    async for t in db.product_templates.find({"status": {"$ne": "archived"}}, {"_id": 0, "sku_prefix": 1, "pt_pendaftar": 1}):
        d = kps.urai_kode(kps.kode_baku(t.get("sku_prefix")))
        if d and not d["warna"]:
            out.setdefault(str(t.get("pt_pendaftar") or ""), {"panjang": 0, "pendek": 0})["panjang" if d["asal"] else "pendek"] += 1
    return out


async def periksa_nyala(entity_ids: Optional[List[str]], terjadwal: bool = False) -> None:
    """Sebelum sakelarnya disimpan menyala (`config_resolver.set_value`, simpan beberapa PT sekaligus): PT yang masih punya artikel berkode
    panjang ditolak dengan `ValueError` siap tampil, karena pemasok keduanya akan menjadi artikel kedua. `None` = semua PT aktif."""
    q: Dict[str, Any] = {"status": {"$in": [None, "active"]}} if entity_ids is None else {"id": {"$in": entity_ids}}
    jumlah = await _artikel_per_pt()
    sisa = [(e.get("short_name") or e.get("name") or e["id"], jumlah.get(e["id"], {}).get("panjang", 0))
            async for e in db.business_entities.find(q, {"_id": 0, "id": 1, "short_name": 1, "name": 1}).sort("id", 1)]
    sisa = [(nama, n) for nama, n in sisa if n]
    if sisa:
        raise ValueError("Belum bisa dinyalakan: " + ", ".join(f"{n} artikel {nama}" for nama, n in sisa) + " masih berkode panjang (kodenya memuat pemasok). "
                         "Minta tim aplikasi menjalankan varian_pemasok.py --rencana lalu --terapkan, kemudian nyalakan lagi.")
    if terjadwal:
        raise ValueError("Sakelar ini dinyalakan langsung, tidak bisa dijadwalkan: artikel berkode panjang bisa bertambah sebelum tanggalnya tiba.")


#: Penanda di `migrations`: ada artikel berbentuk baru di basis data ini. Versi aplikasi sebelum VP-1 tidak mengenal bentuknya.
PENANDA = "pindah_pemasok_varian"
KEMBALI_KE_VERSI_LAMA = "Sebelum kembali ke versi aplikasi yang lama, kembalikan semuanya dulu: varian_pemasok.py --batalkan-semua."


async def tandai_keadaan() -> int:
    """Samakan penanda dengan isinya sekarang; tidak ada lagi artikel berbentuk baru → penandanya dihapus. → jumlah artikelnya."""
    n = await db.product_templates.count_documents({"pemasok": {"$exists": True}})
    tercatat = (await db.migrations.find_one({"_id": PENANDA}, {"artikel": 1}) or {}).get("artikel") or 0
    if n and n != tercatat:
        await db.migrations.update_one({"_id": PENANDA}, {"$set": {"id": PENANDA, "artikel": n, "at": now_iso(), "catatan": KEMBALI_KE_VERSI_LAMA}}, upsert=True)
    elif not n and tercatat:
        await db.migrations.delete_one({"_id": PENANDA})
    return n


async def catatan_sakelar(entity_id: str) -> Dict[str, str]:
    """Keterangan di kartu pengaturannya: keadaan artikel PT ini, dan syarat kembali ke versi lama. Belum ada yang dipindahkan → `{}`."""
    n = (await _artikel_per_pt()).get(entity_id) or {}
    if not n.get("pendek"):
        return {}
    belum = f", {n['panjang']} belum" if n["panjang"] else ""
    return {"catatan": f"{n['pendek']} artikel PT ini sudah berkode pendek{belum}. {KEMBALI_KE_VERSI_LAMA}"}


def kode_pendek(tpl: Optional[Dict[str, Any]]) -> bool:
    d = kps.urai_kode(str((tpl or {}).get("sku_prefix") or ""))
    return bool(d and not d["asal"])


# ─── membaca ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def identitas_varian(prod: Optional[Dict[str, Any]]) -> str:
    """Identitas pemasok varian; "" = artikelnya belum bersumbu pemasok."""
    return str(((prod or {}).get("variant_options") or {}).get(SUMBU_PEMASOK) or "")


def entri(tpl: Optional[Dict[str, Any]], identitas: str) -> Optional[Dict[str, Any]]:
    return next((e for e in (tpl or {}).get("pemasok") or [] if e.get("identitas") == identitas), None) if identitas else None


def awalan(tpl: Dict[str, Any], asal: str, kode: str) -> str:
    """Kode varian pemasok ini di artikel itu, sebelum nomor warna; "" selama artikelnya belum berkode."""
    prefix = str(tpl.get("sku_prefix") or "")
    return kps.awalan_pemasok(prefix, kps.kode_asal(asal), kode) if kps.urai_kode(prefix) else ""


def susun_kelompok(template_id: str, nomor_warna: int) -> str:
    return f"{template_id}:{int(nomor_warna):03d}"


def _mutu(prod: Dict[str, Any]) -> str:
    return str(prod.get("grade") or "").strip().upper() or kps.GRADE_BAWAAN


def kelompok_jual(prod: Dict[str, Any]) -> str:
    """Kunci kelompok jual satu barang, selalu terisi: barang yang artikelnya belum bersumbu pemasok menjadi kelompoknya
    sendiri, jadi pembaca di sisi penjualan cukup memakai satu kunci ini untuk semua barang."""
    return str(prod.get("kelompok_jual") or f"satu:{prod.get('id') or ''}")


async def saudara_versi(prod: Dict[str, Any], proj: Optional[Dict[str, int]] = None) -> List[Dict[str, Any]]:
    """Semua versi satu warna DAN mutu (termasuk barang ini sendiri), urut versi pemasok. Hanya membaca, untuk dipakai di server."""
    if not prod.get("kelompok_jual"):
        return [prod]
    rows = [p async for p in db.products.find({"kelompok_jual": prod["kelompok_jual"]}, {**proj, "grade": 1} if proj else {"_id": 0})
            if _mutu(p) == _mutu(prod)]
    return sorted(rows, key=lambda p: (int(p.get("versi_pemasok") or 0), str(p.get("sku") or "")))


async def artikel_dari_pemasok(identitas: str) -> Dict[str, Any]:
    """Saringan `product_templates` untuk artikel yang punya varian dari pemasok ini (identitas): daftar `pemasok` artikel
    bersumbu pemasok, atau pemasok yang tertulis di artikel lama."""
    ids = sorted({s["id"] for s in await kps.salinan_identitas(identitas)} | ({identitas} if ":" not in identitas else set()))
    return {"$or": [{"pemasok.identitas": identitas}, {"supplier_id": {"$in": ids}}]}


# ─── memilih pemasok varian baru (tanpa menulis) ──────────────────────────────────────────────────────────────────────

_ASAL_PEMASOK = {"local": "lokal", "import": "impor"}   # `suppliers.origin_type` → asal di kode & `products.origin`


async def _entri_baru(tpl: Dict[str, Any], sup: Dict[str, Any], asal: str) -> Dict[str, Any]:
    from services.product_template_service import galat_kode_kurang
    try:
        kode = await kps.kode_pemasok(sup["id"])
    except kps.KodeBelumLengkap as exc:
        raise galat_kode_kurang(exc) from exc
    asal = str(asal or "").strip().casefold() or _ASAL_PEMASOK.get(str(sup.get("origin_type") or "").strip().casefold(), "")
    try:
        kps.kode_asal(asal)
    except ValueError:
        raise _galat(400, "ASAL_WAJIB", f"Asal barang dari {sup.get('name') or 'pemasok ini'} belum diketahui. Pilih Lokal "
                                        "atau Impor.") from None
    nomor = max((int(e.get("nomor") or 0) for e in tpl.get("pemasok") or []), default=0) + 1
    return {"identitas": kps.identitas_pemasok(sup), "supplier_id": sup["id"], "nama": sup.get("name") or sup["id"],
            "kode": kode, "asal": asal, "nomor": nomor, "awalan": awalan(tpl, asal, kode), "sejak": now_iso()}


async def _dipakai(template_id: str) -> List[str]:
    return [i for i in await db.products.distinct(f"variant_options.{SUMBU_PEMASOK}", {"template_id": template_id}) if i]


async def pilih(tpl: Dict[str, Any], *, supplier_id: str = "", identitas: str = "", asal: str = "") -> Dict[str, Any]:
    """Entri `pemasok[]` untuk varian BARU di artikel bersumbu pemasok `tpl`. Tidak menulis apa pun: entri yang belum
    terdaftar dikembalikan apa adanya untuk ditulis `daftarkan`. Tanpa `supplier_id`: satu-satunya pemasok artikel itu; lebih
    dari satu, atau belum ada → 400 `PEMASOK_WAJIB`. Pemasok kedua yang belum dibuka → 409 `PEMASOK_KEDUA_BELUM_DIBUKA`."""
    ada = entri(tpl, identitas)
    if ada:
        return ada
    supplier_id = str(supplier_id or "").strip()
    if not supplier_id:
        daftar = tpl.get("pemasok") or []
        if len(daftar) == 1:
            return daftar[0]
        raise _galat(400, "PEMASOK_WAJIB", (
            f"Artikel {tpl.get('name') or tpl.get('sku_prefix')} dijual dari beberapa pemasok. Pilih pemasok varian ini." if daftar
            else f"Pilih pemasok varian pertama artikel {tpl.get('name') or tpl.get('sku_prefix')}."))
    sup = await db.suppliers.find_one({"id": supplier_id}, kps._PROJ_IDENTITAS)
    if not sup:
        raise _galat(400, "PEMASOK_TIDAK_ADA", "Pemasok tidak ditemukan. Pilih dari daftar pemasok.")
    ada = entri(tpl, kps.identitas_pemasok(sup))
    if ada:
        return ada
    baru = await _entri_baru(tpl, sup, asal)
    if tpl.get("pemasok") and await _dipakai(tpl["id"]):
        if not kode_pendek(tpl):
            raise _galat(409, "ARTIKEL_KODE_PANJANG", (
                f"Kode artikel {tpl.get('sku_prefix')} masih memuat pemasoknya, jadi belum bisa menampung pemasok lain. Pindahkan "
                "dulu artikel ini ke kode pendek."))
        if not await dibuka(str(tpl.get("pt_pendaftar") or "")):
            raise _galat(409, "PEMASOK_KEDUA_BELUM_DIBUKA", (
                f"Artikel {tpl.get('name') or tpl.get('sku_prefix')} saat ini hanya untuk satu pemasok. Buat artikel tersendiri untuk "
                "barang dari pemasok lain."))
    return baru


async def tolak_pemasok_lain(tpl: Dict[str, Any], supplier_id: str) -> None:
    """Artikel yang pemasoknya di artikel (kode panjang / format lama): permintaan menyebut pemasok lain → 409. Diam-diam memakai
    pemasok artikelnya akan mencatat barang Suritex sebagai Gistex."""
    if not supplier_id or supplier_id == str(tpl.get("supplier_id") or ""):
        return
    sups = {s["id"]: s async for s in db.suppliers.find({"id": {"$in": [supplier_id, tpl.get("supplier_id") or ""]}}, kps._PROJ_IDENTITAS)}
    if tpl.get("supplier_id") and kps.identitas_dari_id(supplier_id, sups) == kps.identitas_dari_id(tpl["supplier_id"], sups):
        return
    raise _galat(409, "PEMASOK_KEDUA_BELUM_DIBUKA", (
        f"Artikel {tpl.get('name') or tpl.get('sku_prefix')} saat ini hanya untuk pemasok yang tertulis di artikelnya. Buat artikel "
        "tersendiri untuk barang dari pemasok lain."))


def pasang(prod: Dict[str, Any], e: Dict[str, Any]) -> None:
    """Isian varian yang ditentukan pemasoknya. Nama barang, `variant_attrs`, dan `variant_label` tidak pernah memuatnya."""
    prod["variant_options"] = {**(prod.get("variant_options") or {}), SUMBU_PEMASOK: e["identitas"]}
    prod.update(supplier_id=e["supplier_id"], supplier=e.get("nama") or e["supplier_id"], origin=e["asal"],
                versi_pemasok=int(e["nomor"]))


async def siapkan(tpl: Dict[str, Any], prod: Dict[str, Any]) -> None:
    """Dipanggil `product_variant_service.prepare` untuk artikel bersumbu pemasok: varian yang sudah punya pemasok dibiarkan,
    varian baru mendapat pemasoknya (belum terdaftar di artikel sampai `daftarkan`)."""
    ident = identitas_varian(prod)
    if ident and prod.get("supplier_id") and prod.get("versi_pemasok"):
        return
    pasang(prod, await pilih(tpl, supplier_id=prod.get("supplier_id") or "", identitas=ident, asal=prod.get("asal") or ""))
    prod.pop("asal", None)


# ─── menulis ──────────────────────────────────────────────────────────────────────────────────────────────────────────

async def daftarkan(tpl: Dict[str, Any], prod: Dict[str, Any]) -> Dict[str, Any]:
    """Pemasok varian baru `prod` tercatat di `pemasok[]` artikelnya. Dipanggil DI DALAM kunci artikel, sesudah semua
    pemeriksaan lulus dan sebelum kode varian disusun. `tpl` ikut diperbarui supaya penyusun kode memakai entri yang sama."""
    ident = identitas_varian(prod)
    e = entri(tpl, ident)
    if e:
        return e
    e = await pilih(tpl, supplier_id=prod.get("supplier_id") or "", asal=prod.get("origin") or "")
    await db.product_templates.update_one({"id": tpl["id"], "pemasok.identitas": {"$ne": ident}},
                                          {"$push": {"pemasok": e}, "$set": {"updated_at": now_iso()}})
    tpl["pemasok"] = [*(tpl.get("pemasok") or []), e]
    return e


def segmen_kode(tpl: Dict[str, Any], prod: Dict[str, Any]) -> Dict[str, str]:
    """`asal` & `sup` untuk `kode_produk_service.kode_varian`; {} = kode artikelnya sudah memuat keduanya."""
    if not pemasok_di_varian(tpl):
        return {}
    e = entri(tpl, identitas_varian(prod))
    if not e:
        raise _galat(409, "PEMASOK_BELUM_TERDAFTAR", "Pemasok varian ini belum tercatat di artikelnya. Muat ulang lalu ulangi.")
    return {"asal": kps.kode_asal(e["asal"]), "sup": e["kode"]}


def bawa(prod: Dict[str, Any], lama: Optional[Dict[str, Any]]) -> None:
    """Varian yang SUDAH ADA: pemasoknya tidak ikut berubah oleh penyimpanan. Formulir yang tidak mengirim sumbu pemasok (layar
    lama, akun yang tidak boleh melihat pemasok) tidak menghapusnya; yang mengirim nilai lain ditolak 409."""
    ident = identitas_varian(lama)
    if not ident:
        return
    beda = [n for k, n in (("supplier_id", "pemasok"), ("supplier", "pemasok"), ("origin", "asal"))
            if k in prod and str(prod.get(k) or "").strip().casefold() != str(lama.get(k) or "").strip().casefold()]
    if beda or identitas_varian(prod) not in ("", ident):
        raise _galat(409, "IDENTITAS_VARIAN_TETAP", (
            f"Kode {lama.get('sku')} memuat {beda[0] if beda else 'pemasok'} varian ini, jadi tidak bisa diganti. Buat varian baru dari "
            "artikelnya untuk barang dari pemasok lain."))
    prod["variant_options"] = {**(prod.get("variant_options") or {}), SUMBU_PEMASOK: ident}
    for k in ISIAN_PEMASOK:
        if k in lama:
            prod[k] = lama[k]


# ─── pembuat varian pemasok ───────────────────────────────────────────────────────────────────────────────────────────

async def cari(template_id: str, warna: str, mutu: str, identitas: str) -> Optional[Dict[str, Any]]:
    """Varian artikel itu untuk (kode pilihan warna, mutu, identitas pemasok); None bila belum ada."""
    async for p in db.products.find({"template_id": template_id, f"variant_options.{SUMBU_PEMASOK}": identitas,
                                     "variant_options.color": warna}, {"_id": 0}):
        if str(p.get("grade") or kps.GRADE_BAWAAN).strip().upper() == mutu:
            return p
    return None


_BENTUK_USAHA = {"PT", "CV", "UD", "PD", "TBK", "FIRMA", "THE", "LTD", "INC"}


def memuat_pemasok(teks: Any, e: Dict[str, Any]) -> bool:
    """Teks yang dilihat sales & pelanggan (nama warna) menyebut nama atau kode singkat pemasok `e`?"""
    def kata(v: Any) -> set:
        return set(re.findall(r"[A-Z0-9]+", str(v or "").upper()))
    nama = {k for k in kata(e.get("nama")) if len(k) >= 4 and k not in _BENTUK_USAHA}
    return bool(kata(teks) & (nama | {str(e.get("kode") or "").upper()}))


async def _pilihan_warna(tpl: Dict[str, Any], warna: Any, e: Dict[str, Any], actor_name: str) -> Dict[str, Any]:
    """Pilihan warna artikel dari `warna`: kode pilihan yang ada (teks) = "sama dengan warna …", atau `{label, code, value, hex}`
    = warna baru. Tidak pernah dicocokkan otomatis dari namanya (spesifikasi §1.3): nama yang sudah dipakai ditolak."""
    sumbu = next((a for a in tpl.get("axes") or [] if a.get("key") == "color"), None)
    if not sumbu:
        raise _galat(400, "ARTIKEL_TANPA_WARNA", "Artikel ini tidak punya pilihan warna. Tambahkan dulu di artikelnya.")
    if not isinstance(warna, dict):
        kode = str(warna or "").strip().upper()
        opsi = next((o for o in sumbu.get("options") or [] if str(o.get("code") or "").upper() == kode), None)
        if not opsi:
            raise _galat(400, "WARNA_TIDAK_ADA", "Warna itu tidak ada di artikel ini. Pilih warna yang ada, atau tambahkan sebagai warna baru.")
        return opsi
    label = " ".join(str(warna.get("label") or "").split())
    if memuat_pemasok(label, e):
        raise _galat(400, "NAMA_WARNA_MEMUAT_PEMASOK", (
            f"Nama warna “{label}” memuat nama pemasok, padahal nama warna terlihat oleh sales dan pelanggan. Beri nama warna yang tidak "
            "menyebut pemasoknya."))
    kembar = next((o for o in sumbu.get("options") or [] if str(o.get("label") or "").casefold() == label.casefold()), None)
    if kembar:
        raise _galat(409, "NAMA_WARNA_DIPAKAI", (
            f"Nama warna “{label}” sudah dipakai di artikel ini. Pilih “Sama dengan warna {kembar.get('label')}”, atau beri nama lain untuk "
            "warna barunya."), warna=kembar.get("code"))
    from services.catalog_rules import batas_pilihan, normalize_axes
    from services.product_variant_service import family_lock
    async with family_lock(tpl["id"], "warna_varian_pemasok", actor=actor_name):
        kini = await db.product_templates.find_one({"id": tpl["id"]}, {"_id": 0}) or {}
        try:
            axes = normalize_axes([{**a, "options": [*(a.get("options") or []), {**warna, "label": label}]} if a.get("key") == "color" else a
                                   for a in kini.get("axes") or []], batas_pilihan(kini))
        except ValueError as exc:
            raise _galat(400, "WARNA_TIDAK_SAH", str(exc)) from exc
        await db.product_templates.update_one({"id": tpl["id"]}, {"$set": {"axes": axes, "updated_at": now_iso()}})
    return next(a for a in axes if a["key"] == "color")["options"][-1]


async def pastikan(template_id: str, warna: Any, mutu: str, supplier_id: str, *, actor: Dict[str, Any], entity_id: str = "",
                   asal: str = "") -> Dict[str, Any]:
    """Varian artikel `template_id` untuk (warna, mutu, pemasok) → `{produk, dibuat}`: yang sudah ada dipakai, selain itu dibuat.
    `warna` = kode pilihan warna artikel ("sama dengan warna …"), atau `{label, …}` untuk warna baru. Dua orang bersamaan mendapat
    varian yang sama. Harga jual varian baru disalin dari varian warna & mutu yang sama milik pemasok lain dan ditandai untuk
    diperiksa. Dipakai kontrak, barang masuk, dan sample (VP-4, VP-5, VP-8)."""
    from services import grade_variant_service as gvs
    from services import product_template_service as pts
    nama = (actor or {}).get("name") or "Sistem"
    tpl = await db.product_templates.find_one({"id": template_id}, {"_id": 0})
    if not tpl:
        raise _galat(404, "ARTIKEL_TIDAK_ADA", "Artikel tidak ditemukan.")
    if not pemasok_di_varian(tpl):
        raise _galat(409, "ARTIKEL_KODE_PANJANG", (
            f"Artikel {tpl.get('sku_prefix') or tpl.get('name')} belum dipindahkan ke kode pendek, jadi variannya belum bisa dibedakan "
            "menurut pemasok."))
    mutu = gvs._g(mutu) or kps.GRADE_BAWAAN
    e = await pilih(tpl, supplier_id=supplier_id, asal=asal)
    opsi = await _pilihan_warna(tpl, warna, e, nama)
    for i in range(COBA):
        ada = await cari(template_id, opsi["code"], mutu, e["identitas"])
        if ada:
            if not gvs._aktif(ada):
                raise _galat(409, "VARIAN_NONAKTIF", f"Varian {ada.get('sku')} nonaktif. Aktifkan dulu di Data SKU.")
            return {"produk": ada, "dibuat": False}
        try:
            tpl = await db.product_templates.find_one({"id": template_id}, {"_id": 0}) or {}
            if gvs._sumbu(tpl, "grade") is None and mutu != kps.GRADE_BAWAAN or \
                    gvs._sumbu(tpl, "grade") is not None and not gvs._opsi_grade(gvs._sumbu(tpl, "grade"), mutu):
                await gvs._pastikan_sumbu_grade(template_id, mutu, nama)
                tpl = await db.product_templates.find_one({"id": template_id}, {"_id": 0}) or {}
            sumbu = [{**a, "options": [o for o in a["options"] if (o["code"] == opsi["code"] if a["key"] == "color" else
                                                                  o is gvs._opsi_grade(a, mutu))]} for a in tpl.get("axes") or []]
            acuan = await _acuan_harga(template_id, opsi["code"], mutu)
            await pts.generate_variants(template_id, {
                "axes": sumbu, "supplier_id": e["supplier_id"], "asal": e["asal"],
                **({"base_price": acuan["price"]} if acuan else {})}, actor=actor, entity_id=entity_id,
                tinjau=(f"Harga jual disalin dari {acuan['sku']}. Periksa sebelum dijual." if acuan else ""))
            hasil = await cari(template_id, opsi["code"], mutu, e["identitas"])
            if hasil:
                return {"produk": hasil, "dibuat": True}
        except ValueError as exc:
            raise _galat(400, "VARIAN_TIDAK_SAH", str(exc)) from exc
        except HTTPException as exc:
            if not gvs._konflik(exc):   # penolakan aturan tidak diulang; yang diulang hanya kalah cepat dari pembuat lain
                raise
        await asyncio.sleep(JEDA * (i + 1))
    raise _galat(409, "ARTIKEL_SIBUK", "Artikel ini sedang diubah orang lain. Tunggu sebentar lalu ulangi.")


async def _acuan_harga(template_id: str, warna: str, mutu: str) -> Optional[Dict[str, Any]]:
    async for p in db.products.find({"template_id": template_id, "variant_options.color": warna, "price": {"$gt": 0}},
                                    {"_id": 0, "sku": 1, "price": 1, "grade": 1}).sort("versi_pemasok", 1):
        if str(p.get("grade") or kps.GRADE_BAWAAN).strip().upper() == mutu:
            return p
    return None


# ─── INV-VP-01, bagian datanya ────────────────────────────────────────────────────────────────────────────────────────

def periksa_artikel(t: Dict[str, Any], anak: List[Dict[str, Any]], kode: Dict[str, str]) -> List[str]:
    """Satu artikel bersumbu pemasok dan variannya sesuai aturannya? [] = ya. `kode` = identitas → kode singkat di master. Tidak membaca
    database, jadi dipakai juga untuk hasil yang BELUM ditulis (rencana pemindahan VP-2)."""
    out: List[str] = []
    art, daftar = t.get("sku_prefix") or t["id"], t.get("pemasok") or []
    if art != kps.kode_baku(art):
        out.append(f"{art!r}: kodenya memuat spasi atau huruf kecil")
    if kode_pendek(t) and not t.get("kode_baru"):
        out.append(f"{art}: kode pendek tanpa tanda unik (`kode_baru`)")
    for k in ("identitas", "nomor", "kode"):
        if len({e.get(k) for e in daftar}) != len(daftar):
            out.append(f"{art}: dua pemasok ber-{k} sama")
    for e in daftar:
        if e.get("awalan") != awalan(t, e["asal"], e["kode"]):
            out.append(f"{art}: awalan kode {e.get('nama')} tidak sesuai ({e.get('awalan')})")
        if kode.get(e["identitas"], e["kode"]) != e["kode"]:
            out.append(f"{art}: kode singkat {e.get('nama')} di artikel {e['kode']}, di master {kode[e['identitas']]}")
    warna: Dict[int, set] = {}
    nomor: Dict[str, set] = {}
    for p in anak:
        sku, e, d = p.get("sku") or "", entri(t, identitas_varian(p)), kps.urai_kode(p.get("sku") or "")
        if not e or not d or not d["warna"]:
            out.append(f"{sku}: tanpa pemasok yang tercatat di artikelnya" if not e else f"{sku}: bukan kode varian")
            continue
        if sku != kps.kode_baku(sku):
            out.append(f"{sku!r}: kodenya memuat spasi atau huruf kecil")
        if (d["asal"], d["sup"]) != (kps.kode_asal(e["asal"]), e["kode"]) or kps.artikel_pendek(sku) != kps.artikel_pendek(art):
            out.append(f"{sku}: ruas asal/pemasok/artikel kode tidak sama dengan pemasok variannya ({e['kode']})")
        if (int(d["warna"]), d["grade"] or kps.GRADE_BAWAAN) != (int(p.get("nomor_warna") or 0), _mutu(p)):
            out.append(f"{sku}: nomor warna atau mutunya ({_mutu(p)}) beda dengan kodenya")
        if p.get("kelompok_jual") != susun_kelompok(t["id"], int(d["warna"])) or p.get("versi_pemasok") != e["nomor"]:
            out.append(f"{sku}: kelompok jual atau nomor versinya tidak sesuai")
        if SUMBU_PEMASOK in (p.get("variant_attrs") or {}):
            out.append(f"{sku}: pemasok ikut di label varian (terlihat sales)")
        w = str((p.get("variant_options") or {}).get("color") or "")
        warna.setdefault(int(d["warna"]), set()).add(w)
        nomor.setdefault(w, set()).add(int(d["warna"]))
    out += [f"{art}: nomor warna {n:03d} dipakai {len(w)} warna ({', '.join(sorted(w))})" for n, w in warna.items() if len(w) > 1]
    out += [f"{art}: warna {w or '(kosong)'} punya {len(n)} nomor" for w, n in nomor.items() if len(n) > 1]
    return out


async def kode_master() -> Dict[str, str]:
    """Identitas pemasok → kode singkatnya di master."""
    return {kps.identitas_pemasok(s): s["kode_singkat"] async for s in db.suppliers.find({"kode_singkat": {"$gt": ""}}, kps._PROJ_IDENTITAS)}


async def periksa_data(artikel_id: str = "") -> List[str]:
    """Semua artikel bersumbu pemasok (atau satu saja) dan variannya sesuai aturannya, dan salinan kode artikelnya di tempat lain sama
    dengan kodenya? [] = ya. Hanya membaca (`scripts/verify_data_integrity.py`, alat pemindahan VP-2)."""
    out: List[str] = []
    kode = await kode_master()
    async for t in db.product_templates.find({"pemasok": {"$exists": True}, **({"id": artikel_id} if artikel_id else {})},
                                             {"_id": 0, "id": 1, "sku_prefix": 1, "pemasok": 1, "kode_baru": 1}):
        anak = [p async for p in db.products.find({"template_id": t["id"]}, {
            "_id": 0, "sku": 1, "variant_options": 1, "variant_attrs": 1, "nomor_warna": 1, "grade": 1, "kelompok_jual": 1, "versi_pemasok": 1})]
        out += periksa_artikel(t, anak, kode)
    return out if artikel_id else out + await _periksa_salinan()


async def _periksa_salinan() -> List[str]:
    """Kode artikel berformat baru yang disalin ke kain dasar, kain pengganti, spesifikasi, dan tarif masih kode artikelnya sekarang?"""
    from services.kode_migrasi_service import _SALINAN_INDUK
    kode = {t["id"]: t["sku_prefix"] async for t in db.product_templates.find({}, {"_id": 0, "id": 1, "sku_prefix": 1})
            if kps.urai_kode(str(t.get("sku_prefix") or ""))}
    beda = lambda tid, isi: tid in kode and isi and isi != kode[tid]  # noqa: E731
    out: List[str] = []
    for coll, field, q in _SALINAN_INDUK:
        kunci = next(k for k, v in q.items() if v == "{tid}")
        saring = {**{k: v for k, v in q.items() if k != kunci}, kunci: {"$in": sorted(kode)}}
        async for d in db[coll].find(saring, {"_id": 0, "id": 1, kunci: 1, field: 1}):
            if beda(d.get(kunci), d.get(field)):
                out.append(f"{coll} {d.get('id')}: {field} {d[field]}, artikelnya kini {kode[d[kunci]]}")
    async for t in db.product_templates.find({"base_fabric_alts.template_id": {"$in": sorted(kode)}}, {"_id": 0, "id": 1, "base_fabric_alts": 1}):
        out += [f"product_templates {t['id']}: kain pengganti {x['sku_prefix']}, artikelnya kini {kode[x['template_id']]}"
                for x in t["base_fabric_alts"] if beda(x.get("template_id"), x.get("sku_prefix"))]
    return out
