// sorgente: fast · titolo: Accessi falliti · dettaglio
var d=JSON.parse(value),a=d.access;
if(!a)return L('ACCESSI FALLITI',[],NA,'N/D','Il collector installato è vecchio: aggiorna zaick-linux per contare gli accessi falliti');
if(!a.ok)return L('ACCESSI FALLITI',[],NA,'N/D',E(a.last||'log non leggibili'));
var n=a.day||0,h=a.hour||0,r5=a.recent||0,c=h>=50?R:h>=10?O:n>0?Y:G;
function col(x,warn,crit){return x>=crit?R:x>=warn?O:x>0?Y:G;}
var rows=[['Ultimi 5 minuti',r5+(r5==1?' tentativo':' tentativi'),col(r5,5,20),null],
['Ultima ora',h+(h==1?' tentativo':' tentativi'),col(h,10,50),null],
['Ultime 24 ore',n+(n==1?' tentativo':' tentativi'),col(n,50,500),null],
['Ultimo tentativo',E(a.last||'—'),n?Y:G,null]];
if(n&&a.top&&a.top!=='—'){var t=String(a.top).split(' · ');for(var i=0;i<t.length;i++)rows.push([i?'':'Da dove arrivano',E(t[i]),NA,null]);}
return L('ACCESSI FALLITI (SSH, CONSOLE, SU/SUDO, WEB PROXMOX)',rows,c,c===R?'ATTACCO?':c===O?'ATTENZIONE':n?'DA VEDERE':'OK','');
