from __future__ import annotations

import shutil
import subprocess
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(cmd: list[str]) -> str:
    res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=False)
    return res.stdout.strip()


def numstat_ozeti() -> list[str]:
    """Kisi basi eklenen/silinen satir ve dokunulan dosya sayisi (merge commit'ler haric)."""
    kisiler = run(["git", "shortlog", "-sne", "--no-merges", "HEAD"]).splitlines()
    satirlar = ["| Kişi | Commit | Eklenen satır | Silinen satır | Dosya |", "|---|---|---|---|---|"]
    for k in kisiler:
        sayi, _, kimlik = k.strip().partition("\t")
        ad = kimlik.rsplit(" <", 1)[0]
        cikti = run(["git", "log", "--no-merges", f"--author={ad}", "--numstat", "--pretty=tformat:"])
        ek = sil = 0
        dosyalar = set()
        for s in cikti.splitlines():
            p = s.split("\t")
            if len(p) == 3:
                yol = p[2]
                if yol.startswith("data/raw/") or yol.endswith((".csv", ".parquet")):
                    continue
                ek += int(p[0]) if p[0].isdigit() else 0
                sil += int(p[1]) if p[1].isdigit() else 0
                dosyalar.add(yol)
        satirlar.append(f"| {ad} | {sayi.strip()} | {ek} | {sil} | {len(dosyalar)} |")
    return satirlar

def pr_ozeti() -> list[str]:
    if not shutil.which("gh"):
        return ["GitHub CLI (`gh`) kurulu olmadığı için PR listesi otomatik üretilemedi; GitHub > Pull requests ve Insights > Contributors ekran görüntüleri eklenmelidir."]
    cikti = run(["gh", "pr", "list", "--state", "merged", "--json", "number,title,author,reviews",
                 "--template",
                 '{{range .}}| #{{.number}} | {{.title}} | {{.author.login}} | {{len .reviews}} |\n{{end}}'])
    return ["| PR | Başlık | Yazar | İnceleme sayısı |", "|---|---|---|---|", cikti]


def main() -> None:
    head = run(["git", "rev-parse", "--short", "HEAD"])
    branch = run(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    satirlar = [
        "# Katkı Özeti",
        "",
        f"Üretim tarihi: {date.today().isoformat()} | Dal: `{branch}` @ `{head}`",
        "Bu dosya `scripts/katki_ozeti.py` ile git geçmişinden otomatik üretilir; elle düzenlemeyin.",
        "",
        "## Commit sayıları (`git shortlog -sne --no-merges`)",
        "```text",
        run(["git", "shortlog", "-sne", "--no-merges", "HEAD"]),
        "```",
        "",
        "## Kişi başı satır ve dosya (`git log --numstat`)",
        *numstat_ozeti(),
        "",
        "## Birleştirilen PR'lar ve incelemeler",
        *pr_ozeti(),
        "",
        "## Ek kanıt",
        "- GitHub > Insights > Contributors ekran görüntüsü (teslimde eklenecek).",
    ]
    out = ROOT / "docs" / "KATKI_OZETI.md"
    out.write_text("\n".join(satirlar) + "\n", encoding="utf-8", newline="\n")
    print("Yazildi:", out)


if __name__ == "__main__":
    main()
