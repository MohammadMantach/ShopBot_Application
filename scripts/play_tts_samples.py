"""Play selected TTS review MP3s with Windows MediaPlayer."""

from __future__ import annotations

import sys
import time
from pathlib import Path

OUT = Path("data/tts_review")
NAMES = sys.argv[1:] or [
    "q_greet_current",
    "q_greet_curated",
    "q_greet_gemini_bare",
    "q_order_current",
    "q_order_curated",
    "q_order_slow",
    "q_return_current",
    "q_return_curated",
]


def play(path: Path) -> None:
    import clr  # type: ignore  # noqa: F401

    # Prefer PowerShell host via subprocess-free COM
    import subprocess

    ps = f"""
Add-Type -AssemblyName presentationCore
$p = New-Object System.Windows.Media.MediaPlayer
$p.Open([Uri]::new((Resolve-Path '{path.resolve()}').Path))
$p.Volume = 1
Start-Sleep -Milliseconds 250
$p.Play()
$n = 0
while ($n -lt 80) {{
  Start-Sleep -Milliseconds 200
  $n++
  if ($p.NaturalDuration.HasTimeSpan -and $p.Position -ge $p.NaturalDuration.TimeSpan) {{ break }}
}}
if ($p.NaturalDuration.HasTimeSpan) {{
  $left = [int](($p.NaturalDuration.TimeSpan - $p.Position).TotalMilliseconds)
  if ($left -gt 0) {{ Start-Sleep -Milliseconds ($left + 250) }}
}}
$p.Stop(); $p.Close()
Write-Host 'played {path.name}'
"""
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        check=False,
    )


def main() -> None:
    for name in NAMES:
        path = OUT / f"{name}.mp3" if not name.endswith(".mp3") else OUT / name
        if not path.exists() or path.stat().st_size < 400:
            print("SKIP", path)
            continue
        print("PLAY", path.name, path.stat().st_size)
        play(path)
        time.sleep(0.35)
    print("DONE")


if __name__ == "__main__":
    main()
