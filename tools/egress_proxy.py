"""
Local in-process egress proxy with connection-time DNS validation.

Security purpose (Phase 1): close the DNS rebinding TOCTOU. The browser and
the Node HTTP stack each resolve DNS themselves, so a hostname that resolves
to a public address during policy preflight can resolve to a private address
at connect time. This proxy is the single egress enforcement point: it
resolves DNS, validates EVERY address against the shared security policy,
pins one validated public IP, and connects only to that IP.

Fail-closed: DNS failure, an unsafe/private address, or a connection error
rejects the request. There is never a direct-network fallback, and the proxy
never falls back to resolving the hostname again at connect time.

TLS is not intercepted: for CONNECT (HTTPS/WSS) the proxy tunnels raw bytes
so end-to-end certificate validation between client and destination is
preserved. Loopback/private addresses are rejected by the proxy. Chromium
bypasses its own proxy for loopback, so self-access to 127.0.0.1 stays
direct and is guarded by the loopback allowlist in evaluate_url; the proxy
also blocks loopback as defense in depth.

No credentials, authorization headers, or request bodies are logged.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import socketserver
import threading
import urllib.parse
from typing import Optional, Tuple

# Private-address policy mirrored from tools.browser.evaluate_url so the proxy
# blocks exactly the same address set as the shared URL policy.
_PRIVATE_IP_NETWORKS: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = [
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.0.0.0/24"),
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("192.88.99.0/24"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("240.0.0.0/4"),
    ipaddress.ip_network("255.255.255.255/32"),
    ipaddress.ip_network("::/128"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("::ffff:0:0/96"),
    ipaddress.ip_network("64:ff9b::/96"),
    ipaddress.ip_network("100::/64"),
    ipaddress.ip_network("2001::/32"),
    ipaddress.ip_network("2001:10::/28"),
    ipaddress.ip_network("2001:20::/28"),
    ipaddress.ip_network("2001:db8::/32"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("ff00::/8"),
]

_BLOCKED_HOST_PATTERNS = [
    r"^localhost$",
    r"^localhost\.\w+$",
    r"^.*\.local$",
    r"^.*\.internal$",
    r"^.*\.corp$",
    r"^.*\.lan$",
]
_BLOCKED_HOST_RES = [re.compile(p, re.IGNORECASE) for p in _BLOCKED_HOST_PATTERNS]

# Default listen address / port. The port is chosen at start time if 0.
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 0

# Safety limits.
_MAX_HEADER_BYTES = 64 * 1024
_READ_TIMEOUT = 15
_RELAY_TIMEOUT = 30
_MAX_CONNECTIONS = 64


def _is_private_ip_obj(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return any(ip in net for net in _PRIVATE_IP_NETWORKS)


def _normalize_host(host: str) -> str:
    host = (host or "").strip().lower()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    host = host.rstrip(".")
    return host


def validate_destination(
    host: str, port: int, *, resolver=None
) -> Tuple[Optional[str], Optional[str]]:
    """
    Validate and resolve a destination for outbound egress.

    Returns (pinned_ip, None) on success, or (None, error) on any failure
    (fail-closed). When the host is a hostname (not an IP literal), ALL
    resolved addresses are inspected: if any is private/blocked the whole
    destination is rejected (covers mixed public/private DNS records and
    DNS rebinding). On success a single public IP is pinned and returned;
    callers must connect to that IP and never re-resolve the hostname.

    `resolver` is injectable (defaults to socket.getaddrinfo) so tests can
    simulate controlled DNS responses, including public-to-private rebinding.
    It must follow the socket.getaddrinfo signature.
    """
    if not (1 <= port <= 65535):
        return None, f"invalid port {port}"
    host_n = _normalize_host(host)
    if not host_n:
        return None, "empty host"
    for rx in _BLOCKED_HOST_RES:
        if rx.match(host_n):
            return None, f"blocked host {host_n}"
    # IP literal: validate directly, no DNS lookup.
    try:
        lit = ipaddress.ip_address(host_n)
    except ValueError:
        lit = None
    if lit is not None:
        if _is_private_ip_obj(lit):
            return None, f"private IP literal {host_n}"
        return str(lit), None
    # Hostname: resolve and validate every address (fail closed).
    resolve = resolver or socket.getaddrinfo
    try:
        infos = resolve(host_n, port, socket.AF_UNSPEC, socket.SOCK_STREAM)
    except (socket.gaierror, OSError) as exc:
        return None, f"DNS resolution failed for {host_n}: {exc}"
    public_ips: list[str] = []
    public_v4: list[str] = []
    public_v6: list[str] = []
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except (ValueError, IndexError):
            continue
        if _is_private_ip_obj(ip):
            return None, (
                f"{host_n} resolves to private address {ip} "
                "(DNS rebinding / unsafe record)"
            )
        (public_v4 if ip.version == 4 else public_v6).append(str(ip))
    # Prefer IPv4 for the pinned connection (most reliable on this host), but
    # every resolved address was already validated above.
    public_ips = public_v4 or public_v6
    if not public_ips:
        return None, f"{host_n} resolved to no addresses"
    # Pin the first public IP; never re-resolve at connect time.
    return public_ips[0], None


def _parse_authority(authority: str) -> Tuple[str, int]:
    """Parse a CONNECT authority 'host:port' or '[ipv6]:port' into (host, port)."""
    authority = authority.strip()
    if authority.startswith("["):
        end = authority.find("]")
        if end == -1:
            raise ValueError("malformed IPv6 authority")
        host = authority[1:end]
        rest = authority[end + 1:].lstrip(":")
        port = int(rest) if rest else 443
    else:
        if ":" in authority:
            host, port_s = authority.rsplit(":", 1)
            port = int(port_s) if port_s else 80
        else:
            host = authority
            port = 80
    return host, port


def _read_block(conn: socket.socket, timeout: float, max_size: int) -> bytes:
    conn.settimeout(timeout)
    data = b""
    while b"\r\n\r\n" not in data and len(data) < max_size:
        chunk = conn.recv(4096)
        if not chunk:
            break
        data += chunk
    return data


def _parse_framing_headers(header_lines: list[str]) -> tuple[int, int | None, str | None]:
    """Validate Content-Length / Transfer-Encoding strictly (fail-closed).

    Returns `(content_length, error_status, error_detail)`.
    """
    te_vals: list[str] = []
    cl_vals: list[str] = []
    for line in header_lines:
        if ":" not in line:
            continue
        name, val = line.split(":", 1)
        lname = name.strip().lower()
        if lname == "transfer-encoding":
            te_vals.append(val.strip())
        elif lname == "content-length":
            cl_vals.append(val.strip())

    if te_vals and cl_vals:
        return 0, 400, "ambiguous framing: Content-Length with Transfer-Encoding"
    if te_vals:
        return 0, 501, "Transfer-Encoding not supported"
    if len(cl_vals) > 1:
        return 0, 400, "duplicate Content-Length"
    if len(cl_vals) == 1:
        raw_cl = cl_vals[0]
        if not raw_cl or not raw_cl.isascii() or not raw_cl.isdigit():
            return 0, 400, "invalid Content-Length"
        return int(raw_cl), None, None
    return 0, None, None


def _copy(src: socket.socket, dst: socket.socket, stop: threading.Event) -> None:
    """Copy bytes from `src` to `dst` until `src` reaches EOF or `stop` is set.

    Never abortively shuts down `dst`: the other direction may still be
    delivering data (e.g. the client is waiting for the response body while it
    has finished sending its request). Coordination is left to the caller.
    """
    src.settimeout(_RELAY_TIMEOUT)
    dst.settimeout(_RELAY_TIMEOUT)
    try:
        while not stop.is_set():
            try:
                chunk = src.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            if not chunk:
                break
            try:
                dst.sendall(chunk)
            except OSError:
                break
    except OSError:
        pass
    finally:
        stop.set()


class _ProxyHandler(socketserver.BaseRequestHandler):
    """Handle one proxied client connection."""

    def handle(self) -> None:
        conn = self.request
        conn.settimeout(_READ_TIMEOUT)
        raw = _read_block(conn, _READ_TIMEOUT, _MAX_HEADER_BYTES)
        if not raw:
            return
        try:
            if b"\r\n\r\n" not in raw:
                self._reject(conn, 400, "incomplete request headers")
                return
            head_bytes, body_remainder = raw.split(b"\r\n\r\n", 1)
            header_section = head_bytes.decode("utf-8", "replace")
            header_lines = header_section.split("\r\n")
            first_line = header_lines[0]
            parts = first_line.split(None, 2)
            if len(parts) < 2:
                self._reject(conn, 400, "malformed request line")
                return
            method = parts[0].upper()
            target = parts[1]

            if method == "CONNECT":
                self._handle_connect(conn, target)
                return

            if method not in ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
                self._reject(conn, 405, "method not allowed")
                return

            parsed = urllib.parse.urlsplit(target)
            scheme = (parsed.scheme or "http").lower()
            if scheme not in ("http", "https"):
                self._reject(conn, 400, "unsupported scheme")
                return
            host = parsed.hostname
            if not host:
                self._reject(conn, 400, "no host")
                return
            port = parsed.port or (443 if scheme == "https" else 80)
            path = urllib.parse.urlunsplit(
                ("", "", parsed.path or "/", parsed.query, parsed.fragment)
            )
            if not path:
                path = "/"

            pinned_ip, err = validate_destination(host, port)
            if err is not None:
                self._reject(conn, 403, err)
                return

            content_length, frame_err_status, frame_err_detail = _parse_framing_headers(header_lines[1:])
            if frame_err_status is not None:
                self._reject(conn, frame_err_status, frame_err_detail or "invalid framing")
                return

            body = b""
            if content_length > 0:
                body = body_remainder[:content_length]
                if len(body) < content_length:
                    conn.settimeout(_READ_TIMEOUT)
                    while len(body) < content_length:
                        chunk = conn.recv(min(65536, content_length - len(body)))
                        if not chunk:
                            return
                        body += chunk

            req_lines = [f"{method} {path} HTTP/1.1"]
            host_set = False
            for line in header_lines[1:]:
                if line.lower().startswith("host:"):
                    req_lines.append(f"Host: {host}" + (f":{port}" if port not in (80, 443) else ""))
                    host_set = True
                else:
                    req_lines.append(line)
            if not host_set:
                req_lines.insert(1, f"Host: {host}" + (f":{port}" if port not in (80, 443) else ""))
            req_lines.append("Connection: close")
            request_head = ("\r\n".join(req_lines) + "\r\n\r\n").encode("utf-8", "replace")

            dest = socket.create_connection((pinned_ip, port), timeout=_READ_TIMEOUT)
            dest.settimeout(_READ_TIMEOUT)
            try:
                dest.sendall(request_head + body)
            except OSError:
                dest.close()
                self._reject(conn, 502, "upstream connect failed")
                return
            self._pump_one_way(dest, conn)
        except (OSError, ValueError) as exc:
            self._reject(conn, 502, f"proxy error: {exc}")
        finally:
            try:
                conn.close()
            except OSError:
                pass

    # -- CONNECT (HTTPS / WSS tunnel) -------------------------------------
    def _handle_connect(self, conn: socket.socket, authority: str) -> None:
        try:
            host, port = _parse_authority(authority)
        except (ValueError, IndexError):
            self._reject(conn, 400, "malformed CONNECT authority")
            return
        pinned_ip, err = validate_destination(host, port)
        if err is not None:
            self._reject(conn, 403, err)
            return
        try:
            dest = socket.create_connection((pinned_ip, port), timeout=_READ_TIMEOUT)
        except OSError:
            self._reject(conn, 502, "upstream connect failed")
            return
        try:
            conn.sendall(b"HTTP/1.1 200 Connection established\r\nProxy-Agent: gemini-pc-agent-egress\r\n\r\n")
        except OSError:
            dest.close()
            return
        self._relay(conn, dest)

    # -- responses ---------------------------------------------------------
    def _reject(self, conn: socket.socket, status: int, detail: str) -> None:
        body = f"proxy error: {detail}\r\n".encode("utf-8", "replace")
        resp = (
            f"HTTP/1.1 {status} {detail}\r\n"
            f"Content-Type: text/plain\r\n"
            f"Content-Length: {len(body)}\r\n"
            f"Connection: close\r\n"
            f"\r\n"
        ).encode("utf-8", "replace") + body
        try:
            conn.sendall(resp)
        except OSError:
            pass

    def _relay(self, client: socket.socket, dest: socket.socket) -> None:
        """Bidirectional relay (used for CONNECT tunnels)."""
        stop = threading.Event()
        t1 = threading.Thread(target=_copy, args=(client, dest, stop), daemon=True)
        t2 = threading.Thread(target=_copy, args=(dest, client, stop), daemon=True)
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        try:
            client.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            dest.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def _pump_one_way(self, src: socket.socket, dst: socket.socket) -> None:
        """Pump bytes from `src` to `dst` until `src` reaches EOF (HTTP response)."""
        src.settimeout(_RELAY_TIMEOUT)
        dst.settimeout(_RELAY_TIMEOUT)
        try:
            while True:
                try:
                    chunk = src.recv(65536)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if not chunk:
                    break
                try:
                    dst.sendall(chunk)
                except OSError:
                    break
        except OSError:
            pass


class ThreadingTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


class EgressProxy:
    """Local egress proxy with an explicit start/stop lifecycle.

    Use as a context manager or call start()/stop() explicitly. The proxy
    listens on 127.0.0.1 only and never exposes a public port.
    """

    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT):
        self._host = host
        self._port = port
        self._server: Optional[ThreadingTCPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    @property
    def port(self) -> Optional[int]:
        if self._server is None:
            return None
        return self._server.server_address[1]

    def start(self) -> int:
        with self._lock:
            if self._server is not None:
                return self.port or 0
            self._server = ThreadingTCPServer((self._host, self._port), _ProxyHandler)
            self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
            self._thread.start()
            return self.port or 0

    def stop(self, timeout: float = 5.0) -> None:
        with self._lock:
            server = self._server
            self._server = None
            self._thread = None
        if server is not None:
            try:
                server.shutdown()
            except OSError:
                pass
            try:
                server.server_close()
            except OSError:
                pass

    def __enter__(self) -> "EgressProxy":
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()
