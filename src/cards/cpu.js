// sorgente: system.cpu.util[,idle] · titolo: CPU in uso
var p=100-parseFloat(value);if(isNaN(p))return K('CPU IN USO','N/D','',null,NA);
p=Math.max(0,Math.min(100,p));return K('CPU IN USO',N(p,0)+'%',p>90?'processore al limite':p>60?'processore molto occupato':p>40?'processore occupato':'processore tranquillo',p);
