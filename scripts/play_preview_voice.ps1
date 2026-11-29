Add-Type -AssemblyName PresentationCore
$files = @(
  "preview_1_greet",
  "preview_2_filler",
  "preview_3_order",
  "preview_4_return"
)
foreach ($f in $files) {
  $path = Resolve-Path ("data\tts_review\" + $f + ".mp3")
  Write-Host "PLAY $f"
  $p = New-Object System.Windows.Media.MediaPlayer
  $p.Open([Uri]::new($path.Path))
  $p.Volume = 1
  Start-Sleep -Milliseconds 250
  $p.Play()
  $n = 0
  while ($n -lt 120) {
    Start-Sleep -Milliseconds 200
    $n++
    if ($p.NaturalDuration.HasTimeSpan -and $p.Position -ge $p.NaturalDuration.TimeSpan) { break }
  }
  if ($p.NaturalDuration.HasTimeSpan) {
    $left = [int](($p.NaturalDuration.TimeSpan - $p.Position).TotalMilliseconds)
    if ($left -gt 0) { Start-Sleep -Milliseconds ($left + 350) }
  }
  $p.Stop(); $p.Close()
  Start-Sleep -Milliseconds 400
}
Write-Host "DONE_PREVIEW"
