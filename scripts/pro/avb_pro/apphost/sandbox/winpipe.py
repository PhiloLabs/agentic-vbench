"""winpipe.py -- one-direction Windows named pipes with an explicit DACL (ctypes, stdlib only). Runner side of the sandbox.

Every pipe is single-instance, created with FILE_FLAG_FIRST_PIPE_INSTANCE (fails if the name already exists, so the agent cannot
squat a name before the runner), and one-direction (a synchronous handle serialises reads and writes, so a duplex channel is two
pipes). Clients just open(r'\\\\.\\pipe\\NAME', 'rb'/'wb', buffering=0)."""
import ctypes, msvcrt, os
from ctypes import wintypes as W

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
adv = ctypes.WinDLL("advapi32", use_last_error=True)
PIPE_ACCESS_INBOUND, PIPE_ACCESS_OUTBOUND = 1, 2
FILE_FLAG_FIRST_PIPE_INSTANCE = 0x00080000
PIPE_TYPE_BYTE, PIPE_WAIT, PIPE_REJECT_REMOTE = 0, 0, 8
INVALID = W.HANDLE(-1).value
ERROR_PIPE_CONNECTED = 535


class SA(ctypes.Structure):
    _fields_ = [("nLength", W.DWORD), ("lpSecurityDescriptor", W.LPVOID), ("bInheritHandle", W.BOOL)]


k32.CreateNamedPipeW.restype = W.HANDLE
k32.CreateNamedPipeW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, W.DWORD, W.DWORD, W.DWORD, W.DWORD, ctypes.POINTER(SA)]
k32.ConnectNamedPipe.argtypes = [W.HANDLE, W.LPVOID]
k32.DisconnectNamedPipe.argtypes = [W.HANDLE]
k32.CloseHandle.argtypes = [W.HANDLE]
k32.GetNamedPipeClientProcessId.argtypes = [W.HANDLE, ctypes.POINTER(W.ULONG)]
adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [W.LPCWSTR, W.DWORD, ctypes.POINTER(W.LPVOID), W.LPVOID]


def _sa(sddl):
    sd = W.LPVOID()
    if not adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(sd), None):
        raise OSError(ctypes.get_last_error(), "bad SDDL " + sddl)
    sa = SA(ctypes.sizeof(SA), sd, False)
    return sa


def sddl_for(*sids):
    """owner-only pipes: SYSTEM + Administrators full, each given SID read/write"""
    return "D:P(A;;GA;;;SY)(A;;GA;;;BA)" + "".join(f"(A;;GRGW;;;{s})" for s in sids)


class Pipe:
    """server end; direction 'in' (we read what the client writes) or 'out' (we write, the client reads)"""

    def __init__(self, name, direction, sddl):
        self.name = r"\\.\pipe" + "\\" + name
        self.sa = _sa(sddl)
        acc = (PIPE_ACCESS_INBOUND if direction == "in" else PIPE_ACCESS_OUTBOUND) | FILE_FLAG_FIRST_PIPE_INSTANCE
        h = k32.CreateNamedPipeW(self.name, acc, PIPE_TYPE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE, 1, 1 << 16, 1 << 16, 0, ctypes.byref(self.sa))
        if h == INVALID or h is None:
            raise OSError(ctypes.get_last_error(), f"CreateNamedPipe {self.name}")
        self.h = h; self.dir = direction; self.f = None

    def accept(self):
        """block until a client connects; returns a file object (rb / wb, unbuffered) and the client pid"""
        if not k32.ConnectNamedPipe(self.h, None) and ctypes.get_last_error() != ERROR_PIPE_CONNECTED:
            raise OSError(ctypes.get_last_error(), "ConnectNamedPipe")
        pid = W.ULONG(0); k32.GetNamedPipeClientProcessId(self.h, ctypes.byref(pid))
        fd = msvcrt.open_osfhandle(self.h, os.O_RDONLY if self.dir == "in" else os.O_WRONLY)
        self.f = os.fdopen(fd, "rb" if self.dir == "in" else "wb", buffering=0)
        return self.f, pid.value

    def close(self):
        try:
            if self.f:
                self.f.close()
            else:
                k32.CloseHandle(self.h)
        except OSError:
            pass


def client_pid_user(pid):
    """DOMAIN\\user that owns pid (for logs / sanity checks), '' if unknown"""
    import subprocess
    try:
        o = subprocess.run(["powershell", "-NoProfile", "-c", f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}' | Invoke-CimMethod -MethodName GetOwner) | % {{ $_.Domain + '\\' + $_.User }}"],
                           capture_output=True, text=True, timeout=30).stdout.strip()
        return o
    except Exception:
        return ""
