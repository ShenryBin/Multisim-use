# 32 位 PowerShell 常驻热态 Multisim 14 COM 守护进程 (TCP 127.0.0.1:18741, NDJSON)
# 关键顺序：先完成 MultisimApp.Connect()，就绪后再开启 TcpListener.Start()，杜绝半连接积压。
param(
    [int]$Port = 18741,
    [string]$StateFile = "C:\Multisim-use\windows\.com_daemon.json",
    [string]$ErrFile   = "C:\Multisim-use\windows\.com_daemon.err"
)

$ErrorActionPreference = 'Stop'
$utf8NoBom = [System.Text.UTF8Encoding]::new($false)

$before = @(Get-Process multisim -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
$app = $null
$listener = $null

try {
    if (Test-Path $ErrFile) { Remove-Item $ErrFile -Force -ErrorAction SilentlyContinue }
    $t0 = Get-Date
    $app = New-Object -ComObject MultisimInterface.MultisimApp
    $app.Connect()
    $connectS = [math]::Round(((Get-Date) - $t0).TotalSeconds, 3)

    # Multisim COM 完全就绪后再监听端口，客户端一旦连上即可毫秒级收发
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
    $listener.Start()

    $stateObj = @{ pid = $PID; port = $Port; connect_s = $connectS; started = (Get-Date -Format "o") }
    [System.IO.File]::WriteAllText($StateFile, ($stateObj | ConvertTo-Json -Compress), $utf8NoBom)

    $running = $true
    while ($running) {
        $client = $listener.AcceptTcpClient()
        try {
            $stream = $client.GetStream()
            $reader = [System.IO.StreamReader]::new($stream, $utf8NoBom)
            $writer = [System.IO.StreamWriter]::new($stream, $utf8NoBom)
            $writer.AutoFlush = $true

            while ($client.Connected) {
                $line = $reader.ReadLine()
                if ($null -eq $line) { break }
                $line = $line.Trim()
                if (-not $line) { continue }

                $req = $line | ConvertFrom-Json
                $cmd = $req.cmd
                $ts = Get-Date

                if ($cmd -eq 'ping') {
                    $resp = @{ ok = $true; cmd = 'ping'; pid = $PID; connect_s = $connectS; is_connected = [bool]$app.IsConnected }
                    $writer.WriteLine(($resp | ConvertTo-Json -Depth 6 -Compress))
                    continue
                }
                if ($cmd -eq 'quit') {
                    $resp = @{ ok = $true; cmd = 'quit' }
                    $writer.WriteLine(($resp | ConvertTo-Json -Depth 6 -Compress))
                    $running = $false
                    break
                }

                $c = $null
                try {
                    if (-not $app.IsConnected) {
                        $app.Connect()
                    }
                    if ($cmd -eq 'replace') {
                        $c = $app.OpenFile($req.input)
                        $mapping = @{}
                        foreach ($row in $req.table) {
                            $r = $c.ReplaceComponent($row.placeholder, "", 0, $row.group, $row.family, $row.part, "")
                            $mapping[$row.placeholder] = [string]$r
                        }
                        [void]$c.SaveAs($req.output)
                        $names = @($c.EnumComponents(0))
                        $resp = @{ ok = $true; cmd = 'replace'; mapping = $mapping; components = $names; elapsed_s = [math]::Round(((Get-Date) - $ts).TotalSeconds, 3) }
                    }
                    elseif ($cmd -eq 'inspect') {
                        $c = $app.OpenFile($req.ms14)
                        $n = ""
                        if ($req.want_netlist) {
                            $n = [string]$c.ReportNetlist($false, 0, $null)
                        }
                        $imgRes = ""
                        if ($req.output_base) {
                            $imgRes = [string]$c.GetCircuitImage(0, $req.output_base)
                        }
                        $resp = @{ ok = $true; cmd = 'inspect'; netlist = $n; image_result = $imgRes; elapsed_s = [math]::Round(((Get-Date) - $ts).TotalSeconds, 3) }
                    }
                    elseif ($cmd -eq 'netlist') {
                        $c = $app.OpenFile($req.ms14)
                        $n = [string]$c.ReportNetlist($false, 0, $null)
                        $resp = @{ ok = $true; cmd = 'netlist'; netlist = $n; elapsed_s = [math]::Round(((Get-Date) - $ts).TotalSeconds, 3) }
                    }
                    elseif ($cmd -eq 'image') {
                        $c = $app.OpenFile($req.ms14)
                        $r = [string]$c.GetCircuitImage(0, $req.output_base)
                        $resp = @{ ok = $true; cmd = 'image'; result = $r; elapsed_s = [math]::Round(((Get-Date) - $ts).TotalSeconds, 3) }
                    }
                    elseif ($cmd -eq 'simulate') {
                        $c = $app.OpenFile($req.ms14)
                        $dur = [double]$req.duration
                        $samples = if ($req.samples) { [int]$req.samples } else { 100 }
                        $raw = $c.EnumOutputs(1)
                        $outputs = @($raw | Where-Object { $_ })
                        foreach ($o in $outputs) {
                            [void]$c.SetOutputRequest($o, 1, $samples / $dur, $samples, $false)
                        }
                        [void]$c.RunSimulation(2 * $dur, $true)
                        $results = @{}
                        foreach ($o in $outputs) {
                            $data = $null
                            $method = 0
                            for ($attempt = 0; $attempt -lt 50; $attempt++) {
                                try { $c.GetOutputData($o, [ref]$data, [ref]$method); break }
                                catch { if ($attempt -eq 49) { throw }; Start-Sleep -Milliseconds 80 }
                            }
                            if ($null -eq $data -or $data.Rank -ne 2 -or $data.GetLength(0) -ne 2) {
                                throw "Invalid output array for $o"
                            }
                            if ($data.GetLength(1) -lt $samples) {
                                throw "Incomplete output for $o"
                            }
                            $cnt = [Math]::Min($samples, $data.GetLength(1))
                            $times = [object[]]::new($cnt)
                            $values = [object[]]::new($cnt)
                            for ($i = 0; $i -lt $cnt; $i++) {
                                $times[$i] = $data.GetValue(0, $i)
                                $values[$i] = $data.GetValue(1, $i)
                            }
                            $results[$o] = @{ times = $times; values = $values }
                        }
                        try { [void]$c.StopSimulation() } catch {}
                        $resp = @{ ok = $true; cmd = 'simulate'; results = $results; elapsed_s = [math]::Round(((Get-Date) - $ts).TotalSeconds, 3) }
                    }
                    else {
                        $resp = @{ ok = $false; cmd = $cmd; error = "Unknown cmd: $cmd" }
                    }
                } catch {
                    $resp = @{ ok = $false; cmd = $cmd; error = $_.Exception.Message; elapsed_s = [math]::Round(((Get-Date) - $ts).TotalSeconds, 3) }
                } finally {
                    if ($null -ne $c) {
                        try { [void]$c.Close() } catch {}
                        try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($c) } catch {}
                    }
                }
                $writer.WriteLine(($resp | ConvertTo-Json -Depth 6 -Compress))
            }
        } finally {
            try { $client.Close() } catch {}
        }
    }
} catch {
    [System.IO.File]::WriteAllText($ErrFile, ($_ | Out-String), $utf8NoBom)
} finally {
    if ($listener) { try { $listener.Stop() } catch {} }
    if (Test-Path $StateFile) { Remove-Item $StateFile -Force -ErrorAction SilentlyContinue }
    if ($app) { try { $app.Disconnect() } catch {} }
}
