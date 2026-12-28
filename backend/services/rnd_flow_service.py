"""UAT 24 Okt (P3/P4) — aturan alur R&D produk baru yang dipakai `rnd_sample_service` & router.

* P4.2 rantai tahap: handfeel → labdip (wajib merujuk handfeel ACC) → produk baru; proofing hanya di atas kain dasar
  yang sudah lolos. Pengecualian: uji ulang SKU & sampel yang lahir dari pesanan khusus (OD).
* P4.4 Pustaka Warna = KELUARAN labdip: warna target boleh "bebas" (nama + hex + Pantone); saat ACC sistem membuat
  entri Pustaka (kode KN otomatis) atau menautkan ke entri ber-Pantone sama.
* P3.4/P3.5 proofing hanya dari desain ACC berkas lengkap (PNG cetak); labdip wajib punya acuan warna saat
  dikirim ke supplier (G6-A: Pantone, Pustaka Warna, kode warna, atau foto; dulu wajib Pantone).
* P4.6 supplier uji ulang = yang berkontrak untuk produk/induknya; "pernah PO" sebagai pilihan kedua (P4-K1).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from core_utils import new_id, now_iso
from db import db

# Pantone TCX/TPX/TPG (mis. 19-4052 TCX) atau kode coated/uncoated (mis. 186 C, Cool Gray 11 C, Black 6 U).
_PANTONE_FHI = re.compile(r"^\d{2}-\d{4}\s?(TCX|TPX|TPG|TN)$", re.I)
_PANTONE_CU = re.compile(r"^[A-Z0-9][A-Z0-9 .-]{0,24}\s(C|U|CP|UP)$", re.I)
ACC_DESIGN = ("approved", "final_submitted", "active")
#: K-16 (26 Okt) — alasan minimum untuk melanjutkan labdip tanpa handfeel ACC (seragam K-14: 5 huruf).
CHAIN_OVERRIDE_MIN_REASON = 5


class FlowError(ValueError):
    pass


def normalize_pantone(code: str) -> str:
    c = re.sub(r"\s+", " ", str(code or "").strip()).upper()
    if not c:
        return ""
    if c.upper().startswith("PANTONE "):
        c = c[8:].strip()
    if not (_PANTONE_FHI.match(c) or _PANTONE_CU.match(c)):
        raise FlowError(f"Kode Pantone '{code}' tidak sah — contoh: 19-4052 TCX, 14-1064 TPX, 186 C, Cool Gray 11 C.")
    return c


def pantone_of(color: Dict[str, Any]) -> str:
    """Pantone sebuah warna target/pustaka: field `pantone_code`, atau kodenya sendiri bila sistemnya Pantone."""
    c = color or {}
    if c.get("pantone_code"):
        return str(c["pantone_code"]).upper()
    if (c.get("system") or "").upper() in ("TCX", "TPX", "C", "U") and c.get("code"):
        return str(c["code"]).upper()
    return ""


def exempt(payload_or_doc: Dict[str, Any]) -> bool:
    """Aturan rantai produk baru (P4.2) & syarat desain ACC hanya untuk R&D produk baru INISIATIF MD. Tidak berlaku
    untuk uji ulang SKU dan sampel milik pelanggan (pesanan khusus / pesanan penjualan — ber-`customer_id`/`so_id`),
    yang alurnya diatur pesanan itu sendiri."""
    d = payload_or_doc or {}
    return d.get("purpose") == "revalidation" or bool(d.get("product_id") and d.get("revalidation")) \
        or bool(d.get("special_order_id") or d.get("customer_id") or d.get("so_id"))


async def _sample_has_acc(sample: Dict[str, Any], type_code: str) -> bool:
    if sample.get("status") == "decided":
        return True
    return any(r.get("result") == "acc" and (r.get("type_code") or "") in ("", type_code)
               for r in sample.get("rounds") or [])


async def assert_stage_chain(payload: Dict[str, Any], stypes: List[str], spec: Optional[Dict[str, Any]],
                             entity_id: str) -> Dict[str, Any]:
    """P4.2 — kembalikan field rantai (`parent_sample_*`, `stage`) atau tolak urutan yang dilompati."""
    from services import rnd_gate
    stage = "proofing" if "proofing" in stypes else "labdip" if "labdip" in stypes else (stypes[0] if stypes else "")
    out: Dict[str, Any] = {"stage": stage}
    parent_id = str(payload.get("parent_sample_id") or "").strip()
    parent = await db.md_samples.find_one({"id": parent_id}, {"_id": 0}) if parent_id else None
    if parent_id and not parent:
        raise FlowError("Sampel induk tidak ditemukan.")
    if parent:
        if entity_id and parent.get("entity_id") and parent["entity_id"] != entity_id:
            raise FlowError("Sampel induk milik badan usaha lain.")
        out.update({"parent_sample_id": parent["id"], "parent_sample_number": parent.get("number", ""),
                    "parent_stage": parent.get("stage") or ("handfeel" if "handfeel" in (parent.get("sample_types") or []) else "")})
    pol = await rnd_gate.policy(entity_id)
    if exempt(payload) or not bool(pol.get("require_stage_chain", True)):
        return out
    if "labdip" in stypes and "handfeel" not in stypes:
        if not parent or "handfeel" not in (parent.get("sample_types") or []) or not await _sample_has_acc(parent, "handfeel"):
            # Keputusan pemilik K-16 (26 Okt) — labdip produk baru TANPA handfeel ACC BOLEH, dengan peringatan + alasan
            # wajib yang tercatat (dulu form buntu). Tanpa alasan → tetap ditolak dengan pesan yang menyebut jalan keluarnya.
            why = str(payload.get("chain_override_reason") or "").strip()
            if len(why) < CHAIN_OVERRIDE_MIN_REASON:
                raise FlowError(
                    "Labdip produk baru semestinya berasal dari HANDFEEL yang sudah ACC (urutan: handfeel → labdip → "
                    "produk baru). Pilih sampel handfeel induknya, sertakan handfeel di permintaan ini, atau lanjutkan "
                    f"TANPA handfeel ACC dengan menulis alasannya (minimal {CHAIN_OVERRIDE_MIN_REASON} huruf).")
            out["chain_override"] = {
                "missing": "handfeel_acc",
                "label": "Labdip tanpa handfeel ACC",
                "reason": why,
                "parent_sample_id": (parent or {}).get("id", ""),
                "at": now_iso(),
            }
    if "proofing" in stypes:
        tpl_id = (spec or {}).get("base_fabric_template_id") or ""
        if not tpl_id:
            raise FlowError("Proofing/printing wajib memilih KAIN DASAR (woven/knit) yang sudah lolos handfeel/labdip "
                            "atau sudah diproduksi.")
        if not await base_fabric_passed(tpl_id):
            raise FlowError("Kain dasar yang dipilih belum lolos — pilih induk woven/knit yang sudah punya SKU produksi "
                            "atau sampel handfeel/labdip yang sudah ACC.")
        # MP-T3 (K-72) — kain dasar proofing wajib bertahap PFP dan jenis kainnya sama dengan target; menyimpang boleh
        # dengan alasan yang tercatat.
        import domain_registry as dr
        tpl = await db.product_templates.find_one({"id": tpl_id}, {"_id": 0, "name": 1, "stage": 1, "fabric_type": 1}) or {}
        target = (spec or {}).get("target") or {}
        gaps = []
        st = dr.normalize_stage(tpl.get("stage"))
        if st and st != "pfp":
            gaps.append(f"kain dasar harus bertahap PFP; {tpl.get('name') or tpl_id} bertahap "
                        f"{dr.label_of('stage', st) or st}")
        want_ft, have_ft = (target.get("fabric_type") or "").strip(), (tpl.get("fabric_type") or "").strip()
        if want_ft and have_ft and want_ft != have_ft:
            gaps.append(f"jenis kain dasar ({dr.label_of('fabric_type', have_ft) or have_ft}) berbeda dengan target "
                        f"({dr.label_of('fabric_type', want_ft) or want_ft})")
        if gaps:
            why = str(payload.get("base_fabric_override_reason") or "").strip()
            if len(why) < CHAIN_OVERRIDE_MIN_REASON:
                raise FlowError("Proofing: " + "; ".join(gaps) + ". Pilih kain dasar yang sesuai, atau tulis alasan "
                                f"menyimpang (minimal {CHAIN_OVERRIDE_MIN_REASON} huruf).")
            out["base_fabric_override"] = {"missing": gaps, "reason": why, "at": now_iso()}
    return out


async def base_fabric_passed(template_id: str) -> bool:
    """P4.8 — induk kain dasar "lolos": punya SKU berjalan (disetujui/produksi) atau sampel handfeel/labdip ACC."""
    if await db.products.find_one({"template_id": template_id, "lifecycle": {"$in": ["disetujui", "produksi"]}},
                                  {"_id": 0, "id": 1}):
        return True
    spec_ids = [s["id"] async for s in db.md_specs.find({"template_id": template_id}, {"_id": 0, "id": 1})]
    if not spec_ids:
        return False
    return bool(await db.md_samples.find_one(
        {"spec_id": {"$in": spec_ids}, "sample_types": {"$in": ["handfeel", "labdip"]},
         "$or": [{"status": "decided"}, {"rounds.result": "acc"}]}, {"_id": 0, "id": 1}))


async def passed_base_fabrics() -> List[Dict[str, Any]]:
    """Daftar induk woven/knit yang boleh jadi kain dasar proofing (untuk pemilih di form)."""
    # G5-D — aturan sama dengan `base_fabric_passed`, dibaca sekaligus (dulu satu sampai tiga kueri per induk).
    lolos = {r["_id"] for r in await db.products.aggregate([
        {"$match": {"template_id": {"$nin": [None, ""]}, "lifecycle": {"$in": ["disetujui", "produksi"]}}},
        {"$group": {"_id": "$template_id"}}]).to_list(None)}
    acc = {s.get("spec_id") async for s in db.md_samples.find(
        {"sample_types": {"$in": ["handfeel", "labdip"]}, "$or": [{"status": "decided"}, {"rounds.result": "acc"}]},
        {"_id": 0, "spec_id": 1})} - {None, ""}
    if acc:
        lolos |= {s.get("template_id") async for s in db.md_specs.find({"id": {"$in": sorted(acc)}}, {"_id": 0, "template_id": 1})}
    return [t async for t in db.product_templates.find(
        {"status": "active"}, {"_id": 0, "id": 1, "name": 1, "sku_prefix": 1, "fabric_type": 1, "stage": 1}) if t["id"] in lolos]


async def assert_design_usable(design_id: str, *, for_send: bool) -> None:
    """P3.4 — proofing hanya dari desain ACC; saat dikirim ke supplier, berkas final + PNG cetak wajib lengkap."""
    if not design_id:
        return
    d = await db.design_gallery.find_one({"id": design_id}, {"_id": 0})
    if not d:
        raise FlowError("Desain proofing tidak ditemukan.")
    if (d.get("status") or "draft") not in ACC_DESIGN:
        raise FlowError(f"Desain {d.get('code') or ''} belum ACC — proofing hanya dari desain yang sudah disetujui.")
    if for_send:
        from services import design_studio_service as studio
        req = studio.final_requirement(d)
        if d.get("status") == "approved":
            # MP-T3 — dulu pesan yang sama dengan "berkas belum lengkap" walau berkasnya sudah lengkap.
            raise FlowError(
                f"Desain {d.get('code') or ''} sudah disetujui tetapi berkas final belum diajukan. Unggah mockup, file "
                "asli, dan gambar cetak (bila belum), lalu tekan \"Ajukan final\" di Studio Desain.")
        if not req.get("complete"):
            raise FlowError(
                f"Desain {d.get('code') or ''} belum menyerahkan berkas final lengkap (mockup, file asli, dan PNG cetak). "
                "Surat perintah proofing ke supplier wajib membawa gambar pattern yang dicetak.")


def foto_warna(sample: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Foto pesanan (contoh kain, swatch) yang dibawa permintaan sample; berkas selain gambar bukan acuan warna."""
    return [f for b in sample.get("order_briefs") or [] for f in b.get("references") or []
            if str(f.get("content_type") or "").startswith("image/")]


