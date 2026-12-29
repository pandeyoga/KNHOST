"""F-10 (uji pra-UAT 2026-10-21, keputusan owner Q-02) — termin bayar-sebelum-kirim MENAHAN pengiriman.

Aturan (blok keras, bawaan):
* Termin dengan "DP % sebelum kirim" (`payment_terms.dp_percent`) > 0 — CBD = 100 %, DP50 = 50 % — mewajibkan
  `paid_total ≥ dp_percent × grand_total` sebelum barang keluar. Berkas ini hanya menghitung dan mencatat izinnya; yang
  menahan adalah `services/syarat_kirim.py`, di SEMUA jalur (sebelum tugas gudang lahir dan sebelum surat jalan terbit).
* Pengecualian: pemegang izin `order.release_unpaid` (bawaan Finance, Manager, Admin — dapat diubah di Peran &
  Hak Akses) memberi pengecualian per SO dengan ALASAN WAJIB; tersimpan di SO (`dispatch_payment_release`) +
  jejak audit, dan dapat dicabut lagi (juga dengan alasan).
* Dapat dikonfigurasi: persen per termin di Pengaturan → Syarat Bayar; gerbang dapat dimatikan per PT lewat
  Pusat Pengaturan `finance.dispatch_payment_gate` (block | off).
Pesanan sample punya gerbang bayarnya sendiri (Admin Sample/Finance) — tidak dinilai di sini.
Lapor Bayar CBD & DP (LB-T2) — hitungan `evaluate` yang SAMA juga menahan pesanan sebelum gudang (`pay_hold_service`,
titik periksa `confirm_core`); pagar surat jalan di sini tetap sebagai pagar kedua.
"""
import logging
from typing import Any, Dict, Iterable, Optional

from fastapi import HTTPException

from core_utils import now_iso, qty_num_id, rupiah
from db import db

logger = logging.getLogger(__name__)

EPS = 1.0   # toleransi pembulatan Rupiah
BASIS_KEY = "finance.tahan_kirim_dasar_bayar"   # PM-T3 — dasar "terbayar": tercatat | terverifikasi
KEY_TUNAI_DIHITUNG = "finance.tunai_belum_disetor_dihitung"   # G1-A (10-CC-01, M3)
CLOSED = ("done", "cancelled", "rejected", "void", "expired")
PROJ = {"_id": 0, "id": 1, "entity_id": 1, "status": 1, "is_sample": 1, "payment_term_code": 1, "payment_term": 1,
        "payment_term_name": 1, "grand_total": 1, "total_amount": 1, "paid_total": 1, "dispatch_payment_release": 1,
        "extra_billing_lines": 1, "pay_before_ship": 1,
        "order_number": 1, "number": 1, "sample_billing": 1, "sample_payment_status": 1}


async def _term(code: str, entity_id: str, cache: Dict) -> Optional[Dict[str, Any]]:
    key = ("term", code or "", entity_id or "")
    if key not in cache:
        from services import entity_master_service as ems
        cache[key] = (await ems.resolve_row("payment-terms", code, entity_id or "", include_inactive=True)) if code else None
    return cache[key]


async def _mode(entity_id: str, cache: Dict) -> str:
    key = ("mode", entity_id or "")
    if key not in cache:
        from services.config_resolver import value_of
        try:
            cache[key] = str(await value_of("finance.dispatch_payment_gate", {"entity_id": entity_id or ""}) or "block")
        except Exception:   # noqa: BLE001 — registry belum termuat: tetap blok (aman)
            cache[key] = "block"
    return cache[key]


async def _tunai_ditahan(entity_id: str, cache: Dict) -> bool:
    """CR-T3 — `finance.tahan_kirim_tunai` (per PT, bawaan mati): termin tunai diperlakukan bayar dulu 100 %."""
    key = ("tunai", entity_id or "")
    if key not in cache:
        from services.nilai_pengaturan import nilai
        cache[key] = bool(await nilai("finance.tahan_kirim_tunai", entity_id or ""))
    return cache[key]


