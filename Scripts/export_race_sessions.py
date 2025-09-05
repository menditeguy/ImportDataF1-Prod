#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
export_race_sessions.py — Phase publication / Étape 2
But
----
Produire Publication\\races\\<race_id>\\sessions.json **depuis la DB**.
Fallback optionnel: reconstitution depuis Exports_JSON si la DB est indisponible.

Entrées
-------
- DB: lit v_race_sessions_full (prioritaire) ou v_race_sessions pour la liste des sessions,
      puis v_session_results pour les lignes d'une session.
- Fallback: lit meta.json + fichiers de sessions sous Exports_JSON\\YYYY\\RNN\\*.json,
            localisés via le manifest (Publication\\manifest.json).

Sortie
------
Publication\\races\\<race_id>\\sessions.json au format:
{
  "race_id": 501,
  "meta": {"year": 1991, "round": 1, "date": null, "circuit": "...", "country": "...", "name": "..."},
  "sessions": [
     {"code":"EL1","name":"Essais Libres 1","nb_rows":30,"best_pos":1,"best_ms":83525,"rows":[ ... ]},
     ...
  ]
}

Usage
-----
python .\\export_race_sessions.py --race 501 --out "C:\\...\\Publication\\races\\501\\sessions.json" ^
  --secret "C:\\backups\\mysql_secret_f1_user.txt"

Options utiles:
  --manifest   Chemin d’un manifest.json (pour fallback). Défaut: Publication\\manifest.json
  --fallback-root  Racine des Exports_JSON. Défaut: ..\\Exports_JSON (par rapport au script)
  --host/--user/--password/--db/--port  (surcharge des valeurs du --secret)

