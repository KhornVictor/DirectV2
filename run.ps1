param([string]$Name)

function direct {
    param([string]$name)

    $directRoot = if ($PSScriptRoot) {
        $PSScriptRoot
    } elseif ($MyInvocation.MyCommand.ScriptBlock.File) {
        Split-Path -Parent $MyInvocation.MyCommand.ScriptBlock.File
    } else {
        "C:\Users\Khorn Victor\Tool\Direct"
    }

    $exeCandidates = @(
        (Join-Path $directRoot "dist\direct.exe"),
        (Join-Path $directRoot "direct.exe")
    )
    $directExe = $exeCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1

    if ($directExe) {
        $runner = $directExe
        $runnerArgs = @()
    } else {
        $directScript = Join-Path $directRoot "main.py"
        if (-not (Test-Path -LiteralPath $directScript)) {
            Write-Host "❌ Executable or script not found in: $directRoot" -ForegroundColor Yellow
            return
        }

        $venvPython = Join-Path $directRoot ".venv\Scripts\python.exe"
        $runner = if (Test-Path -LiteralPath $venvPython) { $venvPython } else { "python" }
        $runnerArgs = @($directScript)
    }

    $jumpFile = Join-Path ([IO.Path]::GetTempPath()) ("direct_jump_" + [Guid]::NewGuid().ToString("N") + ".txt")
    $env:DIRECT_JUMP_FILE = $jumpFile
    $env:DIRECT_CALLER_DIR = (Get-Location).Path

    try {
        # If no argument: open interactive menu (List, Select, Add, Update, Remove)
        if ([string]::IsNullOrWhiteSpace($name)) {
            & $runner @runnerArgs
            if (Test-Path -LiteralPath $jumpFile) {
                $target = Get-Content -LiteralPath $jumpFile -Raw -ErrorAction SilentlyContinue
                if ($target) {
                    $target = $target.Trim()
                    if ($target -and (Test-Path -LiteralPath $target)) {
                        Set-Location -LiteralPath $target
                    } elseif ($target) {
                        Write-Host "❌ Directory not found: $target" -ForegroundColor Yellow
                    }
                }
            }
            return
        }

        # Shortcut jump: direct <name>
        $output = & $runner @runnerArgs $name
        $exitCode = $LASTEXITCODE
        $target = $null

        if (Test-Path -LiteralPath $jumpFile) {
            $target = Get-Content -LiteralPath $jumpFile -Raw -ErrorAction SilentlyContinue
        }
        if (-not $target -and $output) {
            $target = ($output | Select-Object -First 1)
        }
        if ($target) {
            $target = $target.Trim()
        }

        if ($exitCode -eq 0 -and $target) {
            if (Test-Path -LiteralPath $target) {
                Set-Location -LiteralPath $target
            } else {
                Write-Host "❌ Directory not found: $target" -ForegroundColor Yellow
            }
        } elseif ($output) {
            $output | ForEach-Object { Write-Host $_ }
        } else {
            Write-Host "❌ Invalid path name" -ForegroundColor Red
        }
    } finally {
        Remove-Item -LiteralPath $jumpFile -Force -ErrorAction SilentlyContinue
        Remove-Item Env:DIRECT_JUMP_FILE -ErrorAction SilentlyContinue
        Remove-Item Env:DIRECT_CALLER_DIR -ErrorAction SilentlyContinue
    }
}

# Run immediately when invoked directly (e.g. & '...\run.ps1'),
# while keeping dot-sourcing (. '...\run.ps1' in $PROFILE) side-effect-free.
if ($MyInvocation.InvocationName -ne '.') {
    direct $Name
}
