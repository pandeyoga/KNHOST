/**
 * Denah gudang (pemilik, 28 Des 2026: "mapping dari gudang visualnya dengan rak raknya"). Fungsi murni: letak tiap rak di petak denah.
 *
 * Alamat hanya dua tingkat: BARIS dan NOMOR RAK (A-01). Di data: `zones` = baris, `racks` = rak; `levels`/`bins` hanya tampil di rak yang memang bertingkat.
 * Petaknya: satu rak selebar 1 kolom dan setinggi 2 baris petak; `y` 0 dipakai nama baris paling atas. Rak yang sudah digeser punya `pos` { x, y }; yang belum
 * diatur otomatis menurut nomornya, jadi tidak ada denah kosong.
 */
export const KOLOM_DENAH = 12;        // lebar denah yang sudah diatur; yang masih otomatis mengikuti lebar layar
export const KOLOM_MAKS = 40, PETAK_MAKS = 400;
const TINGGI = 2;                     // tinggi satu rak dalam petak
const JARAK = 1;                      // lorong antar baris, tempat nama barisnya

const urutNomor = (a, b) => String(a.nama || "").localeCompare(String(b.nama || ""), "id", { numeric: true });
const posSah = (p) => Boolean(p) && Number.isInteger(p.x) && Number.isInteger(p.y) && p.x >= 0 && p.y >= 1;
/** Nama pendek di kotak rak: kata terakhirnya ("Rak W01" → "W01"). */
export const namaPendek = (nama) => String(nama || "").trim().split(/\s+/).pop() || "?";
export const adaPos = (pohon) => pohon.some((z) => z.lemari.some((r) => posSah(r.node.pos)));

const bertumpuk = (a, b) => a.x < b.x + (b.w || 1) && b.x < a.x + (a.w || 1) && a.y < b.y + TINGGI && b.y < a.y + TINGGI;
export const terisi = (isi, p, kecuali = []) => isi.find((o) => !kecuali.includes(o.id) && bertumpuk(o, p)) || null;

/**
 * pohon (`susunan.susun`) → { kolom, tinggi, rak: [{ id, x, y, baris, otomatis }], baris: [{ id, nama, x, y, x2, y2 }] }.
 * `kolom` = banyak kolom selama belum ada rak yang digeser; sesudahnya selalu `KOLOM_DENAH`, supaya letaknya sama di semua layar.
 */
