"""Windows shell operations for explicitly selected library rows."""
import ctypes
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import quote, urlencode
import uuid


def release(version):
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+(?:\.\d+)?", version):
        return ()
    parts = tuple(map(int, version.split(".")))
    return parts + (0,) * (3 - len(parts))


def eligible(row, target):
    # Quick Play requires Java 1.20+. Allow the original mod set or a designated test profile.
    source = release(row.get("saved"))
    version = release(target.get("game"))
    return bool(row["kind"] == "World" and not row.get("bedrock") and source
                and target["kind"] == "Profile" and target["source"] == "Modrinth"
                and target.get("quick") and (target["role"] == "Test" or
                    (row.get("parent") == target["id"] and target["role"] == "Play"))
                and version >= max(source, (1, 20, 0)))


def quick_play(local, instance, folder):
    exe = local / "Modrinth App/Modrinth App.exe"
    if not exe.is_file():
        raise ValueError("Modrinth App is missing")
    if not instance or not folder or any(c in instance + folder for c in "/\\\0"):
        raise ValueError("Invalid Modrinth instance or save folder")
    url = ("modrinth://launch/instance/" + quote(instance, safe=":") + "?"
           + urlencode({"singleplayer_world": folder}))
    subprocess.Popen([str(exe), url], cwd=exe.parent)


def recycle(path):
    """Request recycling only, without a permanent-delete fallback or a shell command."""
    if os.name != "nt":
        raise ValueError("Windows Recycle Bin required")
    if not path.is_absolute() or path.resolve() != path or path == Path(path.anchor):
        raise ValueError("Expected an unlinked local path")
    ole = ctypes.OleDLL("ole32")
    shell = ctypes.OleDLL("shell32")
    ptr = ctypes.c_void_p
    operation, item = ptr(), ptr()
    ref = ctypes.byref

    def guid(value):
        return ctypes.create_string_buffer(uuid.UUID(value).bytes_le, 16)

    def invoke(obj, slot, *args):
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ptr))).contents
        method = ctypes.WINFUNCTYPE(ctypes.HRESULT, ptr, *map(type, args))(table[slot])
        method(obj, *args)

    ole.CoInitializeEx(None, 2)
    try:
        ole.CoCreateInstance(guid("3ad05575-8857-4850-9277-11b85bdb8e09"), None, 1,
                             guid("947aab5f-0a5c-4c13-b4d6-4bf7836fc9f8"), ref(operation))
        shell.SHCreateItemFromParsingName(str(path), None, guid("43826d1e-e718-42ee-bc55-a1e261c37bfe"), ref(item))
        # IFileOperation.SetOperationFlags: RECYCLEONDELETE, NOERRORUI, NOCONFIRMATION, SILENT.
        invoke(operation, 5, ctypes.c_uint(0x80000 | 0x400 | 0x10 | 4))
        invoke(operation, 18, item, ptr())  # DeleteItem
        invoke(operation, 21)  # PerformOperations
        aborted = ctypes.c_int()
        invoke(operation, 22, ctypes.pointer(aborted))  # GetAnyOperationsAborted
        if aborted.value or path.exists():
            raise OSError("Windows did not recycle the selected item")
    finally:
        for obj in (item, operation):
            if obj:
                invoke(obj, 2)  # Release
        ctypes.WinDLL("ole32").CoUninitialize()
