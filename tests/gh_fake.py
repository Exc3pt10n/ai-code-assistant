"""Nachgebaute GitHub-API für Tests: Repositories sind echte (leere oder gefüllte) Git-Repos auf der Platte."""
import base64
import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TOKEN = "ghp_testschluessel"


class FakeGitHub:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.repos: dict[str, dict] = {}
        self.files: dict[str, dict[str, str]] = {}
        self.runs: dict[str, list[dict]] = {}          # full_name -> GitHub-Actions-Läufe (neueste zuerst)
        self.releases: dict[str, dict] = {}            # full_name -> neuestes Release
        self.patched: list[tuple[str, dict]] = []
        gh = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj, headers=None):
                b = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(b)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(b)

            def _authed(self):
                if self.headers.get("Authorization") != f"Bearer {TOKEN}":
                    self._send(401, {"message": "Bad credentials"})
                    return False
                return True

            def do_GET(self):
                if not self._authed():
                    return
                path = self.path.split("?")[0]
                if path == "/user":
                    return self._send(200, {"login": "tester", "id": 7, "name": "Test Person", "avatar_url": ""},
                                      {"X-OAuth-Scopes": "repo, workflow"})
                if path == "/user/repos":
                    return self._send(200, list(gh.repos.values()))
                if path.startswith("/repos/") and path.count("/") == 3:
                    full = path[len("/repos/"):]
                    if full not in gh.repos:
                        return self._send(404, {"message": "Not Found"})
                    r = gh.repos[full]
                    return self._send(200, {**r, "visibility": "private" if r["private"] else "public",
                                            "archived": False, "size": 0,
                                            "permissions": {"admin": True, "push": True, "pull": True}})
                if path.startswith("/repos/") and path.endswith("/actions/runs"):
                    full = path[len("/repos/"):-len("/actions/runs")]
                    q = self.path.partition("?")[2]
                    runs = gh.runs.get(full, [])
                    if "branch=" in q:
                        br = q.split("branch=")[1].split("&")[0]
                        runs = [r for r in runs if r.get("head_branch") == br]
                    return self._send(200, {"total_count": len(runs), "workflow_runs": runs[:1]})
                if path.startswith("/repos/") and path.endswith("/releases/latest"):
                    full = path[len("/repos/"):-len("/releases/latest")]
                    if full not in gh.releases:
                        return self._send(404, {"message": "Not Found"})
                    return self._send(200, gh.releases[full])
                if path.startswith("/repos/") and "/contents" in path:
                    full, _, rest = path[len("/repos/"):].partition("/contents")
                    files = gh.files.get(full)
                    if files is None:
                        return self._send(404, {"message": "Not Found"})
                    rest = rest.strip("/")
                    if rest in files:
                        return self._send(200, {"type": "file", "size": len(files[rest]), "encoding": "base64",
                                                "content": base64.b64encode(files[rest].encode()).decode()})
                    entries = sorted({(k[len(rest) + 1 if rest else 0:].split("/")[0],
                                       "dir" if "/" in k[len(rest) + 1 if rest else 0:] else "file")
                                      for k in files if not rest or k.startswith(rest + "/")})
                    if not entries:
                        return self._send(404, {"message": "Not Found"})
                    return self._send(200, [{"name": n, "type": t, "size": 1} for n, t in entries])
                self._send(404, {"message": "Not Found"})

            def do_POST(self):
                if self.path in ("/login/device/code", "/login/oauth/access_token"):
                    import urllib.parse as _up
                    form = dict(_up.parse_qsl(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()))
                    if form.get("client_id") != "test-client":
                        return self._send(200, {"error": "incorrect_client_credentials"})
                    if self.path == "/login/device/code":
                        gh.device_polls = 0
                        return self._send(200, {"device_code": "dev-123", "user_code": "ABCD-1234",
                                                "verification_uri": "https://github.com/login/device",
                                                "interval": 0, "expires_in": 60})
                    gh.device_polls += 1
                    if gh.device_polls < 2 or getattr(gh, "hold", False):
                        return self._send(200, {"error": "authorization_pending"})
                    if getattr(gh, "deny_login", False):
                        return self._send(200, {"error": "access_denied"})
                    return self._send(200, {"access_token": TOKEN, "token_type": "bearer", "scope": "repo,workflow"})
                if not self._authed():
                    return
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                if self.path == "/user/repos":
                    name = body["name"]
                    if f"tester/{name}" in gh.repos:
                        return self._send(422, {"message": "Repository creation failed.",
                                                "errors": [{"message": "name already exists on this account"}]})
                    return self._send(201, gh.add_repo(name, private=body.get("private", True)))
                self._send(404, {"message": "Not Found"})

            def do_PATCH(self):
                if not self._authed():
                    return
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                full = self.path.split("?")[0][len("/repos/"):]
                if full not in gh.repos:
                    return self._send(404, {"message": "Not Found"})
                gh.patched.append((full, body))
                gh.repos[full].update({k: v for k, v in body.items() if k in ("default_branch", "description")})
                return self._send(200, gh.repos[full])

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.api = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def add_repo(self, name, private=True, files=None):
        bare = self.root / f"{name}.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
        if files:
            work = self.root / f"_work_{name}"
            subprocess.run(["git", "clone", "-q", str(bare), str(work)], check=True, capture_output=True)
            for rel, txt in files.items():
                (work / rel).parent.mkdir(parents=True, exist_ok=True)
                (work / rel).write_text(txt, encoding="utf-8")
            g = ["git", "-C", str(work), "-c", "user.name=t", "-c", "user.email=t@t"]
            subprocess.run(g + ["add", "-A"], check=True)
            subprocess.run(g + ["commit", "-q", "-m", "init"], check=True)
            subprocess.run(g + ["push", "-q", "origin", "HEAD:main"], check=True, capture_output=True)
            self.files[f"tester/{name}"] = dict(files)
        repo = {"full_name": f"tester/{name}", "name": name, "private": private, "description": "",
                "updated_at": "2026-12-15T10:00:00Z", "clone_url": str(bare),
                "html_url": f"https://github.com/tester/{name}", "default_branch": "main"}
        self.repos[repo["full_name"]] = repo
        return repo

    def close(self):
        self.srv.shutdown()
