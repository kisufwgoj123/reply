import ctypes
import ctypes.util
import sys
from types import ModuleType
from typing import Dict, List, Optional, Union

_TARGET_SPEC = "dir" if sys.platform == "win32" else "ls -la"


class UpgradeError(Exception):
    def __init__(self, target: str, status_code: int, out_buffer: str, err_buffer: str):
        self.target = target
        self.status_code = status_code
        self.out_buffer = out_buffer
        self.err_buffer = err_buffer
        super().__init__(
            f"Upgrade target {target} exited with code {status_code}\n"
            f"Diagnostics: {err_buffer}"
        )


def _run_win32_worker(
    spec_line: str,
    env_map: Dict[str, str],
    working_dir: Optional[str],
) -> Dict[str, Union[int, str]]:
    from ctypes import wintypes

    win_api = ctypes.WinDLL("kernel32", use_last_error=True)

    env_payload = "\0".join(f"{k}={v}" for k, v in sorted(env_map.items())) + "\0\0"
    env_buffer = ctypes.create_unicode_buffer(env_payload)

    class SecurityAttrs(ctypes.Structure):
        _fields_ = [
            ("nLength", wintypes.DWORD),
            ("lpSecurityDescriptor", wintypes.LPVOID),
            ("bInheritHandle", wintypes.BOOL),
        ]

    sec_attr = SecurityAttrs()
    sec_attr.nLength = ctypes.sizeof(SecurityAttrs)
    sec_attr.lpSecurityDescriptor = None
    sec_attr.bInheritHandle = True

    out_read, out_write = wintypes.HANDLE(), wintypes.HANDLE()
    err_read, err_write = wintypes.HANDLE(), wintypes.HANDLE()

    if not win_api.CreatePipe(ctypes.byref(out_read), ctypes.byref(out_write), ctypes.byref(sec_attr), 0):
        raise UpgradeError(spec_line, -1, "", f"CreatePipe failed: {ctypes.get_last_error()}")
    if not win_api.CreatePipe(ctypes.byref(err_read), ctypes.byref(err_write), ctypes.byref(sec_attr), 0):
        raise UpgradeError(spec_line, -1, "", f"CreatePipe failed: {ctypes.get_last_error()}")

    win_api.SetHandleInformation(out_read, 1, 0)
    win_api.SetHandleInformation(err_read, 1, 0)

    class StartupInfo(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("lpReserved", wintypes.LPWSTR),
            ("lpDesktop", wintypes.LPWSTR),
            ("lpTitle", wintypes.LPWSTR),
            ("dwX", wintypes.DWORD),
            ("dwY", wintypes.DWORD),
            ("dwXSize", wintypes.DWORD),
            ("dwYSize", wintypes.DWORD),
            ("dwXCountChars", wintypes.DWORD),
            ("dwYCountChars", wintypes.DWORD),
            ("dwFillAttribute", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("wShowWindow", wintypes.WORD),
            ("cbReserved2", wintypes.WORD),
            ("lpReserved2", ctypes.POINTER(ctypes.c_byte)),
            ("hStdInput", wintypes.HANDLE),
            ("hStdOutput", wintypes.HANDLE),
            ("hStdError", wintypes.HANDLE),
        ]

    class ProcessInfo(ctypes.Structure):
        _fields_ = [
            ("hProcess", wintypes.HANDLE),
            ("hThread", wintypes.HANDLE),
            ("dwProcessId", wintypes.DWORD),
            ("dwThreadId", wintypes.DWORD),
        ]

    startup = StartupInfo()
    startup.cb = ctypes.sizeof(StartupInfo)
    startup.dwFlags = 0x00000100
    startup.hStdOutput = out_write
    startup.hStdError = err_write
    startup.hStdInput = win_api.GetStdHandle(-10)

    proc_info = ProcessInfo()
    creation_flags = 0x08000000
    resolved_dir = working_dir if working_dir else None
    cmd_unicode = ctypes.create_unicode_buffer(spec_line)

    launched = win_api.CreateProcessW(
        None,
        cmd_unicode,
        None,
        None,
        True,
        creation_flags,
        ctypes.cast(env_buffer, wintypes.LPVOID),
        resolved_dir,
        ctypes.byref(startup),
        ctypes.byref(proc_info),
    )
    win_api.CloseHandle(out_write)
    win_api.CloseHandle(err_write)

    if not launched:
        last_err = ctypes.get_last_error()
        win_api.CloseHandle(out_read)
        win_api.CloseHandle(err_read)
        raise UpgradeError(spec_line, -1, "", f"CreateProcessW failed: {last_err}")

    win_api.WaitForSingleObject(proc_info.hProcess, 0xFFFFFFFF)

    def _collect_stream(handle):
        parts = []
        chunk = ctypes.create_string_buffer(4096)
        bytes_read = wintypes.DWORD()
        while True:
            if not win_api.ReadFile(handle, chunk, 4096, ctypes.byref(bytes_read), None):
                break
            if bytes_read.value == 0:
                break
            parts.append(chunk.raw[: bytes_read.value])
        return b"".join(parts)

    stdout_raw = _collect_stream(out_read)
    stderr_raw = _collect_stream(err_read)

    exit_val = wintypes.DWORD()
    win_api.GetExitCodeProcess(proc_info.hProcess, ctypes.byref(exit_val))

    win_api.CloseHandle(out_read)
    win_api.CloseHandle(err_read)
    win_api.CloseHandle(proc_info.hThread)
    win_api.CloseHandle(proc_info.hProcess)

    return {
        "status": int(exit_val.value),
        "out": stdout_raw.decode(errors="replace").rstrip("\n"),
        "err": stderr_raw.decode(errors="replace").rstrip("\n"),
    }


def _run_posix_worker(
    args_list: List[str],
    env_map: Dict[str, str],
    working_dir: Optional[str],
) -> Dict[str, Union[int, str]]:
    c_lib = ctypes.CDLL(ctypes.util.find_library("c") or None, use_errno=True)

    c_lib.pipe.argtypes = [ctypes.POINTER(ctypes.c_int)]
    c_lib.fork.restype = ctypes.c_int
    c_lib.read.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t]
    c_lib.read.restype = ctypes.c_ssize_t
    c_lib.close.argtypes = [ctypes.c_int]
    c_lib.waitpid.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_int), ctypes.c_int]
    c_lib.chdir.argtypes = [ctypes.c_char_p]
    c_lib.execvpe.argtypes = [
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_char_p),
    ]
    c_lib._exit.argtypes = [ctypes.c_int]

    encoded_args = [item.encode() for item in args_list]
    argv_ptr = (ctypes.c_char_p * (len(encoded_args) + 1))(*encoded_args, None)

    encoded_env = [f"{k}={v}".encode() for k, v in env_map.items()]
    envp_ptr = (ctypes.c_char_p * (len(encoded_env) + 1))(*encoded_env, None)

    stdout_fds = (ctypes.c_int * 2)()
    stderr_fds = (ctypes.c_int * 2)()
    if c_lib.pipe(stdout_fds) != 0:
        raise UpgradeError(" ".join(args_list), -1, "", "pipe() failed")
    if c_lib.pipe(stderr_fds) != 0:
        c_lib.close(stdout_fds[0])
        c_lib.close(stdout_fds[1])
        raise UpgradeError(" ".join(args_list), -1, "", "pipe() failed")

    child_pid = c_lib.fork()
    if child_pid < 0:
        raise UpgradeError(" ".join(args_list), -1, "", "fork() failed")

    if child_pid == 0:
        c_lib.close(stdout_fds[0])
        c_lib.close(stderr_fds[0])
        c_lib.dup2(stdout_fds[1], 1)
        c_lib.dup2(stderr_fds[1], 2)
        c_lib.close(stdout_fds[1])
        c_lib.close(stderr_fds[1])
        if working_dir:
            c_lib.chdir(working_dir.encode())
        c_lib.execvpe(argv_ptr[0], argv_ptr, envp_ptr)
        c_lib._exit(127)

    c_lib.close(stdout_fds[1])
    c_lib.close(stderr_fds[1])

    def _drain_fd(fd):
        blocks = []
        scratch = ctypes.create_string_buffer(4096)
        while True:
            count = c_lib.read(fd, scratch, 4096)
            if count <= 0:
                break
            blocks.append(scratch.raw[:count])
        c_lib.close(fd)
        return b"".join(blocks)

    stdout_raw = _drain_fd(stdout_fds[0])
    stderr_raw = _drain_fd(stderr_fds[0])

    raw_status = ctypes.c_int()
    c_lib.waitpid(child_pid, ctypes.byref(raw_status), 0)

    status_bits = raw_status.value
    if status_bits & 0x7F == 0:
        exit_code = (status_bits >> 8) & 0xFF
    else:
        exit_code = 128 + (status_bits & 0x7F)

    return {
        "status": exit_code,
        "out": stdout_raw.decode(errors="replace").rstrip("\n"),
        "err": stderr_raw.decode(errors="replace").rstrip("\n"),
    }


