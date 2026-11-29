Add-Type -AssemblyName PresentationCore
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.Rate = 1
$synth.Volume = 100

$items = @(
  @{ File = "C_greet.mp3"; Say = "Option C. Jordanian Sana. Greeting." },
  @{ File = "D_greet.mp3"; Say = "Option D. Egyptian Salma. Greeting." },
  @{ File = "C_order.mp3"; Say = "Option C again. Order update." },
  @{ File = "D_order.mp3"; Say = "Option D again. Order update." },
  @{ File = "C_greet.mp3"; Say = "Last time. Option C." },
  @{ File = "D_greet.mp3"; Say = "Last time. Option D." }
)

foreach ($item in $items) {
  $path = Resolve-Path ("data\tts_review\pick\" + $item.File)
  Write-Host ("PLAY " + $item.File + " — " + $item.Say)
  $synth.Speak($item.Say)
  Start-Sleep -Milliseconds 200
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
    if ($left -gt 0) { Start-Sleep -Milliseconds ($left + 300) }
  }
  $p.Stop(); $p.Close()
  Start-Sleep -Milliseconds 450
}
Write-Host "DONE — reply C or D"
