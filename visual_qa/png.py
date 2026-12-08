"""Pure standard-library PNG codec.

Windows ARM64 compatible: uses only ``struct``, ``zlib`` and ``array`` from the
Python standard library. Supports the subsets needed by this project:

* decode: color type 0 (grayscale 8/16-bit), 2 (RGB 8-bit), 6 (RGBA 8-bit),
  bit depths 8 and 16, no interlace, no palette.
* encode: color type 0 (8/16-bit grayscale), 2 (RGB 8-bit), filter "none".

Every public function raises ``ValueError`` on unsupported or corrupt input.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from typing import List, Sequence, Tuple

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@dataclass
class PNGImage:
    """Decoded PNG image."""

    width: int
    height: int
    # Flat list of pixels. Row-major, row 0 at the top.
    # Grayscale: one int per pixel. RGB/RGBA: ``channels`` ints per pixel.
    pixels: List[int]
    bit_depth: int
    color_type: int
    channels: int

    @property
    def size(self) -> Tuple[int, int]:
        return self.width, self.height

    def pixel(self, x: int, y: int) -> Tuple[int, ...]:
        base = (y * self.width + x) * self.channels
        return tuple(self.pixels[base:base + self.channels])

    def grayscale_at(self, x: int, y: int) -> int:
        base = (y * self.width + x) * self.channels
        return self.pixels[base]


def _crc(chunk_type: bytes, data: bytes) -> int:
    return zlib.crc32(chunk_type + data) & 0xFFFFFFFF


def _chunk(chunk_type: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + chunk_type
        + data
        + struct.pack(">I", _crc(chunk_type, data))
    )


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def decode_png(data: bytes) -> PNGImage:
    """Decode a PNG byte string into a :class:`PNGImage`."""
    if data[:8] != PNG_SIGNATURE:
        raise ValueError("not a PNG file (bad signature)")

    pos = 8
    width = height = bit_depth = color_type = 0
    idat_parts: List[bytes] = []
    palette: List[int] = []

    while pos < len(data):
        (length,) = struct.unpack_from(">I", data, pos)
        chunk_type = data[pos + 4:pos + 8]
        chunk_data = data[pos + 8:pos + 8 + length]
        pos += 12 + length

        if chunk_type == b"IHDR":
            width, height, bit_depth, color_type, compression, filter_method, interlace = (
                struct.unpack(">IIBBBBB", chunk_data)
            )
            if compression != 0 or filter_method != 0 or interlace != 0:
                raise ValueError("unsupported PNG compression/filter/interlace")
        elif chunk_type == b"IDAT":
            idat_parts.append(chunk_data)
        elif chunk_type == b"IEND":
            break
        elif chunk_type == b"PLTE":
            palette = list(chunk_data)

    if not idat_parts:
        raise ValueError("PNG contains no IDAT data")

    raw = zlib.decompress(b"".join(idat_parts))
    channels = _channels_for(color_type)
    if color_type == 3:
        channels = 1  # palette index
    bpp = max(1, (bit_depth * channels) // 8)
    stride = width * bpp
    expected = (stride + 1) * height  # one filter byte per row
    if len(raw) < expected:
        raise ValueError("PNG IDAT data truncated")
    unfiltered = bytearray()
    pos = 0
    prev_row: List[int] = [0] * stride

    for _ in range(height):
        filter_type = raw[pos]
        pos += 1
        row = list(raw[pos:pos + stride])
        pos += stride
        if filter_type == 0:
            pass
        elif filter_type == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif filter_type == 2:
            for i in range(stride):
                row[i] = (row[i] + prev_row[i]) & 0xFF
        elif filter_type == 3:
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((left + prev_row[i]) // 2)) & 0xFF
        elif filter_type == 4:
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                up = prev_row[i]
                up_left = prev_row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + _paeth(left, up, up_left)) & 0xFF
        else:
            raise ValueError(f"unsupported PNG filter type {filter_type}")
        unfiltered.extend(row)
        prev_row = row

    pixels: List[int] = []
    if color_type == 0:
        if bit_depth == 8:
            pixels = list(unfiltered)
        elif bit_depth == 16:
            pixels = [
                (unfiltered[i] << 8) | unfiltered[i + 1]
                for i in range(0, len(unfiltered), 2)
            ]
        else:
            raise ValueError(f"unsupported grayscale bit depth {bit_depth}")
    elif color_type == 2:
        if bit_depth != 8:
            raise ValueError(f"unsupported RGB bit depth {bit_depth}")
        pixels = list(unfiltered)
    elif color_type == 6:
        if bit_depth != 8:
            raise ValueError(f"unsupported RGBA bit depth {bit_depth}")
        pixels = list(unfiltered)
    elif color_type == 3:
        if bit_depth != 8:
            raise ValueError(f"unsupported palette bit depth {bit_depth}")
        indices = list(unfiltered)
        pixels = []
        for idx in indices:
            base = idx * 3
            if base + 2 >= len(palette):
                raise ValueError("palette index out of range")
            pixels.extend(palette[base:base + 3])
        channels = 3
    else:
        raise ValueError(f"unsupported PNG color type {color_type}")

    return PNGImage(
        width=width,
        height=height,
        pixels=pixels,
        bit_depth=bit_depth,
        color_type=color_type,
        channels=channels,
    )


def _channels_for(color_type: int) -> int:
    return {0: 1, 2: 3, 3: 1, 6: 4}[color_type]


def _rows_from_pixels(pixels: Sequence[int], width: int, channels: int) -> List[List[int]]:
    return [
        list(pixels[y * width * channels:(y + 1) * width * channels])
        for y in range(width and (len(pixels) // (width * channels)))
    ]


def encode_png(
    pixels: Sequence[int],
    width: int,
    height: int,
    color_type: int = 2,
    bit_depth: int = 8,
) -> bytes:
    """Encode pixels into PNG bytes.

    ``pixels`` is a flat, row-major sequence. Grayscale images provide one int
    per pixel; RGB/RGBA provide ``channels`` ints per pixel.
    """
    channels = _channels_for(color_type)
    if len(pixels) != width * height * channels:
        raise ValueError("pixel count does not match width/height/color_type")
    if color_type == 0 and bit_depth not in (8, 16):
        raise ValueError("grayscale bit depth must be 8 or 16")
    if color_type in (2, 6) and bit_depth != 8:
        raise ValueError("RGB/RGBA bit depth must be 8")

    bpp = (bit_depth * channels) // 8
    stride = width * bpp
    raw = bytearray()
    for y in range(height):
        raw.append(0)  # filter type 0 = None
        row_start = y * width * channels
        for x in range(width):
            base = row_start + x * channels
            for c in range(channels):
                value = pixels[base + c]
                if bit_depth == 16:
                    raw.append((value >> 8) & 0xFF)
                    raw.append(value & 0xFF)
                else:
                    raw.append(value & 0xFF)

    idat = zlib.compress(bytes(raw))
    ihdr = struct.pack(
        ">IIBBBBB", width, height, bit_depth, color_type, 0, 0, 0
    )
    return (
        PNG_SIGNATURE
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", idat)
        + _chunk(b"IEND", b"")
    )


def encode_grayscale16(values: Sequence[int], width: int, height: int) -> bytes:
    return encode_png(list(values), width, height, color_type=0, bit_depth=16)


def encode_grayscale8(values: Sequence[int], width: int, height: int) -> bytes:
    return encode_png(list(values), width, height, color_type=0, bit_depth=8)


def encode_rgb(values: Sequence[int], width: int, height: int) -> bytes:
    return encode_png(list(values), width, height, color_type=2, bit_depth=8)
