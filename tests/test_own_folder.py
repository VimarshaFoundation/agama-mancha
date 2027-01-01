"""A second folder of PDFs, from someone's own Proton Drive, listed beside the team library."""

import json
import time

import pymupdf
import pytest

from amocr import board, library, server
from amocr import config as cfgmod
from amocr.catalog import load_works
from amocr.cli import main
from test_volunteer_flow import TEAM, drive, volunteer  # noqa: F401 (drive is a fixture)

OWN, NAME = "/my-files/My Books", "Bala's texts"


@pytest.fixture
def own(drive):  # noqa: F811
    root, fake = drive
    d = root / OWN.strip("/") / "Trika"
    d.mkdir(parents=True)
    doc = pymupdf.open()
    doc.new_page(width=300)
    doc.save(d / "Parapraveshika.pdf")
    return root, fake


def with_own(tmp_path, monkeypatch, name, fake):
    volunteer(tmp_path, monkeypatch, name, fake)
    main(["init", "--own-folder", OWN + "/", "--own-name", NAME])


def states():
    return {e["path"]: e["state"] for e in library.load()["entries"]}


MINE = f"{NAME}/Trika/Parapraveshika.pdf"


def test_both_folders_are_listed_and_books_fetched_and_pushed(tmp_path, monkeypatch, own):
    root, fake = own
    with_own(tmp_path, monkeypatch, "Bala", fake)
    s = library.refresh()
    assert s["pdfs"] == 2 and s["unreadable"] == []
    e = next(e for e in library.load()["entries"] if e["path"] == MINE)
    assert e["folder"] == NAME and e["source"] == NAME
    assert OWN not in json.dumps(library.load())  # the shared catalog doesn't say where it is

    # Work on this, on the Library page: claims it and downloads it from the person's own folder.
    server.Handler.works = load_works()
    with pytest.raises(ValueError, match="restricted"):
        server._start_job("claim", e["sha1"], server.Handler)
    server._start_job("claim", e["sha1"], server.Handler, restricted=False)
    for _ in range(200):
        if not server._job["running"]:
            break
        time.sleep(0.05)
    assert server._job["error"] is None
    (w,) = [w for w in load_works().values() if w.remote]
    assert w.remote == f"{OWN}/Trika/Parapraveshika.pdf"
    shown = next(x for x in server._library(load_works())["entries"] if x["path"] == MINE)
    assert shown["book"] == w.id and shown["board"]["holder"] == "Bala"
    assert board.merge(board.load_all())[e["sha1"]]["progress"]["pages"] == 1

    # Results go to the material folder under the folder's name; the own folder is never written to.
    main(["push", w.id])
    assert (root / f"shared-with-me/Team/OCR Mirror/{NAME}/Trika/Parapraveshika.amocr/book.json").exists()
    assert [p.name for p in (root / OWN.strip("/")).rglob("*")] == ["Trika", "Parapraveshika.pdf"]


def test_a_refresh_elsewhere_keeps_the_books(tmp_path, monkeypatch, own):
    root, fake = own
    with_own(tmp_path, monkeypatch, "Bala", fake)
    library.refresh()
    volunteer(tmp_path, monkeypatch, "Anna", fake)  # no setting for the folder
    s = library.refresh()
    assert s["gone"] == 0 and states()[MINE] != "gone"
    e = next(e for e in library.load()["entries"] if e["path"] == MINE)
    assert library.remote_of(e, TEAM) is None
    with pytest.raises(ValueError, match="isn't set up to read"):
        server._start_job("claim", e["sha1"], server.Handler, restricted=False)

    # Removed from the folder: gone, once a machine that reads the folder refreshes.
    monkeypatch.setenv("AMOCR_DATA", str(tmp_path / "Bala"))
    (root / OWN.strip("/") / "Trika/Parapraveshika.pdf").unlink()
    library.refresh()
    assert states()[MINE] == "gone"


def test_own_folder_unreachable_or_book_moved_to_the_team(tmp_path, monkeypatch, own):
    root, fake = own
    with_own(tmp_path, monkeypatch, "Bala", fake)
    library.refresh()
    here = root / OWN.strip("/")
    here.rename(root / "away")
    s = library.refresh()
    assert [u["folder"] for u in s["unreadable"]] == [NAME] and s["gone"] == 0 and states()[MINE] != "gone"
    (root / "away").rename(here)

    (here / "Trika/Parapraveshika.pdf").rename(root / "shared-with-me/Team/Tantra/Parapraveshika.pdf")
    library.refresh()
    e = next(e for e in library.load()["entries"] if e["path"] == "Tantra/Parapraveshika.pdf")
    assert e["state"] == "moved" and "source" not in e


def test_the_teams_copy_comes_first(tmp_path, monkeypatch):
    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    cfg = cfgmod.Config(own_folder=OWN, own_name=NAME)
    mine = {"path": "A/x.pdf", "name": "x.pdf", "sha1": "s", "source": "A"}
    team = {"path": "T/x.pdf", "name": "x.pdf", "sha1": "s"}
    assert library.remote_for({"root": TEAM, "entries": [mine, team]}, "s", cfg) == f"{TEAM}/T/x.pdf"
    assert library.remote_for({"root": TEAM, "entries": [mine]}, "s", cfg) is None


def test_a_catalog_path_cannot_leave_the_folder():
    cfg = cfgmod.Config(own_folder=OWN, own_name=NAME)
    e = {"path": f"{NAME}/../Private.pdf", "name": "Private.pdf", "source": NAME}
    assert library.remote_of(e, TEAM, cfg) is None
    assert library.remote_of(e | {"path": MINE}, TEAM, cfg) == f"{OWN}/Trika/Parapraveshika.pdf"


def test_settings_are_checked(tmp_path, monkeypatch, own):
    _, fake = own
    volunteer(tmp_path, monkeypatch, "Bala", fake)
    for bad in (["--own-folder", TEAM + "/Tantra"], ["--own-folder", "/shared-with-me"], ["--own-folder", "My Books"],
                ["--own-folder", OWN, "--own-name", "a/b"]):
        with pytest.raises(SystemExit):
            main(["init", *bad])
        assert cfgmod.load().own_folder == ""
    main(["init", "--own-folder", OWN])
    assert cfgmod.load().own_name == "My Books"
    main(["init", "--own-name", "Tantra"])  # the team library has a folder of that name
    with pytest.raises(SystemExit, match="already has a folder"):
        library.refresh()
    main(["init", "--own-folder", ""])
    assert cfgmod.load().own_name == "" and library.refresh()["pdfs"] == 1
