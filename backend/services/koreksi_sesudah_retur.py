"""G6-B putaran 4 — koreksi harga atau diskon pada pesanan yang sebagian barangnya sudah diretur.

Aturannya: koreksi berlaku untuk barang yang masih di tangan pelanggan atau belum dikirim. Barang yang uang returnya sudah
dihitung (`credit_note_service.barang_diretur`) tetap memakai harga saat diretur, dan uang returnya tidak dihitung ulang. Dulu
koreksinya menghitung seluruh jumlah pesanan, jadi roll yang uangnya sudah dikembalikan dipotong (atau ditagih) sekali lagi.

Batasnya nota retur, bukan barangnya: retur yang barangnya sudah kembali tetapi uangnya belum diproses MASIH DITAGIH penuh di
pesanan, jadi ikut dikoreksi. Uang returnya nanti dihitung dari harga baru (`amendment_service.effective_order`), sehingga urutan
mana pun berakhir sama. Mengeluarkannya lebih awal akan menghitungnya dua kali: sekali tidak dikoreksi, sekali lagi dikreditkan
dengan harga baru.

  bagian_nota         nilai koreksi dibagi PER BARANG: yang sudah terkirim (diakui sekarang) dan yang belum (diakui saat dikirim).
                      Berlawanan arah (barang terkirim naik, yang belum dikirim turun) → dua nota: satu angka tidak bisa menyebutnya
  hitung              idem atas barang yang tersisa sesudah retur, dan nilai yang dilewati per nota retur
  kalimat             "2 dari 4 roll sudah diretur dan tidak ikut dikoreksi." untuk pratinjau, dokumen permintaan, dan penolakan
  susulkan            returnya DIBATALKAN sesudah koreksi → barangnya dipegang pelanggan lagi, jadi koreksi yang dulu dilewati terbit
                      menyusul sebagai nota sendiri (id tetap: diulang tidak menggandakan)
  nilai_barang_kurang      jumlah pesanan turun karena barangnya kurang di gudang → nilai koreksi atas jumlah itu, yang ditarik lagi
                           oleh `susulkan_barang_kurang`
  nilai_kirim         pendapatan satu surat jalan pada harga berlaku, untuk pesanan yang harganya sudah dikoreksi lewat nota
                      (rata-rata nilai pesanan tidak lagi sama dengan harga tiap barang)
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, List, Optional, Tuple

from core_utils import next_doc_number, now_iso, rupiah, timeline_entry
from db import db
from services import baris_pesanan, config_service
from services import credit_note_service as cns
from services.baris_pesanan import urut_keluar
from services.kunci_pesanan import kunci_pesanan
from services.tax_config_service import potret_dokumen

logger = logging.getLogger(__name__)
EPS, EPS_JUMLAH = 0.01, 0.005
RECEH = 1.0   # bagian koreksi di bawah satu rupiah = sisa pembulatan, bukan nota sendiri
NILAI = ("grand_total", "total_amount", "ppn_amount")
#: retur yang barangnya sedang diurus dan uangnya belum diputus
BELUM_DIPUTUS = ("pending_approval", "approved", "inspecting", "inspected")
SISTEM = {"id": "system", "name": "Sistem"}


def per_barang(baris: List[Dict[str, Any]]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for b in baris:
        out[b["product_id"]] = round(out.get(b["product_id"], 0.0) + b["qty"], 4)
    return out


def _dasar(it: Dict[str, Any]) -> float:
    return float(it.get("base_quantity") or it.get("quantity") or 0)


def _bagi(items: List[Dict[str, Any]], jumlah: Dict[str, float], milik: Iterable[Tuple[str, float]] = ()) \
        -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(baris yang diambil sebanyak `jumlah` satuan dasar per barang, baris yang tersisa). Barang di beberapa baris diambil dari baris
    yang tercatat di nota returnya (`milik`), selain itu dari baris pertama: sama dengan nota retur (`return_service._cn_figures`)."""
    porsi: Dict[int, float] = {}
    for pid, perlu in jumlah.items():
        isi = [it for it in items if it.get("product_id") == pid]
        porsi.update(zip(map(id, isi), baris_pesanan.urai([(it.get("line_id") or "", _dasar(it)) for it in isi], max(perlu, 0.0),
                                                          [(lid, q) for lid, q in milik if any(it.get("line_id") == lid for it in isi)])))
    ambil, sisa = [], []
    for it in items:
        q, a = _dasar(it), porsi.get(id(it), 0.0)
        for wadah, bagian in ((ambil, a), (sisa, q - a)):
            if bagian > EPS_JUMLAH:
                wadah.append(it if bagian == q else {**it, "quantity": float(it.get("quantity") or 0) * bagian / q, "base_quantity": bagian})
    return ambil, sisa


