import json, uuid, os, shutil, sys
OUT = sys.argv[1]
NAME = "JobSearch"
SCH = "https://developer.microsoft.com/json-schemas/fabric"
U = lambda: str(uuid.uuid5(uuid.NAMESPACE_URL, "jobsearch/" + str(U.n))) if not U.__setattr__('n', U.n + 1) else None
U.n = 0
def guid():
    U.n += 1
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"jobsearch/{U.n}"))

shutil.rmtree(OUT, ignore_errors=True)
def wjson(path, obj):
    p = os.path.join(OUT, path); os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f: json.dump(obj, f, indent=2, ensure_ascii=False)
def wtext(path, text):
    p = os.path.join(OUT, path); os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\r\n") as f: f.write(text)

# ---------- project file ----------
wjson(f"{NAME}.pbip", {"$schema": f"{SCH}/pbip/pbipProperties/1.0.0/schema.json", "version": "1.0",
      "artifacts": [{"report": {"path": f"{NAME}.Report"}}], "settings": {"enableAutoRecovery": True}})

# ---------- semantic model (TMDL) ----------
SM = f"{NAME}.SemanticModel"
wjson(f"{SM}/.platform", {"$schema": f"{SCH}/gitIntegration/platformProperties/2.0.0/schema.json",
      "metadata": {"type": "SemanticModel", "displayName": NAME}, "config": {"version": "2.0", "logicalId": guid()}})
wjson(f"{SM}/definition.pbism", {"$schema": f"{SCH}/item/semanticModel/definitionProperties/1.0.0/schema.json",
      "version": "4.2", "settings": {}})
T = "\t"
wtext(f"{SM}/definition/database.tmdl", "database\n\tcompatibilityLevel: 1600\n\n")
wtext(f"{SM}/definition/model.tmdl", "\n".join([
    "model Model", "\tculture: en-US", "\tdefaultPowerBIDataSourceVersion: powerBI_V3",
    "\tsourceQueryCulture: en-US", "\tdataAccessOptions", "\t\tlegacyRedirects", "\t\treturnErrorValuesAsNull", "",
    "annotation __PBI_TimeIntelligenceEnabled = 0", "",
    "ref table jobs", "ref table applications", "ref table skills", "ref table funnel", ""]) + "\n")
wtext(f"{SM}/definition/cultures/en-US.tmdl", "cultureInfo en-US\n\n")
DEFAULT_PATH = r"C:\Users\Meriam Besrour\Documents\job-application-assistant\data\powerbi" + "\\"
wtext(f"{SM}/definition/expressions.tmdl",
      f'expression DataFolder = "{DEFAULT_PATH}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'
      f"\tlineageTag: {guid()}\n\n\tannotation PBI_ResultType = Text\n\n")

