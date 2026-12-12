# RPS Deployment Guide

This guide explains how to build and deploy the Results Processing System (RPS) as a standalone Windows executable.

---

## Quick Start (For Users)

### System Requirements
- **Operating System**: Windows 10 (build 19041+) or Windows 11
- **Architecture**: 64-bit (x64)
- **RAM**: 4GB minimum, 8GB recommended
- **Storage**: 500MB for application + space for project databases

### Installation
1. Download the latest RPS release (ZIP file)
2. Extract the ZIP file to a folder on your computer (e.g., `C:\Programs\RPS\`)
3. Navigate to the extracted folder
4. Double-click `RPS.exe` to launch the application

**Note**: No installation required. The program folder holds code only; project data
lives in the data folder below, so replacing the program folder keeps every project.

### Data folder
- Projects are stored in `Documents\RPS` (`catalog.db` and `projects\<slug>\`), or in the
  folder named by the `RPS_DATA_DIR` environment variable (an absolute path), which wins.
- RPS refuses to start in `Documents` when OneDrive syncs it, because syncing open project
  databases can corrupt them: set `RPS_DATA_DIR` to a local folder instead.
- Settings and logs are machine-local, in `%LOCALAPPDATA%\RPS`.

### Moving a project to another machine
A project is its folder, `projects\<slug>\`, holding `<slug>.db`; the catalog stays
behind ([ADR-0001](adr/0001-portable-project-data.md)).
1. On the sending machine, close RPS (or any window that has the project open), so the
   folder holds no `<slug>.db-journal` or `-wal` file.
2. Copy the folder (SSH/`rsync`, `scp` or a share) into a staging folder on the receiving
   machine, not into its `projects\`; never with `--delete`, never over an existing folder.
3. Check the copy (file hash, or open it read-only), then move it to
   `<data root>\projects\<slug>\`. The folder name must stay the slug.
4. Start RPS: the project shows as "Not registered". Click Register. A card that names a
   reason (name clash, missing or damaged database) is not registered until it is fixed.

### Reproducing a result
Manage Results → History lists every recorded import of a result set: source file names
and SHA-256, load cases, outcome, RPS version and commit, uncommitted changes, lock hash
and environment check. Results imported before RPS recorded this say "Not recorded".
1. Use an import whose code is a commit without uncommitted changes and whose environment
   matches the lock; otherwise the code that produced it cannot be checked out.
2. Check out that commit; with Python 3.11.3 run `pipenv sync --dev` and `pipenv verify`.
3. Find the source workbooks by their SHA-256.
4. Import them into a disposable project with the same choices (load cases, families,
   foundation joints: these are not recorded), and compare.

### First Launch
On first launch, RPS will:
- Create the data folder and initialize the project catalog database
- Show the main project management window

---

## Building from Source (For Developers)

### Prerequisites
- **Python**: 3.11.x (3.11+ supported)
- **Pipenv**: For dependency management
- **Git**: For version control (optional)

### Build Steps

#### Option 1: Using the Build Script (Recommended)
```batch
# Clone or navigate to the project directory
cd C:\SoftDev\RPS

# Run the automated build script
build.bat
```

The script will (stopping at the first failure):
1. Clean previous builds (`build\`, `dist\`)
2. Install exactly the locked dependencies (`pipenv sync --dev`)
3. Build the executable with PyInstaller (`pyinstaller --clean RPS.spec`) and check that
   `dist\RPS\RPS.exe` exists
4. Smoke-test the frozen build: `dist\RPS\pyproject.toml` and `dist\RPS\build-identity.json`
   must exist, and
   `RPS.exe --verify-icons build\icon-verification` must exit 0 and write
   `build\icon-verification\verification.json` (it renders every bundled icon without opening a
   database)
5. Create a timestamped ZIP package

**Output**:
- Executable: `dist\RPS\RPS.exe`
- Distribution ZIP: `dist\RPS_Build_YYYYMMDD_HHMM.zip`

#### Option 2: Manual Build
```batch
# Install exactly the locked dependencies
pipenv sync --dev

# Clean previous builds (optional)
rmdir /s /q build dist

# Build with PyInstaller
pipenv run python -m PyInstaller --clean RPS.spec

# The executable will be in dist\RPS\RPS.exe; smoke-test it as build.bat step 4 does.
# RPS.spec refuses to finish unless the environment matches Pipfile.lock, and writes
# dist\RPS\build-identity.json (the commit, dirty state and lock hash results record).
start "" /wait dist\RPS\RPS.exe --verify-icons build\icon-verification
```

### Build Configuration

The build process is controlled by `RPS.spec`. Key configurations:

**Included Resources**:
- `resources/` - Application icons and assets
- `pyproject.toml` - copied beside `RPS.exe` after the build; exchange receipts read the
  producer version from it

Alembic is a dev tool and is not bundled: the application creates its databases from the
models (`create_all`).

**Hidden Imports** (required for PyInstaller):
- SQLAlchemy dialects (sqlite)
- PyQt6 modules (QtPrintSupport, sip)
- Pandas/NumPy internals

**Excluded Modules** (to reduce size):
- matplotlib, IPython, jupyter, tkinter, PIL

**Executable Settings**:
- **Name**: RPS.exe
- **Console**: Disabled (windowed application)
- **UPX Compression**: Enabled
- **Icon**: `resources/icons/RPS.ico`

---

## Distribution

### Creating a Release Package

**Automated** (via build.bat):
```batch
build.bat
# Creates dist\RPS_Build_YYYYMMDD_HHMM.zip
```

**Manual**:
```batch
# Compress the entire RPS folder
powershell -command "Compress-Archive -Path 'dist\RPS\*' -DestinationPath 'RPS_v<version>.zip'"
```

### Package Contents
```
RPS/
├── RPS.exe                  # Main executable (18MB)
├── pyproject.toml           # Version read by exchange receipts
└── _internal/               # Dependencies and libraries
    ├── resources/           # Icons and assets
    ├── *.pyd                # Python extension modules
    ├── *.dll                # PyQt6, NumPy, Pandas libraries
    └── base_library.zip     # Python standard library
```

**Total Size**: ~200-300MB (compressed: ~100-150MB)

### Distribution Methods

#### 1. GitHub Releases (Recommended)
```bash
# Tag the release (version from pyproject.toml)
git tag v<version>
git push origin v<version>

# Upload ZIP file to GitHub Releases
# Add release notes from internal tracker or PR description
```

#### 2. Network Share (Enterprise)
```
\\fileserver\software\RPS\
├── v<version>\
│   └── RPS_v<version>.zip
├── latest\              # Symlink to current version
└── README.txt
```

#### 3. Cloud Storage
- Upload to Azure Blob Storage / AWS S3
- Generate shareable download link
- Set appropriate access permissions

---

## Deployment Checklist

### Pre-Deployment
- [ ] Update version number in `pyproject.toml`
- [ ] Capture release notes in internal tracker or PR description
- [ ] Run full test suite: `pipenv run pytest tests/`
- [ ] Test application on clean dev machine

### Build
- [ ] Run build script: `build.bat` (cleans, installs, builds and smoke-tests the frozen build)
- [ ] Verify executable launches: `dist\RPS\RPS.exe`
- [ ] Test core functionality:
  - [ ] Create new project
  - [ ] Import Excel file
  - [ ] View results (table + plot)
  - [ ] Close and reopen project

### Post-Build
- [ ] Generate SHA256 checksum
- [ ] Create distribution ZIP
- [ ] Write release notes
- [ ] Upload to distribution platform
- [ ] Notify users of new release

---

## Troubleshooting

### Build Issues

**Error: "pyinstaller not found"**
```batch
pipenv sync --dev
# Installs the locked dev packages, PyInstaller included
```

**Error: "Icon verification failed"** (build.bat step 4)
- Read `build\icon-verification\verification.json` for the failing icons
- Check that `resources/` is bundled (`datas` in `RPS.spec`)

**Error: "ModuleNotFoundError" during build**
- Check `hiddenimports` in `RPS.spec`
- Add missing module to the list
- Rebuild

**Build succeeds but .exe crashes**
- Check `build\RPS\warn-RPS.txt` for warnings
- Run in console mode to see error messages:
  - Change `console=False` to `console=True` in `RPS.spec`
  - Rebuild and check console output

### Deployment Issues

**"Windows protected your PC" warning**
- This is normal for unsigned executables
- Click "More info" → "Run anyway"
- For enterprise: Code-sign the executable

**Application won't start**
- Verify Windows 10/11 (64-bit)
- Check antivirus hasn't quarantined files
- Ensure entire `RPS/` folder is extracted (not just .exe)

**Database errors on launch**
- RPS will auto-create databases
- Verify the user can write to the data folder (`Documents\RPS` or `RPS_DATA_DIR`); the
  error dialog names the folder and the reason

**Missing DLLs**
- Ensure `_internal/` folder is present next to RPS.exe
- Don't move .exe outside its folder

---

## File Structure

### Source
```
RPS/
├── src/                     # Application source code
├── alembic/                 # Database migrations
├── resources/               # Icons and assets
├── RPS.spec                 # PyInstaller configuration
└── build.bat                # Build script
```

### Build Output
```
dist/
├── RPS/                     # Distributable application
│   ├── RPS.exe              # Main executable
│   └── _internal/           # Dependencies
└── RPS_Build_*.zip          # Distribution package
```

---

## Advanced Topics

### Customizing the Build

**Change executable name**:
Edit the `name=` argument of `EXE(...)` in `RPS.spec` (and of `COLLECT(...)`, which names
the `dist\` folder; build.bat expects `dist\RPS\RPS.exe`):
```python
name='RPS',  # Change to desired name
```

**Enable console window** (for debugging):
Edit the `console=` argument of `EXE(...)` in `RPS.spec`:
```python
console=True,  # Shows console output
```

**Change the application icon**:
The `icon=` argument of `EXE(...)` points at `resources/icons/RPS.ico`; see
`resources/icons/README.md` for how the multi-size icon is built.

**Reduce file size**:
- Remove unused dependencies from `Pipfile`
- Add more modules to `excludes` in `RPS.spec`
- Disable UPX compression (paradoxically can be smaller)

### Code Signing (Optional)

For enterprise deployment, sign the executable with the Windows SDK `signtool`. Keep the
certificate in the Windows certificate store (import the `.pfx` once, interactively) and select
it by thumbprint, so no password appears on a command line or in a script:
```batch
signtool sign /sha1 <certificate thumbprint> /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 dist\RPS\RPS.exe
signtool verify /pa dist\RPS\RPS.exe
```
`/sha1` selects the certificate from the current user's `My` store (`/sm` for the machine
store); current SDKs require `/fd`, and `/td` with an RFC 3161 `/tr` timestamp server.

### Auto-Update Framework (Future)

To implement auto-updates:
1. Add version checker in `src/main.py`
2. Query update server for latest version
3. Download and extract new version
4. Restart application

**Libraries**: PyUpdater, winsparkle, or custom solution

---

## Version History

The release version is `version` in `pyproject.toml` (copied beside `RPS.exe`); release
notes live in the internal tracker or PR description.

### Build Details
- **PyInstaller**: See `Pipfile.lock` for pinned version
- **Python**: 3.11.x
- **Platform**: Windows 10/11 x64
- **Compression**: UPX enabled
- **Size**: ~200-300MB uncompressed

---

## Support

**Build Issues**: Check `build\RPS\warn-RPS.txt` for warnings

**Deployment Questions**: See project documentation:
- [ARCHITECTURE.md](../ARCHITECTURE.md) - Technical details
- [AGENTS.md](../AGENTS.md) - Development commands and conventions
- [README.md](../README.md) - Project overview

**Bug Reports**: File issues in project tracker

---

**Last Updated**: 2026-12-11
**Status**: Production-ready for internal deployment
