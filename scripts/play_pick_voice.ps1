Add-Type -AssemblyName PresentationCore
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.Rate = 1
$synth.Volume = 100

$items = @(
  @{ Tag = "A";  File = "A_greet.mp3";  Say = "Option A. Lebanese Layla." },
  @{ Tag = "B";  File = "B_greet.mp3";  Say = "Option B. Syrian Amany." },
  @{ Tag = "C";  File = "C_greet.mp3";  Say = "Option C. Jordanian Sana." },
  @{ Tag = "D";  File = "D_greet.mp3";  Say = "Option D. Egyptian Salma." },
  @{ Tag = "E";  File = "E_greet.mp3";  Say = "Option E. Saudi Zariyah." },
  @{ Tag = "F";  File = "F_greet.mp3";  Say = "Option F. Emirati Fatima." },
  @{ Tag = "A2"; File = "A2_greet.mp3"; Say = "Option A 2. Layla a bit faster." },
  @{ Tag = "B2"; File = "B2_greet.mp3"; Say = "Option B 2. Amany a bit faster." }
)

foreach ($item in $items) {
  $path = Resolve-Path ("data\tts_review\pick\" + $item.File)
  Write-Host ("PLAY " + $item.Tag + " " + $item.Say)
  $synth.Speak($item.Say)
  Start-Sleep -Milliseconds 250
  $p = New-Object System.Windows.Media.MediaPlayer
  $p.Open([Uri]::new($path.Path))
  $p.Volume = 1
  Start-Sleep -Milliseconds 250
  $p.Play()
  $n = 0
  while ($n -lt 100) {
    Start-Sleep -Milliseconds 200
    $n++
    if ($p.NaturalDuration.HasTimeSpan -and $p.Position -ge $p.NaturalDuration.TimeSpan) { break }
  }
  if ($p.NaturalDuration.HasTimeSpan) {
    $left = [int](($p.NaturalDuration.TimeSpan - $p.Position).TotalMilliseconds)
    if ($left -gt 0) { Start-Sleep -Milliseconds ($left + 300) }
  }
  $p.Stop(); $p.Close()
  Start-Sleep -Milliseconds 500
}
Write-Host "DONE_PICK — reply with letter A B C D E F A2 or B2"