async def _basis(entity_id: str, cache: Dict) -> str:
    """PM-T3 — `finance.tahan_kirim_dasar_bayar`: `tercatat` (semua pembayaran) | `terverifikasi` (kwitansi yang sudah
    cocok dengan mutasi bank + kwitansi tunai yang uangnya sudah di kas — bukan titipan sales yang belum disetor)."""
    key = ("basis", entity_id or "")
    if key not in cache:
        from services.config_resolver import value_of
        try:
            cache[key] = str(await value_of(BASIS_KEY, {"entity_id": entity_id or ""}) or "tercatat")
        except Exception:   # noqa: BLE001 — registry belum termuat: perilaku lama
            from config_registry import default_of
            cache[key] = str(default_of(BASIS_KEY))
    return cache[key]


async def _baris_pembayaran(order: Dict[str, Any]) -> list:
    rows = order.get("payments")
    if rows is None:
        rows = ((await db.sales_orders.find_one({"id": order.get("id")}, {"_id": 0, "payments": 1})) or {}) \
            .get("payments") or []
    return rows


async def _kwitansi_kas(order: Dict[str, Any], rows: list, cache: Dict) -> None:
    """Isi `cache[("rc", id)] = {verified, tunai, titipan_terbuka, giro}` untuk kwitansi baris uang baru (`kind` kas) pesanan:
    `verified` = `bank_verified`; `giro` = giro atau cek yang belum cair; `tunai` = cara bayar tunai (daftar induk); `titipan_terbuka` = kwitansi titipan PM-T4
    (`cash_holding_id`) yang titipannya BELUM `disetor` penuh — uangnya masih di tangan sales (10-CC-01). Gagal-tertutup
    (perbaikan putaran 1): kwitansi titipan yang dokumen titipannya tidak ditemukan juga dianggap belum disetor; titipan
    `batal` bernilai bersih 0 (baris pembalik mengikuti kwitansinya). Satu kueri kwitansi + satu kueri titipan untuk
    kwitansi yang belum ada di cache."""
    from services.ar_allocation_service import payment_kind
    from services.payment_method_service import is_cash
    from services.cash_holding_service import DISETOR
    from services.customer_balance_service import GIRO
    eid = order.get("entity_id") or ""
    ids = sorted({r.get("receipt_id") for r in rows if payment_kind(r) == "kas" and r.get("receipt_id")})
    belum = [i for i in ids if ("rc", i) not in cache]
    if not belum:
        return
    titipan: Dict[str, str] = {}
    async for rc in db.ar_receipts.find({"id": {"$in": belum}},
                                        {"_id": 0, "id": 1, "bank_verified": 1, "method": 1, "payment_method_code": 1, "entity_id": 1,
                                         "cash_holding_id": 1}):
        cara = str(rc.get("payment_method_code") or rc.get("method") or "").lower()
        cache[("rc", rc["id"])] = {"verified": bool(rc.get("bank_verified")),
                                   "tunai": await is_cash(rc.get("entity_id") or eid, rc.get("method") or ""),
                                   "titipan_terbuka": bool(rc.get("cash_holding_id")),
                                   "giro": cara in GIRO and not rc.get("bank_verified")}
        if rc.get("cash_holding_id"):
            titipan[rc["cash_holding_id"]] = rc["id"]
    if titipan:
        async for h in db.cash_holdings.find({"id": {"$in": sorted(titipan)}, "status": DISETOR},
                                             {"_id": 0, "id": 1}):
            cache[("rc", titipan[h["id"]])]["titipan_terbuka"] = False
    for i in belum:
        cache.setdefault(("rc", i), {"verified": False, "tunai": False, "titipan_terbuka": False, "giro": False})


