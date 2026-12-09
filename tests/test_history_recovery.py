from musicdl.history import Database
from musicdl.models import SourceTrack


def test_history_persists_between_sessions(tmp_path):
    p = tmp_path / "h.db"
    db = Database(p)
    hid = db.add_history(video_id="a", title="Hello", artist="Adele", album="25", file_path="C:/x.opus", fmt="opus",
                         meta_status="ok", cover_status="ok", lyrics_status="synced")
    db.close()
    db2 = Database(p)
    rows = db2.list_history()
    assert len(rows) == 1 and rows[0]["id"] == hid and rows[0]["title"] == "Hello"
    assert db2.find_by_video("a")["album"] == "25"
    assert db2.list_history("adele")[0]["id"] == hid and db2.list_history("zzz") == []


def test_interrupted_tasks_are_recoverable(tmp_path):
    db = Database(tmp_path / "t.db")
    s = SourceTrack(video_id="v1", url="u", video_title="T")
    t1 = db.add_task("v1", "u", "T", {}, s.to_dict())
    t2 = db.add_task("v2", "u", "T2", {}, s.to_dict())
    db.update_task(t2, "done")
    t3 = db.add_task("v3", "u", "T3", {}, s.to_dict())
    db.update_task(t3, "downloading")
    assert db.mark_interrupted() == 2
    ids = {r["id"]: r["phase"] for r in db.unfinished_tasks()}
    assert ids == {t1: "interrupted", t3: "interrupted"}
