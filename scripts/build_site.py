"""flyers/ と timetables/ から、GitHub Pages で公開する _site/ を作る。

仕様は docs/spec.md を参照。
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import sys

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]

# VRChatの画像読み込みの上限
# https://creators.vrchat.com/worlds/udon/image-loading/
MAX_SIZE = 2048
MAX_BYTES = 32 * 1024 * 1024

MAX_DAYS_AHEAD = 180
ASPECT_RATIO = 3 / 4
ASPECT_TOLERANCE = 0.01
BACKGROUND = (0, 0, 0)

JST = timezone(timedelta(hours=9))
NAME_RE = re.compile(r"([0-9]{8})(?:_v([0-9]+))?\.(png|jpg|jpeg)", re.IGNORECASE)


class BuildError(Exception):
    """公開を止める問題。messages に1件ずつ入れる。"""

    def __init__(self, messages: list[str]):
        super().__init__("\n".join(messages))
        self.messages = messages


@dataclass(frozen=True)
class Flyer:
    date: str
    version: int
    path: Path

    @property
    def sort_key(self):
        # 日付が新しいもの → 版の番号が大きいもの → PNG。最後の名前は結果を一定にするため
        is_png = self.path.suffix.lower() == ".png"
        return (self.date, self.version, is_png, self.path.name)


def parse_flyer(path: Path, today: date) -> Flyer:
    """ファイル名を調べる。使えない名前なら ValueError を出す。"""
    label = f"flyers/{path.name}"

    if not is_image_name(path):
        raise ValueError(
            f"{label} は使えない形式です。"
            "画像ならPNGかJPEGで書き出し直し、画像でなければ flyers/ から消してください"
        )

    match = NAME_RE.fullmatch(path.name)
    if not match:
        raise ValueError(
            f"{label} は使えない名前です。"
            f"YYYYMMDD.png に直してください{suggest_name(path.name)}"
        )

    date_text, version_text, _ext = match.groups()

    try:
        event_date = datetime.strptime(date_text, "%Y%m%d").date()
    except ValueError:
        raise ValueError(
            f"{label} の日付 {date_text} は存在しません。"
            "ファイル名を正しい開催日に直してください（例: 20270206.png）"
        ) from None

    if event_date > today + timedelta(days=MAX_DAYS_AHEAD):
        raise ValueError(
            f"{label} の日付が{MAX_DAYS_AHEAD}日より先です。"
            "年を打ちまちがえていないか確かめて、正しい開催日に直してください"
        )

    if version_text is not None and int(version_text) < 1:
        raise ValueError(
            f"{label} の版の番号が正しくありません。"
            f"1以上にしてください（例: {date_text}_v2.png）"
        )

    return Flyer(date_text, int(version_text or 0), path)


def suggest_name(name: str) -> str:
    """数字が8桁あれば、それを使った例を出す。"""
    digits = "".join(re.findall(r"[0-9]", Path(name).stem))
    return f"（例: {digits if len(digits) == 8 else '20270206'}.png）"


def check_image(path: Path):
    """最後まで読めるかを調べる。読めなければ ValueError を出す。"""
    try:
        with Image.open(path) as img:
            img.load()
            ImageOps.exif_transpose(img)
    except Exception as e:  # Pillowは壊れ方によっていろいろな例外を出す
        raise ValueError(
            f"flyers/{path.name} を画像として読み込めません。"
            "ファイルが壊れていないか確かめて、PNGかJPEGで書き出し直してください"
            f"（理由: {type(e).__name__}: {e}）"
        ) from e


def load_flyers(flyers_dir: Path, today: date) -> list[Flyer]:
    """flyers/ を全部調べる。問題があれば、まとめて BuildError にする。"""
    paths = []
    if flyers_dir.is_dir():
        paths = sorted(
            p for p in flyers_dir.iterdir()
            if p.is_file() and not p.name.startswith(".")
        )

    if not paths:
        raise BuildError([
            "flyers/ に画像がありません。"
            "開催日の名前を付けた画像を1枚以上置いてください（例: 20270206.png）"
        ])

    flyers = []
    errors = []
    for path in paths:
        try:
            flyers.append(parse_flyer(path, today))
        except ValueError as e:
            errors.append(str(e))

        # 名前がだめでも、画像なら中身も調べて一度に知らせる
        if is_image_name(path):
            try:
                check_image(path)
            except ValueError as e:
                errors.append(str(e))

    if errors:
        raise BuildError(errors)
    return flyers


def is_image_name(path: Path) -> bool:
    return path.suffix.lower() in (".png", ".jpg", ".jpeg")


def save_latest_png(src: Path, dst: Path) -> list[str]:
    """latest.png を作る。戻り値は警告のリスト。"""
    warnings = []

    with Image.open(src) as opened:
        img = ImageOps.exif_transpose(opened)

    # CMYKなどのプロファイルは、RGBにしたあとでは使えない
    icc_profile = img.info.get("icc_profile") if img.mode in ("RGB", "RGBA", "P") else None

    if img.has_transparency_data:
        rgba = img.convert("RGBA")
        img = Image.new("RGB", rgba.size, BACKGROUND)
        img.paste(rgba, mask=rgba.getchannel("A"))
    else:
        img = img.convert("RGB")

    width, height = img.size
    if abs(width / height / ASPECT_RATIO - 1) > ASPECT_TOLERANCE:
        warnings.append(
            f"flyers/{src.name} の縦横比が3:4ではありません（{width}×{height}）。"
            "ワールドで余白や変形が出ることがあります"
        )

    img.thumbnail((MAX_SIZE, MAX_SIZE), Image.Resampling.LANCZOS)  # 縮小だけ

    dst.parent.mkdir(parents=True, exist_ok=True)
    img.save(dst, "PNG", optimize=True, icc_profile=icc_profile)

    size = dst.stat().st_size
    if size > MAX_BYTES:
        raise BuildError([
            f"flyers/{src.name} から作った latest.png が大きすぎます"
            f"（{size / 1024 / 1024:.1f}MB、上限は{MAX_BYTES // 1024 // 1024}MB）。"
            "画像を小さくして書き出し直してください"
        ])

    return warnings


def get_base_url() -> str:
    # 通常は GITHUB_REPOSITORY から作る。変えたいときだけ PAGES_BASE_URL を指定する
    custom = os.environ.get("PAGES_BASE_URL")
    if custom:
        return custom.rstrip("/")

    repo = os.environ.get("GITHUB_REPOSITORY", "<github-user>/nomad-assets")
    owner, name = repo.split("/", 1)
    return f"https://{owner.lower()}.github.io/{name}"


def build(root: Path, now: datetime) -> list[str]:
    """root の中身から root/_site を作る。戻り値は警告のリスト。"""
    out = root / "_site"
    if out.exists():
        shutil.rmtree(out)

    flyers = load_flyers(root / "flyers", now.astimezone(JST).date())
    latest = max(flyers, key=lambda f: f.sort_key)

    (out / "flyers").mkdir(parents=True)
    for name in ("index.html", ".nojekyll"):
        if (root / name).exists():
            shutil.copy2(root / name, out / name)
    if (root / "timetables").exists():
        shutil.copytree(
            root / "timetables",
            out / "timetables",
            ignore=shutil.ignore_patterns(".DS_Store"),
        )
    for flyer in flyers:
        shutil.copy2(flyer.path, out / "flyers" / flyer.path.name)

    warnings = save_latest_png(latest.path, out / "flyers" / "latest.png")

    base_url = get_base_url()
    latest_flyer_url = f"{base_url}/flyers/latest.png"

    (out / "latest_flyer.txt").write_text(latest_flyer_url + "\n", encoding="utf-8")

    manifest = {
        "latestEvent": latest.date,
        "flyerUrl": latest_flyer_url,
        "originalFlyerUrl": f"{base_url}/flyers/{latest.path.name}",
        "djTimetableUrl": f"{base_url}/timetables/latest_dj.txt",
        "vjTimetableUrl": f"{base_url}/timetables/latest_vj.txt",
        "sourceFile": latest.path.name,
        "sourceSha256": hashlib.sha256(latest.path.read_bytes()).hexdigest(),
        "builtAt": now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"Latest flyer: {latest.path.name} -> flyers/latest.png")
    print(f"URL: {latest_flyer_url}")
    return warnings


def main(root: Path = ROOT, now: datetime | None = None) -> int:
    try:
        warnings = build(root, now or datetime.now(timezone.utc))
    except BuildError as e:
        for message in e.messages:
            print(f"エラー: {message}", file=sys.stderr)
        return 1

    for message in warnings:
        print(f"警告: {message}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
