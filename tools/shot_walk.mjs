// shot_walk.mjs -- walk screens in jsnes, save PNGs for selected indices.
// usage: node tools/shot_walk.mjs <rom> <indexes.json> <outdir>
import fs from 'fs';
import path from 'path';
import zlib from 'zlib';
await import('/mnt/disk3/work/21434/nes/tools/node_modules/jsnes/dist/jsnes.js');
const { NES, Controller } = globalThis.jsnes;
const rom = fs.readFileSync(process.argv[2], 'latin1');
const wants = new Set(JSON.parse(fs.readFileSync(process.argv[3], 'utf8')));
const outdir = process.argv[4];
fs.mkdirSync(outdir, { recursive: true });
let fb = new Uint8Array(256 * 240 * 4);
const nes = new NES({ onFrame: b => { fb = b; }, onAudioSample: () => {} });
nes.loadROM(rom);
const m = nes.mmap, A = Controller.BUTTON_A, SIDX = 0x229;
const sidx = () => nes.cpu.mem[SIDX] | (nes.cpu.mem[SIDX + 1] << 8);
let crcTable;
function crc32(buf) { if (!crcTable) { crcTable = []; for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; crcTable[n] = c >>> 0; } } let c = 0xffffffff; for (let i = 0; i < buf.length; i++) c = crcTable[(c ^ buf[i]) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; }
function png(w, h, rgba) { const raw = Buffer.alloc((w * 4 + 1) * h); for (let y = 0; y < h; y++) { raw[y * (w * 4 + 1)] = 0; Buffer.from(rgba.buffer, y * w * 4, w * 4).copy(raw, y * (w * 4 + 1) + 1); } const chunk = (t, d) => { const l = Buffer.alloc(4); l.writeUInt32BE(d.length); const td = Buffer.concat([Buffer.from(t), d]); const c = Buffer.alloc(4); c.writeUInt32BE(crc32(td) >>> 0); return Buffer.concat([l, td, c]); }; const ih = Buffer.alloc(13); ih.writeUInt32BE(w, 0); ih.writeUInt32BE(h, 4); ih[8] = 8; ih[9] = 6; return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', ih), chunk('IDAT', zlib.deflateSync(raw)), chunk('IEND', Buffer.alloc(0))]); }
for (let i = 0; i < 400 && m.exramMode !== 1; i++) nes.frame();
const maxWant = Math.max(...wants);
while (sidx() <= maxWant) {
  const s = sidx();
  if (wants.has(s)) {
    for (let i = 0; i < 3; i++) nes.frame();
    fs.writeFileSync(path.join(outdir, 'screen_' + String(s).padStart(3,'0') + '.png'), png(256, 240, fb));
  }
  const before = s;
  for (let t = 0; t < 10 && sidx() === before; t++) { nes.buttonDown(1, A); for (let i = 0; i < 2; i++) nes.frame(); nes.buttonUp(1, A); for (let i = 0; i < 3; i++) nes.frame(); }
  for (let i = 0; i < 300 && m.exramMode !== 1; i++) nes.frame();
}
console.log('saved', [...wants].length, 'screenshots to', outdir);
