import csv, os, mysql.connector as mysql

SECRET = r"C:\backups\mysql_secret_f1_user.txt"
BASE   = r"C:\Users\cydem\Documents\ImportDataF1\Prod\normalisation"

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

def upsert_table(conn, csv_path, table, cols):
    if not os.path.exists(csv_path):
        print(f"[SKIP] {csv_path} absent")
        return
    with open(csv_path, newline="", encoding="utf-8") as f, conn.cursor() as cur:
        rdr = csv.DictReader(f)
        fields = cols
        placeholders = ",".join(["%s"]*len(fields))
        # REPLACE INTO = insert ou remplace sur clé primaire (raw)
        sql = f"REPLACE INTO {table} ({','.join(fields)}) VALUES ({placeholders})"
        n=0
        for row in rdr:
            vals = [row.get(c) if row.get(c)!="" else None for c in fields]
            cur.execute(sql, vals); n+=1
        conn.commit()
        print(f"[OK] {table}: {n} lignes")

def main():
    conf = read_secret(SECRET)
    conn = mysql.connect(**conf)
    upsert_table(conn, os.path.join(BASE,"teams_map.csv"),
                 "teams_map", ["raw","official_team_id","official_team_name"])
    upsert_table(conn, os.path.join(BASE,"engines_map.csv"),
                 "engines_map", ["raw","official_engine_id","official_engine_name"])
    upsert_table(conn, os.path.join(BASE,"tyres_map.csv"),
                 "tyres_map", ["raw","official_tyre_brand"])
    upsert_table(conn, os.path.join(BASE,"chassis_map.csv"),
                 "chassis_map", ["raw","official_chassis_id","official_chassis_name"])
    conn.close()

if __name__=="__main__":
    main()
