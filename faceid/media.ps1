# Prints one JSON line whenever the song playing in Windows changes, and every few seconds for the position.
# Also prints new WhatsApp notifications; those of any other program are ignored here.
# Read only: it never controls the player. Ends when the island closes its input.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
Add-Type -AssemblyName System.Runtime.WindowsRuntime
try { $null = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime] } catch { }  # Windows N has no media parts
$null = [Windows.Storage.Streams.DataReader, Windows.Storage.Streams, ContentType = WindowsRuntime]
$null = [Windows.UI.Notifications.Management.UserNotificationListener, Windows.UI.Notifications.Management, ContentType = WindowsRuntime]
$asTask = [WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Wait-Result($Operation, [type]$Type) {
    $task = $asTask.MakeGenericMethod($Type).Invoke($null, @($Operation))
    if (-not $task.Wait(3000)) { throw 'timeout' }
    $task.Result
}
$asStream = [IO.WindowsRuntimeStreamExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsStreamForRead' -and $_.GetParameters().Count -eq 1 } | Select-Object -First 1
function Get-Art($Reference) {
    if (-not $Reference) { return '' }
    $stream = Wait-Result ($Reference.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType])
    # PowerShell cannot match this COM object to the method by itself, but .NET can.
    $net = $asStream.Invoke($null, @($stream))
    try {
        if ($net.Length -gt 4MB) { return '' }
        $copy = New-Object IO.MemoryStream
        $net.CopyTo($copy)
        [Convert]::ToBase64String($copy.ToArray())
    } finally { $net.Dispose() }
}

function Get-Manager {  # without it there is no song, but the messages still come
    try {
        Wait-Result ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) `
            ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
    } catch { $null }
}
$manager = Get-Manager
$listType = [System.Collections.Generic.IReadOnlyList[Windows.UI.Notifications.UserNotification]]
$seen = $null; $asked = $false; $told = ''
function Set-State([string]$State) {  # so the island can say why nothing arrives
    if ($State -ne $script:told) { $script:told = $State; [ordered]@{ messages = $State } | ConvertTo-Json -Compress }
}
function Show-Messages {
    $listener = [Windows.UI.Notifications.Management.UserNotificationListener]::Current
    $access = "$($listener.GetAccessStatus())"
    if ($access -ne 'Allowed' -and -not $script:asked) {
        $script:asked = $true
        $kind = [Windows.UI.Notifications.Management.UserNotificationListenerAccessStatus]
        $access = try { "$(Wait-Result ($listener.RequestAccessAsync()) $kind)" } catch { $access }
    }
    if ($access -eq 'Denied') { Set-State 'denied'; return }
    $ids = @{}
    foreach ($n in (Wait-Result ($listener.GetNotificationsAsync(1)) $listType)) {
        $app = try { "$($n.AppInfo.AppUserModelId)" } catch { '' }
        if ($app -notmatch 'WhatsApp') { continue }
        $ids[$n.Id] = $true
        if ($null -eq $script:seen -or $script:seen.ContainsKey($n.Id)) { continue }  # older than the island
        $texts = @(try {  # one that cannot be read must not stop the others
            $binding = $n.Notification.Visual.GetBinding('ToastGeneric')
            if (-not $binding) { $binding = @($n.Notification.Visual.Bindings)[0] }
            @($binding.GetTextElements() | ForEach-Object { $_.Text })
        } catch { })
        if (-not $texts) { continue }
        [ordered]@{ message = $true; app = $app; title = "$($texts[0])"; text = "$($texts[1..9] -join ' ')" } | ConvertTo-Json -Compress
    }
    $script:seen = $ids
    Set-State 'ok'
}
$closed = [Console]::OpenStandardInput().ReadAsync((New-Object byte[] 1), 0, 1)  # [Console]::In would block here
$lastSong = $lastState = $null; $tick = 0; $artTries = 0
while (-not $closed.Wait(400)) {
    $tick++
    if ($tick % 3 -eq 0) { try { Show-Messages } catch { Set-State "$(if ("$($_.Exception)" -match 'denied|negado|0x80070005') { 'denied' } else { 'error' })" } }
    try {
        if (-not $manager) {
            if ($tick % 25 -eq 0) { $manager = Get-Manager }
            if (-not $manager) { continue }
        }
        $session = $manager.GetCurrentSession()
        if (-not $session) {
            if ($lastState -ne 'none') { '{"playing":false,"title":""}'; $lastState = 'none'; $lastSong = $null }
            continue
        }
        $info = Wait-Result ($session.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
        $time = $session.GetTimelineProperties()
        $playing = "$($session.GetPlaybackInfo().PlaybackStatus)" -eq 'Playing'
        $song = "$($info.Title)|$($info.Artist)|$($session.SourceAppUserModelId)"
        $state = "$song|$playing|$($time.LastUpdatedTime.Ticks)"
        $data = $null
        if ($song -ne $lastSong) { $artTries = 6 }  # players often publish the cover a moment later
        if ($state -ne $lastState -or $artTries -gt 0) {
            $data = [ordered]@{
                title = "$($info.Title)"; artist = "$($info.Artist)"; app = "$($session.SourceAppUserModelId)"
                playing = $playing; position = $time.Position.TotalSeconds; duration = $time.EndTime.TotalSeconds
                updated = $time.LastUpdatedTime.ToUnixTimeMilliseconds() / 1000.0
            }
            if ($artTries -gt 0) {
                $artTries--
                $art = try { Get-Art $info.Thumbnail } catch { '' }
                $data.art = $art
            }
            $lastSong = $song; $lastState = $state
            $data | ConvertTo-Json -Compress
        }
    } catch { }  # a player closing in the middle of a reading
}
