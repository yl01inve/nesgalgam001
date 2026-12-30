// verify_rom.mjs -- walk all 296 screens in jsnes and dump nt+exram per screen.
// usage: node tools/verify_rom.mjs <rom> <out.bin>
import fs from 'fs';
await import('/mnt/disk3/work/21434/nes/tools/node_modules/jsnes/dist/jsnes.js');
const { NES, Controller } = globalThis.jsnes;
const rom = fs.readFileSync(process.argv[2], 'latin1');
const outPath = process.argv[3];
const nes = new NES({ onFrame: () => {}, onAudioSample: () => {} });
nes.loadROM(rom);
const m = nes.mmap;
const A = Controller.BUTTON_A;
const SIDX = 0x229;
const sidx = () => nes.cpu.mem[SIDX] | (nes.cpu.mem[SIDX + 1] << 8);
const snap = () => {
  const b = Buffer.alloc(1920);
  for (let i = 0; i < 960; i++) b[i] = nes.ppu.vramMem[0x2000 + i];
  for (let i = 0; i < 960; i++) b[960 + i] = m.exram[i];
  return b;
};

for (let i = 0; i < 400 && m.exramMode !== 1; i++) nes.frame();

const dumps = new Map();
let guard = 0;
while (dumps.size < 296 && guard++ < 4000) {
  const s = sidx();
  if (!dumps.has(s)) dumps.set(s, snap());
  // press A until the engine's index changes
  const before = s;
  for (let tries = 0; tries < 8 && sidx() === before; tries++) {
    nes.buttonDown(1, A);
    for (let i = 0; i < 3; i++) nes.frame();
    nes.buttonUp(1, A);
    for (let i = 0; i < 4; i++) nes.frame();
  }
  for (let i = 0; i < 200 && m.exramMode !== 1; i++) nes.frame();
}
const out = Buffer.alloc(296 * 1920);
for (let k = 0; k < 296; k++) {
  const b = dumps.get(k);
  if (b) b.copy(out, k * 1920);
}
fs.writeFileSync(outPath, out);
console.log('unique screens reached=' + dumps.size + ' guard=' + guard);
