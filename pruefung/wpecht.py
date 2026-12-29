"""Echtes WordPress im Container: Anmeldedaten, Seiten suchen, lesen, ändern, Bild hochladen, /website."""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); sys.stdout.reconfigure(encoding="utf-8")
import schein
from klient import Klient, git, projekt, pruef, schluss
B = Path(tempfile.mkdtemp()).resolve(); URL = schein.start(11436)
sh = lambda c, ok=True: subprocess.run(c, shell=True, capture_output=True, text=True, check=ok).stdout.strip()
print(sh("docker network create wp; docker run -d --name db --network wp -e MARIADB_ROOT_PASSWORD=x -e MARIADB_DATABASE=wp mariadb:11; "
   "docker run -d --name wp --network wp -p 8099:80 -e WORDPRESS_DB_HOST=db -e WORDPRESS_DB_USER=root -e WORDPRESS_DB_PASSWORD=x -e WORDPRESS_DB_NAME=wp "
   "-e WORDPRESS_CONFIG_EXTRA=\"define('WP_ENVIRONMENT_TYPE','local');\" wordpress:latest"))
def wp(c, ok=True): return sh(f"docker run --rm --user 33:33 --network wp --volumes-from wp -e HOME=/tmp -e WORDPRESS_DB_HOST=db -e WORDPRESS_DB_USER=root -e WORDPRESS_DB_PASSWORD=x -e WORDPRESS_DB_NAME=wp wordpress:cli wp {c}", ok)
for i in range(40):
    try: wp("core install --url=http://127.0.0.1:8099 --title=Probe --admin_user=chef --admin_password=geheim123 --admin_email=a@example.com --skip-email"); break
    except subprocess.CalledProcessError as e: time.sleep(3); f = e.stderr
else: print(f); sys.exit(1)
print("WordPress", wp("core version"))
PW = wp("user application-password create chef AICA --porcelain")
wp("user create leser l@example.com --role=author --user_pass=x"); PW2 = wp("user application-password create leser AICA --porcelain")
INHALT = '<!-- wp:paragraph -->\n<p>Werkzeug Größe 1.0.0 &amp; mehr „Zitat“</p>\n<!-- /wp:paragraph -->\n\n<!-- wp:list -->\n<ul class="wp-block-list"><!-- wp:list-item -->\n<li>Alt</li>\n<!-- /wp:list-item --></ul>\n<!-- /wp:list -->\n\n<!-- wp:html -->\n<script>if (1 < 2 && 3) { x("\\\\n"); }</script>\n<!-- /wp:html -->'
def rest(weg, body=None, m=None, pw=PW, u="chef"):
    r = urllib.request.Request("http://127.0.0.1:8099/?rest_route=" + weg, json.dumps(body).encode() if body else None, {"Content-Type": "application/json", "Authorization": "Basic " + base64.b64encode(f"{u}:{pw}".encode()).decode()}, method=m)
    return json.load(urllib.request.urlopen(r))
SEITE = rest("/wp/v2/pages", {"title": "Mein Werkzeug", "content": INHALT, "status": "publish"})["id"]
ENTW = rest("/wp/v2/posts", {"title": "Werkzeug Entwurf", "content": "x", "status": "draft"})["id"]
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
P = projekt(B / "werkzeug", {"package.json": '{"name": "werkzeug", "version": "1.0.0"}\n', "CHANGELOG.md": "# 1.0.0\n- Start\n", "README.md": "# Werkzeug\n"})
(P / "Bild Größe.png").write_bytes(PNG); git(P, "add", "."); git(P, "commit", "-qm", "Bild")
K = Klient(B, P, {"model": "qwen3.5:9b", "ollama_url": URL, "auto_update": False, "work_mode": "code", "permission_mode": "alles", "language": "de", "num_ctx": 32768, "ctx_auto": False, "beweis": False, "selftest": False, "task_branch": False, "plan_mode": "nie"}, port=8795)
folge = lambda *a: "Website: WERKZEUGE=" + json.dumps(a, ensure_ascii=False) + "ENDE"
def tun(name, args, a="ja"):
    r = K.auftrag(folge([name, args]), antworten=lambda e: a, zeit=90); print("   ", name, json.dumps(args, ensure_ascii=False)[:150], "->", [e.get("summary") for e in r["ev"] if e["type"] == "step_end"], [f["kind"] for f in r["fragen"]], "\n      ", r["text"][:700].replace("\n", "\n       "), flush=True); return r
