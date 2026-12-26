// sorgente: fast · titolo: Errori nei log
var d=JSON.parse(value),j=d.journal||{};if(!j.ok)return K('ERRORI NEI LOG','Non leggibili','reinstalla con --with-journal',null,NA,'—');
var k=['critical','oom','kernel','storage','hardware','crash','service','error','network','auth'],n=0,i;for(i=0;i<k.length;i++)n+=j[k[i]]||0;
if(!n)return K('ERRORI NEI LOG','Nessun errore','ultimo minuto · '+(j.total||0)+' messaggi controllati',null,G,'OK');
var c=(j.critical||j.oom||j.storage||j.hardware)?R:O,ls=String(j.lines||'').split('\n').slice(-3),li='';
for(i=0;i<ls.length;i++)if(ls[i])li+='<div style="font-size:12px;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">'+E(ls[i])+'</div>';
return K('ERRORI NEI LOG',n+(n==1?' errore':' errori'),'ultimo minuto',null,c,c==R?'GRAVE':'ATTENZIONE').replace(/<\/div>$/,li+'</div>');
