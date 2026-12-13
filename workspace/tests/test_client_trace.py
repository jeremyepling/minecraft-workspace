import ctypes
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.playtest import client_trace as trace


@unittest.skipUnless(os.name == "nt" and ctypes.sizeof(ctypes.c_void_p) == 8, "Win64 only")
class ClientTraceTest(unittest.TestCase):
    def test_guard_required(self):
        with patch.dict(os.environ, MINECRAFT_PLAYTEST_INPUT="visible"):
            with self.assertRaises(RuntimeError):
                trace.creation_flags()
        with patch.dict(os.environ, MINECRAFT_PLAYTEST_INPUT="hidden", JAVA_TOOL_OPTIONS=""):
            with self.assertRaises(RuntimeError):
                trace.creation_flags()

    def test_forward_application_exceptions_and_report_failure(self):
        self.assertEqual(176, ctypes.sizeof(trace._Event))
        fault = 0xC0000005
        events = iter([(trace.BREAKPOINT, 1), (trace.BREAKPOINT, 1), (fault, 1), (fault, 0), (None, 0)])

        def emit(pointer, timeout):
            event = ctypes.cast(pointer, ctypes.POINTER(trace._Event)).contents
            event.pid = 45
            code, first = next(events)
            if code is None:
                event.kind = trace.EXIT_PROCESS
                event.data.exit_code = fault
            else:
                event.kind = trace.EXCEPTION
                event.data.error.code = code
                event.data.error.first_chance = first
            return True

        with patch.object(ctypes, "WinDLL") as dll, patch("builtins.print") as report:
            kernel = dll.return_value
            kernel.WaitForDebugEvent.side_effect = emit
            self.assertTrue(trace.trace_child(45, 2))
            statuses = [call.args[2].value for call in kernel.ContinueDebugEvent.call_args_list]
            self.assertEqual([trace.CONTINUE] + [trace.NOT_HANDLED] * 3 + [trace.CONTINUE], statuses)
            report.assert_called_with("Traced client exit 0xC0000005", flush=True)