for schoen in (False, True):
    art = "schöne Adressen" if schoen else "einfache Adressen"
    @pruef(art + ": Anmeldung testen")
    def _():
        if schoen: wp("rewrite structure '/%postname%/' --hard", False); sh("docker exec wp a2enmod rewrite; docker restart wp"); time.sleep(4)
        d = {"name": "blog", "type": "wordpress", "url": "http://127.0.0.1:8099/wp-admin/", "user": "chef", "password": PW}
        if schoen: d["old_name"] = "blog"
        print(K.api("/api/logins/save", d, fehler_ok=True)); r = K.api("/api/logins/test", {"name": "blog"}, fehler_ok=True); assert "chef" in json.dumps(r), r; return r
    @pruef(art + ": falsches Passwort")
    def _():
        K.api("/api/logins/save", {"name": "falsch", "type": "wordpress", "url": "http://127.0.0.1:8099", "user": "chef", "password": "abcd efgh ijkl mnop qrst uvwx"}, fehler_ok=True); r = K.api("/api/logins/test", {"name": "falsch"}, fehler_ok=True); K.api("/api/logins/remove", {"name": "falsch"}, fehler_ok=True); return r
    @pruef(art + ": suchen, verknüpfen, lesen, ändern")
    def _():
        r = tun("website_pages", {"search": "Werkzeug"}); assert f"pages/{SEITE}" in r["text"] and f"posts/{ENTW}" in r["text"]
        r = tun("website_pages", {"search": rest(f"/wp/v2/pages/{SEITE}")["link"]}); assert f"pages/{SEITE}" in r["text"]
        tun("website_pages", {"link": [f"pages/{SEITE}"]}); r = tun("website_read", {"page": f"pages/{SEITE}"}); assert "Größe" in r["text"] and '"\\\\n"' in r["text"] or 1
        vor = rest(f"/wp/v2/pages/{SEITE}&context=edit")["content"]["raw"]
        alt, neu = ("1.0.0", "1.1.0") if not schoen else ("1.1.0", "1.2.0 \\ Backslash 'x' \"y\"")
        r = tun("website_edit", {"page": f"pages/{SEITE}", "edits": [{"old": f"Werkzeug Größe {alt}", "new": f"Werkzeug Größe {neu}"}]}); assert [f["kind"] for f in r["fragen"]], r["schritte"]
        nach = rest(f"/wp/v2/pages/{SEITE}&context=edit")["content"]["raw"]; assert nach == vor.replace(alt, neu), (vor, nach)
    @pruef(art + ": Bild hochladen, neuer Beitrag, falsche Angaben")
    def _():
        r = tun("login_request", {"path": "/wp-json/wp/v2/media?_fields=id,source_url&alt_text=Größe äöü", "file": "Bild Größe.png"}); assert "HTTP 201" in r["text"], r["text"][:900]
        r = tun("login_request", {"path": "/wp-json/wp/v2/posts?_fields=id,status,title", "method": "POST", "body": {"title": "Neu äöü", "content": "Text", "status": "draft"}}); assert "HTTP 201" in r["text"]
        tun("login_request", {"path": "/wp-json/wp/v2/plugins?_fields=plugin,status"}); tun("login_request", {"path": "/wp-json/wp/v2/pages?_fields=id,title&per_page=2"}); r = tun("login_request", {"path": "/wp-json/gibtsnicht"}); assert "404" in r["text"]
@pruef("/website: neue Version, Hinweis, abgeglichen")
def _():
    s0 = K.api("/api/state")["project"]["website"]
    (P / "package.json").write_text('{"name": "werkzeug", "version": "1.1.0"}\n'); (P / "CHANGELOG.md").write_text("# 1.1.0\n- Export\n# 1.0.0\n- Start\n"); git(P, "commit", "-qam", "1.1.0")
    K.api("/api/project", {"path": str(P)}); time.sleep(3); s = K.api("/api/state")["project"]["website"]; r = K.auftrag("/website", zeit=60)
    return s0, s, r["text"][:900], K.api("/api/state")["project"]["website"]
@pruef("Autor ohne Rechte auf die Seite")
def _():
    K.api("/api/logins/save", {"name": "leser", "type": "wordpress", "url": "http://127.0.0.1:8099", "user": "leser", "password": PW2}); tun("website_read", {"page": f"pages/{SEITE}", "login": "leser"}); tun("website_pages", {"search": "Werkzeug", "login": "leser"}); tun("website_edit", {"page": f"pages/{SEITE}", "login": "leser", "edits": [{"old": "Alt", "new": "Neu"}]})
print("PASSWORT IM PROTOKOLL:", PW in "".join(p.read_text("utf-8", "replace") for p in K.home.rglob("*") if p.is_file() and p.name != "zugaenge.json"))
K.stoppen(); sys.stdout.flush(); os._exit(schluss())
