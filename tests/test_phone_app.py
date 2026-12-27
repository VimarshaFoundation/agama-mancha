"""The site on a phone's Home Screen: the phone fetches the icon and app details without a sign-in."""

import json
import socket
import threading
import urllib.request
from http.server import ThreadingHTTPServer


def test_icon_and_manifest_need_no_sign_in(tmp_path, monkeypatch):
    from amocr import server

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    monkeypatch.setattr(server.Handler, "hosted", True)
    monkeypatch.setattr(server.Handler, "works", {}, raising=False)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    httpd = ThreadingHTTPServer(("127.0.0.1", port), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        def get(path):
            with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}") as r:
                return r.headers["Content-Type"], r.read()

        app = json.loads(get("/manifest.json")[1])
        assert app["display"] == "standalone"
        for icon in app["icons"]:
            kind, png = get(icon["src"])
            assert kind == "image/png" and png.startswith(b"\x89PNG")
    finally:
        httpd.shutdown()
