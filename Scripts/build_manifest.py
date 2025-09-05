#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_manifest.py — F1 DataDrive (Étape 1 — manifest global)

But
----
Générer un fichier manifest.json (Publication/manifest.json) listant, par saison,
les courses (round, race_id, meta) et les sessions disponibles pour chaque GP.

Sources
-------
1) **DB MariaDB** (prioritaire) :
   - Tables : `seances` (year, round, race_id, date, circuitid, ...), `circuits` (name, location, country)
   - Vue    : `v_race_sessions` (race_id, session_type[, nb_rows])
2) **Fallback FS** (si DB indisponible) :
   - Publication/races/<race_id>/sessions.json (meta + sessions)
   - Publication/seasons/<year>/season.json     (drivers/constructors/races)

Schéma JSON minimal (sortie)
----------------------------
{
  "generated": "YYYY-MM-DDThh:mm:ssZ",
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
          "sessions": ["EL1","EL2","Q1","Q2","WUP","GRILLE","COURSE"]
        }
      ]
    }
  ]
}

Usage
-----
# Avec fichier secret (recommandé)
python build_manifest.py --out "C:\\Users\\cydem\\Documents\\ImportDataF1\\Publication\\manifest.json" \
  --secret "C:\\backups\\mysql_secret.txt"

# Paramètres explicites
python build_manifest.py --db formula1agodb --host localhost --user f1_user \
  --out "C:\\Users\\cydem\\Documents\\ImportDataF1\\Publication\\manifest.json"

Options
-------
--out <path>             Chemin de sortie du manifest.json (obligatoire)
--secret <file>          Fichier secret (host=..., user=..., password=..., database=..., port=...)
--host, --user, --password, --db, --port   Paramètres DB explicites (si pas de --secret)
--pubroot <dir>          Racine Publication pour fallback FS (défaut : ...\\Publication)
--dry-run                Affiche le JSON sans écrire sur disque

Dépendances
-----------
- Python 3.9+
- mysql-connector-python  (pip install mysql-connector-python)

