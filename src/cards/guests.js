// sorgente: slow · titolo: Container e VM
var d=JSON.parse(value),s=d.containers||[],rows=[],cs=[],i;
for(i=0;i<s.length;i++){var x=s[i],run=x.state==='running',c=x.bad?R:run?C(x.cpu):NA;
rows.push([E(x.id),run?('acceso'+(nd(x.cpu)?'':' · CPU '+N(x.cpu,0)+'%')+(nd(x.ram)?'':' · RAM '+B(x.ram))):(x.bad?'PROBLEMA · '+E(x.state):'spento'),c,null]);if(run||x.bad)cs.push(c);}
return L('CONTAINER E MACCHINE VIRTUALI',rows,WORST(cs),null,'Nessun container o VM su questa macchina');
