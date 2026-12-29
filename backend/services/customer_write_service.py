"""PLG-T4 — PINTU TULIS TUNGGAL pelanggan (toko): buat, ubah, dan cek kembar lintas PT.

Rancangan `docs/superpowers/specs/2026-12-11-pelanggan-toko-design.md` §6.2, §6.7, §7 F1. Pemanggil: `POST/PATCH
/api/customers` (form CRM, kasir, HP sales), impor dan konversi lead (Task 5), skrip. Yang BUKAN di sini:
  * pemegang + PT pengelola sesudah toko dibuat → pintu `customer_ownership` (tombol Pindah Sales);
  * alamat sesudah toko dibuat → `routers/customer_addresses` (CAS `addresses_rev`).

Buat (`create_customer`): nama toko sah dan ≠ PIC (`periksa_nama_toko`), `name_key`, HP baku wajib (kecuali pelanggan
umum), NPWP + `npwp_digits`, data pajak (`tax_config_service`), segmen tertutup, pemegang (sales pembuat = dirinya; peran
lain memilih), pemegang + anggota tim aktif di daftar sales PT, badan usaha grup ditolak, cek kembar lintas PT menurut
pengaturan PT, kode atomik, baris riwayat pemilik pertama, jejak `customer_created`.

Ubah (`update_customer`): aturan hanya diperiksa untuk isian yang BERUBAH — data lama yang belum dirapikan (HP `08…`,
tanpa `name_key`, segmen lama) tidak mengunci penyuntingan isian lain (anti-sasaran spec §3).
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException
from pydantic import ValidationError
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from core_utils import new_id, next_doc_number, now_iso, safe_doc
from db import db
from services import customer_ownership as co
from services.customer_identity import (SEGMENTS, assert_customer_usable, email_baku, kunci_nama, npwp_digits,
                                        periksa_nama_toko, phone_baku)
from services.kota import sama_kota
from services.text_normalize import nama_orang

logger = logging.getLogger(__name__)

#: sumber → jenis baris riwayat pemilik pertama (`customer_ownership.buka_riwayat`).
SUMBER_KIND = {"form": "buat", "impor": "impor", "lead": "lead", "skrip": "buat"}
LOT_POLICIES = ("", "prefer_single", "strict_single", "allow_mixed")
ALASAN_MIN_HURUF = 5
#: sebab kembar → kunci pengaturan kebijakannya (`config_catalog_pelanggan`); `nama_kota` selalu peringatan.
_KUNCI_KEBIJAKAN = {"hp": "pelanggan.hp_kembar", "npwp": "pelanggan.npwp_kembar"}
_TINGKAT = {"biarkan": 0, "peringatan": 1, "tolak": 2}
_KODE_ULANG = 3        # nomor pelanggan bentrok `uq_code` → ambil nomor lagi, paling banyak 3 kali
_KEMBAR_MAKS = 20      # baris cocokan yang dikirim ke layar (kebijakan tetap dinilai atas semua cocokan)

PESAN_KEMBAR = ("Mungkin toko ini sudah terdaftar. Periksa daftar di bawah; bila memang toko berbeda, tulis alasannya "
                "lalu simpan lagi.")
PESAN_DITOLAK = "HP atau NPWP ini sudah dipakai pelanggan lain, dan pengaturan menolak pelanggan kembar."
PESAN_PEMBUAT = "Sales pembuat menjadi pemegang toko; pemegang lain diatur lewat Pindah Sales."
PESAN_PINDAH = "Ubah PT atau sales lewat tombol Pindah Sales."
PESAN_HP_WAJIB = "Nomor HP/WhatsApp PIC toko wajib diisi."
PESAN_PIC_WAJIB = "Nama PIC toko (pihak pelanggan) wajib diisi."
PESAN_KOTA_WAJIB = "Pilih kota toko lebih dulu. Alamat lengkapnya boleh menyusul."
PESAN_PILIH_SALES = "Pilih Sales penanggung jawab (PIC internal) untuk pelanggan ini."
PESAN_TIM_PIC = "PIC tim sales harus sama dengan sales penanggung jawab."
PESAN_TIM_IZIN = "Tim sales hanya bisa diubah sales pemegang toko atau pengguna berizin Pindah Sales."
PESAN_STATUS_KREDIT = "Plafon dan blokir kredit diubah lewat pengajuan perubahan kredit."
#: kode `GANTI_BERSAING` = kode balapan pintu kepemilikan; kalimatnya sendiri (pesan pintu itu menyebut titipan).
PESAN_PEMEGANG_BERUBAH = "Pemegang toko ini baru saja berubah. Muat ulang lalu simpan lagi."


def _galat(status: int, code: str, message: str, **data: Any) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message, **data})


def _kosong(v: Any) -> bool:
    return v is None or v == "" or v == [] or v == {}


def _sama(a: Any, b: Any) -> bool:
    return (_kosong(a) and _kosong(b)) or a == b


def _bentuk_hp(hp: str) -> List[str]:
    """HP baku `62…` + bentuk lama `0…` (data lama yang belum dirapikan tetap tertangkap cek kembar)."""
    return [hp, "0" + hp[2:]] if hp.startswith("62") else [hp]


def _hp_aman(raw: Any) -> str:
    try:
        return phone_baku(str(raw or ""))
    except ValueError:
        return str(raw or "")


def _hp(raw: Any) -> str:
    try:
        return phone_baku(str(raw or ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


def _model(cls: Any, nilai: Any, label: str) -> Dict[str, Any]:
    """Isian bersarang dari pemanggil non-HTTP (impor/lead/skrip) diperiksa model yang sama dengan form."""
    try:
        return cls.model_validate(nilai.model_dump() if hasattr(nilai, "model_dump") else nilai).model_dump()
    except ValidationError:
        raise HTTPException(status_code=400, detail=f"Isian {label} tidak sah.") from None


def _segmen(nilai: Any) -> str:
    s = str(nilai or "").strip()
    if not s:
        return "Retail"
    hit = next((x for x in SEGMENTS if x.casefold() == s.casefold()), None)
    if not hit:
        raise HTTPException(status_code=400, detail=f"Segmen pelanggan harus salah satu dari: {', '.join(SEGMENTS)}.")
    return hit


def _tags(nilai: Any) -> List[str]:
    return [str(t).strip() for t in (nilai or []) if str(t or "").strip()]


async def _nama_user(user_id: str) -> str:
    if not user_id:
        return ""
    return ((await db.users.find_one({"id": user_id}, {"_id": 0, "name": 1})) or {}).get("name") or ""


async def periksa_pajak(isian: Dict[str, Any], entity_id: str, *, lama: Optional[Dict[str, Any]] = None,
                        pelaku: Optional[Dict[str, Any]] = None) -> List[str]:
    """TX-T1 (K-33) — periksa `npwp` dan `tax_profile` (di tempat); kembalikan peringatan bentuk (`tax_data_warnings`).
    Bentuk angka/huruf yang salah → 400; jumlah digit yang menyimpang hanya peringatan (konfirmasi konsultan pajak).
    Kode transaksi pelanggan harus ada di daftar kode PT pelanggan. (Dipindah dari router PLG-T4.)"""
    from services import tax_config_service as tcs
    peringatan: List[str] = []
    try:
        if isian.get("npwp"):
            isian["npwp"], warn = tcs.periksa_npwp(isian["npwp"])
            peringatan += warn
        if "tax_profile" in isian:
            aturan = await tcs.tax_settings(entity_id or "")
            isian["tax_profile"], warn = tcs.periksa_profil_pajak(
                isian["tax_profile"], kode_diizinkan=aturan["kode_transaksi_diizinkan"])
            peringatan += warn
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    if "tax_profile" in isian:   # PP-10 — tanda "tanpa PPN" hanya oleh yang berizin, dan beralasan
        from services import cara_bayar_toko
        await cara_bayar_toko.periksa_tanda_ppn(isian["tax_profile"], lama, pelaku or {})
    return peringatan


# ── Cek kembar ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def _nama_pt_banyak(ids: Iterable[str]) -> Dict[str, str]:
    want = sorted({i for i in ids if i})
    if not want:
        return {}
    return {e["id"]: (e.get("legal_name") or e.get("name") or e.get("short_name") or "")
            async for e in db.business_entities.find({"id": {"$in": want}},
                                                     {"_id": 0, "id": 1, "legal_name": 1, "name": 1, "short_name": 1})}


async def cari_kembar(*, name_key: str, city: str, phone: str, npwp_digits: str,
                      kecuali_id: str = "") -> List[Dict[str, Any]]:
    """Pelanggan lain di SEMUA PT (`status != merged`, bukan pelanggan umum) yang HP-nya sama, `npwp_digits`-nya sama (tidak
    kosong), atau `name_key` + kota sama (lewat `kota.sama_kota`). Kriteria yang kosong tidak dipakai. Baris tanpa angka uang:
    `{id, code, name, city, entity_id, entity_name, assigned_sales_name, sebab: [hp|npwp|nama_kota]}`.

    Cocokan HP/NPWP diambil SEMUA (penentu kebijakan per PT, bisa `tolak`); cocokan nama + kota saja paling banyak
    `_KEMBAR_MAKS` (kebijakannya selalu peringatan — satu sudah cukup), jadi nama yang umum tidak bisa mendorong cocokan
    HP/NPWP keluar dari penilaian (perbaikan tinjauan 1). Batas daftar tampil dipasang `periksa_kembar`."""
    kota = (city or "").strip()
    dasar: Dict[str, Any] = {"status": {"$ne": "merged"}, "shared_walk_in": {"$ne": True}}
    if kecuali_id:
        dasar["id"] = {"$ne": kecuali_id}
    proj = {"_id": 0, "id": 1, "code": 1, "name": 1, "city": 1, "entity_id": 1, "phone": 1, "npwp_digits": 1,
            "name_key": 1, "assigned_sales_id": 1, "assigned_sales_name": 1}
    keras = ([{"phone": {"$in": _bentuk_hp(phone)}}] if phone else []) \
        + ([{"npwp_digits": npwp_digits}] if npwp_digits else [])
    rows: Dict[str, Dict[str, Any]] = {}
    if keras:
        for r in await db.customers.find({**dasar, "$or": keras}, proj).sort("created_at", 1).to_list(None):
            rows[r["id"]] = r
    if name_key and kota:
        # G1-D — kota dibandingkan lewat satu penyeragam ("Kota Bandung" = "Bandung"), jadi disaring sesudah dibaca.
        cocok = 0
        async for r in db.customers.find({**dasar, "name_key": name_key}, proj).sort("created_at", 1):
            if not sama_kota(r.get("city"), kota):
                continue
            rows.setdefault(r["id"], r)
            cocok += 1
            if cocok >= _KEMBAR_MAKS:
                break
    if not rows:
        return []
    nama_pt = await _nama_pt_banyak(r.get("entity_id") for r in rows.values())
    tanpa_nama = sorted({r["assigned_sales_id"] for r in rows.values()
                         if r.get("assigned_sales_id") and not r.get("assigned_sales_name")})
    nama_sales = {u["id"]: u.get("name") or "" async for u in db.users.find({"id": {"$in": tanpa_nama}},
                                                                             {"_id": 0, "id": 1, "name": 1})} \
        if tanpa_nama else {}
    out: List[Dict[str, Any]] = []
    for r in rows.values():
        sebab = []
        if phone and r.get("phone") in _bentuk_hp(phone):
            sebab.append("hp")
        if npwp_digits and r.get("npwp_digits") == npwp_digits:
            sebab.append("npwp")
        if name_key and kota and r.get("name_key") == name_key and sama_kota(r.get("city"), kota):
            sebab.append("nama_kota")
        if not sebab:
            continue
        out.append({"id": r["id"], "code": r.get("code") or "", "name": r.get("name") or "", "city": r.get("city") or "",
                    "entity_id": r.get("entity_id") or "", "entity_name": nama_pt.get(r.get("entity_id") or "", ""),
                    "assigned_sales_name": r.get("assigned_sales_name") or nama_sales.get(r.get("assigned_sales_id"), ""),
                    "sebab": sebab})
    return out


async def periksa_kembar(cocok: List[Dict[str, Any]], *, entity_id: str, alasan_kembar: str) -> List[Dict[str, Any]]:
    """Kebijakan per sebab (pengaturan PT `entity_id`): `hp` → `pelanggan.hp_kembar`, `npwp` → `pelanggan.npwp_kembar`,
    `nama_kota` → selalu peringatan. Kebijakan dinilai atas SEMUA cocokan; baris diurutkan paling berat dulu dan hanya
    `_KEMBAR_MAKS` baris pertama yang dikirim ke layar. Ada yang `tolak` → 409 `KEMBAR_DITOLAK`; ada peringatan dan alasan
    < 5 huruf → 409 `KEMUNGKINAN_KEMBAR` (`kembar`); selain itu cocokan (urut berat) dikembalikan."""
    if not cocok:
        return []
    from services.nilai_pengaturan import nilai
    kebijakan = {sebab: str(await nilai(kunci, entity_id) or "peringatan") for sebab, kunci in _KUNCI_KEBIJAKAN.items()}
    kebijakan["nama_kota"] = "peringatan"

    def berat(r: Dict[str, Any]) -> int:
        return max(_TINGKAT.get(kebijakan.get(s, "peringatan"), 1) for s in r["sebab"])
    urut = sorted(cocok, key=berat, reverse=True)      # stabil: urutan asal (tertua dulu) dalam tingkat yang sama
    tingkat = berat(urut[0])
    if tingkat >= _TINGKAT["tolak"]:
        raise _galat(409, "KEMBAR_DITOLAK", PESAN_DITOLAK, kembar=urut[:_KEMBAR_MAKS])
    if tingkat == _TINGKAT["peringatan"] and co.jumlah_huruf(alasan_kembar) < ALASAN_MIN_HURUF:
        raise _galat(409, "KEMUNGKINAN_KEMBAR", PESAN_KEMBAR, kembar=urut[:_KEMBAR_MAKS])
    return urut


def _kembar_diakui(cocok: List[Dict[str, Any]], alasan: str, actor: Dict[str, Any], pada: str) -> Dict[str, Any]:
    return {"alasan": alasan, "ids": [r["id"] for r in cocok], "oleh_id": actor.get("id") or "", "pada": pada}


# ── Buat ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _pemegang(data: Dict[str, Any], actor: Dict[str, Any]) -> tuple:
    """(id pemegang, tim mentah). Cakupan data pelaku bukan "semua" (sales) → pelaku sendiri; isian pemegang/PIC tim lain
    → 400 `PEMBUAT_PEMEGANG`. Peran lain → `assigned_sales_id` atau PIC `sales_team`."""
    from services.customer_service import pic_of
    from services.data_scope import own_scoped
    tim = [_model_tim(m) for m in (data.get("sales_team") or [])]
    tim = [m for m in tim if (m.get("sales_id") or "").strip()]
    pic_id = ((pic_of(tim) or {}).get("sales_id") or "").strip() if tim else ""
    diminta = str(data.get("assigned_sales_id") or "").strip()
    if own_scoped(actor):
        if (diminta and diminta != actor.get("id")) or (pic_id and pic_id != actor.get("id")):
            raise _galat(400, "PEMBUAT_PEMEGANG", PESAN_PEMBUAT)
        return actor.get("id") or "", tim
    if diminta and pic_id and diminta != pic_id:
        raise HTTPException(status_code=400, detail=PESAN_TIM_PIC)
    return diminta or pic_id, tim


def _model_tim(m: Any) -> Dict[str, Any]:
    from schemas_crm import SalesTeamMember
    return _model(SalesTeamMember, m, "tim sales")


async def create_customer(data: Dict[str, Any], actor: Dict[str, Any], *, entity_id: str, sumber: str,
                          alasan_kembar: str = "", kode: str = "",
                          hanya_periksa: bool = False) -> Dict[str, Any]:
    """Buat satu toko di PT `entity_id` → dokumen tersimpan + `tax_data_warnings` (tidak disimpan).

    `sumber` ∈ form | impor | lead | skrip (jenis baris riwayat pertama: `SUMBER_KIND`). `data` = isian bentuk
    `CustomerCreate` (dict). `kode` (impor, T5) = kode dari berkas — dipakai apa adanya, bentrok → 409 (tanpa nomor baru).
    `hanya_periksa` (pratinjau impor) = jalankan semua pemeriksaan tanpa menulis apa pun → `{"tax_data_warnings": [...]}`.
    Tidak menulis `type`, `sales_pic`, `customer_group_id`, `created_by`, `allocation_policy`;
    `credit_limit` selalu 0 (usulan plafon diajukan pemanggil)."""
    from schemas_crm import ContactInfo, PaymentProfile
    from services import group_partner_service as grp
    from services.customer_service import group_sales_max, normalize_sales_team, resolve_team_names
    from services.wilayah_service import normalize_location
    if sumber not in SUMBER_KIND:
        raise ValueError(f"Sumber pelanggan tidak dikenal: {sumber}")
    alasan = str(alasan_kembar or "").strip()
    walk_in = bool(data.get("shared_walk_in"))

    # 1. Identitas toko & PIC.
    nama = periksa_nama_toko(str(data.get("name") or ""), str(data.get("pic_name") or ""), baru=True)
    pic_name = nama_orang(str(data.get("pic_name") or ""))
    if sumber == "form" and not pic_name:      # REVISI KLIEN 17 Sep — PIC toko wajib di form
        raise HTTPException(status_code=400, detail=PESAN_PIC_WAJIB)
    hp = _hp(data.get("phone"))
    if not hp and not walk_in:
        raise HTTPException(status_code=400, detail=PESAN_HP_WAJIB)
    lot = str(data.get("lot_policy") or "")
    if lot not in LOT_POLICIES:
        raise HTTPException(status_code=400, detail="Kebijakan lot tidak dikenal.")
    segmen = _segmen(data.get("segment"))

    # 2. Pemegang & tim: semua wajib aktif di daftar sales PT.
    pemegang, tim = await _pemegang(data, actor)
    if not pemegang and not walk_in:
        raise HTTPException(status_code=400, detail=PESAN_PILIH_SALES)
    nama_pemegang = await _nama_user(pemegang)
    team: List[Dict[str, Any]] = []
    if pemegang:
        team = normalize_sales_team(tim, pemegang, nama_pemegang, max_members=await group_sales_max(entity_id))
        for m in team:
            m["role"] = "pic" if m["sales_id"] == pemegang else "co"
        await co.periksa_daftar_sales([pemegang, *(m["sales_id"] for m in team if m["sales_id"] != pemegang)],
                                      entity_id)
        team = await resolve_team_names(team)

    # 3. Pajak, domisili, alamat. G2-A (keputusan S2) — daftar cukup sampai kota: kota wajib (cek kembar memakainya),
    #    jalan & kode pos tidak. Alamat kirim dibuat hanya bila jalannya diisi; selain itu diminta saat pertama mengirim.
    pajak: Dict[str, Any] = {"npwp": str(data.get("npwp") or "")}
    if data.get("tax_profile") is not None:
        pajak["tax_profile"] = data["tax_profile"]
    peringatan = await periksa_pajak(pajak, entity_id, pelaku=actor)
    loc = normalize_location(data)
    if not loc.get("city") and sumber != "skrip" and not walk_in:
        raise _galat(400, "KOTA_WAJIB", PESAN_KOTA_WAJIB)
    alamat_teks = str(data.get("address") or "").strip()
    alamat = []
    if len(alamat_teks.strip("-").strip()) >= 3:
        alamat = [{"id": new_id("addr"), "label": "Alamat Utama", "recipient_name": pic_name, "phone": hp,
                   "address": alamat_teks, "is_primary": True, **loc}]

    # 4. Badan usaha grup (E7.7) dan cek kembar lintas PT.
    await grp.assert_new_customer_allowed(nama, pajak["npwp"])
    kunci = kunci_nama(nama)
    cocok = await periksa_kembar(
        await cari_kembar(name_key=kunci, city=loc.get("city") or "", phone=hp, npwp_digits=npwp_digits(pajak["npwp"])),
        entity_id=entity_id, alasan_kembar=alasan)
    if hanya_periksa:
        return {"tax_data_warnings": peringatan}

    now = now_iso()
    doc: Dict[str, Any] = {
        "id": new_id("cust"), "code": "", "name": nama, "name_key": kunci, "pic_name": pic_name, "phone": hp,
        "email": email_baku(str(data.get("email") or "")), **loc,
        "npwp": pajak["npwp"], "npwp_digits": npwp_digits(pajak["npwp"]),
        **({"tax_profile": pajak["tax_profile"]} if "tax_profile" in pajak else {}),
        "credit_limit": 0, "entity_id": entity_id,
        "enforce_single_dye_lot": bool(data.get("enforce_single_dye_lot")), "lot_policy": lot,
        "assigned_sales_id": pemegang, "assigned_sales_name": nama_pemegang, "sales_team": team, "owner_since": now,
        "segment": segmen, "tags": _tags(data.get("tags")),
        "contacts": [_model(ContactInfo, c, "kontak") for c in (data.get("contacts") or [])],
        "payment_profile": _model(PaymentProfile, data.get("payment_profile") or {}, "profil pembayaran"),
        "status": "active", "created_by_id": actor.get("id") or "", "created_by_name": actor.get("name") or "",
        "created_at": now, "updated_at": now, "addresses": alamat,
    }
    if walk_in:
        doc["shared_walk_in"] = True
    if cocok and alasan:
        doc["kembar_diakui"] = _kembar_diakui(cocok, alasan, actor, now)

    # 5. Kode atomik (bentrok `uq_code` → nomor baru, paling banyak 3 kali), sisip, riwayat pemilik, jejak.
    await _sisip(doc, kode)
    riwayat_gagal = await _buka_riwayat(doc, SUMBER_KIND[sumber], actor)
    from dependencies import audit
    await audit(actor.get("name", ""), "customer_created", "customer", doc["id"],
                {**doc, "sumber": sumber, **({"alasan_kembar": alasan} if "kembar_diakui" in doc else {}),
                 **({"riwayat_gagal": riwayat_gagal} if riwayat_gagal else {})},
                reason=alasan if "kembar_diakui" in doc else "")
    return {**doc, "tax_data_warnings": peringatan}


async def _sisip(doc: Dict[str, Any], kode: str = "") -> None:
    """Bentrok `uq_code` (deret tertinggal dari kode impor/skrip lama) → nomor berikutnya. Bentrok dikenali dari kode yang
    memang sudah dipakai (bukan hanya `keyPattern` galat — database tiruan tidak mengisinya)."""
    from indexes import is_duplicate_on
    if kode:      # kode dari berkas impor: tidak diganti nomor lain
        doc["code"] = kode
        try:
            await db.customers.insert_one(dict(doc))
        except DuplicateKeyError:
            raise HTTPException(status_code=409, detail=f"Kode {kode} sudah dipakai pelanggan lain.") from None
        return
    for percobaan in range(_KODE_ULANG):
        doc["code"] = await next_doc_number("customers", "code", "CUST-", width=4)   # D-01: atomik
        try:
            await db.customers.insert_one(dict(doc))
            return
        except DuplicateKeyError as exc:
            if not (is_duplicate_on(exc, "code") or await db.customers.find_one({"code": doc["code"]}, {"_id": 1})):
                raise
            logger.warning("[PLG-T4] kode pelanggan %s bentrok (percobaan %s)", doc["code"], percobaan + 1)
    raise HTTPException(status_code=409, detail="Nomor pelanggan bentrok dengan data lain. Coba simpan lagi.")


async def _buka_riwayat(doc: Dict[str, Any], kind: str, actor: Dict[str, Any]) -> str:
    """Baris riwayat pemilik pertama. Sesudah sisip tidak boleh lagi gagal 500 (toko sudah ada; pintu pindah menulis
    `isi_awal` bila riwayat kosong, ruling R2) — galat dicatat di jejak. Sisip bersamaan (`DuplicateKeyError` indeks baris
    terbuka, Task 2 M2) = baris terbuka sudah ada → itulah hasilnya."""
    try:
        await co.buka_riwayat(doc, kind=kind, actor=actor)
    except DuplicateKeyError:
        return ""
    except Exception as exc:  # noqa: BLE001 — `customers` tetap sumber kebenaran
        logger.exception("[PLG-T4] riwayat pemilik %s gagal dibuka", doc["id"])
        return str(exc)[:300]
    return ""


# ── Ubah ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _kunci_tim(team: List[Dict[str, Any]], pemegang: str) -> List[tuple]:
    rows = [(str(m.get("sales_id") or ""), m.get("role") == "pic", round(float(m.get("split_pct") or 0), 2))
            for m in (team or []) if m.get("sales_id")]
    if not rows and pemegang:      # tim kosong = PIC tunggal 100 %
        rows = [(pemegang, True, 100.0)]
    return sorted(rows)


async def _tim_ubah(existing: Dict[str, Any], raw: List[Dict[str, Any]], actor: Dict[str, Any]) -> Optional[list]:
    """Tim baru, atau None bila tidak berubah. Hanya pemegang atau pemegang izin `sales_force.assign` (403); PIC tetap
    pemegang (mengganti PIC → 400 `LEWAT_PINDAH_SALES`); pendamping wajib aktif di daftar sales PT."""
    from dependencies import has_permission
    from services.customer_service import group_sales_max, normalize_sales_team, pic_of, resolve_team_names
    aid = existing.get("assigned_sales_id") or ""
    lama = _kunci_tim(existing.get("sales_team") or [], aid)
    if _kunci_tim(raw, aid) == lama:
        return None
    ent = existing.get("entity_id") or ""
    team = normalize_sales_team(raw, aid, existing.get("assigned_sales_name") or "",
                                max_members=await group_sales_max(ent))
    if _kunci_tim(team, aid) == lama:
        return None
    if aid != actor.get("id") and not await has_permission(actor, "sales_force", "assign"):
        raise HTTPException(status_code=403, detail=PESAN_TIM_IZIN)
    if team and (not aid or (pic_of(team) or {}).get("sales_id") != aid):
        raise _galat(400, "LEWAT_PINDAH_SALES", PESAN_PINDAH)
    await co.periksa_daftar_sales([m["sales_id"] for m in team if m["sales_id"] != aid], ent)
    return await resolve_team_names(team)


def _isian(patch: Any) -> Dict[str, Any]:
    """Isian yang dikirim (bukan None). Model bersarang dibuang ke bentuk lengkap (bawaan ikut), bukan hanya kunci yang
    dikirim — profil bayar sebagian tidak menghapus isian lain."""
    out: Dict[str, Any] = {}
    for k in patch.model_fields_set:
        v = getattr(patch, k)
        if v is None:
            continue
        if isinstance(v, list):
            v = [x.model_dump() if hasattr(x, "model_dump") else x for x in v]
        elif hasattr(v, "model_dump"):
            v = v.model_dump()
        out[k] = v
    return out


async def update_customer(customer_id: str, patch: Any, actor: Dict[str, Any], *,
                          hanya_periksa: bool = False) -> Dict[str, Any]:
    """Ubah satu toko lewat `CustomerPatch` → dokumen sesudah + `tax_data_warnings` (tidak disimpan).

    Hanya isian yang BERUBAH diperiksa: nama/PIC → `periksa_nama_toko`; HP/NPWP/nama/kota → cek kembar (`kecuali_id`);
    nama/NPWP → badan usaha grup. `name_key` & `npwp_digits` diturunkan ulang. Status hanya aktif ↔ nonaktif. Tidak ada
    yang berubah → tanpa tulisan dan tanpa jejak. Tim sales berubah → tulisan bersyarat pemegang + `owner_since` yang
    dibaca; pindah sales menyela → 409 `GANTI_BERSAING`. `hanya_periksa` (pratinjau impor) = semua pemeriksaan jalan, tanpa tulisan."""
    from dependencies import audit
    from services import group_partner_service as grp
    from services.customer_service import UBAH, can_access_customer
    existing = safe_doc(await db.customers.find_one({"id": customer_id}, {"_id": 0}))
    if not existing:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    if not await can_access_customer(actor, existing, untuk=UBAH):   # R-T10a — PT lama hanya baca
        raise HTTPException(status_code=403, detail="Customer ini bukan milik Anda")
    if existing.get("status") == "merged":
        await assert_customer_usable(existing)        # 409 PELANGGAN_DIGABUNG
    masuk = _isian(patch)
    alasan = str(masuk.pop("alasan_kembar", "") or "").strip()
    ent = existing.get("entity_id") or ""
    data: Dict[str, Any] = {}

    # Nama & PIC.
    nama_baru = "name" in masuk and masuk["name"] != existing.get("name")
    pic_baru = "pic_name" in masuk and masuk["pic_name"] != existing.get("pic_name")
    if nama_baru or pic_baru:
        pic = nama_orang(masuk["pic_name"]) if pic_baru else str(existing.get("pic_name") or "")
        nama = periksa_nama_toko(masuk["name"] if nama_baru else str(existing.get("name") or ""), pic, baru=nama_baru)
        if nama_baru:
            data["name"], data["name_key"] = nama, kunci_nama(nama)
        if pic_baru:
            data["pic_name"] = pic
    # HP.
    cek_hp = ""
    if "phone" in masuk and masuk["phone"] != (existing.get("phone") or ""):
        hp = _hp(masuk["phone"])
        if not hp and not existing.get("shared_walk_in"):
            raise HTTPException(status_code=400, detail=PESAN_HP_WAJIB)
        if hp != _hp_aman(existing.get("phone")):
            cek_hp = hp
        data["phone"] = hp
    if "email" in masuk and masuk["email"] != (existing.get("email") or ""):
        data["email"] = email_baku(masuk["email"])
    # Domisili (G2-A): kota baru menggantikan wilayah lama seutuhnya; alamat kirim tidak ikut berubah.
    from services.wilayah_service import LOCATION_KEYS, normalize_location
    lokasi = {k: masuk[k] for k in LOCATION_KEYS if k in masuk}
    if any(v != (existing.get(k) or "") for k, v in lokasi.items()):
        loc = normalize_location(lokasi)
        if not loc.get("city"):
            raise _galat(400, "KOTA_WAJIB", PESAN_KOTA_WAJIB)
        data.update({k: v for k, v in loc.items() if v != (existing.get(k) or "")})
    # NPWP & data pajak.
    pajak: Dict[str, Any] = {}
    if "npwp" in masuk and masuk["npwp"] != (existing.get("npwp") or ""):
        pajak["npwp"] = masuk["npwp"]
    if "tax_profile" in masuk and not _sama(masuk["tax_profile"], existing.get("tax_profile")):
        pajak["tax_profile"] = masuk["tax_profile"]
    peringatan = await periksa_pajak(pajak, ent, lama=existing.get("tax_profile"), pelaku=actor) if pajak else []
    cek_npwp = ""
    if "npwp" in pajak:
        data["npwp"], data["npwp_digits"] = pajak["npwp"], npwp_digits(pajak["npwp"])
        if data["npwp_digits"] != npwp_digits(existing.get("npwp") or ""):
            cek_npwp = data["npwp_digits"]
    if "tax_profile" in pajak:
        data["tax_profile"] = pajak["tax_profile"]
    # Isian biasa.
    if "tags" in masuk:
        masuk["tags"] = _tags(masuk["tags"])
    for k in ("segment", "lot_policy", "tags", "contacts", "payment_profile"):
        if k in masuk and not _sama(masuk[k], existing.get(k)):
            data[k] = masuk[k]
    if "enforce_single_dye_lot" in masuk and masuk["enforce_single_dye_lot"] != bool(existing.get("enforce_single_dye_lot")):
        data["enforce_single_dye_lot"] = masuk["enforce_single_dye_lot"]
    if "status" in masuk:
        lama = existing.get("status") or "active"
        if masuk["status"] != ("active" if lama == "blocked" else lama):   # "blocked" lama dibaca seperti aktif
            if lama not in ("active", "inactive", "blocked"):   # PLG-AKHIR (M5) — `blocked` lama boleh dinonaktifkan
                raise HTTPException(status_code=400, detail=PESAN_STATUS_KREDIT)
            data["status"] = masuk["status"]
    if "sales_team" in masuk:
        tim = await _tim_ubah(existing, masuk["sales_team"], actor)
        if tim is not None:
            data["sales_team"] = tim
    if not data:
        return {**existing, "tax_data_warnings": peringatan}

    # Badan usaha grup (E7.7) dan cek kembar — hanya kriteria yang berubah.
    if "name" in data or "npwp" in data:
        await grp.assert_new_customer_allowed(data.get("name", existing.get("name", "")),
                                              data.get("npwp", existing.get("npwp", "")))
    cocok: List[Dict[str, Any]] = []
    if cek_hp or cek_npwp or "name" in data or "city" in data:
        kunci = kunci_nama(data.get("name") or existing.get("name") or "") if "name" in data or "city" in data else ""
        cocok = await periksa_kembar(
            await cari_kembar(name_key=kunci, city=data.get("city") or existing.get("city") or "", phone=cek_hp,
                              npwp_digits=cek_npwp, kecuali_id=customer_id),
            entity_id=ent, alasan_kembar=alasan)
    if hanya_periksa:
        return {**existing, "tax_data_warnings": peringatan}
    now = now_iso()
    if cocok and alasan:
        data["kembar_diakui"] = _kembar_diakui(cocok, alasan, actor, now)
    data["updated_at"] = now
    saring: Dict[str, Any] = {"id": customer_id}
    if "sales_team" in data:
        # Invarian spec §5.1 "PIC tim = pemegang": tim dihitung dari pemegang yang DIBACA; tulis hanya bila pemegang itu
        # belum diganti pintu kepemilikan di antara baca dan tulis (CAS sama dengan `pindah_pengelola`).
        saring.update({"assigned_sales_id": existing.get("assigned_sales_id"), "owner_since": existing.get("owner_since")})
    after = await db.customers.find_one_and_update(saring, {"$set": data}, projection={"_id": 0},
                                                   return_document=ReturnDocument.AFTER)
    if after is None:
        if len(saring) > 1 and await db.customers.find_one({"id": customer_id}, {"_id": 1}):
            raise _galat(409, co.KODE_BERSAING, PESAN_PEMEGANG_BERUBAH)
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    await audit(actor.get("name", ""), "customer_updated", "customer", customer_id,
                {k: after.get(k) for k in data}, before={k: existing.get(k) for k in data},
                reason=alasan if "kembar_diakui" in data else "")
    return {**after, "tax_data_warnings": peringatan}
