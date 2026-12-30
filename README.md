# UpdateWatch 1.0.0

Shows which installed apps have updates (through `winget`) and installs the ones you pick. Nothing is installed without a confirmation that lists each app and version.

- **How it works:** a Python localhost-only server (127.0.0.1:8773, env `UPDATEWATCH_PORT`) plus a web UI in a private Edge app window (own profile, extensions/sync/sign-in off). A random per-launch token is required on every change request, strict CSP, text-only DOM building.
- **Data:** `%APPDATA%\UpdateWatch` (settings.json with the ignore list, window profile). Override with `UPDATEWATCH_DATA`.
- **Checking:** runs `winget upgrade` (and `winget list` for the Installed tab). The table is parsed by display-column positions taken from the header and dashed line, not by header words, so any display language, wide (CJK) characters, truncated names, spinner/ANSI noise, footers and the "explicit targeting" second table are handled. Versions like `Unknown`, `< 1.2` and `7.1.9 (48550)` and ids containing spaces are kept.
- **Updating:** Update selected, Update all or per-row Update. The server requires `confirm=true` and only accepts keys (`id|source`) from the last check. It runs `winget upgrade --id X --exact --silent --accept-package-agreements --accept-source-agreements --disable-interactivity [--source S]` one app at a time with live progress. "Stop after current app" never kills an installer.
- **Ignore list:** a whole app, or just one version, kept in settings.json; show-ignored toggle. Check every 6/12/24 h or manually; optional inclusion of apps whose installed version is unknown.
- **If winget is missing:** a clear banner with a button to open the App Installer page in the Store, and Check again.
- **Run:** `UpdateWatch.exe` (add `--no-window` for server only, `--port N`). Build: `build.ps1` (PyInstaller one-file, windowed, icon + version info; edit the venv path at the top).
- **Tests:** `python tests/test_engine.py`, `tests/test_server.py`, `tests/uitest.py` (Playwright), `tests/test_should_exit.py`, `tests/test_single_instance.py`; `tests/test_windows.py` runs read-only against the real winget on Windows.
- **Not code-signed.** SmartScreen may warn.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for how to report bugs, suggest features, and open pull requests. Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## License

MIT, see [LICENSE](LICENSE).
