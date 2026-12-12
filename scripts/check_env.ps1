# CODEPILOT Environment & Toolchain Readiness Checker
Write-Host "=== CODEPILOT Environment Readiness Check ===" -ForegroundColor Green

$checks = @(
    @{ Name = "Python 3"; Cmd = "python"; Fix = "https://python.org" },
    @{ Name = "Node.js"; Cmd = "node"; Fix = "https://nodejs.org" },
    @{ Name = "GCC (C)"; Cmd = "gcc"; Fix = "Install MinGW-w64 or use Docker sandbox" },
    @{ Name = "G++ (C++)"; Cmd = "g++"; Fix = "Install MinGW-w64 or use Docker sandbox" },
    @{ Name = "Java JDK"; Cmd = "javac"; Fix = "winget install EclipseAdoptium.Temurin.21.JDK" },
    @{ Name = "Go"; Cmd = "go"; Fix = "winget install GoLang.Go" },
    @{ Name = "Rust"; Cmd = "rustc"; Fix = "rustup toolchain install stable" },
    @{ Name = "PHP"; Cmd = "php"; Fix = "winget install PHP.PHP" },
    @{ Name = "Ruby"; Cmd = "ruby"; Fix = "winget install RubyInstallerTeam.Ruby" },
    @{ Name = "Docker"; Cmd = "docker"; Fix = "Start Docker Desktop & run: docker build -f sandbox/Dockerfile.sandbox -t codepilot-sandbox:latest ." }
)

foreach ($c in $checks) {
    $found = Get-Command $c.Cmd -ErrorAction SilentlyContinue
    if ($found) {
        Write-Host ("[OK]      {0,-12} -> {1}" -f $c.Name, $found.Source) -ForegroundColor Green
    } else {
        Write-Host ("[MISSING] {0,-12} -> Fix: {1}" -f $c.Name, $c.Fix) -ForegroundColor Yellow
    }
}

Write-Host "`n=== AI Keys ===" -ForegroundColor Cyan
foreach ($k in @("GEMINI_API_KEY", "OPENAI_API_KEY")) {
    if ([Environment]::GetEnvironmentVariable($k)) {
        Write-Host "[SET]     $k" -ForegroundColor Green
    } else {
        Write-Host "[NOT SET] $k (Optional — set in backend/.env for LLM-powered debugging)" -ForegroundColor Yellow
    }
}
