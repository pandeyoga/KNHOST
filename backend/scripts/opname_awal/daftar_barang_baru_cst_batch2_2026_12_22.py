"""BARANG-BARU-CST BATCH 2 (22 Des 2026) — daftarkan barang baru opname Gudang Woven PT Cipta Sandang (produksi, SEKALI).

Sumber: berkas persiapan `Persiapan_Barang_Baru_CST_Woven_Batch2_2026-12-22.xlsx` (dari `Opname_Woven_4.xlsx`, hanya baris
BARU; 5 baris batch 1 — SNOWY SILKY/MR. JAE HYUN & CERUTY UL/PT. BUDI AGUNG, BMM-2612-0001/0002 — sudah terdaftar dan TIDAK
ada di berkas ini). Lembar sama dengan batch 1: "Pemasok", "Induk & Varian", "Roll (BMM)".

Berbeda dengan batch 1, rencana TIDAK tertanam: dibaca dari berkas (diperiksa silang antar-lembar: jumlah roll/yard per warna,
nomor warna urut, dokumen BMM per pemasok, PT/kategori/asal/grade/lot/satuan/gudang), total harapan dihitung dari berkas
(opsional dikunci `--harap-roll/--harap-yard/--sha256`). Kode singkat pemasok WAJIB diberikan per pemasok
(`--kode-pemasok "SURITEX=SRT" --kode-pemasok "GISTEX=GST"`) — keputusan pemilik, bukan kolom kuning berkas.

Pembuatan memakai fungsi skrip batch 1 (`daftar_barang_baru_cst_2026_12_22`, lapisan layanan yang sama dengan router:
klaim kode pemasok atomik, nomor SUP-/artikel/BMM, generate varian, BMM mode adaptasi diposting, audit; TANPA job cetak,
TANPA HPP, TANPA jurnal) dengan penanda sendiri `[BARANG-BARU-CST-2026-12-22-B2]` + `[<kode pemasok>]` di catatan BMM.

Aman diulang: pemasok dikenali dari nama + PT (+ kode), induk dari nama + PT pendaftar + pemasok, varian dari induk + warna,
BMM dari penanda B2. Jalan ulang sesudah sukses membuat 0; sesudah gagal di tengah melanjutkan.

  docker exec -i -w /app/backend kn-backend python -m scripts.opname_awal.daftar_barang_baru_cst_batch2_2026_12_22 \
      --cek --berkas /tmp/barang_baru_cst_b2.xlsx --kode-pemasok "SURITEX=SRT" --kode-pemasok "GISTEX=GST"
  docker exec -i -w /app/backend kn-backend python -m scripts.opname_awal.daftar_barang_baru_cst_batch2_2026_12_22 \
      --terapkan --berkas /tmp/barang_baru_cst_b2.xlsx --kode-pemasok "SURITEX=SRT" --kode-pemasok "GISTEX=GST" --backup-ok

Kode keluar: 0 = selesai/rencana bersih · 2 = penghalang (tidak ada yang ditulis) · 1 = gagal di tengah (jalankan ulang).
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]          # backend/
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.opname_awal import daftar_barang_baru_cst_2026_12_22 as b1  # noqa: E402  (memuat .env dev)

TANDA = "[BARANG-BARU-CST-2026-12-22-B2]"
NAMA_BERKAS = "Persiapan_Barang_Baru_CST_Woven_Batch2_2026-12-22.xlsx"
BERKAS_BAWAAN = "/tmp/barang_baru_cst_b2.xlsx"
NAMA_SKRIP = "daftar_barang_baru_cst_batch2_2026_12_22"
Penghalang = b1.Penghalang
log, yd, EPS = b1.log, b1.yd, b1.EPS
PT, KODE_PT, KATEGORI, GRADE, LOT, SATUAN = b1.PT, b1.KODE_PT, b1.KATEGORI, b1.GRADE, b1.LOT, b1.SATUAN
NAMA_GUDANG = b1.NAMA_GUDANG


def _teks(v: Any) -> str:
    """Teks sel; angka bulat (warna angka 39 tersimpan sebagai bilangan) → '39', bukan '39.0'."""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return "" if v is None else str(v).strip()


_angka, _kolom = b1._angka, b1._kolom


def kode_dari_argumen(daftar: List[str]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for s in daftar or []:
        if "=" not in s:
            raise Penghalang(f"--kode-pemasok '{s}' harus berbentuk \"NAMA PEMASOK=KODE\".")
        nama, kode = s.rsplit("=", 1)
        nama, kode = nama.strip(), kode.strip().upper()
        if not nama or not re.fullmatch(r"[A-Z]{3}", kode):
            raise Penghalang(f"--kode-pemasok '{s}': kode singkat harus 3 huruf.")
        if nama in out:
            raise Penghalang(f"--kode-pemasok untuk '{nama}' diberikan dua kali.")
        out[nama] = kode
    if len(set(out.values())) != len(out):
        raise Penghalang(f"--kode-pemasok: kode ganda {out}.")
    return out


def baca_berkas(path: str, kode_arg: Dict[str, str]) -> Dict[str, Any]:
    """Baca berkas persiapan → rencana (urut berkas). Pemeriksaan silang antar-lembar; ada yang salah → Penghalang."""
    import openpyxl
    p = Path(path)
    if not p.is_file():
        raise Penghalang(f"Berkas {path} tidak ada (salin dulu ke kontainer).")
    sha = hashlib.sha256(p.read_bytes()).hexdigest()
    wb = openpyxl.load_workbook(str(p), read_only=True, data_only=True)
    salah: List[str] = []
    cat: List[str] = []
    try:
        for nm in ("Pemasok", "Induk & Varian", "Roll (BMM)"):
            if nm not in wb.sheetnames:
                raise Penghalang(f"Berkas tanpa lembar '{nm}' (ada: {wb.sheetnames}).")

        # Lembar Pemasok (urut berkas)
        rows = list(wb["Pemasok"].iter_rows(values_only=True))
        k = _kolom(rows[0], ["Nama pemasok (dari berkas)", "PT pemilik catatan", "Kode singkat (usulan)",
                             "Jumlah artikel", "Jumlah roll"], "Pemasok")
        sup: Dict[str, Dict[str, Any]] = {}
        for r in rows[1:]:
            nama = _teks(r[k["Nama pemasok (dari berkas)"]])
            if not nama:
                continue
            if nama in sup:
                salah.append(f"Pemasok '{nama}' dua kali di lembar Pemasok")
            if not _teks(r[k["PT pemilik catatan"]]).upper().startswith(KODE_PT):
                salah.append(f"PT pemasok {nama} '{_teks(r[k['PT pemilik catatan']])}' bukan {KODE_PT}")
            usul = _teks(r[k["Kode singkat (usulan)"]]).upper()
            kode = kode_arg.get(nama, "")
            if not kode:
                salah.append(f"Kode singkat pemasok '{nama}' tidak diberikan: tambahkan --kode-pemasok \"{nama}=XXX\" "
                             f"(usulan berkas {usul or '-'}; keputusan pemilik)")
            elif usul and usul != kode:
                cat.append(f"Kode singkat {nama}: dipakai {kode} (--kode-pemasok), usulan berkas {usul}.")
            sup[nama] = {"kode": kode, "jml_artikel": _angka(r[k["Jumlah artikel"]]),
                         "jml_roll": _angka(r[k["Jumlah roll"]])}
        lebih = sorted(set(kode_arg) - set(sup))
        if lebih:
            salah.append(f"--kode-pemasok untuk pemasok yang tidak ada di berkas: {lebih} (berkas: {list(sup)})")
        if not sup:
            salah.append("Lembar Pemasok kosong")

        # Lembar Induk & Varian
        rows = list(wb["Induk & Varian"].iter_rows(values_only=True))
        k = _kolom(rows[0], ["Jenis", "Nama artikel", "Warna", "Nomor warna", "PT pendaftar", "Kategori", "Asal",
                             "Pemasok", "Grade", "Jumlah roll", "Total yard"], "Induk & Varian")
        rencana: List[Dict[str, Any]] = []
        per_art: Dict[str, Dict[str, Any]] = {}
        for i, r in enumerate(rows[1:], start=2):
            jenis = _teks(r[k["Jenis"]]).upper()
            if not jenis:
                continue
            art, pem = _teks(r[k["Nama artikel"]]), _teks(r[k["Pemasok"]])
            pfx = f"Induk & Varian baris {i} ({jenis} {art}): "
            if _teks(r[k["PT pendaftar"]]).upper() != KODE_PT or not _teks(r[k["Kategori"]]).startswith(KATEGORI) \
                    or not _teks(r[k["Asal"]]).upper().startswith("L"):
                salah.append(pfx + f"PT/kategori/asal {_teks(r[k['PT pendaftar']])} · {_teks(r[k['Kategori']])} · "
                             f"{_teks(r[k['Asal']])} (harus {KODE_PT} · {KATEGORI} · Lokal)")
            if pem not in sup:
                salah.append(pfx + f"pemasok '{pem}' tidak ada di lembar Pemasok")
            if jenis == "INDUK":
                if art in per_art:
                    salah.append(pfx + "induk dua kali")
                    continue
                if any(x["pemasok"] == pem for x in rencana):
                    salah.append(pfx + f"pemasok '{pem}' sudah punya induk lain — satu induk per pemasok (satu BMM per "
                                 "pemasok)")
                x = {"pemasok": pem, "kode": (sup.get(pem) or {}).get("kode", ""), "induk": art,
                     "bmm": f"BMM-{len(rencana) + 1}", "warna": []}
                rencana.append(x)
                per_art[art] = x
            elif jenis == "VARIAN":
                x = per_art.get(art)
                if not x:
                    salah.append(pfx + "varian sebelum/tanpa baris INDUK")
                    continue
                if pem != x["pemasok"]:
                    salah.append(pfx + f"pemasok '{pem}' ≠ pemasok induk '{x['pemasok']}'")
                warna = _teks(r[k["Warna"]])
                if not warna or warna.casefold() in {w["warna"].casefold() for w in x["warna"]}:
                    salah.append(pfx + f"warna '{warna}' kosong/ganda")
                    continue
                if _teks(r[k["Nomor warna"]]) != f"{len(x['warna']) + 1:03d}":
                    salah.append(pfx + f"nomor warna '{_teks(r[k['Nomor warna']])}' (harus "
                                 f"{len(x['warna']) + 1:03d} — urut berkas)")
                if _teks(r[k["Grade"]]).upper() != GRADE:
                    salah.append(pfx + f"grade '{_teks(r[k['Grade']])}' (harus {GRADE})")
                n, t = _angka(r[k["Jumlah roll"]]), _angka(r[k["Total yard"]])
                if n is None or t is None or n <= 0 or t <= 0 or not float(n).is_integer():
                    salah.append(pfx + f"jumlah roll/yard '{r[k['Jumlah roll']]}' / '{r[k['Total yard']]}' tidak sah")
                    continue
                x["warna"].append({"warna": warna, "roll": int(n), "yard": float(t), "panjang": []})
            else:
                salah.append(pfx + f"jenis '{jenis}' (harus INDUK/varian)")
        for x in rencana:
            if not x["warna"]:
                salah.append(f"Induk {x['induk']} tanpa varian")
        for nama, s in sup.items():
            xs = [x for x in rencana if x["pemasok"] == nama]
            if not xs:
                salah.append(f"Pemasok {nama} tanpa induk di lembar Induk & Varian")
                continue
            n = sum(w["roll"] for w in xs[0]["warna"])
            if s["jml_artikel"] != 1.0 or s["jml_roll"] != float(n):
                salah.append(f"Lembar Pemasok {nama}: {s['jml_artikel']} artikel / {s['jml_roll']} roll ≠ 1 / {n}")

        # Lembar Roll (BMM)
        rows = list(wb["Roll (BMM)"].iter_rows(values_only=True))
        k = _kolom(rows[0], ["No", "Dokumen BMM (usulan)", "Artikel", "Warna", "Grade", "LOT", "Roll ke-",
                             "Panjang (yard)", "Satuan", "Gudang (usulan)"], "Roll (BMM)")
        no_harap = 1
        for i, r in enumerate(rows[1:], start=2):
            if all(_teks(c) == "" for c in r):
                continue
            if r[k["No"]] is None and _teks(r[k["Dokumen BMM (usulan)"]]).upper() == "TOTAL":
                break
            pfx = f"Roll (BMM) baris {i}: "
            if _angka(r[k["No"]]) != float(no_harap):
                salah.append(pfx + f"No {r[k['No']]} (harus {no_harap})")
            no_harap += 1
            x = per_art.get(_teks(r[k["Artikel"]]))
            warna = _teks(r[k["Warna"]])
            w = next((w for w in (x or {}).get("warna", []) if w["warna"] == warna), None)
            if not x or not w:
                salah.append(pfx + f"artikel/warna '{_teks(r[k['Artikel']])}' / '{warna}' tidak ada di lembar Induk & "
                             "Varian")
                continue
            if _teks(r[k["Dokumen BMM (usulan)"]]) != f"{x['bmm']} · {x['pemasok']}":
                salah.append(pfx + f"dokumen '{_teks(r[k['Dokumen BMM (usulan)']])}' ≠ '{x['bmm']} · {x['pemasok']}'")
            if _teks(r[k["Grade"]]).upper() != GRADE:
                salah.append(pfx + f"grade '{_teks(r[k['Grade']])}' (harus {GRADE})")
            lot = r[k["LOT"]]
            if not (_teks(lot) == LOT or _angka(lot) == 0.0):
                salah.append(pfx + f"LOT '{_teks(lot)}' (harus {LOT})")
            if _teks(r[k["Satuan"]]).casefold() != SATUAN:
                salah.append(pfx + f"satuan '{_teks(r[k['Satuan']])}' (harus {SATUAN})")
            if _teks(r[k["Gudang (usulan)"]]) != NAMA_GUDANG:
                salah.append(pfx + f"gudang '{_teks(r[k['Gudang (usulan)']])}' (harus {NAMA_GUDANG})")
            if _angka(r[k["Roll ke-"]]) != float(len(w["panjang"]) + 1):
                salah.append(pfx + f"Roll ke- {r[k['Roll ke-']]} (harus {len(w['panjang']) + 1})")
            q = _angka(r[k["Panjang (yard)"]])
            if q is None or not (0 < q <= 1000):
                salah.append(pfx + f"panjang '{_teks(r[k['Panjang (yard)']])}' (harus angka 0 < x ≤ 1.000)")
                continue
            w["panjang"].append(q)
        for x in rencana:
            for w in x["warna"]:
                if len(w["panjang"]) != w["roll"] or abs(sum(w["panjang"]) - w["yard"]) > EPS:
                    salah.append(f"{x['induk']} {w['warna']}: lembar Roll {len(w['panjang'])} roll / "
                                 f"{yd(sum(w['panjang']))} yd ≠ lembar Induk & Varian {w['roll']} roll / {yd(w['yard'])} yd")
        if salah:
            raise Penghalang("Berkas persiapan tidak konsisten:\n    - " + "\n    - ".join(salah))
    finally:
        wb.close()
    total_roll = sum(len(w["panjang"]) for x in rencana for w in x["warna"])
    total_yard = round(sum(sum(w["panjang"]) for x in rencana for w in x["warna"]), 4)
    return {"sha256": sha, "path": str(p), "rencana": rencana, "total_roll": total_roll, "total_yard": total_yard,
            "cat": cat}


def deskripsi_induk(x: Dict[str, Any], a: argparse.Namespace) -> str:
    return (f"Barang baru opname Gudang Woven PT Cipta Sandang batch 2 (berkas {NAMA_BERKAS}), pemasok {x['pemasok']}. "
            f"Didaftarkan skrip atas perintah pemilik 22 Des 2026. Lebar {a.lebar:g} m & gramasi {a.gramasi:g} g/m² "
            f"PERKIRAAN (belum diukur; wajib untuk kain jadi woven) — lengkapi di Master Produk. Harga jual & HPP belum "
            f"diisi. {TANDA}")


def pasang_batch2(data: Dict[str, Any]) -> None:
    """Arahkan fungsi batch 1 ke rencana & penanda batch 2 (nilai modul yang dibaca fungsi itu saat dipanggil)."""
    b1.TANDA = TANDA
    b1.RENCANA = data["rencana"]
    b1.JUMLAH_ROLL = data["total_roll"]
    b1.TOTAL_YARD = data["total_yard"]
    b1.deskripsi_induk = deskripsi_induk


async def periksa_tambahan(data: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """Di luar batch 1: nama pemasok yang MEMUAT nama berkas (mis. 'PT GISTEX TEXTILE') & induk batch 1 tetap utuh."""
    from db import db
    hal, cat = [], []
    rows = [s async for s in db.suppliers.find({}, {"_id": 0, "id": 1, "name": 1, "entity_id": 1, "kode_singkat": 1})]
    for x in data["rencana"]:
        kunci = b1._kunci_nama(x["pemasok"])
        mirip = [s for s in rows if kunci and kunci in b1._kunci_nama(s.get("name"))
                 and b1._kunci_nama(s.get("name")) != kunci]
        sama_pt = [s for s in mirip if s.get("entity_id") == PT]
        if sama_pt:
            hal.append(f"Pemasok bernama mirip '{x['pemasok']}' sudah ada di buku PT CS: "
                       f"{[(s['id'], s.get('name'), s.get('kode_singkat')) for s in sama_pt]} — STOP & tanya pemilik.")
        lain = [s for s in mirip if s.get("entity_id") != PT]
        if lain:
            cat.append(f"Pemasok bernama mirip '{x['pemasok']}' di PT lain (tidak disentuh): "
                       f"{[(s['id'], s.get('name'), s.get('entity_id')) for s in lain]}")
    b1_docs = await db.manual_receipts.count_documents(
        {"entity_id": PT, "note": {"$regex": re.escape("[BARANG-BARU-CST-2026-12-22]")}, "status": "posted"})
    cat.append(f"BMM batch 1 bertanda [BARANG-BARU-CST-2026-12-22] berstatus posted: {b1_docs} (tidak disentuh).")
    return hal, cat


async def utama(a: argparse.Namespace) -> int:
    import os
    import request_context
    log(f"BARANG-BARU-CST BATCH 2 · {'TERAPKAN' if a.terapkan else 'CEK (tanpa menulis)'} · {b1.jam()}")
    log(f"  DB {os.environ.get('DB_NAME')} · berkas {a.berkas}")
    try:
        data = baca_berkas(a.berkas, kode_dari_argumen(a.kode_pemasok))
        salah = []
        if a.sha256 and not data["sha256"].startswith(a.sha256.lower()):
            salah.append(f"sha256 berkas {data['sha256']} ≠ --sha256 {a.sha256}")
        if a.harap_roll is not None and data["total_roll"] != a.harap_roll:
            salah.append(f"total roll berkas {data['total_roll']} ≠ --harap-roll {a.harap_roll}")
        if a.harap_yard is not None and abs(data["total_yard"] - a.harap_yard) > EPS:
            salah.append(f"total yard berkas {yd(data['total_yard'])} ≠ --harap-yard {yd(a.harap_yard)}")
        if salah:
            raise Penghalang("; ".join(salah))
        log(f"  berkas sha256 {data['sha256']} · {len(data['rencana'])} pemasok/induk · "
            f"{sum(len(x['warna']) for x in data['rencana'])} varian · {data['total_roll']} roll · "
            f"{yd(data['total_yard'])} yd · konsisten")
        for x in data["rencana"]:
            log(f"    {x['bmm']} · {x['pemasok']} = {x['kode']} · {x['induk']} · {len(x['warna'])} warna · "
                f"{sum(w['roll'] for w in x['warna'])} roll · {yd(sum(w['yard'] for w in x['warna']))} yd")
        pasang_batch2(data)
        k = await b1.periksa(data, a)
        hal2, cat2 = await periksa_tambahan(data)
        k["hal"].extend(hal2)
        k["cat"].extend(data["cat"] + cat2)
    except Penghalang as exc:
        log(f"PENGHALANG — tidak ada yang ditulis:\n  {exc}")
        return 2
    ent, wh, akun = k["pt"], k["gudang"] or {}, k["akun"]
    log(f"  PT {ent.get('legal_name')} ({ent['id']}, kode {ent.get('kode_produk')}) · gudang {wh.get('code')} "
        f"'{wh.get('name')}' · tanggal dokumen {k['tanggal']} · mode adaptasi aktif")
    log(f"  pelaku: akun {akun.get('email')} ({akun.get('role')}, {akun.get('id')}) dengan nama '{b1.AKTOR}'")
    awalan = f"{KODE_PT}-{b1.KODE_KATEGORI}{k['tanggal'][2:4]}"
    log(f"  nomor artikel {awalan}: terakhir {k['urut_terakhir']} (induk {awalan}… yang ada: {k['induk_cswv']}) · "
        f"lebar {a.lebar:g} m · gramasi {a.gramasi:g} g/m² (PERKIRAAN)")
    log(f"  job cetak sekarang: {k['cetak']['rfid_print_jobs']} · label QR {k['cetak']['roll_label_prints']} "
        "(skrip TIDAK membuat job cetak)")
    log("RENCANA")
    sisa = b1.cetak_rencana(k, data)
    for c in k["cat"]:
        log(f"  catatan: {c}")
    if k["hal"]:
        log("PENGHALANG — tidak ada yang ditulis:")
        for h in k["hal"]:
            log(f"  - {h}")
        return 2
    if not a.terapkan:
        log(f"CEK selesai: {sisa} langkah tulis tersisa{' — semua sudah terdaftar' if not sisa else ''}. "
            "Tidak ada yang ditulis.")
        if not sisa:
            out, salah = await b1.periksa_hasil(k, k["cetak"])
            for s in out:
                log(f"  {s}")
            for s in salah:
                log(f"  SALAH: {s}")
            return 2 if salah else 0
        return 0
    request_context.set_actor(k["aktor"])
    request_context.set_active_entity(PT)
    cetak_awal = k["cetak"]
    log("TERAPKAN")
    try:
        dibuat = await b1.terapkan(k, a)
    except Penghalang as exc:
        log(f"PENGHALANG di tengah — berhenti (yang sudah dibuat tetap; jalankan ulang sesudah diputus): {exc}")
        return 2
    except Exception as exc:  # noqa: BLE001 — galat layanan: laporkan apa adanya, jalankan ulang melanjutkan
        det = getattr(exc, "detail", None)
        log(f"GAGAL di tengah: {type(exc).__name__}: {det if det is not None else exc}")
        log("  Yang sudah dibuat tetap ada; jalankan ulang --terapkan untuk melanjutkan (tidak menggandakan).")
        return 1
    finally:
        from services import doc_posting_claim as dpc
        if dpc.TUGAS_LATAR:   # kompensasi posting terlindung yang masih berjalan — tunggu sampai selesai
            await asyncio.gather(*list(dpc.TUGAS_LATAR), return_exceptions=True)
    if dibuat:
        from dependencies import audit
        await audit(b1.AKTOR, "barang_baru_cst_didaftarkan", "script", NAMA_SKRIP,
                    {"dibuat": dibuat, "berkas_sha256": data["sha256"], "akun": akun.get("email"), "batch": 2},
                    reason="Perintah pemilik 22 Des 2026: daftarkan barang baru CST Woven batch 2, jangan dicetak",
                    scope_entity_id=PT)
    log(f"  {len(dibuat)} langkah tulis dikerjakan" + ("" if dibuat else " — semua sudah terdaftar sebelumnya"))
    out, salah = await b1.periksa_hasil(k, cetak_awal)
    log("RINGKASAN")
    for s in out:
        log(f"  {s}")
    if salah:
        log("PERIKSA HASIL — TIDAK SESUAI:")
        for s in salah:
            log(f"  - {s}")
        return 1
    log(f"SELESAI {b1.jam()} — label TIDAK dicetak (pemilik mencetak dari ERP: Barang Masuk Manual › Cetak label).")
    return 0


def args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Daftarkan barang baru CST Woven batch 2 (pemasok, induk, varian, BMM).")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--cek", action="store_true", help="hanya membaca berkas + database, tampilkan rencana & penghalang")
    mode.add_argument("--terapkan", action="store_true", help="benar-benar membuat (butuh --backup-ok)")
    ap.add_argument("--berkas", default=BERKAS_BAWAAN, help=f"berkas persiapan .xlsx (bawaan {BERKAS_BAWAAN})")
    ap.add_argument("--kode-pemasok", action="append", default=[], metavar="NAMA=KODE",
                    help='kode singkat per pemasok berkas, wajib untuk tiap pemasok, mis. "SURITEX=SRT"')
    ap.add_argument("--harap-roll", type=int, default=None, help="opsional: total roll yang harus ada di berkas")
    ap.add_argument("--harap-yard", type=float, default=None, help="opsional: total yard yang harus ada di berkas")
    ap.add_argument("--sha256", default="", help="opsional: sha256 (atau awalannya) berkas yang disetujui")
    ap.add_argument("--backup-ok", action="store_true", help="menyatakan deploy/backup.sh sudah dijalankan & berhasil")
    ap.add_argument("--akun", default="", help="email akun pelaku (bawaan: admin aktif pertama)")
    ap.add_argument("--lebar", type=float, default=1.48, help="lebar kain (m) PERKIRAAN — bawaan 1,48 (58\")")
    ap.add_argument("--gramasi", type=float, default=160.0, help="gramasi PERKIRAAN g/m² — bawaan 160")
    a = ap.parse_args(argv)
    if a.terapkan and not a.backup_ok:
        ap.error("--terapkan memerlukan --backup-ok (jalankan deploy/backup.sh dulu)")
    if not (0.5 <= a.lebar <= 4 and 30 <= a.gramasi <= 800):
        ap.error("lebar 0,5–4 m dan gramasi 30–800 g/m²")
    return a


if __name__ == "__main__":
    sys.exit(asyncio.run(utama(args())))
