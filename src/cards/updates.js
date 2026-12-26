// sorgente: slow · titolo: Aggiornamenti
var d=JSON.parse(value),m=d.maintenance||{};if(nd(m.updates)&&!m.reboot)return K('AGGIORNAMENTI','N/D','dati non disponibili',null,NA);
var det=String(m.detail||''),why=det.indexOf('Riavvio consigliato')>=0?det.split('Riavvio consigliato · ')[1]:'';
if(m.reboot)return K('AGGIORNAMENTI','Da riavviare',E(why||'aggiornamenti installati in attesa di riavvio'),null,O,'RIAVVIO');
if(m.security)return K('AGGIORNAMENTI',m.security+' di sicurezza','da installare (totale '+m.updates+')',null,O,'DA FARE');
if(m.updates)return K('AGGIORNAMENTI',m.updates+' da installare','nessuno di sicurezza',null,Y,'DA FARE');
return K('AGGIORNAMENTI','Tutto aggiornato','nessun pacchetto da installare',null,G,'OK');
