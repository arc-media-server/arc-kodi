"""Ephemeral P-256 keys on Windows using the built-in CNG provider."""

from contextlib import ExitStack
import ctypes
from ctypes import wintypes
import hashlib
import weakref


def _der_signature(signature):
    """CNG emits two fixed-width unsigned integers. Arc expects ASN.1 DER."""
    def integer(value):
        value = value.lstrip(b"\0") or b"\0"
        if value[0] & 0x80:
            value = b"\0" + value
        return bytes((2, len(value))) + value

    encoded = integer(signature[:32]) + integer(signature[32:])
    return bytes((0x30, len(encoded))) + encoded


class WindowsKey:
    def __init__(self):
        api = ctypes.WinDLL("bcrypt.dll")
        handle = wintypes.HANDLE
        ulong = wintypes.ULONG
        ulong_out = ctypes.POINTER(ulong)
        buffer = ctypes.c_void_p
        signatures = {
            "BCryptOpenAlgorithmProvider": (ctypes.POINTER(handle), wintypes.LPCWSTR, wintypes.LPCWSTR, ulong),
            "BCryptCloseAlgorithmProvider": (handle, ulong),
            "BCryptGenerateKeyPair": (handle, ctypes.POINTER(handle), ulong, ulong),
            "BCryptFinalizeKeyPair": (handle, ulong),
            "BCryptDestroyKey": (handle,),
            "BCryptExportKey": (handle, handle, wintypes.LPCWSTR, buffer, ulong, ulong_out, ulong),
            "BCryptSignHash": (handle, buffer, buffer, ulong, buffer, ulong, ulong_out, ulong),
        }
        for name, args in signatures.items():
            function = getattr(api, name)
            function.argtypes = args
            function.restype = ctypes.c_long  # NTSTATUS

        provider, key = handle(), handle()
        with ExitStack() as cleanup:
            self._check(api.BCryptOpenAlgorithmProvider(ctypes.byref(provider), "ECDSA_P256", None, 0))
            cleanup.callback(api.BCryptCloseAlgorithmProvider, provider, 0)
            self._check(api.BCryptGenerateKeyPair(provider, ctypes.byref(key), 256, 0))
            cleanup.callback(api.BCryptDestroyKey, key)
            self._check(api.BCryptFinalizeKeyPair(key, 0))
            blob = ctypes.create_string_buffer(72)
            size = ulong()
            self._check(api.BCryptExportKey(key, None, "ECCPUBLICBLOB", blob, len(blob), ctypes.byref(size), 0))
            if size.value != len(blob) or blob.raw[:8] != b"ECS1\x20\0\0\0":
                raise OSError("Invalid Windows P-256 public key")
            self.public = b"\x04" + blob.raw[8:]
            self._sign = api.BCryptSignHash
            self._key = key
            # Keep the private key inside the provider and release it when pairing drops the key.
            weakref.finalize(self, cleanup.pop_all().close)

    @staticmethod
    def _check(status):
        if status != 0:
            raise OSError("Windows device cryptography failed")

    def sign(self, message):
        digest = hashlib.sha256(message).digest()
        signature = ctypes.create_string_buffer(64)
        size = wintypes.ULONG()
        self._check(self._sign(self._key, None, digest, len(digest), signature, len(signature), ctypes.byref(size), 0))
        if size.value != len(signature):
            raise OSError("Invalid Windows P-256 signature")
        return _der_signature(signature.raw)
