"""G6-A T6 (MK-1; laporan `docs/audit/permintaan-pemilik-2026-11-29/15_wip_makloon_rantai.md` N9-03, N9-09, §2.6) —
REKONSILIASI WIP makloon (akun `makloon.wip_subcon`, bawaan 1-1350) dan GR/IR (`pembelian.gr_ir`, bawaan 2-1150) per PT.

Baca saja. Pemilik angka (`02` D1) tidak dihitung ulang di sini:
  * WIP buku pembantu = Σ nilai SEMUA roll `subcon` milik PT + jasa murni tertunda SPK → `makloon_wip_service.buku_besar_wip`;
    rinciannya: nilai roll yang TERIKAT langkah berjalan (`langkah_di_mitra` + `agregat_posisi(…, "spk")`, angka layar Stok
    di Mitra) dan roll YATIM (subcon tetapi tidak terikat langkah berjalan = sisa yang dicari rekonsiliasi).
  * Nilai WIP sekarang per SPK (N9-09) = nilai roll terikat langkah + jasa murni tertunda SPK.
  * GR/IR buku besar per PO / per SPK / tak terhubung → `vendor_bill_service.grir_by_po` (sumber layar Hutang › GR/IR);
    saldo akun → `grir_ledger_balance`. Bagian SPK dicocokkan dengan dokumennya: Σ nilai bersih tagihan jasa makloon yang
    menunggu faktur (`net_amount`, sesudah potongan klaim). Bagian PO tidak dicocokkan ke dokumen di sini (rumusnya milik
    Hutang › GR/IR, per PO); baris tak terhubung (jurnal manual lama, dokumen sumber hilang) = selisih.
  * G6-A putaran perbaikan 1 (T6 I-2) — potongan kontrabon selisih 3-way (`match_variance`: Dr hutang / Cr GR/IR, posting
    sistem tanpa `ref.po_id`) jatuh ke kelompok tak terhubung `grir_by_po`, padahal dijelaskan dokumen kontrabonnya
    (tagihan PO dibayar kurang sebesar barang yang tak diterima). Ia dipisah sebagai `potongan_kontrabon`, bukan selisih:
    GR 1.000.000 + tagihan 1.100.000 + potongan 100.000 → saldo 0 = PO −100.000 + potongan 100.000, cocok.

Keadaan HARI INI (roll tidak punya potret per tanggal) — sama dengan butir `stok_cocok`. Selisih = buku besar − buku
pembantu; toleransi = `finance.rounding_tolerance_rupiah` PT.
"""
from __future__ import annotations

from typing import Any, Dict, List

from core_utils import from_cents, to_cents
from db import db


def _rp(sen: int) -> float:
    return from_cents(int(sen))


#: Jurnal potongan kontrabon — satu-satunya posting sistem ke GR/IR tanpa `ref.po_id` selain makloon.
SUMBER_POTONGAN = "contra_bon_deduction"


async def _potongan_kontrabon_sen(entity_id: str, codes: List[str]) -> int:
    """Σ (kredit − debit) baris GR/IR jurnal potongan kontrabon PT itu yang tidak ber-`ref.po_id` (yang ber-PO sudah di
    bagian PO `grir_by_po`) dan tidak dibalik (jurnal yang dibalik + pembaliknya sama-sama tetap di tak terhubung, saling
    meniadakan)."""
    sen = 0
    async for je in db.journal_entries.find({"entity_id": entity_id, "status": {"$ne": "void"},
                                             "source_type": SUMBER_POTONGAN, "reversed": {"$ne": True},
                                             "lines.account_code": {"$in": codes}}, {"_id": 0, "lines": 1, "ref": 1}):
        if (je.get("ref") or {}).get("po_id"):
            continue
        for ln in je.get("lines") or []:
            if ln.get("account_code") in codes:
                sen += to_cents(float(ln.get("credit") or 0)) - to_cents(float(ln.get("debit") or 0))
    return sen


