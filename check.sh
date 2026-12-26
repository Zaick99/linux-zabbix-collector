#!/bin/sh
set -eu
cd /var/lib/zaick-linux
/usr/bin/python3 -I -c '
import time,json,sys
bad=False
for mode,limit in [("fast",180),("slow",900)]:
 d=json.load(open(mode+".json")); age=int(time.time())-d["epoch"]
 print(mode,"age",age,"s; failing modules:",d.get("errors",[]))
 if not 0<=age<limit or d.get("errors"):bad=True
 if mode=="fast":
  print("Health:",d["health"].get("score","N/A"),d["health"]["summary"]);bad |= not d["health"]["complete"]
  print("Environment:",d.get("environment","N/A"))
  a=d.get("access",{})
  print("Failed logins:", ("5 min "+str(a.get("recent"))+" · 1 hour "+str(a.get("hour"))+" · 24 hours "+str(a.get("day"))+" · "+str(a.get("last",""))) if a.get("ok") else a.get("last","N/A"))
  for n in d.get("nfs",[]):print("  NFS",n["id"],n.get("read","-"),"B/s read,",n.get("write","-"),"B/s write, latency",n.get("read_ms","-"),"/",n.get("write_ms","-"),"ms")
 for k,v in d.items():
  if isinstance(v,list) and k!="errors":print(" ",k,len(v))
sys.exit(int(bad))'
