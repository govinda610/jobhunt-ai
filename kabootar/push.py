"""Notifications on phones and laptops (Web Push). A push carries no text: the app on the device wakes up and asks what is
new, so nothing personal passes through Google's or Apple's servers. openssl signs; there is nothing to install."""

import base64
import json
import subprocess
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from kabootar import store

SERVICES = ("fcm.googleapis.com", "web.push.apple.com", "updates.push.services.mozilla.com", ".notify.windows.com", ".push.apple.com")


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def key_file():
    path = store.HOME / "push.pem"
    if not path.exists():
        subprocess.run(["openssl", "ecparam", "-genkey", "-name", "prime256v1", "-noout", "-out", str(path)], check=True)
        path.chmod(0o600)
    return path


def public_key():
    der = subprocess.run(["openssl", "ec", "-in", str(key_file()), "-pubout", "-outform", "DER"], check=True, capture_output=True).stdout
    return b64(der[-65:])


def signed(audience, contact):
    """The VAPID token: who is sending, for this push service, for the next 12 hours."""
    text = f"{b64(json.dumps({'typ': 'JWT', 'alg': 'ES256'}).encode())}.{b64(json.dumps({'aud': audience, 'exp': int(time.time()) + 43200, 'sub': contact}).encode())}"
    der = subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(key_file())], input=text.encode(), check=True, capture_output=True).stdout
    return f"{text}.{b64(plain_signature(der))}"


def plain_signature(der):
    """openssl writes the two numbers of an ECDSA signature as DER; the token wants 32 bytes each."""
    first = der[3]
    r, rest = der[4:4 + first], der[4 + first:]
    s = rest[2:2 + rest[1]]
    return b"".join(number.lstrip(b"\0").rjust(32, b"\0") for number in (r, s))


def known(endpoint):
    parts = urlsplit(endpoint)
    host = parts.hostname or ""
    return parts.scheme == "https" and any(host == name or (name[0] == "." and host.endswith(name)) for name in SERVICES)


def send(person, contact):
    """Wake every device of this person that asked for it. Devices that are gone are forgotten."""
    for row in store.every("SELECT endpoint FROM push WHERE person = ?", person):
        host = urlsplit(row["endpoint"])
        headers = {"TTL": "86400", "Urgency": "high", "Content-Length": "0",
                   "Authorization": f"vapid t={signed(f'{host.scheme}://{host.netloc}', contact)}, k={public_key()}"}
        try:
            urllib.request.urlopen(urllib.request.Request(row["endpoint"], b"", headers), timeout=15).close()
        except urllib.error.HTTPError as error:
            if error.code in (404, 410):
                store.run("DELETE FROM push WHERE endpoint = ?", row["endpoint"])
            else:
                print(f"push to {host.netloc}: {error.code} {error.read()[:200]}", flush=True)
        except OSError as error:
            print(f"push to {host.netloc}: {error}", flush=True)
