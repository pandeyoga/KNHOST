"""G4-A — rencana kirim: SATU pembaca dan satu pemeriksa untuk "barang apa dikirim ke mana, kapan, dan lewat apa".

Satu pesanan boleh dipecah sejak awal (artikel A ke alamat A tanggal A, artikel B ke alamat B, artikel C diambil sendiri).
Isinya di `sales_orders.rencana_kirim[]`:

    {id, baris: [{line_id, qty}], cara: kirim|ambil, address_id, alamat{potret}, alamat_ringkas, lokasi_ambil, kota,
     tanggal, kurir: {jenis: ""|armada|ekspedisi|kurir_pelanggan, ekspedisi_id, ekspedisi_nama, layanan},
     ongkir: {perkiraan, ditanggung: kn|pelanggan|pelanggan_langsung}, catatan, status: rencana|final|batal, versi, final{}, riwayat[]}

`qty` dalam satuan jual baris pesanan (yang dibaca sales); `qty_dasar` hasil hitung dalam satuan stok. Yang disimpan hanya
KEPUTUSAN orang. Keadaan barangnya (disiapkan, surat jalan terbit, berangkat, diterima) dibaca dari tugas gudang, surat
jalan, dan pengiriman (`services/rencana_keadaan.py`), jadi tidak ada dua tempat yang bisa berbeda.

  baca(order)          satu-satunya pembaca. Pesanan lama, atau pesanan satu kiriman, = satu rencana yang alamat, cara, dan
                       tanggalnya SELALU diturunkan dari kepala pesanan. Isi pesanan yang berubah sesudah dipecah
                       diselaraskan di sini: kurang → ditambahkan ke rencana pertama, lebih → dikurangi dari yang terakhir.
  susun(...)           periksa isian (jumlah semua rencana = jumlah pesanan) → rencana siap simpan.
  kepala(rencana)      isian kepala pesanan yang mewakili rencana, supaya pembaca lama tetap benar.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import new_id, now_iso
from services.book_date import tanggal_buku

CARA: Dict[str, str] = {"kirim": "Dikirim", "ambil": "Ambil sendiri"}
KURIR: Dict[str, str] = {"": "Ditentukan logistik", "armada": "Armada sendiri", "ekspedisi": "Ekspedisi",
                         "kurir_pelanggan": "Kurir pelanggan"}
#: C4 — `pelanggan` = kita bayar dulu lalu ditagihkan; `pelanggan_langsung` = pelanggan membayar kurirnya sendiri: tidak ada biaya dan tidak ada tagihan
PENANGGUNG: Dict[str, str] = {"kn": "Ditanggung perusahaan", "pelanggan": "Kita talangi dulu", "pelanggan_langsung": "Pelanggan bayar langsung"}
LANGSUNG = "pelanggan_langsung"
RENCANA, FINAL, BATAL = "rencana", "final", "batal"
MAKS = 20          # kiriman per pesanan; lebih dari ini hampir pasti salah ketik
EPS = 0.005


def galat(kode: str, pesan: str, status: int = 400, **lain: Any) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": kode, "message": pesan, **lain})


def nama_baris(it: Dict[str, Any]) -> str:
    """Nama barang di kiriman. VP-3 — warna yang punya beberapa versi menyebut versinya: dua barisnya bernama sama."""
    nama = it.get("product_name") or it.get("name") or ""
    return f"{nama} (versi {it['versi_warna']})" if nama and it.get("versi_warna") else nama


def kunci_baris(items: Iterable[Dict[str, Any]]) -> List[Tuple[str, Dict[str, Any]]]:
    """[(line_id, baris)] — baris pesanan dikenali dari barangnya; barang yang sama dua kali → `<barang>#2`."""
    hitung: Dict[str, int] = {}
    out = []
    for it in items or []:
        pid = str(it.get("product_id") or "")
        hitung[pid] = hitung.get(pid, 0) + 1
        out.append((pid if hitung[pid] == 1 else f"{pid}#{hitung[pid]}", it))
    return out


def faktor_dasar(item: Dict[str, Any]) -> float:
    """Satuan stok per satu satuan jual baris itu."""
    q, dasar = float(item.get("quantity") or 0), item.get("base_quantity")
    return float(dasar) / q if dasar and q else 1.0


def ringkas_alamat(alamat: Optional[Dict[str, Any]]) -> str:
    a = alamat or {}
    return ", ".join(str(x).strip() for x in (a.get("label"), a.get("address"), a.get("city")) if str(x or "").strip())


def _kurir(k: Any) -> Dict[str, Any]:
    k = k if isinstance(k, dict) else {}
    return {"jenis": str(k.get("jenis") or ""), "ekspedisi_id": str(k.get("ekspedisi_id") or ""),
            "ekspedisi_nama": str(k.get("ekspedisi_nama") or ""), "layanan": str(k.get("layanan") or "")}


def _ongkir(o: Any) -> Dict[str, Any]:
    o = o if isinstance(o, dict) else {}
    return {"perkiraan": round(float(o.get("perkiraan") or 0), 2), "ditanggung": str(o.get("ditanggung") or "kn")}


def hidup(order: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [r for r in order.get("rencana_kirim") or [] if isinstance(r, dict) and r.get("status") != BATAL]


def dipecah(order: Dict[str, Any]) -> bool:
    """Pesanan ini punya lebih dari satu kiriman."""
    return len(hidup(order)) > 1


def _tunggal(order: Dict[str, Any], simpan: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    s = simpan or {}
    cara = str(order.get("fulfillment_method") or "kirim").strip().lower()
    cara = cara if cara in CARA else "kirim"
    alamat = dict(order.get("shipping_address") or {}) if cara == "kirim" else {}
    return {"id": s.get("id") or f"rk_{order.get('id', '')}", "cara": cara,
            "address_id": (order.get("shipping_address_id") or alamat.get("id") or "") if cara == "kirim" else "",
            "alamat": alamat, "alamat_ringkas": ringkas_alamat(alamat),
            "lokasi_ambil": (order.get("fulfillment_site_id") or "") if cara == "ambil" else "",
            "kota": ((alamat.get("city") or order.get("shipping_city") or order.get("customer_city"))
                     if cara == "kirim" else order.get("fulfillment_city")) or "",
            "tanggal": str(order.get("pickup_date" if cara == "ambil" else "delivery_date") or "")[:10],
            "kurir": _kurir(s.get("kurir")), "ongkir": _ongkir(s.get("ongkir")), "catatan": s.get("catatan") or "",
            "status": s.get("status") or RENCANA, "versi": int(s.get("versi") or 0), "final": s.get("final"),
            "riwayat": list(s.get("riwayat") or []), "turunan": simpan is None,
            "baris": [{"line_id": lid, "qty": round(float(it.get("quantity") or 0), 4)}
                      for lid, it in kunci_baris(order.get("items"))]}


def _selaraskan(rencana: List[Dict[str, Any]], items: List[Tuple[str, Dict[str, Any]]], terkunci: Iterable[str]) -> None:
    """Jumlah semua rencana = jumlah pesanan sekarang. Rencana di `terkunci` (sudah dikerjakan gudang) tidak dikurangi
    selama masih ada rencana lain."""
    kunci = set(terkunci or [])
    ada = {lid for lid, _ in items}
    for r in rencana:
        r["baris"] = [dict(b) for b in r.get("baris") or [] if b.get("line_id") in ada]
    for lid, it in items:
        mau = round(float(it.get("quantity") or 0), 4)
        isi = [(r, b) for r in rencana for b in r["baris"] if b["line_id"] == lid]
        beda = round(mau - sum(float(b.get("qty") or 0) for _, b in isi), 4)
        if beda > EPS:
            tujuan = next((x for x in isi if x[0]["id"] not in kunci), None)
            if tujuan:
                tujuan[1]["qty"] = round(float(tujuan[1]["qty"]) + beda, 4)
            else:
                r = next((x for x in rencana if x["id"] not in kunci), rencana[0])
                sama = next((b for b in r["baris"] if b["line_id"] == lid), None)
                if sama:
                    sama["qty"] = round(float(sama["qty"]) + beda, 4)
                else:
                    r["baris"].append({"line_id": lid, "qty": beda})
        elif beda < -EPS:
            lebih = -beda
            for r, b in sorted(reversed(isi), key=lambda x: x[0]["id"] in kunci):
                ambil = min(lebih, float(b["qty"]))
                b["qty"], lebih = round(float(b["qty"]) - ambil, 4), round(lebih - ambil, 4)
                if lebih <= EPS:
                    break
    for r in rencana:
        r["baris"] = [b for b in r["baris"] if float(b.get("qty") or 0) > EPS]


def baca(order: Dict[str, Any], terkunci: Iterable[str] = ()) -> List[Dict[str, Any]]:
    """Rencana kirim pesanan (salinan, urut seperti disimpan). Selalu paling sedikit satu selama pesanannya berisi."""
    simpan = hidup(order)
    items = kunci_baris(order.get("items"))
    if len(simpan) <= 1:
        rencana = [_tunggal(order, simpan[0] if simpan else None)]
    else:
        rencana = [{**r, "baris": [dict(b) for b in r.get("baris") or []], "kurir": _kurir(r.get("kurir")),
                    "ongkir": _ongkir(r.get("ongkir")), "riwayat": list(r.get("riwayat") or []),
                    "status": r.get("status") or RENCANA, "versi": int(r.get("versi") or 0), "turunan": False}
                   for r in simpan]
        _selaraskan(rencana, items, terkunci)
    per = dict(items)
    for r in rencana:
        for b in r["baris"]:
            it = per[b["line_id"]]
            b.update({"product_id": it.get("product_id", ""), "sku": it.get("sku", ""),
                      "product_name": nama_baris(it),
                      "unit": it.get("unit") or "", "qty_dasar": round(float(b["qty"]) * faktor_dasar(it), 2),
                      "satuan_dasar": it.get("base_unit") or it.get("unit") or ""})
    return rencana


def satu(order: Dict[str, Any], rencana_id: str) -> Optional[Dict[str, Any]]:
    """Rencana ber-id itu; id kosong atau tidak dikenal pada pesanan satu kiriman = kiriman satu-satunya itu."""
    semua = baca(order)
    return next((r for r in semua if r["id"] == rencana_id), semua[0] if len(semua) == 1 else None)


def id_kiriman(order: Dict[str, Any], tugas: Dict[str, Any]) -> str:
    """Id kiriman milik satu tugas gudang; "" bila pesanannya hanya satu kiriman. Tugas lama yang tidak menyebut kirimannya
    milik kiriman pertama (sama dengan pembagian di `terbit_sj.rancang`)."""
    semua = hidup(order)
    return "" if len(semua) < 2 else str(tugas.get("rencana_id") or semua[0]["id"])


def id_pasti(order: Dict[str, Any], rencana_id: str = "") -> str:
    """Id kiriman yang selalu terisi, sama dengan `satu(...)["id"]`, dari pesanan yang hanya dibaca `id` dan `rencana_kirim`-nya."""
    semua = hidup(order)
    return str(rencana_id or semua[0]["id"]) if len(semua) > 1 else semua[0]["id"] if semua else f"rk_{order.get('id', '')}"


def urut_tanggal(rencana: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Yang paling dulu dilayani: tanpa tanggal (secepatnya), lalu tanggal terdekat; sama → urutan pesanan."""
    return sorted(rencana, key=lambda r: r.get("tanggal") or "")


