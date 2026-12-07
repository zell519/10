#!/usr/bin/env python3
"""Serve a dependency-free local dashboard for the day10 forecast."""

import argparse
import csv
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


BASE_DIR = Path(__file__).resolve().parent


def read_forecasts() -> list[dict[str, str]]:
    path = BASE_DIR / "test_forecasts.csv"
    if not path.is_file():
        return []
    with path.open("r", newline="", encoding="utf-8") as csv_file:
        return list(csv.DictReader(csv_file))


def read_summary() -> str:
    path = BASE_DIR / "forecast_summary.txt"
    return path.read_text(encoding="utf-8") if path.is_file() else "Run forecast.py first."


class DashboardHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path in ("", "/"):
            self.send_html()
        elif path == "/forecast_plot.svg":
            plot = BASE_DIR / "forecast_plot.svg"
            if plot.is_file():
                body = plot.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/svg+xml")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_error(404, "Run forecast.py first")
        elif path == "/test_forecasts.csv":
            csv_path = BASE_DIR / "test_forecasts.csv"
            if csv_path.is_file():
                body = csv_path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/csv")
                self.send_header("Content-Disposition", "attachment; filename=test_forecasts.csv")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_error(404, "Run forecast.py first")
        else:
            self.send_error(404)

    def send_html(self) -> None:
        forecasts = read_forecasts()
        summary = read_summary()
        rows = "".join(
            "<tr>"
            f"<td>{html.escape(row['date'])}</td>"
            f"<td>{int(row['actual_cents']):,}</td>"
            f"<td>{int(row['naive_cents']):,}</td>"
            f"<td>{int(row['seasonal_naive_cents']):,}</td>"
            "</tr>"
            for row in forecasts[:25]
        )
        summary_html = "<br>".join(html.escape(line) for line in summary.splitlines())
        body = f"""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Day 10 - Paid Sales Forecast</title>
  <style>
    body {{ margin: 0; font-family: Arial, sans-serif; background: #f8fafc; color: #0f172a; }}
    header {{ background: #0f172a; color: white; padding: 18px 24px; }}
    nav {{ display: flex; gap: 8px; padding: 12px 24px; background: white; border-bottom: 1px solid #e2e8f0; }}
    nav button {{ border: 0; background: #e2e8f0; border-radius: 7px; padding: 9px 14px; cursor: pointer; }}
    nav button.active {{ background: #2563eb; color: white; }}
    main {{ max-width: 1240px; margin: auto; padding: 20px 24px 40px; }}
    .tab {{ display: none; }}
    .tab.active {{ display: block; }}
    .card {{ background: white; border: 1px solid #e2e8f0; border-radius: 10px; padding: 18px; margin-bottom: 18px; }}
    .summary {{ line-height: 1.8; }}
    img {{ width: 100%; max-height: 620px; border: 1px solid #e2e8f0; }}
    table {{ width: 100%; border-collapse: collapse; }}
    th, td {{ border-bottom: 1px solid #e2e8f0; padding: 8px; text-align: right; }}
    th {{ background: #f1f5f9; }} th:first-child, td:first-child {{ text-align: left; }}
  </style>
</head>
<body>
  <header><h1>Day 10: Forecast of Paid Daily Sales</h1></header>
  <nav>
    <button class="active" data-tab="overview">Overview</button>
    <button data-tab="forecast">Forecast</button>
    <button data-tab="table">Test table</button>
  </nav>
  <main>
    <section id="overview" class="tab active">
      <div class="card summary">{summary_html}</div>
      <div class="card"><a href="/test_forecasts.csv">Download test_forecasts.csv</a></div>
    </section>
    <section id="forecast" class="tab">
      <div class="card"><img src="/forecast_plot.svg" alt="Forecast plot"></div>
    </section>
    <section id="table" class="tab">
      <div class="card">
        <table>
          <thead><tr><th>Date</th><th>Actual, cents</th><th>Naive, cents</th><th>Seasonal, cents</th></tr></thead>
          <tbody>{rows}</tbody>
        </table>
      </div>
    </section>
  </main>
  <script>
    document.querySelectorAll("nav button").forEach(function(button) {{
      button.addEventListener("click", function() {{
        document.querySelectorAll("nav button").forEach(function(item) {{ item.classList.remove("active"); }});
        document.querySelectorAll(".tab").forEach(function(tab) {{ tab.classList.remove("active"); }});
        button.classList.add("active");
        document.getElementById(button.dataset.tab).classList.add("active");
      }});
    }});
  </script>
</body>
</html>
"""
        encoded = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8050)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), DashboardHandler)
    print(f"Dashboard running at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