def assert_acuan_warna(sample: Dict[str, Any]) -> None:
    """G6-A (permintaan pemilik) — pencelup harus punya acuan warna: kode Pantone, warna Pustaka, kode warna dari pemilih,
    atau foto. Dulu kode Pantone saja yang diterima, sehingga labdip dari foto pelanggan tertahan."""
    ct = sample.get("color_target") or {}
    if pantone_of(ct) or ct.get("color_id") or ct.get("hex") or foto_warna(sample):
        return
    raise FlowError(f"Labdip {sample.get('number', '')} belum punya acuan warna. Pilih warna dari Pustaka, isi kode Pantone, "
                    "pilih warnanya di pemilih warna, atau tambahkan foto contoh kain di pesanannya.")


async def _next_kn_code(name: str) -> str:
    base = re.sub(r"[^A-Z]", "", (name or "").upper())[:3] or "WRN"
    n = 1
    while True:
        code = f"KN-{base}-{n:02d}"
        if not await db.color_library.find_one({"code": code}, {"_id": 0, "id": 1}):
            return code
        n += 1


#: Nama untuk warna labdip yang tidak diberi nama (contohnya hanya foto atau kode warna). Bukan nama yang bisa dibandingkan.
NAMA_WARNA_LABDIP = "Warna labdip"


