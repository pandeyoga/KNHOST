"""PP-14 — SATU pintu orang kedua untuk uang keluar.

Tiap kode yang mengeluarkan kas bertanya ke sini (`periksa`) sebelum menulis apa pun; penilainya tetap `dual_control`. Aturannya satu: yang
mengeluarkan uang bukan orang yang membuat atau mengesahkan dokumennya, bila PT menuntut dua orang atau nilainya di atas batas. Uang yang keluar
tanpa dokumen (biaya kampanye, beli aset, jurnal yang mengurangi kas) tidak punya pengesah, jadi di atas batas diarahkan ke Tagihan Biaya.

`PINTU` = daftar semua tempat yang mengeluarkan kas beserta aksinya; `scripts/guardrails/verify_uang_keluar.py` menolak yang tidak terdaftar.

"Batas dihitung" (`kontrol.batas_dihitung`, bawaan per dokumen): `pemasok_hari` = nilai satu pemasok satu hari dijumlah sebelum dibandingkan ke
batasnya, supaya dokumen yang dipecah kecil-kecil tidak lolos. Jumlahnya dipegang `uang_keluar_hari` (satu dokumen per aksi, PT, pemasok, dan
hari) dengan tulisan tunggal, jadi dua orang yang membayar bersamaan tidak sama-sama lolos. Butir yang dokumennya batal, atau prosesnya mati
sebelum dokumennya lahir, tidak ikut dihitung.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import now_iso, rupiah
from db import db

COLL = "uang_keluar_hari"
K_DIHITUNG = "kontrol.batas_dihitung"
PER_HARI = "pemasok_hari"
#: Butir yang dokumennya belum ada dianggap sedang diproses selama ini; sesudahnya prosesnya mati.
MENIT_PROSES = 2

#: Berkas dan fungsi yang melahirkan kas keluar → (aksi kontrol, fungsi yang bertanya ke aturannya sebelum uangnya keluar).
PINTU: Dict[str, Tuple[str, str]] = {
    "services/ap_payment_service.py:_insert_cash": ("bayar_hutang", "services/ap_payment_service.py:_orang_kedua"),
    "routers/landed_cost.py:_catat_bayar": ("bayar_hutang", "routers/landed_cost.py:pay_landed_cost"),
    "services/supplier_prepayment_service.py:_jalankan_bayar": ("bayar_hutang", "services/supplier_prepayment_service.py:bayar"),
    "routers/cash.py:create_cash_transaction": ("kas_keluar_manual", "routers/cash.py:create_cash_transaction"),
    "services/cash_out_request_service.py:setujui": ("kas_keluar_manual", "services/cash_out_request_service.py:setujui"),
    "services/bank_line_booking_service.py:_kas_langsung": ("catat_mutasi", "services/bank_line_booking_service.py:setujui"),
    "services/petty_expense_service.py:_terbitkan_kas": ("pengeluaran_kas_kecil", "services/petty_expense_service.py:setujui"),
    "services/reimbursement_service.py:bayar": ("reimbursement", "services/reimbursement_service.py:setujui"),
    "services/cash_advance_service.py:_disburse_locked": ("cairkan_uang_muka", "services/cash_advance_service.py:disburse_cash_advance"),
    "services/cash_advance_service.py:_jalankan_reimburse": ("lpj_uang_muka", "services/cash_advance_service.py:approve_settlement"),
    "services/cash_count_service.py:_bukukan": ("selisih_kas", "services/cash_count_service.py:setujui"),
    "services/fund_transfer_service.py:_terbitkan": ("pindah_dana", "services/fund_transfer_service.py:setujui"),
    "services/hr_payroll_pay.py:_kas_bayar": ("proses_gaji", "services/hr_payroll_service.py:approve_run"),
    "services/payment_variance_service.py:_jalankan_refund": ("pengurang_piutang", "services/payment_variance_service.py:decide_receipt"),
    "services/marketing_cost_service.py:record_cost": ("uang_keluar_langsung", "services/marketing_cost_service.py:record_cost"),
    "services/fixed_asset_service.py:_ensure_acquisition_cash": ("uang_keluar_langsung", "services/fixed_asset_service.py:create_asset"),
    "services/kas_ongkir_retur.py:catat": ("uang_keluar_langsung", "services/kas_ongkir_retur.py:rekening"),
    "services/tax_remittance_service.py:selesaikan_posting": ("setor_pajak", "services/tax_remittance_service.py:periksa_orang_kedua"),
    "services/hr_remittance_service.py:finish_remittance": ("setor_pajak", "services/hr_remittance_service.py:periksa_orang_kedua"),
    "services/interco_service.py:_run_settlement": ("uang_antar_pt", "services/interco_service.py:create_settlement"),
    "services/interco_service.py:_run_refund": ("uang_antar_pt", "services/interco_service.py:create_refund"),
    "services/interco_charge_service.py:_lanjut_settle": ("uang_antar_pt", "services/interco_charge_service.py:settle"),
    "services/interco_loan_service.py:_cairkan": ("uang_antar_pt", "services/interco_loan_service.py:disburse"),
    "services/interco_loan_service.py:_angsur": ("uang_antar_pt", "services/interco_loan_service.py:repay"),
    "services/fixed_asset_transfer_service.py:settle_transfer": ("uang_antar_pt", "services/fixed_asset_transfer_service.py:settle_transfer"),
    "services/finance_case_actions.py:_cash_txn": ("pengurang_piutang", "services/finance_case_service.py:resolve"),
    "services/return_roll_settlement_service.py:_apply": ("retur_penjualan", "services/return_roll_settlement_service.py:_tanya_uang_keluar"),
    "services/return_service.py:settle_return": ("retur_penjualan", "services/return_service.py:settle_return"),
}


def kunci_butir(kunci: str) -> str:
    return "b" + hashlib.sha1(str(kunci).encode()).hexdigest()[:20]


async def dihitung_per_hari(entity_id: str) -> bool:
    from services.config_resolver import value_of
    try:
        return str(await value_of(K_DIHITUNG, {"entity_id": entity_id or ""})) == PER_HARI
    except Exception:  # noqa: BLE001 — galat baca = bawaan (per dokumen), pola `dual_control._nilai`
        return False


def _baru(butir: Dict[str, Any]) -> bool:
    batas = (datetime.now(timezone.utc) - timedelta(minutes=MENIT_PROSES)).isoformat()
    return str(butir.get("at") or "") > batas


async def _ada(butir: Dict[str, Any], kolom: str) -> bool:
    for coll, saring in json.loads(butir.get(kolom) or "[]"):
        if await db[coll].find_one(saring, {"_id": 1}):
            return True
    return False


async def _keadaan(butir: Dict[str, Any]) -> str:
    """`sah` (uang atau putusannya tercatat), `mati` (dibatalkan, atau prosesnya mati), atau `proses` (belum tercatat dan masih baru)."""
    if butir.get("tetap") or await _ada(butir, "rujukan") or await _batal_sendiri(butir):
        return "sah"
    return "proses" if _baru(butir) and not await _ada(butir, "batal") else "mati"


async def _batal_sendiri(butir: Dict[str, Any]) -> bool:
    """PP-41 — kasnya dibatalkan orang yang mencatatnya sendiri: tetap memakai jatah hari itu. Kalau tidak, catat, batalkan, lalu catat lagi
    melewati batasnya tanpa pernah dilihat orang kedua. Yang dibatalkan rekan tidak dihitung."""
    for coll, saring in json.loads(butir.get("batal") or "[]"):
        if coll == "cash_transactions" and butir.get("oleh") and await db[coll].find_one({**saring, "voided_by": butir["oleh"]}, {"_id": 1}):
            return True
    return False


async def sesudah_batal(kunci: str, pelaku: Dict[str, Any], tanda: str) -> None:
    """PP-41 — pembayaran `kunci` dibatalkan dari dokumennya hari ini. Oleh pencatatnya sendiri: jatahnya tetap terpakai, di bawah kunci lain
    supaya bayar ulangnya menambah. Oleh rekan: jatahnya kosong lagi. Aman diulang."""
    from services.book_date import tanggal_buku
    k, tetap = kunci_butir(kunci), kunci_butir(f"{kunci}|{tanda}")
    async for d in db[COLL].find({"tanggal": tanggal_buku(), f"butir.{k}": {"$exists": True}}, {"_id": 0, "id": 1, f"butir.{k}": 1}):
        b = d["butir"][k]
        ubah: Dict[str, Any] = {"$unset": {f"butir.{k}": ""}}
        if b.get("oleh_id") and b["oleh_id"] == (pelaku or {}).get("id"):
            ubah["$set"] = {f"butir.{tetap}": {**b, "tetap": True}}
        await db[COLL].update_one({"id": d["id"], f"butir.{k}.at": b.get("at")}, ubah)


async def _jumlahkan(aksi: str, entity_id: str, pihak: str, kunci: str, nominal: float, aktor: Dict[str, Any],
                     rujukan: List[Tuple[str, Dict[str, Any]]], batal: List[Tuple[str, Dict[str, Any]]], batas: float) -> Tuple[float, float, Dict[str, Any]]:
    """Pesan bagian dokumen ini di jumlah harinya → (jumlah harinya, bagian yang masih diproses, isi yang digantikannya). Tulisannya tunggal: yang kedua selalu melihat
    yang pertama. Dokumen lain yang sudah dibatalkan langsung tidak dihitung, tanpa menunggu."""
    from pymongo import ReturnDocument
    from pymongo.errors import DuplicateKeyError

    from services.book_date import tanggal_buku
    kepala = {"id": f"{aksi}|{entity_id}|{pihak}|{tanggal_buku()}"}
    butir = {"kunci": kunci, "nominal": round(float(nominal or 0), 2), "oleh": (aktor or {}).get("name") or "", "oleh_id": (aktor or {}).get("id") or "",
             "at": now_iso(), "rujukan": json.dumps(rujukan), "batal": json.dumps(batal)}
    lama = ((await db[COLL].find_one(kepala, {"_id": 0, f"butir.{kunci_butir(kunci)}": 1}) or {}).get("butir") or {}).get(kunci_butir(kunci)) or {}
    for ulang in (True, False):
        try:
            doc = await db[COLL].find_one_and_update(kepala, {
                "$set": {f"butir.{kunci_butir(kunci)}": butir, "updated_at": now_iso()},
                "$setOnInsert": {"aksi": aksi, "entity_id": entity_id, "pihak": pihak, "tanggal": tanggal_buku(), "created_at": now_iso()}},
                upsert=True, projection={"_id": 0}, return_document=ReturnDocument.AFTER)
            break
        except DuplicateKeyError:
            if not ulang:
                raise
    semua, proses = doc.get("butir") or {}, 0.0
    if batas > 0 and sum(b["nominal"] for b in semua.values()) > batas:   # hanya diperiksa ke dokumennya bila jumlahnya memang lewat
        keadaan = {k: await _keadaan(b) for k, b in semua.items() if k != kunci_butir(kunci)}
        if mati := [k for k, x in keadaan.items() if x == "mati"]:
            # bersyarat `at` yang dibaca: butir yang sedang dipesan lagi oleh pembayaran baru tidak ikut terbuang
            await db[COLL].update_one({**kepala, **{f"butir.{k}.at": semua[k]["at"] for k in mati}}, {"$unset": {f"butir.{k}": "" for k in mati}})
            semua = {k: b for k, b in semua.items() if k not in mati}
        proses = sum(semua[k]["nominal"] for k, x in keadaan.items() if x == "proses")
    return round(sum(b["nominal"] for b in semua.values()), 2), round(proses, 2), {"lama": lama, "at": butir["at"]}


async def _lepas(aksi: str, entity_id: str, pihak: str, kunci: str, pesanan: Dict[str, Any]) -> None:
    """Penilaiannya ditolak: jatah yang baru dipesan dikembalikan ke isi sebelumnya. Dokumen yang pernah sah tetap dihitung; yang belum pernah
    dicatat dihapus. Hanya bila belum dipesan lagi oleh penilaian lain (`at`)."""
    from services.book_date import tanggal_buku
    k, lama = f"butir.{kunci_butir(kunci)}", pesanan.get("lama")
    await db[COLL].update_one({"id": f"{aksi}|{entity_id}|{pihak}|{tanggal_buku()}", f"{k}.at": pesanan.get("at")}, {"$set": {k: lama}} if lama else {"$unset": {k: ""}})


async def dinilai(aksi: str, *, entity_id: str, nominal: float, aktor: Dict[str, Any], pihak: str = "", kunci: str = "",
                  nominal_kini: Optional[float] = None, rujukan: Iterable[Tuple[str, Dict[str, Any]]] = (),
                  batal: Iterable[Tuple[str, Dict[str, Any]]] = ()) -> Dict[str, Any]:
    """`{dua_orang, nominal, per_hari, proses, pesanan}` — apakah dokumen ini butuh orang kedua. `nominal` = nilai dokumennya sampai sekarang (cicilannya
    dijumlah), `nominal_kini` = bagian yang baru, dijumlah dengan yang lain hari ini bila batasnya dihitung per pemasok per hari. `rujukan` =
    kueri yang menemukan dokumennya selagi berlaku, `batal` = kueri yang menemukannya sesudah dibatalkan."""
    from services import dual_control as dc
    hari, proses, pesanan = 0.0, 0.0, {}
    if pihak and kunci and await dihitung_per_hari(entity_id):
        batas = float((await dc.nilai_aksi(aksi, entity_id))["batas_nominal"] or 0)
        if batas > 0:
            hari, proses, pesanan = await _jumlahkan(aksi, entity_id, pihak, kunci, nominal if nominal_kini is None else nominal_kini, aktor, list(rujukan), list(batal), batas)
    dipakai = max(float(nominal or 0), hari)
    return {"dua_orang": await dc.butuh_orang_kedua(aksi, entity_id, dipakai), "nominal": dipakai, "per_hari": hari > float(nominal or 0) + 0.005, "proses": proses, "pesanan": pesanan}


async def periksa(aksi: str, dok: Dict[str, Any], aktor: Dict[str, Any], *, entity_id: str, nominal: float, pengaju: Iterable[Any],
                  pihak: str = "", kunci: str = "", nominal_kini: Optional[float] = None, rujukan: Iterable[Tuple[str, Dict[str, Any]]] = (),
                  sebab: str = "", izin: Iterable[Tuple[str, str]] = (), batal: Iterable[Tuple[str, Dict[str, Any]]] = (), tindakan: str = "approve") -> Dict[str, Any]:
    """403 bila uang keluar ini butuh orang kedua dan pelakunya orang yang sama dengan `pengaju`. Dipanggil sesudah semua pemeriksaan lain
    lolos dan sebelum tulisan pertama. `sebab` = kenapa pelakunya dihitung orang yang sama; `izin` = izin pintu ini."""
    from services import dual_control as dc
    n = await dinilai(aksi, entity_id=entity_id, nominal=nominal, aktor=aktor, pihak=pihak, kunci=kunci, nominal_kini=nominal_kini, rujukan=rujukan, batal=batal)
    try:
        hasil = await dc.tolak_bila_pelaku_sama(aksi, dok, aktor, entity_id, nominal=n["nominal"], pengaju=[x for x in pengaju if x],
                                                dua_orang=n["dua_orang"], sebab=sebab, izin=tuple(izin) or None, tindakan=tindakan)
    except HTTPException as exc:
        if exc.status_code != 403:
            raise
        if n["pesanan"]:
            await _lepas(aksi, entity_id, pihak, kunci, n["pesanan"])
        if n["per_hari"]:
            tunggu = (f" {rupiah(n['proses'])} di antaranya masih diproses. Bila itu tidak jadi, coba lagi sekitar {MENIT_PROSES} menit lagi."
                      if n["proses"] else "")
            raise HTTPException(status_code=403, detail=f"{exc.detail} Yang dihitung jumlah untuk pemasok ini hari ini: {rupiah(n['nominal'])}.{tunggu}") from exc
        raise
    return {**hasil, "nominal": n["nominal"]}


async def periksa_langsung(aktor: Dict[str, Any], *, entity_id: str, nominal: float, ganti: str, dok: Optional[Dict[str, Any]] = None) -> None:
    """Uang yang keluar tanpa tagihan (biaya kampanye, beli aset): tidak ada pengesahnya, jadi di atas batas dicatat lewat dokumen yang
    disetujui rekan. `ganti` = jalan penggantinya, ditulis di kalimat penolakannya."""
    await periksa("uang_keluar_langsung", dok or {}, aktor, entity_id=entity_id, nominal=nominal, pengaju=[aktor.get("id"), aktor.get("name")],
                  sebab=f"nilainya di atas batas satu orang. {ganti}")


async def periksa_uang_retur(aktor: Dict[str, Any], ret: Dict[str, Any], nominal: float) -> None:
    """Uang retur yang benar-benar keluar dari kas: aturan `retur_penjualan` ditanya LAGI di sini, karena yang menyelesaikannya bisa bukan yang
    menyetujui dan nilainya baru pasti sekarang. Pembandingnya sama dengan persetujuannya: pembuat returnya."""
    if round(float(nominal or 0), 2) <= 0:
        return
    from services.return_qc2_flow import is_qc2
    await periksa("retur_penjualan", ret, aktor, entity_id=ret.get("entity_id") or "", nominal=float(nominal),
                  pengaju=[ret.get("created_by_id"), ret.get("created_by")], sebab=f"Anda yang membuat returnya, dan {rupiah(nominal)} keluar dari kas",
                  izin=(("sales_return", "post" if is_qc2(ret) else "approve"),))


async def periksa_antar_pt(aktor: Dict[str, Any], *, pembayar: str, nominal: float, pembuat: Iterable[Any], dok: Dict[str, Any], sebab: str) -> None:
    """PG-1160 — uang antar-PT: yang mengeluarkannya bukan pembuat transaksinya."""
    await periksa("uang_antar_pt", dok, aktor, entity_id=pembayar, nominal=nominal, pengaju=pembuat, sebab=sebab)


async def kas_di_jurnal(entity_id: str, lines: Iterable[Any]) -> float:
    """PG-1138 — uang yang dikeluarkan sebuah jurnal manual: kredit dikurangi debit di semua akun kas dan bank PT itu."""
    from services.report_basis import kode_kas
    kas = await kode_kas(entity_id)
    nilai = lambda b, k: float((b.get(k) if isinstance(b, dict) else getattr(b, k, 0)) or 0)   # noqa: E731
    kode = lambda b: b.get("account_code") if isinstance(b, dict) else getattr(b, "account_code", "")   # noqa: E731
    return max(0.0, round(sum(nilai(b, "credit") - nilai(b, "debit") for b in lines or [] if kode(b) in kas), 2))
