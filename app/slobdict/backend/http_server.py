# SPDX-License-Identifier: AGPL-3.0-or-later

import logging
import json
import hashlib
import threading

from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote, quote, urlencode, urlunsplit
from typing import Any, Optional, Dict, List
from .slob_client import SlobClient


logger = logging.getLogger(__name__)


class DictionaryHTTPServer(ThreadingHTTPServer):
    """Serve each WebKit request independently so shutdown isn't tied to it."""

    daemon_threads = True
    block_on_close = False


class DictionaryHTTPHandler(BaseHTTPRequestHandler):
    """HTTP handler for dictionary requests."""
    
    slob_client: Optional[SlobClient] = None

    def do_GET(self) -> None:
        """Handle GET requests."""
        try:
            parsed_path = urlparse(self.path)
            path = parsed_path.path
            query = parse_qs(parsed_path.query)

            logger.debug(f"[HTTP] {self.command} {self.path}")
            logger.debug(f"       Path: {path}")
            logger.debug(f"       Query: {query}")
            logger.debug(f"       Headers: {dict(self.headers)}")

            if path == "/find":
                self._handle_find(query)
            elif path.startswith("/slob/"):
                self._handle_slob(path, query)
            else:
                self._not_found()
        except Exception as e:
            logger.exception(f"[HTTP] Error")
            self._error_response(500, str(e))

    def _handle_slob(self, path: str, query: Dict[str, List[str]]) -> None:
        """
        Handle slob content request: /slob/{source}/{key}?blob={blob_id}
        Returns raw content with proper content type
        """
        # Parse path: /slob/{source}/{key}
        parts = path.split("/")        
        if len(parts) < 4:
            self._not_found()
            return

        source = unquote(parts[2])
        key = unquote("/".join(parts[3:]))
        key_id = query.get('blob', [None])[0]

        if not self.slob_client:
            self._not_found()
            return

        entry = self.slob_client.get_entry(key, int(key_id) if key_id else None, source)
        if not entry:
            self._not_found()
            return

        content = entry.content
        content_type = entry.content_type

        if query.get("fit_image", [""])[0] == "1" and content_type.casefold().startswith("image/"):
            raw_query = urlencode([
                (name, value)
                for name, values in query.items()
                if name != "fit_image"
                for value in values
            ])
            raw_uri = urlunsplit(("", "", path, raw_query, ""))
            from ..utils.image_viewer import standalone_image_html
            content = standalone_image_html(raw_uri)
            content_type = "text/html; charset=utf-8"

        content_bytes = content.encode('utf-8') if isinstance(content, str) else content
        etag = '"' + hashlib.sha256(content_bytes).hexdigest() + '"'
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "public, max-age=0, must-revalidate")
            self.end_headers()
            return

        # Serve content with appropriate cache headers
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(content_bytes)))
        self.send_header("ETag", etag)
        
        self.send_header("Cache-Control", "public, max-age=0, must-revalidate")
        # self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        # self.send_header("Pragma", "no-cache")
        # self.send_header("Expires", "0")
        
        self.end_headers()
        self.wfile.write(content_bytes)

    def _handle_find(self, query: Dict[str, List[str]]) -> None:
        """Handle find request: /find?key=<key>&limit=<limit>"""
        key = query.get("key", [""])[0]
        limit_str = query.get("limit", ["100"])[0]
        if not key:
            self._error_response(400, "Missing key parameter")
            return

        try:
            limit = int(limit_str)
            if limit > 10000:
                self._error_response(413, "Limit too large")
                return
            if limit <= 0:
                limit = 100
        except ValueError:
            limit = 100

        if not self.slob_client:
            self._not_found()
            return

        results = self.slob_client.search(key, limit=limit)

        # Format response like Aard 2 items[].{url|label|dictLabel}
        items = []
        for result in results:
            item = {
                "url": f"/slob/{result.dict_id}/{quote(result.term, safe='')}?blob={result.term_id}",
                "label": result.term,
                "dictLabel": result.dict_name,
            }
            items.append(item)

        response = json.dumps({"items": items})
        response_bytes = response.encode('utf-8')

        # Send reponse
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(response_bytes)))
        self.end_headers()
        self.wfile.write(response_bytes)

    def _json_response(self, data: Any) -> None:
        """Send JSON response."""
        response = json.dumps(data)
        response_bytes = response.encode('utf-8')
        
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(response_bytes)))
        self.end_headers()
        self.wfile.write(response_bytes)

    def _not_found(self) -> None:
        """Send 404 response."""
        self._error_response(404, "Not found")

    def _error_response(self, code: int, message: str) -> None:
        """Send error response."""
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        message_bytes = message.encode('utf-8')
        self.send_header("Content-Length", str(len(message_bytes)))
        self.end_headers()
        self.wfile.write(message_bytes)


class HTTPServer_:
    """Wrapper for HTTP server thread."""

    def __init__(self, slob_client: SlobClient, port: int = 0) -> None:
        """Initialize HTTP server."""
        self.slob_client = slob_client
        self.port = port
        self.server: Optional[DictionaryHTTPServer] = None
        self.thread: Optional[threading.Thread] = None
        self.actual_port: Optional[int] = None

    def start(self) -> None:
        """Start HTTP server in background thread."""
        DictionaryHTTPHandler.slob_client = self.slob_client
        self.server = DictionaryHTTPServer(("127.0.0.1", self.port), DictionaryHTTPHandler)
        # Get actual port if we used 0 (OS assigns)
        self.actual_port = self.server.server_address[1]

        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        logger.debug(f"✓ HTTP server started on http://127.0.0.1:{self.port}")

    def get_port(self) -> Optional[int]:
        """Get the actual port the server is running on."""
        return self.actual_port

    def stop(self) -> None:
        """Stop the listener and release its socket without waiting on handlers."""
        server, thread = self.server, self.thread
        self.server = None
        self.thread = None
        self.actual_port = None

        if server is None:
            return

        if thread and thread.is_alive() and threading.current_thread() is not thread:
            server.shutdown()
        server.server_close()

        if thread and threading.current_thread() is not thread:
            thread.join(timeout=1)
        logger.debug("✓ HTTP server stopped")
