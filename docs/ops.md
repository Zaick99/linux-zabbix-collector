# Processi, servizi e journal: raccolta locale

`agent/ops.py` espone `collect(config)`. Il collettore `fast` gli passa l'intero oggetto JSON di `/etc/zaick-linux/config.json` ogni 60 secondi. Richiede Linux e Python ≥ 3.9, senza pacchetti Python aggiuntivi. Non avvia o modifica servizi, non usa `sudo` e non esegue comandi indicati nella configurazione.

## Configurazione

Esempio da integrare nel file esistente:

```json
{
  "ops": {
    "critical_services": ["nginx.service", "mariadb.service"],
    "journal_messages": true,
    "syslog_fallback": false,
    "state_dir": "/var/lib/zaick-linux"
  }
}
```

- **Sostituire i nomi di esempio** con gli `Id` reali dei demoni che devono restare in esecuzione. Per controllare l'ID canonico: `systemctl show --property=Id nginx.service`. Niente alias, glob o unità a esecuzione singola. L'elenco predefinito è vuoto: nessun servizio è obbligatorio per impostazione predefinita.
- Eseguire come `zabbix`. La directory di stato deve già esistere, essere privata, scrivibile e indicata da un percorso assoluto. Usare una sola istanza per directory. Per prove isolate specificare `ops.state_dir`, senza toccare lo stato di produzione.
- La lettura del journal di sistema è facoltativa. Il gruppo `systemd-journal`, se previsto dalla distribuzione, dà un accesso ampio ai log: valutarne l'impatto prima di concederlo. Il modulo non cambia permessi o gruppi. Senza accesso, `journal.ok=0` salvo disponibilità del ripiego esplicitamente abilitato.

## Come interpretare il risultato

Le misure non disponibili sono **omesse**, non impostate a zero. Il modulo esegue due interrogazioni di `systemctl show` e una di `journalctl`, con timeout di 4 s ciascuna e senza shell. Se una fonte fallisce, le altre restano utilizzabili.

### `services` e `systemd`

La scoperta considera i servizi caricati, le unità `.mount` e `.timer` fallite e i servizi obbligatori. Esclude gli `.scope` e, salvo guasti o richiesta esplicita, i servizi inattivi, `oneshot` o già terminati (`exited`). Gli `id` per la scoperta Zabbix includono il suffisso, sono lunghi al massimo 255 caratteri e ammettono solo lettere ASCII, cifre e `_@:.+-`. I nomi con escape, spazi o altri caratteri vengono ignorati, non riscritti.

| Campo per unità | Significato |
| --- | --- |
| `active`, `sub`, `enabled` | `ActiveState`, `SubState` e `UnitFileState` testuali. `enabled` non indica che il demone sia in esecuzione. |
| `critical`, `down` | `critical=1` se il servizio è obbligatorio. `down=1` solo se è obbligatorio e non in esecuzione; un normale reload non è un fermo. Se manca dopo una scoperta riuscita, compare con `active=not-found`. Un errore del comando non simula un fermo. |
| `failed`, `stuck` | `failed=1` nello stato `failed`; `stuck=1` durante `activating` o `deactivating`. Una singola transizione non prova un blocco: valutare la persistenza su più campioni. |
| `ram`, `cpu`, `restarts` | `MemoryCurrent` in byte, percentuale media ricavata da `CPUUsageNSec` e contatore `NRestarts` dei riavvii automatici. Dipendono dalla contabilizzazione disponibile. |

`systemd.state` è lo stato del gestore; `failed` è `NFailedUnits` (anche unità non scoperte) o, se non disponibile, il numero di guasti visibili. `down` conta gli obbligatori non in esecuzione. **`systemd.restarts` è la somma degli incrementi** rispetto al ciclo precedente, non il totale storico. Sono esclusi contatori azzerati, unità nuove e contatori non confrontabili. Se mancano tutti i confronti, la chiave è assente.

### `process`

Il modulo legge `/proc/<pid>/stat` e, se consentito, `/proc/<pid>/io`. `total` conta i processi visibili, `threads` somma i thread. Gli stati sono `running` (R), `blocked` (D), `sleeping` (S/I), `stopped` (T/t) e `zombie` (Z). Processi brevi, permessi, `hidepid` e namespace possono limitare la visibilità.

Le classifiche multiriga riportano al massimo dieci voci, nel formato `comm (PID) valore`. Il nome è ripulito e limitato; può essere troncato o scelto dal processo. Non vengono letti argomenti o variabili d'ambiente.

- `top_ram`: RSS in byte; `top_threads`: numero di thread.
- `top_cpu`: incremento del tempo utente e kernel diviso per il tempo monotono trascorso. Anche per i servizi, 100% equivale a un core; sono possibili valori superiori.
- `top_read`, `top_write`: byte/s letti e scritti su disco. Come `zabbix` `/proc/PID/io` degli altri utenti non è leggibile: in quel caso si usano i contatori `io.stat` dei servizi systemd (cgroup v2, richiede `DefaultIOAccounting=yes`); se mancano anche quelli il campo dice N/D invece di mostrare zero. L'I/O verso NFS non è I/O su disco locale: vedi le metriche NFS.

