import os, csv
import mysql.connector as mysql

SECRET = r"C:\backups\mysql_secret_f1_user.txt"
OUTDIR = r"C:\Users\cydem\Documents\ImportDataF1\Prod\normalisation"

def read_secret(path):
    cfg={}
    with open(path,"r",encoding="utf-8") as f:
        for chunk in f.read().replace("\n",";").split(";"):
            if not chunk.strip(): continue
            k,_,v=chunk.partition("="); cfg[k.strip().lower()]=v.strip()
    return dict(
        host=cfg.get("host","127.0.0.1"),
        port=int(cfg.get("port","3306")),
        user=cfg.get("user") or cfg.get("username") or "root",
        password=cfg.get("password") or cfg.get("pwd") or "",
        database=cfg.get("db") or cfg.get("database") or "formula1agodb"
    )

def table_has_col(conn, table, col):
    cur=conn.cursor()
    cur.execute("SELECT DATABASE()")
    schema = cur.fetchone()[0]
    cur.execute("""SELECT 1
                   FROM information_schema.columns
                   WHERE table_schema=%s AND table_name=%s AND column_name=%s""",
                (schema, table, col))
    ok = cur.fetchone() is not None
    cur.close()
    return ok

def collect_distinct(conn, table, col):
    cur=conn.cursor()
    cur.execute(f"SELECT DISTINCT {col} FROM {table} WHERE {col} IS NOT NULL AND {col}<>''")
    vals = [r[0] for r in cur.fetchall() if r[0] is not None and str(r[0]).strip()!='']
    cur.close()
    return set(vals)

def main():
    os.makedirs(OUTDIR, exist_ok=True)
    conf = read_secret(SECRET)
    conn = mysql.connect(**conf)

    # ---- TEAMS (union el1.team + grille.team + results_race.teams_name si existent)
    team_raw = set()
    for table, col in (("el1","team"),("grille","team"),("results_race","teams_name")):
        if table_has_col(conn, table, col):
            team_raw |= collect_distinct(conn, table, col)
    teams_csv = os.path.join(OUTDIR, "teams_map.csv")
    with open(teams_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["raw","official_team_id","official_team_name"])
        for raw in sorted(team_raw, key=lambda x: (str(x).lower(), str(x))):
            w.writerow([raw,"",""])
    print(f"[OK] Écrit: {teams_csv} ({len(team_raw)} lignes)")

    # ---- ENGINES (results_race.motor_name si existe)
    engines_raw = set()
    if table_has_col(conn, "results_race", "motor_name"):
        engines_raw |= collect_distinct(conn, "results_race", "motor_name")
    engines_csv = os.path.join(OUTDIR, "engines_map.csv")
    with open(engines_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["raw","official_engine_id","official_engine_name"])
        for raw in sorted(engines_raw, key=lambda x: (str(x).lower(), str(x))):
            w.writerow([raw,"",""])
    print(f"[OK] Écrit: {engines_csv} ({len(engines_raw)} lignes)")

    # ---- TYRES / CHASSIS : on crée juste le header (tu complèteras plus tard si colonnes présentes)
    tyres_csv = os.path.join(OUTDIR, "tyres_map.csv")
    if not os.path.exists(tyres_csv):
        with open(tyres_csv, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(["raw","official_tyre_brand"])
        print(f"[OK] Écrit: {tyres_csv} (header seul)")

    chassis_csv = os.path.join(OUTDIR, "chassis_map.csv")
    if not os.path.exists(chassis_csv):
        with open(chassis_csv, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(["raw","official_chassis_id","official_chassis_name"])
        print(f"[OK] Écrit: {chassis_csv} (header seul)")

    conn.close()

if __name__ == "__main__":
    main()
