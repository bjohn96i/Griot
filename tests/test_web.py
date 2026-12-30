"""griot-web: the state it serves, the writes a tap makes, and the guard rails."""
import json
import threading
import urllib.error
import urllib.request
from datetime import datetime
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from griot.config import load_config
from griot.tasks.model import parse_task
from griot.threads.model import _steps
from griot.web import actions, state
from griot.web.server import make_handler, render_index

NOW = datetime(2026, 12, 30, 9, 0)

NOTE = """---
Status: In Progress
Priority: 2
State: Moving
Project: "[[Caching]]"
Owed To: Christopher
Due: 2026-12-31
Next: When standup ends, then seed partial keys
Next Minutes: 15
Steps:
  - {name: Trace paths, done: true, done_at: 2026-12-29 16:05}
  - {name: "Seed partial keys: local", done: false}
Last Progress: 2026-12-29
---
body stays

## Sessions
### 2026-12-29 16:40 · 35 min
- changed: traced 3 paths
- need: stage access
- next: seed partial keys
- trail: traced paths · registry passes · cache_helper.py:212
"""


@pytest.fixture
def cfg(tmp_path: Path):
    tasks = tmp_path / "vault" / "Work" / "Tasks"
    tasks.mkdir(parents=True)
    projects = tmp_path / "vault" / "Work" / "Ongoing Projects"
    projects.mkdir()
    (projects / "Caching.md").write_text("---\nStatus: Active\n---\n")
    (tasks / "Boot pull.md").write_text(NOTE)
    (tasks / "Old.md").write_text("---\nStatus: Done\nPriority: 3\n---\n")
    conf = tmp_path / "config.toml"
    conf.write_text(f'vault_path = "{tmp_path / "vault"}"\ntasks_dir = "Work/Tasks"\n'
                    '[theme]\nname = "abyssal"\n')
    return load_config(conf)


def test_snapshot_draws_open_threads_on_project_rings(cfg, tmp_path):
    s = state.snapshot(cfg, NOW, tmp_path / "opens.json")
    assert s["rings"] == ["Caching", "Loose"]
    assert [p["title"] for p in s["points"]] == ["Boot pull"]     # Done threads leave the map
    p = s["points"][0]
    assert p["ring"] == 0 and -1 < p["x"] < 1 and -1 < p["y"] < 1
    assert s["needs"]["urgent"]["id"] == "Boot pull.md"          # owed comes first


def test_positions_match_the_terminal_map(cfg, tmp_path):
    reactor = pytest.importorskip("griot.brain.reactor")
    key = str(cfg.tasks_path / "Boot pull.md")
    assert state.angle_of(key) == reactor.angle_of(key)


def test_detail_carries_the_resume_trail(cfg):
    d = state.detail(cfg, cfg.tasks_path / "Boot pull.md", NOW)
    assert d["trail"]["items"][-1] == "cache_helper.py:212"
    assert d["steps"][1] == {"name": "Seed partial keys: local", "done": False, "done_at": None}


@pytest.mark.parametrize("bad", ["../Ongoing Projects/Caching.md", "/etc/passwd", "nope.md", "", "Boot pull.txt"])
def test_ids_outside_the_tasks_folder_are_refused(cfg, bad):
    assert state.resolve_id(bad, cfg.tasks_path) is None


def test_ticking_a_step_writes_only_steps_and_progress(cfg):
    path = cfg.tasks_path / "Boot pull.md"
    before = path.read_text().splitlines()
    actions.set_step(path, 1, True, NOW)
    after = path.read_text().splitlines()
    changed = {i for i, (a, b) in enumerate(zip(before, after)) if a != b}
    assert len(before) == len(after)
    assert all(before[i].startswith(("  - ", "Last Progress")) for i in changed)
    steps = _steps(parse_task(path).meta["Steps"])
    assert steps[1].name == "Seed partial keys: local" and steps[1].done
    assert "body stays" in path.read_text()


def test_unticking_clears_done_at_and_bad_index_raises(cfg):
    path = cfg.tasks_path / "Boot pull.md"
    actions.set_step(path, 0, False, NOW)
    assert _steps(parse_task(path).meta["Steps"])[0].done_at is None
    with pytest.raises(ValueError):
        actions.set_step(path, 9, True, NOW)


def test_index_gets_the_theme_and_nothing_else(cfg):
    html = render_index("<style>{{PALETTE}}</style>{{THEME_BG}}",
                        {"bg": "#020C10", "evil": "red;}body{display:none", "bad key": "#000000"})
    assert html == "<style>:root{--bg:#020C10;}</style>#020C10"


@pytest.fixture
def server(cfg, tmp_path):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(cfg, lambda: NOW, tmp_path / "opens.json"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def _post(url, body, header=True):
    req = urllib.request.Request(url, json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **({"X-Griot": "1"} if header else {})})
    return urllib.request.urlopen(req)


def test_posts_without_the_griot_header_are_refused(server, cfg):
    with pytest.raises(urllib.error.HTTPError) as e:
        _post(server + "/api/kill", {"id": "Boot pull.md"}, header=False)
    assert e.value.code == 403
    assert "State: Moving" in (cfg.tasks_path / "Boot pull.md").read_text()


def test_park_over_http_needs_a_back_when(server, cfg):
    with pytest.raises(urllib.error.HTTPError) as e:
        _post(server + "/api/park", {"id": "Boot pull.md", "back_when": " "})
    assert e.value.code == 400
    assert _post(server + "/api/park", {"id": "Boot pull.md", "back_when": "2027-01-04"}).status == 200
    text = (cfg.tasks_path / "Boot pull.md").read_text()
    assert "State: Parked" in text and "Back When: 2027-01-04" in text


def test_static_files_cannot_escape_the_static_folder(server):
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(server + "/../server.py")
    assert e.value.code == 404
