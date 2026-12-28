from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys

from PIL import Image
import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import build_site  # noqa: E402

NOW = datetime(2027, 1, 21, 11, 0, 32, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("PAGES_BASE_URL", raising=False)
    monkeypatch.setenv("GITHUB_REPOSITORY", "NOMAD-VRC/nomad-assets")


@pytest.fixture
def root(tmp_path):
    (tmp_path / "flyers").mkdir()
    (tmp_path / "timetables").mkdir()
    (tmp_path / "timetables" / "latest_dj.txt").write_text("dj")
    (tmp_path / "timetables" / "latest_vj.txt").write_text("vj")
    (tmp_path / "index.html").write_text("index")
    (tmp_path / ".nojekyll").touch()
    return tmp_path


def add(root, name, size=(30, 40), mode="RGB", color=None, **save_args):
    path = root / "flyers" / name
    Image.new(mode, size, color or 0).save(path, **save_args)
    return path


def run(root):
    return build_site.main(root, NOW)


def manifest(root):
    return json.loads((root / "_site" / "manifest.json").read_text(encoding="utf-8"))


def latest(root):
    with Image.open(root / "_site" / "flyers" / "latest.png") as img:
        img.load()
        return img


# 最新の選び方


@pytest.mark.parametrize(
    "names, expected",
    [
        (["20260830.png", "20270206.png", "20260605_v9.png"], "20270206.png"),
        (["20270206.png", "20270206_v2.png"], "20270206_v2.png"),
        (["20270206_v2.png", "20270206_v10.png"], "20270206_v10.png"),
        (["20270206.jpg", "20270206.png", "20270206.jpeg"], "20270206.png"),
        (["20270206.png", "20270206_v2.jpg"], "20270206_v2.jpg"),
        (["20260830.png", "20270206_V2.JPG"], "20270206_V2.JPG"),
    ],
)
def test_selects_latest(root, names, expected):
    for name in names:
        add(root, name)
    assert run(root) == 0
    assert manifest(root)["sourceFile"] == expected


# エラー


@pytest.mark.parametrize(
    "name",
    [
        "20269999.png",
        "20270229.png",
        "2027-02-06.png",
        "20270206_v0.png",
        "20270206_v.png",
        "20270206 (1).png",
        "２０２７０２０６.png",
        "latest.png",
        "20280206.png",
    ],
)
def test_bad_name_stops_build(root, capsys, name):
    add(root, "20260830.png")
    add(root, name)
    assert run(root) == 1
    err = capsys.readouterr().err
    assert err.startswith("エラー: ")
    assert name in err
    assert not (root / "_site").exists()


def test_error_message_suggests_the_name(root, capsys):
    add(root, "2027-02-06.png")
    assert run(root) == 1
    assert capsys.readouterr().err == (
        "エラー: flyers/2027-02-06.png は使えない名前です。"
        "YYYYMMDD.png に直してください（例: 20270206.png）\n"
    )


def test_non_image_file_stops_build(root, capsys):
    add(root, "20260830.png")
    (root / "flyers" / "20270206.webp").write_bytes(b"x")
    assert run(root) == 1
    assert "PNGかJPEGで書き出し直し" in capsys.readouterr().err


def test_date_limit_is_180_days(root):
    today = NOW.astimezone(build_site.JST)
    add(root, f"{today + timedelta(days=180):%Y%m%d}.png")
    assert run(root) == 0
    add(root, f"{today + timedelta(days=181):%Y%m%d}.png")
    assert run(root) == 1


@pytest.mark.parametrize("truncated", [False, True])
def test_broken_image_stops_build(root, capsys, truncated):
    # 最新ではない画像も公開されるので、全部調べる
    add(root, "20270206.png")
    path = root / "flyers" / "20260830.png"
    if truncated:
        Image.effect_noise((100, 100), 50).save(path)
        path.write_bytes(path.read_bytes()[:3000])
    else:
        path.write_bytes(b"not an image")
    assert run(root) == 1
    err = capsys.readouterr().err
    assert "flyers/20260830.png" in err
    assert "理由" in err


def test_all_problems_are_reported(root, capsys):
    add(root, "2027-02-06.png")
    (root / "flyers" / "20260830.png").write_bytes(b"not an image")
    assert run(root) == 1
    err = capsys.readouterr().err
    assert err.count("エラー: ") == 2
    assert "2027-02-06.png" in err
    assert "20260830.png" in err


@pytest.mark.parametrize("missing", [False, True])
def test_empty_flyers(root, capsys, missing):
    if missing:
        (root / "flyers").rmdir()
    assert run(root) == 1
    assert "flyers/ に画像がありません" in capsys.readouterr().err


def test_exit_code_of_the_script(root):
    """コマンドとして動かしたときも、終了コードが1になる。"""
    (root / "scripts").mkdir()
    script = root / "scripts" / "build_site.py"
    script.write_bytes((SCRIPTS / "build_site.py").read_bytes())

    def execute():
        return subprocess.run(
            [sys.executable, str(script)],
            capture_output=True,
            encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )

    add(root, "20260605.png")
    assert execute().returncode == 0
    add(root, "20269999.png")
    result = execute()
    assert result.returncode == 1
    assert "20269999.png" in result.stderr
    assert "Traceback" not in result.stderr


def test_dotfiles_and_subfolders_are_ignored(root):
    add(root, "20270206.png")
    (root / "flyers" / ".DS_Store").write_bytes(b"x")
    (root / "flyers" / "old").mkdir()
    (root / "flyers" / "old" / "memo.txt").write_text("x")
    assert run(root) == 0
    published = {p.name for p in (root / "_site" / "flyers").iterdir()}
    assert published == {"20270206.png", "latest.png"}


# latest.png


@pytest.mark.parametrize(
    "mode, color, expected",
    [
        ("RGBA", (200, 100, 50, 255), (200, 100, 50)),
        ("RGBA", (200, 100, 50, 0), (0, 0, 0)),
        ("RGBA", (200, 100, 50, 128), (100, 50, 25)),
        ("LA", (200, 0), (0, 0, 0)),
    ],
)
def test_alpha_is_composited_on_black(root, mode, color, expected):
    add(root, "20270206.png", mode=mode, color=color)
    assert run(root) == 0
    img = latest(root)
    assert (img.format, img.mode) == ("PNG", "RGB")
    assert img.getpixel((0, 0)) == pytest.approx(expected, abs=1)


@pytest.mark.parametrize(
    "mode, color, key", [("RGB", (9, 8, 7), (9, 8, 7)), ("P", 0, 0), ("L", 9, 9)]
)
def test_transparent_color_key(root, mode, color, key):
    add(root, "20270206.png", mode=mode, color=color, transparency=key)
    assert run(root) == 0
    img = latest(root)
    assert img.mode == "RGB"
    assert "transparency" not in img.info
    assert img.getpixel((0, 0)) == (0, 0, 0)


@pytest.mark.parametrize(
    "size, expected",
    [
        ((3000, 4000), (1536, 2048)),
        ((3000, 1500), (2048, 1024)),
        ((30, 40), (30, 40)),
    ],
)
def test_resize(root, size, expected):
    add(root, "20270206.png", size=size)
    assert run(root) == 0
    assert latest(root).size == expected


def test_exif_rotation(root):
    exif = Image.Exif()
    exif[0x0112] = 6
    add(root, "20270206.jpg", size=(40, 30), exif=exif)
    assert run(root) == 0
    assert latest(root).size == (30, 40)


@pytest.mark.parametrize("size, warned", [((300, 400), False), ((302, 400), False), ((400, 400), True)])
def test_aspect_ratio_warning(root, capsys, size, warned):
    add(root, "20270206.png", size=size)
    assert run(root) == 0
    assert ("警告: " in capsys.readouterr().err) is warned


def test_too_large_output(root, capsys, monkeypatch):
    monkeypatch.setattr(build_site, "MAX_BYTES", 10)
    add(root, "20270206.png")
    assert run(root) == 1
    assert "大きすぎます" in capsys.readouterr().err


# 公開するファイル


def test_manifest_and_public_paths(root):
    add(root, "20260830.png")
    src = add(root, "20270206_v2.png", mode="RGBA", color=(1, 2, 3, 4))
    assert run(root) == 0

    base = "https://nomad-vrc.github.io/nomad-assets"
    assert manifest(root) == {
        "latestEvent": "20270206",
        "flyerUrl": f"{base}/flyers/latest.png",
        "originalFlyerUrl": f"{base}/flyers/20270206_v2.png",
        "djTimetableUrl": f"{base}/timetables/latest_dj.txt",
        "vjTimetableUrl": f"{base}/timetables/latest_vj.txt",
        "sourceFile": "20270206_v2.png",
        "sourceSha256": hashlib.sha256(src.read_bytes()).hexdigest(),
        "builtAt": "2027-01-21T11:00:32Z",
    }

    site = root / "_site"
    assert (site / "latest_flyer.txt").read_text() == f"{base}/flyers/latest.png\n"
    assert (site / "flyers" / "20270206_v2.png").read_bytes() == src.read_bytes()
    for path in (
        "index.html",
        ".nojekyll",
        "flyers/latest.png",
        "flyers/20260830.png",
        "timetables/latest_dj.txt",
        "timetables/latest_vj.txt",
    ):
        assert (site / path).is_file()


def test_base_url_override(root, monkeypatch):
    monkeypatch.setenv("PAGES_BASE_URL", "https://example.com/Assets/")
    add(root, "20270206.png")
    assert run(root) == 0
    assert manifest(root)["flyerUrl"] == "https://example.com/Assets/flyers/latest.png"
