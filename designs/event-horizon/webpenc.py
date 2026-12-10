"""WebP encoding with the knobs the flipbook needs, through the libwebp that Pillow ships with.

Pillow's own WebP writer has no way to set spatial noise shaping (`sns`), and its default spends too few bits
on smooth water and sky: soft gradients break into visible 16 px steps at the qualities a 3 MB banner affords.
So this calls libwebp's advanced API (the same library Pillow loads, vendored in its wheel) with ctypes, which is
what `cwebp -sns 100 [-sharp_yuv]` does. When that library can't be found, it falls back to Pillow's writer.

    from webpenc import encode
    data = encode(rgb, quality=60, sns=100, sharp=True)     # rgb: HxWx3 uint8 numpy array; returns bytes
"""
import ctypes
import ctypes.util
import glob
import io
import os

import numpy as np
from PIL import Image


class _Config(ctypes.Structure):
    _fields_ = [(n, ctypes.c_float if n in ("quality", "target_PSNR") else ctypes.c_int) for n in (
        "lossless", "quality", "method", "image_hint", "target_size", "target_PSNR", "segments", "sns_strength",
        "filter_strength", "filter_sharpness", "filter_type", "autofilter", "alpha_compression", "alpha_filtering",
        "alpha_quality", "pass_", "show_compressed", "preprocessing", "partitions", "partition_limit",
        "emulate_jpeg_size", "thread_level", "low_memory", "near_lossless", "exact", "use_delta_palette",
        "use_sharp_yuv", "qmin", "qmax")] + [("spare", ctypes.c_uint32 * 16)]


_WRITER = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p)
_P, _I, _U32 = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint32


class _Picture(ctypes.Structure):
    _fields_ = [
        ("use_argb", _I), ("colorspace", _I), ("width", _I), ("height", _I),
        ("y", _P), ("u", _P), ("v", _P), ("y_stride", _I), ("uv_stride", _I),
        ("a", _P), ("a_stride", _I), ("pad1", _U32 * 2),
        ("argb", _P), ("argb_stride", _I), ("pad2", _U32 * 3),
        ("writer", _P), ("custom_ptr", _P), ("extra_info_type", _I), ("extra_info", _P), ("stats", _P),
        ("error_code", _I), ("progress_hook", _P), ("user_data", _P), ("pad3", _U32 * 3),
        ("pad4", _P), ("pad5", _P), ("pad6", _U32 * 8), ("memory_", _P), ("memory_argb_", _P), ("pad7", _P * 2),
        ("spare", ctypes.c_uint8 * 256),
    ]


class _Writer(ctypes.Structure):
    _fields_ = [("mem", ctypes.POINTER(ctypes.c_uint8)), ("size", ctypes.c_size_t), ("max_size", ctypes.c_size_t),
                ("pad", _U32 * 1), ("spare", ctypes.c_uint8 * 64)]


def _load():
    import PIL

    base = os.path.dirname(PIL.__file__)
    found = (glob.glob(os.path.join(base, ".dylibs", "libwebp.*dylib"))
             + glob.glob(os.path.join(base, os.pardir, "pillow.libs", "libwebp-*.so*"))
             + glob.glob(os.path.join(base, os.pardir, "Pillow.libs", "libwebp-*.so*")))
    system = ctypes.util.find_library("webp")
    for path in found + ([system] if system else []):
        try:
            lib = ctypes.CDLL(path)
            lib.WebPConfigInitInternal.argtypes = [ctypes.POINTER(_Config), _I, ctypes.c_float, _I]
            lib.WebPPictureInitInternal.argtypes = [ctypes.POINTER(_Picture), _I]
            lib.WebPPictureImportRGB.argtypes = [ctypes.POINTER(_Picture), ctypes.c_char_p, _I]
            lib.WebPMemoryWriterInit.argtypes = [ctypes.POINTER(_Writer)]
            lib.WebPMemoryWriterClear.argtypes = [ctypes.POINTER(_Writer)]
            lib.WebPEncode.argtypes = [ctypes.POINTER(_Config), ctypes.POINTER(_Picture)]
            lib.WebPPictureFree.argtypes = [ctypes.POINTER(_Picture)]
            lib.WebPGetEncoderVersion.restype = _I
            version = lib.WebPGetEncoderVersion()
            if version >> 16 != 1:  # the struct layouts above are libwebp 1.x's
                continue
            # The encoder ABI's major byte has been 2 for all of libwebp 1.x; only it is checked for compatibility.
            cfg = _Config()
            if not lib.WebPConfigInitInternal(ctypes.byref(cfg), 0, 75.0, 0x0200):
                continue
            return lib, ctypes.cast(lib.WebPMemoryWrite, ctypes.c_void_p).value
        except (OSError, AttributeError):
            continue
    return None, None


_LIB, _WRITE = _load()
AVAILABLE = _LIB is not None


def encode(rgb, quality, method=6, sns=100, sharp=False, **extra):
    """Lossy WebP of an HxWx3 uint8 array. `extra` sets other fields of libwebp's WebPConfig (e.g. filter_strength)."""
    rgb = np.ascontiguousarray(rgb, dtype=np.uint8)
    h, w = rgb.shape[:2]
    if _LIB is None:
        b = io.BytesIO()
        Image.fromarray(rgb).save(b, "WEBP", quality=quality, method=method)
        return b.getvalue()
    cfg = _Config()
    _LIB.WebPConfigInitInternal(ctypes.byref(cfg), 0, float(quality), 0x0200)
    cfg.method, cfg.sns_strength, cfg.use_sharp_yuv = method, sns, 1 if sharp else 0
    for k, v in extra.items():
        setattr(cfg, k, v)
    pic = _Picture()
    if not _LIB.WebPPictureInitInternal(ctypes.byref(pic), 0x0200):
        raise RuntimeError("libwebp: picture init failed")
    pic.width, pic.height, pic.use_argb = w, h, 1
    if not _LIB.WebPPictureImportRGB(ctypes.byref(pic), rgb.tobytes(), w * 3):
        raise RuntimeError("libwebp: import failed")
    wr = _Writer()
    _LIB.WebPMemoryWriterInit(ctypes.byref(wr))
    pic.writer, pic.custom_ptr = _WRITE, ctypes.cast(ctypes.byref(wr), ctypes.c_void_p)
    try:
        if not _LIB.WebPEncode(ctypes.byref(cfg), ctypes.byref(pic)):
            raise RuntimeError(f"libwebp: encoding failed (error {pic.error_code})")
        return ctypes.string_at(wr.mem, wr.size)
    finally:
        _LIB.WebPPictureFree(ctypes.byref(pic))
        _LIB.WebPMemoryWriterClear(ctypes.byref(wr))
