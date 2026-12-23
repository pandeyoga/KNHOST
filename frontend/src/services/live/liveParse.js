// DS-T6 — pengurai teks `text/event-stream` (spec §5.1) untuk klien seketika.
// Potongan jaringan boleh terbelah di mana saja (di tengah field, JSON, atau di antara \r dan \n). Aturan SSE:
// akhir baris \n, \r\n, atau \r; baris kosong mengirim event (hanya bila ada baris `data`); baris `data` digabung "\n";
// satu spasi sesudah titik dua dibuang; field lain (`retry`, tak dikenal) diabaikan.
// Kontrak klien: komentar (`: ping`, detak server) → `{event: "ping"}`; `data` di-`JSON.parse`, gagal → `null`.

/**
 * @param {(ev: {event: string, id?: string|null, data?: any}) => void} onEvent
 * @returns {(chunk: string) => void} pengumpan potongan teks
 */
export function createSseParser(onEvent) {
  const akhirBaris = /\r\n|\r|\n/g;
  let sisa = "";
  let awal = true;
  let jenis = "";
  let id = null;
  let data = [];

  const kirim = () => {
    const ada = data.length > 0;
    const ev = { event: jenis || "message", id, data: null };
    if (ada) {
      try {
        ev.data = JSON.parse(data.join("\n"));
      } catch (_) {
        ev.data = null;
      }
    }
    jenis = "";
    id = null;
    data = [];
    if (ada) onEvent(ev);
  };

  const baris = (teks) => {
    if (teks === "") {
      kirim();
      return;
    }
    if (teks[0] === ":") {
      onEvent({ event: "ping" });
      return;
    }
    const i = teks.indexOf(":");
    const field = i < 0 ? teks : teks.slice(0, i);
    let nilai = i < 0 ? "" : teks.slice(i + 1);
    if (nilai[0] === " ") nilai = nilai.slice(1);
    if (field === "event") jenis = nilai;
    else if (field === "data") data.push(nilai);
    else if (field === "id" && !nilai.includes("\0")) id = nilai;
  };

  return (chunk) => {
    if (!chunk) return;
    sisa += chunk;
    if (awal) {
      if (sisa[0] === "\uFEFF") sisa = sisa.slice(1);
      awal = false;
    }
    // Pisahkan dulu baris yang lengkap, simpan sisanya, baru proses: galat di `onEvent` tidak mengulang baris.
    const lengkap = [];
    let mulai = 0;
    akhirBaris.lastIndex = 0;
    let m = akhirBaris.exec(sisa);
    while (m) {
      // "\r" di ujung potongan bisa jadi separuh "\r\n": tunggu potongan berikutnya.
      if (m[0] === "\r" && m.index === sisa.length - 1) break;
      lengkap.push(sisa.slice(mulai, m.index));
      mulai = akhirBaris.lastIndex;
      m = akhirBaris.exec(sisa);
    }
    sisa = sisa.slice(mulai);
    lengkap.forEach(baris);
  };
}
