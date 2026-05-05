"""Load case manifests, visible artifacts, and (separately) hidden ground truth.

Hidden ground truth is loaded ONLY by the simulator and the evaluator. The
agent never gets a CaseLoader; it only gets a FakeSellerAPI which closes over
the visible artifacts.

CaseLoader 把磁盘上的 case 文件夹，读成内存里的 LoadedCase 对象。

"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

from .schemas import CaseManifest, GroundTruth


VISIBLE_DOMAINS = (
    "store_performance",
    "product_performance",
    "ads_performance",
    "inventory_status",
    "goals",
    "relationships",
)


def _read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _hash_json(obj: Any) -> str:
    canonical = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(canonical).hexdigest()


@dataclass
class LoadedCase:
    case_id: str
    case_dir: Path
    manifest: CaseManifest
    visible: Dict[str, Any]
    hidden: GroundTruth
    fixture_hash: str

    def visible_only_view(self) -> Dict[str, Any]:
        """Public view of visible data only. Never includes hidden."""
        return dict(self.visible)


class CaseLoader:
    def __init__(self, cases_root: Path):
        self.cases_root = Path(cases_root)
        if not self.cases_root.exists():
            raise FileNotFoundError(f"cases root does not exist: {self.cases_root}")

    def list_case_ids(self) -> List[str]:
        return sorted(
            p.name
            for p in self.cases_root.iterdir()
            if p.is_dir() and (p / "case_manifest.json").exists()
        )

    def load(self, case_id: str) -> LoadedCase:
        case_dir = self.cases_root / case_id
        manifest_path = case_dir / "case_manifest.json"
        if not manifest_path.exists():
            raise FileNotFoundError(f"manifest missing: {manifest_path}")

        manifest_raw = _read_json(manifest_path)
        manifest = CaseManifest.model_validate(manifest_raw)

        visible: Dict[str, Any] = {}
        for rel in manifest.visible_files:
            domain = Path(rel).stem
            payload = _read_json(case_dir / rel)
            visible[domain] = payload

        hidden_raw = _read_json(case_dir / manifest.hidden_file)
        hidden = GroundTruth.model_validate(hidden_raw)

        fixture_hash = _hash_json({
            "manifest": manifest_raw,
            "visible": visible,
            "hidden": hidden_raw,
        })

        return LoadedCase(
            case_id=manifest.case_id,
            case_dir=case_dir,
            manifest=manifest,
            visible=visible,
            hidden=hidden,
            fixture_hash=fixture_hash,
        )
