// source: fast · title: Failed logins
var d=JSON.parse(value),a=d.access;
if(!a)return K('FAILED LOGINS','N/A','update the zaick-linux collector',null,NA,'—');
if(!a.ok)return K('FAILED LOGINS','Not readable',E(a.last||'logs not readable'),null,NA,'—');
var n=a.day||0,h=a.hour||0,c=h>=50?R:h>=10?O:n>0?Y:G;
var big=n?(n==1?'1 attempt':n+' attempts'):'None';
var sub=n?('last 24 hours · '+h+' in the last hour'):'no wrong logins in the last 24 hours';
return K('FAILED LOGINS · 24 HOURS',big,sub,null,c,c===R?'ATTACK?':c===O?'WARNING':n?'CHECK':'OK');