I delta richiedono due letture valide nello stesso avvio. Per i processi devono coincidere PID e istante d'avvio del processo. Un riavvio, il riuso del PID o la diminuzione di un contatore non generano picchi artificiali.

### `journal`: privacy e limiti

`ok=1` indica una fonte leggibile e uno stato salvato. `total` conta tutti i nuovi record validi del ciclo, non solo quelli selezionati. `critical` conta le priorità 0–2 e può sovrapporsi a una categoria. Le categorie sono mutuamente esclusive, in ordine di precedenza: `oom`, `hardware`, `storage`, `auth`, `crash`, `service`, `network`, `kernel`. Anche gli avvisi del kernel con priorità 0–4 non classificati altrove rientrano in `kernel`. Il riconoscimento si basa su espressioni note, prevalentemente inglesi: messaggi localizzati, binari, troncati o insoliti possono sfuggire, e sono possibili falsi positivi.

- `summary` riepiloga il ciclo. `lines` **manca se non ci sono nuovi eventi selezionati**. Altrimenti riporta al massimo gli ultimi 20, con ora UTC e categoria, ad esempio `2023-11-14T22:15:00Z [auth]`.
- La classificazione analizza localmente al massimo 4096 caratteri di ogni messaggio. Con `journal_messages: true` (predefinito) il registro mostra ora, categoria e testo del messaggio ripulito: caratteri di controllo rimossi, valori dopo `password`, `token`, `secret`, `key` e simili sostituiti da `***`, sequenze lunghe tipo chiave eliminate, massimo 180 caratteri. Il testo può contenere nomi utente, unità e indirizzi IP: limita l'accesso alla dashboard. Con `false` restano solo ora e categoria. Oltre agli schemi noti (OOM, disco, accessi, crash, servizi, rete, kernel) vengono riportati tutti i messaggi di priorità *err* o superiore come «Errore».
- Al primo ciclo si considerano gli ultimi 60 s fra gli ultimi 500 record. Poi si riparte dal cursore incluso, si scarta la voce già vista e si elaborano al massimo 500 nuovi record per ciclo. Anche le voci non selezionate fanno avanzare il cursore. Un flusso superiore al limite crea arretrato; la rotazione può eliminare eventi non ancora letti. Un journal vuoto senza alcun cursore leggibile è segnalato come non disponibile.
- Se `syslog_fallback: true` e il journal non è disponibile, si usa il primo file regolare leggibile tra `/var/log/syslog` e `/var/log/messages`, senza seguire link simbolici. Al primo accesso si parte dalla fine. Poi si leggono al massimo 256 KiB e 500 righe per ciclo. Si rilevano cambi di inode e troncamenti visibili. Il timestamp ISO con fuso, se presente, viene convertito in UTC; altrimenti si usa l'ora di raccolta. `critical` è omesso perché il formato testuale non garantisce la priorità. Righe eccezionalmente lunghe, rotazioni e cambi di fonte possono causare perdite o duplicazioni.

## Stato e verifica

`ops.json` viene sostituito atomicamente con permessi `0600`. Contiene solo i riferimenti per il campionamento, gli identificatori con i contatori e il cursore o la posizione di lettura. Non contiene messaggi di log, nomi `comm` o righe di comando. Se lo stato manca o è illeggibile si riparte come al primo campione, con possibile ripetizione di eventi recenti. Se non è possibile salvarlo, il modulo non pubblica eventi e restituisce `journal.ok=0` con la causa in `summary`.

Dalla radice del progetto, per le prove offline con dati sintetici e directory temporanee:

```sh
python3 -B -m unittest discover -s tests -p test_ops.py -v
```

Per verificare le autorizzazioni reali senza modificare lo stato del timer, eseguire come utente del collettore, dalla radice del progetto:

```sh
python3 -B -c 'from agent.ops import collect
from tempfile import TemporaryDirectory
with TemporaryDirectory() as d:
    for _ in range(2):
        x = collect({"ops": {"state_dir": d}})
        print(x["systemd"], x["process"].get("total"), x["journal"]["ok"], x["journal"]["summary"])'
```

## Accessi falliti

Il collector conta i **tentativi** di accesso falliti, non le righe di log: un tentativo SSH scrive 2–3 righe
(`Failed password`, `pam_unix(...): authentication failure`, `Invalid user`) che vengono raggruppate per processo.
Sono riconosciuti SSH, console (`FAILED LOGIN`), `su`, `sudo` (`N incorrect password attempts`) e l'interfaccia web di Proxmox (`pvedaemon`).

I conteggi sono finestre mobili salvate in `ops.json` (minuto per minuto, 24 ore): `access.recent` (5 minuti), `access.hour`, `access.day`.
Così il valore non torna a 0 al ciclo seguente e non si perde se Zabbix salta una lettura. Con `journal_messages=true`
si vedono anche l'ultimo tentativo e le origini principali (utente, indirizzo, servizio); con `false` restano solo i numeri.

L'allarme «Sicurezza: accessi falliti ripetuti» scatta quando i tentativi in 5 minuti raggiungono `{$ZAICK.AUTH.MAX}`
(Enterprise 8, Homelab 25) e si chiude dopo un'ora sotto soglia. Nell'indice di salute, 10 o più tentativi nell'ultima ora
abbassano Sicurezza a 60 (100 o più: 30).
