// sorgente: fast · titolo: Accessi falliti
var d=JSON.parse(value),a=d.access;
if(!a)return K('ACCESSI FALLITI','N/D','aggiorna il collector zaick-linux',null,NA,'—');
if(!a.ok)return K('ACCESSI FALLITI','Non leggibili',E(a.last||'log non leggibili'),null,NA,'—');
var n=a.day||0,h=a.hour||0,c=h>=50?R:h>=10?O:n>0?Y:G;
var big=n?(n==1?'1 tentativo':n+' tentativi'):'Nessuno';
var sub=n?('ultime 24 ore · '+h+' nell\'ultima ora'):'nessun accesso sbagliato nelle ultime 24 ore';
return K('ACCESSI FALLITI · 24 ORE',big,sub,null,c,c===R?'ATTACCO?':c===O?'ATTENZIONE':n?'DA VEDERE':'OK');
