"""OPNAME-LILYSA (18 Des 2026) — langkah produksi SAMPAI gerbang manusia.

Perintah pemilik: "Deploy sekarang lalu daftar 48" · "pakai kode random dulu saja karena kode akan dibuat lagi revisi".
Isi (semua lewat endpoint resmi, sebagai akun yang sudah ada lewat sesi sementara — lihat `lilysa_umum.py`):
  a. Printer `printer` CP30EN-RCM-WOVEN-1 di gudang RCM-WOVEN: jenis label tag RFID 70 × 22 saja, profil 300 dpi
     (~HI "CP30,V20.00.17,12,63552KB" = 12 titik/mm), baca balik ^HV, 1 percobaan encode, mode galat N, tanpa
     "anggap tertulis", orientasi normal. Kunci perangkat diterbitkan SEKALI dan hanya ditulis ke berkas `--kunci-ke`
     (izin 0600) — tidak pernah ke layar; jalan ulang tidak memutar kunci kecuali `--putar-kunci`.
  b. Produk SEMENTARA: induk "LILYSA LOKAL" (woven, jadi, yard) kode acak `TMP-XXXX` + satu varian warna 2/HITAM grade A
     (generator varian induk → template_name/warna/kode warna terisi seperti produk lain). Kode TMP adalah kode artikel
     (awalan SKU): endpoint resmi tidak punya isian `legacy_sku`, dan SKU tidak bisa diganti sesudah dibuat — revisi
     kode nanti = produk berkode benar + "digantikan oleh" (K-OPN-06).
  c. Sesi "Pendaftaran awal gedung (RFID)" PT Kanda di RCM-WOVEN, cakupan HANYA bin A1-01 (beku per zona = bin itu),
     EPC dibuat sistem; mulai; 48 baris (produk, lot, panjang yard, grade A, PT Kanda, bin A1-01, panjang BELUM
     terverifikasi — K-OPN-04, catatan = baris Excel); rekonsiliasi wajib tepat 48 roll baru dalam 1 kelompok dan
     0 hilang; rak A1 ditandai selesai; diajukan; LANGKAH 1 "Setujui hitungan". BERHENTI: langkah 2 (Finance) = orang
     lain.

Bawaan = CEK (rencana + prasyarat; satu-satunya tulisan = sesi sementara untuk memeriksa akses, lalu dihapus).
Aman diulang: printer/produk/sesi/baris dikenali dari penanda dan dilanjutkan dari titik berhenti.

  docker exec -w /app/backend kn-backend python scripts/opname_awal/daftar_lilysa.py
  docker exec -w /app/backend kn-backend python scripts/opname_awal/daftar_lilysa.py --terapkan --kunci-ke /root/x.key
"""
from __future__ import annotations

import argparse
import asyncio
import os
import secrets
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import lilysa_umum as U  # noqa: E402
from lilysa_umum import ApiError, db  # noqa: E402

NAMA_SKRIP = "daftar_lilysa"
PROFIL = {"dpi": 300, "label_width_mm": 70.0, "label_height_mm": 22.0, "encode_report": "hv", "rfid_tries": 1,
          "rfid_error_mode": "N", "confirm_without_readback": False, "orientation": "N"}
HURUF_KODE = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # tanpa 0/O/1/I (tidak tertukar saat dibaca dari label)


def log(msg: str = "") -> None:
    print(msg, flush=True)


def kode_acak() -> str:
    return "TMP-" + "".join(secrets.choice(HURUF_KODE) for _ in range(4))


def deskripsi_induk(kode: str, lebar: float, gramasi: float) -> str:
    return (f"PRODUK SEMENTARA dari opname gudang 18 Des 2026 (berkas pemilik Opname_Gudang_Woven_dan_Woven_Print "
            f"_batch1.xlsx, sheet Woven, PT Kanda). Kode {kode} ACAK atas perintah pemilik ('pakai kode random dulu "
            f"saja karena kode akan dibuat lagi revisi') — akan direvisi. Lebar {lebar:g} m & gramasi {gramasi:g} g/m² "
            f"PERKIRAAN (belum diukur; wajib untuk kain jadi woven) — lengkapi di Master Produk. Harga pokok belum "
            f"diketahui. [{U.TANDA}]")


