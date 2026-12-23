"""CLI: `python -B -m kn_printer_connector <perintah> --config config.json`

  run        jalankan connector (layanan) — JANGAN dijalankan bersamaan dengan layanan NSSM
  check      periksa konfigurasi, ERP (GET config + POST telemetri) dan status tiap printer — tanpa mencetak
  ledger     tampilkan ringkasan ledger lokal + 30 kejadian terakhir per printer
  probe      kirim SATU perintah (~HI/~HS/~HQES) atau berkas ZPL ke printer, cetak balasan mentah (repr + heksa)
  version    versi connector
"""
from __future__ import annotations

import argparse
import json
import os
import re
import socket
import sqlite3
import sys
import time
from typing import List, Optional

from . import VERSION
from . import ledger as L
from . import zpl_status as zs
from .config import ConfigError, ConnectorConfig, PrinterConfig, load
from .erp import ErpClient, ErpError, ErpUnavailable
from .printer import classify
from .worker import SingleInstanceLock, lock_path, make_printer

# Perintah yang menulis/mengubah chip atau setelan RFID printer — ditolak tanpa --izinkan-tulis-chip (M12):
#   ^RFW tulis data (prefiks ^ bisa diganti ^CC/~CC → "RFW" dicari di mana pun), ^WT tulis tag (Zebra lama),
#   ^RZ password / ^RL kunci memori chip (bisa PERMANEN), ^RB struktur data EPC, ^RW daya baca/tulis RFID.
_WRITE_CHIP = re.compile(r"RFW|[\^~](?:WT|RZ|RL|RB|RW)", re.I)
_WRITE_NAMES = "^RFW / ^WT / ^RZ / ^RL / ^RB / ^RW"
ADMIN_HINT = ("— jalankan PowerShell sebagai Administrator (ledger layanan milik SYSTEM) atau periksa data_dir")


def _open_ledger(cfg: ConnectorConfig, p: PrinterConfig) -> L.Ledger:
    try:
        return L.Ledger(os.path.join(cfg.data_dir, p.name, "ledger.sqlite3"))
    except (sqlite3.Error, OSError) as e:
        raise RuntimeError(f"ledger tidak terbuka ({e}) {ADMIN_HINT}")


def _try_lock(cfg: ConnectorConfig, p: PrinterConfig) -> Optional[SingleInstanceLock]:
    """Kunci printer — None bila connector (`run`/layanan) sedang memegangnya (K2: jangan buka koneksi kedua)."""
    lk = SingleInstanceLock(lock_path(cfg, p))
    try:
        lk.acquire()
    except RuntimeError:
        return None
    except OSError as e:
        raise RuntimeError(f"kunci printer tidak bisa dibuat ({e}) {ADMIN_HINT}")
    return lk


def _check(cfg: ConnectorConfig) -> int:
    ok = True
    print(f"ERP: {cfg.erp_url} (verifikasi TLS {'ya' if cfg.verify_tls else 'TIDAK'}) · data_dir {cfg.data_dir}")
    for err in cfg.printer_errors:
        ok = False
        print(f"== DILEWATI: {err}")
    for p in cfg.printers:
        print(f"== {p.name} ({p.host}:{p.port}) key {p.masked_key()} · mode status {p.status_mode}")
        try:
            lk = _try_lock(cfg, p)
        except RuntimeError as e:
            ok = False
            print(f"   GAGAL: {e}")
            continue
        running = lk is None
        led = None
        try:
            led = _open_ledger(cfg, p)
            erp = ErpClient(cfg.erp_url, p.device_key, led.instance_id(), verify_tls=cfg.verify_tls,
                            timeout_s=cfg.http_timeout_s, keepalive=cfg.http_keepalive)
            erp_ok, prof = True, {}
            try:
                c = erp.config()
                prof = c.get("printer_profile") or {}
                print(f"   ERP ok — device {c.get('device_code')} gudang {c.get('warehouse_id')} profil "
                      f"{prof.get('dpi')} dpi {prof.get('label_width_mm')}×{prof.get('label_height_mm')} mm "
                      f"laporan encode {prof.get('encode_report')} · kemampuan {c.get('capabilities')}")
            except (ErpUnavailable, ErpError) as e:
                ok = erp_ok = False
                print(f"   ERP GAGAL (GET config): {e}")
            pr = make_printer(p)
            if running:
                st = None
                print("   printer: TIDAK diperiksa — connector sedang berjalan untuk printer ini (satu koneksi saja, "
                      "A6). Lihat status di ERP / `ledger`.")
            else:
                st = pr.status()
                print(f"   printer: {st.state} {st.detail}".rstrip())
                if p.status_mode == "hs":
                    ident = pr.identify() if st.reachable else None
                    print(f"   ~HI: {ident or '(tidak ada jawaban)'}")
                    for w in _profile_warnings(prof, ident, st):
                        print(f"   {w}")
                ok = ok and st.reachable
            if erp_ok and not running:
                # K12: POST juga dicoba — pengalihan http→https / proksi yang menolak POST terlihat di sini
                body = {"connector": {"version": VERSION, "host": socket.gethostname(),
                                      "instance_id": led.instance_id(), "mode": "check",
                                      "status_mode": p.status_mode, "ledger": led.counts()},
                        "printer": {**st.as_telemetry(), "status_mode": p.status_mode}}
                try:
                    erp.telemetry(body)
                    print("   ERP telemetri (POST) ok")
                except (ErpUnavailable, ErpError) as e:
                    ok = False
                    print(f"   ERP GAGAL (POST telemetri): {e}")
        except RuntimeError as e:
            ok = False
            print(f"   GAGAL: {e}")
        finally:
            if led:
                led.close()
            if lk:
                lk.release()
    return 0 if ok else 1


