Add-Type -AssemblyName PresentationCore
$files = @("e2e_greet", "e2e_return", "golden_return", "golden_greet")
foreach ($f in $files) {
  $path = "data\tts_review\$f.mp3"
  if (-not (Test-Path $path)) { Write-Host "MISSING $f"; continue }
  $full = (Resolve-Path $path).Path
  Write-Host "PLAY $f"
  $p = New-Object System.Windows.Media.MediaPlayer
  $p.Open([Uri]::new($full))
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
    if ($left -gt 0) { Start-Sleep -Milliseconds ($left + 300) }
  }
  $p.Stop(); $p.Close()
  Start-Sleep -Milliseconds 350
}
Write-Host "DONE_E2E_PLAY"
