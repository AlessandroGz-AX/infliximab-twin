"""
Stima bayesiana dei parametri di UN paziente a partire dai suoi livelli misurati.

Metodo: massima a posteriori (MAP). Cerchiamo i valori di eta_CL ed eta_V1
che rendono più plausibili, insieme:
  - i livelli misurati, tenendo conto dell'errore di misura del modello
    (errore residuo combinato: p. 1214 e Tabella 3);
  - quello che sappiamo in partenza sulla popolazione, cioè quanto i
    pazienti differiscono tra loro (variabilità: Tabella 3, decisione A).
Con poche misure la stima resta vicina al paziente tipico; con molte
misure segue soprattutto i dati.

In pratica minimizziamo (meno due volte il logaritmo della probabilità a
posteriori, a meno di una costante):
    somma sui livelli misurati di [ (misura - previsione)^2 / varianza + ln(varianza) ]
    + somma sui livelli "sotto 0,1" di [ -2 * ln(Phi((0,1 - previsione) / ds)) ]
    + (eta_CL / omega_CL)^2 + (eta_V1 / omega_V1)^2
con varianza = (sigma_prop * previsione)^2 + sigma_add^2 e ds = radice della varianza.

LIVELLI SOTTO IL LIMITE DI QUANTIFICAZIONE (0,1 µg/mL)
- Quali si tengono: come nell'articolo (p. 1213), se più livelli adiacenti
  sotto il limite cadono nello stesso intervallo tra due infusioni, si tiene
  il primo e si escludono i successivi.
- Come si usa quello tenuto: l'articolo parla di un "metodo di imputazione"
  senza descriverlo (p. 1220). Su decisione di Alessandro usiamo il metodo M3
  (Beal SL, J Pharmacokinet Pharmacodyn 2001;28:481-504), lo standard in
  farmacometria: un livello "sotto 0,1" pesa come la probabilità che la
  concentrazione, con il suo errore di misura, fosse sotto 0,1, secondo lo
  stesso errore residuo del modello (Phi = funzione di ripartizione della normale).
"""

from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize
from scipy.stats import norm

from gemello import modello as m
from gemello import simulazione as sim


@dataclass(frozen=True)
class Misura:
    """Un livello di infliximab misurato nel sangue."""

    giorno: float  # giorni dall'inizio della prima infusione
    valore: float  # µg/mL; un valore sotto 0,1 vuol dire "non dosabile"

    @property
    def sotto_limite(self) -> bool:
        return self.valore < m.LLOQ


@dataclass(frozen=True)
class Stima:
    """Risultato della stima bayesiana per un paziente."""

    eta_cl: float
    eta_v1: float
    parametri: m.ParametriPK
    misure: tuple[Misura, ...]        # misure usate
    sotto_limite: tuple[Misura, ...]  # quelle "sotto 0,1", usate con il metodo M3
    escluse: tuple[Misura, ...] = ()  # escluse con la regola dell'articolo (p. 1213)


def misure_secondo_articolo(misure, dosi) -> tuple[tuple[Misura, ...], tuple[Misura, ...]]:
    """
    Regola dell'articolo (p. 1213): "when there were multiple adjacent infliximab
    concentrations less than LLOQ in a profile within a single dose interval, the
    first LLOQ was retained while the other (trailing) LLOQ(s) was excluded".
    Restituisce (misure tenute, misure escluse). Un prelievo fatto il giorno di
    un'infusione appartiene all'intervallo che finisce con quell'infusione.
    """
    giorni_dosi = np.sort([giorno for giorno, _ in dosi])
    tenute, escluse = [], []
    precedente = None  # (intervallo, sotto il limite?) del prelievo precedente
    for x in sorted(misure, key=lambda x: x.giorno):
        intervallo = int(np.searchsorted(giorni_dosi, x.giorno, side="left")) - 1
        if x.sotto_limite and precedente == (intervallo, True):
            escluse.append(x)
        else:
            tenute.append(x)
        precedente = (intervallo, x.sotto_limite)
    return tuple(tenute), tuple(escluse)


