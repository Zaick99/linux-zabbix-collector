// source: system.uptime · title: Up for
var s=parseInt(value,10);if(isNaN(s))return K('UP FOR','N/A','',null,NA);
var d=Math.floor(s/86400),h=Math.floor(s%86400/3600),mi=Math.floor(s%3600/60);
var big=d?(d+(d==1?' day ':' days ')+h+' h'):(h?h+' h '+mi+' min':mi+' min');
var b=new Date(Date.now()-s*1000);function z(x){return (x<10?'0':'')+x;}
var sub='up since '+b.getFullYear()+'-'+z(b.getMonth()+1)+'-'+z(b.getDate())+' '+z(b.getHours())+':'+z(b.getMinutes());
return s<600?K('UP FOR',big,'just rebooted · '+sub,null,O,'REBOOTED'):K('UP FOR',big,sub,null,G,'OK');
