"""NES 2C02 master palette (common measured RGB values) + CHR helpers.
64 entries, index = PPU colour number ($00-$3F).
"""
import numpy as np

_HEX = """
626262 001FB2 2404C8 5200B2 730076 800024 730B00 522800
244400 005700 005C00 005324 003C76 000000 000000 000000
ABABAB 0D57FF 4B30FF 8A13FF BC08D6 D21269 C72E00 9D5400
607B00 209800 00A300 009942 007DB4 000000 000000 000000
FFFFFF 53AEFF 9085FF D365FF FF57FF FF5DCF FF7757 FA9E00
BDC700 7AE700 43F611 26EF7E 2CD5F6 4E4E4E 000000 000000
FFFFFF B6E1FF CED1FF E9C3FF FFBCFF FFBDF4 FFC6C3 FFD59A
E9E681 CEF481 B6FB9A A9FAC3 A9F0F4 B8B8B8 000000 000000
""".split()

RGB = np.array([[int(h[i:i + 2], 16) for i in (0, 2, 4)] for h in _HEX], np.float64)

# colours usable for artwork: knock out duplicate blacks and the "blacker than
# black" / emphasis entries that many emulators render identically.
USABLE = [c for c in range(64) if (c & 0x0F) < 0x0D]
USABLE = [c for c in USABLE if c not in (0x00,)] + [0x0F, 0x00]
USABLE = sorted(set(USABLE))

BACKDROP = 0x0F  # universal black


def tile8(a):
    """8x8 array of 0..3 -> 16 CHR bytes (2bpp, plane low then high)."""
    a = np.asarray(a, np.uint8)
    lo = np.packbits(a & 1, axis=1)[:, 0]
    hi = np.packbits((a >> 1) & 1, axis=1)[:, 0]
    return bytes(lo) + bytes(hi)


def untile8(b):
    lo = np.unpackbits(np.frombuffer(bytes(b[:8]), np.uint8).reshape(8, 1), axis=1)
    hi = np.unpackbits(np.frombuffer(bytes(b[8:16]), np.uint8).reshape(8, 1), axis=1)
    return (lo | (hi << 1)).astype(np.uint8)
