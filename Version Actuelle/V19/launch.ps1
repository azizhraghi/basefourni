$log = "$env:TEMP\streamlit_evoriel.log"
$err = "$env:TEMP\streamlit_evoriel_err.log"
Remove-Item $log, $err -Force -ErrorAction SilentlyContinue

Write-Host "  [INFO] Demarrage du serveur..."
$p = Start-Process -NoNewWindow -RedirectStandardOutput $log -RedirectStandardError $err -FilePath "python" -ArgumentList "-m streamlit run app_V19.py --server.headless true --server.port 8501" -PassThru
Write-Host "  [INFO] PID: $($p.Id)"

Write-Host "  [INFO] Attente du demarrage..."
$wait = 0
while ($wait -lt 30) {
    Start-Sleep -Seconds 2
    try {
        $r = Invoke-WebRequest -Uri 'http://localhost:8501' -UseBasicParsing -TimeoutSec 2
        if ($r.StatusCode -eq 200) {
            Write-Host "  [OK] Application lancee !"
            Write-Host ""
            Write-Host "  Ouvrez http://localhost:8501 dans votre navigateur."
            Start-Process 'http://localhost:8501'
            exit 0
        }
    } catch {}
    $wait++
}

Write-Host "  [AVERTISSEMENT] Delai depasse (60s). Verifiez le log : $log"
if (Test-Path $log) {
    Get-Content $log -Tail 10 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "    | $_" }
}
