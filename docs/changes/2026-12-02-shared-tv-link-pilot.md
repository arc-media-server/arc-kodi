# Link Kodi through the staging service

On Windows or a POSIX Kodi install with the OpenSSL executable, enable **Shared device linking
(staging pilot)** in the add-on settings. Choose **Link with phone** on the server setup
screen and enter the eight-digit code in the Arc staging server's **Link a Device**
page. Confirm the destination on Kodi. Direct address entry and server discovery
are still available.

The temporary P-256 key stays in memory. Kodi polls only during pairing and claims
over HTTPS on the confirmed server. The issued token uses Kodi's normal session
store. This pass uses manual codes and the confirmed HTTPS origin. QR rendering and
local route preference are future work. No real Kodi device was tested.
