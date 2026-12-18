<#
.SYNOPSIS
  Packages each backend Lambda function (plus shared/ and Linux x86_64 dependencies)
  into a Console-ready .zip file under dist/lambdas/.
#>

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$DistDir = Join-Path $Root "dist\lambdas"
New-Item -ItemType Directory -Force -Path $DistDir | Out-Null

$Functions = @(
    "api_recipes",
    "api_upload_url",
    "api_status",
    "api_override",
    "api_check_pan",
    "ingest_worker"
)

foreach ($fn in $Functions) {
    $Stage = Join-Path $DistDir "_stage_$fn"
    if (Test-Path $Stage) { Remove-Item -Recurse -Force $Stage }
    New-Item -ItemType Directory -Force -Path $Stage | Out-Null

    # Copy shared/ and handler code
    Copy-Item -Recurse -Force (Join-Path $Root "backend\shared") (Join-Path $Stage "shared")
    if ($fn -eq "ingest_worker") {
        Copy-Item -Recurse -Force (Join-Path $Root "backend\functions") (Join-Path $Stage "functions")
    } else {
        Copy-Item -Force (Join-Path $Root "backend\functions\$fn\app.py") (Join-Path $Stage "app.py")
    }

    # Install Linux x86_64 Python 3.12 wheels for AWS Lambda
    pip install `
        --platform manylinux2014_x86_64 `
        --target $Stage `
        --implementation cp `
        --python-version 3.12 `
        --only-binary=:all: `
        --upgrade `
        httpx pydantic PyJWT Pillow | Out-Null

    $ZipPath = Join-Path $DistDir "$fn.zip"
    if (Test-Path $ZipPath) { Remove-Item -Force $ZipPath }
    Compress-Archive -Path "$Stage\*" -DestinationPath $ZipPath
    Remove-Item -Recurse -Force $Stage
    Write-Host "Packaged $ZipPath"
}
