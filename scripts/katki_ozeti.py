from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_git(args: list[str]) -> str:
    res = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    return res.stdout.strip()


def main() -> None:
    branch = run_git(["rev-parse", "--abbrev-ref", "HEAD"])
    head = run_git(["rev-parse", "--short", "HEAD"])
    recent = run_git(["log", "-n", "8", "--oneline"])
    whitelist = json.loads((ROOT / "contracts/ozellik_beyaz_liste.json").read_text(encoding="utf-8"))
    schema = json.loads((ROOT / "contracts/schema.json").read_text(encoding="utf-8"))

    lines = [
        "# Katkı Özeti: `fct_israf_risk_egitim`",
        "",
        f"- **Dal / HEAD:** `{branch}` @ `{head}`",
        f"- **Beyaz liste özellik sayısı:** `{len(whitelist['allowed_features'])}`",
        f"- **Şema kolonları:** `{', '.join(schema['columns'].keys())}`",
        "- **dbt tam build:** `112` adım (`9 models, 103 data tests, 1 source, 514 macros`)",
        "- **Hedef tanımı bulgusu:** `hedef_ham_fire_orani >= 50` için eğitim `%38,8`, test `%38,9`, `> 50` oranı `%0`, baseline `~%61` (hoca/B kararı bekleniyor).",
        "",
        "## Son Commit'ler",
        "```text",
        recent,
        "```",
    ]
    out = ROOT / "docs/KATKI_OZETI.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Yazildi:", out)


if __name__ == "__main__":
    main()