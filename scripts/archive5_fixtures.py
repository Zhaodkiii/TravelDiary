"""Resolve external test images before changing any simulator fixtures."""
import json
import os
from pathlib import Path


def load_fixtures():
    manifest = Path(__file__).resolve().parent / "fixtures/archive5/manifest.json"
    cases = json.loads(manifest.read_text())
    original = Path("/Volumes/Dream/手帐/素材")
    root = Path(os.environ.get("TRAVELDIARY_FIXTURE_ROOT") or original).expanduser()
    for case in cases:
        for kind in ("photos", "stickers"):
            paths = [root / Path(name).relative_to(original) for name in case[kind]]
            for path in paths:
                if not path.is_file():
                    raise SystemExit(f"缺少测试素材 {path}，请挂载素材盘或设置 TRAVELDIARY_FIXTURE_ROOT。")
            case[kind] = paths
    return cases
