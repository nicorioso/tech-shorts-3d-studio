# Voz OneCore de Windows a partir de SSML, con marcas de palabra y sin los silencios automaticos.
param([Parameter(Mandatory = $true)][string]$Job)
$ErrorActionPreference = 'Stop'
$work = Get-Content -LiteralPath $Job -Raw -Encoding UTF8 | ConvertFrom-Json
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media, ContentType = WindowsRuntime]
[void][Windows.Storage.Streams.DataReader, Windows.Storage.Streams, ContentType = WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Wait-Operation($operation, $type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
    [void]$task.Wait(60000)
    $task.Result
}
$synth = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::new()
$voice = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object { $_.DisplayName -like "*$($work.voice)*" } | Select-Object -First 1
if (-not $voice) { throw "No existe la voz '$($work.voice)'" }
$synth.Voice = $voice
$synth.Options.IncludeWordBoundaryMetadata = $true
$synth.Options.AppendedSilence = 'Min'
$synth.Options.PunctuationSilence = 'Min'
$results = @()
foreach ($item in $work.items) {
    $clock = [System.Diagnostics.Stopwatch]::StartNew()
    $stream = Wait-Operation ($synth.SynthesizeSsmlToStreamAsync($item.ssml)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
    $reader = [Windows.Storage.Streams.DataReader]::new($stream.GetInputStreamAt(0))
    [void](Wait-Operation ($reader.LoadAsync([uint32]$stream.Size)) ([uint32]))
    $bytes = New-Object byte[] $stream.Size
    $reader.ReadBytes($bytes)
    [System.IO.File]::WriteAllBytes($item.wav, $bytes)
    $cues = @()
    foreach ($track in $stream.TimedMetadataTracks) {
        if ($track.Id -ne 'SpeechWord') { continue }
        foreach ($cue in $track.Cues) { $cues += @{ start = $cue.StartTime.TotalSeconds; offset = $cue.StartPositionInInput } }
    }
    $rate = [BitConverter]::ToUInt32($bytes, 24)
    $results += @{ id = $item.id; cues = $cues; sample_rate = $rate; seconds = ($bytes.Length - 44) / [BitConverter]::ToUInt32($bytes, 28); generation_seconds = [math]::Round($clock.Elapsed.TotalSeconds, 2) }
}
$report = @{ voice = $voice.DisplayName; load_seconds = 0; peak_memory_mb = [math]::Round((Get-Process -Id $PID).PeakWorkingSet64 / 1MB); items = $results }
[System.IO.File]::WriteAllText($work.output, (ConvertTo-Json -InputObject $report -Depth 6))
