Add-Type -AssemblyName PresentationCore
$files = @(
  "rate_g_m6",
  "rate_g_m8",
  "rate_g_m10",
  "rate_g_m12",
  "rate_o_m8",
  "rate_o_m10"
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
  while ($n -lt 80) {
    Start-Sleep -Milliseconds 200
    $n++
    if ($p.NaturalDuration.HasTimeSpan -and $p.Position -ge $p.NaturalDuration.TimeSpan) { break }
  }
  if ($p.NaturalDuration.HasTimeSpan) {
    $left = [int](($p.NaturalDuration.TimeSpan - $p.Position).TotalMilliseconds)
    if ($left -gt 0) { Start-Sleep -Milliseconds ($left + 300) }
  }
  $p.Stop(); $p.Close()
  Start-Sleep -Milliseconds 300
}
Write-Host "DONE_RATE"
