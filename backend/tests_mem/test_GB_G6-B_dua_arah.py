"""G6-B putaran 5 — koreksi dihitung per barang: yang sudah terkirim, dan yang belum.

B1. Pesanan terkirim sebagian, satu permintaan menaikkan barang yang sudah dikirim dan menurunkan yang belum. Dulu keduanya
    dijumlah lebih dulu lalu bagian "sudah terkirim" dijepit 0 sampai 1: kenaikan barang yang sudah dikirim baru diakui saat
    sisanya dikirim (buku 2.000.000, seharusnya 2.400.000). Kini notanya dua.
B2. Selama terkirim sebagian, dasbor membagi sisa nota menurut porsi rata-rata pesanan sedangkan buku besar menurut barangnya
    (dasbor 3.333.333, buku 3.000.000). Kini keduanya menurut barangnya.

Pemeriksanya `Toko.cocok` (roll × harga berlaku + PPN), ditambah di sini: baris dasbor pesanan itu = jurnal pendapatannya,
sesudah SETIAP langkah."""
from __future__ import annotations

import importlib
import random

import pytest

from services.book_date import tanggal_buku

_rk = importlib.import_module("tests_mem.test_GB_G6-B_retur_koreksi")
dunia, _larik = _rk.dunia, _rk._larik
KSC, KANDA = _rk.KSC, _rk.KANDA
pytestmark = pytest.mark.anyio


async def dasbor_sama_buku(t) -> float:
    from services import incentive_facts as f
    baris, _ = await f.rows_for([await t.so()])
    dasbor = round(sum(b["net"] for b in baris if b["untuk"] != f.INSENTIF), 2)
    buku = (await f.book_revenue_by_order(t.ent, tanggal_buku()[:7])).get(t.oid, 0.0)
    assert dasbor == pytest.approx(buku, abs=0.03 + 0.01 * len(t.log)), {"dasbor": dasbor, "buku": buku, "log": t.log, "baris": [
        (b["source_kind"], b["product_name"], b["net"]) for b in baris if b["untuk"] != f.INSENTIF]}
    assert len({b["_id"] for b in baris}) == len(baris), "id baris kembar"
    return buku


async def cocok(t) -> dict:
    await dasbor_sama_buku(t)
    return await t.cocok()


async def ubah_harga(t, faktor: dict, diskon=None) -> dict:
    """Beberapa barang sekaligus dalam SATU permintaan: {barang ke-n: faktor}."""
    from services import amendment_service as amd
    baru = {t.pids[n]: round(t.harga[t.pids[n]] * x, 2) for n, x in faktor.items()}
    a = await t.putus(await amd.propose("sales_order", t.oid, "price_correction", [
        {"product_id": p, "field": "price", "to": h} for p, h in baru.items()], t.d["pengusul"], "uji", order_discount_percent=diskon))
    assert a["status"] in ("applied", "auto_applied"), a
    t.harga.update(baru)
    t.diskon = t.diskon if diskon is None else diskon
    t.log.append(("koreksi", faktor, diskon))
    return a


async def _nota(t) -> list:
    return [(n["kind"], n["net_amount"], n.get("deferred_net")) async for n in t.db.credit_notes.find(
        {"order_id": t.oid, "source": "amendment"}).sort("created_at", 1)]


async def _dua_barang(klien, db, dunia, ent, *, kirim=4, lunas=False, acak=None):
    """4 roll Rayon dan 4 roll Katun @ Rp 500 ribu; `kirim` roll pertama sudah terkirim (Rayon lebih dulu)."""
    t = await _rk.Toko(klien, db, dunia, ent).buka(4, 2)
    if acak:
        isi = list(t.roll.items())
        acak.shuffle(isi)
        t.roll = dict(isi)
    if lunas:
        await t.bayar()
    if kirim:
        await t.kirim(kirim)
    await cocok(t)
    return t


