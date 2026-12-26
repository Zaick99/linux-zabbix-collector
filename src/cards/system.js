// source: fast · title: System sheet
var d=JSON.parse(value),t=String(d.table||'').split('\n'),rows=[],i;
for(i=0;i<t.length;i++){var a=t[i].split(/\s{2,}/);var vv=a.slice(1).join(' ');if(/^(Virtualizzazione|Virtualization)$/.test(a[0])&&vv==='none')vv='none · physical machine';if(a.length>=2&&vv!=='')rows.push([E(a[0]),E(vv),NA,null]);}
return L('SYSTEM SHEET',rows,NA,'',"data not available");
