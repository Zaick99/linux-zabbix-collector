// sorgente: fast · titolo: Scheda tecnica
var d=JSON.parse(value),t=String(d.table||'').split('\n'),rows=[],i;
for(i=0;i<t.length;i++){var a=t[i].split(/\s{2,}/);var vv=a.slice(1).join(' ');if(a[0]==='Virtualizzazione'&&vv==='none')vv='nessuna · macchina fisica';if(a.length>=2&&vv!=='')rows.push([E(a[0]),E(vv),NA,null]);}
return L('SCHEDA TECNICA',rows,'475569','',"dati non disponibili");
