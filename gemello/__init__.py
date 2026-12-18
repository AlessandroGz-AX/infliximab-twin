"""
Gemello digitale dell'infliximab - prototipo dimostrativo.

Modello (unica fonte): Fasanmade AA et al. "Population pharmacokinetic
analysis of infliximab in patients with ulcerative colitis".
Eur J Clin Pharmacol 2009;65:1211-1228.
"""

# Testo dell'avvertenza, riusato ovunque serva (app, documenti, output).
AVVERTENZA = (
    "PROTOTIPO DIMOSTRATIVO. Non è un dispositivo medico e non deve mai "
    "essere usato per decidere la terapia di pazienti reali."
)

# Limiti del modello, mostrati nel README, in docs/confronto_articolo.md
# e nell'app. Ogni frase è verificabile sull'articolo.
LIMITI = [
    "Variabilità tra pazienti presa solo dalla Tabella 3 dell'articolo: "
    "37,68% sulla clearance (CL) e 22,11% sul volume centrale (V1), senza "
    "correlazione tra le due e senza variabilità su V2 e Q. L'articolo dice "
    "che una correlazione CL-V1 era stimata, ma non ne pubblica il valore.",
    "Il modello viene da adulti (18-81 anni) con colite ulcerosa da moderata "
    "a grave, trattati negli studi ACT 1 e ACT 2 con 5 o 10 mg/kg: non vale "
    "automaticamente per altre malattie, per i bambini o per altri dosaggi.",
    "Gli anticorpi anti-infliximab sono un sì/no valido per tutta la terapia, "
    "come nell'articolo, non dal momento in cui compaiono.",
    "Peso e albumina sono i valori di partenza e restano costanti per tutta "
    "la simulazione, come nell'articolo.",
    "Livelli sotto 0,1 µg/mL (il limite di quantificazione dello studio): come "
    "nell'articolo (p. 1213), se più livelli adiacenti sotto il limite cadono "
    "nello stesso intervallo tra due infusioni si tiene il primo e si escludono "
    "i successivi. L'articolo non descrive invece come abbia usato nel calcolo il "
    "livello tenuto (parla di un \"metodo di imputazione\", p. 1220): noi lo "
    "usiamo come informazione \"sotto 0,1\" con il metodo M3 (Beal 2001), lo "
    "standard in farmacometria.",
    "Con un solo livello misurato la stima bayesiana tende a sovrastimare la "
    "clearance (in media di circa il 6% nei test su 100 pazienti virtuali), "
    "quindi a prevedere valli un po' più basse del vero. Con più livelli "
    "l'effetto cala: circa 3% con due, circa 1% con tredici.",
    "Per aggiornare la curva con i livelli misurati si assume che le infusioni "
    "siano state fatte esattamente come nello schema di terapia indicato.",
    "L'intervallo al 90% riflette l'incertezza sui parametri del paziente "
    "(variabilità tra pazienti e livelli misurati); non include l'errore di "
    "misura del singolo esame. È verificato solo su pazienti virtuali generati "
    "dallo stesso modello: controlla il calcolo, non quanto il modello somigli "
    "ai pazienti reali.",
    "I giorni sotto soglia descrivono l'esposizione al farmaco, non l'andamento "
    "dei sintomi: il prototipo non collega la concentrazione alla risposta "
    "clinica, perché l'articolo non contiene un modello che leghi l'una all'altra.",
]