export function susunDenah(pohon, { kolom = KOLOM_DENAH, pos = null, tanda = [] } = {}) {
  const letak = (r) => { const p = pos ? pos[r.id] : r.node.pos; return posSah(p) ? p : null; };
  const diatur = pohon.some((z) => z.lemari.some(letak)) || tanda.some(posSah);
  const K = diatur ? KOLOM_DENAH : Math.max(3, kolom);
  const rak = [], isi = tanda.filter(posSah).map((t) => ({ id: t.id, x: t.x, y: t.y, w: lebarTanda(t) }));
  pohon.forEach((z) => z.lemari.forEach((r) => { const p = letak(r); if (p && !terisi(isi, { id: r.id, ...p })) { const o = { id: r.id, x: p.x, y: p.y, baris: z.id, otomatis: false }; rak.push(o); isi.push(o); } }));
  let dasar = 0;                                     // petak kosong pertama di bawah yang sudah ditaruh otomatis
  const kosongMulai = (y, lebar) => { let t = y; while (terisi(isi, { id: "", x: 0, y: t, w: lebar }) || terisi(isi, { id: "", x: 0, y: t - JARAK, w: lebar })) t += 1; return t; };   // beserta petak namanya
  pohon.forEach((z) => {
    const sudah = new Set(rak.map((o) => o.id));   // dua orang menggeser ke tempat yang sama: yang kedua kembali otomatis
    const sisa = z.lemari.filter((r) => !sudah.has(r.id)).sort(urutNomor);
    const punya = rak.filter((o) => o.baris === z.id);
    let x, y;
    if (punya.length && sisa.length) {               // rak baru di baris yang sudah diatur: tepat sesudah rak terakhirnya
      const ujung = punya.reduce((a, b) => (b.y > a.y || (b.y === a.y && b.x > a.x) ? b : a));
      x = ujung.x + 1; y = ujung.y;
    } else { x = 0; y = kosongMulai(dasar + JARAK, sisa.length ? Math.min(K, sisa.length) : 1); }
    sisa.forEach((r) => {
      for (;;) {
        if (x >= Math.max(K, 1)) { x = 0; y += TINGGI; }
        if (!terisi(isi, { id: r.id, x, y })) break;
        x += 1;
      }
      const o = { id: r.id, x, y, baris: z.id, otomatis: true };
      rak.push(o); isi.push(o); x += 1;
    });
    if (!z.lemari.length) { z._y = y; dasar = Math.max(dasar, y + JARAK); return; }
    if (!punya.length) dasar = Math.max(dasar, ...rak.filter((o) => o.baris === z.id).map((o) => o.y + TINGGI));
  });
  const baris = pohon.map((z) => {
    const p = rak.filter((o) => o.baris === z.id);
    if (!p.length) return { id: z.id, nama: z.nama, x: 0, y: z._y ?? 1, x2: 3, y2: (z._y ?? 1) + 1, kosong: true };
    return { id: z.id, nama: z.nama, x: Math.min(...p.map((o) => o.x)), y: Math.min(...p.map((o) => o.y)), x2: Math.max(...p.map((o) => o.x)) + 1, y2: Math.max(...p.map((o) => o.y)) + TINGGI };
  });
  pohon.forEach((z) => { delete z._y; });
  const lebar = Math.max(K, ...isi.map((o) => o.x + (o.w || 1))), tinggi = Math.max(3, ...isi.map((o) => o.y + TINGGI), ...baris.map((b) => b.y2));
  return { kolom: lebar, tinggi, rak, baris, diatur };
}

/** Lebar tanda (pintu, area muat) mengikuti namanya. */
export const lebarTanda = (t) => Math.min(6, Math.max(2, Math.ceil(String(t.nama || "").length / 8) + 1));

const jepit = (v, a, b) => Math.min(b, Math.max(a, v));
export const petak = (x, y) => ({ x: jepit(Math.round(x), 0, KOLOM_MAKS - 1), y: jepit(Math.round(y), 1, PETAK_MAKS - 1) });

/**
 * Menggeser sekelompok petak (satu rak, satu baris, atau satu tanda) sejauh dx, dy. `semua` = [{ id, x, y, w? }] di denah sekarang. → { id: { x, y } } yang
 * berubah, atau `null` bila tempatnya terisi. Satu rak yang dijatuhkan di atas rak lain bertukar tempat dengannya.
 */
export function geser(semua, ids, dx, dy) {
  if (!dx && !dy) return {};
  const pilih = semua.filter((o) => ids.includes(o.id));
  if (!pilih.length || pilih.some((o) => o.x + dx < 0 || o.y + dy < 1 || o.x + dx >= KOLOM_MAKS || o.y + dy >= PETAK_MAKS)) return null;
  const baru = Object.fromEntries(pilih.map((o) => [o.id, { x: o.x + dx, y: o.y + dy }]));
  for (const o of pilih) {
    const kena = semua.filter((x) => !ids.includes(x.id) && bertumpuk(x, { ...o, ...baru[o.id] }));
    if (!kena.length) continue;
    if (pilih.length > 1 || kena.length > 1 || (kena[0].w || 1) !== (o.w || 1)) return null;
    const tukar = { x: o.x, y: o.y };
    if (semua.some((x) => x.id !== o.id && x.id !== kena[0].id && bertumpuk(x, tukar))) return null;
    return { [o.id]: { x: kena[0].x, y: kena[0].y }, [kena[0].id]: tukar };
  }
  return baru;
}

