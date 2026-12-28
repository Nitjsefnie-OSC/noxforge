"""Local GPU capacity hints. Never combine dedicated, shared or system RAM."""
import ctypes as c
import platform
import uuid
from pathlib import Path


def _windows():
    # DXGI_ADAPTER_DESC1, including the 32/64-bit SIZE_T fields and LUID.
    class Description(c.Structure):
        _fields_ = [
            ("name", c.c_wchar * 128), ("ids", c.c_uint32 * 4),
            ("video", c.c_size_t), ("system", c.c_size_t), ("shared", c.c_size_t),
            ("luid", c.c_uint32 * 2), ("flags", c.c_uint32),
        ]

    ptr = c.c_void_p

    def method(obj, slot, *args):
        table = c.cast(obj, c.POINTER(c.POINTER(ptr))).contents
        return c.WINFUNCTYPE(c.c_long, ptr, *args)(table[slot])

    # Load only the OS copy, never a DLL next to a portable library.
    dxgi = c.WinDLL("dxgi.dll", winmode=0x800)
    create = dxgi.CreateDXGIFactory1
    create.argtypes = [ptr, c.POINTER(ptr)]
    create.restype = c.c_long
    iid = uuid.UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le
    factory = ptr()
    if create(iid, c.byref(factory)) < 0:
        return []
    cards = []
    try:
        # IDXGIFactory1::EnumAdapters1, IDXGIAdapter1::GetDesc1, IUnknown::Release.
        enum = method(factory, 12, c.c_uint, c.POINTER(ptr))
        for index in range(64):
            adapter = ptr()
            if enum(factory, index, c.byref(adapter)) < 0:
                break
            try:
                desc = Description()
                get_desc = method(adapter, 10, c.POINTER(Description))
                if get_desc(adapter, c.byref(desc)) >= 0 and not desc.flags & 2:
                    cards.append(dict(name=desc.name.strip() or f"GPU {index}",
                                      dedicated=desc.video, shared=desc.shared))
            finally:
                method(adapter, 2)(adapter)
    finally:
        method(factory, 2)(factory)
    return cards


def _linux(root):
    cards = []
    for card in sorted(root.glob("card[0-9]*")):
        if not card.name[4:].isdigit():
            continue
        try:
            raw = (card / "device/mem_info_vram_total").read_text(encoding="ascii").strip()
            if raw.isdecimal():
                cards.append(dict(name=card.name, dedicated=int(raw), shared=None))
        except (OSError, ValueError):
            continue
    return cards


def snapshot():
    """Report capacities in bytes when the driver exposes them."""
    try:
        system = platform.system()
        if system == "Windows":
            return _windows()
        if system == "Linux":
            return _linux(Path("/sys/class/drm"))
    except (OSError, AttributeError, ValueError, c.ArgumentError):
        pass
    return []
