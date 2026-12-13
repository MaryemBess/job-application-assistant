import json, sys, glob, os, urllib.request
from referencing import Registry, Resource
from jsonschema import Draft7Validator
RAW = "https://raw.githubusercontent.com/microsoft/json-schemas/main/fabric/"
cache = {}
def retrieve(uri):
    url = uri.replace("https://developer.microsoft.com/json-schemas/fabric/", RAW)
    if url not in cache:
        cache[url] = json.load(urllib.request.urlopen(url, timeout=30))
    return Resource.from_contents(cache[url])
reg = Registry(retrieve=retrieve)
bad = 0
for f in sorted(glob.glob(sys.argv[1] + "/**/*", recursive=True) + glob.glob(sys.argv[1] + "/**/.platform", recursive=True)):
    if os.path.isdir(f) or f.endswith(".tmdl"): continue
    doc = json.load(open(f))
    sch = doc.get("$schema")
    if not sch: print("NO SCHEMA", f); continue
    schema = retrieve(sch).contents
    errs = list(Draft7Validator(schema, registry=reg).iter_errors(doc))
    for e in errs[:5]:
        bad += 1; print("ERR", f.split("out/")[1], list(e.path), e.message[:200])
print("errors:", bad, "files ok" if not bad else "")
