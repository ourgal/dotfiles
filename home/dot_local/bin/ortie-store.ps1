param(
  [Parameter(Mandatory = $true)][ValidateSet('read', 'write')]$Mode,
  [Parameter(Mandatory = $true)][string]$Name
)

$dir = Join-Path $env:APPDATA 'ortie'
$path = Join-Path $dir "$Name.json"

if ($Mode -eq 'read') {
  if (-not (Test-Path $path)) { exit 0 }
  $secure = (Get-Content $path -Raw) | ConvertTo-SecureString
  $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
  try { [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
  finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
} else {
  $plain = [Console]::In.ReadToEnd()
  if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
  $secure = ConvertTo-SecureString -String $plain -AsPlainText -Force
  $secure | ConvertFrom-SecureString | Set-Content -Path $path -NoNewline
}
