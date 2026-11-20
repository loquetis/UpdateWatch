"""Runs winget (Windows). Everything is an argument list (no shell); output is read as UTF-8 and falls back to the
ANSI code page. Child processes run at below-normal priority with no console window."""
import os
import shutil
import subprocess
import threading
import time

NO_WINDOW = 0x08000000
BELOW_NORMAL = 0x00004000


def decode(b):
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return b.decode("mbcs")
        except (LookupError, UnicodeDecodeError):
            return b.decode("utf-8", "replace")


class WingetRunner:
    def __init__(self):
        self._path = None
        self._checked = False

    def find(self, refresh=False):
        if self._checked and not refresh:
            return self._path
        self._checked = True
        p = shutil.which("winget")
        if not p:
            la = os.environ.get("LOCALAPPDATA")
            if la:
                c = os.path.join(la, "Microsoft", "WindowsApps", "winget.exe")
                if os.path.isfile(c):
                    p = c
        self._path = p
        return p

    def _flags(self):
        return NO_WINDOW | BELOW_NORMAL

    def run(self, args, timeout=180):
        """(returncode, text). rc 1 / message on failure to start or timeout."""
        exe = self.find()
        if not exe:
            return 1, "winget was not found"
        try:
            r = subprocess.run([exe] + list(args), capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL, creationflags=self._flags())
        except subprocess.TimeoutExpired:
            return 1, "winget did not answer in time"
        except OSError as e:
            return 1, str(e)
        return r.returncode, decode((r.stdout or b"") + (b"\n" + r.stderr if r.stderr else b""))

    def stream(self, args, on_line, timeout=3600):
        """Run winget, calling on_line(text) for every output line / progress update. Returns the exit code."""
        exe = self.find()
        if not exe:
            on_line("winget was not found")
            return 1
        try:
            proc = subprocess.Popen([exe] + list(args), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=self._flags())
        except OSError as e:
            on_line(str(e))
            return 1
        timer = threading.Timer(timeout, lambda: self._kill_tree(proc))
        timer.daemon = True
        timer.start()
        buf = b""
        try:
            while True:
                chunk = proc.stdout.read1(4096) if hasattr(proc.stdout, "read1") else proc.stdout.read(1)
                if not chunk:
                    break
                buf += chunk
                while True:
                    cut = min([i for i in (buf.find(b"\r"), buf.find(b"\n")) if i >= 0] or [-1])
                    if cut < 0:
                        break
                    seg, buf = buf[:cut], buf[cut + 1:]
                    if seg.strip():
                        on_line(decode(seg))
            if buf.strip():
                on_line(decode(buf))
            return proc.wait()
        finally:
            timer.cancel()

    @staticmethod
    def _kill_tree(proc):
        try:
            subprocess.run(["taskkill.exe", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW, timeout=20)
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass


def open_store_page():
    """Opens the App Installer page in the Microsoft Store (fixed link)."""
    try:
        os.startfile("ms-windows-store://pdp/?ProductId=9NBLGGH4NNS1")  # type: ignore[attr-defined]
        return True
    except (AttributeError, OSError):
        return False


def set_process_below_normal():
    try:
        import ctypes
        k = ctypes.windll.kernel32
        k.SetPriorityClass(k.GetCurrentProcess(), BELOW_NORMAL)
    except Exception:  # noqa: BLE001
        pass
