// jsnes headless runner for verification.
// usage: node tools/jsnes_run.mjs <rom.nes> [options]
//   --frames N         total frames to run (default 3600 = 60s)
//   --shots a,b,c      frame numbers to screenshot
//   --outdir DIR       where to write shots (default verify/frames)
//   --script file      text script: "frame:BTN,BTN;frame:START" (buttons A B START SELECT UP DOWN LEFT RIGHT)
//   --autoplay         press START/A periodically
//   --log file         append emulator log (frames, fps, errors)
import fs from 'fs';
import path from 'path';
import zlib from 'zlib';

await import('/mnt/disk3/work/21434/nes/tools/node_modules/jsnes/dist/jsnes.js');
const { NES, Controller } = globalThis.jsnes;

const args = process.argv.slice(2);
const rom = args[0];
function opt(name, def) { const i = args.indexOf('--' + name); return i >= 0 ? args[i + 1] : def; }
function flag(name) { return args.includes('--' + name); }
const totalFrames = parseInt(opt('frames', '3600'), 10);
const shots = (opt('shots', '') || '').split(',').filter(Boolean).map(Number);
const outdir = opt('outdir', 'verify/frames');
const logFile = opt('log', '');
const autoplay = flag('autoplay');
const noClip = flag('no-clip');
// Palette used by the emulator.  "nespal" makes jsnes output the exact same
// RGB values as tools/nespal.py (the reference used by verify_pack.py), so a
// screenshot can be compared colour-for-colour with the source artwork.
const paletteName = opt('palette', 'ntsc');
fs.mkdirSync(outdir, { recursive: true });

// tools/nespal.py RGB table (64 x 0xRRGGBB), kept byte-identical on purpose.
const NESPAL = [
  0x626262, 0x001FB2, 0x2404C8, 0x5200B2, 0x730076, 0x800024, 0x730B00, 0x522800,
  0x244400, 0x005700, 0x005C00, 0x005324, 0x003C76, 0x000000, 0x000000, 0x000000,
  0xABABAB, 0x0D57FF, 0x4B30FF, 0x8A13FF, 0xBC08D6, 0xD21269, 0xC72E00, 0x9D5400,
  0x607B00, 0x209800, 0x00A300, 0x009942, 0x007DB4, 0x000000, 0x000000, 0x000000,
  0xFFFFFF, 0x53AEFF, 0x9085FF, 0xD365FF, 0xFF57FF, 0xFF5DCF, 0xFF7757, 0xFA9E00,
  0xBDC700, 0x7AE700, 0x43F611, 0x26EF7E, 0x2CD5F6, 0x4E4E4E, 0x000000, 0x000000,
  0xFFFFFF, 0xB6E1FF, 0xCED1FF, 0xE9C3FF, 0xFFBCFF, 0xFFBDF4, 0xFFC6C3, 0xFFD59A,
  0xE9E681, 0xCEF481, 0xB6FB9A, 0xA9FAC3, 0xA9F0F4, 0xB8B8B8, 0x000000, 0x000000,
];

// input script: map frame -> array of buttons held that frame
const scriptText = opt('script', '');
const inputAt = new Map();
if (scriptText && fs.existsSync(scriptText)) {
  for (const raw of fs.readFileSync(scriptText, 'utf8').split('\n')) {
    const line = raw.trim();
    if (!line || line.startsWith('#')) continue;
    const [f, b] = line.split(':');
    inputAt.set(parseInt(f, 10), (b || '').split(/[,\s]+/).filter(Boolean));
  }
}

const B = k => Controller['BUTTON_' + k];
let fb = new Uint8Array(256 * 240 * 4);
let nes;
function onFrame(buffer) { fb = buffer; }

