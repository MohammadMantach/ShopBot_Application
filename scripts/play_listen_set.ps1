Add-Type -AssemblyName PresentationCore
$files = @(
  "data\tts_review\listen_greet.mp3",
  "data\tts_review\listen_order.mp3",
  "data\tts_review\listen_return.mp3",
  "data\tts_review\listen_arabizi.mp3",
  "data\tts_review\listen_product.mp3"
)
foreach ($f in $files) {
  if (-not (Test-Path $f)) { Write-Host "MISSING $f"; continue }
  $full = (Resolve-Path $f).Path
  Write-Host "PLAY $f"
  $p = New-Object System.Windows.Media.MediaPlayer
  $p.Open([Uri]::new($full))
  $p.Volume = 1
  Start-Sleep -Milliseconds 300
  $p.Play()
  $n = 0
  while ($n -lt 100) {
    Start-Sleep -Milliseconds 200
    $n++
    if ($p.NaturalDuration.HasTimeSpan -and $p.Position -ge $p.NaturalDuration.TimeSpan) { break }
  }
  if ($p.NaturalDuration.HasTimeSpan) {
    $left = [int](($p.NaturalDuration.TimeSpan - $p.Position).TotalMilliseconds)
    if ($left -gt 0) { Start-Sleep -Milliseconds ($left + 400) }
  }
  $p.Stop(); $p.Close()
  Start-Sleep -Milliseconds 400
}
Write-Host "DONE_PLAY"
