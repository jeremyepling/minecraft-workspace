"""Optional Win64 event tracing for a single private ScriptedClient child.

Some OpenGL test launches exit with 0xC0000005 before HotSpot can log a
failure. Running under the Windows debug event loop changes startup timing.
Forward every application exception to the JVM and preserve its exit code.
"""
import ctypes as ct
import os
import time

DEBUG_ONLY_THIS_PROCESS = 2
EXCEPTION, CREATE_PROCESS, EXIT_PROCESS, LOAD_DLL = 1, 3, 5, 6
BREAKPOINT = 0x80000003
CONTINUE, NOT_HANDLED = 0x10002, 0x80010001


class _Exception(ct.Structure):
    _fields_ = [("code", ct.c_uint32), ("flags", ct.c_uint32),
                ("record", ct.c_void_p), ("address", ct.c_void_p),
                ("count", ct.c_uint32), ("parameters", ct.c_size_t * 15),
                ("first_chance", ct.c_uint32)]


class _Payload(ct.Union):
    _fields_ = [("error", _Exception), ("file", ct.c_void_p), ("exit_code", ct.c_uint32)]


class _Event(ct.Structure):
    _fields_ = [("kind", ct.c_uint32), ("pid", ct.c_uint32),
                ("tid", ct.c_uint32), ("data", _Payload)]


def creation_flags():
    if os.name != "nt" or ct.sizeof(ct.c_void_p) != 8:
        raise RuntimeError("Client tracing requires 64-bit Windows")
    if (os.environ.get("MINECRAFT_PLAYTEST_INPUT") != "hidden"
            or "mouse.jar=hidden" not in os.environ.get("JAVA_TOOL_OPTIONS", "")):
        raise RuntimeError("Use Invoke-MinecraftCheck -Kind ScriptedClient")
    return DEBUG_ONLY_THIS_PROCESS


def trace_child(pid, timeout):
    """Call on the launching thread immediately after CreateProcessW.

    Return False on timeout so the fixture can terminate its own child.
    The caller still checks process exit, guard, evidence and assertions.
    """
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    event = _Event()
    deadline = time.monotonic() + timeout
    loader_break = True
    while time.monotonic() < deadline:
        if not kernel.WaitForDebugEvent(ct.byref(event), 250):
            if ct.get_last_error() == 121:  # ERROR_SEM_TIMEOUT
                continue
            raise ct.WinError(ct.get_last_error())
        status = CONTINUE
        if event.kind in (CREATE_PROCESS, LOAD_DLL) and event.data.file:
            kernel.CloseHandle(ct.c_void_p(event.data.file))
        if event.kind == EXCEPTION:
            error = event.data.error
            if loader_break and error.first_chance and error.code == BREAKPOINT:
                loader_break = False  # Windows initial loader breakpoint
            else:
                status = NOT_HANDLED
                if not error.first_chance:
                    print(f"Unhandled client exception 0x{error.code:08X} on thread {event.tid}", flush=True)
        if not kernel.ContinueDebugEvent(event.pid, event.tid, ct.c_uint32(status)):
            raise ct.WinError(ct.get_last_error())
        if event.pid != pid:
            raise RuntimeError("Unexpected process in private client trace")
        if event.kind == EXIT_PROCESS:
            print(f"Traced client exit 0x{event.data.exit_code:08X}", flush=True)
            return True
    return False
