"""P1-F (INV-CASH-03) — kelebihan bayar yang sudah menjadi uang muka pemasok ikut mundur saat pembayaran asalnya dibatalkan.

Kelebihan bayar menjadi uang muka lewat dua jalan: kasus keuangan "Jadikan uang muka supplier" (jurnal Dr uang muka / Cr hutang,
bertanda di `vendor_bills.kelebihan_dipakai`), atau putusan saat membayar (kas `ap_advance` di samping kas pembayarannya). Bila
pembayarannya dibatalkan, uang itu tidak pernah keluar, jadi uang mukanya tidak boleh tertinggal. Aturannya satu:
  * uang muka belum dipakai → ikut ditarik, UTUH per kasus (kelebihan tagihan lain dalam kasus yang sama kembali "belum dicatat");
  * sudah dipakai di dokumen lain, walau sebagian → pembatalan ditolak 409 dengan nama dokumen pemakainya.

Pintu yang menurunkan `vendor_bills.amount_paid` memakainya dengan urutan yang sama: batal bayar tagihan dan tarik potongan nota debit
(`bill_payment_void_service`), tarik potongan uang muka (`uang_muka_pemakaian_service.batalkan_potongan`), batal bayar kontrabon
(`contra_bon_service.void_payment`), dan tarik potongan kontrabon (`contra_bon_service.tarik_potongan`); dijaga `verify_uang_mundur`:

  `periksa` (tanpa tulisan) → kunci dokumen → `tahan` → kas atau potongannya dibalik (gagal → `lepas`) → `tuntaskan`
  → `amount_paid` turun bersama `LEPAS_TAGIHAN`.

`tahan` menyembunyikan sumbernya dari kolam LEBIH DULU, baru menaikkan versi kunci kolam: pemakai yang menilai sebelum itu kalah di
kunci kolam, yang menilai sesudahnya tidak melihat uang mukanya. Tagihannya juga ditahan supaya kasus lain tidak menandai kelebihan
yang sedang hilang. Semua langkah aman diulang oleh `pemilik` yang sama (id pembayarannya), jadi pelanjut ketiga pintu itu
menjalankannya lagi dari awal bila prosesnya mati di tengah.
"""
from __future__ import annotations

from typing import Any, Dict, List

from fastapi import HTTPException

from core_utils import from_cents, now_iso, rupiah, timeline_entry, to_cents, total_dokumen
from db import db
from services import kas_void_klaim as kvk
from services import supplier_advance_service as sas

#: Ikut di tulisan yang menurunkan `amount_paid`: tagihannya boleh ditandai kasus lain lagi.
LEPAS_TAGIHAN = {"kelebihan_ditahan": ""}
PUTUSAN_LEBIH = ("ap_advance", "ap_rounding_advance")


def _tolak(kalimat: str) -> HTTPException:
    return HTTPException(status_code=409, detail=kalimat)


def _lebih(bill: Dict[str, Any], turun: float = 0.0) -> int:
    """Pelunasan di atas nilai tagihan (sen), sesudah pelunasan sebesar `turun` dibatalkan."""
    nilai = to_cents(total_dokumen(bill))
    return max(0, to_cents(bill.get("amount_paid")) - to_cents(turun) + to_cents(bill.get("ap_variance_closed")) - nilai)


async def kas_lebih(bill_id: str, intent_id: str) -> List[Dict[str, Any]]:
    """Kas uang muka yang lahir bersama pembayaran ber-niat `intent_id`, dengan `putusan`-nya, yang belum mundur seluruhnya."""
    out = []
    async for t in db.cash_transactions.find({"ref_type": "ap_advance", "ref_id": bill_id, "payment_intent_id": intent_id or "__tanpa__"},
                                             {"_id": 0}):
        p = await db.payment_variance_decisions.find_one(
            {"bill_id": bill_id, "kind": {"$in": list(PUTUSAN_LEBIH)}, "effect.cash_txn_number": t.get("number") or "__tanpa__"}, {"_id": 0})
        if t.get("status") != "void" or (p and p.get("status") != "reversed"):
            out.append({**t, "putusan": p or {}})
    return out