def nama_sesi() -> str:
    return "Opname LILYSA LOKAL 2/HITAM · PT Kanda · 18 Des 2026"


def catatan_sesi(data: Dict[str, Any], kode: str) -> str:
    rows = data["roll"]
    baris = sorted({r["baris_excel"] for r in rows})
    return (f"Pendaftaran {len(rows)} roll LILYSA LOKAL 2/HITAM ({sum(r['panjang'] for r in rows):g} yard, "
            f"{len({r['lot'] for r in rows})} lot) dari {data.get('sumber')}, baris Excel {baris[0]}–{baris[-1]}. "
            f"Atas perintah pemilik 18 Des 2026 ('deploy sekarang lalu daftar 48'). Produk sementara {kode}. "
            f"Panjang dari berkas opname (belum diverifikasi label, K-OPN-04). [{U.TANDA}]")


def alasan_hitungan(data: Dict[str, Any]) -> str:
    rows = data["roll"]
    baris = sorted({r["baris_excel"] for r in rows})
    return (f"Hitungan {len(rows)} roll LILYSA LOKAL 2/HITAM PT Kanda ({sum(r['panjang'] for r in rows):g} yard, "
            f"{len({r['lot'] for r in rows})} lot) sama dengan berkas opname pemilik "
            f"({data.get('sumber')}, baris {baris[0]}–{baris[-1]}); didaftarkan atas perintah pemilik 18 Des 2026 "
            f"'deploy sekarang lalu daftar 48'. Nilai & jurnal diputus Finance (langkah 2).")


