# Zaick Linux: controlli aggiuntivi

`collector.py slow` chiama `extras.collect(config)` ogni 5 minuti come utente `zabbix`. Occorrono Linux e Python ≥ 3.9, senza pacchetti Python aggiuntivi. Copiare `agent/extras.py` accanto a `collector.py` se non è già presente. Non concedere a `zabbix` privilegi, accesso al socket Docker o al gruppo `docker`.

Senza configurazione si raccolgono solo le informazioni locali disponibili di `maintenance` e `security`: nessun controllo di rete e nessuna esecuzione di Docker. Per disattivare tutto impostare `"enable_extras": false` al livello principale. Per disattivare una singola sezione passare `false` al posto del suo oggetto o elenco. Valori non osservabili, file assenti o non validi e sezioni vuote vengono omessi: **dato assente non significa stato sano né valore zero**.

## Configurazione

Integrare la chiave `extras` in `/etc/zaick-linux/config.json` senza sostituire le altre chiavi. Il file deve essere amministrato da root e leggibile, ma non modificabile, da `zabbix`. Gli endpoint sotto sono esempi: tenere soltanto quelli autorizzati. Non sono ammessi comandi, credenziali o URL completi.

```json
{
  "extras": {
    "containers": {"file": "docker.json", "max_age": 900, "allow_stopped": ["job-notturno"]},
    "backups": [
      {"id": "borg-documenti", "file": "borg.json", "max_age": 93600},
      {"id": "pbs-vm", "file": "pbs.json", "max_age": 93600}
    ],
    "checks": [
      {"id": "nome-locale", "kind": "dns", "host": "localhost"},
      {"id": "loopback", "kind": "ping", "host": "127.0.0.1"},
      {"id": "ssh", "kind": "tcp", "host": "127.0.0.1", "port": 22},
      {"id": "app", "kind": "http", "host": "127.0.0.1", "port": 8080, "path": "/ready"},
      {"id": "cert", "kind": "tls", "host": "app.example.org", "port": 443},
      {"id": "web", "kind": "process", "name": "nginx", "min": 1, "max": 32}
    ],
    "maintenance": {"max_age": 86400},
    "security": {"policy": {"max_uid0": 1, "require_mac": true}}
  }
}
```

Gli `id` devono essere stabili e univoci per elenco, da 1 a 128 caratteri in `[-a-zA-Z0-9._:+]`. Il primo ID valido prevale sui duplicati. I nomi Docker devono iniziare con un carattere alfanumerico e non contenere `:` o `+`. Tutti i tempi di validità sono in secondi.

## File di stato

Creare **solo se servono** i file di stato in una directory separata da quella scrivibile dal collector. Come amministratore:

```sh
install -d -o root -g zabbix -m 0750 /var/lib/zaick-linux-status
```

Usare file regolari `root:zabbix` con modalità `0640`. Il produttore fidato scrive un temporaneo nella stessa directory e lo rinomina atomicamente sul file definitivo. Non dare a `zabbix` il permesso di scrittura. Il parametro `file` accetta solo nomi semplici `.json`, non percorsi. Sono scartati link simbolici, file scrivibili dal gruppo o da altri e file oltre 1 MiB. Per Docker, aggiornamenti e firewall `max_age` limita l'età del file in base a `mtime`; con un file scaduto la metrica non viene ripubblicata. Sorvegliare anche l'assenza dei dati se il produttore è indispensabile.

Pubblicare solo contatori e brevi esiti. `detail` è un testo stampabile di massimo 240 caratteri: **non** copiare log, righe di comando, token, repository, nomi cliente o messaggi grezzi. Il modulo non può riconoscere un segreto inserito nel testo.

### Backup: PBS, Borg, Restic, rsync

A fine lavoro, anche in caso di errore, far aggiornare all'hook del programma il file configurato, per esempio `borg.json`:

```json
{"last_good": 1767225600, "duration": 418.5, "size": 104857600, "failures": 1, "ok": 0, "detail": "Ultima copia non riuscita"}
```

