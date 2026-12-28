param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$DirectArgs
)

$script:DirectRoot = if ($PSScriptRoot) {
    $PSScriptRoot
} elseif ($MyInvocation.MyCommand.ScriptBlock.File) {
    Split-Path -Parent $MyInvocation.MyCommand.ScriptBlock.File
} else {
    "C:\Users\Khorn Victor\Tool\Direct"
}

function direct {
    param(
        [Parameter(ValueFromRemainingArguments = $true)]
        [string[]]$DirectArgs
    )

    $directRoot = $script:DirectRoot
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
            Write-Host "ERROR: Executable or script not found in: $directRoot" -ForegroundColor Yellow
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
        # No arguments: open interactive TUI menu
        if (-not $DirectArgs -or $DirectArgs.Count -eq 0) {
            & $runner @runnerArgs
            if (Test-Path -LiteralPath $jumpFile) {
                $target = Get-Content -LiteralPath $jumpFile -Raw -ErrorAction SilentlyContinue
                if ($target) {
                    $target = $target.Trim()
                    if ($target -and (Test-Path -LiteralPath $target)) {
                        Set-Location -LiteralPath $target
                    } elseif ($target) {
                        Write-Host "ERROR: Directory not found: $target" -ForegroundColor Yellow
                    }
                }
            }
            return
        }

        # CLI flags / sub-actions (e.g. --list, --add, --help, --json, --config):
        # stream directly to the terminal so ANSI colors and formatting stay intact.
        if ($DirectArgs[0].StartsWith("-")) {
            & $runner @runnerArgs @DirectArgs
            return
        }

        # Shortcut jump: direct <name>
        $output = & $runner @runnerArgs @DirectArgs
        $exitCode = $LASTEXITCODE
        $target = $null

        if (Test-Path -LiteralPath $jumpFile) {
            $target = Get-Content -LiteralPath $jumpFile -Raw -ErrorAction SilentlyContinue
        }
        if (-not $target -and $exitCode -eq 0 -and $DirectArgs.Count -eq 1 -and $output) {
            $target = ($output | Select-Object -First 1)
        }
        if ($target) {
            $target = $target.Trim()
        }

        if ($exitCode -eq 0 -and $target) {
            if (Test-Path -LiteralPath $target) {
                Set-Location -LiteralPath $target
            } else {
                Write-Host "ERROR: Directory not found: $target" -ForegroundColor Yellow
            }
        } elseif ($output) {
            $output | ForEach-Object { Write-Host $_ }
        } else {
            Write-Host "ERROR: Invalid path name" -ForegroundColor Red
        }
    } finally {
        Remove-Item -LiteralPath $jumpFile -Force -ErrorAction SilentlyContinue
        Remove-Item Env:DIRECT_JUMP_FILE -ErrorAction SilentlyContinue
        Remove-Item Env:DIRECT_CALLER_DIR -ErrorAction SilentlyContinue
    }
}

# Register PowerShell Tab completion when dot-sourced in $PROFILE
if ($MyInvocation.InvocationName -eq '.' -and (Get-Command Register-ArgumentCompleter -ErrorAction SilentlyContinue)) {
    $completerRoot = $script:DirectRoot
    Register-ArgumentCompleter -CommandName direct -ParameterName DirectArgs -ScriptBlock {
        param($commandName, $parameterName, $wordToComplete, $commandAst, $fakeBoundParameters)

        if ($wordToComplete -like "-*") {
            $flags = @(
                "--list", "--json", "--add", "--update", "--remove",
                "--open", "--config", "--config-path", "--force",
                "--no-color", "--help", "--version", "-l", "-a", "-u", "-r", "-o", "-h", "-v"
            )
            $flags | Where-Object { $_ -like "$wordToComplete*" } | ForEach-Object {
                [System.Management.Automation.CompletionResult]::new($_, $_, 'ParameterName', $_)
            }
            return
        }

        # Resolve active config file matching Direct's priority
        $configPath = $null
        if ($env:DIRECT_CONFIG) {
            $configPath = $env:DIRECT_CONFIG
        } else {
            $settingsPath = Join-Path $env:USERPROFILE ".config\direct\config.toml"
            if (Test-Path -LiteralPath $settingsPath) {
                $line = Get-Content -LiteralPath $settingsPath -ErrorAction SilentlyContinue |
                    Where-Object { $_ -match '^\s*config_path\s*=' } |
                    Select-Object -First 1
                if ($line) {
                    $raw = ($line -split '=', 2)[1].Trim()
                    $isDouble = ($raw.StartsWith('"') -and $raw.EndsWith('"'))
                    if (($raw.StartsWith("'") -and $raw.EndsWith("'")) -or $isDouble) {
                        $raw = $raw.Substring(1, $raw.Length - 2)
                        if ($isDouble) {
                            $raw = $raw.Replace('\\', '\').Replace('\"', '"')
                        }
                    }
                    if ($raw) { $configPath = $raw }
                }
            }
            if (-not $configPath) {
                $candidates = @(
                    (Join-Path $completerRoot "path.toml"),
                    (Join-Path (Get-Location).Path "path.toml"),
                    (Join-Path $env:USERPROFILE ".config\direct\path.toml")
                )
                $configPath = $candidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
            }
        }

        if (-not $configPath -or -not (Test-Path -LiteralPath $configPath)) {
            return
        }

        $inPaths = $false
        $keys = New-Object System.Collections.Generic.List[string]
        foreach ($line in (Get-Content -LiteralPath $configPath -ErrorAction SilentlyContinue)) {
            $trimmed = $line.Trim()
            if (-not $trimmed -or $trimmed.StartsWith("#")) { continue }
            if ($trimmed -match '^\[(.+)\]$') {
                $inPaths = ($matches[1].Trim() -eq 'paths')
                continue
            }
            if ($inPaths -and $trimmed -match '^(?:"([^"]+)"|''([^'']+)''|([A-Za-z0-9_-]+))\s*=') {
                $k = if ($matches[1]) { $matches[1] } elseif ($matches[2]) { $matches[2] } else { $matches[3] }
                if ($k -like "$wordToComplete*") {
                    $keys.Add($k)
                }
            }
        }

        $keys | Sort-Object | ForEach-Object {
            [System.Management.Automation.CompletionResult]::new($_, $_, 'ParameterValue', $_)
        }
    }.GetNewClosure()
}

# Run immediately when invoked directly (e.g. & '...\run.ps1'),
# while keeping dot-sourcing (. '...\run.ps1' in $PROFILE) side-effect-free.
if ($MyInvocation.InvocationName -ne '.') {
    direct @DirectArgs
}
