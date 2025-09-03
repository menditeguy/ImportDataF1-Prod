<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<title>F1 DataDrive — Guide de Publication</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body{font-family:Segoe UI,Arial,Helvetica,sans-serif;line-height:1.5;margin:40px;max-width:900px}
code,pre{font-family:Consolas,Menlo,monospace;background:#f6f8fa;padding:2px 4px;border-radius:4px}
pre{padding:12px;overflow:auto}
h1{margin-top:0}
hr{border:none;border-top:1px solid #ddd;margin:24px 0}
ul{margin:0 0 1em 1.2em}
</style></head><body>
<h1>F1 DataDrive — Guide de Publication</h1>
<p><em>Version</em> : v1 &nbsp;&bull;&nbsp; <em>Objet</em> : procédures de publication JSON & intégration Webador</p>
<hr>

<h2>1) Environnement &amp; objectifs</h2>
<ul>
<li>Base : MariaDB 11.4 (service Windows), user <code>f1_user</code>.</li>
<li>Schéma : <code>formula1agodb</code> (sessions, résultats, tours, vues).</li>
<li>Exports : JSON via scripts Python (saisons, GP/sessions, pilotes).</li>
<li>Publication : GitHub public <code>menditeguy/f1datadrive-data</code> + jsDelivr ; Webador charge les JSON via <code>&lt;script&gt;</code>/<code>fetch()</code>.</li>
</ul>

<h2>2) Répertoires (locaux)</h2>
<h3>2.1 Source intouchable (lecture seule)</h3>
<pre><code>C:\Users\cydem\Documents\ImportDataF1\Exports_JSON\
└─&lt;year&gt;\RNN\{EL1.json, EL2.json, Q1.json, Q2.json, GRILLE.json, WUP.json, COURSE.json, meta.json, ...}
</code></pre>

<h3>2.2 Staging Publication (miroir GitHub)</h3>
<pre><code>C:\Users\cydem\Documents\ImportDataF1\Publication\
│  manifest.json
│
├─seasons\
│  └─&lt;year&gt;\season.json (+ matrix.json si dispo)
│
├─races\
│  └─&lt;race_id&gt;\sessions.json     (agrège EL*, Q*, SPRINT, GRILLE, WUP, COURSE)
│
└─drivers\
   └─&lt;driver_id&gt;.json
</code></pre>
<p><strong>Séparation stricte</strong> : <code>races/&lt;race_id&gt;/</code> et <code>drivers/&lt;driver_id&gt;/</code> sont des branches distinctes.</p>

<h2>3) Dépôt GitHub &amp; CDN</h2>
<ul>
<li>Dépôt : <a href="https://github.com/menditeguy/f1datadrive-data">https://github.com/menditeguy/f1datadrive-data</a></li>
<li>jsDelivr : <code>https://cdn.jsdelivr.net/gh/&lt;owner&gt;/&lt;repo&gt;@&lt;ref&gt;/&lt;path&gt;</code> ( <em>&lt;ref&gt;</em> = <code>main</code> ou un <em>SHA</em> )</li>
</ul>
<p><em>Exemples :</em><br>
<code>.../seasons/1991/season.json</code> — <code>.../seasons/1950/matrix.json</code> — <code>.../races/501/sessions.json</code> — <code>.../drivers/660.json</code></p>

<h2>4) Secrets &amp; accès</h2>
<ul>
<li>Secret DB (recommandé) : <code>C:\backups\mysql_secret.txt</code>
<pre><code>host=localhost
user=f1_user
password=********
database=formula1agodb
</code></pre>
</li>
<li>GitHub CLI : <code>gh auth login</code> (PAT géré par Credential Manager / GH CLI). Ne pas stocker le token dans le repo.</li>
</ul>

<h2>5) Tables / vues utiles (rappels)</h2>
<ul>
<li><code>seances</code> (year, round, race_id, date, circuitid, ...)</li>
<li><code>circuits</code> (circuit_id, name, country, ...)</li>
<li><code>base_drivers</code> (driver_id PK)</li>
<li>Vues clés : <code>v_race_sessions</code> (séances par GP), <code>v_session_results</code> (résultats par séance),
<code>v_all_sessions</code>, <code>v_race_results</code>, <code>v_lapstats</code>, standings.</li>
</ul>