async def _belum_uang(order: Dict[str, Any], cache: Dict) -> Dict[str, Any]:
    """`{tunai, giro, batal}` di pesanan ini; tiap kwitansi hanya di salah satunya.
    `tunai` (10-CC-01, M3) = kwitansi titipan yang BELUM disetor penuh (`dipegang`/`sebagian_disetor`), masih di tangan sales. `giro` (PP-28,
    C19) = `{kwitansi: nilai}` giro atau cek yang belum cocok dengan mutasi bank. `batal` = `{kwitansi: nilai yang pernah dihitung}` giro yang
    ditolak atau dibatalkan. Pembalik (nominal negatif) mengikuti kwitansinya, jadi yang dibatalkan bernilai bersih 0."""
    from services.ar_allocation_service import payment_kind
    rows = await _baris_pembayaran(order)
    await _kwitansi_kas(order, rows, cache)
    tunai, giro, batal = 0.0, {}, {}
    for r in rows:
        rid, n = r.get("receipt_id"), float(r.get("amount", 0) or 0)
        rc = (cache.get(("rc", rid)) or {}) if payment_kind(r) == "kas" and rid else {}
        if rc.get("titipan_terbuka"):
            tunai += n
        elif rc.get("giro"):
            giro[rid] = round(giro.get(rid, 0.0) + n, 2)
            if n < 0:   # pembaliknya ditulis bersama nilai pesanannya, lebih dulu daripada status kwitansinya
                batal[rid] = round(batal.get(rid, 0.0) - n, 2)
    return {"tunai": round(tunai, 2), "giro": {k: v for k, v in giro.items() if v > EPS}, "batal": batal}


def _izin_berlaku(rel: Dict[str, Any], shortfall: float, uang: Dict[str, Any], rows: list) -> str:
    """"" = izin kirim tanpa lunas ini masih berlaku; "nilai" = kekurangannya melebihi yang dilihat pemberinya; "giro" = ia memberi izin
    dengan melihat giro di pesanan ini, dan giro itu ditolak atau dibatalkan tanpa diganti uang.
    Yang dibandingkan kekurangan DI LUAR giro yang ia lihat: giro yang masih ditunggu tetap dianggapnya, giro baru belum pernah dilihatnya.
    Izin dari versi lama (tanpa `giro_receipts`): giro yang sudah tercatat saat itu, dan kekurangannya belum memuat gironya."""
    if rel.get("shortfall_at_release") is None:
        return ""
    lihat = rel.get("giro_receipts")
    if lihat is None:
        lihat = [r.get("receipt_id") for r in rows if str(r.get("recorded_at") or r.get("created_at") or "") <= str(rel.get("at") or "")]
    lebih = shortfall - sum(v for k, v in uang["giro"].items() if k in lihat) - (
        float(rel["shortfall_at_release"]) - float(rel.get("giro_at_release") or 0))
    if lebih <= EPS:
        return ""
    return "giro" if lebih - sum(v for k, v in uang["batal"].items() if k in lihat) <= EPS else "nilai"


async def _verified_paid(order: Dict[str, Any], cache: Dict) -> float:
    """PM-T3 — "terbayar" pada dasar `terverifikasi`: baris uang baru dari kwitansi (`kind` kas) hanya dihitung bila
    kwitansinya `bank_verified` atau bercara bayar tunai yang uangnya sudah di kas (masuk rekening kas — tidak ada mutasi
    bank untuk dicocokkan). 10-CC-01 — kwitansi tunai TITIPAN yang titipannya belum disetor penuh tidak dihitung: uangnya
    masih di tangan sales. Baris jenis lain (deposit, titipan bank, saldo kredit, nota kredit, hapus sisa, kasus)
    dihitung seperti biasa: bukan uang baru kwitansi yang menunggu mutasi bank. Pembalik (nominal negatif) mengikuti
    kwitansi asalnya."""
    from services.ar_allocation_service import payment_kind
    from services.payment_method_service import is_cash
    rows = await _baris_pembayaran(order)
    eid = order.get("entity_id") or ""
    await _kwitansi_kas(order, rows, cache)
    total = 0.0
    for r in rows:
        if payment_kind(r) == "kas":
            rid = r.get("receipt_id")
            if rid:
                rc = cache.get(("rc", rid)) or {}
                ok = rc.get("verified") or (rc.get("tunai") and not rc.get("titipan_terbuka"))
            else:
                ok = await is_cash(eid, r.get("method") or "")
            if not ok:
                continue
        total += float(r.get("amount", 0) or 0)
    return round(total, 2)


