"""PP-10 — cara bayar dan PPN sebuah pesanan diambil dari TOKONYA, di semua pintu (checkout, HP, antrean luring, Jual BS, sample berbayar, Pesanan
Khusus), lalu tersimpan di pesanannya. Mengubah kartu toko belakangan tidak mengubah pesanan yang sudah ada.

TERMIN BAWAAN (`bawaan`), berurutan:
  1. termin bawaan yang disetujui di bagian Kredit toko itu            sumber "kredit"
  2. cara bayar di kartu toko: tunai, tempo sekian hari, DP, bertahap    sumber "kartu_toko"
  3. termin bawaan PT                                                    sumber "pt"
  4. termin pertama yang diizinkan, bila 1 sampai 3 tidak diizinkan        sumber "izin_kredit"
Yang tidak bisa diikuti tidak ditebak: `catatan` menyebutnya (kartu kosong, atau PT belum punya termin yang sama dengan kartunya) dan layarnya
menampilkannya. Pesanan yang terminnya dipilih orang memakai pilihannya; `peringatan` menyebut bila itu di luar kartu tokonya. Yang benar-benar
menolak tetap satu: daftar termin yang diizinkan di bagian Kredit (`credit_gate`).

UANG MUKA PESANAN KHUSUS (C06, pemilik 27 Des 2026): `sales.special_order_uang_muka_persen`, bawaan per PT dan bisa lain per pelanggan; 0 = tidak wajib.
Termin tokonya dipakai bila uang mukanya sudah sebesar itu; kalau kurang, dicarikan termin yang uang mukanya pas.

PPN (`ppn`): pilihan di pesanannya, lalu tanda "tanpa PPN" di kartu toko (`customers.tax_profile.tanpa_ppn` + alasannya), lalu aturan PT. Kartu
yang kosong = ikut PT. Tanda itu hanya bisa dipasang pemegang izin `order.tax_override`, jadi yang membuatkan pesanannya tidak perlu izin itu.

Penjaga: `scripts/guardrails/verify_syarat_toko.py` (INV-SYARAT-TOKO-01).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import HTTPException

KUNCI_UANG_MUKA = "sales.special_order_uang_muka_persen"
MIN_ALASAN_PPN = 10   # huruf; sama dengan pesanan (`routers.sales_orders.NON_PPN_MIN_REASON_LETTERS`)
SUMBER = {"kredit": "termin bawaan di bagian Kredit toko ini", "kartu_toko": "cara bayar di kartu toko", "pt": "bawaan PT",
          "izin_kredit": "termin yang diizinkan untuk toko ini", "uang_muka_khusus": "aturan uang muka pesanan khusus", "dipilih": "dipilih di pesanan"}
#: cara di kartu toko → jenis termin di daftar Syarat Bayar. Kata lain untuk tunai dibakukan `_baku`.
JENIS = {"tunai": ("cash",), "tempo": ("credit",), "dp": ("dp",), "bertahap": ("installment",), "cicilan": ("installment",)}


def _angka(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _baku(kata: Any) -> str:
    """Cara di kartu toko dalam satu kata: semua sebutan tunai menurut daftar cara bayar menjadi "tunai", selain itu apa adanya."""
    from services.payment_method_service import normalize
    kata = str(kata or "").strip().lower()
    try:
        return "tunai" if normalize(kata) == "cash" else kata
    except ValueError:   # cara khusus kartu toko (tempo, dp, bertahap) bukan cara bayar kwitansi
        return kata


def _dibolehkan(kartu: Optional[Dict[str, Any]]) -> List[str]:
    return list(dict.fromkeys(_baku(x) for x in (kartu or {}).get("allowed_methods") or [] if x))


def _cara(kartu: Dict[str, Any]) -> str:
    """Cara bayar bawaan kartu; yang tidak ikut dicentang diganti yang pertama dicentang."""
    boleh, dft = _dibolehkan(kartu), _baku(kartu.get("default_method"))
    return dft if dft and (not boleh or dft in boleh) else (boleh[0] if boleh else dft)


def dari_kartu(kartu: Optional[Dict[str, Any]], termin: List[Dict[str, Any]]) -> Dict[str, Any]:
    """{termin, catatan} — termin PT yang SAMA dengan isi kartu toko; None + catatan bila tidak ada yang sama."""
    if not kartu:
        return {"termin": None, "catatan": "Kartu toko ini belum menyebut cara bayar."}
    cara, hari, dp = _cara(kartu), int(_angka(kartu.get("term_days"))), _angka(kartu.get("dp_percent"))
    if cara == "tempo" and hari <= 0:   # tempo nol hari = bayar tunai
        cara = "tunai"
    jenis = [t for t in termin if str(t.get("type") or "").lower() in JENIS.get(cara, ())]
    if cara == "tunai":
        cocok, sebut = sorted(jenis, key=lambda t: _angka(t.get("dp_percent"))), "tunai"   # "Tunai" sebelum "Bayar sebelum kirim"
    elif cara == "tempo":
        cocok, sebut = [t for t in jenis if int(_angka(t.get("net_days"))) == hari], f"tempo {hari} hari"
    elif cara == "dp":
        cocok = sorted((t for t in jenis if abs(_angka(t.get("dp_percent")) - dp) < 0.005), key=lambda t: abs(_angka(t.get("net_days")) - hari))
        sebut = f"uang muka {dp:g}%"
    elif cara in JENIS:
        kali = int(_angka(kartu.get("installment_count")))
        cocok, sebut = [t for t in jenis if int(_angka(t.get("installment_count"))) == kali], f"bertahap {kali} kali"
    else:
        return {"termin": None, "catatan": "Kartu toko ini belum menyebut cara bayar."}
    if cocok:
        return {"termin": cocok[0], "catatan": ""}
    return {"termin": None, "catatan": f"Kartu toko menulis {sebut}, tetapi PT ini belum punya termin yang sama di Syarat Bayar."}


def di_luar_kartu(kartu: Optional[Dict[str, Any]], termin: Optional[Dict[str, Any]]) -> str:
    """Kalimat peringatan bila termin yang dipilih lebih longgar dari kartu tokonya; "" = sesuai atau kartunya kosong."""
    boleh = _dibolehkan(kartu)
    if not boleh or not termin:
        return ""
    jenis = str(termin.get("type") or "").lower()
    if jenis != "cash" and not any(jenis in JENIS.get(b, ()) for b in boleh):
        nama = {"credit": "tempo", "dp": "uang muka", "installment": "bertahap"}.get(jenis, jenis)
        return f"Kartu toko ini tidak membolehkan {nama}. Yang dibolehkan: {', '.join(boleh)}."
    hari = int(_angka((kartu or {}).get("term_days")))
    if jenis == "credit" and "tempo" in boleh and hari > 0 and int(_angka(termin.get("net_days"))) > hari:
        return f"Kartu toko ini menulis tempo {hari} hari; termin yang dipilih {int(_angka(termin.get('net_days')))} hari."
    return ""


async def uang_muka_khusus(customer_id: str, entity_id: str) -> float:
    """C06 — persen uang muka wajib pesanan khusus toko ini (0 = tidak wajib)."""
    from services.config_resolver import value_of
    return max(0.0, min(100.0, _angka(await value_of(KUNCI_UANG_MUKA, {"entity_id": entity_id or "", "customer_id": customer_id or ""}))))


async def bawaan(customer: Dict[str, Any], entity_id: str, *, khusus: bool = False) -> Dict[str, Any]:
    """Termin toko ini di PT itu: {code, name, net_days, dp_percent, sumber, sumber_label, catatan}. `khusus` = untuk Pesanan Khusus."""
    from services import credit_profile_service as cps
    from services.config_service import default_payment_term_code
    termin = await cps.term_options(entity_id)
    per = {t.get("code"): t for t in termin}
    eff = await cps.effective(customer["id"], entity_id, customer=customer)
    izin = [str(c) for c in eff.get("allowed_term_codes") or [] if c in per]
    kartu = dari_kartu(customer.get("payment_profile"), termin)
    pt = await default_payment_term_code(entity_id)
    urut = [("kredit", eff.get("default_term_code") or ""), ("kartu_toko", (kartu["termin"] or {}).get("code") or ""), ("pt", pt), *[("izin_kredit", c) for c in izin]]
    sumber, code = next(((s, c) for s, c in urut if c and (c in per or s == "pt") and (not izin or c in izin)), ("pt", pt))
    catatan = kartu["catatan"] if sumber in ("pt", "izin_kredit") else ""
    if sumber == "izin_kredit" and not catatan:
        catatan = "Termin di kartu toko dan bawaan PT tidak termasuk yang diizinkan untuk toko ini."
    if khusus:
        wajib = await uang_muka_khusus(customer["id"], entity_id)
        if wajib > 0 and not _cukup(per.get(code), wajib):
            pas = sorted((t for t in termin if _cukup(t, wajib) and (not izin or t["code"] in izin)),
                         key=lambda t: (_angka(t.get("dp_percent")) or 100.0, -_angka(t.get("net_days"))))
            pas = [t for t in pas if abs(_angka(t.get("dp_percent")) - wajib) < 0.005] or pas
            if pas:
                code, sumber, catatan = pas[0]["code"], "uang_muka_khusus", ""
            else:
                catatan = f"Pesanan khusus toko ini wajib uang muka {wajib:g}%, tetapi PT ini belum punya termin beruang muka di Syarat Bayar."
    t = per.get(code) or {}
    return {"code": code, "name": t.get("name") or code, "net_days": int(_angka(t.get("net_days"))), "dp_percent": _angka(t.get("dp_percent")),
            "sumber": sumber, "sumber_label": SUMBER[sumber], "catatan": catatan}


def _cukup(t: Optional[Dict[str, Any]], wajib: float) -> bool:
    return bool(t) and _angka(t.get("dp_percent")) + 0.005 >= wajib


async def beda_dilihat(dilihat: Dict[str, Any], entity_id: str, code: str, tanpa_ppn: bool) -> Optional[Dict[str, Any]]:
    """Termin atau PPN yang akan dipakai sudah lain dari yang dilihat pemesannya → {payment_term_code, tanpa_ppn, kalimat}; sama = None. Yang
    dipilih orangnya sendiri selalu sama, jadi hanya perubahan kartu toko atau bawaan PT di antaranya yang tertangkap."""
    from services import credit_profile_service as cps
    beda, dulu = [], str(dilihat.get("payment_term_code") or "")
    if dulu and dulu != code:
        nama = {t["code"]: t["name"] for t in await cps.term_options(entity_id)}
        beda.append(f"termin dulu {nama.get(dulu, dulu)}, sekarang {nama.get(code, code)}")
    if bool(dilihat.get("tanpa_ppn")) != tanpa_ppn:
        beda.append("dulu tanpa PPN, sekarang memakai PPN" if dilihat.get("tanpa_ppn") else "dulu memakai PPN, sekarang tanpa PPN")
    return {"payment_term_code": code, "tanpa_ppn": tanpa_ppn, "kalimat": f"Syarat toko ini sudah berubah sejak pesanannya disusun: {'; '.join(beda)}."} if beda else None


async def periksa_uang_muka(customer: Dict[str, Any], entity_id: str, code: str) -> None:
    """C06 — termin yang dipilih untuk pesanan khusus harus memuat uang muka yang diwajibkan; kurang → 400."""
    from services import entity_master_service as ems
    wajib = await uang_muka_khusus(customer["id"], entity_id)
    if wajib > 0 and code:
        t = await ems.resolve_row("payment-terms", code, entity_id)
        if not _cukup(t, wajib):
            raise HTTPException(status_code=400, detail={"code": "UANG_MUKA_WAJIB", "message": (
                f"Pesanan khusus {customer.get('name') or 'toko ini'} wajib uang muka {wajib:g}%. Pilih termin yang uang mukanya sedikitnya sebesar itu.")})


# ── PPN ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def ppn(customer: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    """{tanpa_ppn, alasan, oleh, pkp} menurut kartu toko. PT yang bukan PKP memang tidak memungut PPN: tandanya tidak dibaca."""
    from services import tax_config_service as tcs
    prof = customer.get("tax_profile") or {}
    pkp = await tcs._pt_pkp(entity_id)   # noqa: SLF001
    tanpa = bool(prof.get("tanpa_ppn")) and pkp
    return {"tanpa_ppn": tanpa, "alasan": str(prof.get("tanpa_ppn_alasan") or "") if tanpa else "", "oleh": str(prof.get("tanpa_ppn_oleh") or "") if tanpa else "",
            "pkp": pkp}


async def pajak_pesanan(customer: Dict[str, Any], entity_id: str, mode: str, alasan: str, pelaku: str) -> Dict[str, str]:
    """Pajak yang tersimpan di pesanan baru. `mode`: "" ikut toko · "non_ppn" tanpa PPN · "ppn" tetap memakai PPN walau tokonya bertanda tanpa PPN
    (dua yang terakhir sudah diperiksa izinnya oleh pemanggil)."""
    if mode == "non_ppn":
        return {"tax_override": "non_ppn", "tax_override_reason": alasan, "tax_override_by": pelaku, "tax_source": "pesanan"}
    if mode == "ppn":
        return {"tax_override": "", "tax_override_reason": "", "tax_override_by": pelaku, "tax_source": "pesanan"}
    toko = await ppn(customer, entity_id)
    if toko["tanpa_ppn"]:
        return {"tax_override": "non_ppn", "tax_override_reason": f"Kartu toko: {toko['alasan']}", "tax_override_by": toko["oleh"], "tax_source": "kartu_toko"}
    return {"tax_override": "", "tax_override_reason": "", "tax_override_by": "", "tax_source": "pt"}


async def periksa_tanda_ppn(baru: Dict[str, Any], lama: Optional[Dict[str, Any]], pelaku: Dict[str, Any]) -> None:
    """Tanda "tanpa PPN" di kartu toko (diubah di tempat): hanya pemegang `order.tax_override`, dan selalu beralasan."""
    from dependencies import has_permission
    from input_rules import count_letters
    dulu = lama or {}
    baru["tanpa_ppn"] = bool(baru.get("tanpa_ppn"))
    baru["tanpa_ppn_alasan"] = str(baru.get("tanpa_ppn_alasan") or "").strip()[:500] if baru["tanpa_ppn"] else ""
    baru["tanpa_ppn_oleh"] = str(dulu.get("tanpa_ppn_oleh") or "") if baru["tanpa_ppn"] else ""
    if baru["tanpa_ppn"] == bool(dulu.get("tanpa_ppn")) and baru["tanpa_ppn_alasan"] == str(dulu.get("tanpa_ppn_alasan") or ""):
        return
    if not await has_permission(pelaku, "order", "tax_override"):
        raise HTTPException(status_code=403, detail="Tanda tanpa PPN di kartu toko diubah oleh yang berizin membuat pesanan tanpa PPN. Minta Manajer "
                                                    "atau Admin mengubahnya.")
    if baru["tanpa_ppn"] and count_letters(baru["tanpa_ppn_alasan"]) < MIN_ALASAN_PPN:
        raise HTTPException(status_code=400, detail=f"Alasan toko ini tanpa PPN wajib diisi (minimal {MIN_ALASAN_PPN} huruf).")
    baru["tanpa_ppn_oleh"] = pelaku.get("name") or ""


# ── Untuk layar ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def untuk_layar(customer: Dict[str, Any], entity_id: str, pelaku: Dict[str, Any], *, khusus: bool = False) -> Dict[str, Any]:
    """Isian termin dan PPN semua layar pembuat pesanan: bawaan tokonya, pilihannya (yang diizinkan), dan peringatannya."""
    from dependencies import has_permission
    from services import credit_profile_service as cps
    termin = await cps.term_options(entity_id)
    eff = await cps.effective(customer["id"], entity_id, customer=customer)
    izin = [c for c in eff.get("allowed_term_codes") or [] if c]
    wajib = await uang_muka_khusus(customer["id"], entity_id) if khusus else 0.0
    kartu = customer.get("payment_profile")
    return {"termin": await bawaan(customer, entity_id, khusus=khusus), "uang_muka_wajib": wajib,
            "pilihan": [{"code": t["code"], "name": t.get("name") or t["code"], "type": t.get("type") or "", "net_days": t.get("net_days") or 0,
                         "dp_percent": t.get("dp_percent") or 0, "peringatan": di_luar_kartu(kartu, t)}
                        for t in termin if (not izin or t.get("code") in izin) and (not wajib or _cukup(t, wajib))],
            "ppn": {**await ppn(customer, entity_id), "boleh_ubah": await has_permission(pelaku, "order", "tax_override")}}
