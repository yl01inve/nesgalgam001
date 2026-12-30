// track_game.mjs -- run the ROM for N frames and log flow/screen transitions.
// usage: node tools/track_game.mjs <rom.nes> <frames> <logfile>
import fs from 'fs';
await import('/mnt/disk3/work/21434/nes/tools/node_modules/jsnes/dist/jsnes.js');
const { NES } = globalThis.jsnes;

const rom = fs.readFileSync(process.argv[2], 'latin1');
const frames = parseInt(process.argv[3] || '108000', 10);
const logfile = process.argv[4] || '';
const nes = new NES({ onFrame: () => {}, onAudioSample: () => {} });
nes.loadROM(rom);
const cpu = nes.cpu;
const SIDX = 0x229, FPROG = 0x22D, TEXT = 0x22B;
const sidx = () => cpu.mem[SIDX] | (cpu.mem[SIDX + 1] << 8);
const fprog = () => cpu.mem[FPROG];
const tid = () => cpu.mem[TEXT] | (cpu.mem[TEXT + 1] << 8);

const lines = [];
let lastS = -1, lastP = -1, lastT = -1;
const progs = new Set();
const screens = new Set();
let errors = 0;
for (let f = 0; f < frames; f++) {
  try { nes.frame(); } catch (e) { errors++; if (errors < 5) lines.push('FRAME ERR ' + f + ' ' + e.message); }
  const s = sidx(), p = fprog(), t = tid();
  progs.add(p);
  screens.add(s);
  if (p !== lastP || s !== lastS || t !== lastT) {
    lines.push(`f=${f} prog=${p} screen=${s} text=${t} exramMode=${nes.mmap.exramMode} ppumask=${cpu.mem[0x2001].toString(16)}`);
    lastP = p; lastS = s; lastT = t;
  }
}
lines.push(`SUMMARY frames=${frames} errors=${errors} programs_seen=${[...progs].sort((a,b)=>a-b).join(',')} unique_screens=${screens.size}`);
if (logfile) fs.appendFileSync(logfile, lines.join('\n') + '\n');
console.log(lines[lines.length - 1]);
console.log('transitions=' + lines.length);
