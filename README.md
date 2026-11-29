# Cherubini META – Home Assistant

Integrazione **locale** (no cloud) per il gateway **Cherubini METAHome**: controlla le
tapparelle radio 433 MHz (`CC_CH_433_TAPPARELLA`) e i relè Z-Wave on/off
(`COMMAND_CLASS_SWITCH_BINARY`) parlando direttamente con l'API HTTP locale del gateway.

## Funzionalità
- **Config flow**: basta IP del gateway + username + password.
- **Auto-discovery** di tutte le tapparelle dal gateway.
- Entità `cover` per ogni tapparella: **apri / chiudi / stop** + **posizione/stato**
  (0 = chiusa, 100 = aperta, sconosciuta se mai operata).
- Entità `button` "Livello predefinito" per ogni tapparella (comando *preferred position*).
- Entità `switch` per ogni relè Z-Wave on/off (es. META A510088 dry contact ZRX).
- 100% locale, polling dello stato dal gateway.

## Installazione (HACS)
1. HACS → Integrazioni → menu ⋮ → *Repository personalizzati* → aggiungi questo repo (categoria *Integration*).
2. Installa "Cherubini META", riavvia Home Assistant.
3. Impostazioni → Dispositivi e servizi → *Aggiungi integrazione* → "Cherubini META".
4. Inserisci IP gateway, username e password (consigliata un'utenza dedicata).

## Relè Z-Wave (switch)
Ogni interfaccia `COMMAND_CLASS_SWITCH_BINARY` del gateway diventa un'entità `switch`
(nome = nome dell'endpoint nell'app, stato dal gateway: 0 = spento, >0 = acceso).
Accendi/spegni usa lo stesso comando dell'app (`/api/zCmd/ZWCmd`, `zwif_switch`,
valore 255/0). Dopo il comando lo stato è aggiornato subito in modo ottimistico e
riletto dal gateway un paio di secondi dopo.

**Cancello / impulso**: se nell'app il relè è configurato per tornare spento da solo
(es. dopo 1 s), basta `switch.turn_on` per dare l'impulso; lo stato tornerà "spento"
al refresh successivo.

Gli altri tipi Z-Wave (dimmer, sensori, ...) non sono ancora gestiti: con il logger
`custom_components.cherubini_meta` a `debug` l'integrazione elenca all'avvio i
dispositivi non gestiti, utili per aprire una issue.

## Note
- Il gateway tiene **una sola sessione per utente**: usa un account dedicato per HA per non sloggare l'app sul telefono.
- Le tapparelle radio non hanno feedback di posizione assoluto: lo stato riflette il livello stimato dal gateway.

## Logo nell'interfaccia HA
Per mostrare il logo Cherubini in Impostazioni → Dispositivi e servizi serve un PR al repo
[home-assistant/brands](https://github.com/home-assistant/brands) con `icon.png`/`logo.png` sotto `custom_integrations/cherubini_meta/`.