`last_good` è il timestamp Unix intero in secondi dell'ultimo successo, non l'istante dell'ultimo tentativo. Mantenerlo invariato in caso di errore. `age` è calcolato a ogni lettura; un file vecchio **non** viene rimosso dalla raccolta backup. Se `age > max_age`, `ok` diventa `0` anche se l'ultimo lavoro era riuscito. Con soglia ma senza data valida non viene confermato `ok=1`. `duration` viene esportata in secondi interi (senza la parte decimale), `size` in byte, `failures` conta gli errori consecutivi, `ok` è l'esito numerico `1`/`0` del lavoro. Omettere le misure ignote. È il produttore a interpretare esiti e avvisi del proprio strumento: il collector non accede al repository e non verifica il ripristino.

### Docker: produttore facoltativo e separato

Con `"containers": {}` il collector legge `docker.json` (validità predefinita 900 s). È possibile fornire uno snapshot esterno in questo formato:

```json
{"containers": [{"id": "api-1", "state": "running", "health": "healthy", "restarts": 2, "cpu": 125.1, "ram": 10485760, "pused": 2.4, "rx": 4000, "tx": 500, "read": 1000, "write": 5000, "oom": 0}]}
```

In alternativa, con Docker locale, `/usr/bin/docker`, `/run/docker.sock` e systemd, installare **come amministratore** il produttore fornito. Dalla radice del progetto, dopo aver creato la directory di stato:

```sh
install -d -o root -g root -m 0755 /usr/local/lib/zaick-linux
install -o root -g root -m 0644 agent/extras.py /usr/local/lib/zaick-linux/extras.py
install -o root -g root -m 0644 agent/zaick-linux-docker.service agent/zaick-linux-docker.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now zaick-linux-docker.timer
systemctl start zaick-linux-docker.service
systemctl status zaick-linux-docker.service --no-pager
```

Il servizio isolato viene eseguito da root ogni 5 minuti. L'accesso al socket equivale a privilegi amministrativi: proteggere script, directory e unità da modifiche. Il produttore usa solo comandi Docker fissi, non legge `config.json`, seleziona i campi con `inspect --format` e non salva variabili d'ambiente, etichette o log. Limite: 1024 container; se l'inventario fallisce il file precedente resta fino alla scadenza. Aggiornare anche questa copia di `extras.py` quando si aggiorna il modulo.

`bad=1` per `unhealthy`, OOM, riavvio o stato diverso da `running`. `allow_stopped` consente solo `exited`, `created` o `paused` per i nomi indicati; non nasconde OOM o riavvii. `health=none` indica assenza di HEALTHCHECK. `oom` indica `State.OOMKilled`, non lo storico degli eventi. `cpu` può superare il 100% su più core. `ram`, rete e I/O sono byte, `pused` è la percentuale di memoria. Le statistiche della CLI sono arrotondate e possono mancare; i contatori cumulativi possono azzerarsi. Un container eliminato scompare: il modulo non dispone di un inventario atteso.

## Controlli espliciti

Ogni voce restituisce `id`, `kind`, una sintesi `state`, `ok` numerico e le sole misure disponibili. Fino a 16 controlli di rete in parallelo, attesa condivisa di 3 s, timeout socket 1,5 s. Un resolver di sistema bloccato può terminare dopo la scadenza senza trattenere il processo del collector. Usare nomi host ASCII o indirizzi IP senza schema, porta incorporata o identificatore di zona. Le porte sono numeri interi da 1 a 65535.

