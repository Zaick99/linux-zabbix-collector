// sorgente: net.if.get · titolo: Rete
var o=JSON.parse(value),cf=o.config||[],rows=[],cs=[],i;var sk=/^(lo|veth|tap|fwbr|fwpr|fwln|docker|br-|virbr|vnet|cali|flannel|cni)/;
for(i=0;i<cf.length;i++){var c=cf[i];if(sk.test(c.name)||c.type==='loopback')continue;var st=c.operational_state,up=st==='up'||(st==='unknown'&&Number(c.carrier)===1),sp=Number(c.speed),col,tx;
if(!up){col=NA;tx='scollegata';}else if(!(sp>0)||sp>=4294967295){col=NA;tx='collegata · velocità non dichiarata';}else{col=sp>=1000?G:sp>100?Y:sp==100?O:R;tx='collegata · '+(sp>=1000?N(sp/1000,sp%1000?1:0)+' Gbps':sp+' Mbps');cs.push(col);}
rows.push([E(c.name)+(c.type==='virtual'?' <span style="opacity:.55;font-weight:400">virtuale</span>':''),tx,col,null]);}
var w=WORST(cs);return L('RETE · VELOCITÀ COLLEGAMENTO',rows,w,w===R?'LENTA':w===O?'100 Mbps':w===Y?'MEDIA':w===G?'OK':'N/D','Nessuna scheda di rete');
