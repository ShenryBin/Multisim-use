# Modified 2026-12-14 for Multisim use. See README.md for upstream.
param([string]$InputFile, [string]$OutputJson, [double]$Duration)
$ErrorActionPreference = 'Stop'
$before = @(Get-Process multisim -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
$app = $null
try {
    $app = New-Object -ComObject MultisimInterface.MultisimApp
    $app.Connect()
    $c = $app.OpenFile($InputFile)
    $raw = $c.EnumOutputs(1)
    $outputs = @($raw)
    $outputs = @($outputs | Where-Object { $_ })
    foreach ($o in $outputs) { $c.SetOutputRequest($o, 1, 100 / $Duration, 100, $false) }
    $c.RunSimulation(2 * $Duration, $true)
    $results = @{}
    foreach ($o in $outputs) {
        $data = $null
        $method = 0
        for ($attempt = 0; $attempt -lt 50; $attempt++) {
            try { $c.GetOutputData($o, [ref]$data, [ref]$method); break }
            catch { if ($attempt -eq 49) { throw }; Start-Sleep -Milliseconds 100 }
        }
        if ($null -eq $data -or $data.Rank -ne 2 -or $data.GetLength(0) -ne 2) {
            throw "Invalid output array for $o"
        }
        # Multisim may append an undefined sentinel sample; consume only the requested count.
        if ($data.GetLength(1) -lt 100) { throw "Incomplete output for $o" }
        $values = @()
        $times = @()
        for ($i = 0; $i -lt [Math]::Min(100, $data.GetLength(1)); $i++) {
            $times += $data.GetValue(0, $i)
            $values += $data.GetValue(1, $i)
        }
        $results[$o] = @{times=$times; values=$values}
    }
    $c.StopSimulation()
    $results | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 -LiteralPath $OutputJson
} finally {
    if ($app) { $app.Disconnect() }
    foreach ($i in 1..3) {
        Get-Process multisim -ErrorAction SilentlyContinue | Where-Object { $before -notcontains $_.Id } | Stop-Process -Force
        Start-Sleep 2
    }
}
