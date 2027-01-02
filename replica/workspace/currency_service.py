#!/usr/bin/env python3
import argparse
import http.server
import json
import os
import sys
import threading
import time
import traceback
import urllib.request
from datetime import datetime, timezone

SOURCE_URL = "https://www.cbr-xml-daily.ru/daily_json.js"
DEFAULT_PORT = 18766
CACHE_TTL_SECONDS = 300
REQUEST_TIMEOUT_SECONDS = 10

_cache_lock = threading.Lock()
_cache_data = None
_cache_fetched_at = 0.0


def _parse_currency(valute, code):
    entry = valute.get(code)
    if not entry:
        raise KeyError(f"Currency {code} not found in upstream response")
    nominal = float(entry.get("Nominal", 1) or 1)
    value = float(entry["Value"])
    previous = float(entry.get("Previous", value))
    unit_value = round(value / nominal, 4)
    unit_previous = round(previous / nominal, 4)
    return {
        "code": code,
        "name": entry.get("Name", code),
        "nominal": int(nominal) if nominal.is_integer() else nominal,
        "value": round(value, 4),
        "previous": round(previous, 4),
        "unit_value": unit_value,
        "delta": round(unit_value - unit_previous, 4),
    }


def _fetch_upstream():
    req = urllib.request.Request(
        SOURCE_URL,
        headers={"User-Agent": "replica-currency-service/1.0"},
    )
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        raw = json.loads(response.read().decode("utf-8"))
    valute = raw.get("Valute", {})
    return {
        "base": "RUB",
        "source": "CBR (cbr-xml-daily.ru)",
        "date": raw.get("Date"),
        "previous_date": raw.get("PreviousDate"),
        "upstream_timestamp": raw.get("Timestamp"),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "rates": {
            "USD": _parse_currency(valute, "USD"),
            "EUR": _parse_currency(valute, "EUR"),
        },
    }


def get_rates(force=False):
    global _cache_data, _cache_fetched_at
    now = time.monotonic()
    with _cache_lock:
        if not force and _cache_data is not None and (now - _cache_fetched_at) < CACHE_TTL_SECONDS:
            payload = dict(_cache_data)
            payload["cached"] = True
            payload["stale"] = False
            return payload
        stale_snapshot = dict(_cache_data) if _cache_data is not None else None

    try:
        fresh = _fetch_upstream()
    except Exception as exc:
        print(f"Error fetching currency rates: {exc}", file=sys.stderr, flush=True)
        if stale_snapshot is not None:
            stale_snapshot["cached"] = True
            stale_snapshot["stale"] = True
            stale_snapshot["error"] = str(exc)
            return stale_snapshot
        raise

    with _cache_lock:
        _cache_data = fresh
        _cache_fetched_at = time.monotonic()

    payload = dict(fresh)
    payload["cached"] = False
    payload["stale"] = False
    return payload


class CurrencyHandler(http.server.BaseHTTPRequestHandler):
    server_version = "ReplicaCurrencyService/1.0"

    def _send_json(self, status, body, head_only=False):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if not head_only:
            self.wfile.write(data)

    def _handle(self, head_only=False):
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        if path == "/health":
            with _cache_lock:
                has_cache = _cache_data is not None
                age = round(time.monotonic() - _cache_fetched_at, 1) if has_cache else None
            self._send_json(
                200,
                {
                    "status": "ok",
                    "service": "currency_service",
                    "port": self.server.server_address[1],
                    "has_cache": has_cache,
                    "cache_age_sec": age,
                },
                head_only=head_only,
            )
            return

        if path in ("/", "/rates"):
            force = "refresh=1" in self.path
            try:
                payload = get_rates(force=force)
                self._send_json(200, payload, head_only=head_only)
            except Exception as exc:
                traceback.print_exc(file=sys.stderr)
                self._send_json(502, {"error": str(exc)}, head_only=head_only)
            return

        if path in ("/rates/usd", "/rates/eur"):
            code = path.rsplit("/", 1)[-1].upper()
            try:
                payload = get_rates()
                self._send_json(
                    200,
                    {
                        "base": payload["base"],
                        "source": payload["source"],
                        "date": payload["date"],
                        "fetched_at": payload["fetched_at"],
                        "cached": payload["cached"],
                        "stale": payload["stale"],
                        "rate": payload["rates"][code],
                    },
                    head_only=head_only,
                )
            except Exception as exc:
                traceback.print_exc(file=sys.stderr)
                self._send_json(502, {"error": str(exc)}, head_only=head_only)
            return

        self._send_json(404, {"error": "Not found", "path": path}, head_only=head_only)

    def do_GET(self):
        self._handle(head_only=False)

    def do_HEAD(self):
        self._handle(head_only=True)

    def log_message(self, fmt, *args):
        sys.stderr.write("[currency_service] " + (fmt % args) + "\n")
        sys.stderr.flush()


class ReusableThreadingHTTPServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True


def main():
    parser = argparse.ArgumentParser(description="Local USD/EUR to RUB HTTP service")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", DEFAULT_PORT)))
    args = parser.parse_args()

    try:
        server = ReusableThreadingHTTPServer((args.host, args.port), CurrencyHandler)
    except Exception as exc:
        print(f"Failed to start currency_service on {args.host}:{args.port}: {exc}", file=sys.stderr, flush=True)
        sys.exit(1)

    print(f"currency_service listening on http://{args.host}:{args.port}", file=sys.stderr, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
