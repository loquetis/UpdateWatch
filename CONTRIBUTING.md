# Contributing to UpdateWatch

Thanks for helping improve UpdateWatch. By participating, you agree to follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Report a bug or suggest a feature

Open a [GitHub issue](https://github.com/loquetis/UpdateWatch/issues). Use the bug report or feature request form when you can.

- **Bugs:** include the UpdateWatch version, Windows version, steps to reproduce, what you expected, what happened, and any logs or screenshots. The app log is `%APPDATA%\UpdateWatch\updatewatch.log` (or under `UPDATEWATCH_DATA` if you set that).
- **Features:** describe the problem and the change you want.

Please do **not** open a public issue for a security problem. Follow [SECURITY.md](SECURITY.md) instead.

## Development workflow

1. Fork [loquetis/UpdateWatch](https://github.com/loquetis/UpdateWatch) and clone your fork.
2. Create a branch from `main` for your change.
3. Make the change and run the tests below.
4. Push the branch to your fork and open a pull request against `main`.
5. Fill in the pull request template: summary, related issue, type of change, and testing done.

## Run, build, and test

UpdateWatch is a Windows app. It needs Python 3 and, for real update checks, `winget` (App Installer). The app itself uses only the Python standard library.

**Run from source** (from the repository root):

```text
python launcher.py
python launcher.py --no-window
python launcher.py --port 8773
```

The packaged app is `UpdateWatch.exe` with the same flags. The server listens on `127.0.0.1:8773` unless you set `UPDATEWATCH_PORT` or pass `--port`.

**Build** `dist\UpdateWatch.exe` on Windows (PyInstaller one-file, windowed). `build.ps1` uses a local venv path at the top of the script; edit that path if needed:

```text
powershell -File build.ps1
```

You can also install the build dependency and run PyInstaller yourself:

```text
pip install -r requirements.txt
pyinstaller --noconfirm --clean --distpath dist --workpath build UpdateWatch.spec
```

**Tests** (from the repository root):

```text
python tests/test_engine.py
python tests/test_server.py
python tests/test_should_exit.py
python tests/test_single_instance.py
python tests/uitest.py
python tests/test_windows.py
```

- `test_engine.py`, `test_server.py`, `test_should_exit.py`, and `test_single_instance.py` run on any OS.
- `uitest.py` needs Playwright (`pip install playwright`) and a Chromium/Chrome browser. The script launches `/usr/bin/google-chrome`.
- `test_windows.py` is Windows-only and read-only against the real `winget`.

## Coding style

Match the file you are editing. Keep these project rules:

- The HTTP server stays localhost-only. Every change request must send the per-launch token.
- Build page content with the text-only DOM helpers (`Kit.el`). Do not use `innerHTML`.
- The browser sends update keys from the last check, never raw `winget` arguments. Installs still require confirmation.
