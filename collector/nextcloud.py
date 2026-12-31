"""Move the zips in raw/ to Nextcloud. Never overwrites or deletes anything there.

A zip leaves raw/ only after it was downloaded again from Nextcloud and matched.
If Nextcloud is unreachable, it stays in raw/, is committed, and is tried next time.

Settings come from the environment (repository secrets on GitHub):
NEXTCLOUD_URL, NEXTCLOUD_USERNAME, NEXTCLOUD_APP_PASSWORD
"""
import base64
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

from collector.collect import ROOT

FOLDER = "3_data/seaIceCharts"
SETTINGS = ("NEXTCLOUD_URL", "NEXTCLOUD_USERNAME", "NEXTCLOUD_APP_PASSWORD")


class Nextcloud:
    def __init__(self, url, username, password):
        self.url = url.strip().rstrip("/")
        if not self.url.startswith(("https://", "http://127.0.0.1:")):
            raise ValueError("NEXTCLOUD_URL must start with https://")
        login = f"{username.strip()}:{password.strip()}".encode()
        self.auth = "Basic " + base64.b64encode(login).decode()
        # The file address needs the account's id, which can differ from the login name.
        reply = self.request("GET", "/ocs/v2.php/cloud/user?format=json", headers={"OCS-APIRequest": "true"})
        self.files = "/remote.php/dav/files/" + quote(json.loads(reply)["ocs"]["data"]["id"]) + "/"

    def request(self, method, path, body=None, headers=None):
        req = urllib.request.Request(self.url + path, data=body, method=method,
                                     headers={"Authorization": self.auth, **(headers or {})})
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.read()

    def make_folder(self, path):
        try:
            self.request("MKCOL", self.files + quote(path))
        except urllib.error.HTTPError as e:
            if e.code != 405:  # 405: it exists already
                raise

    def download(self, path):
        """The file's content, or None if it is not there."""
        try:
            return self.request("GET", self.files + quote(path))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise

    def upload(self, path, content):
        self.request("PUT", self.files + quote(path), content,
                     {"If-None-Match": "*", "Content-Type": "application/zip"})


def sync(cloud, root=ROOT):
    """Returns (moved names, names that exist on Nextcloud with other content)."""
    waiting = sorted((root / "raw").glob("*/*.zip"))
    moved, different = [], []
    for f in waiting:
        folder = f"{FOLDER}/{f.parent.name}"
        path, content = f"{folder}/{f.name}", f.read_bytes()
        there = cloud.download(path)
        if there is None:
            parts = folder.split("/")
            for i in range(1, len(parts) + 1):
                cloud.make_folder("/".join(parts[:i]))
            cloud.upload(path, content)
            there = cloud.download(path)
        if there == content:
            f.unlink()
            moved.append(f.name)
        else:
            different.append(f.name)
    return moved, different


def main():
    values = [os.environ.get(k, "") for k in SETTINGS]
    if not all(values):
        missing = [k for k, v in zip(SETTINGS, values) if not v]
        print("Nextcloud is not set up yet, skipping. Missing: " + ", ".join(missing))
        return
    try:
        moved, different = sync(Nextcloud(*values))
    except urllib.error.HTTPError as e:
        hint = " Check the username and app password." if e.code in (401, 403) else ""
        sys.exit(f"Nextcloud answered {e.code} {e.reason}.{hint}")
    except OSError as e:  # includes timeouts and refused connections
        sys.exit(f"Could not reach Nextcloud: {getattr(e, 'reason', e)}")
    print(f"moved {len(moved)} chart(s) to Nextcloud")
    if different:
        sys.exit("Nextcloud has other content under these names, so they stay in raw/: " + ", ".join(different))


if __name__ == "__main__":
    main()
