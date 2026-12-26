// source: meminfo · title: Swap in use
var m={},l=value.split('\n');for(var i=0;i<l.length;i++){var a=l[i].split(/:\s+/);if(a.length==2)m[a[0]]=parseInt(a[1],10)*1024;}
var t=m.SwapTotal,f=m.SwapFree;if(!t)return K('SWAP','Not configured','no swap space',null,NA,'—');
var u=t-f,p=100*u/t;return K('SWAP IN USE',UT(u,t),N(p,0)+'% used',p);
