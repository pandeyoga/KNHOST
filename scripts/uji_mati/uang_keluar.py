"""Titik mati alur keuangan (G7-T3 butir 10), `kill -9` dan MongoDB asli. Skenarionya di `keuangan.py` dan `pembelian.py`.
    uang_keluar.py <skenario> [k,k,…]          server mati sebelum tiap tulisan
    uang_keluar.py balap <skenario> [putaran] [ms]  dua proses server menerima perintah yang sama bersamaan; `ms` = perintah pertama
                                               ditunda sebanyak itu lebih lama tiap putaran, supaya kedua urutan sama-sama terjadi"""
import sys
import threading
import time

import keuangan
import pembelian
from alur import call
from keuangan import KSC, dunia
from mati import Server, mdb, neraca, pendek, tiap_titik, tok

S = {**keuangan.S, **pembelian.S}


def jalan(g):
    """Jalankan pembangkit penyiapan: tiap `(metode, alamat, isi)` dikirim ke server sehat."""
    try:
        x = next(g)
        while True:
            st, isi = call(*x, ent=KSC)
            if st not in (200, 201):
                raise RuntimeError((x[:2], st, pendek(isi, 500)))
            x = g.send(isi)
    except StopIteration as e:
        return e.value


W = jalan(dunia(mdb))


def balap(nama, n, ms=0):
    siap, aksi, lihat, *lawan = S[nama]   # `lawan` = perintah orang kedua bila berbeda
    dua, buruk, patokan = [Server(), Server()], 0, None
    tok("admin")
    for p in range(n):
        c = jalan(siap(mdb, W))
        perintah = [aksi(c), (lawan[0] if lawan else aksi)(c)]
        jawab = [None, None]

        def kirim(i, perintah=perintah, jawab=jawab, tunda=p * ms / 1000):
            time.sleep(0 if i else tunda)
            jawab[i] = dua[i]("POST", *perintah[i][:2], ent=KSC)
        ts = [threading.Thread(target=kirim, args=(i,)) for i in (0, 1)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        z = lihat(mdb, c)
        patokan = patokan or z
        ok = z == patokan and 200 in [j[0] for j in jawab]
        buruk += not ok
        print(f"{'OK ' if ok else 'BURUK'} {p + 1:2} {[j[0] for j in jawab]} {'' if ok else pendek(z, 500) + ' ' + pendek([j[1] for j in jawab], 300)}", flush=True)
    neraca(KSC)
    [s.tutup() for s in dua]
    print(f"== balap {nama}: {pendek(patokan, 300)} {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk


if sys.argv[1] == "balap":
    sys.exit(bool(balap(sys.argv[2], int(sys.argv[3]) if sys.argv[3:] else 24, int(sys.argv[4]) if sys.argv[4:] else 0)))
buruk = 0
for nama in sys.argv[1].split(","):
    siap, aksi, lihat, *_ = S[nama]

    def kirim(c, aksi=aksi):
        jalur, isi, *kunci = aksi(c)
        return "POST", jalur, isi, {"ent": KSC, **({"key": kunci[0]} if kunci else {})}
    buruk += tiap_titik(nama, lambda siap=siap: jalan(siap(mdb, W)), kirim, lambda c, lihat=lihat: lihat(mdb, c),
                        [int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] else None)
neraca(KSC)
sys.exit(bool(buruk))