def _belakang(items: List[Dict[str, Any]], jumlah: Dict[str, float]) -> List[Dict[str, Any]]:
    """Barang yang BELUM dikirim sebanyak `jumlah`: diambil dari baris terakhir, karena yang di depan sudah berangkat
    (`baris_pesanan.urut_keluar`)."""
    return _bagi(items[::-1], jumlah)[0][::-1]


async def _nilai(order: Dict[str, Any], items: List[Dict[str, Any]], diskon: float) -> Dict[str, Any]:
    """Nilai baris-baris itu, dan `barang` = nilai bersihnya (tanpa PPN) per barang."""
    if not items:
        return {**{k: 0.0 for k in NILAI}, "barang": {}}
    pr = await config_service.compute_order_pricing(
        items, entity_id=order.get("entity_id") or "", order_discount_percent=diskon,
        tax_override=(order.get("tax_override") or None), snapshot=potret_dokumen(order))
    out: Dict[str, Any] = {k: float(pr.get(k) or 0) for k in NILAI}
    kotor = sum(float(it.get("line_total") or 0) for it in pr["items"])
    f, barang = (out["grand_total"] - out["ppn_amount"]) / kotor if kotor else 0.0, {}
    for it in pr["items"]:   # diskon pesanan (dan PPN di dalam harga) dibagi sebanding nilai barisnya
        barang[it.get("product_id") or ""] = barang.get(it.get("product_id") or "", 0.0) + float(it.get("line_total") or 0) * f
    return {**out, "barang": barang}


async def _selisih(order: Dict[str, Any], lama: Tuple[list, float], baru: Tuple[list, float]) -> Dict[str, Any]:
    a, b = await _nilai(order, *baru), await _nilai(order, *lama)
    return {**{k: round(a[k] - b[k], 2) for k in NILAI},
            "barang": {p: a["barang"].get(p, 0.0) - b["barang"].get(p, 0.0) for p in {**b["barang"], **a["barang"]}}}


def _sen(per: Dict[str, float], total: float) -> Dict[str, float]:
    """Nilai per barang dibulatkan ke sen dengan jumlah tepat `total`; sisa pembulatannya ke barang terbesar."""
    out = {p: round(v, 2) for p, v in per.items() if abs(v) >= EPS}
    if out:
        besar = max(out, key=lambda p: abs(out[p]))
        out[besar] = round(out[besar] + total - sum(out.values()), 2)
    return out


async def _belum_terkirim(order: Dict[str, Any]) -> Dict[str, float]:
    """Jumlah per barang (satuan dasar) yang pendapatannya belum diakui; {} = semuanya sudah."""
    from services import gl_service as gl
    if order.get("status") in gl.FULLY_SHIPPED_STATUSES | {"delivered", "completed"} or await gl._already_posted("sales_order", order["id"]):
        return {}
    out = per_barang([{"product_id": it.get("product_id"), "qty": _dasar(it)} for it in order.get("items") or []])
    for sh in await gl._order_shipments(order["id"]):
        if sh.get("product_id") in out and await gl._already_posted("shipment_revenue", sh.get("id", "")):
            out[sh["product_id"]] = max(0.0, round(out[sh["product_id"]] - float(sh.get("qty") or 0), 4))
    return out


