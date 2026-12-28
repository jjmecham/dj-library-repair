[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$Root = "C:\Users\Jeremy\Music",
    [string[]]$JunkFiles = @("desktop.ini", "thumbs.db")
)

function Get-DirectoryEntries {
    param([string]$LiteralPath)

    try {
        @(Get-ChildItem -LiteralPath $LiteralPath -Force -ErrorAction Stop)
    }
    catch {
        Write-Warning "Access denied or unreadable: $LiteralPath"
        $null
    }
}

function Test-IsGhostFolder {
    param([object[]]$Entries)

    if ($null -eq $Entries -or $Entries.Count -eq 0) {
        return $false
    }

    $visible = @($Entries | Where-Object {
        -not ($_.Attributes -band [System.IO.FileAttributes]::Hidden) -and
        -not ($_.Attributes -band [System.IO.FileAttributes]::System)
    })

    return ($visible.Count -eq 0)
}

function Clear-JunkAttributes {
    param([System.IO.FileSystemInfo]$Item)

    $mask = (-bnot ([System.IO.FileAttributes]::Hidden -bor [System.IO.FileAttributes]::System))
    $newAttrs = $Item.Attributes -band $mask
    if ($newAttrs -ne $Item.Attributes) {
        $Item.Attributes = $newAttrs
    }
}

function Show-GhostFolders {
    Write-Host "`n=== Ghost Folders (Appear Empty but Contain Hidden/System Items) ===`n"

    Get-ChildItem -LiteralPath $Root -Directory -Recurse -ErrorAction SilentlyContinue |
        Where-Object {
            $entries = Get-DirectoryEntries -LiteralPath $_.FullName
            $null -ne $entries -and (Test-IsGhostFolder -Entries $entries)
        } |
        Select-Object -ExpandProperty FullName
}

function Fix-GhostFolders {
    Write-Host "`n=== Fixing Ghost Folders ===`n"

    $candidates = Get-ChildItem -LiteralPath $Root -Directory -Recurse -ErrorAction SilentlyContinue |
        Sort-Object { $_.FullName.Length } -Descending

    foreach ($folder in $candidates) {
        $entries = Get-DirectoryEntries -LiteralPath $folder.FullName
        if ($null -eq $entries) { continue }

        if (-not (Test-IsGhostFolder -Entries $entries)) { continue }

        Write-Host "Processing: $($folder.FullName)"

        # Only clear Hidden/System on targeted junk files (preserves legitimate hidden files)
        foreach ($entry in $entries) {
            if (-not $entry.PSIsContainer -and ($JunkFiles -contains $entry.Name)) {
                if ($PSCmdlet.ShouldProcess($entry.FullName, "Clear Hidden/System attributes and remove junk file")) {
                    Clear-JunkAttributes -Item $entry
                    Remove-Item -LiteralPath $entry.FullName -Force
                }
            }
        }

        # Re-check contents before removing the folder
        $remaining = Get-DirectoryEntries -LiteralPath $folder.FullName
        if ($null -ne $remaining -and $remaining.Count -eq 0) {
            if ($PSCmdlet.ShouldProcess($folder.FullName, "Delete now-empty folder")) {
                Remove-Item -LiteralPath $folder.FullName -Force
            }
        }
    }

    Write-Host "`nGhost folder cleanup complete.`n"
}

function Show-EmptyFolders {
    Write-Host "`n=== Truly Empty Folders (Safe to Delete) ===`n"

    Get-ChildItem -LiteralPath $Root -Directory -Recurse -ErrorAction SilentlyContinue |
        Where-Object {
            $entries = Get-DirectoryEntries -LiteralPath $_.FullName
            $null -ne $entries -and $entries.Count -eq 0
        } |
        Select-Object -ExpandProperty FullName
}

function Delete-EmptyFolders {
    Write-Host "`n=== Deleting Truly Empty Folders ===`n"

    Get-ChildItem -LiteralPath $Root -Directory -Recurse -ErrorAction SilentlyContinue |
        Sort-Object { $_.FullName.Length } -Descending |
        Where-Object {
            $entries = Get-DirectoryEntries -LiteralPath $_.FullName
            $null -ne $entries -and $entries.Count -eq 0
        } |
        ForEach-Object {
            if ($PSCmdlet.ShouldProcess($_.FullName, "Delete empty folder")) {
                Remove-Item -LiteralPath $_.FullName -Force
            }
        }

    Write-Host "`nDone.`n"
}

while ($true) {
    Write-Host "==============================="
    Write-Host "   Music Folder Maintenance"
    Write-Host "==============================="
    Write-Host "1. Show ghost folders"
    Write-Host "2. Fix ghost folders"
    Write-Host "3. Show truly empty folders"
    Write-Host "4. Delete truly empty folders"
    Write-Host "5. Exit"
    Write-Host "==============================="
    $choice = Read-Host "Choose an option"

    switch ($choice) {
        "1" { Show-GhostFolders }
        "2" { Fix-GhostFolders }
        "3" { Show-EmptyFolders }
        "4" { Delete-EmptyFolders }
        "5" { return }
        default { Write-Host "Invalid selection. Try again." }
    }
}