MTYPE = {"string": "type text", "double": "type number", "int64": "Int64.Type", "dateTime": "type date"}
TABLES = {
 "jobs": [("job_id","string"),("title","string"),("company","string"),("country","string"),("location","string"),
          ("published_on","dateTime"),("contract_type","string"),("salary_min","double"),("salary_max","double"),
          ("score","double"),("meaning_score","double"),("title_score","double"),("stack_score","double"),
          ("experience_score","double"),("years_required","int64"),("other_role","int64"),("language_issue","string"),
          ("score_bucket","string")],
 "applications": [("job_id","string"),("status","string"),("score_at_shortlist","double"),("score_bucket","string"),
          ("shortlisted_on","dateTime"),("emailed_on","dateTime"),("applied_on","dateTime"),
          ("is_applied","int64"),("is_answered","int64"),("is_interview","int64")],
 "skills": [("job_id","string"),("skill","string"),("in_my_cv","string")],
 "funnel": [("step_order","int64"),("step","string"),("offer_count","int64")],
}
MEASURES = {
 "jobs": [("Offers", "COUNTROWS(jobs)", "#,0"), ("Average score", "AVERAGE(jobs[score])", "0.0"),
          ("Offers last 60 days", "CALCULATE([Offers], KEEPFILTERS(jobs[published_on] >= TODAY() - 60))", "#,0")],
 "applications": [("Shortlisted", "COUNTROWS(applications)", "#,0"),
                  ("Applied", "SUM(applications[is_applied])", "#,0"),
                  ("Answered", "SUM(applications[is_answered])", "#,0"),
                  ("Interviews", "SUM(applications[is_interview])", "#,0"),
                  ("Response rate", "DIVIDE([Answered], [Applied], 0)", "0.0%;-0.0%;0.0%"),
                  ("Interview rate", "DIVIDE([Interviews], [Applied], 0)", "0.0%;-0.0%;0.0%")],
 "skills": [("Skill mentions", "COUNTROWS(skills)", "#,0")],
 "funnel": [("Funnel offers", "SUM(funnel[offer_count])", "#,0")],
}
SORT_BY = {("funnel", "step"): "step_order"}
for table, cols in TABLES.items():
    lines = [f"table {table}", f"\tlineageTag: {guid()}", ""]
    for mname, expr, fmt in MEASURES.get(table, []):
        lines += [f"\tmeasure '{mname}' = {expr}", f"\t\tformatString: {fmt}", f"\t\tlineageTag: {guid()}", ""]
    for col, dt in cols:
        lines += [f"\tcolumn {col}", f"\t\tdataType: {dt}"]
        if dt == "dateTime": lines.append("\t\tformatString: yyyy-mm-dd")
        if dt == "int64": lines.append("\t\tformatString: 0")
        lines += [f"\t\tlineageTag: {guid()}", f"\t\tsummarizeBy: none", f"\t\tsourceColumn: {col}"]
        if (table, col) in SORT_BY: lines.append(f"\t\tsortByColumn: {SORT_BY[(table, col)]}")
        lines += ["", "\t\tannotation SummarizationSetBy = Automatic", ""]
    types = ", ".join(f'{{"{c}", {MTYPE[d]}}}' for c, d in cols)
    m = [ "let",
          f'    Source = Csv.Document(File.Contents(DataFolder & "{table}.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),',
          "    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),",
          f'    Typed = Table.TransformColumnTypes(Headers, {{{types}}}, "en-US")',
          "in", "    Typed"]
    lines += [f"\tpartition {table} = m", "\t\tmode: import", "\t\tsource ="] + [f"\t\t\t\t{l}" for l in m] + [""]
    lines += ["\tannotation PBI_ResultType = Table", ""]
    wtext(f"{SM}/definition/tables/{table}.tmdl", "\n".join(lines) + "\n")
rels = []
for frm in ("applications", "skills"):
    rels += [f"relationship {guid()}", f"\tfromColumn: {frm}.job_id", "\ttoColumn: jobs.job_id", ""]
wtext(f"{SM}/definition/relationships.tmdl", "\n".join(rels) + "\n")

# ---------- report (PBIR) ----------
RP = f"{NAME}.Report"
wjson(f"{RP}/.platform", {"$schema": f"{SCH}/gitIntegration/platformProperties/2.0.0/schema.json",
      "metadata": {"type": "Report", "displayName": NAME}, "config": {"version": "2.0", "logicalId": guid()}})
wjson(f"{RP}/definition.pbir", {"$schema": f"{SCH}/item/report/definitionProperties/2.0.0/schema.json",
      "version": "4.0", "datasetReference": {"byPath": {"path": f"../{SM}"}}})
wjson(f"{RP}/definition/version.json", {"$schema": f"{SCH}/item/report/definition/versionMetadata/1.0.0/schema.json", "version": "2.0.0"})
wjson(f"{RP}/definition/report.json", {"$schema": f"{SCH}/item/report/definition/report/3.0.0/schema.json", "themeCollection": {}})

def col(e, p): return {"Column": {"Expression": {"SourceRef": {"Entity": e}}, "Property": p}}
def mea(e, p): return {"Measure": {"Expression": {"SourceRef": {"Entity": e}}, "Property": p}}
def proj(f):
    kind = "Column" if "Column" in f else "Measure"
    e = f[kind]["Expression"]["SourceRef"]["Entity"]; p = f[kind]["Property"]
    return {"field": f, "queryRef": f"{e}.{p}", "nativeQueryRef": p}
