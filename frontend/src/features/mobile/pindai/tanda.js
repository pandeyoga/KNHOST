/** tanda — getar dan bunyi pendek supaya petugas tahu hasil pindai tanpa melihat layar. iPhone tidak bisa bergetar dari peramban. */
let suara = null;

export function tandaPindai(baik = true) {
  try { navigator.vibrate?.(baik ? 60 : [90, 70, 90]); } catch (_) { /* tidak didukung */ }
  try {
    const Audio = window.AudioContext || window.webkitAudioContext;
    if (!Audio) return;
    suara = suara || new Audio();
    const nada = suara.createOscillator(); const keras = suara.createGain();
    nada.frequency.value = baik ? 1100 : 320; keras.gain.value = 0.08;
    nada.connect(keras); keras.connect(suara.destination);
    nada.start(); nada.stop(suara.currentTime + (baik ? 0.08 : 0.25));
  } catch (_) { /* suara dimatikan */ }
}
