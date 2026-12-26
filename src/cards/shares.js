// sorgente: fast · titolo: Cartelle condivise (NFS)
var d=JSON.parse(value),s=d.shares||[],rows=[],cs=[],i;
for(i=0;i<s.length;i++){var x=s[i],c=x.ok===0?R:nd(x.pused)?NA:x.pused>=90?R:x.pused>=80?O:G;
rows.push([E(x.id)+' <span style="opacity:.55;font-weight:400">'+E(x.folders||'')+'</span>',x.ok===0?'manca '+E(x.missing||''):nd(x.pused)?'spazio non leggibile':UT(x.used,x.total)+' · '+N(x.pused,0)+'%',c,nd(x.pused)?null:x.pused]);cs.push(c);}
rows.sort(function(m,n){return n[3]-m[3];});return L('CARTELLE CONDIVISE (NFS)',rows.slice(0,8),WORST(cs),null,'Nessuna cartella esportata: controlla /etc/exports');
