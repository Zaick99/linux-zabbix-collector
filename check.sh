#!/bin/sh
set -eu
cd /var/lib/zaick-linux
/usr/bin/python3 -I -c '
import time,json,sys
bad=False
for mode,limit in [("fast",180),("slow",900)]:
 d=json.load(open(mode+".json")); age=int(time.time())-d["epoch"]
 print(mode,"età",age,"s; moduli in errore:",d.get("errors",[]))
 if not 0<=age<limit or d.get("errors"):bad=True
 if mode=="fast":
  print("Salute:",d["health"].get("score","N/D"),d["health"]["summary"]);bad |= not d["health"]["complete"]
  print("Ambiente:",d.get("environment","N/D"))
  a=d.get("access",{})
  print("Accessi falliti:", ("5 min "+str(a.get("recent"))+" · 1 ora "+str(a.get("hour"))+" · 24 ore "+str(a.get("day"))+" · "+str(a.get("last",""))) if a.get("ok") else a.get("last","N/D"))
  for n in d.get("nfs",[]):print("  NFS",n["id"],n.get("read","-"),"B/s lettura,",n.get("write","-"),"B/s scrittura, latenza",n.get("read_ms","-"),"/",n.get("write_ms","-"),"ms")
 for k,v in d.items():
  if isinstance(v,list) and k!="errors":print(" ",k,len(v))
sys.exit(int(bad))'
