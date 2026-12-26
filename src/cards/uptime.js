// sorgente: system.uptime · titolo: Acceso da
var s=parseInt(value,10);if(isNaN(s))return K('ACCESO DA','N/D','',null,NA);
var d=Math.floor(s/86400),h=Math.floor(s%86400/3600),mi=Math.floor(s%3600/60);
var big=d?(d+(d==1?' giorno ':' giorni ')+h+' h'):(h?h+' h '+mi+' min':mi+' min');
var b=new Date(Date.now()-s*1000);function z(x){return (x<10?'0':'')+x;}
var sub='acceso dal '+z(b.getDate())+'/'+z(b.getMonth()+1)+'/'+b.getFullYear()+' '+z(b.getHours())+':'+z(b.getMinutes());
return s<600?K('ACCESO DA',big,'appena riavviato · '+sub,null,O,'RIAVVIATO'):K('ACCESO DA',big,sub,null,G,'OK');