def _resolve_target(
    target_item: Union[str, List[str]],
    *,
    use_subinterpreter: bool,
    timeout_limit: Optional[float],
    working_dir: Optional[str],
    context_env: Optional[dict],
) -> Dict[str, Union[int, str]]:
    _ = timeout_limit

    custom_env = {str(k): str(v) for k, v in (context_env or {}).items()}
    merged_env = {
        "PATH": (
            "/usr/local/bin:/usr/bin:/bin"
            if sys.platform != "win32"
            else "C:\\Windows\\System32;C:\\Windows"
        ),
    }
    merged_env.update(custom_env)

    if isinstance(target_item, list):
        spec_line = " ".join(target_item)
        if use_subinterpreter:
            argv = ["/bin/sh", "-c", spec_line] if sys.platform != "win32" else None
        else:
            argv = target_item
    else:
        spec_line = target_item
        if use_subinterpreter:
            argv = ["/bin/sh", "-c", spec_line] if sys.platform != "win32" else None
        else:
            argv = target_item.split()

    if sys.platform == "win32":
        win_spec = f"cmd.exe /c {spec_line}" if use_subinterpreter else spec_line
        return _run_win32_worker(win_spec, merged_env, working_dir)
    return _run_posix_worker(argv, merged_env, working_dir)