async def bagian_nota(order: Dict[str, Any], lama: Tuple[List[Dict[str, Any]], float],
                      baru: Tuple[List[Dict[str, Any]], float]) -> List[Dict[str, Any]]:
    """Koreksi `lama` → `baru` (baris pesanan, diskon pesanan) sebagai nota yang harus terbit, dihitung dari barangnya:
      gross, ppn   bertanda: naik > 0 (nota debit), turun < 0 (nota kredit)
      porsi        bagian nilainya yang barangnya sudah terkirim, 0 sampai 1. Tidak dibulatkan karena dikalikan nilai nota
      rincian      per barang: `sekarang` (sudah terkirim), `nanti` (belum), dan `belum` = jumlah yang belum terkirim. Pendapatan
                   `nanti` lahir bersama surat jalannya menurut jumlahnya, jadi dasbor dan buku besar membaginya sama
    Yang sudah terkirim naik sedangkan yang belum turun (atau sebaliknya) → dua nota. Satu nota hanya bisa menyebut selisih
    keduanya: pendapatan yang seharusnya diakui sekarang ikut tertunda sampai sisanya dikirim, atau tidak pernah kembali bila
    sisanya ditutup. Nota debit diurutkan lebih dulu supaya nota kreditnya tidak melewati nilai pesanan."""
    belum = await _belum_terkirim(order)
    total = await _selisih(order, lama, baru)
    nanti = await _selisih(order, (_belakang(lama[0], belum), lama[1]), (_belakang(baru[0], belum), baru[1]))
    kini = {k: round(total[k] - nanti[k], 2) for k in NILAI}
    bersih = [round(d["grand_total"] - d["ppn_amount"], 2) for d in (kini, nanti)]
    per_kini = _sen({p: v - nanti["barang"].get(p, 0.0) for p, v in total["barang"].items()}, bersih[0])
    per_nanti = _sen(nanti["barang"], bersih[1])

    def nota(gross: float, ppn: float, porsi: float, a: Dict[str, float], b: Dict[str, float]) -> Dict[str, Any]:
        return {"gross": gross, "ppn": ppn, "porsi": porsi, "rincian": [
            {"product_id": p, "sekarang": a.get(p, 0.0), "nanti": b.get(p, 0.0), "belum": belum.get(p, 0.0)} for p in {**a, **b}]}
    a, b = kini["grand_total"], nanti["grand_total"]
    if a * b < 0 and min(abs(a), abs(b)) >= RECEH:
        return sorted([nota(a, kini["ppn_amount"], 1.0, per_kini, {}), nota(b, nanti["ppn_amount"], 0.0, {}, per_nanti)],
                      key=lambda x: -x["gross"])
    porsi = 1.0 if abs(b) < RECEH else 0.0 if abs(a) < RECEH else a / (a + b)
    return [nota(total["grand_total"], total["ppn_amount"], porsi, per_kini, per_nanti)]


async def hitung(order: Dict[str, Any], lama: Tuple[List[Dict[str, Any]], float], baru: Tuple[List[Dict[str, Any]], float],
                 diretur: List[Dict[str, Any]], tersentuh: List[str]) -> Dict[str, Any]:
    """Koreksi `lama` → `baru` (baris pesanan, diskon pesanan) tanpa barang yang sudah diretur. `tersentuh` = barang yang harga atau
    diskonnya diubah."""
    from services import gl_service as gl
    from services.amendment_service import AmendmentError
    sisa_lama, sisa_baru, lewat = lama[0], baru[0], []
    per_nota: Dict[str, List[Dict[str, Any]]] = {}
    for b in diretur:
        per_nota.setdefault(b["credit_note_id"], []).append(b)
    for nid, baris in per_nota.items():
        jumlah = per_barang(baris)
        milik = [x for b in baris for x in b["baris"]]
        ambil_lama, sisa_lama = _bagi(sisa_lama, jumlah, milik)
        ambil_baru, sisa_baru = _bagi(sisa_baru, jumlah, milik)
        d = await _selisih(order, (ambil_lama, lama[1]), (ambil_baru, baru[1]))
        lewat.append({"credit_note_id": nid, "credit_note_number": baris[0]["credit_note_number"], "gross": d["grand_total"],
                      "ppn": d["ppn_amount"], "rincian": [{"product_id": p, "sekarang": v, "nanti": 0.0, "belum": 0.0} for p, v in _sen(
                          d["barang"], round(d["grand_total"] - d["ppn_amount"], 2)).items()]})
    if not any(it.get("product_id") in tersentuh for it in sisa_lama):
        raise AmendmentError("Barang yang harganya mau dikoreksi sudah diretur semua, dan uang returnya sudah dihitung dengan harga "
                             "saat diretur. Jadi tidak ada yang perlu dikoreksi.")
    delta = await _selisih(order, (sisa_lama, lama[1]), (sisa_baru, baru[1]))
    eff = await gl.order_effective_totals(order)
    before = {"grand_total": eff["grand"], "total_amount": round(float(order.get("total_amount") or 0), 2), "ppn_amount": eff["ppn"]}
    return {"before": before, "after": {k: round(before[k] + delta[k], 2) for k in NILAI}, "retur_dikecualikan": lewat,
            "bagian": await bagian_nota(order, (sisa_lama, lama[1]), (sisa_baru, baru[1]))}


