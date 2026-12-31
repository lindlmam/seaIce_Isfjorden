"""Copy every zip in raw/ that Nextcloud does not have yet. Never overwrites or deletes there.

Settings come from the environment (repository secrets on GitHub):
NEXTCLOUD_URL, NEXTCLOUD_USERNAME, NEXTCLOUD_APP_PASSWORD
"""
import base64
import json
import os
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, unquote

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

    def sizes(self, folder):
        """{file name: size} for one folder."""
        reply = self.request("PROPFIND", self.files + quote(folder), headers={"Depth": "1"})
        found = {}
        for item in ET.fromstring(reply).iter("{DAV:}response"):
            size = item.find(".//{DAV:}getcontentlength")
            if size is not None and size.text:
                found[unquote(item.find("{DAV:}href").text).rsplit("/", 1)[-1]] = int(size.text)
        return found

    def upload(self, path, content):
        self.request("PUT", self.files + quote(path), content,
                     {"If-None-Match": "*", "Content-Type": "application/zip"})


def sync(cloud, root=ROOT):
    """Upload what is missing. Returns (uploaded names, names whose copy differs in size)."""
    parts = FOLDER.split("/")
    for i in range(1, len(parts) + 1):
        cloud.make_folder("/".join(parts[:i]))
    uploaded, different = [], []
    for year in sorted(p for p in (root / "raw").iterdir() if p.is_dir()):
        folder = f"{FOLDER}/{year.name}"
        cloud.make_folder(folder)
        there = cloud.sizes(folder)
        for f in sorted(year.glob("*.zip")):
            if f.name not in there:
                cloud.upload(f"{folder}/{f.name}", f.read_bytes())
                uploaded.append(f.name)
        there = cloud.sizes(folder)
        different += [f.name for f in year.glob("*.zip") if there.get(f.name) != f.stat().st_size]
    return uploaded, different


def main():
    values = [os.environ.get(k, "") for k in SETTINGS]
    if not all(values):
        missing = [k for k, v in zip(SETTINGS, values) if not v]
        print("Nextcloud is not set up yet, skipping. Missing: " + ", ".join(missing))
        return
    try:
        uploaded, different = sync(Nextcloud(*values))
    except urllib.error.HTTPError as e:
        hint = " Check the username and app password." if e.code in (401, 403) else ""
        sys.exit(f"Nextcloud answered {e.code} {e.reason}.{hint}")
    except urllib.error.URLError as e:
        sys.exit(f"Could not reach Nextcloud: {e.reason}")
    print(f"uploaded {len(uploaded)} new chart(s) to Nextcloud")
    if different:
        sys.exit("Copies on Nextcloud differ in size: " + ", ".join(different))


if __name__ == "__main__":
    main()
