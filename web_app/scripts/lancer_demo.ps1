# Lance l'application web sur la base de DÉMONSTRATION (données fictives), sans toucher à db.sqlite3.
# Deux modes : base SEPAREE (defaut, dossier demo/ voisin de web_app/) ou -BaseUtilisateur (db.sqlite3 et media/ habituels : seuls les objets
# marques DEMO sont crees ou, avec -Reinitialiser, supprimes ; le reste de la base n'est jamais touche).
# Usage (PowerShell) : cd web_app ; .\scripts\lancer_demo.ps1            -> démarre le serveur sur le port 8000
#                      .\scripts\lancer_demo.ps1 -Reinitialiser         -> efface et recharge les données fictives (nouveaux mots de passe affichés)
param([switch]$Reinitialiser, [switch]$BaseUtilisateur, [int]$Port = 8000)
$racine = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
if (-not $BaseUtilisateur) {
    $demo = Join-Path (Split-Path -Parent $racine) 'demo'
    New-Item -ItemType Directory -Force $demo | Out-Null
    $env:DATABASE_URL = "sqlite:///" + ($demo -replace '\','/') + "/demo.sqlite3"
    $env:MEDIA_ROOT = ($demo -replace '\','/') + "/media"
    $env:PRIVATE_MEDIA_ROOT = ($demo -replace '\','/') + "/media_prive"
} else {
    Remove-Item Env:DATABASE_URL, Env:MEDIA_ROOT, Env:PRIVATE_MEDIA_ROOT -ErrorAction SilentlyContinue
}
Set-Location $racine
python manage.py migrate
if ($Reinitialiser) {
    python manage.py charger_donnees_demo --reinitialiser
} else {
    python manage.py charger_donnees_demo --graine 2026 --associations 12 --membres 60 --engins 40
}
Write-Host "Base utilisée : $(if ($env:DATABASE_URL) { $env:DATABASE_URL } else { "db.sqlite3 (base habituelle)" })" -ForegroundColor Yellow
python manage.py runserver $Port
