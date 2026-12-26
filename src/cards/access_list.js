// source: fast · title: Failed logins · details
var d=JSON.parse(value),a=d.access;
if(!a)return L('FAILED LOGINS',[],NA,'N/A','The installed collector is old: update zaick-linux to count failed logins');
if(!a.ok)return L('FAILED LOGINS',[],NA,'N/A',E(a.last||'logs not readable'));
var n=a.day||0,h=a.hour||0,r5=a.recent||0,c=h>=50?R:h>=10?O:n>0?Y:G;
function col(x,warn,crit){return x>=crit?R:x>=warn?O:x>0?Y:G;}
var rows=[['Last 5 minutes',r5+(r5==1?' attempt':' attempts'),col(r5,5,20),null],
['Last hour',h+(h==1?' attempt':' attempts'),col(h,10,50),null],
['Last 24 hours',n+(n==1?' attempt':' attempts'),col(n,50,500),null],
['Last attempt',E(a.last||'—'),n?Y:G,null]];
if(n&&a.top&&a.top!=='—'){var t=String(a.top).split(' · ');for(var i=0;i<t.length;i++)rows.push([i?'':'Where they come from',E(t[i]),NA,null]);}
return L('FAILED LOGINS (SSH, CONSOLE, SU/SUDO, PROXMOX WEB)',rows,c,c===R?'ATTACK?':c===O?'WARNING':n?'CHECK':'OK','');
