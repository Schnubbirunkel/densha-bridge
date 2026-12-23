"""Holt ViGEmClient.dll (MIT, Nefarius) aus dem vgamepad-Paket nach vendor/."""
import hashlib
import io
import tarfile
import urllib.request
from pathlib import Path

URL = ("https://files.pythonhosted.org/packages/06/a5/990701a89ea8d7528a269c2be1ba71d888de38a762a1"
       "b0f8d8eae4c2be62/vgamepad-0.2.0.tar.gz")
SHA256 = "6ac247e6441e194a0277b46f6f9abc02d7995de5ed8dc495b67eddd214364a88"

data = urllib.request.urlopen(URL, timeout=60).read()
if hashlib.sha256(data).hexdigest() != SHA256:
    raise SystemExit("checksum mismatch")
out = Path(__file__).resolve().parent.parent / "vendor"
out.mkdir(exist_ok=True)
with tarfile.open(fileobj=io.BytesIO(data)) as tar:
    dll = tar.extractfile("vgamepad-0.2.0/vgamepad/win/vigem/client/x64/ViGEmClient.dll").read()
(out / "ViGEmClient.dll").write_bytes(dll)