PAGES = []
def page(name, display, visuals):
    pid = name
    PAGES.append(pid)
    wjson(f"{RP}/definition/pages/{pid}/page.json", {"$schema": f"{SCH}/item/report/definition/page/2.0.0/schema.json",
          "name": pid, "displayName": display, "displayOption": "FitToPage", "height": 720, "width": 1280})
    for i, (vtype, x, y, w, h, roles, *extra) in enumerate(visuals):
        extra = extra[0] if extra else {}
        vid = f"{pid}_v{i}"
        wjson(f"{RP}/definition/pages/{pid}/visuals/{vid}/visual.json", {
            "$schema": f"{SCH}/item/report/definition/visualContainer/2.4.0/schema.json",
            "name": vid, "position": {"x": x, "y": y, "z": i * 1000, "width": w, "height": h, "tabOrder": i * 1000},
            "visual": {"visualType": vtype,
                       "query": {"queryState": {r: {"projections": [proj(f) for f in fs]} for r, fs in roles.items()},
                                 **({"sortDefinition": {"sort": [{"field": extra["sort"], "direction": "Descending"}],
                                                        "isDefaultSort": False}} if "sort" in extra else {})},
                       **({"objects": extra["objects"]} if "objects" in extra else {}),
                       "drillFilterOtherVisuals": True}})

# data labels as whole numbers (display units "None" instead of "Auto", which showed 0K/3K)
WHOLE_NUMBER_LABELS = {"labels": [{"properties": {"labelDisplayUnits": {"expr": {"Literal": {"Value": "1D"}}},
                                                   "labelPrecision": {"expr": {"Literal": {"Value": "0L"}}}}}]}
card_w, gap = 236, 12
kpis = [("jobs","Offers"),("applications","Shortlisted"),("applications","Applied"),("applications","Response rate"),("applications","Interview rate")]
page("funnel", "1. Funnel",
     [("card", 20 + i * (card_w + gap), 20, card_w, 120, {"Values": [mea(e, m)]}) for i, (e, m) in enumerate(kpis)] + [
      ("funnel", 20, 160, 720, 540, {"Category": [col("funnel", "step")], "Y": [mea("funnel", "Funnel offers")]},
       {"objects": WHOLE_NUMBER_LABELS}),
      ("clusteredBarChart", 760, 160, 500, 540, {"Category": [col("applications", "status")], "Y": [mea("applications", "Shortlisted")]}),
     ])
page("score", "2. Does my score work?", [
      ("clusteredColumnChart", 20, 20, 820, 380, {"Category": [col("applications", "score_bucket")],
           "Y": [mea("applications", "Response rate"), mea("applications", "Interview rate")]}),
      ("clusteredColumnChart", 860, 20, 400, 380, {"Category": [col("applications", "score_bucket")],
           "Y": [mea("applications", "Applied")]}),
      ("tableEx", 20, 420, 1240, 280, {"Values": [col("jobs", "title"), col("jobs", "company"), col("jobs", "country"),
           col("applications", "score_at_shortlist"), col("applications", "status"), col("applications", "applied_on")]}),
     ])
page("market", "3. Market", [
      ("clusteredBarChart", 20, 20, 620, 680, {"Category": [col("skills", "skill")], "Y": [mea("skills", "Skill mentions")],
           "Series": [col("skills", "in_my_cv")]}, {"sort": mea("skills", "Skill mentions")}),
      ("clusteredColumnChart", 660, 20, 600, 330, {"Category": [col("jobs", "country")], "Y": [mea("jobs", "Offers")]}),
      ("lineChart", 660, 370, 600, 330, {"Category": [col("jobs", "published_on")], "Y": [mea("jobs", "Offers last 60 days")]}),
     ])
wjson(f"{RP}/definition/pages/pages.json", {"$schema": f"{SCH}/item/report/definition/pagesMetadata/1.0.0/schema.json",
      "pageOrder": PAGES, "activePageName": PAGES[0]})
print("generated", OUT)
