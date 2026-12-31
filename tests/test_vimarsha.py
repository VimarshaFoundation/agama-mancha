"""The member site: who may open what, lessons in order, progress, media, and accounts."""

import copy
import json
import threading
import urllib.error
import urllib.request
from importlib.resources import files

import pytest

from amocr.server import Server
from vimarsha import courses, server, store

DEMO = json.loads((files("vimarsha") / "demo.json").read_text(encoding="utf-8"))
PW = "a long password"


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    store._FAILS.clear()
    store.init()
    for c in DEMO:
        store.put_course(c)
    store.media().mkdir()
    (store.media() / "demo.mp4").write_bytes(bytes(range(100)))
    (store.media() / "demo.en.vtt").write_text("WEBVTT\n")
    httpd = Server(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def call(path, body=None, cookie=None, **headers):
        h = {"Cookie": cookie} if cookie else {}
        if body is not None:
            h["Content-Type"] = "application/json"
        req = urllib.request.Request(f"http://127.0.0.1:{httpd.server_port}{path}", headers=h | headers,
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req) as r:
                status, head, raw = r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            status, head, raw = e.code, e.headers, e.read()
        return status, json.loads(raw) if "json" in head["Content-Type"] else raw, head

    yield call
    httpd.shutdown()
    httpd.server_close()


def join(call, email="a@example.org"):
    code = store.add_member("Asha", email)
    status, _, head = call("/api/invite", {"code": code, "password": PW})
    assert status == 200
    return head["Set-Cookie"].split(";")[0]


def test_visitors_see_the_catalogue_but_no_lesson(site):
    cards = site("/api/courses")[1]["courses"]
    assert len(cards) == len(DEMO) and not any(c["open"] for c in cards)
    assert site("/api/courses/demo-first-steps/steps/welcome")[0] == 401
    assert site("/media/demo-first-steps/first-lecture/0")[0] == 401


def test_paid_courses_need_a_grant_that_has_not_ended(site):
    me, url = join(site), "/api/courses/demo-paid/steps/l1"
    assert site(url, cookie=me)[0] == 403
    for what in ("plan", "course:demo-paid"):
        store.grant("A@example.org", what)
        assert site(url, cookie=me)[0] == 200
        store.revoke("a@example.org", what)
        assert site(url, cookie=me)[0] == 403
    store.grant("a@example.org", "plan", days=-1)
    assert site(url, cookie=me)[0] == 403


def test_initiates_course_tells_others_nothing_of_what_is_in_it(site):
    me, url = join(site), "/api/courses/demo-initiates"
    store.grant("a@example.org", "plan")
    for path in (url, "/api/courses"):
        for cookie in (None, me):
            body = json.dumps(site(path, cookie=cookie)[1])
            assert "only initiates see" not in body and "Shown to initiates" not in body
    assert site(url + "/steps/l1", cookie=me)[0] == site(url + "/steps/nothing", cookie=me)[0] == 403
    store.grant("a@example.org", "initiate")
    assert site(url + "/steps/l1", cookie=me)[0] == 200


def test_ordered_lessons_open_one_after_another(site):
    me, url = join(site), "/api/courses/demo-first-steps/steps/"
    assert site(url + "two", cookie=me)[0] == 403
    assert site(url + "two/done", {}, cookie=me)[0] == 403
    assert site(url + "one/done", {}, cookie=me)[0] == 200
    assert site(url + "two", cookie=me)[0] == 200
    assert site(url + "three", cookie=me)[0] == 403


def test_progress_and_where_to_continue(site):
    me, url = join(site), "/api/courses/demo-first-steps"
    site(url + "/steps/welcome/done", {}, cookie=me)
    c = site(url, cookie=me)[1]
    assert (c["done"], c["steps"], c["next"]["id"]) == (1, 5, "first-lecture")
    site(url + "/steps/one/open", {}, cookie=me)
    assert site(url, cookie=me)[1]["next"]["id"] == "one"
    site(url + "/steps/welcome/done", {"done": False}, cookie=me)
    assert site(url, cookie=me)[1]["done"] == 0
    other = join(site, "b@example.org")
    assert not site(url, cookie=other)[1]["started"]


def test_progress_survives_a_new_version_of_the_course(site):
    me, url = join(site), "/api/courses/demo-first-steps"
    site(url + "/steps/welcome/done", {}, cookie=me)
    c = copy.deepcopy(DEMO[0])
    c["sections"][0]["steps"].reverse()
    store.put_course(c)
    assert site(url, cookie=me)[1]["done"] == 1
    c["sections"][0]["steps"].pop()                      # the finished lesson is gone: it no longer counts
    store.put_course(c)
    assert site(url, cookie=me)[1]["done"] == 0
    assert [x["slug"] for x in site("/api/courses")[1]["courses"]] == [x["slug"] for x in DEMO]


def test_media_ranges_and_captions(site):
    me, url = join(site), "/media/demo-first-steps/first-lecture/0"
    for rng, want in (("bytes=10-19", range(10, 20)), ("bytes=90-", range(90, 100)), ("bytes=-5", range(95, 100)), ("bytes=95-500", range(95, 100))):
        status, body, head = site(url, cookie=me, Range=rng)
        assert status == 206 and body == bytes(want) and head["Content-Range"] == f"bytes {want[0]}-{want[-1]}/100"
    assert site(url, cookie=me)[1] == bytes(range(100))
    assert site(url, cookie=me, Range="bytes=100-")[0] == 416
    assert site(url + "/en", cookie=me)[1].startswith(b"WEBVTT")
    assert site(url + "/fr", cookie=me)[0] == site("/media/demo-first-steps/first-lecture/3", cookie=me)[0] == 404
    assert site("/media/demo-first-steps/first-lecture/99", cookie=me)[0] == 404


def test_playback_position_is_kept(site):
    me, url = join(site), "/api/courses/demo-first-steps/steps/first-lecture"
    assert site(url + "/at", {"block": 0, "seconds": 61.5}, cookie=me)[0] == 200
    assert site(url, cookie=me)[1]["blocks"][0]["at"] == 61.5
    for bad in ({"block": 99, "seconds": 1}, {"block": 0, "seconds": -1}, {"block": True, "seconds": 1}, {}):
        assert site(url + "/at", bad, cookie=me)[0] == 400


def test_accounts(site):
    code = store.add_member("Asha", "a@example.org")
    assert site("/api/invite", {"code": code, "password": "short"})[0] == 400
    assert site("/api/invite", {"code": code, "password": PW})[0] == 200
    assert site("/api/invite", {"code": code, "password": PW})[0] == 400              # used up
    status, _, head = site("/api/login", {"email": "A@Example.org", "password": PW}, **{"X-Forwarded-Proto": "https"})
    assert status == 200 and all(x in head["Set-Cookie"] for x in ("HttpOnly", "Secure", "SameSite=Lax"))
    me = head["Set-Cookie"].split(";")[0]
    assert site("/api/me", cookie=me)[1]["me"]["name"] == "Asha"
    site("/api/logout", {}, cookie=me)
    assert site("/api/me", cookie=me)[1]["me"] is None
    for _ in range(5):
        assert site("/api/login", {"email": "a@example.org", "password": "wrong"})[0] == 401
    assert site("/api/login", {"email": "a@example.org", "password": PW})[0] == 429
    with pytest.raises(ValueError):
        store.add_member("Again", "A@EXAMPLE.org")


def test_a_new_password_ends_older_sessions(site):
    me = join(site)
    store.use_invite(store.invite("a@example.org"), PW + "!")
    assert site("/api/me", cookie=me)[1]["me"] is None


def test_posts_must_be_json(site):
    me = join(site)
    r = site("/api/courses/demo-first-steps/steps/welcome/done", {}, cookie=me, **{"Content-Type": "text/plain"})
    assert r[0] == 415


@pytest.mark.parametrize("change", [
    lambda c: c.update(slug="../x"),
    lambda c: c.update(access="everyone"),
    lambda c: c["sections"][0]["steps"][1].update(id="welcome"),
    lambda c: c["sections"][0]["steps"][1]["blocks"][0].update(file="../../members.json"),
    lambda c: c["sections"][0]["steps"][1]["blocks"][4].update(url="javascript:alert(1)"),
    lambda c: c["sections"][0]["steps"][0]["blocks"].append({"type": "embed", "title": "x", "url": "https://evil.example/x"}),
    lambda c: c["sections"][0]["steps"][0]["blocks"].append({"type": "html", "text": "<b>"}),
])
def test_a_malformed_course_is_refused(change):
    c = copy.deepcopy(DEMO[0])
    courses.check(c)
    change(c)
    with pytest.raises(ValueError):
        courses.check(c)


def test_pages_are_the_app_with_a_content_policy(site):
    for path in ("/", "/courses/demo-paid", "/login"):
        status, body, head = site(path)
        assert status == 200 and b"/app.js" in body and "default-src 'self'" in head["Content-Security-Policy"]
    for path in ("/app.js", "/app.css", "/theme.css", "/manifest.json", "/icon.svg"):
        assert site(path)[0] == 200
