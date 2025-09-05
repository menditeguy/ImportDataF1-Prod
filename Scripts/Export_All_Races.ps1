# === Paramètres ===
$prod   = "C:\Users\cydem\Documents\ImportDataF1\Prod"
$pub    = "C:\Users\cydem\Documents\ImportDataF1\Publication"
$repo   = "C:\Users\cydem\Documents\ImportDataF1\f1datadrive-data"
$secret = "C:\backups\mysql_secret_f1_user.txt"
$mysql  = "C:\Program Files\MariaDB 11.4\bin\mysql.exe"

function Get-DbSecret {
  param($path)
  $raw = Get-Content -Raw $path
  $kv  = @{}
  $raw -split ';' | ForEach-Object {
    if ($_ -match '=') { $p = $_.Split('='); $kv[$p[0].Trim()] = $p[1].Trim() }
  }
  return $kv
}

function Get-AllRaceIds {
  param($secretObj)
  $dbHost = $secretObj.host
  $dbName = $secretObj.db
  $dbUser = $secretObj.user
  $dbPass = $secretObj.pass

  $sql = @"
SELECT DISTINCT race_id FROM (
  SELECT race_id FROM el1
  UNION ALL SELECT race_id FROM el2
  UNION ALL SELECT race_id FROM el3
  UNION ALL SELECT race_id FROM el4
  UNION ALL SELECT race_id FROM wup
  UNION ALL SELECT race_id FROM q1
  UNION ALL SELECT race_id FROM q2
  UNION ALL SELECT race_id FROM q3
  UNION ALL SELECT race_id FROM q4
  UNION ALL SELECT race_id FROM grille
  UNION ALL SELECT race_id FROM mt
  UNION ALL SELECT race_id FROM results_race
) t
WHERE race_id IS NOT NULL
ORDER BY race_id;
"@

  $args = @("-h",$dbHost,"-u",$dbUser,"-p$dbPass","-N","-e",$sql,$dbName)
  & $mysql @args
}

# 1) Lire le secret + lister les race_id
$sec = Get-DbSecret -path $secret
$raceIds = Get-AllRaceIds -secretObj $sec | Where-Object { $_ -match '^\d+$' }

if (-not $raceIds -or $raceIds.Count -eq 0) {
  Write-Error "Aucun race_id détecté."
  exit 1
}

# 2) Export + copie
Set-Location $prod
$exported = @()

foreach($r in $raceIds){
  $out = Join-Path $pub ("races\{0}\sessions.json" -f $r)
  New-Item -ItemType Directory -Force -Path (Split-Path $out) | Out-Null
  Write-Host "[INFO] Export race $r ..."
  python .\Scripts\export_race_sessions.py --race $r --out $out --secret $secret

  $dst = Join-Path $repo ("races\{0}\sessions.json" -f $r)
  New-Item -ItemType Directory -Force -Path (Split-Path $dst) | Out-Null

  $needCopy = $true
  if (Test-Path $dst) {
    $h1 = (Get-FileHash $out -Algorithm SHA256).Hash
    $h2 = (Get-FileHash $dst -Algorithm SHA256).Hash
    if ($h1 -eq $h2) { $needCopy = $false }
  }
  if ($needCopy) {
    Copy-Item $out $dst -Force
    $exported += $dst
  }
}

# 3) Commit/Push (si changements)
if ($exported.Count -gt 0) {
  Set-Location $repo
  git add $exported
  git commit -m ("Export sessions.json batch auto ({0} fichiers modifiés)" -f $exported.Count)
  git pull --rebase origin main
  git push
} else {
  Write-Host "[INFO] Rien à publier : tout est déjà à jour."
}
