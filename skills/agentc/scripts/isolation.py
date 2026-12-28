"""Single-process Linux worker for trusted, disposable, credential-free worktrees."""

import ctypes as C
import errno
import math
import os
import platform
import resource
import subprocess
import sys
import time
from pathlib import Path


def _checked(result):
    if result < 0:
        raise OSError("worker isolation unavailable")
    return result


def _filesystem():
    # Linux Landlock ABI 3 covers truncation as well as read/write and rename.
    if platform.machine() not in ("x86_64", "aarch64"):
        raise OSError("unsupported architecture")
    libc = C.CDLL(None)
    create, add, restrict = 444, 445, 446
    if _checked(libc.syscall(create, 0, 0, 1)) < 3:
        raise OSError("Landlock ABI 3 required")
    rights = C.c_uint64((1 << 15) - 1)
    rules = _checked(libc.syscall(create, C.byref(rights), 8, 0))

    class Beneath(C.Structure):
        _pack_ = 1
        _fields_ = [("access", C.c_uint64), ("parent", C.c_int)]

    def allow(path, access):
        fd = os.open(path, os.O_PATH)
        try:
            _checked(libc.syscall(add, rules, 1, C.byref(Beneath(access, fd)), 0))
        finally:
            os.close(fd)

    try:
        # Read and execute system binaries and libraries. No home, /proc or devices.
        for path in {
            Path(p).resolve()
            for p in ("/bin", "/usr/bin", "/lib", "/lib64", "/usr/lib")
        }:
            if path.exists():
                allow(path, 0b1101)
        allow(".", rights.value)
        _checked(libc.prctl(38, 1, 0, 0, 0))  # PR_SET_NO_NEW_PRIVS
        _checked(libc.syscall(restrict, rules, 0))
    finally:
        os.close(rules)


def _syscalls():
    # Default-deny. No sockets, io_uring, process creation, ptrace or IPC.
    lib = C.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = C.c_void_p
    ctx = C.c_void_p(lib.seccomp_init(0x00050000 | errno.EPERM))
    if not ctx:
        raise OSError("cannot initialize seccomp")
    calls = """
        read write readv writev pread64 pwrite64 close open openat lseek
        stat lstat fstat newfstatat statx access faccessat faccessat2
        getdents64 readlink readlinkat getcwd chdir fchdir rename renameat
        renameat2 unlink unlinkat mkdir mkdirat rmdir truncate ftruncate
        dup dup2 dup3 fcntl fsync fdatasync umask
        brk mmap mprotect munmap mremap madvise arch_prctl
        rt_sigaction rt_sigprocmask rt_sigreturn sigaltstack
        getpid getppid gettid getuid geteuid getgid getegid getgroups
        getrandom clock_gettime clock_nanosleep nanosleep gettimeofday
        futex set_tid_address set_robust_list rseq sched_getaffinity
        getrlimit uname sysinfo execve exit exit_group
    """
    for name in calls.split():
        nr = lib.seccomp_syscall_resolve_name(name.encode())
        if nr >= 0:
            _checked(lib.seccomp_rule_add(ctx, 0x7FFF0000, nr, 0))
    # Python checks for terminals before opening a script.
    ioctl = lib.seccomp_syscall_resolve_name(b"ioctl")
    _checked(lib.seccomp_rule_add(ctx, 0x00050000 | errno.ENOTTY, ioctl, 0))
    _checked(lib.seccomp_load(ctx))


def _command(root, argv):
    launcher = str(Path(__file__).resolve())
    python = ["/usr/bin/python3", "-I", "-S"]
    if (platform.machine() in ("x86_64", "aarch64")
            and C.CDLL(None).syscall(444, 0, 0, 1) >= 3):
        return [*python, launcher, str(os.getpid()), *argv]
    # On kernels without Landlock, give the worker a private mount namespace.
    # Keep the system interpreter and libraries read-only. No /proc, devices,
    # other projects, operator configuration or inherited network are mounted.
    if not Path("/usr/bin/bwrap").is_file():
        raise OSError("Landlock ABI 3 or bubblewrap required")
    command = ["/usr/bin/bwrap", "--unshare-all", "--die-with-parent",
               "--cap-drop", "ALL", "--clearenv", "--setenv", "PATH", "/usr/bin:/bin",
               "--setenv", "HOME", "/work", "--setenv", "TMPDIR", "/work"]
    for path in ("/usr/bin", "/usr/lib", "/usr/lib64", "/bin", "/lib", "/lib64"):
        if Path(path).is_symlink():
            command.extend(["--symlink", os.readlink(path), path])
        elif Path(path).is_dir():
            command.extend(["--ro-bind", path, path])
    return [*command, "--ro-bind", launcher, "/launcher.py",
            "--bind", str(root), "/work", "--chdir", "/work", "--remount-ro", "/",
            "--", *python, "/launcher.py", "namespace", *argv]


def _launch():
    # Terminate this single-process worker if the coordinator dies mid-job.
    _checked(C.CDLL(None).prctl(1, 9, 0, 0, 0))  # PR_SET_PDEATHSIG, SIGKILL
    if sys.argv[1] != "namespace" and os.getppid() != int(sys.argv[1]):
        raise OSError("Coordinator disconnected")
    for kind, limit in (
        (resource.RLIMIT_AS, 512 << 20),
        (resource.RLIMIT_FSIZE, 16 << 20),
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_NOFILE, 64),
    ):
        resource.setrlimit(kind, (limit, limit))
    if sys.argv[1] != "namespace":
        _filesystem()
    _checked(C.CDLL(None).prctl(38, 1, 0, 0, 0))
    _syscalls()
    os.execvp(sys.argv[2], sys.argv[2:])


def run(workspace, argv, timeout=10, stop=None):
    """Discard worker streams. Only the coordinator creates the outcome report."""
    root = Path(workspace).resolve(strict=True)
    if not argv or isinstance(argv, str) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Expected a command and a positive deadline")
    if (
        not root.is_dir()
        or root == Path("/")
        or Path(__file__).resolve().is_relative_to(root)
    ):
        raise ValueError("Expected a dedicated worktree")
    for path in root.rglob("*"):
        if (
            not path.is_symlink()
            and not path.is_dir()
            and (not path.is_file() or path.stat().st_nlink != 1)
        ):
            raise ValueError("Worktree contains a special file or hard link")
    start = time.monotonic()
    with subprocess.Popen(
        _command(root, argv),
        cwd=root,
        env={"PATH": "/usr/bin:/bin", "HOME": str(root), "TMPDIR": str(root)},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    ) as proc:
        code = None
        try:
            while True:
                if stop and stop():
                    status = "stopped"
                    break
                remaining = timeout - (time.monotonic() - start)
                if remaining <= 0:
                    status = "timeout"
                    break
                try:
                    code = proc.wait(timeout=min(0.1, remaining))
                    status = "passed" if code == 0 else "failed"
                    break
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if code is None:
                proc.kill()
    return {"status": status, "returncode": code, "elapsed": time.monotonic() - start}


if __name__ == "__main__":
    try:
        _launch()
    except OSError:
        sys.exit(125)  # Reserved for launcher failures.
