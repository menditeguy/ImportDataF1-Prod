# -*- coding: utf-8 -*-
# Construit races/<race_id>/sessions.json en agrégeant meta.json + <SESSION>.json
# (Sans DB. Sans création auto de dossiers.)

import os, sys, json, argparse

SESSION_LABELS = {
    "EL1": "Essais Libres 1", "EL2": "Essais Libres 2", "EL3": "Essais Libres 3", "EL4": "Essais Libres 4",
    "WUP": "Warm-up", "Q1": "Qualification 1", "Q2": "Qualification 2", "Q3": "Qualification 3", "Q4": "Qualification 4",
    "GRILLE": "Grille", "COURSE": "Course", "SPRINT": "Sprint", "PREQ1": "Préqualification 1", "PREQ2": "Préqualification 2",
    "MT": "Meilleur tour"
}

def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def compute_best_pos(rows):
    poss = [r.get("position") for r in rows]
    poss = [p for p in poss if isinstance(p, int) and p > 0]
    return min(poss) if poss else None

def compute_best_ms(rows):
    times = [r.get("best_lap_ms") for r in rows]
    times = [t for t in times if isinstance(t, int)]
    return min(times) if times else None

def main():
    ap = argparse.ArgumentParser(description="Agrège les JSON par session en un sessions.json")
    ap.add_argument("--in", dest="in_dir", required=True, help=r"Dossier source, ex: C:\...\Exports_JSON\1991\R01")
    ap.add_argument("--out", dest="out_path", required=True, help=r"Chemin sortie, ex: C:\...\Donwloads\races\501\sessions.json")
    args = ap.parse_args()

    # Vérifs dossiers (aucune création)
    in_dir = os.path.abspath(args.in_dir)
    out_path = os.path.abspath(args.out_path)
    out_dir = os.path.dirname(out_path)
    if not os.path.isdir(in_dir):
        print(f"[ERREUR] Dossier source introuvable : {in_dir}", file=sys.stderr); sys.exit(2)
    if not os.path.isdir(out_dir):
        print(f"[ERREUR] Dossier cible introuvable : {out_dir} (à créer manuellement)", file=sys.stderr); sys.exit(3)

    meta_path = os.path.join(in_dir, "meta.json")
    if not os.path.isfile(meta_path):
        print(f"[ERREUR] meta.json introuvable dans {in_dir}", file=sys.stderr); sys.exit(4)
    meta = load_json(meta_path)

    # Sessions à prendre : d'abord meta.sessions s'il y en a, sinon scan des fichiers *.json
    wanted_codes = []
    if isinstance(meta.get("sessions"), list) and meta["sessions"]:
        wanted_codes = [str(s).upper() for s in meta["sessions"]]
    else:
        # scan
        for name in os.listdir(in_dir):
            if name.lower().endswith(".json") and name.lower() != "meta.json":
                wanted_codes.append(os.path.splitext(name)[0].upper())
        wanted_codes.sort()

    sessions = []
    for code in wanted_codes:
        fpath = os.path.join(in_dir, f"{code}.json")
        if not os.path.isfile(fpath):
            # on saute proprement
            continue
        rows = load_json(fpath)
        if not isinstance(rows, list):
            # robustesse: certains exports pourraient être objet -> on force liste
            rows = [rows]
        sessions.append({
            "code": code,
            "name": SESSION_LABELS.get(code, code),
            "nb_rows": len(rows),
            "best_pos": compute_best_pos(rows),
            "best_ms": compute_best_ms(rows),
            "rows": rows
        })

    # Payload final (remap minimal des champs meta)
    payload = {
        "race_id": meta.get("race_id"),
        "meta": {
            "year": meta.get("season"),
            "round": meta.get("round"),
            "date": meta.get("date"),
            "circuit": meta.get("circuit"),
            "country": meta.get("country"),
            "name": meta.get("name")
        },
        "sessions": sessions
    }

    # Écriture
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"[OK] Écrit : {out_path}")

if __name__ == "__main__":
    main()
