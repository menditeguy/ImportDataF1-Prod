# F1 DataDrive — Publication (README)

## 1. Contexte général

### Bases

* **Base source** : Ergast (1950–2024)
* **Base cible** : `formula1agodb` (structurée, enrichie, prête pour analyses)

### Objectifs

* Produire des exports JSON standardisés pour publication Web.
* Arborescence cible :

  * `Publication/manifest.json`
  * `Publication/seasons/<year>/season.json`
  * `Publication/races/<race_id>/sessions.json`
  * `Publication/drivers/<driver_id>.json`
* Garantir la cohérence via les vues SQL (`v_race_sessions`, `v_session_results`, etc.).

### Contraintes

* Respect des FKs (races, drivers, teams, circuits).
* Normalisation des mappings (teams, moteurs, pneus).
* Aucun mot de passe en clair dans les scripts.

---

## 2. Scripts principaux

### 2.1 `build_publication_tree.py`

**But** : Créer l’arborescence `Publication/` (saisons, courses, pilotes) depuis la DB.

**Commande type** :

```powershell
python build_publication_tree.py --root "C:\Users\cydem\Documents\ImportDataF1\Publication" \
  --host localhost --user f1_user --database formula1agodb
```

**Options** :

* `--manifest` : inclure des années manquantes via un manifest existant.
* `--dry-run` : test sans création réelle.

Sorties : dossiers `seasons/`, `races/`, `drivers/` + `_inventory.json`.

---

### 2.2 `build_manifest.py`

**But** : Générer `manifest.json` global (toutes saisons + courses).

**Commande type** :

```powershell
python build_manifest.py --out "C:\Users\cydem\Documents\ImportDataF1\Publication\manifest.json" \
  --secret "C:\backups\mysql_secret.txt"
```

**Sortie** : `manifest.json` au format :

```json
{
  "generated": "2025-09-03T14:55:00Z",
  "seasons": [
    {
      "year": 1991,
      "races": [
        {
          "round": 1,
          "race_id": 501,
          "name": "Phoenix",
          "country": "USA",
          "circuit": "Phoenix Street Circuit",
          "date": "1991-03-10",
          "sessions": ["EL1", "EL2", "Q1", "Q2", "WUP", "GRILLE", "COURSE"]
        }
      ]
    }
  ]
}
```

---

### 2.3 `build_sessions_from_folder.py`

**But** : Construire `sessions.json` pour un GP donné en agrégeant `meta.json` + fichiers de sessions.

**Commande type** :

```powershell
python build_sessions_from_folder.py --in "C:\Users\cydem\Documents\ImportDataF1\Exports_JSON\1991\R01" \
  --out "C:\Users\cydem\Documents\ImportDataF1\Publication\races\501\sessions.json"
```

**Sortie** : `sessions.json` avec structure :

```json
{
  "race_id": 501,
  "meta": {
    "year": 1991,
    "round": 1,
    "date": "1991-03-10",
    "circuit": "Phoenix Street Circuit",
    "country": "USA",
    "name": "Phoenix"
  },
  "sessions": [
    {"code": "EL1", "name": "Essais Libres 1", "nb_rows": 26, "best_pos": 1, "best_ms": 91234, "rows": [...]},
    {"code": "COURSE", ...}
  ]
}
```

---

### 2.4 `Build-PublicationTree.ps1`

**But** : Automatiser la création de l’arborescence (équivalent PowerShell).

**Commande type** :

```powershell
.\Build-PublicationTree.ps1 -Root "C:\Users\cydem\Documents\ImportDataF1\Publication"
```

---

## 3. Workflow publication standard

1. **Créer l’arborescence** :

```powershell
python build_publication_tree.py --root "...\\Publication" --user f1_user
```

2. **Générer le manifest** :

```powershell
python build_manifest.py --out "...\\Publication\\manifest.json" --secret "...\\mysql_secret.txt"
```

3. **Construire sessions.json pour chaque GP** :

```powershell
python build_sessions_from_folder.py --in "...\\Exports_JSON\\1991\\R01" --out "...\\Publication\\races\\501\\sessions.json"
```

4. **(À venir)** : `export_driver_profile.py`, `build_season_bundle.py`.

5. **Automatiser post-GP** : via script PowerShell `Publish-PostGP.ps1` (export ciblé, rebuild manifest, commit GitHub).

---

## 4. Sécurité & bonnes pratiques

* **Jamais de mot de passe en clair** : utiliser `mysql_secret.txt`.
* **Logs clairs** : tous les scripts doivent afficher `[INFO]`, `[ERREUR]`, `[OK]`.
* **Dry-run systématique** avant création massive.
* **Contrôles qualité** : vérifier `manifest.json` contient bien les GP et sessions attendus.

---

## 5. Prochaines étapes

* Étape 2 : `export_race_sessions.py` (sessions.json depuis DB).
* Étape 3 : `export_driver_profile.py` (fiche pilote).
* Étape 4 : `build_season_bundle.py` (season.json par année).
* Étape 5 : `Publish-PostGP.ps1` (automatisation).