SAMA, RAGU, BEDA = "sama", "ragu", "beda"


def _baku(v: Any) -> str:
    return " ".join(str(v or "").casefold().split())


def _rapi(v: Any) -> str:
    """Nama warna untuk dibandingkan: tanpa beda huruf besar, tanda baca, dan spasi ("Biru-Dongker" = "BIRU  DONGKER")."""
    return " ".join(re.sub(r"[^\w]+|_+", " ", unicodedata.normalize("NFKC", str(v or "")).casefold()).split())


def _tanpa_kode(nama: str) -> str:
    """Nama tanpa kode pabriknya ("navy 5a" → "navy"). "" = isinya hanya kode ("10", "a 1"), jadi tidak menyebut warna."""
    return " ".join(k for k in nama.split() if len(k) > 1 and not any(h.isdigit() for h in k))


def _nomor_pantone(v: Any) -> str:
    """Nomor Pantone tanpa akhiran bahannya: 19-4027 TCX (kain) dan 19-4027 TPX (kertas) = warna yang sama."""
    return re.sub(r"\s*(TCX|TPX|TPG|TN|TSX)$", "", " ".join(str(v or "").upper().replace("PANTONE", "").split()))


async def _pustaka_varian(barang: Dict[str, Any]) -> Dict[str, Any]:
    """Warna Pustaka milik varian: kode pilihannya memang kode Pustaka. {} = belum terhubung. `color_id` rancangan produk tidak dibaca:
    isinya disalin dari warna targetnya sendiri. `pustaka_id` = id yang memang milik warna itu (membandingkan dua warna target)."""
    kode = [k for k in (barang.get("color_code"), (barang.get("variant_options") or {}).get("color")) if k]
    saring = {"id": barang["pustaka_id"]} if barang.get("pustaka_id") else {"code": {"$in": kode}} if kode else None
    return (await db.color_library.find_one(saring, {"_id": 0}) if saring else None) or {}