async def _tunai_dihitung(entity_id: str, cache: Dict) -> bool:
    """10-CC-01 — `finance.tunai_belum_disetor_dihitung` (per PT, bawaan tidak = keputusan M3): pada dasar `tercatat`,
    apakah tunai titipan yang belum disetor dihitung terbayar. Dasar `terverifikasi` tidak membaca kunci ini."""
    key = ("tunai_dihitung", entity_id or "")
    if key not in cache:
        from services.nilai_pengaturan import nilai
        cache[key] = bool(await nilai(KEY_TUNAI_DIHITUNG, entity_id or ""))
    return cache[key]


async def _giro_dianggap_belum_uang(entity_id: str, cache: Dict) -> bool:
    """PP-28 (keputusan pemilik C19, bawaan) — giro yang belum cair belum menjadi uang: pesanan bayar dulu menunggu cairnya, atau izin kirim tanpa
    lunas beralasan. Sakelarnya sama dengan batas kredit (`ar.eksposur_giro_belum_cair`, per PT), supaya tidak ada dua anggapan."""
    key = ("giro", entity_id or "")
    if key not in cache:
        from services.nilai_pengaturan import nilai
        cache[key] = bool(await nilai("ar.eksposur_giro_belum_cair", entity_id or ""))
    return cache[key]


def _message(st: Dict[str, Any]) -> str:
    msg = (f"Tertahan pembayaran: termin {st['term_name']} mewajibkan dibayar {rupiah(st['required'])} "
           f"({qty_num_id(st['dp_percent'])}% dari {rupiah(st['grand_total'])}) sebelum kirim; baru dibayar "
           f"{rupiah(st['paid'])} (kurang {rupiah(st['shortfall'])}). ")
    titipan = float(st.get("paid_titipan_pending") or 0)
    if titipan > EPS and st.get("paid_recorded", 0) > st["paid"] + EPS:
        msg += (f"Tunai {rupiah(titipan)} masih di tangan sales (belum disetor) — barang dilepas sesudah setorannya "
                "diterima kasir/Finance. ")
    giro, batal, lembar = float(st.get("paid_giro_pending") or 0), float(st.get("paid_giro_batal") or 0), int(st.get("giro_batal_lembar") or 0)
    if batal > EPS:
        msg += (f"{f'{lembar} giro' if lembar > 1 else f'Giro {rupiah(batal)}'} ditolak atau dibatalkan"
                f"{' dan tidak dihitung lagi' if giro > EPS else ', jadi pesanan ini kembali belum dibayar'}. ")
    if giro > EPS:
        msg += (f"Giro {rupiah(giro)} belum cair: barang dilepas sesudah gironya cair dan cocok dengan mutasi bank. ")
    if st.get("basis") == "terverifikasi" and st.get("paid_recorded", 0) > st["paid"] + titipan + giro + EPS:
        msg += (f"Pembayaran tercatat {rupiah(st['paid_recorded'])} — sebagian belum cocok dengan mutasi bank; "
                "cocokkan di Rekonsiliasi Bank. ")
    if (st.get("release_exceeded") or {}).get("sebab") == "giro":
        msg += (f"Izin kirim tanpa lunas dari {st['release_exceeded'].get('by') or 'manajer'} gugur karena giro yang mendasarinya ditolak atau "
                "dibatalkan. ")
    elif st.get("release_exceeded"):
        msg += (f"Izin kirim tanpa lunas yang lama hanya sampai kekurangan {rupiah(st['release_exceeded']['shortfall_at_release'])}; "
                "nilai pesanannya sudah naik. ")
    return msg + ("Catat pembayaran di Uang Masuk, atau minta Finance/Manager memberi pengecualian berizin di "
                  "detail SO.")


def sebab_tanpa_angka(st: Dict[str, Any]) -> str:
    """Kenapa uang yang sudah diserahkan tokonya belum dihitung, untuk orang gudang: isinya sama dengan `_message`, tanpa satu pun nominal.
    "" = memang belum dibayar."""
    out = []
    if float(st.get("paid_titipan_pending") or 0) > EPS and st.get("paid_recorded", 0) > st["paid"] + EPS:
        out.append("tunainya masih di tangan sales dan belum disetor")
    if float(st.get("paid_giro_batal") or 0) > EPS:
        out.append("gironya ditolak atau dibatalkan")
    if float(st.get("paid_giro_pending") or 0) > EPS:
        out.append("gironya belum cair")
    if st.get("basis") == "terverifikasi" and st.get("paid_recorded", 0) > st["paid"] + float(st.get("paid_titipan_pending") or 0) + float(st.get("paid_giro_pending") or 0) + EPS:
        out.append("pembayarannya sudah dicatat tetapi belum cocok dengan mutasi bank")
    return ", dan ".join(out)