def funzione_obiettivo_molti(etas, paziente: m.Paziente, dosi, misure) -> np.ndarray:
    """
    Quanto è "implausibile" ogni coppia eta = (eta_CL, eta_V1): più basso è,
    meglio è. `etas` ha una coppia per riga; il risultato un valore per coppia.
    """
    etas = np.atleast_2d(np.asarray(etas, dtype=float))
    parte_popolazione = (etas[:, 0] / m.OMEGA_CL) ** 2 + (etas[:, 1] / m.OMEGA_V1) ** 2
    if not misure:
        return parte_popolazione

    tipici = m.parametri_tipici(paziente)
    giorni = np.array([x.giorno for x in misure])
    osservati = np.array([x.valore for x in misure])
    previsti = sim.concentrazione_molti(giorni, tipici.CL * np.exp(etas[:, 0]),
                                        tipici.V1 * np.exp(etas[:, 1]),
                                        tipici.V2, tipici.Q, dosi)  # coppie x misure
    varianza = (m.SIGMA_PROPORZIONALE * previsti) ** 2 + m.SIGMA_ADDITIVO ** 2
    misurati = osservati >= m.LLOQ

    parte_misurati = np.sum(((osservati - previsti) ** 2 / varianza
                             + np.log(varianza))[:, misurati], axis=1)
    z = (m.LLOQ - previsti[:, ~misurati]) / np.sqrt(varianza[:, ~misurati])
    parte_sotto_limite = -2.0 * np.sum(norm.logcdf(z), axis=1)  # metodo M3
    return parte_misurati + parte_sotto_limite + parte_popolazione


def funzione_obiettivo(eta, paziente: m.Paziente, dosi, misure) -> float:
    """Come funzione_obiettivo_molti, per una sola coppia eta."""
    return float(funzione_obiettivo_molti([eta], paziente, dosi, misure)[0])


def controlla_misure(dosi, misure) -> None:
    if not dosi:
        raise ValueError("Serve almeno un'infusione.")
    prima_infusione = min(giorno for giorno, _ in dosi)
    for x in misure:
        if x.giorno <= prima_infusione or not np.isfinite(x.valore):
            raise ValueError("Ogni misura deve avere un valore e venire dopo "
                             "l'inizio della prima infusione.")


def stima_map(paziente: m.Paziente, dosi: list[tuple[float, float]],
              misure: list[Misura]) -> Stima:
    """
    Stima bayesiana (massima a posteriori) dei parametri del paziente.
    `dosi` sono le infusioni fatte davvero, come coppie (giorno, mg).
    """
    controlla_misure(dosi, misure)
    tenute, escluse = misure_secondo_articolo(misure, dosi)
    sotto_limite = tuple(x for x in tenute if x.sotto_limite)
    if not tenute:  # nessuna informazione: resta il paziente tipico
        return Stima(0.0, 0.0, m.parametri_tipici(paziente), tenute, sotto_limite, escluse)

    # Ricerca del minimo (metodo di Nelder-Mead) da tre punti di partenza,
    # per non fermarsi in un minimo locale.
    migliore = None
    for partenza in [(0.0, 0.0), (1.5 * m.OMEGA_CL, 0.0), (-1.5 * m.OMEGA_CL, 0.0)]:
        a, b = partenza
        risultato = minimize(
            funzione_obiettivo, partenza, args=(paziente, dosi, tenute),
            method="Nelder-Mead",
            options=dict(initial_simplex=[[a, b], [a + 0.2, b], [a, b + 0.2]],
                         xatol=1e-7, fatol=1e-10, maxiter=5000))
        if migliore is None or risultato.fun < migliore.fun:
            migliore = risultato

    eta_cl, eta_v1 = (float(x) for x in migliore.x)
    return Stima(eta_cl, eta_v1, m.parametri_individuali(paziente, eta_cl, eta_v1),
                 tenute, sotto_limite, escluse)