async def _kasus_tagihan(bill: Dict[str, Any], turun: float) -> List[str]:
    """Id kasus yang kelebihannya hilang bila pelunasan sebesar `turun` di tagihan ini dibatalkan, terbaru dulu. Kasus lama yang
    menunjuk tagihannya tetapi belum bertanda ikut dibaca."""
    tanda = [(x["kunci"].split(":")[1].split(f"_{sas.AKSI_UANG_MUKA}_")[0], to_cents(x.get("nominal"))) for x in bill.get("kelebihan_dipakai") or []]
    lama = [(c["id"], to_cents((c.get("resolution") or {}).get("amount"))) async for c in db.finance_cases.find(
        {"source.kind": "vendor_bill", "source.id": bill["id"], "status": "resolved", "resolution.action": sas.AKSI_UANG_MUKA,
         "resolution_intent.steps.kelebihan_bayar": {"$exists": False}, "uang_muka_ditarik": {"$exists": False}},
        {"_id": 0, "id": 1, "resolution.amount": 1})]
    sisa = _lebih(bill, turun)
    kurang = min(sum(n for _i, n in tanda + lama), _lebih(bill)) - sisa
    out = []
    for cid, nominal in reversed(lama + tanda):
        if kurang > 0:
            out.append(cid)
            kurang -= nominal
    return out


async def _rencana(turun: Dict[str, float], pemilik: str, intent_id: str) -> Dict[str, Any]:
    """`{pemilik, tagihan (yang punya kelebihan), kasus, kas, pihak: (PT, pemasok, jenis hutang)}` dari keadaan sekarang."""
    bills = [b async for b in db.vendor_bills.find({"id": {"$in": list(turun)}}, {"_id": 0})]
    ids = [c["id"] async for c in db.finance_cases.find(   # ditarik pembatalan ini sebelum prosesnya mati
        {"uang_muka_ditarik.pemilik": pemilik, "uang_muka_ditarik.selesai": False}, {"_id": 0, "id": 1})]
    for b in bills:
        ids += [i for i in await _kasus_tagihan(b, turun[b["id"]]) if i not in ids]
    b = bills[0] if bills else {}
    return {"pemilik": pemilik, "tagihan": [x for x in bills if _lebih(x) > 0],
            "kasus": [c async for c in db.finance_cases.find({"id": {"$in": ids}}, {"_id": 0})],
            "kas": [k for x in bills for k in await kas_lebih(x["id"], intent_id)] if intent_id else [],
            "pihak": (b.get("entity_id") or "", b.get("supplier_id") or "", b.get("ap_ledger") or sas.USAHA)}


async def _jurnal_kasus(case_id: str) -> List[Dict[str, Any]]:
    return [je async for je in db.journal_entries.find({"source_type": "finance_case", "source_id": {"$regex": f"^{case_id}:ap_adv(:|$)"},
                                                        "status": {"$ne": "void"}}, {"_id": 0})]


async def _periksa_pakai(r: Dict[str, Any]) -> None:
    pakai = await sas.pemakai_sumber(*r["pihak"], [x["id"] for x in r["kasus"] + r["kas"]])
    if pakai:
        raise _tolak(f"Kelebihan bayar dari pembayaran ini sudah menjadi uang muka dan sudah dipakai di {', '.join(pakai)}. Batalkan dulu "
                     "pemakaiannya di sana, lalu ulangi. Tidak ada yang berubah.")


async def periksa(turun: Dict[str, float], *, pemilik: str, intent_id: str = "") -> None:
    """PERIKSA tanpa tulisan sebelum kunci dokumen diambil. `turun` = {id tagihan: pelunasan yang dibatalkan}; `pemilik` = id
    pembayarannya; `intent_id` = niat bayar yang kas uang mukanya ikut mundur."""
    from services import gl_service as gl
    from services.posting_registry import tanggal_pembalik
    r = await _rencana(turun, pemilik, intent_id)
    if not (r["kasus"] or r["kas"]):
        return
    await _periksa_pakai(r)
    ent = r["pihak"][0]
    try:
        for c in r["kasus"]:
            if c.get("status") != "resolved":
                raise _tolak(f"Kasus {c.get('number') or c['id']} atas kelebihan bayar ini belum selesai diproses. Selesaikan dulu, lalu ulangi.")
            for je in await _jurnal_kasus(c["id"]):
                await gl.preflight_entry(
                    lines=[{"account_code": x.get("account_code"), "debit": float(x.get("credit") or 0), "credit": float(x.get("debit") or 0)}
                           for x in je.get("lines") or []],
                    entity_id=ent, date=gl.tanggal_pembalik_tagihan(je), source_type="finance_case_reversal")
        for k in r["kas"]:
            if k.get("status") != "void":
                if float(k.get("reconciled_amount") or 0) > 0:
                    raise _tolak(kvk.PESAN_TERCOCOK.format(nomor=k.get("number") or ""))
                await kvk.periksa_pembalik(k, ent, tanggal_pembalik(k.get("txn_date")))
    except (ValueError, kvk.KasTidakDibatalkan) as exc:   # termasuk periode yang sudah ditutup
        raise _tolak(f"Uang muka dari pembayaran ini belum bisa ditarik: {exc}") from exc