async def banding_warna(target: Dict[str, Any], barang: Dict[str, Any]) -> str:
    """Apakah warna target (labdip atau Pustaka) = warna varian `barang` (sesudah `catalog_rules.combination`)? SATU aturan untuk menyimpan
    spesifikasi, memutus pemenang, dan ACC: id Pustaka, lalu Pantone, lalu nama yang sudah dirapikan.
      * SAMA — juga bila warnanya tidak bernama (contoh foto saja): tidak ada yang bisa dibandingkan;
      * RAGU — namanya sama tanpa kode pabriknya ("NAVY" dan "NAVY 5A"), salah satunya hanya berupa kode, atau namanya sama tetapi
        Pantone-nya beda, atau yang diketahui hanya nomor Pantone-nya: orangnya yang menegaskan;
      * BEDA — selain itu."""
    target, pilihan = target or {}, (barang.get("variant_options") or {}).get("color")
    if not pilihan:
        return SAMA
    pustaka = await _pustaka_varian(barang)
    if target.get("color_id") and target["color_id"] == pustaka.get("id"):
        return SAMA
    kode = {_baku(barang.get("color_code")), _baku(pilihan)} - {""}
    if _baku(target.get("code")) in kode:
        return SAMA
    pantone, milik = pantone_of(target), pantone_of(pustaka)
    if pantone and milik and _nomor_pantone(pantone) == _nomor_pantone(milik):
        return SAMA
    nama_varian = {_rapi(barang.get("color_name")), _rapi(barang.get("color_code")), _rapi(pilihan)} - {""}
    if pantone and not milik:
        async for c in db.color_library.find({"pantone_code": pantone}, {"_id": 0, "code": 1, "name": 1}):
            if _baku(c.get("code")) in kode or _rapi(c.get("name")) in nama_varian:
                return SAMA
    nama = _rapi(target.get("name"))
    if nama and nama in nama_varian:
        return RAGU if pantone and milik else SAMA
    if not pantone and nama in ("", _rapi(NAMA_WARNA_LABDIP)):
        return SAMA
    if nama in ("", _rapi(NAMA_WARNA_LABDIP), _rapi(pantone)):   # hanya nomor Pantone
        return BEDA if milik else RAGU
    dasar, dasar_varian = _tanpa_kode(nama), _tanpa_kode(_rapi(barang.get("color_name") or barang.get("color_code") or pilihan))
    return RAGU if not dasar or not dasar_varian or dasar == dasar_varian else BEDA