Notes
-----
- Préfère la vue v_race_sessions_full si présente (ajoute 'COURSE'); sinon v_race_sessions.
- v_session_results doit exposer les colonnes de résultat; on collecte dynamiquement les colonnes.
- Si la DB tombe, on retombe sur les fichiers Exports_JSON (si disponibles).
"""
from decimal import Decimal
import datetime
import argparse
import json
import os
import sys
from pathlib import Path
from collections import defaultdict
from typing import Dict, List, Any, Optional, Tuple

# --- Console log -------------------------------------------------------------
def log(msg: str, level: str = "INFO"):
    print(f"[{level}] {msg}")

# --- Lecture du fichier secret host=,user=,password=,database=,port= --------
def load_secret(p: Optional[str]) -> Dict[str, Any]:
    cfg: Dict[str, Any] = {}
    if not p:
        return cfg
    fp = Path(p)
    if not fp.exists():
        log(f"Secret introuvable: {fp}", "WARN")
        return cfg
    for line in fp.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = [x.strip() for x in line.split("=", 1)]
        cfg[k.lower()] = v
    # normalisation clés attendues
    if "db" in cfg and "database" not in cfg:
        cfg["database"] = cfg["db"]
    if "port" in cfg:
        try:
            cfg["port"] = int(cfg["port"])
        except Exception:
            cfg["port"] = 3306
    return cfg

# --- Connexion MySQL ---------------------------------------------------------
def connect_mysql(host: str, user: str, password: str, database: str, port: int = 3306):
    try:
        import mysql.connector as mc
    except Exception as e:
        log(f"Module mysql-connector-python manquant ? {e}", "WARN")
        raise
    return mc.connect(host=host, user=user, password=password, database=database, port=port)

# --- Helpers DB --------------------------------------------------------------
SESSION_LABELS = {
    "EL1": "Essais Libres 1", "EL2": "Essais Libres 2", "EL3": "Essais Libres 3",
    "WUP": "Warm-Up",
    "Q1": "Q1", "Q2": "Q2", "Q3": "Q3",
    "SPRINT": "Sprint", "SPRINT_SHOOTOUT": "Sprint Shootout",
    "GRILLE": "Grille", "COURSE": "Course"
}


def _first_row(cur) -> Optional[tuple]:
    r = cur.fetchone()
    return r if r else None

def fetch_race_meta(conn, race_id: int) -> Dict[str, Any]:
    """Essaie plusieurs requêtes pour obtenir year, round, name, circuit, country, date."""
    cur = conn.cursor(dictionary=True)

    # 1) Essai via vues meta éventuelles
    candidates = [
        ("SELECT year, round, name, circuit, country, date FROM v_races WHERE race_id=%s", ("year","round","name","circuit","country","date")),
        ("SELECT season AS year, round, gp_name AS name, circuit_name AS circuit, country, race_date AS date FROM v_race_meta WHERE race_id=%s",
         ("year","round","name","circuit","country","date")),
        ("SELECT r.year, r.round, r.name, c.name AS circuit, c.country, r.date FROM races r LEFT JOIN circuits c ON c.circuit_id=r.circuit_id WHERE r.race_id=%s",
         ("year","round","name","circuit","country","date")),
        ("SELECT r.year, r.round, r.name, r.circuit AS circuit, r.country, r.date FROM races r WHERE r.race_id=%s",
         ("year","round","name","circuit","country","date")),
    ]
    for sql, keys in candidates:
        try:
            cur.execute(sql, (race_id,))
            row = _first_row(cur)
            if row:
                if not isinstance(row, dict):
                    row = dict(zip(keys, row))
                out = {
                    "year": row.get("year"),
                    "round": row.get("round"),
                    "name": row.get("name"),
                    "circuit": row.get("circuit"),
                    "country": row.get("country"),
                    "date": row.get("date").isoformat() if hasattr(row.get("date"), "isoformat") else row.get("date"),
                }
                cur.close()
                return out
        except Exception:
            continue
    cur.close()
    return {"year": None, "round": None, "name": None, "circuit": None, "country": None, "date": None}

def fetch_session_rows(conn, race_id: int, session_code: str) -> Tuple[List[Dict[str, Any]], Optional[int], Optional[int]]:
    """
    Lit toutes les lignes pour une session dans v_session_results.
    Renvoie (rows, best_pos, best_ms).
    """
    cur = conn.cursor()
    try:
        cur.execute(
            "SELECT * FROM v_session_results WHERE race_id=%s AND UPPER(session_type)=%s",
            (race_id, session_code.upper())
        )
    except Exception as e:
        cur.close()
        log(f"v_session_results indisponible ({e}).", "WARN")
        return [], None, None

    colnames = [d[0] for d in cur.description] if cur.description else []
    rows = []
    best_pos, best_ms = None, None
    for tup in cur.fetchall():
        d = {col: val for col, val in zip(colnames, tup)}
        rows.append(d)
        # best position
        pos = d.get("position") or d.get("pos") or d.get("rank")
        if isinstance(pos, (int,)) or (isinstance(pos, str) and pos.isdigit()):
            pos = int(pos)
            best_pos = pos if (best_pos is None or pos < best_pos) else best_pos
        # best lap ms (selon colonnes)
        for cand in ("best_lap_ms","best_ms","best_time_ms","lap_ms"):
            v = d.get(cand)
            if v is not None:
                try:
                    v = int(v)
                    best_ms = v if (best_ms is None or v < best_ms) else best_ms
                except Exception:
                    pass
    cur.close()
    return rows, best_pos, best_ms

# --- Fallback FS -------------------------------------------------------------
def load_manifest_for_meta(manifest_path: Path, race_id: int) -> Dict[str, Any]:
    if not manifest_path.exists():
        return {}
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        for s in data.get("seasons", []):
            for r in s.get("races", []):
                if int(r.get("race_id")) == int(race_id):
                    return {
                        "year": s.get("year"),
                        "round": r.get("round"),
                        "name": r.get("name"),
                        "circuit": r.get("circuit"),
                        "country": r.get("country"),
                        "date": r.get("date")
                    }
    except Exception:
        pass
    return {}

def fallback_from_exports(exports_root: Path, manifest_path: Path, race_id: int) -> Optional[Dict[str, Any]]:
    meta = load_manifest_for_meta(manifest_path, race_id)
    if not meta:
        log("Fallback: meta introuvable dans le manifest.", "WARN")
        return None
    year = meta.get("year"); round_ = meta.get("round")
    if year is None or round_ is None:
        log("Fallback: year/round manquants.", "WARN"); return None
    rdir = exports_root / str(year) / f"R{int(round_):02d}"
    meta_json = rdir / "meta.json"
    if not meta_json.exists():
        log(f"Fallback: {meta_json} absent.", "WARN"); return None

    try:
        meta_fs = json.loads(meta_json.read_text(encoding="utf-8"))
        meta["name"] = meta_fs.get("name", meta.get("name"))
        meta["circuit"] = meta_fs.get("circuit", meta.get("circuit"))
        meta["country"] = meta_fs.get("country", meta.get("country"))
        meta["date"] = meta_fs.get("date", meta.get("date"))
    except Exception:
        pass

    sessions = []
    for code, label in SESSION_LABELS.items():
        f = rdir / f"{code}.json"
        if f.exists():
            try:
                rows = json.loads(f.read_text(encoding="utf-8"))
                nb = len(rows)
                # bests (si colonnes connues)
                best_pos = min([r.get("position") for r in rows if isinstance(r.get("position"), int)], default=None)
                cand_cols = ("best_lap_ms","best_ms","best_time_ms","lap_ms")
                best_ms = None
                for r in rows:
                    for c in cand_cols:
                        if r.get(c) is not None:
                            v = r.get(c)
                            try:
                                v = int(v)
                                best_ms = v if (best_ms is None or v < best_ms) else best_ms
                            except Exception:
                                pass
                sessions.append({
                    "code": code, "name": label, "nb_rows": nb,
                    "best_pos": best_pos, "best_ms": best_ms, "rows": rows
                })
            except Exception:
                continue
    # AVANT (provoquait NameError):
    # sessions = [s for s in sorted(sessions, key=lambda x: SESSION_ORDER.get(x["code"], 999))]

    # APRÈS (utilise ORDER_MAP):
    sessions = sorted(sessions, key=lambda x: ORDER_MAP.get(x["code"], 999))
    
    return {"race_id": int(race_id), "meta": meta, "sessions": sessions}

def _json_default(o):
    # Decimal -> int si entier, sinon float
    if isinstance(o, Decimal):
        try:
            if o == o.to_integral_value():
                return int(o)
        except Exception:
            pass
        return float(o)
    # Dates/horaires -> ISO 8601
    if isinstance(o, (datetime.date, datetime.datetime, datetime.time)):
        return o.isoformat()
    # Bytes -> texte
    if isinstance(o, (bytes, bytearray)):
        try:
            return o.decode("utf-8", errors="ignore")
        except Exception:
            return o.hex()
    # Sets/tuples (au cas où) -> listes
    if isinstance(o, (set, tuple)):
        return list(o)
    # Fallback: string
    return str(o)

# --- liste ordonnee des sessions et mapping table ---
SESSION_ORDER_LIST = ["EL1","EL2","EL3","EL4","WUP","Q1","Q2","Q3","Q4","SPRINT_SHOOTOUT","SPRINT","GRILLE","MT","COURSE"]
TABLE_BY_CODE = {
    "EL1":"el1","EL2":"el2","EL3":"el3","EL4":"el4",
    "WUP":"wup",
    "Q1":"q1","Q2":"q2","Q3":"q3","Q4":"q4",
    "SPRINT_SHOOTOUT":"sprint_shootout",  # si tu n'as pas cette table, ce code sera absent
    "SPRINT":"sprint",
    "GRILLE":"grille",
    "MT":"mt",                 
    "COURSE":"results_race"
}

# ordre -> index (sert au tri partout, y compris dans le fallback FS)
ORDER_MAP = {code: i for i, code in enumerate(SESSION_ORDER_LIST)}

def fetch_sessions_by_race(conn, race_id: int):
    """
    Retourne la liste des codes de sessions PRESENTES pour un GP,
    en testant les tables brutes, dans un ordre logique.
    """
    out = []
    cur = conn.cursor()
    for code in SESSION_ORDER_LIST:
        table = TABLE_BY_CODE.get(code)
        if not table:
            continue
        try:
            cur.execute(f"SELECT COUNT(*) FROM {table} WHERE race_id=%s", (race_id,))
            n = cur.fetchone()[0]
            if n and int(n) > 0:
                out.append(code)
        except Exception:
            # table absente -> on ignore
            pass
    cur.close()
    return out

def fetch_session_rows(conn, race_id: int, session_code: str):
    """
    Lit les lignes d'une session depuis la table brute correspondante.
    Pour COURSE, lit 'results_race'.
    Renvoie (rows, best_pos, best_ms)
    """
    code = (session_code or "").upper()
    table = TABLE_BY_CODE.get(code)
    rows = []
    cur = conn.cursor()
    try:
        cur.execute(f"SELECT * FROM {table} WHERE race_id=%s", (race_id,))
        colnames = [d[0] for d in cur.description] if cur.description else []
        for tup in cur.fetchall():
            rows.append({col: val for col, val in zip(colnames, tup)})
    except Exception:
        rows = []
    finally:
        cur.close()

    # KPIs simples
    best_pos, best_ms = None, None
    for r in rows:
        # meilleur rang
        p = r.get("position") or r.get("pos") or r.get("rank")
        try:
            if p is not None:
                p = int(p)
                if best_pos is None or p < best_pos:
                    best_pos = p
        except Exception:
            pass
        # meilleur tour en ms (si dispo)
        for k in ("best_lap_ms","fastest_lap_ms","best_ms","lap_ms","best_time_ms"):
            v = r.get(k)
            if v is None: 
                continue
            try:
                v = int(v)
                if best_ms is None or v < best_ms:
                    best_ms = v
            except Exception:
                continue

    return rows, best_pos, best_ms

# --- Main --------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--race", type=int, required=True, help="race_id à exporter")
    ap.add_argument("--out", required=True, help="Chemin du sessions.json de sortie")
    ap.add_argument("--secret", help="Fichier secret DB (host=, user=, password=, database=, port=)")
    ap.add_argument("--host"); ap.add_argument("--user"); ap.add_argument("--password"); ap.add_argument("--db"); ap.add_argument("--port", type=int)
    ap.add_argument("--manifest", default=str(Path(__file__).resolve().parents[1] / "Publication" / "manifest.json"))
    ap.add_argument("--fallback-root", default=str(Path(__file__).resolve().parents[1] / "Exports_JSON"))
    args = ap.parse_args()

    # DB config
    cfg = load_secret(args.secret)
    host = args.host or cfg.get("host") or "127.0.0.1"
    user = args.user or cfg.get("user") or "f1_user"
    password = args.password or cfg.get("password")
    database = args.db or cfg.get("database") or cfg.get("db") or "formula1agodb"
    port = int(args.port or cfg.get("port") or 3306)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Tentative DB
    data = None
    try:
        log(f"Connexion DB {user}@{host}:{port}/{database} ...")
        conn = connect_mysql(host, user, password, database, port)
        sessions = fetch_sessions_by_race(conn, args.race)
        if not sessions:
            log("Aucune session trouvée via DB.", "WARN")
            raise RuntimeError("DB empty")
        meta = fetch_race_meta(conn, args.race)
        assembled = {"race_id": int(args.race), "meta": meta, "sessions": []}
        for code in sessions:
            rows, best_pos, best_ms = fetch_session_rows(conn, args.race, code)
            assembled["sessions"].append({
                "code": code,
                "name": SESSION_LABELS.get(code, code),
                "nb_rows": len(rows),
                "best_pos": best_pos,
                "best_ms": best_ms,
                "rows": rows
            })
        data = assembled
        conn.close()
        log("Export DB: OK")
    except Exception as e:
        log(f"Échec DB ({e}) — fallback Exports_JSON", "WARN")

    if data is None:
        data = fallback_from_exports(Path(args.fallback_root), Path(args.manifest), args.race)
        if data is None:
            log("Fallback impossible (Exports_JSON/manifest manquants).", "WARN")
            sys.exit(2)

    # écriture
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=_json_default)
    log(f"Écrit: {out_path}")

if __name__ == "__main__":
    main()
