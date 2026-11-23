# Windows entry point for the project's isolated WSL host toolchain.
param([string]$ToolRoot = '/opt/can-scope')
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    $node = @(wsl --exec find $ToolRoot -maxdepth 1 -type d -name 'node-v*-linux-x64')
    if ($LASTEXITCODE -ne 0 -or $node.Count -ne 1) {
        throw "Expected one Node distribution under $ToolRoot in WSL."
    }
    wsl --exec env "PATH=$ToolRoot/host-env/bin:$($node[0])/bin:/usr/local/bin:/usr/bin:/bin" `
        "LD_LIBRARY_PATH=$ToolRoot/qt-runtime/usr/lib/x86_64-linux-gnu" `
        "CPATH=$ToolRoot/openssl/include" "LIBRARY_PATH=$ToolRoot/openssl/lib" `
        CAN_TEST_NO_KEY_FILES=1 bash scripts/test-host.sh
    $suiteExit = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $suiteExit