def _sebut(nama: Any, kode: Any) -> str:
    return f"“{str(nama or kode or '').strip()}”" + (f" ({kode})" if kode and nama and _baku(kode) != _baku(nama) else "")


def pesan_warna_beda(target: Dict[str, Any], barang: Dict[str, Any], sumber: str = "Warna labdip") -> str:
    return (f"{sumber} {_sebut(target.get('name'), target.get('code'))} berbeda dari varian yang dipilih, "
            f"{_sebut(barang.get('color_name'), (barang.get('variant_options') or {}).get('color'))}. "
            f"Di spesifikasinya, pilih varian berwarna {str(target.get('name') or target.get('code')).strip()}; bila belum ada, buat dulu lewat "
            "Warna baru dari labdip di pilihan variannya.")


def pesan_warna_ragu(target: Dict[str, Any], barang: Dict[str, Any], sumber: str = "Warna labdip") -> str:
    return (f"{sumber} {_sebut(target.get('name'), target.get('code'))}, sedangkan varian yang dipilih "
            f"{_sebut(barang.get('color_name'), (barang.get('variant_options') or {}).get('color'))}. Pastikan keduanya memang warna yang sama.")


def catat_tegas(target: Dict[str, Any], barang: Dict[str, Any], pelaku: str) -> Dict[str, Any]:
    """Penegasan orang bahwa warna ini = varian itu; disimpan di spesifikasi supaya tidak ditanyakan lagi."""
    return {"warna": _rapi(target.get("name")), "varian": (barang.get("variant_options") or {}).get("color") or "", "by": pelaku, "at": now_iso()}


def sudah_ditegaskan(spec: Dict[str, Any], target: Dict[str, Any], barang: Dict[str, Any]) -> bool:
    t = (spec or {}).get("warna_ditegaskan") or {}
    return bool(t) and (t.get("warna"), t.get("varian")) == (_rapi(target.get("name")), (barang.get("variant_options") or {}).get("color") or "")