/** Baris mendatar ↔ tegak: rak pertamanya tetap, yang lain mengikuti urutannya. `null` bila tempatnya terisi. */
export function putar(semua, ids) {
  const p = ids.map((id) => semua.find((o) => o.id === id)).filter(Boolean);
  if (p.length < 2) return null;
  const tegak = p.every((o) => o.x === p[0].x), x0 = Math.min(...p.map((o) => o.x)), y0 = Math.min(...p.map((o) => o.y));
  const baru = Object.fromEntries(p.map((o, i) => [o.id, tegak ? { x: x0 + i, y: y0 } : { x: x0, y: y0 + i * TINGGI }]));
  const lain = semua.filter((o) => !ids.includes(o.id));
  if (Object.values(baru).some((b) => b.x >= KOLOM_MAKS || b.y >= PETAK_MAKS || lain.some((o) => bertumpuk(o, b)))) return null;
  return baru;
}

/** Warna satu rak atau kotak. Tanpa batas isi tidak pernah "penuh": yang tampil jumlah rollnya. */
export const ARTI_WARNA = [["kosong", "Kosong"], ["sedikit", "Kurang dari separuh"], ["banyak", "Separuh lebih"], ["penuh", "Penuh"], ["lebih", "Lebih dari batas"], ["tanpa", "Batas isi belum diatur"]];
export function warnaIsi({ roll, batas, tanpaBatas = 0 }) {
  if (!roll) return "kosong";
  if (!batas || tanpaBatas > 0) return "tanpa";
  if (roll > batas) return "lebih";
  if (roll === batas) return "penuh";
  return roll * 2 >= batas ? "banyak" : "sedikit";
}
export const persenIsi = (j) => (j.batas && !j.tanpaBatas ? Math.min(999, Math.floor((j.roll / j.batas) * 100)) : null);

const samaLetak = (a, b) => (a?.x ?? null) === (b?.x ?? null) && (a?.y ?? null) === (b?.y ?? null);

/**
 * Memasang ubahan denah satu orang di susunan terbaru: hanya rak dan tanda yang ia geser sendiri. `awal` = { simpanan: letak tersimpan saat dibuka (id → pos|null),
 * tampil: letak yang terlihat saat dibuka, tanda }, `kini` = { pos, tanda } hasil gesernya.
 *   * Rak yang tidak digesernya memakai letak terbaru; yang belum pernah punya letak dibekukan di tempat yang ia lihat, supaya yang tersimpan = yang terlihat.
 *   * Rak yang digeser dua orang tetap di letak orang yang menyimpan lebih dulu, dan namanya disebut. → { tanda (null = tidak diubah), dilewati: [nama] }.
 */
export function pasangDenah(zones, tandaTerbaru, awal, kini) {
  const dilewati = [];
  zones.forEach((z) => z.racks.forEach((r) => {
    if (!(r.id in kini.pos)) return;                 // rak baru dari orang lain
    const mau = kini.pos[r.id], sendiri = !samaLetak(mau, awal.tampil[r.id]);
    if (!sendiri) { if (!r.pos && mau) r.pos = mau; return; }
    // Letak yang sama dengan yang ia lihat bukan geseran orang lain: simpanan pertama di sebuah gudang membekukan semua raknya di tempatnya.
    if (![awal.simpanan[r.id], awal.tampil[r.id], mau].some((p) => samaLetak(r.pos, p))) { dilewati.push(r.name); return; }
    r.pos = mau;                                     // `null` = kembali otomatis
  }));
  const dulu = Object.fromEntries(awal.tanda.map((t) => [t.id, t])), milik = Object.fromEntries(kini.tanda.map((t) => [t.id, t]));
  const baru = kini.tanda.filter((t) => !dulu[t.id]), digeser = kini.tanda.filter((t) => dulu[t.id] && !samaLetak(t, dulu[t.id])), dihapus = awal.tanda.filter((t) => !milik[t.id]);
  if (!baru.length && !digeser.length && !dihapus.length) return { tanda: null, dilewati };
  const tanda = (tandaTerbaru || []).filter((t) => !dihapus.some((x) => x.id === t.id))
    .map((t) => (digeser.some((x) => x.id === t.id) && samaLetak(t, dulu[t.id]) ? { ...t, x: milik[t.id].x, y: milik[t.id].y } : t));
  return { tanda: [...tanda, ...baru], dilewati };
}
