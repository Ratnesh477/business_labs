# Launches all three simple web UIs in parallel for interactive demo:
#   Task 1 (Knowledge Brain):    http://127.0.0.1:8000
#   Task 2 (Inbox Agent):        http://127.0.0.1:3001
#   Task 3 (Meeting to Scope):   http://127.0.0.1:8003
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

$p1 = Start-Process -FilePath "python" -ArgumentList "-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8000" -WorkingDirectory "$root\task1-knowledge-brain" -PassThru
$p2 = Start-Process -FilePath "npm.cmd" -ArgumentList "run","ui" -WorkingDirectory "$root\task2-inbox-agent" -PassThru
$p3 = Start-Process -FilePath "python" -ArgumentList "ui.py" -WorkingDirectory "$root\task3-meeting-to-scope" -PassThru

Write-Host "All 3 UIs launched:"
Write-Host "  Task 1 (Knowledge Brain):  http://127.0.0.1:8000"
Write-Host "  Task 2 (Inbox Agent):      http://127.0.0.1:3001"
Write-Host "  Task 3 (Meeting to Scope): http://127.0.0.1:8003"
Write-Host "Press Enter to stop all 3 servers..."
Read-Host | Out-Null

foreach ($p in @($p1, $p2, $p3)) {
  if ($p -and -not $p.HasExited) { Stop-Process -Id $p.Id -Force }
}