def _jenis(sample: Dict[str, Any]) -> List[str]:
    return list(sample.get("sample_types") or []) or [sample.get("sample_type") or ""]


async def acuan_warna(spec: Dict[str, Any], sample: Optional[Dict[str, Any]] = None) -> Tuple[Dict[str, Any], str]:
    """(warna yang harus sama dengan variannya, sebutannya di pesan) untuk satu spesifikasi. SATU jawaban untuk layar, pemeriksaan di muka,
    dan ACC-nya. `sample` = sample yang sedang diputus.

    * Labdip yang sedang diputus → warnanya sendiri.
    * Selain itu labdip spesifikasinya: yang menang, lalu yang punya hasil ACC, lalu yang terbaru; yang dibatalkan dan uji ulang barang lama
      tidak ikut. Labdip yang warnanya bukan lagi warna target sekarang (milik sample yang diputus, atau spesifikasinya) = labdip lama:
      tidak menentukan apa pun. Semuanya lama → warna target sekarang.
    * Tanpa labdip → {} (tidak ada yang dibandingkan)."""
    if sample and "labdip" in _jenis(sample) and sample.get("purpose") != "revalidation" and sample.get("status") != "decided":
        return (await warna_labdip_nanti(sample) or sample.get("color_target") or {}), "Warna labdip"
    if not (spec or {}).get("id"):
        return {}, ""
    rows = await db.md_samples.find({"spec_id": spec["id"], "status": {"$ne": "cancelled"}, "purpose": {"$ne": "revalidation"},
                                     "$or": [{"sample_types": "labdip"}, {"sample_type": "labdip"}]},
                                    {"_id": 0, "color_target": 1, "rounds.result": 1, "created_at": 1, "status": 1, "decision.decided_at": 1}).to_list(50)
    kini = (sample or {}).get("color_target") or spec.get("color_target") or {}
    rows.sort(key=lambda r: (r.get("status") == "decided", str((r.get("decision") or {}).get("decided_at") or ""),
                             any(x.get("result") == "acc" for x in r.get("rounds") or []), str(r.get("created_at") or "")), reverse=True)
    for r in rows:
        ct = r.get("color_target") or {}
        if not kini or await banding_warna(ct, {"pustaka_id": kini.get("color_id"), "color_code": kini.get("code"), "color_name": kini.get("name"),
                                                "variant_options": {"color": kini.get("code") or kini.get("name")}}) != BEDA:
            return ct, "Warna labdip"
    return (kini, "Warna target") if rows else ({}, "")


async def _warna_pantone_sama(pantone: str) -> Optional[Dict[str, Any]]:
    return await db.color_library.find_one({"pantone_code": pantone, "status": {"$ne": "inactive"}}, {"_id": 0}) if pantone else None


