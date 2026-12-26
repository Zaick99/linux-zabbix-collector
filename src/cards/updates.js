// source: slow · title: Updates
var d=JSON.parse(value),m=d.maintenance||{};if(nd(m.updates)&&!m.reboot)return K('UPDATES','N/A','data not available',null,NA);
var det=String(m.detail||''),rb=det.match(/(?:Riavvio consigliato|Reboot recommended) · (.*)$/),why=rb?rb[1]:'';
if(m.reboot)return K('UPDATES','Reboot needed',E(why||'updates installed, waiting for a reboot'),null,O,'REBOOT');
if(m.security)return K('UPDATES',m.security+' security','to install (total '+m.updates+')',null,O,'TO DO');
if(m.updates)return K('UPDATES',m.updates+' to install','none for security',null,Y,'TO DO');
return K('UPDATES','Up to date','no packages to install',null,G,'OK');