# ── B1: berlawanan arah ─────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("ent", [KSC, KANDA])
@pytest.mark.parametrize("lunas", [False, True])
async def test_D1_terkirim_naik_belum_terkirim_turun(klien, db, dunia, ent, lunas):
    """Rayon (terkirim) naik 20 %, Katun (belum) turun 40 %: pendapatannya naik 400 ribu saat itu juga, lewat nota debit; penurunan
    800 ribu menyusul saat Katunnya dikirim."""
    t = await _dua_barang(klien, db, dunia, ent, lunas=lunas)
    a = await ubah_harga(t, {0: 1.2, 1: 0.6})
    assert await _nota(t) == [("debit_note", 400_000, 0), ("credit_note", 800_000, 800_000)]
    assert a["impact"]["delta"] == pytest.approx(-400_000 * t.g) and len([r for r in a["result_refs"] if r["rel"] == "issued"]) == 2
    assert await dasbor_sama_buku(t) == pytest.approx(2_400_000)
    await cocok(t)
    await t.kirim(1)
    await cocok(t)
    await t.kirim()
    assert await dasbor_sama_buku(t) == pytest.approx(3_600_000)
    if (await cocok(t))["sisa"] > 0:
        await t.bayar()
        await cocok(t)


async def test_D2_terkirim_turun_belum_terkirim_naik(klien, db, dunia):
    """Sebaliknya, dan totalnya naik: nota debit tetap terbit lebih dulu."""
    t = await _dua_barang(klien, db, dunia, KANDA)
    await ubah_harga(t, {0: 0.8, 1: 1.5})
    assert await _nota(t) == [("debit_note", 1_000_000, 1_000_000), ("credit_note", 400_000, 0)]
    assert await dasbor_sama_buku(t) == pytest.approx(1_600_000)
    await cocok(t)
    await t.kirim()
    await cocok(t)


async def test_D3_satu_barang_yang_terkirim_sebagian_tetap_satu_nota(klien, db, dunia):
    """Searah → satu nota seperti biasa. Penyetuju melihat keterangannya hanya bila notanya dua."""
    t = await _dua_barang(klien, db, dunia, KANDA, kirim=2)
    a = await ubah_harga(t, {0: 0.8, 1: 0.9})
    assert len(await _nota(t)) == 1 and not any("notanya dua" in e for e in a["explain"])
    await cocok(t)
    await t.kirim(3)
    await cocok(t)
    a = await ubah_harga(t, {0: 1.5, 1: 0.5})
    assert len(await _nota(t)) == 3 and any("notanya dua" in e for e in a["explain"]), a["explain"]
    await cocok(t)
    await t.kirim()
    await cocok(t)


async def test_D4_mati_di_antara_dua_nota(klien, db, dunia, monkeypatch):
    """Nota pertama sudah terbit lalu servernya mati: diteruskan pintu berikutnya, tiap nota tepat satu."""
    from services import amendment_service as amd
    t = await _dua_barang(klien, db, dunia, KSC)
    asli, kali = amd._terbit_nota, []

    async def mati(*a, **k):
        kali.append(1)
        if len(kali) == 2:
            raise KeyboardInterrupt
        return await asli(*a, **k)
    with monkeypatch.context() as m:
        m.setattr(amd, "_terbit_nota", mati)
        with pytest.raises(KeyboardInterrupt):
            await ubah_harga(t, {0: 1.2, 1: 0.6})
    await db.order_work_locks.delete_many({})
    assert len(await _nota(t)) == 1
    t.harga.update({t.pids[0]: 12_000.0, t.pids[1]: 6_000.0})
    await t.bayar(100_000)
    assert await _nota(t) == [("debit_note", 400_000, 0), ("credit_note", 800_000, 800_000)]
    await cocok(t)


# ── B2: terkirim sebagian, dasbor = buku ────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("faktor", [0.5, 1.3])
async def test_D5_koreksi_barang_yang_belum_dikirim(klien, db, dunia, faktor):
    t = await _dua_barang(klien, db, dunia, KSC)
    await ubah_harga(t, {1: faktor})
    await cocok(t)
    await t.kirim(2)
    assert await dasbor_sama_buku(t) == pytest.approx(2_000_000 + 1_000_000 * faktor)
    await t.kirim(1)
    await cocok(t)
    await t.kirim()
    await cocok(t)


