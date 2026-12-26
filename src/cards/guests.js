// source: slow · title: Containers and VMs
var d=JSON.parse(value),s=d.containers||[],rows=[],cs=[],i;
for(i=0;i<s.length;i++){var x=s[i],run=x.state==='running',c=x.bad?R:run?C(x.cpu):NA;
rows.push([E(x.id),run?('running'+(nd(x.cpu)?'':' · CPU '+N(x.cpu,0)+'%')+(nd(x.ram)?'':' · RAM '+B(x.ram))):(x.bad?'PROBLEM · '+E(x.state):'stopped'),c,null]);if(run||x.bad)cs.push(c);}
return L('CONTAINERS AND VIRTUAL MACHINES',rows,WORST(cs),null,'No containers or VMs on this machine');
