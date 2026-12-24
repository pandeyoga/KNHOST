"""G8-A — halaman umum e-katalog: HTML ringan yang disusun server dari potret `publik` saja (tanpa aplikasi, tanpa akun).

Satu berkas HTML (gaya & skrip kecil di dalamnya, ber-nonce), HP dulu, tidak memuat apa pun dari luar. Semua teks lewat
Jinja autoescape; warna swatch hanya `#RRGGBB` yang sudah disaring penyusun potret.
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple
from urllib.parse import quote

from jinja2 import Environment

from services.pdf_resolvers import fmt_date, fmt_num

WARNA_TAMPIL = 6   # warna yang langsung terlihat per artikel; sisanya dibuka lewat "Lihat … warna lagi"
CARI_MULAI = 6     # isian cari muncul bila artikelnya sebanyak ini atau lebih

_env = Environment(autoescape=True, trim_blocks=True, lstrip_blocks=True)

_GAYA = """
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%;scroll-behavior:smooth}
body{margin:0;background:#f4f4f6;color:#1c1c1e;font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;padding-bottom:96px}
a{color:#0058cc}.lebar{max-width:1080px;margin:0 auto;padding:0 16px}
header{background:#fff;border-bottom:1px solid #e5e5ea;padding:20px 0 16px}
.pt{font-size:13px;color:#6b6b73;margin:0 0 4px}h1{font-size:23px;line-height:1.25;margin:0;overflow-wrap:anywhere}
.cat{margin:8px 0 0;white-space:pre-line;overflow-wrap:anywhere}.ket{font-size:13px;color:#6b6b73;margin:8px 0 0}
.bilah{position:sticky;top:0;z-index:2;background:#f4f4f6;padding:10px 0}
.bilah input{width:100%;height:44px;border:1px solid #c7c7cc;border-radius:8px;padding:0 12px;font-size:16px;background:#fff;color:inherit}
nav{display:flex;gap:4px;overflow-x:auto;margin-top:6px}nav a{flex:none;display:flex;align-items:center;min-height:44px;padding:0 12px;text-decoration:none;font-size:14px;border-radius:8px}
h2{font-size:17px;margin:18px 0 10px;scroll-margin-top:120px}
.rak{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:12px;align-items:start}
article{background:#fff;border:1px solid #e5e5ea;border-radius:10px;overflow:hidden}
.foto{display:block;width:100%;aspect-ratio:4/3;object-fit:cover;background:#e5e5ea;height:auto}
.isi{padding:12px 14px 6px}h3{font-size:16px;margin:0;overflow-wrap:anywhere}.spek,.ilus{font-size:13px;color:#6b6b73;margin:2px 0 0}
.harga{margin:6px 0 0;font-weight:600}
ul{list-style:none;margin:8px 0 0;padding:0}li{border-top:1px solid #ededf0}
label{display:grid;grid-template-columns:20px 20px minmax(0,1fr) auto;align-items:center;gap:10px;min-height:46px;padding:6px 0;cursor:pointer}
label.polos{grid-template-columns:20px minmax(0,1fr) auto}
input[type=checkbox]{width:20px;height:20px;margin:0;accent-color:#0058cc}
.sw{width:20px;height:20px;border-radius:50%;border:1px solid rgba(0,0,0,.25)}
.nm{overflow-wrap:anywhere}.nm small{display:block;font-size:13px;color:#6b6b73}
.st{font-size:13px;text-align:right;max-width:130px;color:#6b6b73}.st.ada{color:#126e2c}.st.datang{color:#8c4a00}
summary{min-height:46px;display:flex;align-items:center;color:#0058cc;cursor:pointer;border-top:1px solid #ededf0;list-style:none}
summary::-webkit-details-marker{display:none}details[open] summary{display:none}details ul{margin:0}
.kosong{padding:24px 0;color:#6b6b73}footer{font-size:13px;color:#6b6b73;margin:22px 0}
.pesan{position:fixed;left:0;right:0;bottom:0;background:#fff;border-top:1px solid #e5e5ea;padding:10px 0 calc(10px + env(safe-area-inset-bottom))}
.pesan a{display:flex;align-items:center;justify-content:center;min-height:50px;max-width:480px;margin:0 auto;border-radius:10px;background:#0058cc;color:#fff;font-weight:600;font-size:16px;text-decoration:none;text-align:center;padding:0 12px}
:focus-visible{outline:3px solid #0058cc;outline-offset:2px}[hidden]{display:none!important}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
@media(min-width:720px){h1{font-size:28px}}
"""

_SKRIP = """
(function(){
var d=document,b=d.body,jalur=location.pathname.replace(/\\/+$/,''),tombol=d.getElementById('tanya'),dasar=tombol.getAttribute('data-wa');
var kotak=[].slice.call(d.querySelectorAll('input[data-w]')),kartu=[].slice.call(d.querySelectorAll('article'));
function terpilih(){return kotak.filter(function(k){return k.checked;});}
function teks(){
  var p=terpilih(),s;
  if(!p.length){s='Halo '+b.dataset.nama+', saya mau tanya soal katalog "'+b.dataset.judul+'".';}
  else{
    s='Halo '+b.dataset.nama+', saya tertarik dengan barang di katalog "'+b.dataset.judul+'":\\n';
    s+=p.slice(0,40).map(function(k,i){return (i+1)+'. '+k.dataset.n+(k.dataset.h?' - '+k.dataset.h:'')+' ('+k.dataset.s+')';}).join('\\n');
    if(p.length>40){s+='\\ndan '+(p.length-40)+' barang lain';}
  }
  return s+'\\n'+location.origin+location.pathname;
}
function segarkan(){var n=terpilih().length;
  tombol.textContent=n?'Tanya/pesan '+n+' barang lewat WhatsApp':'Tanya/pesan lewat WhatsApp';
  tombol.href=dasar+'?text='+encodeURIComponent(teks());}
var p='';try{p=localStorage.getItem('kn-katalog')||'';}catch(e){}
if(!/^[A-Za-z0-9-]{8,64}$/.test(p)){p='';while(p.length<24){p+=Math.random().toString(36).slice(2,10);}p=p.slice(0,24);try{localStorage.setItem('kn-katalog',p);}catch(e){}}
var lihat={},baru=[],tunda=0,sudah=false;
function kirim(buka,tanya){
  var badan={p:p,buka:!!buka,tanya:!!tanya,dilihat:baru,dipilih:terpilih().map(function(k){return k.dataset.w;})};
  baru=[];clearTimeout(tunda);tunda=0;
  try{fetch(jalur+'/jejak',{method:'POST',keepalive:true,credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(badan)}).catch(function(){});}catch(e){}
}
function catat(k){if(lihat[k]){return;}lihat[k]=1;baru.push(k);if(sudah&&!tunda){tunda=setTimeout(function(){kirim();},4000);}}
function mulai(){if(!sudah&&d.visibilityState==='visible'){sudah=true;kirim(true);}}
d.addEventListener('visibilitychange',function(){if(d.visibilityState==='visible'){mulai();}else if(sudah&&(baru.length||tunda)){kirim();}});
if('IntersectionObserver' in window){
  var jam={},mata=new IntersectionObserver(function(es){es.forEach(function(e){var k=e.target.id;
    if(e.isIntersecting){jam[k]=jam[k]||setTimeout(function(){catat(k);mata.unobserve(e.target);},1500);}
    else{clearTimeout(jam[k]);delete jam[k];}});},{threshold:0.4});
  kartu.forEach(function(k){mata.observe(k);});
}
kotak.forEach(function(k){k.addEventListener('change',function(){segarkan();catat(k.closest('article').id);if(sudah&&!tunda){tunda=setTimeout(function(){kirim();},2500);}});});
tombol.addEventListener('click',function(){kirim(false,true);});
var cari=d.getElementById('cari');
if(cari){cari.addEventListener('input',function(){
  var kata=cari.value.toLowerCase().split(/\\s+/).filter(Boolean),ada=0;
  kartu.forEach(function(k){var ok=kata.every(function(x){return k.dataset.c.indexOf(x)>=0;});k.hidden=!ok;if(ok){ada++;}});
  [].forEach.call(d.querySelectorAll('section'),function(s){s.hidden=!s.querySelector('article:not([hidden])');});
  d.getElementById('kosong').hidden=ada>0;});}
segarkan();mulai();
}());
"""

_KEPALA = """<!DOCTYPE html>
<html lang="id"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="robots" content="noindex,nofollow,noarchive"><meta name="format-detection" content="telephone=no">
"""

_KATALOG = _env.from_string(_KEPALA + """<title>{{ p.judul }} · {{ p.penjual }}</title>
<meta property="og:title" content="{{ p.judul }}"><meta property="og:site_name" content="{{ p.penjual }}">
<meta property="og:description" content="{{ p.barang|length }} artikel kain pilihan dari {{ p.penjual }}">
{% if gambar %}<meta property="og:image" content="{{ gambar }}">{% endif %}
<style nonce="{{ nonce }}">{{ gaya|safe }}{% for k, h in swatch %}.h-{{ k }}{background:{{ h }}}{% endfor %}</style></head>
<body data-judul="{{ p.judul }}" data-nama="{{ p.kontak_nama }}">
<header><div class="lebar"><p class="pt">{{ p.penjual }}</p><h1>{{ p.judul }}</h1>
{% if p.catatan %}<p class="cat">{{ p.catatan }}</p>{% endif %}
<p class="ket">Disiapkan oleh {{ p.kontak_nama }}, {{ per }}. Berlaku sampai {{ sampai }}.</p></div></header>
<main class="lebar">
{% if cari or rak|length > 1 %}<div class="bilah">
{% if cari %}<input id="cari" type="search" placeholder="Cari kain atau warna" aria-label="Cari kain atau warna" autocomplete="off">{% endif %}
{% if rak|length > 1 %}<nav aria-label="Bagian katalog">{% for judul, _ in rak %}<a href="#rak{{ loop.index }}">{{ judul }}</a>{% endfor %}</nav>{% endif %}
</div>{% endif %}
{% for judul, isi in rak %}<section><h2 id="rak{{ loop.index }}">{{ judul }}</h2><div class="rak">
{% for b in isi %}<article id="{{ b.kunci }}" data-c="{{ b.cari }}">
{% if b.ada_foto %}<img class="foto" src="{{ jalur }}/foto/{{ b.kunci }}" alt="Foto {{ b.nama }}" loading="lazy" decoding="async" width="640" height="480">{% endif %}
<div class="isi"><h3>{{ b.nama }}</h3>{% if b.spek %}<p class="spek">{{ b.spek }}</p>{% endif %}
{% if b.ilustrasi %}<p class="ilus">Gambar ilustrasi, bukan foto kain asli.</p>{% endif %}
{% if b.harga %}<p class="harga">{{ b.harga }}</p>{% endif %}
<ul>{% for w in b.awal %}{{ baris(b, w) }}{% endfor %}</ul>
{% if b.sisa %}<details><summary>Lihat {{ b.sisa|length }} warna lagi</summary><ul>{% for w in b.sisa %}{{ baris(b, w) }}{% endfor %}</ul></details>{% endif %}
</div></article>
{% endfor %}</div></section>
{% endfor %}
<p class="kosong" id="kosong" hidden>Tidak ada kain yang cocok. Coba kata lain, atau tanyakan lewat WhatsApp.</p>
<footer>{% if p.catatan_harga %}{{ p.catatan_harga }} {% endif %}Ketersediaan{% if p.dengan_harga %} dan harga{% endif %} per {{ per }}; {{ p.kontak_nama }} memastikannya saat Anda memesan. Warna di layar bisa sedikit berbeda dari kain aslinya.</footer>
</main>
<div class="pesan"><div class="lebar"><a id="tanya" data-wa="https://wa.me/{{ p.kontak_wa }}" href="https://wa.me/{{ p.kontak_wa }}?text={{ salam }}" target="_blank" rel="noopener noreferrer">Tanya/pesan lewat WhatsApp</a></div></div>
<script nonce="{{ nonce }}">{{ skrip|safe }}</script></body></html>""")

_BARIS = _env.from_string("""<li><label{% if not w.hex %} class="polos"{% endif %}><input type="checkbox" data-w="{{ w.kunci }}" data-n="{{ b.nama }} {{ w.nama }}" data-s="{{ w.stok }}" data-h="{{ w.harga }}">
{% if w.hex %}<span class="sw h-{{ w.kunci }}" aria-hidden="true"></span>{% endif %}
<span class="nm">{{ w.nama }}{% if w.harga and w.harga != b.harga %}<small>{{ w.harga }}</small>{% endif %}</span><span class="st{{ kelas }}">{{ w.stok }}</span></label></li>""")

_PESAN = _env.from_string(_KEPALA + """<title>Katalog</title><style nonce="{{ nonce }}">{{ gaya|safe }}main{padding-top:64px;max-width:460px}</style></head>
<body><main class="lebar"><h1>{{ judul }}</h1><p>{{ isi }}</p></main></body></html>""")


def _baris(b: Dict[str, Any], w: Dict[str, Any]) -> Any:
    from markupsafe import Markup
    kelas = " ada" if w["stok"] == "Tersedia" else " datang" if w["stok"].startswith("Perkiraan") else ""
    return Markup(_BARIS.render(b=b, w=w, kelas=kelas))   # nosec — hasil templat autoescape


def spek(b: Dict[str, Any]) -> str:
    """"Lebar 1,5 m · 205 g/m² · KF-WV26000071" (yang kosong dilewati)."""
    return " · ".join(x for x in (f"Lebar {fmt_num(b['lebar'])} m" if b.get("lebar") else "",
                                  f"{fmt_num(b['gramasi'])} g/m²" if b.get("gramasi") else "", b.get("kode") or "") if x)


def rak(barang: List[Dict[str, Any]]) -> List[Tuple[str, List[Dict[str, Any]]]]:
    """Kelompok tampil: judul sorotan, selain itu kategorinya; urutan pertama muncul."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for b in barang:
        out.setdefault(b.get("bagian") or b.get("kategori") or "Pilihan kain", []).append(b)
    return list(out.items())


def halaman(publik: Dict[str, Any], jalur: str, nonce: str, alamat: str = "") -> str:
    """HTML katalog. `jalur` = path halaman ini (dasar alamat foto); `alamat` = alamat aplikasi untuk gambar pratinjau."""
    barang = []
    for b in publik["barang"]:
        sisa = b["warna"][WARNA_TAMPIL:] if len(b["warna"]) > WARNA_TAMPIL + 1 else []
        barang.append({**b, "spek": spek(b), "awal": b["warna"][:WARNA_TAMPIL] if sisa else b["warna"], "sisa": sisa,
                       "cari": " ".join([b["nama"], b["kategori"], b["kode"], *(w["nama"] for w in b["warna"])]).lower()})
    foto = next((b["kunci"] for b in barang if b["ada_foto"]), "")
    return _KATALOG.render(
        p=publik, rak=rak(barang), jalur=jalur, nonce=nonce, gaya=_GAYA, skrip=_SKRIP, baris=_baris,
        cari=len(barang) >= CARI_MULAI, per=fmt_date(publik["keadaan_per"]), sampai=fmt_date(publik["berlaku_sampai"]),
        swatch=[(w["kunci"], w["hex"]) for b in barang for w in b["warna"] if w["hex"]],
        gambar=f"{alamat}{jalur}/foto/{foto}" if foto and alamat else "",
        salam=quote(f"Halo {publik['kontak_nama']}, saya mau tanya soal katalog \"{publik['judul']}\"."))


def halaman_pesan(judul: str, isi: str, nonce: str) -> str:
    return _PESAN.render(judul=judul, isi=isi, nonce=nonce, gaya=_GAYA)