def _ledger(cfg: ConnectorConfig) -> int:
    rc = 0
    for p in cfg.printers:
        path = os.path.join(cfg.data_dir, p.name, "ledger.sqlite3")
        if not os.path.exists(path):
            print(f"== {p.name}: ledger belum ada")
            continue
        try:
            led = _open_ledger(cfg, p)
        except RuntimeError as e:
            rc = 1
            print(f"== {p.name}: {e}")
            continue
        try:
            print(f"== {p.name}: instance {led.instance_id()} — {json.dumps(led.counts())}")
            for e in reversed(led.events_tail(30)):
                print(f"   {e['at']} {e['level']:5} {e['job_id'] or '-':>24} {e['message']}")
        finally:
            led.close()
    return rc


def hi_dpi(ident: Optional[str]) -> Optional[int]:
    """~HI Zebra `model,versi,titik/mm,memori` (CP30EN nyata: "CP30,V20.00.17,12,63552KB") → dpi."""
    parts = [x.strip() for x in (ident or "").split(",")]
    return {"8": 203, "12": 300, "24": 600}.get(parts[2]) if len(parts) > 2 else None


def _profile_warnings(prof: dict, ident: Optional[str], st) -> List[str]:
    """Bandingkan profil ERP dengan printer: dpi (~HI) dan panjang label terukur (~HS kolom ke-4)."""
    out = []
    dpi = hi_dpi(ident)
    if dpi and prof.get("dpi") and int(prof["dpi"]) != dpi:
        out.append(f"PERINGATAN: printer {dpi} dpi (~HI), profil ERP {prof['dpi']} dpi — ubah dpi di "
                   "Profil & kalibrasi")
    hs = getattr(st, "hs", None)
    use_dpi = dpi or prof.get("dpi")
    if hs and hs.label_length and use_dpi and prof.get("label_height_mm"):
        mm = hs.label_length / (float(use_dpi) / 25.4)
        if abs(mm - float(prof["label_height_mm"])) > 1.0:
            out.append(f"PERINGATAN: panjang label terukur printer {hs.label_length} titik ≈ {mm:.1f} mm, profil "
                       f"{prof['label_height_mm']} mm — kalibrasi gap (Label Calibration) atau periksa gulungan")
    return out


def _hexdump(data: bytes) -> List[str]:
    out = []
    for i in range(0, len(data), 16):
        row = data[i:i + 16]
        hx = " ".join(f"{b:02X}" for b in row)
        asc = "".join(chr(b) if 32 <= b < 127 else "." for b in row)
        out.append(f"   {i:04X}  {hx:<47}  |{asc}|")
    return out