async def _dibayar(order: Dict[str, Any], cache: Dict) -> tuple:
    """(yang dihitung terbayar, dasar hitungnya, `_belum_uang` dengan giro yang TIDAK dihitung terbayar)
    menurut pengaturan PT pesanan. Yang barangnya sudah berangkat semua tidak ditinjau lagi karena gironya (PP-28)."""
    tercatat = round(float(order.get("paid_total") or 0), 2)
    basis = await _basis(order.get("entity_id") or "", cache)
    # 10-CC-01 (keputusan M3 "Kamis") — tunai titipan yang belum disetor tidak membuka tahan: pada dasar `terverifikasi`
    # tidak pernah dihitung; pada dasar `tercatat` dikurangkan kecuali PT memilih `finance.tunai_belum_disetor_dihitung`.
    uang = await _belum_uang(order, cache)
    if basis == "terverifikasi":
        return min(tercatat, await _verified_paid(order, cache)), basis, uang
    from services.so_status import TANPA_TAHAN
    if order.get("status") in TANPA_TAHAN or uang["giro"] and not await _giro_dianggap_belum_uang(order.get("entity_id") or "", cache):
        uang["giro"] = {}
    kurang = sum(uang["giro"].values())
    if uang["tunai"] > EPS and not await _tunai_dihitung(order.get("entity_id") or "", cache):
        kurang += uang["tunai"]
    return round(max(0.0, tercatat - kurang), 2), basis, uang


async def dijaga_lunas(order: Dict[str, Any]) -> bool:
    """C5 (K-27) — pesanan ini tidak menambah utang: wajib bayar penuh dulu (gerbang di berkas ini yang menjaganya) atau memang
    sudah lunas. Tunggakan pesanan lain tidak menahannya lagi di `credit_gate`."""
    st = await evaluate(order)
    if st["applies"] and st["dp_percent"] >= 100:
        return True
    return st["grand_total"] > 0 and (await _dibayar(order, {}))[0] + EPS >= st["grand_total"]


async def evaluate(order: Dict[str, Any], cache: Optional[Dict] = None) -> Dict[str, Any]:
    """Status gerbang satu SO — dipakai pagar kirim, daftar Barang Keluar, meja Gudang, pelacak SO & detail SO."""
    cache = {} if cache is None else cache
    code = order.get("payment_term_code") or order.get("payment_term") or ""
    term = await _term(code, order.get("entity_id") or "", cache)
    pct = float((term or {}).get("dp_percent") or 0)
    # CR-T3 — wajib bayar 100 % bila pesanan lahir "bayar penuh sebelum kirim" (K-27, pelanggan sedang ditahan), atau
    # termin `type: cash` dan `finance.tahan_kirim_tunai` menyala untuk PT pesanan.
    if order.get("pay_before_ship") or (str((term or {}).get("type") or "").lower() == "cash"
                                        and await _tunai_ditahan(order.get("entity_id") or "", cache)):
        pct = 100.0
    from services.customer_service import _order_grand_total, ongkir_ditagih   # PK-32 — nilai tagihan (+ tagihan tambahan)
    nilai = order.get("total_amount") if order.get("grand_total") is None else order["grand_total"]   # nol = gratis, bukan belum terisi
    grand = round(_order_grand_total({**order, "grand_total": nilai}), 2)
    paid_recorded = round(float(order.get("paid_total") or 0), 2)
    required = round(grand * pct / 100.0, 2)
    mode = await _mode(order.get("entity_id") or "", cache)
    release = order.get("dispatch_payment_release") or None
    applies = pct > 0 and grand > 0 and mode != "off" and not order.get("is_sample")
    paid, basis, uang = await _dibayar(order, cache) if applies else (paid_recorded, "tercatat", {"tunai": 0.0, "giro": {}, "batal": {}})
    shortfall = round(max(0.0, required - paid), 2)
    # C5 — izinnya berlaku sampai kekurangan yang dilihat pemberinya: pesanan yang dinaikkan sesudahnya perlu izin baru
    # (ongkir yang ditagihkan sesudahnya tidak dihitung: barangnya tetap yang tadi diizinkan)
    ongkir = ongkir_ditagih(order)
    susulan = round(max(0.0, ongkir - float((release or {}).get("extra_at_release") or 0)) * pct / 100.0, 2)
    sebab = _izin_berlaku(release, shortfall - susulan, uang, await _baris_pembayaran(order)) if release and applies else ""
    lampau, release = ({**release, "sebab": sebab}, None) if sebab else (None, release)
    st = {"applies": applies, "mode": mode, "basis": basis, "paid_recorded": paid_recorded, "term_code": code,
          "paid_titipan_pending": uang["tunai"], "paid_giro_pending": round(sum(uang["giro"].values()), 2),
          "paid_giro_batal": round(sum(uang["batal"].values()), 2), "giro_batal_lembar": len(uang["batal"]), "giro_receipts": sorted(uang["giro"]),
          "term_name": order.get("payment_term_name") or (term or {}).get("name") or code,
          "dp_percent": pct, "grand_total": grand, "required": required, "paid": paid, "shortfall": shortfall,
          "released": release, "release_exceeded": lampau, "blocked": bool(applies and shortfall > EPS and not release)}
    st["message"] = _message(st) if st["blocked"] else ""
    return st


