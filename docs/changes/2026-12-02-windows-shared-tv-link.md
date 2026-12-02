# Shared TV linking on Windows

Kodi's staging pilot can now generate and sign with a temporary P-256 key on
Windows using the built-in CNG provider. Windows users can enable **Shared
device linking (staging pilot)** in the add-on settings and choose **Link
with phone** on the server setup screen. Windows requires no extra crypto
install. The private key stays with Windows for the duration of pairing.

The Windows CI test verifies the public point and signed challenge with an
independent implementation. No Kodi device was used for the check.
