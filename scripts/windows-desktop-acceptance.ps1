# Windows desktop acceptance toolkit for OJU Video Forge.
#
# Small, self-contained helpers used to produce the Milestone 6 interactive
# acceptance evidence (see docs/reviews/DESKTOP-APPLICATION-IMPLEMENTATION-REPORT.md).
# Everything here is read-only or drives only the OJU Video Forge window / its own
# installer; nothing touches other applications or system state.
#
# Verbs:
#   capture  - save a screenshot of the interactive desktop to a PNG
#   maximize - maximize the app window and print its size
#   dump     - print the UIA control tree of the app window (names + types)
#   click    - click a named button in the app window (UIA InvokePattern)
#   type     - click a named field, select-all, and type text
#   scroll   - scroll the app window by N wheel notches and dump visible controls
#
# Usage examples:
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/windows-desktop-acceptance.ps1 capture -OutPath shot.png
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/windows-desktop-acceptance.ps1 dump
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/windows-desktop-acceptance.ps1 click -Name Save
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/windows-desktop-acceptance.ps1 type -Name 'Remote backend URL' -Text 'http://127.0.0.1:8001'
param(
  [Parameter(Mandatory = $true, Position = 0)]
  [ValidateSet('capture', 'maximize', 'dump', 'click', 'type', 'scroll')]
  [string]$Verb,
  [string]$ProcessName = 'OJU Video Forge',
  [string]$OutPath,
  [string]$Name,
  [string]$Text,
  [int]$WheelDown = 0
)

$ErrorActionPreference = 'Stop'

function Get-AppWindow {
  $p = Get-Process -Name $ProcessName -ErrorAction SilentlyContinue |
    Where-Object { $_.MainWindowHandle -ne [IntPtr]::Zero } | Select-Object -First 1
  if (-not $p) { throw 'NO-WINDOW' }
  return $p
}

function Get-WindowElement($p) {
  Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
  $root = [System.Windows.Automation.AutomationElement]::RootElement
  $cond = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::ProcessIdProperty, [int]$p.Id)
  $win = $root.FindFirst([System.Windows.Automation.TreeScope]::Children, $cond)
  if (-not $win) { throw 'NO-UIA-WINDOW' }
  return $win
}

function Find-ByName($win, $target) {
  $all = $win.FindAll([System.Windows.Automation.TreeScope]::Descendants,
    [System.Windows.Automation.Condition]::TrueCondition)
  return $all | Where-Object { $_.Current.Name -eq $target } | Select-Object -First 1
}

switch ($Verb) {
  'capture' {
    if (-not $OutPath) { throw 'capture requires -OutPath' }
    Add-Type -AssemblyName System.Windows.Forms, System.Drawing
    $b = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $bmp = New-Object System.Drawing.Bitmap($b.Width, $b.Height)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    try { $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size) } finally { $g.Dispose() }
    $bmp.Save($OutPath, [System.Drawing.Imaging.ImageFormat]::Png)
    $bmp.Dispose()
    Write-Output ("Saved {0} ({1} bytes)" -f (Resolve-Path $OutPath).Path, (Get-Item $OutPath).Length)
  }
  'maximize' {
    Add-Type @'
using System;
using System.Runtime.InteropServices;
public class OjuWin {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  public struct RECT { public int Left, Top, Right, Bottom; }
}
'@
    $p = Get-AppWindow
    [void][OjuWin]::ShowWindow($p.MainWindowHandle, 3)
    [void][OjuWin]::SetForegroundWindow($p.MainWindowHandle)
    Start-Sleep -Milliseconds 400
    $r = New-Object OjuWin+RECT
    [void][OjuWin]::GetWindowRect($p.MainWindowHandle, [ref]$r)
    Write-Output ("Window '{0}' pid={1} size={2}x{3}" -f $p.MainWindowTitle, $p.Id, ($r.Right - $r.Left), ($r.Bottom - $r.Top))
  }
  'dump' {
    $p = Get-AppWindow; $win = Get-WindowElement $p
    $all = $win.FindAll([System.Windows.Automation.TreeScope]::Descendants,
      [System.Windows.Automation.Condition]::TrueCondition)
    foreach ($el in $all) {
      $n = $el.Current.Name
      if ([string]::IsNullOrWhiteSpace($n)) { continue }
      Write-Output ('{0} :: {1}' -f $el.Current.ControlType.ProgrammaticName, $n)
    }
  }
  'click' {
    if (-not $Name) { throw 'click requires -Name' }
    $p = Get-AppWindow; $win = Get-WindowElement $p
    $el = Find-ByName $win $Name
    if (-not $el) { throw ('NOT-FOUND: ' + $Name) }
    $el.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
    Write-Output ('Clicked: ' + $Name)
  }
  'type' {
    if (-not $Name -or -not $Text) { throw 'type requires -Name and -Text' }
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type @'
using System;
using System.Runtime.InteropServices;
public class OjuClick {
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, UIntPtr e);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
}
'@
    $p = Get-AppWindow
    [void][OjuClick]::SetForegroundWindow($p.MainWindowHandle)
    Start-Sleep -Milliseconds 300
    $win = Get-WindowElement $p
    $el = Find-ByName $win $Name
    if (-not $el) { throw ('NOT-FOUND: ' + $Name) }
    $r = $el.Current.BoundingRectangle
    [void][OjuClick]::SetCursorPos([int]($r.X + $r.Width / 2), [int]($r.Y + $r.Height / 2))
    Start-Sleep -Milliseconds 200
    [OjuClick]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
    [OjuClick]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
    Start-Sleep -Milliseconds 300
    [System.Windows.Forms.SendKeys]::SendWait('^a')
    Start-Sleep -Milliseconds 150
    [System.Windows.Forms.SendKeys]::SendWait($Text)
    Write-Output ('Typed into ' + $Name + ': ' + $Text)
  }
  'scroll' {
    Add-Type @'
using System;
using System.Runtime.InteropServices;
public class OjuWheel {
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, int dx, int dy, uint d, UIntPtr e);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  public struct RECT { public int Left, Top, Right, Bottom; }
}
'@
    $p = Get-AppWindow
    [void][OjuWheel]::SetForegroundWindow($p.MainWindowHandle)
    Start-Sleep -Milliseconds 300
    # Scroll at the centre of the app window (no hard-coded screen coordinate).
    $wr = New-Object OjuWheel+RECT
    [void][OjuWheel]::GetWindowRect($p.MainWindowHandle, [ref]$wr)
    $cx = [int](($wr.Left + $wr.Right) / 2)
    $cy = [int](($wr.Top + $wr.Bottom) / 2)
    [void][OjuWheel]::SetCursorPos($cx, $cy)
    $dir = if ($WheelDown -gt 0) { -120 } else { 120 }
    for ($i = 0; $i -lt [Math]::Abs($WheelDown); $i++) {
      [OjuWheel]::mouse_event(0x0800, 0, $dir, 0, [UIntPtr]::Zero)
      Start-Sleep -Milliseconds 120
    }
    $win = Get-WindowElement $p
    $all = $win.FindAll([System.Windows.Automation.TreeScope]::Descendants,
      [System.Windows.Automation.Condition]::TrueCondition)
    foreach ($el in $all) {
      $n = $el.Current.Name
      if (-not [string]::IsNullOrWhiteSpace($n) -and -not $el.Current.IsOffscreen) {
        Write-Output ('{0} :: {1}' -f $el.Current.ControlType.ProgrammaticName, $n)
      }
    }
  }
}
