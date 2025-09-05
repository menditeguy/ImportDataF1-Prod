import argparse, os, sys, json, shutil, subprocess
import mysql.connector as mysql

# --- CONFIG par d?faut ---
DEFAULT_SECRET = r"C:\backups\mysql_secret_f1_user.txt"
DEFAULT_PUB    = r"C:\Users\cydem\Documents\ImportDataF1\Publication"
DEFAULT_REPO   = r"C:\Users\cydem\Documents\ImportDataF1\f1datadrive-data"

# Tables candidates qui ont (normalement) une colonne "year"
SESSION_TABLES = [
    "el1","el2","el3","el4","wup",
    "q1","q2","q3","q4",
    "grille","mt",
    # "sprint_shootout","sprint"   # ajoute si tu les as avec "year"
]

def log(msg): print("[BATCH]", msg)

def read_secret(secret_path):
    # Fichier au format "host=...;port=...;user=...;password=...;db=..."
    txt = open(secret_path, "r", encoding="utf-8").read()
    parts = {}
    for chunk in txt.replace("\n",";").split(";"):
        if not chunk.strip(): continue
        k,_,v = chunk.partition("=")
        parts[k.strip().lower()] = v.strip()
    host = parts.get("host","127.0.0.1")
    port = int(parts.get("port","3306"))
    user = parts.get("user") or parts.get("username") or "root"
    pwd  = parts.get("password") or parts.get("pwd") or ""
    db   = parts.get("db") or parts.get("database") or "formula1agodb"
    return {"host":host,"port":port,"user":user,"password":pwd,"database":db}

def connect_db(secret_path):
    conf = read_secret(secret_path)
    return mysql.connect(**conf)

def detect_tables_with_year(conn):
    """Retourne la liste des tables (parmi SESSION_TABLES) qui EXISTENT et qui ont une colonne 'year'."""
    cur = conn.cursor()
    cur.execute("SELECT DATABASE()")
    schema = cur.fetchone()[0]
    q = """
    SELECT table_name
    FROM information_schema.columns
    WHERE table_schema=%s AND column_name='year'
    """
    cur.execute(q, (schema,))
    found = {name for (name,) in cur.fetchall()}
    cur.close()
    return [t for t in SESSION_TABLES if t in found]

def get_all_years(conn, tables_with_year):
    """Liste des ann?es disponibles (tri?es) ? partir des tables d?tect?es."""
    years = set()
    cur = conn.cursor()
    for t in tables_with_year:
        try:
            cur.execute(f"SELECT DISTINCT year FROM {t}")
            for (y,) in cur.fetchall():
                if y is not None: years.add(int(y))
        except Exception:
            pass
    cur.close()
    return sorted(years)

def get_race_ids_for_year(conn, tables_with_year, year):
    """Race IDs d'une ann?e (distincts et tri?s)."""
    ids = set()
    cur = conn.cursor()
    for t in tables_with_year:
        try:
            cur.execute(f"SELECT DISTINCT race_id FROM {t} WHERE year=%s", (year,))
            for (rid,) in cur.fetchall():
                if rid is not None: ids.add(int(rid))
        except Exception:
            pass
    cur.close()
    return sorted(ids)

def run(cmd, cwd=None):
    # Ex?cute une commande en affichant la sortie en direct
    return subprocess.run(cmd, cwd=cwd, check=True)

def export_one_race(prod_root, race_id, out_path, secret_path):
    py = sys.executable
    script = os.path.join(prod_root, "Scripts", "export_race_sessions.py")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    run([py, script, "--race", str(race_id), "--out", out_path, "--secret", secret_path])

def copy_to_repo(out_path, repo_root, race_id):
    dst = os.path.join(repo_root, "races", str(race_id), "sessions.json")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(out_path, dst)
    return dst

def git_commit_push(repo_root, message):
    # 1) Se mettre à jour AVANT de stage/commit
    run(["git", "fetch", "origin"], cwd=repo_root)
    run(["git", "pull", "--rebase", "origin", "main"], cwd=repo_root)

    # 2) Stage des JSON exportés
    run(["git", "add", "races/*/sessions.json"], cwd=repo_root)

    # 3) Commit si quelque chose est staged
    try:
        run(["git", "commit", "-m", message], cwd=repo_root)
    except subprocess.CalledProcessError:
        log("Rien à committer (déjà à jour).")

    # 4) Push
    run(["git", "push"], cwd=repo_root)

def parse_years_arg(text, available_years):
    """
    --years all           -> toutes les ann?es d?tect?es
    --years 1991          -> [1991]
    --years 1991-1995     -> [1991,1992,1993,1994,1995]
    --years 1991,1993,1996-> [1991,1993,1996]
    """
    text = (text or "").strip().lower()
    if text in ("all","*"):
        return available_years
    years = set()
    for part in text.split(","):
        p = part.strip()
        if not p: continue
        if "-" in p:
            a,b = p.split("-",1)
            a,b = int(a), int(b)
            for y in range(min(a,b), max(a,b)+1):
                years.add(y)
        else:
            years.add(int(p))
    chosen = sorted(y for y in years if y in set(available_years))
    if not chosen:
        raise SystemExit(f"Aucune ann?e valide parmi: {text}. Disponibles: {available_years}")
    return chosen

def main():
    ap = argparse.ArgumentParser(description="Batch export sessions.json par saisons")
    ap.add_argument("--secret", default=DEFAULT_SECRET, help="Chemin secret DB")
    ap.add_argument("--prod",   default=os.path.dirname(os.path.dirname(__file__)), help="Racine Prod (contient Scripts/)")
    ap.add_argument("--pub",    default=DEFAULT_PUB, help="Racine Publication")
    ap.add_argument("--repo",   default=DEFAULT_REPO, help="Racine d?p?t Git")
    ap.add_argument("--years",  required=True, help='Ex: "all", "1991", "1991-1995", "1991,1993,1996"')
    ap.add_argument("--commit-per-year", action="store_true", help="Commit/push apr?s chaque ann?e")
    args = ap.parse_args()

    conn = connect_db(args.secret)
    log("Connect? DB.")

    tables_with_year = detect_tables_with_year(conn)
    if not tables_with_year:
        raise SystemExit("Aucune table avec colonne 'year' d?tect?e. V?rifie tes tables el1/el2/...")

    avail = get_all_years(conn, tables_with_year)
    years = parse_years_arg(args.years, avail)
    log(f"Ann?es ? traiter: {years}")

    exported_total = 0
    for y in years:
        race_ids = get_race_ids_for_year(conn, tables_with_year, y)
        if not race_ids:
            log(f"Aucun GP pour {y}, on passe.")
            continue
        log(f"Ann?e {y}: {len(race_ids)} GP -> {race_ids}")

        for rid in race_ids:
            out_path = os.path.join(args.pub, "races", str(rid), "sessions.json")
            log(f"Export race {rid} -> {out_path}")
            export_one_race(args.prod, rid, out_path, args.secret)
            copy_to_repo(out_path, args.repo, rid)
            exported_total += 1

        if args.commit_per_year:
            git_commit_push(args.repo, f"Export sessions.json batch {y} ({race_ids[0]}-{race_ids[-1]})")

    if not args.commit_per_year:
        git_commit_push(args.repo, f"Export sessions.json batch saisons: {years[0]}..{years[-1]}")
    log(f"Termin?. Exports: {exported_total}")

if __name__ == "__main__":
    main()
