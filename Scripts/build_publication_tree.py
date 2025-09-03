import os, argparse, getpass, json
import mysql.connector as mc

def ensure_dir(p): os.makedirs(p, exist_ok=True)

def main():
    ap = argparse.ArgumentParser(description="Build full Publication tree from DB")
    ap.add_argument("--root", required=True, help="Destination root (Publication)")
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=3306)
    ap.add_argument("--user", required=True)
    ap.add_argument("--database", default="formula1agodb")
    ap.add_argument("--manifest", help="Optional path to manifest.json to union extra years")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    pwd = getpass.getpass(f"DB password for {args.user}@{args.host}: ")

    cnx = mc.connect(
        host=args.host, port=args.port, user=args.user,
        password=pwd, database=args.database
    )
    cur = cnx.cursor()

    # 1) Years (saisons)
    cur.execute("SELECT DISTINCT year FROM seances ORDER BY year")
    years = [r[0] for r in cur.fetchall()]

    # Optionnel: union avec manifest.json pour couvrir des années manquantes
    if args.manifest and os.path.exists(args.manifest):
        with open(args.manifest, "r", encoding="utf-8") as f:
            m = json.load(f)
        m_years = [s.get("year") for s in m.get("seasons", []) if isinstance(s.get("year"), int)]
        years = sorted(set(years) | set(m_years))

    # 2) Races (courses)
    cur.execute("SELECT DISTINCT race_id FROM seances ORDER BY race_id")
    race_ids = [r[0] for r in cur.fetchall()]

    # 3) Drivers (pilotes)
    # base_drivers.driver_id est la référence pilote (PK)
    cur.execute("SELECT driver_id FROM base_drivers ORDER BY driver_id")
    driver_ids = [r[0] for r in cur.fetchall()]

    # 4) Création des dossiers
    seasons_root = os.path.join(args.root, "seasons")
    races_root   = os.path.join(args.root, "races")
    drivers_root = os.path.join(args.root, "drivers")

    for y in years:
        if not args.dry_run:
            ensure_dir(os.path.join(seasons_root, str(y)))

    for rid in race_ids:
        if not args.dry_run:
            ensure_dir(os.path.join(races_root, str(rid)))

    for did in driver_ids:
        if not args.dry_run:
            ensure_dir(os.path.join(drivers_root, str(did)))

    # 5) Inventaire utile
    inv = {"years": years, "race_ids": race_ids, "driver_ids": driver_ids}
    if not args.dry_run:
        ensure_dir(args.root)
        with open(os.path.join(args.root, "_inventory.json"), "w", encoding="utf-8") as f:
            json.dump(inv, f, ensure_ascii=False, indent=2)

    print("Arborescence Publication OK.")
    print(f"Saisons : {len(years)}")
    print(f"Courses : {len(race_ids)}")
    print(f"Pilotes : {len(driver_ids)}")

if __name__ == "__main__":
    main()