def _interpret(text: str) -> List[str]:
    lines = []
    hs = zs.parse_hs(text)
    if hs:
        lines.append(f"~HS: kertas_habis={int(hs.paper_out)} jeda={int(hs.paused)} format_di_buffer="
                     f"{hs.formats_in_buffer} kepala_terbuka={int(hs.head_up)} ribbon_habis={int(hs.ribbon_out)} "
                     f"sisa_label={hs.labels_remaining} → status {classify(hs, zs.parse_hqes(text))}")
    q = zs.parse_hqes(text)
    if q:
        lines.append(f"~HQES: galat={'ya' if q['error'] else 'tidak'} bendera={q['error_flags']:08X} {q['errors']}")
    fr = zs.frames(text)
    if fr and not hs and not q:
        lines.append(f"bingkai STX…ETX: {len(fr)} → {fr[:3]}  (~HI: {zs.parse_hi(text)!r})")
        dpi = hi_dpi(zs.parse_hi(text))
        if dpi:
            lines.append(f"~HI: resolusi {dpi} dpi (kolom ke-3 = titik/mm)")
    if hs and hs.label_length:
        lines.append(f"~HS: panjang label terukur {hs.label_length} titik")
    hv = zs.parse_hv(text)
    if hv:
        lines.append(f"^HV: {['EPC[' + x + ']' for x in hv]}")
    rv = zs.parse_rv(text)
    if rv:
        lines.append(f"^RVE: {rv}")
    return lines


def _probe(a: argparse.Namespace) -> int:
    if bool(a.perintah) == bool(a.berkas):
        print("Pilih tepat satu: --perintah \"~HS\" atau --berkas uji.zpl", file=sys.stderr)
        return 2
    if a.berkas:
        try:
            with open(a.berkas, "rb") as fh:
                data = fh.read()
        except OSError as e:
            print(f"Berkas tidak terbaca: {e}", file=sys.stderr)
            return 2
    else:
        data = a.perintah.encode("utf-8")
    if _WRITE_CHIP.search(data.decode("utf-8", "replace")) and not a.izinkan_tulis_chip:
        print(f"DITOLAK: isi berisi perintah yang menulis/mengubah chip atau setelan RFID ({_WRITE_NAMES}). Kirim "
              "hanya dengan EPC uji UNIK (bukan EPC contoh, bukan EPC job ERP; ^RZ/^RL bisa mengunci chip permanen) "
              "dan tambahkan --izinkan-tulis-chip.", file=sys.stderr)
        return 2
    host, port, lk = a.host, a.port, None
    if host:
        # M12: --host tetap memeriksa kunci connector bila config ada dan memuat printer dengan host itu
        lk, refused = _host_lock(a, host)
        if refused:
            return 2
    if not host:
        try:
            cfg = load(a.config, need_keys=False)
        except ConfigError as e:
            print(f"Konfigurasi salah: {e} (atau pakai --host IP)", file=sys.stderr)
            return 2
        names = [p.name for p in cfg.printers]
        p = next((x for x in cfg.printers if x.name == a.printer), None) if a.printer else \
            (cfg.printers[0] if len(cfg.printers) == 1 else None)
        if not p:
            print(f"Pilih printer dengan --printer (ada: {', '.join(names)})", file=sys.stderr)
            return 2
        try:
            lk = _try_lock(cfg, p)
        except RuntimeError as e:
            print(str(e), file=sys.stderr)
            return 2
        if lk is None:
            print(f"DITOLAK: connector sedang berjalan untuk {p.name} — hentikan dulu (`run`/layanan); probe membuka "
                  "koneksi kedua ke printer (A6).", file=sys.stderr)
            return 2
        host, port = p.host, (a.port or p.port)
    port = port or 9100
    try:
        return _probe_send(host, port, data, a)
    finally:
        if lk:
            lk.release()


def _host_lock(a: argparse.Namespace, host: str):
    """(kunci, ditolak). Config tidak ada / printer tidak ada di config → peringatan jelas, probe tetap jalan."""
    cfg = None
    if os.path.exists(a.config):
        try:
            cfg = load(a.config, need_keys=False)
        except ConfigError as e:
            print(f"PERINGATAN: config {a.config} tidak terbaca ({e})", file=sys.stderr)
    p = next((x for x in cfg.printers if x.host == host and (a.port is None or a.port == x.port)), None) \
        if cfg else None
    if not p:
        print(f"PERINGATAN: --host {host} tanpa printer yang cocok di config ({a.config}) — probe TIDAK bisa "
              "memastikan connector/layanan tidak sedang memakai printer ini. Hentikan connector dulu (Ctrl+C / "
              "Stop-Service).", file=sys.stderr)
        return None, False
    try:
        lk = _try_lock(cfg, p)
    except RuntimeError as e:
        print(str(e), file=sys.stderr)
        return None, True
    if lk is None:
        print(f"DITOLAK: connector sedang berjalan untuk {p.name} ({host}) — hentikan dulu (`run`/layanan); probe "
              "membuka koneksi kedua ke printer (A6).", file=sys.stderr)
        return None, True
    return lk, False


