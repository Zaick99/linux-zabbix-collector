// source: fast · title: Services
var d=JSON.parse(value),sv=d.services||[],sd=d.systemd||{},bad=[],i;
for(i=0;i<sv.length;i++)if(sv[i].failed||sv[i].down)bad.push(sv[i].id.replace(/\.service$/,''));
if(nd(sd.failed)&&!sv.length)return K('SERVICES','N/A','data not available',null,NA);
var nf=Math.max(bad.length,sd.failed||0);
return nf?K('SERVICES',nf+' down',E(bad.slice(0,4).join(', '))||'check the Services page',null,R,'PROBLEM'):K('SERVICES',sv.length+' running','all services are working',null,G,'OK');
