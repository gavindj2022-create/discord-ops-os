"""Tiny always-on HTTP server for the Market Dashboard.

Serves the vault `Dashboard/` folder on port 8787 so the dashboard is one tap
away from Discord: http://<pc-ip>:8787/ opens the latest `Market Dashboard.html`
(the generator rewrites that file in place, so the link is always current).

Private by design: LAN-only reach, nothing leaves the machine. Runs hidden via
the scheduled task "Alfred Dashboard Server (always on)" -> run_hidden.vbs ->
task_dashboard_server.bat (see OPERATIONS.md).
"""

import http.server
import socketserver

PORT = 8787
DIR = r"C:\Users\ninja\Gavs Brain\Gavs Brain\Dashboard"


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=DIR, **kwargs)

    def do_GET(self):
        if self.path in ("", "/", "/index.html"):
            self.path = "/Market%20Dashboard.html"
        return super().do_GET()

    def end_headers(self):
        # the file changes twice a day — never let the phone cache a stale copy
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass  # silent — this runs 24/7


def main():
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    with socketserver.ThreadingTCPServer(("0.0.0.0", PORT), Handler) as httpd:
        print(f"dashboard server on :{PORT} serving {DIR}")
        httpd.serve_forever()


if __name__ == "__main__":
    main()
