// sorgente: meminfo · titolo: Swap in uso
var m={},l=value.split('\n');for(var i=0;i<l.length;i++){var a=l[i].split(/:\s+/);if(a.length==2)m[a[0]]=parseInt(a[1],10)*1024;}
var t=m.SwapTotal,f=m.SwapFree;if(!t)return K('SWAP','Non configurata','memoria di scambio assente',null,NA,'—');
var u=t-f,p=100*u/t;return K('SWAP IN USO',UT(u,t),N(p,0)+'% occupata',p);