# ─── a. Printer ──────────────────────────────────────────────────────────────────────────────────────────────────────
def profil_target(dev: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Profil yang dikirim: isian lama yang disetel di layar (geser, darkness, posisi inlay) DIPERTAHANKAN."""
    from services import rfid_label_template as tpl
    base = {}
    try:
        base = tpl.normalize_profile((dev or {}).get("printer_profile"))
    except ValueError:
        base = tpl.normalize_profile(None)
    return tpl.normalize_profile({**base, **PROFIL})


def profil_sama(dev: Dict[str, Any], host: str, port: int) -> bool:
    from services import rfid_label_template as tpl
    try:
        cur = tpl.normalize_profile(dev.get("printer_profile"))
    except ValueError:
        return False
    conn = dev.get("printer_connection") or {}
    return (dev.get("printer_profile") is not None and cur == profil_target(dev)
            and list(dev.get("capabilities") or []) == ["rfid"]
            and (conn.get("host") or "") == host and int(conn.get("port") or 9100) == port)


def tulis_kunci(path: str, key: str) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, (key + "\n").encode())
    finally:
        os.close(fd)
    os.chmod(str(p), 0o600)


def kunci_berkas_cocok(path: str, dev: Dict[str, Any]) -> Optional[bool]:
    """None = berkas tidak ada; True/False = 4 huruf akhir kunci berkas sama dengan petunjuk kunci di ERP."""
    p = Path(path)
    if not p.is_file():
        return None
    v = p.read_text(encoding="utf-8").strip()
    return bool(v) and bool(dev.get("api_key_hint")) and v[-4:] == dev.get("api_key_hint")


async def langkah_printer(k: U.Klien, admin: Dict[str, Any], wh: Dict[str, Any],
                          a: argparse.Namespace) -> Dict[str, Any]:
    dev = await U.cari_printer()
    out: Dict[str, Any] = {"kunci": "tidak diubah"}
    if dev and (dev.get("type") != "printer" or dev.get("warehouse_id") != wh["id"]):
        raise SystemExit(f"Kode perangkat {U.PRINTER_KODE} sudah dipakai perangkat lain (tipe {dev.get('type')}, "
                         f"gudang {dev.get('warehouse_id')}) — berhenti.")
    if not dev:
        log(f"  a1. buat printer {U.PRINTER_KODE} ({U.PRINTER_NAMA}) di {wh['code']}")
        if a.terapkan:
            dev = await k.call("POST", "/rfid/devices", user=admin, json={
                "code": U.PRINTER_KODE, "name": U.PRINTER_NAMA, "type": "printer", "warehouse_id": wh["id"],
                "location": f"{wh.get('name')} — PC gudang + CP30EN (opname {U.TANDA})"})
            dev = await U.cari_printer()
    else:
        aktif = "aktif" if dev.get("enabled") is not False else "NONAKTIF"
        log(f"  a1. printer {dev['code']} sudah ada ({dev['id']}, {aktif})")
    if dev and dev.get("enabled") is False:
        raise SystemExit(f"Printer {U.PRINTER_KODE} NONAKTIF — aktifkan di layar Perangkat RFID dulu "
                         "(keputusan admin).")
    if dev and profil_sama(dev, a.printer_host, a.printer_port):
        log("  a2. profil printer sudah sesuai (300 dpi · 70×22 · ^HV · 1× encode · galat N · tanpa anggap tertulis · "
            "orientasi N · hanya tag RFID)")
    else:
        log("  a2. setel profil: 300 dpi (12 titik/mm), 70×22 mm, laporan encode hv, 1 percobaan, mode galat N, "
            "tanpa 'anggap tertulis', orientasi N, jenis label hanya tag RFID 70×22")
        if a.terapkan and dev:
            await k.call("PUT", f"/rfid/printers/{dev['id']}/profile", user=admin, json={
                "profile": profil_target(dev), "capabilities": ["rfid"],
                "connection": {"host": a.printer_host, "port": a.printer_port,
                               "note": "CP30EN gudang woven Rancamalang (connector PC gudang)"}})
            dev = await U.cari_printer()
    has_key = bool(dev and (dev.get("api_key_hash") or dev.get("api_key")))
    cocok = kunci_berkas_cocok(a.kunci_ke, dev) if (a.kunci_ke and dev) else None
    if has_key and not a.putar_kunci:
        if cocok is True:
            log(f"  a3. kunci perangkat sudah terbit; berkas {a.kunci_ke} cocok (tidak diputar)")
        elif cocok is False:
            log(f"  a3. PERINGATAN: berkas {a.kunci_ke} TIDAK cocok dengan kunci di ERP — kunci tidak diputar "
                "(jalankan dengan --putar-kunci bila memang perlu kunci baru; connector lama berhenti diterima)")
        else:
            log("  a3. kunci perangkat sudah terbit (tidak diputar; berkasnya di luar jangkauan skrip ini)")
    elif not a.kunci_ke:
        log("  a3. kunci perangkat BELUM terbit — beri --kunci-ke <berkas> untuk menerbitkannya "
            "(tidak pernah ke layar)")
        if a.terapkan:
            out["kunci"] = "BELUM terbit (tanpa --kunci-ke)"
    else:
        log(f"  a3. {'putar' if has_key else 'terbitkan'} kunci perangkat → berkas {a.kunci_ke} "
            "(izin 0600, tidak dicetak)")
        if a.terapkan and dev:
            res = await k.call("POST", f"/rfid/devices/{dev['id']}/api-key", user=admin,
                               params={"regenerate": "true" if has_key else "false"})
            tulis_kunci(a.kunci_ke, res["api_key"])
            res.pop("api_key", None)
            out["kunci"] = f"{'diputar' if has_key else 'terbit'} → {a.kunci_ke}"
    out["printer"] = dev
    return out


# ─── b. Produk sementara ─────────────────────────────────────────────────────────────────────────────────────────────
def induk_payload(kode: str, a: argparse.Namespace) -> Dict[str, Any]:
    return {"name": U.NAMA_INDUK, "category": "Woven", "fabric_type": "woven", "motif": "Polos", "stage": "finished",
            "description": deskripsi_induk(kode, a.lebar, a.gramasi), "base_unit": U.SATUAN, "base_price": 0,
            "harga_pokok": 0, "gramasi": a.gramasi, "lebar": a.lebar, "supplier": "Internal", "sku_prefix": kode,
            "line_code": "woven", "exclusivity": "umum",
            "axes": [{"key": "color", "label": "Warna",
                      "options": [{"code": U.KODE_OPSI_WARNA, "label": U.WARNA, "value": U.KODE_WARNA}]},
                     {"key": "grade", "label": "Grade",
                      "options": [{"code": U.GRADE, "label": U.GRADE, "value": U.GRADE}]}]}


def periksa_produk(p: Dict[str, Any]) -> List[str]:
    want = {"template_name": U.NAMA_INDUK, "color": U.WARNA, "color_code": U.KODE_WARNA, "grade": U.GRADE,
            "base_unit": U.SATUAN, "line_code": "woven", "stage": "finished", "fabric_type": "woven",
            "status": "active"}
    return [f"{k}={p.get(k)!r} (harus {v!r})" for k, v in want.items() if p.get(k) != v]


async def langkah_produk(k: U.Klien, admin: Dict[str, Any],
                         a: argparse.Namespace) -> Tuple[Optional[Dict[str, Any]], str]:
    tpl = await U.cari_induk()
    lain = await U.lilysa_lain()
    if lain:
        raise SystemExit("Sudah ada induk/produk LILYSA lain yang bukan buatan skrip ini — STOP & tanya pemilik "
                         f"(jangan membuat kembaran): {lain}")
    if tpl:
        kode = tpl.get("sku_prefix") or ""
        log(f"  b1. induk {U.NAMA_INDUK} sudah ada ({tpl['id']}, kode {kode})")
    else:
        kode = a.kode or kode_acak()
        if await db.product_templates.find_one({"sku_prefix": kode}, {"_id": 1}) or \
                await db.products.find_one({"sku": {"$regex": f"^{kode}"}}, {"_id": 1}):
            raise SystemExit(f"Kode {kode} sudah dipakai — jalankan ulang (kode acak baru) atau pilih --kode lain.")
        contoh = "" if a.terapkan else " (contoh; kode acak final dibuat saat --terapkan)"
        log(f"  b1. buat induk {U.NAMA_INDUK} kode {kode}{contoh} "
            f"· woven · jadi · yard · lebar {a.lebar:g} m · gramasi {a.gramasi:g} (perkiraan) · harga 0")
        if a.terapkan:
            tpl = await k.call("POST", "/product-templates", user=admin, json=induk_payload(kode, a))
    prod = await U.cari_produk(tpl)
    if prod:
        log(f"  b2. varian sudah ada: {prod['sku']} — {prod.get('name')}")
    else:
        log(f"  b2. buat varian warna {U.KODE_WARNA}/{U.WARNA} grade {U.GRADE} lewat generator varian induk "
            f"(SKU {kode}-{U.KODE_OPSI_WARNA}-{U.GRADE})")
        if a.terapkan and tpl:
            await k.call("POST", f"/product-templates/{tpl['id']}/generate-variants", user=admin, json={})
            prod = await U.cari_produk(tpl)
            if not prod:
                raise SystemExit("Varian tidak terbentuk sesudah generate — periksa induk di Master Produk.")
    if prod:
        salah = periksa_produk(prod)
        if salah:
            raise SystemExit(f"Produk {prod['sku']} tidak sesuai: " + "; ".join(salah))
    return prod, kode


# ─── c. Sesi pendaftaran ─────────────────────────────────────────────────────────────────────────────────────────────
def payload_baris(r: Dict[str, Any], prod: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    return {"product_id": prod["id"], "qty": float(r["panjang"]), "unit": U.SATUAN, "length_from_label": False,
            "lot": r["lot"], "grade": U.GRADE, "owner_entity_id": U.PT, "bin_id": b["bin_id"], "note": r["catatan"]}


def baris_cocok(ln: Dict[str, Any], r: Dict[str, Any], prod: Dict[str, Any], b: Dict[str, Any]) -> List[str]:
    salah = []
    if ln.get("product_id") != prod["id"]:
        salah.append("produk")
    if abs(float(ln.get("qty_input") or 0) - float(r["panjang"])) > U.EPS or ln.get("unit_input") != U.SATUAN:
        salah.append(f"panjang {ln.get('qty_input')} {ln.get('unit_input')}")
    if ln.get("lot") != r["lot"]:
        salah.append(f"lot {ln.get('lot')}")
    if ln.get("owner_entity_id") != U.PT or ln.get("bin_id") != b["bin_id"] or ln.get("grade") != U.GRADE:
        salah.append("PT/bin/grade")
    if ln.get("length_verified"):
        salah.append("panjang terverifikasi (harus belum)")
    return salah


async def periksa_rekonsiliasi(k: U.Klien, user: Dict[str, Any], sid: str, prod: Dict[str, Any]) -> Dict[str, Any]:
    rec = await k.call("GET", f"/registration/sessions/{sid}/reconcile", user=user)
    g = rec.get("groups") or []
    t = rec.get("totals") or {}
    salah = []
    if len(g) != 1:
        salah.append(f"{len(g)} kelompok (harus 1)")
    else:
        g0 = g[0]
        for f, v in (("product_id", prod["id"]), ("owner_entity_id", U.PT), ("new", U.JUMLAH_ROLL), ("reuse", 0),
                     ("registered_rolls", U.JUMLAH_ROLL), ("old_rolls", 0), ("missing_rolls", 0)):
            if g0.get(f) != v:
                salah.append(f"{f}={g0.get(f)} (harus {v})")
        if abs(float(g0.get("registered_qty") or 0) - U.TOTAL_PANJANG) > U.EPS:
            salah.append(f"registered_qty={g0.get('registered_qty')} (harus {U.TOTAL_PANJANG:g})")
    if rec.get("unmapped"):
        salah.append(f"{len(rec['unmapped'])} baris belum dikenali")
    if t.get("lines") != U.JUMLAH_ROLL or t.get("missing_rolls") or t.get("old_rolls"):
        salah.append(f"total baris {t.get('lines')}, roll lama {t.get('old_rolls')}, hilang {t.get('missing_rolls')}")
    rec["_salah"] = salah
    return rec


def cetak_rekonsiliasi(rec: Dict[str, Any]) -> None:
    for g in rec.get("groups") or []:
        log(f"     rekonsiliasi: {g.get('sku')} · PT {g.get('owner_entity_id')} · baru {g.get('new')} · dipakai ulang "
            f"{g.get('reuse')} · lama {g.get('old_rolls')} · hilang {g.get('missing_rolls')} · "
            f"{g.get('registered_qty'):g} {g.get('unit')} · panjang belum terverifikasi {g.get('unverified_length')} · "
            f"biaya {g.get('unit_cost')} ({g.get('cost_basis')}) · nilai baru Rp {g.get('value_new'):,.0f}")
    log(f"     total: {rec.get('totals')}")


async def langkah_sesi(k: U.Klien, admin: Dict[str, Any], penghitung: Dict[str, Any], wh: Dict[str, Any],
                       b: Dict[str, Any], prod: Optional[Dict[str, Any]], kode: str, data: Dict[str, Any],
                       a: argparse.Namespace) -> Optional[Dict[str, Any]]:
    rows = data["roll"]
    s = await U.cari_sesi()
    if s and s.get("status") == "rejected" and not a.sesi_baru:
        raise SystemExit(f"Sesi bertanda {s.get('number')} DITOLAK ({s.get('rejection_reason')}). Sesi baru "
                         "hanya dengan --sesi-baru (keputusan pemilik).")
    if s and s.get("status") == "rejected":
        s = None
    if not s:
        n = await U.roll_di_bin(wh["id"], b["bin_id"])
        if n:
            raise SystemExit(f"Bin {U.BIN_KODE} kini berisi {n} roll fisik — pendaftaran akan menghapus roll yang tak "
                             "terdaftar. STOP & tanya pemilik (rencana mengandaikan bin kosong).")
        log(f"  c1. buat sesi '{nama_sesi()}' · {wh['code']} · PT Kanda · cakupan bin {U.BIN_KODE} ({b['bin_id']}, "
            f"rak {b.get('rack')}) · beku per zona · EPC dibuat sistem")
        if not a.terapkan:
            log(f"  c2. mulai (bekukan bin {U.BIN_KODE}) · c3. tambah {len(rows)} baris · c4. tandai rak selesai · "
                "c5. rekonsiliasi 48 baru/0 hilang · c6. ajukan · c7. Setujui hitungan (langkah 1)")
            return None
        s = await k.call("POST", "/registration/sessions", user=admin, json={
            "warehouse_id": wh["id"], "name": nama_sesi(), "notes": catatan_sesi(data, kode), "freeze_mode": "zone",
            "epc_mode": "system", "node_ids": [b["bin_id"]]})
        log(f"      → {s.get('number')} ({s['id']})")
    else:
        log(f"  c1. sesi bertanda sudah ada: {s.get('number')} ({s['id']}) — {U.label_status(s)}")
    reg = s.get("registration") or {}
    if reg.get("epc_mode") != "system" or reg.get("freeze_mode") != "zone" or s.get("warehouse_id") != wh["id"] \
            or s.get("entity_id") != U.PT or (reg.get("node_ids") or []) != [b["bin_id"]]:
        raise SystemExit(f"Sesi {s.get('number')} tidak sesuai rencana (gudang/PT/cakupan/mode) — berhenti.")
    sid = s["id"]
    if s["status"] == "draft":
        log(f"  c2. mulai sesi → bin {U.BIN_KODE} dibekukan")
        if a.terapkan:
            s = await k.call("POST", f"/registration/sessions/{sid}/start", user=admin)
    if s["status"] == "running":
        lines = await U.baris_sesi(sid)
        by_note: Dict[str, List[Dict[str, Any]]] = {}
        for ln in lines:
            by_note.setdefault(ln.get("note") or "", []).append(ln)
        notes = {r["catatan"] for r in rows}
        asing = [ln for ln in lines if (ln.get("note") or "") not in notes]
        if asing:
            raise SystemExit(f"Sesi {s.get('number')} memuat {len(asing)} baris yang bukan dari berkas ini — STOP & "
                             "tanya (skrip tidak membatalkan pekerjaan orang lain).")
        kembar = [x for v in by_note.values() for x in v[1:]]
        for ln in kembar:
            log(f"      batalkan baris kembar {ln['id']} ({ln.get('note')})")
            if a.terapkan:
                await k.call("DELETE", f"/registration/sessions/{sid}/lines/{ln['id']}", user=admin)
        if not prod:
            raise SystemExit("Produk belum ada — tidak bisa menambah baris.")
        baru = 0
        for r in rows:
            ada = (by_note.get(r["catatan"]) or [None])[0]
            if ada:
                salah = baris_cocok(ada, r, prod, b)
                if salah:
                    raise SystemExit(f"Baris {r['catatan']} sudah ada tetapi berbeda: {', '.join(salah)} — berhenti.")
                continue
            baru += 1
            if a.terapkan:
                await k.call("POST", f"/registration/sessions/{sid}/lines", user=admin, json=payload_baris(r, prod, b))
        log(f"  c3. baris: {len(rows) - baru} sudah ada, {baru} {'ditambahkan' if a.terapkan else 'akan ditambahkan'}"
            + (f", {len(kembar)} kembar dibatalkan" if kembar else ""))
        if not a.terapkan:
            return s
        s = await U.cari_sesi()
        rack = b.get("rack_id") or "-"
        if not ((s.get("registration") or {}).get("rack_marks") or {}).get(rack):
            await k.call("POST", f"/registration/sessions/{sid}/racks/{rack}", user=admin, json={"done": True})
            log(f"  c4. rak {b.get('rack')} ditandai selesai")
        rec = await periksa_rekonsiliasi(k, admin, sid, prod)
        cetak_rekonsiliasi(rec)
        if rec["_salah"]:
            raise SystemExit("Rekonsiliasi tidak sesuai — TIDAK diajukan: " + "; ".join(rec["_salah"]))
        log("  c5. rekonsiliasi sesuai: 1 kelompok, 48 roll baru, 0 roll lama, 0 hilang, 2.531 yard")
        s = await k.call("POST", f"/registration/sessions/{sid}/submit", user=admin)
        beku = (s.get("registration") or {}).get("costs")
        log(f"  c6. diajukan → {U.label_status(s)} (biaya rata-rata dibekukan: {beku})")
    if s["status"] == "pending_approval" and not (s.get("registration") or {}).get("count_approval"):
        if not prod:
            raise SystemExit("Produk tidak ditemukan untuk memeriksa rekonsiliasi.")
        rec = await periksa_rekonsiliasi(k, penghitung, sid, prod)
        cetak_rekonsiliasi(rec)
        if rec["_salah"]:
            raise SystemExit("Rekonsiliasi tidak sesuai — hitungan TIDAK disetujui: " + "; ".join(rec["_salah"]))
        log(f"  c7. LANGKAH 1 'Setujui hitungan' oleh {penghitung.get('name')} ({penghitung.get('email')})")
        if a.terapkan:
            s = await k.call("POST", f"/registration/sessions/{sid}/approve-count", user=penghitung,
                             json={"reason": alasan_hitungan(data)})
    return await U.cari_sesi() if a.terapkan else s


def petunjuk_langkah2(s: Dict[str, Any], penghitung: Dict[str, Any], rec: Optional[Dict[str, Any]]) -> None:
    ca = (s.get("registration") or {}).get("count_approval") or {}
    g = ((rec or {}).get("groups") or [{}])[0]
    nol = not (float(g.get("unit_cost") or 0) > 0)
    log("")
    log("LANGKAH 2 — PEMILIK (Finance), BUKAN skrip:")
    log(f"  Akun: siapa pun ber-izin 'Stok & Persediaan · setujui nilai' (inventory.approve_value) SELAIN "
        f"{ca.get('by') or penghitung.get('name')} ({penghitung.get('email')}) yang menyetujui hitungan — "
        "kontrol dua orang menolak orang yang sama. Contoh: finance@kainnusantara.id.")
    log("  Layar: pilih PT Kanda Fabric → menu Gudang (WMS) › Stok, Transfer & Opname › tab Stock Opname → metode "
        f"'Pendaftaran awal gedung (RFID)' → sesi {s.get('number')} '{s.get('name')}' → periksa rekonsiliasi "
        "(1 produk, 48 roll baru, 0 hilang, 2.531 yard).")
    log("  Tombol: 'Setujui nilai & jurnal seluruh sesi' → isi alasan (min. 5 huruf).")
    if nol:
        log(f"  Lalu muncul 'Alasan biaya nol' ({g.get('sku')}: tidak ada biaya rata-rata acuan; harga pokok "
            "produk 0) → "
            "isi alasan, mis. 'HPP LILYSA belum diketahui; nilai menyusul saat kode & harga pokok direvisi'. "
            "Roll lahir bernilai 0 → selisih jurnal Rp 0.")
    log("  Sesudah disetujui: 48 roll lahir di RCM-WOVEN bin A1-01 (tag RFID 'menunggu cetak'), bin dilepas dari "
        "pembekuan. Penunggu cetak_sesudah_setuju.py lalu mencetak 1 label dulu; 47 sisanya hanya bila chip label "
        "pertama terkonfirmasi baca balik ^HV.")


async def main(a: argparse.Namespace) -> int:
    data = U.muat_data()
    rows = data["roll"]
    log(f"OPNAME-LILYSA · {'TERAPKAN' if a.terapkan else 'CEK (tanpa menulis — tambah --terapkan)'} · {U.jam()}")
    log(f"  API {a.api} · DB {os.environ.get('DB_NAME')} · data {U.DATA.name}: {len(rows)} roll, "
        f"{sum(r['panjang'] for r in rows):g} yard · {U.ringkas_lot(rows)}")
    wh = await U.gudang()
    b = U.bin_gudang(wh)
    ent = await db.business_entities.find_one({"id": U.PT}, {"_id": 0, "id": 1, "short_name": 1, "legal_name": 1})
    if not ent:
        raise SystemExit(f"PT {U.PT} tidak ditemukan.")
    log(f"  gudang {wh['code']} {wh['id']} '{wh.get('name')}' · bin {b['code']} {b['bin_id']} ({b.get('path')}) · "
        f"PT {ent.get('legal_name') or ent.get('short_name')} · roll fisik di bin sekarang: "
        f"{await U.roll_di_bin(wh['id'], b['bin_id'])}")
    if a.terapkan and not a.kunci_ke:
        dev0 = await U.cari_printer()
        if not (dev0 and (dev0.get("api_key_hash") or dev0.get("api_key"))):
            raise SystemExit("--terapkan perlu --kunci-ke <berkas> untuk kunci printer yang belum terbit.")
    k = U.Klien(a.api, NAMA_SKRIP)
    try:
        basi = await k.bersihkan_basi()
        if basi:
            log(f"  {basi} sesi sementara basi dari jalan sebelumnya dihapus")
        admin = await U.cari_akun(a.akun)
        await k.masuk(admin)
        penghitung = admin if not a.akun_hitung else await U.cari_akun(a.akun_hitung)
        if penghitung["id"] != admin["id"]:
            await k.masuk(penghitung)
        log(f"  akun: {admin.get('name')} ({admin.get('email')}, {admin.get('role')}) · langkah 1 oleh "
            f"{penghitung.get('name')} ({penghitung.get('email')})")
        perlu = (("rfid_device", "configure"), ("product", "create"), ("inventory", "cycle_count"))
        kurang = [f"{m}.{x}" for m, x in perlu if not k.boleh(admin, m, x)]
        if not k.boleh(penghitung, "inventory", "approve_count"):
            kurang.append(f"{penghitung.get('email')}: inventory.approve_count")
        if kurang:
            raise SystemExit("Izin kurang: " + ", ".join(kurang))
        log("a. Printer")
        pr = await langkah_printer(k, admin, wh, a)
        log("b. Produk sementara")
        prod, kode = await langkah_produk(k, admin, a)
        log("c. Sesi pendaftaran awal")
        s = await langkah_sesi(k, admin, penghitung, wh, b, prod, kode, data, a)
        rec = None
        if s and prod and s.get("status") in ("pending_approval", "approved", "approved_with_exceptions"):
            rec = await k.call("GET", f"/registration/sessions/{s['id']}/reconcile", user=admin)
        log("")
        log("RINGKASAN")
        dev = pr.get("printer")
        log(f"  printer : {U.PRINTER_KODE} {(dev or {}).get('id', '(belum)')} · kunci: {pr.get('kunci')}")
        p = prod or {}
        log(f"  produk  : {p.get('sku', '(belum)')} · {p.get('name', '')} · kode sementara {kode} · {p.get('id', '')}")
        log(f"  sesi    : {(s or {}).get('number', '(belum)')} {(s or {}).get('id', '')} · {U.label_status(s)}")
        if s and s.get("status") == "pending_approval" and (s.get("registration") or {}).get("count_approval"):
            petunjuk_langkah2(s, penghitung, rec)
        elif s and s.get("status") in ("approved", "approved_with_exceptions"):
            log("  Sesi sudah DISETUJUI penuh — jalankan/biarkan cetak_sesudah_setuju.py mencetak label.")
        return 0
    finally:
        await k.tutup()


def args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="OPNAME-LILYSA — daftar 48 roll sampai 'Setujui hitungan' (langkah 1).")
    ap.add_argument("--terapkan", action="store_true", help="benar-benar menulis (bawaan: cek saja)")
    ap.add_argument("--api", default=U.API_BAWAAN, help=f"alamat API backend (bawaan {U.API_BAWAAN})")
    ap.add_argument("--akun", default="", help="email akun pelaksana (bawaan: admin aktif pertama)")
    ap.add_argument("--akun-hitung", default="", help="email akun 'Setujui hitungan' (bawaan = --akun)")
    ap.add_argument("--kunci-ke", default="", help="berkas tujuan kunci printer (dibuat izin 0600; tidak dicetak)")
    ap.add_argument("--putar-kunci", action="store_true", help="putar kunci printer walau sudah terbit")
    ap.add_argument("--kode", default="", help="kode sementara induk (bawaan: TMP- + 4 huruf acak)")
    ap.add_argument("--lebar", type=float, default=1.48, help="lebar kain (m) PERKIRAAN — bawaan 1,48 (58\")")
    ap.add_argument("--gramasi", type=float, default=160.0, help="gramasi PERKIRAAN g/m² — bawaan 160")
    ap.add_argument("--printer-host", default="", help="IP printer (catatan di ERP; connector memakai config-nya)")
    ap.add_argument("--printer-port", type=int, default=9100)
    ap.add_argument("--sesi-baru", action="store_true", help="buat sesi baru bila sesi bertanda terakhir DITOLAK")
    a = ap.parse_args()
    if a.kode and not a.kode.upper().startswith("TMP-"):
        ap.error("--kode harus berawalan TMP-")
    a.kode = a.kode.upper()
    if not (0.5 <= a.lebar <= 4 and 30 <= a.gramasi <= 800):
        ap.error("lebar 0,5–4 m dan gramasi 30–800 g/m²")
    return a


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main(args())))
    except ApiError as exc:
        print(f"GAGAL di endpoint resmi: {exc}", flush=True)
        sys.exit(1)