async def tahan(turun: Dict[str, float], *, pemilik: str, alasan: str, oleh: str, intent_id: str = "") -> Dict[str, Any]:
    """Di bawah kunci dokumen, SEBELUM uangnya dibalik: tagihan dan sumber uang mukanya ditahan. → rencana untuk `lepas` atau
    `tuntaskan`. Ditolak → 409 dan semua yang ditahan sudah dilepas."""
    r = await _rencana(turun, pemilik, intent_id)
    isi = {"pemilik": pemilik, "alasan": alasan, "oleh": oleh, "at": now_iso(), "selesai": False}
    try:
        for b in r["tagihan"]:   # `kelebihan_rev` sama = belum ada kasus lain yang menandainya sejak rencana dibaca
            await _satu(db.vendor_bills, b["id"], {"kelebihan_ditahan": {"$exists": False}, "kelebihan_rev": b.get("kelebihan_rev")},
                        {"kelebihan_ditahan": pemilik}, {"kelebihan_ditahan": pemilik}, f"Tagihan {b.get('bill_number') or ''}")
        for c in r["kasus"]:
            await _satu(db.finance_cases, c["id"], {"status": "resolved", "uang_muka_ditarik": {"$exists": False}},
                        {"uang_muka_ditarik.pemilik": pemilik}, {"uang_muka_ditarik": isi}, f"Uang muka kasus {c.get('number') or ''}")
        await kvk.tahan([k["id"] for k in r["kas"]], pemilik=pemilik, dokumen="vendor_bill")
        if r["kasus"] or r["kas"]:
            for _ in range(20):   # kalah = pemakai lain baru saja menulis: baca ulang pemakainya, lalu coba lagi
                versi = await sas.versi_kolam(*r["pihak"])
                await _periksa_pakai(r)
                if await sas.naikkan_versi(*r["pihak"], versi):
                    break
            else:
                raise _tolak("Uang muka pemasok ini sedang dipakai proses lain. Muat ulang lalu ulangi.")
    except (HTTPException, kvk.KasTidakDibatalkan) as exc:
        await lepas(r)
        if isinstance(exc, HTTPException):
            raise
        raise _tolak(str(exc)) from exc
    return r


async def _satu(koleksi: Any, doc_id: str, bebas: Dict[str, Any], milik: Dict[str, Any], isi: Dict[str, Any], sebutan: str) -> None:
    res = await koleksi.update_one({"id": doc_id, "$or": [bebas, milik]}, {"$set": {**isi, "updated_at": now_iso()}})
    if not res.matched_count:
        raise _tolak(f"{sebutan} baru saja berubah atau sedang diproses pembatalan lain. Muat ulang lalu ulangi.")


async def lepas(r: Dict[str, Any]) -> None:
    """Pembatalannya tidak jadi (uangnya belum dibalik): semua yang ditahan pembatalan ini kembali seperti semula."""
    pemilik = r["pemilik"]
    await db.vendor_bills.update_many({"kelebihan_ditahan": pemilik}, {"$unset": LEPAS_TAGIHAN})
    await db.finance_cases.update_many({"uang_muka_ditarik.pemilik": pemilik, "uang_muka_ditarik.selesai": False},
                                       {"$unset": {"uang_muka_ditarik": ""}})
    await kvk.lepas([k["id"] for k in r["kas"]], pemilik=pemilik)