<h3>Validation rapide (SQL)</h3>
<pre><code>USE formula1agodb;
SELECT race_id, session_type, nb_rows
FROM v_race_sessions WHERE race_id=501;

SELECT driver_id, forename, surname, position
FROM v_session_results
WHERE race_id=501 AND session_type='Q1'
ORDER BY (position IS NULL), position
LIMIT 10;
</code></pre>

<h2>6) Schémas JSON minimaux</h2>
<h3>6.1 <code>manifest.json</code></h3>
<pre><code>{
  "generated": "YYYY-MM-DDThh:mm:ssZ",
  "seasons": [
    {
      "year": 1991,
      "races": [
        {
          "round": 1, "race_id": 501, "name": "Phoenix", "country": "USA",
          "circuit": "Phoenix Street Circuit", "date": "1991-03-10",
          "sessions": ["EL1","EL2","Q1","Q2","WUP","GRILLE","COURSE"]
        }
      ]
    }
  ]
}
</code></pre>

<h3>6.2 <code>seasons/&lt;year&gt;/season.json</code></h3>
<pre><code>{
  "year": 1991,
  "drivers": [ { "driver_id": 660, "forename": "Ayrton", "surname": "Senna", "points": 96 } ],
  "constructors": [ { "team": "McLaren Honda", "points": 139 } ],
  "races": [ { "round": 1, "race_id": 501, "date": "1991-03-10", "circuit": "Phoenix Street Circuit", "country": "USA" } ]
}
</code></pre>

<h3>6.3 <code>races/&lt;race_id&gt;/sessions.json</code></h3>
<pre><code>{
  "race_id": 501,
  "meta": { "year": 1991, "round": 1, "date": "1991-03-10", "circuit": "Phoenix Street Circuit", "country": "USA" },
  "sessions": [
    {
      "code": "Q1", "name": "Qualification 1", "nb_rows": 30, "best_pos": 1, "best_ms": 83519,
      "rows": [ { "driver_id": 683, "forename": "Jean", "surname": "Alesi",
                  "team": "ferrari", "position": 1,
                  "best_lap_time_raw": "01:23.519", "best_lap_ms": 83519, "gap_pct": 0.0 } ]
    }
  ]
}
</code></pre>

<h3>6.4 <code>drivers/&lt;driver_id&gt;.json</code></h3>
<pre><code>{
  "driver_id": 660,
  "identity": { "forename": "Ayrton", "surname": "Senna", "code": "SEN", "nationality": "Brazilian" },
  "career":   { "first_year": 1984, "last_year": 1994, "teams": ["Toleman","Lotus","McLaren","Williams"] },
  "recent":   { "last_starts": [] },
  "perf_pures": { "quali_avg": null, "race_avg_exclDNF": null, "pace_index": null }
}
</code></pre>

<h2>7) Scripts (exécution)</h2>
<ul>
<li>Arbo complète :
<pre><code>python .\build_publication_tree.py ^
  --root "C:\Users\cydem\Documents\ImportDataF1\Publication" ^
  --user f1_user --database formula1agodb ^
  --manifest "C:\Users\cydem\Documents\ImportDataF1\Exports_JSON\manifest.json"
</code></pre></li>

<li>Agréger une course depuis Exports_JSON :
<pre><code>python .\build_sessions_from_folder.py ^
  --in  "C:\Users\cydem\Documents\ImportDataF1\Exports_JSON\1991\R01" ^
  --out "C:\Users\cydem\Documents\ImportDataF1\Publication\races\501\sessions.json"
</code></pre></li>

<li>Export DB d’un GP (sessions) :
<pre><code>python .\export_race_sessions.py ^
  --race 501 --db formula1agodb --host localhost --user f1_user ^
  --out "C:\Users\cydem\Documents\ImportDataF1\Publication\races\501\sessions.json"
</code></pre></li>
</ul>

<h2>8) Workflow post-GP (manuel ou batch)</h2>
<ol>
<li>Arbo : <code>build_publication_tree.py</code></li>
<li>Exports : GP + pilotes + season bundle</li>
<li>Manifest : rebuild <code>manifest.json</code></li>
<li>Publication : copier <code>Publication\...</code> → repo local <code>f1datadrive-data\...</code> → <code>git add/commit/push</code></li>
<li>Webador : rien à changer (sauf si on veut pinner un nouveau SHA)</li>
</ol>

</body></html>
