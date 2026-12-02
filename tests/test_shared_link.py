import os
import ssl
import subprocess
from urllib.error import URLError

import pytest

from arc import shared_link


def test_validates_offered_origins():
    assert shared_link.server_origin("https://arc.example:444") == "https://arc.example:444"
    for value in ("https://arc.example/", "https://arc.example:443", "https://arc.example:0",
                  "https://a@arc.example", "https://arc.example?id=x", "http://arc.example",
                  "https://127.0.0.1", "https://arc.example/path"):
        assert shared_link.server_origin(value) is None


def test_p256_code_and_signature(tmp_path):
    executable = shared_link.openssl_path()
    if not executable:
        pytest.skip("the system OpenSSL CLI is unavailable")
    key = shared_link.OpenSSLKey(executable)
    assert len(key.public) == 65 and key.public[0] == 4
    assert shared_link.numeric_code(key.public).isdigit() and len(shared_link.numeric_code(key.public)) == 8
    message = b"arc-device-claim-v1\nhttps://arc.example\nrequest\noffer\nchallenge"
    public, signature = tmp_path / "public.der", tmp_path / "signature.der"
    public.write_bytes(shared_link.P256_SPKI + key.public)
    signature.write_bytes(key.sign(message))
    subprocess.run([executable, "dgst", "-sha256", "-keyform", "DER", "-verify", str(public),
                    "-signature", str(signature)], input=message, check=True, capture_output=True)


def test_windows_der_canonicalizes_unsigned_integers():
    from arc.shared_link_windows import _der_signature
    assert _der_signature(bytes(31) + b"\x01" + bytes(31) + b"\x80") == bytes.fromhex("300702010102020080")


@pytest.mark.skipif(os.name != "nt", reason="requires Windows CNG")
def test_windows_pairing_signature():
    pytest.importorskip("cryptography")
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    key = shared_link.device_key_factory()()
    public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), key.public)
    message = b"arc-device-claim-v1\nhttps://arc.example\nrequest\noffer\nchallenge"
    public.verify(key.sign(message), message, ec.ECDSA(hashes.SHA256()))


def test_retries_collision_and_refuses_a_different_numeric_code(monkeypatch):
    class Key:
        public = bytes([4]) + bytes(64)

    client = shared_link.SharedLink("https://link.example", Key)
    calls = []

    def post(origin, path, payload):
        calls.append((origin, path, payload))
        if len(calls) == 1:
            return 409, {}
        return 201, {"code": "not the numeric code", "request_id": "a" * 64,
                     "poll_secret": "b" * 64, "interval": 3, "expires_in": 300}

    monkeypatch.setattr(client, "_post", post)
    with pytest.raises(shared_link.LinkError):
        client.start()
    assert len(calls) == 2
    assert calls[1][2] == {"device": "Kodi", "public_key": Key.public.hex(), "format": "numeric"}


def test_start_preserves_http_status_without_exposing_response(monkeypatch):
    class Key:
        public = bytes([4]) + bytes(64)

    client = shared_link.SharedLink("https://link.example", Key)
    monkeypatch.setattr(client, "_post", lambda *_: (503, {"ignored": "test fixture"}))
    with pytest.raises(shared_link.LinkError) as failure:
        client.start()
    assert (failure.value.reason, failure.value.status, str(failure.value)) == ("http", 503, "http")


def test_start_classifies_certificate_verification_error():
    class Key:
        public = bytes([4]) + bytes(64)

    class Opener:
        def open(self, *_args, **_kwargs):
            raise URLError(ssl.SSLCertVerificationError("test certificate details"))

    client = shared_link.SharedLink("https://link.example", Key, opener=Opener())
    with pytest.raises(shared_link.LinkError, match="^certificate$"):
        client.start()


def test_start_classifies_native_key_error():
    def unavailable():
        raise OSError("test platform details")

    client = shared_link.SharedLink("https://link.example", unavailable)
    with pytest.raises(shared_link.LinkError, match="^key$"):
        client.start()