# ── Kalimat untuk orang ─────────────────────────────────────────────────────────────────────────────────────────────
def _angka(x: float) -> str:
    return f"{round(x, 2):g}".replace(".", ",")


async def _belum_diproses(order_id: str) -> List[Dict[str, Any]]:
    """Barang yang returnya sedang berjalan tetapi uangnya belum diputus: {product_id, roll_id, qty}."""
    out = []
    async for rt in db.sales_returns.find({"order_id": order_id, "status": {"$in": list(BELUM_DIPUTUS)}},
                                          {"_id": 0, "items": 1, "roll_outcomes": 1}):
        diputus = rt.get("roll_outcomes") or {}
        for it in rt.get("items") or []:
            roll = it.get("roll_ids") or []
            out += [{"product_id": it.get("product_id"), "roll_id": r, "qty": float((it.get("roll_qtys") or {}).get(r) or 0)}
                    for r in roll if r not in diputus]
            if not roll:
                out.append({"product_id": it.get("product_id"), "roll_id": "", "qty": float(it.get("quantity_returned") or 0)})
    return out


async def kalimat(order: Dict[str, Any], tersentuh: List[str], diretur: List[Dict[str, Any]]) -> List[str]:
    """Yang tidak ikut dikoreksi, dan yang ikut walau sedang diretur."""
    nunggu = await _belum_diproses(order["id"])
    if not diretur and not nunggu:
        return []
    from services.return_rolls_service import returnable
    kirim = await returnable(order["id"])
    barang = {p["product_id"]: p for p in kirim["products"]}
    panjang = {r["roll_id"]: r["shipped_qty"] for r in kirim["rolls"]}
    pesan = per_barang([{"product_id": it.get("product_id"), "qty": _dasar(it)} for it in order.get("items") or []])
    nama = {it.get("product_id"): it.get("product_name") or it.get("sku") or "" for it in order.get("items") or []}
    out = []
    for pid in tersentuh:
        p = barang.get(pid) or {}
        satuan, awal = p.get("unit") or "", f"{nama.get(pid)}: " if len(pesan) > 1 else ""
        milik = [b for b in diretur if b["product_id"] == pid]
        utuh = all(b["roll_id"] and b["qty"] + EPS >= panjang.get(b["roll_id"], float("inf")) for b in milik)
        yang = " yang terkirim" if pesan.get(pid, 0) > float(p.get("shipped_qty") or 0) + EPS else ""
        if milik:
            banyak = (f"{len({b['roll_id'] for b in milik})} dari {p.get('roll_count')} roll" if utuh else
                      f"{_angka(sum(b['qty'] for b in milik))} dari {_angka(float(p.get('shipped_qty') or 0))} {satuan}")
            out.append(f"{awal}{banyak}{yang} sudah diretur dan tidak ikut dikoreksi.")
        tunggu = [b for b in nunggu if b["product_id"] == pid]
        if tunggu:
            banyak = (f"{len({b['roll_id'] for b in tunggu})} roll" if all(b["roll_id"] for b in tunggu) else
                      f"{_angka(sum(b['qty'] for b in tunggu))} {satuan}")
            out.append(f"{awal}{banyak} sedang diretur tetapi uangnya belum diproses: ikut dikoreksi, dan uang returnya nanti memakai "
                       "harga baru.")
    return out


# ── Nota susulan ────────────────────────────────────────────────────────────────────────────────────────────────────
async def tandai_nota_retur(nota: Dict[str, Any]) -> None:
    """Nota retur yang dilewati nota koreksi ini diberi tanda, supaya pembatalan returnya tahu ada koreksi yang harus menyusul."""
    for x in nota.get("retur_dikecualikan") or []:
        await db.credit_notes.update_one({"id": x["credit_note_id"]}, {"$addToSet": {"koreksi_dikecualikan": nota["id"]},
                                                                       "$set": {"koreksi_susulan": "pending"}})


