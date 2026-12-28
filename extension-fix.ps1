Clear-Host

Write-Host ""
Write-Host "=== Audio Extension Repair Tool ===" -ForegroundColor Cyan
Write-Host ""

$Root = Read-Host "Enter the folder to scan"

if (-not (Test-Path $Root)) {
    Write-Host ""
    Write-Host "Folder not found." -ForegroundColor Red
    Read-Host "Press Enter to exit"
    exit
}

$LogFile = Join-Path $Root "ExtensionRepairLog.csv"
$Results = New-Object System.Collections.Generic.List[Object]

Write-Host ""
Write-Host "Scanning $Root ..." -ForegroundColor Yellow
Write-Host ""

Get-ChildItem -Path $Root -Recurse -File |
Where-Object { $_.Extension -eq "" } |
ForEach-Object {

    try {
        $bytes = [byte[]]::new(32)

        $stream = [System.IO.File]::OpenRead($_.FullName)

        try {
            $null = $stream.Read($bytes, 0, $bytes.Length)
        }
        finally {
            $stream.Close()
            $stream.Dispose()
        }

        $hex = [BitConverter]::ToString($bytes)

        $newExt = $null

        if ($hex.StartsWith("49-44-33")) {
            $newExt = ".mp3"
        }
        elseif ($hex -match "^FF-FB|^FF-F3|^FF-F2") {
            $newExt = ".mp3"
        }
        elseif ($hex.StartsWith("66-4C-61-43")) {
            $newExt = ".flac"
        }
        elseif ($hex.StartsWith("4F-67-67-53")) {
            $newExt = ".ogg"
        }
        elseif ($hex.StartsWith("52-49-46-46")) {
            $newExt = ".wav"
        }
        elseif ($hex.StartsWith("46-4F-52-4D")) {
            $newExt = ".aiff"
        }

        if ($newExt) {

            $newName = $_.Name + $newExt

            Rename-Item -LiteralPath $_.FullName -NewName $newName -ErrorAction Stop

            $newPath = Join-Path $_.DirectoryName $newName

            $Results.Add([PSCustomObject]@{
                OriginalPath = $_.FullName
                NewPath = $newPath
                Extension = $newExt
            })

            Write-Host "Fixed: $($_.Name) -> $newName" -ForegroundColor Green
        }
    }
catch {
    Write-Host ""
    Write-Host "ERROR:" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Yellow
    Write-Host ""
}
}

if ($Results.Count -gt 0) {
    $Results | Export-Csv $LogFile -NoTypeInformation
    Write-Host ""
    Write-Host "Completed." -ForegroundColor Green
    Write-Host "$($Results.Count) file(s) repaired." -ForegroundColor Green
    Write-Host "Log saved to:"
    Write-Host $LogFile -ForegroundColor Cyan
}
else {
    Write-Host ""
    Write-Host "No extensionless audio files detected." -ForegroundColor Yellow
}

Write-Host ""
Read-Host "Press Enter to close"