Notes
-----
- Le script tente d'abord la DB, puis bascule automatiquement sur le fallback FS en cas d'échec.
- Les sessions sont triées selon un ordre métier (EL*, PREQUAL*, Q*, SS*, SPRINT, WUP, GRILLE, COURSE, MT).
- Les champs `name`, `country`, `circuit` proviennent de `circuits`; `date` est la MIN(date) de `seances` pour le GP.
"""

from __future__ import annotations
import argparse
import json
import os
import sys
import glob
from datetime import datetime, timezone, date
from collections import defaultdict

try:
    import mysql.connector  # type: ignore
except Exception as e:  # pragma: no cover
    mysql = None  # noqa: F401

# -------------------------------
# Utils
# -------------------------------

SESSION_ORDER = [
    "EL1", "EL2", "EL3", "EL4",
    "PREQUAL1", "PREQUAL2",
    "Q1", "Q2", "Q3", "Q4",
    "SS1", "SS2", "SS3",
    "SPRINT",
    "WUP",
    "GRILLE",
    "COURSE",
    "MT",
]

SESSION_ORDER_INDEX = {code: i for i, code in enumerate(SESSION_ORDER)}


def log(msg: str, level: str = "INFO") -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{level}] {ts} - {msg}")


def ensure_parent_dir(path: str) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.exists(parent):
        os.makedirs(parent, exist_ok=True)


def iso_utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_secret_file(path: str) -> dict:
    cfg: dict[str, str] = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip()
    return cfg


# -------------------------------
# DB path
# -------------------------------

class DBClient:
    def __init__(self, host: str, user: str, password: str, database: str, port: int | None = None):
        self.host = host
        self.user = user
        self.password = password
        self.database = database
        self.port = port or 3306
        self._conn = None

    def connect(self):
        if mysql is None:
            raise RuntimeError("mysql-connector-python n'est pas installé")
        self._conn = mysql.connector.connect(
            host=self.host,
            user=self.user,
            password=self.password,
            database=self.database,
            port=self.port,
            autocommit=False,
        )
        return self

    def close(self):
        try:
            if self._conn is not None:
                self._conn.close()
        except Exception:
            pass

    # --- Queries ---
    def fetch_races(self) -> list[dict]:
        """Retourne une liste de courses agrégées par (year, round, race_id)."""
        sql = (
            """
            SELECT
              s.year AS year,
              s.round AS round,
              s.race_id AS race_id,
              DATE(MIN(s.date)) AS race_date,
              c.name AS circuit_name,
              c.location AS city,
              c.country AS country
            FROM seances s
            LEFT JOIN circuits c ON c.circuit_id = s.circuitid
            GROUP BY s.year, s.round, s.race_id, circuit_name, city, country
            ORDER BY s.year, s.round
            """
        )
        cur = self._conn.cursor(dictionary=True)
        cur.execute(sql)
        rows = cur.fetchall()
        cur.close()
        return rows

    from collections import defaultdict

    def fetch_sessions_by_race(self) -> dict[int, set[str]]:
        """Retourne { race_id: {session_type, ...} } via v_race_sessions_full si dispo, sinon v_race_sessions."""
        view_candidates = ("v_race_sessions_full", "v_race_sessions")
        out: dict[int, set[str]] = defaultdict(set)
        cur = self._conn.cursor()
        for view in view_candidates:
            try:
                cur.execute(
                    f"SELECT race_id, session_type FROM {view} "
                    "WHERE session_type IS NOT NULL GROUP BY race_id, session_type"
                )
                rows = cur.fetchall()
                if rows:
                    for race_id, session_type in rows:
                        if session_type:
                            out[int(race_id)].add(str(session_type).upper())
                    cur.close()
                    return out
            except Exception as e:
                print(f"[WARN] Vue {view} indisponible ({e}) — on tente la suivante...")
                cur = self._conn.cursor()
        cur.close()
        return out


# -------------------------------
# Build manifest from DB
# -------------------------------

def normalize_date(d: object) -> str | None:
    if d is None:
        return None
    if isinstance(d, date):
        return d.strftime("%Y-%m-%d")
    s = str(d)
    return s[:10] if len(s) >= 10 else s


def sort_sessions(codes: set[str]) -> list[str]:
    # garder uniquement des codes propres, uppercased
    clean = {c.strip().upper() for c in codes if c and isinstance(c, str)}
    return sorted(
        clean,
        key=lambda x: SESSION_ORDER_INDEX.get(x, 999),
    )


def build_manifest_from_db(db: DBClient) -> dict:
    races = db.fetch_races()
    sess_map = db.fetch_sessions_by_race()

    seasons: dict[int, list[dict]] = defaultdict(list)

    for r in races:
        year = int(r.get("year"))
        round_ = int(r.get("round"))
        race_id = int(r.get("race_id"))
        date_str = normalize_date(r.get("race_date"))
        circuit_name = (r.get("circuit_name") or "").strip()
        city = (r.get("city") or "").strip()
        country = (r.get("country") or "").strip()

        # name: on privilégie la ville si disponible, sinon le nom du circuit
        name = city or circuit_name or f"Race {race_id}"

        sessions = sort_sessions(sess_map.get(race_id, set()))

        seasons[year].append({
            "round": round_,
            "race_id": race_id,
            "name": name,
            "country": country or None,
            "circuit": circuit_name or None,
            "date": date_str,
            "sessions": sessions,
        })

    # tri des courses par round
    for y in seasons:
        seasons[y].sort(key=lambda x: x["round"]) 

    manifest = {
        "generated": iso_utc_now(),
        "seasons": [
            {"year": int(y), "races": seasons[y]} for y in sorted(seasons.keys())
        ],
    }
    return manifest


# -------------------------------
# Fallback FS
# -------------------------------

def load_json(path: str) -> dict | None:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def build_manifest_from_fs(pubroot: str) -> dict:
    seasons: dict[int, dict] = defaultdict(lambda: {"year": None, "races": []})

    # 1) Utiliser en priorité races/*/sessions.json (meta + sessions)
    races_glob = os.path.join(pubroot, "races", "*", "sessions.json")
    for path in glob.glob(races_glob):
        obj = load_json(path)
        if not obj:
            continue
        meta = obj.get("meta", {})
        race_id = obj.get("race_id")
        year = int(meta.get("year")) if meta.get("year") is not None else None
        round_ = int(meta.get("round")) if meta.get("round") is not None else None
        circuit = meta.get("circuit")
        country = meta.get("country")
        date_str = meta.get("date")
        # On tente un nom court à partir du circuit
        name = (meta.get("name") or meta.get("city") or circuit or f"Race {race_id}")

        # sessions
        sess_codes = []
        for s in obj.get("sessions", []):
            code = str(s.get("code", "")).upper()
            if code:
                sess_codes.append(code)
        sessions = sort_sessions(set(sess_codes))

        if year is None or round_ is None or race_id is None:
            continue

        if seasons[year]["year"] is None:
            seasons[year]["year"] = year

        seasons[year]["races"].append({
            "round": round_,
            "race_id": int(race_id),
            "name": name,
            "country": country,
            "circuit": circuit,
            "date": date_str,
            "sessions": sessions,
        })

    # 2) Compléter via seasons/<year>/season.json si besoin
    seasons_glob = os.path.join(pubroot, "seasons", "*", "season.json")
    for path in glob.glob(seasons_glob):
        obj = load_json(path)
        if not obj:
            continue
        year = int(obj.get("year")) if obj.get("year") is not None else None
        if year is None:
            continue
        if seasons[year]["year"] is None:
            seasons[year]["year"] = year
        known_ids = {r["race_id"] for r in seasons[year]["races"]}
        for r in obj.get("races", []):
            rid = int(r.get("race_id")) if r.get("race_id") is not None else None
            if rid is None or rid in known_ids:
                continue
            seasons[year]["races"].append({
                "round": int(r.get("round")) if r.get("round") is not None else None,
                "race_id": rid,
                "name": r.get("name") or r.get("circuit") or f"Race {rid}",
                "country": r.get("country"),
                "circuit": r.get("circuit"),
                "date": r.get("date"),
                "sessions": [],
            })

    # tri par round
    for y in list(seasons.keys()):
        seasons[y]["races"].sort(key=lambda x: (x["round"] is None, x["round"]))

    manifest = {
        "generated": iso_utc_now(),
        "seasons": [seasons[y] for y in sorted(seasons.keys()) if seasons[y]["year"] is not None],
    }
    return manifest


# -------------------------------
# Main
# -------------------------------

def main():
    parser = argparse.ArgumentParser(description="Build global manifest.json from DB (fallback FS)")
    parser.add_argument("--out", required=True, help="Chemin de sortie du manifest.json")
    parser.add_argument("--secret", help="Fichier secret DB (host=, user=, password=, database=, port=)")
    parser.add_argument("--host", help="DB host")
    parser.add_argument("--user", help="DB user")
    parser.add_argument("--password", help="DB password")
    parser.add_argument("--db", help="DB name")
    parser.add_argument("--port", type=int, default=3306, help="DB port (def 3306)")
    parser.add_argument("--pubroot", default=os.path.join(os.path.expanduser("~"),
                                                          "Documents", "ImportDataF1", "Publication"),
                        help="Racine Publication pour fallback FS")
    parser.add_argument("--dry-run", action="store_true", help="N'écrit pas le fichier, affiche le JSON")

    args = parser.parse_args()

    # 1) Tenter DB
    manifest = None
    db_client = None
    try:
        if args.secret:
            cfg = parse_secret_file(args.secret)
            host = cfg.get("host") or args.host or "localhost"
            user = cfg.get("user") or args.user
            password = cfg.get("password") or args.password
            database = cfg.get("database") or args.db
            port = int(cfg.get("port")) if cfg.get("port") else args.port
        else:
            host = args.host or "localhost"
            user = args.user
            password = args.password
            database = args.db
            port = args.port

        if user and database:
            log(f"Connexion DB {user}@{host}:{port}/{database} ...")
            db_client = DBClient(host, user, password or "", database, port).connect()
            manifest = build_manifest_from_db(db_client)
            # Sanity: au moins 1 saison ?
            if not manifest.get("seasons"):
                log("DB OK mais aucun contenu récupéré — bascule fallback FS", level="WARN")
                manifest = None
        else:
            log("Paramètres DB incomplets — bascule fallback FS", level="WARN")
    except Exception as e:
        log(f"Échec DB: {e} — bascule fallback FS", level="WARN")
    finally:
        if db_client:
            db_client.close()

    # 2) Fallback FS si besoin
    if manifest is None:
        log(f"Fallback FS sur {args.pubroot}")
        manifest = build_manifest_from_fs(args.pubroot)

    # 3) Sortie
    if args.dry_run:
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return

    ensure_parent_dir(args.out)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    log(f"Manifest écrit: {args.out}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("Interrompu par l'utilisateur", level="WARN")
        sys.exit(130)
