"""Start a phone-only frontend and API against the dedicated local demo database."""
import json
import os
from pathlib import Path
import subprocess
import sys
from contextlib import ExitStack
from time import monotonic, sleep
from urllib.request import urlopen

from backend.demo_config import DEMO_OTP_CODE, is_demo_database, is_hosted_environment


ROOT = Path(__file__).resolve().parents[1]
FRONTEND_URL = "http://127.0.0.1:5173"
API_URL = "http://127.0.0.1:8000"


def demo_environment() -> dict[str, str]:
    from dotenv import dotenv_values
    from sqlalchemy.engine import make_url
    from sqlalchemy.exc import ArgumentError

    config = dotenv_values(ROOT / ".env.demo.local", interpolate=False)
    database = os.environ.get("GOCITY_DEMO_DATABASE_URL") or config.get("GOCITY_DEMO_DATABASE_URL")
    if not database:
        database = "postgresql+psycopg://postgres@127.0.0.1:5432/gocity_demo"
    try:
        url = make_url(database)
    except (ArgumentError, ValueError):
        raise SystemExit("GOCITY_DEMO_DATABASE_URL is not a valid PostgreSQL URL.") from None
    if not is_demo_database(url):
        raise SystemExit("GOCITY_DEMO_DATABASE_URL must point to the localhost PostgreSQL database gocity_demo without URL options.")

    env = {key: value for key, value in os.environ.items() if key not in {"PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE", "PGOPTIONS"}}
    return {**env, "APP_ENV": "development", "GOCITY_AUTH_MODE": "sms", "OTP_PROVIDER": "mock",
            "DEMO_OTP": DEMO_OTP_CODE, "DATABASE_URL": url.set(drivername="postgresql+psycopg").render_as_string(hide_password=False),
            "CORS_ORIGINS": FRONTEND_URL, "GOCITY_LOCAL_API_ORIGIN": API_URL, "VITE_API_URL": ""}


def stop(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def wait_for_demo(process: subprocess.Popen, origin: str) -> None:
    deadline = monotonic() + 15
    while monotonic() < deadline and process.poll() is None:
        try:
            with urlopen(f"{origin}/api/auth/options", timeout=1) as response:
                options = json.load(response)
        except OSError:
            sleep(0.2)
            continue
        except json.JSONDecodeError:
            raise SystemExit(f"{origin} is serving a non-GoCity response. Free the port and restart the demo.") from None
        if options.get("mobile_auth") == "sms" and options.get("mobile_demo") and options.get("mobile_sms_available"):
            return
        detail = options.get("mobile_sms_error") or f"{origin} may be serving another app."
        raise SystemExit(f"GoCity demo API is unavailable. {detail}")
    raise SystemExit(f"GoCity demo did not become available at {origin}. Check the startup output above.")


def main() -> None:
    if is_hosted_environment():
        raise SystemExit("The GoCity demo launcher is for local development only.")

    local_python = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if local_python.is_file() and Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
        raise SystemExit(subprocess.call([str(local_python), "-m", "backend.dev_demo"], cwd=ROOT))

    env = demo_environment()
    try:
        for module, args in (("alembic", ("-c", "backend/alembic.ini", "upgrade", "head")),
                             ("backend.seed", ("--fares-only",))):
            subprocess.run([sys.executable, "-m", module, *args], cwd=ROOT, env=env, check=True)
    except subprocess.CalledProcessError:
        raise SystemExit("Could not prepare gocity_demo. Check that local PostgreSQL is running and the demo database URL is correct.") from None

    with ExitStack() as cleanup:
        api = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8000"], cwd=ROOT, env=env)
        cleanup.callback(stop, api)
        wait_for_demo(api, API_URL)
        frontend = subprocess.Popen(["node", "node_modules/vite/bin/vite.js", "--configLoader", "native",
                                     "--host", "127.0.0.1", "--port", "5173", "--strictPort"], cwd=ROOT, env=env)
        cleanup.callback(stop, frontend)
        wait_for_demo(frontend, FRONTEND_URL)
        print(f"GoCity Demo Mode is ready at {FRONTEND_URL}", flush=True)
        try:
            while api.poll() is None and frontend.poll() is None:
                sleep(0.25)
        except KeyboardInterrupt:
            return
        raise SystemExit("A demo process stopped. Check the startup output above.")


if __name__ == "__main__":
    main()
