// sorgente: fast · titolo: Temperatura CPU
var d=JSON.parse(value),t=d.cpu_temp;if(nd(t)){var env=String(d.environment||'');return K('TEMPERATURA CPU','N/D',/^(VM|Container)/.test(env)?'macchina virtuale: si legge sull\'host':'sensore non disponibile',null,NA,'—');}
return K('TEMPERATURA CPU',N(t,0)+' °C',t>90?'troppo calda!':t>60?'calda':t>40?'tiepida':'fresca',t);
