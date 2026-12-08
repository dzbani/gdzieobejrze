# Powiadomienie o wyniku aktualizacji bazy: dymek w Windows.

function Show-Toast([string]$title, [string]$body) {
    # dymek przez Windows PowerShell 5.1 (ma dostęp do powiadomień WinRT)
    $esc = { param($s) [Security.SecurityElement]::Escape($s) }
    $xml = "<toast><visual><binding template='ToastGeneric'><text>$(& $esc $title)</text><text>$(& $esc $body)</text></binding></visual></toast>"
    $ps = @"
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
`$d = New-Object Windows.Data.Xml.Dom.XmlDocument
`$d.LoadXml([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('$([Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($xml)))')))
`$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier(`$app).Show([Windows.UI.Notifications.ToastNotification]::new(`$d))
"@
    $enc = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($ps))
    & "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -EncodedCommand $enc 2>&1 | Out-Null
}

function Send-UpdateNotice([string]$title, [string]$body) {
    try { Show-Toast "GdzieObejrzę: $title" $body; return "dymek: ok" } catch { return "dymek: $($_.Exception.Message)" }
}
