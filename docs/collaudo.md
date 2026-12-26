# Collaudo · Zaick Linux 1.0.0

Ambiente isolato: Debian Linux, PostgreSQL 15, frontend e Server Zabbix 8.0, Agent 2 8.0.0 passivo. Non è stato eseguito alcun accesso al server o alle macchine di destinazione.

## Esito

- Entrambi i file sono stati importati e reimportati con il servizio `configuration.import` del frontend PHP, nello stesso database con il template Linux originale presente. Un host di prova per profilo, collegati alla stessa VM Linux di laboratorio.
- Lettura dal database: una dashboard per profilo, 16 pagine e 184 widget ciascuna. Zabbix ha validato la configurazione dei 368 widget mediante i moduli del frontend nella modalità di visualizzazione (`validate()`): nessun errore. Verificati anche griglia e riferimenti. Non è un confronto visivo pixel per pixel.
- Per profilo: 152 item statici, 11 regole di discovery, 114 prototipi item, 12 grafici e 20 prototipi di grafico. Alcuni item sono intermedi senza storico. Gli item effettivi cambiano col numero di dischi, interfacce e servizi.
- Due raccolte a privilegi ridotti: senza accesso al journal il punteggio risulta N/D; con gruppo supplementare journal e campioni sufficienti diventa disponibile. Registrati su entrambi gli host dati CPU, RAM, filesystem, inode, attività disco, PSI, processi, inventario, stato systemd e journal, GPU virtuale e salute. Rilevati 10 servizi sulla VM. I valori inizialmente mancanti per tassi e proiezioni sono stati ricontrollati dopo i primi campioni richiedendo una nuova esecuzione dei calcolati. All'ultima lettura, nessun item in stato non supportato sui due host. Questo non prova che i dati opzionali siano presenti: le misure non esposte sono scartate.
- Verificati rigenerazione dei template, suite Python, sintassi shell e unità con `systemd-analyze verify`. Lo script di installazione non è stato eseguito su macchine di produzione. I timer sono stati verificati staticamente e i comandi dei collector sono stati eseguiti direttamente in laboratorio.

## Limiti della prova

Nessun disco SMART fisico, pool avanzato o Docker reale nella VM. I relativi parser hanno test con dati di prova; nessun risultato di prova è distribuito come telemetria reale. Non sono stati provocati esaurimento RAM, guasti dischi o saturazione prolungata. La regola Homelab è verificata nella configurazione, non con un carico distruttivo. Non sono state attese 48 ore: la finestra è configurata, i grafici si popolano dal momento della raccolta. Le azioni e le notifiche esterne non sono oggetto del pacchetto.
