// dump_state.mjs -- run a ROM N frames and dump PPU nametable + MMC5 ExRAM.
// usage: node tools/dump_state.mjs <rom.nes> <out.bin> [frames]
import fs from 'fs';
await import('/mnt/disk3/work/21434/nes/tools/node_modules/jsnes/dist/jsnes.js');
const { NES } = globalThis.jsnes;

const rom = fs.readFileSync(process.argv[2], 'latin1');
const outPath = process.argv[3];
const frames = parseInt(process.argv[4] || '120', 10);
const nes = new NES({ onFrame: () => {}, onAudioSample: () => {} });
nes.loadROM(rom);
for (let i = 0; i < frames; i++) nes.frame();

const b = Buffer.alloc(1920);
for (let i = 0; i < 960; i++) b[i] = nes.ppu.vramMem[0x2000 + i];
for (let i = 0; i < 960; i++) b[960 + i] = nes.mmap.exram[i];
fs.writeFileSync(outPath, b);
console.log('exramMode=' + nes.mmap.exramMode + ' frames=' + frames);
