// sorgente: slow · titolo: RAID, ZFS e Ceph
var d=JSON.parse(value),s=d.pools||[],rows=[],cs=[],i;
for(i=0;i<s.length;i++){var x=s[i],c=x.ok===0?R:(x.errors>0?O:(nd(x.pused)||NAS?(x.ok===1?G:NA):C(x.pused)));
rows.push([E(x.id),E(x.state||'')+(nd(x.pused)?'':' · '+N(x.pused,0)+'% usato')+(x.errors?' · '+x.errors+' avvisi':''),c,nd(x.pused)?null:x.pused]);cs.push(c);}
return L('RAID, ZFS, CEPH E LVM',rows,WORST(cs),null,'Nessun RAID, ZFS, Ceph o LVM rilevato');
