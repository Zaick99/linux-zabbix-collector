// sorgente: fast · titolo: Servizi
var d=JSON.parse(value),sv=d.services||[],sd=d.systemd||{},bad=[],i;
for(i=0;i<sv.length;i++)if(sv[i].failed||sv[i].down)bad.push(sv[i].id.replace(/\.service$/,''));
if(nd(sd.failed)&&!sv.length)return K('SERVIZI','N/D','dati non disponibili',null,NA);
var nf=Math.max(bad.length,sd.failed||0);
return nf?K('SERVIZI',nf+(nf==1?' fermo':' fermi'),E(bad.slice(0,4).join(', '))||'controlla la pagina Servizi',null,R,'PROBLEMA'):K('SERVIZI',sv.length+' attivi','tutti i servizi funzionano',null,G,'OK');