| `kind` | Comportamento |
|---|---|
| `dns` | Risoluzione tramite `getaddrinfo` del sistema, inclusi NSS, cache e `/etc/hosts`. Non interroga un nameserver scelto. |
| `ping` | Richiede `/usr/bin/ping` compatibile con iputils e già utilizzabile da `zabbix`. Tre richieste, `loss` in %, `ms` RTT medio, `jitter` deviazione riportata da ping. `ok` segue il codice di uscita. Se manca un riepilogo interpretabile il controllo viene omesso. |
| `tcp` | Connessione alla `port` indicata, senza autenticazione né dati applicativi. |
| `http` | GET su `path` (default `/`), porta 80, oppure `"https": true` per HTTPS, porta 443. Solo risposte 2xx sono valide. Niente proxy, redirect, query, header personalizzati o lettura del corpo. Percorso semplice fino a 256 caratteri, senza `//` iniziale. Usare endpoint senza effetti collaterali. |
| `tls` | Handshake diretto, porta 443 predefinita. Verifica nome e catena con le CA di sistema, come HTTPS. Solo dopo verifica positiva restituisce `days`, giorni interi alla scadenza. Nessun STARTTLS. |
| `process` | Corrispondenza esatta con `/proc/PID/comm`, non con gli argomenti. Scegliere il nome visibile (normalmente entro 15 byte). `state=count=N`, limiti inclusivi, `min` predefinito 1, `max` facoltativo. Visibilità limitata da namespace e `hidepid`; non distingue gli zombie. |

Per DNS, TCP, HTTP e TLS `ms` misura il tempo trascorso, compresa l'eventuale risoluzione. Errori di connessione o certificato danno `ok=0`; non si esportano i testi ricevuti dall'endpoint.

## Manutenzione e sicurezza

- `maintenance` legge `updates.json` (validità 86400 s), per esempio `{"updates": 12, "security": 3, "reboot": 0, "detail": "Controllo pacchetti completato"}`. Far produrre i conteggi al sistema di gestione pacchetti dopo un controllo riuscito; `security` è il numero di aggiornamenti di sicurezza. Senza `file` esplicito né JSON utilizzabile si tenta il riepilogo inglese riconosciuto in `/var/lib/update-notifier/updates-available`. Non si aggiornano indici né si installano pacchetti.
- `/run/reboot-required` impone `reboot=1`. Su Debian e derivate la sua assenza vale `0` se non c'è un valore esterno. Non dimostra che ogni componente sia aggiornato. `kernel` è la versione più alta tra le immagini `/boot/vmlinuz-*` leggibili per nome, con ordinamento naturale: non necessariamente il kernel avviato o quello scelto al prossimo boot. Varianti e versioni preliminari possono richiedere confronto manuale.
- `security.uid0` conta gli account locali con UID zero in `/etc/passwd`, non gli account remoti. `mac` riporta SELinux enforcing/permissive oppure AppArmor enabled/disabled da sysfs, non la copertura dei profili. `ports` riassume fino a 64 porte TCP in ascolto nel namespace corrente, incluse quelle locali, senza indirizzi o processi. Non include UDP e non misura la raggiungibilità dall'esterno. Se una tabella supera 65536 righe il dato è omesso.
- `firewall.json` (validità 900 s), ad esempio `{"firewall": "active", "detail": "Controllo nftables"}`, deve provenire da una verifica amministrativa affidabile. Valori ammessi: `active`, `inactive`. Non dedurre lo stato da un pacchetto installato; il collector non legge né modifica regole.
- In `security.policy` sono facoltativi `max_uid0`, `require_mac`, `require_firewall` e `allowed_tcp` (elenco di porte consentite, non richieste; `[]` vieta ogni ascolto TCP). `require_mac` richiede SELinux enforcing o AppArmor abilitato. Una violazione certa produce `bad=1`; `bad=0` solo se tutte le condizioni attive sono verificabili e soddisfatte. In assenza di regole attive o con dati insufficienti e nessuna violazione nota `bad` viene omesso.

## Verifica

Dalla radice del progetto:

```sh
python3 -B -m unittest discover -s tests -p test_extras.py -v
systemd-analyze verify agent/zaick-linux-docker.service agent/zaick-linux-docker.timer
```

Le prove usano file temporanei e servizi su loopback, senza interrogare Docker reale. Per le prove facoltative ICMP e TLS servono rispettivamente iputils e il comando `openssl`. Dopo l'installazione verificare come `zabbix` le sezioni in `slow.json` e il campo `errors`; un produttore esterno assente non causa un errore globale.
