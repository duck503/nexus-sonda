#!/usr/bin/env python3
import sys
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

root = Path(sys.argv[1])
cards = root / "POPS" / "CARDS" / "NX_SHARED"
cards.mkdir(parents=True, exist_ok=True)
card = bytearray(128 * 1024)
for f in (0, 63):
    o = f * 128; card[o:o+2] = b"MC"; card[o+127] = 0x0E
for f in range(1, 16):
    o = f * 128; card[o] = card[o+127] = 0xA0; card[o+8:o+10] = b"\xff" * 2
for f in range(16, 36):
    o = f * 128; card[o:o+4] = b"\xff" * 4; card[o+8:o+10] = b"\xff" * 2
assert sha256(card).hexdigest() == "ac0dbcb89e54bcddf7c698fb6fe52cb0ca71977dba2d28e521d6ed556c7a11b5"
for n in ("card0.vmc", "card1.vmc"):
    dst = cards / n
    if not dst.exists(): dst.write_bytes(card)
vol = root / "POPS" / "PSXCORE.VOLUME"
if not vol.exists():
    hdr = b"NPXV\x01\x00\x00\x00" + uuid4().bytes
    vol.write_bytes(hdr + sha256(hdr).digest() + bytes(8))