async def _terbitkan(order_id: str, asal: Dict[str, Any], note_id: str, gross: float, ppn: float, porsi: float, sebab: str,
                     untuk: Dict[str, Any], actor: Dict[str, Any], rincian: Optional[List[Dict[str, Any]]] = None) -> None:
    """Satu nota susulan dari nota koreksi `asal`: id tetap, jadi aman diulang dari langkah mana pun."""
    if abs(gross) < EPS:
        return
    order = await cns._pesanan(order_id)
    kind = "credit_note" if gross < 0 else "debit_note"
    ada = await db.credit_notes.find_one({"id": note_id}, {"_id": 0, "number": 1})
    nomor = (ada or {}).get("number") or await next_doc_number("credit_notes", "number", "CN-" if gross < 0 else "DN-",
                                                               entity_id=order.get("entity_id") or None)
    nota = await cns.issue(
        kind=kind, source="amendment", order=order, number=nomor, net=round(abs(gross) - abs(ppn), 2), ppn=abs(ppn), actor=actor,
        lines=asal.get("lines") or [], note_id=note_id,
        refs={**{k: asal.get(k) for k in ("amendment_id", "amendment_number", "reason_code", "reason_label")}, "note": sebab},
        extra={"created_by": actor.get("name", ""), "susulan_untuk": untuk, "porsi_diakui": porsi, **({"rincian": rincian} if rincian else {})})
    await cns.settle(nota["id"], actor)
    from services import doc_refs_service as _refs
    for tujuan, rel in ((("sales_order", order_id), "corrects"), (("doc_amendment", asal.get("amendment_id") or ""), "issued_by")):
        if tujuan[1]:
            await _refs.safe_link(("credit_note", nota["id"]), tujuan, rel, note=sebab)
    await db.sales_orders.update_one({"id": order_id, "applied_change_ids": {"$ne": note_id}}, {
        "$addToSet": {"applied_change_ids": note_id}, "$set": {"updated_at": now_iso()},
        "$push": {"timeline": timeline_entry("amended_by_note", f"{'Nota Kredit' if gross < 0 else 'Nota Debit'} {nota['number']} menyusul",
                                             actor.get("name", ""), f"{rupiah(abs(gross))} · {sebab}")}})
    from services import ar_allocation_service as aas, billing_schedule_service as bss
    await aas._segarkan(order_id)
    await bss.kait_aman("koreksi menyusul", bss.on_order_changed, order_id, actor)


async def susulkan(order_id: str, actor: Optional[Dict[str, Any]] = None) -> int:
    """Retur yang dibatalkan: barangnya dipegang pelanggan lagi, jadi koreksi yang dulu melewatinya terbit sekarang. → banyaknya
    nota retur batal yang dituntaskan. Diulang tidak menulis apa pun."""
    n = 0
    async with kunci_pesanan(order_id, "koreksi menyusul"):
        async for cn in db.credit_notes.find({"order_id": order_id, "status": "void", "koreksi_susulan": "pending"}, {"_id": 0}):
            for nid in cn.get("koreksi_dikecualikan") or []:
                asal = await db.credit_notes.find_one({"id": nid, "status": {"$ne": "void"}}, {"_id": 0})
                x = next((x for x in (asal or {}).get("retur_dikecualikan") or [] if x["credit_note_id"] == cn["id"]), None)
                if x:
                    await _terbitkan(order_id, asal, f"{nid}_{cn['id']}", x["gross"], x["ppn"], 1.0,
                                     f"Retur {cn.get('return_number') or cn.get('number')} dibatalkan, barangnya ikut dikoreksi",
                                     {"jenis": "retur_batal", "id": cn["id"], "number": cn.get("number", "")}, actor or SISTEM,
                                     x.get("rincian"))
            await db.credit_notes.update_one({"id": cn["id"]}, {"$set": {"koreksi_susulan": "done"}})
            n += 1
    return n


async def susulkan_aman(order_id: str, actor: Optional[Dict[str, Any]] = None) -> None:
    """Sesudah uang retur dikerjakan (`kunci_uang_retur`). Gagal tidak membatalkan pembalikan returnya: nota returnya tetap bertanda
    `pending`, tampil di Posting Gagal, dan diteruskan penyapu."""
    if not order_id:
        return
    try:
        await susulkan(order_id, actor)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[G6-B] koreksi susulan pesanan %s belum terbit: %s", order_id, getattr(exc, "detail", None) or exc)


