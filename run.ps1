# One-command Windows PowerShell run for the whole repo:
# Starts Task 1's Knowledge Brain API, waits for /health, then runs Task 2
# and Task 3 demos against it.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "=== Task 1: Knowledge Brain ==="
Push-Location "$root\task1-knowledge-brain"
if (-not (Test-Path "data\knowledge_brain.db")) {
  Write-Host "Seeding Knowledge Brain from data\raw\seed_articles.json..."
  $env:PYTHONPATH = "."
  python -m ingestion.seed_loader
}
Pop-Location

$p = Start-Process -FilePath "python" -ArgumentList "-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8000" -WorkingDirectory "$root\task1-knowledge-brain" -PassThru
try {
  $healthy = $false
  for ($i = 0; $i -lt 30; $i++) {
    try {
      $resp = Invoke-RestMethod -Uri "http://127.0.0.1:8000/health" -TimeoutSec 2
      $healthy = $true
      Write-Host "Task 1 is up: $($resp | ConvertTo-Json -Compress)"
      break
    } catch {
      Start-Sleep -Seconds 1
    }
  }
  if (-not $healthy) { throw "Task 1 failed to start on :8000" }

  Write-Host "`n=== Task 2: Inbox Agent ==="
  Push-Location "$root\task2-inbox-agent"
  npm run dev
  if ($LASTEXITCODE -ne 0) { throw "Task 2 failed" }
  Pop-Location

  Write-Host "`n=== Task 3: Meeting to Scope of Work ==="
  Push-Location "$root\task3-meeting-to-scope"
  $env:PYTHONPATH = "."
  Remove-Item -Recurse -Force -ErrorAction SilentlyContinue data\baselines, data\output
  New-Item -ItemType Directory -Force -Path data\baselines, data\output | Out-Null
  python orchestrator.py "Meridian Fitness Directory" meridian-01 transcripts/meridian-01-kickoff.txt
  python orchestrator.py "Meridian Fitness Directory" meridian-02 transcripts/meridian-02-followup.txt
  python orchestrator.py "Northpeak Legal Finders" northpeak-01 transcripts/northpeak-01-kickoff.txt
  Pop-Location
} finally {
  if ($p -and -not $p.HasExited) { Stop-Process -Id $p.Id -Force }
}
