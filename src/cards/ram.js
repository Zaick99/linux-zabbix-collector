// sorgente: meminfo · titolo: RAM in uso
var m={},l=value.split('\n');for(var i=0;i<l.length;i++){var a=l[i].split(/:\s+/);if(a.length==2)m[a[0]]=parseInt(a[1],10)*1024;}
var t=m.MemTotal,av=m.MemAvailable;if(!t||isNaN(av))return K('RAM IN USO','N/D','',null,NA);
var u=t-av,p=100*u/t;return K('RAM IN USO',UT(u,t),N(p,0)+'% occupata · libera '+B(av),p);
