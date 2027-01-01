# Voz local de Windows (voces OneCore) con marcas de palabra. Recibe un JSON de trabajo.
param([Parameter(Mandatory = $true)][string]$Job)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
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
$voices = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices
if ($work.list) {
    $listing = @($voices | ForEach-Object { @{ name = $_.DisplayName; language = $_.Language; gender = "$($_.Gender)" } })
    [System.IO.File]::WriteAllText($work.output, (ConvertTo-Json -InputObject $listing -Depth 4))
    exit 0
}
$voice = $voices | Where-Object { $_.DisplayName -like "*$($work.voice)*" } | Select-Object -First 1
if (-not $voice) { throw "No existe la voz '$($work.voice)'" }
$synth.Voice = $voice
$synth.Options.SpeakingRate = [double]$work.rate
$synth.Options.IncludeWordBoundaryMetadata = $true
$results = @()
foreach ($item in $work.items) {
    $stream = Wait-Operation ($synth.SynthesizeTextToStreamAsync($item.text)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
    $reader = [Windows.Storage.Streams.DataReader]::new($stream.GetInputStreamAt(0))
    [void](Wait-Operation ($reader.LoadAsync([uint32]$stream.Size)) ([uint32]))
    $bytes = New-Object byte[] $stream.Size
    $reader.ReadBytes($bytes)
    [System.IO.File]::WriteAllBytes($item.wav, $bytes)
    $cues = @()
    foreach ($track in $stream.TimedMetadataTracks) {
        if ($track.Id -ne 'SpeechWord') { continue }
        foreach ($cue in $track.Cues) { $cues += @{ start = $cue.StartTime.TotalSeconds; offset = $cue.StartPositionInInput; end_offset = $cue.EndPositionInInput } }
    }
    $results += @{ id = $item.id; cues = $cues }
}
[System.IO.File]::WriteAllText($work.output, (ConvertTo-Json -InputObject @{ voice = $voice.DisplayName; language = $voice.Language; items = $results } -Depth 6))
