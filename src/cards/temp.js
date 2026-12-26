// source: fast · title: CPU temperature
var d=JSON.parse(value),t=d.cpu_temp;if(nd(t)){var env=String(d.environment||'');return K('CPU TEMPERATURE','N/A',/^(VM|Container)/.test(env)?'virtual machine: read it on the host':'sensor not available',null,NA,'—');}
return K('CPU TEMPERATURE',N(t,0)+' °C',t>90?'too hot!':t>60?'hot':t>40?'warm':'cool',t);
