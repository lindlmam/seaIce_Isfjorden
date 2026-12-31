import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.error import HTTPError

import pytest

from collector.nextcloud import Nextcloud, sync

HOME = "/remote.php/dav/files/user%20id/"


@pytest.fixture
def server():
    files, folders = {}, set()

    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, body=b""):
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def handle_any(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.headers["Authorization"] != "Basic " + base64.b64encode(b"me@x.no:pw").decode():
                return self.reply(401)
            if self.path.startswith("/ocs/"):
                return self.reply(200, json.dumps({"ocs": {"data": {"id": "user id"}}}).encode())
            assert self.path.startswith(HOME)
            path = self.path.removeprefix(HOME)
            parent = path.rpartition("/")[0]
            if self.command == "MKCOL":
                if path in folders:
                    return self.reply(405)
                if parent and parent not in folders:
                    return self.reply(409)
                folders.add(path)
                return self.reply(201)
            if self.command == "PUT":
                if path in files:
                    return self.reply(412)
                files[path] = body
                return self.reply(201)
            rows = f"<d:response><d:href>{self.path}/</d:href></d:response>" + "".join(
                f"<d:response><d:href>{HOME}{p}</d:href><d:propstat><d:prop><d:getcontentlength>{len(c)}"
                "</d:getcontentlength></d:prop></d:propstat></d:response>"
                for p, c in files.items() if p.startswith(path + "/"))
            self.reply(207, f'<d:multistatus xmlns:d="DAV:">{rows}</d:multistatus>'.encode())

        do_GET = do_PUT = do_MKCOL = do_PROPFIND = handle_any

        def log_message(self, *a):
            pass

    s = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}", files
    s.shutdown()


@pytest.fixture
def root(tmp_path):
    (tmp_path / "raw/2027").mkdir(parents=True)
    (tmp_path / "raw/2027/a.zip").write_bytes(b"one")
    return tmp_path


def test_uploads_only_what_is_missing(server, root):
    url, files = server
    cloud = Nextcloud(url + "/", "me@x.no", "pw")
    assert sync(cloud, root) == (["a.zip"], [])
    (root / "raw/2027/b.zip").write_bytes(b"two")
    assert sync(cloud, root) == (["b.zip"], [])
    assert sync(cloud, root) == ([], [])
    assert files == {"3_data/seaIceCharts/2027/a.zip": b"one", "3_data/seaIceCharts/2027/b.zip": b"two"}


def test_differing_copy_is_reported_and_left_alone(server, root):
    url, files = server
    files["3_data/seaIceCharts/2027/a.zip"] = b"other content"
    assert sync(Nextcloud(url, "me@x.no", "pw"), root) == ([], ["a.zip"])
    assert files["3_data/seaIceCharts/2027/a.zip"] == b"other content"


def test_wrong_password(server):
    with pytest.raises(HTTPError):
        Nextcloud(server[0], "me@x.no", "wrong")


def test_refuses_unencrypted_address():
    with pytest.raises(ValueError):
        Nextcloud("http://example.org", "me", "pw")
