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
                            `<id artikel>:<nomor warna>:<mutu>` (`products.kelompok_jual`).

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


def susun_kelompok(template_id: str, nomor_warna: int, grade: Any) -> str:
    return f"{template_id}:{int(nomor_warna):03d}:{str(grade or '').strip().upper() or kps.GRADE_BAWAAN}"


def kelompok_jual(prod: Dict[str, Any]) -> str:
    """Kunci kelompok jual satu barang, selalu terisi: barang yang artikelnya belum bersumbu pemasok menjadi kelompoknya
    sendiri, jadi pembaca di sisi penjualan cukup memakai satu kunci ini untuk semua barang."""
    return str(prod.get("kelompok_jual") or f"satu:{prod.get('id') or ''}")


async def saudara_versi(prod: Dict[str, Any], proj: Optional[Dict[str, int]] = None) -> List[Dict[str, Any]]:
    """Semua varian satu kelompok jual (termasuk barang ini sendiri), urut versi pemasok. Hanya membaca."""
    if not prod.get("kelompok_jual"):
        return [prod]
    rows = [p async for p in db.products.find({"kelompok_jual": prod["kelompok_jual"]}, proj or {"_id": 0})]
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

async def periksa_data(artikel_id: str = "") -> List[str]:
    """Semua artikel bersumbu pemasok (atau satu saja) dan variannya sesuai aturannya? [] = ya. Hanya membaca
    (`scripts/verify_data_integrity.py`, alat pemindahan VP-2)."""
    out: List[str] = []
    kode = {}
    async for s in db.suppliers.find({"kode_singkat": {"$gt": ""}}, kps._PROJ_IDENTITAS):
        kode[kps.identitas_pemasok(s)] = s["kode_singkat"]
    async for t in db.product_templates.find({"pemasok": {"$exists": True}, **({"id": artikel_id} if artikel_id else {})}, {"_id": 0, "id": 1, "sku_prefix": 1, "pemasok": 1, "kode_baru": 1}):
        art, daftar = t.get("sku_prefix") or t["id"], t.get("pemasok") or []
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
        async for p in db.products.find({"template_id": t["id"]}, {
                "_id": 0, "sku": 1, "variant_options": 1, "variant_attrs": 1, "nomor_warna": 1, "grade": 1, "kelompok_jual": 1,
                "versi_pemasok": 1, "supplier_id": 1, "origin": 1}):
            sku, e, d = p.get("sku") or "", entri(t, identitas_varian(p)), kps.urai_kode(p.get("sku") or "")
            if not e or not d or not d["warna"]:
                out.append(f"{sku}: tanpa pemasok yang tercatat di artikelnya" if not e else f"{sku}: bukan kode varian")
                continue
            if (d["asal"], d["sup"]) != (kps.kode_asal(e["asal"]), e["kode"]) or kps.artikel_pendek(sku) != kps.artikel_pendek(art):
                out.append(f"{sku}: ruas asal/pemasok/artikel kode tidak sama dengan pemasok variannya ({e['kode']})")
            if (int(d["warna"]), d["grade"] or kps.GRADE_BAWAAN) != (int(p.get("nomor_warna") or 0), str(p.get("grade") or "A").upper()):
                out.append(f"{sku}: nomor warna atau mutunya beda dengan kodenya")
            if p.get("kelompok_jual") != susun_kelompok(t["id"], int(d["warna"]), p.get("grade")) or p.get("versi_pemasok") != e["nomor"]:
                out.append(f"{sku}: kelompok jual atau nomor versinya tidak sesuai")
            if SUMBU_PEMASOK in (p.get("variant_attrs") or {}):
                out.append(f"{sku}: pemasok ikut di label varian (terlihat sales)")
            w = str((p.get("variant_options") or {}).get("color") or "")
            warna.setdefault(int(d["warna"]), set()).add(w)
            nomor.setdefault(w, set()).add(int(d["warna"]))
        out += [f"{art}: nomor warna {n:03d} dipakai {len(w)} warna ({', '.join(sorted(w))})" for n, w in warna.items() if len(w) > 1]
        out += [f"{art}: warna {w} punya {len(n)} nomor" for w, n in nomor.items() if len(n) > 1]
    return out
