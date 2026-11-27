param([string]$Shortcut, [string]$Interpreter, [string]$Relay, [string]$Base, [string]$Title, [switch]$Existing)
$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject WScript.Shell
if ($Shortcut) {
    $link = $shell.CreateShortcut($Shortcut)
    $link.TargetPath = $Interpreter
    $link.Arguments = '"' + $Relay + '" "' + $Base + '"'
    $link.WorkingDirectory = Split-Path -Parent $Relay
    $link.Save()
    return
}

# Select the tab that acknowledged this click, including when another tab is active.
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$desktop = [Windows.Automation.AutomationElement]::RootElement
$tabs = New-Object Windows.Automation.PropertyCondition(
    [Windows.Automation.AutomationElement]::ControlTypeProperty, [Windows.Automation.ControlType]::TabItem)
$deadline = [DateTime]::UtcNow.AddSeconds(2)
do {
    $windows = $desktop.FindAll([Windows.Automation.TreeScope]::Children, [Windows.Automation.Condition]::TrueCondition)
    foreach ($window in $windows) {
        try {
            $info = $window.Current
            if ($info.ClassName -notmatch '^(Chrome_WidgetWin_|MozillaWindowClass)') { continue }
            $tab = $null
            if ($info.Name -ne $Title -and !$info.Name.StartsWith($Title + ' - ')) {
                $tab = $window.FindAll([Windows.Automation.TreeScope]::Descendants, $tabs) |
                    Where-Object { $_.Current.Name -eq $Title -or $_.Current.Name.StartsWith($Title + ' - ') } | Select-Object -First 1
                if (!$tab) { continue }
            }
            $pattern = $window.GetCurrentPattern([Windows.Automation.WindowPattern]::Pattern)
            if ($pattern.Current.WindowVisualState -eq [Windows.Automation.WindowVisualState]::Minimized) {
                $pattern.SetWindowVisualState([Windows.Automation.WindowVisualState]::Normal)
            }
            if ($tab) { $tab.GetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern).Select() }
            [void]$shell.AppActivate($window.Current.Name)
            exit 0
        } catch { continue }
    }
    if ($Existing) { break }
    Start-Sleep -Milliseconds 100
} while ([DateTime]::UtcNow -lt $deadline)
exit 1
