# Build Pitch Notes on Windows

Use 64-bit Python 3.13 to match the release build.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller==6.17.0
.\.venv\Scripts\python.exe app.pyw
```

To build the distributable EXE, run:

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean 'Pitchiluxe Sticky Notes.spec'
```

Compile `installer.iss` with Inno Setup 6. The resulting installer is `Output/PitchNotesSetup.exe`. To publish a new version, update `AppVersion` and run **Publish Pitch Notes for Windows** from GitHub Actions on the desired source revision.

The site uses plain HTML and CSS. Open `index.html` or serve the repository root with any static HTTP server.