async def holds_for_orders(order_ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    """Status gerbang banyak SO sekaligus (satu query; termin & mode di-cache)."""
    ids = [i for i in dict.fromkeys(order_ids) if i]
    if not ids:
        return {}
    cache: Dict = {}
    return {o["id"]: await evaluate(o, cache) for o in await db.sales_orders.find({"id": {"$in": ids}}, PROJ).to_list(len(ids))}


def _reason(reason: str) -> str:
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise HTTPException(status_code=400, detail="Alasan pengecualian wajib diisi (min. 5 huruf).")
    return reason


async def release(order: Dict[str, Any], reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Pengecualian berizin: SO boleh dikirim walau termin belum terpenuhi. Alasan wajib, teraudit."""
    from dependencies import audit
    from services.customer_service import ongkir_ditagih
    reason = _reason(reason)
    if order.get("status") in CLOSED:
        raise HTTPException(status_code=400, detail="Pesanan sudah ditutup/dibatalkan.")
    st = await evaluate(order)
    if not st["applies"]:
        raise HTTPException(status_code=400, detail="Termin pesanan ini tidak menahan pengiriman — tidak perlu pengecualian.")
    if st["released"]:
        raise HTTPException(status_code=409, detail="Pesanan ini sudah punya pengecualian kirim.")
    lama = st["release_exceeded"]
    if not st["blocked"]:
        raise HTTPException(status_code=400, detail="Pembayaran sudah memenuhi termin — tidak perlu pengecualian.")
    rel = {"by": actor.get("name", ""), "by_id": actor.get("id", ""), "by_role": actor.get("role", ""),
           "at": now_iso(), "reason": reason, "paid_at_release": st["paid"], "required_at_release": st["required"],
           "shortfall_at_release": st["shortfall"], "giro_at_release": st["paid_giro_pending"],
           "giro_receipts": st["giro_receipts"], "extra_at_release": ongkir_ditagih(order), "term_code": st["term_code"]}
    res = await db.sales_orders.update_one(
        {"id": order["id"], **({"dispatch_payment_release.at": lama.get("at")} if lama else {
            "$or": [{"dispatch_payment_release": {"$exists": False}}, {"dispatch_payment_release": None}]})},
        {"$set": {"dispatch_payment_release": rel, "updated_at": now_iso()},
         **({"$push": {"dispatch_payment_release_history": {**lama, "superseded_at": now_iso(), "superseded_by": actor.get("name", "")}}} if lama else {})})
    if not res.modified_count:
        raise HTTPException(status_code=409, detail="Pesanan ini sudah punya pengecualian kirim.")
    await audit(actor.get("name", ""), "dispatch_payment_released", "sales_order", order["id"],
                {"reason": reason, "term": st["term_code"], "paid": st["paid"], "required": st["required"],
                 "shortfall": st["shortfall"], "order_number": order.get("order_number") or order.get("number", "")})
    # LB-T2 (B6) — pengecualian yang sama juga membuka tahan sebelum gudang dan memicu lepas otomatis (bila Admin Sales
    # sudah "Periksa & lepas"). Efek samping: kegagalannya tidak membatalkan pengecualian yang sudah tercatat.
    try:
        from services import pay_hold_service as _phs
        await _phs.clear_if_paid(order["id"], actor, why="kirim tanpa lunas")
    except Exception as exc:  # noqa: BLE001
        logger.warning("[dispatch_payment_gate] buka tahan gudang %s gagal: %s", order["id"], exc)
    return await evaluate({**order, "dispatch_payment_release": rel})


async def kabari_izin_gugur(order_id: str, receipt: Dict[str, Any]) -> int:
    """PP-28 — giro `receipt` batal dan izin kirim tanpa lunas pesanan ini gugur bersamanya: pemberi izin dan pemutus pembayaran (Finance) tahu.
    Sekali per kwitansi per pesanan, juga bila pembatalannya diteruskan sesudah server mati."""
    from services.notification_service import create_addressed
    from services.so_status import TANPA_TAHAN
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
    izin = (await evaluate(order))["release_exceeded"] if order else None
    if (izin or {}).get("sebab") != "giro" or izin.get("giro_receipts") is not None and receipt.get("id") not in izin["giro_receipts"]:
        return 0
    nomor = order.get("number") or ""
    sisa = "Semua barangnya sudah berangkat, jadi minta penggantinya ke toko." if order.get("status") in TANPA_TAHAN else (
        "Barang yang belum berangkat tertahan sampai toko membayar atau diberi izin baru.")
    return len(await create_addressed(
        permission=("payment_report", "decide"), also_users=(izin.get("by_id") or "",), notif_type="izin_giro_gugur",
        ref=f"izin_giro:{receipt.get('id')}:{order_id}", dedupe_scope="ever", severity="warning",
        title=f"Giro {nomor} batal, izin kirimnya gugur",
        body=(f"Giro {receipt.get('number') or ''} untuk {nomor} ({order.get('customer_name') or ''}) ditolak atau dibatalkan. Izin kirim tanpa lunas "
              f"dari {izin.get('by') or 'manajer'} diberikan dengan melihat giro itu, jadi tidak berlaku lagi. {sisa}"),
        link="orders", entity_id=order.get("entity_id"), doc_type="sales_order", doc_id=order_id))


async def revoke(order: Dict[str, Any], reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Cabut pengecualian — pengiriman berikutnya kembali mengikuti termin. Alasan wajib, teraudit."""
    from dependencies import audit
    reason = _reason(reason)
    prev = order.get("dispatch_payment_release")
    if not prev:
        raise HTTPException(status_code=400, detail="Pesanan ini tidak punya pengecualian kirim.")
    revoked = {**prev, "revoked_by": actor.get("name", ""), "revoked_at": now_iso(), "revoke_reason": reason}
    res = await db.sales_orders.update_one(
        {"id": order["id"], "dispatch_payment_release.at": prev.get("at")},
        {"$set": {"dispatch_payment_release": None, "updated_at": now_iso()},
         "$push": {"dispatch_payment_release_history": revoked}})
    if not res.modified_count:
        raise HTTPException(status_code=409, detail="Pengecualian sudah berubah — muat ulang pesanan.")
    await audit(actor.get("name", ""), "dispatch_payment_release_revoked", "sales_order", order["id"],
                {"reason": reason, "released_by": prev.get("by", ""),
                 "order_number": order.get("order_number") or order.get("number", "")})
    # LB-T2 — pesanan yang belum dilepas ke gudang kembali ditahan (penanda baru; hanya status `approved`).
    try:
        from services import pay_hold_service as _phs
        await _phs.start(order, actor)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[dispatch_payment_gate] tahan gudang ulang %s gagal: %s", order["id"], exc)
    return await evaluate({**order, "dispatch_payment_release": None})