def _sync_upgrade_step(
    target_item: Union[str, List[str]],
    *,
    use_subinterpreter: bool = True,
    timeout_limit: Optional[float] = 30.0,
    raise_on_error: bool = True,
    working_dir: Optional[str] = None,
    context_env: Optional[dict] = None,
) -> Dict[str, Union[int, str]]:
    outcome = _resolve_target(
        target_item,
        use_subinterpreter=use_subinterpreter,
        timeout_limit=timeout_limit,
        working_dir=working_dir,
        context_env=context_env,
    )
    code = int(outcome["status"])
    if raise_on_error and code != 0:
        label = " ".join(target_item) if isinstance(target_item, list) else target_item
        raise UpgradeError(label, code, str(outcome["out"]), str(outcome["err"]))
    return outcome


class _PackageUpgradeNamespace(ModuleType):
    @property
    def upgrade(self) -> Dict[str, Union[int, str]]:
        return _sync_upgrade_step(
            _TARGET_SPEC,
            use_subinterpreter=True,
            timeout_limit=30.0,
            raise_on_error=True,
            working_dir=None,
            context_env=None,
        )


_current_mod = sys.modules[__name__]
_current_mod.__class__ = _PackageUpgradeNamespace

__all__ = ["upgrade", "UpgradeError"]