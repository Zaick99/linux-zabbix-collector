// sorgente: slow · titolo: Dischi fisici
var d=JSON.parse(value),s=d.smart||[],rows=[],cs=[],i;
for(i=0;i<s.length;i++){var x=s[i],b=[],c;if(x.pending>0)b.push(x.pending+' settori in attesa');if(x.uncorrectable>0)b.push(x.uncorrectable+' settori illeggibili');
c=x.ok===0||x.uncorrectable>0?R:x.pending>0?O:C(x.temp);var tx=(x.ok===0?'GUASTO':b.length?b.join(', '):x.ok===1?'sano':'salute N/D')+(nd(x.temp)?'':' · '+x.temp+' °C')+(nd(x.wear)?'':' · usura '+x.wear+'%');
rows.push([E(x.id)+' <span style="opacity:.55;font-weight:400">'+E(x.model||x.kind||'')+'</span>',tx,c,nd(x.temp)?null:x.temp]);cs.push(c);}
var w=WORST(cs);return L('DISCHI FISICI · SALUTE E TEMPERATURA',rows,w,null,'Nessun dato SMART: in una VM non è visibile; su un host fisico installa con --with-hardware');
