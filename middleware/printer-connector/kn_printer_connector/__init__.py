"""KN Printer Connector — jembatan ERP Kain Nusantara ↔ printer label RFID (Chainway CP30EN, ZPL lewat TCP 9100).

Berjalan di PC gudang (Windows, Python 3.11, hanya pustaka standar). Satu worker terisolasi per printer, ledger
SQLite lokal per printer, offline-first: hasil cetak tersimpan lokal dan dikirim saat ERP terjangkau; tidak ada
cetak ulang otomatis untuk label yang hasilnya tidak pasti.
"""
VERSION = "0.2.1-cepat"   # Paket A (20 Des 2026): job berikutnya diklaim segera sesudah job selesai
CONTRACT = "kn-printer-1"
