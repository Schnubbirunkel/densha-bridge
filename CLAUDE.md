# Densha Bridge: notes for working on this repo

- UI source language is German; wrap text in `T("…")` and add the English text to `densha_bridge/en.json`. Check with `python tools/check_i18n.py`.
- `core.py` is platform-neutral; `linux.py` and `windows.py` offer the same functions to `engine.py`.
- Never ask about the start menu. Keep the release file names `Densha_Bridge.AppImage` and `Densha_Bridge.exe` and the config path: the updater replaces the file in place.
- UI changed: run `QT_QPA_PLATFORM=offscreen python tools/make_images.py`.

## Releases (same scheme as the sibling projects, e.g. brass-lantern)

Every change goes straight to `main`, without a pull request, and is a new version:
1. Bump `VERSION` (fix = patch, feature = minor).
2. Write `docs/release-notes/v<VERSION>.md`, German first, then English.
3. Run the tests, commit, push. `.github/workflows/build.yml` builds and publishes the release.