def _probe_send(host: str, port: int, data: bytes, a: argparse.Namespace) -> int:
    shown = data if len(data) <= 120 else data[:117] + b"..."
    print(f"== probe {host}:{port} — kirim {len(data)} bita: {shown!r} · tunggu {a.tunggu:g} dtk")
    t0 = time.monotonic()
    try:
        s = socket.create_connection((host, port), timeout=a.timeout_sambung)
    except OSError as e:
        print(f"   TIDAK tersambung: {e}  → cek kabel/IP statis/`Test-NetConnection {host} -Port {port}`")
        return 1
    print(f"   tersambung dalam {time.monotonic() - t0:.2f} dtk")
    buf, first_at, closed = b"", None, False
    try:
        s.settimeout(0.2)
        s.sendall(data)
        sent_at = time.monotonic()
        end = sent_at + a.tunggu
        while time.monotonic() < end:
            try:
                chunk = s.recv(4096)
            except socket.timeout:
                continue
            except OSError as e:
                print(f"   koneksi terputus saat membaca: {e}")
                closed = True
                break
            if not chunk:
                closed = True
                break
            if first_at is None:
                first_at = time.monotonic() - sent_at
            buf += chunk
    except OSError as e:
        print(f"   gagal mengirim: {e}")
        return 1
    finally:
        s.close()
    if not buf:
        print(f"   balasan: (TIDAK ADA dalam {a.tunggu:g} dtk){' — printer menutup koneksi' if closed else ''}")
        print("   arti: printer tidak menjawab perintah ini lewat TCP (bisa tidak didukung, atau butuh waktu lebih "
              "lama: ulangi dengan --tunggu 10)")
        return 0
    print(f"   balasan: {len(buf)} bita; bita pertama {first_at:.2f} dtk sesudah kirim"
          f"{'; printer menutup koneksi' if closed else ''}")
    print(f"   repr: {buf!r}")
    print("   heksa:")
    for line in _hexdump(buf):
        print(line)
    text = buf.decode("utf-8", "replace")
    tafsir = _interpret(text)
    if tafsir:
        print("   tafsiran (format Zebra — BELUM tentu berlaku untuk CP30EN; yang mengikat adalah repr/heksa):")
        for line in tafsir:
            print(f"     {line}")
    else:
        print("   tafsiran: tidak cocok dengan format Zebra yang dikenal connector (~HS/~HQES/~HI/^HV/^RVE)")
    return 0


def _safe_console() -> None:
    """Keluaran dialihkan ke berkas (NSSM AppStdout, `> out.txt`) memakai code page ANSI: karakter seperti "→" tidak
    boleh membuat CLI/log gagal — diganti "?"."""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass


def main(argv=None) -> int:
    _safe_console()
    ap = argparse.ArgumentParser(prog="kn_printer_connector", description=f"KN Printer Connector {VERSION}")
    ap.add_argument("command", choices=["run", "check", "ledger", "probe", "version"])
    ap.add_argument("--config", default=os.environ.get("KN_CONNECTOR_CONFIG", "config.json"))
    g = ap.add_argument_group("probe")
    g.add_argument("--printer", help="nama printer di config (bila lebih dari satu)")
    g.add_argument("--host", help="IP printer langsung (tanpa config)")
    g.add_argument("--port", type=int, default=None, help="port TCP (bawaan dari config / 9100)")
    g.add_argument("--perintah", help="teks yang dikirim apa adanya, mis. \"~HS\"")
    g.add_argument("--berkas", help="berkas ZPL yang dikirim apa adanya")
    g.add_argument("--tunggu", type=float, default=3.0, help="lama membaca balasan, detik (bawaan 3; RFID: 10)")
    g.add_argument("--timeout-sambung", type=float, default=3.0, dest="timeout_sambung")
    g.add_argument("--izinkan-tulis-chip", action="store_true", dest="izinkan_tulis_chip",
                   help="izinkan berkas/perintah yang berisi ^RFW (tulis chip) — hanya dengan EPC uji unik")
    a = ap.parse_args(argv)
    if a.command == "version":
        print(VERSION)
        return 0
    if a.command == "probe":
        if not 0.2 <= a.tunggu <= 120:
            print("--tunggu 0,2–120 detik", file=sys.stderr)
            return 2
        return _probe(a)
    try:
        cfg = load(a.config, need_keys=a.command != "ledger")
    except ConfigError as e:
        print(f"Konfigurasi salah: {e}", file=sys.stderr)
        return 2
    if a.command == "check":
        return _check(cfg)
    if a.command == "ledger":
        return _ledger(cfg)
    from .service import run
    return run(cfg)


if __name__ == "__main__":
    sys.exit(main())
