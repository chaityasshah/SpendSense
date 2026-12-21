$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$previousMode = $env:SPENDSENSE_LOCAL
try {
    $env:SPENDSENSE_LOCAL = "1"
    & .\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
} finally {
    $env:SPENDSENSE_LOCAL = $previousMode
}
