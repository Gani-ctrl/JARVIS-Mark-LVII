"""
MARK LIV — one-time setup.

Installs the Python dependencies for THIS operating system only: the OS-specific
packages in requirements.txt carry `sys_platform` markers, so a macOS or Linux
user never pulls Windows-only libraries (and vice-versa). Then it fetches the
Playwright browsers needed for web automation (current-OS builds only).

Two things it deliberately does NOT install:
  * the optional local wake word ("Hey Jarvis") — one-click, opt-in, from
    ⚙ → WAKE WORD inside the app;
  * anything for the avatar — the holographic head renders in software on the
    PyQt6 and numpy already listed here. No GPU, no OpenGL, no extra packages.
"""
import platform
import shutil
import subprocess
import sys
import venv
from pathlib import Path

OS = platform.system()  # "Windows" | "Darwin" | "Linux"
HERE = Path(__file__).resolve().parent
VENV = HERE / ".venv"

MIN_PY = (3, 11)        # hard floor: below this the syntax used here won't parse
MAX_PY = (3, 13)        # highest version this is actually tested on


def _find_uv() -> Path | None:
    """Locate the `uv` binary if it is installed on PATH."""
    found = shutil.which("uv")
    return Path(found) if found else None


def _venv_python() -> Path:
    """Return the venv interpreter path."""
    if OS == "Windows":
        return VENV / "Scripts" / "python.exe"
    return VENV / "bin" / "python"


def _ensure_venv(uv: Path | None) -> None:
    """Create the project-local virtual environment if it does not exist."""
    if VENV.exists():
        return
    print(f"\n▶ Creating virtual environment at {VENV}…")
    if uv is not None:
        subprocess.run([str(uv), "venv", str(VENV)], check=True)
    else:
        venv.create(VENV, with_pip=True)


def _run(label: str, args: list[str]) -> None:
    print(f"\n▶ {label}")
    subprocess.run(args, check=True)


def _check_python() -> None:
    """Fail immediately and clearly rather than deep inside a pip resolver.

    A wrong interpreter is the single most common way this install goes sideways,
    and the error it produces on its own names a wheel, not the real problem.
    """
    v = sys.version_info[:2]
    if v > MAX_PY:
        # Newer is a warning, not a wall. Turning away someone who installed
        # today's Python is a worse first impression than a version that
        # turns out to work fine, and if a wheel really is missing pip says
        # so plainly.
        print(f"\n⚠️  Python {v[0]}.{v[1]} is newer than the "
              f"{MAX_PY[0]}.{MAX_PY[1]} this is tested on. Continuing — if a "
              f"package has no wheel yet, install Python "
              f"{MAX_PY[0]}.{MAX_PY[1]} and run setup with that.")
        return
    if v < MIN_PY:
        print(f"\n❌ Python {v[0]}.{v[1]} detected — MARK LIV needs at "
              f"least Python {MIN_PY[0]}.{MIN_PY[1]}.")
        print("   Install a supported version and run setup with it, e.g.:")
        print(f"     py -{MIN_PY[0]}.{MIN_PY[1]} setup.py        (Windows)")
        print(f"     python{MIN_PY[0]}.{MIN_PY[1]} setup.py      (macOS / Linux)")
        sys.exit(1)


def _check_assets() -> None:
    """The avatar's face is a shipped file; a truncated clone should say so."""
    face = HERE / "core" / "face_model.obj"
    if not face.exists() or face.stat().st_size < 4096:
        print(
            "\n⚠️  core/face_model.obj is missing or truncated — the avatar will "
            "fall back to the plain glowing core.\n"
            "    Re-clone the repository, or fetch that one file again."
        )


def main() -> None:
    print(f"⚙  MARK LIV setup — detected OS: {OS or 'unknown'}, "
          f"Python {sys.version_info[0]}.{sys.version_info[1]}")
    _check_python()

    # Install into a project-local virtualenv so we never fight a PEP 668
    # "externally managed environment" on Linux/macOS. Prefer `uv` when it is
    # available — it creates a managed venv and installs without touching the
    # system interpreter at all.
    uv = _find_uv()
    _ensure_venv(uv)
    vp = _venv_python()

    def _pip(args: list[str], label: str) -> None:
        if uv is not None:
            # `uv pip install --python <venv>` installs into the venv without
            # ever invoking the externally-managed system pip.
            _run(label, [str(uv), "pip", "install", "--python", str(vp)] + args)
        else:
            _run(label, [str(vp), "-m", "pip", "install"] + args)

    # requirements.txt filters OS-specific extras by itself via pip markers.
    _pip(["--upgrade", "pip"], "Upgrading pip in the virtual environment…")

    _pip(["-r", "requirements.txt"],
         "Installing Python dependencies (OS-specific extras auto-filtered)…")

    # Chromium covers Chrome/Edge/Opera/Brave/Vivaldi; Firefox for Firefox.
    # (Safari automation additionally needs: python -m playwright install webkit)
    # Not fatal: these are a few hundred megabytes from a CDN that a corporate
    # network or a flaky connection can refuse, and everything except browser
    # automation works without them. Failing the whole install there would send
    # a user away from a working app.
    try:
        if uv is not None:
            _run("Installing Playwright browsers (chromium + firefox)…",
                 [str(uv), "run", "--python", str(vp), "-m", "playwright",
                  "install", "chromium", "firefox"])
        else:
            _run("Installing Playwright browsers (chromium + firefox)…",
                 [str(vp), "-m", "playwright", "install", "chromium", "firefox"])
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        print(f"\n⚠️  Playwright browsers were not installed ({e}).")
        print("    Everything except browser automation works. Retry later with:")
        print(f'    {vp} -m playwright install chromium firefox')

    _check_assets()

    # ── OS-specific post-install notes ────────────────────────────────────────
    if OS == "Windows":
        try:
            import win32com.client  # noqa: F401
        except ImportError:
            postinstall = VENV / "Scripts" / "pywin32_postinstall.py"
            print(
                "\n⚠️  pywin32 did not register correctly — desktop-shortcut "
                "creation will use a slower fallback. To fix it, run:\n"
                f'    "{vp}" -m pip install --force-reinstall pywin32\n'
                f'    "{vp}" "{postinstall}" -install'
            )
    elif OS == "Linux":
        print(
            "\nℹ️  Linux note — a few voice-controlled OS actions shell out to "
            "native tools. Install the ones you'll use via your package manager:\n"
            "    • volume      → pulseaudio-utils   (pactl)\n"
            "    • brightness  → brightnessctl\n"
            "    • reminders   → systemd (systemd-run) or 'at'\n"
            "    • open URLs   → xdg-utils          (xdg-open)"
        )
    elif OS == "Darwin":
        print(
            "\nℹ️  macOS note — volume, brightness and reminders use the built-in "
            "'osascript' / LaunchAgents, so no extra tools are required.\n"
            "    For Safari automation only: python -m playwright install webkit"
        )

    # ── Launch instruction ────────────────────────────────────────────────────
    if OS == "Windows":
        launcher = f'"{VENV / "Scripts" / "python.exe"}" main.py'
    else:
        launcher = f"{VENV / 'bin' / 'python'} main.py"

    print("\n✅ Setup complete!")
    print(f"   1) Launch it:  {launcher}")
    print("   2) Paste your free Gemini API key when the setup screen appears.")
    print("   3) (Optional) Enable 'Hey Jarvis' from ⚙ → WAKE WORD.")


if __name__ == "__main__":
    main()