def kepala(rencana: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Kepala pesanan yang mewakili rencana: ada yang dikirim → kiriman pertama yang dikirim; semuanya diambil → ambil."""
    urut = urut_tanggal(rencana)
    kirim = next((r for r in urut if r["cara"] == "kirim"), None)
    ambil = next((r for r in urut if r["cara"] == "ambil"), None)
    out: Dict[str, Any] = {"fulfillment_method": "kirim" if kirim else "ambil",
                           "delivery_date": (kirim or {}).get("tanggal", ""),
                           "pickup_date": "" if kirim else (ambil or {}).get("tanggal", "")}
    if kirim:
        out.update({"shipping_address": kirim.get("alamat") or {}, "shipping_address_id": kirim.get("address_id") or "",
                    "shipping_city": (kirim.get("alamat") or {}).get("city") or kirim.get("kota") or ""})
    elif ambil:
        out.update({"fulfillment_site_id": ambil.get("lokasi_ambil") or "", "fulfillment_city": ambil.get("kota") or ""})
    return out


def tempat_barang(rencana: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """{barang: isian tempat} untuk barang yang (sebagian) diambil sendiri pada pesanan yang juga mengirim: stoknya dicari
    di kota tempat ambil dulu, dan hanya di kota itu bila seluruhnya diambil. Dibaca `alokasi_pesanan`."""
    if not any(r["cara"] == "kirim" for r in rencana):
        return {}   # seluruh pesanan ambil sendiri → aturan kepala pesanan yang berlaku
    out: Dict[str, Dict[str, Any]] = {}
    for r in rencana:
        if r["cara"] != "ambil":
            continue
        for b in r["baris"]:
            pid = b["line_id"].split("#")[0]
            semua = not any(x["line_id"].split("#")[0] == pid for q in rencana if q["cara"] == "kirim" for x in q["baris"])
            out.setdefault(pid, {"_kota": r.get("kota") or "", "_site_id": r.get("lokasi_ambil") or "", "_ambil": semua})
    return out


# ── pemeriksaan isian ───────────────────────────────────────────────────────────────────────────────────────────────
def _tanggal(nilai: Any, sebutan: str, lama: str) -> str:
    teks = str(nilai or "").strip()[:10]
    if not teks:
        return ""
    try:
        d = datetime.fromisoformat(teks).date().isoformat()
    except ValueError:
        raise galat("TANGGAL_KIRIM_SALAH", f"{sebutan}: tanggalnya belum benar. Pilih lagi dari kalender.")
    if d < tanggal_buku() and d != lama:   # tanggal lama yang memang sudah lewat tidak menghalangi perubahan lain
        raise galat("TANGGAL_KIRIM_LEWAT", f"{sebutan}: tanggalnya sudah lewat. Pilih hari ini atau sesudahnya.")
    return d


def _pilihan(k: Any) -> Tuple[str, str, str]:
    k = _kurir(k)
    return k["jenis"], k["ekspedisi_id"], k["layanan"]


def melengkapi(lama: Any, baru: Any) -> bool:
    """Kurir yang tadinya belum disebut (atau baru sebagian) diisi: bukan mengganti pilihan sales, jadi tidak perlu alasan."""
    a, b = _pilihan(lama), _pilihan(baru)
    return all(not x or x == y for x, y in zip(a, b))


async def periksa_kurir(k: Any, sebutan: str, entity_id: str = "", *, wajib: bool = False) -> Dict[str, Any]:
    """`wajib` = sales yang memilih ekspedisi menyebut nama dan layanannya; yang belum tahu memilih "Ditentukan logistik"."""
    kurir = _kurir(k)
    if kurir["jenis"] not in KURIR:
        raise galat("KURIR_TIDAK_DIKENAL", f"{sebutan}: pilih kurir dari daftar.")
    if kurir["jenis"] != "ekspedisi":
        return {**_kurir({}), "jenis": kurir["jenis"]}
    if not kurir["ekspedisi_id"]:
        if wajib:
            raise galat("EKSPEDISI_KOSONG", f"{sebutan}: pilih nama ekspedisinya, atau pilih {KURIR['']}.")
        return {**kurir, "ekspedisi_nama": ""}
    from services import ekspedisi_service
    e = await ekspedisi_service.pilihan_satu(kurir["ekspedisi_id"])
    if not e:
        raise galat("EKSPEDISI_TIDAK_ADA", f"{sebutan}: ekspedisi yang dipilih sudah tidak dipakai. Pilih yang lain.")
    layanan = [x.get("nama") for x in e.get("layanan") or []]
    if kurir["layanan"] and layanan and kurir["layanan"] not in layanan:
        raise galat("LAYANAN_TIDAK_ADA", f"{sebutan}: {e['nama']} tidak punya layanan {kurir['layanan']}. "
                                         f"Pilih salah satu: {', '.join(layanan)}.")
    if wajib and layanan and not kurir["layanan"]:
        raise galat("LAYANAN_KOSONG", f"{sebutan}: pilih layanan {e['nama']}: {', '.join(layanan)}.")
    return {**kurir, "ekspedisi_nama": e["nama"]}


def periksa_ongkir(o: Any, sebutan: str, kurir: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    import math
    try:
        ongkir = _ongkir(o)
    except (TypeError, ValueError):
        raise galat("ONGKIR_SALAH", f"{sebutan}: perkiraan ongkir harus angka.")
    if not math.isfinite(ongkir["perkiraan"]) or ongkir["perkiraan"] < 0:
        raise galat("ONGKIR_SALAH", f"{sebutan}: perkiraan ongkir tidak boleh kurang dari nol.")
    if ongkir["ditanggung"] not in PENANGGUNG:
        raise galat("ONGKIR_SALAH", f"{sebutan}: pilih siapa yang menanggung ongkir.")
    if ongkir["ditanggung"] == LANGSUNG:
        if (kurir or {}).get("jenis") != "ekspedisi":
            raise galat("ONGKIR_LANGSUNG", f"{sebutan}: pelanggan hanya bisa membayar langsung bila dikirim lewat ekspedisi. Pilih ekspedisinya, atau penanggung ongkir yang lain.")
        ongkir["perkiraan"] = 0.0
    return ongkir


def dibayar_langsung(order: Dict[str, Any], rencana_id: str) -> bool:
    """Ongkir kiriman ini dibayar pelanggan ke kurirnya. Cukup `rencana_kirim` pesanannya, tanpa isi barangnya."""
    semua = hidup(order)
    r = next((x for x in semua if x.get("id") == rencana_id), semua[0] if len(semua) == 1 else {})
    return _ongkir(r.get("ongkir"))["ditanggung"] == LANGSUNG


async def periksa_tujuan(m: Dict[str, Any], sebutan: str, customer: Dict[str, Any], *, kota: str = "", site_id: str = "",
                         lama: Optional[Dict[str, Any]] = None, lanjutan: bool = False) -> Dict[str, Any]:
    """Cara, alamat atau tempat ambil, dan tanggal satu kiriman. `kota`/`site_id` = tempat pesanan (bawaan)."""
    from services import kota as _kota
    from services.customer_identity import alamat_pesanan
    cara = str(m.get("cara") or "kirim").strip().lower()
    if cara not in CARA:
        raise galat("CARA_KIRIM_SALAH", f"{sebutan}: pilih dikirim atau ambil sendiri.")
    tanggal = _tanggal(m.get("tanggal"), sebutan, str((lama or {}).get("tanggal") or ""))
    if cara == "kirim":
        aid = str(m.get("address_id") or "").strip()
        if aid and lama and lama.get("cara") == "kirim" and aid == lama.get("address_id") and lama.get("alamat") \
                and not m.get("segarkan_alamat"):
            alamat = lama["alamat"]    # alamat yang sama tidak diperiksa ulang: potretnya tetap
        else:
            alamat = alamat_pesanan(customer, aid, metode="kirim", lanjutan=lanjutan)
        return {"cara": "kirim", "address_id": alamat.get("id") or aid, "alamat": alamat,
                "alamat_ringkas": ringkas_alamat(alamat), "lokasi_ambil": "", "kota": alamat.get("city") or "",
                "tanggal": tanggal}
    if not tanggal:
        raise galat("TANGGAL_AMBIL_KOSONG", f"{sebutan}: isi tanggal ambilnya.")
    lokasi = str(m.get("lokasi_ambil") or "").strip() or site_id
    try:
        t = await _kota.tempat_pesanan(await _kota.kota_dari_lokasi(lokasi) or kota, lokasi, ambil=True)
    except ValueError as exc:
        raise galat("TEMPAT_AMBIL_KOSONG", f"{sebutan}: {exc}")
    return {"cara": "ambil", "address_id": "", "alamat": {}, "alamat_ringkas": "", "lokasi_ambil": t["site_id"],
            "kota": t["city"], "tanggal": tanggal}


def periksa_jumlah(rencana: List[Dict[str, Any]], items: List[Dict[str, Any]]) -> None:
    """Jumlah semua kiriman = jumlah pesanan, per barang. 400 menyebut barang dan selisihnya."""
    per = kunci_baris(items)
    kenal = dict(per)
    total: Dict[str, float] = {}
    for i, r in enumerate(rencana, 1):
        if not r["baris"]:
            raise galat("KIRIMAN_KOSONG", f"Kiriman {i} belum berisi barang. Isi jumlahnya atau hapus kiriman itu.")
        for b in r["baris"]:
            if b["line_id"] not in kenal:
                raise galat("BARANG_TIDAK_DI_PESANAN", f"Kiriman {i} memuat barang yang tidak ada di pesanan ini. Muat ulang layar.")
            total[b["line_id"]] = total.get(b["line_id"], 0.0) + float(b["qty"])
    for lid, it in per:
        mau, ada = float(it.get("quantity") or 0), round(total.get(lid, 0.0), 4)
        if abs(mau - ada) <= EPS:
            continue
        nama, sat = nama_baris(it) or it.get("sku") or "Barang", it.get("unit") or ""
        beda = round(abs(mau - ada), 2)
        akhir = f"{beda:g} {sat} belum masuk kiriman mana pun" if ada < mau else f"kelebihan {beda:g} {sat}"
        raise galat("JUMLAH_KIRIMAN_BEDA", f"{nama}: dipesan {mau:g} {sat}, yang dibagi {ada:g} {sat}. {akhir[0].upper()}{akhir[1:]}.",
                    line_id=lid, dipesan=mau, dibagi=ada)


def _baris(m: Dict[str, Any], sebutan: str) -> List[Dict[str, Any]]:
    import math
    out: Dict[str, float] = {}
    for b in m.get("baris") or []:
        try:
            q = float(b.get("qty") or 0)
        except (TypeError, ValueError):
            q = float("nan")
        if not math.isfinite(q) or q < 0:
            raise galat("JUMLAH_KIRIMAN_SALAH", f"{sebutan}: jumlah barang harus angka dan tidak kurang dari nol.")
        if q > 0:
            out[str(b.get("line_id") or "")] = round(out.get(str(b.get("line_id") or ""), 0.0) + q, 4)
    return [{"line_id": k, "qty": v} for k, v in out.items()]


async def susun(masukan: List[Dict[str, Any]], *, customer: Dict[str, Any], items: List[Dict[str, Any]], entity_id: str,
                kota: str = "", site_id: str = "", lama: Iterable[Dict[str, Any]] = (), actor: Dict[str, Any],
                lanjutan: bool = False) -> List[Dict[str, Any]]:
    """Isian orang → rencana siap simpan. Belum menulis apa pun; yang salah → 400/409 berkalimat."""
    if len(masukan) > MAKS:
        raise galat("KIRIMAN_TERLALU_BANYAK", f"Paling banyak {MAKS} kiriman untuk satu pesanan.")
    sebelum = {r["id"]: r for r in lama}
    oleh, kini = actor.get("name") or "", now_iso()
    out: List[Dict[str, Any]] = []
    for i, m in enumerate(masukan, 1):
        sebutan = f"Kiriman {i}" if len(masukan) > 1 else "Pengiriman"
        asal = sebelum.get(str(m.get("id") or ""))
        baris = _baris(m, sebutan)
        if len(masukan) == 1 and not m.get("baris"):
            baris = [{"line_id": lid, "qty": round(float(it.get("quantity") or 0), 4)} for lid, it in kunci_baris(items)]
        tujuan = await periksa_tujuan(m, sebutan, customer, kota=kota, site_id=site_id, lama=asal, lanjutan=lanjutan)
        # pesanan dari sebelum nama ekspedisinya wajib: yang tidak diganti tidak ditagih
        kurir = await periksa_kurir(m.get("kurir") if tujuan["cara"] == "kirim" else {}, sebutan, entity_id,
                                    wajib=not asal or _pilihan(asal.get("kurir")) != _pilihan(m.get("kurir")))
        ongkir = periksa_ongkir(m.get("ongkir") if tujuan["cara"] == "kirim" else {}, sebutan, kurir)
        r = {"id": asal["id"] if asal else new_id("rk"), "baris": baris, **tujuan, "kurir": kurir, "ongkir": ongkir,
             "catatan": str(m.get("catatan") or "").strip()[:300], "status": (asal or {}).get("status") or RENCANA,
             "versi": int((asal or {}).get("versi") or 0), "final": (asal or {}).get("final"),
             "riwayat": list((asal or {}).get("riwayat") or [])}
        if not asal:
            r["versi"] = 1
            r["riwayat"] = [{"pada": kini, "oleh": oleh, "aksi": "dibuat", "isi": kalimat(r)}]
        out.append(r)
    if len({r["id"] for r in out}) != len(out):
        raise galat("KIRIMAN_KEMBAR", "Ada kiriman yang tercatat dua kali. Muat ulang layar lalu coba lagi.")
    periksa_jumlah(out, items)
    return out


def sebut_kurir(r: Dict[str, Any]) -> str:
    """"Armada sendiri", "JNE Reguler", "Ditentukan logistik"; kosong untuk yang diambil sendiri."""
    if r.get("cara") == "ambil":
        return ""
    k = r.get("kurir") or {}
    if k.get("jenis") == "ekspedisi":
        return (k.get("ekspedisi_nama") or KURIR["ekspedisi"]) + (f" {k['layanan']}" if k.get("layanan") else "")
    return KURIR.get(k.get("jenis") or "", "")


def tujuan(r: Dict[str, Any], ke: int = 0) -> Dict[str, Any]:
    """P1-B — ke mana, untuk siapa, kapan, dan dibawa siapa: yang dibaca petugas supaya dua kiriman pesanan yang sama tidak
    tertukar. Yang diambil sendiri tidak punya alamat."""
    ambil = r.get("cara") == "ambil"
    a = {} if ambil else r.get("alamat") or {}
    return {"rencana_id": r.get("id") or "", "cara": "ambil" if ambil else "kirim",
            "alamat_tujuan": "" if ambil else ringkas_alamat(a) or str(r.get("alamat_ringkas") or ""),
            "penerima": str(a.get("recipient_name") or "").strip(), "telepon": str(a.get("phone") or "").strip(),
            "tanggal": str(r.get("tanggal") or "")[:10], "kurir": sebut_kurir(r) if (r.get("kurir") or {}).get("jenis") else "",
            **({"kiriman_ke": ke} if ke else {})}


def semua_tujuan(order: Dict[str, Any]) -> List[Dict[str, Any]]:
    """`tujuan` tiap kiriman; bernomor (`kiriman_ke`) hanya bila pesanannya dipecah."""
    semua = baca(order)
    return [{**tujuan(r, i if len(semua) > 1 else 0), "baris": [{k: b[k] for k in ("product_name", "qty", "unit")} for b in r["baris"]]}
            for i, r in enumerate(semua, 1)]


def kalimat(r: Dict[str, Any]) -> str:
    """Satu baris yang dibaca orang: cara, tujuan, tanggal, kurir."""
    from services.kota import nama_kota
    k, kurir = r.get("kurir") or {}, sebut_kurir(r)
    if r.get("cara") == "ambil":
        return " · ".join(x for x in (CARA["ambil"], nama_kota(r.get("kota")), r.get("tanggal")) if x)
    return " · ".join(x for x in (f"Dikirim ke {r.get('alamat_ringkas') or 'alamat yang belum diisi'}",
                                  r.get("tanggal") or "tanggal bebas", kurir if k.get("jenis") else "") if x)


def isi_sama(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Dua rencana sama isinya (tanpa riwayat, versi, status)."""
    def inti(r):
        return (r.get("cara"), r.get("address_id") or "", ringkas_alamat(r.get("alamat")), r.get("lokasi_ambil") or "",
                r.get("tanggal") or "", tuple(sorted(_kurir(r.get("kurir")).items())), tuple(sorted(_ongkir(r.get("ongkir")).items())),
                r.get("catatan") or "", tuple(sorted((x["line_id"], round(float(x["qty"]), 4)) for x in r.get("baris") or [])))
    return inti(a) == inti(b)


# ── checkout ────────────────────────────────────────────────────────────────────────────────────────────────────────
def isi_checkout(payload: Any) -> None:
    """Isian kepala `POST /api/sales-orders` mengikuti rencana yang dikirim, supaya semua pemeriksaan kepala yang ada
    (alamat, tanggal, kota, stok) berlaku untuk rencananya."""
    if not payload.rencana_kirim:
        return
    if len(payload.rencana_kirim) > 1 and (payload.order_type or "").strip().lower() == "sample":
        raise galat("SAMPLE_TIDAK_DIPECAH", "Pesanan sample dikirim sekaligus. Buat pesanan terpisah bila tujuannya berbeda.")
    isi = [m if isinstance(m, dict) else m.model_dump() for m in payload.rencana_kirim]
    urut = urut_tanggal(isi)
    kirim = next((m for m in urut if m.get("cara") != "ambil"), None)
    ambil = next((m for m in urut if m.get("cara") == "ambil"), None)
    payload.fulfillment_method = "kirim" if kirim else "ambil"
    payload.delivery_date = str((kirim or {}).get("tanggal") or "")
    payload.pickup_date = "" if kirim else str((ambil or {}).get("tanggal") or "")
    if kirim:
        payload.shipping_address_id = str(kirim.get("address_id") or "") or payload.shipping_address_id
    elif ambil and ambil.get("lokasi_ambil"):
        payload.fulfillment_site_id = str(ambil["lokasi_ambil"])