async def test_D6_retur_lalu_koreksi_lalu_kirim(klien, db, dunia):
    t = await _rk._toko(klien, db, dunia, KANDA, kirim=False, lunas=False)
    await t.kirim(2)
    await t.retur(["store_credit"])
    await t.koreksi(0.8)
    await t.kirim(1)
    assert await dasbor_sama_buku(t) == pytest.approx(800_000)
    await cocok(t)


@pytest.mark.parametrize("ent", [KSC, KANDA])
@pytest.mark.parametrize("kelompok", range(2))
async def test_D7_rangkaian_acak(klien, db, dunia, ent, kelompok):
    """6 rangkaian per kelompok: kirim beberapa roll campuran, koreksi satu atau dua barang ke arah mana pun, diskon pesanan (KSC),
    retur, bayar. Sesudah setiap langkah: buku, uang, dan dasbor."""
    from services.amendment_service import AmendmentError
    if ent == KSC:
        await _rk._nyalakan_diskon(True)
    try:
        for benih in range(kelompok * 6, kelompok * 6 + 6):
            R = random.Random(f"r5-{ent}-{benih}")
            t = await _dua_barang(klien, db, dunia, ent, kirim=R.choice((0, 1, 3)), lunas=R.random() < .4, acak=R)
            t.log.append(("benih", benih))
            for _ke in range(7):
                pilih = R.choice(["kirim", "dua", "dua", "satu", "retur", "bayar", "diskon"])
                if pilih == "kirim" and not all(x["kirim"] for x in t.roll.values()):
                    await t.kirim(R.choice((1, 1, 2, 3)))
                elif pilih == "bayar" and await t.sisa() > 1000:
                    await t.bayar(round(await t.sisa() * R.choice((.3, .6, 1.0)), 0))
                elif pilih == "retur" and len(t.dipegang()) > 1 and (all(x["kirim"] for x in t.roll.values()) or not (await t.so())["payments"]):
                    # terkirim sebagian + dibayar + diretur: piutang buku minus sampai uang muka dua arah (G6-C) tergabung
                    await t.retur([R.choice(("refund", "store_credit"))])
                elif pilih in ("dua", "satu", "diskon"):
                    f = {n: R.choice((.6, .8, 1.1, 1.25)) for n in ((0, 1) if pilih == "dua" else (R.choice((0, 1)),))}
                    if pilih == "diskon" and ent != KSC:
                        continue
                    try:
                        await ubah_harga(t, {} if pilih == "diskon" else f, R.choice([x for x in (0.0, 5.0, 10.0) if x != t.diskon]) if pilih == "diskon" else None)
                    except AmendmentError as e:
                        assert "sudah diretur semua" in str(e) or "tidak mengubah nilai" in str(e), (e, t.log)
                        continue
                else:
                    continue
                await cocok(t)
            if not all(x["kirim"] for x in t.roll.values()):
                await t.kirim()
            await cocok(t)
    finally:
        if ent == KSC:
            await _rk._nyalakan_diskon(False)


# ── D1: barang kurang dan Tutup sisa sesudah harganya dikoreksi ─────────────────────────────────────────────────────
async def tutup_sisa(t) -> dict:
    """Yang belum dikirim tidak jadi dikirim. Kelebihan uang pindah ke titipan (akun yang sama, 2-1400)."""
    from services import so_close_remaining_service as scr
    from core_utils import now_iso
    await t.db.wms_tasks.delete_many({"order_id": t.oid})      # tugas gudangnya, menurut roll yang sudah dan belum keluar
    for p in t.pids:
        isi = [x["kirim"] for x in t.roll.values() if x["pid"] == p]
        keluar, pesan = sum(isi) * _rk.METER, len(isi) * _rk.METER
        await t.db.wms_tasks.insert_one({
            "id": _rk.uid("tsk"), "task_no": _rk.uid("T"), "order_id": t.oid, "product_id": p, "warehouse_id": t.d["wid"], "entity_id": t.ent,
            "flow_type": "outbound", "quantity": pesan, "picked_qty": keluar, "shipped_qty": keluar, "created_at": now_iso(),
            "status": "dispatched" if keluar == pesan else "partially_shipped" if keluar else "created"})
    out = await scr.execute_close_remaining(t.oid, t.d["pemutus"], "Pelanggan tidak jadi mengambil sisanya")
    assert not out.get("advance_to_deposit_error"), out
    t.roll = {r: x for r, x in t.roll.items() if x["kirim"]}
    t.awal["uang_muka"] += out["advance_to_deposit"]
    t.log.append(("tutup sisa", out["advance_to_deposit"]))
    assert out["status"] == "shipped", out["status"]
    return out


