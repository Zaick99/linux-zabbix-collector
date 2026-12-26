// source: fast · title: Errors in the logs
var d=JSON.parse(value),j=d.journal||{};if(!j.ok)return K('ERRORS IN THE LOGS','Not readable','reinstall with --with-journal',null,NA,'—');
var k=['critical','oom','kernel','storage','hardware','crash','service','error','network','auth'],n=0,i;for(i=0;i<k.length;i++)n+=j[k[i]]||0;
if(!n)return K('ERRORS IN THE LOGS','No errors','last minute · '+(j.total||0)+' messages checked',null,G,'OK');
var c=(j.critical||j.oom||j.storage||j.hardware)?R:O,ls=String(j.lines||'').split('\n').slice(-3),li='';
for(i=0;i<ls.length;i++)if(ls[i])li+='<div style="font-size:12px;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">'+E(ls[i])+'</div>';
return K('ERRORS IN THE LOGS',n+(n==1?' error':' errors'),'last minute',null,c,c==R?'SEVERE':'WARNING').replace(/<\/div>$/,li+'</div>');
