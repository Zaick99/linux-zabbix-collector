// source: slow · title: Backups
var d=JSON.parse(value),s=d.backups||[],rows=[],cs=[],i;
for(i=0;i<s.length;i++){var x=s[i],old=!nd(x.age)&&x.age>259200,c=x.ok===0?R:old?O:G;
rows.push([E(x.id),x.ok===0?('FAILED'+(x.detail?' · '+E(String(x.detail).replace(/^(Ultimo backup fallito|Last backup failed): /,'')):'')):('succeeded'+(nd(x.age)?'':' · '+AGO(x.age))),c,null]);cs.push(c);}
return L('BACKUPS',rows,WORST(cs),null,'No backups detected (Proxmox vzdump or status files)');
