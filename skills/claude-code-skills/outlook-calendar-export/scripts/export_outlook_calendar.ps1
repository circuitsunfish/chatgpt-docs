<#
.SYNOPSIS
  Export a day (or date range) of Outlook calendar events to CSV, for any
  downstream use -- timesheet reconciliation, daily planning review, etc.

.DESCRIPTION
  Attaches to your already-running, already-authenticated Outlook desktop
  client over COM (same access level as using File > Export yourself --
  this is local client automation, not a workaround of any server-side
  anti-automation control a project's own notes may have hit trying to
  fetch a published ICS feed over HTTP; that's a different mechanism
  entirely, talking to Exchange's backend rather than your own already-open
  Outlook session). Read-only: Restrict()/Categories reads don't modify
  anything in the mailbox.

  If Outlook isn't already running, this launches it -- New-Object
  -ComObject can only ever start classic Outlook (COM automation isn't
  supported by "new Outlook" at all) -- and explicitly displays the
  Calendar folder, since a COM-launched instance otherwise runs invisibly
  in the background with no window at all.

  Writes a minimal, fixed column set: Event Name, Start Date, Start Time,
  End Date, End Time, and one billing/category tag column (header name
  configurable via -CategoryColumnName, default "Task Profile ID") read
  from Outlook's stock Categories field -- a comma-joined string of every
  category assigned to an item. Deliberately excludes body text and
  attendee lists to keep output small and avoid pulling sensitive meeting
  content into a file that might get committed somewhere.

.PARAMETER Date
  Single day to export (defaults to today). Ignored if -Start/-End given.

.PARAMETER Start
.PARAMETER End
  Explicit date range, inclusive, if you want more than one day in one file.

.PARAMETER OutDir
  Destination folder. Defaults to the current directory. Created if it
  doesn't exist.

.PARAMETER OutFile
  Exact output filename. Defaults to "<yy-M-d>.csv" (or "<yy-M-d>_to_<yy-M-d>.csv"
  for a multi-day range) inside -OutDir.

.PARAMETER CategoryColumnName
  Header label for the Categories column in the output CSV. Defaults to
  "Task Profile ID" -- override this if a calling project's downstream
  parser expects a differently-named tag column.

.EXAMPLE
  .\export_outlook_calendar.ps1
  Exports today into the current directory as yy-M-d.csv.

.EXAMPLE
  .\export_outlook_calendar.ps1 -Start 12/14/2026 -End 12/17/2026 -OutDir C:\exports

.EXAMPLE
  # Called from another project's own wrapper script, which then applies
  # its own folder/naming convention on top:
  & "$HOME\.claude\skills\outlook-calendar-export\scripts\export_outlook_calendar.ps1" `
      -Date $Date -OutDir $myProjectOutDir -CategoryColumnName "Billing Code"
#>
param(
    [datetime]$Date = (Get-Date).Date,
    [datetime]$Start,
    [datetime]$End,
    [string]$OutDir = ".",
    [string]$OutFile,
    [string]$CategoryColumnName = "Task Profile ID"
)

$ErrorActionPreference = "Stop"

if (-not $Start) { $Start = $Date.Date }
if (-not $End) { $End = $Start }
$End = $End.Date.AddDays(1).AddSeconds(-1)  # inclusive end of day

# If Outlook isn't running, launch it rather than requiring a separate
# manual launch step first.
$launchedFresh = $false
try {
    $outlook = [Runtime.InteropServices.Marshal]::GetActiveObject("Outlook.Application")
} catch {
    Write-Host "Outlook isn't running -- launching it now..."
    $outlook = New-Object -ComObject Outlook.Application
    $launchedFresh = $true
}

$namespace = $outlook.GetNamespace("MAPI")
$calendar = $namespace.GetDefaultFolder(9)  # olFolderCalendar

if ($launchedFresh) {
    # New-Object creates a background COM server with no visible window at
    # all by default -- explicitly display the Calendar folder so you get
    # the familiar full Outlook window instead of it running invisibly.
    $calendar.Display()
    # First-launch profile load takes a few seconds; querying Items/Restrict
    # too early against a not-yet-loaded store throws, so give it a moment.
    # This does NOT guarantee the mailbox has finished syncing new/changed
    # items from the server yet -- it only avoids the load-time exception.
    # A longer wait here is a heuristic margin for that, not a real
    # sync-complete signal (COM doesn't expose one easily).
    Start-Sleep -Seconds 15
}

$items = $calendar.Items
$items.IncludeRecurrences = $true
$items.Sort("[Start]")

# Outlook's Restrict() wants its own date-filter string format.
$filterStart = $Start.ToString("g")
$filterEnd = $End.ToString("g")
$filter = "[Start] >= '$filterStart' AND [Start] <= '$filterEnd'"
$events = $items.Restrict($filter)

if (-not (Test-Path $OutDir)) {
    New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
}

if (-not $OutFile) {
    $startStamp = $Start.ToString("yy-M-d")
    if ($Start.Date -eq $End.Date) {
        $OutFile = "$startStamp.csv"
    } else {
        $endStamp = $End.ToString("yy-M-d")
        $OutFile = "${startStamp}_to_${endStamp}.csv"
    }
}
$outPath = Join-Path $OutDir $OutFile

function Get-CategoryTag($item) {
    # Categories is a single comma-joined string of every category assigned
    # to the item (e.g. "41038DCF" or "meetings, TRAIN" if more than one is
    # applied). Passed through unmodified -- a downstream parser that
    # substring-searches the tag text (rather than expecting exactly one
    # value) handles multi-category items fine without special-casing here.
    if ($item.Categories) { return [string]$item.Categories }
    return ""
}

function ConvertTo-CsvField($value) {
    $v = if ($null -eq $value) { "" } else { [string]$value }
    return '"' + ($v -replace '"', '""') + '"'
}

$rows = New-Object System.Collections.Generic.List[string]
$rows.Add('"Event Name","Start Date","Start Time","End Date","End Time","' + ($CategoryColumnName -replace '"', '""') + '"')

foreach ($item in $events) {
    if ($item.Class -ne 26) { continue }  # 26 = olAppointment; skip anything else Restrict() might hand back
    $subject = $item.Subject
    $startDt = $item.Start
    $endDt = $item.End
    $tag = Get-CategoryTag $item

    $row = @(
        (ConvertTo-CsvField $subject),
        (ConvertTo-CsvField $startDt.ToString("M/d/yyyy")),
        (ConvertTo-CsvField $startDt.ToString("h:mm:ss tt")),
        (ConvertTo-CsvField $endDt.ToString("M/d/yyyy")),
        (ConvertTo-CsvField $endDt.ToString("h:mm:ss tt")),
        (ConvertTo-CsvField $tag)
    ) -join ","
    $rows.Add($row)
}

# UTF8 with BOM -- matches what a Python csv reader opened with
# encoding="utf-8-sig" expects, and what Outlook's own CSV export produces.
[System.IO.File]::WriteAllLines($outPath, $rows, [System.Text.UTF8Encoding]::new($true))

Write-Host "Wrote $($rows.Count - 1) events to $outPath"