@pytest.mark.parametrize("ent", [KSC, KANDA])
@pytest.mark.parametrize("faktor", [{0: 0.8}, {0: 1.2, 1: 0.6}, {1: 1.3}])
@pytest.mark.parametrize("bayar", [0.0, 0.5, 1.0])
async def test_D8_tutup_sisa_sesudah_koreksi(klien, db, dunia, ent, faktor, bayar):
    """Dulu ditolak karena bernota koreksi. Yang tersisa = barang terkirim × harga berlaku; kelebihan uangnya jadi titipan."""
    t = await _dua_barang(klien, db, dunia, ent, kirim=0)
    if bayar:
        await t.bayar(round(await t.sisa() * bayar, 2))
    await t.kirim(2)
    await ubah_harga(t, faktor)
    await t.kirim(3)
    await cocok(t)
    masuk = sum(p["amount"] for p in (await t.so())["payments"] if p.get("kind") != "nota_kredit")
    out = await tutup_sisa(t)
    k = await cocok(t)
    nilai = t.nilai_dipegang()
    assert k["piutang"] == k["sisa"] == pytest.approx(max(0.0, nilai - masuk), abs=0.05)
    assert out["advance_to_deposit"] == pytest.approx(max(0.0, masuk - nilai), abs=0.05) and k["uang_muka"] == pytest.approx(0, abs=0.05)
    assert (await t.so())["closed_short"]["grand_total_after"] == pytest.approx(nilai, abs=0.05)
    await t.retur(["refund" if bayar else "store_credit"])   # yang berikutnya membaca pesanan ini seperti pesanan bernota lain
    await cocok(t)
    await ubah_harga(t, {0: 0.9})
    await cocok(t)


async def test_D9_tutup_sisa_mati_sesudah_nota_susulannya_terbit(klien, db, dunia, monkeypatch):
    """Diulang: koreksinya tidak ditarik dua kali."""
    from services import so_close_remaining_service as scr
    t = await _dua_barang(klien, db, dunia, KSC, kirim=2)
    await ubah_harga(t, {0: 0.8, 1: 1.3})

    async def mati(*_a, **_k):
        raise KeyboardInterrupt
    with monkeypatch.context() as m:
        m.setattr(scr, "_tutup_tugas", mati)
        with pytest.raises(KeyboardInterrupt):
            await tutup_sisa(t)
    await db.order_work_locks.delete_many({})
    await db.sales_orders.update_one({"id": t.oid}, {"$unset": {"saga_lock": ""}})   # Admin melepas kuncinya, lalu Tutup sisa diulang
    await tutup_sisa(t)
    k = await cocok(t)
    assert k["sisa"] == pytest.approx(800_000 * t.g) and len([n for n in await _nota(t)]) == 3


@pytest.mark.parametrize("kind,boleh", [("nota_kredit", True), ("kas", False), ("saldo_kredit", False), ("titipan_bank", False)])
async def test_D10_sudah_dibayar_hanya_dari_uang(db, kind, boleh):
    from services.ar_allocation_service import uang_masuk
    assert (uang_masuk({"paid_total": 500.0, "payments": [{"kind": kind, "amount": 500.0}]}) == 0) is boleh
