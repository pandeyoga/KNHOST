"""OPNAME-LILYSA (18 Des 2026) — PENUNGGU di server: sesudah sesi pendaftaran DISETUJUI PENUH (langkah 2 Finance oleh
pemilik), cetak label RFID 48 roll lewat antrean printer resmi — SATU label dulu, sisanya hanya bila chip label pertama
terbukti.

Alur (`--terapkan`):
  1. Tunggu (tiap ≥ 60 dtk, paling lama `--maks-jam`) sampai sesi bertanda berstatus Disetujui. Ditolak → berhenti.
  2. Periksa 48 roll hasil sesi: RCM-WOVEN bin A1-01, PT Kanda, panjang & lot = berkas, tag RFID hidup ber-EPC baris.
     Antrean gudang berisi job cetak RFID lain yang belum selesai → berhenti (printer akan mencetaknya lebih dulu).
  3. Buat job cetak RFID (POST /api/rfid/print-jobs, endpoint layar "Cetak & Verifikasi") untuk roll PERTAMA saja.
  4. Tunggu label itu final. Lanjut HANYA bila `confirmed`: cetak & chip terkonfirmasi, bukti `printer_readback`
     (EPC baca balik ^HV = EPC ERP), tag aktif. Selain itu (gagal / tidak pasti / dibatalkan / diputus manual) →
     BERHENTI, tidak ada label lain. Operator memutus label itu di layar (Tag RFID › Antrean Printer › Perlu tindak
     lanjut); bila memilih "Cetak ulang", jalankan ulang skrip ini — job cetak ulang terbaru yang ditunggu.
  5. Buat 47 job SATU label untuk roll sisanya, berurutan menurut berkas (printer mengklaim job menurut waktu dibuat;
     job berisi banyak roll diurutkan ERP menurut id roll = acak), tunggu semuanya final, catat ringkasan.
Aman diulang: roll yang sudah punya job cetak (tidak dibatalkan) tidak dibuatkan job lagi (+ kunci idempotensi).
Hanya baca DB untuk menunggu; sesi sementara dibuat tepat sebelum memanggil endpoint dan langsung dihapus.

  CEK  : docker exec -w /app/backend kn-backend python scripts/opname_awal/cetak_sesudah_setuju.py
  JALAN: nohup docker exec -w /app/backend kn-backend python scripts/opname_awal/cetak_sesudah_setuju.py --terapkan \
           > /root/kn-cetak-lilysa.log 2>&1 &
  HENTI: docker exec kn-backend touch /tmp/opname_lilysa_cetak.STOP   (berhenti ≤ 1 putaran tunggu)
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import lilysa_umum as U  # noqa: E402
from lilysa_umum import ApiError, db  # noqa: E402

NAMA_SKRIP = "cetak_sesudah_setuju"
FINAL = ("confirmed", "failed", "unknown", "cancelled")
OPEN_JOB = ("queued", "printing")
KELUAR = {"ok": 0, "gagal": 1, "ditolak": 3, "antrean": 4, "label1": 5, "sisa": 6, "waktu": 7, "berhenti": 8}

log = U.Pencatat()


class Berhenti(Exception):
    def __init__(self, kode: str, pesan: str):
        super().__init__(pesan)
        self.kode = kode


# ─── Bacaan (hanya baca) ─────────────────────────────────────────────────────────────────────────────────────────────
async def roll_sesi(s: Dict[str, Any], data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """48 roll hasil sesi dalam urutan berkas, diperiksa terhadap berkas & tag hidup. Tidak cocok → Berhenti."""
    lines = await U.baris_sesi(s["id"])
    by_note = {ln.get("note"): ln for ln in lines if ln.get("status") == "applied"}
    out, salah = [], []
    wh = await U.gudang()
    b = U.bin_gudang(wh)
    for r in data["roll"]:
        ln = by_note.get(r["catatan"])
        rid = ((ln or {}).get("result") or {}).get("roll_id")
        if not rid:
            salah.append(f"{r['catatan']}: baris belum diterapkan")
            continue
        roll = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})
        if not roll:
            salah.append(f"{r['catatan']}: roll {rid} tidak ada")
            continue
        tid = roll.get("rfid_tag_id")
        tag = await db.rfid_tags.find_one({"id": tid}, {"_id": 0}) if tid else None
        why = []
        if roll.get("warehouse_id") != wh["id"] or roll.get("bin_id") != b["bin_id"]:
            why.append(f"lokasi {roll.get('warehouse_id')}/{roll.get('bin_code')}")
        if roll.get("owner_entity_id") != U.PT:
            why.append(f"PT {roll.get('owner_entity_id')}")
        if abs(float(roll.get("length_remaining") or 0) - float(r["panjang"])) > U.EPS or roll.get("unit") != U.SATUAN:
            why.append(f"panjang {roll.get('length_remaining')} {roll.get('unit')}")
        # FASE C — setiap roll lahir dengan LOT ERP sendiri (`lot` = KANDA/LOT-…); lot berkas ("LOT 1") tersimpan
        # sebagai `dye_lot` + `registration.lot` (dan kode lama lot ERP itu).
        if roll.get("dye_lot") != r["lot"] or (roll.get("registration") or {}).get("lot") != r["lot"]:
            why.append(f"lot berkas {roll.get('dye_lot')}/{(roll.get('registration') or {}).get('lot')}")
        if roll.get("status") != "available":
            why.append(f"status {roll.get('status')}")
        if not tag or tag.get("status") not in ("pending_print", "active"):
            why.append(f"tag {(tag or {}).get('status') or 'tidak ada'}")
        if why:
            salah.append(f"{r['catatan']}: roll {roll.get('roll_no')} " + ", ".join(why))
        out.append({"row": r, "line": ln, "roll": roll, "tag": tag})
    if salah:
        raise Berhenti("gagal", f"{len(salah)} roll tidak sesuai berkas/rencana — tidak mencetak: "
                       + " | ".join(salah[:8]))
    if len({x["roll"]["id"] for x in out}) != U.JUMLAH_ROLL:
        raise Berhenti("gagal", "jumlah roll unik hasil sesi bukan 48 — tidak mencetak")
    peta: Dict[str, set] = {}
    for x in out:
        peta.setdefault(x["row"]["lot"], set()).add(x["roll"].get("lot"))
    if any(len(v) != 1 for v in peta.values()) or len({next(iter(v)) for v in peta.values()}) != len(peta):
        raise Berhenti("gagal", f"lot berkas ↔ LOT ERP tidak satu-satu: {peta} — tidak mencetak")
    return out


def peta_lot(rolls: List[Dict[str, Any]]) -> str:
    per: Dict[str, List[Any]] = {}
    for x in rolls:
        p = per.setdefault(x["row"]["lot"], [x["roll"].get("lot"), 0, 0.0])
        p[1] += 1
        p[2] += float(x["row"]["panjang"])
    return " · ".join(f"{k} = {v[0]} ({v[1]} roll, {v[2]:g} yd)" for k, v in per.items())


def daftar_cetak(rolls: List[Dict[str, Any]]) -> None:
    """Urutan cetak = urutan berkas; label mencetak LOT ERP, jadi tabel ini membantu mencocokkan label ↔ roll fisik."""
    for n, x in enumerate(rolls, 1):
        r, roll = x["row"], x["roll"]
        epc = ((x["tag"] or {}).get("epc") or "")[-8:]
        log(f"  #{n:02d} roll {roll.get('roll_no')} · {roll.get('lot')} (berkas {r['lot']} ke-{r['urut_di_lot']}, "
            f"Excel {r['baris_excel']}) · {r['panjang']:g} yd · EPC ..{epc}")


async def job_berisi(roll_ids: List[str]) -> List[Dict[str, Any]]:
    return await db.rfid_print_jobs.find({"items.roll_id": {"$in": roll_ids}},
                                         {"_id": 0, "items.zpl": 0}).sort("created_at", 1).to_list(500)


def item_roll(job: Dict[str, Any], roll_id: str) -> Optional[Dict[str, Any]]:
    return next((i for i in job.get("items") or [] if i.get("roll_id") == roll_id), None)


async def antrean_asing(wh_id: str, ours: List[str]) -> List[Dict[str, Any]]:
    """Job RFID gudang ini yang masih terbuka dan BUKAN milik roll kita — printer kita akan mengklaimnya lebih dulu."""
    rows = await db.rfid_print_jobs.find({"warehouse_id": wh_id, "status": {"$in": list(OPEN_JOB)},
                                          "kind": {"$in": ["rfid_tag", "text_reprint"]}},
                                         {"_id": 0, "id": 1, "job_number": 1, "kind": 1, "items.roll_id": 1}
                                         ).to_list(200)
    mine = set(ours)
    return [j for j in rows if not ({i.get("roll_id") for i in j.get("items") or []} & mine)]


def chip_terbukti(it: Dict[str, Any], tag: Optional[Dict[str, Any]]) -> Tuple[bool, str]:
    ev = it.get("evidence") or {}
    cek = [(it.get("status") == "confirmed", f"status item {it.get('status')}"),
           (it.get("print_status") == "confirmed", f"cetak {it.get('print_status')}"),
           (it.get("encode_status") == "confirmed", f"chip {it.get('encode_status')}"),
           (not it.get("resolution"), f"diputus manual ({(it.get('resolution') or {}).get('action')})"),
           (ev.get("source") == "printer_readback", f"bukti {ev.get('source')}"),
           (str(ev.get("readback_epc") or "").upper() == str(it.get("epc") or "").upper() != "",
            f"EPC baca balik {ev.get('readback_epc')} ≠ {it.get('epc')}"),
           (bool(tag) and tag.get("status") == "active" and tag.get("epc") == it.get("epc"),
            f"tag {(tag or {}).get('status')}")]
    gagal = [m for ok, m in cek if not ok]
    bukti = f"baca balik ^HV {ev.get('readback_epc')}" + (f" ({ev['detail']})" if ev.get("detail") else "")
    return (not gagal, "; ".join(gagal) or bukti)


# ─── Aksi (endpoint resmi) ───────────────────────────────────────────────────────────────────────────────────────────
async def buat_job(a: argparse.Namespace, rolls: List[Dict[str, Any]], label: str, sid: str) -> List[Dict[str, Any]]:
    """SATU job SATU label per roll, dibuat berurutan menurut berkas. Printer mengklaim job menurut waktu dibuat, jadi
    urutan cetak = urutan berkas (job berisi banyak roll diurutkan ERP menurut id roll — acak terhadap berkas)."""
    k = U.Klien(a.api, NAMA_SKRIP, menit=15)
    out = []
    try:
        await k.bersihkan_basi()
        user = await U.cari_akun(a.akun)
        await k.masuk(user)
        if not k.boleh(user, "wms", "scan"):
            raise Berhenti("gagal", f"{user.get('email')} tidak punya izin wms.scan (membuat job cetak)")
        for x in rolls:
            rid = x["roll"]["id"]
            idem = f"{U.TANDA}-{label}-{sid}-" + hashlib.sha1(rid.encode()).hexdigest()[:12]
            job = await k.call("POST", "/rfid/print-jobs", user=user, json={"roll_ids": [rid], "kind": "rfid_tag"},
                               idem=idem)
            log(f"  job {job.get('job_number')} ({job['id']}) oleh {user.get('name')}: roll "
                f"{x['roll'].get('roll_no')} · {x['roll'].get('lot')} · {x['row']['panjang']:g} yd [{label}]")
            out.append(job)
        return out
    finally:
        await k.tutup()


# ─── Tunggu ──────────────────────────────────────────────────────────────────────────────────────────────────────────
class Jam:
    def __init__(self, a: argparse.Namespace):
        self.a = a
        self.mulai = time.monotonic()

    def periksa(self) -> None:
        if Path(self.a.berhenti_bila).exists():
            raise Berhenti("berhenti", f"berkas berhenti {self.a.berhenti_bila} ada — berhenti atas permintaan")
        if time.monotonic() - self.mulai > self.a.maks_jam * 3600:
            raise Berhenti("waktu", f"batas waktu {self.a.maks_jam:g} jam tercapai")

    async def tidur(self, detik: float) -> None:
        akhir = time.monotonic() + detik
        while time.monotonic() < akhir:
            self.periksa()
            await asyncio.sleep(min(5.0, max(0.1, akhir - time.monotonic())))
        self.periksa()


async def tunggu_disetujui(jam: Jam, a: argparse.Namespace) -> Dict[str, Any]:
    terakhir = ""
    while True:
        jam.periksa()
        s = await U.cari_sesi()
        st = U.label_status(s)
        if st != terakhir:
            log(f"sesi {(s or {}).get('number', '-')}: {st}")
            terakhir = st
        if s and s.get("status") == "rejected":
            raise Berhenti("ditolak", f"sesi {s.get('number')} DITOLAK ({s.get('rejection_reason')}) — tidak mencetak")
        if s and s.get("status") in ("approved", "approved_with_exceptions"):
            if s.get("status") == "approved_with_exceptions":
                log("  PERINGATAN: sesi disetujui dengan pengecualian — roll yang tidak lahir akan terdeteksi di "
                    "pemeriksaan")
            return s
        await jam.tidur(a.interval)


async def tunggu_final(jam: Jam, a: argparse.Namespace, job_id: str, roll_ids: List[str]) -> Dict[str, Any]:
    terakhir: Dict[str, Any] = {}
    while True:
        jam.periksa()
        job = await db.rfid_print_jobs.find_one({"id": job_id}, {"_id": 0, "items.zpl": 0})
        items = [item_roll(job, r) for r in roll_ids]
        hitung: Dict[str, int] = {}
        for it in items:
            hitung[(it or {}).get("status") or "?"] = hitung.get((it or {}).get("status") or "?", 0) + 1
        keadaan = {"job": job.get("status"), **hitung}
        if keadaan != terakhir:
            log(f"  {job.get('job_number')}: status job {job.get('status')} · label {hitung}")
            terakhir = keadaan
        if all(it and it.get("status") in FINAL for it in items):
            return job
        await jam.tidur(a.interval_cetak)


async def item_terbaru(roll_ids: List[str]) -> Dict[str, Tuple[Dict[str, Any], Dict[str, Any]]]:
    """roll → (job, item) dari job TERBARU berisi roll itu yang itemnya tidak dibatalkan (cetak ulang = job baru)."""
    out: Dict[str, Tuple[Dict[str, Any], Dict[str, Any]]] = {}
    for j in await job_berisi(roll_ids):
        for i in j.get("items") or []:
            if i.get("roll_id") in roll_ids and i.get("status") != "cancelled":
                out[i["roll_id"]] = (j, i)
    return out


async def tunggu_semua(jam: Jam, a: argparse.Namespace, roll_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    terakhir: Dict[str, int] = {}
    while True:
        jam.periksa()
        cur = await item_terbaru(roll_ids)
        hitung: Dict[str, int] = {}
        for r in roll_ids:
            st = cur[r][1].get("status") if r in cur else "tanpa job"
            hitung[st] = hitung.get(st, 0) + 1
        if hitung != terakhir:
            log(f"  {len(roll_ids)} label sisa: {hitung}")
            terakhir = hitung
        if all(r in cur and cur[r][1].get("status") in FINAL for r in roll_ids):
            return {r: cur[r][1] for r in roll_ids}
        await jam.tidur(a.interval_cetak)


# ─── Utama ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def jalan(a: argparse.Namespace) -> int:
    data = U.muat_data()
    log(f"OPNAME-LILYSA cetak · {'TERAPKAN' if a.terapkan else 'CEK (tanpa menulis — tambah --terapkan)'} · "
        f"API {a.api} · DB {os.environ.get('DB_NAME')} · tunggu tiap {a.interval:g} dtk, maks {a.maks_jam:g} jam")
    jam = Jam(a)
    dev = await U.cari_printer()
    if not dev:
        raise Berhenti("gagal", f"printer {U.PRINTER_KODE} belum ada — jalankan daftar_lilysa.py --terapkan dulu")
    log(f"printer {dev['code']}: {'aktif' if dev.get('enabled') is not False else 'NONAKTIF'} · kunci "
        f"{'terbit' if dev.get('api_key_hash') else 'BELUM'} · detak terakhir {dev.get('last_heartbeat') or '-'} · "
        f"kemampuan {dev.get('capabilities')}")
    if not a.terapkan:
        s = await U.cari_sesi()
        log(f"sesi {(s or {}).get('number', '-')}: {U.label_status(s)}")
        if s and s.get("status") in ("approved", "approved_with_exceptions"):
            rolls = await roll_sesi(s, data)
            ids = [x["roll"]["id"] for x in rolls]
            jobs = await job_berisi(ids)
            log(f"lot berkas → LOT ERP (tercetak di label): {peta_lot(rolls)}")
            log(f"48 roll sesuai berkas · job cetak yang sudah ada untuk roll ini: "
                f"{[(j.get('job_number'), j.get('status'), j.get('item_count')) for j in jobs]}")
            asing = await antrean_asing(dev["warehouse_id"], ids)
            log(f"antrean RFID lain yang terbuka di gudang ini: {[j.get('job_number') for j in asing] or 'tidak ada'}")
        log("Rencana: tunggu disetujui → job label 1 → tunggu chip terbukti ^HV → job 47 sisanya → tunggu final.")
        return KELUAR["ok"]
    if dev.get("enabled") is False or not dev.get("api_key_hash"):
        raise Berhenti("gagal", f"printer {U.PRINTER_KODE} nonaktif / belum berkunci — connector tidak bisa mengklaim")
    s = await tunggu_disetujui(jam, a)
    rolls = await roll_sesi(s, data)
    ids = [x["roll"]["id"] for x in rolls]
    epcs = [((x["tag"] or {}).get("epc")) for x in rolls]
    log(f"48 roll sesuai berkas (RCM-WOVEN {U.BIN_KODE}, PT Kanda, {sum(x['row']['panjang'] for x in rolls):g} yard), "
        f"{len(set(epcs))} EPC unik")
    log(f"lot berkas → LOT ERP (yang tercetak di label): {peta_lot(rolls)}")
    log("urutan cetak (cocokkan label ↔ roll fisik lewat LOT ERP + panjang):")
    daftar_cetak(rolls)
    first = rolls[0]
    jobs1 = await job_berisi([first["roll"]["id"]])
    jobs1 = [j for j in jobs1 if item_roll(j, first["roll"]["id"])]
    if not jobs1:
        asing = await antrean_asing(dev["warehouse_id"], ids)
        if asing:
            raise Berhenti("antrean", "antrean printer gudang ini berisi job RFID lain yang belum selesai "
                           f"{[j.get('job_number') for j in asing]} — selesaikan/batalkan dulu, lalu jalankan ulang")
        r0 = first["row"]
        log(f"label PERTAMA: roll {first['roll'].get('roll_no')} · {r0['lot']} · {r0['panjang']:g} yd")
        job1 = (await buat_job(a, [first], "label1", s["id"]))[0]
    else:
        job1 = jobs1[-1]
        log(f"label PERTAMA sudah punya job {job1.get('job_number')} (terbaru dari {len(jobs1)}) — dilanjutkan")
    job1 = await tunggu_final(jam, a, job1["id"], [first["roll"]["id"]])
    it = item_roll(job1, first["roll"]["id"])
    roll1 = await db.inventory_rolls.find_one({"id": first["roll"]["id"]}, {"_id": 0, "rfid_tag_id": 1})
    tid1 = (it or {}).get("tag_id")
    tag1 = await db.rfid_tags.find_one({"id": tid1}, {"_id": 0}) if tid1 else None
    ok, why = chip_terbukti(it or {}, tag1)
    if ok and (roll1 or {}).get("rfid_tag_id") != (it or {}).get("tag_id"):
        ok, why = False, "tag item bukan tag roll saat ini"
    if not ok:
        raise Berhenti("label1", f"label pertama {job1.get('job_number')} roll {first['roll'].get('roll_no')} TIDAK "
                       f"terbukti ({why}). Tidak ada label lain dicetak. Putuskan di Tag RFID › Antrean Printer › "
                       "Perlu tindak lanjut; bila 'Cetak ulang', jalankan ulang skrip ini.")
    log(f"label PERTAMA terbukti: {why} · tag {tag1.get('epc')} aktif")
    sisa = [x["roll"]["id"] for x in rolls[1:]]
    sudah = set(await item_terbaru(sisa))
    belum = [x for x in rolls[1:] if x["roll"]["id"] not in sudah]
    if belum:
        asing = await antrean_asing(dev["warehouse_id"], ids)
        if asing:
            raise Berhenti("antrean", "antrean printer gudang ini berisi job RFID lain yang belum selesai "
                           f"{[j.get('job_number') for j in asing]} — selesaikan/batalkan dulu, lalu jalankan ulang")
        log(f"buat {len(belum)} job satu-label untuk roll sisa, urut berkas (sudah ber-job: {len(sudah)})")
        await buat_job(a, belum, "sisa", s["id"])
    else:
        log("47 roll sisa sudah ber-job — tidak membuat job baru")
    akhir = await tunggu_semua(jam, a, sisa)
    nilai: Dict[str, int] = {}
    tidak = []
    for x in rolls[1:]:
        it = akhir.get(x["roll"]["id"]) or {}
        tag = await db.rfid_tags.find_one({"id": it.get("tag_id")}, {"_id": 0}) if it.get("tag_id") else None
        ok, why = chip_terbukti(it, tag)
        kunci = "terbukti" if ok else (it.get("status") or "?")
        nilai[kunci] = nilai.get(kunci, 0) + 1
        if not ok:
            tidak.append(f"{x['roll'].get('roll_no')} ({x['row']['lot']}, {x['row']['panjang']:g} yd): {why}")
    log(f"RINGKASAN 47 sisa: {nilai} (+ label pertama terbukti)")
    if tidak:
        for t in tidak:
            log(f"  perlu tindak lanjut: {t}")
        raise Berhenti("sisa", f"{len(tidak)} label sisa belum terbukti — putuskan di Antrean Printer › Perlu "
                       "tindak lanjut")
    log("SELESAI: 48 label tercetak, chip terbukti baca balik ^HV, 48 tag aktif.")
    return KELUAR["ok"]


def kunci_jalan(path: str) -> bool:
    p = Path(path)
    if p.exists():
        try:
            pid = int(p.read_text().strip() or 0)
        except ValueError:
            pid = 0
        if pid and Path(f"/proc/{pid}").exists() and NAMA_SKRIP in Path(f"/proc/{pid}/cmdline").read_bytes().decode(
                errors="ignore"):
            return False
    p.write_text(str(os.getpid()))
    return True


async def main(a: argparse.Namespace) -> int:
    global log
    log = U.Pencatat(a.log)
    if a.terapkan:
        if Path(a.berhenti_bila).exists():
            log(f"berkas berhenti {a.berhenti_bila} masih ada — hapus dulu bila memang ingin menjalankan penunggu")
            return KELUAR["berhenti"]
        if not kunci_jalan(a.kunci_jalan):
            log(f"penunggu lain masih berjalan (kunci {a.kunci_jalan}) — tidak menjalankan dua penunggu")
            return KELUAR["gagal"]
    try:
        return await jalan(a)
    except Berhenti as exc:
        log(f"BERHENTI [{exc.kode}]: {exc}")
        return KELUAR.get(exc.kode, 1)
    except ApiError as exc:
        log(f"BERHENTI [gagal]: endpoint resmi menolak — {exc}")
        return KELUAR["gagal"]
    finally:
        if a.terapkan:
            try:
                if Path(a.kunci_jalan).read_text().strip() == str(os.getpid()):
                    Path(a.kunci_jalan).unlink()
            except OSError:
                pass


def args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="OPNAME-LILYSA — penunggu cetak label sesudah sesi disetujui penuh.")
    ap.add_argument("--terapkan", action="store_true", help="benar-benar menunggu & membuat job cetak (bawaan: cek)")
    ap.add_argument("--api", default=U.API_BAWAAN)
    ap.add_argument("--akun", default="", help="email akun pembuat job cetak (bawaan: admin aktif pertama)")
    ap.add_argument("--interval", type=float, default=60.0, help="jeda periksa persetujuan, detik (min. 60)")
    ap.add_argument("--interval-cetak", type=float, default=15.0, help="jeda periksa hasil label, detik (min. 5)")
    ap.add_argument("--maks-jam", type=float, default=72.0, help="batas waktu seluruh penantian (jam)")
    ap.add_argument("--log", default="/tmp/opname_lilysa_cetak.log", help="berkas log (ditambah, bukan ditimpa)")
    ap.add_argument("--berhenti-bila", default="/tmp/opname_lilysa_cetak.STOP", help="berkas tanda berhenti")
    ap.add_argument("--kunci-jalan", default="/tmp/opname_lilysa_cetak.lock", help="berkas kunci satu penunggu")
    a = ap.parse_args()
    if a.interval < 60:
        ap.error("--interval minimal 60 detik")
    if a.interval_cetak < 5:
        ap.error("--interval-cetak minimal 5 detik")
    if not 0 < a.maks_jam <= 24 * 14:
        ap.error("--maks-jam 0–336")
    return a


if __name__ == "__main__":
    sys.exit(asyncio.run(main(args())))
