"""Titan arum claim-scope correction: backup-first, read-only by default."""
import os,json,re,html
from pathlib import Path
import requests
from bs4 import BeautifulSoup
SITE=(os.getenv("WP_SITE_URL") or "https://taxonguru.com").rstrip("/")
OUT=Path("audit_output/titan_claim_en");OUT.mkdir(parents=True,exist_ok=True)
S=requests.Session()
S.headers["User-Agent"]="TaxonGuruClaimCorrection/2026-11-23"
APPLY=os.getenv("TITAN_CLAIM_APPLY","false").lower()=="true"
EXPECTED={}
OLD="These tissue culture methods allow botanists to propagate healthy specimens without removing remaining vulnerable plants from their native habitat, offering a vital safety net for species preservation"
NEW="These studies investigate tissue culture as a possible tool for ex situ conservation; successful laboratory propagation does not by itself establish genetic diversity, successful reintroduction or recovery of wild populations"
def wp(pid,method="GET",**kw):
 r=S.request(method,f"{SITE}/wp-json/wp/v2/posts/{pid}",timeout=60,**kw);r.raise_for_status();return r.json()
def refs(raw):
 return re.findall(r'<li\s+id=["\']ref-(\d+)["\']',raw,re.I)
def imgs(raw):
 return re.findall(r'<img\b[^>]*>',raw,re.I)
def main():
 global EXPECTED
 if not os.getenv("WP_USER") or not os.getenv("WP_APP_PASSWORD"):
  raise RuntimeError("Missing WordPress credentials in workflow environment")
 S.auth=(os.environ["WP_USER"],os.environ["WP_APP_PASSWORD"])
 EXPECTED=json.loads(os.getenv("TITAN_EXPECTED","{}"))
 q=S.get(f"{SITE}/wp-json/wp/v2/posts",params={"slug":"understanding-amorphophallus-titanum-titan-arum","context":"edit","status":"publish"},timeout=60)
 q.raise_for_status(); matches=q.json()
 if len(matches)!=1:raise RuntimeError("English Titan slug not unique")
 pid=matches[0]["id"]
 p=wp(pid,params={"context":"edit"})
 if p["slug"]!="understanding-amorphophallus-titanum-titan-arum":raise RuntimeError("slug mismatch")
 print("TITAN_EN_ID="+str(pid),flush=True)
 raw=p.get("content",{}).get("raw")
 if p.get("status")!="publish" or not raw:raise RuntimeError("English Titan post not editable published raw")
 (OUT/"original_en.json").write_text(json.dumps(p,ensure_ascii=False,indent=2))
 if raw.count(OLD)!=1:
  candidates=[str(t) for t in BeautifulSoup(raw,"html.parser").find_all("p") if "tissue culture" in t.get_text().lower()]
  (OUT/"claim_candidates.json").write_text(json.dumps(candidates,ensure_ascii=False,indent=2))
  raise RuntimeError(f"exact English claim not unique: {raw.count(OLD)}")
 if not all(x in raw for x in ('ref-4','ref-5')):raise RuntimeError("source anchors changed")
 if not all(x in raw for x in ("10.29244/jhi.15.3.133-139","10.17660/actahortic.1988.226.5")):
  raise RuntimeError("primary research links changed")
 changed=raw.replace(OLD,NEW,1)
 if refs(raw)!=refs(changed) or imgs(raw)!=imgs(changed):raise RuntimeError("refs/images changed")
 if re.findall(r'<h[1-6]\b',raw,re.I)!=re.findall(r'<h[1-6]\b',changed,re.I):raise RuntimeError("headings changed")
 (OUT/"proposed_en.html").write_text(changed)
 preview={"result":"PREVIEW_OK","apply":APPLY,"id":pid,"modified":p["modified"],"slug":p["slug"],"status":p["status"],"old_count":1,"refs":len(refs(raw)),"images":len(imgs(raw))}
 (OUT/"preview.json").write_text(json.dumps(preview,ensure_ascii=False,indent=2))
 print("TITAN_PREVIEW="+json.dumps(preview,ensure_ascii=False),flush=True)
 if APPLY:
  if pid!=864 or EXPECTED!={"864":"2026-11-11T10:20:45"} or p["modified"]!=EXPECTED[str(pid)] or len(refs(raw))!=9 or len(imgs(raw))!=2:
   raise RuntimeError("Reviewed preview identity or baseline mismatch")
  latest=wp(pid,params={"context":"edit"})
  if latest["modified"]!=p["modified"] or latest["content"]["raw"]!=raw or latest["status"]!=p["status"] or latest["slug"]!=p["slug"]:
   raise RuntimeError("Concurrent change detected")
  wp(pid,method="POST",json={"content":changed})
  after=wp(pid,params={"context":"edit"})
  if after["content"]["raw"]!=changed or after["status"]!=p["status"] or after["slug"]!=p["slug"]:
   raise RuntimeError("Write attempted; authenticated verification failed")
  public=requests.get(p["link"],params={"verify_revision":after["modified"]},timeout=60)
  public_text=BeautifulSoup(public.text,"html.parser").get_text(" ",strip=True)
  if public.status_code!=200 or NEW not in public_text or OLD in public_text:
   raise RuntimeError("Write attempted; public verification failed")
  result={"result":"LIVE_UPDATED_AND_VERIFIED","id":pid,"before":p["modified"],"after":after["modified"],"refs":len(refs(after["content"]["raw"])),"images":len(imgs(after["content"]["raw"])),"status":after["status"],"slug":after["slug"],"http":public.status_code}
  (OUT/"result.json").write_text(json.dumps(result,indent=2))
  print(json.dumps(result),flush=True)
 return
if __name__=="__main__":
 try:
  main()
 except Exception as exc:
  # Preserve a non-secret failure reason in the artifact for diagnosing
  # authentication or exact-match failures; never retry a write.
  message=str(exc)
  if any(token in message.lower() for token in ("password", "authorization", "token", "secret")):
   message="redacted authentication or secret-related error"
  failure={"result":"FAILED_CHECK_WRITE_STATUS","error_type":type(exc).__name__,"reason":message[:500]}
  (OUT/"failure.json").write_text(json.dumps(failure,ensure_ascii=False,indent=2))
  print("TITAN_BLOCKED="+json.dumps(failure,ensure_ascii=False),flush=True)
  raise SystemExit(1)

