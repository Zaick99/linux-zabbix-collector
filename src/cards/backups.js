// sorgente: slow · titolo: Backup
var d=JSON.parse(value),s=d.backups||[],rows=[],cs=[],i;
for(i=0;i<s.length;i++){var x=s[i],old=!nd(x.age)&&x.age>259200,c=x.ok===0?R:old?O:G;
rows.push([E(x.id),x.ok===0?('FALLITO'+(x.detail?' · '+E(String(x.detail).replace(/^Ultimo backup fallito: /,'')):'')):('riuscito'+(nd(x.age)?'':' · '+AGO(x.age))),c,null]);cs.push(c);}
return L('BACKUP',rows,WORST(cs),null,'Nessun backup rilevato (vzdump di Proxmox o file di stato)');
