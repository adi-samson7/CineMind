#!/usr/bin/env python3
"""Single entry point for CineMind. Standard library only.

    python run.py setup      install everything, create the database, load a starter catalogue
    python run.py            start the backend and frontend (same as "dev")
    python run.py --reload   the same, restarting the API when backend code changes
    python run.py test       run backend and frontend tests
    python run.py e2e        browser tests against a throwaway database
    python run.py backend    start only the API
    python run.py frontend   start only the web app
    python run.py script <name> [args]   run a script from backend/scripts
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
WINDOWS = os.name == "nt"


def env_file_value(name: str) -> str:
    path = ROOT / ".env"
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == name:
                return value.strip()
    return ""


def home() -> Path:
    configured = os.environ.get("CINEMIND_HOME") or env_file_value("CINEMIND_HOME")
    if configured:
        return Path(configured).expanduser()
    local = os.environ.get("LOCALAPPDATA")
    return Path(local) / "CineMind" if WINDOWS and local else Path.home() / ".cinemind"


def venv_python() -> Path:
    return home() / "venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")


def require_setup() -> str:
    python = venv_python()
    if not python.is_file() or not (FRONTEND / "node_modules").is_dir():
        sys.exit("CineMind is not set up yet. Run:  python run.py setup")
    return str(python)


def npm() -> str:
    found = shutil.which("npm.cmd" if WINDOWS else "npm")
    if not found:
        sys.exit("Node.js 20.19+ (with npm) is required: https://nodejs.org")
    return found


def run(command: list[str], cwd: Path = ROOT, env: dict | None = None) -> None:
    result = subprocess.run(command, cwd=cwd, env={**os.environ, **(env or {})})
    if result.returncode:
        sys.exit(result.returncode)


def step(message: str) -> None:
    print(f"\n==> {message}", flush=True)


# -- setup ----------------------------------------------------------------------


def setup(args) -> None:
    if sys.version_info < (3, 12):  # noqa: UP036 - friendly message on old interpreters
        sys.exit("Python 3.12 or newer is required.")
    npm_path = npm()
    if not (ROOT / ".env").exists():
        shutil.copy(ROOT / ".env.example", ROOT / ".env")
        print("Created .env (add your TMDB key there).")
    home().mkdir(parents=True, exist_ok=True)
    python = venv_python()
    if not python.is_file():
        step(f"Creating a virtual environment in {home() / 'venv'}")
        venv.create(home() / "venv", with_pip=True)
    step("Installing Python packages")
    pip = [str(python), "-m", "pip", "install", "--disable-pip-version-check", "-q"]
    run([*pip, "-r", str(BACKEND / "requirements.txt"),
         "-r", str(BACKEND / "requirements-dev.txt")])
    if not args.no_ml:
        step("Installing the transformer stack (large download)")
        result = subprocess.run([*pip, "-r", str(BACKEND / "requirements-ml.txt")])
        if result.returncode:
            print("Could not install the ML stack; the built-in fallbacks will be used.")
    step("Installing JavaScript packages")
    run([npm_path, "install", "--no-audit", "--no-fund"], FRONTEND)
    step("Creating the database")
    script = [str(python)]
    run([*script, "scripts/initialize_database.py"], BACKEND)
    step("Preparing sentiment models")
    for only in ("sentiment-fallback",) if args.no_ml else ("sentiment-fallback", "download"):
        if subprocess.run([*script, "scripts/train_models.py", "--only", only],
                          cwd=BACKEND).returncode:
            print(f"Model step '{only}' failed; it can be rerun later.")
    if not args.no_import:
        step("Loading a starter catalogue (several minutes the first time)")
        imported = subprocess.run(
            [*script, "scripts/import_metadata.py", "--if-empty",
             "--movies", str(args.movies), "--shows", str(args.shows)], cwd=BACKEND,
        )
        if imported.returncode:
            print("No titles could be imported. Check your connection, then run:\n"
                  "  python run.py script import_metadata")
        else:
            run([*script, "scripts/generate_embeddings.py"], BACKEND)
    if not env_file_value("TMDB_API_KEY") and not env_file_value("TMDB_READ_ACCESS_TOKEN"):
        print("\nNOTE: TMDB is not configured. For movies, set WIKIMEDIA_CONTACT in .env, or add\n"
              "TMDB credentials after reading docs/DATA_PROVIDERS.md (its API terms restrict\n"
              "machine-learning use). Then run:  python run.py script import_metadata")
    print("\nSetup complete. Start CineMind with:  python run.py")


# -- running ----------------------------------------------------------------------


def port_free(port: int) -> bool:
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family) as probe:
                probe.settimeout(0.5)
                if probe.connect_ex((host, port)) == 0:
                    return False
        except OSError:
            continue
    return True


def spawn(
    command: list[str], cwd: Path, env: dict | None = None, own_console: bool = False
) -> subprocess.Popen:
    options: dict = {"cwd": cwd, "env": {**os.environ, **(env or {})}}
    if not WINDOWS:
        options["start_new_session"] = True
        return subprocess.Popen(command, **options)
    if not own_console:
        options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        return subprocess.Popen(command, **options)
    # uvicorn restarts workers with a console Ctrl+C event on Windows. It needs a
    # console of its own, otherwise the event is blocked or also stops this script.
    options["creationflags"] = subprocess.CREATE_NO_WINDOW
    options["env"]["PYTHONUNBUFFERED"] = "1"
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               **options)

    def forward() -> None:
        for line in iter(process.stdout.readline, b""):
            sys.stdout.write(line.decode(errors="replace"))
            sys.stdout.flush()

    threading.Thread(target=forward, daemon=True).start()
    return process


def stop(process: subprocess.Popen) -> None:
    """Stop a child and everything it started."""
    if process.poll() is not None:
        return
    if WINDOWS:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)],
                       capture_output=True)
    else:
        os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()


# Some launchers start programs with Ctrl+C ignored, which children inherit.
ENABLE_CTRL_C = (
    "import ctypes, sys; ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False); "
    "from uvicorn.main import main; sys.argv[0] = 'uvicorn'; main()"
)


def backend_command(python: str, port: int, reload: bool = False) -> list[str]:
    launcher = ["-c", ENABLE_CTRL_C] if reload and WINDOWS else ["-m", "uvicorn"]
    command = [python, *launcher, "app.main:app", "--host", "127.0.0.1", "--port", str(port)]
    return command + (["--reload", "--reload-dir", "app"] if reload else [])


def wait_for(url: str, process: subprocess.Popen, seconds: int = 90) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline and process.poll() is None:
        try:
            with urllib.request.urlopen(url, timeout=2):
                return True
        except OSError:
            time.sleep(0.5)
    return False


def serve(args, backend: bool = True, frontend: bool = True) -> None:
    python = require_setup()
    api_port, web_port = args.api_port, args.web_port
    for wanted, port in ((backend, api_port), (frontend, web_port)):
        if wanted and not port_free(port):
            sys.exit(f"Port {port} is already in use. Stop that program or pick another port.")
    children: list[subprocess.Popen] = []
    try:
        if backend:
            run([python, "scripts/initialize_database.py"], BACKEND)
            children.append(spawn(backend_command(python, api_port, args.reload), BACKEND,
                                  own_console=args.reload))
            if not wait_for(f"http://127.0.0.1:{api_port}/api/system/health", children[0]):
                sys.exit("The backend did not start. See the messages above.")
        if frontend:
            children.append(spawn(
                [npm(), "run", "dev"], FRONTEND,
                {"CINEMIND_API_URL": f"http://127.0.0.1:{api_port}",
                 "CINEMIND_WEB_PORT": str(web_port)},
            ))
        print("\nCineMind is starting:")
        if frontend:
            print(f"  App       http://localhost:{web_port}")
        if backend:
            print(f"  API docs  http://127.0.0.1:{api_port}/api/docs")
        print("Press Ctrl+C to stop.\n", flush=True)
        while all(c.poll() is None for c in children):
            time.sleep(1)
        sys.exit("A server exited unexpectedly.")
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        for child in children:
            stop(child)


# -- tests --------------------------------------------------------------------------


def test(args) -> None:
    python = require_setup()
    step("Backend tests")
    run([python, "-m", "pytest", "-m", "not ml"], BACKEND)
    step("Frontend type check")
    run([npm(), "run", "typecheck"], FRONTEND)
    step("Frontend tests")
    run([npm(), "test"], FRONTEND)
    print("\nAll tests passed.")


def e2e(args) -> None:
    """Start both servers against a temporary, seeded database and run Playwright."""
    python = require_setup()
    api_port = int(os.environ.get("E2E_API_PORT", 8765))
    web_port = int(os.environ.get("E2E_WEB_PORT", 5765))
    for port in (api_port, web_port):
        if not port_free(port):
            sys.exit(f"Port {port} is needed for browser tests.")
    work = Path(tempfile.mkdtemp(prefix="cinemind-e2e-"))
    env = {
        "CINEMIND_IGNORE_ENV_FILE": "1",
        "CINEMIND_HOME": str(work),
        "DATABASE_URL": f"sqlite:///{(work / 'e2e.db').as_posix()}",
        "EMBEDDING_BACKEND": "lsa",
        "BACKGROUND_JOBS_ENABLED": "false",
        "RATE_LIMIT_ENABLED": "false",
        "TMDB_API_KEY": "",
        "TMDB_READ_ACCESS_TOKEN": "",
        "TVMAZE_ENABLED": "false",
        "WIKIDATA_ENABLED": "false",
        "CORS_ORIGINS": f"http://localhost:{web_port},http://127.0.0.1:{web_port}",
        # Use the already downloaded sentiment model.
        "HF_HOME": str(home() / "models" / "huggingface"),
    }
    children = []
    try:
        run([python, "scripts/initialize_database.py"], BACKEND, env)
        run([python, "scripts/seed_test_data.py"], BACKEND, env)
        children.append(spawn(backend_command(python, api_port), BACKEND, env))
        if not wait_for(f"http://127.0.0.1:{api_port}/api/system/health", children[0]):
            sys.exit("The test backend did not start.")
        children.append(spawn(
            [npm(), "run", "dev"], FRONTEND,
            {"CINEMIND_API_URL": f"http://127.0.0.1:{api_port}",
             "CINEMIND_WEB_PORT": str(web_port)},
        ))
        if not wait_for(f"http://localhost:{web_port}", children[1]):
            sys.exit("The test web server did not start.")
        run([npm(), "run", "e2e", "--", *args.rest], FRONTEND,
            {"E2E_BASE_URL": f"http://localhost:{web_port}"})
    finally:
        for child in children:
            stop(child)
        shutil.rmtree(work, ignore_errors=True)


def script(args) -> None:
    python = require_setup()
    if not args.rest:
        names = sorted(p.stem for p in (BACKEND / "scripts").glob("*.py") if p.stem[0] != "_")
        sys.exit("Available scripts: " + ", ".join(names))
    name, *rest = args.rest
    path = BACKEND / "scripts" / f"{name.removesuffix('.py')}.py"
    if not path.is_file():
        sys.exit(f"Unknown script: {name}")
    run([python, str(path), *rest], BACKEND)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", default="dev",
                        choices=("setup", "dev", "test", "e2e", "backend", "frontend", "script"))
    parser.add_argument("--reload", action="store_true",
                        help="restart the API when backend code changes")
    parser.add_argument("--api-port", type=int, default=8000)
    parser.add_argument("--web-port", type=int, default=5173)
    parser.add_argument("--no-ml", action="store_true", help="setup without PyTorch")
    parser.add_argument("--no-import", action="store_true", help="setup without titles")
    parser.add_argument("--movies", type=int, default=500)
    parser.add_argument("--shows", type=int, default=250)
    if len(sys.argv) > 1 and sys.argv[1] in ("script", "e2e"):
        # Everything after these commands belongs to the underlying tool.
        args = parser.parse_args(sys.argv[1:2])
        args.rest = sys.argv[2:]
    else:
        args = parser.parse_args()
        args.rest = []
    actions = {
        "setup": setup, "test": test, "e2e": e2e, "script": script,
        "dev": serve,
        "backend": lambda a: serve(a, frontend=False),
        "frontend": lambda a: serve(a, backend=False),
    }
    actions[args.command](args)


if __name__ == "__main__":
    main()
