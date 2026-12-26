// source: net.if.get · title: Network
var o=JSON.parse(value),cf=o.config||[],rows=[],cs=[],i;var sk=/^(lo|veth|tap|fwbr|fwpr|fwln|docker|br-|virbr|vnet|cali|flannel|cni)/;
for(i=0;i<cf.length;i++){var c=cf[i];if(sk.test(c.name)||c.type==='loopback')continue;var st=c.operational_state,up=st==='up'||(st==='unknown'&&Number(c.carrier)===1),sp=Number(c.speed),col,tx;
if(!up){col=NA;tx='disconnected';}else if(!(sp>0)||sp>=4294967295){col=NA;tx='connected · speed not reported';}else{col=sp>=1000?G:sp>100?Y:sp==100?O:R;tx='connected · '+(sp>=1000?N(sp/1000,sp%1000?1:0)+' Gbps':sp+' Mbps');cs.push(col);}
rows.push([E(c.name)+(c.type==='virtual'?' <span style="opacity:.7;font-weight:400">virtual</span>':''),tx,col,null]);}
var w=WORST(cs);return L('NETWORK · LINK SPEED',rows,w,w===R?'SLOW':w===O?'100 Mbps':w===Y?'MEDIUM':w===G?'OK':'N/A','No network cards');
