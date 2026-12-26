// sorgente: slow · titolo: Dischi fisici
var d=JSON.parse(value),s=d.smart||[],rows=[],cs=[],i;
for(i=0;i<s.length;i++){var x=s[i],c=x.ok===0?R:C(x.temp),tx=(x.ok===0?'GUASTO':x.ok===1?'sano':'salute N/D')+(nd(x.temp)?'':' · '+x.temp+' °C')+(nd(x.wear)?'':' · usura '+x.wear+'%');
rows.push([E(x.id)+' <span style="opacity:.55;font-weight:400">'+E(x.model||x.kind||'')+'</span>',tx,c,nd(x.temp)?null:x.temp]);cs.push(c);}
var w=WORST(cs);return L('DISCHI FISICI · SALUTE E TEMPERATURA',rows,w,null,'Nessun dato SMART: in una VM non è visibile; su un host fisico installa con --with-hardware');
