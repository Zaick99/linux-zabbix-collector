// source: system.cpu.util[,idle] · title: CPU in use
var p=100-parseFloat(value);if(isNaN(p))return K('CPU IN USE','N/A','',null,NA);
p=Math.max(0,Math.min(100,p));return K('CPU IN USE',N(p,0)+'%',p>90?'processor at its limit':p>60?'processor very busy':p>40?'processor busy':'processor idle',p);