try {
  const romText = fs.readFileSync(rom, 'latin1');
  nes = new NES({ onFrame, onAudioSample: () => {} });
  nes.loadROM(romText);
  if (noClip) nes.ppu.clipToTvSize = false;
  if (paletteName === 'nespal') {
    const pt = nes.ppu.palTable;
    for (let i = 0; i < 64; i++) pt.curTable[i] = NESPAL[i] >>> 0;
    pt.currentEmph = -1;
    pt.makeTables();
    pt.setEmphasis(0);
    nes.ppu.updatePalettes();
  }
} catch (e) {
  console.error('LOAD FAIL', e.message);
  process.exit(2);
}

const t0 = Date.now();
let errors = 0;
const buttons = ['A', 'B', 'START', 'SELECT', 'UP', 'DOWN', 'LEFT', 'RIGHT'];
const held = new Set();

function png(width, height, pix) {
  const raw = Buffer.alloc((width * 4 + 1) * height);
  const packed = pix instanceof Uint32Array;
  for (let y = 0; y < height; y++) {
    raw[y * (width * 4 + 1)] = 0;
    const dst = y * (width * 4 + 1) + 1;
    if (packed) {
      // jsnes hands back a Uint32Array of 0x00RRGGBB words; little-endian
      // byte order would swap red and blue, so unpack explicitly.
      for (let x = 0; x < width; x++) {
        const v = pix[y * width + x] >>> 0;
        raw[dst + x * 4] = (v >>> 16) & 0xff;
        raw[dst + x * 4 + 1] = (v >>> 8) & 0xff;
        raw[dst + x * 4 + 2] = v & 0xff;
        raw[dst + x * 4 + 3] = 0xff;
      }
    } else {
      Buffer.from(pix.buffer, pix.byteOffset + y * width * 4, width * 4)
        .copy(raw, dst);
    }
  }
  const chunk = (type, data) => {
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
    const td = Buffer.concat([Buffer.from(type), data]);
    const crc = Buffer.alloc(4); crc.writeUInt32BE(crc32(td) >>> 0);
    return Buffer.concat([len, td, crc]);
  };
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0); ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; ihdr[9] = 6; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0;
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    chunk('IHDR', ihdr), chunk('IDAT', zlib.deflateSync(raw)), chunk('IEND', Buffer.alloc(0))]);
}
let crcTable;
function crc32(buf) {
  if (!crcTable) { crcTable = []; for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; crcTable[n] = c >>> 0; } }
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i++) c = crcTable[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function setHold(list) {
  const want = new Set(list);
  for (const b of buttons) {
    const on = want.has(b);
    if (on && !held.has(b)) { nes.buttonDown(1, B(b)); held.add(b); }
    else if (!on && held.has(b)) { nes.buttonUp(1, B(b)); held.delete(b); }
  }
}

let phase = 0;
for (let f = 0; f < totalFrames; f++) {
  let btns = inputAt.get(f) || [];
  if (autoplay) {
    // cycle Start/A to advance menus
    if (f % 30 === 0) btns = f % 120 === 0 ? ['START'] : ['A'];
    else btns = [];
  }
  setHold(btns);
  try { nes.frame(); } catch (e) { errors++; if (errors < 5) console.error('FRAME ERR', f, e.message); }
  if (shots.includes(f)) {
    fs.writeFileSync(path.join(outdir, `frame_${String(f).padStart(6, '0')}.png`), png(256, 240, fb));
  }
}
// Allow `--shots N` where N equals --frames (the last frame index is N-1).
if (shots.includes(totalFrames)) {
  fs.writeFileSync(path.join(outdir, `frame_${String(totalFrames).padStart(6, '0')}.png`), png(256, 240, fb));
}
const ms = Date.now() - t0;
const line = `rom=${rom} frames=${totalFrames} palette=${paletteName} no_clip=${noClip} wall_ms=${ms} fps=${(totalFrames / (ms / 1000)).toFixed(1)} errors=${errors}\n`;
console.log(line.trim());
if (logFile) fs.appendFileSync(logFile, line);
process.exit(errors ? 1 : 0);
