"""Production entry point: serve PoRR with waitress (never use `manage.py runserver` in production).

Run one or more worker processes, each on its own port, behind IIS:

    .venv\\Scripts\\python.exe deploy\\serve.py --port 8101 --behind-proxy
    .venv\\Scripts\\python.exe deploy\\serve.py --port 8102 --behind-proxy

Each process uses one CPU core for Python work (the GIL), so run roughly one
worker per CPU core you want to dedicate to PoRR and let IIS (ARR) spread requests.
"""
import argparse
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.chdir(BASE_DIR)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "porr_project.settings")


def main():
    parser = argparse.ArgumentParser(description="Run a PoRR waitress worker.")
    parser.add_argument("--host", default=os.getenv("PORR_BIND_HOST", "127.0.0.1"),
                        help="Interface to bind. Keep 127.0.0.1 behind IIS so workers are not reachable directly.")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORR_BIND_PORT", "8101")))
    parser.add_argument("--threads", type=int, default=int(os.getenv("PORR_THREADS", "8")))
    parser.add_argument("--behind-proxy", action="store_true",
                        help="Trust X-Forwarded-For/Proto from IIS on 127.0.0.1 (real client IP + HTTPS scheme).")
    args = parser.parse_args()

    from waitress import serve
    from porr_project.wsgi import application

    options = {
        "listen": f"{args.host}:{args.port}",
        "threads": args.threads,
        "connection_limit": 200,
        "channel_timeout": 120,
        # Second line of defence behind the app's 26 MB upload limit.
        "max_request_body_size": 27 * 1024 * 1024,
        "ident": "porr",
        "expose_tracebacks": False,
    }
    if args.behind_proxy:
        options.update({
            "trusted_proxy": "127.0.0.1",
            "trusted_proxy_headers": {"x-forwarded-for", "x-forwarded-proto"},
            "clear_untrusted_proxy_headers": True,
        })
    print(f"PoRR worker listening on {options['listen']} with {args.threads} threads", flush=True)
    serve(application, **options)


if __name__ == "__main__":
    main()
