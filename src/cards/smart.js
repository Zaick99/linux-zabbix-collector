// source: slow · title: Physical disks
var d=JSON.parse(value),s=d.smart||[],rows=[],cs=[],i;
for(i=0;i<s.length;i++){var x=s[i],b=[],c;if(x.pending>0)b.push(x.pending+' pending sectors');if(x.uncorrectable>0)b.push(x.uncorrectable+' unreadable sectors');
c=x.ok===0||x.uncorrectable>0?R:x.pending>0?O:C(x.temp);var tx=(x.ok===0?'FAILED':b.length?b.join(', '):x.ok===1?'healthy':'health N/A')+(nd(x.temp)?'':' · '+x.temp+' °C')+(nd(x.wear)?'':' · wear '+x.wear+'%');
rows.push([E(x.id)+' <span style="opacity:.7;font-weight:400">'+E(x.model||x.kind||'')+'</span>',tx,c,nd(x.temp)?null:x.temp]);cs.push(c);}
var w=WORST(cs);return L('PHYSICAL DISKS · HEALTH AND TEMPERATURE',rows,w,null,'No SMART data: not visible inside a VM; on a physical host install with --with-hardware');