async def tuntaskan(r: Dict[str, Any], *, alasan: str, oleh: str) -> str:
    """Sesudah uangnya dibalik: jurnal kasus dan kas uang muka yang ditahan dibalik, tandanya di tagihan dilepas. → potongan
    kalimat untuk linimasa tagihan. Galat → 409; kunci dokumennya sengaja dibiarkan terpasang supaya penyapu meneruskannya."""
    label = []
    try:
        for c in r["kasus"]:
            label.append(f"uang muka {rupiah(await _tarik_kasus(c, r['pemilik'], alasan, oleh))} (kasus {c.get('number') or c['id']})")
        for k in r["kas"]:
            await _tarik_kas(k, r["pemilik"], alasan, oleh)
            label.append(f"uang muka {rupiah(k.get('amount'))} (kas {k.get('number') or k['id']})")
    except Exception as exc:  # noqa: BLE001 — uangnya sudah dibalik: tidak boleh berhenti diam-diam
        raise _tolak(f"Uangnya sudah dibatalkan, tetapi uang mukanya belum selesai ditarik: {str(getattr(exc, 'detail', None) or exc)[:200]}. "
                     "Sisanya diteruskan otomatis beberapa menit lagi.") from exc
    return f" · {', '.join(label)} ikut ditarik" if label else ""


async def _tarik_kasus(c: Dict[str, Any], pemilik: str, alasan: str, oleh: str) -> float:
    from services import gl_service as gl
    sen, kunci = 0, set()
    for je in await _jurnal_kasus(c["id"]):
        sid = je["source_id"]
        await gl.post_durable(
            "finance_cases", c["id"], lambda s=sid, t=gl.tanggal_pembalik_tagihan(je): gl.reverse_document(
                "finance_case", s, reason=f"pembayaran asalnya dibatalkan: {alasan}"[:200], actor_name=oleh, date=t),
            source_type="finance_case_reversal", source_id=sid, field="uang_muka_ditarik.gl_status", raise_on_fail=True)
        sen += to_cents(je.get("total_debit"))
    sid = ((c.get("resolution_intent") or {}).get("payload") or {}).get("supplier_id") or c.get("supplier_id") or ""
    await _kartu(sid, sen, f"kasus:{c['id']}:uang_muka:ditarik")
    async for b in db.vendor_bills.find({"kelebihan_dipakai.kunci": {"$regex": f"^kasus:{c['id']}_"}}, {"_id": 0, "kelebihan_dipakai": 1}):
        kunci |= {x["kunci"] for x in b["kelebihan_dipakai"] if x["kunci"].startswith(f"kasus:{c['id']}_")}
    for k in kunci:
        await db.vendor_bills.update_many({"kelebihan_dipakai.kunci": k}, {"$pull": {"kelebihan_dipakai": {"kunci": k}}, "$inc": {"kelebihan_rev": 1}})
    await db.finance_cases.update_one({"id": c["id"], "uang_muka_ditarik.pemilik": pemilik, "uang_muka_ditarik.selesai": False}, {
        "$set": {"uang_muka_ditarik.selesai": True, "updated_at": now_iso()},
        "$push": {"timeline": timeline_entry("uang_muka_ditarik", "Uang muka ditarik kembali", oleh,
                                             f"{rupiah(from_cents(sen))} · pembayaran asalnya dibatalkan · {alasan}")}})
    return from_cents(sen)


async def _tarik_kas(k: Dict[str, Any], pemilik: str, alasan: str, oleh: str) -> None:
    from services import payment_variance_service as pvs
    from services.posting_registry import tanggal_pembalik
    if k.get("status") != "void":
        kas = await kvk.batal_kas(k["id"], alasan=alasan, pelaku={"name": oleh}, tgl=tanggal_pembalik(k.get("txn_date")),
                                  label=k.get("number") or "", dokumen="vendor_bill", pemilik=pemilik)
        if not kas and (await db.cash_transactions.find_one({"id": k["id"]}, {"_id": 0, "status": 1}) or {}).get("status") != "void":
            raise RuntimeError(f"kas {k.get('number') or ''} sedang diproses pembatalan lain")
    p = k["putusan"]
    if p.get("saldo_pemasok_ditulis"):
        await _kartu(p.get("supplier_id") or "", to_cents(p.get("amount")), f"{p['id']}:ditarik")
    if p and p.get("status") != "reversed":
        await pvs.reverse_decision(p["id"], alasan, {"name": oleh})


async def _kartu(supplier_id: str, sen: int, tanda: str) -> None:
    """`suppliers.advance_balance` (keterangan lama, semua PT) turun sekali per `tanda`."""
    await db.suppliers.update_one({"id": supplier_id, "advance_langkah": {"$ne": tanda}}, {
        "$inc": {"advance_balance": -from_cents(sen)}, "$set": {"updated_at": now_iso()},
        "$push": {"advance_langkah": {"$each": [tanda], "$slice": -200}}})
