"""Shared TV pairing. Use the system crypto provider and keep the temporary key in memory."""

import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
from functools import partial
from urllib import error, parse, request

from .api import ArcAPI

PILOT_BUILD = False
STAGING_ORIGIN = "https://link-staging.arcmediaserver.org"
IDENTIFIER = re.compile(r"[0-9a-f]{64}")
HOSTNAME = re.compile(r"[a-z0-9.-]+\.[a-z][a-z0-9-]*")
P256_SPKI = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d030107034200")


class LinkError(Exception):
    """A shared link could not be completed. Reason and status are safe to show."""

    def __init__(self, reason, status=None):
        super().__init__(reason)
        self.reason = reason
        self.status = status


def server_origin(value):
    """Validate the canonical HTTPS origin that will be displayed and signed."""
    if not isinstance(value, str):
        return None
    try:
        url = parse.urlsplit(value)
        host = url.hostname
        port = url.port
    except ValueError:
        return None
    if url.scheme != "https" or not host or not HOSTNAME.fullmatch(host):
        return None
    canonical = "https://" + host + (":%d" % port if port is not None and port != 443 else "")
    return canonical if value == canonical and port != 0 else None


def numeric_code(key):
    digest = hashlib.sha256(b"arc-device-verification-v1\n" + key).digest()
    return "%08d" % (int.from_bytes(digest[:6], "big") % 100000000)


def identifier(value):
    return isinstance(value, str) and IDENTIFIER.fullmatch(value) is not None


def openssl_path():
    return shutil.which("openssl") if os.name == "posix" and os.path.isdir("/dev/fd") else None


def device_key_factory():
    if os.name == "nt":
        from .shared_link_windows import WindowsKey
        return WindowsKey
    executable = openssl_path()
    return partial(OpenSSLKey, executable) if executable else None


class OpenSSLKey:
    def __init__(self, executable):
        self.executable = executable
        self._private = self._run(["genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"])
        public = self._run(["pkey", "-pubout", "-outform", "DER"], self._private)
        if len(public) != len(P256_SPKI) + 65 or not public.startswith(P256_SPKI + b"\x04"):
            raise LinkError("key")
        self.public = public[len(P256_SPKI):]

    def _run(self, args, data=None, pass_fds=()):
        try:
            return subprocess.run([self.executable] + args, input=data, check=True, timeout=5,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, pass_fds=pass_fds).stdout
        except (OSError, subprocess.SubprocessError):
            raise LinkError("key") from None

    def sign(self, message):
        # The signing process reads the key from an anonymous pipe, and the message from stdin.
        read_fd, write_fd = os.pipe()
        try:
            try:
                os.write(write_fd, self._private)
            finally:
                os.close(write_fd)
            return self._run(["dgst", "-sha256", "-sign", "/dev/fd/%d" % read_fd], message, (read_fd,))
        finally:
            os.close(read_fd)


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class SharedLink:
    def __init__(self, origin, key_factory, opener=None):
        self.origin = server_origin(origin)
        self.key_factory = key_factory
        self.opener = opener or request.build_opener(_NoRedirect())
        if not self.origin or not key_factory:
            raise LinkError("unavailable")

    def _post(self, origin, path, payload):
        req = request.Request(origin + path, data=json.dumps(payload).encode("utf-8"),
                              headers={"Content-Type": "application/json", "Accept": "application/json",
                                       "User-Agent": "Arc for Kodi"})
        try:
            with self.opener.open(req, timeout=10) as response:
                data = response.read(8193)
                if len(data) > 8192:
                    raise LinkError("response")
                value = json.loads(data)
                if not isinstance(value, dict):
                    raise LinkError("response")
                return response.status, value
        except error.HTTPError as failure:
            with failure:
                return failure.code, {}
        except OSError as failure:
            cause = failure.reason if isinstance(failure, error.URLError) else failure
            kind = "certificate" if isinstance(cause, ssl.SSLCertVerificationError) else "network"
            raise LinkError(kind) from None
        except ValueError:
            raise LinkError("response") from None

    @staticmethod
    def _expect(status, expected):
        if status != expected:
            raise LinkError("http", status)

    @staticmethod
    def _key_operation(operation):
        try:
            return operation()
        except (OSError, RuntimeError):
            raise LinkError("key") from None

    def start(self):
        for _ in range(3):
            key = self._key_operation(self.key_factory)
            code = numeric_code(key.public)
            status, data = self._post(self.origin, "/v1/pairings/start",
                                      {"device": "Kodi", "public_key": key.public.hex(), "format": "numeric"})
            if status == 409:
                continue
            self._expect(status, 201)
            ttl, interval = data.get("expires_in"), data.get("interval")
            if (data.get("code") != code or not identifier(data.get("request_id"))
                    or not identifier(data.get("poll_secret")) or type(ttl) is not int or not 1 <= ttl <= 300
                    or type(interval) is not int or not 1 <= interval <= 60):
                raise LinkError("response")
            return key, data
        raise LinkError("http", 409)

    def poll(self, pairing):
        status, data = self._post(self.origin, "/v1/pairings/poll",
                                  {name: pairing[name] for name in ("request_id", "poll_secret")})
        if status in (202, 404, 429, 503):
            return status, None
        self._expect(status, 200)
        origin, offer = server_origin(data.get("origin")), data.get("offer_id")
        if not origin or not identifier(offer):
            raise LinkError("response")
        return status, (origin, offer)

    def claim(self, key, pairing, origin, offer):
        path = "/api/v1/auth/link/shared/"
        status, data = self._post(origin, path + "challenge", {"offer_id": offer})
        self._expect(status, 200)
        challenge = data.get("challenge")
        if not identifier(challenge):
            raise LinkError("response")
        message = "\n".join(("arc-device-claim-v1", origin, pairing["request_id"], offer, challenge)).encode("utf-8")
        signature = self._key_operation(lambda: key.sign(message))
        status, data = self._post(origin, path + "claim", {"offer_id": offer, "signature": signature.hex()})
        self._expect(status, 200)
        token = data.get("token")
        if not isinstance(token, str) or not token:
            raise LinkError("response")
        api = ArcAPI(origin, token=token, opener=self.opener)
        auth = api.auth_status()
        if not isinstance(auth, dict) or not auth.get("signed_in"):
            raise LinkError("response")
        return token, auth
