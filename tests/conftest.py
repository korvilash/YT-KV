import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def pytest_addoption(parser):
    parser.addoption("--live", action="store_true", help="ejecuta pruebas contra servicios reales (red)")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--live"):
        return
    skip = pytest.mark.skip(reason="usa red; ejecuta con --live")
    for it in items:
        if "live" in it.keywords:
            it.add_marker(skip)


@pytest.fixture(autouse=True)
def isolated_data(tmp_path, monkeypatch):
    monkeypatch.setenv("MUSICDL_DATA_DIR", str(tmp_path / "appdata"))


@pytest.fixture(scope="session")
def ffmpeg_bin():
    from musicdl import tools
    f = tools.ffmpeg()
    if not f:
        pytest.skip("FFmpeg no disponible")
    return f


@pytest.fixture(scope="session")
def sample_opus(tmp_path_factory, ffmpeg_bin):
    """Opus real de 3 s (generado con FFmpeg/libopus)."""
    d = tmp_path_factory.mktemp("media")
    out = d / "sample.opus"
    subprocess.run([ffmpeg_bin, "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
                    "-ac", "2", "-c:a", "libopus", "-b:a", "96k", str(out)], check=True)
    return out


@pytest.fixture(scope="session")
def sample_webm(tmp_path_factory, ffmpeg_bin):
    """WebM/Opus como el que sirve YouTube."""
    d = tmp_path_factory.mktemp("media2")
    out = d / "sample.webm"
    subprocess.run([ffmpeg_bin, "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=330:duration=3",
                    "-ac", "2", "-c:a", "libopus", "-b:a", "128k", str(out)], check=True)
    return out