async def warna_labdip_nanti(sample: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """G1-H (X1-05) — warna yang AKAN dipakai spesifikasi bila labdip ini di-ACC (aturan `color_from_labdip`), tanpa menulis."""
    ct = sample.get("color_target") or {}
    if ct.get("color_id") or not (ct.get("name") or ct.get("hex")):
        return None
    pantone = pantone_of(ct)
    ada = await _warna_pantone_sama(pantone) or {}
    return {"color_id": ada.get("id", ""), "code": ada.get("code", ""), "hex": ada.get("hex") or ct.get("hex") or "#888888",
            "name": ada.get("name") or ct.get("name") or pantone or NAMA_WARNA_LABDIP, "pantone_code": pantone}


async def color_from_labdip(sample: Dict[str, Any], actor_name: str) -> Optional[Dict[str, Any]]:
    """P4.4 — warna target bebas di labdip yang di-ACC → entri Pustaka Warna (atau tautan ke Pantone yang sama).
    Mengembalikan snapshot warna baru untuk `color_target` sampel & spesifikasinya; None bila tidak perlu."""
    ct = sample.get("color_target") or {}
    if ct.get("color_id") or not (ct.get("name") or ct.get("hex")):
        return None
    pantone = pantone_of(ct)
    existing = await _warna_pantone_sama(pantone)
    linked = bool(existing)
    existing = existing or await db.color_library.find_one({"source.kind": "labdip", "source.sample_id": sample["id"]}, {"_id": 0})   # prosesnya sempat mati
    if not existing:
        from services import color_service
        existing = await color_service.create_color({
            "code": await _next_kn_code(ct.get("name") or ""), "name": ct.get("name") or pantone or NAMA_WARNA_LABDIP,
            "hex": ct.get("hex") or "#888888", "system": "KN", "pantone_code": pantone,
            "family": ct.get("family") or ""}, actor_name)
        await db.color_library.update_one({"id": existing["id"]}, {"$set": {
            "source": {"kind": "labdip", "sample_id": sample["id"], "sample_number": sample.get("number", ""),
                       "at": now_iso()}}})
    snap = {"color_id": existing["id"], "code": existing.get("code", ""), "name": existing.get("name", ""),
            "hex": existing.get("hex", ""), "pantone_code": pantone or existing.get("pantone_code", "")}
    await db.md_samples.update_one({"id": sample["id"]}, {"$set": {"color_target": snap, "updated_at": now_iso()}})
    if sample.get("spec_id"):
        await db.md_specs.update_one({"id": sample["spec_id"]}, {"$set": {"color_target": snap, "updated_at": now_iso()}})
    return {**snap, "linked_existing": linked}


async def contract_partners(product_id: str, q: str = "") -> List[Dict[str, Any]]:
    """P4.6/P4-K1 — supplier uji ulang: yang BERKONTRAK untuk produk/induknya, lalu yang PERNAH PO (berlabel)."""
    prod = await db.products.find_one({"id": product_id}, {"_id": 0, "id": 1, "template_id": 1}) if product_id else None
    if not prod:
        return []
    keys = [prod["id"]] + ([prod["template_id"]] if prod.get("template_id") else [])
    out: Dict[str, Dict[str, Any]] = {}
    async for c in db.supplier_contracts.find(
            {"$or": [{"product_id": {"$in": keys}}, {"template_id": {"$in": keys}}],
             "status": {"$nin": ["cancelled", "expired", "inactive"]},
             "contract_type": {"$in": ["purchase", "makloon", None, ""]}},
            {"_id": 0, "partner_id": 1, "supplier_id": 1, "partner_name": 1, "supplier_name": 1, "number": 1,
             "contract_number": 1, "contract_type": 1, "partner_kind": 1}):
        pid = c.get("partner_id") or c.get("supplier_id")
        if pid and pid not in out:
            kind = c.get("partner_kind") or ("makloon" if c.get("contract_type") == "makloon" else "supplier")
            out[pid] = {"id": pid, "name": c.get("partner_name") or c.get("supplier_name") or pid, "partner_kind": kind,
                        "basis": "contract", "basis_label": f"Kontrak {c.get('number') or c.get('contract_number') or ''}".strip()}
    async for po in db.purchase_orders.find({"items.product_id": prod["id"], "status": {"$nin": ["cancelled", "draft"]}},
                                            {"_id": 0, "supplier_id": 1, "supplier_name": 1, "po_number": 1}).sort("created_at", -1):
        sid = po.get("supplier_id")
        if sid and sid not in out:
            out[sid] = {"id": sid, "name": po.get("supplier_name") or sid, "partner_kind": "supplier",
                        "basis": "po_history", "basis_label": f"Pernah PO ({po.get('po_number') or ''}) — tanpa kontrak"}
    rows = list(out.values())
    if q:
        rows = [r for r in rows if q.lower() in (r["name"] or "").lower()]
    if rows:
        codes = {s["id"]: s.get("code", "") async for s in db.suppliers.find({"id": {"$in": [r["id"] for r in rows]}},
                                                                            {"_id": 0, "id": 1, "code": 1})}
        for r in rows:
            r["code"] = codes.get(r["id"], "")
    return sorted(rows, key=lambda r: (r["basis"] != "contract", r["name"]))
