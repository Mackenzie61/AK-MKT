"""Run AK MKT for real visitors (for example through ngrok).

    python serve.py

This uses the Waitress web server with debug mode OFF. Do not use `python app.py` for public
access: Flask's debug mode can run code on your computer from a browser page.

Optional settings (environment variables or .env): HOST (default 127.0.0.1), PORT (default 5000),
THREADS (default 8). See .env.example.
"""

import os

from waitress import serve

from app import app, log

if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    threads = int(os.environ.get("THREADS", "8"))
    options = {}
    if os.environ.get("BEHIND_PROXY") == "1":
        # ngrok runs on this computer and forwards each visit with headers saying who the real visitor is
        # and whether it was HTTPS. Waitress ignores those headers unless it is told to trust the proxy.
        options = dict(trusted_proxy="127.0.0.1", trusted_proxy_count=1,
                       trusted_proxy_headers={"x-forwarded-for", "x-forwarded-proto", "x-forwarded-host"},
                       clear_untrusted_proxy_headers=True)
    log.info("starting server host=%s port=%s threads=%s behind_proxy=%s", host, port, threads, bool(options))
    print(f"AK MKT is running at http://{host}:{port}  (press Ctrl+C to stop)")
    serve(app, host=host, port=port, threads=threads, **options)