async def rekonsiliasi(entity_id: str) -> Dict[str, Any]:
    from services import gl_mapping_service as glm
    from services import makloon_wip_service as wip
    from services.book_date import tanggal_buku
    from services.nilai_pengaturan import nilai
    from services.gl_mapping_service import known_codes
    from services.vendor_bill_service import MKO_KEY, grir_by_po, grir_ledger_balance
    eid = entity_id
    tol = to_cents(float(await nilai("finance.rounding_tolerance_rupiah", eid)))

    # ── WIP 1-1350 ─────────────────────────────────────────────────────────────────────────────────────────────────
    bb = (await wip.buku_besar_wip([eid]) or [{}])[0]
    roll_sen = to_cents(float(bb.get("nilai_di_mitra") or 0))
    tertunda_sen = to_cents(float(bb.get("jasa_murni_tertunda") or 0))
    saldo_sen = to_cents(float(bb.get("saldo_akun") or 0))
    orders = [o async for o in db.makloon_orders.find(
        {"entity_id": eid, "$or": [{"status": {"$in": list(wip.STATUS_SPK_DI_MITRA)}},
                                   {"service_absorption_pending": {"$gt": 0}}]}, {"_id": 0})]
    per = {g["kunci_id"]: g for g in wip.agregat_posisi(await wip.langkah_di_mitra(orders), "spk")}
    terikat_sen = sum(to_cents(float(g["nilai_di_mitra"] or 0)) for g in per.values())
    pembantu_sen = roll_sen + tertunda_sen
    selisih_wip = saldo_sen - pembantu_sen
    per_spk: List[Dict[str, Any]] = []
    for o in orders:
        nilai_sen = to_cents(float((per.get(o["id"]) or {}).get("nilai_di_mitra") or 0))
        jasa_sen = to_cents(float(o.get("service_absorption_pending") or 0))
        if not nilai_sen and not jasa_sen:
            continue
        per_spk.append({"mko_id": o["id"], "mko_number": o.get("mko_number") or o["id"], "status": o.get("status") or "",
                        "nilai_di_mitra": _rp(nilai_sen), "jasa_murni_tertunda": _rp(jasa_sen),
                        "nilai_wip": _rp(nilai_sen + jasa_sen)})
    per_spk.sort(key=lambda r: (-r["nilai_wip"], r["mko_number"]))

    # ── GR/IR 2-1150 ───────────────────────────────────────────────────────────────────────────────────────────────
    groups = await grir_by_po(eid)
    po_sen = mko_sen = lepas_sen = 0
    for k, g in groups.items():
        b = to_cents(float(g.get("balance") or 0))
        if not k:
            lepas_sen += b
        elif k.startswith(MKO_KEY):
            mko_sen += b
        else:
            po_sen += b
    grir_sen = to_cents(await grir_ledger_balance(eid))
    menunggu_sen = 0
    async for b in db.vendor_bills.find({"entity_id": eid, "bill_type": "makloon_service",
                                         "status": "awaiting_invoice"}, {"_id": 0, "net_amount": 1}):
        menunggu_sen += to_cents(float(b.get("net_amount") or 0))
    selisih_mko = mko_sen - menunggu_sen
    # PO tanpa dokumen sumber (dihapus) masuk "tak terhubung" di layar GR/IR; di sini tetap di bagian PO (angka buku besar
    # sama, rinciannya milik layar GR/IR). Sisa pembulatan agregat (saldo − Σ kelompok) ikut tak terhubung.
    lepas_sen += grir_sen - (po_sen + mko_sen + lepas_sen)
    # Potongan kontrabon selisih 3-way = bagian dari kelompok tak terhubung yang dijelaskan dokumen kontrabon → bukan selisih.
    potongan_sen = await _potongan_kontrabon_sen(eid, [c for c in await known_codes("pembelian.gr_ir") if c])
    lepas_sen -= potongan_sen
    selisih_grir = lepas_sen + selisih_mko
    return {
        "entity_id": eid, "dinilai_per": tanggal_buku(),
        "wip": {"akun": bb.get("akun") or (await glm.account_for("makloon.wip_subcon", eid)),
                "saldo_akun": _rp(saldo_sen), "roll_di_mitra": _rp(roll_sen), "terikat_langkah": _rp(terikat_sen),
                "roll_yatim": _rp(roll_sen - terikat_sen), "jasa_murni_tertunda": _rp(tertunda_sen),
                "buku_pembantu": _rp(pembantu_sen), "selisih": _rp(selisih_wip), "cocok": abs(selisih_wip) <= tol},
        "per_spk": per_spk,
        "gr_ir": {"akun": await glm.account_for("pembelian.gr_ir", eid), "saldo_akun": _rp(grir_sen),
                  "po": _rp(po_sen), "makloon": _rp(mko_sen), "potongan_kontrabon": _rp(potongan_sen),
                  "tak_terhubung": _rp(lepas_sen),
                  "tagihan_jasa_menunggu_faktur": _rp(menunggu_sen), "selisih_makloon": _rp(selisih_mko),
                  "selisih": _rp(selisih_grir), "cocok": abs(selisih_grir) <= tol},
    }