async def nilai_barang_kurang(order: Dict[str, Any], kurang: Dict[str, float]) -> Optional[Dict[str, Any]]:
    """`kurang` = {barang: jumlah satuan dasar} yang belum dikirim dan akan dikeluarkan dari pesanan memakai harga DI PESANAN.
    Harganya sudah dikoreksi lewat nota → {gross, ppn, nota, barang}: bagian koreksi untuk jumlah itu, yang harus ikut ditarik;
    None = tidak ada. `order` = isinya sebelum dikurangi."""
    from services.amendment_service import _note_baseline
    items, diskon, bernota, _ = await _note_baseline(order)
    if not bernota:
        return None
    d = await _selisih(order, (_belakang(await urut_keluar(order, items), kurang), diskon),
                       (_belakang(await urut_keluar(order, order.get("items") or []), kurang), float(order.get("order_discount_percent") or 0)))
    if abs(d["grand_total"]) < EPS:
        return None
    asal = await db.credit_notes.find_one({"order_id": order["id"], "source": "amendment", "status": {"$ne": "void"}},
                                          {"_id": 0, "id": 1}, sort=[("created_at", -1)]) or {}
    per = _sen(d["barang"], round(d["grand_total"] - d["ppn_amount"], 2))
    return {"gross": d["grand_total"], "ppn": d["ppn_amount"], "nota": asal.get("id", ""),
            "barang": [{"product_id": p, "jumlah": j, "net": per.get(p, 0.0)} for p, j in kurang.items()]}


async def susulkan_barang_kurang(order_id: str, nilai: Dict[str, Any], note_id: str, sebab: str, actor: Dict[str, Any]) -> None:
    """Terbitkan nota untuk `nilai_barang_kurang`. Barangnya belum dikirim, jadi tidak ada pendapatan yang dibalik."""
    asal = await db.credit_notes.find_one({"id": nilai["nota"]}, {"_id": 0}) or {}
    barang = nilai.get("barang") or [{**{k: nilai.get(k) for k in ("product_id", "jumlah")}, "net": round(nilai["gross"] - nilai["ppn"], 2)}]
    # nota koreksinya dari sebelum nilai per barang dicatat → susulannya juga tanpa rincian, supaya dasbor membagi keduanya sama
    lama = await db.credit_notes.find_one({"order_id": order_id, "source": "amendment", "status": {"$ne": "void"}, "id": {"$ne": note_id},
                                           "rincian": {"$exists": False}}, {"_id": 1})
    await _terbitkan(order_id, {**asal, "lines": []}, note_id, nilai["gross"], nilai["ppn"], 0.0, sebab,
                     {"jenis": "barang_kurang", "barang": [{k: x[k] for k in ("product_id", "jumlah")} for x in barang]}, actor,
                     None if lama else [{"product_id": x["product_id"], "sekarang": 0.0, "nanti": x["net"], "belum": 0.0} for x in barang])


# ── Pendapatan per surat jalan ──────────────────────────────────────────────────────────────────────────────────────
async def nilai_kirim(order: Dict[str, Any], shipment: Dict[str, Any]) -> Optional[Dict[str, float]]:
    """{net, ppn} satu surat jalan pada harga berlaku, atau None = cara biasa (porsi nilai pesanan): belum ada nota koreksi, atau
    notanya dari sebelum porsi terkirim dihitung per barang."""
    if not await db.credit_notes.find_one({"order_id": order["id"], "source": "amendment", "status": {"$ne": "void"},
                                           "porsi_diakui": {"$exists": True}}, {"_id": 1}):
        return None
    from services.amendment_service import _note_baseline
    items, diskon, _, _ = await _note_baseline(order)
    pid = shipment.get("product_id", "")
    if baris_pesanan.kembar(order, pid):   # P1-G — baris yang keluar lewat surat jalan ini
        from services import gl_service as gl
        keluar = baris_pesanan.per_kiriman({**order, "items": items}, await gl._order_shipments(order["id"]), shipment)
        ambil = [baris_pesanan.sebagian(it, q) for it, q in keluar]
    else:
        ambil = _bagi(items, {pid: float(shipment.get("qty") or 0)})[0]
    d = await _nilai(order, ambil, diskon)
    return {"net": round(d["grand_total"] - d["ppn_amount"], 2), "ppn": d["ppn_amount"]} if d["grand_total"] > 0 else None
